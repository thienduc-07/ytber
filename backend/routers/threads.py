"""FastAPI router for Threads Reader Studio V2 (/api/v1/threads/*)."""

from __future__ import annotations

import asyncio
import json
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from backend.threads_studio.backgrounds_manager import (
    delete_background_asset,
    list_background_assets,
    save_uploaded_background,
)
from backend.threads_studio.paths import (
    BACKGROUNDS_DIR,
    BACKGROUNDS_THUMBS_DIR,
    BGM_DIR,
    EMOTIONS,
    STICKERS_DIR,
    THREADS_JOBS_DIR,
    TTS_PREVIEW_DIR,
    ensure_threads_directories,
)
from backend.threads_studio.planner import (
    COMMENTER_VOICE_PROFILES,
    EMOTION_TAGS,
    OP_VOICE_PROFILE,
    normalize_vietnamese_for_tts,
    plan_threads_items,
)
from backend.threads_studio.renderer import render_threads_video
from backend.threads_studio.schemas import (
    AssetsInventoryResponse,
    BackgroundAssetInfo,
    ElevenVoiceInfo,
    ElevenVoicesRequest,
    EmotionType,
    FetchThreadsRequest,
    FetchThreadsResponse,
    JobStatusResponse,
    OneClickRequest,
    PreviewTtsRequest,
    PreviewTtsResponse,
    RenderSettings,
    RenderThreadsRequest,
    StickerAssetInfo,
    ThreadsItem,
    ThreadsPostData,
)
from backend.threads_studio.scraper import fetch_threads_post
from backend.threads_studio.stickers_manager import (
    delete_sticker_asset,
    ensure_default_starter_assets,
    list_bgm_assets,
    list_stickers_by_emotion,
    resolve_sticker_for_emotion,
    save_uploaded_sticker,
)
from backend.threads_studio.tts_sync import (
    fetch_elevenlabs_voices,
    prepare_tts_input_text,
    synthesize_all_items,
    synthesize_item_tts,
)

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
    """Resolve user-selected stickerId cleanly for both `stickers[]` and legacy single sticker."""
    for idx, item in enumerate(items):
        for pl in item.stickers:
            if pl.stickerId and "/" in pl.stickerId:
                parts = pl.stickerId.split("/", 1)
                emo, fname = Path(parts[0]).name, Path(parts[1]).name
                cand = STICKERS_DIR / emo / fname
                if cand.is_file():
                    pl.stickerPath = str(cand)
                    pl.stickerUrl = f"/api/v1/threads/stickers/file/{emo}/{fname}"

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
            j.message = f"Đang tổng hợp giọng đọc AI ({settings.ttsConfig.provider}) cho {len(enabled)} thẻ..."
            _save_job(j)

        synth_items, tts_meta = await synthesize_all_items(
            enabled,
            work_dir=work_dir,
            on_progress=_update_tts_prog,
            tts_config=settings.ttsConfig,
        )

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
                "opCardSize": settings.opCardSize,
                "resolution": "1080x1920",
                "fps": 30,
                "postSpeed": settings.ttsConfig.postSpeed,
                "ttsProvider": settings.ttsConfig.provider,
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
            j.message = "Đang lấy dữ liệu bài viết & bình luận Threads (xử lý redirect/chống trùng)..."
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
            j.message = "Đang chuẩn hóa tiếng Việt, gắn thẻ cảm xúc & chọn Sticker vùng trống..."
            _save_job(j)

        post, est = await plan_threads_items(
            post=post,
            max_comments=req.settings.maxComments,
            target_duration_sec=req.settings.targetDurationSec,
            enable_llm=req.settings.enableLlmEmotion,
            default_wiggle=req.settings.defaultWiggleStyle,
            sticker_resolver=resolve_sticker_for_emotion,
            auto_prosody_tags=req.settings.ttsConfig.autoProsodyTags,
            auto_elongate_emphasis=req.settings.ttsConfig.autoElongateEmphasis,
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
    """Fetch OP + deduplicated comments, normalize Vietnamese, add audio tags & assign stickers."""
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
            auto_prosody_tags=req.autoProsodyTags,
            auto_elongate_emphasis=req.autoElongateEmphasis,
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
    """Render edited cards, custom voices, audio cuts, and free-space wiggling stickers into MP4."""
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
    """Return stickers grouped by emotion, BGM tracks, gameplay backgrounds, voice profiles, and 15 emotion tags."""
    ensure_default_starter_assets()
    return AssetsInventoryResponse(
        stickersByEmotion=list_stickers_by_emotion(),
        bgmList=list_bgm_assets(),
        backgrounds=list_background_assets(),
        voiceProfiles=[OP_VOICE_PROFILE, *COMMENTER_VOICE_PROFILES],
        emotionTags=EMOTION_TAGS,
    )


# ---------------------------------------------------------------------------
# Stickers Upload & Delete
# ---------------------------------------------------------------------------


@router.post("/stickers/upload", response_model=StickerAssetInfo)
async def upload_threads_sticker(
    file: UploadFile = File(...),
    emotion: EmotionType = Form("neutral"),
    applyOutline: bool = Form(True),
):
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


@router.post("/stickers/upload-batch", response_model=List[StickerAssetInfo])
async def upload_threads_stickers_batch(
    files: List[UploadFile] = File(...),
    emotion: EmotionType = Form("neutral"),
    applyOutline: bool = Form(True),
):
    """Upload multiple PNG/WebP/GIF stickers at once into an emotion library folder."""
    saved: List[StickerAssetInfo] = []
    for f in files[:20]:
        raw = await f.read()
        if not raw or len(raw) > 10 * 1024 * 1024:
            continue
        try:
            saved.append(
                save_uploaded_sticker(
                    file_bytes=raw,
                    original_filename=f.filename or "sticker.png",
                    emotion=emotion,
                    apply_outline=applyOutline,
                )
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not saved:
        raise HTTPException(status_code=400, detail="Không có file sticker hợp lệ để tải lên.")
    return saved


@router.delete("/stickers/{emotion}/{filename}")
async def delete_threads_sticker(emotion: str, filename: str):
    """Safely delete a sticker from `assets/stickers/<emotion>/<filename>`."""
    try:
        ok = delete_sticker_asset(f"{emotion}/{filename}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=404, detail="Không tìm thấy sticker cần xóa.")
    return {"deleted": True, "stickerId": f"{emotion}/{filename}"}


@router.get("/stickers/file/{emotion}/{filename}")
async def serve_sticker_file(emotion: str, filename: str):
    if emotion not in EMOTIONS:
        raise HTTPException(status_code=404, detail="Invalid emotion category")
    target = (STICKERS_DIR / emotion / Path(filename).name).resolve()
    if not target.is_file() or not target.is_relative_to(STICKERS_DIR.resolve()):
        raise HTTPException(status_code=404, detail="Sticker file not found")
    return FileResponse(path=str(target))


# ---------------------------------------------------------------------------
# Gameplay / Minecraft Video Backgrounds Upload, Thumbnails & Delete
# ---------------------------------------------------------------------------


@router.post("/backgrounds/upload", response_model=BackgroundAssetInfo)
async def upload_background_video(
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
    category: str = Form("minecraft"),
):
    """Upload custom gameplay/Minecraft `.mp4/.mov/.webm` (<=200MB) and generate thumbnail."""
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Video nền rỗng.")
    try:
        return save_uploaded_background(
            file_bytes=raw,
            original_filename=file.filename or "gameplay.mp4",
            display_name=name,
            category=category,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/backgrounds/{bg_id}")
async def delete_background_video(bg_id: str):
    """Safely delete a custom video background & its thumbnail."""
    try:
        ok = delete_background_asset(bg_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=404, detail="Không tìm thấy video nền.")
    return {"deleted": True, "bgId": bg_id}


@router.get("/backgrounds/thumb/{filename}")
async def serve_background_thumbnail(filename: str):
    target = (BACKGROUNDS_THUMBS_DIR / Path(filename).name).resolve()
    if not target.is_file() or not target.is_relative_to(BACKGROUNDS_THUMBS_DIR.resolve()):
        raise HTTPException(status_code=404, detail="Thumbnail not found")
    return FileResponse(path=str(target), media_type="image/jpeg")


@router.get("/backgrounds/file/{filename}")
async def serve_background_file(filename: str):
    target = (BACKGROUNDS_DIR / Path(filename).name).resolve()
    if not target.is_file() or not target.is_relative_to(BACKGROUNDS_DIR.resolve()):
        raise HTTPException(status_code=404, detail="Background file not found")
    return FileResponse(path=str(target))


@router.get("/bgm/file/{filename}")
async def serve_bgm_file(filename: str):
    target = (BGM_DIR / Path(filename).name).resolve()
    if not target.is_file() or not target.is_relative_to(BGM_DIR.resolve()):
        raise HTTPException(status_code=404, detail="BGM file not found")
    return FileResponse(path=str(target))


# ---------------------------------------------------------------------------
# Dual-Engine TTS Voices & Single-Comment Audio Preview + Trim/Cut Peaks
# ---------------------------------------------------------------------------


@router.post("/tts/voices", response_model=List[ElevenVoiceInfo])
async def fetch_custom_elevenlabs_voices(req: ElevenVoicesRequest):
    """Fetch user's ElevenLabs/GenMax proxy voice catalog dynamically."""
    try:
        return await fetch_elevenlabs_voices(api_key=req.apiKey, base_url=req.baseUrl)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/preview-tts", response_model=PreviewTtsResponse)
async def preview_single_comment_tts(req: PreviewTtsRequest):
    """Synthesize + CapCut post-process 1 item returning audio URL, wordTimings & waveform peaks."""
    ensure_threads_directories()
    work_dir = THREADS_JOBS_DIR / f"preview_{uuid.uuid4().hex[:8]}"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        item = req.item.model_copy(deep=True)
        wav_path, dur_ms, eng = await synthesize_item_tts(
            item=item,
            work_dir=work_dir,
            item_index=0,
            tts_config=req.ttsConfig,
        )
        preview_name = f"pv_{uuid.uuid4().hex[:10]}.wav"
        preview_path = TTS_PREVIEW_DIR / preview_name
        shutil.copy2(wav_path, preview_path)

        return PreviewTtsResponse(
            audioUrl=f"/api/v1/threads/preview-audio/{preview_name}",
            durationMs=dur_ms,
            wordTimings=item.wordTimings,
            waveformPeaks=item.waveformPeaks,
            engineUsed=eng,
            effectiveText=prepare_tts_input_text(item.ttsText or item.displayText, req.ttsConfig.provider),
        )
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


@router.get("/preview-audio/{filename}")
async def serve_tts_preview_audio(filename: str):
    target = (TTS_PREVIEW_DIR / Path(filename).name).resolve()
    if not target.is_file() or not target.is_relative_to(TTS_PREVIEW_DIR.resolve()):
        raise HTTPException(status_code=404, detail="Preview audio not found")
    return FileResponse(path=str(target), media_type="audio/wav")
