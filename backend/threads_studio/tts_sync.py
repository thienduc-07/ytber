"""Dual-Engine TTS Synthesizer (ElevenLabs v3 + Edge-TTS Expressive) with CapCut Post-Processing."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import platform
import random
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import numpy as np

from .audio_postprocess import (
    SAMPLE_RATE,
    measure_wav_ms,
    postprocess_tts_audio,
    read_stereo_f32,
    write_stereo_wav,
)
from .paths import CACHE_DIR, TTS_PREVIEW_DIR, ensure_threads_directories
from .schemas import ElevenVoiceInfo, TTSEngineConfig, ThreadsItem, WordTiming

TTS_CACHE_DIR = CACHE_DIR / "tts"

# Mapping inline [tag] -> localized Edge-TTS rate/pitch deltas
_TAG_PROSODY_DELTAS: Dict[str, Tuple[int, int]] = {
    "shouting": (+12, +6),
    "screaming": (+14, +8),
    "excited": (+9, +4),
    "energetic": (+8, +3),
    "explaining": (+0, +0),
    "raised": (+6, +5),
    "annoyed": (+5, -2),
    "scolding": (+9, -3),
    "sigh": (-10, -4),
    "whisper": (-8, -5),
    "happy": (+6, +3),
    "sad": (-9, -4),
    "shock": (+9, +6),
    "relief": (-4, +1),
    "chuckles": (+7, +4),
}

_STABILITY_VALUES: Dict[str, float] = {
    "creative": 0.0,
    "natural": 0.5,
    "robust": 1.0,
}

_ELONGATION_VOWELS = set("aeiouyáàảãạăắằẳẵặâấầẩẫậéèẻẽẹêếềểễệíìỉĩịóòỏõọôốồổỗộơớờởỡợúùủũụưứừửữựýỳỷỹỵ")


def strip_audio_tags(text: str) -> str:
    """Remove all `[tag]` emotion tags cleanly before Edge-TTS or visible subtitles."""
    cleaned = re.sub(r"\[[a-zA-Z_]{2,24}\]\s*", "", str(text or ""))
    return re.sub(r"\s+", " ", cleaned).strip()


def collapse_elongated_vietnamese(text: str) -> str:
    """Normalize intentional ElevenLabs elongation (`quáaa` -> `quá`, `nhấnnnn` -> `nhấn`) for Edge-TTS."""
    import unicodedata

    def _base_char(ch: str) -> str:
        nfd = unicodedata.normalize("NFD", ch.lower())
        return nfd[0] if nfd else ch.lower()

    s = str(text or "")
    # Pass 1: Collapse runs of 3+ identical characters (`nhấnnnn` -> `nhấn`, `Trờiii` -> `Trời`)
    s = re.sub(r"([A-Za-zÀ-ỹà-ỹ])\1{2,}", r"\1", s)
    # Pass 2: Collapse accented Vietnamese vowel + 2+ trailing copies of its base ASCII vowel (`quáaa` -> `quá`)
    out: List[str] = []
    i = 0
    while i < len(s):
        ch = s[i]
        base = _base_char(ch)
        if ch.isalpha() and i + 2 < len(s) and s[i + 1].lower() == base and s[i + 2].lower() == base:
            out.append(ch)
            i += 1
            while i < len(s) and s[i].lower() == base:
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def parse_edge_tts_tagged_segments(
    text: str,
    base_rate: str = "+3%",
    base_pitch: str = "+0Hz",
) -> List[Dict[str, str]]:
    """
    Split text by `[tag]` blocks into clean untagged segments paired with modulated rate/pitch.
    Ensures `[tag]` is NEVER spoken out loud by Edge-TTS while conveying expressive pacing.
    """
    def _parse_pct(s: str) -> int:
        try:
            return int(str(s).replace("%", "").strip())
        except Exception:
            return 0

    def _parse_hz(s: str) -> int:
        try:
            return int(str(s).replace("Hz", "").strip())
        except Exception:
            return 0

    b_rate = _parse_pct(base_rate)
    b_pitch = _parse_hz(base_pitch)

    parts = re.split(r"(\[[a-zA-Z_]{2,24}\])", str(text or ""))
    cur_tag = ""
    segments: List[Dict[str, str]] = []
    for part in parts:
        part_s = part.strip()
        if not part_s:
            continue
        m = re.match(r"^\[([a-zA-Z_]{2,24})\]$", part_s)
        if m:
            cur_tag = m.group(1).lower()
            continue
        clean_seg = collapse_elongated_vietnamese(strip_audio_tags(part_s))
        if not clean_seg:
            continue
        dr, dp = _TAG_PROSODY_DELTAS.get(cur_tag, (0, 0))
        r_val = max(-25, min(35, b_rate + dr))
        p_val = max(-15, min(15, b_pitch + dp))
        segments.append(
            {
                "text": clean_seg,
                "tag": cur_tag,
                "rate": f"{r_val:+d}%",
                "pitch": f"{p_val:+d}Hz",
            }
        )
    if not segments:
        fallback = collapse_elongated_vietnamese(strip_audio_tags(text)) or "Bình luận."
        segments.append({"text": fallback, "tag": "", "rate": f"{b_rate:+d}%", "pitch": f"{b_pitch:+d}Hz"})
    return segments


def prepare_tts_input_text(text: str, provider: str) -> str:
    """
    Prepare exact payload sent to TTS provider:
      - `elevenlabs_v3`: KEEP `[tag]` and elongated emphasis untouched!
      - `edge_tts_expressive`: STRIP `[tag]` and collapse elongated letters so Edge-TTS reads cleanly!
    """
    if provider == "elevenlabs_v3":
        return str(text or "").strip() or "Bình luận."
    return collapse_elongated_vietnamese(strip_audio_tags(text)) or "Bình luận."


def measure_audio_duration_ms(audio_path: Path) -> int:
    """Measure exact audio duration in milliseconds via ffprobe, with mutagen/wave fallbacks."""
    if not audio_path.is_file():
        return 0
    ms = measure_wav_ms(audio_path)
    if ms > 0:
        return ms
    try:
        import mutagen

        mf = mutagen.File(str(audio_path))
        if mf is not None and mf.info is not None and mf.info.length > 0.01:
            return int(round(float(mf.info.length) * 1000.0))
    except Exception:
        pass
    return 0


def _decode_to_stereo_wav(src_path: Path, out_wav: Path, sr: int = SAMPLE_RATE) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not src_path.is_file():
        return False
    res = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src_path),
            "-ar",
            str(sr),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
        timeout=20,
    )
    return res.returncode == 0 and out_wav.is_file() and out_wav.stat().st_size > 128


def _synthesize_fallback_cadence_wav(text: str, out_wav: Path, sr: int = SAMPLE_RATE) -> Tuple[int, List[WordTiming]]:
    clean = strip_audio_tags(text)
    words = [w for w in re.split(r"\s+", clean) if w] or ["tin", "nhắn"]
    timings: List[WordTiming] = []
    chunks: List[np.ndarray] = [np.zeros(int(0.06 * sr), dtype=np.float32)]
    cursor_ms = 60

    for idx, w in enumerate(words):
        dur_ms = max(180, min(420, 120 + len(w) * 48))
        n = int(dur_ms * sr / 1000.0)
        t = np.linspace(0.0, dur_ms / 1000.0, n, endpoint=False)
        base_f = 195.0 + (idx % 4) * 18.0
        env = np.sin(np.pi * np.linspace(0.0, 1.0, n)) ** 0.7
        tone = 0.12 * (np.sin(2.0 * np.pi * base_f * t) + 0.35 * np.sin(2.0 * np.pi * base_f * 2.0 * t)) * env
        chunks.append(tone.astype(np.float32))
        timings.append(WordTiming(word=w, startMs=cursor_ms, endMs=cursor_ms + dur_ms))
        cursor_ms += dur_ms
        chunks.append(np.zeros(int(0.035 * sr), dtype=np.float32))
        cursor_ms += 35

    chunks.append(np.zeros(int(0.08 * sr), dtype=np.float32))
    mono = np.concatenate(chunks)
    pcm = np.stack([mono, mono], axis=-1)
    write_stereo_wav(out_wav, pcm, sr=sr)
    return int(round(len(mono) * 1000.0 / sr)), timings


def _fill_proportional_word_timings(text: str, duration_ms: int) -> List[WordTiming]:
    clean = strip_audio_tags(text)
    words = [w for w in re.split(r"\s+", clean) if w]
    if not words or duration_ms <= 0:
        return []
    weights = [max(1, len(re.sub(r"[^0-9A-Za-zÀ-ỹ]", "", w)) or 1) for w in words]
    total_w = float(sum(weights))
    start_pad = min(40, int(duration_ms * 0.03))
    usable = max(80, duration_ms - start_pad * 2)
    cursor = float(start_pad)
    out: List[WordTiming] = []
    for w, wt in zip(words, weights):
        span = usable * (wt / total_w)
        s_ms = int(round(cursor))
        e_ms = int(round(cursor + span))
        out.append(WordTiming(word=w, startMs=s_ms, endMs=max(s_ms + 35, e_ms)))
        cursor += span
    return out


async def _edge_tts_synthesize_single(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    out_mp3: Path,
) -> Tuple[bool, List[WordTiming]]:
    """Synthesize a single clean text block with Edge-TTS + WordBoundary capture."""
    import edge_tts

    for attempt in range(3):
        if attempt > 0:
            await asyncio.sleep(0.35 * attempt + random.uniform(0.05, 0.2))
        try:
            kwargs: Dict[str, Any] = {"boundary": "WordBoundary"}
            if rate and rate != "+0%":
                kwargs["rate"] = rate
            if pitch and pitch != "+0Hz":
                kwargs["pitch"] = pitch

            comm = edge_tts.Communicate(text=text, voice=voice, **kwargs)
            audio_buf = bytearray()
            boundaries: List[WordTiming] = []

            async def _collect():
                async for ch in comm.stream():
                    ctype = ch.get("type")
                    if ctype == "audio":
                        audio_buf.extend(ch["data"])
                    elif ctype in ("WordBoundary", "SentenceBoundary"):
                        w_txt = str(ch.get("text") or "").strip()
                        if w_txt:
                            s_ms = int(round(float(ch.get("offset") or 0) / 10_000.0))
                            d_ms = max(40, int(round(float(ch.get("duration") or 0) / 10_000.0)))
                            boundaries.append(WordTiming(word=w_txt, startMs=s_ms, endMs=s_ms + d_ms))

            await asyncio.wait_for(_collect(), timeout=22.0)
            if len(audio_buf) >= 512:
                out_mp3.write_bytes(bytes(audio_buf))
                return True, boundaries
        except Exception:
            continue
    return False, []


def _parse_eleven_alignment_words(
    full_text: str,
    alignment: Dict[str, Any],
) -> List[WordTiming]:
    """Convert ElevenLabs character-level alignment into WordTiming while skipping `[tag]` markers."""
    chars = alignment.get("characters") or []
    starts = alignment.get("character_start_times_seconds") or []
    ends = alignment.get("character_end_times_seconds") or []
    if not chars or len(chars) != len(starts) or len(chars) != len(ends):
        return []

    words: List[WordTiming] = []
    cur_word: List[str] = []
    w_start_ms: Optional[int] = None
    w_end_ms: int = 0
    in_tag = False

    for ch, s_sec, e_sec in zip(chars, starts, ends):
        if ch == "[":
            if cur_word and w_start_ms is not None:
                words.append(WordTiming(word="".join(cur_word), startMs=w_start_ms, endMs=max(w_start_ms + 30, w_end_ms)))
                cur_word = []
                w_start_ms = None
            in_tag = True
            continue
        if ch == "]":
            in_tag = False
            continue
        if in_tag:
            continue
        if ch.isspace():
            if cur_word and w_start_ms is not None:
                words.append(WordTiming(word="".join(cur_word), startMs=w_start_ms, endMs=max(w_start_ms + 30, w_end_ms)))
                cur_word = []
                w_start_ms = None
        else:
            ms_s = int(round(float(s_sec) * 1000.0))
            ms_e = int(round(float(e_sec) * 1000.0))
            if w_start_ms is None:
                w_start_ms = ms_s
            cur_word.append(ch)
            w_end_ms = max(w_end_ms, ms_e)

    if cur_word and w_start_ms is not None:
        words.append(WordTiming(word="".join(cur_word), startMs=w_start_ms, endMs=max(w_start_ms + 30, w_end_ms)))
    return words


async def fetch_elevenlabs_voices(
    api_key: str,
    base_url: str = "https://api.elevenlabs.io",
) -> List[ElevenVoiceInfo]:
    """Fetch voices dynamically from ElevenLabs or custom proxy (e.g., GenMax) `/v1/voices`."""
    clean_base = (base_url or "https://api.elevenlabs.io").strip().rstrip("/")
    headers = {"xi-api-key": api_key.strip(), "Accept": "application/json"}
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{clean_base}/v1/voices", headers=headers)
        if resp.status_code != 200:
            raise RuntimeError(f"ElevenLabs API trả mã {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        voices_raw = data.get("voices") or []
        out: List[ElevenVoiceInfo] = []
        for v in voices_raw:
            vid = str(v.get("voice_id") or "").strip()
            if not vid:
                continue
            labels = {str(k): str(val) for k, val in (v.get("labels") or {}).items()}
            out.append(
                ElevenVoiceInfo(
                    voiceId=vid,
                    name=str(v.get("name") or vid),
                    category=str(v.get("category") or "custom"),
                    labels=labels,
                    previewUrl=v.get("preview_url"),
                )
            )
        return out


async def _elevenlabs_synthesize(
    text_with_tags: str,
    voice_id: str,
    cfg: TTSEngineConfig,
    out_audio: Path,
) -> Tuple[bool, List[WordTiming]]:
    """Call ElevenLabs v3 (or custom proxy baseUrl) keeping inline `[tag]` & speed=1.0."""
    api_key = (cfg.elevenApiKey or os.getenv("ELEVENLABS_API_KEY") or "").strip()
    if not api_key:
        return False, []
    if not voice_id or voice_id.endswith("Neural"):
        return False, []

    base = (cfg.elevenBaseUrl or "https://api.elevenlabs.io").strip().rstrip("/")
    stability = _STABILITY_VALUES.get(cfg.stabilityMode, 0.0)
    payload: Dict[str, Any] = {
        "text": text_with_tags,
        "model_id": cfg.elevenModelId or "eleven_v3",
        "voice_settings": {
            "stability": stability,
            "similarity_boost": 0.78,
            "speed": 1.0,
        },
    }
    headers = {"xi-api-key": api_key, "Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=35.0) as client:
            # 1. Try `/with-timestamps` first for exact subtitle alignment
            resp = await client.post(
                f"{base}/v1/text-to-speech/{voice_id}/with-timestamps",
                headers=headers,
                json=payload,
            )
            if resp.status_code == 200:
                ct = resp.headers.get("content-type", "")
                if "application/json" in ct:
                    j = resp.json()
                    b64 = j.get("audio_base64")
                    if b64:
                        out_audio.write_bytes(base64.b64decode(b64))
                        align = j.get("alignment") or j.get("normalized_alignment") or {}
                        wt = _parse_eleven_alignment_words(text_with_tags, align)
                        return True, wt
                elif len(resp.content) > 512:
                    out_audio.write_bytes(resp.content)
                    return True, []

            # 2. Fallback to standard `/v1/text-to-speech/{voice_id}` MP3 stream
            resp2 = await client.post(
                f"{base}/v1/text-to-speech/{voice_id}",
                headers={**headers, "Accept": "audio/mpeg"},
                json=payload,
            )
            if resp2.status_code == 200 and len(resp2.content) > 512:
                out_audio.write_bytes(resp2.content)
                return True, []
    except Exception:
        pass
    return False, []


def _pick_eleven_voice_id(item: ThreadsItem, cfg: TTSEngineConfig, item_index: int = 0) -> str:
    if item.voiceProfile.voiceId and not item.voiceProfile.voiceId.endswith("Neural"):
        return item.voiceProfile.voiceId
    male_pool = [v.strip() for v in (getattr(cfg, "maleVoiceIds", None) or []) if v and v.strip()]
    if not male_pool and cfg.maleVoiceId and cfg.maleVoiceId.strip():
        male_pool = [cfg.maleVoiceId.strip()]
    female_pool = [v.strip() for v in (getattr(cfg, "femaleVoiceIds", None) or []) if v and v.strip()]
    if not female_pool and cfg.femaleVoiceId and cfg.femaleVoiceId.strip():
        female_pool = [cfg.femaleVoiceId.strip()]

    if item.gender == "male":
        if male_pool:
            return male_pool[item_index % len(male_pool)]
        if female_pool:
            return female_pool[item_index % len(female_pool)]
        default_males = ["ErXwobaYiN019PkySvjV", "TxGEqnHWrfWFTfGW9XjX", "VR6AewLTigWG4xSOukaG"]
        return default_males[item_index % len(default_males)]

    if female_pool:
        return female_pool[item_index % len(female_pool)]
    if male_pool:
        return male_pool[item_index % len(male_pool)]
    default_females = ["21m00Tcm4TlvDq8ikWAM", "EXAVITQu4vr4xnSDxMaL", "MF3mGyEYCl7XYWbV9V6O"]
    return default_females[item_index % len(default_females)]


async def synthesize_item_tts(
    item: ThreadsItem,
    work_dir: Path,
    item_index: int,
    sample_rate: int = SAMPLE_RATE,
    tts_config: Optional[TTSEngineConfig] = None,
) -> Tuple[Path, int, str]:
    """
    Synthesize Dual-Engine TTS (ElevenLabs v3 keeping `[tag]` OR Edge-TTS stripping `[tag]`
    with multi-segment expressive prosody) -> apply CapCut post-processing (`smart_trim_silence`,
    pitch-preserving `atempo`, manual trim/cutRanges, and exact `wordTimings` remapping).
    """
    ensure_threads_directories()
    TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    cfg = tts_config or TTSEngineConfig()
    raw_tts_text = (item.ttsText or item.displayText or "").strip() or "Bình luận."
    vp = item.voiceProfile

    cuts_sig = json.dumps(item.cutRanges or [])
    vp_persona = getattr(vp, "personaId", "custom") or "custom"
    vp_eq = getattr(vp, "eqPreset", "neutral") or "neutral"
    vp_pf = float(getattr(vp, "pitchFactor", 1.0) or 1.0)
    el_vid = _pick_eleven_voice_id(item, cfg, item_index=item_index) if cfg.provider == "elevenlabs_v3" else ""
    sig = hashlib.sha1(
        f"{raw_tts_text}|{cfg.provider}|{vp.voiceId}|{vp.rate}|{vp.pitch}|{vp_persona}|{vp_eq}|{vp_pf:.3f}|{el_vid}|{cfg.elevenModelId}|{cfg.stabilityMode}|{cfg.postSpeed:.3f}|{cfg.smartTrimSilence}|{item.trimStartMs}|{item.trimEndMs}|{cuts_sig}|{sample_rate}".encode(
            "utf-8"
        )
    ).hexdigest()[:18]

    cached_final_wav = TTS_CACHE_DIR / f"tts_v2_{sig}.wav"
    cached_meta = TTS_CACHE_DIR / f"tts_v2_{sig}.json"

    if cached_final_wav.is_file() and cached_meta.is_file():
        try:
            meta = json.loads(cached_meta.read_text(encoding="utf-8"))
            dur_ms = int(meta.get("durationMs") or measure_audio_duration_ms(cached_final_wav))
            if dur_ms > 80:
                timings = [WordTiming(**wt) for wt in (meta.get("wordTimings") or [])]
                item.audioDurationMs = dur_ms
                item.wordTimings = timings or _fill_proportional_word_timings(raw_tts_text, dur_ms)
                item.waveformPeaks = list(meta.get("waveformPeaks") or [])
                return cached_final_wav, dur_ms, str(meta.get("engine") or cfg.provider)
        except Exception:
            pass

    raw_wav = work_dir / f"raw_{item_index:02d}_{sig}.wav"
    raw_timings: List[WordTiming] = []
    engine_used = cfg.provider
    synth_ok = False

    # 1A. ElevenLabs v3 path (keeps `[tag]` and elongated vowels intact)
    if cfg.provider == "elevenlabs_v3":
        el_mp3 = work_dir / f"el_{item_index:02d}_{sig}.mp3"
        el_text = prepare_tts_input_text(raw_tts_text, "elevenlabs_v3")
        ok_el, el_wt = await _elevenlabs_synthesize(el_text, el_vid, cfg, el_mp3)
        if ok_el and _decode_to_stereo_wav(el_mp3, raw_wav, sr=sample_rate):
            synth_ok = True
            dur_raw = measure_audio_duration_ms(raw_wav)
            raw_timings = el_wt if len(el_wt) >= 1 else _fill_proportional_word_timings(raw_tts_text, dur_raw)
            engine_used = "elevenlabs_v3"

    # 1B. Edge-TTS Expressive path (strips ALL `[tag]`, collapses vowel elongation, modulates segment rate/pitch)
    if not synth_ok:
        tagged_segs = parse_edge_tts_tagged_segments(raw_tts_text, base_rate=vp.rate, base_pitch=vp.pitch)
        seg_pcms: List[np.ndarray] = []
        acc_timings: List[WordTiming] = []
        cursor_ms = 0
        all_segs_ok = True

        for s_idx, seg in enumerate(tagged_segs):
            seg_mp3 = work_dir / f"edge_{item_index:02d}_{s_idx}_{sig}.mp3"
            seg_wav = work_dir / f"edge_{item_index:02d}_{s_idx}_{sig}.wav"
            ok_s, boundaries = await _edge_tts_synthesize_single(
                text=seg["text"],
                voice=vp.voiceId if vp.voiceId.endswith("Neural") else "vi-VN-HoaiMyNeural",
                rate=seg["rate"],
                pitch=seg["pitch"],
                out_mp3=seg_mp3,
            )
            if not ok_s or not _decode_to_stereo_wav(seg_mp3, seg_wav, sr=sample_rate):
                all_segs_ok = False
                break
            pcm_s, sr_s = read_stereo_f32(seg_wav)
            seg_dur_ms = int(round(len(pcm_s) * 1000.0 / sr_s))
            seg_pcms.append(pcm_s)
            local_wt = boundaries if len(boundaries) >= 1 else _fill_proportional_word_timings(seg["text"], seg_dur_ms)
            for wt in local_wt:
                acc_timings.append(
                    WordTiming(word=wt.word, startMs=cursor_ms + wt.startMs, endMs=cursor_ms + wt.endMs)
                )
            cursor_ms += seg_dur_ms
            if s_idx < len(tagged_segs) - 1:
                pause = np.zeros((int(0.08 * sample_rate), 2), dtype=np.float32)
                seg_pcms.append(pause)
                cursor_ms += 80

        if all_segs_ok and seg_pcms:
            combined = np.concatenate(seg_pcms, axis=0)
            write_stereo_wav(raw_wav, combined, sr=sample_rate)
            raw_timings = acc_timings
            engine_used = "edge_tts_expressive"
            synth_ok = True

    # 1C. Offline fallbacks (macOS `say` Linh or synthetic cadence for CI)
    if not synth_ok:
        clean_fallback_text = prepare_tts_input_text(raw_tts_text, "edge_tts_expressive")
        mac_say_ok = False
        if platform.system() == "Darwin" and shutil.which("say") and not os.getenv("THREADS_DISABLE_MAC_SAY"):
            aiff_tmp = work_dir / f"say_{item_index:02d}_{sig}.aiff"
            try:
                res = subprocess.run(
                    ["say", "-v", "Linh", "-o", str(aiff_tmp), clean_fallback_text],
                    capture_output=True,
                    timeout=18,
                )
                if res.returncode == 0 and _decode_to_stereo_wav(aiff_tmp, raw_wav, sr=sample_rate):
                    mac_say_ok = True
            except Exception:
                mac_say_ok = False
        if mac_say_ok:
            engine_used = "macos_say_offline_fallback"
            raw_timings = _fill_proportional_word_timings(clean_fallback_text, measure_audio_duration_ms(raw_wav))
        else:
            engine_used = "synthetic_offline_fallback"
            dur_syn, raw_timings = _synthesize_fallback_cadence_wav(clean_fallback_text, raw_wav, sr=sample_rate)

    # 2. CapCut Post-Processing (smart silence trim + pitch-preserving atempo speed + manual trim/cutRanges + persona EQ/formant)
    final_ms, final_timings, peaks = postprocess_tts_audio(
        raw_wav=raw_wav,
        final_wav=cached_final_wav,
        word_timings=raw_timings,
        smart_trim=cfg.smartTrimSilence,
        post_speed=cfg.postSpeed,
        trim_start_ms=item.trimStartMs,
        trim_end_ms=item.trimEndMs,
        cut_ranges=item.cutRanges,
        eq_preset=vp_eq,
        pitch_factor=vp_pf,
        work_dir=work_dir,
    )

    if not final_timings:
        final_timings = _fill_proportional_word_timings(raw_tts_text, final_ms)

    item.audioDurationMs = final_ms
    item.wordTimings = final_timings
    item.waveformPeaks = peaks

    try:
        cached_meta.write_text(
            json.dumps(
                {
                    "durationMs": final_ms,
                    "engine": engine_used,
                    "wordTimings": [wt.model_dump() for wt in final_timings],
                    "waveformPeaks": peaks,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except Exception:
        pass

    return cached_final_wav, final_ms, engine_used


async def synthesize_all_items(
    items: List[ThreadsItem],
    work_dir: Path,
    sample_rate: int = SAMPLE_RATE,
    on_progress=None,
    tts_config: Optional[TTSEngineConfig] = None,
) -> Tuple[List[Tuple[ThreadsItem, Path, int]], Dict[str, Any]]:
    results: List[Tuple[ThreadsItem, Path, int]] = []
    engines: List[str] = []
    enabled_items = [it for it in items if it.enabled]

    for idx, item in enumerate(enabled_items):
        wav_path, dur_ms, eng = await synthesize_item_tts(
            item=item,
            work_dir=work_dir,
            item_index=idx,
            sample_rate=sample_rate,
            tts_config=tts_config,
        )
        results.append((item, wav_path, dur_ms))
        engines.append(eng)
        if on_progress is not None:
            on_progress(idx + 1, len(enabled_items))
        if idx < len(enabled_items) - 1:
            await asyncio.sleep(0.12)

    meta = {
        "enginesUsed": sorted(set(engines)),
        "edgeTtsCount": sum(1 for e in engines if e.startswith("edge_tts")),
        "elevenLabsCount": sum(1 for e in engines if e.startswith("elevenlabs")),
        "totalItems": len(enabled_items),
    }
    return results, meta
