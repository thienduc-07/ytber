"""AI Director Router for 2.5D Story Studio (Engine V1 /story-25d/* and Engine V2 /v2/*)."""

import base64
import hashlib
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from backend.core.config import settings
from backend.providers.story_art_director import LLMConfig, StoryArtDirector

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/director", tags=["AI Director 2.5D Studio"])
_art_director = StoryArtDirector()


# ---------------------------------------------------------------------------
# Phase B / B.5: Dynamic Story-Driven 2.5D Engine Endpoints
# ---------------------------------------------------------------------------


class Story25DPlanRequest(BaseModel):
    script_text: str = Field(..., min_length=10, description="Kịch bản tiếng Việt bất kỳ")
    target_duration_sec: float = Field(default=60.0, ge=15.0, le=90.0)
    synthesize_audio: bool = Field(
        default=True,
        description="Tổng hợp Edge-TTS Neural + pacing thích ứng + Master -14 LUFS",
    )
    voice: str = Field(default="vi-VN-NamMinhNeural")
    pacing_mode: Optional[str] = Field(default=None, description="fast_viral | slow_dread | balanced")
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    ollama_url: Optional[str] = None
    ollama_model: str = Field(default="llama3.1")


class Story25DImportJsonRequest(BaseModel):
    raw_json_text: str = Field(
        ...,
        min_length=10,
        description="JSON từ Gemini / Claude / ChatGPT (có thể bọc markdown ```json)",
    )
    synthesize_audio: bool = Field(default=True)
    voice: str = Field(default="vi-VN-NamMinhNeural")
    pacing_mode: Optional[str] = None


class Story25DRegenerateSceneRequest(BaseModel):
    manifest: Dict[str, Any]
    scene_index: int = Field(..., ge=0)
    camera_move: Optional[str] = None
    pose: Optional[str] = None
    terrain: Optional[str] = None
    backdrop: Optional[str] = None
    prop_headline: Optional[str] = None


@router.post("/story-25d/plan")
async def plan_story_25d(req: Story25DPlanRequest):
    """
    Phase B/B.5 Story Art-Director Endpoint:
    1. Generates unique per-script CharacterDNASpec cast, WorldDesignSpec, pacingMode, and scenes.
    2. Optionally synthesizes Neural Edge-TTS audio + genre-adaptive pacing + 4-bus -14 LUFS mastering,
       reporting `tts_engine_used` explicitly (`edge_tts_neural` vs `macos_fallback`).
    """
    try:
        cfg = LLMConfig(
            gemini_api_key=req.gemini_api_key,
            openai_api_key=req.openai_api_key,
            ollama_url=req.ollama_url,
            ollama_model=req.ollama_model,
        )
        manifest = await _art_director.generate_story_25d_manifest(
            script_text=req.script_text,
            target_duration_sec=req.target_duration_sec,
            llm_cfg=cfg,
            pacing_mode_override=req.pacing_mode,
        )

        audio_meta = None
        tts_engine_used = "none"
        if req.synthesize_audio:
            from backend.providers.audio_mastering import synthesize_and_master_story_25d_audio

            audio_dir = os.path.join(settings.AUDIO_STORAGE_PATH, "story25d")
            os.makedirs(audio_dir, exist_ok=True)
            audio_id = manifest["storyId"]
            out_path = os.path.join(audio_dir, f"{audio_id}.m4a")
            try:
                audio_meta = await synthesize_and_master_story_25d_audio(
                    manifest=manifest,
                    output_m4a_path=out_path,
                    voice=req.voice,
                    target_lufs=-14.0,
                )
                tts_engine_used = str(audio_meta.get("tts_engine_used") or "edge_tts_neural")
                manifest["ttsEngineUsed"] = tts_engine_used
                manifest["audioUrl"] = f"/api/v1/director/story-25d/audio/{audio_id}"
            except Exception as audio_exc:
                logger.warning("Story 2.5D TTS mastering skipped/failed: %s", audio_exc)
                manifest["audioUrl"] = None
                audio_meta = {"warning": str(audio_exc)}

        return {
            "manifest": manifest,
            "audio_meta": audio_meta,
            "tts_engine_used": tts_engine_used,
        }
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as exc:
        logger.error("Story 2.5D plan failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi lập kịch bản 2.5D: {str(exc)}",
        )


@router.post("/story-25d/import-json")
async def import_story_25d_json(req: Story25DImportJsonRequest):
    """
    Phase B.5 Zero-Budget Free AI Bridge Endpoint:
    Strips markdown code fences from pasted LLM JSON, validates & repairs schema fields,
    sanitizes inline `customSvgProp`, optionally synthesizes Neural Edge-TTS audio with
    genre-adaptive pacing, and returns a ready-to-render Story25DManifest.
    """
    try:
        manifest, warnings = _art_director.import_and_repair_director_json(
            raw_text=req.raw_json_text,
            pacing_mode_override=req.pacing_mode,
        )

        audio_meta = None
        tts_engine_used = "none"
        if req.synthesize_audio:
            from backend.providers.audio_mastering import synthesize_and_master_story_25d_audio

            audio_dir = os.path.join(settings.AUDIO_STORAGE_PATH, "story25d")
            os.makedirs(audio_dir, exist_ok=True)
            audio_id = manifest["storyId"]
            out_path = os.path.join(audio_dir, f"{audio_id}.m4a")
            try:
                audio_meta = await synthesize_and_master_story_25d_audio(
                    manifest=manifest,
                    output_m4a_path=out_path,
                    voice=req.voice,
                    target_lufs=-14.0,
                )
                tts_engine_used = str(audio_meta.get("tts_engine_used") or "edge_tts_neural")
                manifest["ttsEngineUsed"] = tts_engine_used
                manifest["audioUrl"] = f"/api/v1/director/story-25d/audio/{audio_id}"
            except Exception as audio_exc:
                logger.warning("Import JSON TTS mastering failed: %s", audio_exc)
                warnings.append(f"Cảnh báo âm thanh: {audio_exc}")
                manifest["audioUrl"] = None
                audio_meta = {"warning": str(audio_exc)}

        return {
            "manifest": manifest,
            "audio_meta": audio_meta,
            "tts_engine_used": tts_engine_used,
            "warnings": warnings,
        }
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as exc:
        logger.error("Import Story 2.5D JSON failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi import JSON 2.5D: {str(exc)}",
        )


@router.post("/story-25d/regenerate-scene")
async def regenerate_story_25d_scene(req: Story25DRegenerateSceneRequest):
    """Regenerates ONE individual scene in a Story25DManifest while preserving cast and other scenes."""
    try:
        updated = _art_director.regenerate_scene(
            manifest=req.manifest,
            scene_index=req.scene_index,
            camera_move=req.camera_move,
            pose=req.pose,
            terrain=req.terrain,
            backdrop=req.backdrop,
            prop_headline=req.prop_headline,
        )
        return {"manifest": updated}
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))


@router.get("/story-25d/audio/{audio_id}")
async def serve_story_25d_audio(audio_id: str):
    """Serves the mastered 48kHz stereo AAC Vietnamese audio track for WebGL playback & WebCodecs muxing."""
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", audio_id)
    path = os.path.join(settings.AUDIO_STORAGE_PATH, "story25d", f"{safe_id}.m4a")
    if not os.path.exists(path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tệp âm thanh 2.5D")
    return FileResponse(path, media_type="audio/mp4", filename=f"{safe_id}.m4a")


# ---------------------------------------------------------------------------
# Engine V2 ("Rick Clips Standard"): Two-Stage Director + SSE Streaming Audio
# ---------------------------------------------------------------------------


class DirectorV2OutlineRequest(BaseModel):
    script_text: str = Field(..., min_length=10, description="Kịch bản tiếng Việt bất kỳ")
    target_duration_sec: float = Field(default=55.0, ge=15.0, le=180.0)
    pacing_mode: Optional[str] = Field(default=None, description="fast_viral | slow_dread | balanced")
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    ollama_url: Optional[str] = None
    ollama_model: str = Field(default="llama3.1")


class DirectorV2BeatsBatchRequest(BaseModel):
    outline: Dict[str, Any]
    start_index: int = Field(default=0, ge=0)
    batch_size: int = Field(default=6, ge=1, le=12)
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    ollama_url: Optional[str] = None
    ollama_model: str = Field(default="llama3.1")


class DirectorV2ImportRequest(BaseModel):
    raw_json_text: Optional[str] = None
    storyboard: Optional[Dict[str, Any]] = None
    pacing_mode: Optional[str] = None
    auto_director: bool = True
    enable_explainer: bool = True
    enable_ai_auto_adapt: bool = True


class DirectorV2AudioRequest(BaseModel):
    storyboard: Dict[str, Any]
    narrator_voice: str = Field(default="vi-VN-NamMinhNeural")
    persona_id: Optional[str] = Field(default=None, description="Unified Voice Persona ID (synced with Threads Studio)")
    bgm_pack: Optional[str] = Field(default=None, description="V4 Multi-Mood BGM pack (auto_story, explainer_bright, horror_ambient, none)")
    target_lufs: float = Field(default=-14.0, ge=-20.0, le=-10.0)


@router.post("/v2/outline")
async def create_v2_outline(req: DirectorV2OutlineRequest):
    """Two-Stage Stage 1: generate World Map + Cast + 20-32 Visual Beat Outline (<3s)."""
    from backend.providers.director_v2 import DirectorV2Engine

    cfg = LLMConfig(
        gemini_api_key=req.gemini_api_key,
        openai_api_key=req.openai_api_key,
        ollama_url=req.ollama_url,
        ollama_model=req.ollama_model,
    )
    try:
        engine = DirectorV2Engine()
        outline = await engine.generate_outline(
            script_text=req.script_text,
            target_duration_sec=req.target_duration_sec,
            pacing_mode_override=req.pacing_mode,
            llm_cfg=cfg,
        )
        return {"outline": outline}
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as exc:
        logger.error("Director V2 outline failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.post("/v2/beats-batch")
async def create_v2_beats_batch(req: DirectorV2BeatsBatchRequest):
    """Two-Stage Stage 2: expand one batch of 6-8 detailed Visual Beats with Semantic Validation."""
    from backend.providers.director_v2 import DirectorV2Engine

    cfg = LLMConfig(
        gemini_api_key=req.gemini_api_key,
        openai_api_key=req.openai_api_key,
        ollama_url=req.ollama_url,
        ollama_model=req.ollama_model,
    )
    try:
        engine = DirectorV2Engine()
        batch = await engine.generate_beats_batch(
            outline=req.outline,
            start_index=req.start_index,
            batch_size=req.batch_size,
            llm_cfg=cfg,
        )
        return batch
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as exc:
        logger.error("Director V2 beats-batch failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.post("/v2/import-json")
async def import_v2_json(req: DirectorV2ImportRequest):
    """Isolated 2D/2.5D Universal Import: extracts messy AI JSON, adapts cleanly to StoryboardV2 + Auto-Director + Explainer."""
    from fastapi.responses import JSONResponse
    from backend.providers.director_v2 import DirectorV2Engine

    payload = req.storyboard if req.storyboard is not None else (req.raw_json_text or "")
    try:
        engine = DirectorV2Engine()
        storyboard, warnings, import_report = engine.import_v2_universal(
            raw_text=payload,
            pacing_mode_override=req.pacing_mode,
            auto_director=req.auto_director,
            enable_explainer=req.enable_explainer,
        )
        return {
            "storyboard": storyboard,
            "warnings": warnings,
            "importReport": import_report,
        }
    except ValueError as ve:
        return JSONResponse(
            status_code=422,
            content={
                "detail": str(ve),
                "errors": [{"field": "raw_json_text", "message": str(ve)}],
            },
        )
    except Exception as exc:
        logger.error("Director V2 import-json failed: %s", exc, exc_info=True)
        return JSONResponse(
            status_code=422,
            content={
                "detail": f"Không thể chuẩn hóa JSON 2D ({type(exc).__name__}): {exc}",
                "errors": [{"field": "root", "message": str(exc)}],
            },
        )


@router.post("/v2/audio/stream")
async def synthesize_v2_audio_sse(req: DirectorV2AudioRequest):
    """
    Synthesizes V2 audio sequentially (locked single narrator + separate dialogue voices + RMS envelope),
    streaming progress events via SSE (`text/event-stream`) so 20-32 beats never hit browser fetch timeout.
    """
    import json as _json
    from backend.providers.director_v2 import synthesize_v2_storyboard_audio_stream

    audio_dir = os.path.join(settings.AUDIO_STORAGE_PATH, "story25d")
    os.makedirs(audio_dir, exist_ok=True)
    story_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(req.storyboard.get("storyId") or "storyv2"))
    out_path = os.path.join(audio_dir, f"{story_id}.m4a")

    async def event_gen():
        try:
            async for item in synthesize_v2_storyboard_audio_stream(
                storyboard=req.storyboard,
                output_m4a_path=out_path,
                narrator_voice=req.narrator_voice,
                persona_id=req.persona_id,
                bgm_pack=req.bgm_pack,
                target_lufs=req.target_lufs,
            ):
                if item.get("event") in ("done", "complete") and isinstance(item.get("storyboard"), dict):
                    item["storyboard"]["audioUrl"] = f"/api/v1/director/story-25d/audio/{story_id}"
                yield f"data: {_json.dumps(item, ensure_ascii=False)}\n\n"
        except Exception as exc:
            logger.error("V2 audio SSE error: %s", exc, exc_info=True)
            yield f"data: {_json.dumps({'event': 'error', 'detail': str(exc)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/v2/audio")
async def synthesize_v2_audio_json(req: DirectorV2AudioRequest):
    """Non-streaming variant returning final storyboard + audio metadata once synthesis completes."""
    from backend.providers.director_v2 import synthesize_v2_storyboard_audio_stream

    audio_dir = os.path.join(settings.AUDIO_STORAGE_PATH, "story25d")
    os.makedirs(audio_dir, exist_ok=True)
    story_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(req.storyboard.get("storyId") or "storyv2"))
    out_path = os.path.join(audio_dir, f"{story_id}.m4a")

    final_payload: Optional[Dict[str, Any]] = None
    async for item in synthesize_v2_storyboard_audio_stream(
        storyboard=req.storyboard,
        output_m4a_path=out_path,
        narrator_voice=req.narrator_voice,
        persona_id=req.persona_id,
        bgm_pack=req.bgm_pack,
        target_lufs=req.target_lufs,
    ):
        if item.get("event") in ("done", "complete"):
            final_payload = item

    if not final_payload:
        raise HTTPException(status_code=500, detail="Không thể tổng hợp audio Engine V2")
    if isinstance(final_payload.get("storyboard"), dict):
        final_payload["storyboard"]["audioUrl"] = f"/api/v1/director/story-25d/audio/{story_id}"
    return {
        "storyboard": final_payload["storyboard"],
        "audio_meta": final_payload["audio_meta"],
        "tts_engine_used": final_payload["audio_meta"].get("tts_engine_used", "edge_tts_neural"),
    }


# ---------------------------------------------------------------------------
# Engine V4.6: Universal Infinite Scenery — Zone Backdrop Upload & Preview
# ---------------------------------------------------------------------------

_ALLOWED_BACKDROP_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


@router.post("/v2/zones/upload-backdrop")
async def upload_zone_backdrop(
    file: UploadFile = File(...),
    zone_id: str = Form("zone_1"),
):
    """Upload a custom illustrated backdrop image (PNG/JPG/WEBP) for any 2.5D Zone (Tier 2 Scenery)."""
    from backend.providers.scenery_renderer import ZONE_BACKDROPS_DIR

    ZONE_BACKDROPS_DIR.mkdir(parents=True, exist_ok=True)
    orig_name = file.filename or "backdrop.png"
    ext = Path(orig_name).suffix.lower()
    if ext not in _ALLOWED_BACKDROP_EXTS:
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ ảnh nền PNG, JPG, JPEG hoặc WEBP.")

    raw = await file.read()
    if len(raw) < 128 or len(raw) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Kích thước ảnh nền không hợp lệ (128B – 20MB).")

    safe_zone = re.sub(r"[^A-Za-z0-9_-]+", "_", zone_id or "zone").strip("_") or "zone"
    digest = hashlib.sha256(raw).hexdigest()[:10]
    fname = f"bg_{safe_zone}_{digest}{ext}"
    dest = (ZONE_BACKDROPS_DIR / fname).resolve()
    if not dest.is_relative_to(ZONE_BACKDROPS_DIR.resolve()):
        raise HTTPException(status_code=400, detail="Đường dẫn lưu ảnh nền không hợp lệ.")

    dest.write_bytes(raw)
    url = f"/api/v1/director/v2/zones/backdrop/{fname}"
    return {
        "zoneId": zone_id,
        "filename": fname,
        "backdropImagePath": url,
        "url": url,
    }


@router.get("/v2/zones/backdrop/{filename}")
async def serve_zone_backdrop(filename: str):
    """Safely serve an uploaded Tier-2 zone backdrop image."""
    from backend.providers.scenery_renderer import ZONE_BACKDROPS_DIR

    if not re.match(r"^[A-Za-z0-9._-]+$", filename or "") or ".." in filename:
        raise HTTPException(status_code=400, detail="Tên tệp ảnh nền không hợp lệ.")
    base = ZONE_BACKDROPS_DIR.resolve()
    cand = (base / filename).resolve()
    if not cand.is_file() or not cand.is_relative_to(base):
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh nền Zone.")
    return FileResponse(path=str(cand))


class ZoneSceneryPreviewRequest(BaseModel):
    zone: Dict[str, Any]
    width: int = Field(default=216, ge=108, le=540)
    height: int = Field(default=384, ge=192, le=960)


@router.post("/v2/zones/preview-scenery")
async def preview_zone_scenery(req: ZoneSceneryPreviewRequest):
    """Render a crisp PNG data URL preview thumbnail for any Zone (Tier 1 SVG / Tier 2 Image / Tier 3 Procedural)."""
    from backend.providers.scenery_renderer import render_zone_thumbnail_png_bytes

    png_bytes = render_zone_thumbnail_png_bytes(req.zone, thumb_w=req.width, thumb_h=req.height)
    b64 = base64.b64encode(png_bytes).decode("ascii")
    return {"dataUrl": f"data:image/png;base64,{b64}"}
