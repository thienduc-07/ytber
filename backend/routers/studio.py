"""Canonical Master Studio API with thin V6/V7 compatibility routes."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from backend.core.universal_adapter import build_universal_prompt_blueprint
from backend.director_v7.demos import get_v7_demo, list_v7_demos
from backend.routers import director_v7 as master
from backend.v7_normalizer import build_v7_prompt_template_from_schema

router = APIRouter(prefix="/api/studio", tags=["Master Studio Engine"])
v6_compat_router = APIRouter(prefix="/api/v6", tags=["Master Studio compatibility"])


class LegacyRenderRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    storyboard: Any
    narratorVoice: str = "vi-VN-NamMinhNeural"
    personaId: Optional[str] = None
    bgmPack: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    fps: int = 30
    skipAudioSynthesis: bool = False


@router.get("/demos")
async def studio_demos():
    return {"demos": list_v7_demos(), "engine": "master_studio"}


@router.get("/demos/{demo_id}")
async def studio_demo(demo_id: str):
    try:
        raw = get_v7_demo(demo_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy demo '{demo_id}'.")
    sb, warnings, variety, normalization = master.validate_v7_with_normalization(raw)
    return {"storyboard": sb, "warnings": warnings, "shotVariety": variety, "normalization": normalization}


@router.get("/prompt-template")
async def studio_prompt_template(topic: Optional[str] = Query(default=None), channelBrand: Optional[str] = Query(default=None)):
    return build_v7_prompt_template_from_schema(channel_brand=channelBrand or "YTBER", topic_hint=topic)


@router.get("/prompt-blueprint")
async def studio_prompt_blueprint(
    mode: str = Query(default="3d"),
    topic: Optional[str] = Query(default=None),
    channelBrand: Optional[str] = Query(default=None),
):
    return build_universal_prompt_blueprint(mode=mode, channel_brand=channelBrand or "YTBER", topic_hint=topic)


@router.post("/import")
async def studio_import(req: master.ValidateV7Request):
    """Universal JSON import; procedural/Gemini compilation runs in this same pipeline."""
    return await master.api_validate_v7_storyboard(req)


@router.post("/import/start")
async def studio_import_start(req: master.ValidateV7Request):
    return await master.api_start_v7_import(req)


@router.get("/import/status/{job_id}")
async def studio_import_status(job_id: str):
    return await master.api_v7_import_status(job_id)


@router.post("/assets/compile")
async def studio_compile_assets(req: master.ValidateV7Request):
    """Reuses the import compiler and cache; locks beat structure if already audio-timed or requested."""
    if req.preserveBeatStructure is None and (
        master.is_audio_locked_storyboard_v7(req.storyboard)
        or (isinstance(req.storyboard, dict) and isinstance(req.storyboard.get("beats"), list) and len(req.storyboard["beats"]) > 0)
    ):
        req.preserveBeatStructure = True
    return await master.api_validate_v7_storyboard(req)


@router.post("/preview")
async def studio_preview(req: master.ValidateV7Request):
    """Validates and prepares the one Master storyboard consumed by the live WebGL preview."""
    return await master.api_validate_v7_storyboard(req)


@router.post("/audio-stream")
async def studio_audio_stream(req: master.AudioV7Request):
    return await master.api_v7_audio_stream(req)


@router.post("/render-mp4/start")
async def studio_render_start(req: master.RenderV7Request, request: Request):
    return await master.api_v7_render_mp4_start(req, request)


@router.get("/render-mp4/status/{job_id}")
async def studio_render_status(job_id: str):
    return await master.api_v7_render_mp4_status(job_id)


@router.post("/render-mp4/cancel/{job_id}")
async def studio_render_cancel(job_id: str):
    return await master.api_v7_render_mp4_cancel(job_id)


@router.get("/videos/preview/{filename}")
async def studio_video_preview(filename: str):
    return await master.api_v7_preview_video(filename)


@router.get("/videos/download/{filename}")
async def studio_video_download(filename: str):
    return await master.api_v7_download_video(filename)


async def _import_legacy_storyboard(raw_payload: Any):
    result = await master._run_universal_v7_import(
        raw_payload=raw_payload,
        enable_ai_auto_adapt=False,
        auto_director=True,
        enable_explainer=True,
        compile_ai_assets=False,
    )
    if isinstance(result, JSONResponse):
        return result
    return result["storyboard"]


@v6_compat_router.post("/import")
@v6_compat_router.post("/validate")
async def v6_import_compat(req: master.ValidateV7Request):
    return await studio_import(req)


@v6_compat_router.post("/assets/compile")
async def v6_compile_compat(req: master.ValidateV7Request):
    return await studio_compile_assets(req)


@v6_compat_router.post("/audio-stream")
async def v6_audio_compat(req: master.AudioV7Request):
    storyboard = await _import_legacy_storyboard(req.storyboard)
    if isinstance(storyboard, JSONResponse):
        return storyboard
    return await studio_audio_stream(master.AudioV7Request(
        storyboard=storyboard,
        narratorVoice=req.narratorVoice,
        personaId=req.personaId,
        bgmPack=req.bgmPack,
    ))


@v6_compat_router.post("/render-mp4/start")
async def v6_render_start_compat(req: LegacyRenderRequest, request: Request):
    storyboard = await _import_legacy_storyboard(req.storyboard)
    if isinstance(storyboard, JSONResponse):
        return storyboard
    return await studio_render_start(master.RenderV7Request(
        storyboard=storyboard,
        narratorVoice=req.narratorVoice,
        personaId=req.personaId,
        bgmPack=req.bgmPack,
        width=req.width,
        height=req.height,
        fps=req.fps,
        skipAudioSynthesis=req.skipAudioSynthesis,
    ), request)


@v6_compat_router.get("/render-mp4/status/{job_id}")
async def v6_render_status_compat(job_id: str):
    return await studio_render_status(job_id)


@v6_compat_router.post("/render-mp4/cancel/{job_id}")
async def v6_render_cancel_compat(job_id: str):
    return await studio_render_cancel(job_id)


@v6_compat_router.get("/videos/preview/{filename}")
async def v6_preview_compat(filename: str):
    return await studio_video_preview(filename)


@v6_compat_router.get("/videos/download/{filename}")
async def v6_download_compat(filename: str):
    return await studio_video_download(filename)
