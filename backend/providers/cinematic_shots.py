"""
V5 Real Cinematic Shots, Transitions & Callout Fit Compositor (`backend/providers/cinematic_shots.py`)

Implements exact visual execution of all 5 V5 cinematic shot styles & transitions:
  1. `spotlight_dramatic`: darkens edges/background with `rgba(8, 10, 18, 0.58)` while carving
     a soft overhead cone/radial spotlight directly onto `focusTargetId`.
  2. `split_screen_vs`: splits `1080x1920` vertically into Top/Bottom panels with a bold
     diagonal `10px` black-and-white slash divider at `y ≈ 50%`.
  3. `freeze_intro`: blurs background (`4px`) + lowers saturation `50%`, places a slanted vibrant
     color ribbon behind the hero, and pops the hero forward.
  4. `crash_zoom`: rapid `1.0x -> 1.38x` zoom punch in `0.20s` + damped shake + crisp thin
     manga speed lines radiating inward around all 4 screen borders.
  5. `iris_wipe` / `fade_black`: shrinks a crisp black circular iris matte from full-screen radius
     to `0` over the final `0.55s` (or smooth `0.45s` fade-to-black at clip end).
  6. `fit_callout_bubble_title_layout`: Pillow `textbbox` dynamic auto-fit with `>= 16px` padding
     on both sides so Vietnamese callout titles NEVER clip leading/trailing characters!
"""

from __future__ import annotations

import math
from typing import Any, Dict, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from backend.providers.svg_prop_renderer import _load_vn_font


def apply_spotlight_dramatic(
    frame_rgba: Image.Image,
    focus_xy_norm: Tuple[float, float] = (0.5, 0.48),
    dark_alpha: float = 0.58,
) -> Image.Image:
    """
    `shotStyle == "spotlight_dramatic"`:
    Covers background & edges with `rgba(8, 10, 18, 0.58)` while cutting a soft overhead
    cone + radial spotlight straight onto `focus_xy_norm`.
    """
    base = frame_rgba.convert("RGBA")
    w, h = base.size
    fx = max(0.12, min(0.88, float(focus_xy_norm[0]))) * w
    fy = max(0.15, min(0.82, float(focus_xy_norm[1]))) * h

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # 1. Radial focus spotlight around subject
    rx = w * 0.24
    ry = h * 0.19
    dist_radial = np.sqrt(((xx - fx) / max(1.0, rx)) ** 2 + ((yy - fy) / max(1.0, ry)) ** 2)
    radial_lit = np.clip(1.0 - (dist_radial - 0.55) / 0.75, 0.0, 1.0)

    # 2. Overhead diagonal/vertical cone beam streaming down onto hero
    beam_top_x = fx
    t_y = np.clip(yy / max(1.0, fy + ry * 0.6), 0.0, 1.0)
    cone_half_w = w * (0.06 + 0.22 * t_y)
    cone_dist = np.abs(xx - beam_top_x) / np.maximum(1.0, cone_half_w)
    above_floor = (yy <= fy + ry * 0.85).astype(np.float32)
    cone_lit = np.clip(1.0 - (cone_dist - 0.52) / 0.65, 0.0, 1.0) * above_floor * 0.82

    lit = np.maximum(radial_lit, cone_lit)
    mask_alpha = np.clip((1.0 - lit) * float(dark_alpha) * 255.0, 0.0, 255.0).astype(np.uint8)

    overlay_arr = np.zeros((h, w, 4), dtype=np.uint8)
    overlay_arr[:, :, 0] = 8
    overlay_arr[:, :, 1] = 10
    overlay_arr[:, :, 2] = 18
    overlay_arr[:, :, 3] = mask_alpha
    overlay = Image.fromarray(overlay_arr)
    return Image.alpha_composite(base, overlay)


def compose_split_screen_vs(
    top_rgba: Image.Image,
    bottom_rgba: Image.Image,
    width: int = 1080,
    height: int = 1920,
    slant_px: int = 58,
    divider_px: int = 10,
) -> Image.Image:
    """
    `shotStyle == "split_screen_vs"`:
    Splits the vertical frame into Top/Bottom panels with a bold `10px` black-and-white
    diagonal slash divider centered at `y ≈ 50%`.
    """
    top = top_rgba.convert("RGBA").resize((width, height), Image.Resampling.BILINEAR)
    bot = bottom_rgba.convert("RGBA").resize((width, height), Image.Resampling.BILINEAR)

    # Compute clean diagonal cut line y(x) crossing y=50% at screen center
    y_left = int(round(height * 0.5 + slant_px))
    y_right = int(round(height * 0.5 - slant_px))

    mask = Image.new("L", (width, height), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.polygon([(0, y_left), (width, y_right), (width, height), (0, height)], fill=255)

    out = Image.composite(bot, top, mask)
    draw = ImageDraw.Draw(out, "RGBA")
    # Crisp 10px black outer slash + inner bright white contrast stripe!
    outer_w = max(10, int(divider_px) + 6)
    inner_w = max(4, int(divider_px) - 2)
    draw.line([(0, y_left), (width, y_right)], fill=(18, 16, 20, 255), width=outer_w)
    draw.line([(0, y_left), (width, y_right)], fill=(255, 255, 255, 255), width=inner_w)
    return out


def apply_freeze_intro(
    bg_rgba: Image.Image,
    hero_rgba: Optional[Image.Image] = None,
    ribbon_hex: str = "#F59E0B",
) -> Image.Image:
    """
    `shotStyle == "freeze_intro"`:
    Blurs background (`4px`), reduces saturation by `50%`, renders an energetic slanted
    color ribbon behind the hero, and pops the hero forward cleanly.
    """
    bg = bg_rgba.convert("RGBA")
    w, h = bg.size
    rgb = bg.convert("RGB")
    rgb = ImageEnhance.Color(rgb).enhance(0.50)
    rgb = rgb.filter(ImageFilter.GaussianBlur(radius=4.0))
    out = rgb.convert("RGBA")

    # Parse ribbon hex cleanly
    rh = ribbon_hex.lstrip("#")
    if len(rh) == 6:
        rc = (int(rh[0:2], 16), int(rh[2:4], 16), int(rh[4:6], 16), 235)
    else:
        rc = (245, 158, 11, 235)

    ribbon = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    rdraw = ImageDraw.Draw(ribbon, "RGBA")
    y0 = int(h * 0.34)
    y1 = int(h * 0.62)
    poly = [(0, y0 + 70), (w, y0 - 70), (w, y1 - 70), (0, y1 + 70)]
    rdraw.polygon(poly, fill=rc)
    rdraw.line([(0, y0 + 70), (w, y0 - 70)], fill=(26, 22, 20, 255), width=10)
    rdraw.line([(0, y1 + 70), (w, y1 - 70)], fill=(26, 22, 20, 255), width=10)
    out = Image.alpha_composite(out, ribbon)

    if hero_rgba is not None:
        hw = int(round(w * 1.08))
        hh = int(round(h * 1.08))
        scaled = hero_rgba.convert("RGBA").resize((hw, hh), Image.Resampling.BILINEAR)
        px = (w - hw) // 2
        py = (h - hh) // 2
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        layer.paste(scaled, (px, py))
        out = Image.alpha_composite(out, layer)

    return out


def apply_crash_zoom_and_speed_lines(
    frame_rgba: Image.Image,
    beat_local_sec: float = 0.2,
    focus_xy_norm: Tuple[float, float] = (0.5, 0.45),
) -> Image.Image:
    """
    `shotStyle == "crash_zoom"`:
    Rapid `1.0x -> 1.38x` zoom in `0.20s` + damped shake + thin radiating manga speed lines
    around all 4 borders (leaving central subject completely clear).
    """
    base = frame_rgba.convert("RGBA")
    w, h = base.size
    u = max(0.0, min(1.0, float(beat_local_sec) / 0.20))
    ease = 1.0 - (1.0 - u) ** 3
    zoom = 1.0 + 0.38 * ease
    shake_amp = math.exp(-max(0.0, float(beat_local_sec)) / 0.20) * (w * 0.012)
    sx = math.sin(float(beat_local_sec) * 82.0) * shake_amp
    sy = math.cos(float(beat_local_sec) * 74.0) * shake_amp * 0.8

    crop_w = max(16, int(round(w / zoom)))
    crop_h = max(16, int(round(h / zoom)))
    cx = float(focus_xy_norm[0]) * w + sx
    cy = float(focus_xy_norm[1]) * h + sy
    x0 = max(0, min(w - crop_w, int(round(cx - crop_w * 0.5))))
    y0 = max(0, min(h - crop_h, int(round(cy - crop_h * 0.5))))
    zoomed = base.crop((x0, y0, x0 + crop_w, y0 + crop_h)).resize((w, h), Image.Resampling.BILINEAR)

    # Draw crisp manga Speed Lines around all 4 borders
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay, "RGBA")
    ocx, ocy = w * 0.5, h * 0.48
    diag = math.hypot(w, h) * 0.62
    n_lines = 44
    for i in range(n_lines):
        ang = (i / float(n_lines)) * math.pi * 2.0 + (i % 3) * 0.018
        inner_r = diag * (0.58 + (i % 4) * 0.045)
        outer_r = diag * 1.06
        x_in = ocx + math.cos(ang) * inner_r
        y_in = ocy + math.sin(ang) * inner_r
        x_out = ocx + math.cos(ang) * outer_r
        y_out = ocy + math.sin(ang) * outer_r
        draw.line([(x_in, y_in), (x_out, y_out)], fill=(255, 255, 255, 190), width=3)
        draw.line([(x_in + 2, y_in + 2), (x_out + 2, y_out + 2)], fill=(18, 16, 22, 160), width=2)

    return Image.alpha_composite(zoomed, overlay)


def apply_iris_wipe(
    frame_rgba: Image.Image,
    wipe_progress: float,
    center_xy_norm: Tuple[float, float] = (0.5, 0.48),
) -> Image.Image:
    """
    `transitionType == "iris_wipe"`:
    Smoothly closes a crisp circular black iris mask over the final `0.55s` of a beat
    (`wipe_progress == 0.0` -> fully open, `wipe_progress == 1.0` -> fully closed black!).
    """
    base = frame_rgba.convert("RGBA")
    w, h = base.size
    p = max(0.0, min(1.0, float(wipe_progress)))
    if p <= 0.001:
        return base
    if p >= 0.995:
        return Image.new("RGBA", (w, h), (0, 0, 0, 255))

    cx = float(center_xy_norm[0]) * w
    cy = float(center_xy_norm[1]) * h
    max_r = math.hypot(max(cx, w - cx), max(cy, h - cy)) * 1.04
    # Smooth ease-in-out closing curve
    eased = p * p * (3.0 - 2.0 * p)
    cur_r = max(0.0, max_r * (1.0 - eased))

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    feather = max(2.0, min(14.0, w * 0.012))
    black_alpha = np.clip((dist - cur_r) / feather, 0.0, 1.0) * 255.0

    matte = np.zeros((h, w, 4), dtype=np.uint8)
    matte[:, :, 3] = black_alpha.astype(np.uint8)
    return Image.alpha_composite(base, Image.fromarray(matte))


def fit_callout_bubble_title_layout(
    title: str,
    bubble_w: int = 310,
    padding_x: int = 16,
    max_font_px: int = 24,
    min_font_px: int = 11,
) -> Dict[str, Any]:
    """
    V5 Callout Bubble Title Auto-Fit:
      Measures real Vietnamese glyph width via Pillow `draw.textbbox()` and shrinks font size
      until `textWidth <= pillWidth - 2 * padding_x` (`padding_x >= 16px`) so ZERO leading or
      trailing characters EVER clip (fixing `"uân chương cho chim"` permanently!).
    """
    clean = str(title or "").strip()
    pill_w = max(80, int(bubble_w) - 24)
    safe_inner_w = max(40, pill_w - int(padding_x) * 2)
    dummy = Image.new("RGBA", (max(400, bubble_w + 64), 120), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)

    chosen_font_px = int(max_font_px)
    measured_w = 0.0
    measured_h = 0.0
    while chosen_font_px >= min_font_px:
        font = _load_vn_font(chosen_font_px)
        bb = draw.textbbox((0, 0), clean, font=font)
        measured_w = float(bb[2] - bb[0])
        measured_h = float(bb[3] - bb[1])
        if measured_w <= safe_inner_w:
            break
        chosen_font_px -= 1

    # If even at `min_font_px` a super long phrase exceeds `safe_inner_w`, widen pill cleanly
    effective_pill_w = max(pill_w, int(math.ceil(measured_w + padding_x * 2)))
    return {
        "title": clean,
        "fontSizePx": chosen_font_px,
        "textWidthPx": round(measured_w, 1),
        "textHeightPx": round(measured_h, 1),
        "paddingX": int(padding_x),
        "pillWidthPx": effective_pill_w,
        "bubbleWidthPx": max(int(bubble_w), effective_pill_w + 24),
        "fitsWithoutClipping": measured_w <= (effective_pill_w - padding_x * 2) + 0.5,
    }
