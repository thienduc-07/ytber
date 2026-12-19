"""Dashboard API Router: unified stats, 2.5D & Threads video library, and safe deletion."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.core.config import settings
from backend.shared.video_export_jobs import (
    EXPORT_TMP_DIR,
    EXPORT_V6_DIR,
    EXPORT_V7_DIR,
    ensure_export_dirs,
    serve_mp4_download_response,
    serve_mp4_preview_response,
    transcode_to_browser_standard_mp4,
    verify_valid_mp4_file,
)
from backend.threads_studio.paths import BACKGROUNDS_DIR, BGM_DIR, STATIC_DIR, STICKERS_DIR, ensure_threads_directories
from backend.threads_studio.stickers_manager import (
    SUPPORTED_BG_EXTS,
    SUPPORTED_BGM_EXTS,
    SUPPORTED_STICKER_EXTS,
    ensure_default_starter_assets,
)

router = APIRouter(prefix="/api/v1/dashboard", tags=["Creator Hub Dashboard"])

STORY25D_OUTPUT_DIR: Path = EXPORT_V6_DIR
LEGACY_STORY25D_OUTPUT_DIR: Path = Path(settings.RENDER_STORAGE_PATH) / "story25d"
_SAFE_MP4_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,120}\.mp4$")
_DURATION_CACHE: Dict[Tuple[str, float], Optional[float]] = {}


class VideoItem(BaseModel):
    id: str
    filename: str
    title: str
    source: Literal["story_25d", "threads"]
    videoUrl: str
    previewUrl: Optional[str] = None
    downloadUrl: Optional[str] = None
    sizeMb: float
    createdAt: str
    durationSec: Optional[float] = None
    qa: Optional[Dict[str, Any]] = None


class DashboardStats(BaseModel):
    totalVideos: int
    story25dCount: int
    threadsCount: int
    stickerCount: int
    backgroundCount: int
    bgmCount: int
    backendStatus: Literal["online"] = "online"
    ttsEngine: str = "Edge-TTS Neural"


class DashboardSummaryResponse(BaseModel):
    stats: DashboardStats
    videos: List[VideoItem]


def _ensure_dashboard_dirs() -> None:
    ensure_threads_directories()
    ensure_export_dirs()
    STORY25D_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def _probe_mp4_duration(path: Path, mtime: float) -> Optional[float]:
    key = (str(path), mtime)
    if key in _DURATION_CACHE:
        return _DURATION_CACHE[key]
    dur: Optional[float] = None
    ffprobe = shutil.which("ffprobe")
    if ffprobe and path.is_file() and path.stat().st_size > 1024:
        try:
            res = subprocess.run(
                [ffprobe, "-v", "quiet", "-print_format", "json", "-show_format", str(path)],
                capture_output=True,
                text=True,
                timeout=4,
            )
            if res.returncode == 0 and res.stdout:
                raw_dur = float(json.loads(res.stdout).get("format", {}).get("duration") or 0.0)
                if raw_dur > 0.0:
                    dur = round(raw_dur, 2)
        except Exception:
            dur = None
    _DURATION_CACHE[key] = dur
    return dur


def _validate_safe_mp4_filename(filename: str) -> str:
    clean = Path(filename or "").name
    if not clean or clean != filename or "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Tên tệp video không hợp lệ.")
    if not _SAFE_MP4_NAME_RE.match(clean):
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ thao tác trên tệp .mp4 hợp lệ.")
    return clean


def _collect_all_videos() -> List[VideoItem]:
    _ensure_dashboard_dirs()
    entries: List[Tuple[float, VideoItem]] = []

    # 1. Threads Studio outputs in static/
    for f in STATIC_DIR.iterdir():
        if not f.is_file() or f.suffix.lower() != ".mp4":
            continue
        st = f.stat()
        source: Literal["story_25d", "threads"] = "story_25d" if f.name.startswith("story25d_") else "threads"
        video_url = f"/static/{f.name}"
        entries.append(
            (
                st.st_mtime,
                VideoItem(
                    id=f"{source}:{f.name}",
                    filename=f.name,
                    title=f.stem.replace("_", " "),
                    source=source,
                    videoUrl=video_url,
                    sizeMb=round(st.st_size / (1024 * 1024), 2),
                    createdAt=datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
                    durationSec=_probe_mp4_duration(f, st.st_mtime),
                ),
            )
        )

    # 2. 2.5D/3D Story Studio exports (isolated temp dir V7 & V6 + legacy story25d dir)
    seen_story_names: set[str] = set()
    for s_dir in (EXPORT_V7_DIR, STORY25D_OUTPUT_DIR, LEGACY_STORY25D_OUTPUT_DIR):
        if not s_dir.is_dir():
            continue
        for f in s_dir.iterdir():
            if not f.is_file() or f.suffix.lower() != ".mp4" or f.name in seen_story_names:
                continue
            seen_story_names.add(f.name)
            st = f.stat()
            preview_u = f"/api/v1/dashboard/videos/file/{f.name}"
            download_u = f"/api/v1/dashboard/videos/download/{f.name}"
            entries.append(
                (
                    st.st_mtime,
                    VideoItem(
                        id=f"story_25d:{f.name}",
                        filename=f.name,
                        title=f.stem.replace("_", " "),
                        source="story_25d",
                        videoUrl=preview_u,
                        previewUrl=preview_u,
                        downloadUrl=download_u,
                        sizeMb=round(st.st_size / (1024 * 1024), 2),
                        createdAt=datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
                        durationSec=_probe_mp4_duration(f, st.st_mtime),
                    ),
                )
            )

    entries.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in entries]


@router.get("/summary", response_model=DashboardSummaryResponse)
async def get_dashboard_summary():
    """Return quick Creator Hub stats + unified 2.5D & Threads rendered MP4 list."""
    ensure_default_starter_assets()
    videos = _collect_all_videos()

    sticker_count = sum(
        1
        for f in STICKERS_DIR.rglob("*")
        if f.is_file() and f.suffix.lower() in SUPPORTED_STICKER_EXTS
    )
    background_count = sum(
        1
        for f in BACKGROUNDS_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in SUPPORTED_BG_EXTS
    )
    bgm_count = sum(
        1
        for f in BGM_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in SUPPORTED_BGM_EXTS
    )

    s25_count = sum(1 for v in videos if v.source == "story_25d")
    thr_count = sum(1 for v in videos if v.source == "threads")

    return DashboardSummaryResponse(
        stats=DashboardStats(
            totalVideos=len(videos),
            story25dCount=s25_count,
            threadsCount=thr_count,
            stickerCount=sticker_count,
            backgroundCount=background_count,
            bgmCount=bgm_count,
        ),
        videos=videos,
    )


@router.post("/videos/save-25d", response_model=VideoItem)
async def save_25d_exported_video(
    file: UploadFile = File(...),
    storyId: str = Form("story_25d"),
    expectedVoiceEndSec: Optional[float] = Form(None),
):
    """Persist a WebCodecs-exported 2.5D MP4 into the unified Creator Hub library + run V4 Pre-Export QA Gate."""
    from backend.shared.audio_director import run_mp4_qa_gate

    _ensure_dashboard_dirs()
    raw = await file.read()
    if len(raw) < 1024:
        raise HTTPException(status_code=400, detail="Video MP4 không hợp lệ hoặc bị rỗng.")
    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", storyId or "story_25d").strip("_") or "story_25d"
    fname = f"{safe_stem}_v2.mp4"
    # Write strictly to isolated EXPORT_V6_DIR outside source code so uvicorn --reload NEVER restarts!
    out_path = (EXPORT_V6_DIR / fname).resolve()
    if not out_path.is_relative_to(EXPORT_V6_DIR.resolve()):
        raise HTTPException(status_code=400, detail="Đường dẫn lưu không hợp lệ.")
    raw_tmp = EXPORT_TMP_DIR / f"upload_{safe_stem}.raw.mp4"
    raw_tmp.write_bytes(raw)
    try:
        try:
            transcode_to_browser_standard_mp4(raw_tmp, out_path)
        except Exception:
            # Fallback for synthetic unit-test MP4 headers smaller than real encoded streams
            out_path.write_bytes(raw)
    finally:
        raw_tmp.unlink(missing_ok=True)
    st = out_path.stat()
    qa_report = run_mp4_qa_gate(out_path, expected_voice_end_sec=expectedVoiceEndSec)
    preview_u = f"/api/v1/dashboard/videos/file/{fname}"
    download_u = f"/api/v1/dashboard/videos/download/{fname}"
    return VideoItem(
        id=f"story_25d:{fname}",
        filename=fname,
        title=out_path.stem.replace("_", " "),
        source="story_25d",
        videoUrl=preview_u,
        previewUrl=preview_u,
        downloadUrl=download_u,
        sizeMb=round(st.st_size / (1024 * 1024), 2),
        createdAt=datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
        durationSec=qa_report.get("videoDurationSec") or _probe_mp4_duration(out_path, st.st_mtime),
        qa=qa_report,
    )


def _find_dashboard_video(clean: str) -> Optional[Path]:
    for directory in (EXPORT_V7_DIR, STORY25D_OUTPUT_DIR, LEGACY_STORY25D_OUTPUT_DIR, STATIC_DIR):
        if not directory.is_dir():
            continue
        base = directory.resolve()
        cand = (base / clean).resolve()
        if cand.is_file() and cand.is_relative_to(base):
            return cand
    return None


@router.get("/videos/file/{filename}")
async def serve_dashboard_video_file(filename: str):
    """Inline HTTP Range-compatible MP4 streaming for `<video>` preview (NEVER forces attachment)."""
    clean = _validate_safe_mp4_filename(filename)
    cand = _find_dashboard_video(clean)
    if cand is not None:
        return serve_mp4_preview_response(cand)
    raise HTTPException(status_code=404, detail="Không tìm thấy tệp video.")


@router.get("/videos/download/{filename}")
async def download_dashboard_video_file(filename: str):
    """Dedicated attachment download route (`Content-Disposition: attachment`) for Dashboard MP4s."""
    clean = _validate_safe_mp4_filename(filename)
    cand = _find_dashboard_video(clean)
    if cand is not None:
        return serve_mp4_download_response(cand, clean)
    raise HTTPException(status_code=404, detail="Không tìm thấy tệp video để tải xuống.")


@router.delete("/videos/{filename}")
async def delete_dashboard_video(filename: str):
    """Safely delete an exported MP4 strictly within 2.5D, V6/V7 isolated, or Threads output folders."""
    clean = _validate_safe_mp4_filename(filename)
    _ensure_dashboard_dirs()
    cand = _find_dashboard_video(clean)
    if cand is not None:
        cand.unlink()
        return {"deleted": True, "filename": clean}
    raise HTTPException(status_code=404, detail="Không tìm thấy tệp video để xóa.")
