"""Cross-platform Vietnamese font loader and safe text wrapping helpers."""

from __future__ import annotations

import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import ImageFont

from .paths import FONTS_DIR

_REGULAR_CANDIDATES: Tuple[str, ...] = (
    str(FONTS_DIR / "BeVietnamPro-Regular.ttf"),
    str(FONTS_DIR / "BeVietnamPro-Medium.ttf"),
    str(FONTS_DIR / "Inter-Regular.ttf"),
    # macOS Vietnamese-complete fonts
    "/System/Library/Fonts/SFNSRounded.ttf",
    "/System/Library/Fonts/SFNS.ttf",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    # Windows Vietnamese-complete fonts
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/tahoma.ttf",
    # Linux fallback
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
)

_BOLD_CANDIDATES: Tuple[str, ...] = (
    str(FONTS_DIR / "BeVietnamPro-Bold.ttf"),
    str(FONTS_DIR / "BeVietnamPro-SemiBold.ttf"),
    str(FONTS_DIR / "Inter-Bold.ttf"),
    # macOS Vietnamese-complete bold fonts
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/SFNS.ttf",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    # Windows
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/tahomabd.ttf",
    # Linux
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)

_SEMIBOLD_CANDIDATES: Tuple[str, ...] = (
    str(FONTS_DIR / "BeVietnamPro-SemiBold.ttf"),
    str(FONTS_DIR / "BeVietnamPro-Medium.ttf"),
    *_BOLD_CANDIDATES,
)

# Common emoji to readable clean glyph/tag mapping so Pillow never draws tofu boxes
_EMOJI_VISUAL_REPLACEMENTS: Dict[str, str] = {
    "😂": "",
    "🤣": "",
    "😭": "",
    "😢": "",
    "😡": "",
    "🤬": "",
    "😱": "",
    "🤯": "",
    "💀": "",
    "🔥": "",
    "❤️": "",
    "❤": "",
    "💕": "",
    "😍": "",
    "🥰": "",
    "🤔": "",
    "🧐": "",
    "😏": "",
    "🙄": "",
    "👏": "",
    "💯": "",
    "✨": "",
    "🙏": "",
    "👍": "",
    "👎": "",
    "☕": "",
    "💸": "",
    "👀": "",
}


@lru_cache(maxsize=8)
def resolve_font_path(weight: str = "regular") -> Optional[str]:
    """Return the first existing cross-platform font path supporting Vietnamese."""
    w = weight.lower()
    if w == "bold":
        candidates = _BOLD_CANDIDATES
    elif w == "semibold":
        candidates = _SEMIBOLD_CANDIDATES
    else:
        candidates = _REGULAR_CANDIDATES

    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    return None


@lru_cache(maxsize=64)
def get_font(size: int, weight: str = "regular") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load cached PIL TrueType font with safe fallback."""
    font_path = resolve_font_path(weight)
    if font_path:
        try:
            # Some TTC files support Vietnamese better at index 0; use default index
            return ImageFont.truetype(font_path, size=max(10, int(size)))
        except Exception:
            pass
    return ImageFont.load_default()


def sanitize_display_text_for_ttf(text: str) -> str:
    """
    Strip unsupported non-BMP / pictograph characters that render as empty tofu boxes
    in standard TrueType fonts while keeping full precomposed UTF-8 Vietnamese intact.
    """
    normalized = unicodedata.normalize("NFC", str(text or ""))
    out_chars: List[str] = []
    for ch in normalized:
        cp = ord(ch)
        # Keep ASCII, Latin extended, Vietnamese combining/precomposed blocks, common punctuation
        if cp <= 0x024F or (0x1E00 <= cp <= 0x1EFF) or (0x2000 <= cp <= 0x206F):
            out_chars.append(ch)
        elif ch in "\n\t ":
            out_chars.append(ch)
        elif cp in (0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026, 0x20AB, 0x00A0):
            out_chars.append(" " if cp == 0x00A0 else ch)
        # Drop variation selectors & emoji symbols that TTF fonts cannot draw cleanly
        elif 0xFE00 <= cp <= 0xFE0F or cp == 0x200D or cp >= 0x2600:
            continue
        else:
            out_chars.append(ch)
    cleaned = "".join(out_chars)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r" +([,.!?;:])", r"\1", cleaned)
    return cleaned.strip()


def extract_display_emojis(text: str, limit: int = 3) -> List[str]:
    """Extract distinct emojis present in original text for subtle visual badge rendering."""
    found: List[str] = []
    for ch in str(text or ""):
        cp = ord(ch)
        if cp >= 0x1F300 or cp in (0x2764, 0x2728, 0x26A1):
            if ch not in found:
                found.append(ch)
            if len(found) >= limit:
                break
    return found


def wrap_text_lines(
    draw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> List[str]:
    """Word-wrap UTF-8 text safely within `max_width` pixels preserving explicit newlines."""
    paragraphs = (text or "").split("\n")
    lines: List[str] = []
    for para in paragraphs:
        words = para.strip().split()
        if not words:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        current = words[0]
        for word in words[1:]:
            candidate = f"{current} {word}"
            bbox = draw.textbbox((0, 0), candidate, font=font)
            if (bbox[2] - bbox[0]) <= max_width:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines or [""]


def pick_card_body_font_size(
    draw,
    text: str,
    max_width: int,
    max_lines: int = 8,
    min_size: int = 36,
    max_size: int = 46,
) -> Tuple[int, List[str], ImageFont.FreeTypeFont | ImageFont.ImageFont]:
    """Automatically choose font size (36-46px) so body fits cleanly inside Threads card."""
    clean = sanitize_display_text_for_ttf(text)
    if not clean:
        clean = "(Nội dung hình ảnh / cảm xúc)"
    for size in range(max_size, min_size - 1, -2):
        fnt = get_font(size, "regular")
        lines = wrap_text_lines(draw, clean, fnt, max_width)
        if len(lines) <= max_lines:
            return size, lines, fnt
    fnt = get_font(min_size, "regular")
    lines = wrap_text_lines(draw, clean, fnt, max_width)
    if len(lines) > max_lines + 1:
        lines = lines[: max_lines + 1]
        lines[-1] = lines[-1].rstrip(" .") + "..."
    return min_size, lines, fnt
