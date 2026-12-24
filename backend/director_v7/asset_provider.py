"""
Engine V7 Pluggable Asset Provider Framework (`backend/director_v7/asset_provider.py`).

Phase 2B deliverable: a lightweight, network-free asset contract + tagged cache for
`bg_plate` / `prop_25d` / `hero_glb`.  `ComfyAssetProvider` is only an HTTP-client
configuration skeleton for Phase 3B — it NEVER calls the network in this phase.

Default provider is `NullAssetProvider` / `DisabledAssetProvider`: a cache miss returns
`status="missing"` + a structured warning that can be persisted verbatim into
`manifest.json` and `06_qa_report.json`.  There is deliberately NO fake box/block fallback.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

ASSET_TYPES: Tuple[str, ...] = ("bg_plate", "prop_25d", "hero_glb")
ASSET_TYPE_ALIASES: Dict[str, str] = {
    "bg_plate": "bg_plate",
    "bgplate": "bg_plate",
    "background": "bg_plate",
    "background_plate": "bg_plate",
    "plate": "bg_plate",
    "prop_25d": "prop_25d",
    "prop25d": "prop_25d",
    "prop": "prop_25d",
    "cutout": "prop_25d",
    "hero_glb": "hero_glb",
    "glb": "hero_glb",
    "gltf": "hero_glb",
    "hero": "hero_glb",
}
ASSET_STATUS_READY = "ready"
ASSET_STATUS_MISSING = "missing"

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_GLB_SIGNATURE = b"glTF"
_COMFY_DEFAULT_WORKFLOW_DIR = (
    Path(__file__).resolve().parents[1] / "assets" / "comfy_workflows"
)
_COMFY_DEFAULT_WORKFLOWS: Dict[str, str] = {
    "bg_plate": "bg_plate.template.json",
    "prop_25d": "prop_25d.template.json",
    "hero_glb": "hero_glb.template.json",
}
_COMFY_TRUTHY = {"1", "true", "yes", "on"}
_COMFY_DEFAULT_MAX_DOWNLOAD_BYTES = 128 * 1024 * 1024
_COMFY_JSON_MAX_BYTES = 4 * 1024 * 1024


def _first_env(source: Mapping[str, str], *names: str, default: str = "") -> str:
    for name in names:
        value = source.get(name)
        if value is not None and str(value).strip() != "":
            return str(value).strip()
    return default


class _ComfyFailure(RuntimeError):
    """Structured internal failure mapped to a `missing` AssetResult warning."""

    def __init__(self, code: str, message: str, details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = dict(details or {})


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _normalize_asset_type(value: Any) -> str:
    raw = str(value or "").strip().lower()
    normalized = ASSET_TYPE_ALIASES.get(raw, raw)
    if normalized not in ASSET_TYPES:
        raise ValueError(
            f"Loại asset không hỗ trợ: {value!r}. Chỉ hỗ trợ {', '.join(ASSET_TYPES)}."
        )
    return normalized


def _normalize_tags(tags: Any) -> List[str]:
    if tags is None:
        return []
    if isinstance(tags, str):
        raw_items: Iterable[Any] = [tags]
    elif isinstance(tags, (list, tuple, set)):
        raw_items = tags
    else:
        raw_items = [tags]
    cleaned = {
        re.sub(r"\s+", "-", str(item).strip().lower())
        for item in raw_items
        if str(item or "").strip()
    }
    return sorted(cleaned)


def build_asset_warning(
    code: str,
    message: str,
    *,
    asset_id: Optional[str] = None,
    asset_type: Optional[str] = None,
    provider: Optional[str] = None,
    workflow_or_model: Optional[str] = None,
    license_note: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Structured, JSON-safe warning shared by manifest.json and 06_qa_report.json."""
    warning: Dict[str, Any] = {
        "code": str(code),
        "severity": "warning",
        "source": "asset_provider",
        "stage": "assets",
        "message": str(message),
    }
    if asset_id is not None:
        warning["assetId"] = str(asset_id)
    if asset_type is not None:
        warning["assetType"] = str(asset_type)
    if provider is not None:
        warning["provider"] = str(provider)
    if workflow_or_model is not None:
        warning["workflow_or_model"] = str(workflow_or_model)
    if license_note is not None:
        warning["license_note"] = str(license_note)
    if details:
        warning["details"] = details
    return warning


@dataclass
class AssetRequest:
    asset_id: str
    asset_type: str = "bg_plate"
    prompt: str = ""
    tags: List[str] = field(default_factory=list)
    width: Optional[int] = None
    height: Optional[int] = None
    with_depth: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.asset_id = str(self.asset_id or "").strip() or f"asset_{uuid.uuid4().hex[:8]}"
        self.asset_type = _normalize_asset_type(self.asset_type)
        self.prompt = re.sub(r"\s+", " ", str(self.prompt or "")).strip()
        self.tags = _normalize_tags(self.tags)
        self.with_depth = bool(self.with_depth)
        if self.width is not None:
            self.width = int(self.width)
        if self.height is not None:
            self.height = int(self.height)
        if not isinstance(self.metadata, dict):
            self.metadata = {}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "AssetRequest":
        if not isinstance(raw, Mapping):
            raise ValueError("AssetRequest phải là object/dict.")
        asset_id = raw.get("asset_id") or raw.get("assetId") or raw.get("id") or ""
        asset_type = raw.get("asset_type") or raw.get("assetType") or raw.get("type") or raw.get("kind") or "bg_plate"
        tags = raw.get("tags")
        if isinstance(tags, str):
            tags = [tags]
        elif tags is None:
            tags = []
        with_depth = raw.get("with_depth")
        if with_depth is None:
            with_depth = raw.get("withDepth", False)
        metadata = raw.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}
        return cls(
            asset_id=str(asset_id),
            asset_type=str(asset_type),
            prompt=str(raw.get("prompt") or raw.get("description") or ""),
            tags=list(tags),
            width=raw.get("width"),
            height=raw.get("height"),
            with_depth=bool(with_depth),
            metadata=dict(metadata),
        )

    @property
    def cache_key(self) -> str:
        """Deterministic cache key for this asset identity and its generation inputs."""
        payload = {
            "assetId": self.asset_id,
            "assetType": self.asset_type,
            "prompt": self.prompt,
            "tags": self.tags,
            "width": self.width,
            "height": self.height,
            "withDepth": self.with_depth,
            "metadata": self.metadata,
        }
        return _sha256_bytes(_canonical_json(payload).encode("utf-8"))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "asset_type": self.asset_type,
            "prompt": self.prompt,
            "tags": list(self.tags),
            "width": self.width,
            "height": self.height,
            "with_depth": self.with_depth,
            "metadata": dict(self.metadata),
            "cache_key": self.cache_key,
        }


@dataclass
class AssetResult:
    asset_id: str
    asset_type: str
    status: str = ASSET_STATUS_MISSING
    artifact_path: Optional[str] = None
    depth_map_path: Optional[str] = None
    provider: str = "null"
    workflow_or_model: Optional[str] = None
    license_note: Optional[str] = None
    checksum: Optional[str] = None
    cached: bool = False
    tags: List[str] = field(default_factory=list)
    warning: Optional[Dict[str, Any]] = None
    warnings: List[Dict[str, Any]] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    cache_key: Optional[str] = None

    @property
    def ready(self) -> bool:
        return self.status == ASSET_STATUS_READY

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "asset_id": self.asset_id,
            "asset_type": self.asset_type,
            "status": self.status,
            "artifact_path": self.artifact_path,
            "depth_map_path": self.depth_map_path,
            "provider": self.provider,
            "workflow_or_model": self.workflow_or_model,
            "license_note": self.license_note,
            "checksum": self.checksum,
            "cached": bool(self.cached),
            "tags": list(self.tags),
            "metadata": dict(self.metadata),
            "cache_key": self.cache_key,
        }
        warnings = list(self.warnings)
        if self.warning and self.warning not in warnings:
            warnings.insert(0, self.warning)
        out["warning"] = dict(self.warning) if self.warning else None
        out["warnings"] = [dict(w) for w in warnings]
        return out

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any], *, cached: Optional[bool] = None) -> "AssetResult":
        warning = raw.get("warning")
        warnings = raw.get("warnings") if isinstance(raw.get("warnings"), list) else []
        if warning is None and warnings:
            warning = warnings[0]
        metadata = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
        return cls(
            asset_id=str(raw.get("asset_id") or raw.get("assetId") or ""),
            asset_type=_normalize_asset_type(raw.get("asset_type") or raw.get("assetType") or "bg_plate"),
            status=str(raw.get("status") or ASSET_STATUS_MISSING),
            artifact_path=raw.get("artifact_path") or raw.get("artifactPath"),
            depth_map_path=raw.get("depth_map_path") or raw.get("depthMapPath"),
            provider=str(raw.get("provider") or raw.get("provider_id") or "unknown"),
            workflow_or_model=raw.get("workflow_or_model") or raw.get("workflowOrModel"),
            license_note=raw.get("license_note") or raw.get("licenseNote"),
            checksum=raw.get("checksum"),
            cached=bool(raw.get("cached", False) if cached is None else cached),
            tags=_normalize_tags(raw.get("tags") or []),
            warning=dict(warning) if isinstance(warning, dict) else None,
            warnings=[dict(w) for w in warnings if isinstance(w, dict)],
            metadata=dict(metadata),
            cache_key=raw.get("cache_key") or raw.get("cacheKey"),
        )


class AssetProvider(ABC):
    """Pluggable asset provider. Implementations must be local/offline in Phase 2B."""

    provider_id: str = "abstract"

    def __init__(
        self,
        *,
        workflow_or_model: Optional[str] = None,
        license_note: Optional[str] = None,
    ) -> None:
        self.workflow_or_model = workflow_or_model
        self.license_note = license_note

    @property
    def is_configured(self) -> bool:
        return True

    @abstractmethod
    def generate(self, request: AssetRequest, output_dir: Path) -> AssetResult:
        """Generate/return a local asset inside `output_dir` (or return missing result)."""


class DisabledAssetProvider(AssetProvider):
    """Default provider when generation is explicitly disabled."""

    provider_id = "disabled"

    def __init__(self) -> None:
        super().__init__(
            workflow_or_model=None,
            license_note="Không có asset thương mại mới; provider đang tắt.",
        )

    @property
    def is_configured(self) -> bool:
        return False

    def generate(self, request: AssetRequest, output_dir: Path) -> AssetResult:
        del output_dir
        warning = build_asset_warning(
            "ASSET_PROVIDER_DISABLED",
            "AssetProvider đang tắt (disabled); asset không được tạo và không có fallback giả.",
            asset_id=request.asset_id,
            asset_type=request.asset_type,
            provider=self.provider_id,
            workflow_or_model=self.workflow_or_model,
            license_note=self.license_note,
        )
        return AssetResult(
            asset_id=request.asset_id,
            asset_type=request.asset_type,
            status=ASSET_STATUS_MISSING,
            provider=self.provider_id,
            workflow_or_model=self.workflow_or_model,
            license_note=self.license_note,
            tags=list(request.tags),
            warning=warning,
            warnings=[warning],
            metadata={"request": request.to_dict()},
        )


class NullAssetProvider(DisabledAssetProvider):
    """Default placeholder provider: no network, no asset generation, structured missing warning."""

    provider_id = "null"

    def __init__(self) -> None:
        super().__init__()
        self.license_note = "Chưa cấu hình provider asset; không tạo fallback giả."

    def generate(self, request: AssetRequest, output_dir: Path) -> AssetResult:
        del output_dir
        warning = build_asset_warning(
            "ASSET_PROVIDER_UNAVAILABLE",
            "Cache miss và AssetProvider chưa được cấu hình (null); trả missing + warning, không fallback hộp vàng/khối giả.",
            asset_id=request.asset_id,
            asset_type=request.asset_type,
            provider=self.provider_id,
            workflow_or_model=self.workflow_or_model,
            license_note=self.license_note,
        )
        return AssetResult(
            asset_id=request.asset_id,
            asset_type=request.asset_type,
            status=ASSET_STATUS_MISSING,
            provider=self.provider_id,
            workflow_or_model=self.workflow_or_model,
            license_note=self.license_note,
            tags=list(request.tags),
            warning=warning,
            warnings=[warning],
            metadata={"request": request.to_dict()},
        )


@dataclass
class ComfyAssetProviderConfig:
    """
    Phase 3B ComfyUI HTTP client configuration (stdlib `urllib` only, no network here).

    Supported env vars (bare names are canonical; `V7_*` aliases stay supported):
      - ASSET_PROVIDER=disabled|null|comfyui (also V7_ASSET_PROVIDER)
      - COMFYUI_BASE_URL (fallback V7_COMFYUI_BASE_URL)
      - COMFYUI_API_KEY (optional Bearer auth; fallback V7_COMFYUI_API_KEY)
      - COMFYUI_WORKFLOW_DIR (folder containing workflow JSON + mapping)
      - COMFYUI_TIMEOUT_SEC (overall submit + poll + download budget)
      - COMFYUI_OFFLINE=1 blocks every network call (safe CI / tests)
      - COMFYUI_WORKFLOWS (JSON map or `type=workflow,type=workflow`)
      - COMFYUI_LICENSE_NOTE (provenance note persisted with every asset)
    """

    enabled: bool = False
    base_url: str = ""
    api_key: str = ""
    timeout_sec: float = 120.0
    poll_interval_sec: float = 1.0
    max_retries: int = 2
    max_download_bytes: int = _COMFY_DEFAULT_MAX_DOWNLOAD_BYTES
    offline: bool = False
    workflow_dir: str = field(default_factory=lambda: str(_COMFY_DEFAULT_WORKFLOW_DIR))
    workflows: Dict[str, str] = field(default_factory=dict)
    license_note: str = "ComfyUI workflow/model — kiểm tra license thương mại trước khi phát hành."
    provider_name: str = "comfyui"

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "ComfyAssetProviderConfig":
        source: Mapping[str, str] = os.environ if env is None else env
        backend = _first_env(
            source,
            "ASSET_PROVIDER",
            "V7_ASSET_PROVIDER",
            "V7_ASSET_BACKEND",
        ).lower()
        enabled = backend in ("comfyui", "comfy", "comfy_http")
        base_url = _first_env(source, "COMFYUI_BASE_URL", "V7_COMFYUI_BASE_URL")
        api_key = _first_env(source, "COMFYUI_API_KEY", "V7_COMFYUI_API_KEY")
        offline = _first_env(
            source, "COMFYUI_OFFLINE", "V7_COMFYUI_OFFLINE", default="0"
        ).lower() in _COMFY_TRUTHY
        raw_timeout = _first_env(
            source, "COMFYUI_TIMEOUT_SEC", "V7_COMFYUI_TIMEOUT_SEC", default="120"
        )
        try:
            timeout_sec = max(0.05, float(raw_timeout))
        except ValueError:
            timeout_sec = 120.0
        raw_poll = _first_env(
            source, "COMFYUI_POLL_INTERVAL_SEC", "V7_COMFYUI_POLL_INTERVAL_SEC", default="1.0"
        )
        try:
            poll_interval_sec = max(0.01, float(raw_poll))
        except ValueError:
            poll_interval_sec = 1.0
        raw_retries = _first_env(
            source, "COMFYUI_MAX_RETRIES", "V7_COMFYUI_MAX_RETRIES", default="2"
        )
        try:
            max_retries = max(0, min(5, int(raw_retries)))
        except ValueError:
            max_retries = 2
        raw_max_mb = _first_env(
            source, "COMFYUI_MAX_DOWNLOAD_MB", "V7_COMFYUI_MAX_DOWNLOAD_MB", default="128"
        )
        try:
            max_download_bytes = max(1024, int(float(raw_max_mb) * 1024 * 1024))
        except ValueError:
            max_download_bytes = _COMFY_DEFAULT_MAX_DOWNLOAD_BYTES
        workflow_dir = _first_env(
            source,
            "COMFYUI_WORKFLOW_DIR",
            "V7_COMFYUI_WORKFLOW_DIR",
            default=str(_COMFY_DEFAULT_WORKFLOW_DIR),
        )
        workflows: Dict[str, str] = {}
        raw_workflows = _first_env(source, "COMFYUI_WORKFLOWS", "V7_COMFYUI_WORKFLOWS")
        if raw_workflows:
            if raw_workflows.startswith("{"):
                try:
                    parsed = json.loads(raw_workflows)
                    if isinstance(parsed, dict):
                        for key, value in parsed.items():
                            try:
                                workflows[_normalize_asset_type(key)] = str(value)
                            except ValueError:
                                continue
                except json.JSONDecodeError:
                    workflows = {}
            if not workflows:
                for item in raw_workflows.split(","):
                    if "=" not in item:
                        continue
                    key, value = item.split("=", 1)
                    try:
                        workflows[_normalize_asset_type(key)] = value.strip()
                    except ValueError:
                        continue
        license_note = _first_env(
            source,
            "COMFYUI_LICENSE_NOTE",
            "V7_COMFYUI_LICENSE_NOTE",
            default=cls.license_note,
        )
        return cls(
            enabled=enabled,
            base_url=base_url,
            api_key=api_key,
            timeout_sec=timeout_sec,
            poll_interval_sec=poll_interval_sec,
            max_retries=max_retries,
            max_download_bytes=max_download_bytes,
            offline=offline,
            workflow_dir=workflow_dir,
            workflows=workflows,
            license_note=license_note,
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.enabled and self.base_url)

    def public_dict(self) -> Dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "base_url": self.base_url,
            "apiKeyConfigured": bool(self.api_key),
            "timeout_sec": self.timeout_sec,
            "poll_interval_sec": self.poll_interval_sec,
            "max_retries": self.max_retries,
            "max_download_bytes": self.max_download_bytes,
            "offline": bool(self.offline),
            "workflow_dir": self.workflow_dir,
            "workflows": dict(self.workflows),
            "license_note": self.license_note,
        }


def _comfy_workflow_display_name(
    config: ComfyAssetProviderConfig, asset_type: str
) -> str:
    configured = (config.workflows.get(asset_type) or "").strip()
    if configured:
        return configured
    return _COMFY_DEFAULT_WORKFLOWS.get(asset_type, f"{asset_type}.template.json")


def _resolve_comfy_workflow_path(
    config: ComfyAssetProviderConfig, asset_type: str
) -> Tuple[Path, str]:
    workflow_dir = Path(config.workflow_dir).expanduser()
    configured = (config.workflows.get(asset_type) or "").strip()
    if configured:
        names = [configured]
        if not configured.lower().endswith(".json"):
            names.extend([f"{configured}.json", f"{configured}.template.json"])
    else:
        default_name = _COMFY_DEFAULT_WORKFLOWS.get(
            asset_type, f"{asset_type}.template.json"
        )
        names = [default_name, f"{asset_type}.json"]
    candidates: List[Path] = []
    seen = set()
    for name in names:
        raw_path = Path(name).expanduser()
        options = (
            [raw_path]
            if raw_path.is_absolute()
            else [
                workflow_dir / raw_path,
                Path.cwd() / raw_path,
                Path.cwd() / "backend" / "assets" / "comfy_workflows" / raw_path,
            ]
        )
        for option in options:
            key = str(option)
            if key not in seen:
                seen.add(key)
                candidates.append(option)
    for candidate in candidates:
        if candidate.is_file():
            return candidate, (configured or candidate.name)
    raise _ComfyFailure(
        "COMFYUI_WORKFLOW_MISSING",
        f"Không tìm thấy workflow JSON cho '{asset_type}' "
        f"({configured or 'mặc định'}). Không gọi network, không tạo asset giả.",
        details={
            "assetType": asset_type,
            "workflow": configured or _comfy_workflow_display_name(config, asset_type),
            "workflowDir": str(workflow_dir),
            "searched": [str(p) for p in candidates[:8]],
        },
    )


def _load_comfy_workflow_bundle(path: Path, asset_type: str) -> Dict[str, Any]:
    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        raise _ComfyFailure(
            "COMFYUI_WORKFLOW_INVALID",
            f"Không đọc được workflow '{path}': {exc}",
            details={"workflowPath": str(path)},
        ) from exc
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _ComfyFailure(
            "COMFYUI_WORKFLOW_INVALID",
            f"Workflow '{path}' không phải JSON hợp lệ: {exc}",
            details={"workflowPath": str(path)},
        ) from exc
    if not isinstance(data, dict):
        raise _ComfyFailure(
            "COMFYUI_WORKFLOW_INVALID",
            f"Workflow '{path}' phải là JSON object (ComfyUI API format).",
            details={"workflowPath": str(path)},
        )
    mapping_raw: Any
    outputs_raw: Any
    prompt_extra: Any
    if isinstance(data.get("workflow"), dict):
        workflow_raw = data["workflow"]
        mapping_raw = (
            data.get("mapping")
            or data.get("bindings")
            or data.get("_v7_mapping")
            or {}
        )
        outputs_raw = (
            data.get("outputs")
            or data.get("outputMapping")
            or data.get("_v7_outputs")
            or {}
        )
        prompt_extra = (
            data.get("prompt_extra")
            or data.get("promptExtra")
            or data.get("_v7_prompt_extra")
            or {}
        )
    else:
        workflow_raw = {
            str(key): value
            for key, value in data.items()
            if not str(key).startswith("_")
        }
        mapping_raw = data.get("_v7_mapping") or data.get("_v7_bindings") or {}
        outputs_raw = data.get("_v7_outputs") or {}
        prompt_extra = data.get("_v7_prompt_extra") or {}

    companion_candidates = [path.with_name(path.stem + ".mapping.json")]
    if path.name.endswith(".template.json"):
        companion_candidates.append(
            path.with_name(path.name[: -len(".template.json")] + ".mapping.json")
        )
    for companion in companion_candidates:
        if not companion.is_file() or companion.resolve() == path.resolve():
            continue
        try:
            comp_data = json.loads(companion.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise _ComfyFailure(
                "COMFYUI_WORKFLOW_INVALID",
                f"Mapping companion '{companion}' không hợp lệ: {exc}",
                details={"workflowPath": str(path), "mappingPath": str(companion)},
            ) from exc
        if isinstance(comp_data, dict):
            comp_map = comp_data.get("mapping") or comp_data.get("bindings") or {}
            comp_out = comp_data.get("outputs") or comp_data.get("outputMapping") or {}
            if isinstance(comp_map, dict):
                mapping_raw = {
                    **comp_map,
                    **(mapping_raw if isinstance(mapping_raw, dict) else {}),
                }
            if isinstance(comp_out, dict):
                outputs_raw = {
                    **comp_out,
                    **(outputs_raw if isinstance(outputs_raw, dict) else {}),
                }
        break

    if not isinstance(workflow_raw, dict) or not workflow_raw:
        raise _ComfyFailure(
            "COMFYUI_WORKFLOW_INVALID",
            f"Workflow '{path}' không có node API-format nào.",
            details={"workflowPath": str(path)},
        )
    workflow: Dict[str, Any] = {}
    for node_id, node in workflow_raw.items():
        nid = str(node_id)
        if nid.startswith("_"):
            continue
        if not isinstance(node, dict):
            raise _ComfyFailure(
                "COMFYUI_WORKFLOW_INVALID",
                f"Node '{nid}' trong workflow '{path}' phải là object.",
                details={"workflowPath": str(path), "nodeId": nid},
            )
        inputs = node.get("inputs")
        if inputs is None:
            inputs = {}
        if not isinstance(inputs, dict):
            raise _ComfyFailure(
                "COMFYUI_WORKFLOW_INVALID",
                f"Node '{nid}' thiếu object 'inputs' hợp lệ.",
                details={"workflowPath": str(path), "nodeId": nid},
            )
        node_copy = copy.deepcopy(node)
        node_copy["inputs"] = copy.deepcopy(inputs)
        workflow[nid] = node_copy
    if not workflow:
        raise _ComfyFailure(
            "COMFYUI_WORKFLOW_INVALID",
            f"Workflow '{path}' rỗng sau khi lọc metadata.",
            details={"workflowPath": str(path)},
        )
    return {
        "workflow": workflow,
        "mapping": dict(mapping_raw) if isinstance(mapping_raw, dict) else {},
        "outputs": dict(outputs_raw) if isinstance(outputs_raw, dict) else {},
        "prompt_extra": (
            dict(prompt_extra) if isinstance(prompt_extra, dict) else {}
        ),
        "sha256": _sha256_bytes(raw_bytes),
        "path": str(path),
    }


def _normalize_comfy_bindings(
    field: str, spec: Any
) -> List[Tuple[str, str, Any]]:
    bindings: List[Tuple[str, str, Any]] = []
    if spec is None:
        return bindings
    if isinstance(spec, str):
        text = spec.strip()
        if "." not in text:
            raise _ComfyFailure(
                "COMFYUI_WORKFLOW_INVALID",
                f"Mapping '{field}' dạng chuỗi phải là '<node_id>.<input_key>' (nhận {spec!r}).",
                details={"field": field, "mapping": spec},
            )
        node_id, input_key = text.split(".", 1)
        bindings.append((node_id.strip(), input_key.strip(), None))
        return bindings
    if isinstance(spec, dict):
        if (
            isinstance(spec.get("bindings"), list)
            and not any(k in spec for k in ("node_id", "nodeId", "node"))
        ):
            default = spec.get("default", spec.get("value"))
            for item in spec["bindings"]:
                for node_id, input_key, item_default in _normalize_comfy_bindings(
                    field, item
                ):
                    bindings.append(
                        (
                            node_id,
                            input_key,
                            item_default if item_default is not None else default,
                        )
                    )
            return bindings
        node_id = spec.get("node_id") or spec.get("nodeId") or spec.get("node")
        input_key = (
            spec.get("input")
            or spec.get("input_key")
            or spec.get("inputKey")
            or spec.get("key")
            or spec.get("field")
        )
        if node_id is None or input_key is None:
            raise _ComfyFailure(
                "COMFYUI_WORKFLOW_INVALID",
                f"Mapping '{field}' thiếu node_id/input.",
                details={"field": field, "mapping": spec},
            )
        default = spec.get("default", spec.get("value"))
        bindings.append((str(node_id), str(input_key), default))
        return bindings
    if isinstance(spec, (list, tuple)):
        for item in spec:
            bindings.extend(_normalize_comfy_bindings(field, item))
        return bindings
    raise _ComfyFailure(
        "COMFYUI_WORKFLOW_INVALID",
        f"Mapping '{field}' không hợp lệ (kiểu {type(spec).__name__}).",
        details={"field": field},
    )


def _auto_detect_comfy_mapping(workflow: Mapping[str, Any]) -> Dict[str, Any]:
    """Best-effort mapping for raw ComfyUI API-format JSON exports without metadata."""
    auto: Dict[str, Any] = {}
    text_candidates: List[Tuple[str, str, str, bool]] = []
    width_binding = height_binding = seed_binding = prefix_binding = None
    for node_id, node in workflow.items():
        if not isinstance(node, Mapping):
            continue
        inputs = node.get("inputs") if isinstance(node.get("inputs"), Mapping) else {}
        cls_name = str(node.get("class_type") or "")
        meta = node.get("_meta") if isinstance(node.get("_meta"), Mapping) else {}
        label = f"{cls_name} {meta.get('title') or ''}".lower()
        for key in ("text", "prompt"):
            if isinstance(inputs.get(key), str):
                text_candidates.append(
                    (str(node_id), key, str(inputs[key]), "negative" in label)
                )
                break
        if width_binding is None and "width" in inputs:
            width_binding = {"node_id": str(node_id), "input": "width"}
        if height_binding is None and "height" in inputs:
            height_binding = {"node_id": str(node_id), "input": "height"}
        if seed_binding is None:
            for key in ("seed", "noise_seed"):
                if key in inputs:
                    seed_binding = {"node_id": str(node_id), "input": key}
                    break
        if prefix_binding is None and "filename_prefix" in inputs:
            prefix_binding = {"node_id": str(node_id), "input": "filename_prefix"}
    positive = next((item for item in text_candidates if not item[3]), None)
    if positive is None and text_candidates:
        positive = text_candidates[0]
    negative = next(
        (
            item
            for item in text_candidates
            if item[3]
            and (positive is None or (item[0], item[1]) != positive[:2])
        ),
        None,
    )
    if negative is None and positive is not None:
        for item in text_candidates:
            if (item[0], item[1]) != positive[:2]:
                negative = item
                break
    if positive is not None:
        auto["prompt"] = {"node_id": positive[0], "input": positive[1]}
    if negative is not None and (
        positive is None or (negative[0], negative[1]) != positive[:2]
    ):
        auto["negative_prompt"] = {"node_id": negative[0], "input": negative[1]}
    if width_binding:
        auto["width"] = width_binding
    if height_binding:
        auto["height"] = height_binding
    if seed_binding:
        auto["seed"] = seed_binding
    if prefix_binding:
        auto["filename_prefix"] = prefix_binding
    return auto


def _effective_comfy_mapping(
    explicit: Mapping[str, Any], workflow: Mapping[str, Any]
) -> Dict[str, Any]:
    merged = dict(explicit or {})
    for field, spec in _auto_detect_comfy_mapping(workflow).items():
        merged.setdefault(field, spec)
    return merged


def _camel_case_field(field: str) -> str:
    return re.sub(
        r"_([a-zA-Z0-9])", lambda match: match.group(1).upper(), field
    )


def _metadata_lookup(metadata: Mapping[str, Any], field: str) -> Any:
    candidates = [field]
    camel = _camel_case_field(field)
    if camel not in candidates:
        candidates.append(camel)
    params = metadata.get("params")
    workflow_params = metadata.get("workflow_params")
    containers: List[Mapping[str, Any]] = [metadata]
    if isinstance(params, Mapping):
        containers.append(params)
    if isinstance(workflow_params, Mapping):
        containers.append(workflow_params)
    for container in containers:
        for key in candidates:
            if key in container and container[key] is not None:
                return container[key]
    return None


def _coerce_comfy_value(field: str, value: Any, existing: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    if isinstance(existing, bool):
        if isinstance(value, str):
            return value.strip().lower() in _COMFY_TRUTHY
        return bool(value)
    if isinstance(existing, int):
        try:
            return int(value)
        except (TypeError, ValueError):
            pass
    if isinstance(existing, float):
        try:
            return float(value)
        except (TypeError, ValueError):
            pass
    if field in ("width", "height", "seed", "steps", "batch_size"):
        try:
            return int(value)
        except (TypeError, ValueError):
            return value
    if field in ("cfg", "denoise"):
        try:
            return float(value)
        except (TypeError, ValueError):
            return value
    return value


def _patch_comfy_workflow(
    workflow: Mapping[str, Any],
    mapping: Mapping[str, Any],
    request: AssetRequest,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    patched: Dict[str, Any] = copy.deepcopy(dict(workflow))
    metadata = request.metadata if isinstance(request.metadata, Mapping) else {}
    applied: Dict[str, Any] = {}
    safe_id = (
        re.sub(r"[^A-Za-z0-9_.-]+", "_", request.asset_id).strip("._") or "asset"
    )
    derived_seed = int(request.cache_key[:8], 16) % (2 ** 32)
    for field, spec in mapping.items():
        bindings = _normalize_comfy_bindings(field, spec)
        if not bindings:
            continue
        resolved: Any = None
        if field == "prompt":
            resolved = request.prompt if request.prompt else _metadata_lookup(metadata, "prompt")
        elif field in ("width", "height"):
            resolved = getattr(request, field)
            if resolved is None:
                resolved = _metadata_lookup(metadata, field)
        elif field == "seed":
            resolved = _metadata_lookup(metadata, "seed")
            if resolved is None:
                resolved = _metadata_lookup(metadata, "noise_seed")
            if resolved is None:
                resolved = derived_seed
        elif field == "filename_prefix":
            resolved = _metadata_lookup(metadata, "filename_prefix")
            if resolved is None or str(resolved).strip() == "":
                resolved = f"v7_{request.asset_type}_{safe_id}"
            resolved = (
                re.sub(r"[^A-Za-z0-9_.-]+", "_", str(resolved).strip())
                or f"v7_{request.asset_type}_{safe_id}"
            )
        elif field == "depth_filename_prefix":
            resolved = _metadata_lookup(metadata, "depth_filename_prefix")
            if resolved is None or str(resolved).strip() == "":
                base_prefix = applied.get("filename_prefix") or (
                    f"v7_{request.asset_type}_{safe_id}"
                )
                resolved = f"{base_prefix}_depth"
            resolved = re.sub(
                r"[^A-Za-z0-9_.-]+", "_", str(resolved).strip()
            ) or f"v7_{request.asset_type}_{safe_id}_depth"
        else:
            resolved = _metadata_lookup(metadata, field)
        if resolved is None:
            for _node_id, _input_key, default in bindings:
                if default is not None:
                    resolved = default
                    break
        if resolved is None:
            continue
        for node_id, input_key, _default in bindings:
            node = patched.get(node_id)
            if not isinstance(node, dict):
                raise _ComfyFailure(
                    "COMFYUI_WORKFLOW_INVALID",
                    f"Mapping '{field}' trỏ tới node '{node_id}' không tồn tại trong workflow.",
                    details={"field": field, "node_id": node_id},
                )
            inputs = node.get("inputs")
            if not isinstance(inputs, dict):
                raise _ComfyFailure(
                    "COMFYUI_WORKFLOW_INVALID",
                    f"Node '{node_id}' của mapping '{field}' thiếu inputs.",
                    details={"field": field, "node_id": node_id},
                )
            if input_key not in inputs:
                raise _ComfyFailure(
                    "COMFYUI_WORKFLOW_INVALID",
                    f"Mapping '{field}' trỏ tới input '{input_key}' không có trong node '{node_id}'.",
                    details={
                        "field": field,
                        "node_id": node_id,
                        "input_key": input_key,
                    },
                )
            coerced = _coerce_comfy_value(field, resolved, inputs.get(input_key))
            inputs[input_key] = coerced
            applied[field] = coerced
    return patched, applied


def _sanitize_local_filename(raw_name: Any, fallback: str) -> str:
    text = str(raw_name or "").replace("\\", "/").split("/")[-1]
    text = re.sub(r"[\x00-\x1f\x7f]", "", text).strip().strip(".")
    if not text or text in (".", ".."):
        text = fallback
    if ".." in text:
        text = text.replace("..", "_")
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", text)
    if not text or text in (".", ".."):
        text = fallback
    if len(text) > 140:
        stem = Path(text).stem[:100]
        suffix = Path(text).suffix[:16]
        text = f"{stem}{suffix}"
    return text


def _download_filename(descriptor: Mapping[str, Any], fallback_base: str, expected_ext: str) -> str:
    raw = descriptor.get("filename")
    if not raw:
        raw_url = (
            descriptor.get("url")
            or descriptor.get("download_url")
            or descriptor.get("downloadUrl")
        )
        if raw_url:
            raw = Path(urllib.parse.urlparse(str(raw_url)).path).name
    fallback = (
        fallback_base
        if fallback_base.lower().endswith(expected_ext)
        else f"{fallback_base}{expected_ext}"
    )
    name = _sanitize_local_filename(raw, fallback)
    if not Path(name).suffix:
        name = f"{name}{expected_ext}"
    return name


def _validate_view_components(filename: str, subfolder: str) -> None:
    if (
        not filename
        or filename.startswith("/")
        or "\\" in filename
        or "/" in filename
        or any(part in ("..", ".") for part in filename.split("/"))
    ):
        raise _ComfyFailure(
            "COMFYUI_OUTPUT_PATH_INVALID",
            f"Tên file output ComfyUI không an toàn: {filename!r}",
            details={"filename": filename},
        )
    if subfolder:
        if (
            subfolder.startswith("/")
            or "\\" in subfolder
            or any(part == ".." for part in subfolder.split("/"))
        ):
            raise _ComfyFailure(
                "COMFYUI_OUTPUT_PATH_INVALID",
                f"Subfolder output ComfyUI không an toàn: {subfolder!r}",
                details={"subfolder": subfolder},
            )


def _collect_comfy_output_files(outputs: Any) -> Dict[str, List[Dict[str, Any]]]:
    files: Dict[str, List[Dict[str, Any]]] = {}
    if not isinstance(outputs, Mapping):
        return files

    def add_file(node_id: str, output_key: str, item: Any) -> None:
        if isinstance(item, str) and item.strip():
            files.setdefault(node_id, []).append(
                {"filename": item.strip(), "output_key": output_key}
            )
            return
        if not isinstance(item, Mapping):
            return
        if any(
            key in item for key in ("filename", "url", "download_url", "downloadUrl")
        ):
            descriptor = dict(item)
            descriptor["output_key"] = output_key
            files.setdefault(node_id, []).append(descriptor)
            return
        for sub_key, sub_value in item.items():
            if isinstance(sub_value, list):
                for sub_item in sub_value:
                    add_file(node_id, str(sub_key), sub_item)

    for node_id, node_out in outputs.items():
        nid = str(node_id)
        if not isinstance(node_out, Mapping):
            continue
        for out_key, value in node_out.items():
            okey = str(out_key)
            if isinstance(value, list):
                for item in value:
                    add_file(nid, okey, item)
            elif isinstance(value, (Mapping, str)):
                add_file(nid, okey, value)
    return files


def _select_comfy_output(
    files_by_node: Mapping[str, List[Dict[str, Any]]],
    spec: Any,
    asset_type: str,
    *,
    depth: bool = False,
    required: bool = True,
) -> Optional[Tuple[str, Dict[str, Any]]]:
    expected_ext = ".glb" if asset_type == "hero_glb" else ".png"
    flat: List[Tuple[str, Dict[str, Any]]] = [
        (nid, descriptor)
        for nid, descriptors in files_by_node.items()
        for descriptor in descriptors
    ]

    def display(descriptor: Mapping[str, Any]) -> str:
        return str(
            descriptor.get("filename")
            or descriptor.get("url")
            or descriptor.get("download_url")
            or descriptor.get("downloadUrl")
            or ""
        )

    if depth and not spec:
        candidates = [
            item
            for item in flat
            if "depth" in display(item[1]).lower()
            or "depth" in str(item[1].get("output_key") or "").lower()
            or "depth" in item[0].lower()
        ]
        return candidates[0] if candidates else None

    if not spec:
        candidates = [
            item
            for item in flat
            if display(item[1]).lower().split("?")[0].endswith(expected_ext)
        ]
        if not candidates and not depth:
            candidates = flat
        if candidates:
            return candidates[0]
        if not required:
            return None
        raise _ComfyFailure(
            "COMFYUI_OUTPUT_MISSING",
            f"Workflow không trả file output hợp lệ cho '{asset_type}'.",
            details={
                "assetType": asset_type,
                "availableFiles": [display(item[1]) for item in flat][:20],
            },
        )

    if not isinstance(spec, Mapping):
        spec = {}
    node_ref = spec.get("node_id") or spec.get("nodeId") or spec.get("node")
    out_ref = spec.get("output_key") or spec.get("outputKey") or spec.get("output")
    fname_ref = (
        spec.get("filename")
        or spec.get("filename_contains")
        or spec.get("filenameContains")
    )
    node_ref_s = None if node_ref is None else str(node_ref)
    out_ref_s = None if out_ref is None else str(out_ref)
    fname_ref_s = None if fname_ref is None else str(fname_ref).lower()

    def filter_items(
        use_out: bool = True, use_name: bool = True, use_ext: bool = False
    ) -> List[Tuple[str, Dict[str, Any]]]:
        matched: List[Tuple[str, Dict[str, Any]]] = []
        for nid, descriptor in flat:
            if node_ref_s is not None and str(nid) != node_ref_s:
                continue
            if use_out and out_ref_s is not None and str(descriptor.get("output_key") or "") != out_ref_s:
                continue
            if use_name and fname_ref_s is not None and fname_ref_s not in display(descriptor).lower():
                continue
            if use_ext and not display(descriptor).lower().split("?")[0].endswith(expected_ext):
                continue
            matched.append((nid, descriptor))
        return matched

    for kwargs in (
        {"use_out": True, "use_name": True},
        {"use_out": False, "use_name": True},
        {"use_out": False, "use_name": False, "use_ext": True},
        {"use_out": False, "use_name": False},
    ):
        matched = filter_items(**kwargs)
        if matched:
            return matched[0]
    if not required:
        return None
    raise _ComfyFailure(
        "COMFYUI_OUTPUT_MISSING",
        f"Không tìm thấy output khớp mapping cho '{asset_type}'"
        f"{' (depth map)' if depth else ''}.",
        details={
            "assetType": asset_type,
            "outputSpec": dict(spec) if isinstance(spec, Mapping) else spec,
            "availableFiles": [display(item[1]) for item in flat][:20],
        },
    )


def _first_comfy_output_spec(outputs_meta: Any, keys: Sequence[str]) -> Any:
    if not isinstance(outputs_meta, Mapping):
        return None
    for key in keys:
        value = outputs_meta.get(key)
        if value:
            return value
    return None


class ComfyAssetProvider(AssetProvider):
    """
    Phase 3B ComfyUI HTTP client (stdlib `urllib` only).

    Flow: load API-format workflow JSON + explicit mapping -> patch request params
    -> POST `/prompt` -> poll `/history/{prompt_id}` -> download outputs from `/view`
    or response URL -> validate via `validate_asset_artifact` -> return ready result
    (AssetService then persists it into AssetCache with provenance metadata).
    Failures always return `missing` + structured warning; no fake fallback asset.
    """

    provider_id = "comfyui"

    def __init__(self, config: Optional[ComfyAssetProviderConfig] = None) -> None:
        self.config = config or ComfyAssetProviderConfig.from_env()
        super().__init__(
            workflow_or_model=None,
            license_note=self.config.license_note,
        )
        self._local_opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({})
        )
        self._default_opener = urllib.request.build_opener()

    @property
    def is_configured(self) -> bool:
        return bool(self.config.is_configured)

    def _missing_result(
        self,
        request: AssetRequest,
        code: str,
        message: str,
        *,
        workflow: Optional[str],
        details: Optional[Dict[str, Any]] = None,
    ) -> AssetResult:
        warning = build_asset_warning(
            code,
            message,
            asset_id=request.asset_id,
            asset_type=request.asset_type,
            provider=self.provider_id,
            workflow_or_model=workflow,
            license_note=self.config.license_note,
            details=details,
        )
        return AssetResult(
            asset_id=request.asset_id,
            asset_type=request.asset_type,
            status=ASSET_STATUS_MISSING,
            provider=self.provider_id,
            workflow_or_model=workflow,
            license_note=self.config.license_note,
            tags=list(request.tags),
            warning=warning,
            warnings=[warning],
            metadata={
                "request": request.to_dict(),
                "config": self.config.public_dict(),
                "provider": self.provider_id,
                "workflow_or_model": workflow,
                "license_note": self.config.license_note,
                **({"details": details} if details else {}),
            },
        )

    def generate(self, request: AssetRequest, output_dir: Path) -> AssetResult:
        workflow_name = _comfy_workflow_display_name(self.config, request.asset_type)
        if not self.config.enabled:
            return self._missing_result(
                request,
                "ASSET_PROVIDER_DISABLED",
                "ComfyAssetProvider chưa được bật (ASSET_PROVIDER != comfyui).",
                workflow=workflow_name,
            )
        if self.config.offline:
            return self._missing_result(
                request,
                "ASSET_PROVIDER_OFFLINE",
                "COMFYUI_OFFLINE đang bật; chặn mọi network call và không tạo asset giả.",
                workflow=workflow_name,
            )
        if not self.config.base_url:
            return self._missing_result(
                request,
                "ASSET_PROVIDER_NOT_CONFIGURED",
                "ComfyAssetProvider thiếu COMFYUI_BASE_URL/V7_COMFYUI_BASE_URL.",
                workflow=workflow_name,
            )
        try:
            return self._generate_online(request, Path(output_dir), workflow_name)
        except _ComfyFailure as exc:
            workflow = workflow_name
            if isinstance(exc.details, Mapping) and exc.details.get("workflow"):
                workflow = str(exc.details.get("workflow"))
            return self._missing_result(
                request,
                exc.code,
                exc.message,
                workflow=workflow,
                details=exc.details,
            )
        except Exception as exc:
            return self._missing_result(
                request,
                "COMFYUI_ERROR",
                f"ComfyAssetProvider lỗi không mong đợi: {type(exc).__name__}: {exc}",
                workflow=workflow_name,
                details={"errorType": type(exc).__name__},
            )

    # -- HTTP helpers -----------------------------------------------------

    @staticmethod
    def _validate_http_url(url: str) -> None:
        parsed = urllib.parse.urlparse(str(url))
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise _ComfyFailure(
                "COMFYUI_URL_INVALID",
                f"URL ComfyUI không hợp lệ (chỉ hỗ trợ http/https): {url!r}",
                details={"url": str(url)},
            )

    def _opener_for(self, url: str) -> urllib.request.OpenerDirector:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        if host in ("127.0.0.1", "localhost", "::1"):
            return self._local_opener
        return self._default_opener

    def _request_headers(
        self, url: str, *, accept: str, content_type: Optional[str] = None
    ) -> Dict[str, str]:
        headers: Dict[str, str] = {
            "Accept": accept,
            "User-Agent": "ytbshorts-v7-comfy-provider/1.0",
        }
        if content_type:
            headers["Content-Type"] = content_type
        if self.config.api_key:
            base = urllib.parse.urlparse(self.config.base_url)
            target = urllib.parse.urlparse(url)
            if target.netloc.lower() == base.netloc.lower():
                headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def _remaining(self, deadline: float) -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _ComfyFailure(
                "COMFYUI_TIMEOUT",
                f"ComfyUI vượt quá timeout {self.config.timeout_sec}s.",
                details={"timeoutSec": self.config.timeout_sec},
            )
        return remaining

    def _retry_sleep(self, attempt: int, deadline: float) -> bool:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(0.05 * (attempt + 1), remaining))
        return time.monotonic() < deadline

    def _http_json(
        self,
        method: str,
        url: str,
        *,
        payload: Optional[Mapping[str, Any]] = None,
        deadline: float,
    ) -> Any:
        self._validate_http_url(url)
        body_bytes = (
            json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if payload is not None
            else None
        )
        retries = max(0, int(self.config.max_retries))
        last_reason = ""
        for attempt in range(retries + 1):
            remaining = self._remaining(deadline)
            timeout = max(0.05, min(self.config.timeout_sec, remaining))
            headers = self._request_headers(
                url,
                accept="application/json, */*",
                content_type="application/json" if body_bytes is not None else None,
            )
            request = urllib.request.Request(
                url, data=body_bytes, headers=headers, method=method
            )
            try:
                with self._opener_for(url).open(request, timeout=timeout) as response:
                    header_length = response.headers.get("Content-Length")
                    if (
                        header_length
                        and header_length.isdigit()
                        and int(header_length) > _COMFY_JSON_MAX_BYTES
                    ):
                        raise _ComfyFailure(
                            "COMFYUI_RESPONSE_TOO_LARGE",
                            "Response JSON ComfyUI vượt quá giới hạn an toàn.",
                            details={"url": url},
                        )
                    chunks: List[bytes] = []
                    total = 0
                    while True:
                        chunk = response.read(65536)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > _COMFY_JSON_MAX_BYTES:
                            raise _ComfyFailure(
                                "COMFYUI_RESPONSE_TOO_LARGE",
                                "Response JSON ComfyUI vượt quá giới hạn an toàn.",
                                details={"url": url},
                            )
                        chunks.append(chunk)
                    raw_text = b"".join(chunks).decode("utf-8", errors="replace").strip()
                    if not raw_text:
                        return {}
                    return json.loads(raw_text)
            except _ComfyFailure:
                raise
            except urllib.error.HTTPError as exc:
                try:
                    body_text = exc.read(2048).decode("utf-8", errors="replace")
                except Exception:
                    body_text = ""
                status = int(exc.code)
                last_reason = f"HTTP {status}"
                if status in (408, 425, 429, 500, 502, 503, 504) and attempt < retries:
                    if self._retry_sleep(attempt, deadline):
                        continue
                code = (
                    "COMFYUI_AUTH_ERROR"
                    if status in (401, 403)
                    else "COMFYUI_HTTP_ERROR"
                )
                raise _ComfyFailure(
                    code,
                    f"ComfyUI trả HTTP {status} tại {urllib.parse.urlparse(url).path}: {body_text[:240]}",
                    details={
                        "status": status,
                        "url": url,
                        "endpoint": urllib.parse.urlparse(url).path,
                        "bodyPreview": body_text[:240],
                    },
                ) from exc
            except (socket.timeout, TimeoutError) as exc:
                last_reason = "timeout"
                if time.monotonic() < deadline and attempt < retries:
                    if self._retry_sleep(attempt, deadline):
                        continue
                raise _ComfyFailure(
                    "COMFYUI_TIMEOUT",
                    f"ComfyUI không phản hồi trong {self.config.timeout_sec}s tại "
                    f"{urllib.parse.urlparse(url).path}.",
                    details={
                        "timeoutSec": self.config.timeout_sec,
                        "url": url,
                        "reason": "timeout",
                    },
                ) from exc
            except urllib.error.URLError as exc:
                reason = exc.reason
                if isinstance(reason, (socket.timeout, TimeoutError)):
                    last_reason = "timeout"
                    if time.monotonic() < deadline and attempt < retries:
                        if self._retry_sleep(attempt, deadline):
                            continue
                    raise _ComfyFailure(
                        "COMFYUI_TIMEOUT",
                        f"ComfyUI timeout trong {self.config.timeout_sec}s tại "
                        f"{urllib.parse.urlparse(url).path}.",
                        details={
                            "timeoutSec": self.config.timeout_sec,
                            "url": url,
                            "reason": "timeout",
                        },
                    ) from exc
                last_reason = str(reason)
                if attempt < retries and self._retry_sleep(attempt, deadline):
                    continue
                raise _ComfyFailure(
                    "COMFYUI_UNREACHABLE",
                    f"Không kết nối được ComfyUI tại {self.config.base_url}: {reason}",
                    details={"url": url, "reason": str(reason)},
                ) from exc
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise _ComfyFailure(
                    "COMFYUI_RESPONSE_INVALID",
                    f"ComfyUI trả response không phải JSON hợp lệ tại "
                    f"{urllib.parse.urlparse(url).path}: {exc}",
                    details={"url": url},
                ) from exc
            except OSError as exc:
                last_reason = str(exc)
                if attempt < retries and self._retry_sleep(attempt, deadline):
                    continue
                raise _ComfyFailure(
                    "COMFYUI_UNREACHABLE",
                    f"Lỗi kết nối ComfyUI tại {self.config.base_url}: {exc}",
                    details={"url": url, "reason": str(exc)},
                ) from exc
        raise _ComfyFailure(
            "COMFYUI_UNREACHABLE",
            f"Không kết nối được ComfyUI tại {self.config.base_url}: {last_reason}",
            details={"url": url, "reason": last_reason},
        )

    def _download_to_file(self, url: str, dest: Path, deadline: float) -> Path:
        self._validate_http_url(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        retries = max(0, int(self.config.max_retries))
        last_reason = ""
        for attempt in range(retries + 1):
            remaining = self._remaining(deadline)
            timeout = max(0.05, min(self.config.timeout_sec, remaining))
            request = urllib.request.Request(
                url,
                headers=self._request_headers(url, accept="*/*"),
                method="GET",
            )
            try:
                try:
                    if part.exists():
                        part.unlink()
                except OSError:
                    pass
                with self._opener_for(url).open(request, timeout=timeout) as response:
                    header_length = response.headers.get("Content-Length")
                    if (
                        header_length
                        and header_length.isdigit()
                        and int(header_length) > self.config.max_download_bytes
                    ):
                        raise _ComfyFailure(
                            "COMFYUI_DOWNLOAD_TOO_LARGE",
                            f"Output ComfyUI vượt quá giới hạn tải "
                            f"{self.config.max_download_bytes} bytes.",
                            details={
                                "url": url,
                                "contentLength": int(header_length),
                                "maxDownloadBytes": self.config.max_download_bytes,
                            },
                        )
                    total = 0
                    with part.open("wb") as handle:
                        while True:
                            chunk = response.read(65536)
                            if not chunk:
                                break
                            total += len(chunk)
                            if total > self.config.max_download_bytes:
                                raise _ComfyFailure(
                                    "COMFYUI_DOWNLOAD_TOO_LARGE",
                                    f"Output ComfyUI vượt quá giới hạn tải "
                                    f"{self.config.max_download_bytes} bytes.",
                                    details={
                                        "url": url,
                                        "maxDownloadBytes": self.config.max_download_bytes,
                                    },
                                )
                            handle.write(chunk)
                os.replace(part, dest)
                return dest
            except _ComfyFailure:
                try:
                    if part.exists():
                        part.unlink()
                except OSError:
                    pass
                raise
            except urllib.error.HTTPError as exc:
                try:
                    if part.exists():
                        part.unlink()
                except OSError:
                    pass
                status = int(exc.code)
                last_reason = f"HTTP {status}"
                if status in (408, 425, 429, 500, 502, 503, 504) and attempt < retries:
                    if self._retry_sleep(attempt, deadline):
                        continue
                raise _ComfyFailure(
                    "COMFYUI_HTTP_ERROR",
                    f"Tải output ComfyUI thất bại (HTTP {status}) tại {url}.",
                    details={"status": status, "url": url},
                ) from exc
            except (socket.timeout, TimeoutError) as exc:
                try:
                    if part.exists():
                        part.unlink()
                except OSError:
                    pass
                last_reason = "timeout"
                if time.monotonic() < deadline and attempt < retries:
                    if self._retry_sleep(attempt, deadline):
                        continue
                raise _ComfyFailure(
                    "COMFYUI_TIMEOUT",
                    f"Tải output ComfyUI timeout sau {self.config.timeout_sec}s.",
                    details={"url": url, "timeoutSec": self.config.timeout_sec},
                ) from exc
            except urllib.error.URLError as exc:
                try:
                    if part.exists():
                        part.unlink()
                except OSError:
                    pass
                reason = exc.reason
                if isinstance(reason, (socket.timeout, TimeoutError)):
                    last_reason = "timeout"
                    if time.monotonic() < deadline and attempt < retries:
                        if self._retry_sleep(attempt, deadline):
                            continue
                    raise _ComfyFailure(
                        "COMFYUI_TIMEOUT",
                        f"Tải output ComfyUI timeout sau {self.config.timeout_sec}s.",
                        details={"url": url, "timeoutSec": self.config.timeout_sec},
                    ) from exc
                last_reason = str(reason)
                if attempt < retries and self._retry_sleep(attempt, deadline):
                    continue
                raise _ComfyFailure(
                    "COMFYUI_UNREACHABLE",
                    f"Không tải được output ComfyUI: {reason}",
                    details={"url": url, "reason": str(reason)},
                ) from exc
            except OSError as exc:
                try:
                    if part.exists():
                        part.unlink()
                except OSError:
                    pass
                last_reason = str(exc)
                if attempt < retries and self._retry_sleep(attempt, deadline):
                    continue
                raise _ComfyFailure(
                    "COMFYUI_UNREACHABLE",
                    f"Lỗi tải output ComfyUI: {exc}",
                    details={"url": url, "reason": str(exc)},
                ) from exc
        raise _ComfyFailure(
            "COMFYUI_UNREACHABLE",
            f"Không tải được output ComfyUI: {last_reason}",
            details={"url": url, "reason": last_reason},
        )

    # -- ComfyUI API flow -------------------------------------------------

    def _build_output_url(self, base_url: str, descriptor: Mapping[str, Any]) -> str:
        raw_url = (
            descriptor.get("url")
            or descriptor.get("download_url")
            or descriptor.get("downloadUrl")
        )
        base = base_url.rstrip("/")
        if raw_url:
            raw = str(raw_url).strip()
            if not raw:
                raise _ComfyFailure(
                    "COMFYUI_OUTPUT_MISSING",
                    "Output ComfyUI có URL rỗng.",
                    details={"descriptor": dict(descriptor)},
                )
            if raw.startswith("/"):
                candidate = base + raw
            elif re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw):
                candidate = raw
            else:
                candidate = f"{base}/{raw.lstrip('/')}"
            self._validate_http_url(candidate)
            return candidate
        filename = str(descriptor.get("filename") or "").strip()
        if not filename:
            raise _ComfyFailure(
                "COMFYUI_OUTPUT_MISSING",
                "Output ComfyUI thiếu filename và URL.",
                details={"descriptor": dict(descriptor)},
            )
        subfolder = str(descriptor.get("subfolder") or "").strip()
        _validate_view_components(filename, subfolder)
        params = {
            "filename": filename,
            "type": str(descriptor.get("type") or "output"),
        }
        if subfolder:
            params["subfolder"] = subfolder
        return f"{base}/view?{urllib.parse.urlencode(params)}"

    def _poll_history(
        self, base_url: str, prompt_id: str, deadline: float
    ) -> Dict[str, Any]:
        history_url = f"{base_url}/history/{urllib.parse.quote(prompt_id, safe='')}"
        while True:
            data = self._http_json("GET", history_url, deadline=deadline)
            entry: Optional[Mapping[str, Any]] = None
            if isinstance(data, Mapping):
                candidate = data.get(prompt_id)
                if isinstance(candidate, Mapping):
                    entry = candidate
                elif "outputs" in data or "status" in data:
                    entry = data
            if isinstance(entry, Mapping):
                status = (
                    entry.get("status")
                    if isinstance(entry.get("status"), Mapping)
                    else {}
                )
                status_str = str(status.get("status_str") or "").lower()
                status_messages = status.get("messages")
                if status_str in ("error", "failed") or status.get("completed") is False and status_str == "error":
                    preview = json.dumps(
                        status_messages if status_messages is not None else status,
                        ensure_ascii=False,
                    )[:600]
                    raise _ComfyFailure(
                        "COMFYUI_PROMPT_FAILED",
                        f"ComfyUI workflow lỗi khi thực thi (status={status_str or 'error'}): {preview}",
                        details={
                            "promptId": prompt_id,
                            "status": status_str or "error",
                            "messagesPreview": preview,
                        },
                    )
                outputs = entry.get("outputs")
                if isinstance(outputs, Mapping) and outputs:
                    return dict(outputs)
                if status.get("completed") is True:
                    raise _ComfyFailure(
                        "COMFYUI_OUTPUT_MISSING",
                        "ComfyUI báo workflow completed nhưng không có outputs.",
                        details={"promptId": prompt_id},
                    )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _ComfyFailure(
                    "COMFYUI_TIMEOUT",
                    f"Chờ ComfyUI history quá {self.config.timeout_sec}s.",
                    details={"promptId": prompt_id, "timeoutSec": self.config.timeout_sec},
                )
            time.sleep(min(self.config.poll_interval_sec, remaining))

    def _generate_online(
        self, request: AssetRequest, output_dir: Path, workflow_name: str
    ) -> AssetResult:
        base_url = self.config.base_url.strip().rstrip("/")
        self._validate_http_url(f"{base_url}/prompt")
        workflow_path, resolved_name = _resolve_comfy_workflow_path(
            self.config, request.asset_type
        )
        workflow_name = resolved_name
        bundle = _load_comfy_workflow_bundle(workflow_path, request.asset_type)
        mapping = _effective_comfy_mapping(bundle["mapping"], bundle["workflow"])
        patched_workflow, applied = _patch_comfy_workflow(
            bundle["workflow"], mapping, request
        )
        deadline = time.monotonic() + self.config.timeout_sec
        client_id = f"ytbshorts-v7-{uuid.uuid4().hex[:16]}"
        submit_payload: Dict[str, Any] = dict(bundle.get("prompt_extra") or {})
        submit_payload["prompt"] = patched_workflow
        submit_payload["client_id"] = client_id
        submit_response = self._http_json(
            "POST", f"{base_url}/prompt", payload=submit_payload, deadline=deadline
        )
        if not isinstance(submit_response, Mapping):
            raise _ComfyFailure(
                "COMFYUI_RESPONSE_INVALID",
                "ComfyUI /prompt trả response không phải object.",
                details={"workflow": workflow_name},
            )
        node_errors = submit_response.get("node_errors")
        if node_errors:
            preview = json.dumps(node_errors, ensure_ascii=False)[:600]
            raise _ComfyFailure(
                "COMFYUI_PROMPT_FAILED",
                f"ComfyUI từ chối workflow (node_errors): {preview}",
                details={"workflow": workflow_name, "nodeErrorsPreview": preview},
            )
        prompt_id = submit_response.get("prompt_id") or submit_response.get("promptId")
        if not prompt_id:
            preview = json.dumps(dict(submit_response), ensure_ascii=False)[:400]
            raise _ComfyFailure(
                "COMFYUI_PROMPT_FAILED",
                f"ComfyUI /prompt không trả prompt_id: {preview}",
                details={"workflow": workflow_name},
            )
        prompt_id = str(prompt_id)
        outputs = self._poll_history(base_url, prompt_id, deadline)
        files_by_node = _collect_comfy_output_files(outputs)
        outputs_meta = bundle.get("outputs") or {}
        artifact_spec = _first_comfy_output_spec(
            outputs_meta, ("artifact", "primary", "output", request.asset_type)
        )
        depth_spec = _first_comfy_output_spec(
            outputs_meta, ("depth", "depth_map", "depthMap")
        )
        selected_artifact = _select_comfy_output(
            files_by_node,
            artifact_spec,
            request.asset_type,
            depth=False,
            required=True,
        )
        assert selected_artifact is not None
        _artifact_node, artifact_desc = selected_artifact
        expected_ext = ".glb" if request.asset_type == "hero_glb" else ".png"
        fallback_name = (
            request.asset_id
            if request.asset_id.lower().endswith(expected_ext)
            else f"{request.asset_id}{expected_ext}"
        )
        artifact_name = _download_filename(
            artifact_desc, fallback_name, expected_ext
        )
        output_dir.mkdir(parents=True, exist_ok=True)
        artifact_path = output_dir / artifact_name
        artifact_url = self._build_output_url(base_url, artifact_desc)
        self._download_to_file(artifact_url, artifact_path, deadline)

        depth_path: Optional[Path] = None
        depth_validation_error: Optional[str] = None
        if request.asset_type == "bg_plate":
            selected_depth = _select_comfy_output(
                files_by_node,
                depth_spec,
                request.asset_type,
                depth=True,
                required=False,
            )
            if selected_depth is not None:
                _depth_node, depth_desc = selected_depth
                depth_name = _download_filename(
                    depth_desc, f"{request.asset_id}_depth", ".png"
                )
                if depth_name == artifact_name:
                    depth_name = (
                        f"{Path(artifact_name).stem}_depth{Path(artifact_name).suffix}"
                    )
                depth_candidate = output_dir / depth_name
                depth_url = self._build_output_url(base_url, depth_desc)
                try:
                    self._download_to_file(depth_url, depth_candidate, deadline)
                    depth_ok, depth_err, _depth_meta = validate_asset_artifact(
                        "bg_plate", str(depth_candidate)
                    )
                    if depth_ok:
                        depth_path = depth_candidate
                    else:
                        depth_validation_error = depth_err
                        try:
                            depth_candidate.unlink()
                        except OSError:
                            pass
                except _ComfyFailure as exc:
                    if exc.code == "COMFYUI_TIMEOUT":
                        raise
                    depth_validation_error = exc.message

        ok, validation_error, artifact_meta = validate_asset_artifact(
            request.asset_type, str(artifact_path)
        )
        if not ok:
            for candidate in (artifact_path, depth_path):
                if candidate is not None:
                    try:
                        candidate.unlink()
                    except OSError:
                        pass
            raise _ComfyFailure(
                "COMFYUI_ARTIFACT_INVALID",
                f"Output ComfyUI không hợp lệ cho '{request.asset_type}': {validation_error}",
                details={
                    "artifactFilename": artifact_name,
                    "validation": validation_error,
                    "workflow": workflow_name,
                },
            )
        artifact_checksum = _sha256_file(artifact_path)
        depth_checksum = _sha256_file(depth_path) if depth_path else None

        metadata: Dict[str, Any] = {
            "request": request.to_dict(),
            "provider": self.provider_id,
            "workflow_or_model": workflow_name,
            "license_note": self.config.license_note,
            "workflowPath": str(workflow_path),
            "workflowSha256": bundle["sha256"],
            "promptId": prompt_id,
            "patchedParams": dict(applied),
            "patchedFields": sorted(applied.keys()),
            "artifactFilename": artifact_name,
            "artifactValidation": artifact_meta,
            "checksum": artifact_checksum,
            "depth_path": str(depth_path) if depth_path else None,
            "depthMapChecksum": depth_checksum,
        }
        if depth_validation_error:
            metadata["depthValidationError"] = depth_validation_error
        return AssetResult(
            asset_id=request.asset_id,
            asset_type=request.asset_type,
            status=ASSET_STATUS_READY,
            artifact_path=str(artifact_path),
            depth_map_path=str(depth_path) if depth_path else None,
            provider=self.provider_id,
            workflow_or_model=workflow_name,
            license_note=self.config.license_note,
            checksum=artifact_checksum,
            cached=False,
            tags=list(request.tags),
            warning=None,
            warnings=[],
            metadata=metadata,
            cache_key=request.cache_key,
        )


def _asset_provider_backend_from_env(source: Mapping[str, str]) -> str:
    return _first_env(
        source,
        "ASSET_PROVIDER",
        "V7_ASSET_PROVIDER",
        "V7_ASSET_BACKEND",
    ).lower()


def build_asset_provider_from_env(
    env: Optional[Mapping[str, str]] = None,
) -> AssetProvider:
    """
    Phase 3B factory used by pipeline/router.

    Unset/invalid env -> `DisabledAssetProvider` (safe offline default, no fake fallback).
    `ASSET_PROVIDER=comfyui` -> `ComfyAssetProvider` (real client, still governed by
    `COMFYUI_OFFLINE` / config validation). `ASSET_PROVIDER=null` -> `NullAssetProvider`
    kept for legacy API tests.
    """
    source: Mapping[str, str] = os.environ if env is None else env
    backend = _asset_provider_backend_from_env(source)
    if backend in ("comfyui", "comfy", "comfy_http"):
        return ComfyAssetProvider(ComfyAssetProviderConfig.from_env(source))
    if backend == "null":
        return NullAssetProvider()
    return DisabledAssetProvider()


def create_asset_provider_from_env(
    env: Optional[Mapping[str, str]] = None,
) -> AssetProvider:
    """Phase 2B-compatible factory (unset/unknown -> NullAssetProvider)."""
    source: Mapping[str, str] = os.environ if env is None else env
    backend = _asset_provider_backend_from_env(source)
    if backend in ("disabled", "off", "0", "false"):
        return DisabledAssetProvider()
    if backend in ("comfyui", "comfy", "comfy_http"):
        return ComfyAssetProvider(ComfyAssetProviderConfig.from_env(source))
    return NullAssetProvider()


def _inspect_png(path: Path) -> Optional[Dict[str, Any]]:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) < 33 or data[:8] != _PNG_SIGNATURE or data[12:16] != b"IHDR":
        return None
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    bit_depth = data[24]
    color_type = data[25]
    has_alpha = color_type in (4, 6) or (color_type == 3 and b"tRNS" in data)
    return {
        "width": width,
        "height": height,
        "bitDepth": bit_depth,
        "colorType": color_type,
        "hasAlpha": bool(has_alpha),
    }


def validate_asset_artifact(
    asset_type: str,
    artifact_path: Optional[str],
) -> Tuple[bool, Optional[str], Dict[str, Any]]:
    """Lightweight stdlib-only validation of provider outputs (no PIL/network)."""
    if not artifact_path:
        return False, "Provider không trả về artifact_path.", {}
    path = Path(artifact_path)
    if not path.is_file():
        return False, f"Artifact không tồn tại: {path}", {}
    try:
        size = path.stat().st_size
    except OSError as exc:
        return False, f"Không đọc được artifact: {exc}", {}
    if size <= 0:
        return False, f"Artifact rỗng: {path}", {"sizeBytes": 0}
    expected_ext = ".glb" if asset_type == "hero_glb" else ".png"
    if path.suffix.lower() != expected_ext:
        return (
            False,
            f"Artifact {asset_type} phải có đuôi {expected_ext}, nhận {path.suffix or '(none)'}.",
            {"sizeBytes": size},
        )
    meta: Dict[str, Any] = {"sizeBytes": size}
    if asset_type == "hero_glb":
        try:
            with path.open("rb") as fh:
                magic = fh.read(4)
        except OSError as exc:
            return False, f"Không đọc được GLB: {exc}", meta
        if magic != _GLB_SIGNATURE:
            return False, "File .glb thiếu magic 'glTF'.", meta
        meta["format"] = "glb"
        return True, None, meta
    png_info = _inspect_png(path)
    if png_info is None:
        return False, "Artifact PNG không hợp lệ hoặc thiếu chữ ký PNG.", meta
    meta.update(png_info)
    if asset_type == "prop_25d" and not png_info.get("hasAlpha"):
        return False, "prop_25d phải là PNG tách nền có alpha channel.", meta
    return True, None, meta


class AssetCache:
    """
    Filesystem cache with tag index (`index.json` + `<asset_type>/<key>/...`).

    Cache lookup runs BEFORE any provider call.  An entry is valid only when its
    artifact file still exists on disk; stale entries are discarded.
    """

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root / "index.json"

    def _load_index(self) -> Dict[str, Any]:
        if not self.index_path.is_file():
            return {"schemaVersion": "v7_asset_cache_v1", "updatedAt": _now_iso(), "entries": {}}
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
                return {"schemaVersion": "v7_asset_cache_v1", "updatedAt": _now_iso(), "entries": {}}
            data.setdefault("schemaVersion", "v7_asset_cache_v1")
            return data
        except (OSError, json.JSONDecodeError):
            return {"schemaVersion": "v7_asset_cache_v1", "updatedAt": _now_iso(), "entries": {}}

    def _save_index(self, index: Dict[str, Any]) -> None:
        index["updatedAt"] = _now_iso()
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.index_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.index_path)

    def _entry_to_result(self, entry: Mapping[str, Any], *, asset_id: Optional[str] = None) -> Optional[AssetResult]:
        raw = entry.get("result") if isinstance(entry, Mapping) else None
        if not isinstance(raw, dict):
            return None
        result = AssetResult.from_dict(raw, cached=True)
        if asset_id:
            result.asset_id = asset_id
        if result.status != ASSET_STATUS_READY:
            return None
        if not result.artifact_path or not Path(result.artifact_path).is_file():
            return None
        if result.depth_map_path and not Path(result.depth_map_path).is_file():
            return None
        return result

    def lookup(self, request: AssetRequest) -> Optional[AssetResult]:
        """Find a ready artifact by deterministic tag-aware cache key."""
        index = self._load_index()
        key = request.cache_key
        entry = index["entries"].get(key)
        if not isinstance(entry, dict):
            return None
        result = self._entry_to_result(entry, asset_id=request.asset_id)
        if result is None:
            # Drop stale index entry whose artifact vanished.
            index["entries"].pop(key, None)
            self._save_index(index)
            return None
        result.cached = True
        result.tags = list(request.tags)
        result.cache_key = key
        return result

    def lookup_by_tags(
        self,
        tags: Sequence[str],
        *,
        asset_type: Optional[str] = None,
    ) -> List[AssetResult]:
        """Explicit tag-index traversal, useful for future UI/ComfyUI deduplication."""
        wanted = set(_normalize_tags(list(tags)))
        normalized_type = _normalize_asset_type(asset_type) if asset_type else None
        index = self._load_index()
        out: List[AssetResult] = []
        for key, entry in index["entries"].items():
            if not isinstance(entry, dict):
                continue
            entry_tags = set(_normalize_tags(entry.get("tags") or (entry.get("result") or {}).get("tags") or []))
            if wanted and not wanted.issubset(entry_tags):
                continue
            if normalized_type:
                result_raw = entry.get("result") if isinstance(entry.get("result"), dict) else {}
                if result_raw.get("asset_type") != normalized_type:
                    continue
            result = self._entry_to_result(entry)
            if result is not None:
                result.cached = True
                result.cache_key = key
                out.append(result)
        return out

    def store(self, request: AssetRequest, result: AssetResult) -> AssetResult:
        """Copy a validated ready artifact into cache and index it with tags/provenance."""
        if result.status != ASSET_STATUS_READY or not result.artifact_path:
            raise ValueError("Chỉ cache AssetResult status='ready' có artifact_path.")
        source_path = Path(result.artifact_path)
        key = request.cache_key
        dest_dir = self.root / request.asset_type / key
        dest_dir.mkdir(parents=True, exist_ok=True)
        suffix = source_path.suffix.lower() or (".glb" if request.asset_type == "hero_glb" else ".png")
        safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", request.asset_id).strip("._") or "asset"
        dest_file = dest_dir / f"{safe_id}{suffix}"
        if source_path.resolve() != dest_file.resolve():
            shutil.copy2(source_path, dest_file)

        dest_depth: Optional[str] = None
        depth_checksum: Optional[str] = None
        if result.depth_map_path:
            depth_src = Path(result.depth_map_path)
            if depth_src.is_file():
                depth_suffix = depth_src.suffix.lower() or ".png"
                depth_dest = dest_dir / f"{safe_id}_depth{depth_suffix}"
                if depth_src.resolve() != depth_dest.resolve():
                    shutil.copy2(depth_src, depth_dest)
                dest_depth = str(depth_dest)
                depth_checksum = _sha256_file(depth_dest)

        checksum = _sha256_file(dest_file)
        metadata = dict(result.metadata or {})
        if dest_depth:
            metadata.setdefault("depthMapChecksum", depth_checksum)
        metadata["provider"] = result.provider or "unknown"
        metadata["workflow_or_model"] = result.workflow_or_model
        metadata["license_note"] = result.license_note
        metadata["checksum"] = checksum
        metadata["depth_path"] = dest_depth
        metadata.setdefault("provenance", {
            "provider": result.provider or "unknown",
            "workflow_or_model": result.workflow_or_model,
            "license_note": result.license_note,
            "checksum": checksum,
            "depth_path": dest_depth,
            "tags": list(request.tags),
        })

        stored = AssetResult(
            asset_id=request.asset_id,
            asset_type=request.asset_type,
            status=ASSET_STATUS_READY,
            artifact_path=str(dest_file),
            depth_map_path=dest_depth,
            provider=result.provider or "unknown",
            workflow_or_model=result.workflow_or_model,
            license_note=result.license_note,
            checksum=checksum,
            cached=False,
            tags=list(request.tags),
            warning=None,
            warnings=[],
            metadata=metadata,
            cache_key=key,
        )
        index = self._load_index()
        index["entries"][key] = {
            "cacheKey": key,
            "assetType": request.asset_type,
            "assetId": request.asset_id,
            "prompt": request.prompt,
            "tags": list(request.tags),
            "storedAt": _now_iso(),
            "result": stored.to_dict(),
        }
        self._save_index(index)
        return stored


class AssetService:
    """
    Orchestrates cache lookup -> provider call -> validation -> cache store.

    Cache misses with disabled/unconfigured/failing providers return a structured
    `missing` AssetResult.  No fallback geometry/asset is ever fabricated.
    """

    def __init__(
        self,
        cache_root: Path,
        provider: Optional[AssetProvider] = None,
    ) -> None:
        self.cache = AssetCache(cache_root)
        self.provider = provider if provider is not None else create_asset_provider_from_env()
        self.staging_root = self.cache.root / ".staging"

    def _missing_result(
        self,
        request: AssetRequest,
        warning: Dict[str, Any],
        *,
        provider_id: Optional[str] = None,
        workflow_or_model: Optional[str] = None,
        license_note: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> AssetResult:
        meta = {"request": request.to_dict()}
        if metadata:
            meta.update(metadata)
        return AssetResult(
            asset_id=request.asset_id,
            asset_type=request.asset_type,
            status=ASSET_STATUS_MISSING,
            provider=provider_id or getattr(self.provider, "provider_id", "unknown"),
            workflow_or_model=workflow_or_model,
            license_note=license_note,
            tags=list(request.tags),
            warning=warning,
            warnings=[warning],
            metadata=meta,
            cache_key=request.cache_key,
        )

    def resolve(self, request: AssetRequest | Mapping[str, Any]) -> AssetResult:
        try:
            req = request if isinstance(request, AssetRequest) else AssetRequest.from_dict(request)
        except Exception as exc:
            raw = request if isinstance(request, Mapping) else {}
            asset_id = str(raw.get("asset_id") or raw.get("assetId") or raw.get("id") or "invalid_request")
            asset_type = str(raw.get("asset_type") or raw.get("assetType") or raw.get("type") or "unknown")
            warning = build_asset_warning(
                "ASSET_REQUEST_INVALID",
                f"AssetRequest không hợp lệ: {exc}",
                asset_id=asset_id,
                asset_type=asset_type,
                provider=getattr(self.provider, "provider_id", "unknown"),
                details={"rawRequest": dict(raw)} if isinstance(raw, Mapping) else None,
            )
            return AssetResult(
                asset_id=asset_id,
                asset_type=asset_type,
                status=ASSET_STATUS_MISSING,
                provider=getattr(self.provider, "provider_id", "unknown"),
                warning=warning,
                warnings=[warning],
            )

        cached = self.cache.lookup(req)
        if cached is not None:
            return cached

        provider_id = str(getattr(self.provider, "provider_id", "unknown"))
        staging_dir = self.staging_root / f"{req.cache_key[:16]}_{uuid.uuid4().hex[:8]}"
        staging_dir.mkdir(parents=True, exist_ok=True)
        try:
            try:
                provider_result = self.provider.generate(req, staging_dir)
            except Exception as exc:
                warning = build_asset_warning(
                    "ASSET_PROVIDER_ERROR",
                    f"AssetProvider '{provider_id}' lỗi khi tạo '{req.asset_id}': {type(exc).__name__}: {exc}",
                    asset_id=req.asset_id,
                    asset_type=req.asset_type,
                    provider=provider_id,
                    workflow_or_model=getattr(self.provider, "workflow_or_model", None),
                    license_note=getattr(self.provider, "license_note", None),
                    details={"errorType": type(exc).__name__},
                )
                return self._missing_result(req, warning)

            if isinstance(provider_result, Mapping):
                try:
                    provider_result = AssetResult.from_dict(provider_result)
                except Exception as exc:
                    warning = build_asset_warning(
                        "ASSET_PROVIDER_INVALID_RESULT",
                        f"AssetProvider '{provider_id}' trả về result không hợp lệ: {type(exc).__name__}: {exc}",
                        asset_id=req.asset_id,
                        asset_type=req.asset_type,
                        provider=provider_id,
                        workflow_or_model=getattr(self.provider, "workflow_or_model", None),
                        license_note=getattr(self.provider, "license_note", None),
                    )
                    return self._missing_result(req, warning)
            if not isinstance(provider_result, AssetResult):
                warning = build_asset_warning(
                    "ASSET_PROVIDER_INVALID_RESULT",
                    f"AssetProvider '{provider_id}' trả về kiểu không hợp lệ: {type(provider_result).__name__}.",
                    asset_id=req.asset_id,
                    asset_type=req.asset_type,
                    provider=provider_id,
                    workflow_or_model=getattr(self.provider, "workflow_or_model", None),
                    license_note=getattr(self.provider, "license_note", None),
                )
                return self._missing_result(req, warning)

            # Normalize identity/provenance fields on every provider result.
            provider_result.asset_id = req.asset_id
            provider_result.asset_type = req.asset_type
            provider_result.tags = list(req.tags)
            provider_result.provider = provider_result.provider or provider_id
            provider_result.workflow_or_model = (
                provider_result.workflow_or_model or getattr(self.provider, "workflow_or_model", None)
            )
            provider_result.license_note = (
                provider_result.license_note or getattr(self.provider, "license_note", None)
            )
            provider_result.cache_key = req.cache_key

            if provider_result.status != ASSET_STATUS_READY:
                warning = provider_result.warning or (
                    provider_result.warnings[0] if provider_result.warnings else None
                )
                if not isinstance(warning, dict) or not warning.get("code"):
                    warning = build_asset_warning(
                        "ASSET_MISSING",
                        f"Provider '{provider_id}' không tạo được asset '{req.asset_id}'.",
                        asset_id=req.asset_id,
                        asset_type=req.asset_type,
                        provider=provider_result.provider or provider_id,
                        workflow_or_model=provider_result.workflow_or_model,
                        license_note=provider_result.license_note,
                    )
                provider_result.status = ASSET_STATUS_MISSING
                provider_result.warning = warning
                provider_result.warnings = [warning]
                provider_result.cached = False
                return provider_result

            ok, err, artifact_meta = validate_asset_artifact(req.asset_type, provider_result.artifact_path)
            if ok and provider_result.depth_map_path:
                depth_ok, depth_err, _depth_meta = validate_asset_artifact("bg_plate", provider_result.depth_map_path)
                if not depth_ok:
                    ok = False
                    err = f"Depth map không hợp lệ: {depth_err}"
            if not ok:
                warning = build_asset_warning(
                    "ASSET_ARTIFACT_INVALID",
                    f"Provider '{provider_id}' trả artifact không hợp lệ cho '{req.asset_id}': {err}",
                    asset_id=req.asset_id,
                    asset_type=req.asset_type,
                    provider=provider_result.provider or provider_id,
                    workflow_or_model=provider_result.workflow_or_model,
                    license_note=provider_result.license_note,
                    details={"artifactPath": provider_result.artifact_path},
                )
                return self._missing_result(
                    req,
                    warning,
                    provider_id=provider_result.provider or provider_id,
                    workflow_or_model=provider_result.workflow_or_model,
                    license_note=provider_result.license_note,
                    metadata={"artifactValidation": artifact_meta},
                )

            provider_result.metadata = {**(provider_result.metadata or {}), "artifactValidation": artifact_meta}
            stored = self.cache.store(req, provider_result)
            return stored
        finally:
            shutil.rmtree(staging_dir, ignore_errors=True)

    def resolve_many(self, requests: Sequence[AssetRequest | Mapping[str, Any]]) -> List[AssetResult]:
        return [self.resolve(req) for req in requests]
