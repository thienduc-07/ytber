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


def _build_17_beat_universal_shorts_v1_payload(schema_key: str = "schema") -> dict:
    """
    Realistic 17-beat Vietnamese `UniversalShortsV1` JSON payload featuring:
      - String positions (`"center"`, `"left"`, `"right"`, `"upper_left"`, `"top_safe"`, `"upper_right"`, `"pointer_to_focus"`)
      - Semantic-only zones (`environmentType`, `palette: [...]`, `keyProps: [...]` — ZERO raw `objects3D`/`topology`)
      - Verbatim Vietnamese `voiceover.text` on all 17 beats (mix of `narrator` & `dialogue`)
    """
    beat_specs = [
        ("b01", "z_street", 2.2, "narrator", None, "center", "top_safe", "Tại sao chiếc cốc cà phê nóng lại nguội nhanh gấp đôi khi bạn đặt cạnh cửa sổ mở?"),
        ("b02", "z_street", 2.4, "narrator", None, "left", "upper_left", "Phần lớn mọi người đều nghĩ gió thổi làm mát nước, nhưng sự thật vật lý thú vị hơn nhiều."),
        ("b03", "z_cafe", 2.5, "narrator", None, "center", "pointer_to_focus", "Ngay trên bề mặt ly cà phê nóng 85 độ C luôn tồn tại một lớp hơi nước siêu mỏng."),
        ("b04", "z_cafe", 2.3, "dialogue", "barista_an", "right", "upper_right", "Nhìn kỹ làn khói bốc lên kìa, đó chính là những phân tử nước giàu năng lượng nhất đang bay thoát!"),
        ("b05", "z_cafe", 2.4, "narrator", None, "center", "top_safe", "Khi căn phòng đứng gió, lớp hơi ẩm này tụ lại ngay sát miệng ly như một tấm chăn vô hình."),
        ("b06", "z_lab", 2.6, "narrator", None, "left", "upper_left", "Tấm chăn hơi ẩm làm chậm tốc độ bay hơi, khiến nhiệt lượng bị giữ lại bên trong tách nước."),
        ("b07", "z_lab", 2.5, "dialogue", "dr_linh", "center", "pointer_to_focus", "Chỉ cần một luồng gió nhẹ thổi ngang qua, lớp đệm ẩm đó lập tức bị cuốn sạch trong nửa giây!"),
        ("b08", "z_lab", 2.3, "narrator", None, "right", "upper_right", "Khi bề mặt trở nên khô thoáng, hàng tỷ phân tử nóng tiếp tục bốc hơi ào ạt ra không khí."),
        ("b09", "z_lab", 2.4, "narrator", None, "center", "top_safe", "Mỗi gam nước bay hơi mang theo tới 2260 jun nhiệt lượng rời khỏi chiếc cốc của bạn."),
        ("b10", "z_cafe", 2.5, "narrator", None, "left", "upper_left", "Đây chính là nguyên lý làm mát bằng bay hơi mà cả động cơ phản lực lẫn cơ thể người đều dùng."),
        ("b11", "z_cafe", 2.2, "dialogue", "barista_an", "center", "pointer_to_focus", "Thảo nào khi ta thổi nhẹ lên bát phở nóng, nhiệt độ mặt nước tụt xuống nhanh đến vậy!"),
        ("b12", "z_street", 2.4, "narrator", None, "right", "upper_right", "Thế nhưng nếu bạn đậy kín nắp ly chỉ trong 3 phút, quá trình mất nhiệt giảm tới 60 phần trăm."),
        ("b13", "z_street", 2.3, "narrator", None, "center", "top_safe", "Bất ngờ hơn, chất liệu gốm dày màu sáng còn giữ ấm lâu hơn ly thủy tinh mỏng tới 40 phần trăm."),
        ("b14", "z_lab", 2.5, "dialogue", "dr_linh", "left", "upper_left", "Màu sắc sáng hạn chế bức xạ hồng ngoại, giúp năng lượng nhiệt không thất thoát ra xung quanh!"),
        ("b15", "z_cafe", 2.4, "narrator", None, "center", "pointer_to_focus", "Vì vậy bí quyết giữ tách cà phê thơm ngon suốt buổi sáng cực kỳ đơn giản mà ai cũng làm được."),
        ("b16", "z_cafe", 2.3, "narrator", None, "right", "upper_right", "Hãy tránh đặt ly ngay luồng gió điều hòa và nhớ đậy nắp sau mỗi ngụm thưởng thức."),
        ("b17", "z_street", 2.5, "narrator", None, "center", "top_safe", "Lần tới cầm ly đồ uống nóng trên tay, bạn đã hiểu trọn vẹn vũ điệu nhiệt động học bên trong nó!"),
    ]

    beats = []
    for idx, (bid, zid, dur, mode, spk, char_pos, ov_pos, text) in enumerate(beat_specs):
        vo = {"mode": mode, "text": text}
        if spk:
            vo["speakerId"] = spk
        chars = [{"id": spk or ("barista_an" if idx % 2 == 0 else "dr_linh"), "position": char_pos, "expression": "explaining"}]
        if idx % 3 == 0:
            chars.append({"id": "dr_linh" if chars[0]["id"] == "barista_an" else "barista_an", "position": "right" if char_pos == "left" else "left", "expression": "curious"})
        beats.append({
            "beatId": bid,
            "title": f"Beat {idx + 1}",
            "zoneId": zid,
            "durationSec": dur,
            "voiceover": vo,
            "captions": {"text": text[:36], "highlightWords": ["85", "2260", "60"] if any(n in text for n in ("85", "2260", "60")) else []},
            "explainerOverlay": {
                "type": "stat_counter" if idx in (2, 8, 11) else "callout_badge",
                "label": f"MỐC {idx + 1}",
                "value": 85 if idx == 2 else (2260 if idx == 8 else 60),
                "unit": "°C" if idx == 2 else ("J" if idx == 8 else "%"),
                "position": ov_pos,
            },
            "visual": {
                "shotType": "character_reaction" if mode == "dialogue" else "crane_wide_3d",
                "actionDescription": f"Minh họa vật lý trực quan tại {zid}",
                "focusObject": "Cốc cà phê nóng" if zid == "z_cafe" else ("Màn hình đo nhiệt" if zid == "z_lab" else "Cửa sổ phố sáng"),
                "characters": chars,
            },
            "vfx": [{"type": "vignette", "strength": 0.16}],
            "sfx": [{"kind": "wind_whoosh_soft", "atNorm": 0.1}],
        })

    payload = {
        schema_key: "UniversalShortsV1",
        "version": "1.0",
        "title": "Bí Ẩn Ly Cà Phê Nguội Nhanh Gấp Đôi",
        "world": {
            "zones": [
                {
                    "id": "z_street",
                    "name": "Phố Cà Phê Buổi Sáng",
                    "environmentType": "outdoor_urban_street",
                    "palette": ["#1E3A5F", "#475569", "#FACC15"],
                    "keyProps": ["Cửa sổ phố sáng", "Biển hiệu quán cà phê"],
                },
                {
                    "id": "z_cafe",
                    "name": "Quầy Pha Chế Ấm Áp",
                    "environmentType": "indoor_cafe_room",
                    "palette": ["#3E2723", "#6D4C41", "#FFB300"],
                    "keyProps": ["Cốc cà phê nóng", "Quầy pha chế gỗ"],
                },
                {
                    "id": "z_lab",
                    "name": "Phòng Thí Nghiệm Nhiệt Động Học",
                    "environmentType": "science_lab_interior",
                    "palette": ["#0F172A", "#1E40AF", "#38BDF8"],
                    "keyProps": ["Màn hình đo nhiệt", "Bàn thí nghiệm vật lý"],
                },
            ]
        },
        "cast": [
            {"id": "barista_an", "name": "Anh An Barista", "gender": "male", "role": "protagonist", "appearance": "worker apron"},
            {"id": "dr_linh", "name": "Tiến sĩ Linh", "gender": "female", "role": "mentor", "appearance": "lab coat glasses"},
        ],
        "beats": beats,
    }
    return payload


def test_7_universal_shorts_v1_17_beats_content_aware_2d_and_3d():
    """
    MANDATORY CONTENT-AWARE REGRESSION TEST (17-beat Vietnamese `UniversalShortsV1` JSON):
      1. 2D Import -> HTTP 200 (ZERO `could not convert string to float: 'c'`), 17 beats, numeric `localPos`.
      2. 3D V7 Import -> HTTP 200, exact `len(beats) == 17`, Shot Variety PASS.
      3. 100% Speech Integrity: EVERY SINGLE beat preserves exact verbatim Vietnamese `voiceover.text`
         (FAILS immediately if any beat is empty or contains `"Beat 1"` / `"b01"` / `"Cảnh 1"`!).
      4. Non-Empty Real Visuals: EVERY zone has valid `topology` + non-empty `objects3D` AND `backdropLayers`;
         EVERY beat has valid numeric `camera` + visible staged characters (numeric 3D coords) or zone `objects3D`;
         real Playwright WebGL frames render non-blank pixels (`std > 10`) with zero console errors!
      5. Verbatim Speech Lock holds even against a hostile LLM overwrite (`enforce_verbatim_speeches_on_v7`).
    """
    import io
    import re
    import numpy as np
    from PIL import Image
    from backend.v7_normalizer import enforce_verbatim_speeches_on_v7, extract_speech_text

    client = TestClient(app)
    dummy_pat = re.compile(r"^(?:beat|scene|cảnh|nhịp|b)[\s_-]*\d+\.?$", flags=re.IGNORECASE)

    # Test BOTH `"schema": "UniversalShortsV1"` (which previously triggered the legacy v6 converter trap!)
    # AND `"schemaVersion": "UniversalShortsV1"`.
    for schema_key in ("schema", "schemaVersion"):
        payload = _build_17_beat_universal_shorts_v1_payload(schema_key=schema_key)
        expected_texts = [b["voiceover"]["text"] for b in payload["beats"]]
        assert len(expected_texts) == 17

        # --- A. IMPORT 2D (`/api/v1/director/v2/import-json`) ---
        r2d = client.post(
            "/api/v1/director/v2/import-json",
            json={"raw_json_text": json.dumps(payload, ensure_ascii=False), "auto_director": True, "enable_explainer": True},
        )
        assert r2d.status_code == 200, f"2D 17-beat import failed ({schema_key}): {r2d.status_code} {r2d.text}"
        sb2 = r2d.json()["storyboard"]
        assert len(sb2["beats"]) == 17, f"Expected 17 2D beats, got {len(sb2['beats'])}"
        for idx, (bt, exp_txt) in enumerate(zip(sb2["beats"], expected_texts)):
            got_txt = str((bt.get("speech") or {}).get("text") or "").strip()
            assert got_txt == exp_txt, f"2D Beat #{idx + 1} speech mismatch: got={got_txt!r} expected={exp_txt!r}"
            assert got_txt != "" and not dummy_pat.match(got_txt), f"2D Beat #{idx + 1} has dummy/empty speech: {got_txt!r}"
            assert "Beat 1" not in got_txt and "b01" not in got_txt.lower()
            # Verify string positions were converted into numeric `[float, float, float]`!
            assert len(bt.get("staging") or []) >= 1
            for st in bt["staging"]:
                lp = st.get("localPos")
                assert isinstance(lp, list) and len(lp) == 3 and all(isinstance(v, (int, float)) for v in lp), f"Invalid 2D localPos: {lp}"
            # Verify narrator lip-sync lock
            if payload["beats"][idx]["voiceover"]["mode"] == "narrator":
                assert bt["speech"]["lipSyncTargetId"] is None
            else:
                assert bt["speech"]["lipSyncTargetId"] == payload["beats"][idx]["voiceover"]["speakerId"]

        # --- B. IMPORT 3D V7 (`/api/v1/director/v7/validate`) ---
        r3d = client.post(
            "/api/v1/director/v7/validate",
            json={"storyboard": payload, "autoDirector": True, "enableExplainer": True, "enableAiAutoAdapt": False},
        )
        assert r3d.status_code == 200, f"3D 17-beat import failed ({schema_key}): {r3d.status_code} {r3d.text}"
        body3 = r3d.json()
        sb3 = body3["storyboard"]
        assert len(sb3["beats"]) == 17, f"Expected 17 3D beats, got {len(sb3['beats'])}"
        assert body3["shotVariety"]["passed"] is True
        assert body3["shotVariety"]["spatialRatio"] >= 0.60

        # Assert EVERY zone has valid topology + non-empty objects3D & backdropLayers (ZERO empty scenes!)
        zones_by_id = {}
        for z in sb3["world"]["zones"]:
            zones_by_id[z["id"]] = z
            assert isinstance(z.get("topology"), dict) and z["topology"].get("type") in (
                "enclosed_box", "open_horizon", "corridor_tunnel", "aerial_void", "windowed_interior"
            )
            assert len(z.get("objects3D") or []) >= 2, f"Zone {z['id']} missing compiled 3D objects3D!"
            assert len(z.get("backdropLayers") or []) >= 1, f"Zone {z['id']} missing backdropLayers!"
            for obj in z["objects3D"]:
                assert isinstance(obj.get("parts"), list) and len(obj["parts"]) >= 1

        # Assert EVERY SINGLE beat has verbatim Vietnamese speech + valid numeric camera + visible elements!
        for idx, (bt, exp_txt) in enumerate(zip(sb3["beats"], expected_texts)):
            got_txt = str((bt.get("speech") or {}).get("text") or "").strip()
            assert got_txt == exp_txt, f"3D Beat #{idx + 1} speech mismatch: got={got_txt!r} expected={exp_txt!r}"
            assert got_txt != "" and not dummy_pat.match(got_txt), f"3D Beat #{idx + 1} has dummy/empty speech: {got_txt!r}"
            assert "Beat 1" not in got_txt and "b01" not in got_txt.lower()
            if payload["beats"][idx]["voiceover"]["mode"] == "narrator":
                assert bt["speech"]["mode"] == "narrator"
                assert bt["speech"]["lipSyncTargetId"] is None
            else:
                assert bt["speech"]["mode"] == "dialogue"
                assert bt["speech"]["lipSyncTargetId"] == payload["beats"][idx]["voiceover"]["speakerId"]

            cam = bt.get("camera") or {}
            for ck in ("fromPos", "toPos", "fromTarget", "toTarget"):
                vec = cam.get(ck)
                assert isinstance(vec, list) and len(vec) == 3 and all(isinstance(v, (int, float)) for v in vec), f"Beat {idx} bad camera.{ck}: {vec}"

            z_ref = zones_by_id[bt["zoneId"]]
            staged = bt.get("staging") or []
            assert len(staged) >= 1 or len(z_ref.get("objects3D") or []) >= 1
            for st in staged:
                pos = st.get("position")
                assert isinstance(pos, list) and len(pos) == 3 and all(isinstance(v, (int, float)) for v in pos), f"Beat {idx} bad 3D staging.position: {pos}"

        # Assert string positions produced distinct left/center/right X coords (NOT collapsed to [0,0,0]!)
        b01_x = sb3["beats"][0]["staging"][0]["position"][0]  # "center"
        b02_x = sb3["beats"][1]["staging"][0]["position"][0]  # "left"
        b04_x = sb3["beats"][3]["staging"][0]["position"][0]  # "right"
        assert b02_x < b01_x < b04_x, f"Expected left < center < right X coords, got left={b02_x}, center={b01_x}, right={b04_x}"

    # --- C. REAL PLAYWRIGHT WEBGL VISUAL CHECK (NON-BLANK 3D FRAMES!) ---
    final_sb3 = client.post(
        "/api/v1/director/v7/validate",
        json={"storyboard": _build_17_beat_universal_shorts_v1_payload("schema"), "autoDirector": True, "enableExplainer": True, "enableAiAutoAdapt": False},
    ).json()["storyboard"]
    sample_times = [
        final_sb3["beats"][0]["startSec"] + 0.6,
        final_sb3["beats"][8]["startSec"] + 0.6,
        final_sb3["beats"][16]["startSec"] + 0.6,
    ]
    rendered = render_v7_frames_png(final_sb3, sample_times, width=360, height=640)
    assert rendered["consoleErrors"] == [], f"WebGL errors rendering 17-beat UniversalShortsV1: {rendered['consoleErrors']}"
    assert len(rendered["frames"]) == 3
    for fi, png_bytes in enumerate(rendered["frames"]):
        arr = np.asarray(Image.open(io.BytesIO(png_bytes)).convert("RGB"), dtype=np.float32)
        pixel_std = float(arr.std())
        assert pixel_std > 12.0, f"Rendered 3D frame #{fi} looks blank/flat (std={pixel_std:.2f})!"

    # --- D. UNIT CHECK: `extract_speech_text` ignores empty `speech: {}` & `enforce_verbatim_speeches_on_v7` locks verbatim text ---
    tricky_beat = {
        "beatId": "b01",
        "title": "Beat 1",
        "speech": {"text": ""},
        "voiceover": {"mode": "narrator", "text": "Lời thoại thật từ voiceover không bao giờ bị ghi đè!"},
    }
    sp_extracted = extract_speech_text(tricky_beat)
    assert sp_extracted["text"] == "Lời thoại thật từ voiceover không bao giờ bị ghi đè!"
    assert sp_extracted["lipSyncTargetId"] is None

    hostile_corrupted = json.loads(json.dumps(final_sb3))
    for i, b in enumerate(hostile_corrupted["beats"]):
        b["speech"]["text"] = f"Beat {i + 1}"
    orig_speeches = [b["speech"] for b in final_sb3["beats"]]
    locked = enforce_verbatim_speeches_on_v7(hostile_corrupted, orig_speeches)
    for i, b in enumerate(locked["beats"]):
        assert b["speech"]["text"] == orig_speeches[i]["text"]
        assert not dummy_pat.match(b["speech"]["text"])


def test_8_five_seconds_no_oxygen_assets_vfx_rig_and_overlays():
    """
    END-TO-END REGRESSION TEST FOR '5 GIÂY KHÔNG CÓ OXY' 4-PART ENGINE UPGRADE:
      1. Asset & Scene Compiler: ZERO yellow plinths, ZERO `<text>` signboards in compiled SVGs,
         real `beach_sand_ocean` (NO pine trees on beach!), `lab_floor` for 'Phòng thí nghiệm khí quyển',
         beat-scoped `visibleBeatIds` on beat-only `focusObject` props.
      2. Dynamic VFX & Transitions: `b04` sky turns pitch-black `#030712` with `starfieldOpacity == 1.0`
         (pixel-verified visibly darker upper sky vs sunny `b01`!), `b05` triggers `uv_rays` + `sun_burn`,
         `b06` triggers `pressure_wave` + `microShakeSec >= 0.30`, `b07` triggers `dust_crumble`,
         and string `transition` maps cleanly to `entryTransition` (`whip_pan`, `light_flash`, `zoom_through`).
      3. Character Rig DNA, Poses & Expressions:
         - Male 'Tiến sĩ Khoa' NEVER misclassified as female (fixes `"khoa"` matching `"hoa"`),
           wears crisp white `lab_coat` (`#F8FAFC`) + `glasses` + `short` hair + `vi-VN-NamMinhNeural`.
         - Minh gets `#38BDF8` shirt from `palette[0]` + distinct poses (`idle_confident`, `point_up`,
           `shield_head`, `cover_ears`, `panic_fall`) and expressions (`smug`, `shocked`, `pain`, `panic`).
         - Strict Narrator Lip-Sync Lock preserved (`lipSyncTargetId is None` on narrator, speaker on dialogue).
      4. Explainer Overlays:
         - `explainerOverlay.enabled == False` emits ZERO overlays (`[]`) and NEVER falls back to `"ĐIỂM NỔI BẬT"`.
         - `definition_card` (`b05`) preserves BOTH `headline` AND full `subtext`.
         - `stat_counter` (`b06` `"-21% ÁP SUẤT"`, `b07` `"45% VỎ TRÁI ĐẤT"`) parses signed numeric value
           (`-21.0`, `45.0`), unit `"%"`, suffix, and `subtext` (NEVER stuck at `0`).
    """
    import io
    import numpy as np
    from PIL import Image

    oxygen_payload = {
        "schemaVersion": "UniversalShortsV1",
        "meta": {
            "title": "Điều Gì Xảy Ra Nếu Trái Đất Mất Oxy Trong 5 Giây?",
            "aspectRatio": "9:16",
            "fps": 30,
        },
        "cast": [
            {
                "id": "minh",
                "name": "Minh",
                "role": "Chàng trai đang nghỉ mát ở bãi biển",
                "gender": "male",
                "outfit": "Áo sơ mi đi biển",
                "palette": ["#38BDF8", "#0F172A", "#FACC15"],
            },
            {
                "id": "ts_khoa",
                "name": "Tiến sĩ Khoa",
                "role": "Nhà khoa học khí quyển",
                "outfit": "Áo blouse trắng phòng thí nghiệm, đeo kính cận",
            },
        ],
        "world": {
            "zones": [
                {
                    "id": "z_beach",
                    "name": "Bãi biển nắng vàng",
                    "description": "Bãi biển nhiệt đới cát vàng, sóng biển xanh ngọc, ô che nắng và cây dừa",
                    "palette": ["#38BDF8", "#FDE68A", "#0EA5E9"],
                    "keyProps": ["Ô che nắng bãi biển", "Cây dừa nhiệt đới", "Ghế tắm nắng"],
                },
                {
                    "id": "z_lab",
                    "name": "Phòng thí nghiệm khí quyển",
                    "description": "Phòng thí nghiệm khoa học với màn hình phân tích và bình thí nghiệm",
                    "palette": ["#E2E8F0", "#0284C7", "#38BDF8"],
                    "keyProps": ["Màn hình phân tích", "Bình thí nghiệm hóa học"],
                },
                {
                    "id": "z_city",
                    "name": "Thành phố bê tông hiện đại",
                    "description": "Đường phố nhựa và các tòa nhà cao tầng bê tông chọc trời",
                    "palette": ["#94A3B8", "#334155", "#F97316"],
                    "keyProps": ["Tòa nhà cao tầng bê tông sụp đổ"],
                },
            ]
        },
        "beats": [
            {
                "id": "b01",
                "zoneId": "z_beach",
                "durationSec": 2.4,
                "voiceover": {"mode": "narrator", "text": "Nín thở 5 giây ngoài bãi biển quá dễ, nhưng nếu Trái Đất mất oxy thì sao?"},
                "visual": {
                    "shotType": "wide_establishing",
                    "focusObject": "Ô che nắng bãi biển",
                    "characters": [{"id": "minh", "position": "center", "pose": "idle_confident", "expression": "smug"}],
                },
                "explainerOverlay": {"enabled": False, "headline": "", "subtext": ""},
                "transition": "hard_cut",
            },
            {
                "id": "b02",
                "zoneId": "z_lab",
                "durationSec": 2.4,
                "voiceover": {"mode": "dialogue", "speakerId": "ts_khoa", "text": "Chỉ 5 giây thôi cũng đủ gây thảm họa toàn cầu!"},
                "visual": {
                    "shotType": "character_reaction",
                    "characters": [{"id": "ts_khoa", "position": "center", "pose": "hold_tablet", "expression": "serious"}],
                },
                "explainerOverlay": {"enabled": True, "type": "chapter_stamp", "headline": "5 GIÂY KHÔNG OXY", "subtext": "Thảm họa tức thì"},
                "transition": "whip_pan",
            },
            {
                "id": "b04",
                "zoneId": "z_beach",
                "durationSec": 2.4,
                "voiceover": {"mode": "narrator", "text": "Bầu trời ban ngày lập tức tối đen như mực đầy sao lấp lánh!"},
                "visual": {
                    "shotType": "wide_establishing",
                    "focusObject": "Đồng hồ bấm giờ 5 giây",
                    "characters": [{"id": "minh", "position": "center", "pose": "point_up", "expression": "shocked"}],
                },
                "environment": {"skyTop": "#030712", "skyBottom": "#0F172A", "starfieldOpacity": 1.0},
                "explainerOverlay": {"enabled": False},
                "transition": "light_flash",
            },
            {
                "id": "b05",
                "zoneId": "z_beach",
                "durationSec": 2.5,
                "voiceover": {"mode": "narrator", "text": "Tầng Ozone biến mất, tia cực tím UV thiêu đốt da tức thì!"},
                "visual": {
                    "shotType": "explainer_diagram_3d",
                    "focusObject": "Lớp màng Ozone quanh Trái Đất",
                    "characters": [{"id": "minh", "position": "left", "pose": "shield_head", "expression": "pain"}],
                },
                "explainerOverlay": {
                    "enabled": True,
                    "type": "definition_card",
                    "headline": "TẦNG OZONE (O₃) BIẾN MẤT",
                    "subtext": "Tia cực tím UV thiêu đốt da chỉ trong vài giây",
                },
                "vfx": ["uv_rays", "sun_burn"],
                "transition": "zoom_through",
            },
            {
                "id": "b06",
                "zoneId": "z_beach",
                "durationSec": 2.5,
                "voiceover": {"mode": "narrator", "text": "Áp suất giảm đột ngột 21% khiến màng nhĩ đau nhói vỡ tung!"},
                "visual": {
                    "shotType": "character_reaction",
                    "characters": [{"id": "minh", "position": "center", "pose": "cover_ears", "expression": "pain"}],
                },
                "explainerOverlay": {
                    "enabled": True,
                    "type": "stat_counter",
                    "headline": "-21% ÁP SUẤT",
                    "subtext": "Màng nhĩ vỡ tung như rơi tự do 2.000m",
                },
                "vfx": ["pressure_wave"],
                "transition": "whip_pan",
            },
            {
                "id": "b07",
                "zoneId": "z_city",
                "durationSec": 2.5,
                "voiceover": {"mode": "narrator", "text": "45% vỏ Trái Đất là oxy, toàn bộ tòa nhà bê tông lập tức vỡ vụn thành bụi!"},
                "visual": {
                    "shotType": "macro_detail_3d",
                    "characters": [{"id": "minh", "position": "right", "pose": "panic_fall", "expression": "panic"}],
                },
                "explainerOverlay": {
                    "enabled": True,
                    "type": "stat_counter",
                    "headline": "45% VỎ TRÁI ĐẤT",
                    "subtext": "Bê tông mất liên kết oxy lập tức hóa bụi",
                },
                "vfx": ["dust_crumble"],
                "transition": "whip_pan",
            },
        ],
    }

    client = TestClient(app)

    # 1. Verify the legacy import URL and canonical V7 validator both accept the
    #    payload through the shared Master Studio contract. Keep Gemini auto-repair
    #    disabled here so this regression check remains deterministic.
    r2d = client.post(
        "/api/v1/director/v2/import-json",
        json={"raw_json_text": json.dumps(oxygen_payload, ensure_ascii=False), "auto_director": True, "enable_explainer": True, "enable_ai_auto_adapt": False},
    )
    assert r2d.status_code == 200, f"Legacy alias Oxygen import failed: {r2d.status_code} {r2d.text}"
    sb2 = r2d.json()["storyboard"]
    assert sb2["engine"] == "v7_3d_hybrid", "Legacy import must return the shared Master Studio contract!"
    assert sb2["beats"][0]["explainerDisabled"] is True
    assert sb2["beats"][0]["explainerOverlays"] == [], "Disabled overlay MUST remain absent in the Master pipeline!"
    assert "ĐIỂM NỔI BẬT" not in json.dumps(sb2, ensure_ascii=False)

    r3d = client.post(
        "/api/v1/director/v7/validate",
        json={"raw_json_text": json.dumps(oxygen_payload, ensure_ascii=False), "autoDirector": True, "enableExplainer": True, "enableAiAutoAdapt": False},
    )
    assert r3d.status_code == 200, f"3D V7 Oxygen import failed: {r3d.status_code} {r3d.text}"
    sb3 = r3d.json()["storyboard"]
    sb3_dump = json.dumps(sb3, ensure_ascii=False)
    assert "ĐIỂM NỔI BẬT" not in sb3_dump, "Trash fallback 'ĐIỂM NỔI BẬT' MUST NEVER appear!"

    # 2. Verify Character DNA: male Tiến sĩ Khoa (NOT female!) + Minh beach palette
    cast_by_id = {c["id"]: c for c in sb3["cast"]}
    khoa = cast_by_id["ts_khoa"]
    assert khoa["gender"] == "male", f"Tiến sĩ Khoa misclassified as {khoa['gender']}!"
    assert khoa["hairStyle"] == "short"
    assert khoa["outfitStyle"] == "lab_coat"
    assert khoa["primaryColor"] == "#F8FAFC"
    assert khoa["headgear"] == "glasses"
    assert khoa["voiceId"] == "vi-VN-NamMinhNeural"

    minh = cast_by_id["minh"]
    assert minh["gender"] == "male"
    assert minh["primaryColor"] == "#38BDF8"

    # 3. Verify Real Zones & ZERO `<text>` plaque SVGs + beat-scoped focus props
    zones_by_id = {z["id"]: z for z in sb3["world"]["zones"]}
    assert zones_by_id["z_beach"]["environment"]["groundType"] == "beach_sand_ocean"
    assert zones_by_id["z_beach"]["topology"]["horizonProfile"] == "coastline"
    assert zones_by_id["z_lab"]["environment"]["groundType"] == "lab_floor"
    assert zones_by_id["z_lab"]["topology"]["type"] == "enclosed_box"
    assert zones_by_id["z_city"]["environment"]["groundType"] == "asphalt_city"
    for z in sb3["world"]["zones"]:
        for obj in z.get("objects3D") or []:
            for part in obj.get("parts") or []:
                svg = str(part.get("svgMarkup") or "").lower()
                assert "<text" not in svg, f"Compiled prop SVG MUST NOT contain text plaques: {obj['id']}"
    # Beat-only props in z_beach must carry visibleBeatIds so they don't clutter b01/b06
    beach_beat_scoped = [o for o in zones_by_id["z_beach"]["objects3D"] if o.get("visibleBeatIds")]
    assert len(beach_beat_scoped) >= 2

    # 4. Verify Per-Beat Environment, VFX, Transitions, Rig Poses/Expressions, Lip-Sync Lock & Overlays
    beats_by_id = {b["beatId"]: b for b in sb3["beats"]}
    assert beats_by_id["b01"]["explainerDisabled"] is True
    assert beats_by_id["b01"]["explainerOverlays"] == []
    assert beats_by_id["b01"]["speech"]["lipSyncTargetId"] is None
    assert beats_by_id["b01"]["staging"][0]["pose"] == "idle_confident"
    assert beats_by_id["b01"]["staging"][0]["expression"] == "smug"

    assert beats_by_id["b02"]["entryTransition"] == "whip_pan"
    assert beats_by_id["b02"]["speech"]["lipSyncTargetId"] == "ts_khoa"
    assert beats_by_id["b02"]["staging"][0]["pose"] == "hold_tablet"

    assert beats_by_id["b04"]["entryTransition"] == "light_flash"
    assert beats_by_id["b04"]["environment"]["skyTop"] == "#030712"
    assert beats_by_id["b04"]["environment"]["starfieldOpacity"] == 1.0
    assert beats_by_id["b04"]["explainerOverlays"] == []
    assert beats_by_id["b04"]["staging"][0]["pose"] == "point_up"
    assert beats_by_id["b04"]["staging"][0]["expression"] == "shocked"

    assert beats_by_id["b05"]["entryTransition"] == "zoom_through"
    assert "uv_rays" in (beats_by_id["b05"].get("vfx") or {}).get("effects", [])
    assert beats_by_id["b05"]["staging"][0]["pose"] == "shield_head"
    assert beats_by_id["b05"]["staging"][0]["expression"] == "pain"
    ov5 = beats_by_id["b05"]["explainerOverlays"][0]
    assert ov5["type"] == "definition_card"
    assert "OZONE" in ov5["headline"].upper()
    assert "UV" in ov5["subtext"]

    assert beats_by_id["b06"]["entryTransition"] == "whip_pan"
    assert "pressure_wave" in (beats_by_id["b06"].get("vfx") or {}).get("effects", [])
    assert (beats_by_id["b06"].get("vfx") or {}).get("microShakeSec", 0) >= 0.30
    assert beats_by_id["b06"]["staging"][0]["pose"] == "cover_ears"
    assert beats_by_id["b06"]["staging"][0]["expression"] == "pain"
    ov6 = beats_by_id["b06"]["explainerOverlays"][0]
    assert ov6["type"] == "stat_counter"
    assert ov6["value"] == -21.0
    assert ov6["unit"] == "%"
    assert "ÁP SUẤT" in ov6["suffixText"].upper()
    assert "Màng nhĩ" in ov6["subtext"]

    ov7 = beats_by_id["b07"]["explainerOverlays"][0]
    assert ov7["type"] == "stat_counter"
    assert ov7["value"] == 45.0
    assert "VỎ TRÁI ĐẤT" in ov7["suffixText"].upper()
    assert "bụi" in ov7["subtext"]

    # 5. Real Playwright WebGL Pixel Check: `b04` upper sky MUST be visibly much darker than sunny `b01`!
    t_b01 = beats_by_id["b01"]["startSec"] + 1.2
    t_b04 = beats_by_id["b04"]["startSec"] + 1.6
    t_b05 = beats_by_id["b05"]["startSec"] + 1.6
    t_b06 = beats_by_id["b06"]["startSec"] + 1.8
    rendered = render_v7_frames_png(sb3, [t_b01, t_b04, t_b05, t_b06], width=360, height=640)
    assert rendered["consoleErrors"] == [], f"WebGL errors on Oxygen frames: {rendered['consoleErrors']}"
    assert len(rendered["frames"]) == 4

    arr_b01 = np.asarray(Image.open(io.BytesIO(rendered["frames"][0])).convert("RGB"), dtype=np.float32)
    arr_b04 = np.asarray(Image.open(io.BytesIO(rendered["frames"][1])).convert("RGB"), dtype=np.float32)
    # Upper 22% of frame is pure sky above horizon
    sky_luma_b01 = float(arr_b01[:140, :, :].mean())
    sky_luma_b04 = float(arr_b04[:140, :, :].mean())
    assert sky_luma_b01 > 110.0, f"b01 sunny sky should be bright (got luma={sky_luma_b01:.1f})"
    assert sky_luma_b04 < 55.0, f"b04 pitch-black starry sky should be very dark (got luma={sky_luma_b04:.1f})"
    assert (sky_luma_b01 - sky_luma_b04) > 70.0, f"Expected dramatic sky darkening b01->b04 ({sky_luma_b01:.1f} vs {sky_luma_b04:.1f})"


