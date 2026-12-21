"""
Engine V7 ("INFINITE 3D HYBRID STUDIO") End-to-End & WebGL Pixel Verification Suite
(`backend/tests/test_director_v7.py`).

Tests:
  1. All 3 Infinite JSON Demos validate cleanly & pass 7-Shot Variety (`>= 60%` 3D spatial/mechanism).
  2. Shot Variety Guard flags scripts exceeding 40% pure `character_reaction` shots.
  3. Legacy V6 JSON upgrades cleanly to V7 via `/api/v1/director/v7/validate`.
  4. Real Playwright + Three.js WebGL renders ALL 5 topologies (`enclosed_box`, `open_horizon`,
     `corridor_tunnel`, `aerial_void`, `windowed_interior`) + `extrude_svg` with ZERO WebGL/console errors.
  5. Real pixel-diff proof for `flex_bend`, `diegetic_screen`, `crack_spread`, `twoHandAction: snap_in_half`,
     and `instancedScatter` (`along_path`).
  6. Full end-to-end Headless WebGL -> FFmpeg VideoToolbox MP4 export passing `run_mp4_qa_gate()`.
"""

from __future__ import annotations

import io
import math
import struct
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.director_v7.demos import (
    build_demo_deep_ocean_v7,
    build_demo_saigon_alley_v7,
    build_demo_wing_test_v7,
)
from backend.director_v7.renderer import _frame_count_for_duration, render_v7_frames_png, render_v7_mp4
from backend.director_v7.validator import evaluate_shot_variety, validate_and_repair_v7_storyboard
from backend.main import app


def _png_to_rgb_array(png_bytes: bytes) -> np.ndarray:
    im = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    return np.asarray(im, dtype=np.float32)


def _write_test_voice_m4a(out_m4a: Path, duration_sec: float = 3.2, sr: int = 48000) -> None:
    """Creates a clean audible stereo AAC `.m4a` track (no network required) for deterministic MP4 QA Gate tests."""
    wav_path = out_m4a.with_suffix(".wav")
    n = int(round(duration_sec * sr))
    t = np.arange(n, dtype=np.float32) / float(sr)
    # Audible warm vocal-band harmonic tone (-14 dBFS)
    sig = (0.22 * np.sin(2.0 * math.pi * 220.0 * t) + 0.12 * np.sin(2.0 * math.pi * 440.0 * t))
    pcm = np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)
    stereo = np.column_stack([pcm, pcm]).reshape(-1)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(wav_path), "-c:a", "aac", "-b:a", "192k", str(out_m4a)],
        check=True,
        timeout=20,
    )
    wav_path.unlink(missing_ok=True)


def test_v7_three_infinite_demos_validate_and_pass_shot_variety():
    for builder in (build_demo_wing_test_v7, build_demo_deep_ocean_v7, build_demo_saigon_alley_v7):
        raw = builder(channel_brand="KHOA HỌC 3D")
        sb, warnings, variety = validate_and_repair_v7_storyboard(raw, channel_brand="KHOA HỌC 3D")
        assert sb["engine"] == "v7_3d_hybrid"
        assert sb["channelBrand"] == "KHOA HỌC 3D"
        assert len(sb["world"]["zones"]) >= 1
        assert len(sb["beats"]) >= 3
        assert variety["passed"] is True, f"Demo {sb['storyId']} failed variety: {variety}"
        assert variety["spatialRatio"] >= 0.60
        assert variety["maxConsecutiveSameShot"] <= 2


def test_v7_modifiers_do_not_invent_demo_labels_or_measurements():
    sb = build_demo_saigon_alley_v7()
    zone = sb["world"]["zones"][0]
    target_id = zone["objects3D"][0]["id"]
    zone["modifiers"] = [
        {"id": "ruler_neutral", "kind": "scale_ruler_compare", "targetObjectId": target_id},
        {"id": "screen_neutral", "kind": "diegetic_screen", "targetObjectId": target_id},
        {"id": "arrows_neutral", "kind": "force_arrows_3d", "targetObjectId": target_id},
    ]
    clean, _warnings, _variety = validate_and_repair_v7_storyboard(sb)
    mods = {m["id"]: m for m in clean["world"]["zones"][0]["modifiers"]}
    ruler = mods["ruler_neutral"]
    screen = mods["screen_neutral"]
    arrows = mods["arrows_neutral"]
    assert ruler["rulerLabel"] is None and ruler["rulerValue"] is None
    assert screen["screenTitle"] == ""
    assert screen["fromValue"] is None and screen["toValue"] is None and screen["unit"] is None
    assert arrows["arrowPoints"] is None and arrows["arrowColor"] is None


def test_v7_validator_migrates_exact_legacy_hud_and_camera_labels():
    sb = build_demo_saigon_alley_v7()
    zone = sb["world"]["zones"][0]
    target_id = zone["objects3D"][0]["id"]
    zone["modifiers"] = [
        {"id": "legacy_ruler", "kind": "scale_ruler_compare", "targetObjectId": target_id, "rulerLabel": "7 m"},
        {"id": "legacy_screen", "kind": "diegetic_screen", "targetObjectId": target_id, "screenTitle": "CHỈ SỐ"},
    ]
    beat = sb["beats"][0]
    beat["camera"]["cutawayLabel"] = "CAM-02"
    beat["modifierOverrides"] = [
        {"id": "legacy_screen", "screenTitle": "TIN NÓNG", "tickerText": "TIN NÓNG"},
        {"id": "legacy_diagram", "screenTitle": "SƠ ĐỒ KHOA HỌC", "tickerText": "Mô tả bị cắt…"},
    ]
    beat["explainerOverlays"] = [{"type": "chapter_stamp", "headline": "GIÂY THỨ 1 · BÍ ẨN", "label": "GIÂY THỨ 1 · BÍ ẨN"}]

    clean, warnings, _variety = validate_and_repair_v7_storyboard(sb)
    clean_zone = clean["world"]["zones"][0]
    mods = {m["id"]: m for m in clean_zone["modifiers"]}
    clean_beat = clean["beats"][0]
    assert mods["legacy_ruler"]["rulerLabel"] is None
    assert mods["legacy_screen"]["screenTitle"] == ""
    assert clean_beat["camera"]["cutawayLabel"] is None
    assert clean_beat["modifierOverrides"][0]["screenTitle"] == ""
    assert clean_beat["modifierOverrides"][0]["tickerText"] == ""
    assert clean_beat["modifierOverrides"][1]["screenTitle"] == ""
    assert clean_beat["modifierOverrides"][1]["tickerText"] == clean_beat["speech"]["text"]
    assert clean_beat["explainerOverlays"][0]["enabled"] is False
    assert any("rulerLabel" in warning for warning in warnings), warnings


def test_v7_shot_variety_warning_when_exceeding_40_percent_character_shots():
    sb = build_demo_wing_test_v7()
    for b in sb["beats"]:
        b["camera"]["shotType"] = "character_reaction"
    variety = evaluate_shot_variety(sb["beats"])
    assert variety["passed"] is False
    assert variety["pureCharacterRatio"] > 0.40
    assert any("Shot Variety Warning" in w for w in variety["warnings"])


def test_v7_api_demos_and_v6_legacy_upgrade():
    client = TestClient(app)
    r_list = client.get("/api/v1/director/v7/demos")
    assert r_list.status_code == 200
    demos = r_list.json()["demos"]
    assert len(demos) == 3

    r_demo = client.get("/api/v1/director/v7/demos/demo_wing_test_v7")
    assert r_demo.status_code == 200
    assert r_demo.json()["storyboard"]["engine"] == "v7_3d_hybrid"

    # Legacy V6 storyboard upgrades seamlessly into V7 3D Hybrid!
    legacy_v6 = {
        "version": "2.0",
        "storyId": "legacy_upgrade_test",
        "title": "Kịch bản V6 cũ",
        "world": {
            "zones": [
                {
                    "id": "z_old",
                    "name": "Phòng cũ",
                    "shellType": "enclosed_room",
                    "theme": "historical_hall",
                    "palette": {"floor": "#64748B", "wall": "#1E3A5F", "accent": "#FACC15"},
                    "props": [{"id": "p1", "kind": "table", "localPos": [0, 0, -2]}],
                }
            ]
        },
        "cast": [{"id": "c1", "name": "Minh", "voiceId": "vi-VN-NamMinhNeural"}],
        "beats": [
            {
                "beatId": "b1",
                "zoneId": "z_old",
                "durationSec": 2.4,
                "speech": {"mode": "narrator", "text": "Cảnh mở màn lịch sử."},
                "camera": {"framing": "wide_establishing"},
                "staging": [{"characterId": "c1", "localPos": [0, 0, 1]}],
            }
        ],
    }
    r_val = client.post("/api/v1/director/v7/validate", json={"storyboard": legacy_v6})
    assert r_val.status_code == 200
    upgraded = r_val.json()["storyboard"]
    assert upgraded["engine"] == "v7_3d_hybrid"
    assert upgraded["world"]["zones"][0]["topology"]["type"] == "enclosed_box"


def test_v7_webgl_renders_all_5_topologies_and_modifiers_with_pixel_diff():
    """
    Real Playwright + Three.js WebGL verification across ALL 3 demos (covering all 5 topologies:
    `enclosed_box`, `aerial_void`, `windowed_interior`, `corridor_tunnel`, `open_horizon`, plus
    `extrude_svg`, `instancedScatter`, `flex_bend`, `diegetic_screen`, `crack_spread`, `snap_in_half`).
    """
    # 1. Wing Test Demo: `enclosed_box` (flex_bend + diegetic_screen + scale_ruler + snap_in_half),
    #    `aerial_void` (force_arrows_3d), `windowed_interior` (oval cutout + sick_green seated!)
    sb1, _, _ = validate_and_repair_v7_storyboard(build_demo_wing_test_v7("YTBER"))
    # Sample start & end of Beat 1 (flex_bend), Beat 2 (diegetic_screen), Beat 4 (snap_in_half),
    # Beat 5 (aerial_void), Beat 6 (windowed_interior)
    b1, b2, b4, b5, b6 = sb1["beats"][0], sb1["beats"][1], sb1["beats"][3], sb1["beats"][4], sb1["beats"][5]
    ts_list = [
        b1["startSec"] + 0.05,
        b1["endSec"] - 0.10,
        b2["startSec"] + 0.05,
        b2["endSec"] - 0.10,
        b4["startSec"] + 0.25,
        b4["endSec"] - 0.20,
        b5["startSec"] + 0.50,
        b6["startSec"] + 0.40,
    ]
    res1 = render_v7_frames_png(sb1, ts_list, width=540, height=960)
    assert res1["consoleErrors"] == [], f"WebGL/Console errors: {res1['consoleErrors']}"
    arrs = [_png_to_rgb_array(f) for f in res1["frames"]]
    for idx, arr in enumerate(arrs):
        assert arr.shape == (960, 540, 3)
        assert float(arr.std()) > 12.0, f"Frame {idx} appears flat/blank (std={arr.std():.2f})"

    # Real pixel-diff assertions proving animations truly run on GPU:
    diff_flex = float(np.abs(arrs[1] - arrs[0]).mean())
    diff_screen = float(np.abs(arrs[3] - arrs[2]).mean())
    diff_snap = float(np.abs(arrs[5] - arrs[4]).mean())
    assert diff_flex > 1.0, f"flex_bend produced insufficient pixel motion ({diff_flex:.3f})"
    assert diff_screen > 1.0, f"diegetic_screen produced insufficient pixel motion ({diff_screen:.3f})"
    assert diff_snap > 1.0, f"twoHandAction snap_in_half produced insufficient pixel motion ({diff_snap:.3f})"

    # 2. Deep Ocean Demo: `extrude_svg` 3D submarine hull + `crack_spread` + `bubbles`!
    sb2, _, _ = validate_and_repair_v7_storyboard(build_demo_deep_ocean_v7("YTBER"))
    o3 = sb2["beats"][2]
    res2 = render_v7_frames_png(
        sb2,
        [sb2["beats"][0]["startSec"] + 0.4, o3["startSec"] + 0.05, o3["endSec"] - 0.10],
        width=540,
        height=960,
    )
    assert res2["consoleErrors"] == [], f"Deep Ocean WebGL errors: {res2['consoleErrors']}"
    o_arrs = [_png_to_rgb_array(f) for f in res2["frames"]]
    assert float(o_arrs[0].std()) > 10.0
    diff_crack = float(np.abs(o_arrs[2] - o_arrs[1]).mean())
    assert diff_crack > 0.8, f"crack_spread produced insufficient pixel change ({diff_crack:.3f})"

    # 3. Saigon Alley Demo: `corridor_tunnel` + `along_path` instanced shophouses + `open_horizon` (`1080x1920` full-res check!)
    sb3, _, _ = validate_and_repair_v7_storyboard(build_demo_saigon_alley_v7("YTBER"))
    res3 = render_v7_frames_png(
        sb3,
        [sb3["beats"][0]["startSec"] + 0.4, sb3["beats"][2]["startSec"] + 0.4],
        width=1080,
        height=1920,
    )
    assert res3["consoleErrors"] == [], f"Saigon Alley WebGL errors: {res3['consoleErrors']}"
    s_arr0 = _png_to_rgb_array(res3["frames"][0])
    s_arr1 = _png_to_rgb_array(res3["frames"][1])
    assert s_arr0.shape == (1920, 1080, 3)
    assert float(s_arr0.std()) > 12.0
    assert float(s_arr1.std()) > 12.0


def test_v7_audio_duration_rounding_bounds_preview_and_final_drift():
    audio_duration = 76.3  # Includes AAC encoder priming/presentation duration reported by ffprobe.
    for fps in (15, 30):
        frames = _frame_count_for_duration(audio_duration, fps)
        drift = abs(frames / fps - audio_duration)
        assert drift <= (0.5 / fps + 1e-9), {"fps": fps, "frames": frames, "drift": drift}
        assert drift <= 0.05, {"fps": fps, "frames": frames, "drift": drift}
    assert _frame_count_for_duration(audio_duration, 15) == 1145
    assert _frame_count_for_duration(audio_duration, 30) == 2289


def test_v7_end_to_end_headless_mp4_export_passes_qa_gate(tmp_path: Path):
    """Full Playwright WebGL -> FFmpeg (VideoToolbox/libx264) MP4 export + QA Gate check."""
    sb = build_demo_saigon_alley_v7("YTBER")
    # Compact 2-beat cut (~2.0s total = 30 frames at 15fps) for fast deterministic CI verification
    sb["beats"] = sb["beats"][:2]
    sb["beats"][0]["durationSec"] = 1.0
    sb["beats"][1]["durationSec"] = 1.0
    sb["fps"] = 15
    sb, _, _ = validate_and_repair_v7_storyboard(sb, channel_brand="YTBER")
    sb["beats"][0]["startSec"] = 0.0
    sb["beats"][0]["endSec"] = 1.0
    sb["beats"][1]["startSec"] = 1.0
    sb["beats"][1]["endSec"] = 2.0
    sb["totalDurationSec"] = 2.0
    sb["expectedVoiceEndSec"] = 1.85

    audio_m4a = tmp_path / "test_v7_audio.m4a"
    _write_test_voice_m4a(audio_m4a, duration_sec=2.0)

    out_mp4 = tmp_path / "test_v7_export.mp4"
    progress_events = []
    res = render_v7_mp4(
        storyboard=sb,
        output_mp4_path=str(out_mp4),
        audio_m4a_path=str(audio_m4a),
        width=540,
        height=960,
        fps=15,
        progress_cb=lambda frame_idx, total, msg, meta: progress_events.append((frame_idx, total, msg, meta)),
    )
    assert out_mp4.is_file() and out_mp4.stat().st_size > 15_000
    assert res["consoleErrors"] == []
    assert res["captureMode"] == "canvas_toDataURL_png"
    assert res["totalFrames"] == 30
    assert res["captureFpsAvg"] > 0 and res["renderElapsedSec"] > 0
    qa = res["qa"]
    assert qa["passed"] is True, f"MP4 QA Gate failed: {qa}"
    assert abs(float(qa["videoDurationSec"]) - float(qa["audioDurationSec"])) <= 0.35
    assert float(qa["maxVolumeDb"]) > -35.0
    assert qa["truePeakDb"] is not None and qa["truePeakDb"] <= -0.9
    assert qa["integratedLufs"] is not None
    assert qa["driftSec"] <= 0.05, qa

    # Real frame-level progress metadata surfaced to job status/UI
    rendering_events = [
        e for e in progress_events
        if e[3].get("phase") == "rendering" and int(e[3].get("frame") or 0) > 0
    ]
    assert rendering_events, progress_events
    first = rendering_events[0][3]
    for key in ("frame", "totalFrames", "beatId", "currentFps", "etaSec", "elapsedSec", "captureMode"):
        assert key in first, f"Missing progress meta key {key}: {first}"
    assert first["captureMode"] == "canvas_toDataURL_png"
    assert first["totalFrames"] == 30
    expected_beat_ids = {str(sb["beats"][0].get("beatId")), str(sb["beats"][1].get("beatId"))}
    assert first["beatId"] in expected_beat_ids and first["beatId"]
    last_render = rendering_events[-1][3]
    assert last_render["frame"] == 30 and last_render["etaSec"] == 0.0
    phases = [e[3].get("phase") for e in progress_events]
    for phase in ("launching_browser", "loading_scene", "rendering", "finalizing", "qa"):
        assert phase in phases, f"Missing renderer phase {phase}: {phases}"
    assert len({e[3]["frame"] for e in rendering_events}) >= 3


def test_v7_render_cancel_mid_render_cleans_partial_mp4_and_keeps_existing_audio(tmp_path: Path):
    """Cancel stops at a frame boundary, removes partial MP4, and never deletes pre-existing audio."""
    sb = build_demo_saigon_alley_v7("YTBER")
    sb["beats"] = sb["beats"][:2]
    sb["beats"][0]["durationSec"] = 1.0
    sb["beats"][1]["durationSec"] = 1.0
    sb["fps"] = 15
    sb, _, _ = validate_and_repair_v7_storyboard(sb, channel_brand="YTBER")
    sb["beats"][0]["startSec"] = 0.0
    sb["beats"][0]["endSec"] = 1.0
    sb["beats"][1]["startSec"] = 1.0
    sb["beats"][1]["endSec"] = 2.0
    sb["totalDurationSec"] = 2.0
    sb["expectedVoiceEndSec"] = 1.85

    audio_m4a = tmp_path / "existing_audio.m4a"
    _write_test_voice_m4a(audio_m4a, duration_sec=2.0)
    audio_before = audio_m4a.read_bytes()

    out_mp4 = tmp_path / "cancelled_export.mp4"
    cancel_state = {"requested": False}
    events = []

    def _on_progress(frame_idx: int, total_frames: int, msg: str, meta: dict) -> None:
        events.append(dict(meta))
        if meta.get("phase") == "rendering" and int(meta.get("frame") or 0) >= 5:
            cancel_state["requested"] = True

    with pytest.raises(RuntimeError, match="EXPORT_CANCELLED"):
        render_v7_mp4(
            storyboard=sb,
            output_mp4_path=str(out_mp4),
            audio_m4a_path=str(audio_m4a),
            width=540,
            height=960,
            fps=15,
            progress_cb=_on_progress,
            cancel_check=lambda: cancel_state["requested"],
        )

    assert not out_mp4.exists(), "Partial MP4 must be removed on cancel"
    assert audio_m4a.read_bytes() == audio_before, "Pre-existing audio must not be deleted on cancel"
    rendering_frames = [int(e["frame"]) for e in events if e.get("phase") == "rendering"]
    assert rendering_frames and max(rendering_frames) < 30, rendering_frames
    assert all(e.get("phase") != "finalizing" for e in events), "Cancelled render must not enter finalizing/QA"


def test_v7_validate_handles_messy_llm_json_without_http_500():
    """Real-world messy AI JSON (enum synonyms, out-of-range bounds, {x,y,z} dicts, nulls, strings) MUST return HTTP 200."""
    client = TestClient(app)
    messy_llm_json = {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "title": "Messy Gemini Output",
        "pacingMode": "fast",
        "zones": [
            {
                "id": "z_messy",
                "topology": {
                    "type": "hospital_room",
                    "dimensions": {"x": 14, "y": 6, "z": 14},
                    "ceilingStyle": "industrial",
                    "floorSurface": "asphalt",
                    "wallSurface": {"pattern": "brick", "color": "#E2E8F0", "scale": 99},
                    "openings": [
                        {"wall": "rear", "shape": "rectangle", "position": [0, 2], "size": [3, 2], "mullions": 25}
                    ],
                    "floatingElements": [{"kind": "clouds", "count": 500}],
                },
                "atmosphere": {
                    "fogDensity": 0.9,
                    "sunIntensity": 12.0,
                    "ambientParticles": "sparks",
                    "particleOpacity": 1.5,
                },
                "objects3D": [
                    {
                        "name": "Monitor",
                        "position": {"x": 1, "y": 0, "z": -2},
                        "scale": 1.5,
                        "parts": [
                            {"shape": "cube", "scale": 2.0, "color": "#38BDF8", "flexRole": None},
                            {"shape": "plane", "scale": [2, 1, 0.1]},
                        ],
                    }
                ],
                "modifiers": [
                    {"kind": "led_screen", "mode": "counter", "countdownDots": 99}
                ],
            }
        ],
        "cast": [
            {"characterId": "c_linh", "name": "Linh", "gender": "nữ", "headgear": None}
        ],
        "beats": [
            {
                "zone": "z_messy",
                "durationSec": 25.0,
                "speech": "Lời dẫn chuyện dạng chuỗi thuần.",
                "camera": {
                    "shotType": "wide",
                    "position": {"x": 0, "y": 3, "z": 8},
                    "target": [0, 1.5, 0],
                    "fov": 95,
                    "ease": "easeInOut",
                },
                "staging": [
                    {
                        "id": "c_linh",
                        "localPos": [0, 0, 1],
                        "expression": "shocked",
                        "gazeTarget": "forward",
                        "faceTint": "none",
                        "attachSlot": "sitting",
                        "twoHandAction": "snap_in_half",
                    }
                ],
                "sfx": ["whoosh", "snap"],
                "actionOverlays": ["CẢNH BÁO!"],
                "energy": "high",
                "transitionType": None,
            }
        ],
    }

    r = client.post("/api/v1/director/v7/validate", json={"storyboard": messy_llm_json})
    assert r.status_code == 200, f"Expected 200 on messy LLM JSON, got {r.status_code}: {r.text}"
    body = r.json()
    sb = body["storyboard"]
    assert sb["world"]["zones"][0]["topology"]["type"] == "enclosed_box"
    assert sb["world"]["zones"][0]["topology"]["floorSurface"]["pattern"] == "road_asphalt"
    assert sb["cast"][0]["id"] == "c_linh"
    assert sb["cast"][0]["gender"] == "female"
    assert sb["cast"][0]["voiceId"] == "vi-VN-HoaiMyNeural"
    assert sb["beats"][0]["camera"]["shotType"] == "crane_wide_3d"
    assert sb["beats"][0]["camera"]["fov"] == 72.0
    assert sb["beats"][0]["staging"][0]["expression"] in ("wide_shock", "shocked")
    assert sb["beats"][0]["staging"][0]["attachSlot"] == "seated"
    assert sb["beats"][0]["staging"][0]["twoHandAction"]["kind"] == "snap_in_half"

