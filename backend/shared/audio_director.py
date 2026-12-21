"""
Shared Multi-Mood BGM, Clean SFX & Pre-Export MP4 QA Gate (`backend/shared/audio_director.py`).

Used across BOTH 2.5D Story Studio (`director_v2.py`) and Threads Reader Studio (`threads_studio/renderer.py`):
  1. 5 Clean Royalty-Free Multi-Mood BGMs (`explainer_bright`, `reflective_piano`, `comedy_playful`,
     `drama_tension`, `horror_ambient`) with smooth 1.2s equal-power crossfade transitions between story acts.
  2. Genre-safe SFX softening so non-horror stories never trigger jarring horror violin stings or harsh scrapes.
  3. Per-beat energy rate modulation (`normal`, `excited` +6%, `reflective` -6%).
  4. Mandatory Pre-Export MP4 QA Gate (`run_mp4_qa_gate`) verifying `ffprobe` A/V sync drift <= 0.35s,
     zero final-sentence cutoff (`video_dur >= expected_voice_end_sec`), and `volumedetect max_volume > -35dB`.
"""

from __future__ import annotations

import json
import logging
import math
import re
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

logger = logging.getLogger(__name__)

VALID_BGM_MOODS = (
    "explainer_bright",
    "reflective_piano",
    "comedy_playful",
    "drama_tension",
    "horror_ambient",
    "none",
)

VALID_BGM_PACKS = (
    "auto_story",
    "explainer_bright",
    "reflective_piano",
    "comedy_playful",
    "drama_tension",
    "horror_ambient",
    "none",
)

VALID_BEAT_ENERGIES = ("normal", "excited", "reflective")

_HARSH_HORROR_SFX_PREFIXES = (
    "horror_violin",
    "ice_scrape",
    "metal_tear",
    "scream",
    "jumpscare",
    "screech",
)

_CLEAN_SFX_ALIASES: Dict[str, str] = {
    "pop_soft": "pop_soft",
    "whoosh_clean": "whoosh_clean",
    "paper_flip": "paper_flip",
    "wood_impact": "wood_tap",
    "wood_tap": "wood_tap",
    "stamp_thud": "stamp_thud",
    "cash_chime": "cash_chime",
    "crowd_gasp_soft": "crowd_gasp_soft",
    "chime_bright": "chime_bright",
    "crowd_murmur": "city_traffic_distant",
    "drama_boom_soft": "reveal_sub_hit",
}

_BELL_FAMILY_SFX = frozenset({
    "brass_bell_triple",
    "chime_bright",
    "bell",
    "clock_chime_midnight",
})

_SOFT_ROTATION_SFX = ("pop_soft", "whoosh_clean", "paper_flip", "wood_tap")

EVERYDAY_NEUTRAL_SFX = (
    "pop_soft",
    "whoosh_clean",
    "paper_flip",
    "stamp_thud",
    "cash_chime",
    "wood_tap",
    "crowd_gasp_soft",
)


def is_bell_family_sfx(cue_type: str) -> bool:
    low = str(cue_type or "").strip().lower()
    if low in _BELL_FAMILY_SFX:
        return True
    if "brass_bell" in low or low == "bell" or low.endswith("_bell") or "chime_bright" in low:
        return True
    return False


def synthesize_everyday_sfx_stereo(name: str, sample_rate: int = 48000) -> Optional[np.ndarray]:
    """
    V4.1 Clean Everyday Neutral SFX & Softened Bell Synthesizer (48kHz stereo float32):
      - `pop_soft`: gentle warm wooden/bubble pop (0.14s)
      - `whoosh_clean`: silky filtered air swoosh (0.28s)
      - `paper_flip`: crisp light page turn flutter (0.22s)
      - `stamp_thud`: muted rubber stamp thud (0.19s)
      - `cash_chime`: quick bright coin/register ping (0.34s)
      - `wood_tap`: crisp subtle woodblock tap (0.12s)
      - `crowd_gasp_soft`: airy soft chorus intake breath (0.38s)
      - `brass_bell_triple` / `chime_bright` / `bell`: crisp, bright, SHORT non-piercing chime (<=0.62s)
    """
    key = str(name or "").strip().lower()
    sr = float(sample_rate)
    rng = np.random.default_rng(abs(hash(key)) % (2**32 - 1) or 1337)

    if key == "pop_soft":
        n = int(0.14 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        f = 240.0 + 380.0 * np.exp(-t * 42.0)
        phase = 2.0 * math.pi * np.cumsum(f) / sr
        env = np.minimum(1.0, t / 0.006) * np.exp(-t * 32.0)
        sig = (0.55 * np.sin(phase) * env).astype(np.float32)
        return np.stack([sig, sig * 0.96], axis=-1)

    if key == "whoosh_clean":
        n = int(0.28 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        noise = rng.standard_normal(n).astype(np.float32)
        # Smooth low-pass moving average for airy silk whoosh (zero harsh hiss)
        k = max(5, int(0.0012 * sr))
        filt = np.convolve(noise, np.ones(k, dtype=np.float32) / k, mode="same")
        env = np.sin(math.pi * (t / 0.28)) ** 1.6
        pan_l = np.linspace(0.85, 0.45, n, dtype=np.float32)
        pan_r = np.linspace(0.45, 0.85, n, dtype=np.float32)
        return np.stack([(filt * env * pan_l * 0.42), (filt * env * pan_r * 0.42)], axis=-1).astype(np.float32)

    if key == "paper_flip":
        n = int(0.22 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        noise = rng.standard_normal(n).astype(np.float32)
        # Band-shaping: diff minus smoothed gives crisp light paper rustle
        k1 = max(3, int(0.0005 * sr))
        k2 = max(9, int(0.0025 * sr))
        bp = np.convolve(noise, np.ones(k1) / k1, mode="same") - np.convolve(noise, np.ones(k2) / k2, mode="same")
        env = (np.exp(-((t - 0.045) / 0.025) ** 2) + 0.65 * np.exp(-((t - 0.125) / 0.032) ** 2)).astype(np.float32)
        sig = (bp * env * 0.48).astype(np.float32)
        return np.stack([sig, sig * 0.92], axis=-1)

    if key == "stamp_thud":
        n = int(0.19 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        f = 135.0 * np.exp(-t * 14.0) + 52.0
        phase = 2.0 * math.pi * np.cumsum(f) / sr
        thump = np.sin(phase) * np.exp(-t * 24.0)
        tap = rng.standard_normal(n).astype(np.float32) * np.exp(-t * 65.0) * 0.15
        sig = ((0.62 * thump + tap) * np.minimum(1.0, t / 0.004)).astype(np.float32)
        return np.stack([sig, sig], axis=-1)

    if key == "wood_tap":
        n = int(0.12 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        env = np.minimum(1.0, t / 0.002) * np.exp(-t * 48.0)
        sig = ((0.65 * np.sin(2.0 * math.pi * 620.0 * t) + 0.25 * np.sin(2.0 * math.pi * 1245.0 * t)) * env * 0.55).astype(np.float32)
        return np.stack([sig, sig * 0.95], axis=-1)

    if key == "cash_chime":
        n = int(0.34 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        env1 = np.minimum(1.0, t / 0.004) * np.exp(-t * 11.5)
        t2 = np.maximum(0.0, t - 0.065)
        env2 = (t >= 0.065).astype(np.float32) * np.minimum(1.0, t2 / 0.004) * np.exp(-t2 * 10.5)
        c1 = (0.55 * np.sin(2.0 * math.pi * 1318.5 * t) + 0.22 * np.sin(2.0 * math.pi * 2637.0 * t)) * env1
        c2 = (0.55 * np.sin(2.0 * math.pi * 1760.0 * t2) + 0.22 * np.sin(2.0 * math.pi * 3520.0 * t2)) * env2
        sig = ((c1 + c2) * 0.42).astype(np.float32)
        return np.stack([sig, sig * 0.94], axis=-1)

    if key == "crowd_gasp_soft":
        n = int(0.38 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        noise = rng.standard_normal(n).astype(np.float32)
        k = max(5, int(0.0014 * sr))
        airy = np.convolve(noise, np.ones(k, dtype=np.float32) / k, mode="same")
        formant = (0.35 * np.sin(2.0 * math.pi * 520.0 * t) + 0.25 * np.sin(2.0 * math.pi * 880.0 * t)) * 0.22
        env = np.minimum(1.0, t / 0.05) * np.exp(-np.maximum(0.0, t - 0.08) * 9.5)
        sig = ((airy * 0.45 + formant) * env * 0.46).astype(np.float32)
        return np.stack([sig * 0.95, sig], axis=-1)

    if key in ("brass_bell_triple", "chime_bright", "bell"):
        # V4.1 Softened crisp short bell (<= 0.62s decay, pleasant warm harmonic roll-off — NEVER shrill!)
        n = int(0.62 * sr)
        t = np.arange(n, dtype=np.float32) / sr
        env = np.minimum(1.0, t / 0.005) * np.exp(-t * 7.8)
        f0 = 1046.5 if key == "chime_bright" else 880.0
        sig = (
            0.66 * np.sin(2.0 * math.pi * f0 * t)
            + 0.22 * np.sin(2.0 * math.pi * (f0 * 2.0) * t) * np.exp(-t * 4.5)
            + 0.08 * np.sin(2.0 * math.pi * (f0 * 3.0) * t) * np.exp(-t * 10.0)
        ) * env * 0.44
        sig_f = sig.astype(np.float32)
        return np.stack([sig_f, sig_f * 0.96], axis=-1)

    return None


def apply_sfx_cooldown_and_density_guard(
    beat_sfx_schedule: Sequence[Dict[str, Any]],
    genre: str = "explainer_general",
    bell_cooldown_sec: float = 18.0,
    max_bells_per_video: int = 2,
    min_global_gap_sec: float = 5.0,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    V4.1 Engine-Level SFX Cooldown & Variety Guard:
      1. Bell-family cues (`brass_bell_triple`, `chime_bright`, `bell`):
           - Enforce >= 18.0s cooldown between bell plays AND max 2 bells per entire video.
           - Always soften bell volume <= 0.35 relative to -14 LUFS voice.
           - Excess bells rotate cleanly into soft neutral SFX (`pop_soft`, `whoosh_clean`,
             `paper_flip`, `wood_tap`) at 0.30–0.40 volume, OR are dropped if the preceding beat
             already played an SFX!
      2. Global SFX Density Cap:
           - Normal beats fire at most 1 SFX per beat (never stacking speech + overlay SFX).
           - Enforce >= 5.0s minimum spacing between consecutive SFX events across the video so
             narration & Multi-Mood BGM can breathe naturally.
    Input items: `{"beatIndex": int, "timeSec": float, "type": str, "volume": float, "pan": float, "source": "speech"|"overlay"}`.
    """
    ordered = sorted(
        beat_sfx_schedule,
        key=lambda ev: (int(ev.get("beatIndex", 0)), float(ev.get("timeSec", 0.0)), 0 if ev.get("source") != "overlay" else 1),
    )

    accepted: List[Dict[str, Any]] = []
    bell_count = 0
    last_bell_sec = -1e9
    last_sfx_sec = -1e9
    last_sfx_beat_idx = -999
    beats_with_sfx: set[int] = set()
    soft_rot_idx = 0
    replaced_count = 0
    dropped_count = 0

    for ev in ordered:
        b_idx = int(ev.get("beatIndex", 0))
        t_sec = max(0.0, float(ev.get("timeSec", 0.0)))
        raw_type = str(ev.get("type") or "").strip()
        if not raw_type:
            continue

        # Never layer overlay SFX onto a beat that already has a primary SFX!
        if b_idx in beats_with_sfx:
            dropped_count += 1
            continue

        safe_type, safe_vol = sanitize_sfx_cue_for_genre(raw_type, genre, float(ev.get("volume", 0.52)))
        pan = max(-1.0, min(1.0, float(ev.get("pan", 0.0))))

        if is_bell_family_sfx(safe_type):
            bell_allowed = (bell_count < max_bells_per_video) and ((t_sec - last_bell_sec) >= bell_cooldown_sec)
            if bell_allowed and (t_sec - last_sfx_sec) >= min_global_gap_sec:
                bell_count += 1
                last_bell_sec = t_sec
                last_sfx_sec = t_sec
                last_sfx_beat_idx = b_idx
                beats_with_sfx.add(b_idx)
                accepted.append(
                    {
                        **ev,
                        "beatIndex": b_idx,
                        "timeSec": round(t_sec, 3),
                        "type": safe_type,
                        "volume": round(min(safe_vol, 0.35), 3),
                        "pan": pan,
                        "replacedFromBell": False,
                    }
                )
            else:
                # Bell blocked by cooldown or 2-bell cap!
                # Drop if previous beat already had an SFX OR if within global 5s density window!
                if (b_idx == last_sfx_beat_idx + 1) or ((t_sec - last_sfx_sec) < min_global_gap_sec):
                    dropped_count += 1
                    continue
                rep = _SOFT_ROTATION_SFX[soft_rot_idx % len(_SOFT_ROTATION_SFX)]
                soft_rot_idx += 1
                replaced_count += 1
                last_sfx_sec = t_sec
                last_sfx_beat_idx = b_idx
                beats_with_sfx.add(b_idx)
                accepted.append(
                    {
                        **ev,
                        "beatIndex": b_idx,
                        "timeSec": round(t_sec, 3),
                        "type": rep,
                        "volume": round(min(0.40, max(0.30, safe_vol * 0.65)), 3),
                        "pan": pan,
                        "replacedFromBell": True,
                    }
                )
        else:
            # Global density cap for normal SFX (>= 5.0s spacing)
            if (t_sec - last_sfx_sec) < min_global_gap_sec:
                dropped_count += 1
                continue
            last_sfx_sec = t_sec
            last_sfx_beat_idx = b_idx
            beats_with_sfx.add(b_idx)
            accepted.append(
                {
                    **ev,
                    "beatIndex": b_idx,
                    "timeSec": round(t_sec, 3),
                    "type": safe_type,
                    "volume": round(min(safe_vol, 0.56), 3),
                    "pan": pan,
                    "replacedFromBell": False,
                }
            )

    stats = {
        "inputCount": len(ordered),
        "acceptedCount": len(accepted),
        "bellCount": bell_count,
        "replacedCount": replaced_count,
        "droppedCount": dropped_count,
    }
    return accepted, stats


# V4.5 Semantic Vietnamese Subtitle Chunker (NEVER splits compound phrases & NEVER forces mid-sentence Capitalization!)
_VN_LOCKED_COMPOUND_PAIRS = frozenset({
    "thu mua", "siêu lừa", "tiền cọc", "tháp eiffel", "sắt vụn", "đồng nát",
    "nhà nước", "công an", "bác sĩ", "khách hàng", "ông trùm", "cảnh sát",
    "phóng viên", "bàn thờ", "đèn dầu", "giao thông", "cao tốc", "học sinh",
    "nhân viên", "chính phủ", "đất nước", "con người", "thành phố", "triều đình",
    "chiến thắng", "lịch sử", "vũ trụ", "đại dương", "bệnh viện", "sân ga",
    "quảng trường", "cà phê", "tiền mặt", "hợp đồng", "chữ ký", "bí mật",
    "sự thật", "câu chuyện", "bài học", "thế giới", "tài xế", "bà lão",
    "nạn nhân", "thương gia", "nhà báo", "luật sư", "thẩm phán", "hoàng đế",
    "quân lính", "người dân", "trung tâm", "tòa nhà", "công ty", "văn phòng",
    "lỗ đen", "tàu ngầm", "biển báo", "đồng hồ", "trà đá", "vỉa hè",
})


def _strip_punct_lower(word: str) -> str:
    return re.sub(r"^[^\wÀ-ỹĐđ]+|[^\wÀ-ỹĐđ]+$", "", (word or "").strip()).lower()


def format_natural_vietnamese_subtitle_word(raw_word: str) -> str:
    """
    V4.1/V4.5 Natural Vietnamese Subtitle Casing:
      - NEVER calls `.capitalize()` on mid-sentence chunks!
      - Preserves exact original capitalization (sentence starts, proper nouns like Eiffel / Paris / Minh).
      - Only calms shouting ALL-CAPS tokens (>3 uppercase chars without digits/acronyms like AI/VN/HCM).
    """
    clean = (raw_word or "").strip()
    if not clean:
        return ""
    alpha_only = re.sub(r"[^A-Za-zÀ-ỹĐđ]", "", clean)
    if len(alpha_only) > 4 and alpha_only == alpha_only.upper() and alpha_only != alpha_only.lower():
        return clean.lower()
    return clean


def split_vietnamese_semantic_chunks(
    words: Sequence[str],
    min_words: int = 3,
    max_words: int = 5,
) -> List[List[str]]:
    """
    V4.5 Semantic Vietnamese Subtitle Chunker:
      - Splits strictly along punctuation boundaries (`,` `.` `;` `:` `!` `?`) first.
      - Targets 3–5 words per chunk while NEVER splitting locked Vietnamese compound phrases
        (e.g. `thu mua`, `siêu lừa`, `tiền cọc`, `tháp Eiffel`).
      - Preserves natural Vietnamese casing verbatim (ZERO mid-sentence forced capitalization!).
    """
    tokens = [format_natural_vietnamese_subtitle_word(w) for w in words if str(w or "").strip()]
    if not tokens:
        return []

    chunks: List[List[str]] = []
    cur: List[str] = []
    n = len(tokens)
    i = 0

    while i < n:
        w = tokens[i]
        cur.append(w)
        ends_clause = bool(re.search(r"[,.;:!?—–]$", w))
        rem = n - (i + 1)

        if ends_clause and len(cur) >= 2:
            chunks.append(cur)
            cur = []
            i += 1
            continue

        if len(cur) >= max_words:
            chunks.append(cur)
            cur = []
            i += 1
            continue

        if len(cur) >= min_words and rem > 0:
            # Check if breaking right after `w` would split a locked Vietnamese compound phrase!
            pair = f"{_strip_punct_lower(w)} {_strip_punct_lower(tokens[i + 1])}"
            if pair in _VN_LOCKED_COMPOUND_PAIRS and len(cur) < max_words:
                i += 1
                continue
            # Avoid leaving a tiny 1-word orphan at the very end if we can absorb it cleanly
            if rem == 1 and len(cur) + 1 <= max_words:
                i += 1
                continue
            # Prefer 4 words when remaining words split cleanly
            if len(cur) >= 4:
                chunks.append(cur)
                cur = []
        i += 1

    if cur:
        # Merge single dangling word back if previous chunk has room and didn't end a sentence
        if (
            len(cur) == 1
            and chunks
            and len(chunks[-1]) < max_words
            and not re.search(r"[.!?]$", chunks[-1][-1])
        ):
            chunks[-1].extend(cur)
        else:
            chunks.append(cur)

    return chunks


def format_dialogue_subtitle_chunks(
    words: Sequence[str],
    is_dialogue: bool = True,
    include_outer_quotes: bool = True,
) -> List[List[str]]:
    """
    V5 Clean Dialogue Subtitle Formatter:
      Splits dialogue into 3–5 word semantic chunks, strips stray inner quotes, and ONLY places
      opening `“` on the very first word of chunk 0 and closing `”` on the very last word of
      the final chunk — NEVER repeating `“...”` around every 3-word chunk!
    """
    cleaned_words = [
        re.sub(r'^["“”«»]+|["“”«»]+$', "", str(w or "").strip())
        for w in words
        if str(w or "").strip()
    ]
    cleaned_words = [w for w in cleaned_words if w]
    chunks = split_vietnamese_semantic_chunks(cleaned_words, min_words=3, max_words=5)
    if not chunks or not is_dialogue or not include_outer_quotes:
        return chunks
    out = [list(c) for c in chunks]
    out[0][0] = f"“{out[0][0]}"
    out[-1][-1] = f"{out[-1][-1]}”"
    return out


def resolve_beat_tts_rate(pacing_mode: str, energy: Optional[str] = None) -> str:
    """Computes clean Edge-TTS rate string incorporating beat `energy` (`excited` +6%, `reflective` -6%)."""
    base = -8 if pacing_mode == "slow_dread" else (6 if pacing_mode == "fast_viral" else 2)
    eng = str(energy or "normal").strip().lower()
    if eng == "excited":
        base += 6
    elif eng == "reflective":
        base -= 6
    clamped = max(-18, min(18, int(base)))
    return f"+{clamped}%" if clamped >= 0 else f"{clamped}%"


def sanitize_sfx_cue_for_genre(
    cue_type: str,
    genre: str,
    volume: float = 0.62,
) -> Tuple[str, float]:
    """
    Tone-safe SFX filter:
      - Maps clean V4 SFX names cleanly to verified library cues or clean procedural tones.
      - When `genre != "horror_folklore"`, replaces jarring horror violin stings / metal scrapes
        with smooth, balanced dramatic hits so historical/explainer videos never sound like slasher horror!
    """
    raw = str(cue_type or "whoosh_soft_air").strip()
    low = raw.lower()
    is_horror = "horror" in str(genre or "").lower()

    if not is_horror and any(low.startswith(pref) or pref in low for pref in _HARSH_HORROR_SFX_PREFIXES):
        return "reveal_sub_hit", min(float(volume), 0.42)

    if low in _CLEAN_SFX_ALIASES:
        # Keep gentle clean levels
        mapped = _CLEAN_SFX_ALIASES[low]
        clean_vol = min(
            float(volume),
            0.35 if is_bell_family_sfx(mapped) else (0.44 if low in ("pop_soft", "whoosh_clean", "paper_flip", "wood_tap") else 0.52),
        )
        return mapped, clean_vol

    if is_bell_family_sfx(low):
        return raw, min(float(volume), 0.35)

    return raw, max(0.05, min(0.92, float(volume)))


def resolve_beat_bgm_moods(
    beats: Sequence[Dict[str, Any]],
    genre: str = "explainer_general",
    bgm_pack: str = "auto_story",
) -> List[str]:
    """
    Determines the BGM mood for every beat:
      - `bgm_pack == "none"` -> silent BGM across all beats.
      - Explicit `beat["bgmMood"]` ALWAYS respected (unless `bgm_pack == "none"`).
      - `bgm_pack == "auto_story"`:
          * Horror genre -> `horror_ambient`
          * General/History/Explainer/Comedy -> first ~78% beats `explainer_bright` (or `comedy_playful`),
            final ~22% reflective/closing beats smoothly switch to `reflective_piano`!
    """
    n = len(beats)
    if n == 0:
        return []
    pack = str(bgm_pack or "auto_story").strip().lower()
    if pack == "none":
        return ["none"] * n

    g_low = str(genre or "").lower()
    is_horror = "horror" in g_low
    is_comedy = any(k in g_low for k in ("comedy", "funny", "threads", "humor", "daily"))

    default_opening = (
        "horror_ambient"
        if is_horror
        else ("comedy_playful" if is_comedy else "explainer_bright")
    )
    split_idx = max(1, int(math.floor(n * 0.78))) if n >= 4 else n

    moods: List[str] = []
    for i, b in enumerate(beats):
        explicit = str(b.get("bgmMood") or "").strip().lower()
        if explicit in VALID_BGM_MOODS and explicit != "":
            moods.append(explicit)
            continue

        if pack != "auto_story" and pack in VALID_BGM_MOODS:
            moods.append(pack)
            continue

        # Auto multi-act story curve: lively opening -> reflective piano ending!
        if not is_horror and i >= split_idx:
            moods.append("reflective_piano")
        else:
            # Also switch to reflective_piano if beat explicitly marked reflective
            if not is_horror and str(b.get("energy") or "").lower() == "reflective" and i >= n // 2:
                moods.append("reflective_piano")
            else:
                moods.append(default_opening)
    return moods


def _midi_to_hz(midi_note: float) -> float:
    return 440.0 * (2.0 ** ((midi_note - 69.0) / 12.0))


def _synthesize_procedural_mood_stereo(
    mood: str,
    num_samples: int,
    sample_rate: int = 48000,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Synthesizes clean, warm, copyright-free musical underscores per mood:
      - `explainer_bright`: warm pizzicato/marimba arpeggio + gentle plucked bass (C - G - Am - F).
      - `reflective_piano`: warm felt-piano chords (Cadd9 - Am7 - Fmaj7 - G6) with slow soft decay.
      - `comedy_playful`: bouncy staccato marimba + warm Rhodes bounce.
      - `drama_tension`: warm cello/low-string minor ostinato (Am - F - Dm - E7sus4).
      - `horror_ambient`: subtle deep sub drone + airy wind shimmer (zero shrill buzz).
    """
    if num_samples <= 0 or mood == "none":
        z = np.zeros(max(0, num_samples), dtype=np.float32)
        return z, z.copy()

    sr = float(sample_rate)
    t = np.arange(num_samples, dtype=np.float32) / sr
    left = np.zeros(num_samples, dtype=np.float32)
    right = np.zeros(num_samples, dtype=np.float32)

    def _add_plucked_note(start_s: float, dur_s: float, midi: float, amp: float, pan: float = 0.0, warm: bool = False) -> None:
        i0 = int(start_s * sr)
        if i0 >= num_samples:
            return
        i1 = min(num_samples, i0 + int(dur_s * sr))
        n_len = i1 - i0
        if n_len <= 8:
            return
        lt = np.arange(n_len, dtype=np.float32) / sr
        hz = _midi_to_hz(midi)
        att = np.minimum(1.0, lt / (0.032 if warm else 0.012))
        dec = np.exp(-lt * (1.8 if warm else 5.2))
        env = att * dec
        if warm:
            # Felt piano timbre: fundamental + gentle 2nd + soft 3rd harmonic
            sig = (
                0.76 * np.sin(2.0 * math.pi * hz * lt)
                + 0.18 * np.sin(2.0 * math.pi * hz * 2.0 * lt)
                + 0.06 * np.sin(2.0 * math.pi * hz * 3.0 * lt) * np.exp(-lt * 4.0)
            )
        else:
            # Marimba / pizzicato wooden tone: clean fundamental + subtle 4th harmonic transient
            sig = (
                0.84 * np.sin(2.0 * math.pi * hz * lt)
                + 0.14 * np.sin(2.0 * math.pi * hz * 2.0 * lt) * np.exp(-lt * 7.5)
                + 0.05 * np.sin(2.0 * math.pi * hz * 4.0 * lt) * np.exp(-lt * 16.0)
            )
        wave = (sig * env * amp).astype(np.float32)
        gl = math.sqrt(0.5 * (1.0 - max(-0.8, min(0.8, pan))))
        gr = math.sqrt(0.5 * (1.0 + max(-0.8, min(0.8, pan))))
        left[i0:i1] += wave * gl
        right[i0:i1] += wave * gr

    dur_total = num_samples / sr

    if mood == "explainer_bright":
        # 112 BPM uplifting pizzicato/marimba progression: C -> G -> Am -> F
        step = 60.0 / 112.0 / 2.0  # eighth note (~0.268s)
        chords = [
            (48, [60, 64, 67, 72, 67, 64, 67, 72]),
            (43, [59, 62, 67, 71, 67, 62, 67, 71]),
            (45, [60, 64, 69, 72, 69, 64, 69, 72]),
            (41, [60, 65, 69, 72, 69, 65, 69, 72]),
        ]
        bar_idx = 0
        cur_t = 0.0
        while cur_t < dur_total:
            bass, arp = chords[bar_idx % len(chords)]
            _add_plucked_note(cur_t, step * 4.0, bass, 0.24, pan=-0.1, warm=True)
            _add_plucked_note(cur_t + step * 4.0, step * 4.0, bass + 7, 0.18, pan=0.1, warm=True)
            for k, note in enumerate(arp):
                pan = -0.28 if k % 2 == 0 else 0.28
                _add_plucked_note(cur_t + k * step, step * 1.45, note, 0.19 if k % 2 == 0 else 0.14, pan=pan, warm=False)
            cur_t += len(arp) * step
            bar_idx += 1

    elif mood == "reflective_piano":
        # Warm tender felt-piano arpeggiated chords (~68 BPM) for storytelling endings
        bar_dur = 2.65
        chords = [
            [48, 55, 60, 62, 64, 67],  # Cadd9
            [45, 52, 57, 60, 64, 67],  # Am7
            [41, 48, 53, 57, 60, 64],  # Fmaj7
            [43, 50, 55, 59, 62, 64],  # G6
        ]
        bar_idx = 0
        cur_t = 0.0
        while cur_t < dur_total:
            notes = chords[bar_idx % len(chords)]
            for k, midi in enumerate(notes):
                offset = k * 0.28
                pan = -0.25 + 0.1 * k
                _add_plucked_note(cur_t + offset, bar_dur * 1.15, midi, 0.17 if k == 0 else 0.125, pan=pan, warm=True)
            cur_t += bar_dur
            bar_idx += 1

    elif mood == "comedy_playful":
        # 124 BPM playful bouncy marimba & walking bass
        step = 60.0 / 124.0 / 2.0
        pattern = [
            (48, 64), (55, 67), (52, 72), (55, 67),
            (53, 69), (57, 72), (55, 71), (50, 67),
        ]
        cur_t = 0.0
        idx = 0
        while cur_t < dur_total:
            b_n, m_n = pattern[idx % len(pattern)]
            _add_plucked_note(cur_t, step * 1.6, b_n, 0.22, pan=-0.18, warm=False)
            _add_plucked_note(cur_t + step * 0.5, step * 1.1, m_n, 0.18, pan=0.25, warm=False)
            cur_t += step * 2.0
            idx += 1

    elif mood == "drama_tension":
        # Warm low cello ostinato + gentle minor harmonic pad (never harsh/shrill)
        bar_dur = 2.0
        roots = [45, 41, 38, 40]  # A2 -> F2 -> D2 -> E2
        cur_t = 0.0
        b_i = 0
        while cur_t < dur_total:
            rt = roots[b_i % len(roots)]
            for pulse in range(4):
                _add_plucked_note(cur_t + pulse * 0.5, 0.85, rt, 0.20 if pulse == 0 else 0.14, pan=-0.12, warm=True)
            _add_plucked_note(cur_t + 0.12, 1.9, rt + 15, 0.11, pan=0.22, warm=True)
            cur_t += bar_dur
            b_i += 1

    else:
        # `horror_ambient`: gentle warm low drone + subtle airy shimmer
        f1, f2 = 55.0, 82.41
        env = np.minimum(1.0, t / 0.8) * np.minimum(1.0, np.maximum(0.0, (dur_total - t) / 0.8))
        pad_l = (0.16 * np.sin(2.0 * math.pi * f1 * t) + 0.08 * np.sin(2.0 * math.pi * f2 * t + 0.4)) * env
        pad_r = (0.16 * np.sin(2.0 * math.pi * (f1 * 1.003) * t) + 0.08 * np.sin(2.0 * math.pi * (f2 * 0.997) * t)) * env
        left += pad_l.astype(np.float32)
        right += pad_r.astype(np.float32)

    # Gentle normalization to clean consistent headroom (~0.65 peak) before target dB scaling
    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    scale = 0.65 / peak
    return (left * scale).astype(np.float32), (right * scale).astype(np.float32)


def _try_load_bgm_asset_stereo(mood: str, num_samples: int, sample_rate: int) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """Checks optional user-provided `assets/bgm/<mood>.(wav|mp3|m4a)` before procedural fallback."""
    root = Path(__file__).resolve().parents[2]
    for folder in (root / "assets" / "bgm", root / "backend" / "assets" / "bgm"):
        for ext in (".wav", ".mp3", ".m4a"):
            cand = folder / f"{mood}{ext}"
            if cand.is_file() and shutil.which("ffmpeg"):
                try:
                    cmd = [
                        "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(cand),
                        "-t", f"{num_samples / float(sample_rate) + 0.25:.3f}",
                        "-f", "f32le", "-ar", str(sample_rate), "-ac", "2", "pipe:1",
                    ]
                    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15)
                    if res.returncode == 0 and len(res.stdout) >= 16:
                        raw = np.frombuffer(res.stdout, dtype=np.float32)
                        l = raw[0::2][:num_samples]
                        r = raw[1::2][:num_samples]
                        if len(l) < num_samples:
                            l = np.pad(l, (0, num_samples - len(l)))
                            r = np.pad(r, (0, num_samples - len(r)))
                        peak = max(float(np.max(np.abs(l))), float(np.max(np.abs(r))), 1e-6)
                        sc = 0.65 / peak
                        return (l * sc).astype(np.float32), (r * sc).astype(np.float32)
                except Exception:
                    return None
    return None


def build_multi_mood_bgm_track(
    beat_mood_spans: Sequence[Tuple[int, int, str]],
    total_samples: int,
    sample_rate: int = 48000,
    crossfade_sec: float = 1.2,
    base_db: float = -21.0,
    sfx_duck_db: float = -28.0,
    sfx_mix_mono: Optional[np.ndarray] = None,
    tail_fade_sec: float = 0.72,
) -> Tuple[np.ndarray, np.ndarray, List[Dict[str, Any]]]:
    """
    Builds a seamless stereo Multi-Mood BGM bus with 1.2s equal-power crossfades between mood acts:
      - Mixes cleanly at `base_db` (-21 dB) relative to voice peak.
      - Dynamically ducks smoothly down to `sfx_duck_db` (-28 dB) when strong SFX hit.
      - Smooth fade-out at the end (`tail_fade_sec`).
      - Returns `(bgm_l, bgm_r, bgm_segments_meta)`.
    """
    out_l = np.zeros(total_samples, dtype=np.float32)
    out_r = np.zeros(total_samples, dtype=np.float32)
    if total_samples <= 0 or not beat_mood_spans:
        return out_l, out_r, []

    # Merge contiguous identical-mood spans into act segments
    merged: List[List[Any]] = []
    for s0, s1, mood in beat_mood_spans:
        m = str(mood or "none").strip().lower()
        c0 = max(0, min(total_samples, int(s0)))
        c1 = max(c0, min(total_samples, int(s1)))
        if merged and merged[-1][2] == m:
            merged[-1][1] = max(merged[-1][1], c1)
        else:
            merged.append([c0, c1, m])

    xfade_samp = int(round(max(0.1, crossfade_sec) * sample_rate))
    segments_meta: List[Dict[str, Any]] = []

    for idx, (s0, s1, mood) in enumerate(merged):
        segments_meta.append(
            {
                "mood": mood,
                "startSec": round(s0 / float(sample_rate), 3),
                "endSec": round(s1 / float(sample_rate), 3),
            }
        )
        if mood == "none" or s1 <= s0:
            continue

        # Extend boundaries by half-crossfade so adjacent moods overlap smoothly for 1.2s!
        half_x = xfade_samp // 2
        ext_start = max(0, s0 - half_x) if idx > 0 else s0
        ext_end = min(total_samples, s1 + half_x) if idx < len(merged) - 1 else s1
        seg_len = ext_end - ext_start
        if seg_len <= 0:
            continue

        loaded = _try_load_bgm_asset_stereo(mood, seg_len, sample_rate)
        seg_l, seg_r = loaded if loaded is not None else _synthesize_procedural_mood_stereo(mood, seg_len, sample_rate)

        env = np.ones(seg_len, dtype=np.float32)
        if idx > 0:
            fi = min(xfade_samp, seg_len)
            if fi > 1:
                env[:fi] = np.sin(np.linspace(0.0, math.pi * 0.5, fi, dtype=np.float32))
        else:
            fi = min(int(0.25 * sample_rate), seg_len)
            if fi > 1:
                env[:fi] = np.linspace(0.0, 1.0, fi, dtype=np.float32)

        if idx < len(merged) - 1:
            fo = min(xfade_samp, seg_len)
            if fo > 1:
                env[-fo:] *= np.cos(np.linspace(0.0, math.pi * 0.5, fo, dtype=np.float32))

        out_l[ext_start:ext_end] += seg_l * env
        out_r[ext_start:ext_end] += seg_r * env

    # Scale to clean -21 dB nominal level + smooth SFX transient ducking down to -28 dB
    base_gain = float(10.0 ** (base_db / 20.0))
    sfx_gain = float(10.0 ** (sfx_duck_db / 20.0))
    gain_env = np.full(total_samples, base_gain, dtype=np.float32)

    if sfx_mix_mono is not None and len(sfx_mix_mono) >= total_samples:
        win = max(64, int(0.04 * sample_rate))
        for i in range(0, total_samples, win):
            chunk = sfx_mix_mono[i : min(total_samples, i + win)]
            if len(chunk) > 0 and float(np.sqrt(np.mean(chunk * chunk))) > 0.06:
                gain_env[i : min(total_samples, i + win)] = sfx_gain
        k_len = max(16, int(0.12 * sample_rate))
        kern = np.ones(k_len, dtype=np.float32) / float(k_len)
        gain_env = np.convolve(gain_env, kern, mode="same").astype(np.float32)

    # Smooth tail fade-out covering the final `tail_fade_sec`
    fade_len = min(total_samples, int(round(max(0.15, tail_fade_sec) * sample_rate)))
    if fade_len > 1:
        gain_env[-fade_len:] *= np.linspace(1.0, 0.0, fade_len, dtype=np.float32)

    return (out_l * gain_env).astype(np.float32), (out_r * gain_env).astype(np.float32), segments_meta


def run_mp4_qa_gate(
    mp4_path: str | Path,
    expected_voice_end_sec: Optional[float] = None,
    max_drift_sec: float = 0.35,
    min_max_db: float = -35.0,
    max_peak_db: float = -0.9,
) -> Dict[str, Any]:
    """
    Mandatory Pre-Export MP4 QA Gate (shared by 2.5D Story Studio & Threads Reader Studio):
      1. Probes video stream duration & audio stream duration via `ffprobe`.
      2. Checks `abs(video_duration - audio_duration) <= max_drift_sec` (default 0.35s).
      3. Checks `video_duration >= expected_voice_end_sec` (zero final-sentence cutoff!).
      4. Runs `ffmpeg ebur128=peak=true,volumedetect` to confirm audible audio AND
         a broadcast-safe true peak / sample peak (default ceiling `-0.9 dBFS`; target ~`-1.5 dBFS`).
    """
    path = Path(mp4_path)
    errors: List[str] = []
    out: Dict[str, Any] = {
        "passed": False,
        "hasVideoStream": False,
        "hasAudioStream": False,
        "videoDurationSec": 0.0,
        "audioDurationSec": 0.0,
        "driftSec": 0.0,
        "expectedVoiceEndSec": round(float(expected_voice_end_sec), 3) if expected_voice_end_sec is not None else None,
        "maxVolumeDb": -99.0,
        "meanVolumeDb": -99.0,
        "truePeakDb": None,
        "integratedLufs": None,
        "maxPeakLimitDb": round(float(max_peak_db), 2),
        "errors": errors,
        "summary": "",
    }

    if not path.is_file() or path.stat().st_size < 1024:
        errors.append("Tệp MP4 không tồn tại hoặc quá nhỏ.")
        out["summary"] = "; ".join(errors)
        return out

    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    if not ffprobe or not ffmpeg:
        errors.append("Thiếu ffprobe hoặc ffmpeg để chạy QA Gate.")
        out["summary"] = "; ".join(errors)
        return out

    # 1. Stream duration inspection via ffprobe
    try:
        pr = subprocess.run(
            [
                ffprobe,
                "-v", "error",
                "-print_format", "json",
                "-show_streams",
                "-show_format",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if pr.returncode != 0 or not pr.stdout.strip():
            errors.append(f"ffprobe thất bại: {pr.stderr.strip()[:160]}")
        else:
            info = json.loads(pr.stdout)
            fmt_dur = float((info.get("format") or {}).get("duration") or 0.0)
            v_dur = 0.0
            a_dur = 0.0
            for st in info.get("streams") or []:
                ctype = st.get("codec_type")
                s_dur = float(st.get("duration") or 0.0)
                if ctype == "video":
                    out["hasVideoStream"] = True
                    v_dur = max(v_dur, s_dur or fmt_dur)
                elif ctype == "audio":
                    out["hasAudioStream"] = True
                    a_dur = max(a_dur, s_dur or fmt_dur)
            out["videoDurationSec"] = round(v_dur, 3)
            out["audioDurationSec"] = round(a_dur, 3)
            out["driftSec"] = round(abs(v_dur - a_dur), 3)
            if not out["hasVideoStream"]:
                errors.append("Không tìm thấy video stream trong MP4.")
            if not out["hasAudioStream"]:
                errors.append("Không tìm thấy audio stream trong MP4.")
            if out["hasVideoStream"] and out["hasAudioStream"] and out["driftSec"] > max_drift_sec:
                errors.append(
                    f"Lệch thời lượng hình/tiếng ({out['driftSec']:.2f}s > {max_drift_sec:.2f}s): "
                    f"video={v_dur:.2f}s, audio={a_dur:.2f}s."
                )
            if expected_voice_end_sec is not None and v_dur < float(expected_voice_end_sec) - 0.05:
                errors.append(
                    f"Video ngắn hơn điểm kết thúc lời thoại ({v_dur:.2f}s < {float(expected_voice_end_sec):.2f}s) — nguy cơ cắt cụt câu cuối!"
                )
    except Exception as exc:
        errors.append(f"Lỗi ffprobe QA: {exc}")

    # 2. Audibility + true-peak inspection via one ffmpeg ebur128+volumedetect pass
    if out["hasAudioStream"]:
        try:
            vr = subprocess.run(
                [ffmpeg, "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true,volumedetect", "-f", "null", "-"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            stderr_txt = vr.stderr or ""
            m_max = re.search(r"max_volume:\s*([-\d.]+)\s*dB", stderr_txt)
            m_mean = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", stderr_txt)
            m_tp = re.search(r"True peak:\s*\n\s*Peak:\s*([-\d.]+)\s*dBFS", stderr_txt)
            m_i = re.search(r"Integrated loudness:\s*\n\s*I:\s*([-\d.]+)\s*LUFS", stderr_txt)
            if m_max:
                out["maxVolumeDb"] = round(float(m_max.group(1)), 2)
            if m_mean:
                out["meanVolumeDb"] = round(float(m_mean.group(1)), 2)
            if m_tp:
                out["truePeakDb"] = round(float(m_tp.group(1)), 2)
            if m_i:
                out["integratedLufs"] = round(float(m_i.group(1)), 2)
            if out["maxVolumeDb"] <= min_max_db:
                errors.append(f"Âm thanh quá nhỏ hoặc câm (max_volume={out['maxVolumeDb']} dB <= {min_max_db} dB).")
            peak_values = [v for v in (out.get("maxVolumeDb"), out.get("truePeakDb")) if v is not None and float(v) > -90.0]
            measured_peak = max(peak_values) if peak_values else None
            if measured_peak is not None and measured_peak > max_peak_db:
                errors.append(
                    f"Đỉnh âm thanh vượt ngưỡng an toàn (true_peak={out.get('truePeakDb')} dBFS, "
                    f"max_volume={out.get('maxVolumeDb')} dB > {max_peak_db} dBFS)."
                )
            if not m_tp:
                logger.warning("QA Gate: không đọc được true peak từ ffmpeg ebur128 cho %s (rc=%s)", path.name, vr.returncode)
        except Exception as exc:
            errors.append(f"Lỗi volumedetect/true-peak QA: {exc}")

    out["passed"] = len(errors) == 0
    out["summary"] = (
        f"Thời lượng khớp 100% ({out['videoDurationSec']:.2f}s · drift {out['driftSec']:.2f}s) · Không cắt cụt · "
        f"Audio OK (max {out['maxVolumeDb']} dB · true peak {out['truePeakDb']} dBFS · I {out['integratedLufs']} LUFS)"
        if out["passed"]
        else "; ".join(errors)
    )
    return out


@lru_cache(maxsize=4)
def _probe_videotoolbox_available() -> bool:
    """
    Probes macOS Apple Silicon / VideoToolbox hardware H.264 encoder ONCE with a tiny
    2-frame synthetic encode so we never break a live rawvideo pipe if hardware access is unavailable.
    """
    if sys.platform != "darwin":
        return False
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    try:
        res = subprocess.run(
            [
                ffmpeg,
                "-v", "error",
                "-f", "lavfi",
                "-i", "color=c=black:s=128x128:d=0.07",
                "-frames:v", "2",
                "-c:v", "h264_videotoolbox",
                "-b:v", "4M",
                "-pix_fmt", "yuv420p",
                "-f", "mp4",
                "-movflags", "frag_keyframe+empty_moov",
                "pipe:1",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=6,
        )
        return res.returncode == 0 and len(res.stdout) > 128
    except Exception:
        return False


def get_libx264_fallback_args(crf: int = 19, preset: str = "veryfast") -> List[str]:
    """Software H.264 fallback encoder flags guaranteed to work across macOS/Linux/Docker."""
    return [
        "-c:v", "libx264",
        "-preset", str(preset),
        "-crf", str(int(crf)),
        "-pix_fmt", "yuv420p",
    ]


def detect_best_h264_encoder_args(
    bitrate: str = "6M",
    crf: int = 19,
    preset: str = "veryfast",
) -> Tuple[List[str], str]:
    """
    V5.1 Hardware-Accelerated H.264 Encoder Selector:
      - On macOS when `h264_videotoolbox` passes the live 2-frame hardware probe, returns
        `(["-c:v", "h264_videotoolbox", "-b:v", bitrate, "-pix_fmt", "yuv420p"], "h264_videotoolbox")`
        for ~3-4x faster encoding on Apple Silicon (M1/M2/M3).
      - Automatically falls back cleanly to `libx264` if hardware acceleration is unavailable.
    """
    if _probe_videotoolbox_available():
        return (
            [
                "-c:v", "h264_videotoolbox",
                "-b:v", str(bitrate),
                "-pix_fmt", "yuv420p",
            ],
            "h264_videotoolbox",
        )
    return get_libx264_fallback_args(crf=crf, preset=preset), "libx264"
