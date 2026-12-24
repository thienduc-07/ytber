"""
Phase 3B — Đợt 2 safe asset serving tests (`backend/tests/test_v7_phase3b_asset_serving.py`).

Covers:
  - GET `/api/v1/director/v7/pipeline/runs/{run_id}/assets/{filename}` serves cached
    PNG / WEBP / GLB with exact MIME types (`image/png`, `image/webp`, `model/gltf-binary`).
  - `02_assets.json` cache result paths (`artifact_path`, `depth_map_path`) resolve safely,
    including cache files under `<runs_dir>/_asset_cache`.
  - 404 for missing asset / unknown run, 400 for unknown extensions and traversal attempts.
  - Symlink pointing outside allowed roots is blocked.
  - Run payload adds readable `assets` URLs + provenance without breaking existing fields.
"""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient

from backend.main import app

PIPELINE_BASE = "/api/v1/director/v7/pipeline/runs"
RUN_ID = "phase3b_asset_serve_run"


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _png_bytes(rgba: tuple[int, int, int, int] = (32, 120, 220, 255)) -> bytes:
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    raw_scanline = b"\x00" + bytes(rgba)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw_scanline))
        + _png_chunk(b"IEND", b"")
    )


def _glb_bytes() -> bytes:
    # Minimal valid GLB header (magic `glTF`, version 2, declared length 12).
    return b"glTF" + struct.pack("<II", 2, 12)


def _webp_bytes() -> bytes:
    # Minimal RIFF/WEBP container header (enough for MIME serving assertions).
    payload = b"WEBPVP8 " + struct.pack("<I", 4) + b"\x00\x00\x00\x00"
    return b"RIFF" + struct.pack("<I", len(payload)) + payload


@pytest.fixture
def asset_run_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Dict[str, Any]:
    runs_dir = tmp_path / "pipeline_runs"
    run_dir = runs_dir / RUN_ID
    run_dir.mkdir(parents=True)
    monkeypatch.setenv("V7_PIPELINE_RUNS_DIR", str(runs_dir))

    png_path = run_dir / "bg_room_plate.png"
    depth_path = run_dir / "bg_room_plate_depth.png"
    webp_path = run_dir / "prop_lantern_25d.webp"
    glb_path = run_dir / "hero_robot_box.glb"
    cached_png = runs_dir / "_asset_cache" / "prop_25d" / "cachekey001" / "prop_cached.png"
    cached_png.parent.mkdir(parents=True)

    png_bytes = _png_bytes((28, 92, 168, 255))
    depth_bytes = _png_bytes((200, 200, 200, 255))
    webp_bytes = _webp_bytes()
    glb_bytes = _glb_bytes()
    png_path.write_bytes(png_bytes)
    depth_path.write_bytes(depth_bytes)
    webp_path.write_bytes(webp_bytes)
    glb_path.write_bytes(glb_bytes)
    cached_png.write_bytes(_png_bytes((240, 180, 40, 255)))

    assets_payload: Dict[str, Any] = {
        "runId": RUN_ID,
        "results": [
            {
                "asset_id": "bg_room_plate",
                "asset_type": "bg_plate",
                "status": "ready",
                "artifact_path": str(png_path),
                "depth_map_path": str(depth_path),
                "provider": "comfyui",
                "workflow_or_model": "workflows/bg_plate_depth_v1.json",
                "license_note": "ComfyUI local output",
                "checksum": "a" * 64,
                "tags": ["bg"],
                "metadata": {"depthMapChecksum": "b" * 64},
            },
            {
                "asset_id": "prop_lantern_25d",
                "asset_type": "prop_25d",
                "status": "ready",
                "artifact_path": str(webp_path),
                "provider": "comfyui",
                "workflow_or_model": "workflows/prop_25d_rgba_v1.json",
                "license_note": "ComfyUI local output",
                "checksum": "c" * 64,
                "tags": ["prop"],
                "metadata": {},
            },
            {
                "asset_id": "hero_robot_box",
                "asset_type": "hero_glb",
                "status": "ready",
                "artifact_path": str(glb_path),
                "provider": "tripo",
                "workflow_or_model": "tripo-v2.5",
                "license_note": "generated_owned",
                "checksum": "d" * 64,
                "tags": ["hero"],
                "metadata": {},
            },
            {
                "asset_id": "prop_cached",
                "asset_type": "prop_25d",
                "status": "ready",
                "artifact_path": str(cached_png),
                "provider": "comfyui",
                "workflow_or_model": "workflows/prop_25d_rgba_v1.json",
                "license_note": "ComfyUI local output",
                "checksum": "e" * 64,
                "tags": [],
                "metadata": {},
            },
            {
                "asset_id": "missing_bg_far",
                "asset_type": "bg_plate",
                "status": "missing",
                "artifact_path": None,
                "provider": "comfyui",
                "workflow_or_model": "workflows/bg_plate_depth_v1.json",
                "license_note": "ComfyUI local output",
                "checksum": None,
                "tags": [],
                "metadata": {},
                "warning": {
                    "code": "provider_offline",
                    "assetId": "missing_bg_far",
                    "message": "ComfyUI offline",
                },
            },
        ],
        "resolvedCount": 4,
        "missingCount": 1,
    }
    manifest = {
        "runId": RUN_ID,
        "status": "completed",
        "stages": [],
        "missingAssets": [],
        "warnings": [],
    }
    (run_dir / "02_assets.json").write_text(json.dumps(assets_payload), encoding="utf-8")
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    return {
        "runs_dir": runs_dir,
        "run_dir": run_dir,
        "png": png_bytes,
        "depth": depth_bytes,
        "webp": webp_bytes,
        "glb": glb_bytes,
        "cached_png": cached_png,
    }


def test_asset_route_serves_png_webp_glb_with_correct_mime(asset_run_env: Dict[str, Any]):
    client = TestClient(app)
    base = f"{PIPELINE_BASE}/{RUN_ID}/assets"

    png_resp = client.get(f"{base}/bg_room_plate.png")
    assert png_resp.status_code == 200
    assert png_resp.headers["content-type"].startswith("image/png")
    assert png_resp.content == asset_run_env["png"]
    assert png_resp.headers.get("x-content-type-options") == "nosniff"

    depth_resp = client.get(f"{base}/bg_room_plate_depth.png")
    assert depth_resp.status_code == 200
    assert depth_resp.headers["content-type"].startswith("image/png")
    assert depth_resp.content == asset_run_env["depth"]

    glb_resp = client.get(f"{base}/hero_robot_box.glb")
    assert glb_resp.status_code == 200
    assert glb_resp.headers["content-type"].startswith("model/gltf-binary")
    assert glb_resp.content == asset_run_env["glb"]

    webp_resp = client.get(f"{base}/prop_lantern_25d.webp")
    assert webp_resp.status_code == 200
    assert webp_resp.headers["content-type"].startswith("image/webp")
    assert webp_resp.content == asset_run_env["webp"]

    # Asset cache root (`runs/_asset_cache`) is an allowed readable location.
    cached_resp = client.get(f"{base}/prop_cached.png")
    assert cached_resp.status_code == 200
    assert cached_resp.headers["content-type"].startswith("image/png")
    assert cached_resp.content == asset_run_env["cached_png"].read_bytes()


def test_asset_route_404_for_missing_and_unknown_run(asset_run_env: Dict[str, Any]):
    client = TestClient(app)
    base = f"{PIPELINE_BASE}/{RUN_ID}/assets"

    missing_resp = client.get(f"{base}/does_not_exist.png")
    assert missing_resp.status_code == 404

    missing_glb = client.get(f"{base}/does_not_exist.glb")
    assert missing_glb.status_code == 404

    unknown_run = client.get(f"{PIPELINE_BASE}/run_not_here/assets/bg_room_plate.png")
    assert unknown_run.status_code == 404


def test_asset_route_blocks_traversal_and_unknown_extensions(asset_run_env: Dict[str, Any]):
    client = TestClient(app)
    run_dir: Path = asset_run_env["run_dir"]
    secret = run_dir.parent / "secret.png"
    secret.write_bytes(_png_bytes((255, 0, 0, 255)))
    (run_dir / "notes.txt").write_text("do not serve", encoding="utf-8")
    (run_dir / "payload.html").write_text("<script>alert(1)</script>", encoding="utf-8")

    base = f"{PIPELINE_BASE}/{RUN_ID}/assets"

    # Unknown extensions are rejected with 400.
    for bad_name in ("notes.txt", "payload.html", "run.sh", "manifest.json"):
        resp = client.get(f"{base}/{bad_name}")
        assert resp.status_code == 400, f"{bad_name} -> {resp.status_code}"

    # Traversal attempts (encoded slash / dot-dot) must never return 200.
    traversal_paths = [
        f"{base}/..%2Fsecret.png",
        f"{base}/%2e%2e%2fsecret.png",
        f"{base}/..%5Csecret.png",
        f"{PIPELINE_BASE}/{RUN_ID}/assets/../secret.png",
        f"{PIPELINE_BASE}/{RUN_ID}/assets/%2e%2e/secret.png",
    ]
    for path in traversal_paths:
        resp = client.get(path)
        assert resp.status_code in (400, 404), f"{path} -> {resp.status_code}"
        assert b"\x89PNG" not in resp.content

    # Direct filename containing `..` is rejected even inside allowed root.
    dotdot = client.get(f"{base}/..png")
    assert dotdot.status_code in (400, 404)


def test_asset_route_blocks_symlink_escape(asset_run_env: Dict[str, Any], tmp_path: Path):
    client = TestClient(app)
    run_dir: Path = asset_run_env["run_dir"]
    outside = tmp_path / "outside_secret.png"
    outside.write_bytes(_png_bytes((9, 9, 9, 255)))
    link = run_dir / "escape.png"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not available in this environment")

    resp = client.get(f"{PIPELINE_BASE}/{RUN_ID}/assets/escape.png")
    assert resp.status_code == 404
    assert resp.content != outside.read_bytes()


def test_run_payload_enriches_asset_urls_and_provenance(asset_run_env: Dict[str, Any]):
    client = TestClient(app)
    resp = client.get(f"{PIPELINE_BASE}/{RUN_ID}")
    assert resp.status_code == 200, resp.text
    payload = resp.json()

    # Backward-compatible existing keys remain intact.
    assert payload["runId"] == RUN_ID
    assert payload["status"] == "completed"
    assert payload["manifest"]["runId"] == RUN_ID
    assert "qaReport" in payload

    assets = payload["assets"]
    assert isinstance(assets, list) and len(assets) == 5
    assert payload["manifest"]["assets"] == assets

    by_id = {item["assetId"]: item for item in assets}
    bg = by_id["bg_room_plate"]
    assert bg["assetType"] == "bg_plate"
    assert bg["status"] == "ready"
    assert bg["provider"] == "comfyui"
    assert bg["workflowOrModel"] == "workflows/bg_plate_depth_v1.json"
    assert bg["licenseNote"] == "ComfyUI local output"
    assert bg["checksum"] == "a" * 64
    assert bg["artifactUrl"] == f"{PIPELINE_BASE}/{RUN_ID}/assets/bg_room_plate.png"
    assert bg["depthMapUrl"] == f"{PIPELINE_BASE}/{RUN_ID}/assets/bg_room_plate_depth.png"
    assert bg["depthMapChecksum"] == "b" * 64

    missing = by_id["missing_bg_far"]
    assert missing["status"] == "missing"
    assert missing["artifactUrl"] is None
    assert missing["depthMapUrl"] is None

    # Returned readable URLs actually serve the asset bytes.
    served = client.get(bg["artifactUrl"])
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("image/png")
    assert served.content == asset_run_env["png"]

    served_glb = client.get(by_id["hero_robot_box"]["artifactUrl"])
    assert served_glb.status_code == 200
    assert served_glb.headers["content-type"].startswith("model/gltf-binary")
    assert served_glb.content == asset_run_env["glb"]
