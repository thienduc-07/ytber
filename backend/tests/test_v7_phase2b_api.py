"""
Phase 2B — Đợt 2 API tests (`backend/tests/test_v7_phase2b_api.py`).

Covers:
  - POST /pipeline/runs -> GET manifest + 06_qa_report.json -> rerun from Stage 2/5
  - Offline dry-run render stub (no MP4/Playwright/network) + 8 canonical stage files
  - Missing assets returned as warnings, never fake PNG/GLB fallback
  - 404 for unknown run_id, 400 for invalid start_stage / missing storyboard
  - 409 + clear QA fail payload when QA Gate blocks publish
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

from backend.director_v7 import pipeline as pipeline_module
from backend.main import app

PIPELINE_BASE = "/api/v1/director/v7/pipeline/runs"
STAGE_FILES = [
    "00_ingest.json",
    "01_director_plan.json",
    "02_assets.json",
    "03_voice_audio.json",
    "04_validate_build.json",
    "05_render.json",
    "06_qa_report.json",
    "07_publish.json",
]


def _minimal_storyboard(asset_requests: List[Dict[str, Any]] | None = None) -> Dict[str, Any]:
    sb: Dict[str, Any] = {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "phase2b_api_test",
        "title": "Phase 2B API Test",
        "genre": "explainer_general",
        "pacingMode": "fast_viral",
        "fps": 30,
        "world": {
            "zones": [
                {
                    "id": "z1",
                    "name": "API Test Zone",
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
                    "text": "Xin chào từ API pipeline Phase 2B.",
                },
                "camera": {"shotType": "crane_wide_3d"},
                "staging": [],
            }
        ],
    }
    if asset_requests:
        sb["assetRequests"] = asset_requests
    return sb


def _missing_asset_request() -> Dict[str, Any]:
    return {
        "asset_id": "bg_api_missing_plate",
        "asset_type": "bg_plate",
        "prompt": "Future painted alley background",
        "tags": ["bg", "alley"],
        "with_depth": True,
    }


@pytest.fixture
def api_pipeline_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    runs_dir = tmp_path / "pipeline_runs"
    monkeypatch.setenv("V7_PIPELINE_RUNS_DIR", str(runs_dir))
    monkeypatch.setenv("V7_ASSET_PROVIDER", "null")
    # Full app TestClient must not depend on local frontend build artifacts for unit tests.
    monkeypatch.setattr(pipeline_module, "_check_frontend_dist_freshness", lambda: None)
    return runs_dir


def test_pipeline_api_create_get_and_rerun_stage2_stage5(api_pipeline_env: Path):
    runs_dir = api_pipeline_env
    client = TestClient(app)
    storyboard = _minimal_storyboard([_missing_asset_request()])
    run_id = "api_flow_run"

    create_resp = client.post(
        PIPELINE_BASE,
        json={"storyboard": storyboard, "run_id": run_id},
    )
    assert create_resp.status_code == 200, create_resp.text
    created = create_resp.json()
    assert created["runId"] == run_id
    assert created["status"] == "completed"
    assert created["manifest"]["status"] == "completed"
    assert len(created["manifest"]["stages"]) == 8
    assert created["qaReport"]["passed"] is True
    assert created["qaReport"]["canPublish"] is True
    assert created["qaReport"]["audioDriftSec"] <= 0.05

    # Stage 2 missing asset is a warning visible in BOTH manifest and QA report.
    missing_manifest = created["manifest"]["missingAssets"]
    assert len(missing_manifest) == 1
    assert missing_manifest[0]["code"] == "ASSET_PROVIDER_UNAVAILABLE"
    assert missing_manifest[0]["assetId"] == "bg_api_missing_plate"
    missing_qa = created["qaReport"]["missingAssets"]
    assert len(missing_qa) == 1
    assert missing_qa[0]["code"] == "ASSET_PROVIDER_UNAVAILABLE"
    assert missing_qa[0]["assetId"] == "bg_api_missing_plate"
    assert created["qaReport"]["checks"]["assets"]["blocking"] is False

    run_dir = runs_dir / run_id
    assert (run_dir / "manifest.json").is_file()
    for filename in STAGE_FILES:
        assert (run_dir / filename).is_file(), f"Thiếu file stage: {filename}"
    assert list(run_dir.rglob("*.png")) == []
    assert list(run_dir.rglob("*.glb")) == []

    render_payload = json.loads((run_dir / "05_render.json").read_text(encoding="utf-8"))
    assert render_payload["renderMode"] == "dry_run_stub"
    assert render_payload["dryRun"] is True
    assert render_payload["outputMp4"] is None
    assert render_payload["renderExecuted"] is False
    assert render_payload["audioDriftSec"] == 0.0
    assert (run_dir / "07_publish.json").is_file()

    # GET returns manifest + QA report cleanly.
    get_resp = client.get(f"{PIPELINE_BASE}/{run_id}")
    assert get_resp.status_code == 200, get_resp.text
    got = get_resp.json()
    assert got["runId"] == run_id
    assert got["manifest"]["inputChecksum"] == created["manifest"]["inputChecksum"]
    assert got["manifest"]["missingAssets"][0]["assetId"] == "bg_api_missing_plate"
    assert got["qaReport"]["passed"] is True
    assert got["qaReport"]["missingAssets"][0]["code"] == "ASSET_PROVIDER_UNAVAILABLE"
    assert got["qaReportPath"] == str((run_dir / "06_qa_report.json").resolve())

    # Rerun from Stage 2 (assets): stages 0-1 preserved, stages 2-7 rerun.
    rerun2 = client.post(
        f"{PIPELINE_BASE}/{run_id}/rerun",
        json={"start_stage": 2},
    )
    assert rerun2.status_code == 200, rerun2.text
    rerun2_body = rerun2.json()
    manifest2 = rerun2_body["manifest"]
    assert manifest2["status"] == "completed"
    assert manifest2["rerunFromStage"] == 2
    assert [s["attempts"] for s in manifest2["stages"][:2]] == [1, 1]
    assert all(s["attempts"] == 2 for s in manifest2["stages"][2:])
    assert manifest2["stages"][2]["metadata"]["missingCount"] == 1
    assert rerun2_body["qaReport"]["passed"] is True
    assert rerun2_body["qaReport"]["missingAssets"][0]["assetId"] == "bg_api_missing_plate"
    assert manifest2["stages"][7]["status"] == "passed"

    # Rerun from Stage 5 (render): stages 0-4 preserved, stages 5-7 rerun.
    rerun5 = client.post(
        f"{PIPELINE_BASE}/{run_id}/rerun",
        json={"start_stage": 5},
    )
    assert rerun5.status_code == 200, rerun5.text
    rerun5_body = rerun5.json()
    manifest5 = rerun5_body["manifest"]
    assert manifest5["status"] == "completed"
    assert manifest5["rerunFromStage"] == 5
    assert [s["attempts"] for s in manifest5["stages"][:5]] == [1, 1, 2, 2, 2]
    assert [s["attempts"] for s in manifest5["stages"][5:]] == [3, 3, 3]
    assert manifest5["stages"][5]["metadata"]["renderMode"] == "dry_run_stub"
    assert manifest5["stages"][6]["status"] == "passed"
    assert manifest5["stages"][7]["status"] == "passed"
    assert rerun5_body["qaReport"]["checks"]["audio_drift"]["passed"] is True
    assert rerun5_body["qaReport"]["checks"]["assets"]["missingCount"] == 1

    # Legacy route still responds normally after adding pipeline routes.
    demos_resp = client.get("/api/v1/director/v7/demos")
    assert demos_resp.status_code == 200
    assert len(demos_resp.json()["demos"]) >= 1


def test_pipeline_api_clean_errors_404_400_and_qa_block(
    api_pipeline_env: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runs_dir = api_pipeline_env
    client = TestClient(app)

    # 404 when run_id does not exist.
    missing_get = client.get(f"{PIPELINE_BASE}/does_not_exist")
    assert missing_get.status_code == 404
    assert "does_not_exist" in missing_get.json()["detail"]
    missing_rerun = client.post(
        f"{PIPELINE_BASE}/does_not_exist/rerun",
        json={"start_stage": 2},
    )
    assert missing_rerun.status_code == 404

    # 400 when storyboard is missing/invalid on create.
    bad_create = client.post(PIPELINE_BASE, json={"run_id": "missing_storyboard"})
    assert bad_create.status_code == 400
    assert "storyboard" in bad_create.json()["detail"].lower()

    storyboard = _minimal_storyboard([_missing_asset_request()])
    run_id = "api_error_run"
    create_resp = client.post(
        PIPELINE_BASE,
        json={"storyboard": storyboard, "run_id": run_id},
    )
    assert create_resp.status_code == 200, create_resp.text

    # 400 for out-of-range / malformed / missing start_stage.
    for payload in (
        {"start_stage": -1},
        {"start_stage": 8},
        {"start_stage": "not_a_stage"},
        {"start_stage": 2.5},
        {},
    ):
        resp = client.post(f"{PIPELINE_BASE}/{run_id}/rerun", json=payload)
        assert resp.status_code == 400, f"payload={payload} body={resp.text}"
        assert "start_stage" in resp.json()["detail"].lower() or "stage" in resp.json()["detail"].lower()

    # Invalid reruns must not mutate stage attempts.
    after_bad = client.get(f"{PIPELINE_BASE}/{run_id}").json()
    assert all(stage["attempts"] == 1 for stage in after_bad["manifest"]["stages"])

    # QA blocking (stale frontend/dist) prevents transition to Stage 7 publish.
    monkeypatch.setattr(
        pipeline_module,
        "_check_frontend_dist_freshness",
        lambda: "frontend/dist stale: API blocking test",
    )
    blocked_run_id = "api_qa_blocked_run"
    blocked_resp = client.post(
        PIPELINE_BASE,
        json={"storyboard": storyboard, "run_id": blocked_run_id},
    )
    assert blocked_resp.status_code == 409, blocked_resp.text
    blocked = blocked_resp.json()
    assert blocked["status"] == "blocked"
    assert blocked["blockingFailures"] == ["frontend_dist_freshness"]
    assert "frontend_dist_freshness" in blocked["detail"]
    assert "stale" in blocked["detail"]
    assert blocked["manifest"]["status"] == "blocked"
    assert blocked["manifest"]["blockedAtStage"] == "qa_gate"
    assert blocked["manifest"]["stages"][6]["status"] == "failed"
    assert blocked["manifest"]["stages"][7]["status"] == "pending"
    assert blocked["manifest"]["stages"][7]["attempts"] == 0
    assert blocked["qaReport"]["passed"] is False
    assert blocked["qaReport"]["canPublish"] is False
    assert blocked["qaReport"]["checks"]["frontend_dist_freshness"]["blocking"] is True
    blocked_dir = runs_dir / blocked_run_id
    assert (blocked_dir / "06_qa_report.json").is_file()
    assert not (blocked_dir / "07_publish.json").exists()

    # GET still exposes blocked manifest + QA report cleanly.
    get_blocked = client.get(f"{PIPELINE_BASE}/{blocked_run_id}")
    assert get_blocked.status_code == 200
    assert get_blocked.json()["manifest"]["status"] == "blocked"
    assert get_blocked.json()["qaReport"]["blockingFailures"] == ["frontend_dist_freshness"]

    # Rerun hitting the same QA blocking failure returns 409 + clear payload, still no publish.
    rerun_blocked = client.post(
        f"{PIPELINE_BASE}/{blocked_run_id}/rerun",
        json={"start_stage": 6},
    )
    assert rerun_blocked.status_code == 409, rerun_blocked.text
    rerun_body = rerun_blocked.json()
    assert rerun_body["status"] == "blocked"
    assert rerun_body["blockingFailures"] == ["frontend_dist_freshness"]
    assert "frontend_dist_freshness" in rerun_body["detail"]
    assert not (blocked_dir / "07_publish.json").exists()

    # Optional strict asset mode also blocks publish with explicit QA reason.
    monkeypatch.setattr(pipeline_module, "_check_frontend_dist_freshness", lambda: None)
    strict_run_id = "api_strict_assets_run"
    strict_resp = client.post(
        PIPELINE_BASE,
        json={
            "storyboard": storyboard,
            "run_id": strict_run_id,
            "strict_assets": True,
        },
    )
    assert strict_resp.status_code == 409, strict_resp.text
    strict_body = strict_resp.json()
    assert strict_body["status"] == "blocked"
    assert strict_body["blockingFailures"] == ["assets"]
    assert "assets" in strict_body["detail"]
    assert not (runs_dir / strict_run_id / "07_publish.json").exists()
