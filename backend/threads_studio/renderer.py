"""9:16 1080x1920 30fps Threads Reader Studio renderer with wiggling stickers & FFmpeg mastering."""

from __future__ import annotations

import hashlib
import math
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
    extract_display_emojis,
    get_font,
    pick_card_body_font_size,
    sanitize_display_text_for_ttf,
    wrap_text_lines,
)
from .paths import BACKGROUNDS_DIR, BGM_DIR, SFX_DIR, STATIC_DIR, ensure_threads_directories
from .schemas import RenderSettings, StickerPlacement, ThreadsItem, ThreadsPostData
from .stickers_manager import ensure_default_starter_assets, load_sticker_frames, resolve_sticker_for_emotion

WIDTH = 1080
HEIGHT = 1920
FPS = 30
SAMPLE_RATE = 44100

# Strictly enforced 9:16 Reels / TikTok / YouTube Shorts Safe Zone (top >= 200, bottom <= 1520)
SAFE_LEFT = 50
SAFE_RIGHT = 950
SAFE_TOP = 200
SAFE_BOTTOM = 1520

CARD_GAP_SEC = 0.35
END_TAIL_SEC = 0.40


@dataclass
class PreparedSticker:
    frames: List[Image.Image]
    placement: StickerPlacement
    center_x: int
    center_y: int


@dataclass
class TimelineSegment:
    index: int
    item: ThreadsItem
    wav_path: Path
    start_sec: float
    audio_dur_sec: float
    end_sec: float
    card_img: Image.Image
    card_x: int
    card_y: int
    card_inner_rect: Tuple[int, int, int, int]
    stickers: List[PreparedSticker]


def _format_count(n: int) -> str:
    n = max(0, int(n or 0))
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K".replace(".0K", "K")
    return str(n)


def _create_monogram_avatar(display_name: str, username: str, size: int = 84) -> Image.Image:
    palette = [
        (99, 102, 241),
        (236, 72, 153),
        (16, 185, 129),
        (245, 158, 11),
        (59, 130, 246),
        (168, 85, 247),
    ]
    h = int(hashlib.md5((username or display_name).encode("utf-8")).hexdigest()[:6], 16)
    c1 = palette[h % len(palette)]
    c2 = tuple(max(0, c - 45) for c in c1)

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = Image.new("RGBA", (size, size), c1 + (255,))
    gd = ImageDraw.Draw(grad)
    gd.ellipse([size * 0.2, size * 0.2, size * 1.15, size * 1.15], fill=c2 + (255,))

    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
    img.paste(grad, (0, 0), mask)

    initials = "".join(p[0].upper() for p in (display_name or username or "T").split()[:2]) or "T"
    d = ImageDraw.Draw(img)
    fnt = get_font(int(size * 0.40), "bold")
    bb = d.textbbox((0, 0), initials, font=fnt)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    d.text(((size - tw) / 2 - bb[0], (size - th) / 2 - bb[1]), initials, font=fnt, fill=(255, 255, 255, 255))
    return img


def _load_circular_avatar(item: ThreadsItem, size: int = 84) -> Image.Image:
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
    return _create_monogram_avatar(item.displayName, item.username, size=size)


def _draw_verified_badge(d: ImageDraw.ImageDraw, x: int, y: int, size: int = 28) -> None:
    d.ellipse([x, y, x + size, y + size], fill=(0, 149, 246, 255))
    # White checkmark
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
    fnt = get_font(26, "semibold")

    # Heart icon + like count
    hx, hy = x, y + 6
    d.ellipse([hx, hy, hx + 13, hy + 13], fill=accent_heart)
    d.ellipse([hx + 11, hy, hx + 24, hy + 13], fill=accent_heart)
    d.polygon([(hx + 1, hy + 9), (hx + 23, hy + 9), (hx + 12, hy + 24)], fill=accent_heart)
    d.text((hx + 32, y + 1), _format_count(like_count), font=fnt, fill=text_color)

    # Comment speech bubble + reply count
    cx = x + 150
    d.ellipse([cx, y + 4, cx + 26, y + 26], outline=icon_color, width=3)
    d.polygon([(cx + 5, y + 23), (cx + 1, y + 30), (cx + 12, y + 25)], fill=icon_color)
    d.text((cx + 34, y + 1), _format_count(reply_count), font=fnt, fill=text_color)

    # Repost loop icon
    rx = x + 280
    d.rounded_rectangle([rx, y + 6, rx + 26, y + 26], radius=6, outline=icon_color, width=3)

    # Share paper-plane icon
    sx = x + 348
    d.polygon([(sx, y + 10), (sx + 26, y + 5), (sx + 16, y + 28)], outline=icon_color, width=3)


def render_threads_card_rgba(
    item: ThreadsItem,
    theme: str = "dark",
    card_width: int = 880,
) -> Image.Image:
    """
    Pre-render one ultra-crisp rounded Threads card (Light or Dark mode) with drop shadow,
    circular avatar, Threads vertical thread line, verified badge, auto-scaled Vietnamese typography,
    and interaction footer. Beat 0 OP card uses extra-large readable styling (92% safe width, 44-50px text).
    """
    is_op = item.role == "op"
    is_dark = theme == "dark"
    card_bg = (24, 24, 30, 248) if is_dark else (255, 255, 255, 252)
    border_col = (
        (255, 174, 74, 155) if (is_op and is_dark)
        else (245, 158, 11, 180) if is_op
        else (58, 58, 72, 255) if is_dark
        else (226, 232, 240, 255)
    )
    primary_text = (245, 245, 247, 255) if is_dark else (17, 24, 39, 255)
    secondary_text = (156, 163, 175, 255) if is_dark else (107, 114, 128, 255)
    thread_line_col = (63, 63, 75, 255) if is_dark else (209, 213, 219, 255)
    icon_col = (161, 161, 170, 255) if is_dark else (75, 85, 99, 255)
    heart_col = (244, 63, 94, 255)
    badge_bg = (99, 102, 241, 45) if is_dark else (99, 102, 241, 28)
    badge_fg = (165, 180, 252, 255) if is_dark else (79, 70, 229, 255)

    pad_x = 42 if is_op else 38
    pad_top = 42 if is_op else 36
    pad_bot = 38 if is_op else 34
    avatar_size = 92 if is_op else 84
    col_x = pad_x + avatar_size + 24
    text_max_w = card_width - col_x - pad_x

    # Beat 0 OP gets prominent 44-50px text; comment cards scale cleanly 36-46px
    min_sz, max_sz = (42, 50) if is_op else (36, 46)
    scratch = Image.new("RGBA", (card_width, 100), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scratch)
    font_size, body_lines, body_font = pick_card_body_font_size(
        sd, item.displayText, max_width=text_max_w, max_lines=9, min_size=min_sz, max_size=max_sz
    )

    line_height = int(round(font_size * 1.33))
    body_h = max(line_height, len(body_lines) * line_height)
    header_h = avatar_size
    footer_h = 52
    card_h = pad_top + max(header_h, 74) + 14 + body_h + 28 + footer_h + pad_bot

    shadow_pad = 24
    canvas = Image.new("RGBA", (card_width + shadow_pad * 2, card_h + shadow_pad * 2), (0, 0, 0, 0))

    # Deeper diffused shadow to clearly separate card from gameplay background
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sh_d = ImageDraw.Draw(shadow)
    sh_d.rounded_rectangle(
        [shadow_pad, shadow_pad + 12, shadow_pad + card_width, shadow_pad + card_h + 12],
        radius=34,
        fill=(0, 0, 0, 165 if is_dark else 95),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=18 if is_op else 14))
    canvas = Image.alpha_composite(canvas, shadow)

    # Card surface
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
            [ox + 32, oy + 12, ox + 150, oy + 18],
            radius=3,
            fill=(255, 174, 74, 240),
        )

    # Avatar + signature Threads vertical spine
    av = _load_circular_avatar(item, size=avatar_size)
    av_x, av_y = ox + pad_x, oy + pad_top
    card_layer.paste(av, (av_x, av_y), av)

    spine_top = av_y + avatar_size + 14
    spine_bot = oy + card_h - pad_bot - 14
    if spine_bot > spine_top + 20:
        sx = av_x + avatar_size // 2
        cd.line([(sx, spine_top), (sx, spine_bot)], fill=thread_line_col, width=4)

    # Header: DisplayName + Verified badge + CHỦ THỚT / Tác giả pill
    name_font = get_font(36 if is_op else 34, "bold")
    handle_font = get_font(26, "regular")
    clean_name = sanitize_display_text_for_ttf(item.displayName or item.username) or item.username
    cd.text((ox + col_x, av_y + 2), clean_name, font=name_font, fill=primary_text)
    nb = cd.textbbox((ox + col_x, av_y + 2), clean_name, font=name_font)
    badge_x = nb[2] + 10
    if item.isVerified:
        _draw_verified_badge(cd, badge_x, av_y + 8, size=28)
        badge_x += 36

    if is_op or item.isAuthorReply:
        pill_font = get_font(22, "bold")
        pill_txt = "CHỦ THỚT" if is_op else "Tác giả"
        pb = cd.textbbox((0, 0), pill_txt, font=pill_font)
        pw = pb[2] - pb[0] + 24
        op_pill_bg = (245, 158, 11, 45) if is_op else badge_bg
        op_pill_fg = (255, 208, 138, 255) if (is_op and is_dark) else (180, 83, 9, 255) if is_op else badge_fg
        cd.rounded_rectangle([badge_x, av_y + 5, badge_x + pw, av_y + 39], radius=12, fill=op_pill_bg)
        cd.text((badge_x + 12, av_y + 8), pill_txt, font=pill_font, fill=op_pill_fg)

    handle_str = f"@{item.username}  •  {item.timeAgo}"
    cd.text((ox + col_x, av_y + 48), sanitize_display_text_for_ttf(handle_str), font=handle_font, fill=secondary_text)

    # Body lines
    text_y = av_y + header_h + 14
    for li, line in enumerate(body_lines):
        cd.text((ox + col_x, text_y + li * line_height), line, font=body_font, fill=primary_text)

    # Footer interaction counts
    footer_y = oy + card_h - pad_bot - 36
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
) -> Optional[Image.Image]:
    """
    Pinned OP card displayed at top of Safe Zone during comment beats:
      - `large` (default): 58x58 avatar, `CHỦ THỚT` badge, 30-32px font showing up to 4 full lines!
      - `compact`: condensed 1-2 line header
      - `hidden`: returns None
    """
    if size_mode == "hidden":
        return None

    is_dark = theme == "dark"
    bg = (22, 24, 34, 232) if is_dark else (255, 255, 255, 242)
    border = (255, 174, 74, 150) if is_dark else (245, 158, 11, 180)
    title_col = (255, 208, 138, 255) if is_dark else (180, 83, 9, 255)
    body_col = (238, 242, 247, 255) if is_dark else (31, 41, 55, 255)

    av_size = 58 if size_mode == "large" else 48
    pad_x = 24
    pad_y = 20 if size_mode == "large" else 14
    col_x = pad_x + av_size + 18
    text_max_w = width - col_x - pad_x

    f_top = get_font(24 if size_mode == "large" else 21, "bold")
    f_body = get_font(30 if size_mode == "large" else 24, "regular")
    line_h = int(round((30 if size_mode == "large" else 24) * 1.35))

    scratch = Image.new("RGBA", (width, 100), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scratch)
    clean_body = sanitize_display_text_for_ttf(op.displayText) or "(Nội dung bài viết)"
    all_lines = wrap_text_lines(sd, clean_body, f_body, text_max_w)
    max_lines = 4 if size_mode == "large" else 1
    shown_lines = all_lines[:max_lines]
    if len(all_lines) > max_lines:
        shown_lines[-1] = shown_lines[-1].rstrip(" .") + "..."

    h = max(pad_y * 2 + av_size, pad_y * 2 + 38 + len(shown_lines) * line_h + 6)
    img = Image.new("RGBA", (width, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, width - 1, h - 1], radius=26, fill=bg, outline=border, width=2)

    av = _load_circular_avatar(op, size=av_size)
    img.paste(av, (pad_x, pad_y), av)

    # Top Threads vertical line stub extending toward bottom edge
    cx_av = pad_x + av_size // 2
    d.line([(cx_av, pad_y + av_size + 8), (cx_av, h - 4)], fill=(255, 174, 74, 150), width=4)

    # CHỦ THỚT badge + @username
    pill_f = get_font(19, "bold")
    pill_txt = "CHỦ THỚT"
    pb = d.textbbox((0, 0), pill_txt, font=pill_f)
    pw = pb[2] - pb[0] + 18
    d.rounded_rectangle([col_x, pad_y, col_x + pw, pad_y + 28], radius=9, fill=(245, 158, 11, 52))
    d.text((col_x + 9, pad_y + 3), pill_txt, font=pill_f, fill=title_col)

    op_handle = sanitize_display_text_for_ttf(f"@{op.username}")
    d.text((col_x + pw + 10, pad_y + 1), op_handle, font=f_top, fill=title_col)

    text_start_y = pad_y + 36
    for li, ln in enumerate(shown_lines):
        d.text((col_x, text_start_y + li * line_h), ln, font=f_body, fill=body_col)

    return img


def render_karaoke_subtitle_pill(
    item: ThreadsItem,
    local_ms: int,
    max_width: int = 840,
) -> Optional[Image.Image]:
    """Render synchronized karaoke-highlighted phrase pill cleanly inside Safe Zone."""
    timings = item.wordTimings or []
    if not timings:
        return None

    # Find active word index
    active_idx = 0
    for i, wt in enumerate(timings):
        if local_ms >= wt.startMs:
            active_idx = i
        if wt.startMs <= local_ms <= wt.endMs:
            active_idx = i
            break

    # Show sliding 4-word window around active word for crisp mobile legibility
    win_start = (active_idx // 4) * 4
    win_words = timings[win_start : win_start + 4]
    if not win_words:
        return None

    fnt = get_font(38, "bold")
    scratch = Image.new("RGBA", (max_width, 96), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scratch)
    gap = 14
    widths: List[int] = []
    for wt in win_words:
        clean_w = sanitize_display_text_for_ttf(wt.word) or wt.word
        bb = sd.textbbox((0, 0), clean_w, font=fnt)
        widths.append(max(8, bb[2] - bb[0]))

    total_w = sum(widths) + gap * max(0, len(win_words) - 1) + 48
    if total_w > max_width:
        fnt = get_font(32, "bold")
        widths = []
        for wt in win_words:
            clean_w = sanitize_display_text_for_ttf(wt.word) or wt.word
            bb = sd.textbbox((0, 0), clean_w, font=fnt)
            widths.append(max(8, bb[2] - bb[0]))
        total_w = min(max_width, sum(widths) + gap * max(0, len(win_words) - 1) + 40)

    pill_h = 74
    pill = Image.new("RGBA", (total_w, pill_h), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill)
    pd.rounded_rectangle(
        [0, 0, total_w - 1, pill_h - 1],
        radius=22,
        fill=(12, 14, 22, 215),
        outline=(255, 255, 255, 42),
        width=2,
    )

    cx = 24
    for offset, wt in enumerate(win_words):
        idx = win_start + offset
        clean_w = sanitize_display_text_for_ttf(wt.word) or wt.word
        is_active = idx == active_idx
        col = (255, 223, 0, 255) if is_active else (243, 244, 246, 235)
        pd.text(
            (cx, 16),
            clean_w,
            font=fnt,
            fill=col,
            stroke_width=3,
            stroke_fill=(10, 12, 18, 255),
        )
        cx += widths[offset] + gap

    return pill


class BackgroundProvider:
    """Provides 1080x1920 RGB backgrounds for `gradient`, `post_media`, or looping gameplay `video`."""

    def __init__(
        self,
        post: ThreadsPostData,
        settings: RenderSettings,
        job_id: str = "job",
        total_dur_sec: float = 30.0,
    ):
        self.settings = settings
        self.theme = settings.theme
        self.cap: Optional[cv2.VideoCapture] = None
        self.static_bg: Optional[Image.Image] = None
        self._start_frame_idx = 0

        if settings.backgroundType == "video":
            vid_path = self._find_video_path(settings.backgroundAsset)
            if vid_path:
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
                cand = BACKGROUNDS_DIR / settings.backgroundAsset
                if cand.is_file():
                    media_path = cand
            if media_path and media_path.is_file():
                try:
                    with Image.open(media_path) as im:
                        rgb = im.convert("RGB")
                        scale = max(WIDTH / rgb.width, HEIGHT / rgb.height)
                        nw, nh = int(round(rgb.width * scale)), int(round(rgb.height * scale))
                        resized = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
                        lx = (nw - WIDTH) // 2
                        ty = (nh - HEIGHT) // 2
                        cropped = resized.crop((lx, ty, lx + WIDTH, ty + HEIGHT))
                        blurred = cropped.filter(ImageFilter.GaussianBlur(radius=28))
                        arr = (np.asarray(blurred, dtype=np.float32) * 0.65).astype(np.uint8)
                        self.static_bg = Image.fromarray(arr)
                except Exception:
                    self.static_bg = None

        gw, gh = 180, 320
        yy, xx = np.mgrid[0:gh, 0:gw].astype(np.float32)
        self._nx = xx / gw
        self._ny = yy / gh

    @staticmethod
    def _find_video_path(asset_name: Optional[str]) -> Optional[Path]:
        if asset_name:
            cand = BACKGROUNDS_DIR / Path(asset_name).name
            if cand.is_file() and cand.suffix.lower() in {".mp4", ".mov", ".webm"}:
                return cand
        for f in sorted(BACKGROUNDS_DIR.iterdir()):
            if f.is_file() and f.suffix.lower() in {".mp4", ".mov", ".webm"}:
                return f
        return ensure_minecraft_starter_background()

    def get_frame(self, t_sec: float) -> Image.Image:
        if self.cap is not None and self.cap.isOpened():
            ok, bgr = self.cap.read()
            if not ok:
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, bgr = self.cap.read()
            if ok and bgr is not None:
                h, w = bgr.shape[:2]
                scale = max(WIDTH / w, HEIGHT / h)
                nw, nh = int(round(w * scale)), int(round(h * scale))
                resized = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
                lx = (nw - WIDTH) // 2
                ty = (nh - HEIGHT) // 2
                crop = resized[ty : ty + HEIGHT, lx : lx + WIDTH]
                # Darken 26% scrim for high card contrast over bright Minecraft blocks
                rgb_arr = (crop[:, :, ::-1].astype(np.float32) * 0.74).astype(np.uint8)
                img = Image.fromarray(rgb_arr)
                blur_lvl = getattr(self.settings, "backgroundBlur", "none")
                if blur_lvl == "light":
                    img = img.filter(ImageFilter.GaussianBlur(radius=6))
                elif blur_lvl == "medium":
                    img = img.filter(ImageFilter.GaussianBlur(radius=14))
                return img

        if self.static_bg is not None:
            return self.static_bg.copy()

        # Animated multi-blob mesh gradient (very fast on M3 CPU)
        p1 = 0.5 + 0.5 * np.sin(2.4 * self._nx + 1.8 * self._ny + t_sec * 0.55)
        p2 = 0.5 + 0.5 * np.cos(1.9 * self._nx - 2.3 * self._ny + t_sec * 0.42)
        if self.theme == "dark":
            # Deep indigo + plum + amber twilight glow
            r = 16.0 + 34.0 * p1 + 26.0 * p2 * (1.0 - self._ny * 0.4)
            g = 18.0 + 20.0 * p1 + 28.0 * p2 * 0.5
            b = 34.0 + 58.0 * p2 + 32.0 * (1.0 - p1)
        else:
            # Soft crisp pastel lavender/sky editorial canvas
            r = 216.0 + 26.0 * p1
            g = 220.0 + 24.0 * p2
            b = 236.0 + 16.0 * (1.0 - p1 * 0.3)

        small = np.stack([r, g, b], axis=-1).clip(0, 255).astype(np.uint8)
        return Image.fromarray(small).resize((WIDTH, HEIGHT), Image.Resampling.BILINEAR)

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None


def _compute_wiggle_transform(
    style: str,
    t_local: float,
    seg_dur: float,
) -> Tuple[float, float, float, float, float]:
    """
    Deterministic sticker transform: `(dx, dy, angle_deg, scale_x, scale_y)`.
    Includes snappy pop-in (0..0.25s) and pop-out (end-0.18s..end).
    """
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
    else:  # float_wobble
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
) -> Tuple[int, int]:
    """
    Resolve sticker center strictly inside `safe_rect` while avoiding `obstacle_rects`
    (Pinned OP Card, Main Comment Card text & like-bar, Subtitle pill) in `auto_free_space` mode.
    """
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
        return _clamp(custom_x_norm * WIDTH, custom_y_norm * HEIGHT)

    preset_coords: Dict[str, Tuple[float, float]] = {
        "top_left_free": (s_l + hw + 14, s_t + hh + 12),
        "top_right_free": (s_r - hw - 14, s_t + hh + 12),
        "mid_left_free": (s_l + hw + 10, (s_t + s_b) * 0.5),
        "mid_right_free": (s_r - hw - 10, (s_t + s_b) * 0.5),
        "bottom_left_free": (s_l + hw + 14, c_b + hh + 18),
        "bottom_right_free": (s_r - hw - 14, c_b + hh + 18),
        "above_subtitles": (s_r - hw - 22, s_b - 115 - hh),
        "card_top_right": (c_r - hw - 10, max(s_t + hh, c_t - hh // 2)),
        "card_bottom_right": (c_r - hw - 10, min(s_b - 110 - hh, c_b + hh // 2)),
    }
    if zone in preset_coords:
        return _clamp(*preset_coords[zone])

    # `auto_free_space`: generate rich candidate slots in real empty bands around cards & subtitles
    sub_top = s_b - 114
    candidates: List[Tuple[int, int]] = [
        # Below comment card (preferred airy zone above subtitles)
        _clamp(s_r - hw - 18, min(sub_top - hh - 10, c_b + hh + 18)),
        _clamp(s_l + hw + 18, min(sub_top - hh - 10, c_b + hh + 18)),
        _clamp((s_l + s_r) * 0.5 + 160, min(sub_top - hh - 10, c_b + hh + 18)),
        # Top corners / above Beat 0 OP card or empty right band
        _clamp(s_r - hw - 16, c_t - hh - 18),
        _clamp(s_l + hw + 16, c_t - hh - 18),
        _clamp(s_r - hw - 14, s_t + hh + 12),
        _clamp(s_l + hw + 14, s_t + hh + 12),
        # Lower edge flanking subtitles cleanly
        _clamp(s_r - hw - 12, s_b - hh - 12),
        _clamp(s_l + hw + 12, s_b - hh - 12),
    ]

    scored: List[Tuple[int, int, Tuple[int, int]]] = []
    for cand_idx, (cx, cy) in enumerate(candidates):
        s_rect = (cx - hw, cy - hh, cx + hw, cy + hh)
        overlap = sum(_rect_intersection_area(s_rect, ob) for ob in obstacle_rects)
        # Mild tie-breaker prefers spots near main card bottom/top rather than far edges
        dist_card = abs(cy - (c_t + c_b) // 2)
        scored.append((overlap, dist_card, (cx, cy)))

    scored.sort(key=lambda t: (t[0], t[1]))
    best_overlap = scored[0][0]
    zero_or_near_best = [t[2] for t in scored if t[0] <= best_overlap + 400]
    chosen = zero_or_near_best[beat_idx % len(zero_or_near_best)]
    return chosen


def _paste_transformed_sticker(
    canvas_rgba: Image.Image,
    sticker: Image.Image,
    center_x: int,
    center_y: int,
    angle_deg: float,
    scale_x: float,
    scale_y: float,
    flip_x: bool = False,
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
    px = max(SAFE_LEFT - 12, min(SAFE_RIGHT - rotated.width + 12, px))
    py = max(SAFE_TOP, min(SAFE_BOTTOM - rotated.height, py))
    canvas_rgba.paste(rotated, (px, py), rotated)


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
    conv_wav = tmp_dir / f"conv_{audio_path.stem}.wav"
    res = subprocess.run(
        [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(audio_path), "-ar", str(sr), "-ac", "2", str(conv_wav)],
        capture_output=True,
        timeout=20,
    )
    if res.returncode == 0 and conv_wav.is_file():
        return _read_wav_stereo_f32(conv_wav, sr=sr)
    return np.zeros((0, 2), dtype=np.float32)


def build_master_audio_track(
    segments: List[TimelineSegment],
    total_dur_sec: float,
    settings: RenderSettings,
    work_dir: Path,
    out_wav: Path,
) -> None:
    """
    Mix normalized multi-voice TTS speech + pop/boing/whoosh SFX + ducked BGM (-22dB)
    with 0.5s fade-in and 1.0s fade-out into a clipping-free master stereo WAV.
    """
    ensure_default_starter_assets()
    total_samples = max(SAMPLE_RATE, int(math.ceil(total_dur_sec * SAMPLE_RATE)))
    mix = np.zeros((total_samples, 2), dtype=np.float64)

    # 1. Place speech stems precisely at segment start times
    for seg in segments:
        pcm = _read_wav_stereo_f32(seg.wav_path, sr=SAMPLE_RATE)
        if len(pcm) == 0:
            continue
        start_idx = int(round(seg.start_sec * SAMPLE_RATE))
        end_idx = min(total_samples, start_idx + len(pcm))
        span = end_idx - start_idx
        if span > 0:
            mix[start_idx:end_idx] += pcm[:span] * 0.92

    # 2. Place card transition SFX & sticker boing SFX cleanly
    if settings.sfxEnabled:
        pop_pcm = _load_audio_as_stereo_f32(SFX_DIR / "pop.wav", work_dir)
        boing_pcm = _load_audio_as_stereo_f32(SFX_DIR / "boing.wav", work_dir)
        whoosh_pcm = _load_audio_as_stereo_f32(SFX_DIR / "whoosh.wav", work_dir)

        for idx, seg in enumerate(segments):
            s_idx = int(round(seg.start_sec * SAMPLE_RATE))
            sfx = pop_pcm if idx == 0 else (whoosh_pcm if len(whoosh_pcm) > 0 else pop_pcm)
            if len(sfx) > 0:
                end_i = min(total_samples, s_idx + len(sfx))
                mix[s_idx:end_i] += sfx[: end_i - s_idx] * 0.34

            if settings.showSticker and len(boing_pcm) > 0 and seg.stickers:
                b_idx = min(total_samples - 1, s_idx + int(0.08 * SAMPLE_RATE))
                end_b = min(total_samples, b_idx + len(boing_pcm))
                mix[b_idx:end_b] += boing_pcm[: end_b - b_idx] * 0.24

    # 3. Mix BGM bed ducked at bgmVolumeDb (default -22dB) with 0.5s fade-in and 1.0s fade-out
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
                gain = float(10.0 ** (float(settings.bgmVolumeDb) / 20.0))
                looped *= gain

                # 0.5s fade in, 1.0s fade out
                fi_n = min(total_samples // 2, int(0.5 * SAMPLE_RATE))
                fo_n = min(total_samples // 2, int(1.0 * SAMPLE_RATE))
                if fi_n > 0:
                    looped[:fi_n] *= np.linspace(0.0, 1.0, fi_n)[:, None]
                if fo_n > 0:
                    looped[-fo_n:] *= np.linspace(1.0, 0.0, fo_n)[:, None]
                mix += looped

    # Soft limiter preventing any peaks >= -1.0 dBFS (0.89)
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
    Assemble timeline strictly from real TTS durations, render 1080x1920@30fps frames
    with wiggling white-outlined stickers & safe-zone cards, and mux into H.264/AAC MP4.
    """
    ensure_threads_directories()
    ensure_default_starter_assets()
    work_dir.mkdir(parents=True, exist_ok=True)

    segments: List[TimelineSegment] = []
    cursor_sec = 0.0
    card_w = 880  # ~900px total (~92% safe width)
    shadow_pad = 24

    pinned_op_img = render_pinned_op_header(
        post.op,
        theme=settings.theme,
        width=card_w,
        size_mode=getattr(settings, "opCardSize", "large"),
    )
    pinned_rect = (
        (SAFE_LEFT + 10, SAFE_TOP + 6, SAFE_LEFT + 10 + pinned_op_img.width, SAFE_TOP + 6 + pinned_op_img.height)
        if pinned_op_img is not None
        else None
    )
    subtitle_rect = (SAFE_LEFT + 40, SAFE_BOTTOM - 108, SAFE_RIGHT - 40, SAFE_BOTTOM - 12)

    for idx, (item, wav_path, dur_ms) in enumerate(synthesized_items):
        dur_sec = max(0.8, float(dur_ms) / 1000.0)
        seg_dur = dur_sec + CARD_GAP_SEC
        card_img = render_threads_card_rgba(item, theme=settings.theme, card_width=card_w)

        avail_top = (SAFE_TOP + 6 + pinned_op_img.height + 28) if (idx > 0 and pinned_op_img is not None) else (SAFE_TOP + 20)
        avail_bot = SAFE_BOTTOM - (112 if settings.showSubtitles else 20)
        cy = (avail_top + avail_bot) // 2
        card_y = max(avail_top - 10, cy - card_img.height // 2)
        card_x = SAFE_LEFT + ((SAFE_RIGHT - SAFE_LEFT) - card_img.width) // 2

        card_inner_rect = (
            card_x + shadow_pad,
            card_y + shadow_pad,
            card_x + card_img.width - shadow_pad,
            card_y + card_img.height - shadow_pad,
        )

        # Resolve obstacle boxes for zero-overlap `auto_free_space` sticker layout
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

                base_target = max(96, min(320, int(round(205 * float(pl.scale or 1.0)))))
                st_frames = load_sticker_frames(st_path, target_size=base_target, apply_outline=True)
                if not st_frames:
                    continue
                sw, sh = st_frames[0].size
                cx, cy_st = resolve_sticker_center_in_free_space(
                    zone=pl.zone,
                    sticker_w=sw,
                    sticker_h=sh,
                    safe_rect=(SAFE_LEFT, SAFE_TOP, SAFE_RIGHT, SAFE_BOTTOM),
                    card_rect=card_inner_rect,
                    obstacle_rects=obstacles,
                    custom_x_norm=pl.xNorm,
                    custom_y_norm=pl.yNorm,
                    beat_idx=idx + p_idx * 3,
                )
                # Register placed sticker as obstacle for second sticker on same beat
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
                audio_dur_sec=dur_sec,
                end_sec=cursor_sec + seg_dur,
                card_img=card_img,
                card_x=card_x,
                card_y=card_y,
                card_inner_rect=card_inner_rect,
                stickers=prepared_stickers,
            )
        )
        cursor_sec += seg_dur

    total_dur_sec = cursor_sec + END_TAIL_SEC
    total_frames = max(FPS, int(math.ceil(total_dur_sec * FPS)))

    if progress_cb:
        progress_cb(62, "Đang trộn SFX và nhạc nền...")

    master_wav = work_dir / f"master_{job_id}.wav"
    build_master_audio_track(
        segments=segments,
        total_dur_sec=total_dur_sec,
        settings=settings,
        work_dir=work_dir,
        out_wav=master_wav,
    )

    bg_provider = BackgroundProvider(post=post, settings=settings, job_id=job_id, total_dur_sec=total_dur_sec)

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
        f"{WIDTH}x{HEIGHT}",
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

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    seg_idx = 0
    last_sub_key: Optional[Tuple[int, int]] = None
    cached_sub_pill: Optional[Image.Image] = None

    try:
        for f_idx in range(total_frames):
            t_sec = f_idx / float(FPS)
            while seg_idx + 1 < len(segments) and t_sec >= segments[seg_idx].end_sec:
                seg_idx += 1
            seg = segments[seg_idx]
            t_local = max(0.0, t_sec - seg.start_sec)
            seg_dur = max(0.1, seg.end_sec - seg.start_sec)

            bg_rgb = bg_provider.get_frame(t_sec)
            frame = bg_rgb.convert("RGBA")

            # Draw Pinned OP Card + Thread connector line down to active Comment Card
            if seg.index > 0 and pinned_op_img is not None and pinned_rect is not None:
                px, py = pinned_rect[0], pinned_rect[1]
                frame.paste(pinned_op_img, (px, py), pinned_op_img)
                # Soft vertical Thread connector bridge from OP card avatar spine to Comment card
                conn_x = px + 24 + 29
                conn_y1 = pinned_rect[3]
                conn_y2 = seg.card_inner_rect[1] + 6
                if conn_y2 > conn_y1 + 4:
                    cd_line = ImageDraw.Draw(frame)
                    cd_line.line([(conn_x, conn_y1), (conn_x, conn_y2)], fill=(255, 174, 74, 155), width=4)

            # Spring pop-in & smooth transition for active Threads card
            pop_t = min(1.0, t_local / 0.26)
            if pop_t < 1.0:
                s = 0.88 + 0.14 * math.sin(pop_t * math.pi * 0.65) / math.sin(math.pi * 0.65)
                if pop_t > 0.7:
                    s = 1.02 - 0.02 * ((pop_t - 0.7) / 0.3)
                cw = max(16, int(round(seg.card_img.width * s)))
                ch = max(16, int(round(seg.card_img.height * s)))
                scaled_card = seg.card_img.resize((cw, ch), Image.Resampling.BILINEAR)
                y_shift = int(round((1.0 - pop_t) * 28.0))
                dx_c = (seg.card_img.width - cw) // 2
                dy_c = (seg.card_img.height - ch) // 2 + y_shift
                frame.paste(scaled_card, (seg.card_x + dx_c, seg.card_y + dy_c), scaled_card)
            else:
                frame.paste(seg.card_img, (seg.card_x, seg.card_y), seg.card_img)

            # Synchronized lower karaoke word pill inside Safe Zone (bottom <= 1520)
            if settings.showSubtitles:
                local_ms = int(round(t_local * 1000.0))
                active_w = 0
                for wi, wt in enumerate(seg.item.wordTimings):
                    if local_ms >= wt.startMs:
                        active_w = wi
                key = (seg.index, active_w)
                if key != last_sub_key:
                    cached_sub_pill = render_karaoke_subtitle_pill(seg.item, local_ms)
                    last_sub_key = key
                if cached_sub_pill is not None:
                    sx = SAFE_LEFT + ((SAFE_RIGHT - SAFE_LEFT) - cached_sub_pill.width) // 2
                    sy = SAFE_BOTTOM - 96
                    frame.paste(cached_sub_pill, (sx, sy), cached_sub_pill)

            # Animated Wiggling White-Outlined Stickers (1-2 per beat in auto free-space or custom coordinates)
            if settings.showSticker and seg.stickers:
                for p_st in seg.stickers:
                    st_img = p_st.frames[(f_idx // 2) % len(p_st.frames)]
                    dx, dy, ang, sx_s, sy_s = _compute_wiggle_transform(
                        p_st.placement.wiggleStyle, t_local=t_local, seg_dur=seg_dur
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
                    )

            rgb_bytes = frame.convert("RGB").tobytes()
            assert proc.stdin is not None
            proc.stdin.write(rgb_bytes)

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
        if proc.poll() is None:
            proc.kill()

    if not out_mp4.is_file() or out_mp4.stat().st_size < 1024:
        raise RuntimeError("Video MP4 xuất ra không hợp lệ hoặc bị trống.")

    return out_mp4, round(total_dur_sec, 2)
