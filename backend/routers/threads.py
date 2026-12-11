"""FastAPI router for Threads Reader Studio (/api/v1/threads/*)."""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from backend.threads_studio.paths import (
    BACKGROUNDS_DIR,
    BGM_DIR,
    EMOTIONS,
    STICKERS_DIR,
    THREADS_JOBS_DIR,
    ensure_threads_directories,
)
from backend.threads_studio.planner import (
    COMMENTER_VOICE_PROFILES,
    OP_VOICE_PROFILE,
    normalize_vietnamese_for_tts,
    plan_threads_items,
)
from backend.threads_studio.renderer import render_threads_video
from backend.threads_studio.schemas import (
    AssetsInventoryResponse,
    EmotionType,
    FetchThreadsRequest,
    FetchThreadsResponse,
    JobStatusResponse,
    OneClickRequest,
    RenderSettings,
    RenderThreadsRequest,
    StickerAssetInfo,
    ThreadsItem,
    ThreadsPostData,
)
from backend.threads_studio.scraper import fetch_threads_post
from backend.threads_studio.stickers_manager import (
    ensure_default_starter_assets,
    list_background_assets,
    list_bgm_assets,
    list_stickers_by_emotion,
    resolve_sticker_for_emotion,
    save_uploaded_sticker,
)
from backend.threads_studio.tts_sync import synthesize_all_items

router = APIRouter(prefix="/api/v1/threads", tags=["Threads Reader Studio"])

_JOBS: Dict[str, JobStatusResponse] = {}
_JOB_THREADS: Dict[str, threading.Thread] = {}


def _launch_background_coro(job_id: str, coro_factory) -> None:
    """Execute async render/scrape job on a dedicated worker thread so polling & TestClient never stall."""
    def _runner():
        asyncio.run(coro_factory())

    t = threading.Thread(target=_runner, name=f"threads-job-{job_id}", daemon=True)
    _JOB_THREADS[job_id] = t
    t.start()


def _save_job(job: JobStatusResponse) -> None:
    _JOBS[job.jobId] = job
    try:
        ensure_threads_directories()
        job_file = THREADS_JOBS_DIR / f"{job.jobId}.json"
        job_file.write_text(job.model_dump_json(), encoding="utf-8")
    except Exception:
        pass


def _load_job(job_id: str) -> Optional[JobStatusResponse]:
    if job_id in _JOBS:
        return _JOBS[job_id]
    job_file = THREADS_JOBS_DIR / f"{Path(job_id).name}.json"
    if job_file.is_file():
        try:
            data = json.loads(job_file.read_text(encoding="utf-8"))
            job = JobStatusResponse(**data)
            _JOBS[job_id] = job
            return job
        except Exception:
            return None
    return None


def _rehydrate_sticker_paths(items: List[ThreadsItem]) -> None:
    """Resolve user-selected stickerId cleanly back to local sticker file paths."""
    for idx, item in enumerate(items):
        if item.stickerId and "/" in item.stickerId:
            parts = item.stickerId.split("/", 1)
            emo, fname = Path(parts[0]).name, Path(parts[1]).name
            cand = STICKERS_DIR / emo / fname
            if cand.is_file():
                item.stickerPath = str(cand)
                item.stickerUrl = f"/api/v1/threads/stickers/file/{emo}/{fname}"
                continue
        if not item.stickerPath or not Path(item.stickerPath).is_file():
            resolved = resolve_sticker_for_emotion(item.emotion, idx)
            if resolved:
                item.stickerId = resolved["id"]
                item.stickerPath = resolved["path"]
                item.stickerUrl = resolved["url"]


async def _execute_render_pipeline(
    job_id: str,
    post: ThreadsPostData,
    settings: RenderSettings,
) -> None:
    work_dir = THREADS_JOBS_DIR / f"work_{job_id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        items_all: List[ThreadsItem] = [post.op, *post.comments]
        enabled = [it for it in items_all if it.enabled]
        if not enabled:
            raise ValueError("Phải bật ít nhất 1 thẻ (OP hoặc Comment) để dựng video.")

        for it in enabled:
            if not it.ttsText.strip():
                it.ttsText = normalize_vietnamese_for_tts(it.displayText)
            if settings.defaultWiggleStyle and not it.wiggleStyle:
                it.wiggleStyle = settings.defaultWiggleStyle

        _rehydrate_sticker_paths(enabled)

        def _update_tts_prog(done_n: int, total_n: int) -> None:
            pct = 26 + int(round((done_n / max(1, total_n)) * 32))
            j = _load_job(job_id)
            if j:
                j.status = "tts"
                j.progress = pct
                j.message = f"Đang đọc thoại {done_n}/{total_n} ({enabled[done_n - 1].displayName})..."
                _save_job(j)

        j = _load_job(job_id)
        if j:
            j.status = "tts"
            j.progress = 26
            j.itemCount = len(enabled)
            j.message = f"Đang tổng hợp giọng đọc AI cho {len(enabled)} thẻ..."
            _save_job(j)

        synth_items, tts_meta = await synthesize_all_items(enabled, work_dir=work_dir, on_progress=_update_tts_prog)

        j = _load_job(job_id)
        if j:
            j.status = "rendering"
            j.progress = 60
            j.message = "Đang vẽ thẻ Threads & Sticker lắc lắc (1080x1920)..."
            j.meta.update(tts_meta)
            _save_job(j)

        def _render_progress(pct: int, msg: str) -> None:
            cur = _load_job(job_id)
            if cur:
                cur.status = "muxing" if pct >= 95 else "rendering"
                cur.progress = pct
                cur.message = msg
                _save_job(cur)

        out_mp4, dur_sec = await asyncio.to_thread(
            render_threads_video,
            post,
            synth_items,
            settings,
            job_id,
            work_dir,
            _render_progress,
        )

        done_job = _load_job(job_id) or JobStatusResponse(jobId=job_id, status="done", progress=100)
        done_job.status = "done"
        done_job.progress = 100
        done_job.message = "Hoàn tất! Video 9:16 đã sẵn sàng xem trước và tải về."
        done_job.videoUrl = f"/static/{out_mp4.name}"
        done_job.durationSec = dur_sec
        done_job.itemCount = len(synth_items)
        done_job.post = post
        done_job.meta.update(
            {
                "theme": settings.theme,
                "backgroundType": settings.backgroundType,
                "resolution": "1080x1920",
                "fps": 30,
            }
        )
        _save_job(done_job)
    except Exception as exc:
        err_job = _load_job(job_id) or JobStatusResponse(jobId=job_id, status="error", progress=0)
        err_job.status = "error"
        err_job.error = str(exc)
        err_job.message = f"Lỗi xử lý video: {exc}"
        _save_job(err_job)


async def _run_one_click_job(job_id: str, req: OneClickRequest) -> None:
    try:
        j = _load_job(job_id)
        if j:
            j.status = "fetching"
            j.progress = 10
            j.message = "Đang lấy dữ liệu bài viết & bình luận Threads..."
            _save_job(j)

        post = await fetch_threads_post(
            url=req.url,
            raw_json_or_text=req.rawJsonOrText,
            use_mock=req.useMock,
            max_comments=req.settings.maxComments,
        )

        j = _load_job(job_id)
        if j:
            j.status = "planning"
            j.progress = 20
            j.message = "Đang chuẩn hóa tiếng Việt, gán giọng đọc & chọn Sticker cảm xúc..."
            _save_job(j)

        post, est = await plan_threads_items(
            post=post,
            max_comments=req.settings.maxComments,
            target_duration_sec=req.settings.targetDurationSec,
            enable_llm=req.settings.enableLlmEmotion,
            default_wiggle=req.settings.defaultWiggleStyle,
            sticker_resolver=resolve_sticker_for_emotion,
        )

        j = _load_job(job_id)
        if j:
            j.post = post
            j.meta["estimatedDurationSec"] = est
            _save_job(j)

        await _execute_render_pipeline(job_id, post, req.settings)
    except Exception as exc:
        err_job = _load_job(job_id) or JobStatusResponse(jobId=job_id, status="error", progress=0)
        err_job.status = "error"
        err_job.error = str(exc)
        err_job.message = f"Lỗi lấy dữ liệu / tạo video: {exc}"
        _save_job(err_job)


@router.post("/fetch", response_model=FetchThreadsResponse)
async def fetch_threads_endpoint(req: FetchThreadsRequest):
    """Fetch OP + comments from Threads link (or manual/mock), normalize Vietnamese & auto-assign voices/stickers."""
    try:
        post = await fetch_threads_post(
            url=req.url,
            raw_json_or_text=req.rawJsonOrText,
            use_mock=req.useMock,
            max_comments=req.maxComments,
        )
        post, est = await plan_threads_items(
            post=post,
            max_comments=req.maxComments,
            enable_llm=req.enableLlmEmotion,
            default_wiggle=req.defaultWiggleStyle,
            sticker_resolver=resolve_sticker_for_emotion,
        )
        return FetchThreadsResponse(post=post, estimatedDurationSec=est)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/one-click", response_model=JobStatusResponse)
async def one_click_render_endpoint(req: OneClickRequest):
    """1-Click end-to-end Threads -> 9:16 MP4 job launcher."""
    if not req.useMock and not (req.url and req.url.strip()) and not (req.rawJsonOrText and req.rawJsonOrText.strip()):
        raise HTTPException(status_code=400, detail="Cần nhập link Threads, dán nội dung hoặc bật Demo Mock.")

    job_id = uuid.uuid4().hex[:10]
    job = JobStatusResponse(
        jobId=job_id,
        status="queued",
        progress=5,
        message="Đã đưa vào hàng đợi xử lý 1-Click...",
    )
    _save_job(job)
    _launch_background_coro(job_id, lambda: _run_one_click_job(job_id, req))
    return job


@router.post("/render", response_model=JobStatusResponse)
async def render_edited_threads_endpoint(req: RenderThreadsRequest):
    """Render edited cards, custom voices, and chosen wiggling stickers into 1080x1920 MP4."""
    job_id = uuid.uuid4().hex[:10]
    job = JobStatusResponse(
        jobId=job_id,
        status="queued",
        progress=15,
        message="Đang chuẩn bị render các thẻ đã chỉnh sửa...",
        post=req.post,
    )
    _save_job(job)
    _launch_background_coro(job_id, lambda: _execute_render_pipeline(job_id, req.post, req.settings))
    return job


@router.get("/jobs/{job_id}", response_model=JobStatusResponse)
async def get_threads_job_status(job_id: str):
    """Poll job rendering status, progress %, and generated MP4 `/static/...` URL."""
    job = _load_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy job {job_id}")
    return job


@router.get("/assets", response_model=AssetsInventoryResponse)
async def get_threads_assets():
    """Return available stickers grouped by emotion, BGM tracks, video backgrounds, and voice profiles."""
    ensure_default_starter_assets()
    return AssetsInventoryResponse(
        stickersByEmotion=list_stickers_by_emotion(),
        bgmList=list_bgm_assets(),
        backgrounds=list_background_assets(),
        voiceProfiles=[OP_VOICE_PROFILE, *COMMENTER_VOICE_PROFILES],
    )


@router.post("/stickers/upload", response_model=StickerAssetInfo)
async def upload_threads_sticker(
    file: UploadFile = File(...),
    emotion: EmotionType = Form("neutral"),
    applyOutline: bool = Form(True),
):
    """Upload PNG/WebP/GIF sticker, auto-add 8px white sticker border + drop shadow, and save under emotion."""
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="File rỗng.")
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File sticker tối đa 10MB.")
    try:
        return save_uploaded_sticker(
            file_bytes=raw,
            original_filename=file.filename or "sticker.png",
            emotion=emotion,
            apply_outline=applyOutline,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/stickers/file/{emotion}/{filename}")
async def serve_sticker_file(emotion: str, filename: str):
    if emotion not in EMOTIONS:
        raise HTTPException(status_code=404, detail="Invalid emotion category")
    target = (STICKERS_DIR / emotion / Path(filename).name).resolve()
    if not target.is_file() or not target.is_relative_to(STICKERS_DIR.resolve()):
        raise HTTPException(status_code=404, detail="Sticker file not found")
    return FileResponse(path=str(target))


@router.get("/bgm/file/{filename}")
async def serve_bgm_file(filename: str):
    target = (BGM_DIR / Path(filename).name).resolve()
    if not target.is_file() or not target.is_relative_to(BGM_DIR.resolve()):
        raise HTTPException(status_code=404, detail="BGM file not found")
    return FileResponse(path=str(target))


@router.get("/backgrounds/file/{filename}")
async def serve_background_file(filename: str):
    target = (BACKGROUNDS_DIR / Path(filename).name).resolve()
    if not target.is_file() or not target.is_relative_to(BACKGROUNDS_DIR.resolve()):
        raise HTTPException(status_code=404, detail="Background file not found")
    return FileResponse(path=str(target))
