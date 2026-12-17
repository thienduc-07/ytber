"""
End-to-End Verification for Permanent V7 JSON Import Normalizer, Prompt Template,
Vietnamese HTTP 422 Error Formatting, and Gemini AI Auto-Adapt (`backend/tests/test_v7_normalizer.py`).

Runnable directly (`PYTHONPATH=. backend/.venv/bin/python backend/tests/test_v7_normalizer.py`)
AND automatically collected by `pytest`.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.director_v7.demos import build_demo_saigon_alley_v7, build_demo_wing_test_v7
from backend.director_v7.renderer import render_v7_frames_png
from backend.director_v7.schemas import StoryboardV7
from backend.main import app
from backend.v7_normalizer import format_pydantic_errors_vi


_EXTERNAL_AI_JSON_SAMPLE = {
    "schemaVersion": "7.0",
    "projectId": "ext_ai_submarine_test",
    "projectTitle": "Tàu Lặn Khám Phá Rãnh Mariana",
    "world": {
        "zones": [
            {
                "id": "zone_control_room",
                "name": "Phòng Điều Khiển Tàu Ngầm",
                "topology": "enclosed_box",  # String topology (external AI style!)
                "custom3DBlocks": [
                    {
                        "id": "sonar_console",
                        "label": "Bàn Radar Sonar",
                        "shape": "rounded_box",
                        "position": [0.0, 0.7, -2.0],
                        "scale": [2.8, 1.2, 1.0],
                        "color": "#1E293B",
                    }
                ],
                "customSvgSceneryLayers": [
                    {
                        "id": "sonar_backdrop",
                        "depth": "back",
                        "label": "Bản đồ đáy biển",
                        "svgMarkup": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 120"><rect x="4" y="4" width="232" height="112" rx="10" fill="#0F172A" stroke="#38BDF8" stroke-width="4"/><circle cx="120" cy="60" r="38" fill="none" stroke="#22C55E" stroke-width="3"/></svg>',
                    }
                ],
            },
            {
                "id": "zone_deep_trench",
                "name": "Rãnh Biển Sâu Mariana",
                "topology": "aerial_void",  # String topology!
                "custom3DBlocks": [
                    {
                        "id": "sub_hull",
                        "shape": "capsule",
                        "position": [0.0, 1.5, -1.5],
                        "scale": [1.0, 2.6, 1.0],
                        "color": "#FACC15",
                    }
                ],
            },
        ]
    },
    "characters": [
        {"id": "cap_hai", "name": "Thuyền trưởng Hải", "gender": "male", "headgear": "cap", "primaryColor": "#0369A1"},
        {"id": "dr_lan", "name": "Tiến sĩ Lan", "gender": "female", "voiceId": "vi-VN-HoaiMyNeural", "primaryColor": "#EC4899"},
    ],
    "scenes": [
        {
            "sceneId": "scene_01",
            "locationId": "zone_control_room",
            "durationSec": 8.4,  # Long >3.5s scene with multiple sentences -> MUST auto-split!
            "actors": [
                {"actorId": "cap_hai", "pos": [-0.8, 0.0, 1.5], "mood": "serious"},
                {"actorId": "dr_lan", "pos": [0.8, 0.0, 1.5], "mood": "curious"},
            ],
            "camera": {"shotType": "character_reaction"},
            "audio": {
                "bgmMood": "mystery_tense",
                "tracks": [
                    {
                        "type": "narrator",
                        "text": "Ở độ sâu mười một nghìn mét dưới Thái Bình Dương, ánh sáng mặt trời hoàn toàn biến mất. Con tàu lặn nhỏ bé chỉ dựa vào sóng sonar để dò đường giữa bóng tối đặc quánh.",
                        "durationSec": 5.8,
                    },
                    {
                        "type": "dialogue",
                        "speakerId": "dr_lan",
                        "text": "Áp suất bên ngoài vừa vượt ngưỡng một nghìn lần mặt biển rồi!",
                        "durationSec": 2.6,
                    },
                    {"type": "sfx", "name": "water_bubble_deep", "atNorm": 0.2},
                ],
            },
        },
        {
            "sceneId": "scene_02",
            "locationId": "zone_deep_trench",
            "durationSec": 7.6,
            "actors": [{"actorId": "cap_hai", "pos": [0.0, 0.0, 1.6], "mood": "shocked"}],
            "camera": {"shotType": "character_reaction"},
            "audio": {
                "tracks": [
                    {
                        "type": "narrator",
                        "text": "Bên ngoài lớp kính dày mười phân, dòng nước lạnh buốt ép chặt từng milimét vỏ thép. Bất ngờ một vệt sáng xanh kỳ lạ lướt ngang mũi tàu trong tích tắc.",
                        "durationSec": 5.2,
                    },
                    {
                        "type": "dialogue",
                        "speakerId": "cap_hai",
                        "text": "Giữ vững bánh lái, bật toàn bộ đèn pha phía trước ngay lập tức!",
                        "durationSec": 2.4,
                    },
                ]
            },
        },
        {
            "sceneId": "scene_03",
            "locationId": "zone_control_room",
            "durationSec": 6.4,
            "actors": [{"actorId": "dr_lan", "pos": [0.0, 0.0, 1.5], "mood": "amazed"}],
            "camera": {"shotType": "character_reaction"},
            "audio": {
                "tracks": [
                    {
                        "type": "narrator",
                        "text": "Thứ phát sáng dưới vực thẳm không phải quái vật, mà là cả một hệ sinh thái sinh vật phát quang chưa từng được con người ghi nhận trước đây.",
                        "durationSec": 6.4,
                    }
                ]
            },
        },
    ],
}


def test_import_native_v7_json_passes_all_checks():
    """(a) Native project V7 JSON imports cleanly (HTTP 200) and passes every V7 gate."""
    client = TestClient(app)
    for builder in (build_demo_wing_test_v7, build_demo_saigon_alley_v7):
        raw = builder("YTBER")
        resp = client.post("/api/v1/director/v7/validate", json={"storyboard": raw})
        assert resp.status_code == 200, f"Native V7 import failed: {resp.status_code} {resp.text}"
        body = resp.json()
        sb = body["storyboard"]
        variety = body["shotVariety"]
        assert len(sb["beats"]) >= 3
        assert variety["passed"] is True
        assert variety["spatialRatio"] >= 0.60
        assert variety["maxConsecutiveSameShot"] <= 2


def test_import_external_ai_json_scenes_actors_audio_tracks_string_topology():
    """
    (b) External AI JSON (`schemaVersion`, `scenes`, `sceneId`, `actors`, `audio.tracks`,
    `custom3DBlocks`, `customSvgSceneryLayers`, string `topology`) imports cleanly via BOTH
    `/api/v1/director/v7/validate` AND `/api/v7/import`, auto-splits into 1.5–2.8s V7 beats,
    passes `3D Spatial/Mechanism >= 60%`, locks narrator lip-sync, and renders real WebGL frames!
    """
    client = TestClient(app)
    for endpoint in ("/api/v1/director/v7/validate", "/api/v7/import"):
        resp = client.post(endpoint, json={"storyboard": _EXTERNAL_AI_JSON_SAMPLE})
        assert resp.status_code == 200, f"{endpoint} failed: {resp.status_code} {resp.text}"
        body = resp.json()
        sb = body["storyboard"]
        variety = body["shotVariety"]
        norm = body["normalization"]

        # 1. Auto-split 3 long scenes -> many snappy V7 beats (`has beats`!)
        assert norm["normalized"] is True
        assert norm["sourceSceneCount"] == 3
        assert len(sb["beats"]) >= 7, f"Expected long scenes to auto-split into >=7 beats, got {len(sb['beats'])}"
        assert "3 scenes" in norm["summary"] and "beats" in norm["summary"]

        # 2. String `topology` expanded into real TopologySpecV7 objects
        z0 = sb["world"]["zones"][0]
        z1 = sb["world"]["zones"][1]
        assert isinstance(z0["topology"], dict) and z0["topology"]["type"] == "enclosed_box"
        assert isinstance(z1["topology"], dict) and z1["topology"]["type"] == "aerial_void"
        # `custom3DBlocks` & `customSvgSceneryLayers` converted into `objects3D` & `backdropLayers`
        obj_ids = {o["id"] for o in z0["objects3D"]}
        assert "sonar_console" in obj_ids
        assert any("sonar_backdrop" in oid for oid in obj_ids)
        assert len(z0.get("backdropLayers") or []) == 1

        # 3. Beat durations in crisp V7 pacing & strict narrator lip-sync lock
        narrator_count = 0
        dialogue_count = 0
        for b in sb["beats"]:
            assert 1.4 <= float(b["durationSec"]) <= 3.5, f"Beat {b['beatId']} duration out of V7 rhythm: {b['durationSec']}"
            sp = b["speech"]
            if sp["mode"] == "narrator":
                narrator_count += 1
                assert sp["speakerId"] is None
                assert sp["lipSyncTargetId"] is None
            else:
                dialogue_count += 1
                assert sp["speakerId"] in ("cap_hai", "dr_lan")
                assert sp["lipSyncTargetId"] == sp["speakerId"]
        assert narrator_count >= 5
        assert dialogue_count == 2

        # 4. Shot variety strictly >= 60% 3D Spatial/Mechanism & max consecutive <= 2
        assert variety["passed"] is True, f"Shot variety failed after normalization: {variety}"
        assert variety["spatialRatio"] >= 0.60
        assert variety["maxConsecutiveSameShot"] <= 2

    # 5. Confirm normalized external AI storyboard renders REAL Three.js WebGL frames with ZERO errors!
    normalized_sb = client.post("/api/v1/director/v7/validate", json={"storyboard": _EXTERNAL_AI_JSON_SAMPLE}).json()["storyboard"]
    rendered = render_v7_frames_png(
        normalized_sb,
        [normalized_sb["beats"][0]["startSec"] + 0.5, normalized_sb["beats"][-1]["startSec"] + 0.5],
        width=360,
        height=640,
    )
    assert rendered["consoleErrors"] == [], f"WebGL errors rendering normalized external JSON: {rendered['consoleErrors']}"
    assert len(rendered["frames"]) == 2


def test_v7_prompt_template_endpoints_sync_with_schemas():
    """`GET /api/v7/prompt-template` & `/api/v1/director/v7/prompt-template` sync live with `schemas.py`."""
    client = TestClient(app)
    for url in ("/api/v7/prompt-template?topic=Lỗ+đen+vũ+trụ", "/api/v1/director/v7/prompt-template"):
        r = client.get(url)
        assert r.status_code == 200
        body = r.json()
        assert "enclosed_box" in body["prompt"]
        assert "extrude_svg" in body["prompt"]
        assert "diegetic_screen" in body["prompt"]
        assert "snap_in_half" in body["prompt"]
        assert "lipSyncTargetId" in body["prompt"]
        # Sample JSON returned by prompt endpoint MUST itself validate cleanly through `StoryboardV7`!
        parsed = StoryboardV7.model_validate(body["sampleJson"])
        assert len(parsed.beats) >= 2


def test_v7_validation_error_returns_vietnamese_http_422_and_supports_ai_auto_adapt(monkeypatch):
    """Pydantic `ValidationError` NEVER triggers HTTP 500 — formats Vietnamese 422 AND supports Gemini AI Auto-Adapt."""
    # 1. Verify Vietnamese formatter directly
    try:
        StoryboardV7.model_validate({"engine": "invalid_engine", "beats": [{"beatId": "b1", "zoneId": "z1", "durationSec": 999}]})
    except ValidationError as exc:
        vi = format_pydantic_errors_vi(exc)
        assert "detail" in vi and len(vi["errors"]) >= 1
        assert any("engine" in e["field"] or "durationSec" in e["field"] for e in vi["errors"])

    # 2. Verify endpoint catches ValidationError -> calls Gemini AI Auto-Adapt fallback -> returns HTTP 200!
    import backend.routers.director_v7 as r_v7

    real_validate = r_v7.validate_v7_with_normalization
    call_counter = {"n": 0}

    def _flaky_first_call(payload, channel_brand=None, auto_diversify_shots=False):
        call_counter["n"] += 1
        if call_counter["n"] == 1:
            # Force a real Pydantic ValidationError on first pass to exercise fallback cleanly
            StoryboardV7.model_validate({"engine": "bad_value_forcing_fallback"})
        return real_validate(payload, channel_brand=channel_brand, auto_diversify_shots=auto_diversify_shots)

    async def _mock_gemini_adapt(raw_json, error_summary, channel_brand="YTBER", timeout_sec=28.0):
        return build_demo_wing_test_v7(channel_brand)

    monkeypatch.setattr(r_v7, "validate_v7_with_normalization", _flaky_first_call)
    monkeypatch.setattr(r_v7, "ai_auto_adapt_to_v7_with_gemini", _mock_gemini_adapt)

    client = TestClient(app)
    r_ok = client.post("/api/v1/director/v7/validate", json={"storyboard": {"broken": True}, "enableAiAutoAdapt": True})
    assert r_ok.status_code == 200
    assert r_ok.json()["normalization"]["usedAiAutoAdapt"] is True

    # 3. When AI Auto-Adapt is disabled, returns clean Vietnamese HTTP 422 (NEVER HTTP 500!)
    call_counter["n"] = 0
    r_422 = client.post("/api/v1/director/v7/validate", json={"storyboard": {"broken": True}, "enableAiAutoAdapt": False})
    assert r_422.status_code == 422
    assert isinstance(r_422.json().get("errors"), list) and len(r_422.json()["errors"]) >= 1


if __name__ == "__main__":
    test_import_native_v7_json_passes_all_checks()
    test_import_external_ai_json_scenes_actors_audio_tracks_string_topology()
    test_v7_prompt_template_endpoints_sync_with_schemas()
    print("ALL V7 NORMALIZER & PROMPT TEMPLATE CHECKS PASSED!")
