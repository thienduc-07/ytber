"""Unit & integration tests for Universal 2.5D Engine V3 (zero per-story hardcoding)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from backend.main import app
from backend.providers.director_v2 import DirectorV2Engine, validate_and_repair_v2_semantics
from backend.providers.svg_prop_renderer import (
    generate_fallback_prop_svg,
    get_svg_cache_info,
    rasterize_svg_to_rgba,
    resolve_sticky_character_appearances,
    resolve_zone_shell_type,
    sanitize_svg_markup,
)


def _count_opaque_pixels(img) -> int:
    alpha = img.getchannel("A")
    return sum(1 for a in alpha.getdata() if a > 24)


def test_svg_sanitizer_blocks_xss_and_normalizes_viewbox():
    dirty_svg = (
        '<svg width="200" height="200" onload="alert(1)">'
        "<script>window.evil=1</script>"
        '<rect x="10" y="10" width="100" height="100" fill="#ff9900" onclick="steal()" />'
        '<a href="https://evil.example/payload"><circle cx="64" cy="64" r="24" fill="#112233"/></a>'
        '<image href="javascript:alert(2)" />'
        "</svg>"
    )
    cleaned = sanitize_svg_markup(dirty_svg)
    assert cleaned is not None
    assert "<script" not in cleaned.lower()
    assert "onload" not in cleaned.lower()
    assert "onclick" not in cleaned.lower()
    assert "javascript:" not in cleaned.lower()
    assert "https://evil.example" not in cleaned.lower()
    assert 'viewBox="0 0 200 200"' in cleaned

    bare_svg = '<svg><circle cx="64" cy="64" r="24" fill="#112233"/></svg>'
    cleaned_bare = sanitize_svg_markup(bare_svg)
    assert cleaned_bare is not None
    assert 'viewBox="0 0 128 128"' in cleaned_bare

    # Non-SVG payloads are rejected cleanly
    assert sanitize_svg_markup("<div>not svg</div>") is None
    assert sanitize_svg_markup("") is None


def test_svg_rasterizer_512_rgba_cache_and_fallback_visibility():
    custom_tool_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
        '<rect x="24" y="18" width="80" height="92" rx="16" fill="#E8C07D" stroke="#1A1614" stroke-width="5"/>'
        '<circle cx="64" cy="54" r="22" fill="#3B82F6" stroke="#1A1614" stroke-width="4"/>'
        '<line x1="36" y1="90" x2="92" y2="90" stroke="#1A1614" stroke-width="6"/>'
        "</svg>"
    )
    before = get_svg_cache_info()
    img1 = rasterize_svg_to_rgba(custom_tool_svg, size=512)
    img2 = rasterize_svg_to_rgba(custom_tool_svg, size=512)
    after = get_svg_cache_info()

    assert img1.size == (512, 512)
    assert img1.mode == "RGBA"
    assert _count_opaque_pixels(img1) > 4000
    assert img2.size == (512, 512)
    assert after["hits"] >= before["hits"] + 1

    # Fallback vector badge for unknown prop lacking svgMarkup must also produce visible opaque pixels
    fallback_svg = generate_fallback_prop_svg(
        kind="antique_espresso_grinder",
        label="Máy xay cà phê cổ",
        accent_hex="#F59E0B",
        bg_hex="#1E293B",
    )
    assert sanitize_svg_markup(fallback_svg) is not None
    fb_img = rasterize_svg_to_rgba(fallback_svg, size=512)
    assert fb_img.size == (512, 512)
    assert _count_opaque_pixels(fb_img) > 3000


def test_enclosed_room_hard_law_blocks_sky_leak():
    z_from_sky = {"id": "z1", "theme": "universal_diorama", "skyStyle": "interior_enclosed"}
    assert resolve_zone_shell_type(z_from_sky) == "enclosed_room"

    z_from_shell = {"id": "z2", "theme": "city_street", "shellType": "enclosed_room", "skyStyle": "night_stars"}
    assert resolve_zone_shell_type(z_from_shell) == "enclosed_room"

    sb = {
        "version": "3.0",
        "title": "Xưởng gốm đêm khuya",
        "genre": "universal_diorama",
        "world": {
            "zones": [
                {
                    "id": "z_workshop",
                    "name": "Phòng nung gốm kín",
                    "theme": "universal_diorama",
                    "shellType": "enclosed_room",
                    "skyStyle": "night_stars",  # Should be forced to interior_enclosed!
                    "worldOffset": [0, 0, 0],
                    "props": [],
                }
            ]
        },
        "cast": [{"id": "char_1", "name": "Nghệ nhân An", "role": "protagonist"}],
        "beats": [
            {
                "beatId": "beat_01",
                "beatIndex": 0,
                "zoneId": "z_workshop",
                "durationSec": 2.0,
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": "Trong xưởng kín."},
                "camera": {"moveType": "dolly_in", "framing": "medium_chest", "focusTargetId": "char_1"},
                "staging": [{"characterId": "char_1", "action": "idle", "pose": "neutral", "localPos": [0, 0, 0]}],
            }
        ],
    }
    repaired, _ = validate_and_repair_v2_semantics(sb)
    assert repaired["world"]["zones"][0]["shellType"] == "enclosed_room"
    assert repaired["world"]["zones"][0]["skyStyle"] == "interior_enclosed"


def test_sticky_appearance_override_persists_across_subsequent_beats():
    hair_svg = '<svg viewBox="0 0 128 128"><path d="M20 70 Q64 20 108 70 Z" fill="#1A1614"/></svg>'
    acc_svg = '<svg viewBox="0 0 128 128"><circle cx="64" cy="64" r="30" fill="#FACC15"/></svg>'
    beats = [
        {
            "beatId": "b1",
            "staging": [{"characterId": "char_2", "action": "sit", "pose": "neutral"}],
        },
        {
            "beatId": "b2",
            "staging": [
                {
                    "characterId": "char_2",
                    "action": "sit",
                    "pose": "worried",
                    "appearanceOverride": {
                        "hairStyle": "custom_svg",
                        "customHairSvg": hair_svg,
                        "faceEffect": "sweat_drop",
                    },
                }
            ],
        },
        {
            "beatId": "b3",
            "staging": [{"characterId": "char_2", "action": "startled", "pose": "shocked_sweat"}],
        },
        {
            "beatId": "b4",
            "staging": [
                {
                    "characterId": "char_2",
                    "action": "startled",
                    "pose": "terrified_pale",
                    "appearanceOverride": {
                        "customAccessorySvg": acc_svg,
                        "faceEffect": "pale_shock",
                    },
                }
            ],
        },
    ]

    cast = [{"id": "char_2", "name": "Khách", "hairStyle": "short", "outfitStyle": "casual_street"}]
    timeline = resolve_sticky_character_appearances(cast, beats)
    assert timeline[0]["char_2"]["faceEffect"] == "none"
    assert timeline[0]["char_2"]["customHairSvg"] is None
    assert timeline[1]["char_2"]["hairStyle"] == "custom_svg"
    assert timeline[1]["char_2"]["faceEffect"] == "sweat_drop"
    # Beat 3 inherits physical customHairSvg from Beat 2, while V4 makes transient faceEffect non-sticky!
    assert timeline[2]["char_2"]["customHairSvg"] is not None
    assert timeline[2]["char_2"]["faceEffect"] == "none"
    # Beat 4 keeps customHairSvg, adds customAccessorySvg, and explicitly activates pale_shock!
    assert timeline[3]["char_2"]["customHairSvg"] is not None
    assert timeline[3]["char_2"]["customAccessorySvg"] is not None
    assert timeline[3]["char_2"]["faceEffect"] == "pale_shock"


def test_v3_universal_storyboard_import_end_to_end():
    """
    Full integration test through `/api/v1/director/v2/import-json` using a completely novel
    custom-SVG story (not in any hardcoded preset) covering:
      - Custom free-form prop with `svgMarkup` + `svgStates` (`intact` / `cracked`) + `swap_state`
      - Novel prop WITHOUT `svgMarkup` -> auto-generated fallback vector SVG (never invisible)
      - Sticky `appearanceOverride` (`customHairSvg`, `faceEffect`)
      - Universal `customParticles` (`fall_gravity`)
      - Vietnamese `actionOverlays` (`comic_text` + SVG `callout_bubble`)
      - `shellType: "enclosed_room"` locking `skyStyle: "interior_enclosed"`
      - Explicit `camera.focusTargetId: "char_2"` strictly preserved (never forced to `cast[0]`)
      - Hard Narrator vs Dialogue lip-sync gate
      - Non-numeric `flip_counter_board` advisory check
    """
    vase_intact_svg = (
        '<svg viewBox="0 0 128 128"><ellipse cx="64" cy="78" rx="34" ry="38" fill="#38BDF8" stroke="#1A1614" stroke-width="5"/>'
        '<rect x="48" y="24" width="32" height="20" rx="6" fill="#0284C7" stroke="#1A1614" stroke-width="4"/></svg>'
    )
    vase_cracked_svg = (
        '<svg viewBox="0 0 128 128"><polygon points="28,96 52,40 76,58 100,98" fill="#38BDF8" stroke="#1A1614" stroke-width="5"/>'
        '<line x1="56" y1="42" x2="72" y2="96" stroke="#EF4444" stroke-width="5"/></svg>'
    )
    tool_svg = (
        '<svg viewBox="0 0 128 128"><rect x="48" y="22" width="32" height="84" rx="10" fill="#94A3B8" stroke="#1A1614" stroke-width="5"/>'
        '<rect x="44" y="16" width="40" height="14" rx="4" fill="#F59E0B" stroke="#1A1614" stroke-width="4"/></svg>'
    )
    wild_hair_svg = (
        '<svg viewBox="0 0 128 128"><polygon points="18,80 34,26 56,56 76,20 96,58 112,32 108,84" fill="#1A1614"/></svg>'
    )
    callout_svg = (
        '<svg viewBox="0 0 128 128"><circle cx="64" cy="64" r="46" fill="#FEF08A" stroke="#1A1614" stroke-width="5"/>'
        '<path d="M40 76 L64 36 L88 76 Z" fill="#EF4444" stroke="#1A1614" stroke-width="4"/></svg>'
    )

    v3_payload = {
        "version": "3.0",
        "storyId": "story_v3_pottery_test",
        "title": "Chiếc bình gốm cổ trong tiệm nghệ nhân",
        "genre": "universal_diorama",
        "eraLabel": "Tiệm gốm thủ công hiện đại",
        "pacingMode": "fast_viral",
        "world": {
            "zones": [
                {
                    "id": "zone_studio",
                    "name": "Phòng trưng bày gốm kín",
                    "theme": "universal_diorama",
                    "shellType": "enclosed_room",
                    "skyStyle": "night_stars",
                    "lightingMood": "warm_interior",
                    "palette": {
                        "wall": "#F5EAD8",
                        "floor": "#8C6239",
                        "trim": "#3B2818",
                        "accent": "#E67E22",
                    },
                    "worldOffset": [0, 0, 0],
                    "props": [
                        {
                            "id": "prop_vase",
                            "kind": "antique_ceramic_vase",
                            "label": "Bình gốm cổ",
                            "localPos": [0.1, 0.9, -0.4],
                            "svgMarkup": vase_intact_svg,
                            "svgStates": {"intact": vase_intact_svg, "cracked": vase_cracked_svg},
                            "currentState": "intact",
                            "layerDepth": "mid",
                            "billboard": True,
                            "width": 1.1,
                            "height": 1.2,
                        },
                        {
                            "id": "prop_mystery_book",
                            "kind": "handmade_glaze_ledger",
                            "label": "Sổ men bí truyền",
                            "localPos": [-1.2, 0.8, -0.7],
                        },
                        {
                            "id": "prop_unused_counter",
                            "kind": "flip_counter_board",
                            "label": "Bảng số lạc đề",
                            "localPos": [1.8, 1.5, -1.6],
                        },
                    ],
                }
            ]
        },
        "cast": [
            {
                "id": "char_1",
                "name": "Nghệ nhân Nam",
                "role": "protagonist",
                "outfitStyle": "worker_vest",
                "heldProp": "artisan_chisel",
                "heldPropSvg": tool_svg,
                "heldPropLabel": "Dụng cụ khắc gốm",
            },
            {
                "id": "char_2",
                "name": "Khách hàng Minh",
                "role": "supporting",
                "outfitStyle": "casual_street",
            },
        ],
        "beats": [
            {
                "beatId": "beat_01",
                "beatIndex": 0,
                "title": "Mở đầu trong tiệm gốm",
                "zoneId": "zone_studio",
                "durationSec": 2.2,
                "speech": {
                    "mode": "narrator",
                    "speakerId": "char_1",  # Validator must force to None!
                    "lipSyncTargetId": "char_1",  # Validator must force to None!
                    "text": "Giữa phòng trưng bày ấm áp, vị khách tò mò ngắm chiếc bình gốm quý.",
                },
                "camera": {
                    "moveType": "smooth_fly_pan",
                    "framing": "medium_chest",
                    "focusTargetId": "char_2",
                },
                "staging": [
                    {"characterId": "char_1", "action": "work_tool", "pose": "explaining", "localPos": [-0.8, 0, 0.2]},
                    {"characterId": "char_2", "action": "sit", "pose": "neutral", "localPos": [0.4, 0, 0.4]},
                ],
                "propAnimations": [{"propId": "prop_vase", "type": "scale_pulse", "triggerNorm": 0.2, "durationNorm": 0.5}],
            },
            {
                "beatId": "beat_02",
                "beatIndex": 1,
                "title": "Trượt tay nứt bình",
                "zoneId": "zone_studio",
                "durationSec": 2.1,
                "speech": {
                    "mode": "dialogue",
                    "speakerId": "char_2",
                    "lipSyncTargetId": "char_2",
                    "text": "Ối trời ơi, tay tôi lỡ chạm nhẹ mà nó nứt toác rồi!",
                },
                "camera": {
                    "moveType": "punch_zoom",
                    "framing": "closeup_face",
                    "focusTargetId": "char_2",
                },
                "staging": [
                    {
                        "characterId": "char_2",
                        "action": "startled",
                        "pose": "shocked_sweat",
                        "localPos": [0.4, 0, 0.4],
                        "appearanceOverride": {
                            "hairStyle": "custom_svg",
                            "customHairSvg": wild_hair_svg,
                            "faceEffect": "pale_shock",
                        },
                    }
                ],
                "propAnimations": [
                    {
                        "propId": "prop_vase",
                        "type": "swap_state",
                        "targetState": "cracked",
                        "triggerNorm": 0.25,
                        "durationNorm": 0.4,
                    },
                    {
                        "propId": "prop_vase",
                        "type": "shake_vibrate",
                        "triggerNorm": 0.25,
                        "durationNorm": 0.5,
                    },
                ],
                "customParticles": [
                    {
                        "kind": "shard",
                        "color": "#38BDF8",
                        "motion": "fall_gravity",
                        "originTargetId": "prop_vase",
                        "count": 20,
                        "intensity": 1.1,
                    }
                ],
                "actionOverlays": [
                    {
                        "kind": "comic_text",
                        "text": "RẮC! VỠ TAN!",
                        "style": "impact_burst",
                        "color": "#FFD166",
                        "strokeColor": "#111111",
                        "anchorTargetId": "prop_vase",
                        "triggerNorm": 0.2,
                        "durationNorm": 0.65,
                    },
                    {
                        "kind": "callout_bubble",
                        "title": "VẾT NỨT SÂU!",
                        "svgMarkup": callout_svg,
                        "anchorTargetId": "prop_vase",
                        "position": "top_right",
                        "motion": "shake_impact",
                        "triggerNorm": 0.3,
                        "durationNorm": 0.65,
                    },
                ],
            },
            {
                "beatId": "beat_03",
                "beatIndex": 2,
                "title": "Phản ứng tiếp nối giữ nguyên tạo hình",
                "zoneId": "zone_studio",
                "durationSec": 2.0,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Không khí trong tiệm lập tức im phăng phắc đến nghẹt thở.",
                },
                "camera": {
                    "moveType": "dolly_in",
                    "framing": "closeup_face",
                    "focusTargetId": "char_2",
                },
                "staging": [
                    {"characterId": "char_2", "action": "idle", "pose": "worried", "localPos": [0.4, 0, 0.4]},
                ],
            },
        ],
    }

    client = TestClient(app)
    resp = client.post(
        "/api/v1/director/v2/import-json",
        json={"raw_json_text": json.dumps(v3_payload, ensure_ascii=False), "pacing_mode": "fast_viral"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    sb = data["storyboard"]
    warnings = data["warnings"]

    assert sb["version"] == "3.0"
    z0 = sb["world"]["zones"][0]
    assert z0["shellType"] == "enclosed_room"
    assert z0["skyStyle"] == "interior_enclosed"

    # Custom SVG prop + svgStates preserved, and novel SVG-less prop auto-filled with fallback SVG
    props_by_id = {p["id"]: p for p in z0["props"]}
    assert props_by_id["prop_vase"]["kind"] == "antique_ceramic_vase"
    assert "intact" in props_by_id["prop_vase"]["svgStates"]
    assert "cracked" in props_by_id["prop_vase"]["svgStates"]
    assert props_by_id["prop_mystery_book"]["svgMarkup"] is not None
    assert "<svg" in props_by_id["prop_mystery_book"]["svgMarkup"]

    # Rasterize every SVG artifact cleanly to 512x512 RGBA and assert non-empty opaque pixels
    for svg_sample in (
        props_by_id["prop_vase"]["svgStates"]["intact"],
        props_by_id["prop_vase"]["svgStates"]["cracked"],
        props_by_id["prop_mystery_book"]["svgMarkup"],
        sb["cast"][0]["heldPropSvg"],
        sb["beats"][1]["staging"][0]["appearanceOverride"]["customHairSvg"],
        sb["beats"][1]["actionOverlays"][1]["svgMarkup"],
    ):
        rendered = rasterize_svg_to_rgba(svg_sample, size=512)
        assert rendered.size == (512, 512)
        assert _count_opaque_pixels(rendered) > 1000

    # Strict narrator vs dialogue lip-sync gate
    assert sb["beats"][0]["speech"]["mode"] == "narrator"
    assert sb["beats"][0]["speech"]["speakerId"] is None
    assert sb["beats"][0]["speech"]["lipSyncTargetId"] is None
    assert sb["beats"][1]["speech"]["mode"] == "dialogue"
    assert sb["beats"][1]["speech"]["lipSyncTargetId"] == "char_2"

    # Strict camera focusTargetId preservation (char_2, NEVER forced to cast[0])
    assert sb["beats"][0]["camera"]["focusTargetId"] == "char_2"
    assert sb["beats"][1]["camera"]["focusTargetId"] == "char_2"
    assert sb["beats"][2]["camera"]["focusTargetId"] == "char_2"

    # V3 swap_state, customParticles, and Vietnamese actionOverlays preserved
    anims_b2 = sb["beats"][1]["propAnimations"]
    assert any(a["type"] == "swap_state" and a.get("targetState") == "cracked" for a in anims_b2)
    assert sb["beats"][1]["customParticles"][0]["kind"] == "shard"
    assert sb["beats"][1]["customParticles"][0]["motion"] == "fall_gravity"
    assert sb["beats"][1]["actionOverlays"][0]["text"] == "RẮC! VỠ TAN!"
    assert sb["beats"][1]["actionOverlays"][1]["title"] == "VẾT NỨT SÂU!"

    # Sticky physical inheritance (customHairSvg) from Beat 2 -> Beat 3, while transient faceEffect resets cleanly in V4
    sticky_map = resolve_sticky_character_appearances(sb["cast"], sb["beats"])
    assert sticky_map[2]["char_2"]["faceEffect"] == "none"
    assert sticky_map[2]["char_2"]["customHairSvg"] is not None

    # Non-numeric flip_counter_board advisory warning emitted
    assert any("flip_counter_board" in w for w in warnings)


def test_legacy_v2_json_remains_100_percent_backward_compatible():
    legacy_v2 = {
        "version": "2.0",
        "title": "Sóng ma giao thông 60 km/h",
        "genre": "explainer_traffic_city",
        "world": {
            "zones": [
                {
                    "id": "z_hwy",
                    "name": "Cao tốc",
                    "theme": "highway_traffic",
                    "worldOffset": [0, 0, 0],
                    "props": [{"id": "p_cnt", "kind": "flip_counter_board", "localPos": [0, 1.5, -2]}],
                }
            ]
        },
        "cast": [{"id": "char_1", "name": "Tài Xế", "role": "protagonist"}],
        "beats": [
            {
                "beatId": "beat_01",
                "beatIndex": 0,
                "zoneId": "z_hwy",
                "durationSec": 2.0,
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": "Tốc độ 60 km/h tụt nhanh."},
                "camera": {"moveType": "smooth_fly_pan", "framing": "wide_establishing"},
                "staging": [{"characterId": "char_1", "action": "drive", "pose": "neutral", "localPos": [0, 0, 0]}],
            }
        ],
    }
    sb, warnings = DirectorV2Engine().import_v2_or_v1_json(json.dumps(legacy_v2, ensure_ascii=False))
    assert sb["version"] == "2.0"
    assert sb["world"]["zones"][0]["shellType"] == "outdoor_urban"
    assert not any("flip_counter_board" in w for w in warnings)
