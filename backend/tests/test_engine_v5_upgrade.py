"""Mandatory V5 Upgrade Verification Suite (`backend/tests/test_engine_v5_upgrade.py`):
  1. `test_v5_cinematic_shots`: real execution of `spotlight_dramatic`, `split_screen_vs`,
     `freeze_intro`, `crash_zoom` (+ Speed Lines), and `iris_wipe`!
  2. `test_v5_prop_bounds_and_callout_fit`: safe frame bounds (<= 5% edge overflow), `swing_use`
     rotation strictly within [-15°, +15°], readable newspaper/documents >= 30% width, and
     `callout_bubble` title auto-fit with zero clipping!
  3. `test_v5_crowd_spacing_and_female_voice`: non-overlapping `staging + crowdGroups` horizontal
     spacing (`min_dx >= 0.42m`), back-to-front Z sort, and strict female dialogue voice lock
     (`vi-VN-HoaiMyNeural` / ElevenLabs female pool) even when Dashboard default is male!
  4. `test_v5_dialogue_subtitle_quotes`: multi-chunk dialogue subtitles never repeat `“...”` on
     every 3-word chunk (only opening `“` on first chunk and closing `”` on final chunk)!
"""

from __future__ import annotations

import asyncio
import math
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pytest
from PIL import Image

from backend.providers import director_v2
from backend.providers.cinematic_shots import (
    apply_crash_zoom_and_speed_lines,
    apply_freeze_intro,
    apply_iris_wipe,
    apply_spotlight_dramatic,
    compose_split_screen_vs,
    fit_callout_bubble_title_layout,
)
from backend.providers.director_v2 import (
    resolve_non_overlapping_crowd_positions,
    validate_and_repair_v2_semantics,
)
from backend.providers.svg_prop_renderer import (
    clamp_prop_animation_rotation_deg,
    compute_safe_prop_dimensions,
)
from backend.shared.audio_director import format_dialogue_subtitle_chunks
from backend.shared.voice_engine import (
    UnifiedVoiceConfig,
    resolve_dialogue_character_voice,
)


def test_v5_cinematic_shots():
    """Verify real pixel-level execution of all 5 V5 cinematic shots & transitions."""
    # 1. `spotlight_dramatic`: darkens outer frame edges markedly compared to bright illuminated focus center!
    bright_frame = Image.new("RGBA", (360, 640), (220, 210, 195, 255))
    spot = apply_spotlight_dramatic(bright_frame, focus_xy_norm=(0.5, 0.48), dark_alpha=0.58)
    s_arr = np.array(spot.convert("RGB"), dtype=np.float32)
    center_luma = float(np.mean(s_arr[300:320, 170:190]))
    edge_luma = float(np.mean(s_arr[580:620, 10:40]))
    assert center_luma - edge_luma > 75.0, f"Spotlight contrast too weak: center={center_luma}, edge={edge_luma}"

    # 2. `split_screen_vs`: Top panel (blue) vs Bottom panel (amber) separated by crisp black+white diagonal divider at y≈50%!
    top_panel = Image.new("RGBA", (360, 640), (45, 120, 225, 255))
    bot_panel = Image.new("RGBA", (360, 640), (235, 145, 45, 255))
    split_img = compose_split_screen_vs(top_panel, bot_panel, width=360, height=640, slant_px=24, divider_px=10)
    sp_arr = np.array(split_img.convert("RGB"), dtype=np.float32)
    # Upper region is clearly blue; lower region is clearly amber
    assert sp_arr[120, 180, 2] > sp_arr[120, 180, 0] + 100
    assert sp_arr[520, 180, 0] > sp_arr[520, 180, 2] + 100
    # Center y=320 diagonal line has crisp bright white center stripe (>235) flanked by dark black border (<45)!
    mid_col_slice = sp_arr[304:336, 180]
    assert float(np.max(np.mean(mid_col_slice, axis=1))) > 235.0
    assert float(np.min(np.mean(mid_col_slice, axis=1))) < 45.0

    # 3. `freeze_intro`: blurs & desaturates background while rendering vibrant slanted color ribbon!
    vivid_bg = Image.new("RGBA", (360, 640), (20, 200, 90, 255))
    frozen = apply_freeze_intro(vivid_bg, ribbon_hex="#F59E0B")
    f_arr = np.array(frozen.convert("RGB"), dtype=np.float32)
    # Top sky region desaturated compared to original bright green (G - R gap drops sharply!)
    orig_sat_gap = 200.0 - 20.0
    frozen_top_gap = float(f_arr[60, 180, 1] - f_arr[60, 180, 0])
    assert frozen_top_gap < orig_sat_gap * 0.65
    # Center ribbon region clearly shows warm orange/amber ribbon (R > B + 120)
    assert f_arr[300, 180, 0] > f_arr[300, 180, 2] + 120

    # 4. `crash_zoom`: draws crisp speed lines around screen borders!
    flat_mid = Image.new("RGBA", (360, 640), (95, 115, 145, 255))
    cz = apply_crash_zoom_and_speed_lines(flat_mid, beat_local_sec=0.18)
    cz_arr = np.array(cz.convert("RGB"), dtype=np.float32)
    border_std = float(np.std(cz_arr[:40, :]))
    assert border_std > 12.0, f"Expected crisp speed lines along border, got std={border_std}"

    # 5. `iris_wipe`: mid-wipe keeps center open while darkening corners; end-wipe closes completely to black!
    mid_wipe = apply_iris_wipe(bright_frame, wipe_progress=0.58, center_xy_norm=(0.5, 0.48))
    mw_arr = np.array(mid_wipe.convert("RGB"), dtype=np.float32)
    assert float(np.mean(mw_arr[300:315, 172:188])) > 180.0  # center still visible
    assert float(np.mean(mw_arr[0:12, 0:12])) < 10.0  # corner already black!

    end_wipe = apply_iris_wipe(bright_frame, wipe_progress=1.0, center_xy_norm=(0.5, 0.48))
    assert float(np.mean(np.array(end_wipe.convert("RGB")))) < 1.0  # pure black closing frame!


def test_v5_prop_bounds_and_callout_fit():
    """Verify prop horizontal bounds <= 5% overflow, swing_use in [-15°, +15°], readable newspaper >= 30%, and non-clipped callout title."""
    # 1. Large animal/vehicle prop (`emu`, `truck`) placed way off-center MUST clamp cleanly within [0.05, 0.95] (<= 5% edge overflow!)
    emu = compute_safe_prop_dimensions(
        kind="emu_bird", label="Chim đà điểu Emu", local_pos_y=0.0, width=2.8, height=2.2, layer_depth="mid", local_pos_x=3.5
    )
    assert emu["isLargeEntity"] is True
    assert emu["screenLeftNorm"] >= 0.05
    assert emu["screenRightNorm"] <= 0.95

    truck = compute_safe_prop_dimensions(
        kind="military_truck", label="Xe tải quân sự", local_pos_y=0.0, width=3.2, height=2.0, layer_depth="mid", local_pos_x=-4.0
    )
    assert truck["screenLeftNorm"] >= 0.05
    assert truck["screenRightNorm"] <= 0.95

    # 2. `swing_use` and `shake_vibrate` rotation strictly within [-15°, +15°] (exact ±12° clamp!)
    for raw_deg in (-90.0, -45.0, -18.0, 25.0, 62.0, 90.0):
        clamped_sw = clamp_prop_animation_rotation_deg("swing_use", raw_deg)
        clamped_sh = clamp_prop_animation_rotation_deg("shake_vibrate", raw_deg)
        assert -15.0 <= clamped_sw <= 15.0
        assert -15.0 <= clamped_sh <= 15.0
        assert abs(clamped_sw) <= 12.0

    # 3. Newspaper / Decree / Document prop MUST keep readable width >= 30% of screen width (NEVER tiny 60px stamp!)
    newspaper = compute_safe_prop_dimensions(
        kind="newspaper", label="Tờ báo thời sự", local_pos_y=0.8, width=0.22, height=0.20, layer_depth="mid", local_pos_x=0.4
    )
    assert newspaper["isReadableDocument"] is True
    assert 0.30 <= newspaper["screenWidthFrac"] <= 0.58

    decree = compute_safe_prop_dimensions(
        kind="custom_svg_prop", label="Mật lệnh triều đình", local_pos_y=0.9, width=0.20, height=0.18, layer_depth="mid"
    )
    assert decree["isReadableDocument"] is True
    assert decree["screenWidthFrac"] >= 0.30

    # 4. Callout bubble title auto-fit with >= 16px horizontal padding (NO clipped `"uân chương cho chim"`!)
    fit = fit_callout_bubble_title_layout("Huân chương cho chim đà điểu!", bubble_w=310, padding_x=16, max_font_px=24)
    assert fit["fitsWithoutClipping"] is True
    assert fit["paddingX"] >= 16
    assert fit["textWidthPx"] <= fit["pillWidthPx"] - 32 + 0.5
    assert fit["fontSizePx"] <= 24


def test_v5_crowd_spacing_and_female_voice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify non-overlapping `staging + crowdGroups` spacing (`min_dx >= 0.42m`) AND strict female voice lock."""
    # 1. Colliding heroes + 5-person crowd group starting right on top of hero (0, 0, 0.3)
    staging = [
        {"characterId": "hero_1", "action": "idle", "pose": "neutral", "localPos": [0.0, 0.0, 0.3]},
        {"characterId": "hero_2", "action": "idle", "pose": "worried", "localPos": [0.08, 0.0, 0.3]},
    ]
    crowds = [
        {
            "count": 5,
            "archetype": "feudal_soldier",
            "formation": "semicircle",
            "anchorPos": [0.05, 0.0, 0.25],
            "facing": "focus",
            "reaction": "shocked_lean",
        }
    ]
    slots = resolve_non_overlapping_crowd_positions(staging, crowds, min_dx=0.42)
    assert len(slots) == 7

    # Every pair on the same depth row (`|dz| < 0.35`) MUST maintain horizontal distance >= 0.42m!
    for i in range(len(slots)):
        for j in range(i + 1, len(slots)):
            if abs(slots[i]["z"] - slots[j]["z"]) < 0.35:
                dx = abs(slots[i]["x"] - slots[j]["x"])
                assert dx >= 0.419, f"Characters overlapped on same row: {slots[i]} vs {slots[j]} (dx={dx:.3f})"

    # Slots are strictly sorted back-to-front by Z!
    zs = [s["z"] for s in slots]
    assert zs == sorted(zs)

    # 2. Strict Male/Female Dialogue Voice Role Lock when Dashboard default is MALE (`vi-VN-NamMinhNeural`)!
    male_dash_cfg = UnifiedVoiceConfig(
        provider="edge_tts_expressive",
        defaultPersonaId="adam_viral_free",
        defaultVoiceId="vi-VN-NamMinhNeural",
    )
    female_char = {
        "id": "char_reporter",
        "name": "Phóng viên Kate",  # Non-Vietnamese name to prove explicit `voiceId` drives gender!
        "role": "supporting",
        "voiceId": "vi-VN-HoaiMyNeural",
    }
    resolved_edge = resolve_dialogue_character_voice(female_char, male_dash_cfg)
    assert resolved_edge["gender"] == "female"
    assert resolved_edge["voiceId"] == "vi-VN-HoaiMyNeural"
    assert resolved_edge["edgeVoiceId"] == "vi-VN-HoaiMyNeural"

    # Also verify ElevenLabs mode maps female character to female pool voice (NEVER male default!)
    eleven_dash_cfg = UnifiedVoiceConfig(
        provider="elevenlabs_v3",
        defaultPersonaId="adam_eleven_viral",
        defaultVoiceId="pNInz6obpgDQGcFmaJgB",
        elevenApiKey="test_key_placeholder",
        maleVoiceId="male_pool_id_1",
        femaleVoiceId="female_pool_id_99",
    )
    resolved_eleven = resolve_dialogue_character_voice(female_char, eleven_dash_cfg)
    assert resolved_eleven["gender"] == "female"
    assert resolved_eleven["voiceId"] == "female_pool_id_99"

    # 3. End-to-end check inside `synthesize_v2_storyboard_audio_stream`:
    #    Narrator stays locked male (`vi-VN-NamMinhNeural`), while female dialogue beat uses `vi-VN-HoaiMyNeural`!
    voices_called = []

    async def _fake_batch_tts(scene_texts, locked_voice, rate, tmp_dir, sample_rate=48000, num_chunks=2):
        del rate, tmp_dir, num_chunks
        voices_called.append(locked_voice)
        out = []
        n = int(1.2 * sample_rate)
        t = np.arange(n, dtype=np.float32) / float(sample_rate)
        w = (0.28 * np.sin(2.0 * math.pi * 240.0 * t)).astype(np.float32)
        for _ in scene_texts:
            out.append(w.copy())
        return out

    monkeypatch.setattr(director_v2, "_synthesize_batch_chunks_locked", _fake_batch_tts)
    sb_v5: Dict[str, Any] = {
        "version": "5.0",
        "storyId": "v5_female_voice_test",
        "title": "Thử nghiệm giọng nữ",
        "genre": "everyday_comedy",
        "pacingMode": "fast_viral",
        "world": {"zones": [{"id": "z1", "name": "Quảng trường", "theme": "city_street", "worldOffset": [0, 0, 0], "props": []}]},
        "cast": [
            {"id": "c_male", "name": "Chỉ huy Tom", "voiceId": "vi-VN-NamMinhNeural"},
            female_char,
        ],
        "beats": [
            {
                "beatId": "b1",
                "beatIndex": 0,
                "zoneId": "z1",
                "durationSec": 2.0,
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": "Cả quảng trường náo loạn."},
                "camera": {"moveType": "dolly_in", "shotStyle": "spotlight_dramatic", "framing": "medium_chest"},
                "staging": [{"characterId": "c_male", "pose": "worried", "localPos": [0, 0, 0.2]}],
            },
            {
                "beatId": "b2",
                "beatIndex": 1,
                "zoneId": "z1",
                "durationSec": 2.0,
                "transitionType": "iris_wipe",
                "speech": {"mode": "dialogue", "speakerId": "char_reporter", "lipSyncTargetId": "char_reporter", "text": "Tôi không tin nổi vào mắt mình nữa!"},
                "camera": {"moveType": "dolly_in", "shotStyle": "split_screen_vs", "framing": "closeup_face"},
                "staging": [{"characterId": "char_reporter", "pose": "shocked_sweat", "localPos": [0, 0, 0.2]}],
            },
        ],
    }

    repaired, _ = validate_and_repair_v2_semantics(sb_v5)
    assert repaired["beats"][0]["camera"]["shotStyle"] == "spotlight_dramatic"
    assert repaired["beats"][1]["camera"]["shotStyle"] == "split_screen_vs"
    assert repaired["beats"][1]["transitionType"] == "iris_wipe"

    out_m4a = tmp_path / "v5_voice.m4a"

    async def _run():
        done = None
        async for ev in director_v2.synthesize_v2_storyboard_audio_stream(
            storyboard=repaired,
            output_m4a_path=str(out_m4a),
            narrator_voice="vi-VN-NamMinhNeural",
            persona_id=None,
            bgm_pack="explainer_bright",
        ):
            if ev.get("event") == "complete":
                done = ev
        return done

    res = asyncio.run(_run())
    assert res is not None
    assert "vi-VN-NamMinhNeural" in voices_called
    assert "vi-VN-HoaiMyNeural" in voices_called
    assert res["storyboard"]["beats"][1]["speech"]["voiceId"] == "vi-VN-HoaiMyNeural"
    assert res["audio_meta"]["locked_narrator_voice"] == "vi-VN-NamMinhNeural"


def test_v5_dialogue_subtitle_quotes():
    """Multi-chunk dialogue subtitles MUST NOT repeat `“...”` around every 3-word chunk."""
    sentence = '“Chúng ta đã bắn hàng nghìn viên đạn mà đàn đà điểu vẫn chạy thoát sạch!”'
    chunks = format_dialogue_subtitle_chunks(sentence.split(), is_dialogue=True, include_outer_quotes=True)
    assert len(chunks) >= 3, f"Expected multi-chunk dialogue split, got: {chunks}"

    # Opening quote ONLY on chunk 0, word 0
    assert chunks[0][0].startswith("“")
    assert not chunks[0][-1].endswith("”")

    # Middle chunks have ZERO opening or closing quotation marks!
    for mid in chunks[1:-1]:
        joined_mid = " ".join(mid)
        assert "“" not in joined_mid and "”" not in joined_mid and '"' not in joined_mid

    # Closing quote ONLY on final chunk, last word
    assert not chunks[-1][0].startswith("“")
    assert chunks[-1][-1].endswith("”")

    # Narrator mode adds ZERO quotation marks
    narr_chunks = format_dialogue_subtitle_chunks("Đàn chim chạy tán loạn khắp cánh đồng khô.".split(), is_dialogue=False)
    for nc in narr_chunks:
        assert "“" not in " ".join(nc) and "”" not in " ".join(nc)
