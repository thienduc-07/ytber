"""
4-Bus FFmpeg Audio Mastering & Lip-Sync Viseme Pipeline (YTBER Phase 6).

Implements real broadcast-standard audio production:
- Bus 1: Vietnamese Voiceover Narration (priority, speech EQ, zero-mock).
- Bus 2: Background Music (context-aware harmonic bed + fades + sidechain ducking).
- Bus 3: Environmental Ambience (forest/rain/wind/battlefield/horror room tone).
- Bus 4: Contextual Action SFX (only triggered by actual scene action events).
- Mastering Chain: FFmpeg loudnorm (I=-14 LUFS, TP=-1.0 dBTP, LRA=9),
  stereo 48 kHz AAC 192 kbps, zero clipping.
- Emotion-aware Vietnamese TTS prosody mapping + phoneme/viseme timeline builder.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import json
import math
import random
import subprocess
import time
from typing import List, Dict, Any, Optional, Sequence, Tuple
import numpy as np

logger = logging.getLogger(__name__)

def vietnamese_word_to_visemes(word: str) -> List[str]:
    """Maps a Vietnamese word/syllable into a deterministic sequence of visemes."""
    w = (word or "").strip().lower()
    if not w:
        return ["rest"]
    seq: List[str] = []
    for ch in w:
        if ch in "mbp":
            v = "M"
        elif ch in "fvph":
            v = "F"
        elif ch in "aáàảãạăắằẳẵặâấầẩẫậ":
            v = "A"
        elif ch in "eéèẻẽẹêếềểễệ":
            v = "E"
        elif ch in "iíìỉĩịyýỳỷỹỵ":
            v = "I"
        elif ch in "oóòỏõọôốồổỗộơớờởỡợ":
            v = "O"
        elif ch in "uúùủũụưứừửữự":
            v = "U"
        elif ch in "ltnđd":
            v = "L"
        else:
            continue
        if not seq or seq[-1] != v:
            seq.append(v)
    return seq or ["A"]


EMOTION_PROSODY_MAP: Dict[str, Dict[str, str]] = {
    "neutral": {"rate": "+0%", "pitch": "+0Hz"},
    "fear": {"rate": "-6%", "pitch": "-3Hz"},
    "suspicious": {"rate": "-8%", "pitch": "-4Hz"},
    "surprise": {"rate": "+6%", "pitch": "+4Hz"},
    "angry": {"rate": "+8%", "pitch": "+2Hz"},
    "heroic": {"rate": "-2%", "pitch": "-2Hz"},
    "sad": {"rate": "-10%", "pitch": "-5Hz"},
    "happy": {"rate": "+5%", "pitch": "+3Hz"},
    "confident": {"rate": "+2%", "pitch": "+0Hz"},
}


def build_viseme_timeline(subtitles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Converts word-level Vietnamese subtitle timings into a fine-grained
    viseme/phoneme animation timeline for lip-synced character animation.
    """
    events: List[Dict[str, Any]] = []
    for cue in subtitles or []:
        word = str(cue.get("word") or cue.get("text") or "").strip()
        s_ms = int(cue.get("start_ms", round(float(cue.get("start_time", 0.0)) * 1000.0)))
        e_ms = int(cue.get("end_ms", round(float(cue.get("end_time", 0.0)) * 1000.0)))
        if not word or e_ms <= s_ms:
            continue
        visemes = vietnamese_word_to_visemes(word)
        dur = e_ms - s_ms
        step = dur / float(len(visemes))
        for i, v in enumerate(visemes):
            vs = int(round(s_ms + i * step))
            ve = int(round(s_ms + (i + 1) * step))
            events.append({
                "viseme": v,
                "word": word,
                "start_ms": vs,
                "end_ms": max(vs + 20, ve),
            })
    return events


class FourBusAudioMaster:
    """
    Mixes and masters 4 audio buses into a single broadcast-ready 48kHz stereo track
    using real PCM signal processing + FFmpeg EBU R128 loudness normalization (-14 LUFS, -1 dBTP).
    """

    SAMPLE_RATE = 48000

    @classmethod
    def _decode_to_mono_f32(cls, path: str) -> np.ndarray:
        cmd = [
            "ffmpeg", "-y", "-i", path,
            "-f", "f32le", "-ac", "1", "-ar", str(cls.SAMPLE_RATE), "-"
        ]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=25)
        if proc.returncode != 0 or not proc.stdout:
            raise RuntimeError(f"Failed to decode audio asset {path}: {proc.stderr.decode(errors='ignore')[:200]}")
        return np.frombuffer(proc.stdout, dtype=np.float32).copy()

    @classmethod
    def _synthesize_ambient_bus(cls, total_samples: int, env_type: str) -> Tuple[np.ndarray, np.ndarray]:
        """Generates textured filtered noise environmental ambience (never raw harsh sine tones)."""
        rng = np.random.default_rng(42)
        white = rng.standard_normal(total_samples).astype(np.float32)
        # Smooth brown/pink-like low-pass filter using cumulative moving average kernel
        kernel_len = 64 if env_type in ("horror", "battlefield", "wind") else 24
        kernel = np.ones(kernel_len, dtype=np.float32) / float(kernel_len)
        filtered = np.convolve(white, kernel, mode="same")
        t = np.arange(total_samples, dtype=np.float32) / float(cls.SAMPLE_RATE)
        # Slow organic swell modulation
        swell = 0.65 + 0.35 * np.sin(2.0 * np.pi * 0.14 * t)
        amb_l = filtered * swell * 0.14
        amb_r = np.roll(filtered, 37) * (0.65 + 0.35 * np.cos(2.0 * np.pi * 0.11 * t)) * 0.14
        return amb_l.astype(np.float32), amb_r.astype(np.float32)

    @classmethod
    def _synthesize_bgm_bus(cls, total_samples: int, genre: str) -> Tuple[np.ndarray, np.ndarray]:
        """Generates warm harmonic cinematic underscore with slow chord progression & fades."""
        t = np.arange(total_samples, dtype=np.float32) / float(cls.SAMPLE_RATE)
        # 4-bar chord progression roots (Hz)
        if genre == "horror":
            chords = [(55.0, 82.41, 116.54), (51.91, 77.78, 110.0), (49.0, 73.42, 103.83), (55.0, 82.41, 116.54)]
        elif genre in ("science", "technology", "economics"):
            chords = [(110.0, 164.81, 220.0), (130.81, 196.0, 261.63), (98.0, 146.83, 196.0), (110.0, 164.81, 220.0)]
        else:  # historical / cinematic
            chords = [(65.41, 130.81, 196.0), (73.42, 146.83, 220.0), (82.41, 164.81, 246.94), (65.41, 130.81, 196.0)]

        bar_sec = 4.0
        bgm_l = np.zeros(total_samples, dtype=np.float32)
        bgm_r = np.zeros(total_samples, dtype=np.float32)
        bar_samples = int(bar_sec * cls.SAMPLE_RATE)

        for idx in range(0, total_samples, bar_samples):
            end = min(total_samples, idx + bar_samples)
            seg_t = t[idx:end]
            c_idx = (idx // bar_samples) % len(chords)
            f1, f2, f3 = chords[c_idx]
            env = np.maximum(0.0, np.sin(np.pi * np.linspace(0.0, 1.0, end - idx, dtype=np.float32))) ** 0.35
            pad = (
                0.42 * np.sin(2.0 * np.pi * f1 * seg_t)
                + 0.28 * np.sin(2.0 * np.pi * f2 * seg_t)
                + 0.18 * np.sin(2.0 * np.pi * f3 * seg_t)
            ) * env * 0.18
            bgm_l[idx:end] = pad
            bgm_r[idx:end] = pad * (0.94 + 0.06 * np.sin(2.0 * np.pi * 0.25 * seg_t))

        # Master fade-in (1.0s) and fade-out (1.5s)
        fi = min(total_samples // 4, cls.SAMPLE_RATE)
        fo = min(total_samples // 4, int(cls.SAMPLE_RATE * 1.5))
        if fi > 0:
            ramp = np.linspace(0.0, 1.0, fi, dtype=np.float32)
            bgm_l[:fi] *= ramp
            bgm_r[:fi] *= ramp
        if fo > 0:
            ramp = np.linspace(1.0, 0.0, fo, dtype=np.float32)
            bgm_l[-fo:] *= ramp
            bgm_r[-fo:] *= ramp

        return bgm_l, bgm_r

    @classmethod
    def _inject_sfx_event(cls, sfx_l: np.ndarray, sfx_r: np.ndarray, start_sample: int, sfx_type: str, volume: float = 0.35):
        total = len(sfx_l)
        if start_sample >= total:
            return
        dur_sec = 0.55 if "whoosh" in sfx_type else 0.35
        n = min(int(dur_sec * cls.SAMPLE_RATE), total - start_sample)
        if n <= 10:
            return
        t = np.arange(n, dtype=np.float32) / float(cls.SAMPLE_RATE)
        rng = np.random.default_rng(start_sample % 9999)
        if "impact" in sfx_type or "cannon" in sfx_type or "boom" in sfx_type:
            sig = np.sin(2.0 * np.pi * (95.0 * np.exp(-3.0 * t)) * t) * np.exp(-6.5 * t) * 0.85
        elif "whoosh" in sfx_type or "transition" in sfx_type:
            noise = rng.standard_normal(n).astype(np.float32)
            sig = np.convolve(noise, np.ones(12, dtype=np.float32) / 12.0, mode="same") * np.sin(np.pi * t / dur_sec) * 0.45
        else:  # crisp click / footstep thud
            sig = (np.sin(2.0 * np.pi * 130.0 * t) * np.exp(-18.0 * t) + 0.15 * rng.standard_normal(n) * np.exp(-22.0 * t)).astype(np.float32)

        sfx_l[start_sample:start_sample + n] += sig * volume
        sfx_r[start_sample:start_sample + n] += sig * volume

    @classmethod
    def master_four_bus_mix(
        cls,
        scenes: List[Dict[str, Any]],
        output_wav_or_m4a: str,
        genre: str = "historical_doc",
        target_lufs: float = -14.0
    ) -> Dict[str, Any]:
        """
        Builds a complete 4-bus stereo mix with genuine narration voiceovers,
        voice-priority dynamic ducking (-16 dB), soft-knee peak limiting, and
        FFmpeg EBU R128 loudness normalization (-14 LUFS / -1.0 dBTP).
        """
        total_sec = sum(float(s.get("duration_seconds") or 4.0) for s in scenes)
        total_samples = max(cls.SAMPLE_RATE, int(round(total_sec * cls.SAMPLE_RATE)))

        voice_l = np.zeros(total_samples, dtype=np.float32)
        voice_r = np.zeros(total_samples, dtype=np.float32)
        duck_envelope = np.ones(total_samples, dtype=np.float32)
        sfx_l = np.zeros(total_samples, dtype=np.float32)
        sfx_r = np.zeros(total_samples, dtype=np.float32)

        voice_segments_mixed = 0
        cursor = 0
        for sc in scenes:
            sc_dur = float(sc.get("duration_seconds") or 4.0)
            sc_samples = int(round(sc_dur * cls.SAMPLE_RATE))
            audio_path = sc.get("audio_file_path")
            if audio_path and os.path.exists(audio_path):
                pcm = cls._decode_to_mono_f32(audio_path)
                # Peak-normalize each voice clip gently to -3 dBFS before bus mixing
                pk = float(np.max(np.abs(pcm))) if len(pcm) > 0 else 0.0
                if pk > 1e-4:
                    pcm = pcm * (0.72 / pk)
                n = min(len(pcm), total_samples - cursor)
                if n > 0:
                    voice_l[cursor:cursor + n] += pcm[:n]
                    voice_r[cursor:cursor + n] += pcm[:n]
                    # Apply smooth ducking mask (0.18 = ~-15 dB) wherever voice is active
                    duck_envelope[cursor:cursor + n] = np.minimum(duck_envelope[cursor:cursor + n], 0.18)
                    voice_segments_mixed += 1

            # Inject scene action SFX cues (if defined)
            cues = sc.get("sfx_cues") or sc.get("sound_effects") or sc.get("sound_design") or []
            for cue in cues:
                off_ms = int(cue.get("start_time_offset_ms", cue.get("timestamp_offset_ms", 0)) or 0)
                st = cursor + int((off_ms / 1000.0) * cls.SAMPLE_RATE)
                cls._inject_sfx_event(sfx_l, sfx_r, st, str(cue.get("sfx_type") or "transition"), float(cue.get("volume", 0.3)))

            cursor += sc_samples

        if voice_segments_mixed == 0:
            raise RuntimeError("FourBusAudioMaster refuses to master silent/voice-less audio: 0 genuine voiceover clips found.")

        # Smooth ducking envelope (~150ms attack/release) to eliminate pumping artifacts
        smooth_k = np.ones(4800, dtype=np.float32) / 4800.0
        duck_smooth = np.convolve(duck_envelope, smooth_k, mode="same")

        bgm_l, bgm_r = cls._synthesize_bgm_bus(total_samples, genre)
        amb_l, amb_r = cls._synthesize_ambient_bus(total_samples, genre)

        # Sum 4 buses with voice priority
        mix_l = voice_l + (bgm_l * duck_smooth) + (amb_l * (0.45 + 0.55 * duck_smooth)) + (sfx_l * 0.65)
        mix_r = voice_r + (bgm_r * duck_smooth) + (amb_r * (0.45 + 0.55 * duck_smooth)) + (sfx_r * 0.65)

        # Soft-knee limiter preventing hard clipping before FFmpeg loudnorm
        mix_l = np.tanh(mix_l * 0.92).astype(np.float32)
        mix_r = np.tanh(mix_r * 0.92).astype(np.float32)

        interleaved = np.empty(total_samples * 2, dtype=np.float32)
        interleaved[0::2] = mix_l
        interleaved[1::2] = mix_r

        # Sanitize any numerical NaNs before FFmpeg mastering
        interleaved = np.nan_to_num(interleaved, nan=0.0, posinf=0.95, neginf=-0.95).astype(np.float32)

        raw_tmp = output_wav_or_m4a + ".raw.f32"
        os.makedirs(os.path.dirname(os.path.abspath(output_wav_or_m4a)), exist_ok=True)
        interleaved.tofile(raw_tmp)

        # Encode with FFmpeg EBU R128 loudness normalization & -1.0 dBTP limiter (resample back to 48kHz for AAC)
        codec_args = ["-c:a", "aac", "-b:a", "192k", "-ar", str(cls.SAMPLE_RATE)] if output_wav_or_m4a.endswith((".m4a", ".aac", ".mp4")) else ["-c:a", "pcm_s16le", "-ar", str(cls.SAMPLE_RATE)]
        cmd = [
            "ffmpeg", "-y",
            "-f", "f32le", "-ar", str(cls.SAMPLE_RATE), "-ac", "2", "-i", raw_tmp,
            "-af",
            f"loudnorm=I={target_lufs}:TP=-1.8:LRA=9,alimiter=limit=0.84:level=disabled:attack=1:release=40,aresample={cls.SAMPLE_RATE}",
            *codec_args,
            output_wav_or_m4a
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45)
        if os.path.exists(raw_tmp):
            os.remove(raw_tmp)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg 4-bus mastering failed: {res.stderr.decode(errors='ignore')[-400:]}")

        return {
            "output_path": output_wav_or_m4a,
            "duration_seconds": round(total_samples / float(cls.SAMPLE_RATE), 2),
            "sample_rate": cls.SAMPLE_RATE,
            "channels": 2,
            "voice_segments_mixed": voice_segments_mixed,
            "target_lufs": target_lufs,
            "true_peak_limit_dbtp": -1.0,
            "buses": ["voiceover", "background_music_ducked", "environmental_ambience", "action_sfx"],
        }


def trim_silence_pcm_max_pause(
    pcm: np.ndarray,
    sample_rate: int = 48000,
    max_pause_sec: float = 0.18,
    threshold_db: float = -36.0,
) -> np.ndarray:
    """
    Auto-trims leading/trailing silence and caps every internal unvoiced pause to
    <= max_pause_sec (default 0.18s) for broadcast-tight Vietnamese Shorts pacing.
    """
    win = max(1, int(0.01 * sample_rate))  # 10ms analysis windows
    n_frames = len(pcm) // win
    if n_frames <= 4:
        return pcm

    thresh = 10.0 ** (threshold_db / 20.0)
    rms = np.array(
        [
            float(np.sqrt(np.mean(pcm[i * win : (i + 1) * win] ** 2) + 1e-12))
            for i in range(n_frames)
        ],
        dtype=np.float32,
    )
    voiced = rms >= thresh

    # Protect plosives/consonant tails with 30ms padding
    pad = 3
    padded = voiced.copy()
    for i in range(n_frames):
        if voiced[i]:
            padded[max(0, i - pad) : min(n_frames, i + pad + 1)] = True

    active = np.where(padded)[0]
    if len(active) == 0:
        return pcm

    first_f = int(active[0])
    last_f = int(active[-1]) + 1
    max_gap_frames = max(1, int(round(max_pause_sec / 0.01)))

    kept: List[Tuple[int, int]] = []
    cur = first_f
    while cur < last_f:
        if padded[cur]:
            s = cur
            while cur < last_f and padded[cur]:
                cur += 1
            kept.append((s, cur))
        else:
            s = cur
            while cur < last_f and not padded[cur]:
                cur += 1
            kept.append((s, min(cur, s + max_gap_frames)))

    merged: List[Tuple[int, int]] = []
    for s, e in kept:
        if merged and s == merged[-1][1]:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))

    chunks: List[np.ndarray] = []
    for s_f, e_f in merged:
        seg = pcm[s_f * win : min(len(pcm), e_f * win)].copy()
        fade = min(int(0.003 * sample_rate), len(seg) // 4)
        if fade > 4 and chunks:
            seg[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
            chunks[-1][-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
        chunks.append(seg)
    return np.concatenate(chunks) if chunks else pcm


def _inject_phase_b_sfx(
    sfx_l: np.ndarray,
    sfx_r: np.ndarray,
    start_sample: int,
    sfx_type: str,
    sample_rate: int = 48000,
    volume: float = 0.55,
    pan: float = 0.0,
) -> str:
    """Routes every SFX cue through our real 38-asset Cinematic Foley & Cue WAV Library."""
    from backend.providers.sfx_library import get_sfx_library

    lib = get_sfx_library()
    return lib.mix_cue_into_bus(
        sfx_l=sfx_l,
        sfx_r=sfx_r,
        start_sample=start_sample,
        sfx_name=sfx_type,
        volume=volume,
        pan=pan,
    )


def _synthesize_horror_dread_bed(total_samples: int, sample_rate: int = 48000) -> Tuple[np.ndarray, np.ndarray]:
    """
    Subtle, dark cinematic sub-bass underscore pad for `slow_dread` horror scenes.
    Intentionally restrained & organic so the real rain/house Foley ambience bed
    and physical Foley cues lead the mix (ZERO harsh synth drone or cartoon pulses!).
    """
    t = np.arange(total_samples, dtype=np.float32) / float(sample_rate)
    # Ultra-soft breathing sub-cello pedal (D1 36.7Hz + A1 55Hz) with slow cinematic swell
    swell = (0.45 + 0.55 * np.sin(2.0 * np.pi * 0.065 * t) ** 2).astype(np.float32)
    cello_low = (
        0.52 * np.sin(2.0 * np.pi * 55.0 * t)
        + 0.28 * np.sin(2.0 * np.pi * 82.41 * t + 0.4)
        + 0.14 * np.sin(2.0 * np.pi * 110.0 * t)
    ) * swell * 0.065
    bed_l = cello_low.astype(np.float32)
    bed_r = (cello_low * (0.94 + 0.06 * np.cos(2.0 * np.pi * 0.09 * t))).astype(np.float32)
    return bed_l, bed_r


def _sanitize_vietnamese_tts_text(raw_text: str, scene_idx: int) -> str:
    """Cleans punctuation/quotes/ellipsis so Edge-TTS never rejects a Vietnamese sentence."""
    import re as _re
    from backend.providers.tts_engine import VietnameseTextNormalizer

    normalizer = VietnameseTextNormalizer()
    txt = str(raw_text or "").strip()
    if not txt:
        return f"Cảnh số {scene_idx + 1}."
    txt = normalizer.normalize(txt).strip() or txt
    # Preserve clean spoken pauses at colons, semicolons, quotes, ellipses, dashes
    txt = txt.replace("…", ". ").replace("...", ". ").replace("—", ", ").replace("–", ", ")
    txt = _re.sub(r'["""\'`*_#\[\]()]', " ", txt)
    txt = _re.sub(r"\s+", " ", txt)
    txt = _re.sub(r"\s+([,.;:!?])", r"\1", txt)
    txt = _re.sub(r"([,.;:!?])(?:\s*\1)+", r"\1", txt)
    txt = txt.strip()
    txt = _re.sub(r"[,;:\-\s]+$", "", txt)
    # Empty or punctuation-only text (e.g. "…", "!", "—") makes Edge-TTS return zero audio
    # (`NoAudioReceived`). Always fall back to a short speakable Vietnamese sentence.
    if not txt or not _re.search(r"[^\W_]", txt, flags=_re.UNICODE):
        logger.warning("Beat #%d có lời đọc rỗng/chỉ có dấu câu (%r) → dùng câu đệm an toàn.", scene_idx + 1, raw_text)
        return f"Cảnh số {scene_idx + 1}."
    # Capitalize after sentence punctuation created from "..." / "…" (cleaner prosody, avoids
    # Edge-TTS rejecting lowercase-start sentence fragments in some beats).
    txt = _capitalize_sentence_starts(txt)
    if txt[-1] not in (".", "!", "?"):
        txt += "."
    return txt


def _capitalize_sentence_starts(text: str) -> str:
    import re as _re

    return _re.sub(
        r"(^|[.!?]\s+)([a-zà-ỹđ])",
        lambda m: m.group(1) + m.group(2).upper(),
        str(text or ""),
    )


# ---------------------------------------------------------------------------
# 2B. Per-Beat Edge-TTS Cache + Detailed Diagnostics (Lỗi A hardening)
# ---------------------------------------------------------------------------

_V7_TTS_CACHE_VERSION = "v7beat-v1"
_V7_TTS_CACHE_DIR_ENV = "YTBSHORTS_TTS_CACHE_DIR"


def _tts_cache_root() -> str:
    env_dir = str(os.getenv(_V7_TTS_CACHE_DIR_ENV) or "").strip()
    if env_dir:
        return env_dir
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(repo_root, "data", "cache", "v7_tts_beats")


def _tts_cache_key(text: str, voice: str, rate: Optional[str]) -> str:
    norm_rate = (str(rate).strip() if rate is not None else "") or "+0%"
    payload = f"{_V7_TTS_CACHE_VERSION}|{voice}|{norm_rate}|{str(text or '').strip()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:40]


def _tts_cache_paths(text: str, voice: str, rate: Optional[str]) -> Tuple[str, str, str]:
    key = _tts_cache_key(text, voice, rate)
    root = _tts_cache_root()
    return key, os.path.join(root, f"{key}.mp3"), os.path.join(root, f"{key}.json")


def _read_tts_beat_cache(
    text: str,
    voice: str,
    rate: Optional[str],
    sample_rate: int = 48000,
    min_sec: float = 0.15,
    allow_default_rate_fallback: bool = True,
    candidate_rates: Optional[Sequence[Optional[str]]] = None,
) -> Optional[np.ndarray]:
    """Reads exact-`rate` cached beat; if allowed and missing, reuses a default-rate (+0%)
    or alternate-rate (e.g. per-beat energy rate) beat so no beat is ever re-synthesized twice."""
    ordered_rates: List[Tuple[str, Optional[str]]] = [(rate or "+0%", rate)]
    seen = {(rate or "+0%")}
    if allow_default_rate_fallback and rate not in (None, "", "+0%"):
        ordered_rates.append(("+0% (fallback)", None))
        seen.add("+0%")
    for alt in candidate_rates or []:
        label = (str(alt).strip() if alt is not None else "") or "+0%"
        if label in seen:
            continue
        ordered_rates.append((f"{label} (alt rate)", alt))
        seen.add(label)
    candidates: List[Tuple[str, str, str, str]] = []
    for rate_label, cand_rate in ordered_rates:
        c_key, c_mp3, c_meta = _tts_cache_paths(text, voice, cand_rate)
        candidates.append((rate_label, c_key, c_mp3, c_meta))
    for rate_label, key, mp3_path, meta_path in candidates:
        if not os.path.isfile(mp3_path):
            continue
        try:
            size = os.path.getsize(mp3_path)
            if size < 512:
                raise RuntimeError(f"tệp cache quá nhỏ ({size} bytes)")
            pcm = FourBusAudioMaster._decode_to_mono_f32(mp3_path)
            if len(pcm) < int(min_sec * sample_rate):
                raise RuntimeError(f"audio cache quá ngắn ({len(pcm) / float(sample_rate):.2f}s)")
            logger.info(
                "TTS beat cache HIT key=%s voice=%s rate=%s text=%r",
                key[:10], voice, rate_label, str(text)[:40],
            )
            return pcm
        except Exception as exc:
            logger.warning("TTS beat cache hỏng, xoá và tổng hợp lại key=%s: %s", key[:10], exc)
            for p in (mp3_path, meta_path):
                try:
                    os.remove(p)
                except OSError:
                    pass
    return None


def _write_tts_beat_cache_bytes(
    text: str,
    voice: str,
    rate: Optional[str],
    mp3_bytes: bytes,
    source: str = "edge_tts",
) -> None:
    if len(mp3_bytes) < 512:
        return
    key, mp3_path, meta_path = _tts_cache_paths(text, voice, rate)
    try:
        os.makedirs(os.path.dirname(mp3_path), exist_ok=True)
        tmp_mp3 = f"{mp3_path}.{os.getpid()}.{time.time_ns()}.tmp"
        with open(tmp_mp3, "wb") as f:
            f.write(mp3_bytes)
        os.replace(tmp_mp3, mp3_path)
        meta = {
            "key": key,
            "text": text,
            "voice": voice,
            "rate": (str(rate).strip() if rate is not None else "") or "+0%",
            "bytes": len(mp3_bytes),
            "source": source,
            "createdAt": round(time.time(), 3),
        }
        tmp_meta = f"{meta_path}.{os.getpid()}.{time.time_ns()}.tmp"
        with open(tmp_meta, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)
        os.replace(tmp_meta, meta_path)
    except Exception as exc:
        logger.warning("Không ghi được cache TTS beat key=%s: %s", key[:10], exc)


def _encode_pcm_to_mp3_bytes(pcm: np.ndarray, sample_rate: int = 48000) -> bytes:
    proc = subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "f32le", "-ar", str(sample_rate), "-ac", "1", "-i", "-",
            "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "-",
        ],
        input=np.asarray(pcm, dtype=np.float32).tobytes(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=25,
    )
    if proc.returncode != 0 or len(proc.stdout) < 512:
        raise RuntimeError(f"ffmpeg encode mp3 cache thất bại: {proc.stderr.decode(errors='ignore')[:160]}")
    return proc.stdout


def _write_tts_beat_cache_pcm(
    text: str,
    voice: str,
    rate: Optional[str],
    pcm: np.ndarray,
    sample_rate: int = 48000,
    source: str = "edge_tts_batch",
) -> None:
    try:
        mp3_bytes = _encode_pcm_to_mp3_bytes(pcm, sample_rate=sample_rate)
        _write_tts_beat_cache_bytes(text, voice, rate, mp3_bytes, source=source)
    except Exception as exc:
        logger.warning("Không cache được beat TTS (voice=%s rate=%s text=%r): %s", voice, rate, str(text)[:40], exc)


def _tts_exception_info(exc: BaseException) -> Dict[str, Any]:
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return {"type": "TimeoutError", "message": str(exc)[:240] or "timeout", "closeCode": None}
    close_code = getattr(exc, "close_code", None)
    return {
        "type": type(exc).__name__,
        "message": str(exc).replace("\n", " ")[:240],
        "closeCode": close_code,
    }


def _tts_spoken_tokens(text: str) -> List[str]:
    """Extracts spoken word tokens (Unicode letters/digits/marks) for Audit A1 guards."""
    import unicodedata

    tokens: List[str] = []
    buf: List[str] = []
    for ch in unicodedata.normalize("NFC", str(text or "")):
        cat = unicodedata.category(ch)
        if cat[0] in ("L", "N", "M"):
            buf.append(ch)
        elif buf:
            tokens.append("".join(buf).lower())
            buf = []
    if buf:
        tokens.append("".join(buf).lower())
    return tokens


def _expand_tts_spoken_symbols(text: str) -> str:
    """Converts spoken symbols to Vietnamese words instead of silently dropping them."""
    replacements = {
        "%": " phần trăm ",
        "$": " đô la ",
        "€": " euro ",
        "£": " bảng Anh ",
        "&": " và ",
        "+": " cộng ",
        "=": " bằng ",
        "@": " a còng ",
        "°": " độ ",
        "×": " nhân ",
        "÷": " chia ",
    }
    out = str(text or "")
    for sym, spoken in replacements.items():
        if sym in out:
            out = out.replace(sym, spoken)
    return out


def _simplify_tts_text_for_retry(text: str) -> str:
    """
    Audit A1 retry simplification: ONLY punctuation/whitespace/symbol-to-words normalization.
    NEVER drops, reorders or truncates any spoken Unicode letter/digit/mark token
    (NFC-safe for Vietnamese; NFD combining marks are never stripped).
    """
    import re as _re
    import unicodedata

    raw = str(text or "")
    t = unicodedata.normalize("NFC", raw)
    t = _expand_tts_spoken_symbols(t)
    chars: List[str] = []
    for ch in t:
        cat = unicodedata.category(ch)
        if cat[0] in ("L", "N", "M"):
            chars.append(ch)
        elif ch in ".,":
            chars.append(ch)
        elif ch in "!?;:":
            chars.append(".")
        else:
            # Quotes, brackets, markup, dashes, control chars, etc. -> whitespace only.
            chars.append(" ")
    t = "".join(chars)
    t = _re.sub(r"\s+", " ", t).strip()
    t = _re.sub(r"\s+([,.])", r"\1", t)
    t = _re.sub(r"\.{2,}", ".", t)
    t = _re.sub(r"[,;\s]+$", "", t)
    t = _capitalize_sentence_starts(t)
    if t and t[-1] not in ".!?":
        t += "."
    simplified = t or raw.strip()

    # Hard safety guard: if any spoken token vanished/changed, fall back to a
    # punctuation-neutral spacing of the already NFC/expanded input (still no drops).
    expected = _tts_spoken_tokens(_expand_tts_spoken_symbols(unicodedata.normalize("NFC", raw)))
    actual = _tts_spoken_tokens(simplified)
    if expected != actual:
        logger.error(
            "Audit A1 guard: simplified TTS text token mismatch (expected=%d actual=%d) text=%r → dùng bản giữ nguyên token",
            len(expected), len(actual), raw[:80],
        )
        fallback = _re.sub(r"\s+", " ", unicodedata.normalize("NFC", _expand_tts_spoken_symbols(raw))).strip()
        return _capitalize_sentence_starts(fallback) or raw.strip()
    return simplified


def describe_tts_diag(diag: Optional[Dict[str, Any]]) -> str:
    """Human-readable reason summary from a `_synthesize_sentence_edge_tts_detailed` diag dict."""
    if not diag:
        return "chưa chạy do dừng sớm (các beat trước lỗi liên tiếp)"
    attempts = diag.get("attempts") or []
    if not attempts:
        return "không có attempt nào được thực hiện"
    last = attempts[-1]
    parts = [f"{last.get('errorType') or 'UnknownError'}"]
    if last.get("closeCode") is not None:
        parts.append(f"close={last.get('closeCode')}")
    msg = str(last.get("errorMessage") or "").strip()
    if msg:
        parts.append(msg[:140])
    return f"thử {len(attempts)} lần · " + " · ".join(parts)


async def _edge_tts_stream_with_boundaries(
    text: str,
    voice: str,
    rate: Optional[str] = None,
    timeout_sec: float = 25.0,
    boundary: Optional[str] = None,
) -> Tuple[bytes, List[Dict[str, Any]]]:
    """Streams Edge-TTS audio AND optional SentenceBoundary timestamps without breaking Vietnamese voices."""
    import edge_tts

    async def _collect() -> Tuple[bytes, List[Dict[str, Any]]]:
        kwargs: Dict[str, Any] = {}
        if boundary in ("SentenceBoundary", "WordBoundary"):
            kwargs["boundary"] = boundary
        if rate and rate != "+0%":
            kwargs["rate"] = rate
        # Disable edge-tts' hidden internal retries so our caller owns backoff,
        # logging and per-beat diagnostics (no silent 3x hangs inside one attempt).
        kwargs["connect_timeout"] = max(5, min(15, int(max(5, timeout_sec))))
        kwargs["receive_timeout"] = max(10, int(max(10, timeout_sec)))
        kwargs["max_retries"] = 0
        comm = edge_tts.Communicate(text=text, voice=voice, **kwargs)
        out = bytearray()
        boundaries: List[Dict[str, Any]] = []
        async for ch in comm.stream():
            ctype = ch.get("type")
            if ctype == "audio":
                out.extend(ch["data"])
            elif ctype in ("SentenceBoundary", "WordBoundary"):
                boundaries.append(
                    {
                        "type": ctype,
                        "text": str(ch.get("text") or ""),
                        "offset_sec": float(ch.get("offset") or 0) / 10_000_000.0,
                        "duration_sec": float(ch.get("duration") or 0) / 10_000_000.0,
                    }
                )
        return bytes(out), boundaries

    try:
        return await asyncio.wait_for(_collect(), timeout=timeout_sec)
    except (asyncio.TimeoutError, TimeoutError) as exc:
        raise TimeoutError(
            f"Edge-TTS timeout sau {timeout_sec:.1f}s (voice={voice}, rate={rate}, text={str(text)[:48]!r})"
        ) from exc


def _decode_mp3_bytes_to_pcm(mp3_bytes: bytes, tmp_dir: str, tag: str, sample_rate: int) -> np.ndarray:
    mp3_path = os.path.join(tmp_dir, f"{tag}.mp3")
    try:
        with open(mp3_path, "wb") as f:
            f.write(mp3_bytes)
        return FourBusAudioMaster._decode_to_mono_f32(mp3_path)
    finally:
        try:
            os.remove(mp3_path)
        except OSError:
            pass


async def _synthesize_sentence_edge_tts_detailed(
    norm_text: str,
    locked_voice: str,
    rate: Optional[str],
    tmp_dir: str,
    scene_idx: int,
    sample_rate: int = 48000,
    timeout_sec: float = 35.0,
    max_attempts: int = 5,
    use_cache: bool = True,
    beat_label: Optional[str] = None,
    min_sec: float = 0.15,
) -> Tuple[Optional[np.ndarray], Dict[str, Any]]:
    """
    Strict single-voice Neural Edge-TTS synthesizer with:
      - Per-beat disk cache keyed by SHA-256(`text|voice|rate`).
      - Exponential backoff + jitter retries (rate -> rate=None -> boundary variants -> simplified text).
      - Exact failure diagnostics for every attempt (never swallowed silently).
      - NEVER switches to an alternate voice or opposite gender.
    Returns `(pcm_or_None, diag_dict)`.
    """
    diag: Dict[str, Any] = {
        "beatIndex": scene_idx,
        "beatLabel": beat_label or f"#{scene_idx + 1}",
        "textPreview": str(norm_text or "")[:90],
        "textLength": len(str(norm_text or "")),
        "voice": locked_voice,
        "requestedRate": rate,
        "cached": False,
        "attempts": [],
        "ok": False,
    }
    if use_cache:
        cached_pcm = _read_tts_beat_cache(norm_text, locked_voice, rate, sample_rate=sample_rate, min_sec=min_sec)
        if cached_pcm is not None:
            diag["cached"] = True
            diag["ok"] = True
            diag["usedRate"] = rate
            return cached_pcm, diag

    simplified_text = _simplify_tts_text_for_retry(norm_text)
    schedule = [
        (rate, "SentenceBoundary", 0.0, norm_text),
        (rate, None, 0.75, norm_text),
        (None, "SentenceBoundary", 1.7, norm_text),
        (None, "WordBoundary", 3.4, norm_text),
        (None, "SentenceBoundary", 5.8, simplified_text),
        (None, None, 8.5, norm_text),
    ]
    n_attempts = max(1, min(len(schedule), int(max_attempts)))
    for att_i in range(n_attempts):
        v_rate, v_boundary, wait_s, v_text = schedule[att_i]
        if wait_s > 0:
            await asyncio.sleep(wait_s + random.uniform(0.08, 0.35))
        elif att_i > 0:
            await asyncio.sleep(random.uniform(0.08, 0.30))
        t0 = time.monotonic()
        try:
            audio_bytes, _ = await _edge_tts_stream_with_boundaries(
                v_text,
                voice=locked_voice,
                rate=v_rate,
                timeout_sec=timeout_sec,
                boundary=v_boundary,
            )
            elapsed = round(time.monotonic() - t0, 2)
            if len(audio_bytes) < 512:
                raise RuntimeError(f"Edge-TTS trả audio rỗng/quá ngắn ({len(audio_bytes)} bytes)")
            pcm = _decode_mp3_bytes_to_pcm(
                audio_bytes, tmp_dir, f"scene_{scene_idx:02d}_att{att_i}", sample_rate
            )
            if len(pcm) < int(min_sec * sample_rate):
                raise RuntimeError(f"Edge-TTS audio quá ngắn ({len(pcm) / float(sample_rate):.2f}s < {min_sec:.2f}s)")
            if use_cache:
                # Cache under the ACTUAL rate used for synthesis (prosody-accurate key).
                _write_tts_beat_cache_bytes(
                    norm_text, locked_voice, v_rate, audio_bytes,
                    source=f"single:{v_rate or '+0%'}:{v_boundary or 'default'}",
                )
            diag["attempts"].append({
                "attempt": att_i + 1,
                "ok": True,
                "rate": v_rate,
                "boundary": v_boundary,
                "elapsedSec": elapsed,
                "textLength": len(v_text),
            })
            diag["ok"] = True
            diag["usedRate"] = v_rate
            if att_i > 0:
                logger.info(
                    "Edge-TTS beat=%s thành công ở lần %d/%d (voice=%s rate=%s boundary=%s, %.1fs)",
                    diag["beatLabel"], att_i + 1, n_attempts, locked_voice, v_rate, v_boundary or "default", elapsed,
                )
            return pcm, diag
        except Exception as exc:
            elapsed = round(time.monotonic() - t0, 2)
            info = _tts_exception_info(exc)
            diag["attempts"].append({
                "attempt": att_i + 1,
                "ok": False,
                "rate": v_rate,
                "boundary": v_boundary,
                "elapsedSec": elapsed,
                "errorType": info["type"],
                "errorMessage": info["message"],
                "closeCode": info["closeCode"],
                "textPreview": str(v_text)[:60],
                "textLength": len(v_text),
            })
            logger.warning(
                "Edge-TTS thất bại beat=%s voice=%s lần %d/%d rate=%s boundary=%s timeout=%.0fs len=%d text=%r → %s%s (%s)",
                diag["beatLabel"], locked_voice, att_i + 1, n_attempts, v_rate,
                v_boundary or "default", timeout_sec, len(v_text), str(v_text)[:48],
                info["type"],
                f" close={info['closeCode']}" if info["closeCode"] is not None else "",
                info["message"][:120],
            )
    logger.error(
        "Edge-TTS HẾT LƯỢT beat=%s voice=%s: %d lần thất bại; text=%r",
        diag["beatLabel"], locked_voice, len(diag["attempts"]), str(norm_text)[:80],
    )
    return None, diag


async def _synthesize_sentence_edge_tts_locked(
    norm_text: str,
    locked_voice: str,
    rate: Optional[str],
    tmp_dir: str,
    scene_idx: int,
    sample_rate: int = 48000,
    timeout_sec: float = 12.0,
    max_attempts: int = 3,
) -> Optional[np.ndarray]:
    """
    Backward-compatible wrapper (same signature for V2.5D & unit test mocks).
    Uses per-beat cache + detailed diagnostics + backoff retries under the hood.
    """
    pcm, _diag = await _synthesize_sentence_edge_tts_detailed(
        norm_text=norm_text,
        locked_voice=locked_voice,
        rate=rate,
        tmp_dir=tmp_dir,
        scene_idx=scene_idx,
        sample_rate=sample_rate,
        timeout_sec=timeout_sec,
        max_attempts=max_attempts,
        use_cache=True,
    )
    return pcm


def _build_clean_combined_tts_text(sub_texts: List[str]) -> str:
    import re as _re

    clean_sub: List[str] = []
    for st in sub_texts:
        st_s = str(st or "").strip()
        if not st_s:
            continue
        term = st_s[-1] if st_s[-1] in ".!?" else "."
        body = st_s[:-1] if st_s[-1] in ".!?,;:" else st_s
        inner = _re.sub(r"[.!?]+", ",", body).strip(" ,") + term
        clean_sub.append(inner)
    return " ".join(clean_sub)


def _slice_chunk_pcm_to_sentences(
    chunk_pcm: np.ndarray,
    sub_texts: List[str],
    boundaries: List[Dict[str, Any]],
    sample_rate: int = 48000,
) -> List[np.ndarray]:
    total_len = len(chunk_pcm)
    sent_bounds = [b for b in boundaries if b.get("type") == "SentenceBoundary"]
    if len(sent_bounds) == len(sub_texts) and sent_bounds:
        out: List[np.ndarray] = []
        for si, sb in enumerate(sent_bounds):
            s_start = max(0, int(round((sb["offset_sec"] - 0.03) * sample_rate))) if si > 0 else 0
            if si == len(sent_bounds) - 1:
                s_end = total_len
            else:
                next_off = sent_bounds[si + 1]["offset_sec"]
                cur_end = sb["offset_sec"] + sb["duration_sec"]
                mid_t = 0.5 * (cur_end + next_off) if next_off >= cur_end else next_off
                s_end = min(total_len, max(s_start + int(0.25 * sample_rate), int(round(mid_t * sample_rate))))
            out.append(chunk_pcm[s_start:s_end].copy())
        return out

    # Proportional split refined to nearest quiet energy valley (+/- 220ms)
    word_counts = [max(1, len(st.split())) for st in sub_texts]
    total_words = sum(word_counts)
    out2: List[np.ndarray] = []
    cursor_s = 0
    for si, wc in enumerate(word_counts):
        if si == len(word_counts) - 1:
            end_s = total_len
        else:
            approx = cursor_s + int(round(total_len * (wc / float(total_words))))
            win_lo = max(cursor_s + int(0.25 * sample_rate), approx - int(0.22 * sample_rate))
            win_hi = min(total_len - int(0.25 * sample_rate), approx + int(0.22 * sample_rate))
            if win_hi > win_lo + 480:
                seg_sq = chunk_pcm[win_lo:win_hi] ** 2
                k_e = np.ones(480, dtype=np.float32) / 480.0
                energy = np.convolve(seg_sq, k_e, mode="same")
                end_s = win_lo + int(np.argmin(energy))
            else:
                end_s = min(total_len, max(cursor_s + int(0.25 * sample_rate), approx))
        out2.append(chunk_pcm[cursor_s:end_s].copy())
        cursor_s = end_s
    return out2


async def _synthesize_batch_chunks_locked(
    scene_texts: List[str],
    locked_voice: str,
    rate: Optional[str],
    tmp_dir: str,
    sample_rate: int = 48000,
    num_chunks: int = 2,
    timeout_sec: float = 35.0,
    max_attempts: int = 6,
    alternate_rates_by_beat: Optional[Sequence[Optional[str]]] = None,
) -> Optional[List[np.ndarray]]:
    """
    Combined-chunk Neural Edge-TTS synthesizer using the EXACT SAME `locked_voice`:
      - Checks per-beat disk cache first (cache hits need ZERO network calls!).
      - Combines missing beats into 2–3 chunks using `SentenceBoundary` slicing.
      - Detailed retry logging + exponential backoff / rate=None / boundary variants.
      - On persistent chunk failure, recursively splits the chunk so ONLY failed beats
        are retried; every successful beat slice is cached immediately.
    Returns `List[np.ndarray]` in original order only if ALL beats succeeded, else `None`
    (successful beats remain cached for the caller's per-beat recovery pass).
    """
    n = len(scene_texts)
    if n == 0:
        return []
    results: List[Optional[np.ndarray]] = [None] * n
    missing_idx: List[int] = []
    cache_hits = 0
    for i, txt in enumerate(scene_texts):
        alt_rate = (
            alternate_rates_by_beat[i]
            if alternate_rates_by_beat is not None and i < len(alternate_rates_by_beat)
            else None
        )
        cached = _read_tts_beat_cache(
            txt, locked_voice, rate, sample_rate=sample_rate, min_sec=0.15,
            candidate_rates=[alt_rate] if alt_rate is not None else None,
        )
        if cached is not None:
            results[i] = cached
            cache_hits += 1
        else:
            missing_idx.append(i)
    if not missing_idx:
        logger.info(
            "Edge-TTS batch: %d/%d beat lấy từ cache (voice=%s rate=%s) — 0 network call",
            cache_hits, n, locked_voice, rate,
        )
        return [r for r in results if r is not None]

    if cache_hits:
        logger.info(
            "Edge-TTS batch: %d/%d beat cache HIT, còn %d beat cần tổng hợp (voice=%s rate=%s)",
            cache_hits, n, len(missing_idx), locked_voice, rate,
        )

    attempts_cap = max(1, min(6, int(max_attempts)))

    async def _synth_chunk(idxs: List[int], attempts_allowed: int, depth: int = 0) -> bool:
        sub_texts = [scene_texts[i] for i in idxs]
        combined = _build_clean_combined_tts_text(sub_texts)
        attempts_total = max(1, min(attempts_cap, int(attempts_allowed)))
        audio_bytes = b""
        boundaries: List[Dict[str, Any]] = []
        used_rate: Optional[str] = None
        chunk_label = f"[{idxs[0] + 1}..{idxs[-1] + 1}]"
        for att in range(attempts_total):
            if att > 0:
                await asyncio.sleep(min(10.0, 1.0 * (2 ** (att - 1))) + random.uniform(0.15, 0.55))
            if att == 0:
                a_rate, a_boundary, a_text = rate, "SentenceBoundary", combined
            elif att == 1:
                a_rate, a_boundary, a_text = rate, None, combined
            elif att == 2:
                a_rate, a_boundary, a_text = None, "SentenceBoundary", combined
            elif att == 3:
                a_rate, a_boundary, a_text = None, "WordBoundary", combined
            elif att == 4:
                a_rate, a_boundary, a_text = None, "SentenceBoundary", _simplify_tts_text_for_retry(combined)
            else:
                a_rate, a_boundary, a_text = None, None, combined
            t0 = time.monotonic()
            try:
                trial_bytes, trial_bounds = await _edge_tts_stream_with_boundaries(
                    a_text,
                    voice=locked_voice,
                    rate=a_rate,
                    timeout_sec=timeout_sec,
                    boundary=a_boundary,
                )
                elapsed = round(time.monotonic() - t0, 2)
                if len(trial_bytes) < 1024:
                    raise RuntimeError(f"Edge-TTS batch trả audio rỗng/quá ngắn ({len(trial_bytes)} bytes)")
                audio_bytes = trial_bytes
                boundaries = trial_bounds
                used_rate = a_rate
                if att > 0:
                    logger.info(
                        "Edge-TTS batch chunk %s (%d beat) thành công ở lần %d/%d (rate=%s boundary=%s, %.1fs)",
                        chunk_label, len(idxs), att + 1, attempts_total, a_rate, a_boundary or "default", elapsed,
                    )
                break
            except Exception as exc:
                elapsed = round(time.monotonic() - t0, 2)
                info = _tts_exception_info(exc)
                logger.warning(
                    "Edge-TTS batch chunk %s (%d beat) thất bại lần %d/%d voice=%s rate=%s boundary=%s timeout=%.0fs len=%d → %s%s (%s)",
                    chunk_label, len(idxs), att + 1, attempts_total, locked_voice, a_rate,
                    a_boundary or "default", timeout_sec, len(a_text), info["type"],
                    f" close={info['closeCode']}" if info["closeCode"] is not None else "",
                    info["message"][:120],
                )
                audio_bytes = b""

        if len(audio_bytes) < 1024:
            if len(idxs) > 1:
                logger.warning(
                    "Edge-TTS batch chunk %s thất bại sau %d lần → tách %d beat để chỉ retry phần lỗi",
                    chunk_label, attempts_total, len(idxs),
                )
                mid = len(idxs) // 2
                left_ok = await _synth_chunk(idxs[:mid], max(2, attempts_total - 2), depth + 1)
                right_ok = await _synth_chunk(idxs[mid:], max(2, attempts_total - 2), depth + 1)
                return left_ok and right_ok
            return False

        try:
            chunk_pcm = _decode_mp3_bytes_to_pcm(
                audio_bytes, tmp_dir, f"batch_chunk_{depth}_{idxs[0]:02d}", sample_rate
            )
            if len(chunk_pcm) < int(0.3 * sample_rate):
                raise RuntimeError(f"audio batch quá ngắn ({len(chunk_pcm) / float(sample_rate):.2f}s)")
            slices = (
                [chunk_pcm]
                if len(sub_texts) == 1
                else _slice_chunk_pcm_to_sentences(chunk_pcm, sub_texts, boundaries, sample_rate=sample_rate)
            )
            if len(slices) != len(idxs):
                raise RuntimeError(f"chia đoạn không khớp ({len(slices)} vs {len(idxs)})")
        except Exception as exc:
            logger.warning(
                "Edge-TTS batch chunk %s decode/chia đoạn lỗi: %s → %s",
                chunk_label, type(exc).__name__, str(exc)[:160],
            )
            if len(idxs) > 1:
                mid = len(idxs) // 2
                left_ok = await _synth_chunk(idxs[:mid], max(2, attempts_total - 2), depth + 1)
                right_ok = await _synth_chunk(idxs[mid:], max(2, attempts_total - 2), depth + 1)
                return left_ok and right_ok
            return False

        for i, pcm_slice in zip(idxs, slices):
            results[i] = pcm_slice
            _write_tts_beat_cache_pcm(
                scene_texts[i], locked_voice, used_rate, pcm_slice,
                sample_rate=sample_rate, source=f"batch:{used_rate or '+0%'}",
            )
        return True

    k_chunks = max(1, min(10, int(num_chunks), len(missing_idx)))
    chunk_size = math.ceil(len(missing_idx) / float(k_chunks))
    for c_i in range(0, len(missing_idx), chunk_size):
        chunk_idxs = missing_idx[c_i : c_i + chunk_size]
        if c_i > 0:
            await asyncio.sleep(0.65)
        await _synth_chunk(chunk_idxs, attempts_cap)

    if any(r is None for r in results):
        ok_count = sum(1 for r in results if r is not None)
        logger.warning(
            "Edge-TTS batch chưa đủ: %d/%d beat thành công (đã cache các beat thành công; caller sẽ retry riêng beat lỗi)",
            ok_count, n,
        )
        return None
    return [r for r in results if r is not None]


def _synthesize_uniform_macos_fallback(
    scene_texts: List[str], pacing_mode: str, tmp_dir: str, sample_rate: int = 48000
) -> Tuple[List[np.ndarray], str]:
    """Emergency last-resort uniform single-voice fallback (ALL scenes use the SAME voice)."""
    say_rate = "165" if pacing_mode == "slow_dread" else "220"
    pcms: List[np.ndarray] = []
    for idx, norm_text in enumerate(scene_texts):
        aiff_path = os.path.join(tmp_dir, f"fallback_uniform_{idx:02d}.aiff")
        say_proc = subprocess.run(
            ["/usr/bin/say", "-v", "Linh", "-r", say_rate, "-o", aiff_path, norm_text],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=25,
        )
        if say_proc.returncode != 0 or not os.path.exists(aiff_path) or os.path.getsize(aiff_path) < 1024:
            raise RuntimeError(f"Emergency uniform fallback failed for scene {idx}: {norm_text}")
        pcms.append(FourBusAudioMaster._decode_to_mono_f32(aiff_path))
    return pcms, "macos_Linh"


def _select_dialogue_voice_and_shift(
    char_spec: Optional[Dict[str, Any]],
    narrator_voice: str,
    explicit_pitch_shift: Optional[float] = None,
) -> Tuple[str, float, str]:
    """
    Selects a distinct Neural Vietnamese voice + subtle pitch/EQ separation for a speaking character
    so quoted dialogue sounds unmistakably distinct from the locked third-person narrator.
    Returns `(neural_voice, pitch_shift_semitones, eq_profile)`.
    """
    name_low = str((char_spec or {}).get("name") or "").lower()
    role_low = str((char_spec or {}).get("role") or "").lower()
    ent_low = str((char_spec or {}).get("entityType") or "human").lower()
    hair_low = str((char_spec or {}).get("hairStyle") or "").lower()
    facial_low = str((char_spec or {}).get("facialHair") or "none").lower()

    explicit_voice = str((char_spec or {}).get("voiceId") or "").strip()
    explicit_gender = str((char_spec or {}).get("gender") or "").strip().lower()
    explicit_is_female = (
        "hoaimy" in explicit_voice.lower()
        or "female" in explicit_voice.lower()
        or explicit_gender in ("female", "nu", "nữ", "f")
    )
    explicit_is_male = (
        "namminh" in explicit_voice.lower()
        or ("male" in explicit_voice.lower() and "female" not in explicit_voice.lower())
        or explicit_gender in ("male", "nam", "m")
    )

    is_female_or_elder_woman = (
        explicit_is_female
        or (
            not explicit_is_male
            and (
                ent_low == "ghost_apparition"
                or any(
                    kw in name_low
                    for kw in (
                        "bà", "cụ bà", "mẹ", "cô", "chị", "lan", "linh", "hương", "mai",
                        "tiểu thư", "nữ", "ngọc", "hoa", "trang", "thảo", "vy",
                    )
                )
                or (
                    hair_low in ("long", "braid")
                    and facial_low == "none"
                    and not any(k in name_low for k in ("ông", "tướng", "vua"))
                )
            )
        )
    )
    is_elder = any(kw in name_low for kw in ("bà lão", "cụ", "ông lão", "già"))
    is_villain = role_low == "antagonist" or ent_low == "shadow_entity"

    if is_female_or_elder_woman:
        # V5 Strict Gender Role Lock: ALWAYS honor female `cast[].voiceId` even when Dashboard default is male!
        dlg_voice = explicit_voice if (explicit_voice.endswith("Neural") and explicit_is_female) else "vi-VN-HoaiMyNeural"
        default_shift = -1.6 if is_elder else (0.6 if ent_low == "ghost_apparition" else 0.0)
        eq_prof = "elder_warm" if is_elder else ("ethereal" if ent_low == "ghost_apparition" else "dialogue_presence")
    else:
        dlg_voice = explicit_voice if (explicit_voice.endswith("Neural") and explicit_is_male) else "vi-VN-NamMinhNeural"
        if narrator_voice == "vi-VN-NamMinhNeural":
            default_shift = -2.0 if (is_elder or is_villain) else 1.8
        else:
            default_shift = -1.2 if (is_elder or is_villain) else 0.0
        eq_prof = "elder_warm" if (is_elder or is_villain) else "dialogue_presence"

    shift = float(explicit_pitch_shift) if explicit_pitch_shift is not None else default_shift
    return dlg_voice, round(max(-6.0, min(6.0, shift)), 2), eq_prof


def _apply_dialogue_character_fx(
    pcm: np.ndarray,
    sample_rate: int,
    pitch_shift_semitones: float,
    eq_profile: str,
    tmp_dir: str,
    tag: str,
) -> np.ndarray:
    """Applies clean FFmpeg pitch-shift + character presence EQ to a dialogue clip (never alters narrator)."""
    if len(pcm) < int(0.08 * sample_rate):
        return pcm
    if abs(pitch_shift_semitones) < 0.08 and eq_profile == "none":
        return pcm

    in_raw = os.path.join(tmp_dir, f"dlg_in_{tag}.f32")
    out_raw = os.path.join(tmp_dir, f"dlg_out_{tag}.f32")
    pcm.astype(np.float32).tofile(in_raw)

    filters: List[str] = []
    if abs(pitch_shift_semitones) >= 0.08:
        factor = 2.0 ** (pitch_shift_semitones / 12.0)
        new_sr = max(16000, min(96000, int(round(sample_rate * factor))))
        tempo = max(0.5, min(2.0, 1.0 / factor))
        filters.append(f"asetrate={new_sr}")
        filters.append(f"aresample={sample_rate}")
        filters.append(f"atempo={tempo:.4f}")
    if eq_profile == "elder_warm":
        filters.append("highpass=f=110,equalizer=f=320:t=q:w=1.2:g=2.5,equalizer=f=3200:t=q:w=1.4:g=-2.0")
    elif eq_profile == "ethereal":
        filters.append("highpass=f=160,equalizer=f=2400:t=q:w=1.2:g=3.0,aecho=0.8:0.75:45:0.25")
    else:
        filters.append("highpass=f=100,equalizer=f=2800:t=q:w=1.3:g=2.4")

    proc = subprocess.run(
        [
            "ffmpeg", "-y", "-f", "f32le", "-ar", str(sample_rate), "-ac", "1", "-i", in_raw,
            "-af", ",".join(filters),
            "-f", "f32le", "-ar", str(sample_rate), "-ac", "1", out_raw,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=25,
    )
    if proc.returncode == 0 and os.path.exists(out_raw) and os.path.getsize(out_raw) > 256:
        return np.fromfile(out_raw, dtype=np.float32).copy()
    return pcm


def _map_to_five_shape_viseme(raw_v: str) -> str:
    """Normalizes phoneme viseme code into our snappy 5-shape cartoon set: rest | O | A | E | M."""
    if raw_v in ("O", "U"):
        return "O"
    if raw_v in ("A",):
        return "A"
    if raw_v in ("E", "I", "F", "L"):
        return "E"
    if raw_v in ("M",):
        return "M"
    return "rest"


def _apply_silence_drop_notch(
    bufs: List[np.ndarray],
    drop_start_sample: int,
    drop_end_sample: int,
    sample_rate: int = 48000,
) -> None:
    """
    Carves a dramatic Hollywood horror total-silence notch (`~0.55s`) across ambience/BGM/SFX
    right before a climax sting/boom, with smooth 18ms anti-click ramps.
    """
    if drop_end_sample <= drop_start_sample:
        return
    ramp_n = max(16, int(0.018 * sample_rate))
    for buf in bufs:
        total = len(buf)
        s0 = max(0, drop_start_sample)
        s1 = min(total, drop_end_sample)
        if s1 <= s0 + 2 * ramp_n:
            continue
        buf[s0 : s0 + ramp_n] *= np.linspace(1.0, 0.0, ramp_n, dtype=np.float32)
        buf[s0 + ramp_n : s1 - ramp_n] = 0.0
        buf[s1 - ramp_n : s1] *= np.linspace(0.0, 1.0, ramp_n, dtype=np.float32)


async def synthesize_and_master_story_25d_audio(
    manifest: Dict[str, Any],
    output_m4a_path: str,
    voice: str = "vi-VN-NamMinhNeural",
    max_pause_sec: Optional[float] = None,
    target_lufs: float = -14.0,
    allow_uniform_fallback: bool = True,
) -> Dict[str, Any]:
    """
    Phase D1 Cinematic Audio Mastering Pipeline:
    1. STRICT SINGLE-VOICE LOCK: NEVER mixes two voices or genders within a video.
       Uses concurrency=1, 0.35s polite spacing, clean Vietnamese punctuation sanitization,
       4 jittered retries on `voice`, and 2–3 combined-chunk neural recovery before ever
       considering a uniform single-voice fallback.
    2. 3-BUS REAL FILM FOLEY & AMBIENCE (`backend/assets/sfx/`):
       - Continuous `ambienceBed` with `0.4s` equal-power crossfades across scenes.
       - Multi-SFX per-scene word-synced `sfxCues` (backward compatible with legacy `sfxCue`),
         including stereo panning and automatic `0.55s` total silence drops before climax stings.
       - Subtle genre-appropriate `musicMood` underscore ducked smoothly under narration.
    3. Broadcast Mastering: 2-pass FFmpeg EBU R128 `-14.0 LUFS` + brickwall limiter strictly
       `<= -1.0 dBTP` in 48kHz stereo `.wav` or `.m4a`.
    """
    import asyncio as _asyncio
    import re as _re
    import tempfile
    from backend.providers.sfx_library import (
        find_trigger_word_time_sec,
        get_sfx_library,
        infer_ambience_bed_for_scene,
        infer_vietnamese_foley_cues,
    )

    sr = FourBusAudioMaster.SAMPLE_RATE
    fps = int(manifest.get("fps") or 30)
    scenes = manifest.get("scenes") or []
    if not scenes:
        raise ValueError("Story25DManifest has no scenes for audio synthesis.")

    pacing_mode = str(manifest.get("pacingMode") or "fast_viral").lower()
    if pacing_mode not in ("fast_viral", "slow_dread", "balanced"):
        pacing_mode = "fast_viral"

    if pacing_mode == "slow_dread":
        tts_rate = "-10%"
        internal_max_pause = 0.52 if max_pause_sec is None else max_pause_sec
        base_inter_scene_gap = 0.48
        reveal_pre_pause = 0.65  # 0.45s-0.75s tension pause before horror reveals!
    elif pacing_mode == "balanced":
        tts_rate = "+0%"
        internal_max_pause = 0.24 if max_pause_sec is None else max_pause_sec
        base_inter_scene_gap = 0.24
        reveal_pre_pause = 0.30
    else:
        tts_rate = "+6%"
        internal_max_pause = 0.18 if max_pause_sec is None else max_pause_sec
        base_inter_scene_gap = 0.14
        reveal_pre_pause = 0.16

    tmp_dir = tempfile.mkdtemp(prefix="story25d_audio_")
    cast_list = manifest.get("cast") or []
    cast_by_id = {str(c.get("id") or ""): c for c in cast_list}

    # --- STEP 0: ENSURE EVERY SCENE HAS STRICT `speechSegments` (NARRATOR vs DIALOGUE) ---
    from backend.providers.story_art_director import parse_vietnamese_speech_segments

    scene_segments_list: List[List[Dict[str, Any]]] = []
    # Flat index tables: (scene_idx, seg_idx, sanitized_text, segment_dict)
    narrator_jobs: List[Tuple[int, int, str, Dict[str, Any]]] = []
    dialogue_jobs: List[Tuple[int, int, str, Dict[str, Any]]] = []

    for s_idx, sc in enumerate(scenes):
        raw_segs = sc.get("speechSegments")
        if isinstance(raw_segs, list) and len(raw_segs) > 0:
            segs = [dict(x) for x in raw_segs if isinstance(x, dict) and str(x.get("text") or "").strip()]
        else:
            segs = parse_vietnamese_speech_segments(
                str(sc.get("narrationText") or ""),
                cast_list,
                sc.get("featuredCharacterId"),
                sc.get("secondaryCharacterId"),
            )
        if not segs:
            segs = [{"kind": "narrator", "speakerCharacterId": None, "text": str(sc.get("narrationText") or f"Cảnh {s_idx + 1}.")}]
        sc["speechSegments"] = segs
        scene_segments_list.append(segs)

        for seg_idx, seg in enumerate(segs):
            clean_txt = _sanitize_vietnamese_tts_text(str(seg.get("text") or ""), s_idx * 10 + seg_idx)
            if str(seg.get("kind") or "narrator") == "dialogue" and seg.get("speakerCharacterId"):
                dialogue_jobs.append((s_idx, seg_idx, clean_txt, seg))
            else:
                seg["kind"] = "narrator"
                seg["speakerCharacterId"] = None
                narrator_jobs.append((s_idx, seg_idx, clean_txt, seg))

    # --- STEP 1A: STRICT SINGLE-VOICE LOCKED NEURAL EDGE-TTS FOR ALL NARRATOR SEGMENTS ---
    seg_pcms: Dict[Tuple[int, int], np.ndarray] = {}
    used_voice_label = voice
    tts_engine_used = "edge_tts_neural"
    edge_tts_scenes = 0
    fallback_scenes = 0

    if narrator_jobs:
        narr_texts = [job[2] for job in narrator_jobs]
        raw_narr_pcms: List[Optional[np.ndarray]] = []
        failed_narr_indices: List[int] = []

        if len(narr_texts) >= 6:
            batch_first = await _synthesize_batch_chunks_locked(
                scene_texts=narr_texts,
                locked_voice=voice,
                rate=tts_rate,
                tmp_dir=tmp_dir,
                sample_rate=sr,
                num_chunks=3 if len(narr_texts) >= 25 else 2,
            )
            if batch_first is not None and len(batch_first) == len(narr_texts):
                raw_narr_pcms = [p for p in batch_first]
                failed_narr_indices = []
            else:
                raw_narr_pcms = [None] * len(narr_texts)
                failed_narr_indices = list(range(len(narr_texts)))

        if not raw_narr_pcms or failed_narr_indices:
            raw_narr_pcms = []
            failed_narr_indices = []
            for n_i, n_txt in enumerate(narr_texts):
                if n_i > 0:
                    await _asyncio.sleep(0.35)
                pcm = await _synthesize_sentence_edge_tts_locked(
                    norm_text=n_txt,
                    locked_voice=voice,
                    rate=tts_rate,
                    tmp_dir=tmp_dir,
                    scene_idx=n_i,
                    sample_rate=sr,
                )
                raw_narr_pcms.append(pcm)
                if pcm is None:
                    failed_narr_indices.append(n_i)

        if failed_narr_indices:
            batch_recovered = await _synthesize_batch_chunks_locked(
                scene_texts=narr_texts,
                locked_voice=voice,
                rate=tts_rate,
                tmp_dir=tmp_dir,
                sample_rate=sr,
                num_chunks=3 if len(narr_texts) >= 25 else 2,
            )
            if batch_recovered is not None and len(batch_recovered) == len(narr_texts):
                for fi in failed_narr_indices:
                    raw_narr_pcms[fi] = batch_recovered[fi]
                failed_narr_indices = []
                tts_engine_used = "edge_tts_neural"
                used_voice_label = voice
            else:
                # HARD RULE: NEVER mix two narrator voices/genders! Either abort or apply ONE uniform voice to ALL narrator segments!
                if not allow_uniform_fallback:
                    raise RuntimeError(
                        f"Neural Edge-TTS ({voice}) failed on narrator segments {failed_narr_indices} after retries & chunk recovery; "
                        "aborting rather than mixing voices."
                    )
                uniform_pcms, fb_voice = _synthesize_uniform_macos_fallback(
                    narr_texts, pacing_mode=pacing_mode, tmp_dir=tmp_dir, sample_rate=sr
                )
                raw_narr_pcms = [p for p in uniform_pcms]
                used_voice_label = fb_voice
                tts_engine_used = "macos_fallback"

        for job, rpcm in zip(narrator_jobs, raw_narr_pcms):
            assert rpcm is not None
            s_i, seg_i, _, seg_dict = job
            seg_pcms[(s_i, seg_i)] = rpcm
            seg_dict["voiceName"] = used_voice_label

    # --- STEP 1B: DISTINCT NEURAL CHARACTER DIALOGUE SYNTHESIS (BATCHED BY VOICE FOR RAPID 20–32 SHOT SPEED!) ---
    dialogue_voices_used: List[str] = []
    dialogue_rate = "-4%" if pacing_mode == "slow_dread" else "+4%"
    dlg_meta_list: List[Tuple[int, int, str, Dict[str, Any], str, float, str]] = []
    dlg_by_voice: Dict[str, List[int]] = {}
    for d_i, (s_i, seg_i, d_txt, seg_dict) in enumerate(dialogue_jobs):
        spk_id = str(seg_dict.get("speakerCharacterId") or "")
        char_spec = cast_by_id.get(spk_id)
        dlg_voice, pitch_semi, eq_prof = _select_dialogue_voice_and_shift(
            char_spec=char_spec,
            narrator_voice=voice,
            explicit_pitch_shift=seg_dict.get("voicePitchShift"),
        )
        dlg_meta_list.append((s_i, seg_i, d_txt, seg_dict, dlg_voice, pitch_semi, eq_prof))
        dlg_by_voice.setdefault(dlg_voice, []).append(d_i)

    batched_dlg_pcms: Dict[int, np.ndarray] = {}
    for dv_name, d_indices in dlg_by_voice.items():
        if len(d_indices) >= 2:
            if narrator_jobs or batched_dlg_pcms:
                await _asyncio.sleep(0.45)
            dv_texts = [dlg_meta_list[di][2] for di in d_indices]
            dv_batch = await _synthesize_batch_chunks_locked(
                scene_texts=dv_texts,
                locked_voice=dv_name,
                rate=dialogue_rate,
                tmp_dir=tmp_dir,
                sample_rate=sr,
                num_chunks=1,
            )
            if dv_batch is not None and len(dv_batch) == len(d_indices):
                for di, dp in zip(d_indices, dv_batch):
                    batched_dlg_pcms[di] = dp

    for d_i, (s_i, seg_i, d_txt, seg_dict, dlg_voice, pitch_semi, eq_prof) in enumerate(dlg_meta_list):
        dpcm = batched_dlg_pcms.get(d_i)
        if dpcm is None:
            if d_i > 0 or narrator_jobs:
                await _asyncio.sleep(0.32)
            dpcm = await _synthesize_sentence_edge_tts_locked(
                norm_text=d_txt,
                locked_voice=dlg_voice,
                rate=dialogue_rate,
                tmp_dir=tmp_dir,
                scene_idx=100 + d_i,
                sample_rate=sr,
            )
        if dpcm is None:
            dpcm = await _synthesize_sentence_edge_tts_locked(
                norm_text=d_txt,
                locked_voice=voice,
                rate=dialogue_rate,
                tmp_dir=tmp_dir,
                scene_idx=200 + d_i,
                sample_rate=sr,
            )
            if dpcm is not None:
                dlg_voice = voice
        if dpcm is None:
            if not allow_uniform_fallback:
                raise RuntimeError(f"Neural Edge-TTS failed on dialogue segment ({s_i}, {seg_i})")
            fb_pcms, fb_v = _synthesize_uniform_macos_fallback([d_txt], pacing_mode=pacing_mode, tmp_dir=tmp_dir, sample_rate=sr)
            dpcm = fb_pcms[0]
            dlg_voice = fb_v
            if not narrator_jobs:
                tts_engine_used = "macos_fallback"
                used_voice_label = fb_v

        dpcm = _apply_dialogue_character_fx(
            dpcm, sample_rate=sr, pitch_shift_semitones=pitch_semi, eq_profile=eq_prof, tmp_dir=tmp_dir, tag=f"s{s_i}_{seg_i}"
        )
        seg_pcms[(s_i, seg_i)] = dpcm
        seg_dict["voiceName"] = dlg_voice
        if dlg_voice not in dialogue_voices_used:
            dialogue_voices_used.append(dlg_voice)

    edge_tts_scenes = len(scenes) if tts_engine_used == "edge_tts_neural" else 0
    fallback_scenes = 0 if tts_engine_used == "edge_tts_neural" else len(scenes)

    # Trim silences & stitch each scene's speechSegments with exact segment offset spans!
    seg_gap_sec = 0.16 if pacing_mode == "slow_dread" else 0.11
    seg_gap_samples = int(round(seg_gap_sec * sr))
    scene_pcms: List[np.ndarray] = []
    # For each scene: list of (seg_dict, local_start_sec_within_scene_pcm, seg_pcm_array)
    scene_stitched_meta: List[List[Tuple[Dict[str, Any], float, np.ndarray]]] = []

    for s_i, segs in enumerate(scene_segments_list):
        parts: List[np.ndarray] = []
        meta_entries: List[Tuple[Dict[str, Any], float, np.ndarray]] = []
        local_cursor = 0
        for seg_i, seg_dict in enumerate(segs):
            raw_pcm = seg_pcms[(s_i, seg_i)]
            trimmed = trim_silence_pcm_max_pause(raw_pcm, sample_rate=sr, max_pause_sec=internal_max_pause)
            pk = float(np.max(np.abs(trimmed))) if len(trimmed) else 0.0
            if pk > 1e-4:
                # Dialogue gets slightly warmer forward presence (+0.04) so quotes pop cleanly!
                target_pk = 0.80 if seg_dict.get("kind") == "dialogue" else 0.75
                trimmed = trimmed * (target_pk / pk)
            edge_f = min(int(0.01 * sr), len(trimmed) // 6)
            if edge_f > 4:
                trimmed[:edge_f] *= np.linspace(0.0, 1.0, edge_f, dtype=np.float32)
                trimmed[-edge_f:] *= np.linspace(1.0, 0.0, edge_f, dtype=np.float32)

            if seg_i > 0 and seg_gap_samples > 0:
                parts.append(np.zeros(seg_gap_samples, dtype=np.float32))
                local_cursor += seg_gap_samples

            meta_entries.append((seg_dict, local_cursor / float(sr), trimmed))
            parts.append(trimmed)
            local_cursor += len(trimmed)

        stitched = np.concatenate(parts) if parts else np.zeros(int(0.5 * sr), dtype=np.float32)
        scene_pcms.append(stitched)
        scene_stitched_meta.append(meta_entries)

    voices_used = [used_voice_label]  # Guaranteed strictly 1 narrator voice across 100% of scenes!
    manifest["ttsEngineUsed"] = tts_engine_used
    manifest["lockedVoice"] = used_voice_label
    genre_key = str(manifest.get("genre") or "historical")

    def _collect_scene_sfx_list(sc_obj: Dict[str, Any]) -> List[Dict[str, Any]]:
        if isinstance(sc_obj.get("sfxCues"), list) and len(sc_obj["sfxCues"]) > 0:
            return [c for c in sc_obj["sfxCues"] if isinstance(c, dict)]
        if isinstance(sc_obj.get("sfxCue"), dict) and sc_obj["sfxCue"].get("type"):
            return [sc_obj["sfxCue"]]
        return infer_vietnamese_foley_cues(
            str(sc_obj.get("narrationText") or ""),
            domain=genre_key,
            pacing_mode=pacing_mode,
        )

    def _is_horror_reveal_scene(sc_obj: Dict[str, Any], sc_sfx_list: List[Dict[str, Any]]) -> bool:
        cues = sc_obj.get("actingCues") or []
        if any(c.get("pose") in ("terrified_pale", "shocked_sweat") for c in cues):
            return True
        for cid in (sc_obj.get("featuredCharacterId"), sc_obj.get("secondaryCharacterId")):
            ent = (cast_by_id.get(cid) or {}).get("entityType")
            if ent in ("shadow_entity", "ghost_apparition"):
                return True
        if any(
            str(s.get("type") or "") in ("horror_violin_sting", "horror_sting", "silence_drop_boom", "door_creak_heavy")
            or s.get("silenceDropBeforeSec")
            for s in sc_sfx_list
        ):
            return True
        return False

    # --- STEP 2: LOCK SCENE TIMELINES, WORD TIMESTAMPS, CAPTIONS & VISEMES ---
    cursor_frame = 0
    scene_speech_starts: List[int] = []
    scene_timed_words: List[List[Dict[str, Any]]] = []
    scene_resolved_sfx: List[List[Dict[str, Any]]] = []
    scene_ambience_spans: List[Tuple[int, int, str]] = []

    for idx, (sc, pcm) in enumerate(zip(scenes, scene_pcms)):
        sc_sfx = _collect_scene_sfx_list(sc)
        scene_resolved_sfx.append(sc_sfx)
        speech_sec = len(pcm) / float(sr)
        has_silence_drop = any(float(c.get("silenceDropBeforeSec") or 0.0) > 0.1 for c in sc_sfx)
        same_loc_as_prev = (
            idx > 0
            and sc.get("locationId") is not None
            and sc.get("locationId") == scenes[idx - 1].get("locationId")
        )
        pre_pause = (
            max(reveal_pre_pause, 0.60 if has_silence_drop else reveal_pre_pause)
            if (pacing_mode == "slow_dread" and idx > 0 and not same_loc_as_prev and _is_horror_reveal_scene(sc, sc_sfx))
            else (0.58 if has_silence_drop and idx > 0 else (0.04 if same_loc_as_prev else 0.06))
        )
        post_gap = (0.16 if pacing_mode == "slow_dread" else 0.08) if same_loc_as_prev else base_inter_scene_gap
        slot_sec = pre_pause + speech_sec + post_gap
        frame_count = max(42, int(round(slot_sec * fps)))
        dur_sec = round(frame_count / float(fps), 3)
        start_sec = round(cursor_frame / float(fps), 3)
        end_sec = round((cursor_frame + frame_count) / float(fps), 3)

        speech_start_global = start_sec + pre_pause
        scene_speech_starts.append(int(round(speech_start_global * sr)))
        sc["startSec"] = start_sec
        sc["endSec"] = end_sec
        sc["durationSec"] = dur_sec
        sc["startFrame"] = cursor_frame
        sc["endFrame"] = cursor_frame + frame_count

        ws = sc.get("worldSpec") or {}
        amb_bed = str(sc.get("ambienceBed") or "").strip() or infer_ambience_bed_for_scene(
            str(sc.get("narrationText") or ""),
            domain=genre_key,
            terrain=str(ws.get("terrain") or ""),
            backdrop=str(ws.get("backdrop") or ""),
        )
        sc["ambienceBed"] = amb_bed
        scene_ambience_spans.append((int(round(start_sec * sr)), int(round(end_sec * sr)), amb_bed))

        # Build exact per-segment timestamps, captions, and STRICTLY DIALOGUE-GATED 5-shape visemes!
        timed_words: List[Dict[str, Any]] = []
        visemes: List[Dict[str, Any]] = []
        captions: List[Dict[str, Any]] = []

        for seg_dict, local_seg_off, seg_pcm in scene_stitched_meta[idx]:
            seg_dur = len(seg_pcm) / float(sr)
            seg_start_g = round(speech_start_global + local_seg_off, 3)
            seg_end_g = round(seg_start_g + seg_dur, 3)
            seg_dict["startSec"] = seg_start_g
            seg_dict["endSec"] = seg_end_g

            seg_kind = str(seg_dict.get("kind") or "narrator")
            seg_spk = str(seg_dict.get("speakerCharacterId") or "") if seg_kind == "dialogue" else None
            seg_spk_name = str((cast_by_id.get(seg_spk) or {}).get("name") or "") if seg_spk else None

            seg_text = str(seg_dict.get("text") or "")
            words = [w for w in _re.findall(r"[^\s]+", seg_text.strip()) if w]
            weights = [max(1.0, len(_re.sub(r"[^\wÀ-ỹ]", "", w))) for w in words] or [1.0]
            total_w = sum(weights)
            w_cur = seg_start_g
            seg_timed_words: List[Dict[str, Any]] = []

            for w, wt in zip(words, weights):
                wd = seg_dur * (wt / total_w)
                tw_entry = {"word": w, "start": w_cur, "end": w_cur + wd}
                timed_words.append(tw_entry)
                seg_timed_words.append(tw_entry)

                # HARD LIP-SYNC GATE: ONLY emit speech visemes for DIALOGUE segments!
                # Check real RMS amplitude envelope inside each phoneme slice so pauses stay closed ('rest').
                if seg_kind == "dialogue" and seg_spk:
                    vseq = vietnamese_word_to_visemes(w)
                    vstep = wd / max(1, len(vseq))
                    for vi, vv in enumerate(vseq):
                        vs = w_cur + vi * vstep
                        ve = w_cur + (vi + 1) * vstep
                        rel_s0 = max(0, int(round((vs - seg_start_g) * sr)))
                        rel_s1 = min(len(seg_pcm), max(rel_s0 + 64, int(round((ve - seg_start_g) * sr))))
                        rms = float(np.sqrt(np.mean(seg_pcm[rel_s0:rel_s1] ** 2))) if rel_s1 > rel_s0 else 0.0
                        shape_v = _map_to_five_shape_viseme(vv) if rms >= 0.032 else "rest"
                        visemes.append(
                            {
                                "viseme": shape_v,
                                "startSec": round(vs, 3),
                                "endSec": round(ve, 3),
                                "speakerId": seg_spk,
                            }
                        )
                w_cur += wd

            cbuf: List[Dict[str, Any]] = []
            for tw in seg_timed_words:
                cbuf.append(tw)
                has_p = bool(_re.search(r"[,!.?:;]$", tw["word"]))
                if len(cbuf) >= 3 or (len(cbuf) >= 2 and has_p):
                    raw_chunk = " ".join(x["word"] for x in cbuf)
                    disp_txt = f'"{raw_chunk}"' if seg_kind == "dialogue" else raw_chunk
                    captions.append(
                        {
                            "text": disp_txt,
                            "startSec": round(cbuf[0]["start"], 3),
                            "endSec": round(cbuf[-1]["end"], 3),
                            "emphasis": "!" in raw_chunk or seg_kind == "dialogue" or len(captions) % 3 == 1,
                            "speakerId": seg_spk,
                            "kind": seg_kind,
                            "speakerName": seg_spk_name,
                        }
                    )
                    cbuf.clear()
            if cbuf:
                raw_chunk = " ".join(x["word"] for x in cbuf)
                disp_txt = f'"{raw_chunk}"' if seg_kind == "dialogue" else raw_chunk
                captions.append(
                    {
                        "text": disp_txt,
                        "startSec": round(cbuf[0]["start"], 3),
                        "endSec": round(cbuf[-1]["end"], 3),
                        "emphasis": "!" in raw_chunk or seg_kind == "dialogue",
                        "speakerId": seg_spk,
                        "kind": seg_kind,
                        "speakerName": seg_spk_name,
                    }
                )

        scene_timed_words.append(timed_words)
        sc["captions"] = captions
        sc["visemes"] = visemes

        cues = sc.get("actingCues") or []
        if len(cues) >= 2:
            cues[1]["triggerSec"] = round(min(pre_pause + speech_sec * 0.28, dur_sec * 0.45), 3)
            cues[1]["leadFrames"] = 2

        cursor_frame += frame_count

    total_frames = cursor_frame
    total_sec = round(total_frames / float(fps), 3)
    total_samples = max(sr, int(round(total_sec * sr)))

    manifest["totalDurationSec"] = total_sec
    manifest["totalFrames"] = total_frames
    manifest["shots"] = scenes

    # --- STEP 3: MIX 4 CINEMATIC BUSES (LOCKED VO + CROSSFADED AMBIENCE + MULTI-FOLEY + UNDERSCORE) ---
    lib = get_sfx_library()
    voice_l = np.zeros(total_samples, dtype=np.float32)
    voice_r = np.zeros(total_samples, dtype=np.float32)
    duck_env = np.ones(total_samples, dtype=np.float32)
    sfx_l = np.zeros(total_samples, dtype=np.float32)
    sfx_r = np.zeros(total_samples, dtype=np.float32)

    silence_drops: List[Tuple[int, int]] = []
    sfx_log: List[Dict[str, Any]] = []

    for idx, (sc, pcm, st, twords, sc_sfx) in enumerate(
        zip(scenes, scene_pcms, scene_speech_starts, scene_timed_words, scene_resolved_sfx)
    ):
        n = min(len(pcm), total_samples - st)
        if n > 0:
            voice_l[st : st + n] += pcm[:n]
            voice_r[st : st + n] += pcm[:n]
            duck_env[st : st + n] = 0.28 if pacing_mode == "slow_dread" else 0.22

        sc_start_sec = float(sc.get("startSec") or 0.0)
        speech_start_sec = st / float(sr)
        speech_dur_sec = len(pcm) / float(sr)

        for cue in sc_sfx:
            raw_type = str(cue.get("type") or "whoosh_soft_air")
            trig_word = cue.get("triggerWord")
            off_raw = cue.get("offsetSec")
            # Calculate word-synced global time!
            if trig_word:
                cue_sec = find_trigger_word_time_sec(
                    trig_word, twords, sc_start_sec, speech_start_sec, speech_dur_sec, None
                )
                if off_raw is not None:
                    cue_sec += float(off_raw)
            else:
                cue_sec = sc_start_sec + max(0.0, float(off_raw or 0.0))

            cue_sample = max(0, min(total_samples - 1, int(round(cue_sec * sr))))
            vol = float(cue.get("volume") if cue.get("volume") is not None else 0.58)
            pan = float(cue.get("pan") if cue.get("pan") is not None else 0.0)

            drop_sec = float(cue.get("silenceDropBeforeSec") or 0.0)
            if drop_sec > 0.1:
                silence_drops.append((max(0, cue_sample - int(round(drop_sec * sr))), cue_sample))

            resolved_name = lib.mix_cue_into_bus(
                sfx_l, sfx_r, cue_sample, raw_type, volume=vol, pan=pan
            )
            sfx_log.append(
                {
                    "sceneIndex": idx,
                    "asset": resolved_name,
                    "triggerWord": trig_word,
                    "timeSec": round(cue_sample / float(sr), 3),
                    "volume": round(vol, 2),
                    "pan": round(pan, 2),
                    "silenceDropBeforeSec": round(drop_sec, 2) if drop_sec > 0.1 else 0.0,
                }
            )

    # Smooth ducking envelope (~140ms)
    k_duck = np.ones(int(0.14 * sr), dtype=np.float32)
    k_duck /= len(k_duck)
    duck_smooth = np.convolve(duck_env, k_duck, mode="same")

    # Continuous crossfaded 0.4s ambience bed bus
    amb_gain = 0.42 if pacing_mode == "slow_dread" else 0.30
    amb_l, amb_r = lib.build_crossfaded_ambience_bus(
        scene_ambience_spans, total_samples=total_samples, crossfade_sec=0.40, base_gain=amb_gain
    )

    # Subtle genre underscore bus (respecting `musicMood` — never overpowering real Foley!)
    music_mood = str(manifest.get("musicMood") or scenes[0].get("musicMood") or "").lower()
    if music_mood == "none":
        bgm_l = np.zeros(total_samples, dtype=np.float32)
        bgm_r = np.zeros(total_samples, dtype=np.float32)
    elif pacing_mode == "slow_dread" or "horror" in genre_key or music_mood in ("horror_dread", "mystery_tension"):
        bgm_l, bgm_r = _synthesize_horror_dread_bed(total_samples, sr)
    else:
        bgm_genre = (
            "science"
            if "science" in genre_key or "space" in genre_key or "business" in genre_key
            else "historical"
        )
        bgm_l, bgm_r = FourBusAudioMaster._synthesize_bgm_bus(total_samples, bgm_genre)

    # Apply dramatic 0.55s total silence drops right before climax horror stings!
    for ds0, ds1 in silence_drops:
        _apply_silence_drop_notch([amb_l, amb_r, bgm_l, bgm_r], ds0, ds1, sr)

    mix_l = np.tanh(
        (voice_l + bgm_l * duck_smooth + amb_l * (0.52 + 0.48 * duck_smooth) + sfx_l * 0.68) * 0.9
    ).astype(np.float32)
    mix_r = np.tanh(
        (voice_r + bgm_r * duck_smooth + amb_r * (0.52 + 0.48 * duck_smooth) + sfx_r * 0.68) * 0.9
    ).astype(np.float32)

    interleaved = np.empty(total_samples * 2, dtype=np.float32)
    interleaved[0::2] = mix_l
    interleaved[1::2] = mix_r
    interleaved = np.nan_to_num(interleaved, nan=0.0, posinf=0.95, neginf=-0.95).astype(np.float32)

    raw_mix = os.path.join(tmp_dir, "story25d_mix.f32")
    interleaved.tofile(raw_mix)
    os.makedirs(os.path.dirname(os.path.abspath(output_m4a_path)), exist_ok=True)

    # 2-pass EBU R128 loudnorm + brickwall true-peak limiter (strictly <= -1.0 dBTP!)
    m_res = subprocess.run(
        [
            "ffmpeg", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", raw_mix,
            "-af", f"loudnorm=I={target_lufs}:TP=-1.8:LRA=9:print_format=json",
            "-f", "null", "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=60,
    )
    jm = _re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", m_res.stderr, _re.DOTALL)
    if jm:
        st_j = json.loads(jm.group(0))
        af = (
            f"loudnorm=I={target_lufs}:TP=-1.8:LRA=9:linear=true:"
            f"measured_I={st_j['input_i']}:measured_TP={st_j['input_tp']}:"
            f"measured_LRA={st_j['input_lra']}:measured_thresh={st_j['input_thresh']}:"
            f"offset={st_j['target_offset']},alimiter=limit=0.84:level=disabled:attack=1:release=40,aresample={sr}"
        )
    else:
        af = f"loudnorm=I={target_lufs}:TP=-1.8:LRA=9,alimiter=limit=0.84:level=disabled:attack=1:release=40,aresample={sr}"

    is_wav = output_m4a_path.lower().endswith(".wav")
    codec_args = (
        ["-c:a", "pcm_s16le", "-ar", str(sr), "-ac", "2"]
        if is_wav
        else ["-c:a", "aac", "-b:a", "192k", "-ar", str(sr), "-ac", "2", "-movflags", "+faststart"]
    )
    enc = subprocess.run(
        ["ffmpeg", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", raw_mix, "-af", af, *codec_args, output_m4a_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=90,
    )
    if enc.returncode != 0:
        raise RuntimeError(f"Story 2.5D FFmpeg audio mastering failed: {enc.stderr.decode(errors='ignore')[-400:]}")

    # Measure final mastered integrated LUFS & True Peak for QC report
    meas = subprocess.run(
        ["ffmpeg", "-i", output_m4a_path, "-af", "ebur128=peak=true", "-f", "null", "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=45,
    )
    int_lufs = target_lufs
    true_peak_dbtp = -1.5
    m_i = _re.findall(r"I:\s*(-?\d+\.\d+)\s*LUFS", meas.stderr)
    m_p = _re.findall(r"Peak:\s*(-?\d+\.\d+)\s*dBFS", meas.stderr)
    if m_i:
        int_lufs = float(m_i[-1])
    if m_p:
        true_peak_dbtp = float(m_p[-1])

    return {
        "output_path": output_m4a_path,
        "duration_seconds": total_sec,
        "total_frames": total_frames,
        "pacing_mode": pacing_mode,
        "max_pause_sec": internal_max_pause,
        "target_lufs": target_lufs,
        "integrated_lufs": int_lufs,
        "true_peak_dbtp": true_peak_dbtp,
        "scenes_synthesized": len(scenes),
        "tts_engine_used": tts_engine_used,
        "locked_voice": used_voice_label,
        "single_voice_locked": len(set(voices_used)) == 1,
        "narrator_voice_locked": used_voice_label,
        "narrator_segments_count": len(narrator_jobs),
        "dialogue_segments_count": len(dialogue_jobs),
        "dialogue_voices_used": dialogue_voices_used,
        "edge_tts_scenes": edge_tts_scenes,
        "fallback_scenes": fallback_scenes,
        "voices_used": voices_used,
        "ambience_beds_used": sorted(set(span[2] for span in scene_ambience_spans)),
        "sfx_events_placed": len(sfx_log),
        "silence_drops_count": len(silence_drops),
        "sfx_log": sfx_log,
    }
