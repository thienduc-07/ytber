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
import logging
import math
import re
import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .audio_postprocess import verify_audio_audible
from .backgrounds_manager import ensure_minecraft_starter_background
from .fonts import (
    get_font,
    pick_card_body_font_size,
    sanitize_display_text_for_ttf,
    wrap_text_lines,
)
from .paths import BACKGROUNDS_DIR, BGM_DIR, REACTIONS_DIR, SFX_DIR, STATIC_DIR, ensure_threads_directories
from .reactions_manager import resolve_reaction_for_emotion, resolve_real_reaction_for_emotion
from .schemas import RenderSettings, StickerPlacement, ThreadsItem, ThreadsPostData, WatermarkConfig
from .stickers_manager import ensure_default_starter_assets, load_sticker_frames, resolve_sticker_for_emotion
from .watermark_config import load_watermark_config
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

CARD_GAP_SEC = 0.16
TOPIC_HOOK_SEC = 0.85
TV_GLITCH_FRAMES = 5
TV_OUTRO_SEC = 0.65
PUNCH_OUTRO_SEC = 0.25
END_TAIL_SEC = 0.30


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


def get_frame_layout(aspect_ratio: str = "9:16") -> FrameLayout:
    if aspect_ratio == "16:9":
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
    # Default V4 YouTube Shorts / TikTok / Reels 9:16 layout (1080x1920, Pinned OP ~ y=190, ~920px wide card)
    return FrameLayout(
        aspect_ratio="9:16",
        frame_w=1080,
        frame_h=1920,
        safe_left=44,
        safe_top=188,
        safe_right=1036,
        safe_bottom=1530,
        card_w=920,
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
    meme_style: str = "kinetic_slam"
    placement: str = "below_card"  # below_card | top_right_corner | fullscreen_cutaway
    chroma_key_green: bool = False
    sfx_only: bool = False


@dataclass
class PreparedMemePair:
    mode: str  # single | setup_payoff | dual_corner
    preset_id: Optional[str]
    setup_start_sec: float
    payoff_start_sec: float
    payoff_end_sec: float
    primary: Optional[PreparedReactionCutaway] = None
    secondary: Optional[PreparedReactionCutaway] = None
    sfx_id: str = "laugh_burst.wav"
    sfx_only: bool = False


@dataclass
class PreparedAttachedMedia:
    reveal_mode: str  # after_text | with_text
    start_sec: float
    end_sec: float
    duration_sec: float
    sfx_id: str
    cards: List[Image.Image]  # Pre-rendered rounded 22px + 3px white border + drop shadow RGBA cards (contain, 100% aspect ratio)
    is_image_only: bool = False
    phase2_card_y: Optional[int] = None


def compute_reaction_window(speech_end_sec: float, raw_dur_sec: float = 1.7) -> Tuple[float, float]:
    """Enforce strict post-speech meme timing: starts ONLY AFTER comment TTS ends (+0.08s)."""
    dur = max(1.0, min(2.8, float(raw_dur_sec or 1.6)))
    r_start = float(speech_end_sec) + 0.08
    return r_start, r_start + dur


def split_punchline_reveal_text(display_text: str) -> Optional[Tuple[str, str]]:
    """Split joke/question text into `(setup, punchline)` using `||`, newline after `?`, or `?` boundary."""
    txt = (display_text or "").strip()
    if not txt:
        return None
    if "||" in txt:
        parts = [p.strip() for p in txt.split("||", 1)]
        if parts[0] and parts[1]:
            return parts[0], parts[1]
    if "\n" in txt:
        lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
        if len(lines) >= 2:
            return "\n".join(lines[:-1]), lines[-1]
    if "?" in txt:
        q_idx = txt.find("?")
        setup = txt[: q_idx + 1].strip()
        punch = txt[q_idx + 1 :].strip(" \n-–—:")
        if setup and punch and len(punch) >= 2:
            return setup, punch
    return None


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
    meme_pair: Optional[PreparedMemePair] = None
    attached_media: Optional[PreparedAttachedMedia] = None
    setup_card_img: Optional[Image.Image] = None
    reveal_sec: Optional[float] = None
    stacked_prev_card: Optional[Image.Image] = None
    stacked_prev_x: int = 0
    stacked_prev_y: int = 0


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
    badge_bg = (45, 48, 86, 255) if is_dark else (224, 231, 255, 255)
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
        op_pill_bg = (74, 52, 22, 255) if (is_op and is_dark) else (254, 243, 199, 255) if is_op else badge_bg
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
    pill_bg = (74, 52, 22, 255) if is_dark else (254, 243, 199, 255)
    d.rounded_rectangle([col_x, pad_y, col_x + pw, pad_y + 28], radius=9, fill=pill_bg)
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
                # Keep Minecraft gameplay shader colors vibrant on both 16:9 (18% scrim) and 9:16 (20% scrim)
                scrim = 0.82 if self.is_landscape else 0.80
                rgb_arr = cv2.convertScaleAbs(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB), alpha=scrim)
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
        return Image.fromarray(cv2.resize(small, (fw, fh), interpolation=cv2.INTER_LINEAR))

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


def _draw_comic_starburst_layer(
    fw: int,
    fh: int,
    t_react: float,
    emotion: str,
) -> Image.Image:
    """Fast vector comic impact rays rotating behind meme card for viral kinetic punch."""
    colors = {
        "laugh": (250, 204, 21),
        "shock": (56, 189, 248),
        "angry": (244, 63, 94),
        "slap": (251, 146, 60),
        "cry": (129, 140, 248),
        "disgust": (163, 230, 53),
        "plot_twist": (192, 132, 252),
    }
    rgb = colors.get(emotion, (250, 204, 21))
    # Draw on half-res then upscale bilinearly for super-fast M3 render speed
    sw, sh = max(160, fw // 3), max(160, fh // 3)
    cx, cy = sw // 2, sh // 2
    rad = int(math.hypot(sw, sh) * 0.62)
    layer = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    spin = t_react * 0.85
    n_rays = 14
    for i in range(n_rays):
        a1 = spin + (i * 2.0 * math.pi / n_rays)
        a2 = a1 + (math.pi / n_rays) * 0.58
        pts = [
            (cx, cy),
            (cx + rad * math.cos(a1), cy + rad * math.sin(a1)),
            (cx + rad * math.cos(a2), cy + rad * math.sin(a2)),
        ]
        d.polygon(pts, fill=rgb + (72,))
    return layer.resize((fw, fh), Image.Resampling.BILINEAR)


def _apply_impact_chromatic_and_flash(
    img_rgba: Image.Image,
    split_px: int = 10,
    flash_boost: int = 0,
    scanlines: bool = False,
) -> Image.Image:
    arr = np.asarray(img_rgba, dtype=np.uint8).copy()
    if split_px > 0:
        r_ch = np.roll(arr[:, :, 0], -split_px, axis=1)
        b_ch = np.roll(arr[:, :, 2], split_px, axis=1)
        arr[:, :, 0] = r_ch
        arr[:, :, 2] = b_ch
    if scanlines:
        arr[::3, :, :3] = (arr[::3, :, :3].astype(np.float32) * 0.72).astype(np.uint8)
    if flash_boost > 0:
        arr[:, :, :3] = np.clip(arr[:, :, :3].astype(np.int16) + flash_boost, 0, 255).astype(np.uint8)
    return Image.fromarray(arr)


def render_kinetic_meme_cutaway_frame(
    frame_rgba: Image.Image,
    rc: PreparedReactionCutaway,
    t_react: float,
    video_caps: Dict[str, cv2.VideoCapture],
    layout: FrameLayout,
) -> None:
    """
    V4 Kinetic Viral Cutaway Engine (post-speech ONLY):
      - Blurs & dims (55%) the paused comment card layer behind the meme.
      - Entry (0.00-0.22s): Elastic Slam-In / Spring Whip-Zoom + decaying screen shake (16->0px)
        + 2-frame white impact flash + RGB chromatic burst.
      - Body (0.22s..end-0.12s):
          * Video meme: ~86% frame width on 9:16, 28px rounded neon border + drop shadow.
          * Static image meme: Dynamic Punch Zoom (1.0x -> 1.16x) + emotion micro-shake/tilt
            + rotating comic starburst rays + pulsing glow border (NEVER static!).
      - Exit (last 0.12s): Snappy whip-out / scale drop into next card.
    """
    fw, fh = layout.frame_w, layout.frame_h
    box_w = 820 if layout.aspect_ratio == "16:9" else 928
    box_h = 540 if layout.aspect_ratio == "16:9" else 620

    # 1. Subtle fast blur + 55% dark scrim over paused comment background
    small_bg = frame_rgba.resize((max(64, fw // 4), max(64, fh // 4)), Image.Resampling.BILINEAR)
    blurred_bg = small_bg.filter(ImageFilter.GaussianBlur(radius=3)).resize((fw, fh), Image.Resampling.BILINEAR)
    frame_rgba.paste(blurred_bg, (0, 0))
    frame_rgba.alpha_composite(Image.new("RGBA", (fw, fh), (4, 6, 12, 142)))

    style = rc.meme_style or "kinetic_slam"
    if style == "auto":
        style = "kinetic_slam"
    dur = max(0.6, rc.duration_sec)
    is_static = rc.asset_type != "video"

    # Rotating comic starburst rays behind static images or `comic_burst` style
    if is_static or style == "comic_burst":
        burst_layer = _draw_comic_starburst_layer(fw, fh, t_react=t_react, emotion=rc.emotion)
        frame_rgba.alpha_composite(burst_layer)

    # Pulse glow border color
    pulse = 0.5 + 0.5 * math.sin(t_react * 14.0)
    border_col = (
        int(round(240 + 15 * pulse)),
        int(round(190 + 55 * pulse)),
        int(round(35 + 185 * (1.0 - pulse))),
        255,
    )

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
                meme_img = Image.new("RGBA", (box_w, box_h), (14, 16, 24, 248))
                meme_img.paste(fitted, ((box_w - fitted.width) // 2, (box_h - fitted.height) // 2), fitted)
                d = ImageDraw.Draw(meme_img)
                d.rounded_rectangle([3, 3, box_w - 4, box_h - 4], radius=28, outline=border_col, width=7)

    if meme_img is None and rc.frames:
        f_idx = int(round(t_react * 14.0)) % len(rc.frames)
        meme_img = rc.frames[f_idx].copy()
        d = ImageDraw.Draw(meme_img)
        d.rounded_rectangle([3, 3, meme_img.width - 4, meme_img.height - 4], radius=28, outline=border_col, width=7)

    if meme_img is None:
        return

    # 2. Compute Kinetic Entry (0..0.22s), Body (0.22..dur-0.12s), Exit (last 0.12s)
    scale = 1.0
    angle_deg = 0.0
    shake_x = 0
    shake_y = 0
    exit_dx = 0

    entry_dur = 0.22
    exit_dur = 0.12
    t_rem = max(0.0, dur - t_react)

    if t_react < entry_dur:
        u = t_react / entry_dur
        if style == "kinetic_slam":
            # Elastic Slam-In from 1.38x -> overshoot 0.96x -> 1.0x
            scale = 1.0 + 0.38 * ((1.0 - u) ** 2.2) - 0.06 * math.sin(u * math.pi)
        elif style == "zoom_shake":
            # Spring Whip-Zoom 0.35x -> 1.12x -> 1.0x
            scale = 0.35 + 0.77 * math.sin(u * math.pi * 0.65) / math.sin(math.pi * 0.65)
            if u > 0.68:
                scale = 1.12 - 0.12 * ((u - 0.68) / 0.32)
        elif style == "comic_burst":
            scale = 0.55 + 0.55 * math.sin(u * math.pi * 0.62) / math.sin(math.pi * 0.62)
            angle_deg = -7.0 * (1.0 - u)
        else:  # vhs_glitch
            scale = 0.82 + 0.20 * u
        amp = 16.0 * ((1.0 - u) ** 1.4)
        shake_x = int(round(amp * math.sin(t_react * 85.0)))
        shake_y = int(round(amp * math.cos(t_react * 96.0)))
    elif t_rem < exit_dur:
        u_out = 1.0 - (t_rem / exit_dur)
        scale = max(0.45, 1.0 - 0.34 * (u_out ** 1.6))
        exit_dx = int(round(fw * 0.18 * (u_out ** 2.0)))
    else:
        body_u = max(0.0, min(1.0, (t_react - entry_dur) / max(0.2, dur - entry_dur - exit_dur)))
        if is_static:
            # Dynamic Punch Zoom (1.0x -> 1.16x) + emotion micro-shake / tilt so static memes feel alive!
            scale = 1.0 + 0.16 * body_u
            if rc.emotion in ("shock", "angry", "laugh", "slap"):
                shake_x = int(round(5.0 * math.sin(t_react * 44.0)))
                shake_y = int(round(4.0 * math.cos(t_react * 51.0)))
                angle_deg = 2.6 * math.sin(t_react * 18.0)
            else:
                angle_deg = 4.2 * math.sin(t_react * 6.5)
        else:
            scale = 1.0 + 0.04 * body_u

    # 3. Impact Chromatic Aberration + 2-Frame White Flash on SFX slam (or continuous VHS scanlines)
    if t_react < 0.075:
        meme_img = _apply_impact_chromatic_and_flash(
            meme_img,
            split_px=12,
            flash_boost=75 if t_react < 0.068 else 0,
            scanlines=(style == "vhs_glitch"),
        )
    elif style == "vhs_glitch":
        meme_img = _apply_impact_chromatic_and_flash(meme_img, split_px=7, flash_boost=0, scanlines=True)

    nw = max(32, int(round(meme_img.width * scale)))
    nh = max(32, int(round(meme_img.height * scale)))
    transformed = meme_img.resize((nw, nh), Image.Resampling.BILINEAR)
    if abs(angle_deg) > 0.25:
        transformed = transformed.rotate(angle_deg, resample=Image.Resampling.BICUBIC, expand=True)

    px = (fw - transformed.width) // 2 + shake_x + exit_dx
    py = (fh - transformed.height) // 2 + shake_y
    # Silhouette-exact drop shadow following rotated rounded card cleanly
    alpha_ch = transformed.getchannel("A")
    shadow_alpha = alpha_ch.point(lambda a: int(a * 0.65))
    shadow_layer = Image.new("RGBA", transformed.size, (0, 0, 0, 0))
    shadow_layer.paste((0, 0, 0, 255), (0, 0), shadow_alpha)
    frame_rgba.paste(shadow_layer, (px + 4, py + 12), shadow_layer)
    frame_rgba.paste(transformed, (px, py), transformed)

    # Full-screen subtle 2-frame impact white flash on arrival
    if t_react < 0.068:
        flash_alpha = int(round(92 * (1.0 - t_react / 0.068)))
        frame_rgba.alpha_composite(Image.new("RGBA", (fw, fh), (255, 255, 255, flash_alpha)))


# Keep legacy internal alias
_render_reaction_cutaway_frame = render_kinetic_meme_cutaway_frame


def remove_chroma_key_green_rgba(img_rgba: Image.Image) -> Image.Image:
    """Fast NumPy green-screen chroma keyer with soft edge spill suppression for cutout video memes."""
    arr = np.asarray(img_rgba.convert("RGBA"), dtype=np.float32).copy()
    r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
    max_rb = np.maximum(r, b)
    green_dom = g - max_rb
    # Strong green pixels -> fully transparent; transition band -> soft anti-aliased alpha
    key_mask = (g > 95.0) & (green_dom > 28.0) & (g > max_rb * 1.18)
    alpha_scale = np.where(
        key_mask,
        np.clip(1.0 - (green_dom - 28.0) / 48.0, 0.0, 1.0),
        1.0,
    )
    arr[:, :, 3] = a * alpha_scale
    # Suppress green color spill along semi-transparent boundary pixels
    spill = (green_dom > 12.0) & (g > 80.0)
    arr[:, :, 1] = np.where(spill, np.minimum(g, max_rb + 10.0), g)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def get_watermark_coords(
    position: str,
    wm_w: int,
    wm_h: int,
    frame_w: int,
    frame_h: int,
) -> Tuple[int, int]:
    """Compute YouTube Shorts / TikTok Safe-Zone watermark anchor coordinates."""
    is_landscape = frame_w > frame_h
    if is_landscape:
        mx, my = 48, 40
        if position == "top_left":
            return mx, my
        if position == "top_right":
            return max(mx, frame_w - wm_w - mx), my
        if position == "bottom_left":
            return mx, max(my, frame_h - wm_h - my)
        return max(mx, frame_w - wm_w - mx), max(my, frame_h - wm_h - my)

    # 9:16 YouTube Shorts / TikTok Safe Zone avoiding top status bar & right-side Like/Comment stack
    if position == "top_left":
        return 48, 120
    if position == "top_right":
        return max(48, frame_w - wm_w - 48), 120
    if position == "bottom_left":
        return 48, max(120, frame_h - wm_h - 240)
    # bottom_right default: 135px right margin + 240px bottom margin clear of Shorts UI icons
    return max(48, frame_w - wm_w - 135), max(120, frame_h - wm_h - 240)


def render_watermark_rgba(wm: WatermarkConfig) -> Optional[Image.Image]:
    """Pre-render crisp channel watermark (`clean_shadow` or `glass_pill`) with configured opacity & size."""
    if not wm or not wm.enabled:
        return None
    text = sanitize_display_text_for_ttf((wm.text or "").strip())
    if not text:
        return None

    opacity = max(0.15, min(1.0, float(wm.opacity or 0.72)))
    font_sz = max(18, min(56, int(wm.fontSize or 30)))
    fnt = get_font(font_sz, "bold")
    scratch = Image.new("RGBA", (900, 140), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scratch)
    bb = sd.textbbox((0, 0), text, font=fnt)
    tw, th = max(12, bb[2] - bb[0]), max(12, bb[3] - bb[1])

    alpha_fg = int(round(255 * opacity))
    if wm.style == "glass_pill":
        pad_x, pad_y = 22, 12
        pw, ph = tw + pad_x * 2, th + pad_y * 2
        img = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle(
            [0, 0, pw - 1, ph - 1],
            radius=ph // 2,
            fill=(15, 18, 28, int(round(160 * opacity))),
            outline=(255, 255, 255, int(round(110 * opacity))),
            width=2,
        )
        d.text((pad_x - bb[0], pad_y - bb[1]), text, font=fnt, fill=(255, 255, 255, alpha_fg))
        return img

    # `clean_shadow`: white translucent text + diffused dark drop shadow for maximum clarity on Minecraft shaders
    pad = 14
    pw, ph = tw + pad * 2, th + pad * 2
    shadow = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    sd2 = ImageDraw.Draw(shadow)
    sd2.text(
        (pad - bb[0] + 2, pad - bb[1] + 3),
        text,
        font=fnt,
        fill=(0, 0, 0, int(round(215 * opacity))),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=4))
    fg = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    ImageDraw.Draw(fg).text(
        (pad - bb[0], pad - bb[1]),
        text,
        font=fnt,
        fill=(255, 255, 255, alpha_fg),
        stroke_width=1,
        stroke_fill=(0, 0, 0, int(round(135 * opacity))),
    )
    return Image.alpha_composite(shadow, fg)


def render_floating_viral_meme(
    frame_rgba: Image.Image,
    rc: PreparedReactionCutaway,
    t_react: float,
    video_caps: Dict[str, cv2.VideoCapture],
    layout: FrameLayout,
    card_inner_rect: Tuple[int, int, int, int],
) -> None:
    """
    V5 Viral Floating Meme Renderer (NEVER overlaps or hides the Threads Card!):
      - `below_card`: floats cleanly in open space BELOW the card (`y ≈ 56% - 85%`, strictly `>= card_bottom + 20`)
      - `top_right_corner`: floats cleanly above/top-right of the card (`y ≈ 15% - 34%`)
      - Supports transparent PNG/GIF AND green-screen MP4/WebM chroma-key cutout!
    """
    if rc.sfx_only or rc.asset_type == "none":
        return

    fw, fh = layout.frame_w, layout.frame_h
    c_l, c_t, c_r, c_b = card_inner_rect

    # Compute strict non-overlapping bounding box
    if rc.placement == "top_right_corner":
        avail_h = max(180, min(380, c_t - layout.safe_top - 16))
        box_w = min(420, int(fw * 0.42))
        box_h = avail_h
        target_cx = layout.safe_right - box_w // 2 - 12
        target_cy = max(layout.safe_top + box_h // 2 + 8, c_t - box_h // 2 - 14)
    else:
        # `below_card` default: right below Threads card (`y ≈ 56%..85%`) — ZERO overlap with card!
        band_top = max(c_b + 22, int(fh * 0.56))
        band_bot = min(fh - 220, int(fh * 0.87)) if layout.aspect_ratio == "9:16" else (fh - 44)
        avail_h = max(210, band_bot - band_top)
        box_w = min(620, int(fw * 0.62)) if layout.aspect_ratio == "9:16" else min(420, int(fw * 0.24))
        box_h = min(500, avail_h)
        target_cx = fw // 2 if layout.aspect_ratio == "9:16" else (fw - box_w // 2 - 36)
        target_cy = band_top + box_h // 2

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
                raw_rgba = Image.fromarray(bgr[:, :, ::-1]).convert("RGBA")
                if rc.chroma_key_green:
                    raw_rgba = remove_chroma_key_green_rgba(raw_rgba)
                meme_img = ImageOps.contain(raw_rgba, (box_w, box_h), method=Image.Resampling.BILINEAR)

    if meme_img is None and rc.frames:
        f_idx = int(round(t_react * 14.0)) % len(rc.frames)
        raw_img = rc.frames[f_idx]
        if rc.chroma_key_green:
            raw_img = remove_chroma_key_green_rgba(raw_img)
        meme_img = ImageOps.contain(raw_img, (box_w, box_h), method=Image.Resampling.BILINEAR)

    if meme_img is None:
        return

    # Snappy spring pop-in (0..0.16s) + lively subtle bounce/zoom + clean pop-out (last 0.12s)
    dur = max(0.6, rc.duration_sec)
    t_rem = max(0.0, dur - t_react)
    if t_react < 0.16:
        u = t_react / 0.16
        scale = 0.65 + 0.43 * math.sin(u * math.pi * 0.65) / math.sin(math.pi * 0.65)
        if u > 0.7:
            scale = 1.08 - 0.08 * ((u - 0.7) / 0.3)
        dy_pop = int(round((1.0 - u) * 32.0))
    elif t_rem < 0.12:
        u_out = t_rem / 0.12
        scale = max(0.25, u_out)
        dy_pop = int(round((1.0 - u_out) * 24.0))
    else:
        scale = 1.0 + 0.04 * math.sin(t_react * 7.5)
        dy_pop = int(round(6.0 * math.sin(t_react * 6.0)))

    nw = max(24, int(round(meme_img.width * scale)))
    nh = max(24, int(round(meme_img.height * scale)))
    scaled = meme_img.resize((nw, nh), Image.Resampling.BILINEAR)

    # Strictly clamp Y so floating meme NEVER touches the Threads card!
    px = max(20, min(fw - nw - 20, target_cx - nw // 2))
    py = target_cy - nh // 2 + dy_pop
    if rc.placement == "below_card":
        py = max(c_b + 16, min(fh - nh - 16, py))
    else:
        py = max(16, min(max(16, c_t - nh - 12), py))

    frame_rgba.paste(scaled, (px, py), scaled)


def render_meme_pair_frame(
    frame_rgba: Image.Image,
    mp: PreparedMemePair,
    t_sec: float,
    video_caps: Dict[str, cv2.VideoCapture],
    layout: FrameLayout,
    card_inner_rect: Tuple[int, int, int, int],
) -> bool:
    """
    V6 Meme Pair Renderer (`setup_payoff`, `dual_corner`, `single`):
      - `setup_payoff`: shows `primary` subtly in `bottom_free` during setup (`setup_start_sec..payoff_start_sec`),
        then pops `secondary` (or `primary`) on payoff (`payoff_start_sec..payoff_end_sec`) with snappy bounce.
      - `dual_corner`: renders BOTH `primary` in `bottom_free` AND compact `secondary` in `top_right_free`
        simultaneously with synchronized rhythm.
      - Strictly NEVER overlaps `card_inner_rect`!
    Returns `True` if at least one visual meme sprite was drawn on this frame.
    """
    if mp.sfx_only:
        return False

    drew = False
    if mp.mode == "setup_payoff":
        if mp.setup_start_sec <= t_sec < mp.payoff_start_sec:
            if mp.primary is not None and not mp.primary.sfx_only:
                render_floating_viral_meme(
                    frame_rgba=frame_rgba,
                    rc=mp.primary,
                    t_react=max(0.0, t_sec - mp.setup_start_sec),
                    video_caps=video_caps,
                    layout=layout,
                    card_inner_rect=card_inner_rect,
                )
                drew = True
        elif mp.payoff_start_sec <= t_sec < mp.payoff_end_sec:
            target_rc = mp.secondary if (mp.secondary is not None and not mp.secondary.sfx_only) else mp.primary
            if target_rc is not None and not target_rc.sfx_only:
                render_floating_viral_meme(
                    frame_rgba=frame_rgba,
                    rc=target_rc,
                    t_react=max(0.0, t_sec - mp.payoff_start_sec),
                    video_caps=video_caps,
                    layout=layout,
                    card_inner_rect=card_inner_rect,
                )
                drew = True
    elif mp.mode == "dual_corner":
        if mp.payoff_start_sec <= t_sec < mp.payoff_end_sec:
            t_loc = max(0.0, t_sec - mp.payoff_start_sec)
            if mp.primary is not None and not mp.primary.sfx_only:
                render_floating_viral_meme(
                    frame_rgba=frame_rgba,
                    rc=mp.primary,
                    t_react=t_loc,
                    video_caps=video_caps,
                    layout=layout,
                    card_inner_rect=card_inner_rect,
                )
                drew = True
            if mp.secondary is not None and not mp.secondary.sfx_only:
                render_floating_viral_meme(
                    frame_rgba=frame_rgba,
                    rc=mp.secondary,
                    t_react=t_loc,
                    video_caps=video_caps,
                    layout=layout,
                    card_inner_rect=card_inner_rect,
                )
                drew = True
    elif mp.mode == "single":
        if mp.payoff_start_sec <= t_sec < mp.payoff_end_sec and mp.primary is not None and not mp.primary.sfx_only:
            render_floating_viral_meme(
                frame_rgba=frame_rgba,
                rc=mp.primary,
                t_react=max(0.0, t_sec - mp.payoff_start_sec),
                video_caps=video_caps,
                layout=layout,
                card_inner_rect=card_inner_rect,
            )
            drew = True
    return drew


def render_attached_media_card_rgba(
    img_path: Path,
    max_w: int,
    max_h: int,
    badge_text: Optional[str] = None,
) -> Optional[Image.Image]:
    """
    Build a crisp rounded attached media showcase card preserving 100% original aspect ratio (`contain`,
    ZERO cropping of meme text/faces!), 22px rounded corners, 3px white frame border, and soft drop shadow.
    """
    if not img_path or not img_path.is_file():
        return None
    try:
        with Image.open(img_path) as im:
            src = im.convert("RGBA")
    except Exception:
        return None

    fitted = ImageOps.contain(src, (max(120, max_w - 48), max(120, max_h - 48)), method=Image.Resampling.LANCZOS)
    iw, ih = fitted.size
    radius = 22
    sh_pad = 22

    # Round corners cleanly using an anti-aliased alpha mask
    mask = Image.new("L", (iw, ih), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, iw - 1, ih - 1], radius=radius, fill=255)
    rounded = Image.new("RGBA", (iw, ih), (0, 0, 0, 0))
    rounded.paste(fitted, (0, 0), mask)

    # Crisp 3px white frame outline + optional subtle carousel badge (`1/2`)
    rd = ImageDraw.Draw(rounded)
    rd.rounded_rectangle([1, 1, iw - 2, ih - 2], radius=radius, outline=(255, 255, 255, 245), width=3)
    if badge_text:
        bf = get_font(22, "bold")
        bb = rd.textbbox((0, 0), badge_text, font=bf)
        bw, bh = (bb[2] - bb[0]) + 22, (bb[3] - bb[1]) + 12
        bx, by = iw - bw - 14, 14
        rd.rounded_rectangle([bx, by, bx + bw, by + bh], radius=bh // 2, fill=(15, 18, 28, 200), outline=(255, 255, 255, 170), width=1)
        rd.text((bx + 11 - bb[0], by + 6 - bb[1]), badge_text, font=bf, fill=(255, 255, 255, 255))

    canvas = Image.new("RGBA", (iw + sh_pad * 2, ih + sh_pad * 2), (0, 0, 0, 0))
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [sh_pad, sh_pad + 10, sh_pad + iw, sh_pad + ih + 10],
        radius=radius,
        fill=(0, 0, 0, 170),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=14))
    canvas = Image.alpha_composite(canvas, shadow)
    canvas.paste(rounded, (sh_pad, sh_pad), rounded)
    return canvas


def render_attached_media_reveal_frame(
    frame_rgba: Image.Image,
    am: PreparedAttachedMedia,
    t_sec: float,
    layout: FrameLayout,
    card_inner_rect: Tuple[int, int, int, int],
) -> bool:
    """
    V6.1 2-Phase Attached Media Animator:
      - Renders below the Threads card without EVER covering card text!
      - Entry (0.00 - 0.22s): Elastic spring pop-up (`0.78 -> 1.03 -> 1.00`) + smooth slide-up (`+36px -> 0`).
      - Hold (0.22s -> end): Subtle organic zoom (`1.00x -> 1.05x`) so the frame feels alive.
      - Carousel (2-3 images): Switches cleanly between attached images across `duration_sec`.
    """
    if not am.cards or not (am.start_sec <= t_sec < am.end_sec):
        return False

    t_loc = max(0.0, t_sec - am.start_sec)
    dur = max(0.6, am.duration_sec)
    n_cards = len(am.cards)
    slot_dur = dur / float(n_cards)
    card_idx = min(n_cards - 1, int(t_loc / max(0.25, slot_dur)))
    t_slot = max(0.0, t_loc - card_idx * slot_dur)
    base_card = am.cards[card_idx]

    # Elastic spring pop-up + upward slide on first 0.22s of each image
    if t_slot < 0.22:
        u = t_slot / 0.22
        scale = 0.78 + 0.25 * math.sin(u * math.pi * 0.68) / math.sin(math.pi * 0.68)
        if u > 0.72:
            scale = 1.03 - 0.03 * ((u - 0.72) / 0.28)
        dy_slide = int(round((1.0 - u) ** 1.6 * 36.0))
    else:
        hold_u = min(1.0, (t_slot - 0.22) / max(0.3, slot_dur - 0.22))
        scale = 1.0 + 0.05 * hold_u
        dy_slide = 0

    nw = max(48, int(round(base_card.width * scale)))
    nh = max(48, int(round(base_card.height * scale)))
    scaled = base_card.resize((nw, nh), Image.Resampling.BILINEAR)

    fw, fh = layout.frame_w, layout.frame_h
    c_l, c_t, c_r, c_b = card_inner_rect

    # Strictly position in open lower region beneath the Threads card (ZERO card overlap!)
    band_top = c_b + 14
    band_bot = (fh - 190) if layout.aspect_ratio == "9:16" else (fh - 34)
    avail_h = max(140, band_bot - band_top)

    if nh > avail_h + 44:
        fit_ratio = max(0.45, (avail_h + 24) / float(nh))
        nw = max(48, int(round(nw * fit_ratio)))
        nh = max(48, int(round(nh * fit_ratio)))
        scaled = base_card.resize((nw, nh), Image.Resampling.BILINEAR)

    px = max(14, min(fw - nw - 14, (fw - nw) // 2))
    target_cy = band_top + avail_h // 2
    py = target_cy - nh // 2 + dy_slide
    # Never let attached image overlap card text above!
    py = max(c_b + 6, min(fh - nh - 16, py))

    frame_rgba.paste(scaled, (px, py), scaled)
    return True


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
) -> Dict[str, Any]:
    """
    Mix normalized multi-voice TTS speech + Beat 0 Topic ding + per-card SFX + Reaction/MemePair SFX
    + TV Glitch static + ducked BGM (auto-ducked to -32dB during Reaction/MemePair payoffs!).
    Enforces V6 Chốt 2 Voice Bus Audibility Gate so silent voiceover NEVER slips through!
    """
    ensure_default_starter_assets()
    total_samples = max(SAMPLE_RATE, int(math.ceil(total_dur_sec * SAMPLE_RATE)))
    voice_mix = np.zeros((total_samples, 2), dtype=np.float64)
    sfx_mix = np.zeros((total_samples, 2), dtype=np.float64)
    duck_windows: List[Tuple[float, float]] = []

    # 1. Place speech stems precisely at each segment's speech_start_sec (sample-rate safe!)
    audible_voice_segs = 0
    for seg in segments:
        pcm = _load_audio_as_stereo_f32(seg.wav_path, work_dir, sr=SAMPLE_RATE)
        if len(pcm) == 0:
            continue
        seg_peak = float(np.max(np.abs(pcm)))
        if seg_peak > 1e-4:
            # Gently lift under-levelled speech stems so voice stays crisp and dominant over BGM
            if seg_peak < 0.35:
                pcm = pcm * min(4.0, 0.72 / seg_peak)
            audible_voice_segs += 1
        start_idx = int(round(seg.speech_start_sec * SAMPLE_RATE))
        end_idx = min(total_samples, start_idx + len(pcm))
        span = end_idx - start_idx
        if span > 0:
            voice_mix[start_idx:end_idx] += pcm[:span] * 0.96

    # Measure dedicated Voiceover Bus volume BEFORE adding SFX/BGM (detects muted voiceover even when BGM exists!)
    voice_peak = float(np.max(np.abs(voice_mix))) if len(voice_mix) else 0.0
    voice_rms = float(np.sqrt(np.mean(voice_mix ** 2))) if len(voice_mix) else 0.0
    voice_max_db = round(20.0 * math.log10(max(voice_peak, 1e-5)), 1)
    voice_mean_db = round(20.0 * math.log10(max(voice_rms, 1e-5)), 1)
    if segments and voice_max_db <= -55.0:
        raise RuntimeError(
            f"Kiểm định âm thanh thất bại: track giọng đọc lồng tiếng bị câm ({voice_max_db} dB, {audible_voice_segs}/{len(segments)} câu có tiếng)."
        )

    mix = voice_mix.copy()

    # 2. Place SFX stems: Topic Hook ding, card transitions, sticker pops, Meme Pairs / Reactions, TV glitch & outro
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
                        sfx_mix[s_i:e_i] += ding_pcm[: e_i - s_i] * 0.36

            sp_idx = int(round(seg.speech_start_sec * SAMPLE_RATE))
            default_sfx = "pop_bright" if idx == 0 else "swish_card"
            card_sfx_id = getattr(seg.item, "sfxTransitionId", None) or default_sfx
            card_sfx = _get_sfx(card_sfx_id, fallback="pop_bright")
            if len(card_sfx) > 0:
                e_i = min(total_samples, sp_idx + len(card_sfx))
                if e_i > sp_idx:
                    sfx_mix[sp_idx:e_i] += card_sfx[: e_i - sp_idx] * 0.20

            # 2-Stage Punchline Reveal SFX cue right when the answer line drops!
            if seg.reveal_sec is not None and seg.meme_pair is None:
                laugh_sfx = _get_sfx("laugh_burst", fallback="pop_bright")
                if len(laugh_sfx) > 0:
                    rv_i = int(round(seg.reveal_sec * SAMPLE_RATE))
                    e_rv = min(total_samples, rv_i + len(laugh_sfx))
                    if e_rv > rv_i:
                        sfx_mix[rv_i:e_rv] += laugh_sfx[: e_rv - rv_i] * 0.42

            if settings.showSticker and len(boing_pcm) > 0 and seg.stickers:
                b_idx = min(total_samples - 1, sp_idx + int(0.08 * SAMPLE_RATE))
                e_b = min(total_samples, b_idx + len(boing_pcm))
                if e_b > b_idx:
                    sfx_mix[b_idx:e_b] += boing_pcm[: e_b - b_idx] * 0.16

            # TV Glitch short static ONLY if user explicitly opted into `tv_glitch_flash`
            if (
                idx > 0
                and getattr(settings, "transitionStyle", "clean_pop") == "tv_glitch_flash"
                and len(glitch_short_pcm) > 0
            ):
                g_start = max(0, sp_idx - int(0.14 * SAMPLE_RATE))
                g_end = min(total_samples, g_start + len(glitch_short_pcm))
                if g_end > g_start:
                    sfx_mix[g_start:g_end] += glitch_short_pcm[: g_end - g_start] * 0.22

            # V6.1 Attached Media Phase-2 Reveal SFX + Gentle BGM Ducking
            if seg.attached_media is not None:
                am = seg.attached_media
                duck_windows.append((am.start_sec, am.end_sec))
                am_sfx = _get_sfx(am.sfx_id or "pop_bright", fallback="pop_bright")
                if len(am_sfx) > 0:
                    am_i = int(round(am.start_sec * SAMPLE_RATE))
                    e_am = min(total_samples, am_i + len(am_sfx))
                    if e_am > am_i:
                        sfx_mix[am_i:e_am] += am_sfx[: e_am - am_i] * 0.36

            # V6 Meme Pair Payoff SFX (strictly 1 single SFX source so dual_corner NEVER clashes!)
            if seg.meme_pair is not None:
                mp = seg.meme_pair
                duck_windows.append((mp.payoff_start_sec, mp.payoff_end_sec))
                p_start_i = int(round(mp.payoff_start_sec * SAMPLE_RATE))
                p_max_samples = max(int(0.5 * SAMPLE_RATE), int(round((mp.payoff_end_sec - mp.payoff_start_sec) * SAMPLE_RATE)))
                used_clip_audio = False
                payoff_rc = mp.secondary if (mp.mode == "setup_payoff" and mp.secondary is not None) else mp.primary
                if (
                    payoff_rc is not None
                    and not payoff_rc.sfx_only
                    and payoff_rc.asset_type == "video"
                    and payoff_rc.asset_path
                    and payoff_rc.use_asset_audio
                ):
                    clip_pcm = _load_audio_as_stereo_f32(payoff_rc.asset_path, work_dir)
                    if len(clip_pcm) > int(0.08 * SAMPLE_RATE) and float(np.max(np.abs(clip_pcm))) > 0.015:
                        clip_slice = clip_pcm[:p_max_samples]
                        e_r = min(total_samples, p_start_i + len(clip_slice))
                        if e_r > p_start_i:
                            sfx_mix[p_start_i:e_r] += clip_slice[: e_r - p_start_i] * 0.70
                            used_clip_audio = True
                if not used_clip_audio:
                    p_sfx = _get_sfx(mp.sfx_id or "laugh_burst", fallback="pop_bright")
                    if len(p_sfx) > 0:
                        e_r = min(total_samples, p_start_i + min(len(p_sfx), p_max_samples))
                        if e_r > p_start_i:
                            sfx_mix[p_start_i:e_r] += p_sfx[: e_r - p_start_i] * 0.50

            # Legacy single Reaction Floating Meme / Smart Comic SFX (skipped when meme_pair owns payoff)
            elif seg.reaction is not None:
                rc = seg.reaction
                duck_windows.append((rc.start_sec, rc.end_sec))
                r_start_i = int(round(rc.start_sec * SAMPLE_RATE))
                r_max_samples = int(round(rc.duration_sec * SAMPLE_RATE))
                used_clip_audio = False
                if not rc.sfx_only and rc.asset_type == "video" and rc.asset_path and rc.use_asset_audio:
                    clip_pcm = _load_audio_as_stereo_f32(rc.asset_path, work_dir)
                    if len(clip_pcm) > int(0.08 * SAMPLE_RATE) and float(np.max(np.abs(clip_pcm))) > 0.015:
                        clip_slice = clip_pcm[:r_max_samples]
                        e_r = min(total_samples, r_start_i + len(clip_slice))
                        if e_r > r_start_i:
                            sfx_mix[r_start_i:e_r] += clip_slice[: e_r - r_start_i] * 0.72
                            used_clip_audio = True
                if not used_clip_audio:
                    r_sfx = _get_sfx(rc.sfx_id or "laugh_burst", fallback="pop_bright")
                    if len(r_sfx) > 0:
                        e_r = min(total_samples, r_start_i + min(len(r_sfx), r_max_samples))
                        if e_r > r_start_i:
                            sfx_mix[r_start_i:e_r] += r_sfx[: e_r - r_start_i] * 0.50

        # End-of-Video Outro SFX (softened -10dB for tv_static; gentle pop for punch_out)
        if tv_outro_start_sec is not None:
            outro_sfx = _get_sfx("tv_static_outro", fallback="tv_static_short")
            if len(outro_sfx) > 0:
                o_i = int(round(tv_outro_start_sec * SAMPLE_RATE))
                e_o = min(total_samples, o_i + len(outro_sfx))
                if e_o > o_i:
                    sfx_mix[o_i:e_o] += outro_sfx[: e_o - o_i] * 0.30
        elif getattr(settings, "outroStyle", "punch_out") == "punch_out":
            p_sfx = _get_sfx("pop_bright", fallback="pop")
            if len(p_sfx) > 0:
                o_i = max(0, total_samples - int(0.24 * SAMPLE_RATE))
                e_o = min(total_samples, o_i + len(p_sfx))
                if e_o > o_i:
                    sfx_mix[o_i:e_o] += p_sfx[: e_o - o_i] * 0.24

    mix += sfx_mix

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

                # Duck cleanly to <= -32dB on every post-speech reaction cutaway window
                duck_target = min(base_gain * 0.25, float(10.0 ** (-32.0 / 20.0)))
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

    # Soft limiter preventing peaks >= -1.0 dBFS (0.89) without lowering voice clarity
    peak = float(np.max(np.abs(mix))) if len(mix) else 0.0
    if peak > 0.89:
        mix *= 0.89 / peak

    pcm16 = (np.clip(mix, -0.95, 0.95) * 32767.0).astype(np.int16)
    raw_master = work_dir / f"raw_{out_wav.name}"
    with wave.open(str(raw_master), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm16.tobytes())

    # Apply broadcast-safe alimiter (preserves -14 LUFS voiceover punch without amix volume drop)
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        res = subprocess.run(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(raw_master),
                "-af", "alimiter=limit=0.89:level=disabled:attack=1:release=40",
                "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le",
                str(out_wav),
            ],
            capture_output=True,
            timeout=25,
        )
        if res.returncode != 0 or not out_wav.is_file() or out_wav.stat().st_size < 1024:
            shutil.copy2(raw_master, out_wav)
    else:
        shutil.copy2(raw_master, out_wav)
    raw_master.unlink(missing_ok=True)

    return {
        "voiceMaxDb": voice_max_db,
        "voiceMeanDb": voice_mean_db,
        "voiceSegmentsAudible": audible_voice_segs,
        "voiceSegmentsTotal": len(segments),
    }


def _resolve_floating_meme_path(
    reaction_id: Optional[str],
    asset_path: Optional[str],
    fallback_emotion: str,
    index: int,
) -> Optional[Path]:
    """Resolve ONLY real uploaded/online-imported meme files (NEVER clunky starter banners)."""
    if reaction_id == "smart_sfx_only":
        return None
    if asset_path and Path(asset_path).is_file() and "_starter_meme" not in Path(asset_path).name:
        return Path(asset_path)
    if reaction_id and "/" in reaction_id:
        ep, fn = reaction_id.split("/", 1)
        cand = REACTIONS_DIR / Path(ep).name / Path(fn).name
        if cand.is_file() and "_starter_meme" not in cand.name:
            return cand
    found = resolve_real_reaction_for_emotion(fallback_emotion, index=index)
    if found and found.filePath and Path(found.filePath).is_file():
        return Path(found.filePath)
    return None


def _build_floating_cutaway_sprite(
    path: Path,
    start_sec: float,
    end_sec: float,
    emotion: str,
    sfx_id: str,
    placement: str,
    chroma_key_green: bool,
    target_px: int = 500,
) -> Optional[PreparedReactionCutaway]:
    ext = path.suffix.lower()
    is_vid = ext in {".mp4", ".mov", ".webm", ".m4v"}
    frames = [] if is_vid else load_sticker_frames(str(path), target_size=target_px, apply_outline=False)
    if not is_vid and not frames:
        return None
    return PreparedReactionCutaway(
        start_sec=start_sec,
        end_sec=end_sec,
        duration_sec=max(0.5, end_sec - start_sec),
        emotion=emotion,
        sfx_id=sfx_id,
        asset_path=path,
        asset_type="video" if is_vid else "image",
        use_asset_audio=True,
        frames=frames,
        meme_style="kinetic_slam",
        placement=placement,
        chroma_key_green=chroma_key_green,
        sfx_only=False,
    )


def render_threads_video(
    post: ThreadsPostData,
    synthesized_items: List[Tuple[ThreadsItem, Path, int]],
    settings: RenderSettings,
    job_id: str,
    work_dir: Path,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    qa_out: Optional[Dict[str, Any]] = None,
) -> Tuple[Path, float]:
    """
    Assemble timeline strictly from real TTS durations + Topic Hook + Reaction Cutaways + TV Static Outro,
    render 1920x1080 (16:9) or 1080x1920 (9:16) @ 30fps frames, and mux into H.264/AAC MP4.
    """
    ensure_threads_directories()
    ensure_default_starter_assets()
    work_dir.mkdir(parents=True, exist_ok=True)

    aspect_ratio = getattr(settings, "aspectRatio", "9:16") or "9:16"
    hide_thread_id = bool(getattr(settings, "hideThreadId", True))
    enable_topic_hook = bool(
        getattr(settings, "showTopicHookIntro", False) or getattr(settings, "enableTopicHook", False)
    )
    outro_style = getattr(settings, "outroStyle", "punch_out") or "punch_out"
    enable_tv_outro = bool(outro_style == "tv_static" or getattr(settings, "enableTvStaticOutro", False))
    enable_reactions = bool(getattr(settings, "enableReactionPunchlines", True))
    transition_style = getattr(settings, "transitionStyle", "clean_pop") or "clean_pop"

    # Resolve persistent channel watermark (either per-render override or Dashboard `assets/watermark_config.json`)
    wm_cfg = getattr(settings, "watermark", None) or load_watermark_config()
    wm_img = render_watermark_rgba(wm_cfg)

    layout = get_frame_layout(aspect_ratio)
    fw, fh = layout.frame_w, layout.frame_h
    safe_rect = (layout.safe_left, layout.safe_top, layout.safe_right, layout.safe_bottom)
    wm_pos = get_watermark_coords(wm_cfg.position, wm_img.width, wm_img.height, fw, fh) if wm_img else (0, 0)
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
    pinned_y = layout.safe_top + (4 if layout.aspect_ratio == "16:9" else 2)
    pinned_rect = (
        (pinned_x, pinned_y, pinned_x + pinned_op_img.width, pinned_y + pinned_op_img.height)
        if pinned_op_img is not None
        else None
    )
    sub_y = layout.safe_bottom - (88 if layout.aspect_ratio == "16:9" else 96)
    subtitle_rect = (layout.safe_left + 180, sub_y - 6, layout.safe_right - 180, sub_y + 82)

    topic_title = (getattr(post, "topicTitle", None) or getattr(post.op, "topicTitle", None) or "").strip() or post.op.displayText[:72]
    topic_card_img: Optional[Image.Image] = (
        render_topic_hook_card(topic_title, width=1040 if aspect_ratio == "16:9" else 900, theme=settings.theme)
        if enable_topic_hook and topic_title
        else None
    )

    segments: List[TimelineSegment] = []
    cursor_sec = 0.0
    box_w = 820 if aspect_ratio == "16:9" else 928
    box_h = 540 if aspect_ratio == "16:9" else 620
    style_rot = ("kinetic_slam", "zoom_shake", "comic_burst", "vhs_glitch")

    for idx, (item, wav_path, dur_ms) in enumerate(synthesized_items):
        dur_sec = max(0.75, float(dur_ms) / 1000.0)
        has_hook = idx == 0 and topic_card_img is not None
        hook_dur = TOPIC_HOOK_SEC if has_hook else 0.0
        speech_start = cursor_sec + hook_dur
        speech_end = speech_start + dur_sec

        # Clean card text (`||` becomes newline on full revealed card so delimiter is never drawn visibly)
        full_card_item = item
        setup_card_img: Optional[Image.Image] = None
        reveal_sec: Optional[float] = None
        if getattr(item, "punchlineReveal", False) or "||" in (item.displayText or ""):
            split_pr = split_punchline_reveal_text(item.displayText)
            if split_pr is not None:
                setup_txt, punch_txt = split_pr
                full_card_item = item.model_copy(update={"displayText": f"{setup_txt}\n{punch_txt}"})
                setup_item = item.model_copy(update={"displayText": setup_txt})
                setup_card_img = render_threads_card_rgba(
                    setup_item,
                    theme=settings.theme,
                    card_width=card_w,
                    hide_thread_id=hide_thread_id,
                    aspect_ratio=aspect_ratio,
                )
                setup_words = max(1, len(setup_txt.split()))
                total_words = max(setup_words + 1, len(f"{setup_txt} {punch_txt}".split()))
                ratio = max(0.45, min(0.82, setup_words / float(total_words)))
                reveal_sec = speech_start + dur_sec * ratio

        card_img = render_threads_card_rgba(
            full_card_item,
            theme=settings.theme,
            card_width=card_w,
            hide_thread_id=hide_thread_id,
            aspect_ratio=aspect_ratio,
        )

        # V5 Viral Reference Positioning:
        #   - OP / standalone card sits cleanly at upper-middle sweet spot (`y ≈ 35% - 44%`) leaving bottom wide open!
        #   - Comment with Pinned OP sits right below Pinned OP (`pinned_bot + 24`) leaving `y ≈ 56% - 86%` open for floating meme!
        if aspect_ratio == "9:16":
            if idx > 0 and pinned_rect is not None:
                card_y = pinned_rect[3] + 24
            else:
                target_top = int(fh * 0.34)
                card_y = max(layout.safe_top + 16, min(int(fh * 0.44), target_top))
        else:
            avail_top = (pinned_rect[3] + 24) if (idx > 0 and pinned_rect is not None) else (layout.safe_top + 28)
            avail_bot = layout.safe_bottom - (104 if settings.showSubtitles else 20)
            cy = (avail_top + avail_bot) // 2
            card_y = max(avail_top - 4, min(avail_bot - card_img.height + 12, cy - card_img.height // 2))
        card_x = layout.safe_left + ((layout.safe_right - layout.safe_left) - card_img.width) // 2

        # Technique B — Stacked Reply: keep immediately preceding comment visible cleanly above reply card!
        stacked_prev_card: Optional[Image.Image] = None
        stacked_prev_x = card_x
        stacked_prev_y = 0
        if (
            getattr(item, "stackedWithPrev", False)
            and idx > 1
            and segments
            and segments[-1].item.role != "op"
        ):
            prev_seg = segments[-1]
            stacked_prev_card = prev_seg.card_img
            stacked_prev_x = prev_seg.card_x
            stacked_prev_y = (pinned_rect[3] + 16) if pinned_rect is not None else (layout.safe_top + 16)
            card_y = stacked_prev_y + stacked_prev_card.height - 20

        # V6.1 2-Phase Attached Media Preparation (`Chữ trước -> Bung hình sau` for BOTH OP & Comment!)
        prepared_attached: Optional[PreparedAttachedMedia] = None
        am_spec = getattr(item, "attachedMedia", None)
        valid_media_paths = [Path(p) for p in (item.localMediaPaths or []) if p and Path(p).is_file()]
        if (
            valid_media_paths
            and am_spec is not None
            and am_spec.enabled
            and am_spec.revealMode != "off"
        ):
            # When OP has attached media on 9:16, reserve clean upper card slot (`y ≈ 16%`) in Phase 2
            # so attached image gets a huge crisp 44% stage below the OP card without EVER touching text!
            phase2_y: Optional[int] = None
            if aspect_ratio == "9:16" and idx == 0:
                phase2_y = max(layout.safe_top + 6, int(fh * 0.16))
                if am_spec.revealMode == "with_text":
                    card_y = phase2_y

            eff_card_bot = (phase2_y if phase2_y is not None else card_y) + card_img.height - shadow_pad
            if aspect_ratio == "9:16":
                am_max_w = int(fw * 0.86)
                am_max_h = max(320, min(int(fh * 0.44), (fh - 195) - (eff_card_bot + 16)))
            else:
                am_max_w = int(fw * 0.56)
                am_max_h = max(240, min(int(fh * 0.48), (fh - 38) - (eff_card_bot + 14)))

            loaded_cards: List[Image.Image] = []
            shown_paths = valid_media_paths[:3]
            for mi, mp_file in enumerate(shown_paths):
                badge = f"{mi + 1}/{len(shown_paths)}" if len(shown_paths) > 1 else None
                c_rgba = render_attached_media_card_rgba(mp_file, max_w=am_max_w, max_h=am_max_h, badge_text=badge)
                if c_rgba is not None:
                    loaded_cards.append(c_rgba)

            if loaded_cards:
                clean_words = re.sub(r"\W+", "", item.displayText or "")
                is_img_only = len(clean_words) < 3 and idx > 0
                base_disp = float(getattr(am_spec, "displayDurationSec", 2.2) or 2.2)
                if len(loaded_cards) > 1:
                    base_disp = max(base_disp, 1.7 * len(loaded_cards))
                base_disp = max(1.2, min(5.5, base_disp))

                if is_img_only:
                    am_start = min(speech_end, speech_start + 0.45)
                    am_end = max(speech_end + 0.25, am_start + base_disp)
                elif am_spec.revealMode == "with_text":
                    am_start = speech_start + 0.12
                    am_end = max(speech_end + 0.35, am_start + base_disp)
                else:
                    # `after_text` default: read full text FIRST -> pop attached image right after!
                    am_start = speech_end + 0.08
                    am_end = am_start + base_disp

                prepared_attached = PreparedAttachedMedia(
                    reveal_mode=am_spec.revealMode,
                    start_sec=am_start,
                    end_sec=am_end,
                    duration_sec=max(0.6, am_end - am_start),
                    sfx_id=am_spec.sfxId or "pop_bright.wav",
                    cards=loaded_cards,
                    is_image_only=is_img_only,
                    phase2_card_y=phase2_y,
                )

        # V6 Meme Pair (`setup_payoff` / `dual_corner` / `single`) — auto-skipped if attached image is active on this beat!
        prepared_pair: Optional[PreparedMemePair] = None
        mp_spec = getattr(item, "memePair", None)
        if prepared_attached is None and enable_reactions and idx > 0 and mp_spec is not None and mp_spec.mode != "none":
            zone_to_place = {
                "bottom_free": "below_card",
                "top_right_free": "top_right_corner",
                "fullscreen_cutaway": "fullscreen_cutaway",
            }
            p_place = zone_to_place.get(mp_spec.primaryZone, "below_card")
            s_place = zone_to_place.get(mp_spec.secondaryZone, "top_right_corner" if mp_spec.mode == "dual_corner" else "below_card")
            p_path = _resolve_floating_meme_path(mp_spec.primaryReactionId, mp_spec.primaryAssetPath, item.emotion or "laugh", idx)
            s_path = _resolve_floating_meme_path(mp_spec.secondaryReactionId, mp_spec.secondaryAssetPath, item.emotion or "laugh", idx + 1)

            payoff_start = reveal_sec if (mp_spec.mode == "setup_payoff" and reveal_sec is not None) else (speech_end + 0.06)
            payoff_dur = 1.45
            payoff_end = max(speech_end + 1.15, payoff_start + payoff_dur)
            pair_sfx = mp_spec.sfxId if (mp_spec.sfxId and mp_spec.sfxId != "auto") else "laugh_burst.wav"

            primary_rc = (
                _build_floating_cutaway_sprite(
                    p_path,
                    start_sec=speech_start if mp_spec.mode == "setup_payoff" else payoff_start,
                    end_sec=payoff_start if mp_spec.mode == "setup_payoff" else payoff_end,
                    emotion=item.emotion or "laugh",
                    sfx_id=pair_sfx,
                    placement=p_place,
                    chroma_key_green=bool(mp_spec.chromaKeyGreen),
                    target_px=480,
                )
                if p_path is not None
                else None
            )
            secondary_rc = (
                _build_floating_cutaway_sprite(
                    s_path,
                    start_sec=payoff_start,
                    end_sec=payoff_end,
                    emotion=item.emotion or "laugh",
                    sfx_id=pair_sfx,
                    placement=s_place,
                    chroma_key_green=bool(mp_spec.chromaKeyGreen),
                    target_px=340 if mp_spec.mode == "dual_corner" else 500,
                )
                if s_path is not None
                else None
            )
            prepared_pair = PreparedMemePair(
                mode=mp_spec.mode,
                preset_id=mp_spec.presetId,
                setup_start_sec=speech_start,
                payoff_start_sec=payoff_start,
                payoff_end_sec=payoff_end,
                primary=primary_rc,
                secondary=secondary_rc,
                sfx_id=pair_sfx,
                sfx_only=(primary_rc is None and secondary_rc is None),
            )

        # STRICT POST-SPEECH Floating Viral Meme / Smart Comic SFX (used when neither attachedMedia nor memePair is active)
        prepared_react: Optional[PreparedReactionCutaway] = None
        rp = getattr(item, "reactionPunchline", None)
        if prepared_attached is None and prepared_pair is None and enable_reactions and idx > 0 and rp is not None and rp.enabled:
            placement = str(getattr(rp, "placement", "below_card") or "below_card")
            chroma_green = bool(getattr(rp, "chromaKeyGreen", False))
            req_id = str(getattr(rp, "reactionId", "") or getattr(rp, "assetId", "") or "auto")
            r_path: Optional[Path] = Path(rp.assetPath) if rp.assetPath else None
            if (not r_path or not r_path.is_file()) and "/" in req_id:
                emo_part, fn_part = req_id.split("/", 1)
                cand_r = REACTIONS_DIR / Path(emo_part).name / Path(fn_part).name
                if cand_r.is_file():
                    r_path = cand_r
            if (not r_path or not r_path.is_file()) and req_id != "smart_sfx_only":
                # Prefer ONLY real uploaded video/GIF/PNG memes so fake cartoon text banners never spam!
                found_real = resolve_real_reaction_for_emotion(rp.emotion or item.emotion or "laugh", index=idx)
                if found_real and found_real.filePath:
                    r_path = Path(found_real.filePath)

            raw_dur = float(getattr(rp, "durationSec", 1.45) or 1.45)
            req_style = str(getattr(rp, "memeStyle", "auto") or "auto")
            chosen_style = style_rot[idx % len(style_rot)] if req_style == "auto" else req_style

            if r_path and r_path.is_file() and req_id != "smart_sfx_only":
                ext = r_path.suffix.lower()
                is_vid = ext in {".mp4", ".mov", ".webm", ".m4v"}
                eff_dur = _probe_video_duration_sec(r_path) if is_vid else raw_dur
                r_start, r_end = compute_reaction_window(speech_end, eff_dur)
                r_dur = r_end - r_start
                if is_vid:
                    img_frames = []
                else:
                    # Keep transparent PNG/GIF cutout without opaque banner box in floating mode!
                    if placement == "fullscreen_cutaway":
                        img_frames = _load_reaction_image_frames(r_path, box_w=box_w, box_h=box_h)
                    else:
                        img_frames = load_sticker_frames(str(r_path), target_size=520, apply_outline=False)
                if is_vid or img_frames:
                    prepared_react = PreparedReactionCutaway(
                        start_sec=r_start,
                        end_sec=r_end,
                        duration_sec=r_dur,
                        emotion=rp.emotion or item.emotion or "laugh",
                        sfx_id=rp.sfxId or "laugh_burst.wav",
                        asset_path=r_path,
                        asset_type="video" if is_vid else "image",
                        use_asset_audio=bool(getattr(rp, "useAssetAudio", True)),
                        frames=img_frames,
                        meme_style=chosen_style,
                        placement=placement,
                        chroma_key_green=chroma_green,
                        sfx_only=False,
                    )
            else:
                # Smart Comic SFX Reaction (clean laugh/bruh/boing SFX + sticker pop, ZERO fake banner!)
                r_start, r_end = compute_reaction_window(speech_end, min(1.15, raw_dur))
                prepared_react = PreparedReactionCutaway(
                    start_sec=r_start,
                    end_sec=r_end,
                    duration_sec=r_end - r_start,
                    emotion=rp.emotion or item.emotion or "laugh",
                    sfx_id=rp.sfxId or "laugh_burst.wav",
                    asset_path=None,
                    asset_type="none",
                    use_asset_audio=False,
                    frames=[],
                    meme_style=chosen_style,
                    placement=placement,
                    chroma_key_green=False,
                    sfx_only=True,
                )

        if prepared_attached is not None:
            seg_end = max(speech_end + CARD_GAP_SEC, prepared_attached.end_sec + 0.12)
        elif prepared_pair is not None:
            seg_end = max(speech_end + CARD_GAP_SEC, prepared_pair.payoff_end_sec + 0.10)
        elif prepared_react is not None:
            seg_end = prepared_react.end_sec + 0.12
        else:
            seg_end = speech_end + CARD_GAP_SEC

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
                meme_pair=prepared_pair,
                attached_media=prepared_attached,
                setup_card_img=setup_card_img,
                reveal_sec=reveal_sec,
                stacked_prev_card=stacked_prev_card,
                stacked_prev_x=stacked_prev_x,
                stacked_prev_y=stacked_prev_y,
            )
        )
        cursor_sec = seg_end

    tv_outro_start = cursor_sec if enable_tv_outro else None
    tail_sec = TV_OUTRO_SEC if enable_tv_outro else (PUNCH_OUTRO_SEC if outro_style == "punch_out" else END_TAIL_SEC)
    total_dur_sec = cursor_sec + tail_sec
    total_frames = max(FPS, int(math.ceil(total_dur_sec * FPS)))

    if progress_cb:
        progress_cb(62, "Đang trộn SFX meme, TV Static và nhạc nền...")

    master_wav = work_dir / f"master_{job_id}.wav"
    voice_qa = build_master_audio_track(
        segments=segments,
        total_dur_sec=total_dur_sec,
        settings=settings,
        work_dir=work_dir,
        out_wav=master_wav,
        tv_outro_start_sec=tv_outro_start,
    )

    # V4 Anti-Cutoff Lock: verify exact mastered WAV length and guarantee video >= audio + 0.15s (holding last frame!)
    master_wav_dur = total_dur_sec
    try:
        with wave.open(str(master_wav), "rb") as wf_chk:
            sr_chk = wf_chk.getframerate() or 44100
            master_wav_dur = max(total_dur_sec, wf_chk.getnframes() / float(sr_chk))
    except Exception:
        pass
    expected_voice_end_sec = max((seg.speech_end_sec for seg in segments), default=0.0)
    total_dur_sec = max(total_dur_sec, master_wav_dur + 0.15)
    total_frames = max(total_frames, int(math.ceil(total_dur_sec * FPS)))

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

    from backend.shared.audio_director import detect_best_h264_encoder_args

    v_enc_args, active_v_encoder = detect_best_h264_encoder_args(bitrate="6M", crf=19, preset="veryfast")
    logging.getLogger(__name__).info("[ThreadsStudio] Video H.264 encoder selected: %s", active_v_encoder)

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
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        *v_enc_args,
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]

    import tempfile as _tempfile
    stderr_file = _tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=stderr_file)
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

            frame = bg_provider.get_frame(t_sec)
            if frame.mode != "RGB":
                frame = frame.convert("RGB")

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

            # Explicit Fullscreen Cutaway ONLY when user opted into `fullscreen_cutaway`
            elif (
                seg.reaction is not None
                and not seg.reaction.sfx_only
                and seg.reaction.placement == "fullscreen_cutaway"
                and seg.reaction.start_sec <= t_sec < seg.reaction.end_sec
            ):
                if seg.index > 0 and pinned_op_img is not None and pinned_rect is not None:
                    frame.paste(pinned_op_img, (pinned_rect[0], pinned_rect[1]), pinned_op_img)
                frame.paste(seg.card_img, (seg.card_x, seg.card_y), seg.card_img)
                frame_rgba = frame.convert("RGBA")
                render_kinetic_meme_cutaway_frame(
                    frame_rgba=frame_rgba,
                    rc=seg.reaction,
                    t_react=t_sec - seg.reaction.start_sec,
                    video_caps=react_caps,
                    layout=layout,
                )
                frame = frame_rgba.convert("RGB")

            # Standard V5 Viral Threads Card + Stacked Reply + 2-Stage Reveal + Floating Non-Overlapping Meme
            else:
                t_card = max(0.0, t_sec - seg.speech_start_sec)
                card_win_dur = max(0.2, seg.end_sec - seg.speech_start_sec)
                in_reaction_win = (
                    seg.reaction is not None and seg.reaction.start_sec <= t_sec < seg.reaction.end_sec
                )

                # Draw Pinned OP Card above Comment Card (ZERO connector lines!)
                if seg.index > 0 and pinned_op_img is not None and pinned_rect is not None:
                    frame.paste(pinned_op_img, (pinned_rect[0], pinned_rect[1]), pinned_op_img)

                # Technique B — Stacked Reply: draw parent comment card cleanly above reply
                if seg.stacked_prev_card is not None:
                    frame.paste(seg.stacked_prev_card, (seg.stacked_prev_x, seg.stacked_prev_y), seg.stacked_prev_card)

                # Technique A — 2-Stage Punchline Reveal (`setup_card_img` -> `card_img` at `reveal_sec`)
                active_card_img = seg.card_img
                reveal_pop_boost = 0.0
                if seg.setup_card_img is not None and seg.reveal_sec is not None:
                    if t_sec < seg.reveal_sec:
                        active_card_img = seg.setup_card_img
                    elif t_sec < seg.reveal_sec + 0.14:
                        u_rv = (t_sec - seg.reveal_sec) / 0.14
                        reveal_pop_boost = 0.04 * math.sin(u_rv * math.pi)

                # V6.1 Smooth upward OP card glide during Phase 2 attached-media reveal so image gets huge crisp stage!
                eff_card_y = seg.card_y
                if (
                    seg.attached_media is not None
                    and seg.attached_media.phase2_card_y is not None
                    and seg.attached_media.reveal_mode == "after_text"
                    and t_sec >= seg.attached_media.start_sec
                ):
                    glide_u = min(1.0, (t_sec - seg.attached_media.start_sec) / 0.22)
                    ease_g = 1.0 - (1.0 - glide_u) ** 2.2
                    eff_card_y = int(round(seg.card_y + (seg.attached_media.phase2_card_y - seg.card_y) * ease_g))

                # Ultra-snappy 0.14s clean_pop / slide-up card entry (ZERO harsh glitch!)
                pop_dur = 0.14 if transition_style == "clean_pop" else (0.01 if transition_style == "cut" else 0.20)
                pop_t = min(1.0, t_card / pop_dur)
                if pop_t < 1.0 or reveal_pop_boost > 0.001:
                    base_s = (
                        (0.93 + 0.07 * math.sin(pop_t * math.pi * 0.5))
                        if pop_t < 1.0
                        else 1.0
                    ) + reveal_pop_boost
                    cw = max(16, int(round(active_card_img.width * base_s)))
                    ch = max(16, int(round(active_card_img.height * base_s)))
                    scaled_card = active_card_img.resize((cw, ch), Image.Resampling.BILINEAR)
                    y_shift = int(round((1.0 - pop_t) * 18.0)) if pop_t < 1.0 else 0
                    dx_c = (active_card_img.width - cw) // 2
                    dy_c = (active_card_img.height - ch) // 2 + y_shift
                    frame.paste(scaled_card, (seg.card_x + dx_c, eff_card_y + dy_c), scaled_card)
                else:
                    frame.paste(active_card_img, (seg.card_x, eff_card_y), active_card_img)

                live_card_rect = (
                    seg.card_inner_rect[0],
                    eff_card_y + shadow_pad,
                    seg.card_inner_rect[2],
                    eff_card_y + active_card_img.height - shadow_pad,
                )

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

                # V6.1 2-Phase Attached Media Reveal (`Chữ trước -> Bung hình sau`, NEVER overlaps card!)
                has_visual_floating_meme = False
                if seg.attached_media is not None:
                    has_visual_floating_meme = render_attached_media_reveal_frame(
                        frame_rgba=frame,
                        am=seg.attached_media,
                        t_sec=t_sec,
                        layout=layout,
                        card_inner_rect=live_card_rect,
                    )
                # V6 Meme Pair (`setup_payoff` / `dual_corner` / `single`) OR legacy Floating Viral Meme
                elif seg.meme_pair is not None:
                    has_visual_floating_meme = render_meme_pair_frame(
                        frame_rgba=frame,
                        mp=seg.meme_pair,
                        t_sec=t_sec,
                        video_caps=react_caps,
                        layout=layout,
                        card_inner_rect=live_card_rect,
                    )
                else:
                    has_visual_floating_meme = (
                        in_reaction_win
                        and seg.reaction is not None
                        and not seg.reaction.sfx_only
                        and seg.reaction.placement != "fullscreen_cutaway"
                    )
                    if has_visual_floating_meme and seg.reaction is not None:
                        render_floating_viral_meme(
                            frame_rgba=frame,
                            rc=seg.reaction,
                            t_react=t_sec - seg.reaction.start_sec,
                            video_caps=react_caps,
                            layout=layout,
                            card_inner_rect=live_card_rect,
                        )

                if settings.showSticker and seg.stickers and not has_visual_floating_meme:
                    in_pair_payoff = bool(
                        seg.meme_pair is not None
                        and seg.meme_pair.sfx_only
                        and seg.meme_pair.payoff_start_sec <= t_sec < seg.meme_pair.payoff_end_sec
                    )
                    sfx_bounce_boost = (
                        1.18
                        if (in_pair_payoff or (in_reaction_win and seg.reaction and seg.reaction.sfx_only))
                        else 1.0
                    )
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
                            scale_x=sx_s * sfx_bounce_boost,
                            scale_y=sy_s * sfx_bounce_boost,
                            flip_x=bool(p_st.placement.flipX),
                            safe_rect=safe_rect,
                        )

            # Composite Channel Watermark cleanly inside Shorts Safe Zone on every content frame
            if wm_img is not None:
                frame.paste(wm_img, wm_pos, wm_img)

            rgb_frame = frame if frame.mode == "RGB" else frame.convert("RGB")

            # TV Glitch transition ONLY when explicitly requested (`transitionStyle == "tv_glitch_flash"`)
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
        ret = proc.wait()
        stderr_file.seek(0)
        stderr_bytes = stderr_file.read()
        if ret != 0:
            raise RuntimeError(f"FFmpeg encode failed ({ret}): {stderr_bytes.decode('utf-8', errors='ignore')}")
    finally:
        bg_provider.close()
        for cap in react_caps.values():
            cap.release()
        if proc.poll() is None:
            proc.kill()
        try:
            stderr_file.close()
        except Exception:
            pass

    if not out_mp4.is_file() or out_mp4.stat().st_size < 1024:
        raise RuntimeError("Video MP4 xuất ra không hợp lệ hoặc bị trống.")

    # V4 Pre-Export MP4 QA Gate (ffprobe A/V sync <= 0.35s + zero voice cutoff + volumedetect > -35dB)
    from backend.shared.audio_director import run_mp4_qa_gate

    final_qa = verify_audio_audible(out_mp4, min_max_db=-35.0, min_duration_sec=0.30)
    qa_gate = run_mp4_qa_gate(
        out_mp4,
        expected_voice_end_sec=expected_voice_end_sec,
        max_drift_sec=0.35,
        min_max_db=-35.0,
    )
    if not final_qa["audible"] or not qa_gate["passed"]:
        raise RuntimeError(
            f"Kiểm định QA Gate thất bại: {qa_gate['summary']} (hasAudio={final_qa['hasAudioStream']}, maxVolume={final_qa['maxDb']} dB)."
        )

    if qa_out is not None:
        qa_out.update(
            {
                "videoResolution": f"{fw}x{fh}",
                "videoOk": True,
                "qaPassed": qa_gate["passed"],
                "videoDurationSec": qa_gate["videoDurationSec"],
                "audioDurationSec": qa_gate["audioDurationSec"],
                "driftSec": qa_gate["driftSec"],
                "qaSummary": qa_gate["summary"],
                "hasAudioStream": final_qa["hasAudioStream"],
                "audioMaxDb": final_qa["maxDb"],
                "audioMeanDb": final_qa["meanDb"],
                "voiceMaxDb": voice_qa["voiceMaxDb"],
                "voiceMeanDb": voice_qa["voiceMeanDb"],
                "voiceSegmentsAudible": voice_qa["voiceSegmentsAudible"],
                "voiceSegmentsTotal": voice_qa["voiceSegmentsTotal"],
                "watermarkActive": wm_img is not None,
                "watermarkText": wm_cfg.text if wm_img is not None else None,
            }
        )

    return out_mp4, round(total_dur_sec, 2)
