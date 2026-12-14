"""Sticker asset manager: 8px white sticker outlines, animated GIF/WebP extraction, upload, and starter assets."""

from __future__ import annotations

import math
import os
import re
import uuid
import wave
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageSequence

from .fonts import get_font
from .paths import (
    ASSETS_DIR,
    BACKGROUNDS_DIR,
    BGM_DIR,
    EMOTIONS,
    SFX_DIR,
    SFX_META_FILE,
    STICKERS_DIR,
    ensure_threads_directories,
)
from .schemas import (
    BgmAssetInfo,
    BackgroundAssetInfo,
    EmotionType,
    SfxAssetInfo,
    StickerAssetInfo,
)

SUPPORTED_SFX_EXTS = {".wav", ".mp3", ".ogg", ".m4a"}

SUPPORTED_STICKER_EXTS = {".png", ".webp", ".gif"}
SUPPORTED_BGM_EXTS = {".mp3", ".wav", ".m4a", ".ogg"}
SUPPORTED_BG_EXTS = {".mp4", ".mov", ".webm", ".jpg", ".jpeg", ".png"}


def auto_sticker_outline(
    img: Image.Image,
    stroke_px: int = 8,
    add_shadow: bool = True,
) -> Image.Image:
    """
    Create a crisp TikTok/die-cut sticker border:
      - Smooth rounded white outline (`stroke_px` = 8px) using alpha dilation + anti-aliased smoothing
      - Soft drop shadow underneath for depth against dark/light Threads backgrounds
    """
    rgba = img.convert("RGBA")
    pad = stroke_px + (18 if add_shadow else 6)
    canvas = Image.new("RGBA", (rgba.width + pad * 2, rgba.height + pad * 2), (0, 0, 0, 0))
    canvas.paste(rgba, (pad, pad))

    alpha = canvas.split()[3]
    # Smooth Euclidean-like dilation via GaussianBlur threshold trick for smooth curved corners
    # Avoids blocky diamond/square artifacts of raw MaxFilter alone
    blur_radius = max(2.0, stroke_px * 0.92)
    blurred_alpha = alpha.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    # Map any halo > threshold strongly to opaque white border
    outlined_mask = blurred_alpha.point(lambda p: 255 if p > 18 else int(min(255, p * 12)))

    # Ensure core alpha stays solid white underneath sprite
    outlined_mask = ImageChops.lighter(outlined_mask, alpha)

    white_layer = Image.new("RGBA", canvas.size, (255, 255, 255, 255))
    white_layer.putalpha(outlined_mask)

    if add_shadow:
        shadow_alpha = outlined_mask.filter(ImageFilter.GaussianBlur(radius=7.0))
        shadow_alpha = shadow_alpha.point(lambda p: int(p * 0.36))
        shadow_layer = Image.new("RGBA", canvas.size, (10, 12, 22, 255))
        shadow_layer.putalpha(shadow_alpha)
        shadow_shifted = ImageChops.offset(shadow_layer, 0, 6)
        base = Image.alpha_composite(shadow_shifted, white_layer)
    else:
        base = white_layer

    result = Image.alpha_composite(base, canvas)
    # Trim excessive transparent margins while keeping subtle 4px breathing room
    bbox = result.getbbox()
    if bbox:
        l = max(0, bbox[0] - 4)
        t = max(0, bbox[1] - 4)
        r = min(result.width, bbox[2] + 4)
        b = min(result.height, bbox[3] + 4)
        result = result.crop((l, t, r, b))
    return result


def load_sticker_frames(
    sticker_path: str | Path,
    target_size: int = 230,
    apply_outline: bool = True,
) -> List[Image.Image]:
    """Load static PNG/WebP or animated GIF/WebP frames into normalized RGBA images."""
    p = Path(sticker_path)
    if not p.is_file():
        return []
    frames: List[Image.Image] = []
    # Check if filename already ends with _cutout (pre-outlined starter/uploaded asset)
    already_outlined = "_cutout" in p.stem.lower()
    with Image.open(p) as im:
        is_anim = getattr(im, "is_animated", False) and getattr(im, "n_frames", 1) > 1
        iterator = ImageSequence.Iterator(im) if is_anim else [im]
        for idx, frame in enumerate(iterator):
            if idx >= 48:
                break
            rgba = frame.convert("RGBA")
            w, h = rgba.size
            scale_base = target_size / float(max(w, h, 1))
            nw = max(32, int(round(w * scale_base)))
            nh = max(32, int(round(h * scale_base)))
            resized = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
            if apply_outline and not already_outlined:
                resized = auto_sticker_outline(resized, stroke_px=8, add_shadow=True)
            frames.append(resized)
    return frames


# ---------------------------------------------------------------------------
# High-craft Starter Sticker Generator (cute illustrated chibi reaction mascots)
# ---------------------------------------------------------------------------

def _draw_cute_mascot_sticker(emotion: EmotionType, variant: int = 0) -> Image.Image:
    """
    Draw an illustrated cute chibi cartoon reaction sticker (NOT a boring plain smiley)
    with soft cel shading, thick `#1A1614` ink outlines, comic props, and die-cut 8px white border.
    """
    W, H = 260, 260
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ink = (26, 22, 20, 255)

    # Distinct mascot color palettes by emotion
    palette_map: Dict[EmotionType, Tuple[Tuple[int, int, int], Tuple[int, int, int]]] = {
        "laugh": ((255, 224, 102), (255, 192, 61)),
        "shock": ((186, 230, 253), (125, 211, 252)),
        "angry": ((254, 178, 178), (248, 113, 113)),
        "sad": ((199, 210, 254), (165, 180, 252)),
        "love": ((253, 186, 215), (244, 114, 182)),
        "thinking": ((254, 240, 138), (250, 204, 21)),
        "sarcastic": ((221, 214, 254), (196, 181, 253)),
        "neutral": ((226, 232, 240), (203, 213, 225)),
    }
    base_rgb, shade_rgb = palette_map.get(emotion, palette_map["neutral"])
    if variant == 1:
        # Variant 2 uses a cute warm-cream cat/mochi ear silhouette
        base_rgb, shade_rgb = ((255, 243, 224), (255, 213, 168))

    cx, cy = 130, 140
    # Optional cute cat ears on head for variant 0/1
    if variant == 1 or emotion in ("love", "shock", "laugh"):
        ear_l = [(58, 108), (48, 46), (102, 74)]
        ear_r = [(202, 108), (212, 46), (158, 74)]
        d.polygon(ear_l, fill=base_rgb + (255,), outline=ink, width=7)
        d.polygon(ear_r, fill=base_rgb + (255,), outline=ink, width=7)
        d.polygon([(64, 96), (59, 60), (92, 78)], fill=(255, 158, 181, 255))
        d.polygon([(196, 96), (201, 60), (168, 78)], fill=(255, 158, 181, 255))

    # Plump chibi head / mochi body
    d.ellipse([44, 62, 216, 222], fill=base_rgb + (255,), outline=ink, width=7)
    # Soft cel shading crescent on bottom-right without ever overwriting face fill with black alpha
    crescent_mask = Image.new("L", (W, H), 0)
    cm_draw = ImageDraw.Draw(crescent_mask)
    cm_draw.ellipse([50, 68, 210, 216], fill=255)
    cm_draw.ellipse([36, 52, 198, 200], fill=0)
    shade_layer = Image.new("RGBA", (W, H), shade_rgb + (215,))
    shade_masked = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shade_masked.paste(shade_layer, (0, 0), crescent_mask)
    img = Image.alpha_composite(img, shade_masked)
    d = ImageDraw.Draw(img)
    d.ellipse([44, 62, 216, 222], outline=ink, width=7)

    # Top-left rim sheen
    d.arc([58, 76, 130, 130], start=190, end=255, fill=(255, 255, 255, 220), width=5)

    # Rosy cheeks
    if emotion != "angry":
        d.ellipse([60, 148, 86, 165], fill=(255, 128, 148, 185))
        d.ellipse([174, 148, 200, 165], fill=(255, 128, 148, 185))

    # Little hands / paws peeking at bottom edge
    d.ellipse([68, 198, 102, 228], fill=base_rgb + (255,), outline=ink, width=5)
    d.ellipse([158, 198, 192, 228], fill=base_rgb + (255,), outline=ink, width=5)

    # Facial expressions & comic accent props per emotion
    if emotion == "laugh":
        # Happy >< squinting arcs + huge open laughing mouth + comic tear drops
        d.line([(76, 122), (98, 130), (76, 138)], fill=ink, width=6, joint="curve")
        d.line([(184, 122), (162, 130), (184, 138)], fill=ink, width=6, joint="curve")
        d.chord([96, 142, 164, 192], start=0, end=180, fill=(225, 29, 72, 255), outline=ink, width=5)
        d.ellipse([112, 168, 148, 188], fill=(253, 164, 175, 255))
        # Blue comic laugh tears on sides
        d.polygon([(46, 142), (30, 166), (48, 174), (58, 162)], fill=(56, 189, 248, 255), outline=ink, width=4)
        d.polygon([(214, 142), (230, 166), (212, 174), (202, 162)], fill=(56, 189, 248, 255), outline=ink, width=4)

    elif emotion == "shock":
        # Wide bug-eyes + O mouth + lightning shock marks!
        d.ellipse([70, 108, 114, 152], fill=(255, 255, 255, 255), outline=ink, width=5)
        d.ellipse([146, 108, 190, 152], fill=(255, 255, 255, 255), outline=ink, width=5)
        d.ellipse([88, 126, 98, 136], fill=ink)
        d.ellipse([162, 126, 172, 136], fill=ink)
        d.ellipse([114, 158, 146, 194], fill=(136, 19, 55, 255), outline=ink, width=5)
        # Sweat drop + red exclamation sign
        d.polygon([(214, 62), (202, 90), (226, 90)], fill=(56, 189, 248, 255), outline=ink, width=4)
        f = get_font(42, "bold")
        d.text((34, 42), "?!", font=f, fill=(239, 68, 68, 255), stroke_width=4, stroke_fill=ink)

    elif emotion == "angry":
        # Furrowed V brows + glowing fiery eyes + jagged shout mouth + manga anger vein
        d.line([(72, 106), (112, 126)], fill=ink, width=7)
        d.line([(188, 106), (148, 126)], fill=ink, width=7)
        d.ellipse([80, 124, 106, 144], fill=(255, 255, 255, 255), outline=ink, width=4)
        d.ellipse([154, 124, 180, 144], fill=(255, 255, 255, 255), outline=ink, width=4)
        d.ellipse([88, 130, 98, 140], fill=ink)
        d.ellipse([162, 130, 172, 140], fill=ink)
        d.rounded_rectangle([98, 158, 162, 184], radius=10, fill=(127, 29, 29, 255), outline=ink, width=5)
        # Manga anger vein icon on forehead
        d.line([(186, 70), (194, 82), (184, 92)], fill=(220, 38, 38, 255), width=5)
        d.line([(204, 72), (198, 84), (208, 94)], fill=(220, 38, 38, 255), width=5)

    elif emotion == "sad":
        # Teary shining puppy eyes + trembling curve mouth + waterfall tears
        d.ellipse([76, 116, 112, 150], fill=(30, 41, 59, 255), outline=ink, width=4)
        d.ellipse([148, 116, 184, 150], fill=(30, 41, 59, 255), outline=ink, width=4)
        d.ellipse([83, 122, 95, 134], fill=(255, 255, 255, 255))
        d.ellipse([155, 122, 167, 134], fill=(255, 255, 255, 255))
        # Blue tear streams
        d.rounded_rectangle([84, 146, 102, 202], radius=8, fill=(56, 189, 248, 230), outline=ink, width=3)
        d.rounded_rectangle([158, 146, 176, 202], radius=8, fill=(56, 189, 248, 230), outline=ink, width=3)
        d.arc([108, 164, 152, 186], start=190, end=350, fill=ink, width=6)

    elif emotion == "love":
        # Heart eyes + happy cat smile + floating hearts
        for hx in (92, 168):
            d.ellipse([hx - 18, 116, hx, 134], fill=(225, 29, 72, 255))
            d.ellipse([hx, 116, hx + 18, 134], fill=(225, 29, 72, 255))
            d.polygon([(hx - 17, 129), (hx + 17, 129), (hx, 149)], fill=(225, 29, 72, 255))
        # Cat "w" smile
        d.arc([110, 152, 130, 170], start=10, end=170, fill=ink, width=5)
        d.arc([130, 152, 150, 170], start=10, end=170, fill=ink, width=5)
        # Floating mini heart
        d.ellipse([198, 52, 214, 68], fill=(244, 63, 94, 255))
        d.ellipse([212, 52, 228, 68], fill=(244, 63, 94, 255))
        d.polygon([(199, 63), (227, 63), (213, 82)], fill=(244, 63, 94, 255))

    elif emotion == "thinking":
        # One raised brow, side-glancing eyes, paw under chin + comic `?`
        d.line([(74, 104), (108, 110)], fill=ink, width=6)
        d.line([(152, 114), (186, 106)], fill=ink, width=6)
        d.ellipse([78, 118, 108, 146], fill=(255, 255, 255, 255), outline=ink, width=4)
        d.ellipse([152, 118, 182, 146], fill=(255, 255, 255, 255), outline=ink, width=4)
        d.ellipse([93, 126, 104, 138], fill=ink)
        d.ellipse([167, 126, 178, 138], fill=ink)
        d.line([(114, 168), (144, 164)], fill=ink, width=6)
        f = get_font(46, "bold")
        d.text((196, 40), "?", font=f, fill=(250, 204, 21, 255), stroke_width=4, stroke_fill=ink)

    elif emotion == "sarcastic":
        # Half-lidded unimpressed eyes + smug smirk + raised brow
        d.line([(72, 124), (112, 124)], fill=ink, width=6)
        d.line([(148, 124), (188, 124)], fill=ink, width=6)
        d.chord([76, 124, 108, 146], start=0, end=180, fill=(255, 255, 255, 255), outline=ink, width=4)
        d.chord([152, 124, 184, 146], start=0, end=180, fill=(255, 255, 255, 255), outline=ink, width=4)
        d.ellipse([94, 126, 104, 138], fill=ink)
        d.ellipse([170, 126, 180, 138], fill=ink)
        d.arc([114, 152, 158, 174], start=10, end=140, fill=ink, width=6)

    else:  # neutral
        d.ellipse([80, 122, 106, 148], fill=(30, 41, 59, 255))
        d.ellipse([154, 122, 180, 148], fill=(30, 41, 59, 255))
        d.ellipse([86, 126, 94, 134], fill=(255, 255, 255, 255))
        d.ellipse([160, 126, 168, 134], fill=(255, 255, 255, 255))
        d.arc([110, 154, 150, 176], start=15, end=165, fill=ink, width=6)

    return auto_sticker_outline(img, stroke_px=8, add_shadow=True)


# ---------------------------------------------------------------------------
# Studio Starter Audio Assets (clean WAV SFX + warm loopable BGM beds)
# ---------------------------------------------------------------------------

def _write_stereo_wav(path: Path, samples_lr: np.ndarray, sr: int = 44100) -> None:
    clipped = np.clip(samples_lr, -0.95, 0.95)
    pcm16 = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())


def _generate_starter_sfx() -> None:
    sr = 44100
    rng = np.random.default_rng(2026)

    def _save_mono_or_stereo(name: str, sig: np.ndarray) -> None:
        p = SFX_DIR / name
        if p.exists():
            return
        if sig.ndim == 1:
            _write_stereo_wav(p, np.stack([sig, sig], axis=-1), sr)
        else:
            _write_stereo_wav(p, sig, sr)

    # 1. pop.wav & pop_bright.wav — crisp woody pop
    n = int(0.16 * sr)
    t = np.linspace(0.0, 0.16, n, endpoint=False)
    phase = 2.0 * np.pi * np.cumsum(320.0 + 480.0 * np.exp(-t * 36.0)) / sr
    pop_sig = 0.45 * np.sin(phase) * np.exp(-t * 28.0) * np.minimum(1.0, t / 0.005)
    _save_mono_or_stereo("pop.wav", pop_sig)
    t2 = np.linspace(0.0, 0.15, int(0.15 * sr), endpoint=False)
    ph2 = 2.0 * np.pi * np.cumsum(480.0 + 620.0 * np.exp(-t2 * 40.0)) / sr
    _save_mono_or_stereo("pop_bright.wav", 0.48 * np.sin(ph2) * np.exp(-t2 * 30.0) * np.minimum(1.0, t2 / 0.004))

    # 2. boing.wav & boing_comic.wav
    nb = int(0.28 * sr)
    tb = np.linspace(0.0, 0.28, nb, endpoint=False)
    ph_b = 2.0 * np.pi * np.cumsum(260.0 + 210.0 * (1.0 - np.exp(-tb * 14.0)) + 28.0 * np.sin(2.0 * np.pi * 16.0 * tb)) / sr
    boing_sig = 0.36 * (np.sin(ph_b) + 0.25 * np.sin(2.0 * ph_b)) * np.exp(-tb * 9.5) * np.minimum(1.0, tb / 0.006)
    _save_mono_or_stereo("boing.wav", boing_sig)
    _save_mono_or_stereo("boing_comic.wav", boing_sig * 1.15)

    # 3. whoosh.wav, whoosh_fast.wav, swish_card.wav
    nw = int(0.26 * sr)
    tw = np.linspace(0.0, 0.26, nw, endpoint=False)
    ker = np.ones(42) / 42.0
    warm = np.convolve(np.convolve(rng.normal(0.0, 1.0, nw), ker, mode="same"), ker, mode="same")
    whoosh_sig = 0.55 * warm * (np.sin(np.pi * tw / 0.26) ** 1.6) / (np.max(np.abs(warm)) + 1e-6)
    _save_mono_or_stereo("whoosh.wav", np.stack([whoosh_sig * 0.92, whoosh_sig], axis=-1))

    nf = int(0.18 * sr)
    tf = np.linspace(0.0, 0.18, nf, endpoint=False)
    ker_f = np.ones(20) / 20.0
    fast_n = np.convolve(rng.normal(0.0, 1.0, nf), ker_f, mode="same")
    _save_mono_or_stereo("whoosh_fast.wav", 0.55 * fast_n * (np.sin(np.pi * tf / 0.18) ** 1.8) / (np.max(np.abs(fast_n)) + 1e-6))

    ker_s = np.ones(14) / 14.0
    swish_n = np.convolve(rng.normal(0.0, 1.0, nf), ker_s, mode="same")
    _save_mono_or_stereo("swish_card.wav", 0.45 * swish_n * np.exp(-tf * 18.0) / (np.max(np.abs(swish_n)) + 1e-6))

    # 4. vine_boom.wav — heavy punchy sub-bass thud
    nv = int(0.95 * sr)
    tv = np.linspace(0.0, 0.95, nv, endpoint=False)
    freq_v = 48.0 + 95.0 * np.exp(-tv * 28.0)
    ph_v = 2.0 * np.pi * np.cumsum(freq_v) / sr
    punch_n = np.convolve(rng.normal(0, 1, nv), np.ones(18) / 18.0, mode="same") * np.exp(-tv * 42.0) * 0.4
    vine_sig = np.tanh(1.8 * (np.sin(ph_v) * np.exp(-tv * 2.8) + punch_n)) * 0.72 * np.minimum(1.0, tv / 0.004)
    _save_mono_or_stereo("vine_boom.wav", vine_sig)

    # 5. record_scratch.wav — rhythmic vinyl zip-stop
    nr = int(0.42 * sr)
    tr = np.linspace(0.0, 0.42, nr, endpoint=False)
    f_r = 220.0 + 880.0 * np.sin(2.0 * np.pi * 6.5 * tr) * np.exp(-tr * 3.5)
    ph_r = 2.0 * np.pi * np.cumsum(f_r) / sr
    grit = np.convolve(rng.normal(0, 1, nr), np.ones(8) / 8.0, mode="same") * 0.28
    rec_sig = (np.tanh(2.5 * np.sin(ph_r)) * 0.42 + grit) * np.exp(-tr * 4.5) * np.minimum(1.0, tr / 0.01)
    _save_mono_or_stereo("record_scratch.wav", rec_sig)

    # 6. bruh_drop.wav — deadpan descending brass/bass drop
    nd = int(0.55 * sr)
    td = np.linspace(0.0, 0.55, nd, endpoint=False)
    fd = 175.0 - 95.0 * (td / 0.55) ** 0.7
    ph_d = 2.0 * np.pi * np.cumsum(fd) / sr
    bruh_sig = 0.50 * (np.sin(ph_d) + 0.4 * np.sin(2.0 * ph_d) + 0.2 * np.sin(3.0 * ph_d)) * np.sin(np.pi * td / 0.55) ** 0.6
    _save_mono_or_stereo("bruh_drop.wav", bruh_sig)

    # 7. slap_cartoon.wav — sharp whip snap + slap thwack
    nsl = int(0.24 * sr)
    tsl = np.linspace(0.0, 0.24, nsl, endpoint=False)
    snap_n = rng.normal(0, 1, nsl) * np.exp(-tsl * 48.0)
    whip_ph = 2.0 * np.pi * np.cumsum(900.0 * np.exp(-tsl * 35.0) + 180.0) / sr
    slap_sig = np.clip(0.58 * snap_n + 0.42 * np.sin(whip_ph) * np.exp(-tsl * 24.0), -0.9, 0.9)
    _save_mono_or_stereo("slap_cartoon.wav", slap_sig)

    # 8. shock_sting.wav — dramatic tense stinger chord
    nsh = int(0.75 * sr)
    tsh = np.linspace(0.0, 0.75, nsh, endpoint=False)
    chord = sum(np.sin(2.0 * np.pi * f * tsh) for f in (311.13, 440.0, 622.25, 880.0)) * 0.16
    shock_sig = chord * np.exp(-tsh * 3.8) * np.minimum(1.0, tsh / 0.012)
    _save_mono_or_stereo("shock_sting.wav", shock_sig)

    # 9. laugh_giggle.wav — playful staccato marimba giggle burst
    nl = int(0.48 * sr)
    tl = np.linspace(0.0, 0.48, nl, endpoint=False)
    giggle = np.zeros(nl)
    for bi, freq in enumerate((587.3, 698.5, 659.2, 784.0, 880.0)):
        st = int(bi * 0.08 * sr)
        ln = min(int(0.075 * sr), nl - st)
        if ln > 0:
            tt = np.linspace(0, ln / sr, ln, endpoint=False)
            giggle[st : st + ln] += 0.35 * np.sin(2.0 * np.pi * freq * tt) * np.exp(-tt * 28.0)
    _save_mono_or_stereo("laugh_giggle.wav", giggle)

    # 10. fart_comic.wav — low sputtering comic buzz
    nf_c = int(0.38 * sr)
    tf_c = np.linspace(0.0, 0.38, nf_c, endpoint=False)
    fc_freq = 72.0 - 26.0 * (tf_c / 0.38) + 14.0 * np.sin(2.0 * np.pi * 24.0 * tf_c)
    fc_ph = 2.0 * np.pi * np.cumsum(fc_freq) / sr
    fart_sig = 0.45 * np.tanh(3.2 * np.sin(fc_ph)) * (0.6 + 0.4 * np.sin(2.0 * np.pi * 26.0 * tf_c)) * np.exp(-tf_c * 3.2)
    _save_mono_or_stereo("fart_comic.wav", fart_sig)

    # 11. alert_ding.wav — bright crisp Topic Hook bell chime
    na = int(0.55 * sr)
    ta = np.linspace(0.0, 0.55, na, endpoint=False)
    ding = (0.35 * np.sin(2.0 * np.pi * 987.77 * ta) + 0.22 * np.sin(2.0 * np.pi * 1480.0 * ta)) * np.exp(-ta * 7.5) * np.minimum(1.0, ta / 0.005)
    _save_mono_or_stereo("alert_ding.wav", ding)

    # 12. tv_static_short.wav — 0.20s crisp CRT glitch burst
    nt_s = int(0.20 * sr)
    tt_s = np.linspace(0.0, 0.20, nt_s, endpoint=False)
    crackle = rng.normal(0.0, 1.0, nt_s) * (0.48 + 0.25 * np.sin(2.0 * np.pi * 120.0 * tt_s))
    beep_gl = 0.14 * np.sin(2.0 * np.pi * 1000.0 * tt_s) * (tt_s < 0.07)
    _save_mono_or_stereo("tv_static_short.wav", np.clip(crackle * 0.42 + beep_gl, -0.9, 0.9))

    # 13. tv_static_outro.wav — 0.85s classic TV static hiss + 1kHz test tone + CRT power-off snap
    nt_o = int(0.85 * sr)
    tt_o = np.linspace(0.0, 0.85, nt_o, endpoint=False)
    # Pink-ish textured white noise
    raw_n = rng.normal(0.0, 1.0, nt_o)
    hum_60 = 0.08 * np.sin(2.0 * np.pi * 60.0 * tt_o)
    # 0.15..0.65: crisp snow noise + classic 1kHz faint beep
    snow_env = np.where(tt_o < 0.66, 0.44, np.exp(-(tt_o - 0.66) * 28.0) * 0.40)
    tone_1k = np.where((tt_o >= 0.14) & (tt_o < 0.65), 0.14 * np.sin(2.0 * np.pi * 1000.0 * tt_o), 0.0)
    # 0.65..0.85: descending CRT flyback whistle + hard click off
    crt_drop = np.where(
        tt_o >= 0.65,
        0.32 * np.sin(2.0 * np.pi * (1400.0 * np.exp(-(tt_o - 0.65) * 18.0)) * tt_o) * np.exp(-(tt_o - 0.65) * 16.0),
        0.0,
    )
    tv_out_l = np.clip(raw_n * snow_env + hum_60 + tone_1k + crt_drop, -0.9, 0.9)
    tv_out_r = np.clip(np.roll(raw_n, 47) * snow_env + hum_60 + tone_1k + crt_drop, -0.9, 0.9)
    _save_mono_or_stereo("tv_static_outro.wav", np.stack([tv_out_l, tv_out_r], axis=-1))

    # 14. huh_chime.wav — quick rising inquisitive storytelling pivot chime
    nhu = int(0.24 * sr)
    thu = np.linspace(0.0, 0.24, nhu, endpoint=False)
    f_hu = 520.0 + 360.0 * (thu / 0.24) ** 0.75
    ph_hu = 2.0 * np.pi * np.cumsum(f_hu) / sr
    huh_sig = 0.42 * (np.sin(ph_hu) + 0.22 * np.sin(2.0 * ph_hu)) * np.sin(np.pi * thu / 0.24) ** 0.7
    _save_mono_or_stereo("huh_chime.wav", huh_sig)

    # 15. laugh_burst.wav — playful multi-pulse comedic giggle/pop cadence for Smart Comic SFX Reaction
    nlb = int(0.62 * sr)
    tlb = np.linspace(0.0, 0.62, nlb, endpoint=False)
    lb_sig = np.zeros(nlb, dtype=np.float64)
    for pi, (st_t, freq_p) in enumerate([(0.00, 620.0), (0.12, 740.0), (0.24, 680.0), (0.36, 820.0), (0.48, 700.0)]):
        m = (tlb >= st_t) & (tlb < st_t + 0.10)
        lt = tlb[m] - st_t
        env = np.sin(np.pi * lt / 0.10) ** 1.3
        lb_sig[m] += 0.36 * (np.sin(2.0 * np.pi * (freq_p - 120.0 * lt) * lt) + 0.3 * np.sin(4.0 * np.pi * freq_p * lt)) * env
    _save_mono_or_stereo("laugh_burst.wav", np.clip(lb_sig, -0.9, 0.9))


_SFX_CATALOG_LABELS: Dict[str, Tuple[str, str]] = {
    "pop_bright.wav": ("Pop Sáng (Vào Thẻ)", "transition"),
    "whoosh_fast.wav": ("Whoosh Nhanh (Chuyển Cảnh)", "transition"),
    "swish_card.wav": ("Swish Thẻ (Trượt Nhẹ)", "transition"),
    "boing_comic.wav": ("Boing Đàn Hồi (Sticker)", "transition"),
    "huh_chime.wav": ("Huh?! Chime (Chuyển Ngoặt)", "comedy"),
    "laugh_burst.wav": ("Cười Hài Vỡ Bụng (Chốt Hài)", "comedy"),
    "vine_boom.wav": ("Vine Boom (Chốt Sốc)", "comedy"),
    "record_scratch.wav": ("Record Scratch (Khựng Lại)", "comedy"),
    "bruh_drop.wav": ("Bruh Drop (Cà Khịa/Tụt Mood)", "comedy"),
    "slap_cartoon.wav": ("Bốp Hoạt Hình (Tát Hài)", "comedy"),
    "shock_sting.wav": ("Shock Sting (Bất Ngờ)", "comedy"),
    "laugh_giggle.wav": ("Tiếng Cười Chime (Hài)", "comedy"),
    "fart_comic.wav": ("Fart Hài (Troll)", "comedy"),
    "alert_ding.wav": ("Ding Mở Màn (Topic Hook)", "transition"),
    "tv_static_short.wav": ("TV Glitch Ngắn (0.2s)", "tv"),
    "tv_static_outro.wav": ("Tắt TV Nhiễu Sóng (Outro)", "tv"),
    "pop.wav": ("Pop Chuẩn", "transition"),
    "boing.wav": ("Boing Chuẩn", "transition"),
    "whoosh.wav": ("Whoosh Chuẩn", "transition"),
}


def list_sfx_assets() -> List[SfxAssetInfo]:
    ensure_default_starter_assets()
    out: List[SfxAssetInfo] = []
    for f in sorted(SFX_DIR.iterdir()):
        if not f.is_file() or f.suffix.lower() not in SUPPORTED_SFX_EXTS:
            continue
        label, cat = _SFX_CATALOG_LABELS.get(f.name, (f.stem.replace("_", " ").title(), "custom"))
        is_custom = f.name not in _SFX_CATALOG_LABELS
        dur_s = 0.0
        if f.suffix.lower() == ".wav":
            try:
                with wave.open(str(f), "rb") as wf:
                    if wf.getframerate() > 0:
                        dur_s = round(wf.getnframes() / float(wf.getframerate()), 2)
            except Exception:
                pass
        out.append(
            SfxAssetInfo(
                id=f.name,
                name=label,
                filename=f.name,
                url=f"/api/v1/threads/sfx/file/{f.name}",
                category=cat,
                durationSec=dur_s,
                isCustom=is_custom,
            )
        )
    return out


def save_uploaded_sfx(file_bytes: bytes, original_filename: str, display_name: Optional[str] = None) -> SfxAssetInfo:
    ensure_threads_directories()
    if len(file_bytes) > 20 * 1024 * 1024:
        raise ValueError("File SFX tối đa 20MB.")
    clean = Path(original_filename or "sfx.wav").name
    ext = Path(clean).suffix.lower()
    if ext not in SUPPORTED_SFX_EXTS:
        raise ValueError(f"Định dạng SFX không hỗ trợ ({ext}). Chỉ nhận WAV, MP3, OGG hoặc M4A.")
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(clean).stem).strip("_") or "custom_sfx"
    out_name = f"custom_{stem}_{uuid.uuid4().hex[:5]}{ext}"
    out_path = (SFX_DIR / out_name).resolve()
    if not out_path.is_relative_to(SFX_DIR.resolve()):
        raise ValueError("Tên file không hợp lệ.")
    out_path.write_bytes(file_bytes)
    label = (display_name or "").strip() or Path(clean).stem.replace("_", " ").title()
    return SfxAssetInfo(
        id=out_name,
        name=label,
        filename=out_name,
        url=f"/api/v1/threads/sfx/file/{out_name}",
        category="custom",
        durationSec=0.0,
        isCustom=True,
    )


def _generate_starter_bgm() -> None:
    sr = 44100
    # 1. Catchy upbeat Shorts BGM presets: playful_arcade_bossa & happy_lofi_bounce
    bossa_p = BGM_DIR / "playful_arcade_bossa.wav"
    if not bossa_p.exists():
        dur = 8.0
        n = int(dur * sr)
        t = np.linspace(0.0, dur, n, endpoint=False)
        sig = np.zeros(n, dtype=np.float64)
        # Bouncy Cmaj7 -> Am7 -> Dm7 -> G7 marimba/pluck groove (120 BPM = 0.5s beat)
        progression = [
            (130.81, [261.63, 329.63, 392.00, 493.88]),
            (110.00, [220.00, 261.63, 329.63, 392.00]),
            (146.83, [293.66, 349.23, 440.00, 523.25]),
            (98.00, [246.94, 293.66, 392.00, 440.00]),
        ]
        step = 0.25  # Eighth-note bounce
        for bi in range(32):
            bar = bi // 8
            bass_f, notes = progression[bar % 4]
            st_t = bi * step
            m = (t >= st_t) & (t < min(dur, st_t + 0.24))
            lt = t[m] - st_t
            # Syncopated bossa pluck pattern
            if bi % 8 in (0, 3, 6):
                b_env = np.exp(-lt * 11.0) * np.minimum(1.0, lt / 0.006)
                sig[m] += 0.34 * np.sin(2.0 * np.pi * bass_f * lt) * b_env
            if bi % 8 in (0, 2, 3, 5, 6):
                mel_f = notes[(bi * 3 + bar) % len(notes)]
                m_env = np.exp(-lt * 15.0) * np.minimum(1.0, lt / 0.005)
                sig[m] += 0.26 * (np.sin(2.0 * np.pi * mel_f * lt) + 0.22 * np.sin(4.0 * np.pi * mel_f * lt)) * m_env
            if bi % 4 == 2:
                # Warm chord stab
                c_env = np.exp(-lt * 9.0)
                for cf in notes[:3]:
                    sig[m] += 0.09 * np.sin(2.0 * np.pi * cf * lt) * c_env
        sig_r = np.roll(sig, 140)
        _write_stereo_wav(bossa_p, np.stack([sig * 0.22, sig_r * 0.22], axis=-1), sr)

    bounce_p = BGM_DIR / "happy_lofi_bounce.wav"
    if not bounce_p.exists():
        dur = 8.0
        n = int(dur * sr)
        t = np.linspace(0.0, dur, n, endpoint=False)
        sig = np.zeros(n, dtype=np.float64)
        chords_h = [
            [261.63, 329.63, 392.00, 493.88],
            [293.66, 349.23, 440.00, 523.25],
            [329.63, 392.00, 493.88, 587.33],
            [196.00, 246.94, 329.63, 392.00],
        ]
        for bi in range(16):
            st_t = bi * 0.5
            m = (t >= st_t) & (t < min(dur, st_t + 0.48))
            lt = t[m] - st_t
            ch = chords_h[(bi // 4) % 4]
            env = np.exp(-lt * 6.5) * np.minimum(1.0, lt / 0.01)
            for idx_n, cf in enumerate(ch):
                sig[m] += (0.14 if idx_n == 0 else 0.11) * np.sin(2.0 * np.pi * cf * lt) * env
            mel_f = ch[bi % len(ch)] * 2.0
            sig[m] += 0.08 * np.sin(2.0 * np.pi * mel_f * lt) * np.exp(-lt * 16.0)
        sig_r = np.roll(sig, 160)
        _write_stereo_wav(bounce_p, np.stack([sig * 0.20, sig_r * 0.20], axis=-1), sr)

    specs = [
        ("warm_lofi.wav", [220.0, 261.63, 329.63, 392.0], [174.61, 220.0, 261.63, 329.63], 0.14),
        ("upbeat_chill.wav", [261.63, 329.63, 392.0, 493.88], [196.0, 246.94, 293.66, 392.0], 0.16),
        ("night_story.wav", [196.0, 233.08, 293.66, 349.23], [155.56, 196.0, 233.08, 293.66], 0.13),
    ]
    for fname, chord_a, chord_b, amp in specs:
        p = BGM_DIR / fname
        if p.exists():
            continue
        dur = 8.0  # Seamless 8-second loop
        n = int(dur * sr)
        t = np.linspace(0.0, dur, n, endpoint=False)
        sig = np.zeros(n, dtype=np.float64)
        chords = [chord_a, chord_b, chord_a, chord_b]
        bar_len = dur / 4.0
        for bi, chord in enumerate(chords):
            mask = (t >= bi * bar_len) & (t < (bi + 1) * bar_len)
            lt = t[mask] - bi * bar_len
            env = np.minimum(1.0, lt / 0.12) * np.exp(-lt * 0.65)
            pad = np.zeros_like(lt)
            for freq in chord:
                pad += np.sin(2.0 * np.pi * freq * lt) * 0.25 + np.sin(4.0 * np.pi * freq * lt) * 0.05
            sig[mask] += pad * env
        # Gentle stereo width via micro-delay
        sig_r = np.roll(sig, 180)
        _write_stereo_wav(p, np.stack([sig * amp, sig_r * amp], axis=-1), sr)


def ensure_default_starter_assets() -> None:
    """Populate default cut-out starter stickers (2 per emotion), SFX, and BGM if missing."""
    ensure_threads_directories()
    for emo in EMOTIONS:
        emo_dir = STICKERS_DIR / emo
        existing = [
            f for f in emo_dir.iterdir()
            if f.is_file() and f.suffix.lower() in SUPPORTED_STICKER_EXTS
        ]
        if not existing:
            for variant in (0, 1):
                img = _draw_cute_mascot_sticker(emo, variant=variant)  # type: ignore[arg-type]
                out = emo_dir / f"{emo}_chibi_{variant + 1}_cutout.png"
                img.save(out, format="PNG")
    _generate_starter_sfx()
    _generate_starter_bgm()


def resolve_sticker_for_emotion(emotion: str, index: int = 0) -> Optional[Dict[str, str]]:
    """Pick a sticker matching `emotion` (rotating through available variants) with neutral fallback."""
    ensure_default_starter_assets()
    emo_dir = STICKERS_DIR / (emotion if emotion in EMOTIONS else "neutral")
    files = sorted(
        [f for f in emo_dir.iterdir() if f.is_file() and f.suffix.lower() in SUPPORTED_STICKER_EXTS]
    )
    if not files:
        neutral_dir = STICKERS_DIR / "neutral"
        files = sorted(
            [f for f in neutral_dir.iterdir() if f.is_file() and f.suffix.lower() in SUPPORTED_STICKER_EXTS]
        )
    if not files:
        return None
    chosen = files[index % len(files)]
    rel_url = f"/api/v1/threads/stickers/file/{chosen.parent.name}/{chosen.name}"
    return {
        "id": f"{chosen.parent.name}/{chosen.name}",
        "path": str(chosen),
        "url": rel_url,
    }


def list_stickers_by_emotion() -> Dict[str, List[StickerAssetInfo]]:
    ensure_default_starter_assets()
    grouped: Dict[str, List[StickerAssetInfo]] = {}
    for emo in EMOTIONS:
        emo_dir = STICKERS_DIR / emo
        items: List[StickerAssetInfo] = []
        for f in sorted(emo_dir.iterdir()):
            if not f.is_file() or f.suffix.lower() not in SUPPORTED_STICKER_EXTS:
                continue
            items.append(
                StickerAssetInfo(
                    id=f"{emo}/{f.name}",
                    emotion=emo,  # type: ignore[arg-type]
                    filename=f.name,
                    url=f"/api/v1/threads/stickers/file/{emo}/{f.name}",
                    isAnimated=f.suffix.lower() in {".gif", ".webp"},
                    hasOutline=True,
                )
            )
        grouped[emo] = items
    return grouped


def list_bgm_assets() -> List[BgmAssetInfo]:
    ensure_default_starter_assets()
    labels = {
        "playful_arcade_bossa": "Playful Bossa Bounce (Vui Tươi • Viral Shorts)",
        "happy_lofi_bounce": "Happy Lo-Fi Bounce (Hài Nhẹ Nhàng)",
        "warm_lofi": "Warm Lo-Fi Rhodes (Chill)",
        "upbeat_chill": "Upbeat Pluck (Năng động)",
        "night_story": "Night Story Ambient (Tâm sự / Drama)",
    }
    preferred_order = ["playful_arcade_bossa", "happy_lofi_bounce", "upbeat_chill", "warm_lofi", "night_story"]
    out: List[BgmAssetInfo] = []
    for f in sorted(BGM_DIR.iterdir()):
        if not f.is_file() or f.suffix.lower() not in SUPPORTED_BGM_EXTS:
            continue
        stem = f.stem
        out.append(
            BgmAssetInfo(
                id=stem,
                name=labels.get(stem, stem.replace("_", " ").title()),
                filename=f.name,
                url=f"/api/v1/threads/bgm/file/{f.name}",
                durationSec=8.0,
            )
        )
    out.sort(key=lambda b: (preferred_order.index(b.id) if b.id in preferred_order else 99, b.id))
    return out


def list_background_assets():
    from .backgrounds_manager import list_background_assets as _list_bg

    return _list_bg()


def delete_sticker_asset(sticker_id: str) -> bool:
    """Safely delete a sticker identified by `<emotion>/<filename>` within `STICKERS_DIR`."""
    if not sticker_id or "/" not in sticker_id:
        raise ValueError("ID sticker không hợp lệ.")
    emo, fname = sticker_id.split("/", 1)
    if emo not in EMOTIONS:
        raise ValueError("Thư mục cảm xúc sticker không hợp lệ.")
    clean_fname = Path(fname).name
    if not clean_fname or clean_fname != fname or ".." in fname or "/" in fname or "\\" in fname:
        raise ValueError("Tên file sticker không hợp lệ.")
    target = (STICKERS_DIR / emo / clean_fname).resolve()
    if not target.is_relative_to(STICKERS_DIR.resolve()) or not target.is_file():
        return False
    target.unlink()
    return True


def save_uploaded_sticker(
    file_bytes: bytes,
    original_filename: str,
    emotion: EmotionType = "neutral",
    apply_outline: bool = True,
) -> StickerAssetInfo:
    """Validate uploaded PNG/WebP/GIF, sanitize name, apply 8px white sticker border, and store cleanly."""
    ensure_default_starter_assets()
    if emotion not in EMOTIONS:
        emotion = "neutral"

    clean_name = Path(original_filename or "sticker.png").name
    ext = Path(clean_name).suffix.lower()
    if ext not in SUPPORTED_STICKER_EXTS:
        raise ValueError(f"Định dạng sticker không hỗ trợ ({ext}). Chỉ nhận PNG, WebP hoặc GIF.")

    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(clean_name).stem).strip("_") or "custom"
    uid = uuid.uuid4().hex[:6]
    emo_dir = STICKERS_DIR / emotion

    if ext == ".gif":
        # Preserve animated GIF frames cleanly; outline is applied per-frame during render
        out_name = f"{stem}_{uid}.gif"
        out_path = emo_dir / out_name
        out_path.write_bytes(file_bytes)
        is_anim = True
    else:
        from io import BytesIO
        with Image.open(BytesIO(file_bytes)) as im:
            is_anim = getattr(im, "is_animated", False) and getattr(im, "n_frames", 1) > 1
            if is_anim:
                out_name = f"{stem}_{uid}{ext}"
                out_path = emo_dir / out_name
                out_path.write_bytes(file_bytes)
            else:
                rgba = im.convert("RGBA")
                rgba.thumbnail((240, 240), Image.Resampling.LANCZOS)
                if apply_outline:
                    rgba = auto_sticker_outline(rgba, stroke_px=8, add_shadow=True)
                    out_name = f"{stem}_{uid}_cutout.png"
                else:
                    out_name = f"{stem}_{uid}.png"
                out_path = emo_dir / out_name
                rgba.save(out_path, format="PNG")

    return StickerAssetInfo(
        id=f"{emotion}/{out_name}",
        emotion=emotion,
        filename=out_name,
        url=f"/api/v1/threads/stickers/file/{emotion}/{out_name}",
        isAnimated=is_anim,
        hasOutline=True,
    )
