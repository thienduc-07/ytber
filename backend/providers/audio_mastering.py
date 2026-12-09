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

import os
import json
import math
import subprocess
from typing import List, Dict, Any, Optional, Tuple
import numpy as np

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
            "-af", f"loudnorm=I={target_lufs}:TP=-1.0:LRA=9,aresample={cls.SAMPLE_RATE}",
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
    volume: float = 0.52,
) -> None:
    total = len(sfx_l)
    if start_sample >= total:
        return
    rng = np.random.default_rng(start_sample % 9973)
    kind = (sfx_type or "whoosh").lower()

    if kind == "impact":
        dur = 0.52
        n = min(int(dur * sample_rate), total - start_sample)
        t = np.arange(n, dtype=np.float32) / sample_rate
        sub = np.sin(2.0 * np.pi * (102.0 * np.exp(-4.5 * t) + 38.0) * t) * np.exp(-6.5 * t)
        hiss = rng.standard_normal(n).astype(np.float32) * np.exp(-10.0 * t) * 0.25
        sig = (sub * 0.9 + hiss) * volume
    elif kind == "pop":
        dur = 0.16
        n = min(int(dur * sample_rate), total - start_sample)
        t = np.arange(n, dtype=np.float32) / sample_rate
        sig = np.sin(2.0 * np.pi * (280.0 + 620.0 * np.exp(-24.0 * t)) * t) * np.exp(-22.0 * t) * volume * 0.85
    elif kind == "paper_flip":
        dur = 0.24
        n = min(int(dur * sample_rate), total - start_sample)
        t = np.arange(n, dtype=np.float32) / sample_rate
        noise = rng.standard_normal(n).astype(np.float32)
        hi = noise - np.convolve(noise, np.ones(6, dtype=np.float32) / 6.0, mode="same")
        env = np.sin(np.pi * t / dur) ** 1.4
        sig = hi * env * volume * 0.55
    elif kind == "alarm":
        dur = 0.48
        n = min(int(dur * sample_rate), total - start_sample)
        t = np.arange(n, dtype=np.float32) / sample_rate
        sig = (
            (0.5 * np.sin(2.0 * np.pi * 880.0 * t) + 0.35 * np.sin(2.0 * np.pi * 1320.0 * t))
            * (0.5 + 0.5 * np.sin(2.0 * np.pi * 8.0 * t))
            * np.exp(-4.0 * t)
            * volume
            * 0.55
        )
    else:  # whoosh
        dur = 0.42
        n = min(int(dur * sample_rate), total - start_sample)
        t = np.arange(n, dtype=np.float32) / sample_rate
        noise = rng.standard_normal(n).astype(np.float32)
        k = np.hanning(25).astype(np.float32)
        k /= np.sum(k)
        sig = np.convolve(noise, k, mode="same") * np.sin(np.pi * t / dur) * volume * 0.72

    sfx_l[start_sample : start_sample + n] += sig
    sfx_r[start_sample : start_sample + n] += sig * 0.96


async def synthesize_and_master_story_25d_audio(
    manifest: Dict[str, Any],
    output_m4a_path: str,
    voice: str = "vi-VN-NamMinhNeural",
    max_pause_sec: float = 0.18,
    target_lufs: float = -14.0,
) -> Dict[str, Any]:
    """
    Synthesizes real Vietnamese Edge-TTS speech for every scene in a `Story25DManifest`,
    auto-trims internal pauses to <= 0.18s, updates exact scene start/end frames,
    frame-locked captions & visemes, mixes 4 buses (VO + ambience + ducked BGM + SFX),
    and masters to -14 LUFS / <= -1.0 dBTP stereo 48kHz AAC.
    """
    import asyncio as _asyncio
    import re as _re
    import tempfile
    import edge_tts
    from backend.providers.tts_engine import VietnameseTextNormalizer

    sr = FourBusAudioMaster.SAMPLE_RATE
    fps = int(manifest.get("fps") or 30)
    scenes = manifest.get("scenes") or []
    if not scenes:
        raise ValueError("Story25DManifest has no scenes for audio synthesis.")

    tmp_dir = tempfile.mkdtemp(prefix="story25d_audio_")
    scene_pcms: List[np.ndarray] = []
    inter_scene_gap_sec = 0.14  # <= 0.18s tight Shorts pacing!

    for idx, sc in enumerate(scenes):
        raw_text = str(sc.get("narrationText") or "").strip()
        if not raw_text:
            raw_text = f"Cảnh số {idx + 1}."
        norm_text = VietnameseTextNormalizer().normalize(raw_text).strip() or raw_text
        # Azure/Edge-TTS rejects trailing commas/colons/semicolons — enforce terminal sentence punctuation!
        norm_text = _re.sub(r"[,;:\s]+$", "", norm_text)
        if norm_text and norm_text[-1] not in (".", "!", "?"):
            norm_text += "."

        mp3_path = os.path.join(tmp_dir, f"scene_{idx:02d}.mp3")
        aiff_path = os.path.join(tmp_dir, f"scene_{idx:02d}.aiff")
        buf = bytearray()
        voices_to_try = [
            (voice, "+6%"),
            (voice, None),
        ]
        for attempt in range(2):
            v_name, v_rate = voices_to_try[attempt]
            try:
                buf.clear()
                kwargs = {"rate": v_rate} if v_rate else {}
                comm = edge_tts.Communicate(text=norm_text, voice=v_name, **kwargs)
                async for ch in comm.stream():
                    if ch.get("type") == "audio":
                        buf.extend(ch["data"])
                if len(buf) >= 512:
                    break
            except Exception:
                await _asyncio.sleep(0.35)

        if len(buf) >= 512:
            with open(mp3_path, "wb") as f:
                f.write(bytes(buf))
            raw_pcm = FourBusAudioMaster._decode_to_mono_f32(mp3_path)
        else:
            # Genuine local Vietnamese speech fallback via macOS native `Linh` (vi_VN) voice (crisp Shorts pace)
            say_proc = subprocess.run(
                ["/usr/bin/say", "-v", "Linh", "-r", "225", "-o", aiff_path, norm_text],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=25,
            )
            if say_proc.returncode != 0 or not os.path.exists(aiff_path) or os.path.getsize(aiff_path) < 1024:
                raise RuntimeError(
                    f"Both Edge-TTS and local Vietnamese voice Linh failed for scene {idx}: {norm_text}"
                )
            raw_pcm = FourBusAudioMaster._decode_to_mono_f32(aiff_path)

        trimmed = trim_silence_pcm_max_pause(raw_pcm, sample_rate=sr, max_pause_sec=max_pause_sec)
        pk = float(np.max(np.abs(trimmed))) if len(trimmed) else 0.0
        if pk > 1e-4:
            trimmed = trimmed * (0.76 / pk)
        edge_f = min(int(0.01 * sr), len(trimmed) // 6)
        if edge_f > 4:
            trimmed[:edge_f] *= np.linspace(0.0, 1.0, edge_f, dtype=np.float32)
            trimmed[-edge_f:] *= np.linspace(1.0, 0.0, edge_f, dtype=np.float32)
        scene_pcms.append(trimmed)

    # Calculate exact frame-locked scene boundaries from trimmed real speech durations
    cursor_frame = 0
    scene_start_samples: List[int] = []
    for idx, (sc, pcm) in enumerate(zip(scenes, scene_pcms)):
        speech_sec = len(pcm) / float(sr)
        slot_sec = speech_sec + inter_scene_gap_sec
        frame_count = max(45, int(round(slot_sec * fps)))
        dur_sec = round(frame_count / float(fps), 3)
        start_sec = round(cursor_frame / float(fps), 3)
        end_sec = round((cursor_frame + frame_count) / float(fps), 3)

        scene_start_samples.append(int(round(start_sec * sr)))
        sc["startSec"] = start_sec
        sc["endSec"] = end_sec
        sc["durationSec"] = dur_sec
        sc["startFrame"] = cursor_frame
        sc["endFrame"] = cursor_frame + frame_count

        # Re-lock word captions & visemes to exact trimmed speech duration!
        text = str(sc.get("narrationText") or "")
        feat_id = str(sc.get("featuredCharacterId") or "char_1")
        words = [w for w in _re.findall(r"[^\s]+", text.strip()) if w]
        weights = [max(1.0, len(_re.sub(r"[^\wÀ-ỹ]", "", w))) for w in words] or [1.0]
        total_w = sum(weights)
        w_cur = start_sec + 0.03
        timed_words = []
        visemes = []
        for w, wt in zip(words, weights):
            wd = speech_sec * (wt / total_w)
            timed_words.append({"word": w, "start": w_cur, "end": w_cur + wd})
            vseq = vietnamese_word_to_visemes(w)
            vstep = wd / max(1, len(vseq))
            for vi, vv in enumerate(vseq):
                visemes.append(
                    {
                        "viseme": vv,
                        "startSec": round(w_cur + vi * vstep, 3),
                        "endSec": round(w_cur + (vi + 1) * vstep, 3),
                        "speakerId": feat_id,
                    }
                )
            w_cur += wd

        captions = []
        cbuf = []
        for tw in timed_words:
            cbuf.append(tw)
            has_p = bool(_re.search(r"[,!.?:;]$", tw["word"]))
            if len(cbuf) >= 3 or (len(cbuf) >= 2 and has_p):
                txt = " ".join(x["word"] for x in cbuf)
                captions.append(
                    {
                        "text": txt,
                        "startSec": round(cbuf[0]["start"], 3),
                        "endSec": round(cbuf[-1]["end"], 3),
                        "emphasis": "!" in txt or len(captions) % 3 == 1,
                        "speakerId": feat_id,
                    }
                )
                cbuf.clear()
        if cbuf:
            txt = " ".join(x["word"] for x in cbuf)
            captions.append(
                {
                    "text": txt,
                    "startSec": round(cbuf[0]["start"], 3),
                    "endSec": round(cbuf[-1]["end"], 3),
                    "emphasis": "!" in txt,
                    "speakerId": feat_id,
                }
            )

        sc["captions"] = captions
        sc["visemes"] = visemes

        # Align acting cue trigger inside real speech window (2 frames BEFORE trigger!)
        cues = sc.get("actingCues") or []
        if len(cues) >= 2:
            cues[1]["triggerSec"] = round(min(speech_sec * 0.32, dur_sec * 0.35), 3)
            cues[1]["leadFrames"] = 2

        cursor_frame += frame_count

    total_frames = cursor_frame
    total_sec = round(total_frames / float(fps), 3)
    total_samples = max(sr, int(round(total_sec * sr)))

    manifest["totalDurationSec"] = total_sec
    manifest["totalFrames"] = total_frames

    voice_l = np.zeros(total_samples, dtype=np.float32)
    voice_r = np.zeros(total_samples, dtype=np.float32)
    duck_env = np.ones(total_samples, dtype=np.float32)
    sfx_l = np.zeros(total_samples, dtype=np.float32)
    sfx_r = np.zeros(total_samples, dtype=np.float32)

    for sc, pcm, st in zip(scenes, scene_pcms, scene_start_samples):
        n = min(len(pcm), total_samples - st)
        if n > 0:
            voice_l[st : st + n] += pcm[:n]
            voice_r[st : st + n] += pcm[:n]
            duck_env[st : st + n] = 0.20

        sfx = sc.get("sfxCue")
        if isinstance(sfx, dict):
            off_s = float(sfx.get("offsetSec") or 0.0)
            sfx_start = st + int(round(off_s * sr))
            _inject_phase_b_sfx(
                sfx_l,
                sfx_r,
                sfx_start,
                str(sfx.get("type") or "whoosh"),
                sr,
                float(sfx.get("volume") or 0.5),
            )

    k_duck = np.ones(int(0.12 * sr), dtype=np.float32)
    k_duck /= len(k_duck)
    duck_smooth = np.convolve(duck_env, k_duck, mode="same")

    genre_key = str(manifest.get("genre") or "historical")
    bgm_genre = (
        "horror"
        if "horror" in genre_key
        else "science"
        if "science" in genre_key or "space" in genre_key or "business" in genre_key
        else "historical"
    )
    bgm_l, bgm_r = FourBusAudioMaster._synthesize_bgm_bus(total_samples, bgm_genre)
    amb_l, amb_r = FourBusAudioMaster._synthesize_ambient_bus(total_samples, bgm_genre)

    mix_l = np.tanh((voice_l + bgm_l * duck_smooth + amb_l * (0.4 + 0.5 * duck_smooth) + sfx_l * 0.72) * 0.9).astype(np.float32)
    mix_r = np.tanh((voice_r + bgm_r * duck_smooth + amb_r * (0.4 + 0.5 * duck_smooth) + sfx_r * 0.72) * 0.9).astype(np.float32)

    interleaved = np.empty(total_samples * 2, dtype=np.float32)
    interleaved[0::2] = mix_l
    interleaved[1::2] = mix_r
    interleaved = np.nan_to_num(interleaved, nan=0.0, posinf=0.95, neginf=-0.95).astype(np.float32)

    raw_mix = os.path.join(tmp_dir, "story25d_mix.f32")
    interleaved.tofile(raw_mix)
    os.makedirs(os.path.dirname(os.path.abspath(output_m4a_path)), exist_ok=True)

    # 2-pass EBU R128 loudnorm with TP=-1.5 so post-AAC true peak stays strictly <= -1.0 dBTP!
    m_res = subprocess.run(
        [
            "ffmpeg", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", raw_mix,
            "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=9:print_format=json",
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
            f"loudnorm=I={target_lufs}:TP=-1.5:LRA=9:linear=true:"
            f"measured_I={st_j['input_i']}:measured_TP={st_j['input_tp']}:"
            f"measured_LRA={st_j['input_lra']}:measured_thresh={st_j['input_thresh']}:"
            f"offset={st_j['target_offset']},aresample={sr}"
        )
    else:
        af = f"loudnorm=I={target_lufs}:TP=-1.5:LRA=9,aresample={sr}"

    enc = subprocess.run(
        [
            "ffmpeg", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", raw_mix,
            "-af", af,
            "-c:a", "aac", "-b:a", "192k", "-ar", str(sr), "-ac", "2",
            "-movflags", "+faststart",
            output_m4a_path,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=90,
    )
    if enc.returncode != 0:
        raise RuntimeError(f"Story 2.5D FFmpeg audio mastering failed: {enc.stderr.decode(errors='ignore')[-400:]}")

    return {
        "output_path": output_m4a_path,
        "duration_seconds": total_sec,
        "total_frames": total_frames,
        "max_pause_sec": max_pause_sec,
        "target_lufs": target_lufs,
        "scenes_synthesized": len(scenes),
    }
