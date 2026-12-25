"""
Engine V7 8-Stage Pipeline Backbone (`backend/director_v7/pipeline.py`).

Phase 2B — Đợt 1:
  0: ingest         -> nhận storyboard input + checksum
  1: director_plan  -> lập plan (beats/zones/asset requests/style bible)
  2: assets         -> resolve AssetProvider + tagged cache (missing = warning, no fake fallback)
  3: voice_audio    -> voice/audio metadata (skeleton, no network/TTS)
  4: validate_build -> validator thật + build validated storyboard
  5: render         -> handler cắm ngoài (mặc định không xuất MP4 thật)
  6: qa_gate        -> 06_qa_report.json (validator schema + dist freshness + audio drift <=0.05s + assets)
  7: publish        -> chặn nếu QA blocking fail; nếu pass -> local delivery manifest

State per `run_id`: `<runs_dir>/<run_id>/manifest.json` + canonical stage artifacts.
Stage cache hit = input checksum unchanged + status passed + artifact(s) still exist.
`rerun_from_stage(start_stage)` only invalidates/reruns from `start_stage` onward.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from backend.director_v7.asset_provider import (
    ASSET_STATUS_READY,
    AssetProvider,
    AssetRequest,
    AssetService,
    build_asset_provider_from_env,
    build_asset_warning,
)
from backend.director_v7.renderer import (
    _check_frontend_dist_freshness,
    _probe_audio_duration_sec,
)
from backend.director_v7.validator import validate_and_repair_v7_storyboard
from backend.shared.audio_director import run_mp4_qa_gate
from backend.shared.phase4b_audio import (
    DramaticPauseController,
    PerBeatTTSCache,
    TTSProvider,
    TTSRequest,
    assemble_speech_timeline_ffmpeg,
    build_soundscape_plan,
    mix_soundscape_ffmpeg,
    probe_audio_duration_sec,
    timeline_total_duration,
)

STAGE_NAMES: Tuple[str, ...] = (
    "ingest",
    "director_plan",
    "assets",
    "voice_audio",
    "validate_build",
    "render",
    "qa_gate",
    "publish",
)
STAGE_INDEX: Dict[str, int] = {name: idx for idx, name in enumerate(STAGE_NAMES)}
AUDIO_DRIFT_THRESHOLD_SEC = 0.05
PIPELINE_MANIFEST_VERSION = "v7_pipeline_manifest_v1"
QA_REPORT_SCHEMA_VERSION = "v7_qa_report_v1"
QA_REPORT_FILENAME = "06_qa_report.json"

StageHandler = Callable[["StageContext"], Any]


class PipelineError(RuntimeError):
    """Base pipeline error."""


class PipelineStageError(PipelineError):
    """Raised inside a stage handler to fail that stage with a clear message."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    return str(value)


def _write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(_json_safe(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp, path)


def _read_json(path: Path) -> Optional[Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def resolve_stage_index(stage: Union[int, str]) -> int:
    if isinstance(stage, bool):
        raise ValueError("Stage index không hợp lệ.")
    if isinstance(stage, int):
        if 0 <= stage < len(STAGE_NAMES):
            return stage
        raise ValueError(f"Stage index phải nằm trong 0..{len(STAGE_NAMES) - 1}, nhận {stage}.")
    raw = str(stage or "").strip().lower()
    if raw.isdigit():
        return resolve_stage_index(int(raw))
    if raw in STAGE_INDEX:
        return STAGE_INDEX[raw]
    raise ValueError(f"Tên stage không hợp lệ: {stage!r}. Hợp lệ: {', '.join(STAGE_NAMES)}.")


def _stage_artifact_path(run_dir: Path, stage_index: int) -> Path:
    if stage_index == STAGE_INDEX["qa_gate"]:
        return run_dir / QA_REPORT_FILENAME
    return run_dir / f"{stage_index:02d}_{STAGE_NAMES[stage_index]}.json"


def _load_style_bible_summary(style_id: str = "ricks_clips") -> Optional[Dict[str, Any]]:
    path = Path(__file__).resolve().parents[1] / "style_bibles" / f"{style_id}.json"
    data = _read_json(path)
    if not isinstance(data, dict):
        return None
    return {
        "id": data.get("id") or style_id,
        "name": data.get("name"),
        "source": "backend/style_bibles/ricks_clips.json",
        "hookWindowSec": (data.get("storytelling") or {}).get("hookWindowSec"),
    }


@dataclass
class StageOutcome:
    metadata: Dict[str, Any] = field(default_factory=dict)
    warnings: List[Any] = field(default_factory=list)
    payload: Optional[Dict[str, Any]] = None
    artifact_path: Optional[str] = None
    extra_artifacts: List[str] = field(default_factory=list)
    block_pipeline: bool = False
    block_reason: Optional[str] = None


def _coerce_stage_outcome(value: Any) -> StageOutcome:
    if isinstance(value, StageOutcome):
        return value
    if value is None:
        return StageOutcome()
    if isinstance(value, Mapping):
        special_keys = {
            "metadata", "payload", "warnings", "artifact_path", "artifactPath",
            "extra_artifacts", "extraArtifacts", "block_pipeline", "block_reason",
        }
        if any(key in value for key in special_keys):
            payload = value.get("payload")
            metadata = value.get("metadata")
            warnings = value.get("warnings")
            return StageOutcome(
                metadata=dict(metadata) if isinstance(metadata, Mapping) else {},
                warnings=list(warnings) if isinstance(warnings, (list, tuple)) else [],
                payload=dict(payload) if isinstance(payload, Mapping) else None,
                artifact_path=value.get("artifact_path") or value.get("artifactPath"),
                extra_artifacts=list(value.get("extra_artifacts") or value.get("extraArtifacts") or []),
                block_pipeline=bool(value.get("block_pipeline", False)),
                block_reason=value.get("block_reason"),
            )
        return StageOutcome(metadata=dict(value))
    return StageOutcome(metadata={"value": _json_safe(value)})


@dataclass
class StageContext:
    pipeline: "V7Pipeline"
    run_id: str
    run_dir: Path
    stage_index: int
    stage_name: str
    raw_input: Any
    input_checksum: str
    manifest: Dict[str, Any]
    stage_entry: Dict[str, Any]

    def previous_stage_metadata(self, stage: Union[int, str]) -> Dict[str, Any]:
        idx = resolve_stage_index(stage)
        if idx >= self.stage_index:
            return {}
        stages = self.manifest.get("stages") or []
        if 0 <= idx < len(stages):
            return dict(stages[idx].get("metadata") or {})
        return {}

    def read_stage_payload(self, stage: Union[int, str]) -> Optional[Dict[str, Any]]:
        idx = resolve_stage_index(stage)
        if idx >= self.stage_index:
            return None
        stages = self.manifest.get("stages") or []
        if not (0 <= idx < len(stages)):
            return None
        artifact = stages[idx].get("artifactPath")
        if not artifact:
            return None
        payload = _read_json(Path(artifact))
        return payload if isinstance(payload, dict) else None


def _extract_asset_request_dicts(storyboard: Mapping[str, Any]) -> List[Dict[str, Any]]:
    requests: List[Dict[str, Any]] = []
    for key in ("assetRequests", "asset_requests", "assets"):
        raw = storyboard.get(key)
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, Mapping):
                    requests.append(dict(item))
    world = storyboard.get("world")
    zones: List[Any] = []
    if isinstance(world, list):
        zones = world
    elif isinstance(world, Mapping) and isinstance(world.get("zones"), list):
        zones = world.get("zones") or []
    elif isinstance(storyboard.get("zones"), list):
        zones = storyboard.get("zones") or []
    for zone in zones:
        if not isinstance(zone, Mapping):
            continue
        z_reqs = zone.get("assetRequests") or zone.get("asset_requests")
        if not isinstance(z_reqs, list):
            continue
        for item in z_reqs:
            if isinstance(item, Mapping):
                req = dict(item)
                meta = dict(req.get("metadata") or {})
                meta.setdefault("zoneId", zone.get("id"))
                req["metadata"] = meta
                requests.append(req)
    return requests


_VI_ZONE_CONTEXTS = (
    ("phong chieu thien van", "a closed planetarium screening room"),
    ("phong thi nghiem", "a modern science laboratory"),
    ("phong lam viec", "a warm home office"),
    ("phong khach", "a quiet living room"),
    ("phong bep", "a home kitchen"),
    ("hanh lang", "a long interior corridor"),
    ("loi di", "a clear central walkway"),
    ("san van dong", "an open sports stadium"),
    ("nha ga", "a railway station interior"),
    ("benh vien", "a hospital interior"),
    ("nha kho", "an industrial warehouse"),
    ("van phong", "a contemporary office"),
    ("phong", "a simple interior room"),
    ("rung", "a dense forest clearing"),
    ("bien", "a quiet coastal landscape"),
    ("sa mac", "a wide desert landscape"),
    ("cong vien", "a calm city park"),
    ("pho", "an urban street scene"),
    ("hem", "a narrow city alley"),
    ("den", "an old temple interior"),
    ("chua", "a quiet temple courtyard"),
    ("cung dien", "a historic palace interior"),
    ("nha may", "an industrial factory interior"),
)
_VI_ASCII_WORDS = {"phong", "chieu", "thien", "van", "canh", "duong", "nha", "ben", "khu", "ngoai", "trong", "mot", "va", "cua", "da", "dong", "mo", "cu", "phia", "truoc", "sau"}
_EN_ZONE_WORDS = {"office", "room", "living", "forest", "street", "alley", "planetarium", "hall", "home", "city", "warehouse", "school", "hospital", "station", "kitchen", "market", "temple", "desert", "coastal", "laboratory", "factory", "stadium", "corridor", "park", "interior", "exterior", "landscape", "night", "sunset", "theater", "theatre", "cinema", "museum", "bridge", "cave", "house", "apartment", "lake", "mountain", "river", "garden", "harbor", "farm", "village", "bedroom", "classroom", "library", "court", "bank", "shop", "cafe", "restaurant", "mall", "dock", "farmhouse", "office", "workshop"}


def _ascii_fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char)).replace("đ", "d")


def _safe_english_zone_text(value: Any, *, require_environment_word: bool = True) -> str:
    if not isinstance(value, str):
        return ""
    text = " ".join(value.strip().split())
    if not text or any(ord(char) > 127 for char in text):
        return ""
    words = set(re.findall(r"[a-z]+", text.casefold()))
    if words & _VI_ASCII_WORDS or (require_environment_word and not words & _EN_ZONE_WORDS):
        return ""
    return re.sub(r"[^A-Za-z0-9 ,.'-]", " ", text)[:180].strip(" ,.")


def _zone_environment_context(zone: Mapping[str, Any]) -> str:
    environment = zone.get("environment")
    english_context_keys = (
        "visualPrompt", "visual_prompt", "settingPrompt", "setting_prompt",
        "environmentPrompt", "environment_prompt", "setting",
    )
    for key in english_context_keys:
        safe = _safe_english_zone_text(zone.get(key), require_environment_word=False)
        if safe:
            return safe
    if isinstance(environment, Mapping):
        for key in ("visualPrompt", "visual_prompt", "setting", "description", "location", "timeOfDay", "lighting", "weather"):
            safe = _safe_english_zone_text(environment.get(key), require_environment_word=False)
            if safe:
                return safe
    for key in ("visualDescription", "visual_description", "description", "name", "title"):
        safe = _safe_english_zone_text(zone.get(key))
        if safe:
            return safe

    source_text = " ".join(str(zone.get(key) or "") for key in ("name", "description", "visualDescription", "visual_description", "setting", "id"))
    folded = _ascii_fold(source_text)
    for needle, translation in _VI_ZONE_CONTEXTS:
        if needle in folded:
            return translation

    zone_id = _safe_english_zone_text(str(zone.get("id") or ""))
    if zone_id:
        return f"the {zone_id.casefold()} story location"
    topology = zone.get("topology")
    topology_type = topology.get("type") if isinstance(topology, Mapping) else topology
    if str(topology_type or "").casefold() in {"open_horizon", "outdoor", "open"}:
        return "an open outdoor environment"
    return "a story-specific cinematic interior environment"


def _build_auto_bg_plate_asset_requests(
    storyboard: Mapping[str, Any],
    existing_requests: Optional[Sequence[Mapping[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Build one English SDXL bg_plate request for every zone without a declaration."""
    world = storyboard.get("world")
    if isinstance(world, list):
        zones = world
    elif isinstance(world, Mapping) and isinstance(world.get("zones"), list):
        zones = world.get("zones") or []
    elif isinstance(storyboard.get("zones"), list):
        zones = storyboard.get("zones") or []
    else:
        zones = []

    requests = list(existing_requests) if existing_requests is not None else _extract_asset_request_dicts(storyboard)
    global_plate_declared = False
    covered_zone_ids: set[str] = set()
    for request in requests:
        if not isinstance(request, Mapping):
            continue
        asset_type = str(request.get("asset_type") or request.get("assetType") or "").casefold()
        if asset_type != "bg_plate":
            continue
        metadata = request.get("metadata") if isinstance(request.get("metadata"), Mapping) else {}
        zone_id = request.get("zone_id") or request.get("zoneId") or metadata.get("zoneId") or metadata.get("zone_id")
        if zone_id:
            covered_zone_ids.add(str(zone_id))
        else:
            global_plate_declared = True

    generated: List[Dict[str, Any]] = []
    used_ids: set[str] = set()
    for index, zone in enumerate(zones):
        if not isinstance(zone, Mapping):
            continue
        zone_id = str(zone.get("id") or "").strip()
        if not zone_id or zone_id in covered_zone_ids or global_plate_declared:
            continue
        slug = re.sub(r"[^a-z0-9]+", "_", zone_id.casefold()).strip("_") or f"zone_{index + 1:02d}"
        asset_id = f"bg_plate_{slug}"
        if asset_id in used_ids:
            asset_id = f"{asset_id}_{index + 1:02d}"
        used_ids.add(asset_id)
        context = _zone_environment_context(zone)
        generated.append({
            "asset_id": asset_id,
            "asset_type": "bg_plate",
            "prompt": (
                "2.5D stylized ink-outline editorial illustration, eye-level medium-wide shot, "
                "clean empty flat floor in the lower third for character placement, no people, "
                "no characters, no text, no numbers, no watermark. "
                f"Scene setting: {context}."
            ),
            "width": 768,
            "height": 1344,
            "with_depth": True,
            "metadata": {"zoneId": zone_id, "generatedBy": "v7_zone_bg_plate_builder"},
        })
    return generated


def _extract_audio_drift_from_render(
    render_stage: Optional[Mapping[str, Any]],
    mp4_qa_runner: Callable[..., Dict[str, Any]],
    threshold_sec: float,
) -> Tuple[Optional[float], str, Optional[Dict[str, Any]], Optional[str]]:
    """Return `(driftSec, source, mp4QaReport, errorDetail)` from Stage 5 metadata/artifacts."""
    if not isinstance(render_stage, Mapping):
        return None, "missing_render_stage", None, "Không có Stage 5 render."
    meta = render_stage.get("metadata") if isinstance(render_stage.get("metadata"), Mapping) else {}
    nested_qa = meta.get("qa") if isinstance(meta.get("qa"), Mapping) else {}
    for source_name, source in (("render_metadata", meta), ("render_qa_report", nested_qa)):
        for key in ("audioDriftSec", "audio_drift_sec", "driftSec", "drift_sec"):
            if key in source and source.get(key) is not None:
                try:
                    return abs(float(source[key])), source_name, None, None
                except (TypeError, ValueError):
                    pass
    video_dur = meta.get("videoDurationSec", nested_qa.get("videoDurationSec"))
    audio_dur = meta.get("audioDurationSec", nested_qa.get("audioDurationSec"))
    if video_dur is not None and audio_dur is not None:
        try:
            return abs(float(video_dur) - float(audio_dur)), "render_durations", None, None
        except (TypeError, ValueError):
            pass

    candidates: List[str] = []
    for key in ("outputMp4", "output_mp4", "videoPath", "video_path", "artifactPath", "artifact_path"):
        val = meta.get(key)
        if val:
            candidates.append(str(val))
    for extra in render_stage.get("extraArtifacts") or []:
        if extra:
            candidates.append(str(extra))
    for candidate in candidates:
        path = Path(candidate)
        if path.suffix.lower() != ".mp4" or not path.is_file():
            continue
        try:
            qa = mp4_qa_runner(str(path), max_drift_sec=threshold_sec)
        except Exception as exc:
            return None, "mp4_qa_error", None, f"mp4_qa_runner lỗi: {type(exc).__name__}: {exc}"
        if isinstance(qa, Mapping):
            drift = qa.get("driftSec")
            if drift is None and qa.get("videoDurationSec") is not None and qa.get("audioDurationSec") is not None:
                drift = abs(float(qa["videoDurationSec"]) - float(qa["audioDurationSec"]))
            if drift is not None:
                try:
                    return abs(float(drift)), "mp4_qa_gate", dict(qa), None
                except (TypeError, ValueError):
                    pass
    return None, "missing", None, "Thiếu audioDriftSec/videoDurationSec/audioDurationSec hoặc MP4 hợp lệ từ Stage 5 render."


def build_v7_qa_report(
    *,
    storyboard: Any,
    run_id: Optional[str] = None,
    run_dir: Optional[Path] = None,
    manifest: Optional[Mapping[str, Any]] = None,
    assets_stage: Optional[Mapping[str, Any]] = None,
    render_stage: Optional[Mapping[str, Any]] = None,
    freshness_checker: Optional[Callable[[], Optional[str]]] = None,
    schema_validator: Optional[Callable[..., Any]] = None,
    mp4_qa_runner: Optional[Callable[..., Dict[str, Any]]] = None,
    strict_assets: bool = False,
    audio_drift_threshold_sec: float = AUDIO_DRIFT_THRESHOLD_SEC,
) -> Dict[str, Any]:
    """Build `06_qa_report.json` using the real validator/freshness/drift checks + Stage 2 assets."""
    del manifest  # reserved for future report enrichment without changing contract
    threshold = float(audio_drift_threshold_sec)
    validator = schema_validator or validate_and_repair_v7_storyboard
    freshness = freshness_checker or _check_frontend_dist_freshness
    mp4_runner = mp4_qa_runner or run_mp4_qa_gate

    # 1. Real schema validator check
    schema_ok = False
    schema_detail = ""
    validator_warnings: List[str] = []
    shot_variety: Dict[str, Any] = {}
    try:
        if not isinstance(storyboard, Mapping):
            raise ValueError(f"Storyboard must be a JSON object, got {type(storyboard).__name__}.")
        validated, warnings, variety = validator(copy.deepcopy(dict(storyboard)))
        schema_ok = isinstance(validated, Mapping)
        validator_warnings = [str(w) for w in (warnings or [])]
        shot_variety = dict(variety) if isinstance(variety, Mapping) else {}
        schema_detail = (
            f"Validator schema OK · {len(validator_warnings)} warning(s)"
            if schema_ok
            else "Validator không trả về storyboard hợp lệ."
        )
    except Exception as exc:
        schema_detail = f"Validator schema fail: {type(exc).__name__}: {exc}"

    # 2. Real frontend/dist freshness check
    freshness_ok = False
    freshness_detail = ""
    try:
        freshness_error = freshness()
        freshness_ok = freshness_error is None
        freshness_detail = freshness_error or "frontend/dist is fresh."
    except Exception as exc:
        freshness_detail = f"Freshness check error: {type(exc).__name__}: {exc}"

    # 3. Real audio drift check <= 0.05s (from Stage 5 metadata/durations or real MP4 QA gate)
    drift_sec, drift_source, mp4_qa, drift_error = _extract_audio_drift_from_render(
        render_stage, mp4_runner, threshold
    )
    if drift_sec is None:
        drift_ok = False
        drift_detail = drift_error or "Không có thông tin audio drift từ Stage 5 render."
    else:
        drift_ok = drift_sec <= threshold
        drift_detail = (
            f"Audio drift {drift_sec:.3f}s <= {threshold:.3f}s ({drift_source})."
            if drift_ok
            else f"Audio drift {drift_sec:.3f}s > {threshold:.3f}s ({drift_source})."
        )

    # 4. Stage 2 asset missing/warnings aggregation (warning by default, optional strict block)
    asset_meta = assets_stage.get("metadata") if isinstance(assets_stage, Mapping) else {}
    asset_meta = asset_meta if isinstance(asset_meta, Mapping) else {}
    asset_warnings_raw = assets_stage.get("warnings") if isinstance(assets_stage, Mapping) else []
    asset_warnings = [
        dict(w) if isinstance(w, Mapping) else {
            "code": "ASSET_WARNING",
            "severity": "warning",
            "source": "asset_provider",
            "stage": "assets",
            "message": str(w),
        }
        for w in (asset_warnings_raw or [])
    ]
    missing_assets = [
        dict(w) if isinstance(w, Mapping) else {"message": str(w)}
        for w in (asset_meta.get("missingAssets") or [])
    ]
    if not missing_assets and asset_warnings:
        missing_assets = list(asset_warnings)
    if assets_stage and not asset_warnings and missing_assets:
        asset_warnings = list(missing_assets)
    assets_ok = len(missing_assets) == 0
    assets_detail = (
        "Không có asset missing."
        if assets_ok
        else f"{len(missing_assets)} asset missing (warning, không tạo fallback giả)."
    )

    checks: Dict[str, Dict[str, Any]] = {
        "validator_schema": {
            "id": "validator_schema",
            "blocking": True,
            "passed": bool(schema_ok),
            "detail": schema_detail,
            "warningCount": len(validator_warnings),
            "warnings": validator_warnings,
            "shotVariety": shot_variety,
        },
        "frontend_dist_freshness": {
            "id": "frontend_dist_freshness",
            "blocking": True,
            "passed": bool(freshness_ok),
            "detail": freshness_detail,
        },
        "audio_drift": {
            "id": "audio_drift",
            "blocking": True,
            "passed": bool(drift_ok),
            "detail": drift_detail,
            "driftSec": drift_sec,
            "thresholdSec": threshold,
            "source": drift_source,
        },
        "assets": {
            "id": "assets",
            "blocking": bool(strict_assets),
            "passed": bool(assets_ok),
            "detail": assets_detail,
            "missingCount": len(missing_assets),
            "missingAssets": missing_assets,
            "warnings": asset_warnings,
        },
    }
    if mp4_qa:
        checks["audio_drift"]["mp4QaReport"] = mp4_qa

    blocking_failures = [
        check_id
        for check_id, check in checks.items()
        if check.get("blocking") and not check.get("passed")
    ]
    passed = len(blocking_failures) == 0

    if passed:
        asset_suffix = (
            f" · {len(missing_assets)} missing asset warning(s)" if missing_assets else " · assets OK"
        )
        summary = (
            f"QA Gate PASSED · schema OK · dist fresh · "
            f"audio drift {drift_sec:.3f}s <= {threshold:.3f}s{asset_suffix}"
            if drift_sec is not None
            else f"QA Gate PASSED · schema OK · dist fresh{asset_suffix}"
        )
    else:
        details = "; ".join(
            f"{check_id}: {checks[check_id].get('detail')}" for check_id in blocking_failures
        )
        summary = f"QA Gate BLOCKED ({', '.join(blocking_failures)}) · {details}"

    report: Dict[str, Any] = {
        "schemaVersion": QA_REPORT_SCHEMA_VERSION,
        "runId": run_id or "",
        "generatedAt": _now_iso(),
        "passed": passed,
        "canPublish": passed,
        "blockingFailures": blocking_failures,
        "blockingChecks": [cid for cid, c in checks.items() if c.get("blocking")],
        "audioDriftThresholdSec": threshold,
        "audioDriftSec": drift_sec,
        "audioDriftPassed": bool(drift_ok),
        "schemaPassed": bool(schema_ok),
        "frontendDistFresh": bool(freshness_ok),
        "checks": checks,
        "missingAssets": missing_assets,
        "assetWarnings": asset_warnings,
        "warnings": asset_warnings,
        "validatorWarnings": validator_warnings,
        "strictAssets": bool(strict_assets),
        "summary": summary,
    }
    if run_dir is not None:
        report["reportPath"] = str((Path(run_dir) / QA_REPORT_FILENAME).resolve())
    return report


class V7Pipeline:
    """Stateful 8-stage pipeline with per-`run_id` manifest, stage cache and rerun invalidation."""

    def __init__(
        self,
        runs_dir: Optional[Union[str, Path]] = None,
        *,
        cache_dir: Optional[Union[str, Path]] = None,
        provider: Optional[AssetProvider] = None,
        stage_handlers: Optional[Mapping[Union[int, str], StageHandler]] = None,
        freshness_checker: Optional[Callable[[], Optional[str]]] = None,
        schema_validator: Optional[Callable[..., Any]] = None,
        mp4_qa_runner: Optional[Callable[..., Dict[str, Any]]] = None,
        strict_assets: bool = False,
        auto_bg_plate_requests: bool = False,
        audio_drift_threshold_sec: float = AUDIO_DRIFT_THRESHOLD_SEC,
        tts_provider: Optional[TTSProvider] = None,
    ) -> None:
        if runs_dir is None:
            runs_dir = Path(
                os.environ.get("V7_PIPELINE_RUNS_DIR")
                or (Path.cwd() / "artifacts" / "v7_pipeline_runs")
            )
        self.runs_dir = Path(runs_dir)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir = Path(cache_dir) if cache_dir is not None else (self.runs_dir / "_asset_cache")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.provider = provider if provider is not None else build_asset_provider_from_env()
        self.asset_service = AssetService(self.cache_dir, provider=self.provider)
        self.stage_handlers = self._normalize_stage_handlers(stage_handlers or {})
        self.freshness_checker = freshness_checker or _check_frontend_dist_freshness
        self.schema_validator = schema_validator or validate_and_repair_v7_storyboard
        self.mp4_qa_runner = mp4_qa_runner or run_mp4_qa_gate
        self.strict_assets = bool(strict_assets)
        self.auto_bg_plate_requests = bool(auto_bg_plate_requests)
        self.audio_drift_threshold_sec = float(audio_drift_threshold_sec)
        self.tts_provider = tts_provider

    @staticmethod
    def _normalize_stage_handlers(handlers: Mapping[Union[int, str], StageHandler]) -> Dict[int, StageHandler]:
        normalized: Dict[int, StageHandler] = {}
        for key, handler in handlers.items():
            if not callable(handler):
                raise TypeError(f"Stage handler cho {key!r} phải callable.")
            normalized[resolve_stage_index(key)] = handler
        return normalized

    @staticmethod
    def _safe_run_dir_name(run_id: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(run_id).strip())
        return safe.strip("._") or f"run_{hashlib.sha256(str(run_id).encode()).hexdigest()[:10]}"

    def get_run_dir(self, run_id: str) -> Path:
        return self.runs_dir / self._safe_run_dir_name(run_id)

    @staticmethod
    def _new_stage_entry(stage_index: int) -> Dict[str, Any]:
        return {
            "index": stage_index,
            "name": STAGE_NAMES[stage_index],
            "status": "pending",
            "attempts": 0,
            "cacheHit": False,
            "inputChecksum": None,
            "outputChecksum": None,
            "artifactPath": None,
            "extraArtifacts": [],
            "warnings": [],
            "metadata": {},
            "error": None,
            "startedAt": None,
            "finishedAt": None,
        }

    def _new_manifest(self, run_id: str, run_dir: Path, input_checksum: str) -> Dict[str, Any]:
        now = _now_iso()
        return {
            "schemaVersion": PIPELINE_MANIFEST_VERSION,
            "runId": run_id,
            "runDir": str(run_dir.resolve()),
            "status": "pending",
            "createdAt": now,
            "updatedAt": now,
            "completedAt": None,
            "inputChecksum": input_checksum,
            "inputHash": input_checksum,
            "stageOrder": list(STAGE_NAMES),
            "currentStage": None,
            "stages": [self._new_stage_entry(idx) for idx in range(len(STAGE_NAMES))],
            "warnings": [],
            "missingAssets": [],
            "artifacts": {},
            "qa": {},
            "cacheHits": 0,
        }

    def _load_manifest(self, manifest_path: Path) -> Optional[Dict[str, Any]]:
        data = _read_json(manifest_path)
        if not isinstance(data, dict):
            return None
        stages = data.get("stages")
        if not isinstance(stages, list):
            data["stages"] = []
        normalized: List[Dict[str, Any]] = []
        for idx, name in enumerate(STAGE_NAMES):
            existing = None
            if idx < len(data["stages"]) and isinstance(data["stages"][idx], dict):
                existing = data["stages"][idx]
            elif isinstance(stages, list):
                for candidate in stages:
                    if isinstance(candidate, dict) and candidate.get("name") == name:
                        existing = candidate
                        break
            entry = self._new_stage_entry(idx)
            if existing:
                entry.update(existing)
            entry["index"] = idx
            entry["name"] = name
            normalized.append(entry)
        data["stages"] = normalized
        data["runId"] = str(data.get("runId") or "")
        data["stageOrder"] = list(STAGE_NAMES)
        return data

    def _stage_artifacts_exist(self, entry: Mapping[str, Any]) -> bool:
        artifact = entry.get("artifactPath")
        if not artifact:
            return False
        artifact_path = Path(str(artifact))
        if not artifact_path.is_file():
            return False
        recorded_checksum = entry.get("outputChecksum")
        if recorded_checksum:
            try:
                if _sha256_file(artifact_path) != str(recorded_checksum):
                    return False
            except OSError:
                return False
        for extra in entry.get("extraArtifacts") or []:
            if extra and not Path(str(extra)).is_file():
                return False
        return True

    @staticmethod
    def _compute_stage_input_checksum(
        stage_index: int,
        overall_input_checksum: str,
        previous_output_checksum: Optional[str],
    ) -> str:
        payload = {
            "stageIndex": stage_index,
            "stageName": STAGE_NAMES[stage_index],
            "manifestVersion": PIPELINE_MANIFEST_VERSION,
            "inputChecksum": overall_input_checksum,
            "previousOutputChecksum": previous_output_checksum,
        }
        return _sha256_bytes(_canonical_json(payload).encode("utf-8"))

    def _refresh_manifest_summary(self, manifest: Dict[str, Any]) -> None:
        stages = manifest.get("stages") or []
        artifacts: Dict[str, Any] = {}
        warnings: List[Any] = []
        missing_assets: List[Any] = []
        for entry in stages:
            name = entry.get("name")
            if entry.get("artifactPath"):
                artifacts[str(name)] = entry.get("artifactPath")
            for warning in entry.get("warnings") or []:
                if isinstance(warning, Mapping):
                    item = dict(warning)
                    item.setdefault("stage", name)
                else:
                    item = {
                        "code": "STAGE_WARNING",
                        "severity": "warning",
                        "source": "pipeline",
                        "stage": name,
                        "message": str(warning),
                    }
                warnings.append(item)
            if name == "assets":
                meta = entry.get("metadata") if isinstance(entry.get("metadata"), Mapping) else {}
                missing_assets = list(meta.get("missingAssets") or [])
        manifest["stageOrder"] = list(STAGE_NAMES)
        manifest["artifacts"] = artifacts
        manifest["warnings"] = warnings
        manifest["missingAssets"] = missing_assets
        manifest["cacheHits"] = sum(1 for entry in stages if entry.get("cacheHit") is True)
        qa_entry = stages[STAGE_INDEX["qa_gate"]] if len(stages) > STAGE_INDEX["qa_gate"] else {}
        qa_meta = qa_entry.get("metadata") if isinstance(qa_entry, Mapping) else {}
        manifest["qa"] = {
            "reportPath": qa_entry.get("artifactPath") if isinstance(qa_entry, Mapping) else None,
            "status": qa_entry.get("status") if isinstance(qa_entry, Mapping) else None,
            **(dict(qa_meta) if isinstance(qa_meta, Mapping) else {}),
        }
        manifest["updatedAt"] = _now_iso()

    def _resolve_raw_input_from_manifest(self, run_dir: Path) -> Any:
        ingest_payload = _read_json(_stage_artifact_path(run_dir, STAGE_INDEX["ingest"]))
        if isinstance(ingest_payload, dict) and "input" in ingest_payload:
            return ingest_payload["input"]
        if ingest_payload is not None:
            return ingest_payload
        raise PipelineError(
            f"Không tìm thấy input đã lưu cho run hiện có ({_stage_artifact_path(run_dir, STAGE_INDEX['ingest'])}). "
            "Hãy truyền raw_input."
        )

    def _invalidate_stages_from(self, manifest: Dict[str, Any], start_stage: int) -> None:
        stages = manifest.get("stages") or []
        for idx in range(start_stage):
            entry = stages[idx]
            if entry.get("status") != "passed" or not self._stage_artifacts_exist(entry):
                raise PipelineError(
                    f"Không thể rerun_from_stage({start_stage}): stage {idx} ({STAGE_NAMES[idx]}) "
                    "không còn hợp lệ/passed hoặc artifact bị thiếu."
                )
        now = _now_iso()
        for idx in range(start_stage, len(stages)):
            entry = stages[idx]
            preserved_attempts = int(entry.get("attempts") or 0)
            fresh = self._new_stage_entry(idx)
            fresh["attempts"] = preserved_attempts
            fresh["status"] = "invalidated"
            fresh["invalidatedAt"] = now
            stages[idx] = fresh
        manifest["rerunFromStage"] = start_stage
        manifest["rerunAt"] = now

    def _get_handler(self, stage_index: int) -> StageHandler:
        if stage_index in self.stage_handlers:
            return self.stage_handlers[stage_index]
        name = STAGE_NAMES[stage_index]
        handler = getattr(self, f"_stage_{name}", None)
        if not callable(handler):
            raise PipelineError(f"Không có handler cho stage {stage_index}:{name}.")
        return handler

    # ------------------------------------------------------------------ stages

    def _stage_ingest(self, ctx: StageContext) -> StageOutcome:
        if not isinstance(ctx.raw_input, Mapping):
            raise PipelineStageError(
                f"Stage 0 ingest yêu cầu storyboard JSON object, nhận {type(ctx.raw_input).__name__}."
            )
        raw = dict(ctx.raw_input)
        return StageOutcome(
            payload={"inputChecksum": ctx.input_checksum, "input": raw},
            metadata={
                "inputChecksum": ctx.input_checksum,
                "storyId": raw.get("storyId") or raw.get("id"),
                "title": raw.get("title"),
                "inputKeys": sorted(str(k) for k in raw.keys()),
            },
        )

    def _stage_director_plan(self, ctx: StageContext) -> StageOutcome:
        raw = ctx.raw_input if isinstance(ctx.raw_input, Mapping) else {}
        world = raw.get("world")
        if isinstance(world, list):
            zones = world
        elif isinstance(world, Mapping) and isinstance(world.get("zones"), list):
            zones = world.get("zones") or []
        elif isinstance(raw.get("zones"), list):
            zones = raw.get("zones") or []
        else:
            zones = []
        beats = raw.get("beats") if isinstance(raw.get("beats"), list) else []
        beat_plan: List[Dict[str, Any]] = []
        computed_duration = 0.0
        for idx, beat in enumerate(beats):
            if not isinstance(beat, Mapping):
                continue
            try:
                duration = float(beat.get("durationSec") or 2.4)
            except (TypeError, ValueError):
                duration = 2.4
            computed_duration += duration
            camera = beat.get("camera") if isinstance(beat.get("camera"), Mapping) else {}
            beat_plan.append({
                "beatId": beat.get("beatId") or beat.get("id") or f"beat_{idx + 1:02d}",
                "zoneId": beat.get("zoneId"),
                "durationSec": duration,
                "shotType": camera.get("shotType"),
            })
        try:
            total_duration = float(raw.get("totalDurationSec") or computed_duration)
        except (TypeError, ValueError):
            total_duration = computed_duration
        asset_requests = _extract_asset_request_dicts(raw)
        if self.auto_bg_plate_requests:
            asset_requests.extend(_build_auto_bg_plate_asset_requests(raw, asset_requests))
        style_bible = _load_style_bible_summary("ricks_clips")
        payload = {
            "storyId": raw.get("storyId"),
            "title": raw.get("title"),
            "fps": raw.get("fps") or 30,
            "width": raw.get("width") or 1080,
            "height": raw.get("height") or 1920,
            "aspectRatio": raw.get("aspectRatio") or "9:16",
            "totalDurationSec": total_duration,
            "zoneIds": [z.get("id") for z in zones if isinstance(z, Mapping) and z.get("id") is not None],
            "beats": beat_plan,
            "assetRequests": asset_requests,
            "styleBible": style_bible,
        }
        metadata = {
            "storyId": payload["storyId"],
            "title": payload["title"],
            "fps": payload["fps"],
            "width": payload["width"],
            "height": payload["height"],
            "aspectRatio": payload["aspectRatio"],
            "totalDurationSec": total_duration,
            "zoneCount": len(zones),
            "beatCount": len(beat_plan),
            "assetRequestCount": len(asset_requests),
            "styleBibleId": style_bible.get("id") if style_bible else None,
        }
        return StageOutcome(payload=payload, metadata=metadata)

    def _stage_assets(self, ctx: StageContext) -> StageOutcome:
        plan_payload = ctx.read_stage_payload("director_plan") or {}
        raw_requests = plan_payload.get("assetRequests") if isinstance(plan_payload.get("assetRequests"), list) else []
        results = []
        warnings: List[Dict[str, Any]] = []
        missing: List[Dict[str, Any]] = []
        ready_ids: List[str] = []
        missing_ids: List[str] = []
        for raw_request in raw_requests:
            request_obj: Union[AssetRequest, Mapping[str, Any]]
            if isinstance(raw_request, AssetRequest):
                request_obj = raw_request
            elif isinstance(raw_request, Mapping):
                request_obj = raw_request
            else:
                request_obj = {"asset_id": "invalid_request", "asset_type": "unknown"}
            result = self.asset_service.resolve(request_obj)
            results.append(result)
            if result.status == ASSET_STATUS_READY:
                ready_ids.append(result.asset_id)
            else:
                missing_ids.append(result.asset_id)
                warning = result.warning or (
                    result.warnings[0] if result.warnings else None
                )
                if not isinstance(warning, Mapping) or not warning.get("code"):
                    warning = build_asset_warning(
                        "ASSET_MISSING",
                        f"Asset '{result.asset_id}' missing từ provider '{result.provider}'.",
                        asset_id=result.asset_id,
                        asset_type=result.asset_type,
                        provider=result.provider,
                        workflow_or_model=result.workflow_or_model,
                        license_note=result.license_note,
                    )
                    result.warning = dict(warning)
                    result.warnings = [dict(warning)]
                warning_dict = dict(warning)
                missing.append(warning_dict)
                warnings.append(warning_dict)
        provider_id = str(getattr(self.provider, "provider_id", "unknown"))
        payload = {
            "provider": provider_id,
            "requestedCount": len(raw_requests),
            "readyCount": len(ready_ids),
            "missingCount": len(missing),
            "results": [result.to_dict() for result in results],
            "warnings": warnings,
            "missingAssets": missing,
        }
        metadata = {
            "provider": provider_id,
            "requestedCount": len(raw_requests),
            "readyCount": len(ready_ids),
            "missingCount": len(missing),
            "readyAssetIds": ready_ids,
            "missingAssetIds": missing_ids,
            "missingAssets": missing,
        }
        return StageOutcome(payload=payload, metadata=metadata, warnings=warnings)

    def _stage_opt_in_voice_audio(
        self,
        ctx: StageContext,
        raw: Mapping[str, Any],
        source_beats: Sequence[Any],
        pause_config: Optional[Mapping[str, Any]],
    ) -> StageOutcome:
        warnings: List[Any] = []
        beat_jobs: List[Dict[str, Any]] = []
        requests: List[TTSRequest] = []
        provider_name = str(getattr(self.tts_provider, "name", "edge_tts"))
        default_voice = str(raw.get("lockedNarratorVoice") or raw.get("voiceId") or "vi-VN-NamMinhNeural")
        default_license = str(raw.get("license_note") or raw.get("licenseNote") or "Provider terms apply; verify commercial usage rights before distribution.")

        for index, beat in enumerate(source_beats):
            if not isinstance(beat, Mapping):
                continue
            speech = beat.get("speech") if isinstance(beat.get("speech"), Mapping) else {}
            text = str(beat.get("text") or speech.get("text") or beat.get("narration") or beat.get("dialogue") or "")
            if not text.strip():
                continue
            beat_id = str(beat.get("beatId") or beat.get("id") or f"beat_{index + 1:02d}")
            voice = str(speech.get("voiceId") or beat.get("voiceId") or default_voice)
            request = TTSRequest(
                text=text,
                voice=voice,
                rate=str(speech.get("rate") or beat.get("rate") or "+0%"),
                pitch=str(speech.get("pitch") or beat.get("pitch") or "+0Hz"),
                provider=provider_name,
                license_note=str(speech.get("license_note") or beat.get("license_note") or default_license),
                beat_id=beat_id,
            )
            requests.append(request)
            beat_jobs.append({
                "id": beat_id,
                "text": text,
                "speaker": speech.get("speakerId") or beat.get("speakerId") or beat.get("speaker"),
                "mood": beat.get("moodPreset") or beat.get("mood") or beat.get("bgmMood"),
                "tags": beat.get("tags"),
                "twist": beat.get("twist"),
                "sfxEvents": beat.get("sfx") if isinstance(beat.get("sfx"), list) else [],
            })

        if not requests:
            warning = {
                "code": "AUDIO_SYNTHESIS_NO_SPEECH", "severity": "error", "source": provider_name,
                "stage": "voice_audio", "message": "synthesizeAudio=true nhưng không có beat thoại hợp lệ.",
            }
            return StageOutcome(
                payload={"audioAvailable": False, "synthesisEnabled": True, "source": "tts", "warnings": [warning]},
                metadata={"audioAvailable": False, "synthesisEnabled": True},
                warnings=[warning], block_pipeline=True, block_reason=warning["message"],
            )

        try:
            cache = PerBeatTTSCache(ctx.run_dir / "tts_cache", provider=self.tts_provider)

            async def synthesize_all() -> List[Any]:
                return [await cache.synthesize(request) for request in requests]

            results = asyncio.run(synthesize_all())
            timed_beats: List[Dict[str, Any]] = []
            clip_meta: List[Dict[str, Any]] = []
            provenance: List[Dict[str, Any]] = []
            for beat_job, request, result in zip(beat_jobs, requests, results):
                actual_clip_duration = probe_audio_duration_sec(result.audio_path)
                if actual_clip_duration <= 0.0:
                    raise RuntimeError(f"TTS beat {request.beat_id} có duration không hợp lệ.")
                timed_beats.append({**beat_job, "speech_duration_sec": actual_clip_duration})
                warnings.extend(dict(warning) for warning in result.warnings)
                provenance.append({
                    "beatId": request.beat_id,
                    "provider": result.provider,
                    "voice": result.voice,
                    "license_note": result.license_note,
                    "checksum": result.checksum,
                    "durationSec": actual_clip_duration,
                    "cacheHit": result.cache_hit,
                })
                clip_meta.append({"audio_path": result.audio_path, "speech_duration_sec": actual_clip_duration})

            timeline = DramaticPauseController(pause_config).build_timeline(timed_beats)
            clip_inputs = []
            for clip, timing in zip(clip_meta, timeline):
                clip_inputs.append({
                    **clip,
                    "speech_start": timing["speech_start"],
                    "speech_duration_sec": timing["speech_end"] - timing["speech_start"],
                })
            timeline_duration = timeline_total_duration(timeline)
            voice_timeline_path = ctx.run_dir / "voice_timeline.wav"
            assemble_speech_timeline_ffmpeg(
                clip_inputs, total_duration_sec=timeline_duration, output_path=voice_timeline_path,
            )

            soundscape = raw.get("soundscape") if isinstance(raw.get("soundscape"), Mapping) else {}
            sfx_events: List[Dict[str, Any]] = [dict(ev) for ev in (soundscape.get("sfxEvents") or []) if isinstance(ev, Mapping)]
            for index, beat_job in enumerate(timed_beats):
                beat_sfx = beat_job.get("sfxEvents") or []
                for event in beat_sfx:
                    if isinstance(event, Mapping):
                        sfx_events.append({
                            **dict(event),
                            "path": event.get("path") or event.get("assetPath"),
                            "time_sec": event.get("time_sec", event.get("timeSec", timeline[index]["speech_start"])),
                        })
            speech_intervals = [
                {"speech_start": item["speech_start"], "speech_end": item["speech_end"]}
                for item in timeline
            ]
            plan = build_soundscape_plan(
                duration_sec=timeline_duration,
                voice_path=str(voice_timeline_path),
                speech_intervals=speech_intervals,
                ambience_path=soundscape.get("ambiencePath"),
                ambience_required=bool(soundscape.get("ambienceRequired", False)),
                sfx_events=sfx_events,
                bgm_path=soundscape.get("bgmPath"),
                bgm_required=bool(soundscape.get("bgmRequired", False)),
                ambience_mood=str(soundscape.get("ambienceMood") or "neutral"),
            )
            warnings.extend(plan.warnings)
            missing_required_layers = {
                layer for layer, required in (
                    ("ambience", bool(soundscape.get("ambienceRequired", False))),
                    ("bgm", bool(soundscape.get("bgmRequired", False))),
                ) if required and any(w.get("layer") == layer for w in plan.warnings)
            }
            if missing_required_layers:
                raise RuntimeError("Thiếu soundscape asset bắt buộc: " + ", ".join(sorted(missing_required_layers)))

            audio_path = ctx.run_dir / "voice_audio.wav"
            mix_soundscape_ffmpeg(plan, voice_path=str(voice_timeline_path), output_path=str(audio_path))
            if any(warning.get("code") == "SOUNDSCAPE_MIX_FAILED" for warning in plan.warnings):
                raise RuntimeError("FFmpeg không trộn được soundscape.")
            actual_duration = probe_audio_duration_sec(audio_path)
            drift = abs(actual_duration - timeline_duration)
            if drift > self.audio_drift_threshold_sec:
                raise RuntimeError(
                    f"AUDIO_TIMELINE_DRIFT: mixed duration {actual_duration:.3f}s differs from timeline "
                    f"{timeline_duration:.3f}s by {drift:.3f}s."
                )

            timeline_with_text = [
                {**timing, "text": beat_job["text"], "speaker_id": beat_job.get("speaker")}
                for timing, beat_job in zip(timeline, beat_jobs)
            ]
            unique_providers = sorted({str(item["provider"]) for item in provenance})
            license_notes = sorted({str(item["license_note"]) for item in provenance})
            checksum = _sha256_file(audio_path)
            metadata = {
                "audioAvailable": True,
                "synthesisEnabled": True,
                "audioPath": str(audio_path.resolve()),
                "actualDurationSec": actual_duration,
                "audioDurationSec": actual_duration,
                "expectedVoiceEndSec": actual_duration,
                "audioTimeline": timeline_with_text,
                "provider": unique_providers[0] if len(unique_providers) == 1 else unique_providers,
                "license_note": license_notes,
                "provenance": provenance,
                "checksum": checksum,
                "soundscapeWarnings": plan.warnings,
            }
            return StageOutcome(
                payload={**metadata, "source": "tts_soundscape", "audioSpeechHash": hashlib.sha256(
                    "\\n".join(request.text for request in requests).encode("utf-8")
                ).hexdigest()},
                metadata=metadata,
                warnings=warnings,
                artifact_path=str(audio_path),
                extra_artifacts=[str(voice_timeline_path)],
            )
        except Exception as exc:
            failure_warnings = list(getattr(exc, "warnings", []) or [])
            failure_warnings.extend(warnings)
            failure_warnings.append({
                "code": "AUDIO_SYNTHESIS_FAILED", "severity": "error", "source": provider_name,
                "stage": "voice_audio", "message": f"{type(exc).__name__}: {exc}",
            })
            metadata = {"audioAvailable": False, "synthesisEnabled": True, "provider": provider_name}
            return StageOutcome(
                payload={**metadata, "audioPath": None, "warnings": failure_warnings},
                metadata=metadata,
                warnings=failure_warnings,
                block_pipeline=True,
                block_reason=failure_warnings[-1]["message"],
            )

    def _stage_voice_audio(self, ctx: StageContext) -> StageOutcome:
        raw = ctx.raw_input if isinstance(ctx.raw_input, Mapping) else {}
        source_beats = raw.get("voiceBeats", raw.get("beats"))
        if not isinstance(source_beats, Sequence) or isinstance(source_beats, (str, bytes)):
            source_beats = None
        audio_config: Mapping[str, Any] = {}
        style_bible = raw.get("styleBible", raw.get("style_bible"))
        if isinstance(style_bible, Mapping) and isinstance(style_bible.get("audio"), Mapping):
            audio_config = style_bible["audio"]
        pause_config = audio_config.get("dramaticPause") if isinstance(audio_config, Mapping) else None
        if raw.get("synthesizeAudio") is True:
            return self._stage_opt_in_voice_audio(ctx, raw, source_beats or [], pause_config)
        audio_timeline = None
        timeline_duration = None
        if source_beats:
            timeline_beats = []
            for index, beat in enumerate(source_beats):
                if not isinstance(beat, Mapping):
                    continue
                speech = beat.get("speech") if isinstance(beat.get("speech"), Mapping) else {}
                timeline_beats.append({
                    **dict(beat),
                    "id": beat.get("id", beat.get("beatId", index)),
                    "text": beat.get("text") or speech.get("text") or beat.get("narration") or beat.get("dialogue", ""),
                    "speaker": beat.get("speaker", beat.get("speakerId", speech.get("speakerId"))),
                })
            audio_timeline = DramaticPauseController(pause_config).build_timeline(timeline_beats)
            timeline_duration = timeline_total_duration(audio_timeline)
        candidate_path: Optional[Path] = None
        for key in ("audioPath", "audio_path", "audioM4aPath", "audio_m4a_path", "audioUrl"):
            value = raw.get(key)
            if not value:
                continue
            candidate = Path(str(value))
            try:
                if candidate.is_file():
                    candidate_path = candidate.resolve()
                    break
            except OSError:
                continue
        warnings: List[Any] = []
        if candidate_path is not None:
            try:
                checksum = _sha256_file(candidate_path)
            except OSError as exc:
                checksum = None
                warnings.append({
                    "code": "AUDIO_CHECKSUM_FAILED",
                    "severity": "warning",
                    "source": "pipeline",
                    "stage": "voice_audio",
                    "message": f"Không đọc được audio local: {exc}",
                })
            duration_sec: Optional[float] = None
            try:
                duration_sec = float(_probe_audio_duration_sec(str(candidate_path)))
            except Exception as exc:
                warnings.append({
                    "code": "AUDIO_DURATION_PROBE_FAILED",
                    "severity": "warning",
                    "source": "pipeline",
                    "stage": "voice_audio",
                    "message": f"Không đo được duration audio: {type(exc).__name__}: {exc}",
                })
            payload = {
                "audioAvailable": True,
                "audioPath": str(candidate_path),
                "checksum": checksum,
                "audioDurationSec": duration_sec,
                "expectedVoiceEndSec": raw.get("expectedVoiceEndSec"),
                "audioSpeechHash": raw.get("audioSpeechHash"),
                "source": "local_file",
                **({"audioTimeline": audio_timeline, "timelineDurationSec": timeline_duration} if audio_timeline is not None else {}),
            }
            metadata = {
                "audioAvailable": True,
                "audioPath": str(candidate_path),
                "audioDurationSec": duration_sec,
                "expectedVoiceEndSec": raw.get("expectedVoiceEndSec"),
                "source": "local_file",
                **({"audioTimeline": audio_timeline, "timelineDurationSec": timeline_duration} if audio_timeline is not None else {}),
            }
            return StageOutcome(payload=payload, metadata=metadata, warnings=warnings)

        payload = {
            "audioAvailable": False,
            "audioPath": None,
            "audioDurationSec": None,
            "expectedVoiceEndSec": raw.get("expectedVoiceEndSec"),
            "audioSpeechHash": raw.get("audioSpeechHash"),
            "source": "not_provided",
            "note": (
                "Stage 3 backbone không gọi TTS/network; cung cấp audioPath local trong storyboard "
                "hoặc cắm stage_handlers['voice_audio'] ở phase sau."
            ),
            **({"audioTimeline": audio_timeline, "timelineDurationSec": timeline_duration} if audio_timeline is not None else {}),
        }
        metadata = {
            "audioAvailable": False,
            "audioPath": None,
            "audioDurationSec": None,
            "expectedVoiceEndSec": raw.get("expectedVoiceEndSec"),
            "source": "not_provided",
            **({"audioTimeline": audio_timeline, "timelineDurationSec": timeline_duration} if audio_timeline is not None else {}),
        }
        return StageOutcome(payload=payload, metadata=metadata)

    def _stage_validate_build(self, ctx: StageContext) -> StageOutcome:
        if not isinstance(ctx.raw_input, Mapping):
            raise PipelineStageError(
                f"Stage 4 validate_build yêu cầu storyboard JSON object, nhận {type(ctx.raw_input).__name__}."
            )
        validated, warnings, variety = self.schema_validator(copy.deepcopy(dict(ctx.raw_input)))
        if not isinstance(validated, Mapping):
            raise PipelineStageError("Validator không trả về storyboard hợp lệ.")
        world = validated.get("world") if isinstance(validated.get("world"), Mapping) else {}
        zones = world.get("zones") if isinstance(world.get("zones"), list) else []
        beats = validated.get("beats") if isinstance(validated.get("beats"), list) else []
        payload = {
            "valid": True,
            "storyboard": validated,
            "warnings": list(warnings or []),
            "shotVariety": variety if isinstance(variety, Mapping) else {},
        }
        metadata = {
            "valid": True,
            "storyId": validated.get("storyId"),
            "aspectRatio": validated.get("aspectRatio"),
            "width": validated.get("width"),
            "height": validated.get("height"),
            "fps": validated.get("fps"),
            "beatCount": len(beats),
            "zoneCount": len(zones),
            "shotVariety": variety if isinstance(variety, Mapping) else {},
        }
        return StageOutcome(payload=payload, metadata=metadata, warnings=list(warnings or []))

    def _stage_render(self, ctx: StageContext) -> StageOutcome:
        del ctx
        warning = {
            "code": "RENDER_HANDLER_NOT_CONFIGURED",
            "severity": "warning",
            "source": "pipeline",
            "stage": "render",
            "message": (
                "Pha 2B backbone không gọi Playwright/FFmpeg và chưa xuất MP4 thật; "
                "cắm stage_handlers['render'] để nối renderer. QA Gate sẽ block nếu thiếu audio drift."
            ),
        }
        payload = {
            "renderExecuted": False,
            "renderMode": "not_configured",
            "outputMp4": None,
            "videoDurationSec": None,
            "audioDurationSec": None,
            "audioDriftSec": None,
            "note": warning["message"],
        }
        metadata = {
            "renderExecuted": False,
            "renderMode": "not_configured",
            "outputMp4": None,
            "videoDurationSec": None,
            "audioDurationSec": None,
            "audioDriftSec": None,
        }
        return StageOutcome(payload=payload, metadata=metadata, warnings=[warning])

    def _stage_qa_gate(self, ctx: StageContext) -> StageOutcome:
        stages = ctx.manifest.get("stages") or []
        assets_stage = stages[STAGE_INDEX["assets"]] if len(stages) > STAGE_INDEX["assets"] else None
        render_stage = stages[STAGE_INDEX["render"]] if len(stages) > STAGE_INDEX["render"] else None
        report = build_v7_qa_report(
            storyboard=ctx.raw_input,
            run_id=ctx.run_id,
            run_dir=ctx.run_dir,
            manifest=ctx.manifest,
            assets_stage=assets_stage,
            render_stage=render_stage,
            freshness_checker=self.freshness_checker,
            schema_validator=self.schema_validator,
            mp4_qa_runner=self.mp4_qa_runner,
            strict_assets=self.strict_assets,
            audio_drift_threshold_sec=self.audio_drift_threshold_sec,
        )
        metadata = {
            "qaPassed": bool(report.get("passed")),
            "canPublish": bool(report.get("canPublish")),
            "blockingFailures": list(report.get("blockingFailures") or []),
            "blockingChecks": list(report.get("blockingChecks") or []),
            "audioDriftSec": report.get("audioDriftSec"),
            "audioDriftThresholdSec": report.get("audioDriftThresholdSec"),
            "schemaPassed": report.get("schemaPassed"),
            "frontendDistFresh": report.get("frontendDistFresh"),
            "missingAssetCount": len(report.get("missingAssets") or []),
            "warningCount": len(report.get("warnings") or []),
            "summary": report.get("summary"),
        }
        if not report.get("passed"):
            failures = ", ".join(report.get("blockingFailures") or []) or "unknown"
            return StageOutcome(
                payload=report,
                metadata=metadata,
                block_pipeline=True,
                block_reason=f"QA Gate chặn publish do blocking fail: {failures}",
            )
        return StageOutcome(payload=report, metadata=metadata)

    def _stage_publish(self, ctx: StageContext) -> StageOutcome:
        stages = ctx.manifest.get("stages") or []
        qa_entry = stages[STAGE_INDEX["qa_gate"]] if len(stages) > STAGE_INDEX["qa_gate"] else {}
        qa_meta = qa_entry.get("metadata") if isinstance(qa_entry, Mapping) else {}
        if not isinstance(qa_meta, Mapping) or qa_meta.get("qaPassed") is not True:
            raise PipelineStageError("Stage 7 publish bị chặn: QA Gate chưa passed.")
        artifacts = {
            str(entry.get("name")): entry.get("artifactPath")
            for entry in stages
            if isinstance(entry, Mapping) and entry.get("artifactPath")
        }
        payload = {
            "published": True,
            "mode": "local_delivery_manifest",
            "externalPublish": False,
            "publishedAt": _now_iso(),
            "runId": ctx.run_id,
            "qaReportPath": artifacts.get("qa_gate"),
            "artifacts": artifacts,
            "note": "Stage 7 publish đóng gói local delivery manifest; chưa nối API publish bên ngoài.",
        }
        metadata = {
            "published": True,
            "mode": "local_delivery_manifest",
            "externalPublish": False,
            "artifactCount": len(artifacts),
        }
        return StageOutcome(payload=payload, metadata=metadata)

    # ------------------------------------------------------------------- runner

    def run(
        self,
        raw_input: Any = None,
        *,
        run_id: Optional[str] = None,
        rerun_from_stage: Optional[Union[int, str]] = None,
    ) -> Dict[str, Any]:
        requested_start = resolve_stage_index(rerun_from_stage) if rerun_from_stage is not None else 0
        if not run_id:
            if raw_input is None:
                raise PipelineError("Cần raw_input hoặc run_id để chạy pipeline.")
            input_checksum_hint = _sha256_bytes(_canonical_json(raw_input).encode("utf-8"))[:8]
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            run_id = f"run_{stamp}_{input_checksum_hint}"
        run_id = str(run_id)
        run_dir = self.get_run_dir(run_id)
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        existing_manifest = self._load_manifest(manifest_path)
        manifest_existed = existing_manifest is not None

        if raw_input is None:
            if not manifest_existed:
                raise PipelineError(f"Run '{run_id}' chưa tồn tại và raw_input là None.")
            raw_input = self._resolve_raw_input_from_manifest(run_dir)

        input_checksum = _sha256_bytes(_canonical_json(raw_input).encode("utf-8"))
        if existing_manifest is None:
            manifest = self._new_manifest(run_id, run_dir, input_checksum)
        else:
            manifest = existing_manifest
            manifest["runId"] = run_id
            manifest["runDir"] = str(run_dir.resolve())
            stored_checksum = str(manifest.get("inputChecksum") or "")
            if stored_checksum and stored_checksum != input_checksum and requested_start > 0:
                raise PipelineError(
                    f"Không thể rerun_from_stage({requested_start}) cho run '{run_id}': "
                    "input checksum đã thay đổi; hãy chạy lại từ stage 0."
                )
            manifest["inputChecksum"] = input_checksum
            manifest["inputHash"] = input_checksum

        start_stage = requested_start if manifest_existed else 0
        if rerun_from_stage is not None:
            if requested_start > 0 and not manifest_existed:
                raise PipelineError(
                    f"Không thể rerun_from_stage({requested_start}) vì run '{run_id}' chưa có manifest."
                )
            self._invalidate_stages_from(manifest, requested_start)

        manifest["status"] = "running"
        manifest["error"] = None
        manifest["completedAt"] = None
        self._refresh_manifest_summary(manifest)
        _write_json_atomic(manifest_path, manifest)

        for idx in range(start_stage, len(STAGE_NAMES)):
            name = STAGE_NAMES[idx]
            stages = manifest["stages"]
            entry = stages[idx]
            prev_output_checksum: Optional[str] = None
            if idx > 0:
                prev_entry = stages[idx - 1]
                if prev_entry.get("status") != "passed":
                    manifest["status"] = "failed"
                    manifest["error"] = (
                        f"Không thể chạy stage {idx}:{name} vì stage trước "
                        f"{idx - 1}:{STAGE_NAMES[idx - 1]} chưa passed."
                    )
                    self._refresh_manifest_summary(manifest)
                    _write_json_atomic(manifest_path, manifest)
                    return manifest
                prev_output_checksum = prev_entry.get("outputChecksum")

            stage_input_checksum = self._compute_stage_input_checksum(
                idx, input_checksum, prev_output_checksum
            )
            same_input = entry.get("inputChecksum") == stage_input_checksum
            entry["inputChecksum"] = stage_input_checksum

            # Cache hit: stage already passed, checksum unchanged, artifact(s) intact.
            if (
                entry.get("status") == "passed"
                and same_input
                and self._stage_artifacts_exist(entry)
            ):
                entry["cacheHit"] = True
                entry["cachedAt"] = _now_iso()
                manifest["currentStage"] = idx
                self._refresh_manifest_summary(manifest)
                _write_json_atomic(manifest_path, manifest)
                continue

            old_attempts = int(entry.get("attempts") or 0)
            entry["attempts"] = old_attempts + 1
            entry["status"] = "running"
            entry["cacheHit"] = False
            entry["startedAt"] = _now_iso()
            entry["finishedAt"] = None
            entry["error"] = None
            entry["warnings"] = []
            entry["metadata"] = {}
            entry["artifactPath"] = None
            entry["extraArtifacts"] = []
            entry["outputChecksum"] = None
            manifest["currentStage"] = idx
            self._refresh_manifest_summary(manifest)
            _write_json_atomic(manifest_path, manifest)
            started_monotonic = datetime.now(timezone.utc)

            ctx = StageContext(
                pipeline=self,
                run_id=run_id,
                run_dir=run_dir,
                stage_index=idx,
                stage_name=name,
                raw_input=raw_input,
                input_checksum=stage_input_checksum,
                manifest=manifest,
                stage_entry=entry,
            )
            try:
                outcome = _coerce_stage_outcome(self._get_handler(idx)(ctx))
            except Exception as exc:
                entry["status"] = "failed"
                entry["finishedAt"] = _now_iso()
                entry["error"] = f"{type(exc).__name__}: {exc}"
                manifest["status"] = "failed"
                manifest["error"] = f"Stage {idx}:{name} failed: {entry['error']}"
                self._refresh_manifest_summary(manifest)
                _write_json_atomic(manifest_path, manifest)
                return manifest

            canonical_path = _stage_artifact_path(run_dir, idx)
            payload = outcome.payload
            if not isinstance(payload, dict):
                payload = {
                    "stage": name,
                    "stageIndex": idx,
                    "runId": run_id,
                    "metadata": _json_safe(outcome.metadata or {}),
                    "warnings": _json_safe(outcome.warnings or []),
                }
            try:
                _write_json_atomic(canonical_path, payload)
            except Exception as exc:
                entry["status"] = "failed"
                entry["finishedAt"] = _now_iso()
                entry["error"] = f"Không ghi được artifact stage {idx}:{name}: {exc}"
                manifest["status"] = "failed"
                manifest["error"] = entry["error"]
                self._refresh_manifest_summary(manifest)
                _write_json_atomic(manifest_path, manifest)
                return manifest

            declared_paths: List[str] = []
            if outcome.artifact_path:
                declared_paths.append(str(outcome.artifact_path))
            declared_paths.extend(str(p) for p in (outcome.extra_artifacts or []) if p)
            extra_paths: List[str] = []
            missing_declared: Optional[str] = None
            for declared in declared_paths:
                dep_path = Path(declared)
                if not dep_path.is_absolute():
                    dep_path = run_dir / dep_path
                if not dep_path.is_file():
                    missing_declared = str(dep_path)
                    break
                extra_paths.append(str(dep_path.resolve()))
            if missing_declared:
                entry["status"] = "failed"
                entry["finishedAt"] = _now_iso()
                entry["error"] = f"Artifact khai báo bởi stage {idx}:{name} không tồn tại: {missing_declared}"
                manifest["status"] = "failed"
                manifest["error"] = entry["error"]
                self._refresh_manifest_summary(manifest)
                _write_json_atomic(manifest_path, manifest)
                return manifest

            finished = datetime.now(timezone.utc)
            entry["status"] = "passed"
            entry["outputChecksum"] = _sha256_file(canonical_path)
            entry["artifactPath"] = str(canonical_path.resolve())
            entry["extraArtifacts"] = extra_paths
            entry["warnings"] = _json_safe(outcome.warnings or [])
            entry["metadata"] = _json_safe(outcome.metadata or {})
            entry["finishedAt"] = finished.isoformat()
            entry["durationMs"] = max(
                0, int((finished - started_monotonic).total_seconds() * 1000)
            )

            if outcome.block_pipeline:
                entry["status"] = "failed"
                entry["error"] = (
                    outcome.block_reason
                    or (payload.get("summary") if isinstance(payload, Mapping) else None)
                    or "Pipeline bị chặn bởi stage policy."
                )
                manifest["status"] = "blocked"
                manifest["blockedAtStage"] = name
                manifest["error"] = entry["error"]
                self._refresh_manifest_summary(manifest)
                _write_json_atomic(manifest_path, manifest)
                return manifest

            self._refresh_manifest_summary(manifest)
            _write_json_atomic(manifest_path, manifest)

        manifest["status"] = "completed"
        manifest["currentStage"] = len(STAGE_NAMES) - 1
        manifest["completedAt"] = _now_iso()
        manifest["error"] = None
        self._refresh_manifest_summary(manifest)
        _write_json_atomic(manifest_path, manifest)
        return manifest

    def rerun_from_stage(
        self,
        run_id: str,
        start_stage: Union[int, str],
        raw_input: Any = None,
    ) -> Dict[str, Any]:
        """Invalidate/rerun only `start_stage..7`, preserving earlier valid stages."""
        return self.run(raw_input, run_id=run_id, rerun_from_stage=start_stage)
