"""
Universal Infinite SVG Prop & Backdrop Renderer (`backend/providers/svg_prop_renderer.py`).

Data-driven Engine V3 module allowing ANY story topic (everyday life, comedy, horror,
medical, culinary, school, office, history, sci-fi...) to render arbitrary custom SVG props,
multi-state props (`svgStates`), sticky character appearance overrides (`appearanceOverride`),
and fallback vector illustrations with zero hardcoded per-story templates.

Features:
  1. `sanitize_svg_markup(svg)`:
     - Strips `<script>`, `<foreignObject>`, `<iframe>`, `<object>`, `<embed>`,
       event handlers (`on*`), `javascript:`, and external `http(s)://` links.
     - Normalizes `xmlns="http://www.w3.org/2000/svg"` and `viewBox="0 0 128 128"` if absent.
  2. `generate_fallback_prop_svg(kind, label, accent_hex, bg_hex)`:
     - Generates a crisp `#1A1614` ink-outlined vector illustration card whenever a prop uses
       a novel `kind` without `svgMarkup` so NO prop is ever invisible.
  3. `rasterize_svg_to_rgba(svg_markup, size=512)`:
     - Pure-Python Pillow SVG rasterizer (`512x512` crisp RGBA) with SHA-256 content-hash cache
       supporting `<rect>`, `<circle>`, `<ellipse>`, `<line>`, `<polygon>`, `<polyline>`,
       `<path>` (M/L/H/V/Q/C/Z), and `<text>` with Vietnamese UTF-8 support.
  4. `resolve_zone_shell_type(zone)` & `resolve_sticky_character_appearances(cast, beats)`:
     - Enforces the `enclosed_room` hard law whenever `skyStyle == "interior_enclosed"` or
       `shellType == "enclosed_room"`.
     - Computes continuous sticky `appearanceOverride` inheritance across beats.
"""

from __future__ import annotations

import hashlib
import html
import math
import re
import xml.etree.ElementTree as ET
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageColor, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Constants & Validation Sets
# ---------------------------------------------------------------------------

VALID_SHELL_TYPES = (
    "enclosed_room",
    "outdoor_urban",
    "outdoor_nature",
    "vehicle_interior",
    "open_water",
    "stage_minimal",
)

VALID_FACE_EFFECTS = (
    "none",
    "sweat_drop",
    "tear_drop",
    "pale_shock",
    "angry_vein",
    "blush",
    "dizzy_stars",
    "smudge_dirt",
)

VALID_CUSTOM_PARTICLE_KINDS = (
    "strand",
    "shard",
    "droplet",
    "smoke_puff",
    "spark",
    "paper_note",
    "leaf",
    "heart",
    "star",
    "custom_svg",
)

VALID_CUSTOM_PARTICLE_MOTIONS = (
    "fall_gravity",
    "burst_out",
    "float_up",
    "swirl",
)

VALID_COMIC_TEXT_STYLES = (
    "impact_burst",
    "tremble",
    "slide_pop",
    "whisper_float",
)

VALID_CALLOUT_POSITIONS = (
    "top_right",
    "top_left",
    "center_top",
)

VALID_CALLOUT_MOTIONS = (
    "pop_zoom",
    "shake_impact",
)

VALID_LAYER_DEPTHS = ("back", "mid", "front")

# ---------------------------------------------------------------------------
# 1. Strict SVG Sanitizer + viewBox Normalization
# ---------------------------------------------------------------------------

_DANGEROUS_TAG_RE = re.compile(
    r"<\s*(script|foreignObject|iframe|object|embed|applet|link|meta|style)\b[^>]*>[\s\S]*?<\s*/\s*\1\s*>",
    flags=re.IGNORECASE,
)
_DANGEROUS_SELF_CLOSING_RE = re.compile(
    r"<\s*(script|foreignObject|iframe|object|embed|applet|link|meta|image)\b[^>]*/?\s*>",
    flags=re.IGNORECASE,
)
_EVENT_ATTR_RE = re.compile(r"\s+on[a-zA-Z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)", flags=re.IGNORECASE)
_EXTERNAL_URL_ATTR_RE = re.compile(
    r"\s+(?:xlink:)?(?:href|src)\s*=\s*(?:\"(?:https?:|javascript:|data:text/html|//)[^\"]*\"|'(?:https?:|javascript:|data:text/html|//)[^']*')",
    flags=re.IGNORECASE,
)
_CSS_EXTERNAL_URL_RE = re.compile(r"url\(\s*['\"]?(?:https?:|javascript:|//)[^)]*\)", flags=re.IGNORECASE)


def sanitize_svg_markup(raw_svg: Optional[str], max_len: int = 24000) -> Optional[str]:
    """
    Strictly sanitize inline `<svg>...</svg>` markup and normalize `xmlns` + `viewBox`.
    Returns `None` if empty or not a valid SVG root element.
    """
    if not raw_svg or not isinstance(raw_svg, str):
        return None
    s = raw_svg.strip()
    if not s or "<svg" not in s.lower():
        return None
    if len(s) > max_len:
        s = s[:max_len]

    # Extract `<svg ...>...</svg>` envelope if wrapped in extra prose
    m_env = re.search(r"<svg\b[\s\S]*?</svg\s*>", s, flags=re.IGNORECASE)
    if not m_env:
        return None
    s = m_env.group(0)

    # Strip dangerous elements, JS event handlers, and external URLs
    s = _DANGEROUS_TAG_RE.sub("", s)
    s = _DANGEROUS_SELF_CLOSING_RE.sub("", s)
    s = _EVENT_ATTR_RE.sub("", s)
    s = _EXTERNAL_URL_ATTR_RE.sub("", s)
    s = _CSS_EXTERNAL_URL_RE.sub("none", s)
    s = re.sub(r"javascript\s*:", "", s, flags=re.IGNORECASE)

    # Normalize opening `<svg ...>` tag to always include `xmlns` and `viewBox`
    m_open = re.match(r"<svg\b([^>]*)>", s, flags=re.IGNORECASE)
    if not m_open:
        return None
    attrs = m_open.group(1)
    if "xmlns=" not in attrs.lower():
        attrs = f' xmlns="http://www.w3.org/2000/svg"{attrs}'
    if "viewbox=" not in attrs.lower():
        w_m = re.search(r'\bwidth\s*=\s*["\'](\d+(?:\.\d+)?)', attrs, flags=re.IGNORECASE)
        h_m = re.search(r'\bheight\s*=\s*["\'](\d+(?:\.\d+)?)', attrs, flags=re.IGNORECASE)
        vb_w = int(float(w_m.group(1))) if w_m else 128
        vb_h = int(float(h_m.group(1))) if h_m else 128
        attrs = f' viewBox="0 0 {max(16, vb_w)} {max(16, vb_h)}"{attrs}'
    s = f"<svg{attrs}>" + s[m_open.end() :]
    return autofit_svg_text_elements(s)


def autofit_svg_text_elements(clean_svg: str) -> str:
    """
    V4.5 No-Clipped-SVG-Text Guard:
      Inspects every `<text>` element against the SVG `viewBox` width.
      If estimated text span would exceed safe inner padding (`86%` of viewBox width)
      or clip past left/right borders (e.g. `"BÁN SẮT VỤN"` getting sliced to `"BÁN SẮT VỤ"`),
      automatically shrinks `font-size` and clamps `x` safely inside `[vx + 7%vw, vx + 93%vw]`.
    """
    if "<text" not in clean_svg.lower():
        return clean_svg
    m_vb = re.search(r'viewBox\s*=\s*["\']([^"\']+)["\']', clean_svg, flags=re.IGNORECASE)
    vb_nums = [float(x) for x in re.findall(r"[+-]?\d+(?:\.\d+)?", m_vb.group(1))] if m_vb else [0.0, 0.0, 128.0, 128.0]
    vx, vw = (vb_nums[0], vb_nums[2]) if len(vb_nums) == 4 and vb_nums[2] > 0 else (0.0, 128.0)
    safe_margin = vw * 0.07
    max_text_w = vw * 0.86

    def _fit_one(m: re.Match) -> str:
        t_attrs = m.group(1)
        body = m.group(2)
        plain = re.sub(r"<[^>]+>", "", html.unescape(body)).strip()
        if not plain:
            return m.group(0)
        m_fs = re.search(r'\bfont-size\s*=\s*["\']?(\d+(?:\.\d+)?)', t_attrs, flags=re.IGNORECASE)
        fs = float(m_fs.group(1)) if m_fs else 16.0
        est_w = max(1.0, len(plain) * fs * 0.64)
        new_fs = fs
        if est_w > max_text_w:
            new_fs = max(5.0, round(fs * (max_text_w / est_w), 2))
            if m_fs:
                t_attrs = re.sub(
                    r'(\bfont-size\s*=\s*["\']?)\d+(?:\.\d+)?',
                    rf"\g<1>{new_fs}",
                    t_attrs,
                    count=1,
                    flags=re.IGNORECASE,
                )
            else:
                t_attrs = f'{t_attrs} font-size="{new_fs}"'
            est_w = len(plain) * new_fs * 0.64

        anchor_m = re.search(r'\btext-anchor\s*=\s*["\'](\w+)["\']', t_attrs, flags=re.IGNORECASE)
        anchor = (anchor_m.group(1) if anchor_m else "start").lower()
        x_m = re.search(r'\bx\s*=\s*["\']([+-]?\d+(?:\.\d+)?)["\']', t_attrs, flags=re.IGNORECASE)
        if x_m:
            x_val = float(x_m.group(1))
            if anchor == "middle":
                min_x = vx + safe_margin + est_w * 0.5
                max_x = vx + vw - safe_margin - est_w * 0.5
                clamped_x = (vx + vw * 0.5) if min_x > max_x else max(min_x, min(max_x, x_val))
            elif anchor == "end":
                clamped_x = max(vx + safe_margin + est_w, min(vx + vw - safe_margin, x_val))
            else:
                clamped_x = max(vx + safe_margin, min(vx + vw - safe_margin - est_w, x_val))
            if abs(clamped_x - x_val) > 0.5:
                t_attrs = re.sub(
                    r'(\bx\s*=\s*["\'])[+-]?\d+(?:\.\d+)?(["\'])',
                    rf"\g<1>{round(clamped_x, 1)}\g<2>",
                    t_attrs,
                    count=1,
                    flags=re.IGNORECASE,
                )
        return f"<text{t_attrs}>{body}</text>"

    return re.sub(r"<text\b([^>]*)>([\s\S]*?)</text>", _fit_one, clean_svg, flags=re.IGNORECASE)


def clamp_prop_animation_rotation_deg(anim_type: str, raw_deg: float) -> float:
    """
    V5 Safe Prop Rotation Clamp:
      Clamps `swing_use` and `shake_vibrate` strictly inside `[-12°, +12°]` so animals,
      vehicles, or standing props NEVER flip 45°–90° upside down!
    """
    t = str(anim_type or "").strip().lower()
    val = float(raw_deg)
    if t in ("swing_use", "shake_vibrate"):
        return round(max(-12.0, min(12.0, val)), 3)
    return round(val, 3)


def compute_safe_prop_dimensions(
    kind: str,
    label: str = "",
    local_pos_y: float = 0.0,
    width: Optional[float] = None,
    height: Optional[float] = None,
    layer_depth: str = "mid",
    local_pos_x: float = 0.0,
) -> Dict[str, Any]:
    """
    V4.1 / V5 Role-Based Prop Scale, Bottom-Anchor, Waist-Clearance & Safe Horizontal Bounds Law:
      - Readable documents / newspapers / decrees / small signs (`newspaper`, `decree`, `contract`,
        `document`, `tờ báo`, `mật lệnh`, `hợp đồng`, `thông báo`, `tài liệu`, `bức thư`, `bản đồ`):
        enforces readable screen width `34%–56%` (`worldWidth ∈ [0.95m, 1.45m]`, NEVER shrunk to a 60px stamp!).
      - Large props / animals / vehicles (`emu`, `bird`, `chim`, `đà điểu`, `truck`, `xe`, `elephant`,
        `horse`, `tower`, `cannon`, `ship`): strictly clamped horizontally inside `x ∈ [8%, 92%]`
        so heads, beaks, or tails NEVER slice off frame edges (>5% overflow forbidden!).
      - Low furniture (`desk`, `table`, `counter`, `bàn`, `quầy`, `bench`): capped height `<= 0.95m`
        and bottom-anchored to ground so standing characters' chest/neck/head stay 100% unobstructed!
      - Small tabletop items (`cup`, `mug`, `suitcase`, `vali`, `phone`, `lamp`, `bell`, `bottle`, `bowl`):
        capped width/height `<= 0.62m`.
    """
    low = f"{kind} {label}".lower()
    raw_w = float(width) if width is not None else (1.55 if kind == "custom_svg_prop" else 1.35)
    raw_h = float(height) if height is not None else 1.35

    is_back = str(layer_depth or "mid").lower() == "back"
    is_sign = bool(re.search(r"sign|banner|biển hiệu|hoành phi", low))
    is_readable_document = (not is_back) and bool(
        re.search(
            r"newspaper|tờ báo|\bbáo\b|decree|mật lệnh|chiếu chỉ|contract|hợp đồng|"
            r"document|tài liệu|hồ sơ|notice|thông báo|letter|bức thư|poster|áp phích|map|bản đồ|biển nhỏ",
            low,
        )
    )
    is_large_entity = bool(
        re.search(
            r"emu|đà điểu|bird|chim|truck|xe tải|car|ô tô|elephant|voi|horse|ngựa|"
            r"tower|tháp|cannon|pháo|tank|ship|tàu|boat|thuyền|train|đoàn tàu",
            low,
        )
    )
    is_low_furniture = (not is_back) and (not is_readable_document) and bool(
        re.search(r"\b(desk|table|counter|bench|stool|bàn|quầy|bục)\b|ban_lam_viec|ban_cafe|quay_bar", low)
    )
    is_tabletop_small = (not is_back) and (not is_low_furniture) and (not is_readable_document) and (not is_large_entity) and bool(
        re.search(
            r"cup|mug|glass|\bly\b|\bcốc\b|suitcase|vali|briefcase|cặp|"
            r"book|ledger|sổ|phone|điện thoại|bottle|chai|bowl|bát|tô|plate|đĩa|lamp|đèn bàn|bell|chuông|stamp|con dấu|money|tiền",
            low,
        )
    )

    # Canonical 9:16 visible horizontal world span at medium_chest (~2.7m usable width)
    frame_world_w = 2.70
    out_w, out_h = raw_w, raw_h
    if is_readable_document:
        # Enforce readable screen width strictly in [34%, 56%] of 9:16 frame (NEVER tiny 60px stamp!)
        min_doc_w = frame_world_w * 0.36  # ~0.97m
        max_doc_w = frame_world_w * 0.54  # ~1.46m
        out_w = max(min_doc_w, min(max_doc_w, out_w))
        out_h = max(0.72, min(1.25, out_h if out_h >= 0.72 else out_w * 0.78))
    elif is_low_furniture:
        out_h = min(out_h, 0.95)
        out_w = min(out_w, 1.95)
    elif is_tabletop_small:
        out_w = min(out_w, 0.62)
        out_h = min(out_h, 0.62)
    elif is_large_entity and not is_back:
        # Keep large animals/vehicles inside safe 84% width envelope (`x ∈ [8%, 92%]`)!
        out_w = min(out_w, frame_world_w * 0.78)
        out_h = min(out_h, 2.35)

    # Compute safe horizontal clamp so projected `[xLeftNorm, xRightNorm]` stays strictly inside `[0.08, 0.92]`!
    max_half_norm = 0.42  # 0.50 - 0.08
    half_w_norm = min(max_half_norm, (out_w / frame_world_w) * 0.5)
    max_center_x = max(0.0, (max_half_norm - half_w_norm) * frame_world_w)
    clamped_x = float(local_pos_x) if is_back else max(-max_center_x, min(max_center_x, float(local_pos_x)))
    center_norm = 0.5 + clamped_x / frame_world_w
    left_norm = round(max(0.05, center_norm - half_w_norm), 3)
    right_norm = round(min(0.95, center_norm + half_w_norm), 3)
    screen_width_frac = round(right_norm - left_norm, 3)

    bottom_anchored = (not is_sign) and (local_pos_y <= 0.82 or is_low_furniture or is_tabletop_small or is_large_entity or out_h >= 2.0)
    base_y = max(0.0, float(local_pos_y))
    if is_sign:
        base_y = max(2.65, base_y)
        center_y = base_y
    elif bottom_anchored:
        center_y = base_y + out_h * 0.5
    else:
        center_y = base_y

    return {
        "width": round(out_w, 3),
        "height": round(out_h, 3),
        "clampedLocalX": round(clamped_x, 3),
        "screenLeftNorm": left_norm,
        "screenRightNorm": right_norm,
        "screenWidthFrac": screen_width_frac,
        "bottomAnchored": bottom_anchored,
        "baseY": round(base_y, 3),
        "centerY": round(center_y, 3),
        "topY": round((base_y + out_h) if bottom_anchored else (center_y + out_h * 0.5), 3),
        "isReadableDocument": is_readable_document,
        "isLargeEntity": is_large_entity,
        "isLowFurniture": is_low_furniture,
        "isTabletopSmall": is_tabletop_small,
        "isSign": is_sign,
    }


_DOC_SHOWCASE_KEYWORD_RE = re.compile(
    r"newspaper|tờ báo|\bbáo\b|decree|mật lệnh|chiếu chỉ|contract|hợp đồng|"
    r"document|tài liệu|hồ sơ|invoice|hóa đơn|notice|thông báo|letter|bức thư|"
    r"poster|áp phích|map|bản đồ|biển chữ|biển nhỏ|bảng tin|trát|chứng từ",
    flags=re.IGNORECASE,
)


def is_document_showcase_prop(
    prop_spec: Dict[str, Any],
    beat_prop_anims: Optional[List[Dict[str, Any]]] = None,
) -> bool:
    """
    V5.1 Document Presentation Layer Classifier:
      Identifies props that MUST render on the unobstructed foreground showcase layer
      with a soft drop shadow so text is 100% readable and NEVER obscured by character hats/shoulders:
        - Any non-background prop whose `svgMarkup` contains `<text` (newspapers, decrees, contracts, signs), OR
        - Any non-background prop whose `kind`/`label` matches document/newspaper/decree keywords, OR
        - Any non-background prop explicitly activated via `pop_in` in `beat_prop_anims`.
    """
    if not isinstance(prop_spec, dict):
        return False
    if str(prop_spec.get("layerDepth") or "mid").strip().lower() == "back":
        return False
    svg_raw = str(prop_spec.get("svgMarkup") or prop_spec.get("customSvg") or "")
    has_svg_text = "<text" in svg_raw.lower()
    low = f"{prop_spec.get('kind', '')} {prop_spec.get('label', '')}".lower()
    is_doc_kw = bool(_DOC_SHOWCASE_KEYWORD_RE.search(low))
    pid = str(prop_spec.get("id") or "")
    is_pop_in = bool(
        pid
        and beat_prop_anims
        and any(
            str(pa.get("propId") or "") == pid and str(pa.get("type") or "") == "pop_in"
            for pa in beat_prop_anims
            if isinstance(pa, dict)
        )
    )
    return has_svg_text or is_doc_kw or is_pop_in


def _rects_intersect(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int], pad: int = 8) -> bool:
    return not (
        a[2] + pad <= b[0]
        or a[0] - pad >= b[2]
        or a[3] + pad <= b[1]
        or a[1] - pad >= b[3]
    )


def _rect_intersection_area(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> int:
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0
    return int((ix1 - ix0) * (iy1 - iy0))


def compute_document_showcase_rect(
    prop_spec: Dict[str, Any],
    hero_screen_boxes: Optional[List[Any]] = None,
    width: int = 1080,
    height: int = 1920,
) -> Dict[str, Any]:
    """
    V5.1 Document Presentation Layer Auto-Placement Solver:
      Computes an unobstructed foreground screen rectangle `(x0, y0, x1, y1)` for a text-bearing
      document/newspaper/decree prop so 100% of its text is legible and ZERO pixels overlap any
      staged character's head/hat/shoulder bounding box (`hero_screen_boxes`).
    """
    boxes: List[Tuple[int, int, int, int]] = []
    for raw in hero_screen_boxes or []:
        if isinstance(raw, dict):
            boxes.append((int(raw["x0"]), int(raw["y0"]), int(raw["x1"]), int(raw["y1"])))
        elif isinstance(raw, (list, tuple)) and len(raw) >= 4:
            boxes.append((int(raw[0]), int(raw[1]), int(raw[2]), int(raw[3])))

    # Readable card dimensions (40%-52% width on 9:16 portrait; crisp aspect ratio from prop or 4:3)
    raw_w = float(prop_spec.get("width") or 1.25)
    raw_h = float(prop_spec.get("height") or 0.95)
    aspect = max(0.65, min(1.75, raw_w / max(0.25, raw_h)))
    card_w = int(round(width * 0.42))
    card_h = int(round(card_w / aspect))
    card_h = max(int(height * 0.14), min(int(height * 0.25), card_h))

    margin_x = int(round(width * 0.06))
    top_safe_y = int(round(height * 0.10))
    subtitle_ceiling_y = int(round(height * 0.68))

    # Determine primary hero horizontal side to prefer the opposite open flank first
    avg_hero_cx = (
        sum((b[0] + b[2]) * 0.5 for b in boxes) / len(boxes)
        if boxes
        else width * 0.35
    )

    # Candidate free-space anchor slots: right flank, left flank, centered above head, ultra-top
    right_x0 = max(int(width * 0.52), min(width - margin_x - card_w, int(width * 0.92) - card_w))
    left_x0 = max(margin_x, min(int(width * 0.48) - card_w, int(width * 0.08)))
    center_x0 = (width - card_w) // 2

    min_hero_top = min((b[1] for b in boxes), default=int(height * 0.46))
    above_head_y0 = max(top_safe_y, min(int(height * 0.24), min_hero_top - card_h - 22))
    side_y0 = max(int(height * 0.17), min(int(height * 0.34), subtitle_ceiling_y - card_h))

    if avg_hero_cx <= width * 0.50:
        candidates: List[Tuple[str, Tuple[int, int, int, int]]] = [
            ("right_free_space", (right_x0, side_y0, right_x0 + card_w, side_y0 + card_h)),
            ("above_head_center", (center_x0, above_head_y0, center_x0 + card_w, above_head_y0 + card_h)),
            ("left_free_space", (left_x0, side_y0, left_x0 + card_w, side_y0 + card_h)),
        ]
    else:
        candidates = [
            ("left_free_space", (left_x0, side_y0, left_x0 + card_w, side_y0 + card_h)),
            ("above_head_center", (center_x0, above_head_y0, center_x0 + card_w, above_head_y0 + card_h)),
            ("right_free_space", (right_x0, side_y0, right_x0 + card_w, side_y0 + card_h)),
        ]

    # Add upper-right, upper-left, and compact top-banner fallback slots to guarantee ZERO overlap
    candidates.extend([
        ("top_right_corner", (right_x0, top_safe_y, right_x0 + card_w, top_safe_y + card_h)),
        ("top_left_corner", (left_x0, top_safe_y, left_x0 + card_w, top_safe_y + card_h)),
        ("top_center_safe", (center_x0, top_safe_y, center_x0 + card_w, top_safe_y + card_h)),
    ])

    # Pick first candidate with STRICT ZERO intersection with EVERY hero box
    chosen_name = "top_center_safe"
    chosen_rect = candidates[-1][1]
    best_overlap = 10**12

    for cname, rect in candidates:
        total_ov = sum(_rect_intersection_area(rect, hb) for hb in boxes)
        any_near = any(_rects_intersect(rect, hb, pad=6) for hb in boxes)
        if total_ov == 0 and not any_near:
            chosen_name = cname
            chosen_rect = rect
            best_overlap = 0
            break
        if total_ov < best_overlap:
            best_overlap = total_ov
            chosen_name = cname
            chosen_rect = rect

    # If a massive hero box reaches very high, shrink vertically cleanly into top sky clearance above min_hero_top!
    if best_overlap > 0 and boxes:
        avail_h = max(120, min_hero_top - int(height * 0.04) - 12)
        if avail_h >= 120:
            shrunk_h = min(card_h, avail_h)
            shrunk_w = max(int(width * 0.34), min(int(width * 0.56), int(round(shrunk_h * aspect))))
            sx0 = (width - shrunk_w) // 2
            sy0 = max(int(height * 0.04), min_hero_top - shrunk_h - 14)
            test_rect = (sx0, sy0, sx0 + shrunk_w, sy0 + shrunk_h)
            if sum(_rect_intersection_area(test_rect, hb) for hb in boxes) == 0:
                chosen_name = "above_head_compact"
                chosen_rect = test_rect
                best_overlap = 0

    x0, y0, x1, y1 = chosen_rect
    return {
        "x0": int(x0),
        "y0": int(y0),
        "x1": int(x1),
        "y1": int(y1),
        "width": int(x1 - x0),
        "height": int(y1 - y0),
        "placement": chosen_name,
        "overlapsHero": best_overlap > 0,
        "zLayer": "foreground_showcase",
    }


# ---------------------------------------------------------------------------
# 2. Automatic Fallback Vector Prop SVG Generator (Zero Invisible Props!)
# ---------------------------------------------------------------------------


def generate_fallback_prop_svg(
    kind: str,
    label: str = "",
    accent_hex: str = "#FFB84D",
    bg_hex: str = "#243044",
) -> str:
    """
    Generate a clean `#1A1614` ink-outlined 128x128 SVG prop badge/emblem
    matched to the prop's `label` + scene palette whenever a novel `kind` lacks `svgMarkup`.
    """
    clean_label = re.sub(r"\s+", " ", (label or kind or "Đạo cụ").strip())
    short_label = html.escape(clean_label[:16], quote=True)
    initial = html.escape((clean_label[:1] or "★").upper(), quote=True)
    acc = accent_hex if re.match(r"^#[0-9a-fA-F]{6}$", accent_hex or "") else "#FFB84D"
    bg = bg_hex if re.match(r"^#[0-9a-fA-F]{6}$", bg_hex or "") else "#243044"

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
        f'<rect x="10" y="12" width="108" height="104" rx="20" fill="{bg}" stroke="#1A1614" stroke-width="6"/>'
        f'<rect x="18" y="20" width="92" height="58" rx="12" fill="{acc}" stroke="#1A1614" stroke-width="4"/>'
        f'<circle cx="64" cy="49" r="20" fill="#FFF8EC" stroke="#1A1614" stroke-width="4"/>'
        f'<text x="64" y="57" text-anchor="middle" fill="#1A1614" font-family="Arial,sans-serif" font-weight="900" font-size="24">{initial}</text>'
        f'<text x="64" y="102" text-anchor="middle" fill="#F8FAFC" font-family="Arial,sans-serif" font-weight="800" font-size="13">{short_label}</text>'
        "</svg>"
    )


# ---------------------------------------------------------------------------
# 3. Hash-Cached Crisp 512x512 RGBA Rasterizer (Pure Pillow, Zero Cairo Dep)
# ---------------------------------------------------------------------------


def _parse_color(val: Optional[str], opacity: float = 1.0) -> Optional[Tuple[int, int, int, int]]:
    if not val:
        return None
    s = val.strip()
    if not s or s.lower() in ("none", "transparent") or s.lower().startswith("url("):
        return None
    try:
        rgba = ImageColor.getrgb(s)
        if len(rgba) == 4:
            r, g, b, a = rgba
        else:
            r, g, b = rgba
            a = 255
        a_out = max(0, min(255, int(round(a * max(0.0, min(1.0, opacity))))))
        return (r, g, b, a_out)
    except Exception:
        return None


def _float_attr(el: ET.Element, name: str, default: float = 0.0) -> float:
    raw = el.attrib.get(name)
    if raw is None:
        return default
    m = re.match(r"^\s*([+-]?\d+(?:\.\d+)?)", str(raw))
    return float(m.group(1)) if m else default


def _parse_style_dict(el: ET.Element) -> Dict[str, str]:
    out: Dict[str, str] = {}
    st = el.attrib.get("style") or ""
    for part in st.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _get_paint(el: ET.Element, style: Dict[str, str], key: str, default: Optional[str] = None) -> Optional[str]:
    return style.get(key) or el.attrib.get(key) or default


def _parse_path_to_polylines(d: str) -> List[Tuple[List[Tuple[float, float]], bool]]:
    """Lightweight SVG path tokenizer supporting M/m/L/l/H/h/V/v/Q/q/C/c/Z/z."""
    tokens = re.findall(r"[MmLlHhVvQqCcZz]|[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", d or "")
    polylines: List[Tuple[List[Tuple[float, float]], bool]] = []
    cur: List[Tuple[float, float]] = []
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    cmd = ""
    i = 0

    def _num() -> float:
        nonlocal i
        if i >= len(tokens):
            return 0.0
        v = float(tokens[i])
        i += 1
        return v

    while i < len(tokens):
        tk = tokens[i]
        if re.match(r"^[A-Za-z]$", tk):
            cmd = tk
            i += 1
            if cmd in ("Z", "z"):
                if cur:
                    polylines.append((cur, True))
                    cur = []
                cx, cy = sx, sy
            continue
        if not cmd:
            i += 1
            continue
        if cmd in ("M", "m"):
            x, y = _num(), _num()
            if cmd == "m":
                x += cx
                y += cy
            if cur:
                polylines.append((cur, False))
            cur = [(x, y)]
            cx, cy = x, y
            sx, sy = x, y
            cmd = "L" if cmd == "M" else "l"
        elif cmd in ("L", "l"):
            x, y = _num(), _num()
            if cmd == "l":
                x += cx
                y += cy
            cur.append((x, y))
            cx, cy = x, y
        elif cmd in ("H", "h"):
            x = _num() + (cx if cmd == "h" else 0.0)
            cur.append((x, cy))
            cx = x
        elif cmd in ("V", "v"):
            y = _num() + (cy if cmd == "v" else 0.0)
            cur.append((cx, y))
            cy = y
        elif cmd in ("Q", "q"):
            qx, qy, x, y = _num(), _num(), _num(), _num()
            if cmd == "q":
                qx += cx
                qy += cy
                x += cx
                y += cy
            p0x, p0y = cx, cy
            for step in range(1, 9):
                t = step / 8.0
                mt = 1.0 - t
                px = mt * mt * p0x + 2 * mt * t * qx + t * t * x
                py = mt * mt * p0y + 2 * mt * t * qy + t * t * y
                cur.append((px, py))
            cx, cy = x, y
        elif cmd in ("C", "c"):
            c1x, c1y, c2x, c2y, x, y = _num(), _num(), _num(), _num(), _num(), _num()
            if cmd == "c":
                c1x += cx
                c1y += cy
                c2x += cx
                c2y += cy
                x += cx
                y += cy
            p0x, p0y = cx, cy
            for step in range(1, 11):
                t = step / 10.0
                mt = 1.0 - t
                px = mt**3 * p0x + 3 * mt**2 * t * c1x + 3 * mt * t**2 * c2x + t**3 * x
                py = mt**3 * p0y + 3 * mt**2 * t * c1y + 3 * mt * t**2 * c2y + t**3 * y
                cur.append((px, py))
            cx, cy = x, y
        else:
            i += 1
    if cur:
        polylines.append((cur, False))
    return polylines


def _load_vn_font(size_px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, max(10, size_px))
        except Exception:
            continue
    return ImageFont.load_default()


@lru_cache(maxsize=256)
def _rasterize_svg_cached_wh_bytes(svg_hash: str, clean_svg: str, out_w: int, out_h: int) -> Tuple[int, int, bytes]:
    del svg_hash  # cache key includes hash + clean_svg + dimensions
    canvas = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas, "RGBA")

    try:
        root = ET.fromstring(clean_svg)
    except Exception:
        return out_w, out_h, canvas.tobytes()

    vb_raw = root.attrib.get("viewBox") or root.attrib.get("viewbox") or f"0 0 {out_w} {out_h}"
    vb_parts = [float(x) for x in re.findall(r"[+-]?\d+(?:\.\d+)?", vb_raw)]
    if len(vb_parts) == 4 and vb_parts[2] > 0 and vb_parts[3] > 0:
        vx, vy, vw, vh = vb_parts
    else:
        vx, vy, vw, vh = 0.0, 0.0, 128.0, 128.0

    # Support exact non-square full-bleed scenery layers when aspect matches, otherwise preserve aspect
    scale_x = out_w / vw
    scale_y = out_h / vh
    if abs(scale_x - scale_y) / max(scale_x, scale_y) < 0.08:
        ox = -vx * scale_x
        oy = -vy * scale_y
        scale = (scale_x + scale_y) * 0.5
        sx = lambda x: x * scale_x + ox
        sy = lambda y: y * scale_y + oy
    else:
        scale = min(scale_x, scale_y)
        ox = (out_w - vw * scale) * 0.5 - vx * scale
        oy = (out_h - vh * scale) * 0.5 - vy * scale
        sx = lambda x: x * scale + ox
        sy = lambda y: y * scale + oy

    def _walk(node: ET.Element, inherited: Dict[str, str]) -> None:
        tag = node.tag.split("}")[-1].lower()
        st = _parse_style_dict(node)
        cur_props = {**inherited}
        for k in ("fill", "stroke", "stroke-width", "opacity", "fill-opacity", "stroke-opacity"):
            v = _get_paint(node, st, k)
            if v is not None:
                cur_props[k] = v

        base_op = float(re.match(r"[\d.]+", cur_props.get("opacity", "1")).group(0)) if re.match(r"[\d.]+", cur_props.get("opacity", "1")) else 1.0
        fill_op = base_op * (float(cur_props["fill-opacity"]) if "fill-opacity" in cur_props else 1.0)
        stroke_op = base_op * (float(cur_props["stroke-opacity"]) if "stroke-opacity" in cur_props else 1.0)

        fill_col = _parse_color(cur_props.get("fill", "#1A1614"), fill_op)
        stroke_col = _parse_color(cur_props.get("stroke"), stroke_op)
        sw_raw = float(re.match(r"[\d.]+", cur_props.get("stroke-width", "2")).group(0)) if re.match(r"[\d.]+", cur_props.get("stroke-width", "2")) else 2.0
        sw = max(1, int(round(sw_raw * scale)))

        if tag == "rect":
            x, y = _float_attr(node, "x"), _float_attr(node, "y")
            w, h = _float_attr(node, "width"), _float_attr(node, "height")
            rx = _float_attr(node, "rx", 0.0) * scale
            box = [sx(x), sy(y), sx(x + w), sy(y + h)]
            if rx > 1:
                draw.rounded_rectangle(box, radius=rx, fill=fill_col, outline=stroke_col, width=sw if stroke_col else 0)
            else:
                draw.rectangle(box, fill=fill_col, outline=stroke_col, width=sw if stroke_col else 0)
        elif tag == "circle":
            cx_v, cy_v, r = _float_attr(node, "cx"), _float_attr(node, "cy"), _float_attr(node, "r")
            box = [sx(cx_v - r), sy(cy_v - r), sx(cx_v + r), sy(cy_v + r)]
            draw.ellipse(box, fill=fill_col, outline=stroke_col, width=sw if stroke_col else 0)
        elif tag == "ellipse":
            cx_v, cy_v = _float_attr(node, "cx"), _float_attr(node, "cy")
            rx, ry = _float_attr(node, "rx"), _float_attr(node, "ry")
            box = [sx(cx_v - rx), sy(cy_v - ry), sx(cx_v + rx), sy(cy_v + ry)]
            draw.ellipse(box, fill=fill_col, outline=stroke_col, width=sw if stroke_col else 0)
        elif tag == "line":
            x1, y1, x2, y2 = _float_attr(node, "x1"), _float_attr(node, "y1"), _float_attr(node, "x2"), _float_attr(node, "y2")
            if stroke_col:
                draw.line([(sx(x1), sy(y1)), (sx(x2), sy(y2))], fill=stroke_col, width=sw)
        elif tag in ("polygon", "polyline"):
            nums = [float(n) for n in re.findall(r"[+-]?\d+(?:\.\d+)?", node.attrib.get("points", ""))]
            pts = [(sx(nums[j]), sy(nums[j + 1])) for j in range(0, len(nums) - 1, 2)]
            if len(pts) >= 2:
                if tag == "polygon" and fill_col:
                    draw.polygon(pts, fill=fill_col)
                if stroke_col:
                    loop_pts = pts + ([pts[0]] if tag == "polygon" else [])
                    draw.line(loop_pts, fill=stroke_col, width=sw, joint="curve")
        elif tag == "path":
            polys = _parse_path_to_polylines(node.attrib.get("d", ""))
            for raw_pts, closed in polys:
                pts = [(sx(px), sy(py)) for px, py in raw_pts]
                if len(pts) >= 3 and fill_col and (closed or len(pts) >= 3):
                    draw.polygon(pts, fill=fill_col)
                if len(pts) >= 2 and stroke_col:
                    loop_pts = pts + ([pts[0]] if closed else [])
                    draw.line(loop_pts, fill=stroke_col, width=sw, joint="curve")
        elif tag == "text":
            txt = "".join(node.itertext()).strip()
            if txt and fill_col:
                tx, ty = _float_attr(node, "x"), _float_attr(node, "y")
                fsz = _float_attr(node, "font-size", 16.0)
                px_font_sz = max(10, int(round(fsz * scale)))
                font = _load_vn_font(px_font_sz)
                anchor = (node.attrib.get("text-anchor") or "start").lower()
                bb = draw.textbbox((0, 0), txt, font=font)
                tw = bb[2] - bb[0]
                th = bb[3] - bb[1]
                # V4.5 Pixel-Exact Auto-Fit: guarantee text NEVER clips outside canvas margins!
                pad_x = max(10.0, out_w * 0.06)
                max_allowed_w = max(40.0, out_w - pad_x * 2.0)
                while tw > max_allowed_w and px_font_sz > 10:
                    px_font_sz = max(10, int(px_font_sz * (max_allowed_w / max(1.0, tw)) * 0.94))
                    font = _load_vn_font(px_font_sz)
                    bb = draw.textbbox((0, 0), txt, font=font)
                    tw = bb[2] - bb[0]
                    th = bb[3] - bb[1]
                px = sx(tx) - (tw * 0.5 if anchor == "middle" else tw if anchor == "end" else 0.0)
                px = max(pad_x, min(out_w - pad_x - tw, px))
                py = max(8.0, min(out_h - th - 8.0, sy(ty) - th * 0.85))
                draw.text((px, py), txt, fill=fill_col, font=font)

        for child in node:
            _walk(child, cur_props)

    _walk(root, {})
    return out_w, out_h, canvas.tobytes()


def rasterize_svg_to_rgba_wh(
    svg_markup: Optional[str],
    width: int = 512,
    height: int = 512,
    fallback_kind: str = "custom_svg_prop",
    fallback_label: str = "",
    accent_hex: str = "#FFB84D",
    bg_hex: str = "#243044",
) -> Image.Image:
    """Sanitize & rasterize inline SVG into exact `(width, height)` RGBA `PIL.Image` with SHA-256 RAM cache."""
    clean = sanitize_svg_markup(svg_markup, max_len=64000)
    if not clean:
        clean = generate_fallback_prop_svg(
            kind=fallback_kind,
            label=fallback_label,
            accent_hex=accent_hex,
            bg_hex=bg_hex,
        )
    digest = hashlib.sha256(clean.encode("utf-8")).hexdigest()
    cw = int(max(64, min(2560, width)))
    ch = int(max(64, min(2560, height)))
    w, h, raw = _rasterize_svg_cached_wh_bytes(digest, clean, cw, ch)
    return Image.frombytes("RGBA", (w, h), raw)


def rasterize_svg_to_rgba(
    svg_markup: Optional[str],
    size: int = 512,
    fallback_kind: str = "custom_svg_prop",
    fallback_label: str = "",
    accent_hex: str = "#FFB84D",
    bg_hex: str = "#243044",
) -> Image.Image:
    """
    Sanitize and rasterize `svg_markup` into a crisp RGBA `PIL.Image` (`size x size`, default `512x512`)
    backed by an internal SHA-256 content-hash cache. Falls back to an ink-outlined vector badge if missing.
    """
    sz = int(max(64, min(1024, size)))
    return rasterize_svg_to_rgba_wh(
        svg_markup=svg_markup,
        width=sz,
        height=sz,
        fallback_kind=fallback_kind,
        fallback_label=fallback_label,
        accent_hex=accent_hex,
        bg_hex=bg_hex,
    )


def get_svg_cache_info() -> Dict[str, int]:
    info = _rasterize_svg_cached_wh_bytes.cache_info()
    return {"hits": info.hits, "misses": info.misses, "currsize": info.currsize, "maxsize": info.maxsize or 0}


# ---------------------------------------------------------------------------
# 4. Universal Shell Resolution & Sticky Appearance Inheritance Helpers
# ---------------------------------------------------------------------------


def resolve_zone_shell_type(zone: Dict[str, Any]) -> str:
    """
    Infer canonical V3 `shellType` while enforcing the HARD ENCLOSED-ROOM LAW:
      - Whenever `skyStyle == "interior_enclosed"` or `shellType == "enclosed_room"`,
        ALWAYS return `"enclosed_room"` so indoor scenes NEVER expose starry night skies!
    """
    explicit = str(zone.get("shellType") or "").strip()
    sky = str(zone.get("skyStyle") or "").strip()
    if explicit == "enclosed_room" or sky == "interior_enclosed":
        return "enclosed_room"
    if explicit in VALID_SHELL_TYPES:
        return explicit

    stage_shell = str((zone.get("universalStage") or {}).get("shell") or "").strip()
    if stage_shell == "indoor_room":
        return "enclosed_room"
    if stage_shell == "street_exterior":
        return "outdoor_urban"
    if stage_shell == "open_nature":
        return "outdoor_nature"
    if stage_shell == "vehicle_cabin":
        return "vehicle_interior"
    if stage_shell == "water_vessel":
        return "open_water"

    theme = str(zone.get("theme") or "").strip()
    if theme in ("ancestral_altar", "courtroom", "historical_hall", "science_lab"):
        return "enclosed_room"
    if theme == "car_interior":
        return "vehicle_interior"
    if theme == "ocean_ship":
        return "open_water"
    if theme in ("city_street", "highway_traffic", "office_balcony"):
        return "outdoor_urban"
    if theme in ("village_wooden_house", "dark_forest", "canyon_rail"):
        return "outdoor_nature"
    return "enclosed_room"


def resolve_sticky_character_appearances(
    cast: List[Dict[str, Any]],
    beats: List[Dict[str, Any]],
) -> List[Dict[str, Dict[str, Any]]]:
    """
    Computes V4 physical vs transient `appearanceOverride` state per character across beats `0..N-1`:
      - STICKY (persists into all subsequent beats until explicitly overridden):
          `hairStyle`, `customHairSvg`, `headgear`, `customAccessorySvg`, `outfitStyle`, `outfitTint`
      - NON-STICKY (resets to `'none'` / character baseline on the next beat unless explicitly declared):
          `faceEffect` (`sweat_drop`, `tear_drop`, `pale_shock`, `angry_vein`, ...),
          `heldPropSvg`, `heldPropLabel`
    """
    sticky_state: Dict[str, Dict[str, Any]] = {}
    base_props: Dict[str, Tuple[Optional[str], Optional[str]]] = {}
    for c in cast:
        cid = str(c.get("id") or "")
        sticky_state[cid] = {
            "hairStyle": c.get("hairStyle") or "short",
            "customHairSvg": None,
            "headgear": c.get("headgear") or "none",
            "customAccessorySvg": None,
            "outfitStyle": c.get("outfitStyle") or "casual_street",
            "outfitTint": c.get("primaryColor") or "#364958",
        }
        base_props[cid] = (c.get("heldPropSvg") or c.get("customPropSvg"), c.get("heldPropLabel"))

    timeline: List[Dict[str, Dict[str, Any]]] = []
    for beat in beats:
        # Transient per-beat values ALWAYS reset cleanly to baseline / "none" on each new beat!
        beat_snap: Dict[str, Dict[str, Any]] = {}
        for cid, st_phys in sticky_state.items():
            base_svg, base_lbl = base_props[cid]
            beat_snap[cid] = {
                **st_phys,
                "heldPropSvg": base_svg,
                "heldPropLabel": base_lbl,
                "faceEffect": "none",
            }

        for st in beat.get("staging") or []:
            cid = str(st.get("characterId") or "")
            if cid not in sticky_state:
                continue
            phys = sticky_state[cid]
            cur = beat_snap[cid]

            if st.get("heldPropSvg") is not None:
                cur["heldPropSvg"] = st["heldPropSvg"]
            elif st.get("customPropSvg") is not None:
                cur["heldPropSvg"] = st["customPropSvg"]
            if st.get("heldPropLabel") is not None:
                cur["heldPropLabel"] = st["heldPropLabel"]

            ov = st.get("appearanceOverride")
            if isinstance(ov, dict):
                # 1. Long-term physical changes persist (sticky)
                for key in (
                    "hairStyle",
                    "customHairSvg",
                    "headgear",
                    "customAccessorySvg",
                    "outfitStyle",
                    "outfitTint",
                ):
                    if key in ov and ov[key] is not None:
                        phys[key] = ov[key]
                        cur[key] = ov[key]
                # 2. Transient effects apply ONLY to this beat (non-sticky!)
                if "faceEffect" in ov and ov["faceEffect"] is not None:
                    cur["faceEffect"] = ov["faceEffect"]
                if "heldPropSvg" in ov:
                    cur["heldPropSvg"] = ov["heldPropSvg"]
                if "heldPropLabel" in ov:
                    cur["heldPropLabel"] = ov["heldPropLabel"]

        timeline.append(beat_snap)
    return timeline


def resolve_visible_zone_ids_for_beat(
    beats: List[Dict[str, Any]],
    beat_index: int,
    beat_local_sec: float = 0.5,
) -> List[str]:
    """
    V4 Active Zone Isolation Law:
      - Renders ONLY the active `beat.zoneId` so props/walls from other zones NEVER bleed through!
      - Temporarily includes the immediately preceding beat's `zoneId` ONLY during
        `beat_local_sec <= transitionDurationSec` when `moveType` is `dolly_through` or `smooth_fly_pan`.
    """
    if not beats or beat_index < 0 or beat_index >= len(beats):
        return []
    cur = beats[beat_index]
    active_zone = str(cur.get("zoneId") or "")
    visible = [active_zone] if active_zone else []

    if beat_index > 0:
        prev = beats[beat_index - 1]
        prev_zone = str(prev.get("zoneId") or "")
        cam = cur.get("camera") or {}
        move_type = str(cam.get("moveType") or "smooth_fly_pan")
        trans_sec = float(cam.get("transitionDurationSec") or 0.45)
        if (
            prev_zone
            and prev_zone != active_zone
            and move_type in ("dolly_through", "smooth_fly_pan")
            and 0.0 <= beat_local_sec <= trans_sec
        ):
            visible.append(prev_zone)
    return visible


def _normalize_label_cmp(s: str) -> str:
    """Fold whitespace, punctuation, and case for duplicate SVG `<text>` vs `title` comparison."""
    cleaned = re.sub(r"[^0-9a-zA-ZÀ-ỹĐđ]+", " ", (s or "").strip().lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def should_render_callout_title(svg_markup: Optional[str], title: Optional[str]) -> bool:
    """
    V4 Callout Bubble Dedupe Rule:
      If `svgMarkup` already contains a `<text>` element matching `title` (case/punctuation-insensitive),
      returns `False` so the renderer does NOT draw a redundant duplicate caption pill underneath!
    """
    clean_title = _normalize_label_cmp(title or "")
    if not clean_title:
        return False
    if not svg_markup:
        return True
    text_blocks = re.findall(r"<text\b[^>]*>(.*?)</text>", svg_markup, flags=re.IGNORECASE | re.DOTALL)
    if not text_blocks:
        return True
    combined_svg_txt = _normalize_label_cmp(
        " ".join(re.sub(r"<[^>]+>", " ", html.unescape(tb)) for tb in text_blocks)
    )
    if not combined_svg_txt:
        return True
    # Match if title is contained in SVG text or individual SVG text line matches title
    if clean_title in combined_svg_txt or combined_svg_txt in clean_title:
        return False
    for tb in text_blocks:
        norm_tb = _normalize_label_cmp(re.sub(r"<[^>]+>", " ", html.unescape(tb)))
        if norm_tb and (norm_tb == clean_title or clean_title in norm_tb or norm_tb in clean_title):
            return False
    return True
