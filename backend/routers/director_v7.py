"""
FastAPI Router for Engine V7 ("INFINITE 3D HYBRID STUDIO") — `/api/v1/director/v7/*` & `/api/v7/*`.

Endpoints:
  - GET  /api/v1/director/v7/demos             -> Lists the 3 infinite declarative 3D JSON demos
  - GET  /api/v1/director/v7/demos/{demo_id}   -> Returns full validated V7 JSON for a demo
  - GET  /api/v1/director/v7/prompt-template   -> Live schema-synced "Copy Prompt Chuẩn V7"
  - GET  /api/v7/prompt-template               -> Shorthand alias for live schema-synced prompt
  - POST /api/v1/director/v7/validate          -> Universal V7 Import (Normalizer + Validator + Gemini AI Auto-Adapt + HTTP 422)
  - POST /api/v7/import                        -> Shorthand alias for Universal V7 Import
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

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, ValidationError

from backend.core.asset_scene_compiler import compile_visual_svgs_with_gemini_cached
from backend.core.config import settings
from backend.core.json_extractor import as_dict, as_list, extract_json_from_text
from backend.core.universal_adapter import adapt_to_v7, build_universal_prompt_blueprint
from backend.director_v7.audio_pipeline import (
    load_dashboard_channel_brand,
    synthesize_v7_storyboard_audio_stream,
)
from backend.director_v7.demos import get_v7_demo, list_v7_demos
from backend.director_v7.renderer import V7_RENDERS_DIR, render_v7_mp4
from backend.director_v7.validator import (
    validate_and_repair_v7_storyboard,
    validate_v7_with_normalization,
)
from backend.threads_studio.paths import STATIC_DIR
from backend.v7_normalizer import (
    _resolve_gemini_api_key,
    ai_auto_adapt_to_v7_with_gemini,
    ai_upgrade_sparse_v7_with_gemini,
    build_v7_prompt_template_from_schema,
    enforce_verbatim_speeches_on_v7,
    format_pydantic_errors_vi,
)

router = APIRouter(prefix="/api/v1/director/v7", tags=["Engine V7 Infinite 3D Hybrid"])
v7_short_router = APIRouter(prefix="/api/v7", tags=["Engine V7 Infinite 3D Hybrid"])
blueprint_router = APIRouter(prefix="/api", tags=["Universal Prompt Blueprint"])


class ValidateV7Request(BaseModel):
    model_config = ConfigDict(extra="allow")
    storyboard: Optional[Any] = None
    raw_json_text: Optional[str] = None
    channelBrand: Optional[str] = None
    autoDirector: bool = True
    enableExplainer: bool = True
    enableAiAutoAdapt: bool = True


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


async def _run_universal_v7_import(
    raw_payload: Any,
    channel_brand: Optional[str] = None,
    enable_ai_auto_adapt: bool = True,
    auto_director: bool = True,
    enable_explainer: bool = True,
):
    """
    Isolated 3D V7 Import pipeline shared by `/api/v1/director/v7/validate` and `/api/v7/import`:
      1. Runs `json_extractor` + `universal_adapter.adapt_to_v7()` (`v7_normalizer` + Auto-Director +
         Explainer Overlays + 7 Mood VFX/SFX + `StoryboardV7` validation).
      2. If `ValidationError` still occurs AND `GEMINI_API_KEY` is configured, triggers
         1-step Gemini AI Auto-Adapt with `StoryboardV7.model_json_schema()` and re-validates.
      3. Returns clean HTTP 422 with Vietnamese field-level details on irrecoverable JSON — NEVER HTTP 500!
    """
    brand = (channel_brand or "").strip() or load_dashboard_channel_brand("YTBER")
    first_exc: Optional[Exception] = None

    # Optional AI Visual Art Compiler warm-up (disk-cached by SHA-256 hash when GEMINI_API_KEY is present!)
    if auto_director and enable_ai_auto_adapt:
        gem_key = _resolve_gemini_api_key()
        if gem_key:
            try:
                peek_obj, _ = extract_json_from_text(raw_payload)
                prop_names = []
                for z in as_list(as_dict(peek_obj.get("world")).get("zones") or peek_obj.get("zones")):
                    if isinstance(z, dict):
                        for p in as_list(z.get("keyProps")):
                            if isinstance(p, str) and p.strip():
                                prop_names.append(p.strip())
                for b in as_list(peek_obj.get("beats") or peek_obj.get("scenes")):
                    if isinstance(b, dict):
                        fo = as_dict(b.get("visual")).get("focusObject") or b.get("focusObject")
                        if isinstance(fo, str) and fo.strip():
                            prop_names.append(fo.strip())
                if prop_names:
                    await compile_visual_svgs_with_gemini_cached(
                        topic=str(peek_obj.get("title") or ""),
                        prop_names=list(dict.fromkeys(prop_names))[:8],
                        gemini_api_key=gem_key,
                    )
            except Exception:
                pass

    try:
        sb, warnings, variety, norm_report = adapt_to_v7(
            raw_payload,
            channel_brand=brand,
            auto_director=auto_director,
            enable_explainer=enable_explainer,
            validator_fn=validate_v7_with_normalization,
        )

        # Tier-2 Optional AI Director Upgrade (ONLY when autoDirector=True, sparse zones were procedurally
        # compiled, AND GEMINI_API_KEY is available). Strictly locks 100% verbatim Vietnamese speech!
        if (
            auto_director
            and enable_ai_auto_adapt
            and int(norm_report.get("proceduralCompiledZones") or 0) > 0
        ):
            orig_speeches = [
                dict(b.get("speech") or {})
                for b in (sb.get("beats") or [])
                if isinstance(b, dict)
            ]
            upgraded = await ai_upgrade_sparse_v7_with_gemini(
                base_v7_sb=sb,
                raw_source=raw_payload if isinstance(raw_payload, dict) else {},
                channel_brand=brand,
            )
            if isinstance(upgraded, dict):
                try:
                    upgraded = enforce_verbatim_speeches_on_v7(upgraded, orig_speeches)
                    sb2, w2, v2, nr2 = adapt_to_v7(
                        upgraded,
                        channel_brand=brand,
                        auto_director=auto_director,
                        enable_explainer=enable_explainer,
                        validator_fn=validate_v7_with_normalization,
                    )
                    if len(sb2.get("beats") or []) == len(orig_speeches):
                        sb = enforce_verbatim_speeches_on_v7(sb2, orig_speeches)
                        warnings = w2
                        variety = v2
                        norm_report["usedAiAutoAdapt"] = True
                        norm_report.setdefault("actions", []).append(
                            "Tier-2 Gemini AI Director: đã nâng cấp vật thể 3D & SVG (giữ nguyên văn 100% lời thoại tiếng Việt)."
                        )
                except Exception:
                    pass

        return {
            "storyboard": sb,
            "warnings": warnings,
            "shotVariety": variety,
            "normalization": norm_report,
        }
    except ValidationError as exc:
        first_exc = exc
        err_payload = format_pydantic_errors_vi(exc)
    except ValueError as exc:
        first_exc = exc
        err_payload = {
            "detail": str(exc),
            "errors": [{"field": "root", "message": str(exc)}],
        }
    except Exception as exc:
        first_exc = exc
        err_payload = {
            "detail": f"Không thể đọc JSON V7 ({type(exc).__name__}): {exc}",
            "errors": [{"field": "root", "message": str(exc)}],
        }

    # Step 2: Gemini AI Auto-Adapt fallback if deterministic normalization still failed
    if enable_ai_auto_adapt and isinstance(raw_payload, dict):
        adapted = await ai_auto_adapt_to_v7_with_gemini(
            raw_json=raw_payload,
            error_summary=err_payload["detail"],
            channel_brand=brand,
        )
        if isinstance(adapted, dict):
            try:
                sb, warnings, variety, norm_report = adapt_to_v7(
                    adapted,
                    channel_brand=brand,
                    auto_director=auto_director,
                    enable_explainer=enable_explainer,
                    validator_fn=validate_v7_with_normalization,
                )
                norm_report["normalized"] = True
                norm_report["usedAiAutoAdapt"] = True
                norm_report["actions"].append(
                    "Đã dùng chế độ Gemini AI Auto-Adapt để sửa cấu trúc JSON về đúng chuẩn StoryboardV7."
                )
                base_sum = norm_report.get("summary") or f"Đã chuyển đổi sang {len(sb.get('beats') or [])} beats chuẩn V7"
                norm_report["summary"] = f"{base_sum} (AI Auto-Adapt)"
                return {
                    "storyboard": sb,
                    "warnings": warnings,
                    "shotVariety": variety,
                    "normalization": norm_report,
                }
            except ValidationError as exc2:
                err_payload = format_pydantic_errors_vi(exc2)
            except Exception as exc2:
                err_payload = {
                    "detail": f"AI Auto-Adapt không thể chuẩn hóa JSON ({type(exc2).__name__}): {exc2}",
                    "errors": [{"field": "root", "message": str(exc2)}],
                }

    # Step 3: Always return structured HTTP 422 in Vietnamese — NEVER HTTP 500!
    return JSONResponse(status_code=422, content=err_payload)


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
    sb, warnings, variety, norm_report = validate_v7_with_normalization(raw, channel_brand=brand)
    return {
        "storyboard": sb,
        "warnings": warnings,
        "shotVariety": variety,
        "normalization": norm_report,
    }


@router.get("/prompt-template")
async def api_v7_prompt_template(
    topic: Optional[str] = Query(default=None),
    channelBrand: Optional[str] = Query(default=None),
):
    """Returns a live schema-synced Vietnamese AI Director V7 prompt + sample JSON from `schemas.py`."""
    brand = (channelBrand or "").strip() or load_dashboard_channel_brand("YTBER")
    return build_v7_prompt_template_from_schema(channel_brand=brand, topic_hint=topic)


@v7_short_router.get("/prompt-template")
async def api_v7_short_prompt_template(
    topic: Optional[str] = Query(default=None),
    channelBrand: Optional[str] = Query(default=None),
):
    """Shorthand alias `GET /api/v7/prompt-template` synced directly with `schemas.py`."""
    brand = (channelBrand or "").strip() or load_dashboard_channel_brand("YTBER")
    return build_v7_prompt_template_from_schema(channel_brand=brand, topic_hint=topic)


@blueprint_router.get("/prompt-blueprint")
async def api_universal_prompt_blueprint(
    mode: str = Query(default="3d", description="2d hoặc 3d"),
    topic: Optional[str] = Query(default=None),
    channelBrand: Optional[str] = Query(default=None),
):
    """Unified `GET /api/prompt-blueprint?mode=2d|3d` returning live schema-synced AI Prompt + JSON blueprint."""
    brand = (channelBrand or "").strip() or load_dashboard_channel_brand("YTBER")
    return build_universal_prompt_blueprint(mode=mode, channel_brand=brand, topic_hint=topic)


@router.post("/validate")
async def api_validate_v7_storyboard(req: ValidateV7Request):
    if req.raw_json_text is not None:
        raw_sb: Any = req.raw_json_text
    elif req.storyboard is not None:
        raw_sb = req.storyboard
    else:
        raw_sb = req.model_dump(exclude={"channelBrand", "autoDirector", "enableExplainer", "enableAiAutoAdapt", "raw_json_text"})
    return await _run_universal_v7_import(
        raw_payload=raw_sb,
        channel_brand=req.channelBrand,
        enable_ai_auto_adapt=req.enableAiAutoAdapt,
        auto_director=req.autoDirector,
        enable_explainer=req.enableExplainer,
    )


@v7_short_router.post("/import")
async def api_v7_short_import(req: ValidateV7Request):
    """Shorthand alias `POST /api/v7/import` accepting `{raw_json_text}`, `{storyboard}`, or raw JSON directly."""
    if req.raw_json_text is not None:
        raw_sb: Any = req.raw_json_text
    elif req.storyboard is not None:
        raw_sb = req.storyboard
    else:
        raw_sb = req.model_dump(exclude={"channelBrand", "autoDirector", "enableExplainer", "enableAiAutoAdapt", "raw_json_text"})
    return await _run_universal_v7_import(
        raw_payload=raw_sb,
        channel_brand=req.channelBrand,
        enable_ai_auto_adapt=req.enableAiAutoAdapt,
        auto_director=req.autoDirector,
        enable_explainer=req.enableExplainer,
    )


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
    try:
        sb, warnings, variety = validate_and_repair_v7_storyboard(req.storyboard, channel_brand=brand)
    except ValidationError as exc:
        return JSONResponse(status_code=422, content=format_pydantic_errors_vi(exc))
    except Exception as exc:
        return JSONResponse(status_code=422, content={"detail": f"JSON V7 không hợp lệ trước khi render: {exc}"})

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
