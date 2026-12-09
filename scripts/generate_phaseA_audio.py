#!/usr/bin/env python3
"""
Phase A 10-second Vietnamese Audio & Word-Timestamp Generator.

Synthesizes 3 genuine Vietnamese narration beats via Edge-TTS, trims silences
to <= 0.18s, aligns beats to the 10.00s benchmark timeline (0.0-3.5s, 3.5-6.5s,
6.5-10.0s), masters 4 audio buses (VO + canyon wind ambience + ducked BGM +
2 motivated SFX hits) to -14 LUFS / -1.0 dBTP via FFmpeg, and exports:
  - frontend/public/phaseA_audio.m4a
  - artifacts/phaseA_ricks_demo/phaseA_audio.m4a
  - frontend/src/engine25d/phaseAAudioData.ts (word timings + 1-3 word captions + visemes)
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import edge_tts
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from backend.providers.audio_mastering import vietnamese_word_to_visemes

SAMPLE_RATE = 48000
TOTAL_DURATION_SEC = 10.0
TOTAL_SAMPLES = int(TOTAL_DURATION_SEC * SAMPLE_RATE)

VOICE = "vi-VN-NamMinhNeural"

BEATS = [
    {
        "id": "beat1",
        "speaker": "engineer",
        "text": "Giữa hẻm núi đá đỏ, kỹ sư trẻ phát hiện sai số chết người.",
        "rate": "+8%",
        "pitch": "+0Hz",
        "start_sec": 0.08,
        "max_end_sec": 3.44,
    },
    {
        "id": "beat2",
        "speaker": "boss",
        "text": "Gã quản đốc nổi điên gào thét, mặc kệ cây cầu sắp sập!",
        "rate": "+12%",
        "pitch": "+2Hz",
        "start_sec": 3.58,
        "max_end_sec": 6.44,
    },
    {
        "id": "beat3",
        "speaker": "engineer",
        "text": "Cậu chỉ mỉm cười, chỉ tay vào chốt sắt đã tháo từ đêm qua.",
        "rate": "+8%",
        "pitch": "-1Hz",
        "start_sec": 6.58,
        "max_end_sec": 9.88,
    },
]


async def synthesize_beat_tts(
    text: str, out_mp3: Path, rate: str, pitch: str
) -> List[Dict[str, Any]]:
    """Synthesizes Vietnamese speech via Edge-TTS following tts_engine.py conventions."""
    comm_kwargs: Dict[str, Any] = {}
    if rate and rate != "+0%":
        comm_kwargs["rate"] = rate
    if pitch and pitch != "+0Hz":
        comm_kwargs["pitch"] = pitch

    clean_text = text.strip()
    if clean_text and clean_text[-1] not in (".", "!", "?", ";", ":", ","):
        clean_text += "."

    communicate = edge_tts.Communicate(text=clean_text, voice=VOICE, **comm_kwargs)
    word_boundaries: List[Dict[str, Any]] = []
    audio_chunks = bytearray()

    try:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                audio_chunks.extend(chunk["data"])
            elif ctype == "WordBoundary":
                offset_sec = float(chunk["offset"]) / 1e7
                dur_sec = float(chunk["duration"]) / 1e7
                word_boundaries.append(
                    {
                        "word": str(chunk["text"]).strip(),
                        "start": offset_sec,
                        "end": offset_sec + dur_sec,
                    }
                )
    except Exception:
        # Retry with default prosody if custom pitch/rate rejected by Edge-TTS
        audio_chunks.clear()
        word_boundaries.clear()
        communicate = edge_tts.Communicate(text=clean_text, voice=VOICE)
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                audio_chunks.extend(chunk["data"])

    if len(audio_chunks) < 1024:
        raise RuntimeError(f"Edge-TTS produced empty/invalid audio for: {text}")

    out_mp3.write_bytes(bytes(audio_chunks))
    return word_boundaries


def decode_mono_f32(path: Path) -> np.ndarray:
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(path),
        "-f",
        "f32le",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE),
        "-",
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    return np.frombuffer(res.stdout, dtype=np.float32).copy()


def trim_silences_pcm(
    pcm: np.ndarray,
    max_internal_silence_sec: float = 0.16,
    threshold_db: float = -36.0,
) -> Tuple[np.ndarray, List[Tuple[float, float, float]]]:
    """
    Trims leading/trailing silence and caps internal silences to <= max_internal_silence_sec.
    Returns (trimmed_pcm, mapping_segments) where each segment is (orig_start_s, orig_end_s, new_start_s).
    """
    win = int(0.01 * SAMPLE_RATE)  # 10ms frames
    thresh = 10.0 ** (threshold_db / 20.0)
    n_frames = len(pcm) // win
    if n_frames == 0:
        return pcm, [(0.0, len(pcm) / SAMPLE_RATE, 0.0)]

    rms = np.array(
        [
            float(np.sqrt(np.mean(pcm[i * win : (i + 1) * win] ** 2) + 1e-12))
            for i in range(n_frames)
        ],
        dtype=np.float32,
    )
    voiced = rms >= thresh

    # Dilate voiced mask by 30ms padding on each side to protect plosives/consonants
    pad = 3
    padded = voiced.copy()
    for i in range(n_frames):
        if voiced[i]:
            padded[max(0, i - pad) : min(n_frames, i + pad + 1)] = True

    active_indices = np.where(padded)[0]
    if len(active_indices) == 0:
        return pcm, [(0.0, len(pcm) / SAMPLE_RATE, 0.0)]

    first_f = int(active_indices[0])
    last_f = int(active_indices[-1]) + 1

    # Walk from first_f to last_f, capping any unvoiced gap to <= max_internal_silence_sec
    max_gap_frames = int(max_internal_silence_sec / 0.01)
    kept_ranges: List[Tuple[int, int]] = []
    cur = first_f
    while cur < last_f:
        if padded[cur]:
            start = cur
            while cur < last_f and padded[cur]:
                cur += 1
            kept_ranges.append((start, cur))
        else:
            start = cur
            while cur < last_f and not padded[cur]:
                cur += 1
            gap_len = cur - start
            if gap_len <= max_gap_frames:
                kept_ranges.append((start, cur))
            else:
                kept_ranges.append((start, start + max_gap_frames))

    # Merge contiguous ranges
    merged: List[Tuple[int, int]] = []
    for s, e in kept_ranges:
        if merged and s == merged[-1][1]:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))

    chunks: List[np.ndarray] = []
    mapping: List[Tuple[float, float, float]] = []
    new_cursor_samples = 0
    for s_f, e_f in merged:
        s_smp = s_f * win
        e_smp = min(len(pcm), e_f * win)
        seg = pcm[s_smp:e_smp].copy()
        # Tiny 3ms crossfade edges on internal cuts
        fade = min(int(0.003 * SAMPLE_RATE), len(seg) // 4)
        if fade > 4 and len(chunks) > 0:
            seg[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
            chunks[-1][-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
        mapping.append(
            (s_smp / SAMPLE_RATE, e_smp / SAMPLE_RATE, new_cursor_samples / SAMPLE_RATE)
        )
        chunks.append(seg)
        new_cursor_samples += len(seg)

    out = np.concatenate(chunks) if chunks else pcm
    return out, mapping


def remap_time(t_orig: float, mapping: List[Tuple[float, float, float]]) -> float:
    for os_s, oe_s, ns_s in mapping:
        if t_orig <= os_s:
            return ns_s
        if os_s <= t_orig <= oe_s:
            return ns_s + (t_orig - os_s)
    last_os, last_oe, last_ns = mapping[-1]
    return last_ns + (last_oe - last_os)


def time_scale_pcm_ffmpeg(pcm: np.ndarray, tempo: float, tmp_dir: Path) -> np.ndarray:
    """Adjusts speech tempo cleanly using FFmpeg atempo (pitch-preserving)."""
    raw_in = tmp_dir / "tempo_in.f32"
    pcm.astype(np.float32).tofile(raw_in)
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "f32le",
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        "1",
        "-i",
        str(raw_in),
        "-af",
        f"atempo={tempo:.4f}",
        "-f",
        "f32le",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE),
        "-",
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    return np.frombuffer(res.stdout, dtype=np.float32).copy()


def estimate_words_if_missing(text: str, dur: float) -> List[Dict[str, Any]]:
    words = [w for w in re.findall(r"[^\s]+", text) if w]
    if not words:
        return []
    weights = [max(1.0, len(re.sub(r"[^\w]", "", w))) for w in words]
    total_w = sum(weights)
    cursor = 0.0
    out = []
    for w, wt in zip(words, weights):
        d = dur * (wt / total_w)
        out.append({"word": w, "start": cursor, "end": cursor + d})
        cursor += d
    return out


def build_caption_chunks(words: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Groups words into punchy 2-3 word Shorts captions, breaking at punctuation/speakers."""
    chunks: List[Dict[str, Any]] = []
    buf: List[Dict[str, Any]] = []

    def flush():
        if not buf:
            return
        text = " ".join(item["word"] for item in buf)
        chunks.append(
            {
                "text": text,
                "start": round(buf[0]["start"], 3),
                "end": round(buf[-1]["end"], 3),
                "speaker": buf[0]["speaker"],
                "emphasis": buf[0]["speaker"] == "boss" or "!" in text or "chết người" in text.lower() or "chốt sắt" in text.lower(),
            }
        )
        buf.clear()

    for w in words:
        if buf and buf[-1]["speaker"] != w["speaker"]:
            flush()
        buf.append(w)
        has_punct = bool(re.search(r"[,!.?]$", w["word"]))
        if len(buf) >= 3 or (len(buf) >= 2 and has_punct):
            flush()
    flush()
    return chunks


def synthesize_canyon_ambience(total_samples: int) -> Tuple[np.ndarray, np.ndarray]:
    """Warm desert canyon wind + subtle distant metallic rail resonance."""
    rng = np.random.default_rng(3000)
    white = rng.standard_normal(total_samples).astype(np.float32)
    # Multi-tap smooth wind bed
    k1 = np.hanning(95).astype(np.float32)
    k1 /= np.sum(k1)
    wind = np.convolve(white, k1, mode="same")
    t = np.arange(total_samples, dtype=np.float32) / SAMPLE_RATE
    gust_l = 0.55 + 0.45 * np.sin(2.0 * np.pi * 0.22 * t + 0.4)
    gust_r = 0.55 + 0.45 * np.sin(2.0 * np.pi * 0.19 * t + 1.9)
    amb_l = wind * gust_l * 0.16
    amb_r = np.roll(wind, 211) * gust_r * 0.16
    return amb_l.astype(np.float32), amb_r.astype(np.float32)


def synthesize_cinematic_bgm(total_samples: int) -> Tuple[np.ndarray, np.ndarray]:
    """Subtle Western/historical tension underscore (warm cello-like drone + soft rhythmic pulse)."""
    t = np.arange(total_samples, dtype=np.float32) / SAMPLE_RATE
    # D minor -> Bb -> C -> A7 tension progression over 10 seconds
    segments = [
        (0.0, 3.5, (73.42, 110.0, 146.83)),     # Dm
        (3.5, 6.5, (58.27, 116.54, 174.61)),    # Bb tension
        (6.5, 10.0, (65.41, 130.81, 196.0)),    # C -> resolve
    ]
    bgm_l = np.zeros(total_samples, dtype=np.float32)
    bgm_r = np.zeros(total_samples, dtype=np.float32)

    for s_sec, e_sec, (f1, f2, f3) in segments:
        s_i = int(s_sec * SAMPLE_RATE)
        e_i = min(total_samples, int(e_sec * SAMPLE_RATE))
        seg_t = t[s_i:e_i]
        n = e_i - s_i
        env = np.minimum(1.0, np.linspace(0.0, 6.0, n, dtype=np.float32)) * np.minimum(
            1.0, np.linspace(6.0, 0.0, n, dtype=np.float32)
        )
        # Warm soft triangle-ish harmonics
        pad = (
            0.46 * np.sin(2.0 * np.pi * f1 * seg_t)
            + 0.24 * np.sin(2.0 * np.pi * f2 * seg_t)
            + 0.14 * np.sin(2.0 * np.pi * f3 * seg_t)
            + 0.07 * np.sin(2.0 * np.pi * (f2 * 2.0) * seg_t)
        ) * env
        # Subtle pulse every 0.5s
        pulse = 0.85 + 0.15 * np.sin(2.0 * np.pi * 2.0 * seg_t)
        bgm_l[s_i:e_i] = pad * pulse * 0.15
        bgm_r[s_i:e_i] = pad * (0.85 + 0.15 * np.cos(2.0 * np.pi * 2.0 * seg_t)) * 0.15

    # Gentle master fade in/out
    fi = int(0.4 * SAMPLE_RATE)
    fo = int(0.8 * SAMPLE_RATE)
    bgm_l[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    bgm_r[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    bgm_l[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    bgm_r[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    return bgm_l, bgm_r


def inject_sfx(
    sfx_l: np.ndarray, sfx_r: np.ndarray, time_sec: float, kind: str, gain: float = 0.55
) -> None:
    start = int(time_sec * SAMPLE_RATE)
    if start >= len(sfx_l):
        return
    rng = np.random.default_rng(start % 9973)

    if kind == "boss_slam":
        # Heavy comic/cinematic low thud + sharp steam hiss burst
        dur = 0.60
        n = min(int(dur * SAMPLE_RATE), len(sfx_l) - start)
        t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
        sub = np.sin(2.0 * np.pi * (105.0 * np.exp(-4.5 * t) + 38.0) * t) * np.exp(-6.2 * t)
        # Steam burst hiss
        noise = rng.standard_normal(n).astype(np.float32)
        hiss_env = np.exp(-7.0 * np.maximum(0.0, t - 0.03)) * (t >= 0.03)
        hiss = (noise - np.convolve(noise, np.ones(5) / 5.0, mode="same")) * hiss_env * 0.35
        sig = (sub * 0.95 + hiss) * gain
        sfx_l[start : start + n] += sig
        sfx_r[start : start + n] += sig * 0.96
    elif kind == "smug_click_whoosh":
        # Crisp metallic rail-pin clink + tight camera whip whoosh
        dur = 0.42
        n = min(int(dur * SAMPLE_RATE), len(sfx_l) - start)
        t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
        # Metallic pin clink (harmonic partials)
        clink = (
            0.55 * np.sin(2.0 * np.pi * 1380.0 * t) * np.exp(-26.0 * t)
            + 0.35 * np.sin(2.0 * np.pi * 2410.0 * t) * np.exp(-32.0 * t)
            + 0.45 * np.sin(2.0 * np.pi * 240.0 * t) * np.exp(-18.0 * t)
        )
        # Soft air whoosh
        noise = rng.standard_normal(n).astype(np.float32)
        whoosh = (
            np.convolve(noise, np.hanning(25) / np.sum(np.hanning(25)), mode="same")
            * np.sin(np.pi * t / dur)
            * 0.32
        )
        sig = (clink + whoosh) * gain
        sfx_l[start : start + n] += sig * 0.92
        sfx_r[start : start + n] += sig


async def main() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="phaseA_audio_"))
    voice_l = np.zeros(TOTAL_SAMPLES, dtype=np.float32)
    voice_r = np.zeros(TOTAL_SAMPLES, dtype=np.float32)
    duck_env = np.ones(TOTAL_SAMPLES, dtype=np.float32)
    all_words: List[Dict[str, Any]] = []

    print("[Phase A Audio] Synthesizing 3 Vietnamese narration beats via Edge-TTS...")
    for beat in BEATS:
        raw_mp3 = tmp_dir / f"{beat['id']}.mp3"
        wb = await synthesize_beat_tts(beat["text"], raw_mp3, beat["rate"], beat["pitch"])
        pcm = decode_mono_f32(raw_mp3)
        orig_dur = len(pcm) / SAMPLE_RATE
        trimmed, mapping = trim_silences_pcm(pcm, max_internal_silence_sec=0.16)
        trim_dur = len(trimmed) / SAMPLE_RATE

        slot_dur = beat["max_end_sec"] - beat["start_sec"]
        tempo = 1.0
        if trim_dur > slot_dur:
            tempo = min(1.35, (trim_dur / slot_dur) * 1.01)
            trimmed = time_scale_pcm_ffmpeg(trimmed, tempo, tmp_dir)
            trim_dur = len(trimmed) / SAMPLE_RATE

        # Peak-normalize each spoken clip cleanly
        pk = float(np.max(np.abs(trimmed))) if len(trimmed) else 0.0
        if pk > 1e-4:
            trimmed = trimmed * (0.78 / pk)

        # Gentle 12ms fade in/out on beat edges
        edge_f = min(int(0.012 * SAMPLE_RATE), len(trimmed) // 6)
        if edge_f > 4:
            trimmed[:edge_f] *= np.linspace(0.0, 1.0, edge_f, dtype=np.float32)
            trimmed[-edge_f:] *= np.linspace(1.0, 0.0, edge_f, dtype=np.float32)

        start_smp = int(beat["start_sec"] * SAMPLE_RATE)
        n_smp = min(len(trimmed), TOTAL_SAMPLES - start_smp)
        voice_l[start_smp : start_smp + n_smp] += trimmed[:n_smp]
        voice_r[start_smp : start_smp + n_smp] += trimmed[:n_smp]
        duck_env[start_smp : start_smp + n_smp] = 0.20

        # Map word boundaries to final beat timing
        if not wb:
            wb = estimate_words_if_missing(beat["text"], orig_dur)
        for item in wb:
            s_t = remap_time(item["start"], mapping) / tempo + beat["start_sec"]
            e_t = remap_time(item["end"], mapping) / tempo + beat["start_sec"]
            e_t = max(s_t + 0.06, min(beat["max_end_sec"], e_t))
            all_words.append(
                {
                    "word": item["word"],
                    "start": round(s_t, 3),
                    "end": round(e_t, 3),
                    "speaker": beat["speaker"],
                }
            )

        print(
            f"  - {beat['id']}: orig={orig_dur:.2f}s -> trimmed={trim_dur:.2f}s (tempo={tempo:.2f}x) @ {beat['start_sec']:.2f}s..{beat['start_sec']+trim_dur:.2f}s"
        )

    # Smooth ducking envelope (~120ms)
    k_duck = np.ones(int(0.12 * SAMPLE_RATE), dtype=np.float32)
    k_duck /= len(k_duck)
    duck_smooth = np.convolve(duck_env, k_duck, mode="same")

    amb_l, amb_r = synthesize_canyon_ambience(TOTAL_SAMPLES)
    bgm_l, bgm_r = synthesize_cinematic_bgm(TOTAL_SAMPLES)
    sfx_l = np.zeros(TOTAL_SAMPLES, dtype=np.float32)
    sfx_r = np.zeros(TOTAL_SAMPLES, dtype=np.float32)

    # Two motivated SFX hits synced directly to visual snaps!
    inject_sfx(sfx_l, sfx_r, 3.52, "boss_slam", gain=0.62)
    inject_sfx(sfx_l, sfx_r, 6.52, "smug_click_whoosh", gain=0.52)

    mix_l = voice_l + (bgm_l * duck_smooth) + (amb_l * (0.45 + 0.55 * duck_smooth)) + sfx_l
    mix_r = voice_r + (bgm_r * duck_smooth) + (amb_r * (0.45 + 0.55 * duck_smooth)) + sfx_r

    # Soft limiter before EBU R128 loudnorm
    mix_l = np.tanh(mix_l * 0.90).astype(np.float32)
    mix_r = np.tanh(mix_r * 0.90).astype(np.float32)

    interleaved = np.empty(TOTAL_SAMPLES * 2, dtype=np.float32)
    interleaved[0::2] = mix_l
    interleaved[1::2] = mix_r
    raw_mix = tmp_dir / "mix.f32"
    interleaved.tofile(raw_mix)

    out_artifact_m4a = REPO_ROOT / "artifacts" / "phaseA_ricks_demo" / "phaseA_audio.m4a"
    out_public_m4a = REPO_ROOT / "frontend" / "public" / "phaseA_audio.m4a"
    out_artifact_m4a.parent.mkdir(parents=True, exist_ok=True)
    out_public_m4a.parent.mkdir(parents=True, exist_ok=True)

    # 2-pass loudnorm (or exact single-pass linear/target -14 LUFS, -1.0 dBTP)
    # First measure via loudnorm print_format=json for ultra-accurate -14.0 LUFS!
    measure_cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "f32le",
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        "2",
        "-i",
        str(raw_mix),
        "-af",
        "loudnorm=I=-14:TP=-1.0:LRA=9:print_format=json",
        "-f",
        "null",
        "-",
    ]
    m_res = subprocess.run(measure_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
    json_match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", m_res.stderr, re.DOTALL)
    if json_match:
        stats = json.loads(json_match.group(0))
        af = (
            f"loudnorm=I=-14:TP=-1.0:LRA=9:linear=true:"
            f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
            f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
            f"offset={stats['target_offset']},aresample={SAMPLE_RATE}"
        )
    else:
        af = f"loudnorm=I=-14:TP=-1.0:LRA=9,aresample={SAMPLE_RATE}"

    encode_cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "f32le",
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        "2",
        "-i",
        str(raw_mix),
        "-af",
        af,
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        str(out_artifact_m4a),
    ]
    subprocess.run(encode_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    out_public_m4a.write_bytes(out_artifact_m4a.read_bytes())

    # Verify loudness of output file
    verify_cmd = [
        "ffmpeg",
        "-i",
        str(out_artifact_m4a),
        "-af",
        "loudnorm=I=-14:TP=-1.0:LRA=9:print_format=json",
        "-f",
        "null",
        "-",
    ]
    v_res = subprocess.run(verify_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
    v_match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", v_res.stderr, re.DOTALL)
    loudness_report = json.loads(v_match.group(0)) if v_match else {}
    print(f"[Phase A Audio] Mastered loudness: I={loudness_report.get('input_i')} LUFS, TP={loudness_report.get('input_tp')} dBTP")

    # Build captions & visemes for TypeScript engine
    captions = build_caption_chunks(all_words)
    visemes: List[Dict[str, Any]] = []
    for w in all_words:
        v_seq = vietnamese_word_to_visemes(w["word"])
        step = (w["end"] - w["start"]) / max(1, len(v_seq))
        for i, v in enumerate(v_seq):
            visemes.append(
                {
                    "viseme": v,
                    "start": round(w["start"] + i * step, 3),
                    "end": round(w["start"] + (i + 1) * step, 3),
                    "speaker": w["speaker"],
                }
            )

    ts_path = REPO_ROOT / "frontend" / "src" / "engine25d" / "phaseAAudioData.ts"
    ts_path.parent.mkdir(parents=True, exist_ok=True)
    ts_content = (
        "// Auto-generated by scripts/generate_phaseA_audio.py — frame-locked Vietnamese captions & visemes\n"
        "export interface PhaseACaptionCue {\n"
        "  text: string;\n"
        "  start: number;\n"
        "  end: number;\n"
        "  speaker: 'engineer' | 'boss';\n"
        "  emphasis: boolean;\n"
        "}\n\n"
        "export interface PhaseAVisemeCue {\n"
        "  viseme: 'rest' | 'A' | 'E' | 'I' | 'O' | 'U' | 'M' | 'F' | 'L';\n"
        "  start: number;\n"
        "  end: number;\n"
        "  speaker: 'engineer' | 'boss';\n"
        "}\n\n"
        f"export const PHASE_A_AUDIO_URL = '/phaseA_audio.m4a';\n"
        f"export const PHASE_A_DURATION_SEC = {TOTAL_DURATION_SEC};\n"
        f"export const PHASE_A_FPS = 30;\n"
        f"export const PHASE_A_TOTAL_FRAMES = 300;\n\n"
        f"export const PHASE_A_CAPTIONS: PhaseACaptionCue[] = {json.dumps(captions, ensure_ascii=False, indent=2)};\n\n"
        f"export const PHASE_A_VISEMES: PhaseAVisemeCue[] = {json.dumps(visemes, ensure_ascii=False, indent=2)};\n"
    )
    ts_path.write_text(ts_content, encoding="utf-8")
    print(f"[Phase A Audio] Wrote {out_artifact_m4a}, {out_public_m4a}, and {ts_path} ({len(captions)} captions, {len(visemes)} visemes)")


if __name__ == "__main__":
    asyncio.run(main())
