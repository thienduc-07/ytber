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

import hashlib
import json
import os
import re
import shutil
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
        """Deterministic cache key: asset type + prompt + tags + params + metadata."""
        payload = {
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
    Environment config skeleton for the future `ComfyAssetProvider` HTTP client (Phase 3B).

    Phase 2B never sends any network request.  Read only env vars:
      - V7_ASSET_PROVIDER=null|disabled|comfyui
      - V7_COMFYUI_BASE_URL (fallback COMFYUI_BASE_URL)
      - V7_COMFYUI_API_KEY (fallback COMFYUI_API_KEY)
      - V7_COMFYUI_TIMEOUT_SEC
      - V7_COMFYUI_WORKFLOWS (JSON map or `type=workflow,type=workflow`)
      - V7_COMFYUI_LICENSE_NOTE
    """

    enabled: bool = False
    base_url: str = ""
    api_key: str = ""
    timeout_sec: float = 120.0
    workflows: Dict[str, str] = field(default_factory=dict)
    license_note: str = "ComfyUI workflow/model — kiểm tra license thương mại trước khi phát hành."
    provider_name: str = "comfyui"

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "ComfyAssetProviderConfig":
        source: Mapping[str, str] = os.environ if env is None else env
        backend = str(source.get("V7_ASSET_PROVIDER") or source.get("V7_ASSET_BACKEND") or "").strip().lower()
        enabled = backend in ("comfyui", "comfy", "comfy_http")
        base_url = str(
            source.get("V7_COMFYUI_BASE_URL")
            or source.get("COMFYUI_BASE_URL")
            or ""
        ).strip()
        api_key = str(
            source.get("V7_COMFYUI_API_KEY")
            or source.get("COMFYUI_API_KEY")
            or ""
        ).strip()
        try:
            timeout_sec = max(1.0, float(source.get("V7_COMFYUI_TIMEOUT_SEC") or 120.0))
        except ValueError:
            timeout_sec = 120.0
        workflows: Dict[str, str] = {}
        raw_workflows = str(source.get("V7_COMFYUI_WORKFLOWS") or "").strip()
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
        license_note = str(
            source.get("V7_COMFYUI_LICENSE_NOTE") or cls.license_note
        ).strip()
        return cls(
            enabled=enabled,
            base_url=base_url,
            api_key=api_key,
            timeout_sec=timeout_sec,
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
            "workflows": dict(self.workflows),
            "license_note": self.license_note,
        }


class ComfyAssetProvider(AssetProvider):
    """
    Phase 2B HTTP-client scaffold for ComfyUI (to be implemented in Phase 3B).

    Deliberately contains ZERO network calls and no heavy dependency.  Even when env
    config is complete, `generate()` returns a structured `missing` result so the
    pipeline stays offline and never invents fallback geometry.
    """

    provider_id = "comfyui"

    def __init__(self, config: Optional[ComfyAssetProviderConfig] = None) -> None:
        self.config = config or ComfyAssetProviderConfig.from_env()
        super().__init__(
            workflow_or_model=None,
            license_note=self.config.license_note,
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.config.is_configured)

    def generate(self, request: AssetRequest, output_dir: Path) -> AssetResult:
        del output_dir
        workflow = self.config.workflows.get(request.asset_type)
        if not self.config.enabled:
            code = "ASSET_PROVIDER_DISABLED"
            message = "ComfyAssetProvider chưa được bật (V7_ASSET_PROVIDER != comfyui)."
        elif not self.config.base_url:
            code = "ASSET_PROVIDER_NOT_CONFIGURED"
            message = "ComfyAssetProvider thiếu V7_COMFYUI_BASE_URL/COMFYUI_BASE_URL; không gọi network."
        else:
            code = "ASSET_PROVIDER_NOT_IMPLEMENTED"
            message = (
                "ComfyAssetProvider HTTP client sẽ được cắm ở Pha 3B; "
                "Pha 2B chưa gọi API thật và không tạo fallback giả."
            )
        warning = build_asset_warning(
            code,
            message,
            asset_id=request.asset_id,
            asset_type=request.asset_type,
            provider=self.provider_id,
            workflow_or_model=workflow,
            license_note=self.config.license_note,
            details={
                "config": self.config.public_dict(),
                "plannedEndpoint": (
                    f"{self.config.base_url.rstrip('/')}/prompt" if self.config.base_url else None
                ),
            },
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
            metadata={"request": request.to_dict(), "config": self.config.public_dict()},
        )


def create_asset_provider_from_env(
    env: Optional[Mapping[str, str]] = None,
) -> AssetProvider:
    """Resolve default provider from env. Unset/invalid -> NullAssetProvider (safe default)."""
    source: Mapping[str, str] = os.environ if env is None else env
    backend = str(source.get("V7_ASSET_PROVIDER") or source.get("V7_ASSET_BACKEND") or "").strip().lower()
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
        metadata.setdefault("provenance", {
            "provider": result.provider or "unknown",
            "workflow_or_model": result.workflow_or_model,
            "license_note": result.license_note,
            "checksum": checksum,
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
