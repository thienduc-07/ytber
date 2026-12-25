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
  - POST /api/v1/director/v7/pipeline/runs     -> Run the 8-stage V7 pipeline (dry-run render stub by default)
  - GET  /api/v1/director/v7/pipeline/runs/{run_id}        -> Read manifest.json + 06_qa_report.json
  - GET  /api/v1/director/v7/pipeline/runs/{run_id}/assets/{filename} -> Serve cached PNG/WEBP/GLB asset safely
  - POST /api/v1/director/v7/pipeline/runs/{run_id}/rerun  -> rerun_from_stage(start_stage)
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import shutil
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Optional
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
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
from backend.director_v7.aspect import resolve_v7_render_dimensions
from backend.director_v7.asset_provider import build_asset_provider_from_env
from backend.director_v7.asset_serving import storyboard_with_local_bg_plate_results
from backend.director_v7.pipeline import (
    _build_auto_bg_plate_asset_requests,
    _extract_asset_request_dicts,
    QA_REPORT_FILENAME,
    PipelineError,
    StageContext,
    StageOutcome,
    V7Pipeline,
    resolve_stage_index,
)
from backend.director_v7.renderer import V7_RENDERS_DIR, render_v7_mp4
from backend.director_v7.schemas import compute_storyboard_speech_hash, is_audio_locked_storyboard_v7
from backend.director_v7.validator import (
    validate_and_repair_v7_storyboard,
    validate_v7_with_normalization,
)
from backend.shared.video_export_jobs import (
    EXPORT_TMP_DIR,
    EXPORT_V7_DIR,
    ensure_export_dirs,
    export_job_store,
    serve_mp4_download_response,
    serve_mp4_preview_response,
    validate_safe_mp4_name,
    verify_valid_mp4_file,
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

def _http_error_details_for_upgrade(exc: BaseException) -> tuple[Optional[int], str]:
    resp = getattr(exc, "response", None)
    status = getattr(resp, "status_code", None)
    body = ""
    try:
        if resp is not None and hasattr(resp, "text"):
            body = " ".join(str(resp.text or "").split())[:240]
    except Exception:
        body = ""
    return status, body


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/director/v7", tags=["Engine V7 Infinite 3D Hybrid"])
v7_short_router = APIRouter(prefix="/api/v7", tags=["Engine V7 Infinite 3D Hybrid"])
blueprint_router = APIRouter(prefix="/api", tags=["Universal Prompt Blueprint"])

_V7_IMPORT_JOBS: Dict[str, Dict[str, Any]] = {}
_V7_IMPORT_JOBS_LOCK = threading.Lock()


def _update_v7_import_job(job_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
    with _V7_IMPORT_JOBS_LOCK:
        job = _V7_IMPORT_JOBS.get(job_id)
        if job is None:
            return None
        job.update(fields)
        job["updatedAt"] = time.time()
        return dict(job)


class ValidateV7Request(BaseModel):
    model_config = ConfigDict(extra="allow")
    storyboard: Optional[Any] = None
    raw_json_text: Optional[str] = None
    channelBrand: Optional[str] = None
    autoDirector: bool = True
    enableExplainer: bool = True
    enableAiAutoAdapt: bool = True
    compileAiAssets: bool = True
    preserveBeatStructure: Optional[bool] = None


class AudioV7Request(BaseModel):
    model_config = ConfigDict(extra="allow")
    storyboard: Dict[str, Any]
    narratorVoice: str = "vi-VN-NamMinhNeural"
    personaId: Optional[str] = None
    bgmPack: Optional[str] = None
    # "raise" (default: never silently downgrade Neural beats) | "fill_failed" | "uniform"
    fallbackPolicy: str = "raise"


class RenderV7Request(BaseModel):
    model_config = ConfigDict(extra="allow")
    storyboard: Dict[str, Any]
    narratorVoice: str = "vi-VN-NamMinhNeural"
    personaId: Optional[str] = None
    bgmPack: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    aspectRatio: Optional[str] = None
    aspect_ratio: Optional[str] = None
    fps: int = 30
    skipAudioSynthesis: bool = False
    fallbackPolicy: str = "raise"


class PipelineRunCreateV7Request(BaseModel):
    model_config = ConfigDict(extra="allow")
    storyboard: Optional[Any] = None
    run_id: Optional[str] = None
    strict_assets: bool = False
    synthesizeAudio: bool = False


class PipelineRunRerunV7Request(BaseModel):
    model_config = ConfigDict(extra="allow")
    start_stage: Optional[Any] = None
    strict_assets: bool = False


async def _run_universal_v7_import(
    raw_payload: Any,
    channel_brand: Optional[str] = None,
    enable_ai_auto_adapt: bool = True,
    auto_director: bool = True,
    enable_explainer: bool = True,
    compile_ai_assets: bool = True,
    preserve_beat_structure: Optional[bool] = None,
    progress_callback: Optional[Callable[[int, str], None]] = None,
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
    if progress_callback:
        progress_callback(5, "Đang đọc JSON và lập kế hoạch nhập cảnh...")

    peek_obj: Optional[Dict[str, Any]] = None
    try:
        parsed_peek, _ = extract_json_from_text(raw_payload)
        if isinstance(parsed_peek, dict):
            peek_obj = parsed_peek
    except Exception:
        peek_obj = None

    effective_preserve_beats = bool(preserve_beat_structure) or is_audio_locked_storyboard_v7(peek_obj)
    if isinstance(peek_obj, dict) and peek_obj.get("audioUrl") and peek_obj.get("audioSpeechHash"):
        expected_speech_hash = compute_storyboard_speech_hash(peek_obj)
        if str(peek_obj.get("audioSpeechHash")) != expected_speech_hash:
            return JSONResponse(
                status_code=409,
                content={
                    "detail": (
                        "Audio hiện tại không khớp với lời thoại beats (audioSpeechHash thay đổi); "
                        "vui lòng chạy lại bước tạo audio trước khi biên dịch preview."
                    ),
                    "errors": [
                        {
                            "field": "audioSpeechHash",
                            "message": f"Expected {expected_speech_hash[:12]}, got {str(peek_obj.get('audioSpeechHash'))[:12]}.",
                        }
                    ],
                },
            )

    source_beat_snapshot: list[tuple[str, str]] = []
    if effective_preserve_beats and isinstance(peek_obj, dict) and isinstance(peek_obj.get("beats"), list):
        for idx_s, raw_b in enumerate(peek_obj["beats"]):
            if not isinstance(raw_b, dict):
                continue
            bid = str(raw_b.get("beatId") or raw_b.get("id") or f"beat_{idx_s + 1:02d}")
            btext = str(as_dict(raw_b.get("speech")).get("text") or "").strip()
            source_beat_snapshot.append((bid, btext))

    # Compile custom visual assets independently of Auto-Director/JSON repair.
    # Built-in scenery and known props stay procedural; Gemini only receives uncatalogued items.
    asset_compilation = {
        "enabled": bool(compile_ai_assets),
        "requested": 0,
        "ready": 0,
        "source": "procedural",
        "errors": [],
    }
    gem_key = _resolve_gemini_api_key() if compile_ai_assets else ""
    if gem_key:
        asset_compilation["source"] = "gemini+procedural-cache"
        if progress_callback:
            progress_callback(12, "Đang kiểm tra cache và chuẩn bị biên dịch SVG...")
        try:
            peek_obj, _ = extract_json_from_text(raw_payload)
            zones = [z for z in as_list(as_dict(peek_obj.get("world")).get("zones") or peek_obj.get("zones")) if isinstance(z, dict)]
            beats = [b for b in as_list(peek_obj.get("beats") or peek_obj.get("scenes") or peek_obj.get("shots")) if isinstance(b, dict)]

            def descriptor_text(value: Any, *, allow_description: bool = True) -> str:
                if isinstance(value, str):
                    return " ".join(value.split())[:220]
                if not isinstance(value, dict):
                    return ""
                keys = ("visualPrompt", "visual", "label", "name", "title", "description", "content") if allow_description else ("label", "name", "title")
                for key in keys:
                    candidate = value.get(key)
                    if isinstance(candidate, str) and candidate.strip():
                        return " ".join(candidate.split())[:220]
                return ""

            def is_builtin_visual(label: str) -> bool:
                low = label.casefold()
                terms = (
                    "umbrella", "ô che", "cây dừa", "palm", "ghế bãi biển", "ghế tắm nắng", "stopwatch", "đồng hồ",
                    "ozone", "trái đất", "earth", "phân tử", "molecule", "nguyên tử", "vapor", "hơi nước", "bốc hơi",
                    "tòa nhà", "skyscraper", "bê tông", "concrete", "ô tô", "xe hơi", "car", "máy bay", "airplane",
                    "đại dương", "bãi biển", "beach", "thành phố", "city", "cầu vượt", "mây", "cloud", "cây", "tree",
                    "đường phố", "asphalt", "mặt cắt địa chất", "vỏ trái đất", "lab", "phòng thí nghiệm", "bình thí nghiệm",
                    "màn hình phân tích", "tinh vân", "sao băng", "hành tinh", "planet", "đồng hồ bấm giờ",
                )
                return any(term in low for term in terms)

            from backend.core.asset_scene_compiler import extract_visual_prop_hints_from_text

            beat_assets_by_zone: Dict[str, List[str]] = {}
            beat_zone_descs: Dict[str, str] = {}
            if not zones and beats:
                # Synthesize virtual zone entries from `scenes[].visual_prompt` so Gemini compiles props & zone plates
                # even when incoming JSON omitted root `world.zones[]`!
                seen_vzones: set[str] = set()
                for si, b in enumerate(beats):
                    vz_id = str(b.get("zoneId") or b.get("locationId") or b.get("zone") or b.get("sceneId") or b.get("id") or f"zone_scene_{si + 1}")
                    if not vz_id.startswith("zone_") and "zoneId" not in b and "locationId" not in b:
                        vz_id = f"zone_scene_{si + 1}_{re.sub(r'[^a-z0-9_]+', '_', vz_id.lower()).strip('_')[:16]}"
                    if vz_id in seen_vzones:
                        continue
                    seen_vzones.add(vz_id)
                    vis_d = as_dict(b.get("visual") or b.get("visuals"))
                    desc_txt = str(
                        b.get("visual_prompt")
                        or b.get("visualPrompt")
                        or b.get("setting")
                        or b.get("location")
                        or vis_d.get("visual_prompt")
                        or vis_d.get("actionDescription")
                        or ""
                    ).strip()
                    if desc_txt:
                        zones.append({
                            "id": vz_id,
                            "name": str(b.get("title") or desc_txt[:48]),
                            "description": desc_txt,
                            "keyProps": extract_visual_prop_hints_from_text(desc_txt),
                        })

            all_zone_ids = {str(z.get("id") or z.get("zoneId") or "") for z in zones}
            default_zone_id = str((zones[0].get("id") or zones[0].get("zoneId") or "") if zones else "")
            for bi_b, beat in enumerate(beats):
                zone_id = str(beat.get("zoneId") or beat.get("locationId") or beat.get("zone") or default_zone_id)
                if zone_id not in all_zone_ids:
                    cand_z = f"zone_scene_{bi_b + 1}"
                    zone_id = cand_z if cand_z in all_zone_ids else default_zone_id
                visual = as_dict(beat.get("visual") or beat.get("visuals"))
                candidates = [visual.get("focusObject"), beat.get("focusObject")]
                candidates.extend(as_list(visual.get("props") or beat.get("props") or beat.get("keyProps")))
                vp_inline = str(
                    beat.get("visual_prompt")
                    or beat.get("visualPrompt")
                    or visual.get("visual_prompt")
                    or visual.get("visualPrompt")
                    or visual.get("actionDescription")
                    or ""
                ).strip()
                if vp_inline:
                    beat_zone_descs.setdefault(zone_id, vp_inline)
                    candidates.extend(extract_visual_prop_hints_from_text(vp_inline))
                for key in ("cutaway_visual", "cutawayVisual", "screenVisual", "screenContent", "polaroidVisual"):
                    candidates.append(visual.get(key) or beat.get(key))
                camera = as_dict(beat.get("camera"))
                for key in ("cutawayVisual", "cutawayContent", "screenContent", "cutawayLabel"):
                    candidates.append(camera.get(key))
                for stage in as_list(beat.get("staging")):
                    stage_obj = as_dict(stage)
                    hand_action = as_dict(stage_obj.get("twoHandAction"))
                    candidates.extend((
                        stage_obj.get("heldPropLabel"),
                        hand_action.get("propLabel"),
                    ))
                    cast_id = str(stage_obj.get("characterId") or "")
                    cast_member = next((c for c in as_list(peek_obj.get("cast")) if str(as_dict(c).get("id") or "") == cast_id), {})
                    candidates.append(as_dict(cast_member).get("heldPropLabel"))
                for item in candidates:
                    label = descriptor_text(item)
                    if label and not is_builtin_visual(label):
                        beat_assets_by_zone.setdefault(zone_id, []).append(label)

            for zi, zone in enumerate(zones):
                zone_id = str(zone.get("id") or zone.get("zoneId") or f"zone_{zi + 1}")
                palette = zone.get("palette") or {}
                labels: List[str] = []
                for key in ("keyProps", "props", "elements", "landmarks"):
                    labels.extend(filter(None, (descriptor_text(v, allow_description=False) for v in as_list(zone.get(key)))))
                labels.extend(beat_assets_by_zone.get(zone_id, []))
                labels = list(dict.fromkeys(x for x in labels if not is_builtin_visual(x)))
                if labels:
                    asset_compilation["requested"] += len(labels)
                    compiled = await compile_visual_svgs_with_gemini_cached(
                        topic=str(peek_obj.get("title") or zone.get("name") or ""),
                        prop_names=labels,
                        gemini_api_key=gem_key,
                        palette=palette,
                        asset_kind="prop",
                        diagnostics=asset_compilation["errors"],
                    )
                    asset_compilation["ready"] += len(compiled)

                raw_z_desc = " ".join(str(zone.get(k) or "") for k in ("visual_prompt", "visualPrompt", "description", "visualDescription")).strip()
                zone_text = raw_z_desc or beat_zone_descs.get(zone_id, "")
                if not zone_text:
                    zname = str(zone.get("name") or "").strip()
                    if zname and "mặc định" not in zname.lower():
                        zone_text = zname
                if zone_text and not is_builtin_visual(zone_text):
                    asset_compilation["requested"] += 1
                    compiled_bg = await compile_visual_svgs_with_gemini_cached(
                        topic=str(peek_obj.get("title") or ""),
                        prop_names=[zone_text[:220]],
                        gemini_api_key=gem_key,
                        palette=palette,
                        asset_kind="zone_bg",
                        diagnostics=asset_compilation["errors"],
                    )
                    asset_compilation["ready"] += len(compiled_bg)
                if progress_callback:
                    done = zi + 1
                    total = max(1, len(zones))
                    progress_callback(15 + int(50 * done / total), f"Đã biên dịch xong {done}/{total} zone và tài sản của zone đó...")
        except Exception as exc:
            # Asset compilation is optional; retain the deterministic procedural scene and report it.
            status = getattr(getattr(exc, "response", None), "status_code", None)
            asset_compilation["error"] = f"{type(exc).__name__}" + (f" (HTTP {status})" if status else "")
            if progress_callback:
                progress_callback(65, "Gemini không trả tài sản; tiếp tục với thư viện SVG procedural...")
    elif progress_callback:
        progress_callback(65, "Đang dùng thư viện SVG procedural và cache cục bộ...")

    try:
        if progress_callback:
            progress_callback(72, "Đang chuẩn hóa scenes/beats, thoại và chuyển cảnh...")
        sb, warnings, variety, norm_report = adapt_to_v7(
            raw_payload,
            channel_brand=brand,
            auto_director=auto_director,
            enable_explainer=enable_explainer,
            validator_fn=validate_v7_with_normalization,
            preserve_beat_structure=effective_preserve_beats,
        )

        # Tier-2 Optional AI Director Upgrade (ONLY when autoDirector=True, sparse zones were procedurally
        # compiled, GEMINI_API_KEY is available, AND beat structure is NOT audio-locked).
        ai_upgrade_diag: Dict[str, Any] = {}
        if asset_compilation.get("errors"):
            warnings = list(warnings) + [
                "Gemini Visual Art Compiler bỏ qua batch "
                f"{e.get('assetKind')} (HTTP {e.get('httpStatus') or 'N/A'}: {e.get('errorType')}) — "
                "giữ SVG procedural/cache."
                for e in asset_compilation["errors"][:4]
            ]
        if (
            not effective_preserve_beats
            and auto_director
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
                diagnostics=ai_upgrade_diag,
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
                        preserve_beat_structure=True,
                    )
                    if len(sb2.get("beats") or []) == len(orig_speeches):
                        sb = enforce_verbatim_speeches_on_v7(sb2, orig_speeches)
                        warnings = w2
                        variety = v2
                        norm_report["usedAiAutoAdapt"] = True
                        norm_report.setdefault("actions", []).append(
                            "Tier-2 Gemini AI Director: đã nâng cấp vật thể 3D & SVG (giữ nguyên văn 100% lời thoại tiếng Việt)."
                        )
                    else:
                        ai_upgrade_diag["error"] = (
                            f"Gemini Tier-2 trả {len(sb2.get('beats') or [])} beats thay vì {len(orig_speeches)} — bỏ qua nâng cấp."
                        )
                        logger.warning(ai_upgrade_diag["error"])
                except Exception as exc:
                    _status, _body = _http_error_details_for_upgrade(exc)
                    logger.warning(
                        "Gemini Tier-2 upgrade apply failed (%s%s): %s body=%r",
                        type(exc).__name__, f" HTTP {_status}" if _status else "", str(exc)[:200], _body,
                    )
                    ai_upgrade_diag["error"] = f"{type(exc).__name__}" + (f" HTTP {_status}" if _status else "")
            if ai_upgrade_diag.get("error") and not ai_upgrade_diag.get("used"):
                warnings = list(warnings) + [
                    "Gemini Tier-2 nâng cấp 3D bị bỏ qua: " + str(ai_upgrade_diag.get("error"))
                ]

        if effective_preserve_beats and source_beat_snapshot:
            compiled_beats = [b for b in (sb.get("beats") or []) if isinstance(b, dict)]
            src_ids = [bid for bid, _ in source_beat_snapshot]
            out_ids = [str(b.get("beatId") or "") for b in compiled_beats]
            if len(compiled_beats) != len(source_beat_snapshot) or out_ids != src_ids:
                src_set = set(src_ids)
                out_set = set(out_ids)
                added = [bid for bid in out_ids if bid not in src_set][:6]
                removed = [bid for bid in src_ids if bid not in out_set][:6]
                raise ValueError(
                    f"Bước biên dịch đã làm thay đổi beats đã khóa audio "
                    f"({len(source_beat_snapshot)} → {len(compiled_beats)}; added={added}, removed={removed})."
                )
            if isinstance(peek_obj, dict) and peek_obj.get("audioUrl"):
                sb["audioUrl"] = peek_obj.get("audioUrl")
                sb["audioSpeechHash"] = compute_storyboard_speech_hash(sb)

        if progress_callback:
            progress_callback(94, "Storyboard đã chuẩn hóa; đang hoàn tất kiểm định...")

        return {
            "storyboard": sb,
            "warnings": warnings,
            "shotVariety": variety,
            "normalization": {
                **norm_report,
                "assetCompilation": asset_compilation,
                **({"aiUpgrade": ai_upgrade_diag} if ai_upgrade_diag else {}),
            },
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
    if enable_ai_auto_adapt and not effective_preserve_beats and isinstance(raw_payload, dict):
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


def _raw_v7_import_request(req: ValidateV7Request) -> Any:
    if req.raw_json_text is not None:
        return req.raw_json_text
    if req.storyboard is not None:
        return req.storyboard
    return req.model_dump(exclude={
        "channelBrand", "autoDirector", "enableExplainer", "enableAiAutoAdapt", "compileAiAssets", "preserveBeatStructure", "raw_json_text",
    })


async def _execute_v7_import_job(job_id: str, req: ValidateV7Request) -> None:
    def report_progress(percent: int, message: str) -> None:
        _update_v7_import_job(job_id, progress=max(0, min(99, int(percent))), message=message)

    try:
        _update_v7_import_job(job_id, status="running", progress=3, message="Đang bắt đầu Universal Import...")
        result = await _run_universal_v7_import(
            raw_payload=_raw_v7_import_request(req),
            channel_brand=req.channelBrand,
            enable_ai_auto_adapt=req.enableAiAutoAdapt,
            auto_director=req.autoDirector,
            enable_explainer=req.enableExplainer,
            compile_ai_assets=req.compileAiAssets,
            preserve_beat_structure=req.preserveBeatStructure,
            progress_callback=report_progress,
        )
        if isinstance(result, JSONResponse):
            body = json.loads(result.body.decode("utf-8"))
            _update_v7_import_job(
                job_id,
                status="failed",
                httpStatus=result.status_code,
                error=body.get("detail") or "JSON chưa hợp lệ.",
                errors=body.get("errors") or [],
                message="Universal Import không thể kiểm định JSON.",
            )
            return
        _update_v7_import_job(
            job_id,
            status="completed",
            progress=100,
            message="Universal Import và biên dịch tài sản đã hoàn tất.",
            result=result,
        )
    except Exception as exc:
        _update_v7_import_job(
            job_id,
            status="failed",
            error=f"{type(exc).__name__}: {exc}",
            message="Universal Import gặp lỗi.",
        )


@router.post("/validate/start")
async def api_start_v7_import(req: ValidateV7Request):
    """Starts async universal JSON import so the client can show measured stage progress."""
    job_id = f"v7i_{uuid.uuid4().hex[:12]}"
    now = time.time()
    with _V7_IMPORT_JOBS_LOCK:
        if len(_V7_IMPORT_JOBS) >= 120:
            oldest = min(_V7_IMPORT_JOBS, key=lambda key: _V7_IMPORT_JOBS[key].get("updatedAt", 0))
            _V7_IMPORT_JOBS.pop(oldest, None)
        _V7_IMPORT_JOBS[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "progress": 0,
            "message": "Đã nhận JSON, đang xếp hàng nhập...",
            "createdAt": now,
            "updatedAt": now,
        }
    asyncio.create_task(_execute_v7_import_job(job_id, req))
    return {"job_id": job_id, "status": "queued", "progress": 0}


@router.get("/validate/status/{job_id}")
async def api_v7_import_status(job_id: str):
    with _V7_IMPORT_JOBS_LOCK:
        job = _V7_IMPORT_JOBS.get(job_id)
        snapshot = dict(job) if job else None
    if snapshot is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tác vụ Universal Import ({job_id}).")
    return snapshot


@router.post("/validate")
async def api_validate_v7_storyboard(req: ValidateV7Request):
    return await _run_universal_v7_import(
        raw_payload=_raw_v7_import_request(req),
        channel_brand=req.channelBrand,
        enable_ai_auto_adapt=req.enableAiAutoAdapt,
        auto_director=req.autoDirector,
        enable_explainer=req.enableExplainer,
        compile_ai_assets=req.compileAiAssets,
        preserve_beat_structure=req.preserveBeatStructure,
    )


@v7_short_router.post("/import")
async def api_v7_short_import(req: ValidateV7Request):
    """Shorthand alias `POST /api/v7/import` accepting `{raw_json_text}`, `{storyboard}`, or raw JSON directly."""
    if req.raw_json_text is not None:
        raw_sb: Any = req.raw_json_text
    elif req.storyboard is not None:
        raw_sb = req.storyboard
    else:
        raw_sb = req.model_dump(exclude={"channelBrand", "autoDirector", "enableExplainer", "enableAiAutoAdapt", "compileAiAssets", "preserveBeatStructure", "raw_json_text"})
    return await _run_universal_v7_import(
        raw_payload=raw_sb,
        channel_brand=req.channelBrand,
        enable_ai_auto_adapt=req.enableAiAutoAdapt,
        auto_director=req.autoDirector,
        enable_explainer=req.enableExplainer,
        compile_ai_assets=req.compileAiAssets,
        preserve_beat_structure=req.preserveBeatStructure,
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
        import asyncio as _asyncio
        queue = _asyncio.Queue()
        sentinel = object()

        async def _producer():
            try:
                async for evt in synthesize_v7_storyboard_audio_stream(
                    storyboard=req.storyboard,
                    output_m4a_path=out_m4a,
                    narrator_voice=req.narratorVoice,
                    persona_id=req.personaId,
                    bgm_pack=req.bgmPack,
                    beat_fallback_policy=req.fallbackPolicy,
                ):
                    if evt.get("event") == "complete":
                        STATIC_DIR.mkdir(parents=True, exist_ok=True)
                        static_dst = STATIC_DIR / m4a_name
                        shutil.copy2(out_m4a, static_dst)
                        evt["audioUrl"] = f"/static/{m4a_name}"
                        if isinstance(evt.get("storyboard"), dict):
                            evt["storyboard"]["audioUrl"] = f"/static/{m4a_name}"
                    await queue.put(f"data: {json.dumps(evt, ensure_ascii=False)}\n\n")
            except Exception as exc:
                err_evt = {"event": "error", "detail": f"Lỗi tạo âm thanh V7: {exc}"}
                await queue.put(f"data: {json.dumps(err_evt, ensure_ascii=False)}\n\n")
            finally:
                await queue.put(sentinel)

        task = _asyncio.create_task(_producer())
        try:
            while True:
                try:
                    item = await _asyncio.wait_for(queue.get(), timeout=4.0)
                except _asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if item is sentinel:
                    break
                yield item
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _resolve_existing_v7_audio_path(audio_url: Optional[str]) -> Optional[str]:
    if not audio_url:
        return None
    cand_name = Path(str(audio_url).split("?", 1)[0]).name
    for d in (EXPORT_TMP_DIR, EXPORT_V7_DIR, STATIC_DIR, Path(settings.AUDIO_STORAGE_PATH), Path(settings.AUDIO_STORAGE_PATH) / "story25d"):
        cand = (d / cand_name).resolve()
        if cand.is_file():
            return str(cand)
    return None


def _prepare_v7_export_assets(
    storyboard: Dict[str, Any],
    api_base_url: str,
    export_job_id: str,
) -> tuple[Dict[str, Any], str, Dict[str, Any]]:
    """Resolve Stage-2 assets for a real MP4 export and expose cache files by API URL."""
    asset_run_id = f"export_assets_{re.sub(r'[^A-Za-z0-9_-]+', '_', export_job_id)}"
    pipeline = _build_v7_pipeline(strict_assets=False)
    manifest = pipeline.run(storyboard, run_id=asset_run_id)
    asset_run_id = str(manifest.get("runId") or asset_run_id)
    run_dir = pipeline.get_run_dir(asset_run_id)
    payload_path = run_dir / "02_assets.json"

    requests = _extract_asset_request_dicts(storyboard)
    generated_requests = _build_auto_bg_plate_asset_requests(storyboard, requests)
    requests.extend(generated_requests)
    zone_ids: Dict[str, str] = {}
    for item in requests:
        if not isinstance(item, dict):
            continue
        metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        asset_id = str(item.get("asset_id") or item.get("assetId") or "").strip()
        zone_id = item.get("zone_id") or item.get("zoneId") or metadata.get("zoneId") or metadata.get("zone_id")
        if asset_id and zone_id:
            zone_ids[asset_id] = str(zone_id)

    def asset_url_for_file(_asset_id: str, filename: str) -> str:
        route = _v7_pipeline_asset_url(asset_run_id, filename) or ""
        return f"{api_base_url.rstrip('/')}{route}"

    render_storyboard, routes = storyboard_with_local_bg_plate_results(
        storyboard,
        payload_path,
        asset_url_for_file,
        asset_zone_ids=zone_ids,
    )
    available = {str(path) for path in routes.values()}
    with _V7_EXPORT_ASSET_ROUTE_LOCK:
        _V7_EXPORT_ASSET_ROUTE_STATS[asset_run_id] = {
            "routeCount": 0,
            "served": set(),
            "available": available,
            "routes": routes,
        }
    logging.getLogger(__name__).info(
        "V7 export asset stage run=%s ready_bg_plates=%d local_files=%d",
        asset_run_id,
        sum(1 for asset in render_storyboard.get("assets", []) if asset.get("assetType") == "bg_plate" and asset.get("status") == "ready"),
        len(available),
    )
    return render_storyboard, asset_run_id, {
        "localBgPlateRouteCount": 0,
        "localBgPlateFilesAvailable": sorted(available),
        "localBgPlateFilesServed": [],
        "bgPlateAssetRunId": asset_run_id,
    }


def _v7_export_asset_metrics(asset_run_id: Optional[str], *, pop: bool = False) -> Dict[str, Any]:
    if not asset_run_id:
        return {
            "localBgPlateRouteCount": 0,
            "localBgPlateFilesAvailable": [],
            "localBgPlateFilesServed": [],
        }
    with _V7_EXPORT_ASSET_ROUTE_LOCK:
        state = _V7_EXPORT_ASSET_ROUTE_STATS.get(asset_run_id)
        if state is None:
            return {
                "localBgPlateRouteCount": 0,
                "localBgPlateFilesAvailable": [],
                "localBgPlateFilesServed": [],
                "bgPlateAssetRunId": asset_run_id,
            }
        metrics = {
            "localBgPlateRouteCount": int(state["routeCount"]),
            "localBgPlateFilesAvailable": sorted(state["available"]),
            "localBgPlateFilesServed": sorted(state["served"]),
            "bgPlateAssetRunId": asset_run_id,
        }
        if pop:
            _V7_EXPORT_ASSET_ROUTE_STATS.pop(asset_run_id, None)
        return metrics


async def _execute_v7_export_job(
    job_id: str,
    sb: Dict[str, Any],
    req: RenderV7Request,
    warnings: list,
    variety: Dict[str, Any],
    api_base_url: str = "",
) -> None:
    """Background worker executing Audio Synthesis + Playwright WebGL -> FFmpeg libx264/yuv420p/aac/+faststart."""
    audio_m4a_path: Optional[str] = None
    generated_audio_path: Optional[Path] = None
    out_mp4: Optional[Path] = None
    asset_run_id: Optional[str] = None
    try:
        if _v7_export_cancel_requested(job_id):
            raise RuntimeError("EXPORT_CANCELLED")
        ensure_export_dirs()
        export_job_store.update_job(
            job_id,
            status="running",
            progress=5,
            stage="preparing_audio" if not req.skipAudioSynthesis else "preparing_audio",
            phase="preparing_audio",
            message="Đang chuẩn bị pipeline audio/render V7...",
        )
        story_id = re.sub(r"[^A-Za-z0-9_-]+", "_", str(sb.get("storyId") or f"v7_{uuid.uuid4().hex[:8]}"))
        run_id = job_id.split("_")[-1][:8]

        if not req.skipAudioSynthesis:
            export_job_store.update_job(
                job_id,
                progress=10,
                stage="preparing_audio",
                phase="preparing_audio",
                message="Đang tổng hợp giọng đọc & âm thanh 3D V7 (-14 LUFS)...",
            )
            audio_m4a_path = str(EXPORT_TMP_DIR / f"{story_id}_{run_id}.m4a")
            generated_audio_path = Path(audio_m4a_path)
            audio_state: Dict[str, Any] = {
                "startedAt": time.monotonic(),
                "completedBeats": 0,
                "totalBeats": len(sb.get("beats") or []),
                "message": "Đang khởi tạo TTS, BGM và soundscape...",
            }

            async def _synthesize_audio_for_job() -> Optional[Dict[str, Any]]:
                last_evt: Optional[Dict[str, Any]] = None
                async for evt in synthesize_v7_storyboard_audio_stream(
                    storyboard=sb,
                    output_m4a_path=audio_m4a_path,
                    narrator_voice=req.narratorVoice,
                    persona_id=req.personaId,
                    bgm_pack=req.bgmPack,
                    beat_fallback_policy=req.fallbackPolicy,
                ):
                    if evt.get("event") == "progress":
                        p = int(evt.get("percent") or 0)
                        audio_state["completedBeats"] = int(evt.get("completedBeats") or audio_state["completedBeats"])
                        audio_state["totalBeats"] = int(evt.get("totalBeats") or audio_state["totalBeats"])
                        audio_state["message"] = str(evt.get("message") or "Đang tạo giọng đọc V7...")
                        export_job_store.update_job(
                            job_id,
                            progress=min(32, 10 + int(p * 0.22)),
                            stage="preparing_audio",
                            phase="preparing_audio",
                            message=audio_state["message"],
                            audioCompletedBeats=audio_state["completedBeats"],
                            audioTotalBeats=audio_state["totalBeats"],
                        )
                    elif evt.get("event") == "complete":
                        last_evt = evt
                return last_evt

            audio_task = asyncio.create_task(_synthesize_audio_for_job())
            last_heartbeat_monotonic = time.monotonic()
            while not audio_task.done():
                if _v7_export_cancel_requested(job_id):
                    audio_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await audio_task
                    raise RuntimeError("EXPORT_CANCELLED")
                now_mono = time.monotonic()
                if now_mono - last_heartbeat_monotonic >= 5.0:
                    elapsed = int(now_mono - float(audio_state["startedAt"]))
                    done_beats = int(audio_state["completedBeats"])
                    total_beats = int(audio_state["totalBeats"])
                    if total_beats > 0 and done_beats >= total_beats:
                        heartbeat_message = (
                            f"Đang mix BGM/SFX và mastering audio · {done_beats}/{total_beats} beat sẵn sàng · "
                            f"đo loudness/true peak ({elapsed}s)."
                        )
                    else:
                        heartbeat_message = (
                            f"Đang tổng hợp audio · {done_beats}/{total_beats} beat đã hoàn tất · "
                            f"TTS/provider đang xử lý ({elapsed}s)."
                        )
                    export_job_store.update_job(
                        job_id,
                        phase="preparing_audio",
                        stage="preparing_audio",
                        message=heartbeat_message,
                        audioCompletedBeats=done_beats,
                        audioTotalBeats=total_beats,
                        audioElapsedSec=elapsed,
                    )
                    last_heartbeat_monotonic = now_mono
                await asyncio.sleep(0.25)
            last_complete = audio_task.result()
            if last_complete and isinstance(last_complete.get("storyboard"), dict):
                sb = last_complete["storyboard"]
                warnings = list(last_complete.get("warnings") or warnings)
                variety = dict(last_complete.get("shotVariety") or variety)
            if not last_complete:
                raise RuntimeError("Tổng hợp âm thanh V7 kết thúc mà không trả về kết quả hoàn tất.")
            audio_file = Path(audio_m4a_path)
            if not audio_file.is_file() or audio_file.stat().st_size < 1024:
                raise RuntimeError("Tổng hợp âm thanh V7 không tạo được tệp AAC hợp lệ.")
            if str(sb.get("ttsEngineUsed") or "none") == "none":
                raise RuntimeError("Tổng hợp âm thanh V7 không tạo được giọng đọc.")
        else:
            audio_m4a_path = _resolve_existing_v7_audio_path(sb.get("audioUrl"))
            if sb.get("audioUrl") and not audio_m4a_path:
                raise RuntimeError(
                    f"Không tìm thấy tệp audio đã tạo cho storyboard (audioUrl={sb.get('audioUrl')!r}). "
                    "Hãy bấm Tạo Giọng Đọc lại để xuất audio mới trước khi render MP4."
                )

        out_fname = f"story25d_v7_{story_id}_{run_id}.mp4"
        out_mp4 = EXPORT_V7_DIR / out_fname

        render_fps = int(req.fps or sb.get("fps") or 30)
        planned_dur = float(sb.get("totalDurationSec") or 0.0)
        if planned_dur <= 0.0:
            planned_dur = max(
                1.0,
                sum(float(b.get("durationSec") or 2.4) for b in (sb.get("beats") or []) if isinstance(b, dict)),
            )
        planned_frames = max(1, int(round(planned_dur * max(1, render_fps))))

        def _on_frame_progress(
            frame_idx: int,
            total_frames: int,
            msg: str,
            meta: Optional[Dict[str, Any]] = None,
        ) -> None:
            meta = meta or {}
            phase = str(meta.get("phase") or "rendering")
            fields: Dict[str, Any] = {
                "phase": phase,
                "stage": phase,
                "totalFrames": int(total_frames),
                "message": msg,
            }
            if phase == "rendering":
                pct = 35 + int((frame_idx / max(1, total_frames)) * 60)
                fields["progress"] = min(95, pct)
                fields["stage"] = "rendering"
            elif phase == "finalizing":
                fields["progress"] = 96
                fields["stage"] = "finalizing"
            elif phase == "qa":
                fields["progress"] = 97
                fields["stage"] = "qa"
            for key in (
                "frame",
                "beatId",
                "currentFps",
                "etaSec",
                "elapsedSec",
                "renderElapsedSec",
                "renderFpsAvg",
                "captureMode",
            ):
                if key in meta:
                    fields[key] = meta[key]
            export_job_store.update_job(job_id, **fields)

        export_job_store.update_job(
            job_id,
            progress=33,
            stage="launching_browser",
            phase="launching_browser",
            totalFrames=planned_frames,
            frame=0,
            beatId=None,
            currentFps=None,
            etaSec=None,
            elapsedSec=0.0,
            message="Audio sẵn sàng · đang khởi chạy Chromium/WebGL...",
        )

        export_job_store.update_job(
            job_id,
            progress=29,
            stage="preparing_assets",
            phase="preparing_assets",
            message="Đang tạo/nạp bg_plate theo zone và nối asset cache cho Chromium...",
        )
        sb, asset_run_id, _asset_metrics = await asyncio.to_thread(
            _prepare_v7_export_assets,
            sb,
            api_base_url,
            job_id,
        )
        req_aspect = req.aspectRatio or req.aspect_ratio
        render_w, render_h = resolve_v7_render_dimensions(
            sb, req.width, req.height, aspect_ratio=req_aspect
        )
        render_res = await asyncio.to_thread(
            render_v7_mp4,
            sb,
            str(out_mp4),
            audio_m4a_path,
            render_w,
            render_h,
            req.fps,
            _on_frame_progress,
            lambda: _v7_export_cancel_requested(job_id),
            aspect_ratio=req_aspect,
        )
        if _v7_export_cancel_requested(job_id):
            raise RuntimeError("EXPORT_CANCELLED")
        render_warnings = render_res.get("warnings") if isinstance(render_res, dict) else []
        if isinstance(render_warnings, list):
            warnings = list(dict.fromkeys([*warnings, *[str(w) for w in render_warnings if w]]))
        qa = render_res.get("qa") if isinstance(render_res, dict) else None
        if not req.skipAudioSynthesis and isinstance(qa, dict) and not qa.get("passed", False):
            out_mp4.unlink(missing_ok=True)
            raise RuntimeError(str(qa.get("summary") or "Kiểm tra chất lượng MP4/âm thanh V7 không đạt."))
        file_size = verify_valid_mp4_file(out_mp4)
        preview_url = f"/api/studio/videos/preview/{out_fname}"
        download_url = f"/api/studio/videos/download/{out_fname}"

        export_job_store.update_job(
            job_id,
            status="completed",
            progress=100,
            stage="completed",
            phase="completed",
            message=f"Xuất MP4 3D V7 thành công ({render_res['durationSec']}s · {round(file_size / (1024 * 1024), 2)} MB)!",
            error=None,
            filename=out_fname,
            preview_url=preview_url,
            download_url=download_url,
            videoUrl=preview_url,
            durationSec=render_res["durationSec"],
            totalFrames=render_res["totalFrames"],
            width=render_res["width"],
            height=render_res["height"],
            fileSizeBytes=file_size,
            qa=render_res["qa"],
            warnings=warnings,
            shotVariety=variety,
            consoleErrors=render_res["consoleErrors"],
            storyboard=sb,
            frame=int(render_res.get("totalFrames") or 0),
            beatId=None,
            currentFps=render_res.get("renderFpsAvg"),
            etaSec=0.0,
            elapsedSec=render_res.get("renderElapsedSec"),
            renderElapsedSec=render_res.get("renderElapsedSec"),
            renderFpsAvg=render_res.get("renderFpsAvg"),
            captureMode=render_res.get("captureMode"),
            webglRenderer=render_res.get("webglRenderer"),
            **_v7_export_asset_metrics(asset_run_id, pop=True),
        )
    except Exception as exc:
        cancelled = _v7_export_cancel_requested(job_id) or str(exc) == "EXPORT_CANCELLED"
        if cancelled:
            # Only remove audio synthesized for this job — never delete a pre-existing
            # storyboard audio file resolved via skipAudioSynthesis.
            if generated_audio_path is not None:
                generated_audio_path.unlink(missing_ok=True)
            if isinstance(out_mp4, Path):
                out_mp4.unlink(missing_ok=True)
        if not cancelled:
            traceback.print_exc()
        export_job_store.update_job(
            job_id,
            status="cancelled" if cancelled else "failed",
            stage="cancelled" if cancelled else "failed",
            phase="cancelled" if cancelled else "failed",
            etaSec=None,
            error=None if cancelled else f"{type(exc).__name__}: {exc}",
            message=(
                "Đã hủy tác vụ xuất MP4 V7 và giải phóng Chromium/FFmpeg."
                if cancelled
                else f"Lỗi xuất MP4 V7: {exc}"
            ),
            **_v7_export_asset_metrics(asset_run_id, pop=True),
        )


def _v7_export_cancel_requested(job_id: str) -> bool:
    job = export_job_store.get_job(job_id)
    return bool(job and job.get("cancelRequested"))


@router.post("/render-mp4/start")
async def api_v7_render_mp4_start(req: RenderV7Request, request: Request):
    """Starts an isolated Async V7 MP4 Export Job and immediately returns `{job_id}` (<1s, HTTP 200)."""
    brand = load_dashboard_channel_brand("YTBER")
    try:
        sb, warnings, variety = validate_and_repair_v7_storyboard(req.storyboard, channel_brand=brand)
    except ValidationError as exc:
        return JSONResponse(status_code=422, content=format_pydantic_errors_vi(exc))
    except Exception as exc:
        return JSONResponse(status_code=422, content={"detail": f"JSON V7 không hợp lệ trước khi render: {exc}"})

    ensure_export_dirs()
    story_id = re.sub(r"[^A-Za-z0-9_-]+", "_", str(sb.get("storyId") or f"v7_{uuid.uuid4().hex[:8]}"))
    req_aspect = req.aspectRatio or req.aspect_ratio
    w, h = resolve_v7_render_dimensions(sb, req.width, req.height, aspect_ratio=req_aspect)
    fps = int(req.fps or sb.get("fps") or 30)
    planned_dur = float(sb.get("totalDurationSec") or 0.0)
    if planned_dur <= 0.0:
        planned_dur = max(
            1.0,
            sum(float(b.get("durationSec") or 2.4) for b in (sb.get("beats") or []) if isinstance(b, dict)),
        )
    planned_frames = max(1, int(round(planned_dur * max(1, fps))))
    job = export_job_store.create_job(
        engine="v7",
        story_id=story_id,
        width=w,
        height=h,
        fps=fps,
        total_frames=planned_frames,
    )
    asyncio.create_task(
        _execute_v7_export_job(
            job["job_id"], sb, req, warnings, variety,
            api_base_url=str(request.base_url).rstrip("/"),
        )
    )
    return {
        "job_id": job["job_id"],
        "status": "queued",
        "phase": "queued",
        "progress": 0,
        "frame": 0,
        "totalFrames": planned_frames,
        "message": "Đã xếp hàng · tổng số frame ước tính đã được tính trước khi tổng hợp audio.",
        "status_url": f"/api/studio/render-mp4/status/{job['job_id']}",
    }


@router.get("/render-mp4/status/{job_id}")
async def api_v7_render_mp4_status(job_id: str):
    """Polls status, progress, error details, and final `preview_url` + `download_url` of a V7 export job."""
    job = export_job_store.get_job(job_id)
    if not job or job.get("engine") != "v7":
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tác vụ xuất video V7 ({job_id}).")
    return job


@router.post("/render-mp4/cancel/{job_id}")
async def api_v7_render_mp4_cancel(job_id: str):
    """Requests cancellation; the Playwright/FFmpeg worker stops at the next frame boundary."""
    job = export_job_store.get_job(job_id)
    if not job or job.get("engine") != "v7":
        raise HTTPException(status_code=404, detail=f"Không tìm thấy tác vụ xuất video V7 ({job_id}).")
    if job.get("status") in ("completed", "failed", "cancelled"):
        return job
    updated = export_job_store.update_job(
        job_id,
        cancelRequested=True,
        message="Đang dừng tác vụ xuất V7 · giải phóng Chromium & FFmpeg sau frame hiện tại...",
    )
    return updated or job


@router.get("/videos/preview/{filename}")
async def api_v7_preview_video(filename: str):
    """Inline HTTP Range-compatible MP4 streaming for `<video>` preview on Chrome/Safari."""
    clean = validate_safe_mp4_name(filename)
    for d in (EXPORT_V7_DIR, Path(settings.RENDER_STORAGE_PATH) / "story25d"):
        base = d.resolve()
        cand = (base / clean).resolve()
        if cand.is_file() and cand.is_relative_to(base):
            return serve_mp4_preview_response(cand)
    raise HTTPException(status_code=404, detail="Không tìm thấy video V7 để xem trước.")


@router.get("/videos/download/{filename}")
async def api_v7_download_video(filename: str):
    """Dedicated attachment download route (`Content-Disposition: attachment`) for V7 MP4."""
    clean = validate_safe_mp4_name(filename)
    for d in (EXPORT_V7_DIR, Path(settings.RENDER_STORAGE_PATH) / "story25d"):
        base = d.resolve()
        cand = (base / clean).resolve()
        if cand.is_file() and cand.is_relative_to(base):
            return serve_mp4_download_response(cand, clean)
    raise HTTPException(status_code=404, detail="Không tìm thấy video V7 để tải xuống.")


@router.post("/render-mp4")
async def api_v7_render_mp4(req: RenderV7Request, request: Request):
    """Backward-compatible synchronous V7 MP4 export (writes strictly to isolated temp dir outside source tree)."""
    brand = load_dashboard_channel_brand("YTBER")
    try:
        sb, warnings, variety = validate_and_repair_v7_storyboard(req.storyboard, channel_brand=brand)
    except ValidationError as exc:
        return JSONResponse(status_code=422, content=format_pydantic_errors_vi(exc))
    except Exception as exc:
        return JSONResponse(status_code=422, content={"detail": f"JSON V7 không hợp lệ trước khi render: {exc}"})

    story_id = re.sub(r"[^A-Za-z0-9_-]+", "_", str(sb.get("storyId") or f"v7_{uuid.uuid4().hex[:8]}"))
    run_id = uuid.uuid4().hex[:6]

    ensure_export_dirs()
    audio_m4a_path: Optional[str] = None

    if not req.skipAudioSynthesis:
        audio_m4a_path = str(EXPORT_TMP_DIR / f"{story_id}_{run_id}.m4a")
        last_complete: Optional[Dict[str, Any]] = None
        async for evt in synthesize_v7_storyboard_audio_stream(
            storyboard=sb,
            output_m4a_path=audio_m4a_path,
            narrator_voice=req.narratorVoice,
            persona_id=req.personaId,
            bgm_pack=req.bgmPack,
            beat_fallback_policy=req.fallbackPolicy,
        ):
            if evt.get("event") == "complete":
                last_complete = evt
        if last_complete and isinstance(last_complete.get("storyboard"), dict):
            sb = last_complete["storyboard"]
            warnings = list(last_complete.get("warnings") or warnings)
            variety = dict(last_complete.get("shotVariety") or variety)
    else:
        audio_m4a_path = _resolve_existing_v7_audio_path(sb.get("audioUrl"))
        if sb.get("audioUrl") and not audio_m4a_path:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Không tìm thấy tệp audio đã tạo cho storyboard (audioUrl={sb.get('audioUrl')!r}). "
                    "Hãy tạo lại giọng đọc trước khi render MP4."
                ),
            )

    sb, asset_run_id, _asset_metrics = await asyncio.to_thread(
        _prepare_v7_export_assets,
        sb,
        str(request.base_url).rstrip("/"),
        f"sync_{story_id}_{run_id}",
    )
    out_fname = f"story25d_v7_{story_id}_{run_id}.mp4"
    out_mp4 = V7_RENDERS_DIR / out_fname

    req_aspect = req.aspectRatio or req.aspect_ratio
    render_w, render_h = resolve_v7_render_dimensions(sb, req.width, req.height, aspect_ratio=req_aspect)
    try:
        render_res = await asyncio.to_thread(
            render_v7_mp4,
            sb,
            str(out_mp4),
            audio_m4a_path,
            render_w,
            render_h,
            req.fps,
            aspect_ratio=req_aspect,
        )
    except Exception:
        _v7_export_asset_metrics(asset_run_id, pop=True)
        raise
    file_size = verify_valid_mp4_file(out_mp4)
    preview_url = f"/api/studio/videos/preview/{out_fname}"
    download_url = f"/api/studio/videos/download/{out_fname}"

    return {
        "filename": out_fname,
        "preview_url": preview_url,
        "download_url": download_url,
        "videoUrl": preview_url,
        "fileSizeBytes": file_size,
        "durationSec": render_res["durationSec"],
        "totalFrames": render_res["totalFrames"],
        "width": render_res["width"],
        "height": render_res["height"],
        "qa": render_res["qa"],
        "warnings": warnings,
        "shotVariety": variety,
        "consoleErrors": render_res["consoleErrors"],
        "storyboard": sb,
        **_v7_export_asset_metrics(asset_run_id, pop=True),
    }


# ---------------------------------------------------------------------------
# Engine V7 8-stage pipeline routes (Phase 2B — Đợt 2)
# ---------------------------------------------------------------------------

def _v7_pipeline_runs_dir() -> Path:
    """Default runs dir lives under ignored runtime storage; env can override for tests/ops."""
    configured = str(os.environ.get("V7_PIPELINE_RUNS_DIR") or "").strip()
    if configured:
        return Path(configured)
    return Path(settings.RENDER_STORAGE_PATH) / "v7_pipeline_runs"


def _v7_pipeline_run_dir(run_id: str) -> Path:
    return _v7_pipeline_runs_dir() / V7Pipeline._safe_run_dir_name(run_id)


_V7_PIPELINE_ASSET_MIME_TYPES: Dict[str, str] = {
    ".png": "image/png",
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".avif": "image/avif",
    ".glb": "model/gltf-binary",
}
_V7_PIPELINE_ASSET_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,180}$")
_V7_EXPORT_ASSET_ROUTE_LOCK = threading.Lock()
_V7_EXPORT_ASSET_ROUTE_STATS: Dict[str, Dict[str, Any]] = {}


def _v7_pipeline_asset_url(run_id: str, filename: Optional[str]) -> Optional[str]:
    if not filename:
        return None
    return (
        f"/api/v1/director/v7/pipeline/runs/{quote(str(run_id), safe='')}"
        f"/assets/{quote(str(filename), safe='')}"
    )


def _v7_pipeline_asset_mime(filename: str) -> Optional[str]:
    return _V7_PIPELINE_ASSET_MIME_TYPES.get(Path(str(filename)).suffix.lower())


def _v7_pipeline_asset_results(run_dir: Path) -> list[Dict[str, Any]]:
    payload = _read_v7_pipeline_json(run_dir / "02_assets.json")
    raw_results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(raw_results, list):
        return []
    return [dict(item) for item in raw_results if isinstance(item, dict)]


def _v7_pipeline_assets_summary(run_id: str, run_dir: Path) -> list[Dict[str, Any]]:
    summary: list[Dict[str, Any]] = []
    for raw in _v7_pipeline_asset_results(run_dir):
        artifact_path = raw.get("artifact_path") or raw.get("artifactPath")
        depth_path = raw.get("depth_map_path") or raw.get("depthMapPath")
        metadata = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
        artifact_name = Path(str(artifact_path)).name if artifact_path else None
        depth_name = Path(str(depth_path)).name if depth_path else None
        warning = raw.get("warning") if isinstance(raw.get("warning"), dict) else None
        summary.append(
            {
                "assetId": str(raw.get("asset_id") or raw.get("assetId") or ""),
                "assetType": str(raw.get("asset_type") or raw.get("assetType") or ""),
                "status": str(raw.get("status") or "missing"),
                "provider": raw.get("provider"),
                "workflowOrModel": raw.get("workflow_or_model") or raw.get("workflowOrModel"),
                "licenseNote": raw.get("license_note") or raw.get("licenseNote"),
                "checksum": raw.get("checksum"),
                "tags": list(raw.get("tags") or []) if isinstance(raw.get("tags"), list) else [],
                "artifactFilename": artifact_name,
                "depthMapFilename": depth_name,
                "artifactUrl": (
                    _v7_pipeline_asset_url(run_id, artifact_name)
                    if artifact_name and raw.get("status") == "ready"
                    else None
                ),
                "depthMapUrl": (
                    _v7_pipeline_asset_url(run_id, depth_name)
                    if depth_name and raw.get("status") == "ready"
                    else None
                ),
                "depthMapChecksum": metadata.get("depthMapChecksum"),
                "warning": warning,
            }
        )
    return summary


def _v7_pipeline_asset_allowed_roots(run_dir: Path) -> list[Path]:
    roots: list[Path] = []
    for candidate in (run_dir, _v7_pipeline_runs_dir() / "_asset_cache"):
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved not in roots:
            roots.append(resolved)
    return roots


def _v7_pipeline_safe_asset_path(path: Path, allowed_roots: list[Path]) -> Optional[Path]:
    """Resolve symlinks and only allow whitelisted regular files inside allowed roots."""
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not resolved.is_file():
        return None
    if _v7_pipeline_asset_mime(resolved.name) is None:
        return None
    if not any(resolved.is_relative_to(root) for root in allowed_roots):
        return None
    return resolved


def _v7_pipeline_find_asset(run_dir: Path, asset_ref: str) -> Optional[Path]:
    allowed_roots = _v7_pipeline_asset_allowed_roots(run_dir)
    candidates: list[Path] = [run_dir / asset_ref]
    for raw in _v7_pipeline_asset_results(run_dir):
        if str(raw.get("status") or "") != "ready":
            continue
        asset_id = str(raw.get("asset_id") or raw.get("assetId") or "")
        for key in ("artifact_path", "artifactPath"):
            raw_path = raw.get(key)
            if not raw_path:
                continue
            candidate = Path(str(raw_path))
            aliases = {candidate.name}
            if asset_id:
                aliases.add(f"{asset_id}{candidate.suffix.lower()}")
            if asset_ref in aliases:
                candidates.append(candidate)
        for key in ("depth_map_path", "depthMapPath"):
            raw_path = raw.get(key)
            if not raw_path:
                continue
            candidate = Path(str(raw_path))
            aliases = {candidate.name}
            if asset_id:
                aliases.add(f"{asset_id}_depth{candidate.suffix.lower()}")
            if asset_ref in aliases:
                candidates.append(candidate)
    for candidate in candidates:
        resolved = _v7_pipeline_safe_asset_path(candidate, allowed_roots)
        if resolved is not None:
            return resolved
    return None


def _v7_pipeline_dry_run_render(ctx: StageContext) -> StageOutcome:
    """Offline render stub: emits timing/drift metadata for QA Gate without MP4/Playwright."""
    plan = ctx.read_stage_payload("director_plan") or {}
    voice = ctx.read_stage_payload("voice_audio") or {}
    planned_duration = 0.0
    try:
        planned_duration = float(plan.get("totalDurationSec") or 0.0)
    except (TypeError, ValueError):
        planned_duration = 0.0
    if planned_duration <= 0.0:
        beats = plan.get("beats") if isinstance(plan.get("beats"), list) else []
        for beat in beats:
            if not isinstance(beat, dict):
                continue
            try:
                planned_duration += float(beat.get("durationSec") or 0.0)
            except (TypeError, ValueError):
                continue
    if planned_duration <= 0.0:
        planned_duration = 1.0

    audio_raw = voice.get("audioDurationSec")
    if audio_raw is not None:
        try:
            audio_duration = max(0.0, float(audio_raw))
            video_duration = planned_duration
            drift_sec = abs(video_duration - audio_duration)
        except (TypeError, ValueError):
            audio_duration = planned_duration
            video_duration = planned_duration
            drift_sec = 0.0
    else:
        audio_duration = planned_duration
        video_duration = planned_duration
        drift_sec = 0.0

    try:
        fps = max(1, int(plan.get("fps") or 30))
    except (TypeError, ValueError):
        fps = 30
    metadata = {
        "renderExecuted": False,
        "renderMode": "dry_run_stub",
        "dryRun": True,
        "outputMp4": None,
        "videoDurationSec": round(video_duration, 6),
        "audioDurationSec": round(audio_duration, 6),
        "audioDriftSec": round(drift_sec, 6),
        "plannedFrames": max(1, int(round(video_duration * fps))),
    }
    warning = {
        "code": "RENDER_DRY_RUN_STUB",
        "severity": "warning",
        "source": "pipeline",
        "stage": "render",
        "message": (
            "API pipeline dry-run đang dùng render stub: không gọi Playwright/FFmpeg "
            "và không xuất MP4 thật; chỉ tạo metadata duration/audio drift cho QA Gate."
        ),
    }
    payload = {
        **metadata,
        "note": warning["message"],
    }
    return StageOutcome(payload=payload, metadata=metadata, warnings=[warning])


def _build_v7_pipeline(*, strict_assets: bool = False) -> V7Pipeline:
    return V7Pipeline(
        runs_dir=_v7_pipeline_runs_dir(),
        stage_handlers={"render": _v7_pipeline_dry_run_render},
        provider=build_asset_provider_from_env(),
        strict_assets=bool(strict_assets),
        auto_bg_plate_requests=True,
    )


def _read_v7_pipeline_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _v7_pipeline_get_payload(
    run_id: str,
    manifest: Dict[str, Any],
    *,
    manifest_path: Optional[Path] = None,
    qa_path: Optional[Path] = None,
) -> Dict[str, Any]:
    if manifest_path is None:
        manifest_path = _v7_pipeline_run_dir(run_id) / "manifest.json"
    if qa_path is None:
        qa_path = manifest_path.parent / QA_REPORT_FILENAME
    qa_report = _read_v7_pipeline_json(qa_path)
    blocking_failures = (
        list(qa_report.get("blockingFailures") or []) if isinstance(qa_report, dict) else []
    )
    assets = _v7_pipeline_assets_summary(run_id, manifest_path.parent)
    manifest_payload = dict(manifest)
    # Backward-compatible additive field: readable URLs + provenance for Stage 2 assets.
    manifest_payload["assets"] = assets
    return {
        "runId": str(manifest.get("runId") or run_id),
        "status": manifest.get("status"),
        "manifest": manifest_payload,
        "assets": assets,
        "qaReport": qa_report,
        "manifestPath": str(manifest_path.resolve()),
        "qaReportPath": str(qa_path.resolve()) if qa_report is not None else None,
        "blockingFailures": blocking_failures,
    }


def _v7_pipeline_http_result(
    pipeline: V7Pipeline,
    run_id: str,
    manifest: Dict[str, Any],
):
    run_dir = pipeline.get_run_dir(run_id)
    payload = _v7_pipeline_get_payload(
        run_id,
        manifest,
        manifest_path=run_dir / "manifest.json",
        qa_path=run_dir / QA_REPORT_FILENAME,
    )
    status = str(manifest.get("status") or "")
    if status == "blocked":
        failures = payload.get("blockingFailures") or []
        qa_report = payload.get("qaReport") if isinstance(payload.get("qaReport"), dict) else {}
        detail = str(manifest.get("error") or "Pipeline bị QA Gate chặn publish.")
        if failures:
            detail = f"{detail} · QA blocking: {', '.join(str(f) for f in failures)}"
        qa_summary = str(qa_report.get("summary") or "").strip()
        if qa_summary:
            detail = f"{detail} · {qa_summary}"
        payload["detail"] = detail
        return JSONResponse(status_code=409, content=payload)
    if status == "failed":
        payload["detail"] = str(manifest.get("error") or "Pipeline stage failed.")
        return JSONResponse(status_code=422, content=payload)
    return payload


@router.post("/pipeline/runs")
async def api_v7_pipeline_create_run(req: PipelineRunCreateV7Request):
    """Creates and runs a pipeline run; default render stage is an offline dry-run stub."""
    if not isinstance(req.storyboard, dict):
        raise HTTPException(
            status_code=400,
            detail="Thiếu 'storyboard' (JSON object) để khởi tạo pipeline run V7.",
        )
    pipeline = _build_v7_pipeline(strict_assets=req.strict_assets)
    requested_run_id = str(req.run_id or "").strip() or None
    storyboard = dict(req.storyboard)
    if "synthesizeAudio" in req.model_fields_set:
        storyboard["synthesizeAudio"] = bool(req.synthesizeAudio)
    try:
        manifest = await asyncio.to_thread(
            pipeline.run,
            storyboard,
            run_id=requested_run_id,
        )
    except (PipelineError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    actual_run_id = str(manifest.get("runId") or requested_run_id or "")
    return _v7_pipeline_http_result(pipeline, actual_run_id, manifest)


@router.get("/pipeline/runs/{run_id}")
async def api_v7_pipeline_get_run(run_id: str):
    """Returns `manifest.json` and `06_qa_report.json` (when present) for a run."""
    run_dir = _v7_pipeline_run_dir(run_id)
    manifest_path = run_dir / "manifest.json"
    manifest = _read_v7_pipeline_json(manifest_path)
    if manifest is None:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy pipeline run V7 '{run_id}' hoặc manifest.json không đọc được.",
        )
    return _v7_pipeline_get_payload(
        run_id,
        manifest,
        manifest_path=manifest_path,
        qa_path=run_dir / QA_REPORT_FILENAME,
    )


@router.get("/pipeline/runs/{run_id}/assets/{asset_ref}")
async def api_v7_pipeline_get_asset(run_id: str, asset_ref: str):
    """Read-only safe serving of cached PNG/WEBP/GLB assets for UI + headless Chromium."""
    run_dir = _v7_pipeline_run_dir(run_id)
    if not (run_dir / "manifest.json").is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy pipeline run V7 '{run_id}' để phục vụ asset.",
        )
    clean_ref = str(asset_ref or "").strip()
    if (
        not clean_ref
        or not _V7_PIPELINE_ASSET_REF_RE.fullmatch(clean_ref)
        or ".." in clean_ref
        or "/" in clean_ref
        or "\\" in clean_ref
        or "\x00" in clean_ref
    ):
        raise HTTPException(
            status_code=400,
            detail="Asset reference không hợp lệ hoặc chứa path traversal.",
        )
    media_type = _v7_pipeline_asset_mime(clean_ref)
    if media_type is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "Phần mở rộng asset không được phép; chỉ phục vụ "
                f"{', '.join(sorted(_V7_PIPELINE_ASSET_MIME_TYPES))}."
            ),
        )
    resolved = _v7_pipeline_find_asset(run_dir, clean_ref)
    if resolved is None:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy asset '{clean_ref}' trong run '{run_id}'.",
        )
    with _V7_EXPORT_ASSET_ROUTE_LOCK:
        serving_stats = _V7_EXPORT_ASSET_ROUTE_STATS.get(run_id)
        if serving_stats is not None and str(resolved) in serving_stats["available"]:
            serving_stats["routeCount"] += 1
            serving_stats["served"].add(str(resolved))
    return FileResponse(
        str(resolved),
        media_type=media_type,
        headers={
            "Cache-Control": "private, max-age=60",
            "Content-Disposition": (
                f'inline; filename="{re.sub(r"[^A-Za-z0-9._-]", "_", resolved.name)}"'
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/pipeline/runs/{run_id}/rerun")
async def api_v7_pipeline_rerun_run(run_id: str, req: PipelineRunRerunV7Request):
    """Calls `rerun_from_stage(start_stage)`, preserving valid earlier stages."""
    run_dir = _v7_pipeline_run_dir(run_id)
    if not (run_dir / "manifest.json").is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy pipeline run V7 '{run_id}' để rerun.",
        )
    if req.start_stage is None:
        raise HTTPException(
            status_code=400,
            detail="Thiếu 'start_stage' (số 0..7 hoặc tên stage, ví dụ 2 hoặc 'assets').",
        )
    try:
        stage_index = resolve_stage_index(req.start_stage)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    pipeline = _build_v7_pipeline(strict_assets=req.strict_assets)
    try:
        manifest = await asyncio.to_thread(
            pipeline.rerun_from_stage,
            run_id,
            stage_index,
        )
    except (PipelineError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    actual_run_id = str(manifest.get("runId") or run_id)
    return _v7_pipeline_http_result(pipeline, actual_run_id, manifest)
