"""FastAPI router for Threads Reader Studio V3 (/api/v1/threads/*)."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from backend.shared.voice_engine import (
    get_unified_personas,
    load_unified_voice_config,
    to_threads_tts_config,
)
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
    MEDIA_CACHE_DIR,
    REACTION_EMOTIONS,
    REACTIONS_DIR,
    REACTIONS_THUMBS_DIR,
    SFX_DIR,
    STICKERS_DIR,
    THREADS_JOBS_DIR,
    THREADS_MEDIA_DIR,
    TTS_PREVIEW_DIR,
    ensure_threads_directories,
)
from backend.threads_studio.planner import (
    ALL_VOICE_PERSONAS,
    COMMENTER_VOICE_PROFILES,
    EMOTION_TAGS,
    OP_VOICE_PROFILE,
    format_tts_prosody,
    normalize_vietnamese_for_tts,
    plan_single_items_batch,
    plan_threads_items,
)
from backend.threads_studio.content_director import direct_threads_story
from backend.threads_studio.meme_library import (
    import_online_meme,
    list_meme_pair_presets,
    search_online_memes,
)
from backend.threads_studio.reactions_manager import (
    delete_reaction_asset,
    list_reaction_assets,
    resolve_reaction_for_emotion,
    resolve_real_reaction_for_emotion,
    save_uploaded_reaction,
)
from backend.threads_studio.renderer import render_threads_video
from backend.threads_studio.schemas import (
    AiDirectPlanResponse,
    AiDirectRequest,
    AssetsInventoryResponse,
    BackgroundAssetInfo,
    ElevenVoiceInfo,
    ElevenVoicesRequest,
    EmotionType,
    EnvironmentHealthResponse,
    FetchMoreCommentsRequest,
    FetchMoreCommentsResponse,
    FetchThreadsRequest,
    FetchThreadsResponse,
    JobStatusResponse,
    MemeImportOnlineRequest,
    MemePairPresetInfo,
    NormalizeTextRequest,
    NormalizeTextResponse,
    OneClickRequest,
    PreviewTtsRequest,
    PreviewTtsResponse,
    ReactionAssetInfo,
    ReactionEmotionType,
    RenderSettings,
    RenderThreadsRequest,
    SfxAssetInfo,
    StickerAssetInfo,
    ThreadsItem,
    ThreadsPostData,
    WatermarkConfig,
    YouTubeBgSearchResult,
    YouTubeDownloadRequest,
)
from backend.threads_studio.watermark_config import load_watermark_config, save_watermark_config
from backend.threads_studio.scraper import (
    dedupe_comments,
    fetch_more_threads_comments,
    fetch_threads_post,
)
from backend.threads_studio.stickers_manager import (
    delete_sticker_asset,
    ensure_default_starter_assets,
    list_bgm_assets,
    list_sfx_assets,
    list_stickers_by_emotion,
    resolve_sticker_for_emotion,
    save_uploaded_sfx,
    save_uploaded_sticker,
)
from backend.threads_studio.tts_sync import (
    fetch_elevenlabs_voices,
    prepare_tts_input_text,
    synthesize_all_items,
    synthesize_item_tts,
)
from backend.threads_studio.youtube_bg import download_youtube_background, search_youtube_parkour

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


def _rehydrate_reaction_paths(items: List[ThreadsItem]) -> None:
    """Resolve reaction punchline & V6 memePair file paths cleanly from real uploaded memes."""
    for idx, item in enumerate(items):
        # 1. Rehydrate V6 MemePair primary & secondary asset paths
        mp = getattr(item, "memePair", None)
        if mp is not None and mp.mode != "none":
            for rid_attr, path_attr, url_attr in (
                ("primaryReactionId", "primaryAssetPath", "primaryAssetUrl"),
                ("secondaryReactionId", "secondaryAssetPath", "secondaryAssetUrl"),
            ):
                rid = getattr(mp, rid_attr, None)
                if rid and "/" in rid:
                    ep, fn = rid.split("/", 1)
                    cand = REACTIONS_DIR / Path(ep).name / Path(fn).name
                    if cand.is_file():
                        setattr(mp, path_attr, str(cand))
                        setattr(mp, url_attr, f"/api/v1/threads/reactions/file/{Path(ep).name}/{Path(fn).name}")

        # 2. Rehydrate legacy single reactionPunchline
        rp = getattr(item, "reactionPunchline", None)
        if rp is None or not rp.enabled:
            continue
        if rp.reactionId == "smart_sfx_only":
            rp.assetPath = None
            rp.assetUrl = None
            continue
        if rp.assetId and "/" in rp.assetId:
            emo_p, fn_p = rp.assetId.split("/", 1)
            cand = REACTIONS_DIR / Path(emo_p).name / Path(fn_p).name
            if cand.is_file():
                rp.assetPath = str(cand)
                rp.assetUrl = f"/api/v1/threads/reactions/file/{Path(emo_p).name}/{Path(fn_p).name}"
                continue
        if not rp.assetPath or not Path(rp.assetPath).is_file():
            found = resolve_real_reaction_for_emotion(rp.emotion or item.emotion or "laugh", index=idx)
            if found:
                rp.assetId = found.id
                rp.assetPath = found.filePath
                rp.assetUrl = found.url
                rp.type = found.type


async def _execute_render_pipeline(
    job_id: str,
    post: ThreadsPostData,
    settings: RenderSettings,
) -> None:
    work_dir = THREADS_JOBS_DIR / f"work_{job_id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        # Final pre-render deduplication guard on active comments (0% duplicate ID or text in output MP4!)
        enabled_comments_raw = [c for c in post.comments if c.enabled]
        deduped_enabled_comments = dedupe_comments(post.op, enabled_comments_raw)
        enabled: List[ThreadsItem] = ([post.op] if post.op.enabled else []) + deduped_enabled_comments
        if not enabled:
            raise ValueError("Phải bật ít nhất 1 thẻ (OP hoặc Comment) để dựng video.")

        effective_tts_cfg = to_threads_tts_config(load_unified_voice_config(), override=settings.ttsConfig)
        custom_dict = getattr(effective_tts_cfg, "customPronunciationDict", None) or {}
        for it in enabled:
            if not it.ttsText.strip():
                it.ttsText = normalize_vietnamese_for_tts(it.displayText, extra_dict=custom_dict)
            if settings.defaultWiggleStyle and not it.wiggleStyle:
                it.wiggleStyle = settings.defaultWiggleStyle

        _rehydrate_sticker_paths(enabled)
        _rehydrate_reaction_paths(enabled)
        # Rehydrate V6.1 attached media paths from preview URLs cleanly
        for it in enabled:
            resolved_media: List[str] = []
            for p_str in list(it.localMediaPaths or []):
                p = Path(p_str)
                if p.is_file():
                    resolved_media.append(str(p))
            for u_str in list(it.mediaPreviewUrls or []):
                fname = Path(str(u_str).split("?")[0]).name
                cand = THREADS_MEDIA_DIR / fname
                if not cand.is_file():
                    cand = MEDIA_CACHE_DIR / fname
                if cand.is_file() and str(cand) not in resolved_media:
                    resolved_media.append(str(cand))
            it.localMediaPaths = resolved_media

        res_str = "1920x1080" if getattr(settings, "aspectRatio", "9:16") == "16:9" else "1080x1920"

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
            j.message = f"Đang tổng hợp giọng đọc AI ({effective_tts_cfg.provider}) cho {len(enabled)} thẻ..."
            _save_job(j)

        synth_items, tts_meta = await synthesize_all_items(
            enabled,
            work_dir=work_dir,
            on_progress=_update_tts_prog,
            tts_config=effective_tts_cfg,
        )

        j = _load_job(job_id)
        if j:
            j.status = "rendering"
            j.progress = 60
            j.message = f"Đang vẽ thẻ Threads & Cặp Meme ({res_str})..."
            j.meta.update(tts_meta)
            _save_job(j)

        def _render_progress(pct: int, msg: str) -> None:
            cur = _load_job(job_id)
            if cur:
                cur.status = "muxing" if pct >= 95 else "rendering"
                cur.progress = pct
                cur.message = msg
                _save_job(cur)

        qa_summary: Dict[str, Any] = {}
        out_mp4, dur_sec = await asyncio.to_thread(
            render_threads_video,
            post,
            synth_items,
            settings,
            job_id,
            work_dir,
            _render_progress,
            qa_summary,
        )

        done_job = _load_job(job_id) or JobStatusResponse(jobId=job_id, status="done", progress=100)
        done_job.status = "done"
        done_job.progress = 100
        ar = getattr(settings, "aspectRatio", "9:16") or "9:16"
        done_job.message = f"Hoàn tất! Video {ar} ({res_str}) đã kiểm định âm thanh ({qa_summary.get('audioMeanDb', -16)} dB) & sẵn sàng tải về."
        done_job.videoUrl = f"/static/{out_mp4.name}"
        done_job.durationSec = dur_sec
        done_job.itemCount = len(synth_items)
        done_job.post = post
        done_job.audioQa = qa_summary
        done_job.meta.update(
            {
                "theme": settings.theme,
                "aspectRatio": ar,
                "hideThreadId": bool(getattr(settings, "hideThreadId", True)),
                "enableTopicHook": bool(getattr(settings, "enableTopicHook", False)),
                "enableTvStaticOutro": bool(getattr(settings, "enableTvStaticOutro", False)),
                "transitionStyle": getattr(settings, "transitionStyle", "clean_pop"),
                "backgroundType": settings.backgroundType,
                "opCardSize": settings.opCardSize,
                "resolution": res_str,
                "fps": 30,
                "postSpeed": effective_tts_cfg.postSpeed,
                "ttsProvider": effective_tts_cfg.provider,
                "audioQa": qa_summary,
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
            prefer_adam_op=getattr(req.settings, "preferAdamOp", False),
            custom_pronunciation_dict=getattr(req.settings.ttsConfig, "customPronunciationDict", None),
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
            prefer_adam_op=req.preferAdamOp,
            custom_pronunciation_dict=req.customPronunciationDict,
        )
        return FetchThreadsResponse(post=post, estimatedDurationSec=est)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi lấy dữ liệu Threads: {exc}") from exc


@router.post("/fetch-more", response_model=FetchMoreCommentsResponse)
async def fetch_more_threads_comments_endpoint(req: FetchMoreCommentsRequest):
    """Deep-scroll Threads post to pull strictly unseen, non-excluded comments ready for reroll/append."""
    try:
        fresh, total_scraped, resolved_url, warnings = await fetch_more_threads_comments(
            url=req.url,
            existing_ids=req.existingIds,
            excluded_ids=req.excludedIds,
            existing_fingerprints=req.existingFingerprints,
            excluded_fingerprints=req.excludedFingerprints,
            limit=req.limit,
        )
        planned_fresh = await plan_single_items_batch(
            fresh,
            enable_llm=False,
            sticker_resolver=resolve_sticker_for_emotion,
            auto_prosody_tags=req.autoProsodyTags,
            auto_elongate_emphasis=req.autoElongateEmphasis,
            custom_pronunciation_dict=req.customPronunciationDict,
            start_idx=max(1, len(req.existingIds)),
        )
        return FetchMoreCommentsResponse(
            newComments=planned_fresh,
            totalScraped=total_scraped,
            resolvedUrl=resolved_url,
            warnings=warnings,
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Lỗi cào thêm bình luận: {exc}") from exc


@router.post("/normalize-text", response_model=NormalizeTextResponse)
async def normalize_threads_text_endpoint(req: NormalizeTextRequest):
    """Auto-expand Vietnamese Threads slang & user custom pronunciation dictionary into natural TTS text."""
    try:
        base = normalize_vietnamese_for_tts(req.text, extra_dict=req.customPronunciationDict)
        if req.autoProsodyTags:
            base = format_tts_prosody(base, emotion=req.emotion or "neutral", auto_prosody_tags=True)
        return NormalizeTextResponse(ttsText=base)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi chuẩn hóa văn bản TTS: {exc}") from exc


@router.get("/watermark", response_model=WatermarkConfig)
async def get_channel_watermark():
    """Return persistent channel watermark config shared between Dashboard and Threads Studio."""
    try:
        return load_watermark_config()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi đọc cấu hình Watermark: {exc}") from exc


@router.put("/watermark", response_model=WatermarkConfig)
async def update_channel_watermark(cfg: WatermarkConfig):
    """Save channel watermark config persistently to `assets/watermark_config.json`."""
    try:
        return save_watermark_config(cfg)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi lưu cấu hình Watermark: {exc}") from exc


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


@router.get("/health", response_model=EnvironmentHealthResponse)
async def get_threads_environment_health():
    """Check runtime readiness for Playwright/Chromium, yt-dlp, and FFmpeg with copyable 1-line install command."""
    pw_ok = importlib.util.find_spec("playwright") is not None
    yt_ok = importlib.util.find_spec("yt_dlp") is not None
    ff_ok = shutil.which("ffmpeg") is not None

    chromium_ready = False
    if pw_ok:
        for base_dir in (
            Path.home() / "Library" / "Caches" / "ms-playwright",
            Path.home() / ".cache" / "ms-playwright",
        ):
            if base_dir.is_dir() and any(
                p.is_dir() and p.name.startswith("chromium") for p in base_dir.iterdir()
            ):
                chromium_ready = True
                break

    missing: List[str] = []
    if not pw_ok:
        missing.append("playwright")
    if not chromium_ready:
        missing.append("playwright-chromium")
    if not yt_ok:
        missing.append("yt-dlp")
    if not ff_ok:
        missing.append("ffmpeg")

    cmd_parts: List[str] = []
    if not pw_ok or not yt_ok:
        pkgs = " ".join([x for x in ("playwright" if not pw_ok else "", "yt-dlp" if not yt_ok else "") if x])
        cmd_parts.append(f"backend/.venv/bin/pip install {pkgs}")
    if not chromium_ready:
        cmd_parts.append("backend/.venv/bin/playwright install chromium")
    if not ff_ok:
        cmd_parts.append("brew install ffmpeg")
    install_cmd = " && ".join(cmd_parts) if cmd_parts else "backend/.venv/bin/pip install playwright yt-dlp && backend/.venv/bin/playwright install chromium"

    return EnvironmentHealthResponse(
        playwrightInstalled=pw_ok,
        chromiumReady=chromium_ready,
        ytDlpInstalled=yt_ok,
        ytDlpReady=yt_ok,
        ffmpegReady=ff_ok,
        missing=missing,
        installCommand=install_cmd,
    )


@router.get("/assets", response_model=AssetsInventoryResponse)
async def get_threads_assets():
    """Return stickers, reactions, 6 viral meme pair presets, SFX, BGM tracks, backgrounds, 12 unified personas & 15 emotion tags."""
    ensure_default_starter_assets()
    return AssetsInventoryResponse(
        stickersByEmotion=list_stickers_by_emotion(),
        bgmList=list_bgm_assets(),
        sfxList=list_sfx_assets(),
        backgrounds=list_background_assets(),
        reactions=list_reaction_assets(),
        memePairPresets=list_meme_pair_presets(),
        voiceProfiles=get_unified_personas(),
        emotionTags=EMOTION_TAGS,
    )


# ---------------------------------------------------------------------------
# V6 AI Content & Pacing Director + Online Meme Library & Pairs
# ---------------------------------------------------------------------------


@router.post("/ai-direct", response_model=AiDirectPlanResponse)
async def ai_direct_threads_story(req: AiDirectRequest):
    """Analyze OP + strictly verified real comments and propose a catchy pacing, ordering, persona & Meme Pair plan."""
    try:
        return await asyncio.to_thread(
            direct_threads_story,
            req.post,
            req.angle,
            req.variationSeed,
            req.enableLlm,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi AI Content Director: {exc}") from exc


@router.get("/memes/pairs", response_model=List[MemePairPresetInfo])
async def get_viral_meme_pairs():
    """Return the 6 classic Viral Meme Pair Presets (`setup_payoff` & `dual_corner`)."""
    return list_meme_pair_presets()


@router.get("/memes/search-online")
async def search_online_memes_endpoint(
    q: str = Query(""),
    emotion: Optional[str] = Query(None),
    source: str = Query("all"),
    tenorApiKey: Optional[str] = Query(None),
    giphyApiKey: Optional[str] = Query(None),
    limit: int = Query(12, ge=1, le=24),
):
    """Search transparent stickers (Tenor/GIPHY), curated 6-emotion catalog, or YouTube Green-Screen memes."""
    try:
        return await search_online_memes(
            query=q,
            emotion=emotion,
            source=source,
            tenor_api_key=tenorApiKey,
            giphy_api_key=giphyApiKey,
            limit=limit,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi tìm kiếm kho Meme online: {exc}") from exc


@router.post("/memes/import-online", response_model=ReactionAssetInfo)
async def import_online_meme_endpoint(req: MemeImportOnlineRequest):
    """Import a transparent meme (GIF/WebP/PNG) or YouTube Green-Screen clip (2–3s) into local library."""
    try:
        return await import_online_meme(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi nhập Meme online: {exc}") from exc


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
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi tạo bản nghe thử TTS: {exc}") from exc
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


@router.get("/sfx/file/{filename}")
async def serve_sfx_file(filename: str):
    ensure_default_starter_assets()
    target = (SFX_DIR / Path(filename).name).resolve()
    if not target.is_file() or not target.is_relative_to(SFX_DIR.resolve()):
        raise HTTPException(status_code=404, detail="SFX file not found")
    return FileResponse(path=str(target))


@router.post("/sfx/upload", response_model=SfxAssetInfo)
async def upload_threads_sfx(
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
):
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="File SFX rỗng.")
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File SFX tối đa 8MB.")
    try:
        return save_uploaded_sfx(raw, file.filename or "sfx.wav", display_name=name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi tải lên SFX: {exc}") from exc


# ---------------------------------------------------------------------------
# YouTube Minecraft Background Search & Download
# ---------------------------------------------------------------------------


@router.get("/backgrounds/youtube-search", response_model=List[YouTubeBgSearchResult])
async def youtube_search_minecraft_backgrounds(
    q: str = Query("minecraft game parkour no copyright gameplay"),
    limit: int = Query(8, ge=1, le=15),
):
    try:
        return await asyncio.to_thread(search_youtube_parkour, query=q, limit=limit)
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi tìm kiếm YouTube Minecraft: {exc}") from exc


@router.post("/backgrounds/youtube-download", response_model=BackgroundAssetInfo)
async def youtube_download_minecraft_background(req: YouTubeDownloadRequest):
    if not req.url or not req.url.strip():
        raise HTTPException(status_code=400, detail="Thiếu URL video YouTube.")
    try:
        return await asyncio.to_thread(
            download_youtube_background,
            req.url.strip(),
            req.customName or req.name,
            req.maxDurationSec,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi tải video YouTube: {exc}") from exc


@router.post("/backgrounds/youtube-quick-minecraft", response_model=BackgroundAssetInfo)
async def youtube_quick_download_minecraft_parkour():
    """1-Click auto-search & download 1 vibrant 3D Minecraft Parkour clip from YouTube into local library."""
    try:
        results = await asyncio.to_thread(
            search_youtube_parkour,
            query="minecraft game parkour shaders no copyright gameplay 1080p",
            limit=5,
        )
        if not results:
            raise RuntimeError("Không tìm thấy clip Minecraft Parkour phù hợp trên YouTube.")
        chosen = results[0]
        return await asyncio.to_thread(
            download_youtube_background,
            chosen.url,
            chosen.title[:50],
            180,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi tải nhanh Minecraft Parkour 3D: {exc}") from exc


# ---------------------------------------------------------------------------
# Reaction Meme Cutaways (`assets/reactions/<emotion>/`)
# ---------------------------------------------------------------------------


@router.get("/reactions", response_model=List[ReactionAssetInfo])
async def list_threads_reactions():
    return list_reaction_assets()


@router.post("/reactions/upload", response_model=ReactionAssetInfo)
async def upload_threads_reaction(
    file: UploadFile = File(...),
    emotion: ReactionEmotionType = Form("laugh"),
    name: Optional[str] = Form(None),
    chromaKeyGreen: bool = Form(False),
):
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="File reaction meme rỗng.")
    if len(raw) > 35 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File reaction meme tối đa 35MB.")
    try:
        return await asyncio.to_thread(
            save_uploaded_reaction,
            raw,
            file.filename or "reaction.png",
            emotion,
            name,
            chromaKeyGreen,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi tải lên reaction meme: {exc}") from exc


@router.delete("/reactions/{emotion}/{filename}")
async def remove_threads_reaction(emotion: ReactionEmotionType, filename: str):
    if not delete_reaction_asset(f"{emotion}/{filename}"):
        raise HTTPException(status_code=404, detail="Không tìm thấy file reaction.")
    return {"deleted": True, "id": f"{emotion}/{filename}"}


@router.get("/reactions/file/{emotion}/{filename}")
async def serve_reaction_file(emotion: ReactionEmotionType, filename: str):
    target = (REACTIONS_DIR / Path(emotion).name / Path(filename).name).resolve()
    if not target.is_file() or not target.is_relative_to(REACTIONS_DIR.resolve()):
        raise HTTPException(status_code=404, detail="Reaction asset not found")
    return FileResponse(path=str(target))


@router.get("/reactions/thumb/{filename}")
async def serve_reaction_thumb(filename: str):
    target = (REACTIONS_THUMBS_DIR / Path(filename).name).resolve()
    if not target.is_file() or not target.is_relative_to(REACTIONS_THUMBS_DIR.resolve()):
        raise HTTPException(status_code=404, detail="Reaction thumbnail not found")
    return FileResponse(path=str(target), media_type="image/jpeg")


@router.get("/preview-audio/{filename}")
async def serve_tts_preview_audio(filename: str):
    target = (TTS_PREVIEW_DIR / Path(filename).name).resolve()
    if not target.is_file() or not target.is_relative_to(TTS_PREVIEW_DIR.resolve()):
        raise HTTPException(status_code=404, detail="Preview audio not found")
    return FileResponse(path=str(target), media_type="audio/wav")


# ---------------------------------------------------------------------------
# V6.1 Attached Media Serve & Manual Image Upload (`assets/threads_media/`)
# ---------------------------------------------------------------------------


@router.get("/media/{filename}")
async def serve_threads_attached_media(filename: str):
    """Serve cached or user-uploaded OP/Comment attached image safely."""
    safe_name = Path(filename).name
    for base_dir in (THREADS_MEDIA_DIR, MEDIA_CACHE_DIR):
        target = (base_dir / safe_name).resolve()
        if target.is_file() and target.is_relative_to(base_dir.resolve()):
            return FileResponse(path=str(target))
    raise HTTPException(status_code=404, detail="Attached media not found")


@router.post("/media/upload")
async def upload_threads_attached_media(file: UploadFile = File(...)):
    """Upload a custom funny image / screenshot to attach to any OP or Comment card."""
    ensure_threads_directories()
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="File ảnh đính kèm rỗng.")
    if len(raw) > 20 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Ảnh đính kèm tối đa 20MB.")
    ext = Path(file.filename or "image.png").suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        raise HTTPException(status_code=400, detail=f"Chỉ hỗ trợ PNG/JPG/WebP/GIF (nhận được {ext}).")
    out_name = f"manual_media_{uuid.uuid4().hex[:10]}{ext}"
    out_path = THREADS_MEDIA_DIR / out_name
    out_path.write_bytes(raw)
    return {
        "filename": out_name,
        "localPath": str(out_path),
        "previewUrl": f"/api/v1/threads/media/{out_name}",
    }
