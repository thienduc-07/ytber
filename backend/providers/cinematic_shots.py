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
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageEnhance, ImageFilter

from backend.providers.svg_prop_renderer import _load_vn_font, rasterize_svg_to_rgba_wh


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


def compute_iris_wipe_progress(
    beat_local_sec: float,
    beat_duration_sec: float,
    close_dur: float = 0.65,
    black_hold: float = 0.20,
) -> float:
    """
    V5.1 True Iris Wipe Curve:
      - Animates smoothly from `0.0 -> 1.0` over `close_dur` (`0.65s`) ending `black_hold` (`0.20s`)
        before the end of the beat.
      - Holds strictly at `1.0` (100% solid black) during the final `0.20s` black hold!
    """
    dur = max(0.05, float(beat_duration_sec))
    t = max(0.0, float(beat_local_sec))
    c_dur = max(0.10, float(close_dur))
    b_hold = max(0.0, float(black_hold))
    close_start = max(0.0, dur - (c_dur + b_hold))
    hold_start = max(close_start + 0.05, dur - b_hold)
    if t <= close_start:
        return 0.0
    if t >= hold_start:
        return 1.0
    return max(0.0, min(1.0, (t - close_start) / max(0.05, hold_start - close_start)))


def apply_iris_wipe(
    frame_rgba: Image.Image,
    wipe_progress: float,
    center_xy_norm: Tuple[float, float] = (0.5, 0.48),
) -> Image.Image:
    """
    `transitionType == "iris_wipe"`:
    Smoothly closes a crisp circular black iris mask over `0.65s` followed by a `0.20s` pure black hold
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


def render_document_showcase_overlay(
    frame_rgba: Image.Image,
    svg_markup: Optional[str],
    rect: Dict[str, Any],
    label: str = "",
) -> Image.Image:
    """
    V5.1 Document Presentation Layer Compositor:
      Draws a text-bearing document/newspaper/decree SVG strictly in the unobstructed foreground
      with a crisp soft drop shadow so 100% of text stays razor-sharp and NEVER gets occluded by hats/shoulders.
    """
    out = frame_rgba.convert("RGBA")
    if not svg_markup and not str(label or "").strip():
        return out
    x0 = int(rect.get("x0", 540))
    y0 = int(rect.get("y0", 300))
    rw = max(80, int(rect.get("width", 420)))
    rh = max(80, int(rect.get("height", 320)))

    card = rasterize_svg_to_rgba_wh(
        svg_markup=svg_markup,
        width=rw,
        height=rh,
        fallback_kind="document",
        fallback_label=label,
    )

    # Soft grounded drop shadow behind foreground document card
    shadow_layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow_layer, "RGBA")
    sdraw.rounded_rectangle(
        [x0 + 8, y0 + 12, x0 + rw + 8, y0 + rh + 12],
        radius=18,
        fill=(12, 16, 28, 128),
    )
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=9.0))
    out = Image.alpha_composite(out, shadow_layer)

    fg_layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
    fg_layer.paste(card, (x0, y0), card)
    return Image.alpha_composite(out, fg_layer)


def _hex_to_rgba(val: Optional[str], default: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    if not val:
        return default
    try:
        rgb = ImageColor.getrgb(str(val).strip())
        if len(rgb) == 4:
            return (int(rgb[0]), int(rgb[1]), int(rgb[2]), int(rgb[3]))
        return (int(rgb[0]), int(rgb[1]), int(rgb[2]), 255)
    except Exception:
        return default


def render_action_overlays_on_frame(
    frame_rgba: Image.Image,
    overlays: Optional[List[Dict[str, Any]]],
    beat_local_sec: float,
    beat_duration_sec: float,
    width: Optional[int] = None,
    height: Optional[int] = None,
    hero_head_boxes: Optional[List[Tuple[int, int, int, int]]] = None,
    shot_style: str = "standard",
) -> Image.Image:
    """
    V6 Absolute Top Z-Index & Zero Face-Occlusion Action Overlay Compositor:
      - Always draws `comic_text` & `callout_bubble` STRICTLY ON TOP OF `split_screen_vs`,
        `spotlight_dramatic`, `freeze_intro`, `crash_zoom`, `comic_trio`, and `pip_monitor`.
      - Enforces `triggerNorm <= 0.45` and readable visibility `>= 1.1s` (or until beat end).
      - On `shot_style == "split_screen_vs"`, anchors every `comic_text` directly onto the
        center diagonal slash ribbon (`y ≈ 50%`) with bold dark ribbon backing — NEVER covering
        the top character's eyes!
      - Checks every overlay rect against `hero_head_boxes` and pushes strictly above `head_top - 24px`
        whenever any collision would occur!
    """
    out = frame_rgba.convert("RGBA")
    if not overlays:
        return out
    w = int(width or out.size[0])
    h = int(height or out.size[1])
    dur = max(0.3, float(beat_duration_sec))
    t = max(0.0, float(beat_local_sec))
    boxes = list(hero_head_boxes or [])
    min_head_top = min((b[1] for b in boxes), default=None)

    def _overlaps_any_head(r: Tuple[int, int, int, int]) -> bool:
        for b in boxes:
            if not (r[2] <= b[0] or r[0] >= b[2] or r[3] <= b[1] or r[1] >= b[3]):
                return True
        return False

    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer, "RGBA")

    for idx, ov in enumerate(overlays):
        if not isinstance(ov, dict):
            continue
        trig = min(0.45, max(0.0, float(ov.get("triggerNorm") if ov.get("triggerNorm") is not None else 0.15)))
        start_s = trig * dur
        raw_dur_s = max(0.15, float(ov.get("durationNorm") if ov.get("durationNorm") is not None else 0.72)) * dur
        min_vis_s = min(1.10, max(0.15, dur - start_s))
        end_s = min(dur, start_s + max(raw_dur_s, min_vis_s))
        if t < start_s or t > end_s:
            continue

        kind = str(ov.get("kind") or "")
        if kind == "comic_text":
            txt = str(ov.get("text") or "").strip()
            if not txt:
                continue
            font = _load_vn_font(max(34, int(round(w * 0.056))))
            bb = draw.textbbox((0, 0), txt, font=font)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            fill_c = _hex_to_rgba(ov.get("color"), (255, 209, 102, 255))
            stroke_c = _hex_to_rgba(ov.get("strokeColor"), (18, 16, 20, 255))

            if shot_style == "split_screen_vs":
                # V6 Split-Screen Center Diagonal Ribbon Lock (`y ≈ 50%` — NEVER obscures top panel face!)
                pad_x = 26
                pad_y = 14
                rib_w = min(int(w * 0.84), tw + pad_x * 2)
                rib_h = th + pad_y * 2
                cx = w // 2
                cy = int(round(h * 0.50)) + idx * (rib_h + 10)
                rx0, ry0 = cx - rib_w // 2, cy - rib_h // 2
                draw.rounded_rectangle(
                    [rx0, ry0, rx0 + rib_w, ry0 + rib_h],
                    radius=16,
                    fill=(14, 16, 24, 242),
                    outline=(255, 255, 255, 255),
                    width=5,
                )
                draw.text(
                    (cx - tw // 2, cy - th // 2 - 2),
                    txt,
                    font=font,
                    fill=fill_c,
                    stroke_width=5,
                    stroke_fill=stroke_c,
                )
                continue

            off = ov.get("offsetNorm") or [0.0, -0.18]
            cx = int(round(max(0.16, min(0.84, 0.50 + float(off[0]) * 0.5)) * w))
            cy = int(round(max(0.12, min(0.55, 0.22 + float(off[1]) * 0.35 + idx * 0.08)) * h))
            tx = max(int(w * 0.08), min(w - int(w * 0.08) - tw, cx - tw // 2))
            ty = max(int(h * 0.08), min(int(h * 0.55) - th, cy - th // 2))
            if _overlaps_any_head((tx - 16, ty - 10, tx + tw + 16, ty + th + 10)) and min_head_top is not None:
                ty = max(int(h * 0.06), min_head_top - th - 26)
            draw.rounded_rectangle(
                [tx - 18, ty - 10, tx + tw + 18, ty + th + 12],
                radius=14,
                fill=(14, 16, 24, 210),
            )
            draw.text((tx, ty), txt, font=font, fill=fill_c, stroke_width=6, stroke_fill=stroke_c)

        elif kind == "callout_bubble":
            title = str(ov.get("title") or "").strip()
            pos = str(ov.get("position") or "top_right")
            fit = fit_callout_bubble_title_layout(title or "CHI TIẾT", bubble_w=max(260, int(w * 0.34)))
            bw = int(fit["bubbleWidthPx"])
            bh = int(round(bw * 0.88))
            bx = (
                int(w * 0.08)
                if pos == "top_left"
                else (w - bw) // 2
                if pos == "center_top"
                else w - int(w * 0.08) - bw
            )
            by = int(h * 0.10) + idx * 14
            if _overlaps_any_head((bx, by, bx + bw, by + bh)) and min_head_top is not None:
                by = max(int(h * 0.05), min_head_top - bh - 24)
            draw.rounded_rectangle(
                [bx, by, bx + bw, by + bh],
                radius=24,
                fill=(255, 250, 238, 245),
                outline=(26, 22, 20, 255),
                width=6,
            )
            if ov.get("svgMarkup"):
                icon_sz = max(64, int(bh * 0.58))
                ic = rasterize_svg_to_rgba_wh(ov.get("svgMarkup"), width=icon_sz, height=icon_sz)
                layer.paste(ic, (bx + (bw - icon_sz) // 2, by + 16), ic)
            if title:
                font = _load_vn_font(int(fit["fontSizePx"]))
                pill_x0 = bx + 12
                pill_y0 = by + bh - 48
                draw.rounded_rectangle(
                    [pill_x0, pill_y0, bx + bw - 12, by + bh - 10],
                    radius=12,
                    fill=(26, 22, 20, 255),
                )
                bb = draw.textbbox((0, 0), title, font=font)
                tw = bb[2] - bb[0]
                draw.text(
                    (bx + (bw - tw) // 2, pill_y0 + 6),
                    title,
                    font=font,
                    fill=(255, 244, 214, 255),
                )

    return Image.alpha_composite(out, layer)


# ---------------------------------------------------------------------------
# Engine V6: Single-Render Character Lock, Cutaway Cards (4 Themes),
# Comic Trio, PiP Monitor, Diagonal Wipe, Zoom Blur & Seated Furniture!
# ---------------------------------------------------------------------------


def resolve_single_render_characters_v6(
    curr_staging: Optional[List[Dict[str, Any]]],
    prev_staging: Optional[List[Dict[str, Any]]] = None,
    same_zone: bool = True,
    beat_local_sec: float = 0.5,
    transition_sec: float = 0.35,
) -> List[Dict[str, Any]]:
    """
    V6 Strict Single-Render Per `characterId` (Kills Ghost Clone / Double-Draw Bugs!):
      - Deduplicates `curr_staging` so every `characterId` appears AT MOST ONCE.
      - Never keeps characters from `prev_staging` that are NOT in `curr_staging` past 0.20s
        (and strictly excludes them from being double-drawn over current characters).
      - When `same_zone` is True and `0 <= beat_local_sec < transition_sec`, smoothly interpolates
        `(prev_pos -> curr_pos)` of the SAME character instance instead of rendering both old & new!
    """
    seen_ids: set[str] = set()
    prev_by_id: Dict[str, Dict[str, Any]] = {}
    for ps in prev_staging or []:
        cid = str(ps.get("characterId") or "").strip()
        if cid and cid not in prev_by_id:
            prev_by_id[cid] = ps

    t_norm = max(0.0, min(1.0, float(beat_local_sec) / max(0.05, float(transition_sec))))
    eased = t_norm * t_norm * (3.0 - 2.0 * t_norm)
    resolved: List[Dict[str, Any]] = []

    for st in curr_staging or []:
        cid = str(st.get("characterId") or "").strip()
        if not cid or cid in seen_ids:
            continue
        seen_ids.add(cid)
        rec = dict(st)
        curr_pos = list(rec.get("localPos") or [0.0, 0.0, 0.8])
        if len(curr_pos) < 3:
            curr_pos = [0.0, 0.0, 0.8]
        if same_zone and cid in prev_by_id and beat_local_sec < transition_sec:
            pp = list(prev_by_id[cid].get("localPos") or curr_pos)
            if len(pp) >= 3:
                rec["localPos"] = [
                    round(float(pp[0]) + (float(curr_pos[0]) - float(pp[0])) * eased, 3),
                    round(float(pp[1]) + (float(curr_pos[1]) - float(pp[1])) * eased, 3),
                    round(float(pp[2]) + (float(curr_pos[2]) - float(pp[2])) * eased, 3),
                ]
        resolved.append(rec)

    return resolved


def render_cutaway_card(
    theme: str = "",
    svg_markup: Optional[str] = None,
    title: str = "",
    beat_local_sec: float = 0.6,
    beat_duration_sec: float = 2.4,
    width: int = 1080,
    height: int = 1920,
) -> Image.Image:
    """
    V6 Full-Screen Cutaway Card Renderer (`shotStyle == "cutaway_card"`):
      Supports 4 vivid animated full-screen themes (`tv_news`, `polaroid_flash`,
      `blueprint_chart`, `cctv_monitor`) to multiply shot variety across long stories!
    """
    th = str(theme or "").strip().lower()
    if th not in ("tv_news", "polaroid_flash", "blueprint_chart", "cctv_monitor"):
        # Missing/unknown theme is a transparent neutral frame, not an invented news scene.
        return Image.new("RGBA", (width, height), (0, 0, 0, 0))
    dur = max(0.4, float(beat_duration_sec))
    t = max(0.0, float(beat_local_sec))
    u = max(0.0, min(1.0, t / dur))
    label = str(title or "").strip()

    if th == "tv_news":
        # Neutral studio backdrop + centered CRT display; optional ticker copy is script-authored.
        img = Image.new("RGBA", (width, height), (18, 22, 36, 255))
        draw = ImageDraw.Draw(img, "RGBA")
        # Studio radial accent glow behind TV
        for step in range(8, 0, -1):
            r = int(width * 0.14 * step)
            a = int(14 * (9 - step) / 8)
            draw.ellipse([width // 2 - r, height // 2 - r, width // 2 + r, height // 2 + r], fill=(42, 84, 152, a))

        tv_w = int(width * 0.86)
        tv_h = int(height * 0.42)
        tv_x0 = (width - tv_w) // 2
        tv_y0 = int(height * 0.24)
        # Outer vintage casing + antennas
        draw.line([(width // 2 - 40, tv_y0), (width // 2 - 150, tv_y0 - 110)], fill=(180, 190, 208, 255), width=10)
        draw.line([(width // 2 + 40, tv_y0), (width // 2 + 160, tv_y0 - 125)], fill=(180, 190, 208, 255), width=10)
        draw.rounded_rectangle([tv_x0, tv_y0, tv_x0 + tv_w, tv_y0 + tv_h], radius=40, fill=(44, 48, 60, 255), outline=(18, 16, 20, 255), width=12)

        scr_pad = 36
        sx0, sy0 = tv_x0 + scr_pad, tv_y0 + scr_pad
        sx1, sy1 = tv_x0 + tv_w - scr_pad, tv_y0 + tv_h - scr_pad - 62
        draw.rounded_rectangle([sx0, sy0, sx1, sy1], radius=24, fill=(224, 236, 248, 255), outline=(18, 16, 20, 255), width=8)

        art_w, art_h = max(80, sx1 - sx0 - 36), max(80, sy1 - sy0 - 36)
        art = (
            rasterize_svg_to_rgba_wh(svg_markup, width=art_w, height=art_h, fallback_kind="tv_news", fallback_label=label)
            if svg_markup
            else Image.new("RGBA", (art_w, art_h), (0, 0, 0, 0))
        )
        img.alpha_composite(art, (sx0 + 18, sy0 + 18))

        # Subtle CRT scanlines
        for yy in range(sy0 + 4, sy1, 8):
            draw.line([(sx0 + 4, yy), (sx1 - 4, yy)], fill=(12, 18, 30, 34), width=2)

        # Optional script-authored ticker only; absent text means no lower-third is drawn.
        if label:
            tick_y0 = sy1 + 10
            tick_y1 = tv_y0 + tv_h - 18
            draw.rounded_rectangle([sx0, tick_y0, sx1, tick_y1], radius=10, fill=(51, 65, 85, 255), outline=(18, 16, 20, 255), width=5)
            font_size = max(12, int(width * 0.028))
            f_badge = _load_vn_font(font_size)
            available_w = max(1, sx1 - sx0 - 36)
            while draw.textbbox((0, 0), label, font=f_badge)[2] > available_w and font_size > 12:
                font_size -= 1
                f_badge = _load_vn_font(font_size)
            if draw.textbbox((0, 0), label, font=f_badge)[2] <= available_w:
                draw.text(
                    (sx0 + (sx1 - sx0) // 2, (tick_y0 + tick_y1) // 2),
                    label,
                    font=f_badge,
                    fill=(255, 255, 255, 255),
                    anchor="mm",
                )
        return img

    if th == "polaroid_flash":
        # Stylized dark radial dot backdrop + popped tilted (-4°) Polaroid + crisp 0.15s camera flash!
        img = Image.new("RGBA", (width, height), (20, 24, 38, 255))
        draw = ImageDraw.Draw(img, "RGBA")
        # Subtle vintage halftone dot pattern
        step_d = max(32, width // 22)
        for gy in range(step_d // 2, height, step_d):
            for gx in range(step_d // 2, width, step_d):
                draw.ellipse([gx - 4, gy - 4, gx + 4, gy + 4], fill=(255, 255, 255, 18))

        pw = int(width * 0.78)
        ph = int(pw * 1.18)
        card = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card, "RGBA")
        cd.rounded_rectangle([6, 6, pw - 6, ph - 6], radius=16, fill=(252, 249, 242, 255), outline=(24, 20, 18, 255), width=10)
        photo_pad = 36
        photo_h = int(ph * 0.72)
        cd.rectangle([photo_pad, photo_pad, pw - photo_pad, photo_pad + photo_h], fill=(216, 226, 238, 255), outline=(24, 20, 18, 255), width=6)
        art = (
            rasterize_svg_to_rgba_wh(svg_markup, width=pw - photo_pad * 2 - 12, height=photo_h - 12, fallback_kind="photo", fallback_label=label)
            if svg_markup
            else Image.new("RGBA", (pw - photo_pad * 2 - 12, photo_h - 12), (0, 0, 0, 0))
        )
        card.alpha_composite(art, (photo_pad + 6, photo_pad + 6))
        if label:
            cap_size = max(14, int(width * 0.036))
            f_cap = _load_vn_font(cap_size)
            while cd.textbbox((0, 0), label, font=f_cap)[2] > pw - 36 and cap_size > 14:
                cap_size -= 1
                f_cap = _load_vn_font(cap_size)
            if cd.textbbox((0, 0), label, font=f_cap)[2] <= pw - 36:
                cd.text((pw // 2, photo_pad + photo_h + 26), label, font=f_cap, fill=(32, 28, 26, 255), anchor="mt")

        # Slight energetic bounce-in scale & -4° tilt
        pop = 0.86 + 0.14 * min(1.0, t / 0.22)
        rot_card = card.resize((int(pw * pop), int(ph * pop)), Image.Resampling.BILINEAR).rotate(4.0, expand=True, resample=Image.Resampling.BICUBIC)
        px = (width - rot_card.width) // 2
        py = int(height * 0.44 - rot_card.height * 0.5)
        img.alpha_composite(rot_card, (max(0, px), max(0, py)))

        # Crisp 0.15s white flash fade at opening!
        if t < 0.15:
            fa = int(round((1.0 - t / 0.15) * 235))
            flash = Image.new("RGBA", (width, height), (255, 255, 255, fa))
            img = Image.alpha_composite(img, flash)
        return img

    if th == "blueprint_chart":
        # Rich architectural blueprint grid + left-to-right `reveal wipe` chart/document showcase!
        img = Image.new("RGBA", (width, height), (17, 42, 82, 255))
        draw = ImageDraw.Draw(img, "RGBA")
        grid = max(36, width // 24)
        for gx in range(0, width, grid):
            draw.line([(gx, 0), (gx, height)], fill=(120, 186, 255, 36), width=2)
        for gy in range(0, height, grid):
            draw.line([(0, gy), (width, gy)], fill=(120, 186, 255, 36), width=2)
        # Double white technical frame
        draw.rectangle([38, 120, width - 38, height - 340], outline=(210, 236, 255, 190), width=5)

        cw = int(width * 0.82)
        ch = int(height * 0.44)
        cx0 = (width - cw) // 2
        cy0 = int(height * 0.23)
        art = (
            rasterize_svg_to_rgba_wh(svg_markup, width=cw, height=ch, fallback_kind="chart", fallback_label=label)
            if svg_markup
            else Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        )
        reveal_frac = min(1.0, max(0.08, u / 0.65))
        reveal_w = max(8, int(round(cw * reveal_frac)))
        cropped = art.crop((0, 0, reveal_w, ch))
        img.alpha_composite(cropped, (cx0, cy0))
        if reveal_frac < 0.99:
            scan_x = cx0 + reveal_w
            draw.line([(scan_x, cy0), (scan_x, cy0 + ch)], fill=(116, 240, 255, 235), width=6)

        if label:
            hdr_size = max(14, int(width * 0.036))
            f_hdr = _load_vn_font(hdr_size)
            while draw.textbbox((0, 0), label, font=f_hdr)[2] > width - 128 and hdr_size > 14:
                hdr_size -= 1
                f_hdr = _load_vn_font(hdr_size)
            if draw.textbbox((0, 0), label, font=f_hdr)[2] <= width - 128:
                draw.text((64, 144), label, font=f_hdr, fill=(214, 242, 255, 255))
        return img

    # `cctv_monitor`: Full-frame security camera screen with 4 corner reticles, blinking ● REC & live timecode!
    img = Image.new("RGBA", (width, height), (14, 24, 22, 255))
    draw = ImageDraw.Draw(img, "RGBA")
    cw = int(width * 0.80)
    ch = int(height * 0.46)
    art = (
        rasterize_svg_to_rgba_wh(svg_markup, width=cw, height=ch, fallback_kind="cctv", fallback_label=label)
        if svg_markup
        else Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    )
    img.alpha_composite(art, ((width - cw) // 2, int(height * 0.24)))

    # Greenish CCTV scanline & reticle overlay
    for yy in range(0, height, 6):
        draw.line([(0, yy), (width, yy)], fill=(18, 42, 34, 48), width=2)
    m = 58
    arm = 76
    for (rx, ry, dx, dy) in [
        (m, m + 60, 1, 1),
        (width - m, m + 60, -1, 1),
        (m, height - 300, 1, -1),
        (width - m, height - 300, -1, -1),
    ]:
        draw.line([(rx, ry), (rx + dx * arm, ry)], fill=(238, 255, 246, 235), width=7)
        draw.line([(rx, ry), (rx, ry + dy * arm)], fill=(238, 255, 246, 235), width=7)

    if label:
        label_font_size = max(14, int(width * 0.028))
        f_label = _load_vn_font(label_font_size)
        while draw.textbbox((0, 0), label, font=f_label)[2] > width - 2 * m and label_font_size > 14:
            label_font_size -= 1
            f_label = _load_vn_font(label_font_size)
        if draw.textbbox((0, 0), label, font=f_label)[2] <= width - 2 * m:
            draw.text((m, height - 360), label, font=f_label, fill=(195, 255, 224, 240))
    return img


def compose_comic_trio(
    panel_images: List[Image.Image],
    beat_progress: float = 1.0,
    width: int = 1080,
    height: int = 1920,
) -> Image.Image:
    """
    V6 `shotStyle == "comic_trio"`:
      Divides 9:16 canvas into 3 slanted horizontal strips (Top / Mid / Bottom) unlocking
      progressively at `0% -> 33% -> 66%` with bold ink-and-white diagonal comic dividers!
    """
    out = Image.new("RGBA", (width, height), (14, 16, 24, 255))
    if not panel_images:
        return out
    imgs = [im.convert("RGBA").resize((width, height), Image.Resampling.BILINEAR) for im in panel_images[:3]]
    while len(imgs) < 3:
        imgs.append(imgs[-1])

    p = max(0.0, min(1.0, float(beat_progress)))
    slant = int(round(height * 0.025))
    y1_l, y1_r = int(height * 0.34) + slant, int(height * 0.34) - slant
    y2_l, y2_r = int(height * 0.67) - slant, int(height * 0.67) + slant

    polys = [
        [(0, 0), (width, 0), (width, y1_r), (0, y1_l)],
        [(0, y1_l), (width, y1_r), (width, y2_r), (0, y2_l)],
        [(0, y2_l), (width, y2_r), (width, height), (0, height)],
    ]
    thresholds = (0.0, 0.33, 0.66)

    for idx in range(3):
        if p < thresholds[idx]:
            continue
        mask = Image.new("L", (width, height), 0)
        ImageDraw.Draw(mask).polygon(polys[idx], fill=255)
        out = Image.composite(imgs[idx], out, mask)

    draw = ImageDraw.Draw(out, "RGBA")
    for line_pts in ([(0, y1_l), (width, y1_r)], [(0, y2_l), (width, y2_r)]):
        draw.line(line_pts, fill=(18, 16, 20, 255), width=18)
        draw.line(line_pts, fill=(255, 255, 255, 255), width=7)
    return out


def compose_pip_monitor(
    main_rgba: Image.Image,
    pip_rgba: Image.Image,
    label: str = "",
    beat_local_sec: float = 0.5,
    width: int = 1080,
    height: int = 1920,
) -> Image.Image:
    """
    V6 `shotStyle == "pip_monitor"`:
      Keeps the main scene full-frame while placing a crisp ink-bordered secondary inset screen
      in the upper-right corner (e.g. CCTV angle or 2nd character reaction!).
    """
    out = main_rgba.convert("RGBA").resize((width, height), Image.Resampling.BILINEAR)
    pip_w = int(width * 0.35)
    pip_h = int(pip_w * 1.15)
    px0 = width - pip_w - int(width * 0.06)
    py0 = int(height * 0.09)

    # Drop shadow
    sh = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(sh, "RGBA").rounded_rectangle([px0 + 8, py0 + 10, px0 + pip_w + 8, py0 + pip_h + 10], radius=20, fill=(10, 12, 20, 150))
    out = Image.alpha_composite(out, sh)

    inset = pip_rgba.convert("RGBA").resize((pip_w - 16, pip_h - 16), Image.Resampling.BILINEAR)
    frame_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    fd = ImageDraw.Draw(frame_layer, "RGBA")
    fd.rounded_rectangle([px0, py0, px0 + pip_w, py0 + pip_h], radius=20, fill=(20, 24, 34, 255), outline=(255, 255, 255, 255), width=8)
    frame_layer.paste(inset, (px0 + 8, py0 + 8), inset)
    fd.rounded_rectangle([px0, py0, px0 + pip_w, py0 + pip_h], radius=20, outline=(18, 16, 20, 255), width=5)

    clean_label = str(label or "").strip()
    if clean_label:
        label_size = max(12, int(width * 0.022))
        f_lbl = _load_vn_font(label_size)
        while fd.textbbox((0, 0), clean_label, font=f_lbl)[2] > pip_w - 32 and label_size > 12:
            label_size -= 1
            f_lbl = _load_vn_font(label_size)
        if fd.textbbox((0, 0), clean_label, font=f_lbl)[2] <= pip_w - 32:
            fd.text((px0 + 16, py0 + 16), clean_label, font=f_lbl, fill=(255, 255, 255, 245))
    return Image.alpha_composite(out, frame_layer)


def apply_diagonal_wipe_transition(
    prev_rgba: Image.Image,
    curr_rgba: Image.Image,
    progress: float,
    width: int = 1080,
    height: int = 1920,
) -> Image.Image:
    """
    V6 Smooth Cross-Zone `diagonal_wipe` Transition (`0.22s`):
      Sweeps a crisp angled comic slash from left-to-right revealing the new zone cleanly!
    """
    p = max(0.0, min(1.0, float(progress)))
    prev_im = prev_rgba.convert("RGBA").resize((width, height), Image.Resampling.BILINEAR)
    curr_im = curr_rgba.convert("RGBA").resize((width, height), Image.Resampling.BILINEAR)
    if p <= 0.001:
        return prev_im
    if p >= 0.999:
        return curr_im

    eased = p * p * (3.0 - 2.0 * p)
    slant = int(round(width * 0.22))
    cut_top = int(round(-slant + eased * (width + slant * 2)))
    cut_bot = cut_top - slant

    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).polygon([(0, 0), (cut_top, 0), (cut_bot, height), (0, height)], fill=255)
    out = Image.composite(curr_im, prev_im, mask)
    draw = ImageDraw.Draw(out, "RGBA")
    draw.line([(cut_top, 0), (cut_bot, height)], fill=(18, 16, 20, 255), width=16)
    draw.line([(cut_top, 0), (cut_bot, height)], fill=(255, 255, 255, 255), width=6)
    return out


def render_seated_foreground_furniture(
    frame_rgba: Image.Image,
    theme_hint: str = "interrogation",
    waist_y_norm: float = 0.62,
) -> Image.Image:
    """
    V6 Rich Staging Foreground Furniture for `action == "sit"`:
      Draws a crisp ink-outlined foreground desk/table (with warm desk lamp or café mug)
      covering cleanly from `waist_y_norm` downward so seated characters genuinely sit behind
      furniture rather than hovering in empty space!
    """
    out = frame_rgba.convert("RGBA")
    w, h = out.size
    table_top = int(round(max(0.48, min(0.76, float(waist_y_norm))) * h))
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer, "RGBA")

    low = str(theme_hint or "").lower()
    is_metal = any(k in low for k in ("interrog", "police", "office", "lab", "cảnh sát", "thẩm vấn"))
    top_col = (104, 114, 128, 255) if is_metal else (154, 102, 62, 255)
    front_col = (72, 80, 94, 255) if is_metal else (112, 70, 40, 255)

    # Tabletop surface + front apron covering waist downward
    draw.rectangle([0, table_top, w, table_top + 42], fill=top_col, outline=(26, 22, 20, 255), width=8)
    draw.rectangle([0, table_top + 42, w, h], fill=front_col, outline=(26, 22, 20, 255), width=6)

    # Small tabletop desk lamp / folder accent on far left margin (never occludes face!)
    lx = int(w * 0.14)
    draw.rectangle([lx - 26, table_top - 12, lx + 26, table_top + 6], fill=(44, 48, 58, 255), outline=(26, 22, 20, 255), width=5)
    draw.line([(lx, table_top - 12), (lx - 18, table_top - 78), (lx + 18, table_top - 102)], fill=(44, 48, 58, 255), width=9)
    draw.polygon([(lx + 2, table_top - 114), (lx + 46, table_top - 92), (lx + 14, table_top - 78)], fill=(235, 192, 84, 255), outline=(26, 22, 20, 255))
    return Image.alpha_composite(out, layer)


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
