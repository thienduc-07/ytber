"""Threads Reader Studio V3 Renderer (16:9 1920x1080 default & 9:16 1080x1920, 30fps).

Features:
- Beat 0 Topic Hook intro card (0.0-0.9s) -> OP Card + dual wing stickers on 16:9
- Mandatory Card Override: Hide `@username` IDs (`hideThreadId=True` default), mask handle-like names,
  and ZERO Threads vertical connector lines or avatar spines
- Threads Dark Mode (`#121212`, border `#2A2A2A`) & Light Mode with Vietnamese typography
- Reaction Meme Cutaway (1.2-2.8s) after comment TTS with auto BGM ducking to -30dB + comedy SFX
- Authentic `tv_glitch_flash` transitions + 0.85s CRT TV Static & Power-Off Collapse outro
- `youtube_minecraft` / `video` / `gradient` / `post_media` backgrounds with 16:9 fit or 9:16 crop
"""

from __future__ import annotations

import hashlib
import math
import re
import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .backgrounds_manager import ensure_minecraft_starter_background
from .fonts import (
    get_font,
    pick_card_body_font_size,
    sanitize_display_text_for_ttf,
    wrap_text_lines,
)
from .paths import BACKGROUNDS_DIR, BGM_DIR, REACTIONS_DIR, SFX_DIR, STATIC_DIR, ensure_threads_directories
from .reactions_manager import resolve_reaction_for_emotion
from .schemas import RenderSettings, StickerPlacement, ThreadsItem, ThreadsPostData
from .stickers_manager import ensure_default_starter_assets, load_sticker_frames, resolve_sticker_for_emotion
from .youtube_bg import pick_best_minecraft_background

# Legacy 9:16 constants preserved for compatibility with older callers/tests
WIDTH = 1080
HEIGHT = 1920
FPS = 30
SAMPLE_RATE = 44100

SAFE_LEFT = 50
SAFE_RIGHT = 950
SAFE_TOP = 200
SAFE_BOTTOM = 1520

CARD_GAP_SEC = 0.28
TOPIC_HOOK_SEC = 0.90
TV_GLITCH_FRAMES = 5
TV_OUTRO_SEC = 0.85
END_TAIL_SEC = 0.40


@dataclass
class FrameLayout:
    aspect_ratio: str
    frame_w: int
    frame_h: int
    safe_left: int
    safe_top: int
    safe_right: int
    safe_bottom: int
    card_w: int


def get_frame_layout(aspect_ratio: str = "16:9") -> FrameLayout:
    if aspect_ratio == "9:16":
        return FrameLayout(
            aspect_ratio="9:16",
            frame_w=1080,
            frame_h=1920,
            safe_left=50,
            safe_top=200,
            safe_right=950,
            safe_bottom=1520,
            card_w=880,
        )
    # Default V3 viral 16:9 cinema layout (1920x1080)
    return FrameLayout(
        aspect_ratio="16:9",
        frame_w=1920,
        frame_h=1080,
        safe_left=36,
        safe_top=44,
        safe_right=1884,
        safe_bottom=1032,
        card_w=1160,
    )


@dataclass
class PreparedSticker:
    frames: List[Image.Image]
    placement: StickerPlacement
    center_x: int
    center_y: int


@dataclass
class PreparedReactionCutaway:
    start_sec: float
    end_sec: float
    duration_sec: float
    emotion: str
    sfx_id: str
    asset_path: Optional[Path]
    asset_type: str  # video | image | none
    use_asset_audio: bool
    frames: List[Image.Image]  # Preloaded image frames (PNG/GIF) if not video


@dataclass
class TimelineSegment:
    index: int
    item: ThreadsItem
    wav_path: Path
    start_sec: float
    speech_start_sec: float
    audio_dur_sec: float
    speech_end_sec: float
    end_sec: float
    has_topic_hook: bool
    card_img: Image.Image
    card_x: int
    card_y: int
    card_inner_rect: Tuple[int, int, int, int]
    stickers: List[PreparedSticker]
    reaction: Optional[PreparedReactionCutaway] = None


def _format_count(n: int) -> str:
    n = max(0, int(n or 0))
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K".replace(".0K", "K")
    return str(n)


def _is_handle_like(display_name: Optional[str], username: Optional[str]) -> bool:
    """Detect missing names or raw handle-like identifiers (`linh_nhi98`, `minh.tran02`, `@...`)."""
    dn = (display_name or "").strip()
    un = (username or "").strip().lstrip("@")
    if not dn:
        return True
    if dn.startswith("@"):
        return True
    if un and dn.lstrip("@").lower() == un.lower():
        if " " not in dn or re.search(r"[_.\d]", dn):
            return True
    if " " not in dn and len(dn) <= 30 and (re.search(r"[_]", dn) or re.search(r"\.[a-z0-9]{1,8}$", dn) or re.search(r"[a-z]\d{2,}", dn)):
        return True
    return False


def resolve_card_display_name(
    item: ThreadsItem,
    hide_thread_id: bool = True,
) -> Tuple[str, bool]:
    """
    Resolve safe visible display name for Threads card.
    When `hide_thread_id=True`:
      - Never reveal `@username`.
      - If `displayName` is empty or looks like a raw `@ID` (`linh_nhi98`, `minh.tran02`),
        return a clean anonymous label (`"Chủ bài viết"` / `"Bạn đọc ẩn danh"`).
    Returns `(clean_display_name, is_anonymized)`.
    """
    raw_name = sanitize_display_text_for_ttf(item.displayName or "")
    raw_user = sanitize_display_text_for_ttf(item.username or "")
    if not hide_thread_id:
        return (raw_name or raw_user or "Thành viên"), False

    if not _is_handle_like(item.displayName, item.username):
        # Strip any accidental `@handle` tokens from custom displayName
        cleaned = re.sub(r"@[A-Za-z0-9_.]+", "", raw_name).strip()
        if cleaned:
            return cleaned, False

    if item.role == "op" or item.isAuthorReply:
        return "Chủ bài viết", True
    return "Bạn đọc ẩn danh", True


def _create_monogram_avatar(display_name: str, username: str, size: int = 84) -> Image.Image:
    palette = [
        (99, 102, 241),
        (236, 72, 153),
        (16, 185, 129),
        (245, 158, 11),
        (59, 130, 246),
        (168, 85, 247),
    ]
    h = int(hashlib.md5((username or display_name or "threads").encode("utf-8")).hexdigest()[:6], 16)
    c1 = palette[h % len(palette)]
    c2 = tuple(max(0, c - 45) for c in c1)

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = Image.new("RGBA", (size, size), c1 + (255,))
    gd = ImageDraw.Draw(grad)
    gd.ellipse([size * 0.2, size * 0.2, size * 1.15, size * 1.15], fill=c2 + (255,))

    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
    img.paste(grad, (0, 0), mask)

    label_src = (display_name or username or "T").strip().lstrip("@")
    initials = "".join(p[0].upper() for p in label_src.split()[:2] if p) or "T"
    d = ImageDraw.Draw(img)
    fnt = get_font(int(size * 0.40), "bold")
    bb = d.textbbox((0, 0), initials, font=fnt)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    d.text(((size - tw) / 2 - bb[0], (size - th) / 2 - bb[1]), initials, font=fnt, fill=(255, 255, 255, 255))
    return img


def _load_circular_avatar(item: ThreadsItem, size: int = 84, fallback_label: Optional[str] = None) -> Image.Image:
    p = Path(item.avatarLocalPath) if item.avatarLocalPath else None
    if p and p.is_file():
        try:
            with Image.open(p) as im:
                rgb = im.convert("RGBA")
                min_dim = min(rgb.size)
                left = (rgb.width - min_dim) // 2
                top = (rgb.height - min_dim) // 2
                cropped = rgb.crop((left, top, left + min_dim, top + min_dim)).resize(
                    (size, size), Image.Resampling.LANCZOS
                )
                mask = Image.new("L", (size, size), 0)
                ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
                out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                out.paste(cropped, (0, 0), mask)
                return out
        except Exception:
            pass
    return _create_monogram_avatar(fallback_label or item.displayName, item.username, size=size)


def _draw_verified_badge(d: ImageDraw.ImageDraw, x: int, y: int, size: int = 28) -> None:
    d.ellipse([x, y, x + size, y + size], fill=(0, 149, 246, 255))
    pts = [
        (x + size * 0.26, y + size * 0.52),
        (x + size * 0.44, y + size * 0.70),
        (x + size * 0.76, y + size * 0.32),
    ]
    d.line(pts, fill=(255, 255, 255, 255), width=max(2, int(size * 0.14)), joint="curve")


def _draw_threads_footer_icons(
    d: ImageDraw.ImageDraw,
    x: int,
    y: int,
    like_count: int,
    reply_count: int,
    icon_color: Tuple[int, int, int, int],
    accent_heart: Tuple[int, int, int, int],
    text_color: Tuple[int, int, int, int],
) -> None:
    fnt = get_font(26, "medium")

    # 1. Heart icon
    hx, hy = x, y + 4
    d.ellipse([hx, hy, hx + 14, hy + 14], fill=accent_heart)
    d.ellipse([hx + 11, hy, hx + 25, hy + 14], fill=accent_heart)
    d.polygon([(hx + 1, hy + 10), (hx + 24, hy + 10), (hx + 12, hy + 25)], fill=accent_heart)
    like_str = _format_count(like_count)
    d.text((hx + 34, y), like_str, font=fnt, fill=text_color)

    # 2. Comment bubble
    cx = hx + 135
    cy = y + 3
    d.rounded_rectangle([cx, cy, cx + 26, cy + 22], radius=8, outline=icon_color, width=3)
    d.polygon([(cx + 5, cy + 20), (cx + 12, cy + 20), (cx + 4, cy + 27)], fill=icon_color)
    d.text((cx + 36, y), _format_count(reply_count), font=fnt, fill=text_color)

    # 3. Repost arrows
    rx = cx + 115
    ry = y + 5
    d.rounded_rectangle([rx, ry, rx + 26, ry + 18], radius=6, outline=icon_color, width=3)

    # 4. Share paper-plane
    sx = rx + 62
    sy = y + 4
    d.polygon([(sx, sy + 10), (sx + 24, sy), (sx + 14, sy + 24), (sx + 10, sy + 13)], outline=icon_color, width=3)


def render_threads_card_rgba(
    item: ThreadsItem,
    theme: str = "dark",
    card_width: int = 880,
    hide_thread_id: bool = True,
    aspect_ratio: str = "16:9",
) -> Image.Image:
    """
    Pre-render rounded Threads card (`#121212` dark / white light) with drop shadow,
    circular avatar, verified badge, Vietnamese body typography (40-48px),
    and interaction footer.
    MANDATORY V3 CARD OVERRIDE:
      - ZERO vertical connector line or avatar spine inside card!
      - When `hide_thread_id=True`: NEVER draw `@username` anywhere; show only clean Avatar + Display Name.
    """
    is_op = item.role == "op"
    is_dark = theme == "dark"
    is_wide = aspect_ratio == "16:9" and card_width >= 1020

    card_bg = (18, 18, 18, 248) if is_dark else (255, 255, 255, 252)  # Authentic #121212 dark mode
    border_col = (
        (255, 174, 74, 165) if (is_op and is_dark)
        else (245, 158, 11, 185) if is_op
        else (42, 42, 42, 255) if is_dark  # Authentic #2A2A2A border
        else (226, 232, 240, 255)
    )
    primary_text = (255, 255, 255, 255) if is_dark else (17, 24, 39, 255)
    secondary_text = (156, 163, 175, 255) if is_dark else (107, 114, 128, 255)
    icon_col = (161, 161, 170, 255) if is_dark else (75, 85, 99, 255)
    heart_col = (244, 63, 94, 255)
    badge_bg = (99, 102, 241, 45) if is_dark else (99, 102, 241, 28)
    badge_fg = (165, 180, 252, 255) if is_dark else (79, 70, 229, 255)

    pad_x = 44 if (is_op or is_wide) else 38
    pad_top = 38 if (is_op or is_wide) else 34
    pad_bot = 34 if (is_op or is_wide) else 30
    avatar_size = 88 if (is_op or is_wide) else 80
    col_x = pad_x + avatar_size + 24
    text_max_w = card_width - col_x - pad_x

    if is_wide:
        min_sz, max_sz = (42, 50) if is_op else (40, 48)
        max_lines_cap = 7 if is_op else 6
    else:
        min_sz, max_sz = (42, 50) if is_op else (36, 46)
        max_lines_cap = 9

    scratch = Image.new("RGBA", (card_width, 100), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scratch)
    font_size, body_lines, body_font = pick_card_body_font_size(
        sd, item.displayText, max_width=text_max_w, max_lines=max_lines_cap, min_size=min_sz, max_size=max_sz
    )

    line_height = int(round(font_size * 1.32))
    body_h = max(line_height, len(body_lines) * line_height)
    header_h = avatar_size
    footer_h = 48
    card_h = pad_top + max(header_h, 70) + 12 + body_h + 24 + footer_h + pad_bot

    shadow_pad = 24
    canvas = Image.new("RGBA", (card_width + shadow_pad * 2, card_h + shadow_pad * 2), (0, 0, 0, 0))

    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sh_d = ImageDraw.Draw(shadow)
    sh_d.rounded_rectangle(
        [shadow_pad, shadow_pad + 12, shadow_pad + card_width, shadow_pad + card_h + 12],
        radius=34,
        fill=(0, 0, 0, 175 if is_dark else 95),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=18 if is_op else 14))
    canvas = Image.alpha_composite(canvas, shadow)

    card_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    cd = ImageDraw.Draw(card_layer)
    ox, oy = shadow_pad, shadow_pad
    cd.rounded_rectangle(
        [ox, oy, ox + card_width, oy + card_h],
        radius=34,
        fill=card_bg,
        outline=border_col,
        width=3 if is_op else 2,
    )

    if is_op:
        cd.rounded_rectangle(
            [ox + 34, oy + 11, ox + 152, oy + 17],
            radius=3,
            fill=(255, 174, 74, 240),
        )

    visible_name, _is_anon = resolve_card_display_name(item, hide_thread_id=hide_thread_id)
    av = _load_circular_avatar(item, size=avatar_size, fallback_label=visible_name)
    av_x, av_y = ox + pad_x, oy + pad_top
    card_layer.paste(av, (av_x, av_y), av)
    # ZERO vertical avatar spine line (clean standalone card look)

    name_font = get_font(36 if (is_op or is_wide) else 34, "bold")
    handle_font = get_font(24, "regular")
    cd.text((ox + col_x, av_y + 4), visible_name, font=name_font, fill=primary_text)
    nb = cd.textbbox((ox + col_x, av_y + 4), visible_name, font=name_font)
    badge_x = nb[2] + 12
    if item.isVerified:
        _draw_verified_badge(cd, badge_x, av_y + 10, size=28)
        badge_x += 38

    if is_op or item.isAuthorReply:
        pill_font = get_font(22, "bold")
        pill_txt = "CHỦ THỚT" if is_op else "Tác giả"
        pb = cd.textbbox((0, 0), pill_txt, font=pill_font)
        pw = pb[2] - pb[0] + 24
        op_pill_bg = (245, 158, 11, 45) if is_op else badge_bg
        op_pill_fg = (255, 208, 138, 255) if (is_op and is_dark) else (180, 83, 9, 255) if is_op else badge_fg
        cd.rounded_rectangle([badge_x, av_y + 6, badge_x + pw, av_y + 40], radius=12, fill=op_pill_bg)
        cd.text((badge_x + 12, av_y + 10), pill_txt, font=pill_font, fill=op_pill_fg)

    # Subheader: ONLY timeAgo when hide_thread_id=True; `@username • timeAgo` ONLY when explicitly enabled
    if hide_thread_id:
        sub_str = sanitize_display_text_for_ttf(item.timeAgo or "Vừa xong")
    else:
        sub_str = sanitize_display_text_for_ttf(f"@{item.username}  •  {item.timeAgo}")
    cd.text((ox + col_x, av_y + 48), sub_str, font=handle_font, fill=secondary_text)

    # Body lines
    text_y = av_y + header_h + 12
    for li, line in enumerate(body_lines):
        cd.text((ox + col_x, text_y + li * line_height), line, font=body_font, fill=primary_text)

    # Footer interaction counts
    footer_y = oy + card_h - pad_bot - 34
    _draw_threads_footer_icons(
        cd,
        x=ox + col_x,
        y=footer_y,
        like_count=item.likeCount,
        reply_count=item.replyCount,
        icon_color=icon_col,
        accent_heart=heart_col,
        text_color=secondary_text,
    )

    return Image.alpha_composite(canvas, card_layer)


def render_pinned_op_header(
    op: ThreadsItem,
    theme: str = "dark",
    width: int = 880,
    size_mode: str = "large",
    hide_thread_id: bool = True,
    aspect_ratio: str = "16:9",
) -> Optional[Image.Image]:
    """
    Pinned OP card rendered cleanly above Main Comment Card during comment beats:
      - ZERO connector line or vertical spine stub!
      - Respects `hide_thread_id`: hides `@username`, shows `[CHỦ THỚT]` + `displayName`.
      - On `16:9`, shows up to 2 concise readable lines (28-30px) so Main Comment Card fits with generous headroom.
    """
    if size_mode == "hidden":
        return None

    is_dark = theme == "dark"
    is_wide = aspect_ratio == "16:9" and width >= 1020
    bg = (18, 18, 18, 240) if is_dark else (255, 255, 255, 245)
    border = (255, 174, 74, 155) if is_dark else (245, 158, 11, 180)
    title_col = (255, 208, 138, 255) if is_dark else (180, 83, 9, 255)
    body_col = (243, 244, 246, 255) if is_dark else (31, 41, 55, 255)

    av_size = 54 if size_mode == "large" else 44
    pad_x = 26
    pad_y = 16 if (is_wide or size_mode == "large") else 12
    col_x = pad_x + av_size + 18
    text_max_w = width - col_x - pad_x

    f_top = get_font(23 if size_mode == "large" else 20, "bold")
    body_pt = (29 if is_wide else 30) if size_mode == "large" else 24
    f_body = get_font(body_pt, "regular")
    line_h = int(round(body_pt * 1.32))

    scratch = Image.new("RGBA", (width, 100), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scratch)
    clean_body = sanitize_display_text_for_ttf(op.displayText) or "(Nội dung bài viết)"
    all_lines = wrap_text_lines(sd, clean_body, f_body, text_max_w)
    max_lines = (2 if is_wide else 4) if size_mode == "large" else 1
    shown_lines = all_lines[:max_lines]
    if len(all_lines) > max_lines:
        shown_lines[-1] = shown_lines[-1].rstrip(" .") + "..."

    h = max(pad_y * 2 + av_size, pad_y * 2 + 34 + len(shown_lines) * line_h + 4)
    img = Image.new("RGBA", (width, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, width - 1, h - 1], radius=24, fill=bg, outline=border, width=2)

    visible_name, _ = resolve_card_display_name(op, hide_thread_id=hide_thread_id)
    av = _load_circular_avatar(op, size=av_size, fallback_label=visible_name)
    img.paste(av, (pad_x, pad_y), av)
    # ZERO vertical connector line stub!

    pill_f = get_font(19, "bold")
    pill_txt = "CHỦ THỚT"
    pb = d.textbbox((0, 0), pill_txt, font=pill_f)
    pw = pb[2] - pb[0] + 18
    d.rounded_rectangle([col_x, pad_y, col_x + pw, pad_y + 28], radius=9, fill=(245, 158, 11, 52))
    d.text((col_x + 9, pad_y + 3), pill_txt, font=pill_f, fill=title_col)

    header_label = visible_name if hide_thread_id else sanitize_display_text_for_ttf(f"{visible_name} (@{op.username})")
    d.text((col_x + pw + 12, pad_y + 1), header_label, font=f_top, fill=title_col)

    text_start_y = pad_y + 34
    for li, ln in enumerate(shown_lines):
        d.text((col_x, text_start_y + li * line_h), ln, font=f_body, fill=body_col)

    return img


def render_topic_hook_card(
    topic_title: str,
    width: int = 1040,
    theme: str = "dark",
) -> Image.Image:
    """Beat 0 opening Topic Hook banner (0.0s - 0.9s): dark-navy rounded card with crisp yellow/white headline."""
    clean_title = sanitize_display_text_for_ttf(topic_title or "Chủ đề đang hot trên Threads") or "Chủ đề Threads"
    pad_x = 56
    pad_y = 48
    text_max_w = width - pad_x * 2
    scratch = Image.new("RGBA", (width, 120), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scratch)
    font_sz, lines, f_title = pick_card_body_font_size(
        sd, clean_title, max_width=text_max_w, max_lines=4, min_size=46, max_size=64
    )
    line_h = int(round(font_sz * 1.28))
    body_h = len(lines) * line_h
    card_h = pad_y + 58 + 20 + body_h + pad_y

    sh_pad = 28
    canvas = Image.new("RGBA", (width + sh_pad * 2, card_h + sh_pad * 2), (0, 0, 0, 0))
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [sh_pad, sh_pad + 14, sh_pad + width, sh_pad + card_h + 14],
        radius=38,
        fill=(0, 0, 0, 185),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=22))
    canvas = Image.alpha_composite(canvas, shadow)

    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    ox, oy = sh_pad, sh_pad
    bg_fill = (14, 30, 68, 248) if theme == "dark" else (22, 46, 102, 248)
    d.rounded_rectangle(
        [ox, oy, ox + width, oy + card_h],
        radius=38,
        fill=bg_fill,
        outline=(250, 204, 21, 220),
        width=4,
    )

    # Topic pill badge centered at top
    badge_f = get_font(26, "bold")
    badge_txt = "TOPIC HOT"
    bb = d.textbbox((0, 0), badge_txt, font=badge_f)
    bw = bb[2] - bb[0] + 38
    bx = ox + (width - bw) // 2
    by = oy + pad_y
    d.rounded_rectangle([bx, by, bx + bw, by + 48], radius=16, fill=(250, 204, 21, 255))
    d.text((bx + 19, by + 8), badge_txt, font=badge_f, fill=(17, 24, 39, 255))

    ty = by + 68
    for ln in lines:
        lb = d.textbbox((0, 0), ln, font=f_title)
        lw = lb[2] - lb[0]
        lx = ox + (width - lw) // 2 - lb[0]
        d.text(
            (lx, ty),
            ln,
            font=f_title,
            fill=(255, 255, 255, 255),
            stroke_width=2,
            stroke_fill=(9, 14, 34, 255),
        )
        ty += line_h

    return Image.alpha_composite(canvas, layer)


def render_karaoke_subtitle_pill(
    item: ThreadsItem,
    local_ms: int,
    max_width: int = 840,
    font_size_base: int = 38,
) -> Optional[Image.Image]:
    """Render synchronized karaoke-highlighted phrase pill cleanly inside Safe Zone."""
    timings = item.wordTimings or []
    if not timings:
        return None

    active_idx = 0
    for i, wt in enumerate(timings):
        if local_ms >= wt.startMs:
            active_idx = i
        if wt.startMs <= local_ms <= wt.endMs:
            active_idx = i
            break

    win_start = (active_idx // 4) * 4
    win_words = timings[win_start : win_start + 4]
    if not win_words:
        return None

    fnt = get_font(font_size_base, "bold")
    scratch = Image.new("RGBA", (max_width, 108), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scratch)
    gap = 14
    widths: List[int] = []
    for wt in win_words:
        clean_w = sanitize_display_text_for_ttf(wt.word) or wt.word
        bb = sd.textbbox((0, 0), clean_w, font=fnt)
        widths.append(max(8, bb[2] - bb[0]))

    total_w = sum(widths) + gap * max(0, len(win_words) - 1) + 52
    if total_w > max_width:
        fnt = get_font(max(28, font_size_base - 6), "bold")
        widths = []
        for wt in win_words:
            clean_w = sanitize_display_text_for_ttf(wt.word) or wt.word
            bb = sd.textbbox((0, 0), clean_w, font=fnt)
            widths.append(max(8, bb[2] - bb[0]))
        total_w = min(max_width, sum(widths) + gap * max(0, len(win_words) - 1) + 40)

    pill_h = 76
    pill = Image.new("RGBA", (total_w, pill_h), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill)
    pd.rounded_rectangle(
        [0, 0, total_w - 1, pill_h - 1],
        radius=22,
        fill=(12, 14, 22, 220),
        outline=(255, 255, 255, 42),
        width=2,
    )

    cx = 26
    for offset, wt in enumerate(win_words):
        idx = win_start + offset
        clean_w = sanitize_display_text_for_ttf(wt.word) or wt.word
        is_active = idx == active_idx
        col = (255, 223, 0, 255) if is_active else (243, 244, 246, 235)
        pd.text(
            (cx, 15),
            clean_w,
            font=fnt,
            fill=col,
            stroke_width=3,
            stroke_fill=(10, 12, 18, 255),
        )
        cx += widths[offset] + gap

    return pill


class BackgroundProvider:
    """Provides `frame_w x frame_h` RGB backgrounds for `youtube_minecraft`, `video`, `post_media`, or `gradient`."""

    def __init__(
        self,
        post: ThreadsPostData,
        settings: RenderSettings,
        job_id: str = "job",
        total_dur_sec: float = 30.0,
        frame_w: int = 1920,
        frame_h: int = 1080,
    ):
        self.settings = settings
        self.theme = settings.theme
        self.frame_w = frame_w
        self.frame_h = frame_h
        self.is_landscape = frame_w > frame_h
        self.cap: Optional[cv2.VideoCapture] = None
        self.static_bg: Optional[Image.Image] = None
        self._start_frame_idx = 0

        if settings.backgroundType in ("video", "youtube_minecraft"):
            if settings.backgroundType == "youtube_minecraft" and not settings.backgroundAsset:
                vid_path = pick_best_minecraft_background(preferred_id=None, seed=job_id)
            else:
                vid_path = self._find_video_path(settings.backgroundAsset, seed=job_id)
            if vid_path and vid_path.is_file():
                self.cap = cv2.VideoCapture(str(vid_path))
                if self.cap.isOpened() and settings.randomStartOffset:
                    bg_fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
                    bg_total = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                    bg_dur = bg_total / max(1.0, bg_fps)
                    if bg_dur > total_dur_sec + 1.5 and bg_total > 30:
                        max_offset = max(1, int((bg_dur - total_dur_sec) * bg_fps))
                        seed_int = int(hashlib.md5(job_id.encode("utf-8")).hexdigest()[:8], 16)
                        self._start_frame_idx = seed_int % max_offset
                        self.cap.set(cv2.CAP_PROP_POS_FRAMES, self._start_frame_idx)

        elif settings.backgroundType == "post_media":
            media_path = None
            if post.op.localMediaPaths:
                media_path = Path(post.op.localMediaPaths[0])
            elif settings.backgroundAsset:
                cand = BACKGROUNDS_DIR / Path(settings.backgroundAsset).name
                if cand.is_file():
                    media_path = cand
            if media_path and media_path.is_file():
                try:
                    with Image.open(media_path) as im:
                        rgb = im.convert("RGB")
                        scale = max(frame_w / rgb.width, frame_h / rgb.height)
                        nw, nh = int(round(rgb.width * scale)), int(round(rgb.height * scale))
                        resized = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
                        lx = (nw - frame_w) // 2
                        ty = (nh - frame_h) // 2
                        cropped = resized.crop((lx, ty, lx + frame_w, ty + frame_h))
                        blurred = cropped.filter(ImageFilter.GaussianBlur(radius=28))
                        arr = (np.asarray(blurred, dtype=np.float32) * 0.65).astype(np.uint8)
                        self.static_bg = Image.fromarray(arr)
                except Exception:
                    self.static_bg = None

        gw, gh = (320, 180) if self.is_landscape else (180, 320)
        yy, xx = np.mgrid[0:gh, 0:gw].astype(np.float32)
        self._nx = xx / gw
        self._ny = yy / gh

    @staticmethod
    def _find_video_path(asset_name: Optional[str], seed: str = "job") -> Optional[Path]:
        if asset_name:
            cand = BACKGROUNDS_DIR / Path(asset_name).name
            if cand.is_file() and cand.suffix.lower() in {".mp4", ".mov", ".webm"}:
                return cand
        return pick_best_minecraft_background(preferred_id=None, seed=seed) or ensure_minecraft_starter_background()

    def get_frame(self, t_sec: float) -> Image.Image:
        fw, fh = self.frame_w, self.frame_h
        if self.cap is not None and self.cap.isOpened():
            ok, bgr = self.cap.read()
            if not ok:
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, bgr = self.cap.read()
            if ok and bgr is not None:
                h, w = bgr.shape[:2]
                if w == fw and h == fh:
                    crop = bgr
                else:
                    scale = max(fw / w, fh / h)
                    nw, nh = int(round(w * scale)), int(round(h * scale))
                    resized = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
                    lx = (nw - fw) // 2
                    ty = (nh - fh) // 2
                    crop = resized[ty : ty + fh, lx : lx + fw]
                # 16:9 keeps shader Minecraft vibrant (18% scrim); 9:16 uses 26% scrim
                scrim = 0.82 if self.is_landscape else 0.74
                rgb_arr = (crop[:, :, ::-1].astype(np.float32) * scrim).astype(np.uint8)
                img = Image.fromarray(rgb_arr)
                blur_lvl = getattr(self.settings, "backgroundBlur", "none")
                if blur_lvl == "light":
                    img = img.filter(ImageFilter.GaussianBlur(radius=6))
                elif blur_lvl == "medium":
                    img = img.filter(ImageFilter.GaussianBlur(radius=14))
                return img

        if self.static_bg is not None:
            return self.static_bg.copy()

        p1 = 0.5 + 0.5 * np.sin(2.4 * self._nx + 1.8 * self._ny + t_sec * 0.55)
        p2 = 0.5 + 0.5 * np.cos(1.9 * self._nx - 2.3 * self._ny + t_sec * 0.42)
        if self.theme == "dark":
            r = 16.0 + 34.0 * p1 + 26.0 * p2 * (1.0 - self._ny * 0.4)
            g = 18.0 + 20.0 * p1 + 28.0 * p2 * 0.5
            b = 34.0 + 58.0 * p2 + 32.0 * (1.0 - p1)
        else:
            r = 216.0 + 26.0 * p1
            g = 220.0 + 24.0 * p2
            b = 236.0 + 16.0 * (1.0 - p1 * 0.3)

        small = np.stack([r, g, b], axis=-1).clip(0, 255).astype(np.uint8)
        return Image.fromarray(small).resize((fw, fh), Image.Resampling.BILINEAR)

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None


def _compute_wiggle_transform(
    style: str,
    t_local: float,
    seg_dur: float,
) -> Tuple[float, float, float, float, float]:
    pop_in_dur = 0.24
    pop_out_dur = 0.16
    if t_local < pop_in_dur:
        u = t_local / pop_in_dur
        pop_scale = math.sin(u * math.pi * 0.65) / math.sin(math.pi * 0.65) * 1.12
        if u > 0.65:
            pop_scale = 1.12 - 0.12 * ((u - 0.65) / 0.35)
    elif t_local > max(pop_in_dur, seg_dur - pop_out_dur):
        u = min(1.0, (seg_dur - t_local) / pop_out_dur)
        pop_scale = max(0.0, u)
    else:
        pop_scale = 1.0

    dx, dy, ang = 0.0, 0.0, 0.0
    sx, sy = pop_scale, pop_scale

    if style == "wiggle_pendulum":
        ang = 8.0 * math.sin(2.0 * math.pi * 2.5 * t_local)
    elif style == "bounce_hop":
        dy = -22.0 * abs(math.sin(2.0 * math.pi * 2.7 * t_local))
        sq = 1.0 + 0.065 * math.cos(2.0 * math.pi * 5.4 * t_local)
        sx = pop_scale * sq
        sy = pop_scale / sq
    elif style == "shake_intense":
        dx = 5.0 * math.sin(2.0 * math.pi * 12.0 * t_local)
        dy = 3.0 * math.cos(2.0 * math.pi * 15.0 * t_local)
        ang = 4.0 * math.sin(2.0 * math.pi * 10.0 * t_local)
    else:
        dy = 10.0 * math.sin(2.0 * math.pi * 1.4 * t_local)
        ang = 3.5 * math.sin(2.0 * math.pi * 1.4 * t_local + 0.7)

    return dx, dy, ang, sx, sy


def _rect_intersection_area(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> int:
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    if ix2 <= ix1 or iy2 <= iy1:
        return 0
    return (ix2 - ix1) * (iy2 - iy1)


def resolve_sticker_center_in_free_space(
    zone: str,
    sticker_w: int,
    sticker_h: int,
    safe_rect: Tuple[int, int, int, int],
    card_rect: Tuple[int, int, int, int],
    obstacle_rects: List[Tuple[int, int, int, int]],
    custom_x_norm: float = 0.78,
    custom_y_norm: float = 0.76,
    beat_idx: int = 0,
    aspect_ratio: str = "9:16",
    frame_w: Optional[int] = None,
    frame_h: Optional[int] = None,
) -> Tuple[int, int]:
    """
    Resolve sticker center inside `safe_rect` avoiding `obstacle_rects`:
      - On `16:9`, prioritizes Left Wing (`xNorm ~ 0.11`) and Right Wing (`xNorm ~ 0.89`) beside the card!
      - On `9:16`, uses airy bands above/below the card.
    """
    fw = frame_w or (1920 if aspect_ratio == "16:9" else WIDTH)
    fh = frame_h or (1080 if aspect_ratio == "16:9" else HEIGHT)
    s_l, s_t, s_r, s_b = safe_rect
    c_l, c_t, c_r, c_b = card_rect
    hw = sticker_w // 2
    hh = sticker_h // 2
    min_cx, max_cx = s_l + hw, max(s_l + hw, s_r - hw)
    min_cy, max_cy = s_t + hh, max(s_t + hh, s_b - hh)

    def _clamp(cx: float, cy: float) -> Tuple[int, int]:
        return (
            int(round(max(min_cx, min(max_cx, cx)))),
            int(round(max(min_cy, min(max_cy, cy)))),
        )

    if zone == "custom":
        return _clamp(custom_x_norm * fw, custom_y_norm * fh)

    preset_coords: Dict[str, Tuple[float, float]] = {
        "top_left_free": (s_l + hw + 14, s_t + hh + 12),
        "top_right_free": (s_r - hw - 14, s_t + hh + 12),
        "mid_left_free": (max(s_l + hw + 12, (s_l + c_l) * 0.5) if fw > fh else (s_l + hw + 10), (c_t + c_b) * 0.5),
        "mid_right_free": (min(s_r - hw - 12, (c_r + s_r) * 0.5) if fw > fh else (s_r - hw - 10), (c_t + c_b) * 0.5),
        "bottom_left_free": (s_l + hw + 14, min(s_b - hh - 12, c_b + hh + 18)),
        "bottom_right_free": (s_r - hw - 14, min(s_b - hh - 12, c_b + hh + 18)),
        "above_subtitles": (s_r - hw - 22, s_b - 115 - hh),
        "card_top_right": (c_r - hw - 10, max(s_t + hh, c_t - hh // 2)),
        "card_bottom_right": (c_r - hw - 10, min(s_b - 110 - hh, c_b + hh // 2)),
    }
    if zone in preset_coords:
        return _clamp(*preset_coords[zone])

    if fw > fh:
        # 16:9 Wing Priority: left ~ 0.11*fw, right ~ 0.89*fw flanking card cleanly!
        left_wing_x = (s_l + max(s_l + hw + 18, c_l)) * 0.5
        right_wing_x = (min(s_r - hw - 18, c_r) + s_r) * 0.5
        card_mid_y = (c_t + c_b) * 0.5
        candidates: List[Tuple[int, int]] = [
            _clamp(0.89 * fw, card_mid_y),
            _clamp(0.11 * fw, card_mid_y),
            _clamp(right_wing_x, card_mid_y - 90),
            _clamp(left_wing_x, card_mid_y - 90),
            _clamp(right_wing_x, card_mid_y + 110),
            _clamp(left_wing_x, card_mid_y + 110),
            _clamp(s_r - hw - 16, s_t + hh + 18),
            _clamp(s_l + hw + 16, s_t + hh + 18),
        ]
        scored = []
        for idx_c, (cx, cy) in enumerate(candidates):
            s_rect = (cx - hw, cy - hh, cx + hw, cy + hh)
            overlap = sum(_rect_intersection_area(s_rect, ob) for ob in obstacle_rects)
            scored.append((overlap, idx_c, (cx, cy)))
        scored.sort(key=lambda t: (t[0], t[1]))
        zero_or_near = [t[2] for t in scored if t[0] <= scored[0][0] + 500]
        return zero_or_near[beat_idx % len(zero_or_near)]

    # 9:16 vertical empty bands
    sub_top = s_b - 114
    candidates = [
        _clamp(s_r - hw - 18, min(sub_top - hh - 10, c_b + hh + 18)),
        _clamp(s_l + hw + 18, min(sub_top - hh - 10, c_b + hh + 18)),
        _clamp((s_l + s_r) * 0.5 + 160, min(sub_top - hh - 10, c_b + hh + 18)),
        _clamp(s_r - hw - 16, c_t - hh - 18),
        _clamp(s_l + hw + 16, c_t - hh - 18),
        _clamp(s_r - hw - 14, s_t + hh + 12),
        _clamp(s_l + hw + 14, s_t + hh + 12),
        _clamp(s_r - hw - 12, s_b - hh - 12),
        _clamp(s_l + hw + 12, s_b - hh - 12),
    ]
    scored = []
    for cx, cy in candidates:
        s_rect = (cx - hw, cy - hh, cx + hw, cy + hh)
        overlap = sum(_rect_intersection_area(s_rect, ob) for ob in obstacle_rects)
        dist_card = abs(cy - (c_t + c_b) // 2)
        scored.append((overlap, dist_card, (cx, cy)))
    scored.sort(key=lambda t: (t[0], t[1]))
    zero_or_near_best = [t[2] for t in scored if t[0] <= scored[0][0] + 400]
    return zero_or_near_best[beat_idx % len(zero_or_near_best)]


def _paste_transformed_sticker(
    canvas_rgba: Image.Image,
    sticker: Image.Image,
    center_x: int,
    center_y: int,
    angle_deg: float,
    scale_x: float,
    scale_y: float,
    flip_x: bool = False,
    safe_rect: Tuple[int, int, int, int] = (SAFE_LEFT, SAFE_TOP, SAFE_RIGHT, SAFE_BOTTOM),
) -> None:
    if scale_x <= 0.04 or scale_y <= 0.04:
        return
    work_img = ImageOps.mirror(sticker) if flip_x else sticker
    nw = max(4, int(round(work_img.width * scale_x)))
    nh = max(4, int(round(work_img.height * scale_y)))
    scaled = work_img.resize((nw, nh), Image.Resampling.BILINEAR)
    rotated = scaled.rotate(angle_deg, resample=Image.Resampling.BICUBIC, expand=True)

    px = int(round(center_x - rotated.width / 2))
    py = int(round(center_y - rotated.height / 2))
    px = max(safe_rect[0] - 12, min(safe_rect[2] - rotated.width + 12, px))
    py = max(safe_rect[1], min(safe_rect[3] - rotated.height, py))
    canvas_rgba.paste(rotated, (px, py), rotated)


def _load_reaction_image_frames(path: Path, box_w: int, box_h: int) -> List[Image.Image]:
    frames: List[Image.Image] = []
    try:
        with Image.open(path) as im:
            n_fr = getattr(im, "n_frames", 1)
            for idx in range(min(36, n_fr)):
                im.seek(idx)
                rgba = im.convert("RGBA")
                fitted = ImageOps.contain(rgba, (box_w - 20, box_h - 20), method=Image.Resampling.LANCZOS)
                frame = Image.new("RGBA", (box_w, box_h), (16, 18, 28, 245))
                px = (box_w - fitted.width) // 2
                py = (box_h - fitted.height) // 2
                frame.paste(fitted, (px, py), fitted)
                d = ImageDraw.Draw(frame)
                d.rounded_rectangle([2, 2, box_w - 3, box_h - 3], radius=28, outline=(255, 255, 255, 230), width=5)
                frames.append(frame)
    except Exception:
        pass
    return frames


def _probe_video_duration_sec(video_path: Path) -> float:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return 1.8
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    fc = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
    cap.release()
    dur = fc / max(1.0, fps)
    return max(1.2, min(2.8, dur)) if dur > 0 else 1.8


def _render_reaction_cutaway_frame(
    frame_rgba: Image.Image,
    rc: PreparedReactionCutaway,
    t_react: float,
    video_caps: Dict[str, cv2.VideoCapture],
    layout: FrameLayout,
) -> None:
    fw, fh = layout.frame_w, layout.frame_h
    box_w = 780 if layout.aspect_ratio == "16:9" else 760
    box_h = 520 if layout.aspect_ratio == "16:9" else 560

    # Darken background slightly so meme cutaway steals full focus
    dim_overlay = Image.new("RGBA", (fw, fh), (6, 8, 14, 118))
    frame_rgba.alpha_composite(dim_overlay)

    meme_img: Optional[Image.Image] = None
    if rc.asset_type == "video" and rc.asset_path:
        key = str(rc.asset_path)
        cap = video_caps.get(key)
        if cap is None:
            cap = cv2.VideoCapture(key)
            video_caps[key] = cap
        if cap.isOpened():
            vfps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            vtotal = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1))
            f_idx = int(round(t_react * vfps)) % vtotal
            cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
            ok, bgr = cap.read()
            if ok and bgr is not None:
                rgb = Image.fromarray(bgr[:, :, ::-1]).convert("RGBA")
                fitted = ImageOps.contain(rgb, (box_w - 20, box_h - 20), method=Image.Resampling.BILINEAR)
                meme_img = Image.new("RGBA", (box_w, box_h), (16, 18, 26, 245))
                meme_img.paste(fitted, ((box_w - fitted.width) // 2, (box_h - fitted.height) // 2), fitted)
                d = ImageDraw.Draw(meme_img)
                d.rounded_rectangle([2, 2, box_w - 3, box_h - 3], radius=28, outline=(250, 204, 21, 240), width=5)

    if meme_img is None and rc.frames:
        f_idx = int(round(t_react * 14.0)) % len(rc.frames)
        meme_img = rc.frames[f_idx]

    if meme_img is None:
        return

    # Punchy zoom-in pop + micro shake on arrival
    pop = min(1.0, t_react / 0.18)
    scale = 0.84 + 0.20 * math.sin(pop * math.pi * 0.5) if pop < 1.0 else (1.0 + 0.04 * min(1.0, (t_react - 0.18) / 1.5))
    shake_x = int(round(5.0 * math.sin(t_react * 36.0) * max(0.0, 1.0 - t_react / 0.45)))
    shake_y = int(round(4.0 * math.cos(t_react * 42.0) * max(0.0, 1.0 - t_react / 0.45)))

    nw = max(32, int(round(meme_img.width * scale)))
    nh = max(32, int(round(meme_img.height * scale)))
    scaled = meme_img.resize((nw, nh), Image.Resampling.BILINEAR)

    # Drop shadow behind cutaway meme card
    px = (fw - nw) // 2 + shake_x
    py = (fh - nh) // 2 + shake_y
    shadow_box = Image.new("RGBA", (nw + 32, nh + 32), (0, 0, 0, 0))
    ImageDraw.Draw(shadow_box).rounded_rectangle([12, 16, nw + 20, nh + 24], radius=30, fill=(0, 0, 0, 170))
    frame_rgba.paste(shadow_box, (px - 16, py - 8), shadow_box)
    frame_rgba.paste(scaled, (px, py), scaled)


def apply_tv_glitch_transition_rgb(rgb_img: Image.Image, step_idx: int, seed_num: int = 1337) -> Image.Image:
    """Apply crisp 160ms TV CRT horizontal tear + RGB chromatic split + bright flash."""
    arr = np.asarray(rgb_img, dtype=np.uint8).copy()
    h, w, _ = arr.shape
    seed = (step_idx + 1) * 7919 + seed_num * 31
    # Tear 7 horizontal bands
    for b in range(7):
        y1 = ((seed + b * 173) % max(1, h - 90))
        bh = 24 + ((seed + b * 41) % 76)
        shift = (((seed + b * 97) % 72) - 36) * (2 if step_idx in (1, 2) else 1)
        arr[y1 : min(h, y1 + bh)] = np.roll(arr[y1 : min(h, y1 + bh)], shift, axis=1)

    # Chromatic split R left, B right
    split_px = 14 if step_idx in (1, 2) else 8
    out = arr.copy()
    out[:, :, 0] = np.roll(arr[:, :, 0], -split_px, axis=1)
    out[:, :, 2] = np.roll(arr[:, :, 2], split_px, axis=1)

    # Subtle CRT scanlines + flash boost on frames 1..2
    out[::3, :, :] = (out[::3, :, :].astype(np.float32) * 0.72).astype(np.uint8)
    if step_idx in (1, 2):
        out = np.clip(out.astype(np.int16) + 38, 0, 255).astype(np.uint8)
    return Image.fromarray(out)


def render_tv_static_outro_frame(
    last_rgb: Image.Image,
    out_t_sec: float,
    outro_dur_sec: float,
    frame_idx: int,
) -> Image.Image:
    """
    0.85s TV Static & CRT Power-Off Outro:
      - 0.00-0.15s: Glitch tear + chromatic split + white flash on last frame
      - 0.15-0.65s: Animated TV snow static + faint SMPTE color bars + CRT scanlines + sync bar
      - 0.65-0.85s: Classic CRT vertical crush -> glowing horizontal line -> center phosphor dot -> black
    """
    arr_last = np.asarray(last_rgb, dtype=np.uint8)
    h, w, _ = arr_last.shape

    # Phase 1: 0.00 - 0.15s Glitch Tear
    if out_t_sec < 0.15:
        step = min(4, int(out_t_sec / 0.032))
        glitched = apply_tv_glitch_transition_rgb(last_rgb, step_idx=step, seed_num=901)
        if out_t_sec > 0.10:
            g_arr = np.asarray(glitched, dtype=np.int16)
            g_arr = np.clip(g_arr + 95, 0, 255).astype(np.uint8)
            return Image.fromarray(g_arr)
        return glitched

    # Phase 2 helper: deterministic TV snow + SMPTE color bars + rolling sync bar
    rng = np.random.default_rng(seed=202600 + frame_idx * 97)
    small_h, small_w = max(90, h // 4), max(160, w // 4)
    snow_small = rng.integers(15, 240, size=(small_h, small_w), dtype=np.uint8)
    snow = cv2.resize(snow_small, (w, h), interpolation=cv2.INTER_NEAREST)
    snow_rgb = np.stack([snow, snow, snow], axis=-1).astype(np.float32)

    # Subtle SMPTE vertical color bars blended under static
    bar_colors = np.array(
        [
            [205, 205, 205],
            [215, 205, 25],
            [25, 205, 215],
            [35, 205, 45],
            [205, 35, 205],
            [210, 30, 35],
            [35, 55, 215],
        ],
        dtype=np.float32,
    )
    xs = np.minimum(6, (np.arange(w) * 7) // max(1, w))
    smpte = np.broadcast_to(bar_colors[xs][None, :, :], (h, w, 3))
    frame_f = snow_rgb * 0.72 + smpte * 0.28

    # Dark CRT scanlines every 3 rows + vertical vignette
    frame_f[::3] *= 0.58
    sync_y = int(((out_t_sec * 1.8) % 1.0) * h)
    frame_f[max(0, sync_y - 16) : min(h, sync_y + 16)] += 42.0

    # CRT vignette
    yy = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    vig = np.clip(1.0 - 0.34 * (xx * xx + yy * yy), 0.35, 1.0)[:, :, None]
    static_u8 = np.clip(frame_f * vig, 0, 255).astype(np.uint8)

    if out_t_sec < 0.65:
        return Image.fromarray(static_u8)

    # Phase 3: 0.65 - 0.85s CRT Power-Off Collapse
    p = max(0.0, min(1.0, (out_t_sec - 0.65) / max(0.05, outro_dur_sec - 0.65)))
    canvas = np.full((h, w, 3), (4, 5, 8), dtype=np.uint8)

    if p < 0.55:
        # Collapse height smoothly from 100% -> thin white horizontal beam
        u = p / 0.55
        band_h = max(4, int(round(h * ((1.0 - u) ** 2.4))))
        squashed = cv2.resize(static_u8, (w, band_h), interpolation=cv2.INTER_AREA)
        # Brighten scanline beam as electrons compress
        boost = int(145 * u)
        squashed = np.clip(squashed.astype(np.int16) + boost, 0, 255).astype(np.uint8)
        y0 = (h - band_h) // 2
        canvas[y0 : y0 + band_h] = squashed
    elif p < 0.88:
        # Collapse horizontal line down to blazing white phosphor dot
        u = (p - 0.55) / 0.33
        line_w = max(12, int(round(w * ((1.0 - u) ** 1.8))))
        line_h = max(4, int(round(8 * (1.0 - u * 0.4))))
        x0 = (w - line_w) // 2
        y0 = (h - line_h) // 2
        canvas[y0 : y0 + line_h, x0 : x0 + line_w] = (242, 248, 255)
    else:
        # Phosphor center dot fades out
        u = (p - 0.88) / 0.12
        val = int(round(250 * max(0.0, 1.0 - u)))
        if val > 6:
            cy, cx = h // 2, w // 2
            r_dot = max(2, int(round(6 * (1.0 - u))))
            canvas[cy - r_dot : cy + r_dot, cx - r_dot : cx + r_dot] = (val, val, min(255, int(val * 1.04)))

    return Image.fromarray(canvas)


def _read_wav_stereo_f32(wav_path: Path, sr: int = SAMPLE_RATE) -> np.ndarray:
    if not wav_path.is_file():
        return np.zeros((0, 2), dtype=np.float32)
    with wave.open(str(wav_path), "rb") as wf:
        ch = wf.getnchannels()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch == 1:
        arr = np.stack([arr, arr], axis=-1)
    else:
        arr = arr.reshape(-1, ch)[:, :2]
    return arr


def _load_audio_as_stereo_f32(audio_path: Path, tmp_dir: Path, sr: int = SAMPLE_RATE) -> np.ndarray:
    if not audio_path or not audio_path.is_file():
        return np.zeros((0, 2), dtype=np.float32)
    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                if wf.getframerate() == sr:
                    return _read_wav_stereo_f32(audio_path, sr=sr)
        except Exception:
            pass
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return np.zeros((0, 2), dtype=np.float32)
    h = hashlib.md5(str(audio_path).encode("utf-8")).hexdigest()[:8]
    conv_wav = tmp_dir / f"conv_{audio_path.stem}_{h}.wav"
    res = subprocess.run(
        [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(audio_path), "-ar", str(sr), "-ac", "2", str(conv_wav)],
        capture_output=True,
        timeout=20,
    )
    if res.returncode == 0 and conv_wav.is_file():
        return _read_wav_stereo_f32(conv_wav, sr=sr)
    return np.zeros((0, 2), dtype=np.float32)


def _resolve_sfx_wav_path(sfx_id: Optional[str], fallback: str = "whoosh_fast") -> Path:
    clean = Path(sfx_id or fallback).stem
    for cand in (
        SFX_DIR / f"{clean}.wav",
        SFX_DIR / f"{clean}.mp3",
        SFX_DIR / f"{fallback}.wav",
        SFX_DIR / "pop.wav",
    ):
        if cand.is_file():
            return cand
    return SFX_DIR / f"{fallback}.wav"


def build_master_audio_track(
    segments: List[TimelineSegment],
    total_dur_sec: float,
    settings: RenderSettings,
    work_dir: Path,
    out_wav: Path,
    tv_outro_start_sec: Optional[float] = None,
) -> None:
    """
    Mix normalized multi-voice TTS speech + Beat 0 Topic ding + per-card SFX + Reaction Cutaway SFX/audio
    + TV Glitch static + ducked BGM (auto-ducked to -30dB during Reaction Cutaways, cut cleanly at TV Outro!).
    """
    ensure_default_starter_assets()
    total_samples = max(SAMPLE_RATE, int(math.ceil(total_dur_sec * SAMPLE_RATE)))
    mix = np.zeros((total_samples, 2), dtype=np.float64)
    duck_windows: List[Tuple[float, float]] = []

    # 1. Place speech stems precisely at each segment's speech_start_sec
    for seg in segments:
        pcm = _read_wav_stereo_f32(seg.wav_path, sr=SAMPLE_RATE)
        if len(pcm) == 0:
            continue
        start_idx = int(round(seg.speech_start_sec * SAMPLE_RATE))
        end_idx = min(total_samples, start_idx + len(pcm))
        span = end_idx - start_idx
        if span > 0:
            mix[start_idx:end_idx] += pcm[:span] * 0.92

    # 2. Place SFX stems: Topic Hook ding, card transitions, sticker pops, reaction memes, TV glitch & outro
    if settings.sfxEnabled:
        sfx_cache: Dict[str, np.ndarray] = {}

        def _get_sfx(sfx_id: str, fallback: str = "whoosh_fast") -> np.ndarray:
            if sfx_id not in sfx_cache:
                p = _resolve_sfx_wav_path(sfx_id, fallback=fallback)
                sfx_cache[sfx_id] = _load_audio_as_stereo_f32(p, work_dir)
            return sfx_cache[sfx_id]

        boing_pcm = _get_sfx("boing_comic", fallback="boing")
        glitch_short_pcm = _get_sfx("tv_static_short", fallback="whoosh")

        for idx, seg in enumerate(segments):
            if seg.has_topic_hook:
                ding_pcm = _get_sfx("alert_ding", fallback="pop")
                if len(ding_pcm) > 0:
                    s_i = int(round(seg.start_sec * SAMPLE_RATE))
                    e_i = min(total_samples, s_i + len(ding_pcm))
                    if e_i > s_i:
                        mix[s_i:e_i] += ding_pcm[: e_i - s_i] * 0.36

            sp_idx = int(round(seg.speech_start_sec * SAMPLE_RATE))
            default_sfx = "pop_bright" if idx == 0 else "swish_card"
            card_sfx_id = getattr(seg.item, "sfxTransitionId", None) or default_sfx
            card_sfx = _get_sfx(card_sfx_id, fallback="whoosh")
            if len(card_sfx) > 0:
                e_i = min(total_samples, sp_idx + len(card_sfx))
                if e_i > sp_idx:
                    mix[sp_idx:e_i] += card_sfx[: e_i - sp_idx] * 0.34

            if settings.showSticker and len(boing_pcm) > 0 and seg.stickers:
                b_idx = min(total_samples - 1, sp_idx + int(0.08 * SAMPLE_RATE))
                e_b = min(total_samples, b_idx + len(boing_pcm))
                if e_b > b_idx:
                    mix[b_idx:e_b] += boing_pcm[: e_b - b_idx] * 0.22

            # TV Glitch short static right before entering next card (when not preceded by reaction)
            if (
                idx > 0
                and getattr(settings, "transitionStyle", "tv_glitch_flash") == "tv_glitch_flash"
                and len(glitch_short_pcm) > 0
            ):
                g_start = max(0, sp_idx - int(0.14 * SAMPLE_RATE))
                g_end = min(total_samples, g_start + len(glitch_short_pcm))
                if g_end > g_start:
                    mix[g_start:g_end] += glitch_short_pcm[: g_end - g_start] * 0.30

            # Reaction Cutaway Audio / Comedy SFX + Ducking window
            if seg.reaction is not None:
                rc = seg.reaction
                duck_windows.append((rc.start_sec, rc.end_sec))
                r_start_i = int(round(rc.start_sec * SAMPLE_RATE))
                r_max_samples = int(round(rc.duration_sec * SAMPLE_RATE))
                used_clip_audio = False
                if rc.asset_type == "video" and rc.asset_path and rc.use_asset_audio:
                    clip_pcm = _load_audio_as_stereo_f32(rc.asset_path, work_dir)
                    if len(clip_pcm) > int(0.08 * SAMPLE_RATE) and float(np.max(np.abs(clip_pcm))) > 0.015:
                        clip_slice = clip_pcm[:r_max_samples]
                        e_r = min(total_samples, r_start_i + len(clip_slice))
                        if e_r > r_start_i:
                            mix[r_start_i:e_r] += clip_slice[: e_r - r_start_i] * 0.72
                            used_clip_audio = True
                if not used_clip_audio:
                    r_sfx = _get_sfx(rc.sfx_id or "vine_boom", fallback="pop_bright")
                    if len(r_sfx) > 0:
                        e_r = min(total_samples, r_start_i + min(len(r_sfx), r_max_samples))
                        if e_r > r_start_i:
                            mix[r_start_i:e_r] += r_sfx[: e_r - r_start_i] * 0.58

        # TV Static Outro SFX
        if tv_outro_start_sec is not None:
            outro_sfx = _get_sfx("tv_static_outro", fallback="tv_static_short")
            if len(outro_sfx) > 0:
                o_i = int(round(tv_outro_start_sec * SAMPLE_RATE))
                e_o = min(total_samples, o_i + len(outro_sfx))
                if e_o > o_i:
                    mix[o_i:e_o] += outro_sfx[: e_o - o_i] * 0.52

    # 3. Mix BGM bed with per-sample envelope:
    #    - normal `bgmVolumeDb` (default -22dB)
    #    - auto-ducked down to -30dB during Reaction Cutaways!
    #    - smoothly cut off right as TV Static Outro starts!
    if settings.bgmId and settings.bgmId != "none":
        bgm_file: Optional[Path] = None
        for cand in sorted(BGM_DIR.iterdir()):
            if cand.is_file() and (cand.stem == settings.bgmId or cand.name == settings.bgmId):
                bgm_file = cand
                break
        if bgm_file and bgm_file.is_file():
            bgm_pcm = _load_audio_as_stereo_f32(bgm_file, work_dir)
            if len(bgm_pcm) > 0:
                reps = int(math.ceil(total_samples / float(len(bgm_pcm)))) + 1
                looped = np.tile(bgm_pcm, (reps, 1))[:total_samples].astype(np.float64)
                base_gain = float(10.0 ** (float(settings.bgmVolumeDb) / 20.0))
                duck_target = min(base_gain * 0.32, float(10.0 ** (-30.0 / 20.0)))

                env = np.full(total_samples, base_gain, dtype=np.float64)
                # 0.5s fade in
                fi_n = min(total_samples // 2, int(0.5 * SAMPLE_RATE))
                if fi_n > 0:
                    env[:fi_n] *= np.linspace(0.0, 1.0, fi_n)

                # Duck cleanly to <= -30dB on every reaction cutaway window
                ramp_n = int(0.08 * SAMPLE_RATE)
                for w_start, w_end in duck_windows:
                    s_i = max(0, int(round(w_start * SAMPLE_RATE)))
                    e_i = min(total_samples, int(round(w_end * SAMPLE_RATE)))
                    if e_i > s_i:
                        env[s_i:e_i] = np.minimum(env[s_i:e_i], duck_target)
                        if s_i - ramp_n >= 0 and ramp_n > 0:
                            env[s_i - ramp_n : s_i] = np.minimum(
                                env[s_i - ramp_n : s_i], np.linspace(base_gain, duck_target, ramp_n)
                            )
                        if e_i + ramp_n <= total_samples and ramp_n > 0:
                            env[e_i : e_i + ramp_n] = np.minimum(
                                env[e_i : e_i + ramp_n], np.linspace(duck_target, base_gain, ramp_n)
                            )

                # Stop BGM cleanly when TV Static Outro starts (or 1.0s tail fade otherwise)
                if tv_outro_start_sec is not None:
                    cut_i = max(0, min(total_samples, int(round(tv_outro_start_sec * SAMPLE_RATE))))
                    cut_ramp = min(cut_i, int(0.05 * SAMPLE_RATE))
                    if cut_ramp > 0:
                        env[cut_i - cut_ramp : cut_i] *= np.linspace(1.0, 0.0, cut_ramp)
                    env[cut_i:] = 0.0
                else:
                    fo_n = min(total_samples // 2, int(1.0 * SAMPLE_RATE))
                    if fo_n > 0:
                        env[-fo_n:] *= np.linspace(1.0, 0.0, fo_n)

                looped *= env[:, None]
                mix += looped

    # Soft limiter preventing peaks >= -1.0 dBFS (0.89)
    peak = float(np.max(np.abs(mix))) if len(mix) else 0.0
    if peak > 0.89:
        mix *= 0.89 / peak

    pcm16 = (np.clip(mix, -0.95, 0.95) * 32767.0).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm16.tobytes())


def render_threads_video(
    post: ThreadsPostData,
    synthesized_items: List[Tuple[ThreadsItem, Path, int]],
    settings: RenderSettings,
    job_id: str,
    work_dir: Path,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Tuple[Path, float]:
    """
    Assemble timeline strictly from real TTS durations + Topic Hook + Reaction Cutaways + TV Static Outro,
    render 1920x1080 (16:9) or 1080x1920 (9:16) @ 30fps frames, and mux into H.264/AAC MP4.
    """
    ensure_threads_directories()
    ensure_default_starter_assets()
    work_dir.mkdir(parents=True, exist_ok=True)

    aspect_ratio = getattr(settings, "aspectRatio", "16:9") or "16:9"
    hide_thread_id = bool(getattr(settings, "hideThreadId", True))
    enable_topic_hook = bool(getattr(settings, "enableTopicHook", True))
    enable_tv_outro = bool(getattr(settings, "enableTvStaticOutro", True))
    enable_reactions = bool(getattr(settings, "enableReactionPunchlines", True))
    transition_style = getattr(settings, "transitionStyle", "tv_glitch_flash") or "tv_glitch_flash"

    layout = get_frame_layout(aspect_ratio)
    fw, fh = layout.frame_w, layout.frame_h
    safe_rect = (layout.safe_left, layout.safe_top, layout.safe_right, layout.safe_bottom)
    card_w = layout.card_w
    shadow_pad = 24

    pinned_op_img = render_pinned_op_header(
        post.op,
        theme=settings.theme,
        width=card_w,
        size_mode=getattr(settings, "opCardSize", "large"),
        hide_thread_id=hide_thread_id,
        aspect_ratio=aspect_ratio,
    )
    pinned_x = layout.safe_left + ((layout.safe_right - layout.safe_left) - (pinned_op_img.width if pinned_op_img else card_w)) // 2
    pinned_y = layout.safe_top + (4 if layout.aspect_ratio == "16:9" else 6)
    pinned_rect = (
        (pinned_x, pinned_y, pinned_x + pinned_op_img.width, pinned_y + pinned_op_img.height)
        if pinned_op_img is not None
        else None
    )
    sub_y = layout.safe_bottom - (88 if layout.aspect_ratio == "16:9" else 96)
    subtitle_rect = (layout.safe_left + 180, sub_y - 6, layout.safe_right - 180, sub_y + 82)

    topic_title = (getattr(post, "topicTitle", None) or "").strip() or post.op.displayText[:72]
    topic_card_img: Optional[Image.Image] = (
        render_topic_hook_card(topic_title, width=1040 if aspect_ratio == "16:9" else 880, theme=settings.theme)
        if enable_topic_hook and topic_title
        else None
    )

    segments: List[TimelineSegment] = []
    cursor_sec = 0.0
    box_w = 780 if aspect_ratio == "16:9" else 760
    box_h = 520 if aspect_ratio == "16:9" else 560

    for idx, (item, wav_path, dur_ms) in enumerate(synthesized_items):
        dur_sec = max(0.8, float(dur_ms) / 1000.0)
        has_hook = idx == 0 and topic_card_img is not None
        hook_dur = TOPIC_HOOK_SEC if has_hook else 0.0
        speech_start = cursor_sec + hook_dur
        speech_end = speech_start + dur_sec

        # Optional Reaction Meme Cutaway after comment TTS finishes
        prepared_react: Optional[PreparedReactionCutaway] = None
        rp = getattr(item, "reactionPunchline", None)
        if enable_reactions and idx > 0 and rp is not None and rp.enabled:
            r_path: Optional[Path] = Path(rp.assetPath) if rp.assetPath else None
            if (not r_path or not r_path.is_file()) and rp.assetId and "/" in rp.assetId:
                emo_part, fn_part = rp.assetId.split("/", 1)
                cand_r = REACTIONS_DIR / Path(emo_part).name / Path(fn_part).name
                if cand_r.is_file():
                    r_path = cand_r
            if not r_path or not r_path.is_file():
                found = resolve_reaction_for_emotion(rp.emotion or item.emotion or "laugh", index=idx)
                if found and found.filePath:
                    r_path = Path(found.filePath)
            if r_path and r_path.is_file():
                ext = r_path.suffix.lower()
                is_vid = ext in {".mp4", ".mov", ".webm", ".m4v"}
                raw_dur = float(getattr(rp, "durationSec", 1.8) or 1.8)
                if is_vid:
                    clip_d = _probe_video_duration_sec(r_path)
                    r_dur = max(1.2, min(2.8, clip_d))
                else:
                    r_dur = max(1.2, min(2.8, raw_dur))
                r_start = speech_end + 0.10
                r_end = r_start + r_dur
                img_frames = [] if is_vid else _load_reaction_image_frames(r_path, box_w=box_w, box_h=box_h)
                if is_vid or img_frames:
                    prepared_react = PreparedReactionCutaway(
                        start_sec=r_start,
                        end_sec=r_end,
                        duration_sec=r_dur,
                        emotion=rp.emotion or item.emotion or "laugh",
                        sfx_id=rp.sfxId or "vine_boom",
                        asset_path=r_path,
                        asset_type="video" if is_vid else "image",
                        use_asset_audio=bool(getattr(rp, "useAssetAudio", True)),
                        frames=img_frames,
                    )

        if prepared_react is not None:
            seg_end = prepared_react.end_sec + 0.18
        else:
            seg_end = speech_end + CARD_GAP_SEC

        card_img = render_threads_card_rgba(
            item,
            theme=settings.theme,
            card_width=card_w,
            hide_thread_id=hide_thread_id,
            aspect_ratio=aspect_ratio,
        )

        avail_top = (
            (pinned_rect[3] + (24 if aspect_ratio == "16:9" else 28))
            if (idx > 0 and pinned_rect is not None)
            else (layout.safe_top + (28 if aspect_ratio == "16:9" else 20))
        )
        avail_bot = layout.safe_bottom - (104 if settings.showSubtitles else 20)
        cy = (avail_top + avail_bot) // 2
        card_y = max(avail_top - 4, min(avail_bot - card_img.height + 12, cy - card_img.height // 2))
        card_x = layout.safe_left + ((layout.safe_right - layout.safe_left) - card_img.width) // 2

        card_inner_rect = (
            card_x + shadow_pad,
            card_y + shadow_pad,
            card_x + card_img.width - shadow_pad,
            card_y + card_img.height - shadow_pad,
        )

        obstacles: List[Tuple[int, int, int, int]] = [card_inner_rect]
        if idx > 0 and pinned_rect is not None:
            obstacles.append(pinned_rect)
        if settings.showSubtitles:
            obstacles.append(subtitle_rect)

        prepared_stickers: List[PreparedSticker] = []
        if settings.showSticker:
            placements: List[StickerPlacement] = list(item.stickers or [])[:2]
            if not placements:
                placements = [
                    StickerPlacement(
                        stickerId=item.stickerId,
                        stickerPath=item.stickerPath,
                        stickerUrl=item.stickerUrl,
                        wiggleStyle=item.wiggleStyle,
                        zone="auto_free_space",
                    )
                ]
            # Beat 0 on 16:9 automatically shows 2 large wing stickers framing the OP Card
            if idx == 0 and aspect_ratio == "16:9" and len(placements) == 1:
                placements.append(
                    StickerPlacement(
                        stickerId=placements[0].stickerId,
                        stickerPath=placements[0].stickerPath,
                        stickerUrl=placements[0].stickerUrl,
                        wiggleStyle="bounce_hop",
                        zone="mid_left_free",
                        scale=max(1.05, float(placements[0].scale or 1.0)),
                        flipX=True,
                    )
                )

            base_sticker_px = 235 if aspect_ratio == "16:9" else 205
            for p_idx, pl in enumerate(placements):
                st_path = pl.stickerPath
                if (not st_path or not Path(st_path).is_file()) and pl.stickerId and "/" in pl.stickerId:
                    from .paths import STICKERS_DIR
                    emo, fn = pl.stickerId.split("/", 1)
                    cand = STICKERS_DIR / Path(emo).name / Path(fn).name
                    if cand.is_file():
                        st_path = str(cand)
                if not st_path or not Path(st_path).is_file():
                    resolved = resolve_sticker_for_emotion(item.emotion, idx + p_idx)
                    if resolved:
                        st_path = resolved["path"]
                if not st_path:
                    continue

                base_target = max(108, min(330, int(round(base_sticker_px * float(pl.scale or 1.0)))))
                st_frames = load_sticker_frames(st_path, target_size=base_target, apply_outline=True)
                if not st_frames:
                    continue
                sw, sh = st_frames[0].size
                cx, cy_st = resolve_sticker_center_in_free_space(
                    zone=pl.zone,
                    sticker_w=sw,
                    sticker_h=sh,
                    safe_rect=safe_rect,
                    card_rect=card_inner_rect,
                    obstacle_rects=obstacles,
                    custom_x_norm=pl.xNorm,
                    custom_y_norm=pl.yNorm,
                    beat_idx=idx + p_idx,
                    aspect_ratio=aspect_ratio,
                    frame_w=fw,
                    frame_h=fh,
                )
                obstacles.append((cx - sw // 2, cy_st - sh // 2, cx + sw // 2, cy_st + sh // 2))
                prepared_stickers.append(
                    PreparedSticker(frames=st_frames, placement=pl, center_x=cx, center_y=cy_st)
                )

        segments.append(
            TimelineSegment(
                index=idx,
                item=item,
                wav_path=wav_path,
                start_sec=cursor_sec,
                speech_start_sec=speech_start,
                audio_dur_sec=dur_sec,
                speech_end_sec=speech_end,
                end_sec=seg_end,
                has_topic_hook=has_hook,
                card_img=card_img,
                card_x=card_x,
                card_y=card_y,
                card_inner_rect=card_inner_rect,
                stickers=prepared_stickers,
                reaction=prepared_react,
            )
        )
        cursor_sec = seg_end

    tv_outro_start = cursor_sec if enable_tv_outro else None
    total_dur_sec = cursor_sec + (TV_OUTRO_SEC if enable_tv_outro else END_TAIL_SEC)
    total_frames = max(FPS, int(math.ceil(total_dur_sec * FPS)))

    if progress_cb:
        progress_cb(62, "Đang trộn SFX meme, TV Static và nhạc nền...")

    master_wav = work_dir / f"master_{job_id}.wav"
    build_master_audio_track(
        segments=segments,
        total_dur_sec=total_dur_sec,
        settings=settings,
        work_dir=work_dir,
        out_wav=master_wav,
        tv_outro_start_sec=tv_outro_start,
    )

    bg_provider = BackgroundProvider(
        post=post,
        settings=settings,
        job_id=job_id,
        total_dur_sec=total_dur_sec,
        frame_w=fw,
        frame_h=fh,
    )

    out_mp4 = STATIC_DIR / f"threads_{job_id}.mp4"
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        bg_provider.close()
        raise RuntimeError("FFmpeg không tìm thấy trong PATH hệ thống.")

    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-s",
        f"{fw}x{fh}",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-i",
        str(master_wav),
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "19",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    seg_idx = 0
    last_sub_key: Optional[Tuple[int, int]] = None
    cached_sub_pill: Optional[Image.Image] = None
    react_caps: Dict[str, cv2.VideoCapture] = {}
    last_content_rgb = Image.new("RGB", (fw, fh), (18, 18, 22))
    sub_max_w = 1080 if aspect_ratio == "16:9" else 840
    sub_font_sz = 42 if aspect_ratio == "16:9" else 38

    try:
        for f_idx in range(total_frames):
            t_sec = f_idx / float(FPS)

            # TV Static / CRT Power-Off Outro
            if tv_outro_start is not None and t_sec >= tv_outro_start:
                outro_frame = render_tv_static_outro_frame(
                    last_content_rgb,
                    out_t_sec=t_sec - tv_outro_start,
                    outro_dur_sec=TV_OUTRO_SEC,
                    frame_idx=f_idx,
                )
                assert proc.stdin is not None
                proc.stdin.write(outro_frame.tobytes())
                continue

            while seg_idx + 1 < len(segments) and t_sec >= segments[seg_idx].end_sec:
                seg_idx += 1
            seg = segments[seg_idx]

            bg_rgb = bg_provider.get_frame(t_sec)
            frame = bg_rgb.convert("RGBA")

            # Beat 0 Opening Topic Hook (0.00s - 0.90s)
            if seg.has_topic_hook and topic_card_img is not None and t_sec < seg.speech_start_sec:
                t_hook = max(0.0, t_sec - seg.start_sec)
                pop_t = min(1.0, t_hook / 0.22)
                s_h = 0.86 + 0.14 * math.sin(pop_t * math.pi * 0.5) if pop_t < 1.0 else 1.0
                tw = max(32, int(round(topic_card_img.width * s_h)))
                th = max(32, int(round(topic_card_img.height * s_h)))
                t_scaled = topic_card_img.resize((tw, th), Image.Resampling.BILINEAR) if s_h < 0.999 else topic_card_img
                tx = (fw - t_scaled.width) // 2
                ty = (fh - t_scaled.height) // 2
                frame.paste(t_scaled, (tx, ty), t_scaled)

            # Reaction Meme Cutaway window after comment TTS
            elif seg.reaction is not None and seg.reaction.start_sec <= t_sec < seg.reaction.end_sec:
                _render_reaction_cutaway_frame(
                    frame_rgba=frame,
                    rc=seg.reaction,
                    t_react=t_sec - seg.reaction.start_sec,
                    video_caps=react_caps,
                    layout=layout,
                )

            # Standard Threads Card + Pinned OP + Wing Stickers + Subtitles (ZERO connector lines!)
            else:
                t_card = max(0.0, t_sec - seg.speech_start_sec)
                card_win_dur = max(0.2, (seg.reaction.start_sec if seg.reaction else seg.end_sec) - seg.speech_start_sec)

                # Draw Pinned OP Card above Comment Card (ZERO connector lines between them!)
                if seg.index > 0 and pinned_op_img is not None and pinned_rect is not None:
                    frame.paste(pinned_op_img, (pinned_rect[0], pinned_rect[1]), pinned_op_img)

                pop_t = min(1.0, t_card / 0.24)
                if pop_t < 1.0:
                    s = 0.88 + 0.14 * math.sin(pop_t * math.pi * 0.65) / math.sin(math.pi * 0.65)
                    if pop_t > 0.7:
                        s = 1.02 - 0.02 * ((pop_t - 0.7) / 0.3)
                    cw = max(16, int(round(seg.card_img.width * s)))
                    ch = max(16, int(round(seg.card_img.height * s)))
                    scaled_card = seg.card_img.resize((cw, ch), Image.Resampling.BILINEAR)
                    y_shift = int(round((1.0 - pop_t) * 24.0))
                    dx_c = (seg.card_img.width - cw) // 2
                    dy_c = (seg.card_img.height - ch) // 2 + y_shift
                    frame.paste(scaled_card, (seg.card_x + dx_c, seg.card_y + dy_c), scaled_card)
                else:
                    frame.paste(seg.card_img, (seg.card_x, seg.card_y), seg.card_img)

                if settings.showSubtitles:
                    local_ms = int(round(t_card * 1000.0))
                    active_w = 0
                    for wi, wt in enumerate(seg.item.wordTimings):
                        if local_ms >= wt.startMs:
                            active_w = wi
                    key = (seg.index, active_w)
                    if key != last_sub_key:
                        cached_sub_pill = render_karaoke_subtitle_pill(
                            seg.item, local_ms, max_width=sub_max_w, font_size_base=sub_font_sz
                        )
                        last_sub_key = key
                    if cached_sub_pill is not None:
                        sx = layout.safe_left + ((layout.safe_right - layout.safe_left) - cached_sub_pill.width) // 2
                        frame.paste(cached_sub_pill, (sx, sub_y), cached_sub_pill)

                if settings.showSticker and seg.stickers:
                    for p_st in seg.stickers:
                        st_img = p_st.frames[(f_idx // 2) % len(p_st.frames)]
                        dx, dy, ang, sx_s, sy_s = _compute_wiggle_transform(
                            p_st.placement.wiggleStyle, t_local=t_card, seg_dur=card_win_dur
                        )
                        _paste_transformed_sticker(
                            frame,
                            st_img,
                            center_x=int(round(p_st.center_x + dx)),
                            center_y=int(round(p_st.center_y + dy)),
                            angle_deg=ang + float(p_st.placement.rotationBaseDeg or 0.0),
                            scale_x=sx_s,
                            scale_y=sy_s,
                            flip_x=bool(p_st.placement.flipX),
                            safe_rect=safe_rect,
                        )

            rgb_frame = frame.convert("RGB")

            # Brief TV Glitch Flash transition across first frames of new beat (`seg.index > 0`)
            if transition_style == "tv_glitch_flash" and seg.index > 0:
                f_since_seg = int(round((t_sec - seg.start_sec) * FPS))
                if 0 <= f_since_seg < TV_GLITCH_FRAMES:
                    rgb_frame = apply_tv_glitch_transition_rgb(rgb_frame, step_idx=f_since_seg, seed_num=seg.index)

            last_content_rgb = rgb_frame
            assert proc.stdin is not None
            proc.stdin.write(rgb_frame.tobytes())

            if progress_cb and (f_idx % 45 == 0 or f_idx == total_frames - 1):
                pct = 66 + int(round((f_idx + 1) / float(total_frames) * 32))
                progress_cb(min(98, pct), f"Đang xuất khung hình {f_idx + 1}/{total_frames}...")

        if proc.stdin:
            proc.stdin.close()
        stderr_bytes = proc.stderr.read() if proc.stderr else b""
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg encode failed ({ret}): {stderr_bytes.decode('utf-8', errors='ignore')}")
    finally:
        bg_provider.close()
        for cap in react_caps.values():
            cap.release()
        if proc.poll() is None:
            proc.kill()

    if not out_mp4.is_file() or out_mp4.stat().st_size < 1024:
        raise RuntimeError("Video MP4 xuất ra không hợp lệ hoặc bị trống.")

    return out_mp4, round(total_dur_sec, 2)
