"""
Phase 2B — Đợt 1 pipeline unit tests (`backend/tests/test_v7_phase2b_pipeline.py`).

Lightweight / offline:
  - Full Stage 0–7 run with stub render handler (no Playwright/FFmpeg/MP4/network).
  - Stage cache hit when input checksum + artifacts unchanged.
  - rerun_from_stage only invalidates/reruns target and later stages.
  - QA Gate blocks publish on blocking failure (audio drift / freshness / schema).
  - Missing asset returns warning (not fake fallback) and persists into
    `manifest.json` + `06_qa_report.json`.
"""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path
from typing import Any, Dict, List

from backend.director_v7.asset_provider import (
    AssetProvider,
    AssetRequest,
    AssetResult,
    AssetService,
    ComfyAssetProvider,
    ComfyAssetProviderConfig,
    NullAssetProvider,
    create_asset_provider_from_env,
)
from backend.director_v7.pipeline import (
    AUDIO_DRIFT_THRESHOLD_SEC,
    STAGE_NAMES,
    StageContext,
    StageOutcome,
    V7Pipeline,
    build_v7_qa_report,
)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _rgba_png_bytes() -> bytes:
    width, height = 1, 1
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    raw_scanline = b"\x00" + b"\xff\x00\x00\xff"  # filter=0 + one RGBA pixel
    idat = zlib.compress(raw_scanline)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def _minimal_storyboard(asset_requests: List[Dict[str, Any]] | None = None) -> Dict[str, Any]:
    sb: Dict[str, Any] = {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "phase2b_pipeline_test",
        "title": "Phase 2B Pipeline Test",
        "genre": "explainer_general",
        "pacingMode": "fast_viral",
        "fps": 30,
        "world": {
            "zones": [
                {
                    "id": "z1",
                    "name": "Test Zone",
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
                    "text": "Xin chào từ pipeline Phase 2B.",
                },
                "camera": {"shotType": "crane_wide_3d"},
                "staging": [],
            }
        ],
    }
    if asset_requests:
        sb["assetRequests"] = asset_requests
    return sb


class _StubReadyProvider(AssetProvider):
    provider_id = "stub_local"

    def __init__(self) -> None:
        super().__init__(
            workflow_or_model="stub-workflow-v1",
            license_note="Stub test provider — offline only, no commercial asset.",
        )
        self.calls: List[str] = []
        self.requests: List[AssetRequest] = []

    def generate(self, request: AssetRequest, output_dir: Path) -> AssetResult:
        self.calls.append(request.asset_id)
        self.requests.append(request)
        if request.asset_type == "hero_glb":
            artifact = output_dir / f"{request.asset_id}.glb"
            artifact.write_bytes(b"glTF" + b"\x00" * 12)
        else:
            artifact = output_dir / f"{request.asset_id}.png"
            artifact.write_bytes(_rgba_png_bytes())
        depth_path = None
        if request.asset_type == "bg_plate" and request.with_depth:
            depth_file = output_dir / f"{request.asset_id}_depth.png"
            depth_file.write_bytes(_rgba_png_bytes())
            depth_path = str(depth_file)
        return AssetResult(
            asset_id=request.asset_id,
            asset_type=request.asset_type,
            status="ready",
            artifact_path=str(artifact),
            depth_map_path=depth_path,
            provider=self.provider_id,
            workflow_or_model=self.workflow_or_model,
            license_note=self.license_note,
            metadata={"stub": True},
        )


class _RenderStub:
    def __init__(self, drift_sec: float = 0.0) -> None:
        self.drift_sec = drift_sec
        self.calls = 0

    def __call__(self, ctx: StageContext) -> StageOutcome:
        self.calls += 1
        artifact = ctx.run_dir / "stub_render_output.txt"
        artifact.write_text(
            f"stub render run={ctx.run_id} drift={self.drift_sec}",
            encoding="utf-8",
        )
        video_dur = 2.0
        audio_dur = video_dur + self.drift_sec
        return StageOutcome(
            payload={
                "renderExecuted": True,
                "renderMode": "stub",
                "videoDurationSec": video_dur,
                "audioDurationSec": audio_dur,
                "audioDriftSec": self.drift_sec,
            },
            metadata={
                "renderExecuted": True,
                "renderMode": "stub",
                "videoDurationSec": video_dur,
                "audioDurationSec": audio_dur,
                "audioDriftSec": self.drift_sec,
                "outputMp4": None,
            },
            artifact_path=str(artifact),
        )


def _make_pipeline(
    tmp_path: Path,
    *,
    provider: AssetProvider | None = None,
    render_stub: _RenderStub | None = None,
    freshness_checker=None,
    strict_assets: bool = False,
    auto_bg_plate_requests: bool = False,
) -> tuple[V7Pipeline, _RenderStub]:
    stub = render_stub or _RenderStub(drift_sec=0.0)
    pipeline = V7Pipeline(
        tmp_path / "runs",
        cache_dir=tmp_path / "asset_cache",
        provider=provider,
        stage_handlers={5: stub, "render": stub},
        freshness_checker=freshness_checker or (lambda: None),
        strict_assets=strict_assets,
        auto_bg_plate_requests=auto_bg_plate_requests,
    )
    return pipeline, stub


def test_pipeline_runs_all_8_stages_then_cache_hits_on_unchanged_input(tmp_path: Path):
    provider = _StubReadyProvider()
    pipeline, render_stub = _make_pipeline(tmp_path, provider=provider)
    requests = [
        {"asset_id": "bg_alley", "asset_type": "bg_plate", "prompt": "Saigon alley dusk",
         "tags": ["bg", "alley"], "with_depth": True},
        {"asset_id": "prop_map", "asset_type": "prop_25d", "prompt": "Folded map",
         "tags": ["prop", "map"]},
        {"asset_id": "hero_env", "asset_type": "hero_glb", "prompt": "Hero environment",
         "tags": ["hero", "env"]},
    ]
    storyboard = _minimal_storyboard(requests)
    run_id = "run_full_8_stages"
    manifest = pipeline.run(storyboard, run_id=run_id)

    assert manifest["status"] == "completed"
    assert manifest["stageOrder"] == list(STAGE_NAMES)
    assert [s["name"] for s in manifest["stages"]] == list(STAGE_NAMES)
    assert manifest["inputChecksum"] and manifest["inputHash"] == manifest["inputChecksum"]
    assert manifest["completedAt"]
    for idx, stage in enumerate(manifest["stages"]):
        assert stage["index"] == idx
        assert stage["status"] == "passed"
        assert stage["attempts"] == 1
        assert stage["cacheHit"] is False
        assert stage["startedAt"] and stage["finishedAt"]
        assert stage["inputChecksum"] and stage["outputChecksum"]
        artifact = Path(stage["artifactPath"])
        assert artifact.is_file(), f"Stage {stage['name']} artifact missing: {artifact}"
        assert isinstance(stage["metadata"], dict)
        assert isinstance(stage["warnings"], list)

    run_dir = pipeline.get_run_dir(run_id)
    manifest_file = run_dir / "manifest.json"
    qa_file = run_dir / "06_qa_report.json"
    assert manifest_file.is_file()
    assert json.loads(manifest_file.read_text(encoding="utf-8"))["runId"] == run_id
    assert qa_file.is_file()
    qa_report = json.loads(qa_file.read_text(encoding="utf-8"))
    assert qa_report["passed"] is True
    assert qa_report["canPublish"] is True
    assert qa_report["blockingFailures"] == []
    assert qa_report["audioDriftSec"] <= AUDIO_DRIFT_THRESHOLD_SEC
    assert set(qa_report["checks"]) >= {
        "validator_schema", "frontend_dist_freshness", "audio_drift", "assets"
    }
    assert qa_report["checks"]["validator_schema"]["passed"] is True
    assert qa_report["checks"]["frontend_dist_freshness"]["passed"] is True
    assert qa_report["checks"]["audio_drift"]["passed"] is True
    assert qa_report["missingAssets"] == []

    assets_payload = json.loads((run_dir / "02_assets.json").read_text(encoding="utf-8"))
    assert assets_payload["readyCount"] == 3
    assert assets_payload["missingCount"] == 0
    results = {r["asset_id"]: r for r in assets_payload["results"]}
    assert set(results) == {"bg_alley", "prop_map", "hero_env"}
    for result in results.values():
        assert result["status"] == "ready"
        assert Path(result["artifact_path"]).is_file()
        assert result["provider"] == "stub_local"
        assert result["workflow_or_model"] == "stub-workflow-v1"
        assert result["license_note"]
        assert result["checksum"]
        assert result["tags"]
    assert Path(results["bg_alley"]["depth_map_path"]).is_file()
    assert results["bg_alley"]["metadata"]["provenance"]["checksum"] == results["bg_alley"]["checksum"]
    assert render_stub.calls == 1
    assert len(provider.calls) == 3
    publish_payload = json.loads((run_dir / "07_publish.json").read_text(encoding="utf-8"))
    assert publish_payload["published"] is True
    assert publish_payload["externalPublish"] is False
    assert publish_payload["qaReportPath"] == str(qa_file.resolve())

    # Second run with identical input/run_id: every stage is a cache hit.
    second = pipeline.run(storyboard, run_id=run_id)
    assert second["status"] == "completed"
    assert all(stage["status"] == "passed" for stage in second["stages"])
    assert all(stage["cacheHit"] is True for stage in second["stages"])
    assert all(stage["attempts"] == 1 for stage in second["stages"])
    assert second["cacheHits"] == len(STAGE_NAMES)
    assert render_stub.calls == 1
    assert len(provider.calls) == 3

    # New run_id reuses tagged asset cache BEFORE calling provider again.
    second_manifest = pipeline.run(storyboard, run_id="run_asset_cache_reuse")
    assert second_manifest["status"] == "completed"
    assert len(provider.calls) == 3, "Tagged asset cache should avoid re-calling provider"
    second_dir = pipeline.get_run_dir("run_asset_cache_reuse")
    cached_assets = json.loads((second_dir / "02_assets.json").read_text(encoding="utf-8"))
    assert cached_assets["readyCount"] == 3
    assert all(r["cached"] is True for r in cached_assets["results"])

    # Explicit tag lookup works on cache index too.
    service = AssetService(tmp_path / "asset_cache", provider=provider)
    tagged = service.cache.lookup_by_tags(["bg", "alley"], asset_type="bg_plate")
    assert len(tagged) == 1
    assert tagged[0].cached is True
    assert tagged[0].provider == "stub_local"
    assert tagged[0].license_note


def test_rerun_from_stage_only_invalidates_target_and_later_stages(tmp_path: Path):
    provider = _StubReadyProvider()
    pipeline, render_stub = _make_pipeline(tmp_path, provider=provider)
    storyboard = _minimal_storyboard(
        [{"asset_id": "bg_one", "asset_type": "bg_plate", "prompt": "One", "tags": ["bg"]}]
    )
    run_id = "run_rerun_partial"
    first = pipeline.run(storyboard, run_id=run_id)
    before = [dict(stage) for stage in first["stages"]]
    assert render_stub.calls == 1
    assert len(provider.calls) == 1

    rerun = pipeline.rerun_from_stage(run_id, 3)  # 3 = voice_audio
    assert rerun["status"] == "completed"
    assert rerun["rerunFromStage"] == 3
    assert render_stub.calls == 2
    assert len(provider.calls) == 1

    for idx in range(3):
        stage = rerun["stages"][idx]
        assert stage["status"] == "passed"
        assert stage["attempts"] == before[idx]["attempts"] == 1
        assert stage["artifactPath"] == before[idx]["artifactPath"]
        assert stage["outputChecksum"] == before[idx]["outputChecksum"]
        assert stage["finishedAt"] == before[idx]["finishedAt"]
        assert stage["cacheHit"] is False

    for idx in range(3, len(STAGE_NAMES)):
        stage = rerun["stages"][idx]
        assert stage["status"] == "passed"
        assert stage["attempts"] == before[idx]["attempts"] + 1 == 2
        assert stage["cacheHit"] is False
        assert Path(stage["artifactPath"]).is_file()
        assert stage["finishedAt"] is not None

    # Artifacts for preserved stages were not deleted; rerun artifacts exist.
    assert pipeline.get_run_dir(run_id).joinpath("06_qa_report.json").is_file()
    assert pipeline.get_run_dir(run_id).joinpath("07_publish.json").is_file()

    # start_stage=0 invalidates/reruns the entire chain (attempts increment by one).
    rerun_all = pipeline.rerun_from_stage(run_id, "ingest")
    assert rerun_all["status"] == "completed"
    for idx, stage in enumerate(rerun_all["stages"]):
        assert stage["attempts"] == rerun["stages"][idx]["attempts"] + 1
        assert stage["cacheHit"] is False
    assert render_stub.calls == 3
    assert len(provider.calls) == 1  # Stage 2 reran but asset cache still avoided provider


def test_auto_bg_plate_requests_are_english_per_zone_and_use_sdxl_dimensions(tmp_path: Path):
    provider = _StubReadyProvider()
    pipeline, _render_stub = _make_pipeline(
        tmp_path, provider=provider, auto_bg_plate_requests=True
    )
    storyboard = _minimal_storyboard()
    storyboard["world"]["zones"] = [
        {
            "id": "rainy_city_street",
            "name": "Rainy city street",
            "setting": "a rainy city street at dusk",
            "topology": {"type": "open_horizon"},
            "objects3D": [],
        },
        {
            "id": "quiet_planetarium",
            "name": "Phòng chiếu thiên văn đã đóng cửa",
            "topology": {"type": "enclosed_box"},
            "objects3D": [],
        },
    ]
    manifest = pipeline.run(storyboard, run_id="run_auto_zone_bg_plates")

    assert manifest["status"] == "completed"
    assert len(provider.requests) == 2
    requests_by_zone = {request.metadata["zoneId"]: request for request in provider.requests}
    assert set(requests_by_zone) == {"rainy_city_street", "quiet_planetarium"}
    prompts = [request.prompt for request in provider.requests]
    assert all("eye-level medium-wide shot" in prompt for prompt in prompts)
    assert all("clean empty flat floor in the lower third" in prompt for prompt in prompts)
    assert all("no people" in prompt and "no characters" in prompt for prompt in prompts)
    assert prompts[0] != prompts[1]
    assert "planetarium" in requests_by_zone["quiet_planetarium"].prompt
    assert all(prompt.isascii() for prompt in prompts)
    assert all(request.width == 768 and request.height == 1344 for request in provider.requests)
    assert all(request.with_depth is True for request in provider.requests)
    assert all(request.prompt.strip() for request in provider.requests)


def test_missing_asset_warning_persisted_to_manifest_and_qa_report_without_fallback(tmp_path: Path):
    pipeline, _render_stub = _make_pipeline(tmp_path, provider=NullAssetProvider())
    storyboard = _minimal_storyboard(
        [
            {
                "asset_id": "bg_missing_plate",
                "asset_type": "bg_plate",
                "prompt": "Future painted background",
                "tags": ["bg", "future"],
                "with_depth": True,
            }
        ]
    )
    run_id = "run_missing_asset"
    manifest = pipeline.run(storyboard, run_id=run_id)
    run_dir = pipeline.get_run_dir(run_id)

    # Missing asset is a warning in default mode, NOT a crash and NOT a fake fallback.
    assert manifest["status"] == "completed"
    assert manifest["stages"][2]["status"] == "passed"
    assert manifest["stages"][7]["status"] == "passed"
    assert len(manifest["missingAssets"]) == 1
    missing_warning = manifest["missingAssets"][0]
    assert missing_warning["code"] == "ASSET_PROVIDER_UNAVAILABLE"
    assert missing_warning["severity"] == "warning"
    assert missing_warning["stage"] == "assets"
    assert missing_warning["assetId"] == "bg_missing_plate"
    assert missing_warning["assetType"] == "bg_plate"
    assert missing_warning["provider"] == "null"
    assert missing_warning["message"]
    assert any(
        isinstance(w, dict) and w.get("code") == "ASSET_PROVIDER_UNAVAILABLE"
        for w in manifest["stages"][2]["warnings"]
    )
    assert any(
        isinstance(w, dict) and w.get("assetId") == "bg_missing_plate"
        for w in manifest["warnings"]
    )

    manifest_disk = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest_disk["missingAssets"][0]["code"] == "ASSET_PROVIDER_UNAVAILABLE"
    assert any(
        isinstance(w, dict) and w.get("assetId") == "bg_missing_plate"
        for w in manifest_disk["warnings"]
    )

    assets_payload = json.loads((run_dir / "02_assets.json").read_text(encoding="utf-8"))
    assert assets_payload["missingCount"] == 1
    assert assets_payload["readyCount"] == 0
    result = assets_payload["results"][0]
    assert result["status"] == "missing"
    assert result["artifact_path"] is None
    assert result["warning"]["code"] == "ASSET_PROVIDER_UNAVAILABLE"

    qa_disk = json.loads((run_dir / "06_qa_report.json").read_text(encoding="utf-8"))
    assert qa_disk["passed"] is True
    assert qa_disk["canPublish"] is True
    assert qa_disk["checks"]["assets"]["blocking"] is False
    assert qa_disk["checks"]["assets"]["passed"] is False
    assert qa_disk["checks"]["assets"]["missingCount"] == 1
    assert qa_disk["checks"]["assets"]["missingAssets"][0]["assetId"] == "bg_missing_plate"
    assert qa_disk["missingAssets"][0]["code"] == "ASSET_PROVIDER_UNAVAILABLE"
    assert qa_disk["assetWarnings"][0]["assetId"] == "bg_missing_plate"
    assert qa_disk["warnings"][0]["assetId"] == "bg_missing_plate"
    assert (run_dir / "07_publish.json").is_file()

    # No fake image/GLB was fabricated anywhere inside the run directory.
    assert list(run_dir.rglob("*.png")) == []
    assert list(run_dir.rglob("*.glb")) == []

    # Strict mode can opt into blocking missing assets.
    strict_pipeline, _strict_render = _make_pipeline(
        tmp_path / "strict",
        provider=NullAssetProvider(),
        strict_assets=True,
    )
    strict_manifest = strict_pipeline.run(storyboard, run_id="run_missing_strict")
    assert strict_manifest["status"] == "blocked"
    assert strict_manifest["stages"][6]["status"] == "failed"
    assert strict_manifest["stages"][7]["status"] == "pending"
    strict_qa = json.loads(
        (strict_pipeline.get_run_dir("run_missing_strict") / "06_qa_report.json").read_text(
            encoding="utf-8"
        )
    )
    assert strict_qa["passed"] is False
    assert "assets" in strict_qa["blockingFailures"]


def test_qa_gate_blocks_publish_on_audio_drift_failure(tmp_path: Path):
    drift_stub = _RenderStub(drift_sec=0.20)
    pipeline, _stub = _make_pipeline(
        tmp_path,
        provider=NullAssetProvider(),
        render_stub=drift_stub,
    )
    storyboard = _minimal_storyboard()
    run_id = "run_qa_drift_block"
    manifest = pipeline.run(storyboard, run_id=run_id)
    run_dir = pipeline.get_run_dir(run_id)

    assert manifest["status"] == "blocked"
    assert manifest["blockedAtStage"] == "qa_gate"
    assert manifest["stages"][6]["status"] == "failed"
    assert manifest["stages"][7]["status"] == "pending"
    assert manifest["stages"][7]["attempts"] == 0
    assert manifest["stages"][7]["artifactPath"] is None
    assert not (run_dir / "07_publish.json").exists()

    qa_disk = json.loads((run_dir / "06_qa_report.json").read_text(encoding="utf-8"))
    assert qa_disk["passed"] is False
    assert qa_disk["canPublish"] is False
    assert qa_disk["blockingFailures"] == ["audio_drift"]
    assert qa_disk["checks"]["audio_drift"]["passed"] is False
    assert qa_disk["checks"]["audio_drift"]["blocking"] is True
    assert qa_disk["checks"]["audio_drift"]["thresholdSec"] == AUDIO_DRIFT_THRESHOLD_SEC == 0.05
    assert abs(qa_disk["checks"]["audio_drift"]["driftSec"] - 0.20) < 1e-9
    assert qa_disk["checks"]["validator_schema"]["passed"] is True
    assert qa_disk["checks"]["frontend_dist_freshness"]["passed"] is True
    assert manifest["qa"]["qaPassed"] is False
    assert "audio_drift" in manifest["qa"]["blockingFailures"]


def test_qa_gate_blocks_publish_on_stale_frontend_and_schema_failures(tmp_path: Path):
    pipeline, _stub = _make_pipeline(
        tmp_path / "stale_dist",
        provider=NullAssetProvider(),
        freshness_checker=lambda: "frontend/dist stale: test fixture",
    )
    manifest = pipeline.run(_minimal_storyboard(), run_id="run_stale_dist")
    assert manifest["status"] == "blocked"
    assert manifest["stages"][6]["status"] == "failed"
    assert manifest["stages"][7]["status"] == "pending"
    stale_report = json.loads(
        (pipeline.get_run_dir("run_stale_dist") / "06_qa_report.json").read_text(encoding="utf-8")
    )
    assert stale_report["passed"] is False
    assert stale_report["blockingFailures"] == ["frontend_dist_freshness"]
    assert stale_report["checks"]["frontend_dist_freshness"]["blocking"] is True
    assert "stale" in stale_report["checks"]["frontend_dist_freshness"]["detail"]

    # Direct QA report builder proves validator schema failure is a blocking check.
    def _bad_validator(_storyboard: Any):
        raise ValueError("schema boom")

    schema_report = build_v7_qa_report(
        storyboard=_minimal_storyboard(),
        run_id="schema_direct",
        freshness_checker=lambda: None,
        schema_validator=_bad_validator,
        render_stage={"metadata": {"audioDriftSec": 0.0}},
    )
    assert schema_report["passed"] is False
    assert schema_report["schemaPassed"] is False
    assert schema_report["blockingFailures"] == ["validator_schema"]
    assert schema_report["checks"]["validator_schema"]["blocking"] is True
    assert "schema boom" in schema_report["checks"]["validator_schema"]["detail"]


def test_asset_provider_skeleton_defaults_and_comfy_config_never_call_network(tmp_path: Path):
    default_provider = create_asset_provider_from_env({})
    assert isinstance(default_provider, NullAssetProvider)
    disabled_provider = create_asset_provider_from_env({"V7_ASSET_PROVIDER": "disabled"})
    assert disabled_provider.provider_id == "disabled"

    comfy = create_asset_provider_from_env(
        {
            "V7_ASSET_PROVIDER": "comfyui",
            "V7_COMFYUI_BASE_URL": "http://127.0.0.1:8188",
            "V7_COMFYUI_WORKFLOWS": "bg_plate=alley_v1,prop_25d=prop_v1",
            "V7_COMFYUI_LICENSE_NOTE": "Local Comfy workflow test",
        }
    )
    assert isinstance(comfy, ComfyAssetProvider)
    config = ComfyAssetProviderConfig.from_env(
        {
            "V7_ASSET_PROVIDER": "comfyui",
            "V7_COMFYUI_BASE_URL": "http://127.0.0.1:8188",
        }
    )
    assert config.enabled and config.base_url
    assert config.public_dict()["apiKeyConfigured"] is False

    service = AssetService(tmp_path / "cache", provider=comfy)
    request = AssetRequest(
        asset_id="bg_future",
        asset_type="bg_plate",
        prompt="Future ComfyUI plate",
        tags=["bg", "comfy"],
    )
    result = service.resolve(request)
    assert result.status == "missing"
    assert result.provider == "comfyui"
    # Phase 3B: configured workflow name 'alley_v1' is missing -> structured missing warning, no network.
    assert result.warning["code"] == "COMFYUI_WORKFLOW_MISSING"
    assert result.warning["workflow_or_model"] == "alley_v1"
    assert result.warning["license_note"] == "Local Comfy workflow test"
    assert result.artifact_path is None
    assert not (tmp_path / "cache" / "bg_plate").exists()
