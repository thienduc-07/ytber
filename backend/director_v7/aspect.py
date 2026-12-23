"""
V7 Aspect Ratio Resolution Helpers (`backend/director_v7/aspect.py`).

Single source of truth for `9:16 | 16:9 | 1:1` normalization and deterministic
even export dimensions shared by validation, router preflight, headless renderer,
and the `/render-v7` canvas host.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple

DEFAULT_ASPECT_RATIO = "9:16"

ASPECT_RATIO_DIMENSIONS: Dict[str, Tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
}

_ASPECT_ALIASES: Dict[str, str] = {
    "9:16": "9:16",
    "9/16": "9:16",
    "9x16": "9:16",
    "9-16": "9:16",
    "0.5625": "9:16",
    "vertical": "9:16",
    "portrait": "9:16",
    "shorts": "9:16",
    "tiktok": "9:16",
    "reels": "9:16",
    "1080x1920": "9:16",
    "1080:1920": "9:16",
    "720x1280": "9:16",
    "720:1280": "9:16",
    "2160x3840": "9:16",
    "16:9": "16:9",
    "16/9": "16:9",
    "16x9": "16:9",
    "16-9": "16:9",
    "1.7778": "16:9",
    "landscape": "16:9",
    "horizontal": "16:9",
    "wide": "16:9",
    "widescreen": "16:9",
    "youtube": "16:9",
    "1920x1080": "16:9",
    "1920:1080": "16:9",
    "1280x720": "16:9",
    "1280:720": "16:9",
    "3840x2160": "16:9",
    "1:1": "1:1",
    "1/1": "1:1",
    "1x1": "1:1",
    "1-1": "1:1",
    "square": "1:1",
    "1080x1080": "1:1",
    "1080:1080": "1:1",
    "720x720": "1:1",
}


def _parse_aspect_ratio(value: Any) -> Optional[str]:
    if value is None:
        return None
    raw = str(value).strip().lower()
    if not raw:
        return None
    raw = raw.replace("：", ":").replace("×", "x").replace(" ", "")
    if raw in _ASPECT_ALIASES:
        return _ASPECT_ALIASES[raw]
    # Accept decorated forms like `16x9`, `16:9 (landscape)`, `aspect_ratio=9/16`.
    raw_compact = raw.replace("_", "").replace("-", "")
    if raw_compact in _ASPECT_ALIASES:
        return _ASPECT_ALIASES[raw_compact]
    m = re.search(r"(?<!\d)(9|16|1)\s*[:/x]\s*(9|16|1)(?!\d)", raw)
    if m:
        candidate = f"{m.group(1)}:{m.group(2)}"
        if candidate in ASPECT_RATIO_DIMENSIONS:
            return candidate
    return None


def normalize_aspect_ratio(value: Any, default: str = DEFAULT_ASPECT_RATIO) -> str:
    """Normalize any supported aspect-ratio spelling to `9:16`, `16:9`, or `1:1`."""
    parsed_default = _parse_aspect_ratio(default) or DEFAULT_ASPECT_RATIO
    return _parse_aspect_ratio(value) or parsed_default


def dimensions_for_aspect_ratio(aspect_ratio: Any) -> Tuple[int, int]:
    """Canonical even export dimensions for a normalized aspect ratio."""
    ratio = normalize_aspect_ratio(aspect_ratio)
    return ASPECT_RATIO_DIMENSIONS[ratio]


def infer_aspect_ratio_from_dimensions(width: Any, height: Any) -> str:
    """Infer the closest supported V7 aspect ratio from explicit frame dimensions."""
    try:
        w = float(width)
        h = float(height)
    except (TypeError, ValueError):
        return DEFAULT_ASPECT_RATIO
    if w <= 0 or h <= 0:
        return DEFAULT_ASPECT_RATIO
    ratio = w / h
    if abs(ratio - 1.0) <= 0.12:
        return "1:1"
    if ratio < 0.85:
        return "9:16"
    if ratio > 1.25:
        return "16:9"
    return "1:1"


def _first_explicit_aspect(source: Dict[str, Any]) -> Any:
    meta = source.get("meta") if isinstance(source.get("meta"), dict) else {}
    metadata = source.get("metadata") if isinstance(source.get("metadata"), dict) else {}
    for candidate in (
        source.get("aspectRatio"),
        source.get("aspect_ratio"),
        meta.get("aspectRatio"),
        meta.get("aspect_ratio"),
        metadata.get("aspectRatio"),
        metadata.get("aspect_ratio"),
    ):
        if candidate is not None and str(candidate).strip():
            return candidate
    return None


def extract_explicit_aspect_ratio(source: Any) -> Optional[str]:
    """Return a normalized aspect ratio only when explicitly authored on the payload."""
    if not isinstance(source, dict):
        return None
    return _parse_aspect_ratio(_first_explicit_aspect(source))


def resolve_v7_aspect_ratio(storyboard: Any, explicit: Any = None) -> str:
    """Resolve the effective aspect ratio from an explicit override, storyboard, or dimensions."""
    sb = storyboard if isinstance(storyboard, dict) else {}
    parsed_explicit = _parse_aspect_ratio(explicit)
    if parsed_explicit:
        return parsed_explicit
    parsed_story = _parse_aspect_ratio(_first_explicit_aspect(sb))
    if parsed_story:
        return parsed_story
    return infer_aspect_ratio_from_dimensions(sb.get("width"), sb.get("height"))


def _even_floor(value: float) -> int:
    n = max(2, int(round(float(value))))
    return n - (n % 2)


def _positive_int(value: Any) -> Optional[int]:
    try:
        if value is None or value == "":
            return None
        n = int(float(value))
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None


def align_aspect_and_dimensions(
    width: Any = None,
    height: Any = None,
    explicit_aspect: Any = None,
    *,
    default_width: int = 1080,
    default_height: int = 1920,
) -> Tuple[str, int, int]:
    """
    Return `(aspectRatio, width, height)` with deterministic export dimensions.

    - Explicit aspect + missing dimensions -> canonical even dimensions.
    - Explicit aspect + dimensions matching that aspect -> preserve those dimensions.
    - Explicit aspect + conflicting dimensions -> canonical even dimensions.
    - No explicit aspect -> preserve provided dimensions (default vertical 1080x1920)
      and infer the aspect label from the actual dimensions.
    """
    w = _positive_int(width)
    h = _positive_int(height)
    parsed_aspect = _parse_aspect_ratio(explicit_aspect)
    if parsed_aspect:
        canon_w, canon_h = dimensions_for_aspect_ratio(parsed_aspect)
        if w is not None and h is not None and infer_aspect_ratio_from_dimensions(w, h) == parsed_aspect:
            return parsed_aspect, w, h
        return parsed_aspect, canon_w, canon_h
    resolved_w = w if w is not None else default_width
    resolved_h = h if h is not None else default_height
    return infer_aspect_ratio_from_dimensions(resolved_w, resolved_h), resolved_w, resolved_h


def resolve_v7_render_dimensions(
    storyboard: Any,
    width: Optional[int] = None,
    height: Optional[int] = None,
    aspect_ratio: Any = None,
) -> Tuple[int, int]:
    """Resolve final render width/height using explicit overrides or the storyboard aspect ratio."""
    sb = storyboard if isinstance(storyboard, dict) else {}
    explicit_w = _positive_int(width)
    explicit_h = _positive_int(height)
    if explicit_w is not None and explicit_h is not None:
        return explicit_w, explicit_h

    parsed_explicit_aspect = _parse_aspect_ratio(aspect_ratio)
    if parsed_explicit_aspect:
        base_w, base_h = dimensions_for_aspect_ratio(parsed_explicit_aspect)
    else:
        sb_w = _positive_int(sb.get("width"))
        sb_h = _positive_int(sb.get("height"))
        if sb_w is not None and sb_h is not None:
            # Validated storyboards carry matching width/height + aspectRatio; honor
            # authored dimensions exactly so URL query, canvas, and export agree.
            base_w, base_h = sb_w, sb_h
        else:
            ratio = resolve_v7_aspect_ratio(sb)
            base_w, base_h = dimensions_for_aspect_ratio(ratio)

    if explicit_w is not None:
        return explicit_w, _even_floor(explicit_w * (base_h / float(base_w)))
    if explicit_h is not None:
        return _even_floor(explicit_h * (base_w / float(base_h))), explicit_h
    return base_w, base_h
