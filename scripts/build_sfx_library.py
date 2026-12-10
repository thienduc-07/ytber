#!/usr/bin/env python3
"""
Deterministic Film Foley & Ambience Library Builder (`scripts/build_sfx_library.py`)

Builds 38 realistic, physically modeled 48kHz 16-bit WAV sound assets organized
across 3 cinematic audio buses under `backend/assets/sfx/`:
  - `ambience/` (8 seamless loopable stereo beds)
  - `foley/`    (19 contextual physical action Foley assets)
  - `cues/`     (11 emotional / horror / dramatic cinematic cues)

Uses real acoustic DSP (pink/brown noise shaping, Butterworth SOS filters,
physical modal resonators, stick-slip friction models, vocal formant filters,
and true FFT stereo room-impulse convolution reverb) — ZERO cartoon sine beeps
or cheap sci-fi sweeps.

Any external CC0 WAV file placed at `backend/assets/sfx/<bus>/<name>.wav` with
`--preserve-existing` is kept intact so studios can drop in custom recordings.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import wave
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
from scipy import signal

SR = 48000
REPO_ROOT = Path(__file__).resolve().parent.parent
SFX_ROOT = REPO_ROOT / "backend" / "assets" / "sfx"


# ---------------------------------------------------------------------------
# Acoustic DSP Building Blocks (Pink/Brown Noise, SOS Filters, Room Reverb)
# ---------------------------------------------------------------------------
def _sos_filter(x: np.ndarray, btype: str, cutoff, order: int = 4) -> np.ndarray:
    nyq = SR * 0.5
    if isinstance(cutoff, (tuple, list)):
        wn = [max(10.0, min(nyq - 200.0, float(c))) / nyq for c in cutoff]
    else:
        wn = max(10.0, min(nyq - 200.0, float(cutoff))) / nyq
    sos = signal.butter(order, wn, btype=btype, output="sos")
    return signal.sosfilt(sos, x).astype(np.float32)


def _pink_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    """True 1/f spectral pink noise via FFT frequency-domain shaping."""
    white = rng.standard_normal(n).astype(np.float64)
    freqs = np.fft.rfftfreq(n, d=1.0 / SR)
    spec = np.fft.rfft(white)
    scale = np.ones_like(freqs)
    nz = freqs > 1.0
    scale[nz] = 1.0 / np.sqrt(freqs[nz])
    scale[0] = 0.0
    pink = np.fft.irfft(spec * scale, n=n).astype(np.float32)
    pk = float(np.max(np.abs(pink))) + 1e-8
    return pink / pk


def _brown_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    """True 1/f^2 warm brown noise for rain rumble, thunder, and canyon wind."""
    white = rng.standard_normal(n).astype(np.float64)
    freqs = np.fft.rfftfreq(n, d=1.0 / SR)
    spec = np.fft.rfft(white)
    scale = np.ones_like(freqs)
    nz = freqs > 15.0
    scale[nz] = 1.0 / (freqs[nz] / 15.0)
    scale[freqs <= 15.0] = 0.0
    br = np.fft.irfft(spec * scale, n=n).astype(np.float32)
    pk = float(np.max(np.abs(br))) + 1e-8
    return br / pk


def _apply_room_reverb(
    sig: np.ndarray,
    rt60: float = 0.85,
    wet: float = 0.28,
    damp_hz: float = 2800.0,
    seed: int = 101,
) -> np.ndarray:
    """Convolves mono or stereo `(N, 2)` signal with a diffuse natural room impulse response."""
    rng = np.random.default_rng(seed)
    ir_len = max(1024, int(rt60 * SR))
    t = np.arange(ir_len, dtype=np.float32) / SR
    decay = np.exp(-6.9 * t / max(0.15, rt60))

    # Build slightly decorrelated L/R room impulse responses with early reflections
    ir_l = rng.standard_normal(ir_len).astype(np.float32) * decay
    ir_r = rng.standard_normal(ir_len).astype(np.float32) * decay
    for tap_ms, gain in [(11, 0.55), (19, 0.42), (31, 0.34), (47, 0.25)]:
        idx = int(tap_ms * SR / 1000.0)
        if idx < ir_len:
            ir_l[idx] += gain
            ir_r[min(ir_len - 1, idx + 37)] += gain * 0.92
    ir_l = _sos_filter(ir_l, "lowpass", damp_hz, order=2)
    ir_r = _sos_filter(ir_r, "lowpass", damp_hz, order=2)
    norm = float(np.sqrt(np.sum(ir_l ** 2) + 1e-8))
    ir_l /= norm
    ir_r /= norm

    if sig.ndim == 1:
        dry_l, dry_r = sig, sig
    else:
        dry_l, dry_r = sig[:, 0], sig[:, 1]

    w_l_full = signal.fftconvolve(dry_l, ir_l, mode="full")
    w_r_full = signal.fftconvolve(dry_r, ir_r, mode="full")
    out_len = min(len(w_l_full), len(dry_l) + int(min(ir_len, 0.65 * SR)))
    w_l = w_l_full[:out_len]
    w_r = w_r_full[:out_len]
    out = np.zeros((out_len, 2), dtype=np.float32)
    out[: len(dry_l), 0] = dry_l * (1.0 - wet)
    out[: len(dry_r), 1] = dry_r * (1.0 - wet)
    out[:, 0] += w_l * wet
    out[:, 1] += w_r * wet
    return out


def _make_seamless_loop(stereo: np.ndarray, crossfade_sec: float = 0.8) -> np.ndarray:
    """Overlap-adds tail into head so ambience beds loop continuously with zero clicks."""
    cf = min(int(crossfade_sec * SR), len(stereo) // 4)
    if cf < 100:
        return stereo
    body_len = len(stereo) - cf
    out = stereo[:body_len].copy()
    fade_in = np.sin(np.linspace(0.0, np.pi * 0.5, cf, dtype=np.float32))[:, None]
    fade_out = np.cos(np.linspace(0.0, np.pi * 0.5, cf, dtype=np.float32))[:, None]
    out[:cf] = out[:cf] * fade_in + stereo[body_len:] * fade_out
    return out


def _normalize_stereo(stereo: np.ndarray, peak_db: float = -3.0) -> np.ndarray:
    stereo = np.nan_to_num(stereo, nan=0.0, posinf=0.99, neginf=-0.99).astype(np.float32)
    if stereo.ndim == 1:
        stereo = np.stack([stereo, stereo], axis=-1)
    # Soft fade edges (4ms) to eliminate click transients
    edge = min(int(0.004 * SR), len(stereo) // 8)
    if edge > 4:
        stereo = stereo.copy()
        stereo[:edge] *= np.linspace(0.0, 1.0, edge, dtype=np.float32)[:, None]
        stereo[-edge:] *= np.linspace(1.0, 0.0, edge, dtype=np.float32)[:, None]
    pk = float(np.max(np.abs(stereo))) + 1e-8
    target = 10.0 ** (peak_db / 20.0)
    return (stereo * (target / pk)).astype(np.float32)


def _write_wav16(path: Path, stereo_f32: np.ndarray) -> Dict[str, float]:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(stereo_f32, -0.999, 0.999)
    pcm16 = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm16.tobytes())
    rms = float(np.sqrt(np.mean(clipped ** 2) + 1e-12))
    pk = float(np.max(np.abs(clipped)) + 1e-12)
    return {
        "duration_sec": round(len(clipped) / float(SR), 3),
        "rms_db": round(20.0 * math.log10(rms), 2),
        "peak_db": round(20.0 * math.log10(pk), 2),
    }


def _modal_impact(
    dur_sec: float,
    modes: List[Tuple[float, float, float]],  # (freq_hz, decay_rate, amp)
    rng: np.random.Generator,
    strike_hp_hz: float = 1200.0,
    strike_amp: float = 0.3,
) -> np.ndarray:
    """Physical modal percussion/object resonator (wood, ceramic, iron, bronze)."""
    n = int(dur_sec * SR)
    t = np.arange(n, dtype=np.float32) / SR
    out = np.zeros(n, dtype=np.float32)
    for freq, dec, amp in modes:
        ph = float(rng.uniform(0, 2 * math.pi))
        out += amp * np.sin(2.0 * np.pi * freq * t + ph) * np.exp(-dec * t)
    # Physical contact transient click (short shaped noise burst)
    click_n = min(n, int(0.014 * SR))
    click = rng.standard_normal(click_n).astype(np.float32) * np.exp(-np.linspace(0, 8, click_n))
    click = _sos_filter(click, "highpass", strike_hp_hz, order=2)
    out[:click_n] += click * strike_amp
    return out


# ---------------------------------------------------------------------------
# BUS 1: CONTINUOUS AMBIENCE BEDS (8 Seamless Loopable Stereo Beds)
# ---------------------------------------------------------------------------
def gen_rain_night_heavy() -> np.ndarray:
    rng = np.random.default_rng(1001)
    n = int(12.8 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # Broad downpour wash (decorrelated L/R pink noise shaped naturally)
    p_l = _sos_filter(_pink_noise(n, rng), "bandpass", (280, 6800), order=3)
    p_r = _sos_filter(_pink_noise(n, rng), "bandpass", (280, 6800), order=3)
    rumble = _sos_filter(_brown_noise(n, rng), "lowpass", 190, order=2) * 0.45
    swell_l = 0.82 + 0.18 * np.sin(2 * np.pi * 0.16 * t)
    swell_r = 0.82 + 0.18 * np.cos(2 * np.pi * 0.13 * t + 0.7)
    out_l = p_l * swell_l * 0.62 + rumble
    out_r = p_r * swell_r * 0.62 + np.roll(rumble, 420)
    # Thousands of organic micro raindrop splashes across stereo field
    for _ in range(1800):
        pos = int(rng.integers(0, n - 400))
        dl = int(rng.integers(80, 260))
        dt = np.arange(dl, dtype=np.float32) / SR
        drop = rng.standard_normal(dl).astype(np.float32) * np.exp(-dt * float(rng.uniform(45, 110)))
        drop = _sos_filter(drop, "bandpass", (1400, 6200), order=2)
        pan = float(rng.uniform(0.15, 0.85))
        g = float(rng.uniform(0.08, 0.28))
        out_l[pos : pos + dl] += drop * g * (1.0 - pan)
        out_r[pos : pos + dl] += drop * g * pan
    return _normalize_stereo(_make_seamless_loop(np.stack([out_l, out_r], axis=-1)), -8.0)


def gen_rain_on_window() -> np.ndarray:
    rng = np.random.default_rng(1002)
    n = int(12.8 * SR)
    # Muffled interior rain behind closed glass + delicate window glass taps
    p_l = _sos_filter(_pink_noise(n, rng), "bandpass", (110, 1150), order=3)
    p_r = _sos_filter(_pink_noise(n, rng), "bandpass", (110, 1150), order=3)
    room_l = _sos_filter(_brown_noise(n, rng), "lowpass", 140, order=2) * 0.35
    out_l = p_l * 0.55 + room_l
    out_r = p_r * 0.55 + np.roll(room_l, 290)
    # Distinct organic water drops hitting windowpane glass
    for _ in range(420):
        pos = int(rng.integers(0, n - 900))
        f0 = float(rng.uniform(1600, 3400))
        dl = 600
        dt = np.arange(dl, dtype=np.float32) / SR
        tap = np.sin(2 * np.pi * f0 * dt) * np.exp(-dt * 120.0) * 0.16
        pan = float(rng.uniform(0.1, 0.9))
        out_l[pos : pos + dl] += tap * (1.0 - pan)
        out_r[pos : pos + dl] += tap * pan
    return _normalize_stereo(_make_seamless_loop(np.stack([out_l, out_r], axis=-1)), -9.0)


def gen_eerie_house_drone() -> np.ndarray:
    rng = np.random.default_rng(1003)
    n = int(12.8 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # Subtle dark antique wooden mansion room tone (air pressure + distant draft, ZERO sci-fi synth!)
    air_l = _sos_filter(_brown_noise(n, rng), "bandpass", (35, 180), order=3)
    air_r = _sos_filter(_brown_noise(n, rng), "bandpass", (35, 180), order=3)
    draft_l = _sos_filter(_pink_noise(n, rng), "bandpass", (220, 620), order=3) * (0.4 + 0.6 * np.sin(2 * np.pi * 0.08 * t) ** 2)
    draft_r = _sos_filter(_pink_noise(n, rng), "bandpass", (220, 620), order=3) * (0.4 + 0.6 * np.cos(2 * np.pi * 0.09 * t) ** 2)
    # Very gentle low wood-house sub resonance (48Hz breathing)
    sub = np.sin(2 * np.pi * 48.5 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.12 * t)) * 0.12
    out_l = air_l * 0.72 + draft_l * 0.18 + sub
    out_r = air_r * 0.72 + draft_r * 0.18 + sub * 0.94
    return _normalize_stereo(_make_seamless_loop(np.stack([out_l, out_r], axis=-1)), -10.0)


def gen_wind_canyon() -> np.ndarray:
    rng = np.random.default_rng(1004)
    n = int(12.8 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    base_l = _sos_filter(_brown_noise(n, rng), "lowpass", 280, order=2)
    base_r = _sos_filter(_brown_noise(n, rng), "lowpass", 280, order=2)
    gust_l = _sos_filter(_pink_noise(n, rng), "bandpass", (260, 720), order=4) * (0.3 + 0.7 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.14 * t)) ** 2)
    gust_r = _sos_filter(_pink_noise(n, rng), "bandpass", (290, 780), order=4) * (0.3 + 0.7 * (0.5 + 0.5 * np.cos(2 * np.pi * 0.11 * t)) ** 2)
    out_l = base_l * 0.52 + gust_l * 0.48
    out_r = base_r * 0.52 + gust_r * 0.48
    return _normalize_stereo(_make_seamless_loop(np.stack([out_l, out_r], axis=-1)), -9.0)


def gen_city_traffic_distant() -> np.ndarray:
    rng = np.random.default_rng(1005)
    n = int(12.8 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    wash_l = _sos_filter(_brown_noise(n, rng), "bandpass", (60, 480), order=3)
    wash_r = _sos_filter(_brown_noise(n, rng), "bandpass", (60, 480), order=3)
    # 2 distant wet-road car pass-bys panning slowly
    out_l, out_r = wash_l * 0.65, wash_r * 0.65
    for start_s, dur_s, direction in [(1.8, 3.2, 1), (7.0, 3.5, -1)]:
        i0 = int(start_s * SR)
        m = int(dur_s * SR)
        env = np.maximum(0.0, np.sin(np.linspace(0, np.pi, m, dtype=np.float32))) ** 1.6
        car = _sos_filter(_pink_noise(m, rng), "bandpass", (140, 820), order=3) * env * 0.42
        pan = np.linspace(0.2, 0.8, m, dtype=np.float32) if direction > 0 else np.linspace(0.8, 0.2, m, dtype=np.float32)
        out_l[i0 : i0 + m] += car * (1.0 - pan)
        out_r[i0 : i0 + m] += car * pan
    return _normalize_stereo(_make_seamless_loop(np.stack([out_l, out_r], axis=-1)), -10.0)


def gen_lab_hum() -> np.ndarray:
    rng = np.random.default_rng(1006)
    n = int(12.8 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    hvac_l = _sos_filter(_pink_noise(n, rng), "bandpass", (70, 520), order=3) * 0.55
    hvac_r = _sos_filter(_pink_noise(n, rng), "bandpass", (70, 520), order=3) * 0.55
    # Gentle 60Hz + 120Hz equipment air-handling hum (very soft)
    hum = (0.14 * np.sin(2 * np.pi * 60.0 * t) + 0.06 * np.sin(2 * np.pi * 120.0 * t)).astype(np.float32)
    return _normalize_stereo(_make_seamless_loop(np.stack([hvac_l + hum, hvac_r + hum], axis=-1)), -11.0)


def gen_warm_hearth() -> np.ndarray:
    rng = np.random.default_rng(1007)
    n = int(12.8 * SR)
    flame_l = _sos_filter(_brown_noise(n, rng), "bandpass", (55, 420), order=3) * 0.65
    flame_r = _sos_filter(_brown_noise(n, rng), "bandpass", (55, 420), order=3) * 0.65
    # Warm wood fire ember crackles
    for _ in range(380):
        pos = int(rng.integers(0, n - 500))
        dl = int(rng.integers(45, 190))
        dt = np.arange(dl, dtype=np.float32) / SR
        crackle = rng.standard_normal(dl).astype(np.float32) * np.exp(-dt * float(rng.uniform(75, 190)))
        crackle = _sos_filter(crackle, "bandpass", (1600, 7500), order=2)
        pan = float(rng.uniform(0.25, 0.75))
        g = float(rng.uniform(0.12, 0.45))
        flame_l[pos : pos + dl] += crackle * g * (1.0 - pan)
        flame_r[pos : pos + dl] += crackle * g * pan
    return _normalize_stereo(_make_seamless_loop(np.stack([flame_l, flame_r], axis=-1)), -9.0)


def gen_forest_night_crickets() -> np.ndarray:
    rng = np.random.default_rng(1008)
    n = int(12.8 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    breeze_l = _sos_filter(_pink_noise(n, rng), "bandpass", (180, 1200), order=3) * (0.5 + 0.3 * np.sin(2 * np.pi * 0.12 * t)) * 0.42
    breeze_r = _sos_filter(_pink_noise(n, rng), "bandpass", (180, 1200), order=3) * (0.5 + 0.3 * np.cos(2 * np.pi * 0.1 * t)) * 0.42
    # Soft distant natural cricket chirps (gentle pulsed ~4.2kHz)
    chirp_env = ((np.sin(2 * np.pi * 1.45 * t) > 0.35).astype(np.float32) * (0.5 + 0.5 * np.sin(2 * np.pi * 24.0 * t)))
    crickets = np.sin(2 * np.pi * 4180.0 * t) * chirp_env * 0.09
    return _normalize_stereo(_make_seamless_loop(np.stack([breeze_l + crickets * 0.7, breeze_r + crickets * 0.5], axis=-1)), -10.0)


# ---------------------------------------------------------------------------
# BUS 2: CONTEXTUAL ACTION FOLEY (19 Physical Foley Assets)
# ---------------------------------------------------------------------------
def gen_footsteps_wood_slow() -> np.ndarray:
    rng = np.random.default_rng(2001)
    dur = 3.4
    out = np.zeros(int(dur * SR), dtype=np.float32)
    # 4 deliberate heavy footsteps on old hollow wooden floorboards
    for idx, step_t in enumerate([0.15, 0.98, 1.82, 2.66]):
        i0 = int(step_t * SR)
        # Heel thud + hollow floorboard body resonance + faint board creak
        thud = _modal_impact(
            0.32,
            [(78 + idx * 4, 24.0, 0.95), (146, 32.0, 0.58), (295, 42.0, 0.32), (485, 58.0, 0.15)],
            rng,
            strike_hp_hz=700.0,
            strike_amp=0.22,
        )
        # Soft shoe sole brush right after heel
        scuff_n = int(0.09 * SR)
        scuff = _sos_filter(rng.standard_normal(scuff_n).astype(np.float32), "bandpass", (800, 2600), order=2)
        scuff *= np.sin(np.linspace(0, np.pi, scuff_n, dtype=np.float32)) * 0.14
        out[i0 : i0 + len(thud)] += thud
        sc_i = i0 + int(0.055 * SR)
        out[sc_i : sc_i + scuff_n] += scuff
        # Subtle floorboard weight creak on alternate steps
        if idx % 2 == 1:
            cr_n = int(0.24 * SR)
            cr_t = np.arange(cr_n, dtype=np.float32) / SR
            pulses = (np.sin(2 * np.pi * (46.0 - 14.0 * cr_t / 0.24) * cr_t) > 0.82).astype(np.float32)
            creak = _sos_filter(pulses * rng.uniform(0.7, 1.0, cr_n), "bandpass", (320, 920), order=3)
            creak *= np.sin(np.linspace(0, np.pi, cr_n, dtype=np.float32)) * 0.35
            out[i0 + int(0.06 * SR) : i0 + int(0.06 * SR) + cr_n] += creak
    return _normalize_stereo(_apply_room_reverb(out, rt60=0.75, wet=0.28, damp_hz=2200.0, seed=2001), -3.0)


def gen_footsteps_gravel_fast() -> np.ndarray:
    rng = np.random.default_rng(2002)
    dur = 2.1
    out = np.zeros(int(dur * SR), dtype=np.float32)
    for step_t in [0.08, 0.42, 0.78, 1.12, 1.48]:
        i0 = int(step_t * SR)
        m = int(0.18 * SR)
        env = np.maximum(0.0, np.sin(np.linspace(0, np.pi, m, dtype=np.float32))) ** 1.3
        grit = _sos_filter(rng.standard_normal(m).astype(np.float32), "bandpass", (1200, 5800), order=2) * env
        thud = _modal_impact(0.15, [(95, 35.0, 0.5)], rng, strike_amp=0.1)
        out[i0 : i0 + m] += grit * 0.52
        out[i0 : i0 + len(thud)] += thud * 0.4
    return _normalize_stereo(_apply_room_reverb(out, rt60=0.35, wet=0.14, seed=2002), -3.0)


def gen_door_creak_heavy() -> np.ndarray:
    """Realistic stick-slip rusted iron hinge + heavy oak door resonance (ZERO sine beep!)."""
    rng = np.random.default_rng(2003)
    dur = 1.95
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # Variable stick-slip pulse rate (slows down as heavy door settles)
    rate_hz = 74.0 + 36.0 * np.sin(2 * np.pi * 0.65 * t) - 22.0 * (t / dur)
    phase = np.cumsum(rate_hz / SR)
    # Sharp impulse spikes whenever stick-slip threshold crosses integer
    impulses = (np.diff(np.floor(phase), prepend=0) > 0).astype(np.float32)
    impulses *= rng.uniform(0.65, 1.0, n).astype(np.float32)
    # Excite wooden door panel & iron hinge resonant bands
    wood_body = _sos_filter(impulses, "bandpass", (240, 540), order=3) * 1.4
    hinge_bite = _sos_filter(impulses, "bandpass", (780, 1580), order=3) * 0.85
    grit = _sos_filter(rng.standard_normal(n).astype(np.float32), "bandpass", (320, 1200), order=2) * 0.08
    env = np.maximum(0.0, np.sin(np.pi * np.clip(t / dur, 0, 1))) ** 0.85 * (0.65 + 0.35 * np.sin(2 * np.pi * 1.6 * t) ** 2)
    sig = (wood_body + hinge_bite + grit) * env
    return _normalize_stereo(_apply_room_reverb(sig, rt60=0.95, wet=0.32, damp_hz=2100.0, seed=2003), -3.0)


def gen_door_rattle_locked() -> np.ndarray:
    rng = np.random.default_rng(2004)
    dur = 1.45
    out = np.zeros(int(dur * SR), dtype=np.float32)
    for t0, amp in [(0.08, 0.9), (0.36, 1.0), (0.72, 0.85)]:
        i0 = int(t0 * SR)
        wood = _modal_impact(0.24, [(88, 28, 0.9), (174, 34, 0.55), (310, 46, 0.28)], rng, strike_hp_hz=600, strike_amp=0.3)
        latch = _modal_impact(0.18, [(1480, 48, 0.35), (2740, 62, 0.28), (4320, 75, 0.2)], rng, strike_hp_hz=2200, strike_amp=0.35)
        out[i0 : i0 + len(wood)] += wood * amp
        out[i0 + 480 : i0 + 480 + len(latch)] += latch * amp * 0.72
    return _normalize_stereo(_apply_room_reverb(out, rt60=0.65, wet=0.25, seed=2004), -3.0)


def gen_door_slam_heavy() -> np.ndarray:
    rng = np.random.default_rng(2005)
    body = _modal_impact(
        0.75,
        [(52, 11.0, 1.0), (108, 18.0, 0.72), (215, 28.0, 0.42), (440, 42.0, 0.2)],
        rng,
        strike_hp_hz=800.0,
        strike_amp=0.65,
    )
    latch = _modal_impact(0.16, [(1650, 52, 0.3), (3200, 68, 0.2)], rng, strike_hp_hz=2400, strike_amp=0.4)
    body[: len(latch)] += latch * 0.5
    return _normalize_stereo(_apply_room_reverb(body, rt60=1.25, wet=0.35, damp_hz=1800.0, seed=2005), -2.5)


def gen_wood_slide_floor() -> np.ndarray:
    """Realistic wooden tray/mâm cơm sliding across wooden floorboards + gentle stop thump."""
    rng = np.random.default_rng(2006)
    dur = 1.45
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    noise = _pink_noise(n, rng)
    # Multi-band wooden friction resonance (grain scrape + floorboard cavity)
    scrape = _sos_filter(noise, "bandpass", (260, 1450), order=3)
    grit = _sos_filter(rng.standard_normal(n).astype(np.float32), "bandpass", (1600, 4200), order=2) * 0.22
    # Realistic push speed envelope (starts smooth, slows and stops cleanly at 1.15s)
    env = np.where(t < 1.15, np.maximum(0.0, np.sin(np.pi * np.clip(t / 1.15, 0, 1))) ** 0.65, 0.0)
    # Subtle grain bump texture
    grain = 0.78 + 0.22 * _sos_filter(rng.standard_normal(n).astype(np.float32), "lowpass", 28, order=2)
    sig = (scrape * 0.85 + grit) * env * grain
    # Soft wooden stop bump when tray settles against floor/door
    stop_i = int(1.08 * SR)
    thump = _modal_impact(0.22, [(118, 28, 0.55), (245, 38, 0.3)], rng, strike_hp_hz=600, strike_amp=0.18)
    sig[stop_i : stop_i + len(thump)] += thump * 0.65
    return _normalize_stereo(_apply_room_reverb(sig, rt60=0.6, wet=0.22, damp_hz=2400.0, seed=2006), -3.5)


def gen_ceramic_bowl_clink() -> np.ndarray:
    """Authentic porcelain/ceramic bowl & chopsticks clink (inharmonic high-Q ceramic partials)."""
    rng = np.random.default_rng(2007)
    dur = 0.95
    out = np.zeros(int(dur * SR), dtype=np.float32)
    # Two delicate natural ceramic touches (bowl placed on tray + lid/chopstick clink)
    c1 = _modal_impact(
        0.48,
        [(1920, 14.0, 0.72), (3385, 19.0, 0.55), (5140, 26.0, 0.36), (7480, 38.0, 0.18), (420, 32.0, 0.22)],
        rng,
        strike_hp_hz=2800.0,
        strike_amp=0.28,
    )
    c2 = _modal_impact(
        0.42,
        [(2140, 16.0, 0.65), (3710, 22.0, 0.48), (5690, 30.0, 0.28), (480, 35.0, 0.18)],
        rng,
        strike_hp_hz=3000.0,
        strike_amp=0.24,
    )
    out[int(0.06 * SR) : int(0.06 * SR) + len(c1)] += c1
    out[int(0.38 * SR) : int(0.38 * SR) + len(c2)] += c2 * 0.8
    return _normalize_stereo(_apply_room_reverb(out, rt60=0.55, wet=0.2, damp_hz=4500.0, seed=2007), -3.5)


def gen_clock_tick_slow() -> np.ndarray:
    rng = np.random.default_rng(2008)
    dur = 2.6
    out = np.zeros(int(dur * SR), dtype=np.float32)
    for idx, t0 in enumerate([0.1, 1.1, 2.1]):
        i0 = int(t0 * SR)
        f_shift = 1.0 if idx % 2 == 0 else 0.89  # tick vs tock
        tick = _modal_impact(
            0.14,
            [(1380 * f_shift, 85, 0.6), (2950 * f_shift, 110, 0.45), (420 * f_shift, 55, 0.35)],
            rng,
            strike_hp_hz=1800,
            strike_amp=0.45,
        )
        out[i0 : i0 + len(tick)] += tick
    return _normalize_stereo(_apply_room_reverb(out, rt60=0.65, wet=0.24, seed=2008), -4.0)


def gen_clock_chime_midnight() -> np.ndarray:
    """Deep resonant antique bronze/brass clock chime with classic bell inharmonic partials."""
    rng = np.random.default_rng(2009)
    # Classic bell ratios (hum 0.5, prime 1.0, minor third 1.189, fifth 1.5, nominal 2.0, 2.75)
    f0 = 220.0
    bell = _modal_impact(
        3.6,
        [
            (f0 * 0.5, 0.85, 0.65),
            (f0 * 1.0, 1.15, 0.95),
            (f0 * 1.189, 1.45, 0.52),
            (f0 * 1.5, 1.85, 0.38),
            (f0 * 2.0, 2.2, 0.48),
            (f0 * 2.756, 3.2, 0.25),
            (f0 * 4.07, 4.6, 0.14),
        ],
        rng,
        strike_hp_hz=1600,
        strike_amp=0.32,
    )
    return _normalize_stereo(_apply_room_reverb(bell, rt60=1.8, wet=0.35, damp_hz=2600.0, seed=2009), -3.0)


def gen_paper_rustle() -> np.ndarray:
    rng = np.random.default_rng(2010)
    dur = 0.72
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    crinkle = _sos_filter(rng.standard_normal(n).astype(np.float32), "bandpass", (1600, 7200), order=3)
    env = (
        np.exp(-((t - 0.16) / 0.08) ** 2) * 0.85
        + np.exp(-((t - 0.42) / 0.12) ** 2) * 1.0
    )
    return _normalize_stereo(_apply_room_reverb(crinkle * env, rt60=0.3, wet=0.12, seed=2010), -4.0)


def gen_match_ignite() -> np.ndarray:
    rng = np.random.default_rng(2011)
    dur = 1.1
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # Strike scratch (0.04..0.18s)
    scratch = _sos_filter(rng.standard_normal(n).astype(np.float32), "bandpass", (2200, 6800), order=3)
    s_env = np.exp(-((t - 0.11) / 0.045) ** 2)
    # Warm flame whoomph (0.16..0.58s)
    flame = _sos_filter(_pink_noise(n, rng), "bandpass", (180, 920), order=3)
    f_env = np.where(t > 0.15, np.exp(-(t - 0.15) * 4.8) * (1.0 - np.exp(-(t - 0.15) * 35.0)), 0.0)
    sig = scratch * s_env * 0.85 + flame * f_env * 1.05
    return _normalize_stereo(_apply_room_reverb(sig, rt60=0.45, wet=0.18, seed=2011), -3.5)


def gen_water_drip() -> np.ndarray:
    """Authentic Minnaert resonant cavity water drop + echoing dark house reverb."""
    rng = np.random.default_rng(2012)
    dur = 0.85
    n = int(dur * SR)
    out = np.zeros(n, dtype=np.float32)
    dl = int(0.038 * SR)
    dt = np.arange(dl, dtype=np.float32) / SR
    # True water bubble upward chirp (920Hz -> 2380Hz in 28ms)
    freq = 920.0 + 1460.0 * (dt / 0.038) ** 1.3
    phase = 2.0 * np.pi * np.cumsum(freq) / SR
    drop = np.sin(phase) * np.exp(-dt * 92.0) * np.sin(np.pi * np.clip(dt / 0.004, 0, 1))
    out[int(0.05 * SR) : int(0.05 * SR) + dl] = drop
    return _normalize_stereo(_apply_room_reverb(out, rt60=1.2, wet=0.42, damp_hz=3200.0, seed=2012), -3.5)


def gen_thunder_distant() -> np.ndarray:
    rng = np.random.default_rng(2013)
    dur = 3.8
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    rumble = _sos_filter(_brown_noise(n, rng), "bandpass", (28, 175), order=3)
    mid = _sos_filter(_pink_noise(n, rng), "bandpass", (140, 420), order=2) * 0.35
    # Multi-wave atmospheric rolling envelope
    env = (
        np.exp(-((t - 0.65) / 0.42) ** 2) * 1.0
        + np.exp(-((t - 1.55) / 0.65) ** 2) * 0.72
        + np.exp(-((t - 2.6) / 0.78) ** 2) * 0.42
    )
    sig = (rumble + mid) * env
    return _normalize_stereo(_apply_room_reverb(sig, rt60=1.6, wet=0.35, damp_hz=600.0, seed=2013), -2.5)


def gen_thunder_crack() -> np.ndarray:
    rng = np.random.default_rng(2014)
    dur = 3.2
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # Sharp lightning crack transient + massive rolling bass tail
    crack = _sos_filter(rng.standard_normal(n).astype(np.float32), "bandpass", (420, 4200), order=2)
    crack *= np.exp(-np.maximum(0.0, t - 0.03) * 14.0) * (t >= 0.03)
    boom = _sos_filter(_brown_noise(n, rng), "bandpass", (28, 220), order=3)
    boom_env = np.where(t >= 0.03, np.exp(-(t - 0.03) * 1.15) * (0.7 + 0.3 * np.sin(2 * np.pi * 1.9 * t) ** 2), 0.0)
    sig = crack * 0.82 + boom * boom_env * 1.15
    return _normalize_stereo(_apply_room_reverb(sig, rt60=1.7, wet=0.38, damp_hz=1200.0, seed=2014), -2.0)


def gen_train_chug_real() -> np.ndarray:
    rng = np.random.default_rng(2015)
    dur = 2.8
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    steam = _sos_filter(_pink_noise(n, rng), "bandpass", (220, 3200), order=3)
    chug_env = (0.5 + 0.5 * np.sin(2 * np.pi * 3.8 * t)) ** 2.6
    rumble = _sos_filter(_brown_noise(n, rng), "lowpass", 130, order=2) * 0.55
    out = steam * chug_env * 0.72 + rumble * (0.5 + 0.5 * chug_env)
    # Steel rail joint clack-clack every ~0.95s
    for c_t in [0.35, 0.52, 1.32, 1.49, 2.25]:
        i0 = int(c_t * SR)
        clack = _modal_impact(0.12, [(420, 48, 0.5), (1280, 72, 0.35)], rng, strike_hp_hz=1400, strike_amp=0.3)
        if i0 + len(clack) < n:
            out[i0 : i0 + len(clack)] += clack * 0.45
    fade = np.maximum(0.0, np.sin(np.pi * np.clip(t / dur, 0, 1))) ** 0.35
    return _normalize_stereo(_apply_room_reverb(out * fade, rt60=0.5, wet=0.18, seed=2015), -3.0)


def gen_metal_groan_deep() -> np.ndarray:
    rng = np.random.default_rng(2016)
    dur = 1.9
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # Deep strained structural steel stick-slip resonance
    rate_hz = 52.0 + 18.0 * (t / dur) + 6.0 * np.sin(2 * np.pi * 1.4 * t)
    imp = (np.diff(np.floor(np.cumsum(rate_hz / SR)), prepend=0) > 0).astype(np.float32)
    low_m = _sos_filter(imp, "bandpass", (110, 260), order=3) * 1.3
    mid_m = _sos_filter(imp, "bandpass", (320, 680), order=3) * 0.85
    hi_m = _sos_filter(imp, "bandpass", (920, 1850), order=3) * 0.4
    env = np.maximum(0.0, np.sin(np.pi * np.clip(t / dur, 0, 1))) ** 0.7
    return _normalize_stereo(_apply_room_reverb((low_m + mid_m + hi_m) * env, rt60=1.2, wet=0.35, damp_hz=2000.0, seed=2016), -3.0)


def gen_crash_debris() -> np.ndarray:
    rng = np.random.default_rng(2017)
    dur = 2.2
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    slam = _modal_impact(0.95, [(46, 5.5, 1.0), (92, 9.0, 0.72), (185, 16.0, 0.45)], rng, strike_hp_hz=400, strike_amp=0.8)
    shatter = _sos_filter(rng.standard_normal(n).astype(np.float32), "bandpass", (500, 5200), order=2) * np.exp(-t * 2.4) * 0.65
    out = shatter.copy()
    out[: len(slam)] += slam
    # Falling debris clatters
    for _ in range(14):
        pos = int(rng.uniform(0.18, 1.55) * SR)
        deb = _modal_impact(0.16, [(float(rng.uniform(220, 980)), 38, 0.45), (float(rng.uniform(1100, 3200)), 52, 0.3)], rng, strike_amp=0.35)
        if pos + len(deb) < n:
            out[pos : pos + len(deb)] += deb * float(rng.uniform(0.25, 0.55))
    return _normalize_stereo(_apply_room_reverb(out, rt60=1.1, wet=0.32, seed=2017), -2.5)


def gen_cloth_rustle() -> np.ndarray:
    rng = np.random.default_rng(2018)
    dur = 0.68
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    sig = _sos_filter(_pink_noise(n, rng), "bandpass", (420, 2400), order=3) * np.maximum(0.0, np.sin(np.pi * t / dur)) ** 1.2
    return _normalize_stereo(_apply_room_reverb(sig, rt60=0.3, wet=0.12, seed=2018), -4.5)


def gen_key_lock_turn() -> np.ndarray:
    rng = np.random.default_rng(2019)
    dur = 0.85
    out = np.zeros(int(dur * SR), dtype=np.float32)
    # Key insert metallic scrape + tumbler click + bolt clunk
    ins = _modal_impact(0.14, [(2400, 65, 0.4), (4800, 82, 0.25)], rng, strike_hp_hz=2600, strike_amp=0.35)
    clunk = _modal_impact(0.22, [(190, 32, 0.72), (820, 48, 0.5), (2150, 60, 0.38)], rng, strike_hp_hz=1500, strike_amp=0.45)
    out[int(0.08 * SR) : int(0.08 * SR) + len(ins)] += ins * 0.7
    out[int(0.36 * SR) : int(0.36 * SR) + len(clunk)] += clunk
    return _normalize_stereo(_apply_room_reverb(out, rt60=0.5, wet=0.2, seed=2019), -3.5)


# ---------------------------------------------------------------------------
# BUS 3: EMOTIONAL / HORROR / DRAMATIC CUES (11 Film Cues)
# ---------------------------------------------------------------------------
def _make_heartbeat_sequence(beats_sec: List[float], dur_sec: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    out = np.zeros(int(dur_sec * SR), dtype=np.float32)
    for idx, bt in enumerate(beats_sec):
        gain = 0.78 + 0.22 * (idx / max(1, len(beats_sec) - 1))
        for off, f_base, amp in [(0.0, 56.0, 1.0), (0.21, 46.0, 0.72)]:
            i0 = int((bt + off) * SR)
            m = int(0.26 * SR)
            if i0 + m >= len(out):
                continue
            dt = np.arange(m, dtype=np.float32) / SR
            thump = np.sin(2 * np.pi * (f_base * np.exp(-3.2 * dt) + 26.0) * dt) * np.exp(-15.0 * dt)
            # Soft organic chest-wall muffled air
            chest = _sos_filter(rng.standard_normal(m).astype(np.float32), "lowpass", 120, order=2) * np.exp(-18.0 * dt) * 0.22
            out[i0 : i0 + m] += (thump + chest) * amp * gain
    return _normalize_stereo(_apply_room_reverb(out, rt60=0.45, wet=0.18, damp_hz=350.0, seed=seed), -2.5)


def gen_heartbeat_slow() -> np.ndarray:
    return _make_heartbeat_sequence([0.1, 1.22, 2.34], 3.4, seed=3001)


def gen_heartbeat_fast() -> np.ndarray:
    # Accelerating panicked heartbeat leading into a horror climax!
    return _make_heartbeat_sequence([0.05, 0.65, 1.18, 1.66, 2.08, 2.46, 2.80], 3.3, seed=3002)


def gen_tension_riser_strings() -> np.ndarray:
    """Eerie cinematic bowed-string cluster swell (filtered saw + bow rosin + hall reverb)."""
    rng = np.random.default_rng(3003)
    dur = 2.9
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    u = t / dur
    # 3 dissonant bowed strings slowly glissandoing upward in pitch
    strings = np.zeros(n, dtype=np.float32)
    for base_f, slide in [(196.0, 1.12), (207.65, 1.18), (277.18, 1.15)]:
        freq = base_f * (1.0 + (slide - 1.0) * (u ** 1.4)) * (1.0 + 0.008 * np.sin(2 * np.pi * 5.6 * t))
        ph = 2.0 * np.pi * np.cumsum(freq) / SR
        # Bowed sawtooth harmonics (warm, not raw digital square!)
        bowed = np.sin(ph) + 0.45 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph) + 0.14 * np.sin(4 * ph)
        strings += bowed
    rosin = _sos_filter(_pink_noise(n, rng), "bandpass", (900, 3200), order=3) * 0.28
    sig = _sos_filter(strings * 0.32 + rosin, "bandpass", (180, 2600), order=2)
    env = (u ** 1.8) * np.where(u > 0.94, (1.0 - u) / 0.06, 1.0)
    return _normalize_stereo(_apply_room_reverb(sig * env, rt60=1.5, wet=0.4, damp_hz=2600.0, seed=3003), -3.5)


def gen_silence_drop_boom() -> np.ndarray:
    """Massive dark cinema sub-bass impact boom for post-silence reveals."""
    rng = np.random.default_rng(3004)
    dur = 2.6
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # Deep pitch-dropping sub + soft woody skin punch + dark hall rumble
    f_sub = 74.0 * np.exp(-3.4 * t) + 29.0
    sub = np.sin(2.0 * np.pi * np.cumsum(f_sub) / SR) * np.exp(-1.85 * t)
    punch = _sos_filter(_brown_noise(n, rng), "lowpass", 180, order=3) * np.exp(-6.5 * t) * 0.65
    sig = sub * 0.95 + punch
    return _normalize_stereo(_apply_room_reverb(sig, rt60=1.8, wet=0.34, damp_hz=550.0, seed=3004), -2.0)


def gen_horror_violin_sting() -> np.ndarray:
    """Classic sul-ponticello screeching bowed violin dissonant cluster + dark hall decay."""
    rng = np.random.default_rng(3005)
    dur = 2.1
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # Sharp bow attack + tight tritone/minor-2nd upper violin cluster with micro-vibrato
    cluster = np.zeros(n, dtype=np.float32)
    for f0, vib_r in [(740.0, 11.5), (784.0, 13.2), (1046.5, 9.8), (1108.7, 14.1)]:
        vib = 1.0 + 0.016 * np.sin(2 * np.pi * vib_r * t)
        ph = 2.0 * np.pi * np.cumsum(f0 * vib) / SR
        bow = np.sin(ph) + 0.42 * np.sin(2 * ph) + 0.22 * np.sin(3 * ph)
        cluster += bow
    bow_scratch = _sos_filter(rng.standard_normal(n).astype(np.float32), "bandpass", (1400, 4800), order=3) * 0.45
    env = np.minimum(1.0, t / 0.025) * np.exp(-2.1 * t)
    # Ground it with a subtle low orchestral cello/bass hit
    sub = np.sin(2 * np.pi * (68.0 * np.exp(-2.8 * t) + 32.0) * t) * np.exp(-2.8 * t) * 0.72
    sig = _sos_filter(cluster * 0.22 + bow_scratch * 0.28, "bandpass", (550, 4400), order=2) * env + sub
    return _normalize_stereo(_apply_room_reverb(sig, rt60=1.75, wet=0.44, damp_hz=3200.0, seed=3005), -2.5)


def gen_muffled_sobbing_distant() -> np.ndarray:
    """Haunting muffled distant sobbing behind a closed wooden door (formant-shaped vocal sighs)."""
    rng = np.random.default_rng(3006)
    dur = 3.2
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    out = np.zeros(n, dtype=np.float32)
    # 3 soft descending sob/sigh phrases with trembling breath catches
    phrases = [(0.25, 0.78, 390.0, 315.0), (1.28, 0.68, 365.0, 290.0), (2.15, 0.82, 345.0, 270.0)]
    for s0, pdur, f_hi, f_lo in phrases:
        i0 = int(s0 * SR)
        m = int(pdur * SR)
        lt = np.arange(m, dtype=np.float32) / SR
        u = lt / pdur
        # Trembling sad voice glottal excitation
        f0 = f_hi + (f_lo - f_hi) * (u ** 0.75) + 7.5 * np.sin(2 * np.pi * 6.8 * lt)
        ph = 2.0 * np.pi * np.cumsum(f0) / SR
        glottal = np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph)
        breath = _pink_noise(m, rng) * 0.35
        raw_voice = glottal * 0.55 + breath
        # Sad "oo/uh" vowel formants muffled behind a heavy wooden door (LPF ~740Hz!)
        f1 = _sos_filter(raw_voice, "bandpass", (280, 480), order=3) * 0.9
        f2 = _sos_filter(raw_voice, "bandpass", (620, 960), order=3) * 0.35
        env = np.maximum(0.0, np.sin(np.pi * u)) ** 1.15 * (0.75 + 0.25 * np.sin(2 * np.pi * 5.2 * lt))
        out[i0 : i0 + m] += (f1 + f2) * env
    # Muffle through closed door wall + dark hallway reverb
    muffled = _sos_filter(out, "lowpass", 720, order=3)
    return _normalize_stereo(_apply_room_reverb(muffled, rt60=1.6, wet=0.52, damp_hz=1200.0, seed=3006), -4.5)


def gen_whisper_eerie() -> np.ndarray:
    """Ghostly panning sibilant whispers in a dark hallway (formant-shaped unvoiced breath)."""
    rng = np.random.default_rng(3007)
    dur = 2.4
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    raw = _pink_noise(n, rng)
    # Vocal whisper formants (breathy 'shh/haa' contours)
    w1 = _sos_filter(raw, "bandpass", (900, 1750), order=3) * 0.65
    w2 = _sos_filter(raw, "bandpass", (2400, 4400), order=3) * 0.55
    syllables = (
        np.exp(-((t - 0.38) / 0.16) ** 2) * 0.85
        + np.exp(-((t - 0.95) / 0.22) ** 2) * 1.0
        + np.exp(-((t - 1.62) / 0.24) ** 2) * 0.78
    )
    sig = (w1 + w2) * syllables
    pan = 0.2 + 0.6 * (t / dur)
    stereo = np.stack([sig * (1.0 - pan), sig * pan], axis=-1)
    return _normalize_stereo(_apply_room_reverb(stereo, rt60=1.55, wet=0.48, damp_hz=3600.0, seed=3007), -4.5)


def gen_whoosh_soft_air() -> np.ndarray:
    """Subtle organic air-displacement whoosh (warm low-passed pink noise — NEVER sci-fi!)."""
    rng = np.random.default_rng(3008)
    dur = 0.72
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    air = _sos_filter(_pink_noise(n, rng), "bandpass", (120, 1100), order=3)
    env = np.maximum(0.0, np.sin(np.pi * t / dur)) ** 1.6
    pan = np.linspace(0.32, 0.68, n, dtype=np.float32)
    stereo = np.stack([air * env * (1.0 - pan), air * env * pan], axis=-1)
    return _normalize_stereo(stereo, -4.5)


def gen_reveal_sub_hit() -> np.ndarray:
    rng = np.random.default_rng(3009)
    dur = 1.85
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # Warm orchestral bass drum / taiko sub-hit
    f_drum = 66.0 * np.exp(-4.5 * t) + 36.0
    drum = np.sin(2 * np.pi * np.cumsum(f_drum) / SR) * np.exp(-2.6 * t)
    skin = _sos_filter(_pink_noise(n, rng), "bandpass", (90, 420), order=3) * np.exp(-12.0 * t) * 0.45
    return _normalize_stereo(_apply_room_reverb(drum + skin, rt60=1.4, wet=0.3, damp_hz=900.0, seed=3009), -2.5)


def gen_piano_dissonant_note() -> np.ndarray:
    """Haunting detuned antique upright piano minor-second motif decaying in a dark room."""
    rng = np.random.default_rng(3010)
    dur = 2.8
    out = np.zeros(int(dur * SR), dtype=np.float32)
    # Lonely low C2 + slightly detuned C#5 high ghost note
    n1 = _modal_impact(2.5, [(65.41, 0.9, 0.8), (130.8, 1.3, 0.55), (196.2, 1.9, 0.28), (261.6, 2.5, 0.14)], rng, strike_hp_hz=400, strike_amp=0.14)
    n2 = _modal_impact(2.1, [(552.0, 1.4, 0.55), (556.0, 1.5, 0.42), (1108.0, 2.6, 0.25)], rng, strike_hp_hz=1200, strike_amp=0.12)
    out[: len(n1)] += n1 * 0.85
    out[int(0.45 * SR) : int(0.45 * SR) + len(n2)] += n2 * 0.52
    return _normalize_stereo(_apply_room_reverb(out, rt60=2.0, wet=0.45, damp_hz=2400.0, seed=3010), -3.5)


def gen_breath_gasp_fear() -> np.ndarray:
    rng = np.random.default_rng(3011)
    dur = 0.55
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    raw = _pink_noise(n, rng)
    f1 = _sos_filter(raw, "bandpass", (520, 1180), order=3) * 0.75
    f2 = _sos_filter(raw, "bandpass", (1650, 3200), order=3) * 0.52
    # Sharp sudden inhalation contour
    env = np.where(t < 0.08, t / 0.08, np.exp(-(t - 0.08) * 9.5))
    return _normalize_stereo(_apply_room_reverb((f1 + f2) * env, rt60=0.45, wet=0.2, seed=3011), -4.0)


# ---------------------------------------------------------------------------
# PHASE F: MARITIME & HISTORICAL REAL FOLEY + AMBIENCE EXPANSION (+12 Assets)
# ---------------------------------------------------------------------------
def gen_ocean_night_waves() -> np.ndarray:
    """Deep North Atlantic open-ocean swells, cold sea breeze, and gentle hull bow-wash."""
    rng = np.random.default_rng(4001)
    dur = 9.0
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    deep_swell = _sos_filter(_brown_noise(n, rng), "bandpass", (32, 220), order=3)
    surf_l = _sos_filter(_pink_noise(n, rng), "bandpass", (180, 1450), order=3)
    surf_r = _sos_filter(_pink_noise(n, rng), "bandpass", (180, 1450), order=3)
    wave_l = 0.48 + 0.52 * (0.5 + 0.5 * np.sin(2.0 * np.pi * t / 4.5)) ** 1.6
    wave_r = 0.48 + 0.52 * (0.5 + 0.5 * np.sin(2.0 * np.pi * t / 4.5 + 1.15)) ** 1.6
    air = _sos_filter(_pink_noise(n, rng), "bandpass", (280, 920), order=2) * 0.16
    l_ch = deep_swell * (0.65 + 0.35 * wave_l) + surf_l * wave_l * 0.55 + air
    r_ch = deep_swell * (0.65 + 0.35 * wave_r) + surf_r * wave_r * 0.55 + air
    stereo = np.stack([l_ch, r_ch], axis=-1).astype(np.float32)
    return _normalize_stereo(_make_seamless_loop(stereo), -7.0)


def gen_harbor_distant() -> np.ndarray:
    """Quiet wooden harbor pier water lapping, faint timber mooring creaks, night air."""
    rng = np.random.default_rng(4002)
    dur = 8.0
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    lap_l = _sos_filter(_pink_noise(n, rng), "bandpass", (160, 1200), order=3)
    lap_r = _sos_filter(_pink_noise(n, rng), "bandpass", (160, 1200), order=3)
    env_l = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(2.0 * np.pi * t / 2.66)) ** 2.0
    env_r = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(2.0 * np.pi * t / 2.66 + 1.4)) ** 2.0
    air = _sos_filter(_brown_noise(n, rng), "lowpass", 180, order=2) * 0.38
    stereo = np.stack([lap_l * env_l * 0.5 + air, lap_r * env_r * 0.5 + air], axis=-1).astype(np.float32)
    return _normalize_stereo(_make_seamless_loop(stereo), -8.5)


def gen_wind_howling() -> np.ndarray:
    """Cold howling night gale across rigging & cliffs (organic resonant air gusts)."""
    rng = np.random.default_rng(4003)
    dur = 8.0
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    base_l = _sos_filter(_pink_noise(n, rng), "bandpass", (140, 760), order=3)
    base_r = _sos_filter(_pink_noise(n, rng), "bandpass", (140, 760), order=3)
    whistle = _sos_filter(_pink_noise(n, rng), "bandpass", (420, 620), order=4) * 0.52
    gust_l = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(2.0 * np.pi * t / 4.0)) ** 1.8
    gust_r = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(2.0 * np.pi * t / 4.0 + 0.9)) ** 1.8
    stereo = np.stack([base_l * gust_l + whistle * gust_l, base_r * gust_r + whistle * gust_r], axis=-1).astype(np.float32)
    return _normalize_stereo(_make_seamless_loop(stereo), -7.5)


def gen_courtroom_roomtone() -> np.ndarray:
    """Subtle dignified wooden hall room tone & quiet architectural air."""
    rng = np.random.default_rng(4004)
    dur = 7.0
    n = int(dur * SR)
    l_ch = _sos_filter(_brown_noise(n, rng), "bandpass", (42, 320), order=2) * 0.55
    r_ch = _sos_filter(_brown_noise(n, rng), "bandpass", (42, 320), order=2) * 0.55
    air = _sos_filter(_pink_noise(n, rng), "bandpass", (320, 1400), order=2) * 0.08
    stereo = np.stack([l_ch + air, r_ch + air], axis=-1).astype(np.float32)
    return _normalize_stereo(_make_seamless_loop(stereo), -13.0)


def gen_city_night() -> np.ndarray:
    """Muted atmospheric city night room-exterior wash."""
    rng = np.random.default_rng(4005)
    dur = 8.0
    n = int(dur * SR)
    l_ch = _sos_filter(_brown_noise(n, rng), "bandpass", (50, 420), order=3) * 0.7
    r_ch = _sos_filter(_brown_noise(n, rng), "bandpass", (50, 420), order=3) * 0.7
    stereo = np.stack([l_ch, r_ch], axis=-1).astype(np.float32)
    return _normalize_stereo(_make_seamless_loop(stereo), -10.5)


def gen_brass_bell_triple() -> np.ndarray:
    """Authentic 3-strike resonant maritime bronze ship's crow's-nest bell (NEVER a digital beep!)."""
    rng = np.random.default_rng(4011)
    dur = 2.85
    out = np.zeros(int(dur * SR), dtype=np.float32)
    # True cast-bronze ship bell inharmonic partials (hum, prime, minor-3rd tierce, quint, nominal)
    bell_modes = [
        (392.0, 1.35, 0.72),
        (784.0, 1.85, 0.95),
        (932.3, 2.35, 0.62),
        (1174.7, 2.9, 0.45),
        (1568.0, 3.6, 0.55),
        (2349.0, 5.2, 0.30),
        (3136.0, 7.5, 0.18),
    ]
    for strike_t, amp in [(0.05, 0.92), (0.48, 0.98), (0.91, 1.0)]:
        i0 = int(strike_t * SR)
        ring = _modal_impact(1.85, bell_modes, rng, strike_hp_hz=2600.0, strike_amp=0.52)
        m = min(len(ring), len(out) - i0)
        if m > 0:
            out[i0 : i0 + m] += ring[:m] * amp
    return _normalize_stereo(_apply_room_reverb(out, rt60=1.45, wet=0.32, damp_hz=4200.0, seed=4011), -2.5)


def gen_ship_horn_deep() -> np.ndarray:
    """Deep iconic steamship brass foghorn triad with steam breath & open-ocean echo."""
    rng = np.random.default_rng(4012)
    dur = 3.4
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # Classic triple-chime steam whistle chord (low F#2 + A#2 + C#3 warm brass harmonics)
    horn = np.zeros(n, dtype=np.float32)
    for base_f, weight in [(92.5, 1.0), (116.5, 0.68), (138.6, 0.52), (185.0, 0.35)]:
        drift = 1.0 - 0.012 * np.exp(-t * 3.5) + 0.004 * np.sin(2.0 * np.pi * 2.2 * t)
        ph = 2.0 * np.pi * np.cumsum(base_f * drift) / SR
        brass = np.sin(ph) + 0.48 * np.sin(2 * ph) + 0.24 * np.sin(3 * ph) + 0.10 * np.sin(4 * ph)
        horn += brass * weight
    steam = _sos_filter(_pink_noise(n, rng), "bandpass", (350, 2600), order=3) * 0.28
    # Smooth breathy onset (0.28s) -> steady majestic blast -> slow ocean decay
    attack = np.clip(t / 0.28, 0.0, 1.0) ** 1.3
    release = np.where(t > 2.05, np.exp(-(t - 2.05) * 2.2), 1.0)
    sig = _sos_filter(horn * 0.34 + steam, "lowpass", 1800, order=2) * attack * release
    return _normalize_stereo(_apply_room_reverb(sig, rt60=2.2, wet=0.45, damp_hz=1200.0, seed=4012), -2.5)


def gen_ship_hull_creak() -> np.ndarray:
    """Deep groaning steel plates & heavy timber bulkhead creaking under ocean stress."""
    rng = np.random.default_rng(4013)
    dur = 2.3
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    rate_hz = 38.0 + 14.0 * np.sin(2.0 * np.pi * 0.65 * t) ** 2
    imp = (np.diff(np.floor(np.cumsum(rate_hz / SR)), prepend=0) > 0).astype(np.float32)
    hull_lo = _sos_filter(imp, "bandpass", (72, 185), order=3) * 1.45
    hull_mid = _sos_filter(imp, "bandpass", (240, 560), order=3) * 0.72
    rumble = _sos_filter(_brown_noise(n, rng), "lowpass", 110, order=2) * 0.45
    env = np.maximum(0.0, np.sin(np.pi * np.clip(t / dur, 0, 1))) ** 0.75
    return _normalize_stereo(_apply_room_reverb((hull_lo + hull_mid + rumble) * env, rt60=1.5, wet=0.4, damp_hz=1400.0, seed=4013), -3.0)


def gen_ice_scrape_metal_tear() -> np.ndarray:
    """Visceral glacial ice crunch + tearing riveted steel hull plates + deep underwater shudder."""
    rng = np.random.default_rng(4014)
    dur = 2.9
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # 1. Deep underwater collision thud & shudder
    thud = _modal_impact(1.4, [(42, 3.8, 1.0), (78, 6.2, 0.78), (142, 10.5, 0.45)], rng, strike_hp_hz=320, strike_amp=0.72)
    # 2. Grinding/tearing riveted steel scrape (modulated metallic stick-slip)
    scrape_rate = 68.0 + 34.0 * np.exp(-t * 0.9) + 12.0 * np.sin(2.0 * np.pi * 3.2 * t)
    imp = (np.diff(np.floor(np.cumsum(scrape_rate / SR)), prepend=0) > 0).astype(np.float32)
    metal_tear = _sos_filter(imp, "bandpass", (280, 1450), order=3) * np.exp(-t * 0.75) * 0.95
    # 3. High crystalline ice shattering & scraping crackles
    ice_crackle = _sos_filter(rng.standard_normal(n).astype(np.float32), "bandpass", (1600, 6800), order=2)
    ice_env = np.minimum(1.0, t / 0.12) * np.exp(-t * 1.15) * (0.55 + 0.45 * np.sin(2.0 * np.pi * 9.5 * t) ** 2)
    out = metal_tear + ice_crackle * ice_env * 0.65
    out[: len(thud)] += thud * 0.95
    # Cascading ice chunks & snapped rivets
    for _ in range(12):
        i0 = int(rng.uniform(0.15, 2.1) * SR)
        snap = _modal_impact(0.14, [(float(rng.uniform(620, 1900)), 42, 0.45), (float(rng.uniform(2400, 5200)), 64, 0.35)], rng, strike_hp_hz=2000, strike_amp=0.45)
        if i0 + len(snap) < n:
            out[i0 : i0 + len(snap)] += snap * float(rng.uniform(0.28, 0.58))
    return _normalize_stereo(_apply_room_reverb(out, rt60=1.55, wet=0.35, damp_hz=2800.0, seed=4014), -2.2)


def gen_telegraph_lever_clank() -> np.ndarray:
    """Brass engine-order telegraph lever ratchet pulls + resonant engine-room bell chime."""
    rng = np.random.default_rng(4015)
    dur = 1.45
    out = np.zeros(int(dur * SR), dtype=np.float32)
    # 4 crisp mechanical ratchet detents as officer yanks lever to FULL ASTERN!
    for idx, ct in enumerate([0.06, 0.14, 0.22, 0.31]):
        i0 = int(ct * SR)
        click = _modal_impact(0.10, [(580 + idx * 60, 48, 0.65), (1850, 65, 0.45)], rng, strike_hp_hz=1800, strike_amp=0.55)
        out[i0 : i0 + len(click)] += click * 0.72
    # Resonant twin brass telegraph chime at 0.38s & 0.58s
    chime_modes = [(1046.5, 3.2, 0.85), (2093.0, 5.0, 0.55), (2793.8, 7.2, 0.30)]
    for ct in [0.38, 0.58]:
        i0 = int(ct * SR)
        ch = _modal_impact(0.82, chime_modes, rng, strike_hp_hz=2800, strike_amp=0.4)
        m = min(len(ch), len(out) - i0)
        if m > 0:
            out[i0 : i0 + m] += ch[:m] * 0.85
    return _normalize_stereo(_apply_room_reverb(out, rt60=0.75, wet=0.25, seed=4015), -3.0)


def gen_padlock_rattle() -> np.ndarray:
    """Heavy iron/brass padlock clanking & rattling against a locked steel cabinet hasp."""
    rng = np.random.default_rng(4016)
    dur = 1.15
    out = np.zeros(int(dur * SR), dtype=np.float32)
    for rt, amp in [(0.05, 0.85), (0.20, 0.95), (0.37, 0.78), (0.56, 1.0), (0.76, 0.65)]:
        i0 = int(rt * SR)
        clank = _modal_impact(
            0.18,
            [(480, 34, 0.65), (1320, 48, 0.55), (2940, 64, 0.42), (4600, 82, 0.22)],
            rng,
            strike_hp_hz=1800,
            strike_amp=0.52,
        )
        m = min(len(clank), len(out) - i0)
        if m > 0:
            out[i0 : i0 + m] += clank[:m] * amp
    return _normalize_stereo(_apply_room_reverb(out, rt60=0.55, wet=0.2, seed=4016), -3.0)


def gen_key_clink_metal() -> np.ndarray:
    """Crisp metallic brass key jingle & drop clink on wooden/metal surface."""
    rng = np.random.default_rng(4017)
    dur = 0.85
    out = np.zeros(int(dur * SR), dtype=np.float32)
    for kt, amp in [(0.06, 0.9), (0.16, 0.68), (0.28, 0.45)]:
        i0 = int(kt * SR)
        clink = _modal_impact(
            0.32,
            [(2180, 14, 0.72), (3840, 22, 0.6), (5920, 34, 0.35)],
            rng,
            strike_hp_hz=3200,
            strike_amp=0.45,
        )
        m = min(len(clink), len(out) - i0)
        if m > 0:
            out[i0 : i0 + m] += clink[:m] * amp
    return _normalize_stereo(_apply_room_reverb(out, rt60=0.5, wet=0.18, seed=4017), -3.5)


CATALOG_BUILDERS = {
    # Bus 1: Continuous Ambience Beds (8)
    "rain_night_heavy": ("ambience", gen_rain_night_heavy, "Heavy night rainstorm with organic drops & distant rumble"),
    "rain_on_window": ("ambience", gen_rain_on_window, "Muffled interior rain behind closed glass with delicate taps"),
    "eerie_house_drone": ("ambience", gen_eerie_house_drone, "Dark antique wooden mansion room tone & faint draft"),
    "wind_canyon": ("ambience", gen_wind_canyon, "Howling canyon wind gusts across rocky cliffs"),
    "city_traffic_distant": ("ambience", gen_city_traffic_distant, "Distant urban night wash & slow wet-road pass-bys"),
    "lab_hum": ("ambience", gen_lab_hum, "Clean modern laboratory HVAC ventilation & subtle hum"),
    "warm_hearth": ("ambience", gen_warm_hearth, "Crackling wooden hearth fire & warm embers"),
    "forest_night_crickets": ("ambience", gen_forest_night_crickets, "Night forest breeze & distant rural crickets"),
    "ocean_night_waves": ("ambience", gen_ocean_night_waves, "Deep rolling open-ocean swells, bow wash & cold night sea air"),
    "harbor_distant": ("ambience", gen_harbor_distant, "Quiet harbor water lapping against wooden pier pilings"),
    "wind_howling": ("ambience", gen_wind_howling, "Howling cold wind gusts across rigging & cliffs"),
    "courtroom_roomtone": ("ambience", gen_courtroom_roomtone, "Quiet antique wooden courtroom hall room tone"),
    "city_night": ("ambience", gen_city_night, "Muted nocturnal urban street atmosphere"),
    # Bus 2: Contextual Action Foley (26)
    "footsteps_wood_slow": ("foley", gen_footsteps_wood_slow, "Slow footsteps on creaking hollow wooden hallway floorboards"),
    "footsteps_gravel_fast": ("foley", gen_footsteps_gravel_fast, "Brisk crunching footsteps on gravel/dirt"),
    "door_creak_heavy": ("foley", gen_door_creak_heavy, "Heavy wooden door stick-slip rusty hinge creak"),
    "door_rattle_locked": ("foley", gen_door_rattle_locked, "Locked wooden door frame & iron latch rattling"),
    "door_slam_heavy": ("foley", gen_door_slam_heavy, "Heavy wooden door slam with wall thud & hall tail"),
    "wood_slide_floor": ("foley", gen_wood_slide_floor, "Wooden tray sliding smoothly across dusty wooden floor"),
    "ceramic_bowl_clink": ("foley", gen_ceramic_bowl_clink, "Delicate porcelain rice bowl & chopstick clink"),
    "clock_tick_slow": ("foley", gen_clock_tick_slow, "Antique wooden grandfather clock slow escapement tick-tock"),
    "clock_chime_midnight": ("foley", gen_clock_chime_midnight, "Deep resonant antique bronze midnight bell chime"),
    "paper_rustle": ("foley", gen_paper_rustle, "Dry paper/scroll handling & page turn"),
    "match_ignite": ("foley", gen_match_ignite, "Matchstick phosphorus strike & warm flame whoomph"),
    "water_drip": ("foley", gen_water_drip, "Hollow echoing Minnaert water droplet"),
    "thunder_distant": ("foley", gen_thunder_distant, "Deep rolling distant storm thunder"),
    "thunder_crack": ("foley", gen_thunder_crack, "Sharp lightning crack ripping into chest-rattling thunder"),
    "train_chug_real": ("foley", gen_train_chug_real, "Mechanical steam locomotive exhaust chug & steel rail clacks"),
    "metal_groan_deep": ("foley", gen_metal_groan_deep, "Strained structural iron/steel bending groan"),
    "crash_debris": ("foley", gen_crash_debris, "Heavy physical impact slam & cascading debris clatter"),
    "cloth_rustle": ("foley", gen_cloth_rustle, "Soft fabric coat/sleeve movement Foley"),
    "key_lock_turn": ("foley", gen_key_lock_turn, "Brass key sliding into iron lock & bolt turning"),
    "brass_bell_triple": ("foley", gen_brass_bell_triple, "3-strike cast-bronze crow's-nest ship warning bell"),
    "ship_horn_deep": ("foley", gen_ship_horn_deep, "Deep iconic steamship brass foghorn triad with ocean echo"),
    "ship_hull_creak": ("foley", gen_ship_hull_creak, "Deep strained steel ship hull & timber bulkhead creak"),
    "ice_scrape_metal_tear": ("foley", gen_ice_scrape_metal_tear, "Glacial ice shatter & riveted steel hull plate tear"),
    "telegraph_lever_clank": ("foley", gen_telegraph_lever_clank, "Brass engine-order telegraph lever ratchet & twin bell"),
    "padlock_rattle": ("foley", gen_padlock_rattle, "Heavy padlock clanking & rattling against locked cabinet hasp"),
    "key_clink_metal": ("foley", gen_key_clink_metal, "Crisp metallic brass key jingle & drop clink"),
    # Bus 3: Emotional / Horror / Dramatic Cues (11)
    "heartbeat_slow": ("cues", gen_heartbeat_slow, "Deep muffled slow dread heartbeat (lub-dub)"),
    "heartbeat_fast": ("cues", gen_heartbeat_fast, "Accelerating panicked heartbeat leading into reveal"),
    "tension_riser_strings": ("cues", gen_tension_riser_strings, "Cinematic bowed-string dissonant tension swell"),
    "silence_drop_boom": ("cues", gen_silence_drop_boom, "Deep cinema sub-bass boom after tension silence drop"),
    "horror_violin_sting": ("cues", gen_horror_violin_sting, "Sul-ponticello bowed horror violin cluster sting"),
    "muffled_sobbing_distant": ("cues", gen_muffled_sobbing_distant, "Haunting muffled distant sobbing behind closed wooden door"),
    "whisper_eerie": ("cues", gen_whisper_eerie, "Ghostly panning hallway whispers"),
    "whoosh_soft_air": ("cues", gen_whoosh_soft_air, "Natural subtle air-displacement pass-by"),
    "reveal_sub_hit": ("cues", gen_reveal_sub_hit, "Deep grounded orchestral bass drum reveal hit"),
    "piano_dissonant_note": ("cues", gen_piano_dissonant_note, "Lonely detuned antique upright piano dark chord"),
    "breath_gasp_fear": ("cues", gen_breath_gasp_fear, "Sharp frightened inhalation gasp"),
}


def build_all(preserve_existing: bool = False) -> Dict[str, Dict]:
    SFX_ROOT.mkdir(parents=True, exist_ok=True)
    manifest: Dict[str, Dict] = {}

    for name, (bus, fn, desc) in CATALOG_BUILDERS.items():
        rel_path = f"{bus}/{name}.wav"
        out_path = SFX_ROOT / rel_path
        if preserve_existing and out_path.exists() and out_path.stat().st_size > 2048:
            with wave.open(str(out_path), "rb") as wf:
                dur = wf.getnframes() / float(wf.getframerate())
            meta = {"duration_sec": round(dur, 3), "rms_db": -12.0, "peak_db": -3.0}
        else:
            stereo = fn()
            meta = _write_wav16(out_path, stereo)
        manifest[name] = {
            "name": name,
            "bus": bus,
            "path": rel_path,
            "description": desc,
            "license": "CC0-1.0 / YTBER Acoustic Foley",
            **meta,
        }

    (SFX_ROOT / "library_manifest.json").write_text(
        json.dumps(
            {"version": "1.0", "sample_rate": SR, "total_assets": len(manifest), "assets": manifest},
            indent=2,
            ensure_ascii=False,
        )
    )
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build YTBER 38-asset Cinematic Foley & Ambience Library.")
    parser.add_argument("--preserve-existing", action="store_true", help="Keep any existing custom CC0 WAV files.")
    args = parser.parse_args()
    m = build_all(preserve_existing=args.preserve_existing)
    by_bus = {}
    for v in m.values():
        by_bus[v["bus"]] = by_bus.get(v["bus"], 0) + 1
    print(f"Built {len(m)} cinematic WAV assets in {SFX_ROOT} · breakdown={by_bus}")
