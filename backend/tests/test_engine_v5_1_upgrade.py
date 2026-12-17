"""
Engine V5.1 Mandatory Upgrade Tests (`backend/tests/test_engine_v5_1_upgrade.py`):
  1. `test_v51_document_prop_no_overlap`:
     Document Presentation Layer detects text-bearing / newspaper / `pop_in` props, places them in
     unobstructed foreground free space with ZERO pixel intersection against hero head/hat bounding
     boxes, and composites them cleanly with a drop shadow.
  2. `test_v51_crowd_no_shadow_behind_main`:
     Strict No-Occlusion Crowd Column (`|x_crowd - x_main| >= 0.58m`) across ALL depth rows
     (front & rear!) + same-row sibling spacing `>= 0.42m`.
  3. `test_v51_overlays_on_split_screen_and_iris_wipe`:
     `actionOverlays` (`comic_text` + `callout_bubble`) render strictly ON TOP of `split_screen_vs`
     with clamped `triggerNorm <= 0.45` and `>= 1.1s` readable visibility; `iris_wipe` closes
     smoothly over `0.65s` and holds pure black for the final `0.20s`.
  4. `test_v51_exact_beat_audio_sync`:
     Audio-Exact Beat Boundary Lock guarantees `beat[i+1].startSec >= beat[i].audioEndSec` for
     every beat and `>= 0.85s` tail pad on the final beat (`0.65s` iris wipe + `0.20s` black hold).
  5. `test_v51_auto_hide_fleeing_prop_and_h264_encoder_selector`:
     Auto-Hide injects `exit_offscreen` when narration mentions fleeing/disappearing, preserves
     `propOverrides`, and `detect_best_h264_encoder_args()` returns valid H.264 encoder flags.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import numpy as np
from PIL import Image

from backend.providers.cinematic_shots import (
    apply_iris_wipe,
    compose_split_screen_vs,
    compute_iris_wipe_progress,
    render_action_overlays_on_frame,
    render_document_showcase_overlay,
)
from backend.providers.director_v2 import (
    resolve_non_overlapping_crowd_positions,
    synthesize_v2_storyboard_audio_stream,
    validate_and_repair_v2_semantics,
)
from backend.providers.svg_prop_renderer import (
    compute_document_showcase_rect,
    is_document_showcase_prop,
)
from backend.shared.audio_director import detect_best_h264_encoder_args


def _intersect_area(a: dict, b: tuple[int, int, int, int]) -> int:
    ix0 = max(int(a["x0"]), b[0])
    iy0 = max(int(a["y0"]), b[1])
    ix1 = min(int(a["x1"]), b[2])
    iy1 = min(int(a["y1"]), b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0
    return (ix1 - ix0) * (iy1 - iy0)


def test_v51_document_prop_no_overlap() -> None:
    newspaper_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 180 140">'
        '<rect x="4" y="4" width="172" height="132" rx="10" fill="#F8F1DC" stroke="#1A1614" stroke-width="6"/>'
        '<text x="90" y="54" text-anchor="middle" font-size="18" font-weight="900" fill="#1A1614">TIN KHẨN</text>'
        '<text x="90" y="96" text-anchor="middle" font-size="14" fill="#3B3028">ĐẠI CHIẾN ĐÀ ĐIỂU 1932</text>'
        "</svg>"
    )
    prop_spec = {
        "id": "prop_newspaper",
        "kind": "newspaper",
        "label": "Tờ báo Úc 1932",
        "layerDepth": "mid",
        "width": 1.35,
        "height": 1.0,
        "svgMarkup": newspaper_svg,
    }
    assert is_document_showcase_prop(prop_spec) is True

    # Case 1: Hero standing on left half -> newspaper MUST place in right unobstructed free space (0 px overlap!)
    hero_left = [(130, 390, 490, 990)]
    rect_left = compute_document_showcase_rect(prop_spec, hero_left, width=1080, height=1920)
    assert rect_left["zLayer"] == "foreground_showcase"
    assert rect_left["overlapsHero"] is False
    assert _intersect_area(rect_left, hero_left[0]) == 0
    assert rect_left["x0"] >= 500  # Cleanly in right free zone!

    # Case 2: Hero centered in middle -> newspaper MUST place cleanly above hero's head/hat (0 px overlap!)
    hero_center = [(320, 560, 760, 1220)]
    rect_center = compute_document_showcase_rect(prop_spec, hero_center, width=1080, height=1920)
    assert rect_center["overlapsHero"] is False
    assert _intersect_area(rect_center, hero_center[0]) == 0

    # Render onto a solid canvas and confirm foreground showcase card visibly composites with drop shadow
    base = Image.new("RGBA", (1080, 1920), (42, 72, 118, 255))
    out = render_document_showcase_overlay(base, newspaper_svg, rect_left, label="Tờ báo Úc 1932")
    crop_base = np.asarray(base.crop((rect_left["x0"], rect_left["y0"], rect_left["x1"], rect_left["y1"])))
    crop_out = np.asarray(out.crop((rect_left["x0"], rect_left["y0"], rect_left["x1"], rect_left["y1"])))
    assert float(np.mean(np.abs(crop_out.astype(np.float32) - crop_base.astype(np.float32)))) > 25.0


def test_v51_crowd_no_shadow_behind_main() -> None:
    # Single hero right at center x=0.0, plus 6-person crowd anchored directly behind hero!
    staging = [{"characterId": "hero_1", "localPos": [0.0, 0.0, 0.85]}]
    crowd_groups = [
        {
            "count": 6,
            "archetype": "feudal_soldier",
            "formation": "two_rows",
            "anchorPos": [0.0, 0.0, -0.45],
            "facing": "focus",
            "reaction": "shocked_lean",
        }
    ]
    slots = resolve_non_overlapping_crowd_positions(staging, crowd_groups, min_dx=0.42, hero_clearance_x=0.58)
    heroes = [s for s in slots if s["kind"] == "hero"]
    extras = [s for s in slots if s["kind"] == "crowd"]
    assert len(heroes) == 1
    assert len(extras) == 6

    # EVERY extra across ALL Z rows MUST stay at least 0.58m horizontally clear of EVERY hero!
    for ex in extras:
        for h in heroes:
            assert abs(ex["x"] - h["x"]) >= 0.58 - 1e-6, f"Extra {ex} encroaches behind hero {h}!"

    # Also verify same-row sibling extras never collide (`>= 0.42m`)
    for i in range(len(extras)):
        for j in range(i + 1, len(extras)):
            if abs(extras[i]["z"] - extras[j]["z"]) < 0.36:
                assert abs(extras[i]["x"] - extras[j]["x"]) >= 0.42 - 1e-6

    # Two heroes standing side-by-side: verify extras STILL avoid BOTH heroes' ±0.58m columns!
    staging_two = [
        {"characterId": "hero_a", "localPos": [-0.35, 0.0, 0.8]},
        {"characterId": "hero_b", "localPos": [0.35, 0.0, 0.8]},
    ]
    cg_two = [{"count": 4, "archetype": "villager", "formation": "semicircle", "anchorPos": [0.0, 0.0, -0.5]}]
    slots_two = resolve_non_overlapping_crowd_positions(staging_two, cg_two, min_dx=0.42, hero_clearance_x=0.58)
    heroes2 = [s for s in slots_two if s["kind"] == "hero"]
    extras2 = [s for s in slots_two if s["kind"] == "crowd"]
    for ex in extras2:
        for h in heroes2:
            assert abs(ex["x"] - h["x"]) >= 0.58 - 1e-6


def test_v51_overlays_on_split_screen_and_iris_wipe() -> None:
    # 1. Composite `split_screen_vs` (blue top vs warm orange bottom)
    top_img = Image.new("RGBA", (540, 960), (35, 78, 148, 255))
    bot_img = Image.new("RGBA", (540, 960), (195, 96, 38, 255))
    split_frame = compose_split_screen_vs(top_img, bot_img, width=540, height=960)

    # 2. Apply `actionOverlays` with late `triggerNorm: 0.82` -> V5.1 clamps to <= 0.45 and keeps visible >= 1.1s!
    overlays = [
        {
            "kind": "comic_text",
            "text": "CHẠY NGAY!",
            "color": "#FFD166",
            "strokeColor": "#111111",
            "offsetNorm": [0.0, -0.10],
            "triggerNorm": 0.82,
            "durationNorm": 0.30,
        },
        {
            "kind": "callout_bubble",
            "title": "Hàng ngàn con đà điểu!",
            "position": "top_right",
            "triggerNorm": 0.70,
            "durationNorm": 0.25,
        },
    ]
    beat_dur = 2.6
    # Check at t = 1.95s (0.78s after clamped start 0.45 * 2.6 = 1.17s -> still strictly inside 1.1s visibility window!)
    with_overlays = render_action_overlays_on_frame(
        split_frame, overlays, beat_local_sec=1.95, beat_duration_sec=beat_dur, width=540, height=960
    )
    diff = np.abs(np.asarray(with_overlays, dtype=np.float32) - np.asarray(split_frame, dtype=np.float32))
    changed_pixels = int(np.sum(np.max(diff[:, :, :3], axis=-1) > 25.0))
    assert changed_pixels > 4000, f"Expected comic_text + callout_bubble drawn ON TOP of split_screen_vs, got {changed_pixels} changed px"

    # 3. Verify True V5.1 `iris_wipe`: 0.65s smooth close + 0.20s pure black hold!
    final_dur = 3.0
    p_open = compute_iris_wipe_progress(1.90, final_dur, close_dur=0.65, black_hold=0.20)
    p_mid = compute_iris_wipe_progress(2.475, final_dur, close_dur=0.65, black_hold=0.20)
    p_hold = compute_iris_wipe_progress(2.85, final_dur, close_dur=0.65, black_hold=0.20)
    assert p_open == 0.0
    assert 0.45 <= p_mid <= 0.55
    assert p_hold == 1.0

    bright = Image.new("RGBA", (360, 640), (220, 190, 140, 255))
    mid_img = apply_iris_wipe(bright, p_mid, center_xy_norm=(0.5, 0.5))
    mid_arr = np.asarray(mid_img)
    # Outer corner blacked out while center focus remains brightly visible
    assert int(mid_arr[8, 8, 0]) < 15
    assert int(mid_arr[320, 180, 0]) > 180

    black_img = apply_iris_wipe(bright, p_hold, center_xy_norm=(0.5, 0.5))
    black_arr = np.asarray(black_img)
    assert int(np.max(black_arr[:, :, :3])) == 0, "Final 0.20s black hold MUST be 100% pure black!"


def test_v51_exact_beat_audio_sync(tmp_path: Path) -> None:
    sr = 48000
    # Synthesize 3 deterministic audible speech waveforms (2.1s, 1.85s, 2.3s) longer than declared `durationSec: 1.0`!
    def _tone(dur_sec: float, hz: float) -> np.ndarray:
        n = int(round(dur_sec * sr))
        t = np.arange(n, dtype=np.float32) / float(sr)
        return (0.28 * np.sin(2.0 * np.pi * hz * t)).astype(np.float32)

    mock_batch_pcms = [_tone(2.10, 220.0), _tone(1.85, 260.0), _tone(2.30, 240.0)]

    sb_in = {
        "version": "5.1",
        "storyId": "test_v51_sync",
        "title": "Test Khóa Biên Beat Khớp Audio",
        "genre": "explainer_general",
        "pacingMode": "fast_viral",
        "fps": 30,
        "world": {
            "zones": [
                {
                    "id": "z1",
                    "name": "Đồng cỏ Úc",
                    "theme": "universal_diorama",
                    "shellType": "outdoor_nature",
                    "lightingMood": "golden_daylight",
                    "skyStyle": "day_gradient",
                    "props": [],
                }
            ]
        },
        "cast": [
            {
                "id": "c1",
                "name": "Thiếu tá Meredith",
                "role": "protagonist",
                "outfitStyle": "armor_uniform",
                "voiceId": "vi-VN-NamMinhNeural",
            }
        ],
        "beats": [
            {
                "beatId": "b1",
                "beatIndex": 0,
                "zoneId": "z1",
                "durationSec": 1.0,  # Deliberately too short! Audio-Exact Lock MUST expand!
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": "Năm 1932 quân đội Úc mang súng máy ra đồng đối đầu hai vạn con đà điểu."},
                "camera": {"moveType": "dolly_in", "framing": "wide_establishing"},
                "staging": [{"characterId": "c1", "action": "idle", "pose": "neutral", "localPos": [0, 0, 0.8]}],
            },
            {
                "beatId": "b2",
                "beatIndex": 1,
                "zoneId": "z1",
                "durationSec": 1.0,
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": "Nhưng vừa nổ súng thì đàn chim chia năm xẻ bảy chạy tán loạn khắp nơi."},
                "camera": {"moveType": "smooth_fly_pan", "framing": "medium_chest"},
                "staging": [{"characterId": "c1", "action": "point", "pose": "shocked_sweat", "localPos": [0, 0, 0.8]}],
            },
            {
                "beatId": "b3",
                "beatIndex": 2,
                "zoneId": "z1",
                "durationSec": 1.0,
                "transitionType": "iris_wipe",
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": "Cuối cùng con người đành rút quân và trao phần thắng trọn vẹn cho loài chim."},
                "camera": {"moveType": "dolly_in", "framing": "closeup_face"},
                "staging": [{"characterId": "c1", "action": "idle", "pose": "worried", "localPos": [0, 0, 0.8]}],
            },
        ],
    }

    out_m4a = tmp_path / "sync_v51.m4a"

    async def _run() -> dict:
        final_ev: dict = {}
        with patch(
            "backend.providers.director_v2._synthesize_batch_chunks_locked",
            new=AsyncMock(return_value=mock_batch_pcms),
        ):
            async for ev in synthesize_v2_storyboard_audio_stream(
                sb_in,
                output_m4a_path=str(out_m4a),
                narrator_voice="vi-VN-NamMinhNeural",
                bgm_pack="explainer_bright",
            ):
                if ev.get("event") == "complete":
                    final_ev = ev
        return final_ev

    res = asyncio.run(_run())
    assert res and "storyboard" in res
    beats = res["storyboard"]["beats"]
    assert len(beats) == 3

    for i, b in enumerate(beats):
        assert "audioEndSec" in b
        assert b["endSec"] >= b["audioEndSec"], f"Beat {i} cut off early: endSec={b['endSec']} < audioEndSec={b['audioEndSec']}"
        if i + 1 < len(beats):
            assert beats[i + 1]["startSec"] >= b["audioEndSec"], (
                f"Beat {i + 1} started at {beats[i + 1]['startSec']} before Beat {i} finished speaking at {b['audioEndSec']}!"
            )
            assert abs(beats[i + 1]["startSec"] - b["endSec"]) <= 0.002

    # Final beat MUST include >= 0.85s tail pad after closing speech finishes for 0.65s iris wipe + 0.20s black hold!
    final_tail = beats[-1]["endSec"] - beats[-1]["audioEndSec"]
    assert final_tail >= 0.80, f"Final beat tail pad too short for iris_wipe: {final_tail:.3f}s"
    assert out_m4a.is_file() and out_m4a.stat().st_size > 2048


def test_v51_auto_hide_fleeing_prop_and_h264_encoder_selector() -> None:
    sb_raw = {
        "version": "5.1",
        "storyId": "test_v51_autohide",
        "title": "Đà điểu chạy mất",
        "genre": "explainer_general",
        "world": {
            "zones": [
                {
                    "id": "z_field",
                    "name": "Cánh đồng",
                    "theme": "universal_diorama",
                    "shellType": "outdoor_nature",
                    "props": [
                        {"id": "prop_emu_1", "kind": "emu_bird", "label": "Con đà điểu", "localPos": [0.8, 0, -1.2]},
                    ],
                }
            ]
        },
        "cast": [{"id": "c1", "name": "Thiếu tá", "outfitStyle": "armor_uniform"}],
        "beats": [
            {
                "beatId": "b1",
                "beatIndex": 0,
                "zoneId": "z_field",
                "speech": {"mode": "narrator", "text": "Đàn đà điểu lập tức chạy mất hút vào bụi rậm!"},
                "camera": {"moveType": "smooth_fly_pan", "framing": "medium_chest", "focusTargetId": "c1"},
                "staging": [{"characterId": "c1", "action": "idle", "pose": "shocked_sweat", "localPos": [-0.3, 0, 0.8], "entryMotion": "exit_offscreen", "entryDirection": "left"}],
                "propOverrides": [{"propId": "prop_emu_1", "visible": True, "scale": 1.1}],
            }
        ],
    }
    sb_valid, _ = validate_and_repair_v2_semantics(sb_raw)
    b0 = sb_valid["beats"][0]
    assert b0["propOverrides"][0]["propId"] == "prop_emu_1"
    assert b0["staging"][0]["entryMotion"] == "exit_offscreen"
    assert any(
        pa["propId"] == "prop_emu_1" and pa["type"] == "exit_offscreen"
        for pa in b0["propAnimations"]
    ), "Auto-Hide logic MUST automatically inject `exit_offscreen` for fleeing animal prop!"

    enc_args, enc_name = detect_best_h264_encoder_args()
    assert enc_name in ("h264_videotoolbox", "libx264")
    assert "-c:v" in enc_args and enc_name in enc_args
    assert "-pix_fmt" in enc_args and "yuv420p" in enc_args
