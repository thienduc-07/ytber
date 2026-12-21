"""
Engine V7 Audio Mastering, Physical SFX Pack, Clean 2–4 Word Subtitles & Pronunciation Engine
(`backend/director_v7/audio_pipeline.py`).

Enforces Zero-Regression Rules 7.8 & 7.9:
  1. **Exact Audio-to-Beat Boundary Lock:** `beat[i+1].startSec >= beat[i].audioEndSec`,
     `0.20s` clean breath between `narrator` <-> `dialogue`, and `0.85s` final tail padding
     (`0.65s` iris wipe + `0.20s` black hold) — ZERO early cutoffs & ZERO `-shortest` clipping!
  2. **100% Male/Female Dialogue Voice Preservation:** Dashboard narrator voice NEVER overrides
     a female character's `vi-VN-HoaiMyNeural` dialogue voice!
  3. **International Proper-Noun TTS Pronunciation Dictionary** (`Eiffel -> Ép-phen`,
     `Poisson -> Poa-xông`, `Paris -> Pa-ri`, `Vienna -> Vi-ên`, `Dunning-Kruger -> Đăn-ning Cru-gơ`)
     keeping original spelling verbatim in subtitles!
  4. **10 Crisp V7 Physical Foley SFX** (`ruler_twang`, `pencil_snap_crack`, `hydraulic_tension`,
     `digital_tick_rise`, `alarm_soft_beep`, `crowd_cheer_burst`, `wind_whoosh_soft`,
     `chocolate_snap`, `water_bubble_deep`, `stamp_thud`) + Bell Cooldown (`<= 2` bells, `>= 18s`)!
  5. **Ultra-Clean 2–4 Word Semantic Vietnamese Subtitles:** ZERO forced mid-sentence `.capitalize()`,
     ZERO repeated quotes around each chunk, never splits locked Vietnamese compound words!
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Sequence, Tuple

import numpy as np

from backend.director_v7.validator import validate_and_repair_v7_storyboard
from backend.providers.audio_mastering import (
    FourBusAudioMaster,
    _apply_dialogue_character_fx,
    _sanitize_vietnamese_tts_text,
    _synthesize_batch_chunks_locked,
    _synthesize_sentence_edge_tts_detailed,
    _synthesize_sentence_edge_tts_locked,
    _synthesize_uniform_macos_fallback,
    describe_tts_diag,
    trim_silence_pcm_max_pause,
)

logger = logging.getLogger(__name__)


async def _run_subprocess_without_blocking_event_loop(*popenargs: Any, **kwargs: Any) -> subprocess.CompletedProcess:
    """Runs blocking subprocess.run off-loop so job status and phase heartbeats stay responsive."""
    return await asyncio.to_thread(subprocess.run, *popenargs, **kwargs)


from backend.providers.director_v2 import compute_30fps_rms_envelope
from backend.providers.sfx_library import find_trigger_word_time_sec, get_sfx_library
from backend.shared.audio_director import (
    apply_sfx_cooldown_and_density_guard,
    build_multi_mood_bgm_track,
    format_natural_vietnamese_subtitle_word,
    resolve_beat_bgm_moods,
    resolve_beat_tts_rate,
    split_vietnamese_semantic_chunks,
)
from backend.shared.voice_engine import (
    load_unified_voice_config,
    normalize_vietnamese_for_unified_tts,
    resolve_dialogue_character_voice,
    resolve_persona_for_voice,
    synthesize_unified_speech_pcm,
)

# ---------------------------------------------------------------------------
# 1. International Proper-Noun TTS Pronunciation Dictionary (Rule 7.8)
#    Applied ONLY to TTS speech input — subtitles ALWAYS keep original spelling!
# ---------------------------------------------------------------------------

V7_INTERNATIONAL_PRONUNCIATION_DICT: Dict[str, str] = {
    "Dunning-Kruger": "Đăn-ning Cru-gơ",
    "Eiffel": "Ép-phen",
    "Poisson": "Poa-xông",
    "Paris": "Pa-ri",
    "Vienna": "Vi-ên",
    "Boeing": "Bô-inh",
    "Airbus": "E-bớt",
    "Titanic": "Ti-ta-ních",
    "Newton": "Niu-tơn",
    "Einstein": "Anh-xtanh",
    "Tesla": "Tét-xla",
    "NASA": "Na-xa",
    "GPS": "Gi-pi-ét",
    "CCTV": "Xi-xi-ti-vi",
}


def apply_international_tts_pronunciation(
    text: str,
    custom_dict: Optional[Dict[str, str]] = None,
) -> str:
    """Rewrites international proper nouns into natural Vietnamese phonetic equivalents for TTS ONLY."""
    merged = {**V7_INTERNATIONAL_PRONUNCIATION_DICT, **(custom_dict or {})}
    out = str(text or "")
    # Sort longest-first so multi-word names (`Dunning-Kruger`) replace before partial words
    for src in sorted(merged.keys(), key=len, reverse=True):
        dst = merged[src]
        if not src or not dst:
            continue
        out = re.sub(rf"(?<![\wÀ-ỹĐđ]){re.escape(src)}(?![\wÀ-ỹĐđ])", dst, out, flags=re.IGNORECASE)
    return out


# ---------------------------------------------------------------------------
# 2. Clean 2–4 Word Semantic Vietnamese Subtitles (Rule 7.9)
#    ZERO mid-sentence `.capitalize()` & ZERO repeated quotes on dialogue chunks!
# ---------------------------------------------------------------------------


def build_v7_clean_subtitle_chunks(
    text: str,
    is_dialogue: bool = False,
    min_words: int = 2,
    max_words: int = 4,
) -> List[List[str]]:
    """
    Splits Vietnamese speech into crisp 2–4 word chunks matching `video_1.mp4`:
      - Strips stray outer/inner quotes so dialogue chunks NEVER repeat `“...”` per chunk!
      - Preserves EXACT original capitalization (never forces mid-sentence `.capitalize()`).
      - Respects Vietnamese compound phrases (`thu mua`, `tiền cọc`, `siêu lừa`, ...).
    """
    raw_words = [
        re.sub(r'^["“”«»]+|["“”«»]+$', "", w.strip())
        for w in str(text or "").split()
        if w.strip()
    ]
    cleaned = [format_natural_vietnamese_subtitle_word(w) for w in raw_words if w]
    cleaned = [w for w in cleaned if w]
    if not cleaned:
        return []
    # Use semantic chunker tuned cleanly for 2–4 words per caption beat!
    chunks = split_vietnamese_semantic_chunks(cleaned, min_words=min_words, max_words=max_words)
    # Never wrap each chunk in repeated quotes; dialogue color `#FACC15` differentiates speakers cleanly
    if is_dialogue and len(chunks) == 1:
        return chunks
    return chunks


# ---------------------------------------------------------------------------
# 3. 10 Physical Foley SFX Synthesizer for V7 (48kHz Stereo Float32)
# ---------------------------------------------------------------------------

V7_PHYSICAL_SFX_CATALOG = (
    "ruler_twang",
    "pencil_snap_crack",
    "hydraulic_tension",
    "digital_tick_rise",
    "alarm_soft_beep",
    "crowd_cheer_burst",
    "wind_whoosh_soft",
    "chocolate_snap",
    "water_bubble_deep",
    "stamp_thud",
)


def synthesize_v7_physical_sfx_stereo(name: str, sample_rate: int = 48000) -> Optional[np.ndarray]:
    """
    Synthesizes realistic, tactile, non-harsh physical Foley cues for Engine V7:
      `ruler_twang`, `pencil_snap_crack`, `hydraulic_tension`, `digital_tick_rise`,
      `alarm_soft_beep`, `crowd_cheer_burst`, `wind_whoosh_soft`, `chocolate_snap`,
      `water_bubble_deep`, `stamp_thud`.
    """
    key = str(name or "").strip().lower()
    sr = float(sample_rate)
    rng = np.random.default_rng(abs(hash(key)) % (2**32 - 1) or 777)

    if key == "ruler_twang":
        n = int(0.42 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        f = 138.0 + 48.0 * np.exp(-t * 9.0) * np.sin(2.0 * math.pi * 16.0 * t)
        ph = 2.0 * math.pi * np.cumsum(f) / sr
        env = np.minimum(1.0, t / 0.004) * np.exp(-t * 7.2)
        sig = ((0.68 * np.sin(ph) + 0.24 * np.sin(2.0 * ph)) * env * 0.52).astype(np.float32)
        return np.stack([sig, sig * 0.94], axis=-1)

    if key in ("pencil_snap_crack", "chocolate_snap"):
        n = int(0.22 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        noise = rng.standard_normal(n).astype(np.float32)
        k1 = max(2, int(0.0003 * sr))
        k2 = max(8, int(0.0022 * sr))
        crack = np.convolve(noise, np.ones(k1) / k1, mode="same") - np.convolve(noise, np.ones(k2) / k2, mode="same")
        burst1 = np.exp(-((t - 0.014) / 0.007) ** 2)
        burst2 = (0.55 if key == "pencil_snap_crack" else 0.35) * np.exp(-((t - 0.038) / 0.011) ** 2)
        wood_body = np.sin(2.0 * math.pi * (420.0 if key == "pencil_snap_crack" else 560.0) * t) * np.exp(-t * 38.0) * 0.35
        sig = ((crack * (burst1 + burst2) * 0.72 + wood_body) * 0.64).astype(np.float32)
        return np.stack([sig, sig * 0.96], axis=-1)

    if key == "hydraulic_tension":
        n = int(0.68 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        f = np.linspace(95.0, 155.0, n, dtype=np.float32)
        ph = 2.0 * math.pi * np.cumsum(f) / sr
        hum = 0.45 * np.sin(ph) + 0.22 * np.sin(ph * 1.98)
        hiss = np.convolve(rng.standard_normal(n).astype(np.float32), np.ones(9) / 9.0, mode="same") * 0.14
        env = np.minimum(1.0, t / 0.10) * np.minimum(1.0, (0.68 - t) / 0.14)
        sig = ((hum + hiss) * env * 0.45).astype(np.float32)
        return np.stack([sig * 0.95, sig], axis=-1)

    if key == "digital_tick_rise":
        n = int(0.48 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        sig = np.zeros(n, dtype=np.float32)
        for step_i in range(6):
            t0 = step_i * 0.072
            lt = np.maximum(0.0, t - t0)
            active = (t >= t0) & (lt < 0.045)
            freq = 640.0 + step_i * 115.0
            sig += (active.astype(np.float32) * np.sin(2.0 * math.pi * freq * lt) * np.exp(-lt * 55.0) * 0.42)
        return np.stack([sig, sig * 0.96], axis=-1)

    if key == "alarm_soft_beep":
        n = int(0.44 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        env1 = ((t >= 0.0) & (t < 0.14)).astype(np.float32) * np.sin(math.pi * np.clip(t / 0.14, 0, 1))
        t2 = t - 0.22
        env2 = ((t2 >= 0.0) & (t2 < 0.14)).astype(np.float32) * np.sin(math.pi * np.clip(t2 / 0.14, 0, 1))
        sig = (np.sin(2.0 * math.pi * 880.0 * t) * (env1 + env2) * 0.34).astype(np.float32)
        return np.stack([sig, sig], axis=-1)

    if key == "crowd_cheer_burst":
        n = int(0.65 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        noise = rng.standard_normal(n).astype(np.float32)
        k1 = max(4, int(0.0008 * sr))
        k2 = max(14, int(0.0032 * sr))
        bp = np.convolve(noise, np.ones(k1) / k1, mode="same") - np.convolve(noise, np.ones(k2) / k2, mode="same")
        warm = 0.25 * np.sin(2.0 * math.pi * 440.0 * t) + 0.18 * np.sin(2.0 * math.pi * 554.4 * t)
        env = np.minimum(1.0, t / 0.08) * np.exp(-np.maximum(0.0, t - 0.18) * 3.8)
        sig = ((bp * 0.55 + warm * 0.28) * env * 0.50).astype(np.float32)
        return np.stack([sig, sig * 0.92], axis=-1)

    if key == "wind_whoosh_soft":
        n = int(0.36 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        noise = rng.standard_normal(n).astype(np.float32)
        k = max(8, int(0.0018 * sr))
        filt = np.convolve(noise, np.ones(k, dtype=np.float32) / k, mode="same")
        env = np.sin(math.pi * (t / 0.36)) ** 1.5
        sig = (filt * env * 0.44).astype(np.float32)
        return np.stack([sig * np.linspace(0.9, 0.5, n, dtype=np.float32), sig * np.linspace(0.5, 0.9, n, dtype=np.float32)], axis=-1)

    if key == "water_bubble_deep":
        n = int(0.45 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        sig = np.zeros(n, dtype=np.float32)
        for bi, (t0, f0) in enumerate([(0.02, 220.0), (0.14, 280.0), (0.26, 250.0)]):
            lt = np.maximum(0.0, t - t0)
            active = (t >= t0) & (lt < 0.11)
            f = f0 + lt * 1450.0
            ph = 2.0 * math.pi * np.cumsum(f) / sr
            sig += active.astype(np.float32) * np.sin(ph) * np.exp(-lt * 22.0) * 0.36
        return np.stack([sig, sig * 0.95], axis=-1)

    if key == "stamp_thud":
        n = int(0.20 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        f = 135.0 * np.exp(-t * 14.0) + 52.0
        ph = 2.0 * math.pi * np.cumsum(f) / sr
        sig = (0.62 * np.sin(ph) * np.exp(-t * 24.0) * np.minimum(1.0, t / 0.004)).astype(np.float32)
        return np.stack([sig, sig], axis=-1)

    return None


def resolve_v7_dialogue_voice_preserving_gender(
    char_spec: Optional[Dict[str, Any]],
    unified_cfg: Any = None,
) -> Dict[str, Any]:
    """
    Zero-Regression Rule 7.8 — 100% Male/Female Dialogue Voice Preservation:
      Dashboard narrator voice NEVER overrides a character's explicit gender or `voiceId`!
      Female characters (`gender == "female"` or `vi-VN-HoaiMyNeural`) ALWAYS synthesize
      with `vi-VN-HoaiMyNeural`!
    """
    cs = dict(char_spec or {})
    explicit_vid = str(cs.get("voiceId") or "").strip()
    gender = str(cs.get("gender") or "").strip().lower()
    if gender == "female" or "HoaiMy" in explicit_vid:
        return {
            "edgeVoiceId": "vi-VN-HoaiMyNeural",
            "gender": "female",
            "pitchShift": float(cs.get("voicePitchShift") or 0.0),
            "eqProfile": "clean_female",
        }
    return resolve_dialogue_character_voice(cs, unified_cfg)


def load_dashboard_channel_brand(fallback: str = "YTBER") -> str:
    """Reads live Dashboard Watermark text (`assets/watermark_config.json`) for 3D Diegetic Branding."""
    try:
        from backend.threads_studio.watermark_config import load_watermark_config

        wm = load_watermark_config()
        txt = str(getattr(wm, "text", "") or "").strip()
        if txt and txt.lower() != "@tenkenhcuaban":
            return txt.lstrip("@")[:18]
    except Exception:
        pass
    root = Path(__file__).resolve().parents[2]
    for cand in (root / "assets" / "watermark_config.json", root / "assets" / "watermark_settings.json"):
        if cand.is_file():
            try:
                data = json.loads(cand.read_text(encoding="utf-8"))
                txt = str(data.get("text") or "").strip()
                if txt and txt.lower() != "@tenkenhcuaban":
                    return txt.lstrip("@")[:18]
            except Exception:
                pass
    return fallback


async def synthesize_v7_storyboard_audio_stream(
    storyboard: Dict[str, Any],
    output_m4a_path: str,
    narrator_voice: str = "vi-VN-NamMinhNeural",
    persona_id: Optional[str] = None,
    bgm_pack: Optional[str] = None,
    target_lufs: float = -14.0,
    beat_fallback_policy: str = "raise",
) -> AsyncIterator[Dict[str, Any]]:
    """
    Engine V7 Audio-First Synthesis & Mastering Pipeline:
      - Exact Audio-to-Beat Boundary Lock (`beat[i+1].startSec >= beat[i].audioEndSec`)
      - 0.20s narrator<->dialogue breath + 0.85s final tail pad (`0.65s` iris + `0.20s` black)
      - 100% female/male dialogue voice preservation
      - International proper-noun pronunciation dictionary (TTS ONLY; subtitles keep original!)
      - Clean 2–4 word Vietnamese captions (no mid-sentence caps, no repeated dialogue quotes!)
      - 10 physical Foley SFX + Bell Cooldown (`<= 2` bells, `>= 18s`) + Multi-Mood BGM (-21dB)
    """
    unified_cfg = load_unified_voice_config()
    eff_persona_id = persona_id or (narrator_voice if not str(narrator_voice or "").endswith("Neural") else None)
    active_persona = resolve_persona_for_voice(
        persona_id=eff_persona_id or unified_cfg.defaultPersonaId,
        voice_id=narrator_voice,
    )
    use_unified_per_beat = bool(
        (unified_cfg.provider == "elevenlabs_v3" and (unified_cfg.elevenApiKey or os.getenv("ELEVENLABS_API_KEY")))
        or (persona_id is not None and active_persona.personaId in ("adam_viral_free", "adam_eleven_viral"))
    )
    effective_narrator_voice = (
        active_persona.voiceId
        if active_persona.voiceId.endswith("Neural")
        else (narrator_voice if str(narrator_voice or "").endswith("Neural") else "vi-VN-NamMinhNeural")
    )

    brand = storyboard.get("channelBrand") or load_dashboard_channel_brand("YTBER")
    sb, warnings, variety_report = validate_and_repair_v7_storyboard(storyboard, channel_brand=brand)
    beats = sb["beats"]
    zones_by_id = {z["id"]: z for z in sb["world"]["zones"]}
    cast_by_id = {c["id"]: c for c in sb["cast"]}
    fps = int(sb.get("fps") or 30)
    sr = FourBusAudioMaster.SAMPLE_RATE
    pacing_mode = str(sb.get("pacingMode") or "fast_viral")
    is_slow_dread = pacing_mode == "slow_dread"
    max_pause = 0.45 if is_slow_dread else 0.16
    tts_rate = "-8%" if is_slow_dread else ("+4%" if pacing_mode == "fast_viral" else "+0%")

    yield {
        "event": "progress",
        "stage": "prepare",
        "percent": 5,
        "completedBeats": 0,
        "totalBeats": len(beats),
        "message": f"V7 3D Hybrid: Chuẩn bị tổng hợp giọng đọc cho {len(beats)} beats...",
    }

    narrator_jobs: List[Tuple[int, str]] = []
    dialogue_jobs: List[Tuple[int, str, str, Dict[str, Any]]] = []

    for idx, b in enumerate(beats):
        sp = b["speech"]
        raw_line = str(sp.get("text") or f"Nhịp {idx + 1}.")
        # Apply international proper-noun pronunciation dictionary ONLY to TTS input (subtitles keep original!)
        phonetic_line = apply_international_tts_pronunciation(raw_line, custom_dict=unified_cfg.customPronunciationDict)
        norm_line = normalize_vietnamese_for_unified_tts(phonetic_line, custom_dict=unified_cfg.customPronunciationDict)
        clean_txt = _sanitize_vietnamese_tts_text(norm_line, idx)
        if sp["mode"] == "dialogue" and sp.get("lipSyncTargetId"):
            dialogue_jobs.append((idx, clean_txt, str(sp["lipSyncTargetId"]), sp))
        else:
            sp["mode"] = "narrator"
            sp["speakerId"] = None
            sp["lipSyncTargetId"] = None
            narrator_jobs.append((idx, clean_txt))

    beat_pcms: Dict[int, np.ndarray] = {}
    tts_engine_used = "edge_tts_neural"
    tts_fallback_reason: Optional[str] = None
    locked_voice_used = active_persona.voiceId if use_unified_per_beat else effective_narrator_voice
    fb_policy = str(beat_fallback_policy or "raise").strip().lower()
    if fb_policy not in ("raise", "fill_failed", "uniform"):
        logger.warning("beat_fallback_policy không hợp lệ (%r) → dùng 'raise' (không âm thầm hạ giọng).", beat_fallback_policy)
        fb_policy = "raise"

    with tempfile.TemporaryDirectory(prefix="ytber_v7_audio_") as tmp_dir:
        if narrator_jobs and use_unified_per_beat:
            tmp_path = Path(tmp_dir)
            for k, (b_idx, n_txt) in enumerate(narrator_jobs):
                pcm_u, _dur_u, eng_u, vid_u = await synthesize_unified_speech_pcm(
                    text=n_txt,
                    persona_id=active_persona.personaId,
                    voice_id=active_persona.voiceId,
                    sample_rate=sr,
                    config_override=unified_cfg,
                    pacing_mode=pacing_mode,
                    work_dir=tmp_path / f"v7ub_{k}",
                )
                beat_pcms[b_idx] = pcm_u
                tts_engine_used = eng_u
                locked_voice_used = vid_u
                yield {
                    "event": "progress", "stage": "tts",
                    "percent": 5 + int(27 * (k + 1) / max(1, len(narrator_jobs))),
                    "completedBeats": len(beat_pcms), "totalBeats": len(beats),
                    "message": f"Đang tạo giọng đọc {k + 1}/{len(narrator_jobs)}...",
                }
        elif narrator_jobs:
            narr_texts = [t for _, t in narrator_jobs]
            beat_alt_rates = [
                resolve_beat_tts_rate(pacing_mode, beats[b_idx].get("energy"))
                for b_idx, _ in narrator_jobs
            ]
            n_chunks = max(1, min(len(narr_texts), int(math.ceil(len(narr_texts) / 4.5))))
            batch_pcms = await _synthesize_batch_chunks_locked(
                scene_texts=narr_texts,
                locked_voice=effective_narrator_voice,
                rate=tts_rate,
                tmp_dir=tmp_dir,
                sample_rate=sr,
                num_chunks=n_chunks,
                timeout_sec=60.0,
                max_attempts=4,
                alternate_rates_by_beat=beat_alt_rates,
            )
            recovered: List[Optional[np.ndarray]] = [None] * len(narrator_jobs)
            if batch_pcms is not None and len(batch_pcms) == len(narrator_jobs):
                for k, pcm in enumerate(batch_pcms):
                    recovered[k] = pcm
                    beat_pcms[narrator_jobs[k][0]] = pcm
                logger.info(
                    "V7 TTS narrator: batch đủ %d/%d beat (voice=%s rate=%s)",
                    len(narrator_jobs), len(narrator_jobs), effective_narrator_voice, tts_rate,
                )
                yield {
                    "event": "progress", "stage": "tts", "percent": 32,
                    "completedBeats": len(narrator_jobs), "totalBeats": len(beats),
                    "message": f"Đã tạo giọng đọc cho {len(narrator_jobs)}/{len(beats)} beats...",
                }
            else:
                # The batch helper caches every successfully sliced beat immediately,
                # even if some other beat failed. Load those hits from disk so we ONLY
                # call Edge-TTS for the truly failed beat(s) (never re-run 32 good beats).
                from backend.providers.audio_mastering import _read_tts_beat_cache

                cached_ok = 0
                for k, n_txt in enumerate(narr_texts):
                    cached_k = _read_tts_beat_cache(
                        n_txt, effective_narrator_voice, tts_rate,
                        sample_rate=sr, allow_default_rate_fallback=True,
                        candidate_rates=[beat_alt_rates[k]],
                    )
                    if cached_k is not None:
                        recovered[k] = cached_k
                        beat_pcms[narrator_jobs[k][0]] = cached_k
                        cached_ok += 1
                missing_k = [k for k, p in enumerate(recovered) if p is None]
                if cached_ok:
                    logger.info(
                        "V7 TTS narrator: batch thiếu beat → tận dụng cache %d/%d beat, chỉ tổng hợp lại %d beat lỗi",
                        cached_ok, len(narrator_jobs), len(missing_k),
                    )
                beat_diags: Dict[int, Dict[str, Any]] = {}
                consecutive_fail = 0
                for j, k in enumerate(missing_k):
                    b_idx, n_txt = narrator_jobs[k]
                    b_rate = beat_alt_rates[k]
                    if j > 0:
                        await asyncio.sleep(0.35)
                    pcm, diag = await _synthesize_sentence_edge_tts_detailed(
                        norm_text=n_txt,
                        locked_voice=effective_narrator_voice,
                        rate=b_rate,
                        tmp_dir=tmp_dir,
                        scene_idx=k,
                        sample_rate=sr,
                        timeout_sec=35.0,
                        max_attempts=5,
                        beat_label=f"#{b_idx + 1}({beats[b_idx].get('beatId') or k + 1})",
                    )
                    beat_diags[k] = diag
                    recovered[k] = pcm
                    if pcm is None:
                        consecutive_fail += 1
                        if consecutive_fail >= 3 and (j + 1) < len(missing_k):
                            logger.error(
                                "Edge-TTS thất bại liên tiếp %d beat → dừng sớm để báo lỗi thay vì treo; "
                                "các beat Neural đã thành công vẫn nằm nguyên trong cache.",
                                consecutive_fail,
                            )
                            break
                    else:
                        consecutive_fail = 0
                    yield {
                        "event": "progress", "stage": "tts",
                        "percent": 5 + int(27 * (j + 1) / max(1, len(missing_k))),
                        "completedBeats": sum(1 for p in recovered if p is not None),
                        "totalBeats": len(beats),
                        "message": f"Đang tổng hợp giọng đọc beat {j + 1}/{len(missing_k)} (cache/retry từng beat)...",
                    }

                still_failed = [k for k, p in enumerate(recovered) if p is None]
                if still_failed:
                    failed_details: List[str] = []
                    for k in still_failed:
                        b_idx, n_txt = narrator_jobs[k]
                        reason = describe_tts_diag(beat_diags.get(k))
                        failed_details.append(
                            f"beat #{b_idx + 1} ({beats[b_idx].get('beatId') or k + 1}) «{n_txt[:64]}»: {reason}"
                        )
                    ok_count = len(narrator_jobs) - len(still_failed)
                    details_txt = " | ".join(failed_details)
                    logger.error(
                        "V7 TTS narrator THẤT BẠI %d/%d beat (voice=%s); giữ cache %d beat Neural thành công. %s",
                        len(still_failed), len(narrator_jobs), effective_narrator_voice, ok_count, details_txt,
                    )
                    if fb_policy == "uniform":
                        # Explicit user choice only: replace ALL narrator beats uniformly.
                        uniform_pcms, fb_voice = _synthesize_uniform_macos_fallback(
                            narr_texts, pacing_mode=pacing_mode, tmp_dir=tmp_dir, sample_rate=sr
                        )
                        tts_engine_used = "macos_fallback"
                        tts_fallback_reason = (
                            f"Edge-TTS ({effective_narrator_voice}) thất bại ở {len(still_failed)}/{len(narrator_jobs)} beats; "
                            f"người dùng chọn fallback đồng nhất — đã chuyển toàn bộ sang {fb_voice}. Chi tiết: {details_txt}"
                        )
                        warnings.append(f"⚠️ {tts_fallback_reason}")
                        locked_voice_used = fb_voice
                        for (b_idx, _), pcm in zip(narrator_jobs, uniform_pcms):
                            beat_pcms[b_idx] = pcm
                    elif fb_policy == "fill_failed":
                        # Explicit user choice: KEEP all successful Neural beats, only fill failed beats.
                        fb_voice = "macos_Linh"
                        filled = 0
                        for k in still_failed:
                            b_idx, n_txt = narrator_jobs[k]
                            fb_l, fb_v = _synthesize_uniform_macos_fallback(
                                [n_txt], pacing_mode=pacing_mode, tmp_dir=tmp_dir, sample_rate=sr
                            )
                            beat_pcms[b_idx] = fb_l[0]
                            fb_voice = fb_v
                            filled += 1
                        for k, pcm in enumerate(recovered):
                            if pcm is not None:
                                b_idx, _ = narrator_jobs[k]
                                beat_pcms[b_idx] = pcm
                        tts_engine_used = "edge_tts_neural_partial_fallback"
                        tts_fallback_reason = (
                            f"Edge-TTS ({effective_narrator_voice}) thất bại ở {len(still_failed)}/{len(narrator_jobs)} beat; "
                            f"giữ nguyên {ok_count} beat Neural, chỉ thay {filled} beat lỗi bằng {fb_voice}. "
                            f"Chi tiết: {details_txt}"
                        )
                        warnings.append(f"⚠️ {tts_fallback_reason}")
                        locked_voice_used = f"{effective_narrator_voice} + {fb_voice} (partial)"
                    else:
                        # DEFAULT: fail loudly with exact beat + reason. NEVER silently downgrade
                        # 32 good Neural beats to macOS fallback; successful beats stay cached so
                        # a retry only re-synthesizes the failed beats.
                        raise RuntimeError(
                            f"Edge-TTS ({effective_narrator_voice}) không tổng hợp được {len(still_failed)}/{len(narrator_jobs)} beat. "
                            f"Đã cache {ok_count}/{len(narrator_jobs)} beat Neural thành công — bấm tạo lại sẽ chỉ chạy lại beat lỗi. "
                            f"Chi tiết: {details_txt}"
                        )
                else:
                    for k, (b_idx, _) in enumerate(narrator_jobs):
                        beat_pcms[b_idx] = recovered[k]  # type: ignore
                    logger.info(
                        "V7 TTS narrator: hoàn tất %d/%d beat Neural (voice=%s)",
                        len(narrator_jobs), len(narrator_jobs), effective_narrator_voice,
                    )
                yield {
                    "event": "progress", "stage": "tts", "percent": 32,
                    "completedBeats": len(beat_pcms), "totalBeats": len(beats),
                    "message": f"Đã tạo giọng đọc cho {len(beat_pcms)}/{len(beats)} beats...",
                }

        dialogue_voices_used: List[str] = []
        if dialogue_jobs:
            dlg_rate = "-4%" if is_slow_dread else "+4%"
            by_voice: Dict[Tuple[str, str], List[Tuple[int, str, str, float, str]]] = {}
            male_order: List[str] = []
            male_palette = [(-1.4, "deep_radio"), (1.6, "crisp_bright"), (-2.2, "vintage_mid")]
            for b_idx, d_txt, spk_id, sp in dialogue_jobs:
                c_spec = cast_by_id.get(spk_id)
                rv = resolve_v7_dialogue_voice_preserving_gender(c_spec, unified_cfg)
                dv = rv["edgeVoiceId"]
                pitch_value = sp.get("voicePitchShift", sp.get("pitch"))
                shift = float(pitch_value) if pitch_value is not None else float(rv["pitchShift"])
                eq_p = str(rv["eqProfile"])
                if rv["gender"] == "male" and pitch_value is None:
                    if spk_id not in male_order:
                        male_order.append(spk_id)
                    m_rank = male_order.index(spk_id)
                    if abs(shift) < 0.6 or m_rank > 0:
                        shift, eq_p = male_palette[m_rank % len(male_palette)]
                rate_value = str(
                    sp.get("rate")
                    or sp.get("ttsRateOffset")
                    or beats[b_idx].get("ttsRateOffset")
                    or (c_spec or {}).get("rate")
                    or dlg_rate
                ).strip()
                if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", rate_value):
                    rate_value = f"{float(rate_value):+g}%"
                if not re.fullmatch(r"[+-]\d+(?:\.\d+)?%", rate_value):
                    rate_value = dlg_rate
                by_voice.setdefault((dv, rate_value), []).append((b_idx, d_txt, spk_id, shift, eq_p))

            for (dv, dialogue_rate), grp in by_voice.items():
                await asyncio.sleep(0.25)
                dv_texts = [g[1] for g in grp]
                dv_batch = await _synthesize_batch_chunks_locked(
                    scene_texts=dv_texts,
                    locked_voice=dv,
                    rate=dialogue_rate,
                    tmp_dir=tmp_dir,
                    sample_rate=sr,
                    num_chunks=1 if len(dv_texts) <= 8 else 2,
                    timeout_sec=45.0,
                    max_attempts=3,
                )
                dv_recovered: List[Optional[np.ndarray]] = [None] * len(grp)
                if dv_batch is not None and len(dv_batch) == len(grp):
                    dv_recovered = list(dv_batch)
                else:
                    dlg_failed_details: List[str] = []
                    for gi, g in enumerate(grp):
                        if gi > 0:
                            await asyncio.sleep(0.35)
                        p, ddiag = await _synthesize_sentence_edge_tts_detailed(
                            norm_text=g[1],
                            locked_voice=dv,
                            rate=dialogue_rate,
                            tmp_dir=tmp_dir,
                            scene_idx=600 + gi,
                            sample_rate=sr,
                            timeout_sec=30.0,
                            max_attempts=5,
                            beat_label=f"thoại #{g[0] + 1}({g[2]})",
                        )
                        dv_recovered[gi] = p
                        if p is None:
                            dlg_failed_details.append(
                                f"beat #{g[0] + 1} ({g[2]}) «{g[1][:64]}»: {describe_tts_diag(ddiag)}"
                            )
                    still_dlg = [gi for gi, p in enumerate(dv_recovered) if p is None]
                    if still_dlg:
                        details_txt = " | ".join(dlg_failed_details)
                        logger.error(
                            "V7 TTS thoại THẤT BẠI %d/%d beat (voice=%s): %s",
                            len(still_dlg), len(grp), dv, details_txt,
                        )
                        if fb_policy == "raise":
                            raise RuntimeError(
                                f"Edge-TTS thoại ({dv}) không tổng hợp được {len(still_dlg)}/{len(grp)} beat. "
                                f"Các beat thoại Neural thành công đã được cache. Chi tiết: {details_txt}"
                            )
                        # Explicit user opt-in fallback: fill ONLY failed dialogue beats.
                        fb_voice = "macos_Linh"
                        for gi in still_dlg:
                            g = grp[gi]
                            fb_l, fb_v = _synthesize_uniform_macos_fallback(
                                [g[1]], pacing_mode=pacing_mode, tmp_dir=tmp_dir, sample_rate=sr
                            )
                            dv_recovered[gi] = fb_l[0]
                            fb_voice = fb_v
                        if tts_engine_used == "edge_tts_neural":
                            tts_engine_used = "edge_tts_neural_partial_fallback"
                        reason = (
                            f"Edge-TTS thoại ({dv}) thất bại ở {len(still_dlg)}/{len(grp)} beat; "
                            f"chỉ thay beat thoại lỗi bằng {fb_voice}. Chi tiết: {details_txt}"
                        )
                        tts_fallback_reason = f"{tts_fallback_reason} | {reason}" if tts_fallback_reason else reason
                        warnings.append(f"⚠️ {reason}")
                for (b_idx, _, _, shift, eq_p), rpcm in zip(grp, dv_recovered):
                    assert rpcm is not None
                    styled = _apply_dialogue_character_fx(rpcm, sr, shift, eq_p, tmp_dir, f"v7d{b_idx}")
                    beat_pcms[b_idx] = styled
                    beats[b_idx]["speech"]["voiceId"] = dv
                    if dv not in dialogue_voices_used:
                        dialogue_voices_used.append(dv)
                yield {
                    "event": "progress", "stage": "tts", "percent": 38,
                    "completedBeats": len(beat_pcms), "totalBeats": len(beats),
                    "message": f"Đã tạo đủ giọng cho {len(beat_pcms)}/{len(beats)} beats...",
                }

        # Exact Audio-to-Beat Boundary Lock + 0.85s Final Tail Padding
        cursor_frame = 0
        padded_clips: List[np.ndarray] = []
        ambience_spans: List[Tuple[int, int, str]] = []
        bgm_mood_spans: List[Tuple[int, int, str]] = []
        beat_meta_for_sfx: List[Tuple[int, List[Dict[str, Any]], Dict[str, Any]]] = []
        effective_bgm_pack = str(bgm_pack or sb.get("bgmPack") or "auto_story")
        beat_moods = resolve_beat_bgm_moods(beats, genre=sb["genre"], bgm_pack=effective_bgm_pack)
        last_voice_end_sec = 0.0

        for idx, b in enumerate(beats):
            is_last_beat = idx == len(beats) - 1
            raw_pcm = beat_pcms.get(idx)
            if raw_pcm is None or len(raw_pcm) < int(0.2 * sr):
                raise RuntimeError(f"Không có lời đọc TTS hợp lệ cho beat {b.get('beatId') or idx + 1}; từ chối tạo preview câm.")

            trimmed = trim_silence_pcm_max_pause(raw_pcm, sample_rate=sr, max_pause_sec=max_pause)
            lead_sec = 0.08 if is_slow_dread else 0.04
            beat_pause_sec = 0.36 if is_slow_dread else 0.25
            tail_extra_sec = 0.85 if is_last_beat else 0.0
            tts_audio_dur = max(0.35, len(trimmed) / float(sr))

            min_audio_slot = lead_sec + tts_audio_dur + beat_pause_sec + tail_extra_sec
            # Use measured speech length plus the requested 250 ms breath. Declared
            # placeholder durations must not stretch or truncate the audio timeline.
            actual_beat_dur = min_audio_slot

            frame_count = max(30, int(math.ceil(actual_beat_dur * fps)))
            target_samples = int(round(frame_count * sr / float(fps)))
            lead_pad = int(round(lead_sec * sr))
            clip = np.zeros(target_samples, dtype=np.float32)
            copy_len = min(len(trimmed), max(0, target_samples - lead_pad))
            if copy_len > 0:
                clip[lead_pad : lead_pad + copy_len] = trimmed[:copy_len]

            start_sec = round(cursor_frame / float(fps), 3)
            end_sec = round((cursor_frame + frame_count) / float(fps), 3)
            speech_start = start_sec + lead_pad / float(sr)
            speech_dur = max(0.35, copy_len / float(sr))
            speech_end = speech_start + speech_dur
            if end_sec < speech_end:
                extra_f = int(math.ceil((speech_end - end_sec) * fps)) + 1
                frame_count += extra_f
                new_t = int(round(frame_count * sr / float(fps)))
                if new_t > len(clip):
                    clip = np.pad(clip, (0, new_t - len(clip)))
                target_samples = new_t
                end_sec = round((cursor_frame + frame_count) / float(fps), 3)
            last_voice_end_sec = max(last_voice_end_sec, speech_end)

            b["startFrame"] = cursor_frame
            b["endFrame"] = cursor_frame + frame_count
            b["startSec"] = start_sec
            b["endSec"] = end_sec
            b["audioEndSec"] = round(speech_end, 3)
            b["durationSec"] = round(frame_count / float(fps), 3)
            b["speech"]["audioDurationSec"] = round(tts_audio_dur, 3)
            b["speech"]["actualDurationSec"] = round(tts_audio_dur + beat_pause_sec, 3)
            if is_last_beat:
                from backend.director_v7.schemas import compute_storyboard_speech_hash
                storyboard["audioSpeechHash"] = compute_storyboard_speech_hash(storyboard)
            b["bgmMood"] = beat_moods[idx] if idx < len(beat_moods) else "explainer_bright"
            b["speech"]["startSec"] = round(speech_start, 3)
            b["speech"]["endSec"] = round(speech_end, 3)

            is_dialogue = b["speech"]["mode"] == "dialogue" and bool(b["speech"].get("lipSyncTargetId"))
            spk_id = b["speech"].get("lipSyncTargetId") if is_dialogue else None
            b["rmsEnvelope"] = (
                compute_30fps_rms_envelope(clip, sr, fps, frame_count) if is_dialogue else [0.0] * frame_count
            )

            # Clean 2–4 word captions preserving original spelling & natural capitalization!
            chunks = build_v7_clean_subtitle_chunks(str(b["speech"].get("text") or ""), is_dialogue=is_dialogue)
            flat_words = [w for ch in chunks for w in ch]
            total_chars = sum(max(1, len(w)) for w in flat_words) or 1
            w_cursor = speech_start
            captions: List[Dict[str, Any]] = []
            for ci, ch in enumerate(chunks):
                for w in ch:
                    w_dur = speech_dur * (max(1, len(w)) / float(total_chars))
                    w_end = min(end_sec, w_cursor + w_dur)
                    captions.append(
                        {
                            "word": w,
                            "chunkIndex": ci,
                            "startSec": round(w_cursor, 3),
                            "endSec": round(w_end, 3),
                            "speakerId": spk_id,
                            "isDialogue": is_dialogue,
                        }
                    )
                    w_cursor = w_end
            b["captions"] = captions

            s0_s = int(round(cursor_frame * sr / float(fps)))
            s1_s = s0_s + target_samples
            zone = zones_by_id.get(b["zoneId"]) or {}
            ambience_spans.append((s0_s, s1_s, str(zone.get("ambienceBed") or "warm_hearth")))
            bgm_mood_spans.append((s0_s, s1_s, b["bgmMood"]))
            beat_meta_for_sfx.append((idx, captions, b))
            padded_clips.append(clip)
            cursor_frame += frame_count
            yield {
                "event": "progress",
                "stage": "timing",
                "percent": 40 + int(50 * (idx + 1) / max(1, len(beats))),
                "completedBeats": idx + 1,
                "totalBeats": len(beats),
                "message": f"Đã đo thời lượng và khóa timeline {idx + 1}/{len(beats)} beats...",
            }

        sb["totalFrames"] = cursor_frame
        sb["totalDurationSec"] = round(cursor_frame / float(fps), 3)
        sb["expectedVoiceEndSec"] = round(last_voice_end_sec, 3)
        sb["bgmPack"] = effective_bgm_pack
        sb["ttsEngineUsed"] = tts_engine_used
        sb["lockedNarratorVoice"] = locked_voice_used

        voice_mono = np.concatenate(padded_clips).astype(np.float32)
        total_samples = len(voice_mono)

        lib = get_sfx_library()
        amb_l, amb_r = lib.build_crossfaded_ambience_bus(ambience_spans, total_samples, crossfade_sec=0.4, base_gain=0.18)
        sfx_l = np.zeros(total_samples, dtype=np.float32)
        sfx_r = np.zeros(total_samples, dtype=np.float32)

        raw_sfx: List[Dict[str, Any]] = []
        for idx, captions, b in beat_meta_for_sfx:
            tw = [{"word": c["word"], "start": c["startSec"], "end": c["endSec"]} for c in captions]
            for cue in b.get("sfx") or []:
                if not isinstance(cue, dict):
                    continue
                sfx_name = str(cue.get("type") or cue.get("kind") or "whoosh_clean")
                fallback_off = (
                    float(cue["offsetSec"])
                    if cue.get("offsetSec") is not None
                    else float(cue.get("atNorm") or 0.1) * max(0.4, float(b["durationSec"]))
                )
                t_sec = find_trigger_word_time_sec(
                    trigger_word=cue.get("triggerWord"),
                    timed_words=tw,
                    scene_start_sec=b["startSec"],
                    speech_start_sec=b["speech"]["startSec"],
                    speech_dur_sec=max(0.4, b["durationSec"]),
                    fallback_offset_sec=fallback_off,
                )
                raw_sfx.append(
                    {
                        "beatIndex": idx,
                        "timeSec": t_sec,
                        "type": sfx_name,
                        "volume": float(cue.get("volume", 0.48)),
                        "pan": float(cue.get("pan", 0.0)),
                        "source": "speech",
                    }
                )

        approved_sfx, sfx_stats = apply_sfx_cooldown_and_density_guard(
            raw_sfx,
            genre=sb["genre"],
            bell_cooldown_sec=18.0,
            max_bells_per_video=2,
            min_global_gap_sec=5.0,
        )
        for ev in approved_sfx:
            s_idx = int(round(float(ev["timeSec"]) * sr))
            v7_pcm = synthesize_v7_physical_sfx_stereo(str(ev["type"]), sample_rate=sr)
            if v7_pcm is not None:
                n_s = min(len(v7_pcm), max(0, total_samples - s_idx))
                if n_s > 0 and s_idx >= 0:
                    vol = float(ev["volume"])
                    sfx_l[s_idx : s_idx + n_s] += v7_pcm[:n_s, 0] * vol
                    sfx_r[s_idx : s_idx + n_s] += v7_pcm[:n_s, 1] * vol
            else:
                lib.mix_cue_into_bus(sfx_l, sfx_r, s_idx, str(ev["type"]), volume=float(ev["volume"]), pan=float(ev["pan"]))

        # Shorts-Standard Voice-Priority BGM Auto-Ducking (-11 dB under active speech, lifting smoothly on pauses!)
        duck = np.ones(total_samples, dtype=np.float32)
        win = int(0.04 * sr)
        active_flags: List[bool] = []
        for i in range(0, total_samples, win):
            seg = voice_mono[i : i + win]
            is_active = len(seg) > 0 and float(np.sqrt(np.mean(seg * seg))) > 0.014
            active_flags.append(bool(is_active))
            if is_active:
                duck[i : i + win] = 0.28  # ~ -11.0 dB duck under voice
        smooth_len = max(16, int(0.14 * sr))
        kern = np.hanning(smooth_len).astype(np.float32)
        kern = kern / max(1e-6, float(np.sum(kern)))
        duck = await asyncio.to_thread(np.convolve, duck, kern, mode="same")
        duck = duck.astype(np.float32, copy=False)
        active_mask = np.repeat(np.asarray(active_flags, dtype=bool), win)[:total_samples]
        if len(active_mask) < total_samples:
            active_mask = np.pad(active_mask, (0, total_samples - len(active_mask)), constant_values=False)
        pause_mask = ~active_mask

        sfx_events_placed = 0
        for ev in approved_sfx:
            s_idx = int(round(float(ev["timeSec"]) * sr))
            if 0 <= s_idx < total_samples:
                sfx_events_placed += 1
        bgm_l, bgm_r, bgm_segments = build_multi_mood_bgm_track(
            beat_mood_spans=bgm_mood_spans,
            total_samples=total_samples,
            sample_rate=sr,
            crossfade_sec=1.2,
            base_db=-18.0,
            sfx_duck_db=-26.0,
            sfx_mix_mono=(sfx_l + sfx_r) * 0.5,
            tail_fade_sec=0.85,
        )
        def _rms_db(arr: np.ndarray) -> float:
            if arr.size == 0:
                return -99.0
            return round(float(20.0 * np.log10(max(1e-9, float(np.sqrt(np.mean(arr.astype(np.float64) ** 2)))))), 2)

        duck_active_mean = float(np.mean(duck[active_mask])) if np.any(active_mask) else 1.0
        duck_pause_mean = float(np.mean(duck[pause_mask])) if np.any(pause_mask) else 1.0
        bgm_ducked = bgm_l * duck
        ducking_metrics = {
            "voiceActiveRatio": round(float(np.mean(active_mask)), 4) if total_samples else 0.0,
            "duckGainDb": round(float(20.0 * np.log10(0.28)), 2),
            "duckEnvelopeMeanDuringVoice": round(duck_active_mean, 4),
            "duckEnvelopeMeanInPauses": round(duck_pause_mean, 4),
            "duckMeanDbDuringVoice": round(float(20.0 * np.log10(max(1e-6, duck_active_mean))), 2),
            "duckMeanDbInPauses": round(float(20.0 * np.log10(max(1e-6, duck_pause_mean))), 2),
            "duckDepthDb": round(float(20.0 * np.log10(max(1e-6, duck_active_mean) / max(1e-6, duck_pause_mean))), 2),
            "voiceRmsDbDuringVoice": _rms_db(voice_mono[active_mask]),
            "bgmDuckedRmsDbDuringVoice": _rms_db(bgm_ducked[active_mask]),
            "bgmToVoiceDbDuringVoice": round(_rms_db(bgm_ducked[active_mask]) - _rms_db(voice_mono[active_mask]), 2),
            "bgmUnduckedRmsDbDuringVoice": _rms_db(bgm_l[active_mask]),
            "sfxEventsPlaced": sfx_events_placed,
            "bgmSegmentsCount": len(bgm_segments),
        }
        mix_l = np.tanh((voice_mono * 1.06 + amb_l * (0.42 + 0.58 * duck) + bgm_l * duck + sfx_l * 0.62) * 0.90).astype(np.float32)
        mix_r = np.tanh((voice_mono * 1.06 + amb_r * (0.42 + 0.58 * duck) + bgm_r * duck + sfx_r * 0.62) * 0.90).astype(np.float32)

        interleaved = np.empty(total_samples * 2, dtype=np.float32)
        interleaved[0::2] = np.nan_to_num(mix_l, nan=0.0)
        interleaved[1::2] = np.nan_to_num(mix_r, nan=0.0)
        raw_tmp = os.path.join(tmp_dir, "mix_v7.f32")
        interleaved.tofile(raw_tmp)

        os.makedirs(os.path.dirname(os.path.abspath(output_m4a_path)), exist_ok=True)
        cmd = [
            "ffmpeg", "-y",
            "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", raw_tmp,
            "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=9,alimiter=limit=0.84:level=disabled:attack=5:release=50,aresample={sr}",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(sr),
            output_m4a_path,
        ]
        # Do not block FastAPI's event loop during AAC mastering; export-job heartbeat/status polling
        # must remain responsive while the FFmpeg subprocess runs.
        res = await _run_subprocess_without_blocking_event_loop(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=60,
        )
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg V7 mastering failed: {res.stderr.decode(errors='ignore')[-300:]}")

        # Measure real mastered file (EBU R128 true peak + sample peak) so every audio job
        # surfaces the true peak to the UI/QA instead of claiming -1.0 dBTP blindly.
        mastering_metrics: Dict[str, Any] = {}
        try:
            m_probe = await _run_subprocess_without_blocking_event_loop(
                ["ffmpeg", "-hide_banner", "-i", output_m4a_path, "-af", "ebur128=peak=true,volumedetect", "-f", "null", "-"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            log_txt = m_probe.stderr or ""
            m_i = re.search(r"Integrated loudness:\s*\n\s*I:\s*([-\d.]+)\s*LUFS", log_txt)
            m_tp = re.search(r"True peak:\s*\n\s*Peak:\s*([-\d.]+)\s*dBFS", log_txt)
            m_mx = re.search(r"max_volume:\s*([-\d.]+)\s*dB", log_txt)
            m_mn = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", log_txt)
            mastering_metrics = {
                "integratedLufs": float(m_i.group(1)) if m_i else None,
                "truePeakDb": float(m_tp.group(1)) if m_tp else None,
                "maxVolumeDb": float(m_mx.group(1)) if m_mx else None,
                "meanVolumeDb": float(m_mn.group(1)) if m_mn else None,
                "masteringFilter": f"loudnorm(I={target_lufs},TP=-1.5,LRA=9)+alimiter(limit=0.84,level=disabled)",
            }
            if mastering_metrics.get("truePeakDb") is None:
                logger.warning("Không đo được true peak cho %s (ffmpeg rc=%s)", output_m4a_path, m_probe.returncode)
        except Exception as probe_exc:
            logger.warning("Không đo được EBU R128/true peak cho %s: %s", output_m4a_path, probe_exc)
            mastering_metrics = {"error": f"{type(probe_exc).__name__}: {probe_exc}"}
            warnings.append(f"Không đo được true peak audio: {type(probe_exc).__name__}")

    yield {
        "event": "complete",
        "stage": "done",
        "percent": 100,
        "completedBeats": len(beats),
        "totalBeats": len(beats),
        "durationSec": sb["totalDurationSec"],
        "ttsEngineUsed": tts_engine_used,
        "ttsFallbackReason": tts_fallback_reason,
        "warnings": warnings,
        "shotVariety": variety_report,
        "message": (
            f"V7 Audio sẵn sàng ({len(beats)} beats · {sb['totalDurationSec']:.1f}s · CẢNH BÁO fallback {locked_voice_used})"
            if tts_engine_used != "edge_tts_neural"
            else f"V7 Audio sẵn sàng ({len(beats)} beats · {sb['totalDurationSec']:.1f}s)"
        ),
        "storyboard": sb,
        "audio_meta": {
            "output_path": output_m4a_path,
            "duration_seconds": sb["totalDurationSec"],
            "expected_voice_end_sec": sb["expectedVoiceEndSec"],
            "total_frames": sb["totalFrames"],
            "tts_engine_used": tts_engine_used,
            "tts_fallback_reason": tts_fallback_reason,
            "locked_narrator_voice": locked_voice_used,
            "dialogue_voices_used": dialogue_voices_used,
            "bgm_segments": bgm_segments,
            "sfx_guard_stats": sfx_stats,
            "sfx_events_placed": sfx_events_placed,
            "ducking": ducking_metrics,
            "mastering": mastering_metrics,
            "shot_variety_report": variety_report,
            "warnings": warnings,
        },
    }
