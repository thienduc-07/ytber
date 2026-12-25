"""Helpers for exposing ready cached bg_plate artifacts to V7 renderers."""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Mapping

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".avif"}
_REPO_ROOT = Path(__file__).resolve().parents[2]


def _local_image(value: Any) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.startswith("file://"):
        raw = urllib.parse.unquote(urllib.parse.urlparse(raw).path)
    candidate = Path(raw).expanduser()
    candidates = [candidate] if candidate.is_absolute() else [candidate, _REPO_ROOT / candidate]
    for path in candidates:
        try:
            resolved = path.resolve()
            if resolved.is_file() and resolved.suffix.lower() in _IMAGE_SUFFIXES:
                return resolved
        except (OSError, RuntimeError):
            continue
    return None


def _request_zone_ids(storyboard: Mapping[str, Any]) -> dict[str, str]:
    found: dict[str, str] = {}

    def add(items: Any, zone_id: Any = None) -> None:
        if not isinstance(items, list):
            return
        for item in items:
            if not isinstance(item, Mapping):
                continue
            asset_id = str(item.get("asset_id") or item.get("assetId") or "").strip()
            metadata = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
            candidate_zone = item.get("zone_id") or item.get("zoneId") or metadata.get("zoneId") or metadata.get("zone_id") or zone_id
            if asset_id and candidate_zone:
                found[asset_id] = str(candidate_zone)

    add(storyboard.get("assetRequests"))
    add(storyboard.get("asset_requests"))
    world = storyboard.get("world")
    zones = world.get("zones") if isinstance(world, Mapping) else world
    if not isinstance(zones, list):
        zones = storyboard.get("zones") if isinstance(storyboard.get("zones"), list) else []
    for zone in zones:
        if not isinstance(zone, Mapping):
            continue
        zone_id = zone.get("id")
        add(zone.get("assetRequests"), zone_id)
        add(zone.get("asset_requests"), zone_id)
    return found


def storyboard_with_local_bg_plate_results(
    storyboard: Mapping[str, Any],
    asset_payload_path: Path,
    asset_url_for_file: Callable[[str, str], str],
    *,
    asset_zone_ids: Mapping[str, str] | None = None,
) -> tuple[dict[str, Any], dict[str, Path]]:
    """Inject ready Stage-2 bg_plate files and return URL -> local-file routes.

    ``asset_url_for_file`` receives the asset ID and filename. Production can build
    FastAPI asset URLs while the offline render harness can use an intercepted URL.
    Only ready local image artifacts are exposed; all other existing storyboard assets
    remain unchanged.
    """
    result = json.loads(json.dumps(storyboard, ensure_ascii=False))
    assets = [dict(item) for item in result.get("assets", []) if isinstance(item, Mapping)]
    indexes = {
        str(item.get("assetId") or item.get("asset_id") or ""): index
        for index, item in enumerate(assets)
    }
    zones = dict(asset_zone_ids or _request_zone_ids(result))
    routes: dict[str, Path] = {}

    try:
        payload = json.loads(Path(asset_payload_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        payload = {}
    stage_results = payload.get("results") if isinstance(payload, Mapping) else None
    if not isinstance(stage_results, list):
        stage_results = []

    for item in stage_results:
        if not isinstance(item, Mapping):
            continue
        asset_id = str(item.get("asset_id") or item.get("assetId") or "").strip()
        asset_type = str(item.get("asset_type") or item.get("assetType") or "").lower()
        if not asset_id or "bg_plate" not in asset_type or item.get("status") != "ready":
            continue
        artifact = _local_image(item.get("artifact_path") or item.get("artifactPath"))
        if artifact is None:
            continue

        asset = dict(item)
        asset.update({
            "assetId": asset_id,
            "assetType": "bg_plate",
            "status": "ready",
            "url": asset_url_for_file(asset_id, artifact.name),
        })
        zone_id = zones.get(asset_id)
        if zone_id:
            asset["zoneId"] = zone_id
        depth_path = _local_image(item.get("depth_map_path") or item.get("depthMapPath"))
        if depth_path:
            asset["depthMapUrl"] = asset_url_for_file(asset_id, depth_path.name)
            routes[asset["depthMapUrl"]] = depth_path
        else:
            asset.pop("depthMapUrl", None)
        routes[asset["url"]] = artifact

        index = indexes.get(asset_id)
        if index is None:
            indexes[asset_id] = len(assets)
            assets.append(asset)
        else:
            assets[index].update(asset)

    result["assets"] = assets
    return result, routes
