"""Reaction Meme Cutaway manager: MP4/WebM/GIF/PNG reaction clips, thumbnails & starter memes."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter

from .fonts import get_font
from .paths import (
    REACTION_EMOTIONS,
    REACTIONS_DIR,
    REACTIONS_META_FILE,
    REACTIONS_THUMBS_DIR,
    ensure_threads_directories,
)
from .schemas import ReactionAssetInfo, ReactionEmotionType

SUPPORTED_REACTION_VIDEO_EXTS = {".mp4", ".webm", ".mov"}
SUPPORTED_REACTION_IMAGE_EXTS = {".png", ".webp", ".gif"}
SUPPORTED_REACTION_EXTS = SUPPORTED_REACTION_VIDEO_EXTS | SUPPORTED_REACTION_IMAGE_EXTS

# Default SFX paired per reaction emotion category
REACTION_DEFAULT_SFX: Dict[str, str] = {
    "laugh": "laugh_giggle.wav",
    "shock": "shock_sting.wav",
    "disgust": "bruh_drop.wav",
    "cry": "vine_boom.wav",
    "angry": "record_scratch.wav",
    "slap": "slap_cartoon.wav",
    "plot_twist": "vine_boom.wav",
}


def _load_reaction_meta() -> Dict[str, Dict[str, Any]]:
    if not REACTIONS_META_FILE.is_file():
        return {}
    try:
        data = json.loads(REACTIONS_META_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_reaction_meta(meta: Dict[str, Dict[str, Any]]) -> None:
    ensure_threads_directories()
    REACTIONS_META_FILE.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def _probe_media_info(path: Path) -> Tuple[float, bool]:
    """Return `(duration_sec, has_audio)` using `ffprobe`."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe or not path.is_file():
        return 1.6, False
    try:
        res = subprocess.run(
            [ffprobe, "-v", "quiet", "-print_format", "json", "-show_streams", "-show_format", str(path)],
            capture_output=True,
            text=True,
            timeout=6,
        )
        if res.returncode == 0 and res.stdout:
            data = json.loads(res.stdout)
            dur = float(data.get("format", {}).get("duration") or 1.6)
            has_audio = any(s.get("codec_type") == "audio" for s in (data.get("streams") or []))
            return round(max(0.5, min(4.0, dur)), 2), has_audio
    except Exception:
        pass
    return 1.6, False


def _ensure_reaction_thumbnail(path: Path, emotion: str) -> Optional[Path]:
    ensure_threads_directories()
    thumb = REACTIONS_THUMBS_DIR / f"{emotion}_{path.stem}.jpg"
    if thumb.is_file() and thumb.stat().st_size > 200:
        return thumb
    ext = path.suffix.lower()
    if ext in SUPPORTED_REACTION_IMAGE_EXTS:
        try:
            with Image.open(path) as im:
                rgb = im.convert("RGB")
                rgb.thumbnail((400, 300), Image.Resampling.LANCZOS)
                rgb.save(thumb, format="JPEG", quality=85)
            return thumb
        except Exception:
            return None
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        try:
            subprocess.run(
                [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-ss", "0.2", "-i", str(path), "-vframes", "1", "-vf", "scale=400:-2", str(thumb)],
                capture_output=True,
                timeout=10,
            )
            if thumb.is_file() and thumb.stat().st_size > 200:
                return thumb
        except Exception:
            pass
    return None


def _generate_starter_reaction_card(
    emotion: ReactionEmotionType,
    custom_label: Optional[str] = None,
    variant: int = 0,
) -> Image.Image:
    """Create bold illustrated comic-meme cutaway card (640x460) ready for viral punchlines."""
    W, H = 640, 460
    palettes = {
        "laugh": ((254, 240, 138), (245, 158, 11), "XỈU NGANG", (180, 83, 9)),
        "shock": ((186, 230, 253), (37, 99, 235), "ỦAAAA??", (30, 58, 138)),
        "disgust": ((217, 249, 157), (101, 163, 13), "Á À...", (54, 83, 20)),
        "cry": ((199, 210, 254), (79, 70, 229), "CỨU TUI TRỜI ƠI", (49, 46, 129)),
        "angry": ((254, 202, 202), (220, 38, 38), "HẾT CỨU!!", (127, 29, 29)),
        "slap": ((253, 186, 116), (234, 88, 12), "ĐỨNG HÌNH!", (124, 45, 18)),
        "plot_twist": ((233, 213, 255), (147, 51, 234), "ẢO MA CANADA!", (88, 28, 135)),
    }
    bg_c, burst_c, default_label, dark_c = palettes.get(emotion, palettes["laugh"])
    if variant == 1:
        bg_c, burst_c, dark_c = (254, 215, 170), (234, 88, 12), (124, 45, 18)
    label = custom_label or default_label

    img = Image.new("RGBA", (W, H), bg_c + (255,))
    d = ImageDraw.Draw(img)

    # Comic speed/sunburst rays
    cx, cy = W // 2, 195
    import math
    for i in range(16):
        a1 = (i * 22.5) * math.pi / 180.0
        a2 = ((i * 22.5) + 11.0) * math.pi / 180.0
        pts = [
            (cx, cy),
            (cx + 420 * math.cos(a1), cy + 420 * math.sin(a1)),
            (cx + 420 * math.cos(a2), cy + 420 * math.sin(a2)),
        ]
        d.polygon(pts, fill=burst_c + (95,))

    # Expressive cartoon meme mascot face in center
    ink = (22, 20, 24, 255)
    d.ellipse([cx - 108, cy - 108, cx + 108, cy + 108], fill=(255, 255, 255, 255), outline=ink, width=8)
    # Eyes & mouths by reaction emotion
    if emotion == "laugh":
        d.line([(cx - 64, cy - 28), (cx - 32, cy - 14), (cx - 64, cy + 2)], fill=ink, width=8)
        d.line([(cx + 64, cy - 28), (cx + 32, cy - 14), (cx + 64, cy + 2)], fill=ink, width=8)
        d.chord([cx - 56, cy + 10, cx + 56, cy + 78], start=0, end=180, fill=(225, 29, 72, 255), outline=ink, width=6)
    elif emotion in ("shock", "plot_twist"):
        d.ellipse([cx - 72, cy - 42, cx - 16, cy + 14], fill=(255, 255, 255, 255), outline=ink, width=6)
        d.ellipse([cx + 16, cy - 42, cx + 72, cy + 14], fill=(255, 255, 255, 255), outline=ink, width=6)
        d.ellipse([cx - 48, cy - 18, cx - 36, cy - 6], fill=ink)
        d.ellipse([cx + 36, cy - 18, cx + 48, cy - 6], fill=ink)
        d.ellipse([cx - 26, cy + 24, cx + 26, cy + 78], fill=(136, 19, 55, 255), outline=ink, width=6)
    elif emotion == "disgust":
        d.line([(cx - 62, cy - 24), (cx - 24, cy - 12)], fill=ink, width=8)
        d.line([(cx + 24, cy - 12), (cx + 62, cy - 24)], fill=ink, width=8)
        d.line([(cx - 42, cy + 40), (cx - 18, cy + 28), (cx, cy + 42), (cx + 20, cy + 28), (cx + 42, cy + 40)], fill=ink, width=7)
    elif emotion == "cry":
        d.ellipse([cx - 56, cy - 28, cx - 28, cy], fill=ink)
        d.ellipse([cx + 28, cy - 28, cx + 56, cy], fill=ink)
        d.rectangle([cx - 50, cy + 2, cx - 32, cy + 88], fill=(56, 189, 248, 255), outline=ink, width=4)
        d.rectangle([cx + 32, cy + 2, cx + 50, cy + 88], fill=(56, 189, 248, 255), outline=ink, width=4)
        d.arc([cx - 28, cy + 32, cx + 28, cy + 62], start=190, end=350, fill=ink, width=7)
    elif emotion == "angry":
        d.line([(cx - 70, cy - 38), (cx - 20, cy - 14)], fill=ink, width=9)
        d.line([(cx + 70, cy - 38), (cx + 20, cy - 14)], fill=ink, width=9)
        d.ellipse([cx - 52, cy - 12, cx - 32, cy + 8], fill=ink)
        d.ellipse([cx + 32, cy - 12, cx + 52, cy + 8], fill=ink)
        d.rounded_rectangle([cx - 44, cy + 26, cx + 44, cy + 62], radius=8, fill=(153, 27, 27, 255), outline=ink, width=6)
    else:  # slap
        d.line([(cx - 64, cy - 32), (cx - 32, cy - 10), (cx - 64, cy + 12)], fill=ink, width=8)
        d.ellipse([cx + 24, cy - 34, cx + 66, cy + 8], fill=(255, 255, 255, 255), outline=ink, width=6)
        d.ellipse([cx + 40, cy - 18, cx + 52, cy - 6], fill=ink)
        d.ellipse([cx - 12, cy + 26, cx + 28, cy + 56], fill=ink)

    # Bottom impact punchline caption bar
    d.rounded_rectangle([32, H - 102, W - 32, H - 22], radius=22, fill=dark_c + (245,), outline=(255, 255, 255, 255), width=4)
    f_lbl = get_font(44, "bold")
    bb = d.textbbox((0, 0), label, font=f_lbl)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    d.text(((W - tw) / 2, H - 86), label, font=f_lbl, fill=(255, 236, 120, 255))
    return img


_V4_STARTER_MEME_PACK: List[Tuple[ReactionEmotionType, str, str, int]] = [
    ("laugh", "laugh_starter_meme.png", "XỈU NGANG", 0),
    ("shock", "shock_starter_meme.png", "ỦAAAA??", 0),
    ("cry", "cry_starter_meme.png", "CỨU TUI TRỜI ƠI", 0),
    ("disgust", "disgust_starter_meme.png", "Á À...", 0),
    ("angry", "angry_starter_meme.png", "HẾT CỨU", 0),
    ("shock", "shock_nin_tho_starter_meme.png", "NÍN THỞ", 1),
    ("slap", "slap_starter_meme.png", "ĐỨNG HÌNH", 0),
    ("plot_twist", "plot_twist_starter_meme.png", "ẢO MA", 0),
]


def ensure_default_starter_reactions() -> None:
    """Populate 8 rich illustrated Vietnamese starter meme reaction graphics across all 7 categories."""
    ensure_threads_directories()
    for r_emo, fname, caption, variant in _V4_STARTER_MEME_PACK:
        r_dir = REACTIONS_DIR / r_emo
        out_png = r_dir / fname
        if not out_png.is_file():
            card = _generate_starter_reaction_card(r_emo, custom_label=caption, variant=variant)
            card.save(out_png, format="PNG")
            _ensure_reaction_thumbnail(out_png, r_emo)


def list_reaction_assets() -> List[ReactionAssetInfo]:
    ensure_default_starter_reactions()
    meta = _load_reaction_meta()
    out: List[ReactionAssetInfo] = []

    for r_emo in REACTION_EMOTIONS:
        r_dir = REACTIONS_DIR / r_emo
        for f in sorted(r_dir.iterdir()):
            if not f.is_file() or f.suffix.lower() not in SUPPORTED_REACTION_EXTS:
                continue
            rid = f"{r_emo}/{f.name}"
            em = meta.get(rid) or {}
            ext = f.suffix.lower()
            kind = "video" if ext in SUPPORTED_REACTION_VIDEO_EXTS else ("gif" if ext == ".gif" else "image")
            dur, has_aud = _probe_media_info(f) if kind == "video" else (1.6, False)
            thumb = _ensure_reaction_thumbnail(f, r_emo)
            out.append(
                ReactionAssetInfo(
                    id=rid,
                    emotion=r_emo,  # type: ignore[arg-type]
                    name=str(em.get("name") or f.stem.replace("_", " ").title()),
                    filename=f.name,
                    url=f"/api/v1/threads/reactions/file/{r_emo}/{f.name}",
                    thumbnailUrl=f"/api/v1/threads/reactions/thumb/{thumb.name}" if thumb else None,
                    kind=kind,  # type: ignore[arg-type]
                    durationSec=dur,
                    hasAudio=has_aud,
                    isCustom=bool(em.get("isCustom", False if "_starter_meme" in f.name else True)),
                    chromaKeyGreen=bool(em.get("chromaKeyGreen", False)),
                    defaultSfxId=str(em.get("sfxId") or REACTION_DEFAULT_SFX.get(r_emo, "vine_boom.wav")),
                )
            )
    return out


def resolve_reaction_for_emotion(emotion: str, index: int = 0) -> Optional[ReactionAssetInfo]:
    """Map Threads comment emotion cleanly to a matching Reaction Meme asset (preferring real uploaded memes)."""
    all_rx = list_reaction_assets()
    emo_map = {
        "laugh": "laugh",
        "shock": "shock",
        "angry": "angry",
        "sad": "cry",
        "sarcastic": "disgust",
        "thinking": "plot_twist",
        "love": "laugh",
        "neutral": "plot_twist",
    }
    target_r_emo = emotion if emotion in REACTION_EMOTIONS else emo_map.get(emotion, "laugh")
    real_matches = [r for r in all_rx if r.isCustom and r.emotion == target_r_emo]
    if real_matches:
        return real_matches[index % len(real_matches)]
    real_any = [r for r in all_rx if r.isCustom]
    if real_any:
        return real_any[index % len(real_any)]
    matches = [r for r in all_rx if r.emotion == target_r_emo]
    pool = matches or all_rx
    if not pool:
        return None
    return pool[index % len(pool)]


def resolve_real_reaction_for_emotion(emotion: str, index: int = 0) -> Optional[ReactionAssetInfo]:
    """Return ONLY real user-uploaded video/GIF/PNG memes (isCustom=True), NEVER synthetic text banners."""
    all_real = [r for r in list_reaction_assets() if r.isCustom]
    if not all_real:
        return None
    emo_map = {
        "laugh": "laugh",
        "shock": "shock",
        "angry": "angry",
        "sad": "cry",
        "sarcastic": "disgust",
        "thinking": "plot_twist",
        "love": "laugh",
        "neutral": "plot_twist",
    }
    target_r_emo = emotion if emotion in REACTION_EMOTIONS else emo_map.get(emotion, "laugh")
    matches = [r for r in all_real if r.emotion == target_r_emo]
    pool = matches or all_real
    return pool[index % len(pool)]


def save_uploaded_reaction(
    file_bytes: bytes,
    original_filename: str,
    emotion: ReactionEmotionType = "laugh",
    name: Optional[str] = None,
    chroma_key_green: bool = False,
) -> ReactionAssetInfo:
    """Upload custom `.mp4/.webm/.gif/.png/.webp` reaction meme (clips video to <= 4.0s)."""
    ensure_threads_directories()
    if emotion not in REACTION_EMOTIONS:
        emotion = "laugh"
    if len(file_bytes) > 60 * 1024 * 1024:
        raise ValueError("Reaction meme tối đa 60MB.")

    clean = Path(original_filename or "meme.png").name
    ext = Path(clean).suffix.lower()
    if ext not in SUPPORTED_REACTION_EXTS:
        raise ValueError(f"Định dạng meme không hỗ trợ ({ext}). Chỉ nhận MP4, WebM, MOV, GIF, PNG hoặc WebP.")

    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(clean).stem).strip("_") or "meme"
    uid = uuid.uuid4().hex[:6]
    r_dir = REACTIONS_DIR / emotion

    if ext in SUPPORTED_REACTION_VIDEO_EXTS:
        raw_tmp = r_dir / f"tmp_{stem}_{uid}{ext}"
        raw_tmp.write_bytes(file_bytes)
        out_name = f"{stem}_{uid}.mp4"
        out_path = r_dir / out_name
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            res = subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(raw_tmp),
                    "-t",
                    "4.0",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "21",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "128k",
                    "-movflags",
                    "+faststart",
                    str(out_path),
                ],
                capture_output=True,
                timeout=45,
            )
            raw_tmp.unlink(missing_ok=True)
            if res.returncode != 0 or not out_path.is_file():
                raise RuntimeError("Không thể xử lý clip reaction meme này bằng FFmpeg.")
        else:
            raw_tmp.rename(out_path)
        kind = "video"
        dur, has_aud = _probe_media_info(out_path)
    else:
        out_name = f"{stem}_{uid}{ext}"
        out_path = r_dir / out_name
        out_path.write_bytes(file_bytes)
        kind = "gif" if ext == ".gif" else "image"
        dur, has_aud = 1.6, False

    rid = f"{emotion}/{out_name}"
    meta = _load_reaction_meta()
    label = (name or "").strip() or Path(clean).stem.replace("_", " ").title()
    meta[rid] = {
        "name": label,
        "isCustom": True,
        "chromaKeyGreen": bool(chroma_key_green),
        "sfxId": REACTION_DEFAULT_SFX.get(emotion, "vine_boom.wav"),
    }
    _save_reaction_meta(meta)
    thumb = _ensure_reaction_thumbnail(out_path, emotion)

    return ReactionAssetInfo(
        id=rid,
        emotion=emotion,
        name=label,
        filename=out_name,
        url=f"/api/v1/threads/reactions/file/{emotion}/{out_name}",
        thumbnailUrl=f"/api/v1/threads/reactions/thumb/{thumb.name}" if thumb else None,
        kind=kind,  # type: ignore[arg-type]
        durationSec=dur,
        hasAudio=has_aud,
        isCustom=True,
        chromaKeyGreen=bool(chroma_key_green),
        defaultSfxId=meta[rid]["sfxId"],
    )


def delete_reaction_asset(reaction_id: str) -> bool:
    if not reaction_id or "/" not in reaction_id:
        raise ValueError("ID reaction không hợp lệ.")
    emo, fname = reaction_id.split("/", 1)
    if emo not in REACTION_EMOTIONS:
        raise ValueError("Thư mục cảm xúc reaction không hợp lệ.")
    clean = Path(fname).name
    if not clean or clean != fname or ".." in fname or "/" in fname or "\\" in fname:
        raise ValueError("Tên file reaction không hợp lệ.")
    target = (REACTIONS_DIR / emo / clean).resolve()
    if not target.is_relative_to(REACTIONS_DIR.resolve()) or not target.is_file():
        return False
    target.unlink()
    thumb = REACTIONS_THUMBS_DIR / f"{emo}_{target.stem}.jpg"
    if thumb.is_file():
        thumb.unlink()
    meta = _load_reaction_meta()
    if reaction_id in meta:
        meta.pop(reaction_id, None)
        _save_reaction_meta(meta)
    return True
