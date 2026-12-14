"""Gameplay / Minecraft Video Background manager: starter loop, upload, FFmpeg thumbnails & safe delete."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image, ImageDraw

from .paths import (
    BACKGROUNDS_DIR,
    BACKGROUNDS_META_FILE,
    BACKGROUNDS_THUMBS_DIR,
    ensure_threads_directories,
)
from .schemas import BackgroundAssetInfo

SUPPORTED_VIDEO_BG_EXTS = {".mp4", ".mov", ".webm"}
SUPPORTED_IMAGE_BG_EXTS = {".jpg", ".jpeg", ".png"}
SUPPORTED_BG_EXTS = SUPPORTED_VIDEO_BG_EXTS | SUPPORTED_IMAGE_BG_EXTS
MAX_BG_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB


def _load_meta() -> Dict[str, Dict[str, Any]]:
    if not BACKGROUNDS_META_FILE.is_file():
        return {}
    try:
        data = json.loads(BACKGROUNDS_META_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_meta(meta: Dict[str, Dict[str, Any]]) -> None:
    ensure_threads_directories()
    BACKGROUNDS_META_FILE.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def _probe_video_duration_sec(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe or not path.is_file():
        return 0.0
    try:
        res = subprocess.run(
            [ffprobe, "-v", "quiet", "-print_format", "json", "-show_format", str(path)],
            capture_output=True,
            text=True,
            timeout=6,
        )
        if res.returncode == 0 and res.stdout:
            return round(float(json.loads(res.stdout).get("format", {}).get("duration") or 0.0), 2)
    except Exception:
        pass
    return 0.0


def generate_video_thumbnail(video_path: Path) -> Optional[Path]:
    """Extract crisp 360px JPEG thumbnail into `.thumbs/` using FFmpeg."""
    ensure_threads_directories()
    thumb_path = BACKGROUNDS_THUMBS_DIR / f"{video_path.stem}.jpg"
    if thumb_path.is_file() and thumb_path.stat().st_size > 256:
        return thumb_path
    if video_path.suffix.lower() in SUPPORTED_IMAGE_BG_EXTS:
        try:
            with Image.open(video_path) as im:
                rgb = im.convert("RGB")
                rgb.thumbnail((360, 640), Image.Resampling.LANCZOS)
                rgb.save(thumb_path, format="JPEG", quality=84)
            return thumb_path
        except Exception:
            return None

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    for seek in ("0.5", "0.0"):
        try:
            res = subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-ss",
                    seek,
                    "-i",
                    str(video_path),
                    "-vframes",
                    "1",
                    "-vf",
                    "scale=360:-2",
                    str(thumb_path),
                ],
                capture_output=True,
                timeout=12,
            )
            if res.returncode == 0 and thumb_path.is_file() and thumb_path.stat().st_size > 256:
                return thumb_path
        except Exception:
            continue
    return None


def ensure_minecraft_starter_background() -> Optional[Path]:
    """
    Create a crisp procedural 1080x1920@30fps seamless 6s Minecraft-style Voxel Parkour loop
    in `assets/backgrounds/minecraft_parkour_starter.mp4` if no background video exists yet.
    """
    ensure_threads_directories()
    existing_videos = [
        f for f in BACKGROUNDS_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in SUPPORTED_VIDEO_BG_EXTS
    ]
    if existing_videos:
        return existing_videos[0]

    out_path = BACKGROUNDS_DIR / "minecraft_parkour_starter.mp4"
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None

    # Render crisp pixel-voxel course at 270x480 and scale 4x nearest-neighbor -> 1080x1920!
    rw, rh = 270, 480
    fps = 30
    dur = 6.0
    total_frames = int(fps * dur)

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
        f"{rw}x{rh}",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(fps),
        "-i",
        "-",
        "-vf",
        "scale=1080:1920:flags=neighbor",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "22",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(out_path),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    # Prebuild sky backdrop image cleanly
    sky = Image.new("RGB", (rw, rh))
    sd = ImageDraw.Draw(sky)
    for y in range(rh):
        u = y / float(rh)
        if u < 0.56:
            k = u / 0.56
            col = (int(58 + 72 * k), int(134 + 68 * k), int(235 + 15 * k))
        else:
            k = (u - 0.56) / 0.44
            col = (int(90 - 45 * k), int(160 - 70 * k), int(215 - 85 * k))
        sd.line([(0, y), (rw, y)], fill=col)
    # Pixel sun
    sd.rectangle([205, 42, 236, 73], fill=(255, 245, 165))
    sd.rectangle([210, 47, 231, 68], fill=(255, 252, 210))

    # Voxel block sequence (repeating mod track_len so loop at t=6.0s is 100% seamless)
    track_len = 12.0
    blocks = [
        (i * 1.5, ((i * 7) % 3 - 1) * 0.65, 0.25 * math.sin(i * 1.1), i % 4)
        for i in range(8)
    ]

    try:
        assert proc.stdin is not None
        for fi in range(total_frames):
            t = fi / float(fps)
            frame = sky.copy()
            d = ImageDraw.Draw(frame)

            # Drifting voxel clouds
            cloud_shift = (t / dur) * rw
            for cx, cy, cw in ((35, 92, 54), (140, 128, 68), (225, 76, 46)):
                px = int((cx - cloud_shift) % (rw + 70)) - 35
                d.rectangle([px, cy, px + cw, cy + 16], fill=(242, 248, 255))
                d.rectangle([px + 10, cy - 8, px + cw - 12, cy + 2], fill=(255, 255, 255))

            # Distant voxel mountains (parallax)
            for mx in range(-1, 6):
                bx = int((mx * 64 - (t / dur) * 64) % (6 * 64)) - 64
                d.rectangle([bx, 235, bx + 64, 300], fill=(74, 128, 134))
                d.rectangle([bx + 8, 223, bx + 48, 245], fill=(92, 152, 152))

            # Horizon fog floor
            d.rectangle([0, 265, rw, rh], fill=(56, 98, 122))

            # Render 3D perspective voxel parkour platforms rushing towards camera
            cam_z = (t / dur) * track_len
            jump_arc = abs(math.sin(2.0 * math.pi * (t / dur) * 4.0)) * 0.22
            render_list = []
            for bz_base, bx, by, kind in blocks:
                for cycle in (0.0, track_len, track_len * 2.0):
                    rel_z = bz_base + cycle - cam_z
                    if 0.8 <= rel_z <= 18.0:
                        render_list.append((rel_z, bx, by - jump_arc, kind))
            render_list.sort(key=lambda it: it[0], reverse=True)  # Painter's far-to-near

            for rz, bx, by, kind in render_list:
                fov = 210.0 / rz
                sx = int(rw * 0.5 + bx * fov)
                sy = int(rh * 0.56 + (0.95 + by) * fov)
                bw = max(8, int(0.88 * fov))
                bh = max(6, int(0.45 * fov))
                top_h = max(3, int(bh * 0.34))

                if kind == 3:
                    top_c, front_c, rim_c = (85, 232, 212), (48, 168, 174), (168, 255, 244)
                elif kind == 2:
                    top_c, front_c, rim_c = (250, 204, 21), (180, 122, 18), (254, 240, 138)
                else:
                    top_c, front_c, rim_c = (94, 198, 72), (124, 88, 56), (146, 232, 108)

                # Side/front soil or ore face
                d.rectangle([sx - bw // 2, sy, sx + bw // 2, sy + bh], fill=front_c, outline=(24, 28, 36))
                # Isometric-ish bright top slab
                d.rectangle([sx - bw // 2, sy - top_h, sx + bw // 2, sy + 2], fill=top_c, outline=(24, 28, 36))
                d.line([(sx - bw // 2 + 2, sy - top_h + 1), (sx + bw // 2 - 2, sy - top_h + 1)], fill=rim_c)

            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()

    if out_path.is_file() and out_path.stat().st_size > 1024:
        meta = _load_meta()
        meta[out_path.name] = {
            "name": "Minecraft Parkour Starter (Voxel Loop)",
            "category": "minecraft",
            "isCustom": False,
        }
        _save_meta(meta)
        generate_video_thumbnail(out_path)
        return out_path
    return None


def list_background_assets() -> List[BackgroundAssetInfo]:
    ensure_threads_directories()
    ensure_minecraft_starter_background()
    meta = _load_meta()
    out: List[BackgroundAssetInfo] = []

    for f in sorted(BACKGROUNDS_DIR.iterdir()):
        if not f.is_file() or f.suffix.lower() not in SUPPORTED_BG_EXTS:
            continue
        kind = "video" if f.suffix.lower() in SUPPORTED_VIDEO_BG_EXTS else "image"
        entry_meta = meta.get(f.name) or {}
        thumb = generate_video_thumbnail(f)
        thumb_url = f"/api/v1/threads/backgrounds/thumb/{thumb.name}" if thumb else None
        dur = _probe_video_duration_sec(f) if kind == "video" else 0.0
        out.append(
            BackgroundAssetInfo(
                id=f.name,
                name=str(entry_meta.get("name") or f.stem.replace("_", " ").title()),
                filename=f.name,
                url=f"/api/v1/threads/backgrounds/file/{f.name}",
                videoUrl=f"/api/v1/threads/backgrounds/file/{f.name}",
                thumbnailUrl=thumb_url,
                category=str(entry_meta.get("category") or ("minecraft" if "minecraft" in f.name.lower() else "custom")),
                durationSec=dur,
                isCustom=bool(entry_meta.get("isCustom", True if f.name != "minecraft_parkour_starter.mp4" else False)),
                kind=kind,  # type: ignore[arg-type]
            )
        )
    return out


def save_uploaded_background(
    file_bytes: bytes,
    original_filename: str,
    display_name: Optional[str] = None,
    category: str = "minecraft",
) -> BackgroundAssetInfo:
    """Validate and save user custom gameplay video (<= 200MB) + create thumbnail."""
    ensure_threads_directories()
    if len(file_bytes) > MAX_BG_UPLOAD_BYTES:
        raise ValueError("Video nền tối đa 200MB.")
    clean_name = Path(original_filename or "gameplay.mp4").name
    ext = Path(clean_name).suffix.lower()
    if ext not in SUPPORTED_VIDEO_BG_EXTS:
        raise ValueError(f"Định dạng video nền không hỗ trợ ({ext}). Chỉ nhận MP4, MOV hoặc WebM.")

    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(clean_name).stem).strip("_") or "gameplay"
    out_name = f"{stem}_{uuid.uuid4().hex[:6]}{ext}"
    out_path = (BACKGROUNDS_DIR / out_name).resolve()
    if not out_path.is_relative_to(BACKGROUNDS_DIR.resolve()):
        raise ValueError("Tên file không hợp lệ.")
    out_path.write_bytes(file_bytes)

    meta = _load_meta()
    label = (display_name or "").strip() or Path(clean_name).stem.replace("_", " ").title()
    meta[out_name] = {
        "name": label,
        "category": (category or "custom").strip().lower(),
        "isCustom": True,
    }
    _save_meta(meta)

    thumb = generate_video_thumbnail(out_path)
    dur = _probe_video_duration_sec(out_path)
    return BackgroundAssetInfo(
        id=out_name,
        name=label,
        filename=out_name,
        url=f"/api/v1/threads/backgrounds/file/{out_name}",
        videoUrl=f"/api/v1/threads/backgrounds/file/{out_name}",
        thumbnailUrl=f"/api/v1/threads/backgrounds/thumb/{thumb.name}" if thumb else None,
        category=meta[out_name]["category"],
        durationSec=dur,
        isCustom=True,
        kind="video",
    )


def delete_background_asset(bg_id: str) -> bool:
    """Safely delete a background video and its cached thumbnail."""
    clean = Path(bg_id or "").name
    if not clean or clean != bg_id or "/" in bg_id or "\\" in bg_id or ".." in bg_id:
        raise ValueError("ID background không hợp lệ.")
    target = (BACKGROUNDS_DIR / clean).resolve()
    if not target.is_relative_to(BACKGROUNDS_DIR.resolve()) or not target.is_file():
        return False
    target.unlink()
    thumb = BACKGROUNDS_THUMBS_DIR / f"{target.stem}.jpg"
    if thumb.is_file():
        thumb.unlink()
    meta = _load_meta()
    if clean in meta:
        meta.pop(clean, None)
        _save_meta(meta)
    return True
