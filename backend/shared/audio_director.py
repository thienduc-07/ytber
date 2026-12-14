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
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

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
    "pop_soft": "pop_bright",
    "whoosh_clean": "whoosh_soft_air",
    "wood_impact": "wood_slide_floor",
    "stamp_thud": "reveal_sub_hit",
    "chime_bright": "clock_chime_midnight",
    "crowd_murmur": "city_traffic_distant",
    "drama_boom_soft": "reveal_sub_hit",
}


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
        clean_vol = min(float(volume), 0.48 if low in ("pop_soft", "whoosh_clean", "chime_bright") else 0.56)
        return mapped, clean_vol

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
) -> Dict[str, Any]:
    """
    Mandatory Pre-Export MP4 QA Gate (shared by 2.5D Story Studio & Threads Reader Studio):
      1. Probes video stream duration & audio stream duration via `ffprobe`.
      2. Checks `abs(video_duration - audio_duration) <= max_drift_sec` (default 0.35s).
      3. Checks `video_duration >= expected_voice_end_sec` (zero final-sentence cutoff!).
      4. Runs `ffmpeg volumedetect` to confirm audible audio (`max_volume > -35dB`).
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

    # 2. Audibility inspection via ffmpeg volumedetect
    if out["hasAudioStream"]:
        try:
            vr = subprocess.run(
                [ffmpeg, "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                capture_output=True,
                text=True,
                timeout=20,
            )
            stderr_txt = vr.stderr or ""
            m_max = re.search(r"max_volume:\s*([-\d.]+)\s*dB", stderr_txt)
            m_mean = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", stderr_txt)
            if m_max:
                out["maxVolumeDb"] = round(float(m_max.group(1)), 2)
            if m_mean:
                out["meanVolumeDb"] = round(float(m_mean.group(1)), 2)
            if out["maxVolumeDb"] <= min_max_db:
                errors.append(f"Âm thanh quá nhỏ hoặc câm (max_volume={out['maxVolumeDb']} dB <= {min_max_db} dB).")
        except Exception as exc:
            errors.append(f"Lỗi volumedetect QA: {exc}")

    out["passed"] = len(errors) == 0
    out["summary"] = (
        f"Thời lượng khớp 100% ({out['videoDurationSec']:.2f}s · drift {out['driftSec']:.2f}s) · Không cắt cụt · Audio OK ({out['maxVolumeDb']} dB)"
        if out["passed"]
        else "; ".join(errors)
    )
    return out
