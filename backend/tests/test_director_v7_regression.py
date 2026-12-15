"""
Engine V7 Mandatory Zero-Regression Test Suite (`backend/tests/test_director_v7_regression.py`).

Enforces ALL 7 named regression gates from Section 7 of the V7 Specification:
  1. `test_v7_zone_isolation_no_bleed`
  2. `test_v7_no_ghost_character_cloning`
  3. `test_v7_non_sticky_face_effect`
  4. `test_v7_female_dialogue_voice_preserved`
  5. `test_v7_sfx_bell_cooldown_and_exact_beat_sync`
  6. `test_v7_subtitle_no_mid_sentence_caps_no_repeat_quotes`
  7. `test_v7_iris_wipe_and_split_screen_overlay_pixels`
"""

from __future__ import annotations

import io

import numpy as np
from PIL import Image

from backend.director_v7.audio_pipeline import (
    V7_PHYSICAL_SFX_CATALOG,
    apply_international_tts_pronunciation,
    build_v7_clean_subtitle_chunks,
    resolve_v7_dialogue_voice_preserving_gender,
    synthesize_v7_physical_sfx_stereo,
)
from backend.director_v7.renderer import render_v7_frames_png
from backend.director_v7.validator import (
    resolve_active_zone_visibility_v7,
    resolve_v7_character_timeline,
    validate_and_repair_v7_storyboard,
)
from backend.shared.audio_director import apply_sfx_cooldown_and_density_guard


def _png_to_rgb(png_bytes: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png_bytes)).convert("RGB"), dtype=np.float32)


def test_v7_zone_isolation_no_bleed():
    """Rule 7.1: 100% Active Zone Isolation + ZERO stars indoors."""
    sb_raw = {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "reg_zone_iso",
        "title": "Zone Isolation",
        "world": {
            "zones": [
                {
                    "id": "zone_indoor_red",
                    "name": "Phòng Đỏ",
                    "topology": {
                        "type": "enclosed_box",
                        "dimensions": [14, 7, 14],
                        "floorSurface": {"pattern": "solid", "baseColor": "#DC2626", "accentColor": "#991B1B"},
                        "wallSurface": {"pattern": "solid", "baseColor": "#EF4444", "accentColor": "#B91C1C"},
                    },
                    "atmosphere": {
                        "skyTop": "#FEE2E2",
                        "skyHorizon": "#FCA5A5",
                        "ambientParticles": "stars",  # MUST be stripped indoors!
                    },
                    "objects3D": [],
                },
                {
                    "id": "zone_ocean_blue",
                    "name": "Biển Xanh",
                    "topology": {
                        "type": "aerial_void",
                        "dimensions": [22, 12, 22],
                        "floatingElements": [
                            {"kind": "bubble", "count": 10, "color": "#38BDF8", "accentColor": "#0284C7"}
                        ],
                    },
                    "atmosphere": {
                        "skyTop": "#0369A1",
                        "skyHorizon": "#0284C7",
                        "skyBottom": "#075985",
                        "ambientParticles": "bubbles",
                    },
                    "objects3D": [],
                },
            ]
        },
        "cast": [],
        "beats": [
            {
                "beatId": "b1",
                "beatIndex": 0,
                "zoneId": "zone_indoor_red",
                "durationSec": 2.0,
                "startSec": 0.0,
                "endSec": 2.0,
                "speech": {"mode": "narrator", "text": "Trong phòng đỏ kín."},
                "camera": {
                    "shotType": "crane_wide_3d",
                    "fromPos": [0, 3.0, 5.5],
                    "toPos": [0, 3.0, 5.0],
                    "fromTarget": [0, 2.2, -3.0],
                    "toTarget": [0, 2.2, -3.0],
                },
            },
            {
                "beatId": "b2",
                "beatIndex": 1,
                "zoneId": "zone_ocean_blue",
                "durationSec": 2.0,
                "startSec": 2.0,
                "endSec": 4.0,
                "speech": {"mode": "narrator", "text": "Ngoài đại dương xanh."},
                "camera": {
                    "shotType": "metaphor_aerial_3d",
                    "fromPos": [0, 2.5, 6.0],
                    "toPos": [0, 2.5, 5.5],
                    "fromTarget": [0, 2.0, -3.0],
                    "toTarget": [0, 2.0, -3.0],
                },
            },
        ],
    }

    sb, warnings, _ = validate_and_repair_v7_storyboard(sb_raw)
    # Verify Rule 7.1 stripped `stars` inside `enclosed_box` and capped dust opacity <= 0.25
    assert sb["world"]["zones"][0]["atmosphere"]["ambientParticles"] != "stars"
    assert float(sb["world"]["zones"][0]["atmosphere"]["particleOpacity"]) <= 0.25

    vis_map_1 = resolve_active_zone_visibility_v7(["zone_indoor_red", "zone_ocean_blue"], "zone_indoor_red")
    assert vis_map_1 == {"zone_indoor_red": True, "zone_ocean_blue": False}

    rendered = render_v7_frames_png(sb, [0.5, 2.5], width=360, height=640)
    assert rendered["consoleErrors"] == []
    assert rendered["debugStates"][0]["visibleZoneIds"] == ["zone_indoor_red"]
    assert rendered["debugStates"][1]["visibleZoneIds"] == ["zone_ocean_blue"]

    rgb0 = _png_to_rgb(rendered["frames"][0])
    rgb1 = _png_to_rgb(rendered["frames"][1])
    # Zone 1 is red-dominant, Zone 2 is blue-dominant (proving zero bleed!)
    assert float(rgb0[:, :, 0].mean()) > float(rgb0[:, :, 2].mean()) + 20.0
    assert float(rgb1[:, :, 2].mean()) > float(rgb1[:, :, 0].mean()) + 20.0


def test_v7_no_ghost_character_cloning():
    """Rule 7.2: Strict Single-Instance Lock — each `characterId` renders AT MOST ONCE per frame."""
    sb_raw = {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "reg_no_clone",
        "title": "Single Instance Lock",
        "world": {
            "zones": [
                {
                    "id": "z1",
                    "name": "Stage",
                    "topology": {"type": "open_horizon", "horizonProfile": "mountains"},
                }
            ]
        },
        "cast": [
            {"id": "char_minh", "name": "Minh", "primaryColor": "#1D4ED8"},
            {"id": "char_linh", "name": "Linh", "gender": "female", "voiceId": "vi-VN-HoaiMyNeural"},
        ],
        "beats": [
            {
                "beatId": "b1",
                "zoneId": "z1",
                "durationSec": 2.0,
                "startSec": 0.0,
                "endSec": 2.0,
                "speech": {"mode": "narrator", "text": "Kiểm tra chống nhân bản nhân vật."},
                "camera": {"shotType": "crane_wide_3d"},
                "staging": [
                    {"characterId": "char_minh", "position": [-0.2, 0, 1.5]},
                    {"characterId": "char_minh", "position": [0.2, 0, 1.5]},  # Duplicate ghost!
                    {"characterId": "char_linh", "position": [-0.1, 0, 1.5]},  # Too close -> pushed >= 0.58m!
                ],
            }
        ],
    }

    sb, _, _ = validate_and_repair_v7_storyboard(sb_raw)
    staged_ids = [s["characterId"] for s in sb["beats"][0]["staging"]]
    assert staged_ids == ["char_minh", "char_linh"]
    # Verify horizontal clearance `|dx| >= 0.58m`
    dx = abs(sb["beats"][0]["staging"][0]["position"][0] - sb["beats"][0]["staging"][1]["position"][0])
    assert dx >= 0.58

    res = render_v7_frames_png(sb, [0.5], width=360, height=640)
    assert res["consoleErrors"] == []
    drawn = res["debugStates"][0]["renderedCharacterIds"]
    assert len(drawn) == len(set(drawn)) == 2


def test_v7_non_sticky_face_effect():
    """Rule 7.4: `faceEffect` & `faceTint` MUST reset cleanly on Beat i+1 unless explicitly re-set."""
    sb_raw = {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "reg_non_sticky",
        "title": "Non-Sticky Face Reset",
        "world": {"zones": [{"id": "z1", "name": "Stage", "topology": {"type": "enclosed_box"}}]},
        "cast": [{"id": "c1", "name": "An"}],
        "beats": [
            {
                "beatId": "b1",
                "zoneId": "z1",
                "durationSec": 2.0,
                "speech": {"mode": "narrator", "text": "Nhịp 1 buồn nôn xanh mặt."},
                "camera": {"shotType": "character_reaction"},
                "staging": [
                    {"characterId": "c1", "faceTint": "sick_green", "faceEffect": "sweat_drop"}
                ],
            },
            {
                "beatId": "b2",
                "zoneId": "z1",
                "durationSec": 2.0,
                "speech": {"mode": "narrator", "text": "Nhịp 2 trở lại bình thường."},
                "camera": {"shotType": "crane_wide_3d"},
                "staging": [
                    {"characterId": "c1"}  # Does NOT specify faceTint/faceEffect!
                ],
            },
        ],
    }

    sb, _, _ = validate_and_repair_v7_storyboard(sb_raw)
    b1_c1 = sb["beats"][0]["staging"][0]
    b2_c1 = sb["beats"][1]["staging"][0]
    assert b1_c1["faceTint"] == "sick_green"
    assert b1_c1["faceEffect"] == "sweat_drop"
    assert b2_c1["faceTint"] == "normal"
    assert b2_c1["faceEffect"] == "none"

    timeline = resolve_v7_character_timeline(sb["cast"], sb["beats"])
    assert timeline[0]["c1"]["faceTint"] == "sick_green"
    assert timeline[1]["c1"]["faceTint"] == "normal"
    assert timeline[1]["c1"]["faceEffect"] == "none"


def test_v7_female_dialogue_voice_preserved():
    """Rule 7.8: Female dialogue characters ALWAYS preserve `vi-VN-HoaiMyNeural` + Pronunciation Dict works."""
    female_char = {
        "id": "char_linh",
        "name": "Hành khách Linh",
        "gender": "female",
        "voiceId": "vi-VN-HoaiMyNeural",
    }
    resolved = resolve_v7_dialogue_voice_preserving_gender(female_char)
    assert resolved["edgeVoiceId"] == "vi-VN-HoaiMyNeural"
    assert resolved["gender"] == "female"

    # Even if voiceId omitted, `gender == "female"` still locks to `vi-VN-HoaiMyNeural`!
    female_by_gender = {"id": "char_mai", "name": "Mai", "gender": "female", "voiceId": ""}
    resolved2 = resolve_v7_dialogue_voice_preserving_gender(female_by_gender)
    assert resolved2["edgeVoiceId"] == "vi-VN-HoaiMyNeural"

    # International Pronunciation Dictionary rewrites TTS speech ONLY
    src = "Tháp Eiffel ở Paris và hiệu ứng Dunning-Kruger cùng Poisson tại Vienna."
    phonetic = apply_international_tts_pronunciation(src)
    assert "Ép-phen" in phonetic
    assert "Pa-ri" in phonetic
    assert "Đăn-ning Cru-gơ" in phonetic
    assert "Poa-xông" in phonetic
    assert "Vi-ên" in phonetic
    assert "Eiffel" in src  # Original subtitle string untouched!


def test_v7_sfx_bell_cooldown_and_exact_beat_sync():
    """Rule 7.8: Bell Cooldown (`<= 2` bells, `>= 18s`), 10 V7 physical Foley SFX, Exact Beat Sync."""
    # 1. All 10 V7 physical Foley SFX synthesize valid non-silent 48kHz stereo PCM
    for name in V7_PHYSICAL_SFX_CATALOG:
        pcm = synthesize_v7_physical_sfx_stereo(name, sample_rate=48000)
        assert pcm is not None
        assert pcm.ndim == 2 and pcm.shape[1] == 2 and pcm.shape[0] > 4000
        assert float(np.max(np.abs(pcm))) > 0.05

    # 2. Bell Cooldown guard strictly limits `bell/ding/chime` cues (`<= 2` total, `>= 18s` apart)
    raw_cues = [
        {"sfx_id": "brass_bell_triple", "at_sec": 1.0, "volume": 0.65},
        {"sfx_id": "brass_bell_triple", "at_sec": 6.0, "volume": 0.65},  # Blocked (< 18s)
        {"sfx_id": "chime_bright", "at_sec": 21.0, "volume": 0.65},      # Allowed (>= 18s)
        {"sfx_id": "brass_bell_triple", "at_sec": 45.0, "volume": 0.65}, # Blocked (> 2 total)
        {"sfx_id": "pencil_snap_crack", "at_sec": 10.0, "volume": 0.55},
    ]
    guarded, stats = apply_sfx_cooldown_and_density_guard(raw_cues)
    bells = [
        c for c in guarded
        if any(tok in str(c.get("sfx_id") or "").lower() for tok in ("bell", "chime", "ding"))
    ]
    assert len(bells) <= 2
    if len(bells) == 2:
        assert abs(float(bells[1]["at_sec"]) - float(bells[0]["at_sec"])) >= 18.0

    # 3. Verify Exact Beat Sync & Narrator lipSyncTargetId == None enforcement
    sb_raw = {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "world": {"zones": [{"id": "z1", "name": "Z", "topology": {"type": "enclosed_box"}}]},
        "cast": [{"id": "c1", "name": "An"}],
        "beats": [
            {
                "beatId": "b1",
                "zoneId": "z1",
                "durationSec": 2.0,
                "speech": {"mode": "narrator", "speakerId": "c1", "lipSyncTargetId": "c1", "text": "Dẫn chuyện."},
                "camera": {"shotType": "crane_wide_3d"},
            },
            {
                "beatId": "b2",
                "zoneId": "z1",
                "durationSec": 2.2,
                "speech": {"mode": "dialogue", "speakerId": "c1", "text": "Lời thoại."},
                "camera": {"shotType": "character_two_hand_demo"},
            },
        ],
    }
    sb, _, _ = validate_and_repair_v7_storyboard(sb_raw)
    assert sb["beats"][0]["speech"]["lipSyncTargetId"] is None
    assert sb["beats"][1]["speech"]["lipSyncTargetId"] == "c1"
    assert sb["beats"][1]["startSec"] >= sb["beats"][0]["endSec"]


def test_v7_subtitle_no_mid_sentence_caps_no_repeat_quotes():
    """Rule 7.9: Clean 2–4 word Vietnamese captions — NO mid-sentence `.capitalize()`, NO repeated `“...”`."""
    dialogue = '“Trời ơi, cánh ngoài cửa sổ rung lên như thước nhựa vậy!”'
    chunks = build_v7_clean_subtitle_chunks(dialogue, is_dialogue=True, min_words=2, max_words=4)
    assert len(chunks) >= 2
    for idx, words in enumerate(chunks):
        assert 1 <= len(words) <= 4
        joined = " ".join(words)
        # ZERO repeated opening/closing quotes wrapped around chunks!
        assert '"' not in joined and "“" not in joined and "”" not in joined
        # Mid-sentence chunks MUST NOT artificially capitalize ordinary lowercase words!
        if idx > 0:
            first_word = words[0]
            assert first_word[0].islower(), f"Chunk {idx} forced mid-sentence cap: '{joined}'"


def test_v7_iris_wipe_and_split_screen_overlay_pixels():
    """Rule 7.7: Real `split_screen_vs` diagonal gold VS emblem + real `iris_wipe` black corners & pure black hold."""
    sb_raw = {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "reg_iris_split",
        "title": "Split Screen & Iris Wipe",
        "world": {
            "zones": [
                {
                    "id": "z_bright",
                    "name": "Bright Stage",
                    "topology": {
                        "type": "open_horizon",
                        "horizonProfile": "mountains",
                        "floorSurface": {"pattern": "grass_field", "baseColor": "#4ADE80", "accentColor": "#22C55E"},
                    },
                    "atmosphere": {
                        "skyTop": "#38BDF8",
                        "skyHorizon": "#BAE6FD",
                        "skyBottom": "#E0F2FE",
                    },
                    "objects3D": [
                        {
                            "id": "box_center",
                            "position": [0, 1.0, 0],
                            "parts": [{"shape": "box", "scale": [2.2, 2.0, 2.2], "color": "#FFFFFF"}],
                        }
                    ],
                }
            ]
        },
        "cast": [],
        "beats": [
            {
                "beatId": "b_split",
                "beatIndex": 0,
                "zoneId": "z_bright",
                "durationSec": 2.0,
                "startSec": 0.0,
                "endSec": 2.0,
                "speech": {"mode": "narrator", "text": "So sánh hai góc nhìn."},
                "camera": {
                    "shotType": "split_screen_vs",
                    "fromPos": [0, 2.5, 8.0],
                    "toPos": [0, 2.5, 7.6],
                    "fromTarget": [0, 1.0, 0],
                    "toTarget": [0, 1.0, 0],
                },
            },
            {
                "beatId": "b_iris",
                "beatIndex": 1,
                "zoneId": "z_bright",
                "durationSec": 2.0,
                "startSec": 2.0,
                "endSec": 4.0,
                "speech": {"mode": "narrator", "text": "Đóng màn iris đen hoàn toàn."},
                "camera": {
                    "shotType": "crane_wide_3d",
                    "fromPos": [0, 2.5, 8.0],
                    "toPos": [0, 2.5, 7.6],
                    "fromTarget": [0, 1.0, 0],
                    "toTarget": [0, 1.0, 0],
                },
                "transitionType": "iris_wipe",
            },
        ],
    }

    sb, _, _ = validate_and_repair_v7_storyboard(sb_raw)
    sb["beats"][0]["startSec"] = 0.0
    sb["beats"][0]["endSec"] = 2.0
    sb["beats"][1]["startSec"] = 2.0
    sb["beats"][1]["endSec"] = 4.0
    sb["totalDurationSec"] = 4.0

    # Render:
    #   0.80s -> split_screen_vs (center VS gold badge!)
    #   3.55s -> iris_wipe mid-close (`remaining = 0.45s`: 4 corners black, center bright!)
    #   3.92s -> iris_wipe final black hold (`remaining = 0.08s`: pure `#000000`!)
    rendered = render_v7_frames_png(sb, [0.80, 3.55, 3.92], width=360, height=640)
    assert rendered["consoleErrors"] == []

    # 1. Verify `split_screen_vs`
    assert rendered["debugStates"][0]["splitScreenActive"] is True
    split_rgb = _png_to_rgb(rendered["frames"][0])
    # Center circular region around (x=180, y=307) MUST contain `#FACC15` gold pixels!
    center_crop = split_rgb[280:335, 150:210]
    gold_mask = (center_crop[:, :, 0] > 210) & (center_crop[:, :, 1] > 170) & (center_crop[:, :, 2] < 80)
    assert int(gold_mask.sum()) > 120, f"Expected gold VS badge in split_screen_vs center, found {gold_mask.sum()} px"

    # 2. Verify `iris_wipe` mid-close: 4 corners pure black while center stays bright
    assert 0.0 < rendered["debugStates"][1]["irisAlpha"] < 1.0
    iris_mid = _png_to_rgb(rendered["frames"][1])
    corners = [iris_mid[:20, :20], iris_mid[:20, -20:], iris_mid[-20:, :20], iris_mid[-20:, -20:]]
    for c in corners:
        assert float(c.mean()) < 4.0, f"Iris mid-close corner should be black, got {c.mean():.2f}"
    center_mid = iris_mid[270:350, 140:220]
    assert float(center_mid.mean()) > 40.0, "Iris mid-close center should still show bright 3D scene"

    # 3. Verify `iris_wipe` final 0.20s hold: pure black screen!
    assert rendered["debugStates"][2]["irisAlpha"] == 1.0
    iris_end = _png_to_rgb(rendered["frames"][2])
    assert float(iris_end.mean()) < 2.0, f"Iris final hold should be pure black, got {iris_end.mean():.2f}"
