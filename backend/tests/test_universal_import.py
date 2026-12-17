"""
Mandatory Universal 2D + 3D Import Regression Test Suite (`backend/tests/test_universal_import.py`).

Verifies 100% PASS across all 4 required scenarios:
  1. Legacy 2D JSON import -> HTTP 200 cleanly, zero errors.
  2. Native 3D V7 JSON import -> HTTP 200, passes full V7 checks (`>= 60%` 3D Spatial/Mechanism, max streak `<= 2`).
  3. Wild external AI text (prose before/after, non-JSON first markdown fence, ```json block,
     `scenes` instead of `beats`, `//` comments, trailing commas, missing camera/VFX/duration,
     numeric stats & terms) imported into BOTH **2D** (`/api/v1/director/v2/import-json`)
     AND **3D** (`/api/v1/director/v7/validate`):
       - Both return HTTP 200 with zero errors!
       - Both generate strict narrator lip-sync lock + distinct dialogue voice metadata,
         Kinetic Subtitle `highlightWords`, glassmorphism `explainerOverlays` (`stat_counter`,
         `definition_card`, `chapter_stamp`, `callout_badge`), and subtle Mood VFX/SFX presets!
       - 3D normalized storyboard renders real Playwright WebGL frames cleanly!
  4. Top-level JSON array `[...]` wrapping, `GET /api/prompt-blueprint?mode=2d|3d`, and clean
     Vietnamese HTTP 422 on completely empty/garbage input (NEVER HTTP 500!).
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from backend.core.json_extractor import extract_json_from_text
from backend.director_v7.demos import build_demo_wing_test_v7
from backend.director_v7.renderer import render_v7_frames_png
from backend.main import app


# Scenario 3: Wild messy external AI output that previously crashed 2D with HTTP 400!
_WILD_EXTERNAL_AI_TEXT = """
Dưới đây là kịch bản mình vừa thiết kế cho bạn (lưu ý bạn có thể đổi tên {channel} tùy ý):

```text
Mẹo nhỏ: Hãy giữ giọng đọc tự nhiên ở tốc độ vừa phải.
```

```json
{
  // Kịch bản ngoài do AI tạo, dùng `scenes` thay vì `beats`, có trailing comma & thiếu camera/VFX!
  "schemaVersion": "7.0",
  "title": "Bí Ẩn Lực Nâng 150 Phần Trăm",
  "zones": [
    {
      "id": "z_hangar",
      "name": "Nhà xưởng thử nghiệm",
      "topology": "enclosed_box", // topology dạng chuỗi đơn!
    },
    {
      "id": "z_sky",
      "name": "Bầu trời khí động học",
      "topology": "aerial_void",
    },
  ],
  "actors": [
    {"id": "eng_minh", "name": "Kỹ sư Minh", "gender": "male"},
    {"id": "pilot_lan", "name": "Phi công Lan", "gender": "female"},
  ],
  "scenes": [
    {
      "sceneId": "sc_1",
      "locationId": "z_hangar",
      "durationSec": 7.5,
      "actors": [{"actorId": "eng_minh", "pos": [0, 0, 1.5]}],
      "audio": {
        "tracks": [
          {
            "type": "narrator",
            "text": "Bạn có biết cánh máy bay có thể chịu tải trọng vượt 150% mà không hề gãy? Trong nhà thử nghiệm khổng lồ, áp suất thử nghiệm được đẩy lên cực hạn.",
            "durationSec": 5.2,
          },
          {
            "type": "dialogue",
            "speakerId": "pilot_lan",
            "text": "Lực nâng khí động giữ toàn bộ thân máy bay lướt êm trên mây!",
            "durationSec": 2.3,
          },
        ],
      },
    },
    {
      "sceneId": "sc_2",
      "locationId": "z_sky",
      "durationSec": 6.4,
      "actors": [{"actorId": "pilot_lan", "pos": [0, 0, 1.5]}],
      "audio": {
        "tracks": [
          {
            "type": "narrator",
            "text": "Bất ngờ hơn, sự thật là độ cong hơn 7 mét giúp triệt tiêu hoàn toàn cơn gió giật khủng khiếp trên tầng mây cao.",
            "durationSec": 6.4,
          },
        ],
      },
    },
  ],
}
```

Hy vọng kịch bản này hữu ích cho video của bạn!
"""


def test_1_import_native_legacy_2d_json_succeeds():
    """Scenario 1: Legacy 2D Storyboard V2 JSON imports cleanly with zero errors."""
    client = TestClient(app)
    legacy_2d = {
        "version": "2.0",
        "storyId": "reg_2d_native",
        "title": "Sóng Ma Giao Thông 2D",
        "genre": "explainer_traffic_city",
        "pacingMode": "fast_viral",
        "world": {
            "zones": [
                {
                    "id": "z_city",
                    "name": "Đại lộ",
                    "theme": "city_street",
                    "shellType": "outdoor_urban",
                    "lightingMood": "golden_daylight",
                    "skyStyle": "day_gradient",
                    "props": [],
                }
            ]
        },
        "cast": [{"id": "c_driver", "name": "Tài xế", "voiceId": "vi-VN-NamMinhNeural"}],
        "beats": [
            {
                "beatId": "b1",
                "beatIndex": 0,
                "zoneId": "z_city",
                "durationSec": 2.2,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Chỉ một cú phanh nhẹ cũng tạo ra sóng ma giao thông dài 5 km.",
                },
                "camera": {"moveType": "dolly_in", "framing": "wide_establishing"},
                "staging": [{"characterId": "c_driver", "localPos": [0, 0, 1.2], "pose": "neutral"}],
            },
            {
                "beatId": "b2",
                "beatIndex": 1,
                "zoneId": "z_city",
                "durationSec": 2.3,
                "speech": {
                    "mode": "dialogue",
                    "speakerId": "c_driver",
                    "lipSyncTargetId": "c_driver",
                    "text": "Sao mới nhấp thắng chút xíu mà cả đường đã kẹt cứng vậy!",
                },
                "camera": {"moveType": "smooth_fly_pan", "framing": "medium_chest"},
                "staging": [{"characterId": "c_driver", "localPos": [0, 0, 1.2], "pose": "shocked_sweat"}],
            },
        ],
    }

    r = client.post("/api/v1/director/v2/import-json", json={"raw_json_text": json.dumps(legacy_2d, ensure_ascii=False)})
    assert r.status_code == 200, f"2D native import failed: {r.status_code} {r.text}"
    body = r.json()
    sb = body["storyboard"]
    assert len(sb["beats"]) == 2
    assert sb["beats"][0]["speech"]["lipSyncTargetId"] is None
    assert sb["beats"][1]["speech"]["lipSyncTargetId"] == "c_driver"
    # Auto-Director enriched 2D beats with highlightWords, moodPreset, moodVfx & explainerOverlays!
    assert len(sb["beats"][0].get("highlightWords") or []) >= 1
    assert sb["beats"][0].get("moodPreset") == "hook_curious"
    assert isinstance(sb["beats"][0].get("moodVfx"), dict)
    assert isinstance(sb["beats"][0].get("vfx"), list)  # Strict 2D schema compatibility preserved!
    assert body["importReport"]["explainerOverlayCount"] >= 1


def test_2_import_native_3d_v7_json_passes_all_v7_checks():
    """Scenario 2: Native 3D V7 JSON passes validation, Shot Variety, and Auto-Director enrichment."""
    client = TestClient(app)
    raw_v7 = build_demo_wing_test_v7("YTBER")
    r = client.post("/api/v1/director/v7/validate", json={"storyboard": raw_v7, "autoDirector": True, "enableExplainer": True})
    assert r.status_code == 200, f"3D V7 native import failed: {r.status_code} {r.text}"
    body = r.json()
    sb = body["storyboard"]
    variety = body["shotVariety"]
    norm = body["normalization"]
    assert len(sb["beats"]) >= 6
    assert variety["passed"] is True
    assert variety["spatialRatio"] >= 0.60
    assert variety["maxConsecutiveSameShot"] <= 2
    assert norm["explainerOverlayCount"] >= 1
    assert len(norm["moodPresetsApplied"]) >= 2


def test_3_wild_external_ai_json_imports_into_both_2d_and_3d_cleanly():
    """
    Scenario 3: Same messy external AI text (prose + non-JSON first fence + ```json + `//` comments
    + trailing commas + `scenes` + `actors` + `audio.tracks` + missing camera/VFX) imports into
    BOTH 2D and 3D with HTTP 200, strict lip-sync, Kinetic highlightWords, Explainer Overlays,
    Mood VFX/SFX, and real Playwright WebGL rendering!
    """
    client = TestClient(app)

    # A. Import into 2D Pipeline (`/api/v1/director/v2/import-json`)
    r_2d = client.post(
        "/api/v1/director/v2/import-json",
        json={"raw_json_text": _WILD_EXTERNAL_AI_TEXT, "auto_director": True, "enable_explainer": True},
    )
    assert r_2d.status_code == 200, f"2D wild AI import failed: {r_2d.status_code} {r_2d.text}"
    b2d = r_2d.json()
    sb_2d = b2d["storyboard"]
    rep_2d = b2d["importReport"]
    assert len(sb_2d["beats"]) >= 4
    assert rep_2d["explainerOverlayCount"] >= 2
    assert len(rep_2d["moodPresetsApplied"]) >= 2
    for bt in sb_2d["beats"]:
        assert bt.get("moodPreset") is not None
        assert isinstance(bt.get("moodVfx"), dict)
        assert isinstance(bt.get("vfx"), list)  # 2D `vfx` remains array!
        if bt["speech"]["mode"] == "narrator":
            assert bt["speech"]["lipSyncTargetId"] is None
        else:
            assert bt["speech"]["lipSyncTargetId"] == "pilot_lan"
    # Verify female dialogue voice preserved in 2D cast!
    lan_2d = next(c for c in sb_2d["cast"] if c["id"] == "pilot_lan")
    assert lan_2d["voiceId"] == "vi-VN-HoaiMyNeural"

    # B. Import the EXACT SAME wild text into 3D V7 Pipeline (`/api/v1/director/v7/validate`)
    r_3d = client.post(
        "/api/v1/director/v7/validate",
        json={"raw_json_text": _WILD_EXTERNAL_AI_TEXT, "autoDirector": True, "enableExplainer": True},
    )
    assert r_3d.status_code == 200, f"3D V7 wild AI import failed: {r_3d.status_code} {r_3d.text}"
    b3d = r_3d.json()
    sb_3d = b3d["storyboard"]
    var_3d = b3d["shotVariety"]
    norm_3d = b3d["normalization"]
    assert len(sb_3d["beats"]) >= 4
    assert var_3d["passed"] is True
    assert var_3d["spatialRatio"] >= 0.60
    assert var_3d["maxConsecutiveSameShot"] <= 2
    assert norm_3d["explainerOverlayCount"] >= 2
    assert len(norm_3d["moodPresetsApplied"]) >= 2

    # Confirm 1+ stat_counter or definition_card/chapter_stamp explainer overlay exists
    all_ov_types = {
        ov["type"]
        for bt in sb_3d["beats"]
        for ov in (bt.get("explainerOverlays") or [])
    }
    assert len(all_ov_types) >= 2 and ("stat_counter" in all_ov_types or "definition_card" in all_ov_types)

    # Confirm real Playwright WebGL renders the enriched 3D storyboard (with Mood VFX + Explainer Overlays + Kinetic Subtitles!)
    rendered = render_v7_frames_png(
        sb_3d,
        [sb_3d["beats"][0]["startSec"] + 0.6, sb_3d["beats"][-1]["startSec"] + 0.6],
        width=360,
        height=640,
    )
    assert rendered["consoleErrors"] == [], f"WebGL errors rendering enriched 3D storyboard: {rendered['consoleErrors']}"


def test_4_top_level_array_blueprint_api_and_clean_422_errors():
    """Top-level JSON array `[...]` wraps cleanly, `/api/prompt-blueprint?mode=2d|3d` works, garbage returns clean 422."""
    # 1. Top-level array auto-wrap in `json_extractor`
    arr_text = """
    Đây là danh sách cảnh:
    ```json
    [
      {"sceneId": "a1", "text": "Cảnh 1 có tốc độ 300 km/h.", "durationSec": 2.4},
      {"sceneId": "a2", "text": "Cảnh 2 bất ngờ rẽ hướng!", "durationSec": 2.2},
    ]
    ```
    """
    extracted, notes = extract_json_from_text(arr_text)
    assert isinstance(extracted, dict) and isinstance(extracted.get("scenes"), list) and len(extracted["scenes"]) == 2
    assert len(notes) >= 1

    client = TestClient(app)

    # Both 2D and 3D import top-level array cleanly!
    assert client.post("/api/v1/director/v2/import-json", json={"raw_json_text": arr_text}).status_code == 200
    assert client.post("/api/v1/director/v7/validate", json={"raw_json_text": arr_text}).status_code == 200

    # 2. Unified `GET /api/prompt-blueprint?mode=2d|3d`
    for mode in ("2d", "3d"):
        r = client.get(f"/api/prompt-blueprint?mode={mode}&topic=Hố+đen")
        assert r.status_code == 200
        bp = r.json()
        assert bp["mode"] == mode
        assert "stat_counter" in bp["prompt"]
        assert "hook_curious" in bp["prompt"]
        assert len(bp["moodPresets"]) == 7

    # 3. Empty/garbage input returns friendly Vietnamese HTTP 422 (NEVER HTTP 500!)
    r_bad_2d = client.post("/api/v1/director/v2/import-json", json={"raw_json_text": "chỉ có chữ thường không có json"})
    assert r_bad_2d.status_code == 422
    assert "Không tìm thấy" in r_bad_2d.json()["detail"]

    r_bad_3d = client.post("/api/v1/director/v7/validate", json={"raw_json_text": "không hề có json nào cả", "enableAiAutoAdapt": False})
    assert r_bad_3d.status_code == 422
    assert "Không tìm thấy" in r_bad_3d.json()["detail"]


def test_5_universal_shorts_v1_payload_and_list_dict_variants_never_crash():
    """
    Regression test for `'list' object has no attribute 'get'`:
    Tests full `UniversalShortsV1` JSON (`cast: [...]`, `world.zones: [...]`, `zones[].palette: [...]`,
    `beats[].voiceover`, `beats[].captions`, `beats[].explainerOverlay`, `beats[].visual.characters`,
    `beats[].vfx`, `beats[].sfx`) + dict-shaped `cast`/`zones` + list-shaped `palette` on legacy V2
    through BOTH Import 2D and Import 3D V7 -> 100% HTTP 200!
    """
    client = TestClient(app)

    universal_shorts_v1 = {
        "schemaVersion": "UniversalShortsV1",
        "title": "Hiệu Ứng Áp Suất 380 ATM",
        "world": {
            "zones": [
                {
                    "id": "z_lab",
                    "name": "Phòng Thí Nghiệm Đáy Biển",
                    "topology": "enclosed_box",
                    "palette": ["#0F172A", "#1E3A5F", "#FACC15", "#F8FAFC"],  # list[str] palette!
                },
                {
                    "id": "z_ocean",
                    "name": "Đáy Đại Dương",
                    "topology": "aerial_void",
                    "palette": ["#082F49", "#0C4A6E", "#38BDF8"],
                },
            ]
        },
        "cast": [
            {"id": "c_hero", "name": "Kỹ sư Minh", "gender": "male", "role": "protagonist"},
            {"id": "c_doc", "name": "Tiến sĩ Lan", "gender": "female", "role": "secondary"},
        ],
        "beats": [
            {
                "beatId": "b1",
                "zoneId": "z_lab",
                "durationSec": 2.4,
                "voiceover": {"mode": "narrator", "text": "Áp suất dưới đáy biển đạt mốc 380 ATM chỉ trong tích tắc!"},
                "captions": {"text": "Áp suất 380 ATM", "highlightWords": ["380", "ATM"]},
                "explainerOverlay": {"type": "stat_counter", "label": "ÁP SUẤT", "value": 380, "unit": "ATM"},
                "visual": {
                    "shotType": "crane_wide_3d",
                    "characters": [{"id": "c_hero", "position": [0, 0, 1.5], "expression": "shocked"}],
                },
                "vfx": [{"type": "vignette", "strength": 0.22}],
                "sfx": [{"kind": "hydraulic_tension", "atNorm": 0.1}],
            },
            {
                "beatId": "b2",
                "zoneId": "z_ocean",
                "durationSec": 2.3,
                "voiceover": {"mode": "dialogue", "speakerId": "c_doc", "text": "Vỏ tàu phải chịu lực nén gấp 380 lần mặt biển!"},
                "captions": ["Vỏ tàu chịu lực nén", "gấp 380 lần!"],
                "explainerOverlay": [{"type": "definition_card", "term": "ÁP SUẤT ĐÁY BIỂN", "description": "Cứ sâu 10m áp suất tăng thêm 1 ATM."}],
                "visual": {
                    "camera": {"shotType": "macro_detail_3d"},
                    "characters": ["c_doc"],
                },
                "vfx": {"vignette": 0.18, "bokehOpacity": 0.15},
                "sfx": "water_bubble_deep",
            },
            {
                "beatId": "b3",
                "zoneId": "z_lab",
                "durationSec": 2.2,
                "voiceover": "Bất ngờ hơn, chính hình cầu titan giúp tàu lặn đứng vững giữa vực thẳm.",
                "visual": {"shotType": "scale_compare_3d", "characters": {"c_hero": {"position": [0, 0, 1.4]}}},
                "sfx": {"kind": "stamp_thud", "atNorm": 0.2},
            },
        ],
    }

    # 1. Import UniversalShortsV1 into 2D -> HTTP 200
    r2d = client.post(
        "/api/v1/director/v2/import-json",
        json={"raw_json_text": json.dumps(universal_shorts_v1, ensure_ascii=False)},
    )
    assert r2d.status_code == 200, f"2D UniversalShortsV1 failed: {r2d.status_code} {r2d.text}"
    sb2 = r2d.json()["storyboard"]
    assert len(sb2["beats"]) == 3
    assert isinstance(sb2["world"]["zones"][0]["palette"], dict)
    assert sb2["world"]["zones"][0]["palette"]["accent"] == "#FACC15"
    assert sb2["beats"][0]["speech"]["lipSyncTargetId"] is None
    assert sb2["beats"][1]["speech"]["lipSyncTargetId"] == "c_doc"
    assert "380" in (sb2["beats"][0].get("highlightWords") or [])
    assert sb2["beats"][0]["explainerOverlays"][0]["type"] == "stat_counter"

    # 2. Import UniversalShortsV1 into 3D V7 -> HTTP 200
    r3d = client.post(
        "/api/v1/director/v7/validate",
        json={"storyboard": universal_shorts_v1},
    )
    assert r3d.status_code == 200, f"3D UniversalShortsV1 failed: {r3d.status_code} {r3d.text}"
    sb3 = r3d.json()["storyboard"]
    assert len(sb3["beats"]) == 3
    assert r3d.json()["shotVariety"]["passed"] is True
    assert sb3["beats"][0]["speech"]["lipSyncTargetId"] is None
    assert sb3["beats"][1]["speech"]["lipSyncTargetId"] == "c_doc"
    assert sb3["beats"][0]["explainerOverlays"][0]["type"] == "stat_counter"

    # 3. Direct regression check for `palette: [...]` inside legacy V2 (exact bug in director_v2.py:1309 & schemas.py:530!)
    legacy_with_list_palette = {
        "version": "2.0",
        "title": "List Palette Legacy Repro",
        "world": {
            "zones": [
                {
                    "id": "z1",
                    "name": "Street",
                    "theme": "city_street",
                    "palette": ["#1E293B", "#475569", "#FACC15"],
                    "props": [],
                }
            ]
        },
        "cast": {"characters": [{"id": "c1", "name": "Minh"}]},
        "beats": [
            {
                "beatId": "b1",
                "zoneId": "z1",
                "durationSec": 2.2,
                "speech": {"mode": "narrator", "text": "Thử nghiệm bảng màu dạng danh sách."},
                "camera": {"moveType": "dolly_in", "framing": "wide_establishing"},
                "staging": [{"characterId": "c1", "localPos": [0, 0, 1.2], "appearanceOverride": ["hat"]}],
            }
        ],
    }
    assert client.post("/api/v1/director/v2/import-json", json={"raw_json_text": json.dumps(legacy_with_list_palette)}).status_code == 200
    assert client.post("/api/v1/director/v7/validate", json={"storyboard": legacy_with_list_palette}).status_code == 200


def test_6_prompt_blueprint_sample_json_roundtrips_100_percent():
    """`GET /api/prompt-blueprint?mode=2d|3d` sampleJson MUST import cleanly back into BOTH 2D & 3D endpoints."""
    client = TestClient(app)

    bp_2d = client.get("/api/prompt-blueprint?mode=2d").json()
    r_2d_back = client.post(
        "/api/v1/director/v2/import-json",
        json={"raw_json_text": json.dumps(bp_2d["sampleJson"], ensure_ascii=False)},
    )
    assert r_2d_back.status_code == 200, f"2D blueprint round-trip failed: {r_2d_back.text}"

    bp_3d = client.get("/api/prompt-blueprint?mode=3d").json()
    r_3d_back = client.post(
        "/api/v1/director/v7/validate",
        json={"storyboard": bp_3d["sampleJson"]},
    )
    assert r_3d_back.status_code == 200, f"3D blueprint round-trip failed: {r_3d_back.text}"
    assert r_3d_back.json()["shotVariety"]["passed"] is True

    # Cross-mode round-trip: 3D sampleJson into 2D & 2D sampleJson into 3D!
    assert client.post("/api/v1/director/v2/import-json", json={"raw_json_text": json.dumps(bp_3d["sampleJson"], ensure_ascii=False)}).status_code == 200
    assert client.post("/api/v1/director/v7/validate", json={"storyboard": bp_2d["sampleJson"]}).status_code == 200

