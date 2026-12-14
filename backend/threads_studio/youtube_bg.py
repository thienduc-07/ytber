"""YouTube Minecraft Parkour background searcher & yt-dlp downloader for Threads Reader Studio."""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .backgrounds_manager import (
    _load_meta,
    _probe_video_duration_sec,
    _save_meta,
    ensure_minecraft_starter_background,
    generate_video_thumbnail,
)
from .paths import BACKGROUNDS_DIR, THREADS_JOBS_DIR, ensure_threads_directories
from .schemas import BackgroundAssetInfo, YouTubeBgSearchResult


def _strip_ansi(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text or "").strip()


def _find_ytdlp_binary() -> Optional[Path]:
    if os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("THREADS_FORCE_YTDLP_BIN"):
        return None
    candidates = [
        Path(sys.executable).resolve().parent / "yt-dlp-bin",
        Path(__file__).resolve().parents[1] / ".venv" / "bin" / "yt-dlp-bin",
    ]
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    found = shutil.which("yt-dlp-bin")
    return Path(found) if found else None


def _extract_yt_video_id(url: str) -> Optional[str]:
    patterns = (
        r"(?:v=|/)([A-Za-z0-9_-]{11})(?:[&?/]|$)",
        r"youtu\.be/([A-Za-z0-9_-]{11})",
        r"shorts/([A-Za-z0-9_-]{11})",
    )
    for pat in patterns:
        m = re.search(pat, url or "")
        if m:
            return m.group(1)
    return None


def search_youtube_parkour(
    query: str = "minecraft game parkour no copyright gameplay",
    limit: int = 8,
) -> List[YouTubeBgSearchResult]:
    """
    Search YouTube via `yt-dlp` (`extract_flat`) returning candidate Minecraft parkour clips.
    Filters out livestreams (`is_live`) and shorts/clips under 30 seconds.
    """
    import yt_dlp

    ensure_threads_directories()
    fetch_count = max(limit * 2, 12)
    opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "ignoreerrors": True,
    }
    search_spec = f"ytsearch{fetch_count}:{query.strip() or 'minecraft game parkour no copyright gameplay'}"
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(search_spec, download=False)

    entries = (info or {}).get("entries") or []
    results: List[YouTubeBgSearchResult] = []
    for ent in entries:
        if not isinstance(ent, dict):
            continue
        if ent.get("is_live") or ent.get("live_status") in ("is_live", "is_upcoming"):
            continue
        vid = str(ent.get("id") or "").strip()
        if not vid:
            continue
        dur = float(ent.get("duration") or 0.0)
        if 0 < dur < 30:
            continue

        thumbs = ent.get("thumbnails") or []
        thumb_url = ent.get("thumbnail") or (thumbs[-1].get("url") if thumbs and isinstance(thumbs[-1], dict) else None)
        if not thumb_url:
            thumb_url = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        vid_url = ent.get("url") or f"https://www.youtube.com/watch?v={vid}"
        if not str(vid_url).startswith("http"):
            vid_url = f"https://www.youtube.com/watch?v={vid}"

        cached_file = BACKGROUNDS_DIR / f"yt_{vid}.mp4"
        results.append(
            YouTubeBgSearchResult(
                videoId=vid,
                title=str(ent.get("title") or f"Minecraft Gameplay {vid}"),
                channel=str(ent.get("channel") or ent.get("uploader") or ""),
                durationSec=round(dur, 1),
                thumbnailUrl=str(thumb_url),
                url=str(vid_url),
                alreadyDownloaded=cached_file.is_file() and cached_file.stat().st_size > 10_000,
            )
        )
        if len(results) >= limit:
            break

    return results


def download_youtube_background(
    url: str,
    custom_name: Optional[str] = None,
    max_duration_sec: int = 180,
) -> BackgroundAssetInfo:
    """
    Download up to 1080p audio-free Minecraft/gameplay video from YouTube using `yt-dlp`.
    If longer than `max_duration_sec`, skips 10s intro and slices a random 120-180s segment via FFmpeg.
    Caches cleanly as `assets/backgrounds/yt_<videoId>.mp4`.
    """
    import yt_dlp

    ensure_threads_directories()
    vid = _extract_yt_video_id(url) or hashlib.sha1(url.encode("utf-8")).hexdigest()[:11]
    out_name = f"yt_{vid}.mp4"
    out_path = BACKGROUNDS_DIR / out_name
    meta = _load_meta()

    # Return cached clip immediately if present
    if out_path.is_file() and out_path.stat().st_size > 20_000:
        entry = meta.get(out_name) or {}
        thumb = generate_video_thumbnail(out_path)
        return BackgroundAssetInfo(
            id=out_name,
            name=custom_name or str(entry.get("name") or f"YouTube Minecraft ({vid})"),
            filename=out_name,
            url=f"/api/v1/threads/backgrounds/file/{out_name}",
            videoUrl=f"/api/v1/threads/backgrounds/file/{out_name}",
            thumbnailUrl=f"/api/v1/threads/backgrounds/thumb/{thumb.name}" if thumb else None,
            category="minecraft",
            durationSec=_probe_video_duration_sec(out_path),
            isCustom=True,
            kind="video",
        )

    tmp_dir = THREADS_JOBS_DIR / f"yt_dl_{vid}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    raw_template = str(tmp_dir / f"raw_{vid}.%(ext)s")

    fmt = (
        "bestvideo[height<=1080][vcodec^=avc1][ext=mp4]/"
        "bestvideo[height<=1080][ext=mp4]/"
        "bestvideo[height<=1080]/best[height<=1080]"
    )
    title_str = custom_name or ""
    ytdlp_bin = _find_ytdlp_binary()

    def _list_ready_files() -> List[Path]:
        return [
            f for f in tmp_dir.iterdir()
            if f.is_file()
            and not f.name.endswith((".part", ".ytdl", ".temp"))
            and f.stat().st_size > 10_000
        ]

    if ytdlp_bin is not None:
        slice_dur = max(60, min(int(max_duration_sec), 180))
        base_cmd = [
            str(ytdlp_bin),
            "--no-color",
            "--no-warnings",
            "--no-playlist",
            "--retries", "2",
            "--socket-timeout", "25",
            "-f", fmt,
            "-o", raw_template,
            "--no-simulate",
            "--print", "title",
        ]
        proc = None
        if shutil.which("ffmpeg"):
            proc = subprocess.run(
                base_cmd + ["--download-sections", f"*10-{10 + slice_dur}", url],
                capture_output=True,
                text=True,
                timeout=240,
            )
            if proc.returncode != 0 or not _list_ready_files():
                for f in tmp_dir.iterdir():
                    if f.is_file():
                        f.unlink(missing_ok=True)
                proc = None
        if proc is None:
            proc = subprocess.run(
                base_cmd + [url],
                capture_output=True,
                text=True,
                timeout=240,
            )
        if not title_str and proc.stdout and proc.stdout.strip():
            title_str = proc.stdout.strip().splitlines()[-1].strip()
        downloaded_files = _list_ready_files()
        if proc.returncode != 0 and not downloaded_files:
            err = _strip_ansi(proc.stderr or proc.stdout or "Lỗi tải YouTube không xác định.")
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise RuntimeError(f"Không tải được video YouTube: {err[:240]}")
    else:
        import yt_dlp

        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "nocolor": True,
            "format": fmt,
            "outtmpl": raw_template,
            "noplaylist": True,
            "retries": 2,
            "socket_timeout": 20,
        }
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if isinstance(info, dict) and not title_str:
                    title_str = str(info.get("title") or "").strip()
        except Exception as exc:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise RuntimeError(_strip_ansi(str(exc))) from exc
        downloaded_files = _list_ready_files()
    if not downloaded_files:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise RuntimeError("Không tải được luồng video từ YouTube URL này.")

    raw_file = downloaded_files[0]
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        shutil.move(str(raw_file), str(out_path))
    else:
        raw_dur = _probe_video_duration_sec(raw_file)
        slice_dur = max(60, min(int(max_duration_sec), 180))
        ff_cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
        if raw_dur > float(max_duration_sec):
            usable_span = max(1, int(raw_dur - slice_dur - 12))
            seed = int(hashlib.md5(vid.encode()).hexdigest()[:6], 16)
            start_sec = 10 + (seed % usable_span)
            ff_cmd.extend(["-ss", str(start_sec), "-i", str(raw_file), "-t", str(slice_dur)])
        else:
            ff_cmd.extend(["-i", str(raw_file)])

        ff_cmd.extend(
            [
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(out_path),
            ]
        )
        res = subprocess.run(ff_cmd, capture_output=True, timeout=180)
        if res.returncode != 0 or not out_path.is_file():
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise RuntimeError(
                f"FFmpeg chuẩn hóa video YouTube thất bại: {res.stderr.decode('utf-8', 'ignore')[:200]}"
            )

    shutil.rmtree(tmp_dir, ignore_errors=True)
    clean_label = (title_str or f"Minecraft Parkour ({vid})")[:70]
    meta[out_name] = {"name": clean_label, "category": "minecraft", "isCustom": True}
    _save_meta(meta)

    thumb = generate_video_thumbnail(out_path)
    dur = _probe_video_duration_sec(out_path)
    return BackgroundAssetInfo(
        id=out_name,
        name=clean_label,
        filename=out_name,
        url=f"/api/v1/threads/backgrounds/file/{out_name}",
        videoUrl=f"/api/v1/threads/backgrounds/file/{out_name}",
        thumbnailUrl=f"/api/v1/threads/backgrounds/thumb/{thumb.name}" if thumb else None,
        category="minecraft",
        durationSec=dur,
        isCustom=True,
        kind="video",
    )


def pick_best_minecraft_background(preferred_id: Optional[str] = None, seed: str = "job") -> Optional[Path]:
    """
    Pick `preferred_id` if present, else pick a cached downloaded YouTube/custom Minecraft clip,
    falling back seamlessly to `minecraft_parkour_starter.mp4` when offline.
    """
    ensure_threads_directories()
    if preferred_id:
        cand = BACKGROUNDS_DIR / Path(preferred_id).name
        if cand.is_file() and cand.suffix.lower() in {".mp4", ".mov", ".webm"}:
            return cand

    yt_clips = sorted(
        f for f in BACKGROUNDS_DIR.iterdir()
        if f.is_file() and f.name.startswith("yt_") and f.suffix.lower() in {".mp4", ".mov", ".webm"}
    )
    if yt_clips:
        idx = int(hashlib.md5(seed.encode("utf-8")).hexdigest()[:6], 16) % len(yt_clips)
        return yt_clips[idx]

    other_clips = sorted(
        f for f in BACKGROUNDS_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in {".mp4", ".mov", ".webm"} and f.name != "minecraft_parkour_starter.mp4"
    )
    if other_clips:
        return other_clips[0]

    return ensure_minecraft_starter_background()
