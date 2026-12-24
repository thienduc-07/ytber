"""
Phase 3B — Đợt 1 `ComfyAssetProvider` tests (offline, local `http.server` only).

Covers:
  - `/prompt` -> `/history/{id}` -> `/view` (and response URL) with mapping patch + auth
  - `bg_plate` PNG + optional depth map + second-call AssetCache hit
  - `prop_25d` RGBA cutout + invalid format rejection
  - `hero_glb` `.glb` magic validation
  - offline / timeout / missing workflow -> missing warning persisted into
    manifest.json + 06_qa_report.json, no crash and no fabricated files
  - env factory selection (`DisabledAssetProvider` vs `ComfyAssetProvider`) + offline guard
  - download size limit + unsafe output path rejection
"""

from __future__ import annotations

import contextlib
import json
import socket
import struct
import threading
import time
import urllib.parse
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List

import pytest

from backend.director_v7.asset_provider import (
    AssetRequest,
    AssetService,
    ComfyAssetProvider,
    ComfyAssetProviderConfig,
    DisabledAssetProvider,
    NullAssetProvider,
    build_asset_provider_from_env,
    create_asset_provider_from_env,
    validate_asset_artifact,
)
from backend.director_v7.pipeline import StageContext, StageOutcome, V7Pipeline


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", crc)
    )


def _rgba_png_bytes() -> bytes:
    width, height = 1, 1
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    raw_scanline = b"\x00" + b"\xff\x00\x00\xff"
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw_scanline))
        + _png_chunk(b"IEND", b"")
    )


def _rgb_png_bytes() -> bytes:
    width, height = 1, 1
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw_scanline = b"\x00" + b"\xff\x00\x00"
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw_scanline))
        + _png_chunk(b"IEND", b"")
    )


class _MockState:
    def __init__(self) -> None:
        self.prompts: List[Dict[str, Any]] = []
        self.histories: Dict[str, Dict[str, Any]] = {}
        self.files: Dict[str, bytes] = {}
        self.auth_headers: List[str] = []
        self.history_delay_sec = 0.0
        self.on_prompt: Callable[[Dict[str, Any]], Dict[str, Any]] = (
            lambda _payload: {}
        )
        self._next_id = 0


class _MockServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    state: _MockState


class _MockHandler(BaseHTTPRequestHandler):
    server: _MockServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _write(self, payload: bytes) -> None:
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_json(self, status: int, body: Any) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            return
        self._write(raw)

    def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            return
        self._write(body)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/prompt":
            self._send_json(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        payload = json.loads(raw.decode("utf-8"))
        state = self.server.state
        auth = self.headers.get("Authorization")
        if auth:
            state.auth_headers.append(auth)
        state.prompts.append(payload)
        state._next_id += 1
        prompt_id = f"prompt_{state._next_id}"
        outputs = state.on_prompt(payload)
        state.histories[prompt_id] = {
            "outputs": outputs,
            "status": {"completed": True, "status_str": "success"},
        }
        self._send_json(
            200,
            {"prompt_id": prompt_id, "number": state._next_id, "node_errors": {}},
        )

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        state = self.server.state
        auth = self.headers.get("Authorization")
        if auth:
            state.auth_headers.append(auth)
        if parsed.path.startswith("/history/"):
            prompt_id = urllib.parse.unquote(
                parsed.path[len("/history/") :]
            )
            if state.history_delay_sec > 0:
                time.sleep(state.history_delay_sec)
            entry = state.histories.get(prompt_id)
            self._send_json(200, {prompt_id: entry} if entry else {})
            return
        if parsed.path == "/view":
            query = urllib.parse.parse_qs(parsed.query)
            filename = (query.get("filename") or [""])[0]
            if filename in state.files:
                self._send_bytes(200, state.files[filename], "image/png")
            else:
                self._send_json(404, {"error": "missing file"})
            return
        if parsed.path.startswith("/files/"):
            filename = parsed.path[len("/files/") :]
            if filename in state.files:
                self._send_bytes(200, state.files[filename], "application/octet-stream")
                return
        self._send_json(404, {"error": "not found"})


@contextlib.contextmanager
def _serve_mock_comfy(state: _MockState) -> Iterator[str]:
    server = _MockServer(("127.0.0.1", 0), _MockHandler)
    server.state = state
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.02},
        daemon=True,
    )
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _minimal_storyboard(asset_requests: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "phase3b_comfy_test",
        "title": "Phase 3B Comfy Test",
        "genre": "explainer_general",
        "pacingMode": "fast_viral",
        "fps": 30,
        "world": {
            "zones": [
                {
                    "id": "z1",
                    "name": "Comfy Test Zone",
                    "topology": {"type": "open_horizon"},
                    "objects3D": [],
                }
            ]
        },
        "cast": [],
        "beats": [
            {
                "beatId": "b1",
                "zoneId": "z1",
                "durationSec": 2.0,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Xin chào từ Phase 3B Comfy provider.",
                },
                "camera": {"shotType": "crane_wide_3d"},
                "staging": [],
            }
        ],
        "assetRequests": asset_requests,
    }


def _render_stub(ctx: StageContext) -> StageOutcome:
    artifact = ctx.run_dir / "stub_render_output.txt"
    artifact.write_text("phase3b stub render", encoding="utf-8")
    return StageOutcome(
        payload={
            "renderExecuted": True,
            "renderMode": "stub",
            "videoDurationSec": 2.0,
            "audioDurationSec": 2.0,
            "audioDriftSec": 0.0,
        },
        metadata={
            "renderExecuted": True,
            "renderMode": "stub",
            "videoDurationSec": 2.0,
            "audioDurationSec": 2.0,
            "audioDriftSec": 0.0,
            "outputMp4": None,
        },
        artifact_path=str(artifact),
    )


def _make_pipeline(tmp_path: Path, provider: Any) -> V7Pipeline:
    return V7Pipeline(
        tmp_path / "runs",
        cache_dir=tmp_path / "cache",
        provider=provider,
        stage_handlers={5: _render_stub, "render": _render_stub},
        freshness_checker=lambda: None,
    )


def _assert_pipeline_missing_persisted(
    tmp_path: Path,
    *,
    run_id: str,
    provider: Any,
    expected_code: str,
) -> None:
    pipeline = _make_pipeline(tmp_path, provider)
    request = {
        "asset_id": "bg_missing_3b",
        "asset_type": "bg_plate",
        "prompt": "Painted alley plate for missing scenario",
        "tags": ["bg", "phase3b-missing"],
        "with_depth": True,
    }
    manifest = pipeline.run(_minimal_storyboard([request]), run_id=run_id)
    run_dir = pipeline.get_run_dir(run_id)

    assert manifest["status"] == "completed", manifest
    assert manifest["missingAssets"], manifest
    warning = manifest["missingAssets"][0]
    assert warning["code"] == expected_code, warning
    assert warning["assetId"] == "bg_missing_3b"
    assert warning["assetType"] == "bg_plate"
    assert warning["provider"] == "comfyui"
    assert warning["severity"] == "warning"
    assert warning["message"]

    manifest_disk = json.loads(
        (run_dir / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest_disk["missingAssets"][0]["code"] == expected_code
    assert manifest_disk["missingAssets"][0]["assetId"] == "bg_missing_3b"

    assets_payload = json.loads(
        (run_dir / "02_assets.json").read_text(encoding="utf-8")
    )
    assert assets_payload["missingCount"] == 1
    assert assets_payload["readyCount"] == 0
    result = assets_payload["results"][0]
    assert result["status"] == "missing"
    assert result["artifact_path"] is None
    assert result["depth_map_path"] is None
    assert result["warning"]["code"] == expected_code

    qa_disk = json.loads(
        (run_dir / "06_qa_report.json").read_text(encoding="utf-8")
    )
    assert qa_disk["passed"] is True
    assert qa_disk["canPublish"] is True
    assert qa_disk["checks"]["assets"]["missingCount"] == 1
    assert qa_disk["checks"]["assets"]["missingAssets"][0]["assetId"] == "bg_missing_3b"
    assert qa_disk["checks"]["assets"]["missingAssets"][0]["code"] == expected_code
    assert qa_disk["missingAssets"][0]["code"] == expected_code
    assert qa_disk["assetWarnings"][0]["assetId"] == "bg_missing_3b"
    assert qa_disk["assetWarnings"][0]["code"] == expected_code

    # No fabricated PNG/GLB files anywhere in the run directory or cache.
    assert list(run_dir.rglob("*.png")) == []
    assert list(run_dir.rglob("*.glb")) == []
    assert not (tmp_path / "cache" / "bg_plate").exists()


def test_bg_plate_png_depth_mapping_auth_and_cache_hit(tmp_path: Path):
    state = _MockState()
    state.files["bg_plate.png"] = _rgba_png_bytes()
    state.files["bg_plate_depth.png"] = _rgba_png_bytes()

    def on_prompt(_payload: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "7": {
                "images": [
                    {
                        "filename": "bg_plate.png",
                        "subfolder": "",
                        "type": "output",
                    }
                ]
            },
            "9": {
                "images": [
                    {
                        "filename": "bg_plate_depth.png",
                        "subfolder": "",
                        "type": "output",
                    }
                ]
            },
        }

    state.on_prompt = on_prompt
    with _serve_mock_comfy(state) as base_url:
        config = ComfyAssetProviderConfig(
            enabled=True,
            base_url=base_url,
            api_key="phase3b-secret",
            timeout_sec=5.0,
            poll_interval_sec=0.02,
            max_retries=1,
            offline=False,
            license_note="Phase 3B test license",
        )
        provider = ComfyAssetProvider(config)
        service = AssetService(tmp_path / "cache", provider=provider)
        request = AssetRequest(
            asset_id="bg_alley",
            asset_type="bg_plate",
            prompt="Saigon alley painted plate",
            tags=["bg", "alley"],
            width=1080,
            height=1920,
            with_depth=True,
            metadata={
                "negative_prompt": "blurry",
                "seed": 4242,
                "filename_prefix": "phase3b_bg",
            },
        )
        first = service.resolve(request)
        assert first.status == "ready", first.to_dict()
        assert first.provider == "comfyui"
        assert first.workflow_or_model == "bg_plate.template.json"
        assert first.license_note == "Phase 3B test license"
        assert first.checksum and len(first.checksum) == 64
        assert first.artifact_path and Path(first.artifact_path).is_file()
        assert first.depth_map_path and Path(first.depth_map_path).is_file()
        assert first.warning is None
        assert first.cached is False

        metadata = first.metadata
        assert metadata["provider"] == "comfyui"
        assert metadata["workflow_or_model"] == "bg_plate.template.json"
        assert metadata["license_note"] == "Phase 3B test license"
        assert metadata["checksum"] == first.checksum
        assert metadata["depth_path"] == first.depth_map_path
        assert metadata["depthMapChecksum"]
        assert metadata["provenance"]["provider"] == "comfyui"
        assert metadata["provenance"]["checksum"] == first.checksum
        assert metadata["workflowSha256"]
        assert metadata["patchedParams"]["width"] == 1080
        assert metadata["patchedParams"]["height"] == 1920
        assert metadata["patchedParams"]["seed"] == 4242

        assert len(state.prompts) == 1
        submitted = state.prompts[0]
        assert submitted["client_id"].startswith("ytbshorts-v7-")
        workflow = submitted["prompt"]
        assert "schemaVersion" not in workflow
        assert workflow["2"]["inputs"]["text"] == "Saigon alley painted plate"
        assert workflow["3"]["inputs"]["text"] == "blurry"
        assert workflow["4"]["inputs"]["width"] == 1080
        assert workflow["4"]["inputs"]["height"] == 1920
        assert workflow["5"]["inputs"]["seed"] == 4242
        assert workflow["7"]["inputs"]["filename_prefix"] == "phase3b_bg"
        assert workflow["9"]["inputs"]["filename_prefix"] == "phase3b_bg_depth"
        assert state.auth_headers
        assert all(
            header == "Bearer phase3b-secret" for header in state.auth_headers
        )

        second = service.resolve(request)
        assert second.status == "ready"
        assert second.cached is True
        assert second.artifact_path == first.artifact_path
        assert second.depth_map_path == first.depth_map_path
        assert second.checksum == first.checksum
        assert Path(second.metadata["depth_path"]).is_file()
        assert len(state.prompts) == 1


def test_prop_25d_rgba_ready_and_invalid_output_rejected(tmp_path: Path):
    state = _MockState()
    state.files["prop_cutout.png"] = _rgba_png_bytes()
    state.files["prop_rgb.png"] = _rgb_png_bytes()
    state.files["prop_fake.png"] = b"GIF89a-not-a-png"

    mode = {"kind": "valid"}

    def on_prompt(_payload: Dict[str, Any]) -> Dict[str, Any]:
        filename = {
            "valid": "prop_cutout.png",
            "rgb": "prop_rgb.png",
            "fake": "prop_fake.png",
        }[mode["kind"]]
        return {
            "8": {
                "images": [
                    {
                        "filename": filename,
                        "subfolder": "",
                        "type": "output",
                    }
                ]
            }
        }

    state.on_prompt = on_prompt
    with _serve_mock_comfy(state) as base_url:
        provider = ComfyAssetProvider(
            ComfyAssetProviderConfig(
                enabled=True,
                base_url=base_url,
                timeout_sec=5.0,
                poll_interval_sec=0.02,
                max_retries=0,
            )
        )
        service = AssetService(tmp_path / "cache", provider=provider)
        valid_request = AssetRequest(
            asset_id="prop_sign",
            asset_type="prop_25d",
            prompt="Painted street sign cutout",
            tags=["prop", "sign"],
            width=512,
            height=512,
        )
        ready = service.resolve(valid_request)
        assert ready.status == "ready", ready.to_dict()
        assert ready.metadata["artifactValidation"]["hasAlpha"] is True
        assert Path(ready.artifact_path).suffix == ".png"
        ok, err, meta = validate_asset_artifact("prop_25d", ready.artifact_path)
        assert ok and err is None and meta["hasAlpha"] is True
        assert len(state.prompts) == 1
        assert state.prompts[0]["prompt"]["2"]["inputs"]["text"] == (
            "Painted street sign cutout"
        )
        assert state.prompts[0]["prompt"]["4"]["inputs"]["width"] == 512

        mode["kind"] = "rgb"
        rgb_request = AssetRequest(
            asset_id="prop_no_alpha",
            asset_type="prop_25d",
            prompt="RGB without alpha",
            tags=["prop"],
        )
        rgb_result = service.resolve(rgb_request)
        assert rgb_result.status == "missing"
        assert rgb_result.artifact_path is None
        assert rgb_result.warning["code"] == "COMFYUI_ARTIFACT_INVALID"
        assert "alpha" in rgb_result.warning["message"].lower()
        assert service.cache.lookup(rgb_request) is None

        mode["kind"] = "fake"
        fake_request = AssetRequest(
            asset_id="prop_fake_png",
            asset_type="prop_25d",
            prompt="Fake png bytes",
            tags=["prop"],
        )
        fake_result = service.resolve(fake_request)
        assert fake_result.status == "missing"
        assert fake_result.artifact_path is None
        assert fake_result.warning["code"] == "COMFYUI_ARTIFACT_INVALID"
        assert "png" in fake_result.warning["message"].lower()
        assert service.cache.lookup(fake_request) is None
        assert list((tmp_path / "cache").rglob("prop_no_alpha*")) == []
        assert list((tmp_path / "cache").rglob("prop_fake_png*")) == []
        staging_root = tmp_path / "cache" / ".staging"
        assert not staging_root.exists() or list(staging_root.iterdir()) == []


def test_hero_glb_valid_header_and_response_url(tmp_path: Path):
    state = _MockState()
    glb_bytes = (
        b"glTF"
        + struct.pack("<II", 2, 28)
        + struct.pack("<I", 12)
        + b"JSON"
        + b"{}"
    )
    state.files["hero_mesh.glb"] = glb_bytes
    state.on_prompt = lambda _payload: {
        "9": {"glb": [{"url": "/files/hero_mesh.glb"}]}
    }
    with _serve_mock_comfy(state) as base_url:
        provider = ComfyAssetProvider(
            ComfyAssetProviderConfig(
                enabled=True,
                base_url=base_url,
                timeout_sec=5.0,
                poll_interval_sec=0.02,
                max_retries=0,
                workflows={"hero_glb": "hero_glb.template.json"},
            )
        )
        service = AssetService(tmp_path / "cache", provider=provider)
        request = AssetRequest(
            asset_id="hero_statue",
            asset_type="hero_glb",
            prompt="Hero alley statue mesh",
            tags=["hero", "mesh"],
            metadata={"seed": 777},
        )
        result = service.resolve(request)
        assert result.status == "ready", result.to_dict()
        assert result.artifact_path and result.artifact_path.endswith(".glb")
        assert Path(result.artifact_path).read_bytes()[:4] == b"glTF"
        ok, err, meta = validate_asset_artifact("hero_glb", result.artifact_path)
        assert ok and err is None and meta["format"] == "glb"
        assert result.metadata["checksum"] == result.checksum
        assert result.metadata["patchedParams"]["seed"] == 777
        assert state.prompts[0]["prompt"]["2"]["inputs"]["text"] == (
            "Hero alley statue mesh"
        )
        assert state.prompts[0]["prompt"]["9"]["inputs"]["filename_prefix"] == (
            "v7_hero_glb_hero_statue"
        )


def test_pipeline_persists_missing_warnings_for_offline_timeout_and_missing_workflow(
    tmp_path: Path,
):
    # 1. Missing workflow file (no network call).
    empty_dir = tmp_path / "empty_workflows"
    empty_dir.mkdir()
    missing_workflow_provider = ComfyAssetProvider(
        ComfyAssetProviderConfig(
            enabled=True,
            base_url="http://127.0.0.1:1",
            timeout_sec=0.5,
            max_retries=0,
            workflow_dir=str(empty_dir),
            workflows={"bg_plate": "does_not_exist.json"},
        )
    )
    _assert_pipeline_missing_persisted(
        tmp_path / "missing_wf",
        run_id="run_phase3b_missing_workflow",
        provider=missing_workflow_provider,
        expected_code="COMFYUI_WORKFLOW_MISSING",
    )

    # 2. Server offline / unreachable (closed localhost port, no external network).
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    closed_port = probe.getsockname()[1]
    probe.close()
    offline_provider = ComfyAssetProvider(
        ComfyAssetProviderConfig(
            enabled=True,
            base_url=f"http://127.0.0.1:{closed_port}",
            timeout_sec=1.0,
            poll_interval_sec=0.02,
            max_retries=0,
            workflows={"bg_plate": "bg_plate.template.json"},
        )
    )
    _assert_pipeline_missing_persisted(
        tmp_path / "offline",
        run_id="run_phase3b_server_offline",
        provider=offline_provider,
        expected_code="COMFYUI_UNREACHABLE",
    )

    # 3. History poll timeout against a hanging local server.
    state = _MockState()
    state.history_delay_sec = 1.0
    state.files["slow.png"] = _rgba_png_bytes()
    state.on_prompt = lambda _payload: {
        "7": {
            "images": [
                {"filename": "slow.png", "subfolder": "", "type": "output"}
            ]
        }
    }
    with _serve_mock_comfy(state) as base_url:
        timeout_provider = ComfyAssetProvider(
            ComfyAssetProviderConfig(
                enabled=True,
                base_url=base_url,
                timeout_sec=0.25,
                poll_interval_sec=0.02,
                max_retries=0,
                workflows={"bg_plate": "bg_plate.template.json"},
            )
        )
        _assert_pipeline_missing_persisted(
            tmp_path / "timeout",
            run_id="run_phase3b_timeout",
            provider=timeout_provider,
            expected_code="COMFYUI_TIMEOUT",
        )


def test_factory_env_selection_and_offline_blocks_network(tmp_path: Path):
    default_provider = build_asset_provider_from_env({})
    assert isinstance(default_provider, DisabledAssetProvider)
    assert not isinstance(default_provider, ComfyAssetProvider)
    assert default_provider.provider_id == "disabled"

    disabled = build_asset_provider_from_env({"ASSET_PROVIDER": "disabled"})
    assert isinstance(disabled, DisabledAssetProvider)
    assert not isinstance(disabled, ComfyAssetProvider)

    # Legacy factory contract stays compatible.
    assert isinstance(create_asset_provider_from_env({}), NullAssetProvider)
    legacy_disabled = create_asset_provider_from_env({"V7_ASSET_PROVIDER": "disabled"})
    assert legacy_disabled.provider_id == "disabled"

    comfy = build_asset_provider_from_env(
        {
            "ASSET_PROVIDER": "comfyui",
            "COMFYUI_BASE_URL": "http://127.0.0.1:8188",
            "COMFYUI_API_KEY": "test-key",
            "COMFYUI_WORKFLOW_DIR": "/tmp/v7-workflows",
            "COMFYUI_TIMEOUT_SEC": "7.5",
            "COMFYUI_POLL_INTERVAL_SEC": "0.25",
            "COMFYUI_MAX_RETRIES": "1",
            "COMFYUI_MAX_DOWNLOAD_MB": "2",
            "COMFYUI_LICENSE_NOTE": "Factory license note",
            "COMFYUI_WORKFLOWS": "bg_plate=my_bg.json,prop_25d=my_prop.json",
        }
    )
    assert isinstance(comfy, ComfyAssetProvider)
    assert comfy.is_configured is True
    assert comfy.config.base_url == "http://127.0.0.1:8188"
    assert comfy.config.api_key == "test-key"
    assert comfy.config.workflow_dir == "/tmp/v7-workflows"
    assert comfy.config.timeout_sec == 7.5
    assert comfy.config.poll_interval_sec == 0.25
    assert comfy.config.max_retries == 1
    assert comfy.config.max_download_bytes == 2 * 1024 * 1024
    assert comfy.config.license_note == "Factory license note"
    assert comfy.config.workflows == {
        "bg_plate": "my_bg.json",
        "prop_25d": "my_prop.json",
    }

    state = _MockState()
    with _serve_mock_comfy(state) as base_url:
        offline_provider = build_asset_provider_from_env(
            {
                "ASSET_PROVIDER": "comfyui",
                "COMFYUI_BASE_URL": base_url,
                "COMFYUI_OFFLINE": "1",
                "COMFYUI_WORKFLOWS": "bg_plate=bg_plate.template.json",
            }
        )
        assert isinstance(offline_provider, ComfyAssetProvider)
        assert offline_provider.config.offline is True
        service = AssetService(tmp_path / "offline_cache", provider=offline_provider)
        result = service.resolve(
            AssetRequest(
                asset_id="bg_offline_guard",
                asset_type="bg_plate",
                prompt="Offline guard",
                tags=["bg"],
            )
        )
        assert result.status == "missing"
        assert result.artifact_path is None
        assert result.warning["code"] == "ASSET_PROVIDER_OFFLINE"
        assert state.prompts == []
        assert state.auth_headers == []
        assert list((tmp_path / "offline_cache").rglob("*.png")) == []


def test_pipeline_and_router_wire_comfy_provider_from_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("V7_ASSET_PROVIDER", raising=False)
    monkeypatch.delenv("V7_ASSET_BACKEND", raising=False)
    monkeypatch.setenv("ASSET_PROVIDER", "comfyui")
    monkeypatch.setenv("COMFYUI_BASE_URL", "http://127.0.0.1:8188")
    monkeypatch.setenv("V7_PIPELINE_RUNS_DIR", str(tmp_path / "router_runs"))

    pipeline = V7Pipeline(
        tmp_path / "direct_runs",
        stage_handlers={5: _render_stub, "render": _render_stub},
        freshness_checker=lambda: None,
    )
    assert isinstance(pipeline.provider, ComfyAssetProvider)
    assert pipeline.provider.config.base_url == "http://127.0.0.1:8188"

    from backend.routers import director_v7 as router_module

    router_pipeline = router_module._build_v7_pipeline()
    assert isinstance(router_pipeline.provider, ComfyAssetProvider)
    assert router_pipeline.provider.config.base_url == "http://127.0.0.1:8188"


def test_download_size_limit_and_path_sanitization(tmp_path: Path):
    state = _MockState()
    state.files["big.png"] = _rgba_png_bytes() * 40
    mode = {"filename": "big.png"}

    def on_prompt(_payload: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "7": {
                "images": [
                    {
                        "filename": mode["filename"],
                        "subfolder": "",
                        "type": "output",
                    }
                ]
            }
        }

    state.on_prompt = on_prompt
    with _serve_mock_comfy(state) as base_url:
        provider = ComfyAssetProvider(
            ComfyAssetProviderConfig(
                enabled=True,
                base_url=base_url,
                timeout_sec=3.0,
                poll_interval_sec=0.02,
                max_retries=0,
                max_download_bytes=64,
            )
        )
        service = AssetService(tmp_path / "cache", provider=provider)

        too_big = service.resolve(
            AssetRequest(
                asset_id="bg_too_big",
                asset_type="bg_plate",
                prompt="Big output",
                tags=["bg"],
            )
        )
        assert too_big.status == "missing"
        assert too_big.artifact_path is None
        assert too_big.warning["code"] == "COMFYUI_DOWNLOAD_TOO_LARGE"
        assert list((tmp_path / "cache").rglob("*.png")) == []
        assert list((tmp_path / "cache").rglob("*.part")) == []

        mode["filename"] = "../escape.png"
        traversal = service.resolve(
            AssetRequest(
                asset_id="bg_traversal",
                asset_type="bg_plate",
                prompt="Traversal output",
                tags=["bg"],
            )
        )
        assert traversal.status == "missing"
        assert traversal.artifact_path is None
        assert traversal.warning["code"] == "COMFYUI_OUTPUT_PATH_INVALID"
        assert not (tmp_path / "escape.png").exists()
        assert list((tmp_path / "cache").rglob("*.png")) == []
