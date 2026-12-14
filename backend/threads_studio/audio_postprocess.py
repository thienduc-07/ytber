"""CapCut-style audio post-processing: silence trimming, exact word_timestamps remap, atempo & trim/cut."""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import numpy as np

from .schemas import WordTiming

SAMPLE_RATE = 44100


def measure_wav_ms(wav_path: Path) -> int:
    ffprobe = shutil.which("ffprobe")
    if ffprobe and wav_path.is_file():
        try:
            res = subprocess.run(
                [ffprobe, "-v", "quiet", "-print_format", "json", "-show_format", str(wav_path)],
                capture_output=True,
                text=True,
                timeout=8,
            )
            if res.returncode == 0 and res.stdout:
                import json

                dur_s = float(json.loads(res.stdout).get("format", {}).get("duration") or 0.0)
                if dur_s > 0.0:
                    return int(round(dur_s * 1000.0))
        except Exception:
            pass
    if wav_path.is_file():
        try:
            with wave.open(str(wav_path), "rb") as wf:
                if wf.getframerate() > 0:
                    return int(round(wf.getnframes() * 1000.0 / wf.getframerate()))
        except Exception:
            pass
    return 0


def read_stereo_f32(wav_path: Path) -> Tuple[np.ndarray, int]:
    with wave.open(str(wav_path), "rb") as wf:
        ch = wf.getnchannels()
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch == 1:
        arr = np.stack([arr, arr], axis=-1)
    else:
        arr = arr.reshape(-1, ch)[:, :2]
    return arr, sr


def write_stereo_wav(wav_path: Path, samples: np.ndarray, sr: int = SAMPLE_RATE) -> None:
    clipped = np.clip(samples, -0.96, 0.96)
    pcm16 = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())


def measure_audio_volume_db(audio_path: Path) -> Tuple[float, float]:
    """
    Measure `(mean_volume_db, max_volume_db)` for any WAV/MP3/MP4 via FFmpeg `volumedetect`
    (with fast NumPy fallback for WAV files). Returns `(-91.0, -91.0)` if unreadable or silent.
    """
    if not audio_path or not audio_path.is_file():
        return -91.0, -91.0
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        try:
            res = subprocess.run(
                [ffmpeg, "-hide_banner", "-i", str(audio_path), "-af", "volumedetect", "-f", "null", "-"],
                capture_output=True,
                text=True,
                timeout=20,
            )
            stderr = res.stderr or ""
            m_mean = re.search(r"mean_volume:\s*(-?[0-9.]+)\s*dB", stderr)
            m_max = re.search(r"max_volume:\s*(-?[0-9.]+)\s*dB", stderr)
            if m_mean and m_max:
                return float(m_mean.group(1)), float(m_max.group(1))
        except Exception:
            pass
    if audio_path.suffix.lower() == ".wav":
        try:
            pcm, _ = read_stereo_f32(audio_path)
            if len(pcm) > 0:
                pk = float(np.max(np.abs(pcm)))
                rms = float(np.sqrt(np.mean(pcm.astype(np.float64) ** 2)))
                max_db = 20.0 * math.log10(max(pk, 1e-5))
                mean_db = 20.0 * math.log10(max(rms, 1e-5))
                return round(mean_db, 1), round(max_db, 1)
        except Exception:
            pass
    return -91.0, -91.0


def verify_audio_audible(
    audio_path: Path,
    min_max_db: float = -55.0,
    min_duration_sec: float = 0.25,
) -> dict:
    """
    Verify an audio/video file contains real audible audio (`max_volume > min_max_db` and duration >= `min_duration_sec`).
    """
    if not audio_path or not audio_path.is_file() or audio_path.stat().st_size < 128:
        return {
            "audible": False,
            "hasAudioStream": False,
            "durationSec": 0.0,
            "meanDb": -91.0,
            "maxDb": -91.0,
        }

    dur_ms = measure_wav_ms(audio_path)
    dur_sec = round(dur_ms / 1000.0, 3)
    has_audio_stream = True
    ffprobe = shutil.which("ffprobe")
    if ffprobe and audio_path.suffix.lower() in {".mp4", ".mov", ".m4a", ".webm", ".mkv"}:
        try:
            import json as _json

            res = subprocess.run(
                [ffprobe, "-v", "quiet", "-print_format", "json", "-show_streams", str(audio_path)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if res.returncode == 0 and res.stdout:
                streams = _json.loads(res.stdout).get("streams") or []
                has_audio_stream = any(s.get("codec_type") == "audio" for s in streams)
        except Exception:
            pass

    mean_db, max_db = measure_audio_volume_db(audio_path)
    audible = bool(has_audio_stream and dur_sec >= min_duration_sec and max_db > min_max_db)
    return {
        "audible": audible,
        "hasAudioStream": has_audio_stream,
        "durationSec": dur_sec,
        "meanDb": round(mean_db, 1),
        "maxDb": round(max_db, 1),
    }


def detect_ffmpeg_silences_ms(
    wav_path: Path,
    noise_db: float = -38.0,
    min_silence_sec: float = 0.45,
) -> List[Tuple[int, int]]:
    """Run FFmpeg `silencedetect` and return `[(start_ms, end_ms), ...]`."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not wav_path.is_file():
        return []
    res = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-i",
            str(wav_path),
            "-af",
            f"silencedetect=noise={noise_db}dB:d={min_silence_sec}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    stderr = res.stderr or ""
    starts = [float(x) for x in re.findall(r"silence_start:\s*([0-9.]+)", stderr)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", stderr)]
    intervals: List[Tuple[int, int]] = []
    for idx, s in enumerate(starts):
        e = ends[idx] if idx < len(ends) else None
        if e is not None and e > s:
            intervals.append((int(round(s * 1000.0)), int(round(e * 1000.0))))
    return intervals


def _merge_sorted_cuts(cuts: List[Tuple[int, int]], max_ms: int) -> List[Tuple[int, int]]:
    cleaned = sorted(
        (max(0, min(s, max_ms)), max(0, min(e, max_ms)))
        for s, e in cuts
        if e > s and min(e, max_ms) > max(0, s)
    )
    merged: List[Tuple[int, int]] = []
    for s, e in cleaned:
        if not merged or s > merged[-1][1]:
            merged.append((s, e))
        else:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
    return merged


def remap_word_timings_for_cuts(
    word_timings: List[WordTiming],
    cuts_ms: Sequence[Tuple[int, int]],
    final_total_ms: Optional[int] = None,
) -> List[WordTiming]:
    """
    Accurately remap word timestamps after deleting `cuts_ms` spans from timeline:
      new_t = old_t - sum(cut_duration strictly before old_t).
    Drops words that were >= 75% deleted inside a manual cut range.
    """
    if not word_timings:
        return []
    cuts = [(int(s), int(e)) for s, e in cuts_ms if int(e) > int(s)]

    def _removed_before(t_ms: int) -> int:
        return sum(max(0, min(t_ms, ce) - cs) for cs, ce in cuts if t_ms > cs)

    remapped: List[WordTiming] = []
    for wt in word_timings:
        w_dur = max(1, wt.endMs - wt.startMs)
        deleted_inside = sum(
            max(0, min(wt.endMs, ce) - max(wt.startMs, cs))
            for cs, ce in cuts
        )
        if deleted_inside >= 0.75 * w_dur:
            continue
        ns = max(0, wt.startMs - _removed_before(wt.startMs))
        ne = max(ns + 35, wt.endMs - _removed_before(wt.endMs))
        if final_total_ms is not None and final_total_ms > 0:
            if ns >= final_total_ms:
                continue
            ne = min(final_total_ms, ne)
        remapped.append(WordTiming(word=wt.word, startMs=ns, endMs=max(ns + 25, ne)))
    return remapped


def _cut_audio_intervals_with_crossfade(
    pcm: np.ndarray,
    sr: int,
    cuts_ms: List[Tuple[int, int]],
) -> np.ndarray:
    """Slice kept segments cleanly with 8ms cosine crossfade so cuts have zero clicks."""
    total_ms = int(round(len(pcm) * 1000.0 / sr))
    merged = _merge_sorted_cuts(cuts_ms, total_ms)
    if not merged:
        return pcm

    kept_spans: List[Tuple[int, int]] = []
    cursor = 0
    for cs, ce in merged:
        if cs > cursor:
            kept_spans.append((cursor, cs))
        cursor = max(cursor, ce)
    if cursor < total_ms:
        kept_spans.append((cursor, total_ms))

    if not kept_spans:
        return pcm[: int(0.1 * sr)]

    fade_n = int(0.008 * sr)
    pieces: List[np.ndarray] = []
    for ks, ke in kept_spans:
        i0 = int(round(ks * sr / 1000.0))
        i1 = int(round(ke * sr / 1000.0))
        seg = pcm[i0:i1].copy()
        if len(seg) > fade_n * 3 and fade_n > 2:
            ramp_in = np.linspace(0.0, 1.0, fade_n)[:, None]
            ramp_out = np.linspace(1.0, 0.0, fade_n)[:, None]
            seg[:fade_n] *= ramp_in
            seg[-fade_n:] *= ramp_out
        pieces.append(seg)

    return np.concatenate(pieces, axis=0)


def smart_trim_silence(
    in_wav: Path,
    out_wav: Path,
    word_timings: List[WordTiming],
    min_pause_ms: int = 260,
    target_pause_ms: int = 105,
) -> Tuple[int, List[WordTiming]]:
    """
    Tighten leading/trailing silence and compress dead pauses (>260ms -> ~90-120ms) for snappy viral pacing,
    NEVER clipping the final syllable and accurately remapping all `word_timings`.
    """
    pcm, sr = read_stereo_f32(in_wav)
    if len(pcm) == 0:
        write_stereo_wav(out_wav, pcm, sr)
        return 0, word_timings

    total_ms = int(round(len(pcm) * 1000.0 / sr))
    mono_abs = np.max(np.abs(pcm), axis=1)

    # Identify active speech boundary via 10ms RMS windows
    win = max(1, int(0.01 * sr))
    n_wins = len(mono_abs) // win
    speech_start_ms = 0
    speech_end_ms = total_ms
    if n_wins > 2:
        rms = np.sqrt(np.mean(mono_abs[: n_wins * win].reshape(n_wins, win) ** 2, axis=1))
        active = np.where(rms > 0.012)[0]
        if len(active) > 0:
            speech_start_ms = int(active[0] * 10)
            speech_end_ms = int((active[-1] + 1) * 10)

    cuts: List[Tuple[int, int]] = []
    # Trim excess leading silence (> 55ms -> keep 25ms)
    if speech_start_ms > 55:
        cuts.append((0, speech_start_ms - 25))

    # Compress internal silences (> 260ms -> keep target_pause_ms ~ 105ms)
    ff_silences = detect_ffmpeg_silences_ms(in_wav, noise_db=-38.0, min_silence_sec=min_pause_ms / 1000.0)
    half_keep = max(45, target_pause_ms // 2)
    for ss, se in ff_silences:
        if se <= speech_start_ms or ss >= speech_end_ms:
            continue
        if (se - ss) > min_pause_ms:
            cs = ss + half_keep
            ce = se - half_keep
            if ce > cs:
                i0, i1 = int(cs * sr / 1000.0), int(ce * sr / 1000.0)
                if i1 > i0 and float(np.sqrt(np.mean(mono_abs[i0:i1] ** 2))) < 0.025:
                    cuts.append((cs, ce))

    # Preserve crisp 95ms natural release tail after final syllable; trim extra dead air
    tail_keep_end = min(total_ms, speech_end_ms + 95)
    if total_ms - tail_keep_end > 60:
        cuts.append((tail_keep_end, total_ms))

    trimmed_pcm = _cut_audio_intervals_with_crossfade(pcm, sr, cuts)
    out_ms = int(round(len(trimmed_pcm) * 1000.0 / sr))
    in_peak = float(np.max(np.abs(pcm))) if len(pcm) > 0 else 0.0
    out_peak = float(np.max(np.abs(trimmed_pcm))) if len(trimmed_pcm) > 0 else 0.0
    out_peak_db = 20.0 * math.log10(max(out_peak, 1e-5))
    in_peak_db = 20.0 * math.log10(max(in_peak, 1e-5))

    # V6 Audibility Guard: NEVER allow silence trimming to cut audio below 0.25s or turn audible speech silent (<-55dB)!
    if (out_ms < 250 and total_ms >= 250) or (out_peak_db < -55.0 and in_peak_db > -55.0):
        write_stereo_wav(out_wav, pcm, sr)
        return total_ms, word_timings

    write_stereo_wav(out_wav, trimmed_pcm, sr)
    new_timings = remap_word_timings_for_cuts(word_timings, _merge_sorted_cuts(cuts, total_ms), final_total_ms=out_ms)
    return out_ms, new_timings


def apply_manual_cuts_and_trim(
    in_wav: Path,
    out_wav: Path,
    word_timings: List[WordTiming],
    trim_start_ms: int = 0,
    trim_end_ms: int = 0,
    cut_ranges: Optional[List[List[int]]] = None,
) -> Tuple[int, List[WordTiming]]:
    """Apply user-specified head/tail trim and internal cutRanges `[startMs, endMs]`."""
    pcm, sr = read_stereo_f32(in_wav)
    total_ms = int(round(len(pcm) * 1000.0 / sr))
    if total_ms <= 0:
        write_stereo_wav(out_wav, pcm, sr)
        return 0, word_timings

    cuts: List[Tuple[int, int]] = []
    if trim_start_ms > 0:
        cuts.append((0, min(trim_start_ms, max(0, total_ms - 150))))
    if trim_end_ms > 0:
        tail_start = max(trim_start_ms + 150, total_ms - trim_end_ms)
        if tail_start < total_ms:
            cuts.append((tail_start, total_ms))
    for rng in (cut_ranges or []):
        if isinstance(rng, (list, tuple)) and len(rng) >= 2:
            cs, ce = int(rng[0]), int(rng[1])
            if ce > cs:
                cuts.append((cs, ce))

    merged = _merge_sorted_cuts(cuts, total_ms)
    if not merged:
        if in_wav.resolve() != out_wav.resolve():
            shutil.copy2(in_wav, out_wav)
        return total_ms, word_timings

    out_pcm = _cut_audio_intervals_with_crossfade(pcm, sr, merged)
    write_stereo_wav(out_wav, out_pcm, sr)
    out_ms = int(round(len(out_pcm) * 1000.0 / sr))
    remapped = remap_word_timings_for_cuts(word_timings, merged, final_total_ms=out_ms)
    return out_ms, remapped


def build_persona_eq_filters(
    eq_preset: str = "clean",
    pitch_factor: float = 1.0,
    post_speed: float = 1.18,
    normalize_loudness: bool = True,
) -> List[str]:
    """Build clean natural FFmpeg `-af` chain (`-15 LUFS`, light compression, no robotic pitch distortion)."""
    spd = max(0.80, min(1.40, float(post_speed or 1.0)))
    # Restrict asetrate shift strictly so voices never sound metallic/distorted
    pf = max(0.91, min(1.04, float(pitch_factor or 1.0)))
    filters: List[str] = []

    if abs(pf - 1.0) > 0.015:
        shifted_sr = int(round(SAMPLE_RATE * pf))
        filters.append(f"asetrate={shifted_sr}")
        filters.append(f"aresample={SAMPLE_RATE}")
        filters.append(f"atempo={1.0 / pf:.4f}")

    if abs(spd - 1.0) > 0.005:
        filters.append(f"atempo={spd:.4f}")

    if normalize_loudness:
        if eq_preset == "adam_narrator":
            filters.append("highpass=f=70")
            filters.append("equalizer=f=120:t=q:w=1.0:g=3.6")
            filters.append("equalizer=f=350:t=q:w=1.2:g=-2.2")
            filters.append("equalizer=f=3200:t=q:w=1.4:g=3.0")
            filters.append("equalizer=f=9000:t=q:w=1.5:g=1.4")
            filters.append("acompressor=threshold=-16dB:ratio=3.2:attack=6:release=60:makeup=2")
        else:
            filters.append("highpass=f=85")
            if eq_preset == "deep_uncle":
                filters.append("equalizer=f=180:t=q:w=1.2:g=2.6")
                filters.append("equalizer=f=2800:t=q:w=1.4:g=1.6")
            elif eq_preset == "bright_pop":
                filters.append("equalizer=f=3500:t=q:w=1.3:g=2.8")
            elif eq_preset == "crisp_sarcastic":
                filters.append("equalizer=f=2500:t=q:w=1.4:g=2.4")
            elif eq_preset == "dramatic_mid":
                filters.append("equalizer=f=1800:t=q:w=1.2:g=2.2")
            else:
                filters.append("equalizer=f=3200:t=q:w=1.4:g=2.2")
            filters.append("acompressor=threshold=-18dB:ratio=2.2:attack=8:release=70:makeup=1.5")
        filters.append("loudnorm=I=-15:TP=-1.5:LRA=8")

    return filters


def apply_post_speed_and_master_eq(
    in_wav: Path,
    out_wav: Path,
    word_timings: List[WordTiming],
    post_speed: float = 1.08,
    normalize_loudness: bool = True,
    eq_preset: str = "clean",
    pitch_factor: float = 1.0,
) -> Tuple[int, List[WordTiming]]:
    """
    Apply CapCut-style pitch-preserving speed (`atempo`) + distinct Persona timbre EQ/formant nuance
    (including `adam_narrator` studio EQ + compressor) + broadcast vocal clarity (`loudnorm`),
    scaling all `word_timings` by `1 / post_speed`.
    """
    spd = max(0.80, min(1.40, float(post_speed or 1.0)))
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        if in_wav.resolve() != out_wav.resolve():
            shutil.copy2(in_wav, out_wav)
        return measure_wav_ms(out_wav), word_timings

    filters = build_persona_eq_filters(
        eq_preset=eq_preset,
        pitch_factor=pitch_factor,
        post_speed=spd,
        normalize_loudness=normalize_loudness,
    )

    if not filters:
        if in_wav.resolve() != out_wav.resolve():
            shutil.copy2(in_wav, out_wav)
        return measure_wav_ms(out_wav), word_timings

    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(in_wav),
        "-af",
        ",".join(filters),
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        "2",
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=20)
    ok_out = res.returncode == 0 and out_wav.is_file()
    if ok_out:
        qa = verify_audio_audible(out_wav, min_max_db=-55.0, min_duration_sec=0.18)
        if not qa["audible"]:
            in_qa = verify_audio_audible(in_wav, min_max_db=-55.0, min_duration_sec=0.18)
            if in_qa["audible"]:
                # Safe fallback: apply ONLY atempo + loudnorm without EQ/formant chain
                safe_af = [f"atempo={spd:.4f}"] if abs(spd - 1.0) > 0.005 else []
                if normalize_loudness:
                    safe_af.append("loudnorm=I=-15:TP=-1.5:LRA=8")
                if safe_af:
                    res2 = subprocess.run(
                        [
                            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                            "-i", str(in_wav), "-af", ",".join(safe_af),
                            "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(out_wav),
                        ],
                        capture_output=True,
                        timeout=20,
                    )
                    qa2 = verify_audio_audible(out_wav, min_max_db=-55.0, min_duration_sec=0.18) if res2.returncode == 0 else {"audible": False}
                    ok_out = bool(qa2["audible"])
                else:
                    ok_out = False
    if not ok_out:
        if in_wav.resolve() != out_wav.resolve():
            shutil.copy2(in_wav, out_wav)
        return measure_wav_ms(out_wav), word_timings

    # Measure REAL post-speed duration (prevents cutoff on trailing syllable!)
    actual_ms = measure_wav_ms(out_wav)
    scaled_timings: List[WordTiming] = []
    for wt in word_timings:
        ns = max(0, int(round(wt.startMs / spd)))
        ne = max(ns + 25, int(round(wt.endMs / spd)))
        if actual_ms > 0:
            if ns >= actual_ms:
                continue
            ne = min(actual_ms, ne)
        scaled_timings.append(WordTiming(word=wt.word, startMs=ns, endMs=max(ns + 20, ne)))
    return actual_ms, scaled_timings


def compute_waveform_peaks(wav_path: Path, num_bins: int = 88) -> List[float]:
    """Return normalized [0..1] amplitude peaks for interactive audio trim/cut UI."""
    if not wav_path.is_file():
        return []
    try:
        pcm, _ = read_stereo_f32(wav_path)
        if len(pcm) == 0:
            return []
        mono = np.max(np.abs(pcm), axis=1)
        bins = max(16, min(200, int(num_bins)))
        chunk = max(1, len(mono) // bins)
        usable = mono[: bins * chunk].reshape(bins, chunk)
        peaks = np.max(usable, axis=1)
        mx = float(np.max(peaks)) or 1.0
        return [round(float(v / mx), 3) for v in peaks]
    except Exception:
        return []


def postprocess_tts_audio(
    raw_wav: Path,
    final_wav: Path,
    word_timings: List[WordTiming],
    smart_trim: bool = True,
    post_speed: float = 1.08,
    trim_start_ms: int = 0,
    trim_end_ms: int = 0,
    cut_ranges: Optional[List[List[int]]] = None,
    work_dir: Optional[Path] = None,
    eq_preset: str = "clean",
    pitch_factor: float = 1.0,
) -> Tuple[int, List[WordTiming], List[float]]:
    """
    Full 3-stage CapCut post-processing chain:
      1. Smart silence trim (trailing tail preserved) -> remaps word_timings
      2. Pitch-preserving speed (`atempo`) + Persona EQ/formant nuance + loudnorm -> scales word_timings & probes actual duration
      3. Manual trim/cut ranges (applied in post-speed timeline coordinates for exact UI waveform editing!)
    """
    tmp_base = work_dir or final_wav.parent
    tmp_base.mkdir(parents=True, exist_ok=True)
    stem = final_wav.stem

    step1 = tmp_base / f"pp1_{stem}.wav"
    step2 = tmp_base / f"pp2_{stem}.wav"

    cur_timings = list(word_timings)
    cur_path = raw_wav

    if smart_trim:
        _, cur_timings = smart_trim_silence(cur_path, step1, cur_timings)
        cur_path = step1

    _, cur_timings = apply_post_speed_and_master_eq(
        cur_path,
        step2,
        cur_timings,
        post_speed=post_speed,
        normalize_loudness=True,
        eq_preset=eq_preset,
        pitch_factor=pitch_factor,
    )
    cur_path = step2

    final_ms, cur_timings = apply_manual_cuts_and_trim(
        cur_path,
        final_wav,
        cur_timings,
        trim_start_ms=trim_start_ms,
        trim_end_ms=trim_end_ms,
        cut_ranges=cut_ranges,
    )

    for tmp in (step1, step2):
        if tmp != final_wav and tmp.exists():
            try:
                tmp.unlink()
            except Exception:
                pass

    peaks = compute_waveform_peaks(final_wav)
    return final_ms, cur_timings, peaks
