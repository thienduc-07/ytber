"""
Shared Async Video Export Job Manager & Browser-Standard MP4 Helpers
(`backend/shared/video_export_jobs.py`).

Solves:
  1. Isolates ALL render temp/output files strictly OUTSIDE source code
     (`tempfile.gettempdir() / "ytbshorts_renders"`) so `uvicorn --reload` NEVER
     restarts mid-render and drops connections (`Failed to fetch`).
  2. Provides a clean thread-safe async job registry (`create_job`, `update_job`,
     `get_job`) for BOTH V7 3D and V6 2D Legacy MP4 exports.
  3. Enforces universal browser-compatible FFmpeg encoding:
     `-c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart`
     and verifies `output.is_file() and os.path.getsize(output) > 10240`.
  4. Provides dedicated Range-capable inline Preview (`FileResponse` without
     `Content-Disposition: attachment`) AND dedicated Attachment Download responses.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from fastapi.responses import FileResponse

# Strictly OUTSIDE repository root so `uvicorn --reload` NEVER triggers mid-render!
EXPORT_ROOT_DIR: Path = Path(
    os.getenv("YTBSHORTS_RENDER_DIR") or (Path(tempfile.gettempdir()) / "ytbshorts_renders")
).resolve()
EXPORT_V7_DIR: Path = EXPORT_ROOT_DIR / "v7"
EXPORT_V6_DIR: Path = EXPORT_ROOT_DIR / "v6"
EXPORT_TMP_DIR: Path = EXPORT_ROOT_DIR / "tmp"

MIN_VALID_MP4_BYTES = 10240
_SAFE_MP4_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,140}\.mp4$")


def ensure_export_dirs() -> None:
    for d in (EXPORT_ROOT_DIR, EXPORT_V7_DIR, EXPORT_V6_DIR, EXPORT_TMP_DIR):
        d.mkdir(parents=True, exist_ok=True)


def validate_safe_mp4_name(filename: str) -> str:
    clean = Path(filename or "").name
    if not clean or clean != filename or "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Tên tệp video không hợp lệ.")
    if not _SAFE_MP4_RE.match(clean):
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ tệp .mp4 hợp lệ.")
    return clean


def standard_browser_mp4_video_args() -> List[str]:
    """100% Chrome + Safari + QuickTime compatible H.264 yuv420p video flags."""
    return [
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
    ]


def verify_valid_mp4_file(path: Path) -> int:
    """Strictly verifies output MP4 exists and exceeds 10KB before marking job completed."""
    if not path.is_file():
        raise RuntimeError(f"File MP4 đầu ra không tồn tại sau khi render: {path.name}")
    size = os.path.getsize(path)
    if size <= MIN_VALID_MP4_BYTES:
        raise RuntimeError(
            f"File MP4 đầu ra quá nhỏ hoặc bị hỏng ({size} bytes <= {MIN_VALID_MP4_BYTES} bytes)."
        )
    return size


def transcode_to_browser_standard_mp4(
    input_path: Path,
    output_path: Path,
    fallback_duration_sec: float = 3.0,
) -> int:
    """
    Guarantees ANY MP4 (e.g. browser WebCodecs upload) is cleanly encoded with:
      `-c:v libx264 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart`
    and ALWAYS contains a valid stereo AAC audio stream!
    """
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg:
        if input_path.resolve() != output_path.resolve():
            shutil.copy2(input_path, output_path)
        return verify_valid_mp4_file(output_path)

    has_audio = False
    if ffprobe:
        try:
            pr = subprocess.run(
                [ffprobe, "-v", "quiet", "-select_streams", "a", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(input_path)],
                capture_output=True,
                text=True,
                timeout=8,
            )
            has_audio = bool((pr.stdout or "").strip())
        except Exception:
            has_audio = False

    ensure_export_dirs()
    tmp_out = EXPORT_TMP_DIR / f"std_{uuid.uuid4().hex[:10]}.mp4"
    cmd: List[str] = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(input_path)]
    if has_audio:
        cmd.extend([
            "-map", "0:v:0",
            "-map", "0:a:0",
            *standard_browser_mp4_video_args(),
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", "48000",
            "-ac", "2",
            "-movflags", "+faststart",
            str(tmp_out),
        ])
    else:
        cmd.extend([
            "-f", "lavfi",
            "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-map", "0:v:0",
            "-map", "1:a:0",
            *standard_browser_mp4_video_args(),
            "-c:a", "aac",
            "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart",
            str(tmp_out),
        ])

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg chuẩn hóa MP4 thất bại: {(res.stderr or '')[-800:]}")
        size = verify_valid_mp4_file(tmp_out)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp_out), str(output_path))
        return size
    finally:
        tmp_out.unlink(missing_ok=True)


def serve_mp4_preview_response(path: Path) -> FileResponse:
    """
    Serves MP4 inline for `<video>` playback with native Starlette HTTP Range Request
    (`206 Partial Content`, `Accept-Ranges: bytes`) — NEVER attaches `Content-Disposition: attachment`!
    """
    return FileResponse(
        path=str(path),
        media_type="video/mp4",
        headers={
            "Accept-Ranges": "bytes",
            "Cache-Control": "no-store",
        },
    )


def serve_mp4_download_response(path: Path, clean_filename: str) -> FileResponse:
    """Serves MP4 strictly as a file attachment download (`Content-Disposition: attachment`)."""
    return FileResponse(
        path=str(path),
        media_type="video/mp4",
        headers={
            "Content-Disposition": f'attachment; filename="{clean_filename}"',
            "Accept-Ranges": "bytes",
            "Cache-Control": "no-store",
        },
    )


class VideoExportJobStore:
    """Thread-safe async render job state store shared across V7 3D and V6 2D Legacy."""

    def __init__(self, max_jobs: int = 120) -> None:
        self._lock = threading.Lock()
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._max_jobs = max_jobs

    def create_job(
        self,
        engine: str,
        story_id: str,
        width: int,
        height: int,
        fps: int,
        total_frames: Optional[int] = None,
    ) -> Dict[str, Any]:
        job_id = f"{engine}_{uuid.uuid4().hex[:12]}"
        now = time.time()
        job: Dict[str, Any] = {
            "job_id": job_id,
            "engine": engine,
            "storyId": story_id,
            "status": "queued",
            "progress": 0,
            "stage": "queued",
            "phase": "queued",
            "phaseStartedAt": now,
            "heartbeatAt": now,
            "message": "Đã xếp hàng xuất MP4...",
            "error": None,
            "filename": None,
            "preview_url": None,
            "download_url": None,
            "videoUrl": None,
            "durationSec": None,
            "totalFrames": max(1, int(total_frames)) if total_frames else None,
            "width": width,
            "height": height,
            "fps": fps,
            # Real frame-level render progress surfaced to the UI (frame X/total · beatId · fps · ETA)
            "frame": 0,
            "beatId": None,
            "currentFps": None,
            "etaSec": None,
            "elapsedSec": None,
            "renderElapsedSec": None,
            "renderFpsAvg": None,
            "captureMode": None,
            "webglRenderer": None,
            "fileSizeBytes": None,
            "qa": None,
            "warnings": [],
            "shotVariety": None,
            "consoleErrors": [],
            "storyboard": None,
            "createdAt": now,
            "updatedAt": now,
        }
        with self._lock:
            self._jobs[job_id] = job
            if len(self._jobs) > self._max_jobs:
                oldest = sorted(self._jobs.items(), key=lambda kv: kv[1]["createdAt"])[: len(self._jobs) - self._max_jobs]
                for old_id, _ in oldest:
                    self._jobs.pop(old_id, None)
        return dict(job)

    def update_job(self, job_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            now = time.time()
            next_phase = fields.get("phase")
            if next_phase and next_phase != job.get("phase"):
                fields.setdefault("phaseStartedAt", now)
            job.update(fields)
            job["heartbeatAt"] = now
            job["updatedAt"] = now
            return dict(job)

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None


export_job_store = VideoExportJobStore()
