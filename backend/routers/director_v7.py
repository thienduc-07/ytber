"""
FastAPI Router for Engine V7 ("INFINITE 3D HYBRID STUDIO") — `/api/v1/director/v7/*`.

Endpoints:
  - GET  /api/v1/director/v7/demos             -> Lists the 3 infinite declarative 3D JSON demos
  - GET  /api/v1/director/v7/demos/{demo_id}   -> Returns full validated V7 JSON for a demo
  - POST /api/v1/director/v7/validate          -> Validates V7 (or upgrades legacy V2-V6) JSON
  - POST /api/v1/director/v7/audio-stream      -> SSE streaming V7 Audio-First synthesis
  - POST /api/v1/director/v7/render-mp4        -> Headless Playwright WebGL -> FFmpeg VideoToolbox MP4 export
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict

from backend.core.config import settings
from backend.director_v7.audio_pipeline import (
    load_dashboard_channel_brand,
    synthesize_v7_storyboard_audio_stream,
)
from backend.director_v7.demos import get_v7_demo, list_v7_demos
from backend.director_v7.renderer import V7_RENDERS_DIR, render_v7_mp4
from backend.director_v7.validator import validate_and_repair_v7_storyboard
from backend.threads_studio.paths import STATIC_DIR

router = APIRouter(prefix="/api/v1/director/v7", tags=["Engine V7 Infinite 3D Hybrid"])


class ValidateV7Request(BaseModel):
    model_config = ConfigDict(extra="allow")
    storyboard: Dict[str, Any]
    channelBrand: Optional[str] = None


class AudioV7Request(BaseModel):
    model_config = ConfigDict(extra="allow")
    storyboard: Dict[str, Any]
    narratorVoice: str = "vi-VN-NamMinhNeural"
    personaId: Optional[str] = None
    bgmPack: Optional[str] = None


class RenderV7Request(BaseModel):
    model_config = ConfigDict(extra="allow")
    storyboard: Dict[str, Any]
    narratorVoice: str = "vi-VN-NamMinhNeural"
    personaId: Optional[str] = None
    bgmPack: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    fps: int = 30
    skipAudioSynthesis: bool = False


@router.get("/demos")
async def api_list_v7_demos():
    return {"demos": list_v7_demos(), "channelBrand": load_dashboard_channel_brand("YTBER")}


@router.get("/demos/{demo_id}")
async def api_get_v7_demo(demo_id: str):
    brand = load_dashboard_channel_brand("YTBER")
    try:
        raw = get_v7_demo(demo_id, channel_brand=brand)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy demo V7 '{demo_id}'.")
    sb, warnings, variety = validate_and_repair_v7_storyboard(raw, channel_brand=brand)
    return {
        "storyboard": sb,
        "warnings": warnings,
        "shotVariety": variety,
    }


@router.post("/validate")
async def api_validate_v7_storyboard(req: ValidateV7Request):
    brand = req.channelBrand or load_dashboard_channel_brand("YTBER")
    sb, warnings, variety = validate_and_repair_v7_storyboard(req.storyboard, channel_brand=brand)
    return {
        "storyboard": sb,
        "warnings": warnings,
        "shotVariety": variety,
    }


@router.post("/audio-stream")
async def api_v7_audio_stream(req: AudioV7Request):
    """SSE stream synthesizing Engine V7 audio with exact beat boundary lock + female voice preservation."""
    story_id = re.sub(r"[^A-Za-z0-9_-]+", "_", str(req.storyboard.get("storyId") or f"v7_{uuid.uuid4().hex[:8]}"))
    audio_dir = Path(settings.AUDIO_STORAGE_PATH)
    audio_dir.mkdir(parents=True, exist_ok=True)
    m4a_name = f"v7_{story_id}_{uuid.uuid4().hex[:6]}.m4a"
    out_m4a = str(audio_dir / m4a_name)

    async def _gen():
        try:
            async for evt in synthesize_v7_storyboard_audio_stream(
                storyboard=req.storyboard,
                output_m4a_path=out_m4a,
                narrator_voice=req.narratorVoice,
                persona_id=req.personaId,
                bgm_pack=req.bgmPack,
            ):
                if evt.get("event") == "complete":
                    # Mirror to static dir so browser WebAudio / <audio> can fetch `/static/...`
                    STATIC_DIR.mkdir(parents=True, exist_ok=True)
                    static_dst = STATIC_DIR / m4a_name
                    shutil.copy2(out_m4a, static_dst)
                    evt["audioUrl"] = f"/static/{m4a_name}"
                    if isinstance(evt.get("storyboard"), dict):
                        evt["storyboard"]["audioUrl"] = f"/static/{m4a_name}"
                yield f"data: {json.dumps(evt, ensure_ascii=False)}\n\n"
        except Exception as exc:
            err_evt = {"event": "error", "detail": f"Lỗi tạo âm thanh V7: {exc}"}
            yield f"data: {json.dumps(err_evt, ensure_ascii=False)}\n\n"

    return StreamingResponse(_gen(), media_type="text/event-stream")


@router.post("/render-mp4")
async def api_v7_render_mp4(req: RenderV7Request):
    """Headless Three.js WebGL + Playwright -> FFmpeg VideoToolbox MP4 export with QA Gate."""
    brand = load_dashboard_channel_brand("YTBER")
    sb, warnings, variety = validate_and_repair_v7_storyboard(req.storyboard, channel_brand=brand)
    story_id = re.sub(r"[^A-Za-z0-9_-]+", "_", str(sb.get("storyId") or f"v7_{uuid.uuid4().hex[:8]}"))
    run_id = uuid.uuid4().hex[:6]

    V7_RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    audio_m4a_path: Optional[str] = None

    if not req.skipAudioSynthesis:
        audio_m4a_path = str(V7_RENDERS_DIR / f"{story_id}_{run_id}.m4a")
        last_complete: Optional[Dict[str, Any]] = None
        async for evt in synthesize_v7_storyboard_audio_stream(
            storyboard=sb,
            output_m4a_path=audio_m4a_path,
            narrator_voice=req.narratorVoice,
            persona_id=req.personaId,
            bgm_pack=req.bgmPack,
        ):
            if evt.get("event") == "complete":
                last_complete = evt
        if last_complete and isinstance(last_complete.get("storyboard"), dict):
            sb = last_complete["storyboard"]
            warnings = list(last_complete.get("warnings") or warnings)
            variety = dict(last_complete.get("shotVariety") or variety)
    elif sb.get("audioUrl"):
        cand_name = Path(str(sb["audioUrl"])).name
        cand_static = STATIC_DIR / cand_name
        if cand_static.is_file():
            audio_m4a_path = str(cand_static)

    out_fname = f"story25d_v7_{story_id}_{run_id}.mp4"
    out_mp4 = V7_RENDERS_DIR / out_fname

    render_res = await asyncio.to_thread(
        render_v7_mp4,
        sb,
        str(out_mp4),
        audio_m4a_path,
        req.width,
        req.height,
        req.fps,
    )

    # Save a copy in Dashboard `data/renders/story25d/` so it appears immediately in Creator Hub
    dashboard_dir = Path(settings.RENDER_STORAGE_PATH) / "story25d"
    dashboard_dir.mkdir(parents=True, exist_ok=True)
    dashboard_copy = dashboard_dir / out_fname
    shutil.copy2(out_mp4, dashboard_copy)

    return {
        "filename": out_fname,
        "videoUrl": f"/api/v1/dashboard/videos/file/{out_fname}",
        "durationSec": render_res["durationSec"],
        "totalFrames": render_res["totalFrames"],
        "width": render_res["width"],
        "height": render_res["height"],
        "qa": render_res["qa"],
        "warnings": warnings,
        "shotVariety": variety,
        "consoleErrors": render_res["consoleErrors"],
        "storyboard": sb,
    }
