"""
Phase 2A regression unit tests for Engine V7 bugs 1–6 + edge cases
(`backend/tests/test_v7_phase2a_fixes.py`).

Frontend TypeScript modules have no JS test runner in this repo, so source-level
guards verify the exact invariants fixed in bugs 1–5 alongside backend behavioral
tests. Bug 6 + renderer edge cases are exercised with real helpers/FFmpeg.
"""

from __future__ import annotations

import inspect
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.director_v7 import renderer as rd
from backend.director_v7.aspect import (
    align_aspect_and_dimensions,
    dimensions_for_aspect_ratio,
    resolve_v7_render_dimensions,
)
from backend.director_v7.validator import validate_and_repair_v7_storyboard
from backend.routers.director_v7 import RenderV7Request
from backend.shared.audio_director import run_mp4_qa_gate

REPO_ROOT = Path(__file__).resolve().parents[2]


def _frontend_src(rel: str) -> str:
    return (REPO_ROOT / "frontend" / "src" / rel).read_text(encoding="utf-8")


def _minimal_v7_storyboard() -> dict:
    return {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "phase2a_unit_test",
        "title": "Phase 2A Unit Test",
        "genre": "explainer_general",
        "pacingMode": "fast_viral",
        "fps": 30,
        "world": {
            "zones": [
                {
                    "id": "z1",
                    "name": "Test Zone",
                    "topology": {
                        "type": "enclosed_box",
                        "dimensions": [16.0, 8.0, 18.0],
                        "ceilingStyle": "truss_beams",
                    },
                    "objects3D": [
                        {
                            "id": "obj1",
                            "position": [1.0, 1.0, 1.0],
                            "parts": [
                                {"shape": "box", "position": [0.0, 0.0, 0.0], "color": "#FF0000"},
                                {"shape": "cylinder", "position": [0.0, 1.0, 0.0], "color": "#00FF00"},
                            ],
                        }
                    ],
                    "modifiers": [
                        {
                            "id": "crack1",
                            "kind": "crack_spread",
                            "targetObjectId": "obj1",
                            "crackOffset": [0.2, 0.3, 0.4],
                            "crackLength": 2.0,
                        }
                    ],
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
                    "text": "Xin chào.",
                },
                "camera": {"shotType": "crane_wide_3d"},
                "staging": [],
            }
        ],
    }


# ---------------------------------------------------------------------------
# Bug 1: palette accent fallback + hidden parts must not create fake boxes
# ---------------------------------------------------------------------------


def test_phase2a_bug1_palette_fallback_and_hidden_parts_preserved():
    runtime = _frontend_src("engine3d/EngineV7Runtime.ts")
    assembler = _frontend_src("engine3d/objectAssembler.ts")
    types = _frontend_src("engine3d/typesV7.ts")

    # Zone palette accent reaches the object assembler fallback instead of hardcoded yellow.
    assert "assembleObject3DV7(objSpec, this.bag, this.svgCache, z.palette?.accent)" in runtime
    assert "const fallbackColor = paletteAccent || '#E2E8F0';" in assembler
    assert "color: fallbackColor" in assembler
    assert "color: '#FACC15'" not in assembler

    # Authoring `visible: false` on every part yields an empty group, never a fake rounded_box.
    assert "visible?: boolean;" in types
    assert "hasAuthoredParts = Array.isArray(spec.parts) && spec.parts.length > 0" in assembler
    assert "if (part.visible === false) continue;" in assembler
    assert "const parts = hasAuthoredParts" in assembler

    sb = _minimal_v7_storyboard()
    sb["world"]["zones"][0]["objects3D"][0]["parts"] = [
        {"shape": "box", "visible": False, "color": "#FF0000"},
        {"shape": "cylinder", "visible": False, "color": "#00FF00"},
    ]
    clean, _warnings, _variety = validate_and_repair_v7_storyboard(sb)
    parts = clean["world"]["zones"][0]["objects3D"][0]["parts"]
    assert len(parts) == 2
    assert all(p.get("visible") is False for p in parts)


# ---------------------------------------------------------------------------
# Bug 2: twoHandAction only draws authored props; present_board needs artwork
# ---------------------------------------------------------------------------


def test_phase2a_bug2_authored_two_hand_props_and_present_board_artwork():
    rig = _frontend_src("engine3d/CharacterRigV7.ts")

    assert "const hasAuthoredProp = Boolean(authoredPropSvg && svgCache?.has(authoredPropSvg));" in rig
    assert "(tha.kind === 'count_fingers' || hasAuthoredProp)" in rig
    assert "if (tha && canDrawTwoHandAction)" in rig
    assert (
        "const propAccent = tha.propColor || this.spec.accentColor || this.spec.primaryColor || '#1D4ED8';"
        in rig
    )
    # `present_board` must not draw a floating `propLabel` without board artwork.
    board_block = rig.split("} else if (tha.kind === 'present_board')", 1)[1].split(
        "} else if (tha.kind === 'count_fingers')", 1
    )[0]
    assert "if (propImg) {" in board_block
    assert "ctx.fillText" not in board_block
    assert "ctx.drawImage(propImg" in board_block
    assert "propImg || tha.propLabel" not in rig

    sb = _minimal_v7_storyboard()
    sb["cast"] = [
        {
            "id": "c1",
            "name": "Minh",
            "gender": "male",
            "primaryColor": "#1D4ED8",
            "accentColor": "#F97316",
        }
    ]
    sb["beats"][0]["staging"] = [
        {
            "characterId": "c1",
            "position": [0.0, 0.0, 1.5],
            "twoHandAction": {
                "kind": "present_board",
                "propSvg": "<svg viewBox='0 0 10 10'><rect width='10' height='10' fill='#fff'/></svg>",
                "propLabel": "Bảng",
            },
        }
    ]
    clean, _warnings, _variety = validate_and_repair_v7_storyboard(sb)
    tha = clean["beats"][0]["staging"][0]["twoHandAction"]
    assert tha["kind"] == "present_board"
    assert tha.get("propSvg")


# ---------------------------------------------------------------------------
# Bug 3: open_rafters has rafters only (no slab / truss beams / lamps)
# ---------------------------------------------------------------------------


def test_phase2a_bug3_open_rafters_topology_distinct():
    topo = _frontend_src("engine3d/topologyBuilder.ts")
    assert "if (topo.ceilingStyle !== 'open_rafters') {" in topo
    assert "if (topo.ceilingStyle === 'truss_beams') {" in topo
    assert "topo.ceilingStyle === 'truss_beams' || topo.ceilingStyle === 'open_rafters'" not in topo
    open_block = topo.split("} else if (topo.ceilingStyle === 'open_rafters') {", 1)[1].split(
        "} else if (topo.ceilingStyle === 'arched'", 1
    )[0]
    assert "H - 0.18" in open_block
    assert "H - 0.08" in open_block

    sb = _minimal_v7_storyboard()
    sb["world"]["zones"][0]["topology"]["ceilingStyle"] = "rafter"
    clean, _warnings, _variety = validate_and_repair_v7_storyboard(sb)
    assert clean["world"]["zones"][0]["topology"]["ceilingStyle"] == "open_rafters"


# ---------------------------------------------------------------------------
# Bug 4 + edge: spatial clamp (outdoor/aerial/open_rafters) + freshness hidden files
# ---------------------------------------------------------------------------


def test_phase2a_bug4_camera_clamp_open_rafters_and_outdoor_bounds():
    camera = _frontend_src("engine3d/CameraDirectorV7.ts")
    assert "topology?.ceilingStyle === 'open_rafters'" in camera
    assert "H + 0.75" in camera

    aerial_block = camera.split("if (type === 'aerial_void') {", 1)[1].split(
        "// `open_horizon`", 1
    )[0]
    assert "minX: -Infinity" in aerial_block
    assert "maxX: Infinity" in aerial_block
    assert "minY: -Infinity" in aerial_block
    assert "maxY: Infinity" in aerial_block
    assert "minZ: -Infinity" in aerial_block
    assert "maxZ: Infinity" in aerial_block

    open_block = camera.split("// `open_horizon`", 1)[1].split("}\n}", 1)[0]
    assert "minX: -Infinity" in open_block
    assert "maxX: Infinity" in open_block
    assert "maxY: Infinity" in open_block
    assert "minY: 0.35" in open_block


def test_edge_frontend_freshness_ignores_hidden_files(tmp_path: Path):
    dist = tmp_path / "dist"
    src = tmp_path / "src"
    dist.mkdir()
    src.mkdir()
    index = dist / "index.html"
    index.write_text("<html></html>", encoding="utf-8")
    base_time = 1_700_000_000
    os.utime(index, (base_time, base_time))

    app = src / "app.ts"
    app.write_text("export const app = 1;\n", encoding="utf-8")
    os.utime(app, (base_time - 20, base_time - 20))

    ds_store = src / ".DS_Store"
    ds_store.write_text("junk", encoding="utf-8")
    os.utime(ds_store, (base_time + 50, base_time + 50))

    hidden_dir = src / ".cache"
    hidden_dir.mkdir()
    hidden_child = hidden_dir / "generated.ts"
    hidden_child.write_text("export const x = 1;\n", encoding="utf-8")
    os.utime(hidden_child, (base_time + 80, base_time + 80))

    assert rd._check_frontend_dist_freshness(dist, src) is None

    app.write_text("export const app = 2;\n", encoding="utf-8")
    os.utime(app, (base_time + 40, base_time + 40))
    freshness_error = rd._check_frontend_dist_freshness(dist, src)
    assert freshness_error is not None
    assert "frontend/dist đã cũ" in freshness_error
    assert "app.ts" in freshness_error

    missing_dist = tmp_path / "no_dist"
    missing_error = rd._check_frontend_dist_freshness(missing_dist, src)
    assert missing_error is not None and "chưa được build" in missing_error


# ---------------------------------------------------------------------------
# Bug 5: crack_spread mounts on the real target object (local offset, deny missing)
# ---------------------------------------------------------------------------


def test_phase2a_bug5_crack_spread_attaches_to_real_target():
    mods = _frontend_src("engine3d/modifiers3d.ts")
    runtime = _frontend_src("engine3d/EngineV7Runtime.ts")

    assert "attachTo?: THREE.Object3D;" in mods
    crack_block = mods.split("function buildCrackSpreadModifier", 1)[1].split(
        "function buildForceArrowsModifier", 1
    )[0]
    assert "basePosition" not in crack_block
    assert "group.position.set(off[0], off[1], off[2]);" in crack_block
    assert "attachTo: targetObj?.root," in crack_block
    assert "group.visible = Boolean(active && targetObj);" in crack_block
    assert "if (!active || !targetObj) return;" in crack_block

    assert "(handle.attachTo ?? zRoot).add(handle.group);" in runtime

    sb = _minimal_v7_storyboard()
    clean, _warnings, _variety = validate_and_repair_v7_storyboard(sb)
    mod = {m["id"]: m for m in clean["world"]["zones"][0]["modifiers"]}["crack1"]
    assert mod["targetObjectId"] == "obj1"
    assert mod["crackOffset"] == [0.2, 0.3, 0.4]


# ---------------------------------------------------------------------------
# Bug 6: audio/audio frame alignment + AAC priming compensation + aspectRatio
# ---------------------------------------------------------------------------


def test_phase2a_bug6_frame_rounding_priming_filter_and_qa_threshold():
    assert rd._frame_count_for_duration(2.0, 15) == 30
    assert rd._frame_count_for_duration(2.0 + (0.2 / 15.0), 15) == 30
    assert rd._frame_count_for_duration(2.0 + (0.6 / 15.0), 15) == 31
    assert rd._frame_count_for_duration(0.01, 15) == 1
    with pytest.raises(ValueError):
        rd._frame_count_for_duration(0.0, 15)
    with pytest.raises(ValueError):
        rd._frame_count_for_duration(2.0, 0)

    audio_filter = rd._build_audio_timeline_filter(2.0)
    assert "aresample=async=1:first_pts=0" in audio_filter
    assert "apad=whole_dur=2.000000" in audio_filter
    assert "atrim=start=0:end=2.000000" in audio_filter
    assert "asetpts=PTS-STARTPTS" in audio_filter

    default_drift = inspect.signature(run_mp4_qa_gate).parameters["max_drift_sec"].default
    assert default_drift == 0.05


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs ffmpeg/ffprobe")
def test_phase2a_bug6_aac_priming_filter_keeps_av_drift_under_50ms(tmp_path: Path):
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    ffprobe = shutil.which("ffprobe") or "ffprobe"
    m4a = tmp_path / "voice.m4a"
    subprocess.run(
        [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000:duration=1.037",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(m4a),
        ],
        check=True,
        timeout=30,
    )
    probed_dur = rd._probe_audio_duration_sec(str(m4a))
    assert probed_dur > 0.9
    fps = 15
    total_frames = rd._frame_count_for_duration(probed_dur, fps)
    total_dur = total_frames / float(fps)
    out_mp4 = tmp_path / "aligned.mp4"
    subprocess.run(
        [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c=black:s=180x320:r={fps}",
            "-i", str(m4a),
            "-frames:v", str(total_frames),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-r", str(fps),
            "-af", rd._build_audio_timeline_filter(total_dur),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
        timeout=45,
    )
    probe = subprocess.run(
        [
            ffprobe, "-v", "error", "-print_format", "json",
            "-show_streams", "-show_format", str(out_mp4),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
    )
    info = json.loads(probe.stdout)
    streams = {s.get("codec_type"): s for s in info.get("streams") or []}
    v_dur = float(streams["video"].get("duration") or 0.0)
    a_dur = float(streams["audio"].get("duration") or 0.0)
    assert abs(v_dur - a_dur) <= 0.05, f"drift={abs(v_dur - a_dur):.4f}s video={v_dur} audio={a_dur}"


def test_phase2a_bug6_aspect_ratio_normalization_and_canvas_contract():
    for aspect, expected_dims in (
        ("9:16", (1080, 1920)),
        ("16:9", (1920, 1080)),
        ("1:1", (1080, 1080)),
    ):
        assert dimensions_for_aspect_ratio(aspect) == expected_dims
        ratio, w, h = align_aspect_and_dimensions(1080, 1920, aspect)
        assert ratio == aspect and (w, h) == expected_dims

        sb = _minimal_v7_storyboard()
        sb.pop("width", None)
        sb.pop("height", None)
        sb["meta"] = {"aspectRatio": aspect}
        clean, _warnings, _variety = validate_and_repair_v7_storyboard(sb)
        assert clean["aspectRatio"] == aspect
        assert (clean["width"], clean["height"]) == expected_dims
        assert resolve_v7_render_dimensions(clean) == expected_dims

    # Default remains vertical 1080x1920 (consistent with /render-v7 canvas and export frame).
    sb_default = _minimal_v7_storyboard()
    clean_default, _warnings, _variety = validate_and_repair_v7_storyboard(sb_default)
    assert clean_default["aspectRatio"] == "9:16"
    assert (clean_default["width"], clean_default["height"]) == (1080, 1920)
    assert resolve_v7_render_dimensions(clean_default) == (1080, 1920)
    assert resolve_v7_render_dimensions({}, aspect_ratio="16:9") == (1920, 1080)

    req = RenderV7Request.model_validate(
        {"storyboard": _minimal_v7_storyboard(), "aspectRatio": "16:9"}
    )
    assert req.aspectRatio == "16:9"
    req_snake = RenderV7Request.model_validate(
        {"storyboard": _minimal_v7_storyboard(), "aspect_ratio": "1:1"}
    )
    assert req_snake.aspect_ratio == "1:1"

    page = _frontend_src("pages/RenderV7Page.tsx")
    assert "ASPECT_DIMENSIONS" in page
    assert "'9:16': [1080, 1920]" in page
    assert "'16:9': [1920, 1080]" in page
    assert "'1:1': [1080, 1080]" in page
    assert "params.get('aspectRatio')" in page
    assert "ASPECT_DIMENSIONS['9:16']" in page

    renderer_src = (REPO_ROOT / "backend" / "director_v7" / "renderer.py").read_text(encoding="utf-8")
    assert "resolve_v7_render_dimensions(storyboard, width, height, aspect_ratio=aspect_ratio)" in renderer_src
    assert '"aspectRatio": render_aspect' in renderer_src
    assert "_build_audio_timeline_filter(total_dur)" in renderer_src
