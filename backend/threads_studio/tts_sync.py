"""Edge-TTS multi-voice synthesis with WordBoundary extraction and exact duration probing."""

from __future__ import annotations

import asyncio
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

import numpy as np

from .paths import CACHE_DIR, ensure_threads_directories
from .schemas import ThreadsItem, WordTiming

TTS_CACHE_DIR = CACHE_DIR / "tts"


def measure_audio_duration_ms(audio_path: Path) -> int:
    """Measure exact audio duration in milliseconds via ffprobe, with mutagen/wave fallbacks."""
    if not audio_path.is_file():
        return 0

    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            res = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "quiet",
                    "-print_format",
                    "json",
                    "-show_format",
                    str(audio_path),
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if res.returncode == 0 and res.stdout:
                info = json.loads(res.stdout)
                dur_sec = float(info.get("format", {}).get("duration") or 0.0)
                if dur_sec > 0.01:
                    return int(round(dur_sec * 1000.0))
        except Exception:
            pass

    try:
        import mutagen

        mf = mutagen.File(str(audio_path))
        if mf is not None and mf.info is not None and mf.info.length > 0.01:
            return int(round(float(mf.info.length) * 1000.0))
    except Exception:
        pass

    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if rate > 0:
                    return int(round(frames * 1000.0 / rate))
        except Exception:
            pass

    return 0


def _decode_to_stereo_wav(src_path: Path, out_wav: Path, sr: int = 44100) -> bool:
    """Transcode any audio file to normalized 44.1kHz stereo 16-bit WAV via FFmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    cmd = [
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
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=20)
    return res.returncode == 0 and out_wav.is_file() and out_wav.stat().st_size > 128


def _synthesize_fallback_cadence_wav(text: str, out_wav: Path, sr: int = 44100) -> Tuple[int, List[WordTiming]]:
    """
    Emergency offline speech-cadence WAV generator when network & OS speech are unavailable
    (ensures deterministic CI/offline tests never crash).
    """
    words = [w for w in re.split(r"\s+", (text or "").strip()) if w]
    if not words:
        words = ["tin", "nhắn"]
    timings: List[WordTiming] = []
    chunks: List[np.ndarray] = []
    cursor_ms = 60
    silence_pad = np.zeros(int(0.06 * sr), dtype=np.float32)
    chunks.append(silence_pad)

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
        gap = np.zeros(int(0.035 * sr), dtype=np.float32)
        chunks.append(gap)
        cursor_ms += 35

    chunks.append(np.zeros(int(0.08 * sr), dtype=np.float32))
    mono = np.concatenate(chunks)
    pcm = np.clip(mono, -0.9, 0.9)
    stereo = (np.stack([pcm, pcm], axis=-1) * 32767.0).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())
    return int(round(len(mono) * 1000.0 / sr)), timings


def _fill_proportional_word_timings(text: str, duration_ms: int) -> List[WordTiming]:
    """Fallback proportional word timings when Edge-TTS skips WordBoundary on some tokens."""
    words = [w for w in re.split(r"\s+", (text or "").strip()) if w]
    if not words or duration_ms <= 0:
        return []
    weights = [max(1, len(re.sub(r"[^0-9A-Za-zÀ-ỹ]", "", w)) or 1) for w in words]
    total_w = float(sum(weights))
    start_pad = min(50, int(duration_ms * 0.03))
    usable = max(100, duration_ms - start_pad * 2)
    cursor = float(start_pad)
    out: List[WordTiming] = []
    for w, wt in zip(words, weights):
        span = usable * (wt / total_w)
        s_ms = int(round(cursor))
        e_ms = int(round(cursor + span))
        out.append(WordTiming(word=w, startMs=s_ms, endMs=max(s_ms + 40, e_ms)))
        cursor += span
    return out


async def _edge_tts_synthesize_single(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    out_mp3: Path,
) -> Tuple[bool, List[WordTiming]]:
    """Synthesize a single text chunk with Edge-TTS streaming and WordBoundary capture."""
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
                            boundaries.append(
                                WordTiming(word=w_txt, startMs=s_ms, endMs=s_ms + d_ms)
                            )

            await asyncio.wait_for(_collect(), timeout=22.0)
            if len(audio_buf) >= 512:
                out_mp3.write_bytes(bytes(audio_buf))
                return True, boundaries
        except Exception:
            continue
    return False, []


async def synthesize_item_tts(
    item: ThreadsItem,
    work_dir: Path,
    item_index: int,
    sample_rate: int = 44100,
) -> Tuple[Path, int, str]:
    """
    Synthesize clean stereo WAV + word timings for one Threads card item.
    Returns `(wav_path, duration_ms, engine_used)`.
    """
    ensure_threads_directories()
    TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    text = (item.ttsText or item.displayText or "").strip()
    if not text:
        text = "Bình luận."

    vp = item.voiceProfile
    sig = hashlib.sha1(
        f"{text}|{vp.voiceId}|{vp.rate}|{vp.pitch}|{sample_rate}".encode("utf-8")
    ).hexdigest()[:16]
    cached_wav = TTS_CACHE_DIR / f"tts_{sig}.wav"
    cached_meta = TTS_CACHE_DIR / f"tts_{sig}.json"

    if cached_wav.is_file() and cached_meta.is_file():
        try:
            meta = json.loads(cached_meta.read_text(encoding="utf-8"))
            dur_ms = int(meta.get("durationMs") or measure_audio_duration_ms(cached_wav))
            if dur_ms > 100:
                timings = [WordTiming(**wt) for wt in meta.get("wordTimings") or []]
                item.audioDurationMs = dur_ms
                item.wordTimings = timings or _fill_proportional_word_timings(text, dur_ms)
                return cached_wav, dur_ms, str(meta.get("engine") or "edge_tts_cached")
        except Exception:
            pass

    raw_mp3 = work_dir / f"item_{item_index:02d}_{item.id}.mp3"
    ok, boundaries = await _edge_tts_synthesize_single(
        text=text,
        voice=vp.voiceId,
        rate=vp.rate,
        pitch=vp.pitch,
        out_mp3=raw_mp3,
    )
    engine_used = "edge_tts"

    if ok and _decode_to_stereo_wav(raw_mp3, cached_wav, sr=sample_rate):
        dur_ms = measure_audio_duration_ms(cached_wav)
        if dur_ms <= 0:
            dur_ms = measure_audio_duration_ms(raw_mp3)
        timings = boundaries if len(boundaries) >= 2 else _fill_proportional_word_timings(text, dur_ms)
    else:
        # Optional macOS `say` Linh fallback ONLY if offline AND available; otherwise synthetic cadence
        mac_say_ok = False
        if platform.system() == "Darwin" and shutil.which("say") and not os.getenv("THREADS_DISABLE_MAC_SAY"):
            aiff_tmp = work_dir / f"item_{item_index:02d}_fallback.aiff"
            try:
                res = subprocess.run(
                    ["say", "-v", "Linh", "-o", str(aiff_tmp), text],
                    capture_output=True,
                    timeout=18,
                )
                if res.returncode == 0 and _decode_to_stereo_wav(aiff_tmp, cached_wav, sr=sample_rate):
                    mac_say_ok = True
            except Exception:
                mac_say_ok = False
        if mac_say_ok:
            engine_used = "macos_say_offline_fallback"
            dur_ms = measure_audio_duration_ms(cached_wav)
            timings = _fill_proportional_word_timings(text, dur_ms)
        else:
            engine_used = "synthetic_offline_fallback"
            dur_ms, timings = _synthesize_fallback_cadence_wav(text, cached_wav, sr=sample_rate)

    item.audioDurationMs = dur_ms
    item.wordTimings = timings
    try:
        cached_meta.write_text(
            json.dumps(
                {
                    "durationMs": dur_ms,
                    "engine": engine_used,
                    "wordTimings": [wt.model_dump() for wt in timings],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except Exception:
        pass
    return cached_wav, dur_ms, engine_used


async def synthesize_all_items(
    items: List[ThreadsItem],
    work_dir: Path,
    sample_rate: int = 44100,
    on_progress=None,
) -> Tuple[List[Tuple[ThreadsItem, Path, int]], Dict[str, Any]]:
    """Synthesize sequential items respecting Edge-TTS politeness spacing and strict audio sync."""
    results: List[Tuple[ThreadsItem, Path, int]] = []
    engines: List[str] = []
    enabled_items = [it for it in items if it.enabled]

    for idx, item in enumerate(enabled_items):
        wav_path, dur_ms, eng = await synthesize_item_tts(
            item=item,
            work_dir=work_dir,
            item_index=idx,
            sample_rate=sample_rate,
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
        "totalItems": len(enabled_items),
    }
    return results, meta
