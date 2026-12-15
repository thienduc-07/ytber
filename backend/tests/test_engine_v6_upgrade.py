"""
Engine V6 Mandatory Upgrade Tests (`backend/tests/test_engine_v6_upgrade.py`):
  1. `test_v6_no_ghost_character_cloning`:
     Confirms Strict Single-Render per `characterId` across consecutive same-zone beats
     (including `freeze_intro` and `rack_focus`), smooth coordinate interpolation of shared
     characters, and zero lingering ghosts from dropped previous-beat characters.
  2. `test_v6_no_face_occlusion_and_valid_swap_state`:
     Confirms `swap_state` preserves clean RGBA transparency (rejecting opaque grey block fallback),
     locks floating document/prop side cleanly outside `head_bbox` (`width <= 46%`, `0px` overlap),
     and anchors `comic_text` on `split_screen_vs` strictly onto the center diagonal slash (`y ≈ 50%`).
  3. `test_v6_cutaway_and_multipanel_renders`:
     Renders all 4 `cutaway_card` themes (`tv_news`, `polaroid_flash`, `blueprint_chart`,
     `cctv_monitor`), `comic_trio`, `pip_monitor`, `diagonal_wipe`, and final-beat `iris_wipe`.
  4. `test_v6_cap_color_and_sit_furniture`:
     Confirms `headgear == "cap"` syncs to `primaryColor` (with `accentColor` emblem) and
     `action == "sit"` renders crisp foreground desk/lamp furniture from waist downward.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

from backend.providers.cinematic_shots import (
    apply_diagonal_wipe_transition,
    apply_freeze_intro,
    apply_iris_wipe,
    compose_comic_trio,
    compose_pip_monitor,
    compose_split_screen_vs,
    compute_iris_wipe_progress,
    render_action_overlays_on_frame,
    render_cutaway_card,
    render_seated_foreground_furniture,
    resolve_single_render_characters_v6,
)
from backend.providers.director_v2 import validate_and_repair_v2_semantics
from backend.providers.svg_prop_renderer import (
    compute_document_showcase_rect,
    resolve_cap_colors_v6,
    safe_rasterize_prop_state,
)


def _intersect_area(a: dict, b: tuple[int, int, int, int]) -> int:
    ix0 = max(int(a["x0"]), b[0])
    iy0 = max(int(a["y0"]), b[1])
    ix1 = min(int(a["x1"]), b[2])
    iy1 = min(int(a["y1"]), b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0
    return (ix1 - ix0) * (iy1 - iy0)


def test_v6_no_ghost_character_cloning() -> None:
    sb_raw = {
        "version": "6.0",
        "storyId": "test_v6_noclone",
        "title": "Test Diệt Lỗi Nhân Bản Nhân Vật",
        "genre": "explainer_general",
        "world": {
            "zones": [
                {
                    "id": "z_room",
                    "name": "Phòng Thẩm Vấn",
                    "theme": "universal_diorama",
                    "shellType": "enclosed_room",
                    "props": [],
                }
            ]
        },
        "cast": [
            {"id": "detective", "name": "Cảnh Sát Nam", "outfitStyle": "armor_uniform", "primaryColor": "#1E3A5F"},
            {"id": "suspect", "name": "Nghi Phạm", "outfitStyle": "casual_street", "primaryColor": "#475569"},
        ],
        "beats": [
            {
                "beatId": "b1",
                "beatIndex": 0,
                "zoneId": "z_room",
                "speech": {"mode": "narrator", "text": "Cảnh sát bước vào phòng thẩm vấn đối mặt nghi phạm."},
                "camera": {"moveType": "smooth_fly_pan", "shotStyle": "freeze_intro", "framing": "medium_chest"},
                "staging": [
                    {"characterId": "detective", "action": "idle", "pose": "neutral", "localPos": [-0.6, 0, 0.8]},
                    {"characterId": "detective", "action": "point", "pose": "angry", "localPos": [0.4, 0, 0.8]},  # Duplicate!
                    {"characterId": "suspect", "action": "sit", "pose": "worried", "localPos": [0.55, 0, 0.8]},
                ],
            },
            {
                "beatId": "b2",
                "beatIndex": 1,
                "zoneId": "z_room",
                "speech": {"mode": "narrator", "text": "Chỉ còn viên cảnh sát tiến lại gần bàn."},
                "camera": {"moveType": "rack_focus", "shotStyle": "rack_focus", "framing": "closeup_face"},
                "staging": [
                    {"characterId": "detective", "action": "point", "pose": "explaining", "localPos": [0.0, 0, 0.9]},
                ],
            },
        ],
    }
    sb, _ = validate_and_repair_v2_semantics(sb_raw)
    b1_ids = [s["characterId"] for s in sb["beats"][0]["staging"]]
    assert b1_ids == ["detective", "suspect"], f"Expected strict deduplicated IDs, got {b1_ids}"

    # Mid-transition inside same zone (beat 1 -> beat 2):
    # - `detective` appears STRICTLY ONCE with smoothly interpolated X between -0.6 and 0.0
    # - `suspect` (not in beat 2) MUST NOT linger as a ghost!
    resolved_mid = resolve_single_render_characters_v6(
        curr_staging=sb["beats"][1]["staging"],
        prev_staging=sb["beats"][0]["staging"],
        same_zone=True,
        beat_local_sec=0.175,
        transition_sec=0.35,
    )
    assert [r["characterId"] for r in resolved_mid] == ["detective"]
    interp_x = resolved_mid[0]["localPos"][0]
    assert -0.45 <= interp_x <= -0.15, f"Expected smooth mid-transition interpolation, got x={interp_x}"

    # Verify `apply_freeze_intro` composites hero cleanly over blurred backdrop + slanted ribbon
    bg = Image.new("RGBA", (360, 640), (36, 52, 84, 255))
    hero = Image.new("RGBA", (360, 640), (0, 0, 0, 0))
    ImageDraw.Draw(hero, "RGBA").ellipse([120, 180, 240, 380], fill=(235, 190, 150, 255), outline=(20, 18, 18, 255), width=6)
    fi = apply_freeze_intro(bg, hero_rgba=hero, ribbon_hex="#F59E0B")
    assert fi.size == (360, 640)


def test_v6_no_face_occlusion_and_valid_swap_state() -> None:
    good_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
        '<rect x="18" y="20" width="92" height="84" rx="12" fill="#FFF7DF" stroke="#1A1614" stroke-width="5"/>'
        '<path d="M30 84 L54 58 L76 70 L98 34" fill="none" stroke="#DC2626" stroke-width="6"/>'
        '<text x="64" y="38" text-anchor="middle" font-size="13" fill="#1A1614">BIỂU ĐỒ</text>'
        "</svg>"
    )
    # Defective flat opaque grey box state that used to cover half the screen!
    grey_block_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
        '<rect x="0" y="0" width="100%" height="100%" fill="#A0A0A0"/>'
        "</svg>"
    )
    prop_spec = {
        "id": "prop_chart_1",
        "kind": "chart",
        "label": "Biểu đồ doanh thu",
        "width": 1.4,
        "height": 1.0,
        "svgMarkup": good_svg,
        "svgStates": {
            "rising": good_svg,
            "broken_grey": grey_block_svg,
        },
    }

    # 1. Valid state has genuine transparent margins around the chart
    img_ok, meta_ok = safe_rasterize_prop_state(prop_spec, "rising", size=256)
    assert meta_ok["valid"] is True
    assert meta_ok["usedFallback"] is False
    assert meta_ok["transparentFrac"] > 0.10
    assert img_ok.mode == "RGBA"

    # 2. Defective opaque grey rectangle state is rejected and falls back cleanly to crisp `svgMarkup`!
    img_fb, meta_fb = safe_rasterize_prop_state(prop_spec, "broken_grey", size=256)
    assert meta_fb["valid"] is True
    assert meta_fb["usedFallback"] is True
    assert meta_fb["transparentFrac"] > 0.10
    assert img_fb.mode == "RGBA"

    # 3. Zero Face-Occlusion + Persistent Side Lock across 2 consecutive beats!
    side_locks: dict[str, str] = {}
    hero_head_b1 = [(160, 420, 480, 960)]
    r1 = compute_document_showcase_rect(prop_spec, hero_head_b1, width=1080, height=1920, prop_side_locks=side_locks)
    assert r1["widthFrac"] <= 0.46
    assert r1["x0"] >= int(1080 * 0.10) - 2 and r1["x1"] <= int(1080 * 0.90) + 2
    assert r1["overlapsHero"] is False
    assert _intersect_area(r1, hero_head_b1[0]) == 0
    assert side_locks["prop_chart_1"] == "right"

    # Beat 2: hero shifts slightly right toward center — prop MUST remain locked cleanly on right (zero jitter!)
    hero_head_b2 = [(200, 430, 500, 960)]
    r2 = compute_document_showcase_rect(prop_spec, hero_head_b2, width=1080, height=1920, prop_side_locks=side_locks)
    assert r2["overlapsHero"] is False
    assert _intersect_area(r2, hero_head_b2[0]) == 0
    assert r2["lockedSide"] == "right"

    # 4. On `split_screen_vs`, `comic_text` MUST anchor strictly onto center diagonal slash (`y ≈ 50%`),
    # leaving the top-panel character's head/eyes (`y ∈ [100, 340]`) 100% untouched!
    top_p = Image.new("RGBA", (540, 960), (35, 78, 148, 255))
    bot_p = Image.new("RGBA", (540, 960), (195, 72, 42, 255))
    split_base = compose_split_screen_vs(top_p, bot_p, width=540, height=960)
    top_head_box = (160, 100, 380, 340)
    with_txt = render_action_overlays_on_frame(
        split_base,
        [{"kind": "comic_text", "text": "ĐỐI ĐẦU!", "color": "#FFD166", "triggerNorm": 0.1, "durationNorm": 0.8}],
        beat_local_sec=0.8,
        beat_duration_sec=2.2,
        width=540,
        height=960,
        hero_head_boxes=[top_head_box],
        shot_style="split_screen_vs",
    )
    arr_base = np.asarray(split_base, dtype=np.float32)
    arr_txt = np.asarray(with_txt, dtype=np.float32)
    head_diff = float(np.max(np.abs(arr_txt[100:340, 160:380, :3] - arr_base[100:340, 160:380, :3])))
    center_diff = float(np.mean(np.abs(arr_txt[430:530, 100:440, :3] - arr_base[430:530, 100:440, :3])))
    assert head_diff == 0.0, f"comic_text touched top character's face/eyes on split_screen_vs (diff={head_diff})!"
    assert center_diff > 18.0, "Expected bold comic_text ribbon centered along split_screen_vs diagonal slash!"


def test_v6_cutaway_and_multipanel_renders() -> None:
    sample_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
        '<rect x="14" y="18" width="100" height="92" rx="14" fill="#FDE68A" stroke="#1A1614" stroke-width="6"/>'
        '<circle cx="64" cy="64" r="24" fill="#EF4444" stroke="#1A1614" stroke-width="5"/>'
        "</svg>"
    )
    # 1. All 4 Cutaway Card Themes render crisp non-blank distinct frames
    rendered_themes = {}
    for th in ("tv_news", "polaroid_flash", "blueprint_chart", "cctv_monitor"):
        im = render_cutaway_card(
            theme=th,
            svg_markup=sample_svg,
            title="Vụ Án Nửa Đêm",
            beat_local_sec=0.8,
            beat_duration_sec=2.4,
            width=540,
            height=960,
        )
        assert im.size == (540, 960)
        arr = np.asarray(im)
        assert float(np.std(arr[:, :, :3])) > 20.0, f"Cutaway theme '{th}' looked flat/blank!"
        rendered_themes[th] = arr

    # Polaroid flash opening (`t=0.02s`) is visibly brighter than settled frame (`t=0.8s`)
    flash_im = render_cutaway_card("polaroid_flash", sample_svg, "Ảnh Hiện Trường", 0.02, 2.4, 540, 960)
    assert float(np.mean(np.asarray(flash_im)[:, :, :3])) > float(np.mean(rendered_themes["polaroid_flash"][:, :, :3])) + 45.0

    # 2. `comic_trio` progressively unlocks 1 -> 2 -> 3 panels (0% -> 33% -> 66%)!
    p1 = Image.new("RGBA", (360, 640), (45, 118, 210, 255))
    p2 = Image.new("RGBA", (360, 640), (235, 172, 52, 255))
    p3 = Image.new("RGBA", (360, 640), (210, 56, 48, 255))
    trio_early = np.asarray(compose_comic_trio([p1, p2, p3], beat_progress=0.20, width=360, height=640))
    trio_full = np.asarray(compose_comic_trio([p1, p2, p3], beat_progress=0.90, width=360, height=640))
    # Bottom strip dark before 66%, vividly red after 66%!
    assert int(trio_early[580, 180, 0]) < 35
    assert int(trio_full[580, 180, 0]) > 180

    # 3. `pip_monitor` draws bright inset monitor in upper-right corner!
    pip_out = compose_pip_monitor(p1, p3, label="CAM-02", beat_local_sec=0.1, width=360, height=640)
    pip_arr = np.asarray(pip_out)
    assert int(pip_arr[110, 290, 0]) > 150  # Reddish inset visible in top-right quadrant!

    # 4. `diagonal_wipe` sweeps smoothly from prev zone -> curr zone!
    dw = np.asarray(apply_diagonal_wipe_transition(p1, p3, progress=0.50, width=360, height=640))
    assert int(dw[320, 30, 0]) > 180   # Left revealed new zone (red)
    assert int(dw[320, 330, 2]) > 180  # Right still previous zone (blue)

    # 5. Final-beat `iris_wipe` default + 4-corner pure black check!
    p_mid = compute_iris_wipe_progress(2.50, 3.0, close_dur=0.65, black_hold=0.20)
    iw_mid = np.asarray(apply_iris_wipe(p2, p_mid, center_xy_norm=(0.5, 0.5)))
    for cy, cx in ((6, 6), (6, 354), (634, 6), (634, 354)):
        assert int(np.max(iw_mid[cy, cx, :3])) < 10, f"Corner ({cx},{cy}) not black during iris_wipe!"
    iw_end = np.asarray(apply_iris_wipe(p2, 1.0, center_xy_norm=(0.5, 0.5)))
    assert int(np.max(iw_end[:, :, :3])) == 0

    # Validator auto-defaults final beat `transitionType` to `"iris_wipe"` when omitted!
    sb_min, _ = validate_and_repair_v2_semantics(
        {
            "version": "6.0",
            "storyId": "test_v6_iris_default",
            "title": "Test Iris Default",
            "world": {"zones": [{"id": "z1", "name": "Z1", "theme": "universal_diorama", "props": []}]},
            "cast": [{"id": "c1", "name": "Minh"}],
            "beats": [
                {"beatId": "b1", "beatIndex": 0, "zoneId": "z1", "speech": {"mode": "narrator", "text": "Mở đầu."}},
                {"beatId": "b2", "beatIndex": 1, "zoneId": "z1", "speech": {"mode": "narrator", "text": "Kết thúc."}},
            ],
        }
    )
    assert sb_min["beats"][-1]["transitionType"] == "iris_wipe"


def test_v6_cap_color_and_sit_furniture() -> None:
    # 1. Police officer with dark navy uniform -> cap MUST be dark navy (`#1E3A5F`), badge `#F2C14E` (NOT yellow cap!)
    police_cap = resolve_cap_colors_v6(
        {"name": "Cảnh sát", "headgear": "cap", "primaryColor": "#1E3A5F", "accentColor": "#F2C14E"}
    )
    assert police_cap["domeColor"] == "#1E3A5F"
    assert police_cap["emblemColor"] == "#F2C14E"
    assert police_cap["domeColor"] != police_cap["emblemColor"]

    # 2. `action == "sit"` renders foreground desk + lamp cleanly covering waist downward without touching face!
    base = Image.new("RGBA", (540, 960), (210, 224, 238, 255))
    seated = render_seated_foreground_furniture(base, theme_hint="police_interrogation", waist_y_norm=0.62)
    b_arr = np.asarray(base, dtype=np.float32)
    s_arr = np.asarray(seated, dtype=np.float32)
    upper_face_diff = float(np.max(np.abs(s_arr[:420, :, :3] - b_arr[:420, :, :3])))
    lower_desk_diff = float(np.mean(np.abs(s_arr[610:, :, :3] - b_arr[610:, :, :3])))
    assert upper_face_diff == 0.0, "Seated foreground desk MUST NOT occlude upper head/face region!"
    assert lower_desk_diff > 55.0, "Expected visible foreground desk/furniture drawn from waist downward!"
