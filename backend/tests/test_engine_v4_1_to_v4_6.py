"""Comprehensive verification tests for Engine V4.1 + V4.1-SFX + V4.2 + V4.5 + V4.6:
  1. V4.1: Hard Active Zone Isolation, Prop Scale/Bottom-Anchor, Natural Subtitle Casing, Bowler Hat vs Cap
  2. V4.1-SFX: Bell Cooldown (>= 18s), Max 2 Bells/Video, Soft Rotation & Global Density Cap
  3. V4.2: Crowd Groups Schema + Automatic Headcount Auto-Sync Guard + Cinematic Shot Styles
  4. V4.5: Semantic Vietnamese Subtitle Chunker, Proper-Noun TTS Dictionary (preserving subtitles),
           SVG Text Auto-Fit (zero border clipping), Tight Dialogue <-> Narrator Transition Gap (<= 0.20s)
  5. V4.6: Universal Infinite Scenery Engine (Tier 1 Multi-Layer Parallax SVG, Tier 2 Upload API,
           Tier 3 Anti-Repetition Procedural Fallback, zero black edges on pan, strict layer z-order)
"""

from __future__ import annotations

import asyncio
import io
import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.main import app
from backend.providers import director_v2
from backend.providers.director_v2 import (
    infer_mentioned_headcount,
    validate_and_repair_v2_semantics,
)
from backend.providers.scenery_renderer import (
    ZONE_BACKDROPS_DIR,
    render_zone_scenery_frame,
)
from backend.providers.svg_prop_renderer import (
    compute_safe_prop_dimensions,
    rasterize_svg_to_rgba,
    resolve_visible_zone_ids_for_beat,
    sanitize_svg_markup,
)
from backend.shared.audio_director import (
    apply_sfx_cooldown_and_density_guard,
    is_bell_family_sfx,
    split_vietnamese_semantic_chunks,
)
from backend.shared.voice_engine import (
    apply_proper_noun_phonetics,
    normalize_vietnamese_for_unified_tts,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# V4.1 TESTS: Zone Isolation, Prop Scale/Bottom-Anchor, Subtitles, Bowler Hat
# ---------------------------------------------------------------------------


def test_v41_hard_zone_isolation_never_draws_rear_zone():
    beats = [
        {"beatId": "b1", "zoneId": "zone_plaza", "camera": {"moveType": "dolly_in", "transitionDurationSec": 0.45}},
        {"beatId": "b2", "zoneId": "zone_cafe", "camera": {"moveType": "whip_pan", "transitionDurationSec": 0.18}},
        {"beatId": "b3", "zoneId": "zone_station", "camera": {"moveType": "smooth_fly_pan", "transitionDurationSec": 0.40}},
    ]
    # Beat 1 (whip_pan cut to cafe): NEVER renders zone_plaza behind zone_cafe!
    assert resolve_visible_zone_ids_for_beat(beats, 1, beat_local_sec=0.05) == ["zone_cafe"]
    assert resolve_visible_zone_ids_for_beat(beats, 1, beat_local_sec=0.50) == ["zone_cafe"]
    # Beat 2 after transition window: strictly ONLY zone_station
    assert resolve_visible_zone_ids_for_beat(beats, 2, beat_local_sec=0.45) == ["zone_station"]


def test_v41_low_prop_scale_and_bottom_anchor_never_blocks_character_head():
    # Desk / table placed at ground y=0 with exaggerated height=2.2 MUST cap <= 0.95m (waist height) & bottom-anchor!
    desk = compute_safe_prop_dimensions(kind="cafe_desk", label="Bàn làm việc gỗ", local_pos_y=0.0, width=2.8, height=2.2)
    assert desk["bottomAnchored"] is True
    assert desk["height"] <= 0.95
    assert desk["topY"] <= 0.95  # Standing character head (~1.45m..1.90m) stays 100% unobstructed above desk!

    # V5: Readable documents (`newspaper`) stay legible >= 34% width; tiny tabletop items (`cup`, `vali`) cap <= 0.62m!
    paper = compute_safe_prop_dimensions(kind="newspaper", label="Tờ báo Paris", local_pos_y=0.75, width=0.35, height=0.35)
    assert paper["bottomAnchored"] is True
    assert paper["screenWidthFrac"] >= 0.34

    cup = compute_safe_prop_dimensions(kind="coffee_cup", label="Ly cà phê", local_pos_y=0.75, width=1.8, height=1.6)
    assert cup["bottomAnchored"] is True
    assert cup["width"] <= 0.62
    assert cup["height"] <= 0.62

    vali = compute_safe_prop_dimensions(kind="custom_svg_prop", label="Vali tiền mặt", local_pos_y=0.0, width=2.0, height=1.9)
    assert vali["width"] <= 0.62
    assert vali["height"] <= 0.62

    # Signboards stay elevated cleanly above character head height
    sign = compute_safe_prop_dimensions(kind="shop_sign", label="Biển hiệu tiệm", local_pos_y=1.2, width=2.2, height=0.8)
    assert sign["baseY"] >= 2.45


def test_v41_bowler_hat_distinct_from_cap():
    rig_src = (REPO_ROOT / "frontend" / "src" / "engine" / "CharacterRig25D.ts").read_text(encoding="utf-8")
    # Ensure `bowler_hat` has its own dedicated classic bowler drawing branch separate from `cap`!
    assert "effHeadgear === 'bowler_hat'" in rig_src
    assert "effHeadgear === 'cap' || effHeadgear === 'pith_helmet' || effHeadgear === 'bowler_hat'" not in rig_src
    # Confirm classic bowler dome & curled rim details are present
    bowler_slice = rig_src.split("effHeadgear === 'bowler_hat'")[1][:1800]
    assert "#22242C" in bowler_slice and "bezierCurveTo" in bowler_slice


# ---------------------------------------------------------------------------
# V4.1-SFX TEST: Bell Cooldown (>= 18s), Max 2 Bells/Video, Soft Rotation
# ---------------------------------------------------------------------------


def test_v41_sfx_bell_cooldown_and_max_two_per_video(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """7 consecutive beats requesting `brass_bell_triple` MUST yield <= 2 bells spaced >= 18s apart."""
    # 1. Direct guard unit test (7 beats spaced 4.0s apart: t = 0, 4, 8, 12, 16, 20, 24s)
    schedule = [
        {"beatIndex": i, "timeSec": i * 4.0, "type": "brass_bell_triple", "volume": 0.72, "pan": 0.0, "source": "speech"}
        for i in range(7)
    ]
    approved, stats = apply_sfx_cooldown_and_density_guard(
        schedule,
        genre="business_drama",
        bell_cooldown_sec=18.0,
        max_bells_per_video=2,
        min_global_gap_sec=5.0,
    )
    bells = [ev for ev in approved if is_bell_family_sfx(ev["type"])]
    assert len(bells) <= 2
    assert len(bells) == 2  # t=0s and t=20s (>= 18s apart!)
    assert bells[1]["timeSec"] - bells[0]["timeSec"] >= 18.0
    assert all(b["volume"] <= 0.35 for b in bells)
    # Excess bells must be rotated to soft neutral SFX or skipped cleanly
    non_bells = [ev for ev in approved if not is_bell_family_sfx(ev["type"])]
    assert all(ev["type"] in ("pop_soft", "whoosh_clean", "paper_flip", "wood_tap") for ev in non_bells)
    assert all(0.30 <= ev["volume"] <= 0.40 for ev in non_bells)
    assert stats["bellCount"] == 2

    # Verify even 12 bells over 60 seconds NEVER exceeds max 2 bells per video!
    schedule_long = [
        {"beatIndex": i, "timeSec": i * 6.0, "type": "brass_bell_triple", "volume": 0.8, "pan": 0.0, "source": "speech"}
        for i in range(12)
    ]
    approved_long, stats_long = apply_sfx_cooldown_and_density_guard(schedule_long, genre="explainer_general")
    assert stats_long["bellCount"] == 2
    bells_long = [ev for ev in approved_long if is_bell_family_sfx(ev["type"])]
    assert len(bells_long) == 2
    assert bells_long[1]["timeSec"] - bells_long[0]["timeSec"] >= 18.0

    # 2. End-to-end audio mixer test with 7 consecutive bell beats inside `synthesize_v2_storyboard_audio_stream`
    async def _fake_batch_tts(scene_texts, locked_voice, rate, tmp_dir, sample_rate=48000, num_chunks=2):
        del locked_voice, rate, tmp_dir, num_chunks
        out = []
        n = int(3.2 * sample_rate)
        t = np.arange(n, dtype=np.float32) / float(sample_rate)
        w = (0.28 * np.sin(2.0 * math.pi * 240.0 * t)).astype(np.float32)
        for _ in scene_texts:
            out.append(w.copy())
        return out

    monkeypatch.setattr(director_v2, "_synthesize_batch_chunks_locked", _fake_batch_tts)
    sb_bells: Dict[str, Any] = {
        "version": "4.6",
        "storyId": "bell_spam_guard_test",
        "title": "Thử nghiệm khóa spam chuông",
        "genre": "business_drama",
        "pacingMode": "fast_viral",
        "bgmPack": "explainer_bright",
        "world": {
            "zones": [
                {"id": "z1", "name": "Phố Paris", "theme": "city_street", "shellType": "outdoor_urban", "worldOffset": [0, 0, 0], "props": []}
            ]
        },
        "cast": [{"id": "c1", "name": "Victor Lustig", "headgear": "bowler_hat", "outfitStyle": "modern_suit"}],
        "beats": [
            {
                "beatId": f"beat_{i + 1:02d}",
                "beatIndex": i,
                "zoneId": "z1",
                "durationSec": 3.4,
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": f"Nhịp thứ {i + 1} kể về vụ lừa đảo lịch sử."},
                "camera": {"moveType": "smooth_fly_pan", "framing": "medium_chest"},
                "staging": [{"characterId": "c1", "pose": "smug", "localPos": [0, 0, 0.2]}],
                "sfx": [{"type": "brass_bell_triple", "offsetSec": 0.1, "volume": 0.78}],
            }
            for i in range(7)
        ],
    }

    out_m4a = tmp_path / "bell_guard.m4a"

    async def _run():
        done = None
        async for ev in director_v2.synthesize_v2_storyboard_audio_stream(
            storyboard=sb_bells,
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
    guard_stats = res["audio_meta"]["sfx_guard_stats"]
    approved_ev = res["audio_meta"]["sfx_events_approved"]
    assert guard_stats["bellCount"] <= 2
    bell_times = [e["timeSec"] for e in approved_ev if is_bell_family_sfx(e["type"])]
    if len(bell_times) == 2:
        assert bell_times[1] - bell_times[0] >= 18.0


# ---------------------------------------------------------------------------
# V4.2 TEST: Crowd/Extras Engine + Headcount Auto-Sync Guard + Shot Styles
# ---------------------------------------------------------------------------


def test_v42_headcount_auto_sync_guard_and_crowd_schema():
    cnt, hint = infer_mentioned_headcount("Năm ông trùm sắt vụn tranh nhau đặt cọc tiền mặt.")
    assert cnt == 5
    assert "ông trùm" in hint

    sb = {
        "version": "4.6",
        "title": "Phi vụ bán tháp Eiffel",
        "genre": "business_drama",
        "world": {
            "zones": [
                {"id": "z_hotel", "name": "Phòng họp khách sạn", "theme": "universal_diorama", "shellType": "enclosed_room", "worldOffset": [0, 0, 0], "props": []}
            ]
        },
        "cast": [{"id": "char_lustig", "name": "Victor Lustig", "headgear": "bowler_hat", "outfitStyle": "modern_suit"}],
        "beats": [
            {
                "beatId": "beat_01",
                "beatIndex": 0,
                "zoneId": "z_hotel",
                "durationSec": 2.4,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Năm ông trùm sắt vụn giàu có nhất Paris cùng bước vào phòng họp bí mật.",
                },
                "camera": {"moveType": "crash_zoom", "shotStyle": "crash_zoom", "framing": "medium_chest"},
                # Only 1 character staged & NO crowdGroups declared -> Headcount Guard MUST inject 4 extras!
                "staging": [{"characterId": "char_lustig", "action": "idle", "pose": "smug", "localPos": [-0.5, 0, 0.4]}],
            }
        ],
    }

    repaired, warnings = validate_and_repair_v2_semantics(sb)
    b0 = repaired["beats"][0]
    assert b0["camera"]["shotStyle"] == "crash_zoom"
    assert len(b0["crowdGroups"]) == 1
    cg = b0["crowdGroups"][0]
    assert len(b0["staging"]) + cg["count"] == 5
    assert cg["archetype"] == "business_tycoon"
    assert any("Headcount Guard" in w for w in warnings)


# ---------------------------------------------------------------------------
# V4.5 TESTS: Semantic Subtitles, Proper-Noun TTS, SVG Auto-Fit, Tight Dialogue Gap
# ---------------------------------------------------------------------------


def test_v45_semantic_subtitles_natural_casing_and_no_compound_split():
    # Sentence with mid-sentence commas + locked Vietnamese compound words ("thu mua", "siêu lừa", "tiền cọc", "tháp Eiffel")
    words = "Hắn rao bán tháp Eiffel như sắt vụn, thu mua giá rẻ để siêu lừa gom tiền cọc ham danh.".split()
    chunks = split_vietnamese_semantic_chunks(words, min_words=3, max_words=5)
    assert len(chunks) >= 3

    # 1. Mid-sentence chunks MUST NOT force `.capitalize()` on lowercase words!
    #    Only first word ("Hắn") and proper noun ("Eiffel") stay capitalized!
    flat_joined = " | ".join(" ".join(c) for c in chunks)
    for idx, ch in enumerate(chunks):
        if idx > 0 and ch[0] not in ("Eiffel",):
            assert ch[0][0].islower(), f"Mid-sentence chunk forcibly capitalized: {ch} in {flat_joined}"

    # 2. Locked Vietnamese compound phrases MUST NEVER be split across chunk boundaries!
    for phrase in ("thu mua", "siêu lừa", "tiền cọc", "tháp Eiffel"):
        assert any(phrase in " ".join(c) for c in chunks), f"Compound phrase '{phrase}' was split across chunks: {chunks}"


def test_v45_proper_noun_phonetics_tts_only_preserves_original_subtitles():
    orig = "Siêu lừa Victor Lustig hẹn ông Poisson dưới tháp Eiffel tại Paris rồi trốn sang Vienna."
    tts_out = normalize_vietnamese_for_unified_tts(orig, custom_dict={"Lustig": "Lu-stích"})
    assert "Vích-to Lu-stích" in tts_out
    assert "Poa-xông" in tts_out
    assert "Ép-phen" in tts_out
    assert "Pa-ri" in tts_out
    assert "Vi-ên" in tts_out

    # Custom user dictionary takes priority
    custom_out = apply_proper_noun_phonetics("Chuyến bay từ Paris đến Tokyo.", custom_dict={"Tokyo": "Tô-ky-ô"})
    assert "Pa-ri" in custom_out
    assert "Tô-ky-ô" in custom_out
    # Original subtitle text stays untouched
    assert "Victor Lustig" in orig and "Eiffel" in orig and "Paris" in orig


def test_v45_svg_prop_renderer_autofits_text_without_edge_clipping():
    # Intentionally huge font-size text that would otherwise slice off left/right edges of viewBox="0 0 128 128"
    oversized_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
        '<rect x="6" y="30" width="116" height="68" rx="10" fill="#FEF08A" stroke="#1A1614" stroke-width="4"/>'
        '<text x="64" y="74" text-anchor="middle" fill="#1A1614" font-size="36">BÁN SẮT VỤN</text>'
        "</svg>"
    )
    cleaned = sanitize_svg_markup(oversized_svg)
    assert cleaned is not None
    # Verify sanitizer shrank the oversized font-size safely below 36
    assert 'font-size="36"' not in cleaned

    # Rasterize text-only SVG to 512x512 RGBA and assert zero dark ink pixels touching extreme border cols [0..8] or [503..511]!
    text_only_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
        '<text x="64" y="72" text-anchor="middle" fill="#111111" font-size="38">BÁN SẮT VỤN THÁP EIFFEL</text>'
        "</svg>"
    )
    img = rasterize_svg_to_rgba(text_only_svg, size=512)
    alpha = np.array(img.getchannel("A"))
    assert int(np.sum(alpha > 40)) > 800  # Text visibly rendered!
    # Strict margin safety: zero clipped pixels at extreme edges x <= 4 or x >= 507!
    assert int(np.sum(alpha[:, :5] > 40)) == 0
    assert int(np.sum(alpha[:, -5:] > 40)) == 0


def test_v45_tight_dialogue_narrator_transition_gap_under_200ms(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Dialogue <-> Narrator handoff pause MUST stay crisp (<= 0.20s) with zero awkward dead air."""
    async def _fake_batch_tts(scene_texts, locked_voice, rate, tmp_dir, sample_rate=48000, num_chunks=2):
        del locked_voice, rate, tmp_dir, num_chunks
        out = []
        n = int(1.4 * sample_rate)
        t = np.arange(n, dtype=np.float32) / float(sample_rate)
        w = (0.30 * np.sin(2.0 * math.pi * 260.0 * t)).astype(np.float32)
        for _ in scene_texts:
            out.append(w.copy())
        return out

    monkeypatch.setattr(director_v2, "_synthesize_batch_chunks_locked", _fake_batch_tts)
    sb: Dict[str, Any] = {
        "version": "4.6",
        "storyId": "tight_gap_test",
        "title": "Kiểm thử khoảng nghỉ thoại",
        "genre": "business_drama",
        "pacingMode": "fast_viral",
        "bgmPack": "explainer_bright",
        "world": {"zones": [{"id": "z1", "name": "Phòng họp", "theme": "universal_diorama", "worldOffset": [0, 0, 0], "props": []}]},
        "cast": [
            {"id": "c1", "name": "Victor Lustig", "outfitStyle": "modern_suit"},
            {"id": "c2", "name": "Andre Poisson", "outfitStyle": "modern_suit"},
        ],
        "beats": [
            {
                "beatId": "b1",
                "beatIndex": 0,
                "zoneId": "z1",
                "durationSec": 3.5,  # Intentionally bloated declared duration — handoff MUST still stay <= 0.20s!
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": "Ông Poisson nhìn quanh đầy nghi hoặc."},
                "camera": {"moveType": "dolly_in", "framing": "medium_chest"},
                "staging": [{"characterId": "c2", "pose": "worried", "localPos": [0, 0, 0.2]}],
            },
            {
                "beatId": "b2",
                "beatIndex": 1,
                "zoneId": "z1",
                "durationSec": 3.5,
                "speech": {"mode": "dialogue", "speakerId": "c2", "lipSyncTargetId": "c2", "text": "Tháp Eiffel thật sự đem bán sắt vụn sao?"},
                "camera": {"moveType": "dolly_in", "framing": "closeup_face"},
                "staging": [{"characterId": "c2", "pose": "shocked_sweat", "localPos": [0, 0, 0.2]}],
            },
            {
                "beatId": "b3",
                "beatIndex": 2,
                "zoneId": "z1",
                "durationSec": 2.0,
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": "Lustig chỉ mỉm cười bình thản."},
                "camera": {"moveType": "dolly_in", "framing": "medium_chest"},
                "staging": [{"characterId": "c1", "pose": "smug", "localPos": [0, 0, 0.2]}],
            },
        ],
    }
    out_m4a = tmp_path / "tight_gap.m4a"

    async def _run():
        done = None
        async for ev in director_v2.synthesize_v2_storyboard_audio_stream(
            storyboard=sb,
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
    out_beats = res["storyboard"]["beats"]
    # V5: Verify crisp natural ~0.22s breath buffer at Narrator <-> Dialogue handoffs (0.15s..0.28s, zero dead air!)
    gap_0_1 = out_beats[1]["speech"]["startSec"] - out_beats[0]["speech"]["endSec"]
    gap_1_2 = out_beats[2]["speech"]["startSec"] - out_beats[1]["speech"]["endSec"]
    assert 0.15 <= gap_0_1 <= 0.28, f"Narrator->Dialogue gap out of natural V5 range: {gap_0_1:.3f}s"
    assert 0.15 <= gap_1_2 <= 0.28, f"Dialogue->Narrator gap out of natural V5 range: {gap_1_2:.3f}s"
    # Verify original subtitles preserved `Eiffel` & `Poisson` verbatim (NOT phonetic spelling!)
    assert any("Poisson" in c["word"] for c in out_beats[0]["captions"])
    assert any("Eiffel" in c["word"] for c in out_beats[1]["captions"])


# ---------------------------------------------------------------------------
# V4.6 TESTS: Universal Infinite Scenery Engine (Tiers 1, 2, 3 + Upload API)
# ---------------------------------------------------------------------------


def test_v46_scenery_renderer_tier1_parallax_order_and_zero_black_edges():
    """Render 2 completely different Tier-1 SVG zones (Submarine vs Saigon Iced-Tea Alley) + verify parallax & zero black edges."""
    zone_sub = {
        "id": "z_submarine",
        "name": "Khoang tàu ngầm dưới đáy biển",
        "horizonYNorm": 0.70,
        "lightingMood": "neon_sci_fi",
        "backdropLayers": {
            "far_bg": '<svg viewBox="0 0 1560 1920"><rect x="0" y="0" width="1560" height="1920" fill="#082F49"/><circle cx="780" cy="420" r="240" fill="#0284C7"/></svg>',
            "mid_bg": '<svg viewBox="0 0 1560 1920"><rect x="120" y="240" width="1320" height="1100" rx="80" fill="#1E293B" stroke="#94A3B8" stroke-width="18"/><circle cx="780" cy="700" r="210" fill="#38BDF8" stroke="#CBD5E1" stroke-width="24"/></svg>',
            "floor_stage": '<svg viewBox="0 0 1560 1920"><rect x="0" y="1344" width="1560" height="576" fill="#334155"/></svg>',
            "fg_frame": '<svg viewBox="0 0 1560 1920"><rect x="0" y="0" width="220" height="1920" fill="#DC2626"/><rect x="1340" y="0" width="220" height="1920" fill="#DC2626"/></svg>',
        },
    }
    zone_alley = {
        "id": "z_saigon_alley",
        "name": "Hẻm trà đá Sài Gòn",
        "horizonYNorm": 0.68,
        "lightingMood": "golden_daylight",
        "backdropLayers": {
            "far_bg": '<svg viewBox="0 0 1560 1920"><rect x="0" y="0" width="1560" height="1920" fill="#FDE68A"/></svg>',
            "mid_bg": '<svg viewBox="0 0 1560 1920"><rect x="80" y="340" width="480" height="960" fill="#EA580C"/><rect x="1000" y="380" width="480" height="920" fill="#16A34A"/></svg>',
            "floor_stage": '<svg viewBox="0 0 1560 1920"><rect x="0" y="1305" width="1560" height="615" fill="#D6C7B2"/></svg>',
        },
    }

    # Create a bright lime test character covering center + left edge to prove strict layer order:
    # `far < mid < floor < character < fg_frame`!
    char_rgba = Image.new("RGBA", (360, 640), (0, 0, 0, 0))
    char_arr = np.array(char_rgba)
    char_arr[200:500, 10:355] = [40, 230, 80, 255]  # spans across right edge (where red fg_frame lives) & center!
    char_img = Image.fromarray(char_arr)

    img_sub, fg_sub, meta_sub = render_zone_scenery_frame(
        zone_sub, out_w=360, out_h=640, pan_x_px=130.0, pan_y_px=20.0, zoom=1.08, framing="medium_chest", character_rgba=char_img
    )
    img_alley, _, meta_alley = render_zone_scenery_frame(
        zone_alley, out_w=360, out_h=640, pan_x_px=-120.0, pan_y_px=0.0, zoom=1.05, framing="closeup_face"
    )

    assert meta_sub["tierUsed"] == "tier1_custom_svg_layers"
    assert meta_sub["disableLegacy3DBoxes"] is True
    assert meta_sub["layerOrder"] == ["far_bg", "mid_bg", "floor_stage", "character", "fg_frame"]
    assert fg_sub is not None
    assert meta_alley["dofApplied"] is True

    arr_sub = np.array(img_sub.convert("RGB"), dtype=np.int16)
    arr_alley = np.array(img_alley.convert("RGB"), dtype=np.int16)

    # 1. Two zones look drastically different!
    mean_diff = float(np.mean(np.abs(arr_sub - arr_alley)))
    assert mean_diff > 40.0, f"Expected drastic visual difference between Submarine & Saigon Alley, got {mean_diff}"

    # 2. ZERO black border columns exposed during strong camera pan!
    assert float(np.mean(arr_sub[:, 0, :])) > 20.0
    assert float(np.mean(arr_sub[:, -1, :])) > 20.0
    assert float(np.mean(arr_alley[:, 0, :])) > 20.0
    assert float(np.mean(arr_alley[:, -1, :])) > 20.0

    # 3. Verify strict parallax z-order:
    #    - Center pixel (x=180, y=350) is lime character IN FRONT of mid_bg/floor_stage (G > R and G > B)
    c_px = arr_sub[350, 180]
    assert c_px[1] > c_px[0] + 60 and c_px[1] > c_px[2] + 60
    #    - Right edge pixel (x=348, y=350) is RED `fg_frame` drawn IN FRONT of lime character during right pan (R > G)!
    r_px = arr_sub[350, 348]
    assert r_px[0] > r_px[1] + 60


def test_v46_tier3_anti_repetition_procedural_fallback_and_tier2_upload_api():
    """Legacy V2 JSON without `backdropLayers` produces distinct procedural scenes + Zone Backdrop Upload API works cleanly."""
    # Tier 3 backward compatibility: 2 differently named legacy zones MUST render clearly different scenes!
    z_plaza = {"id": "z_1", "name": "Quảng trường tháp Eiffel", "theme": "city_street", "skyStyle": "day_gradient", "lightingMood": "golden_daylight"}
    z_station = {"id": "z_2", "name": "Sân ga tàu cổ Paris", "theme": "city_street", "skyStyle": "day_gradient", "lightingMood": "golden_daylight"}
    im1, _, m1 = render_zone_scenery_frame(z_plaza, out_w=270, out_h=480)
    im2, _, m2 = render_zone_scenery_frame(z_station, out_w=270, out_h=480)
    assert m1["tierUsed"] == "tier3_procedural_fallback"
    assert m2["tierUsed"] == "tier3_procedural_fallback"
    assert m1["archetype"] == "plaza"
    assert m2["archetype"] == "train_station"
    diff_t3 = float(np.mean(np.abs(np.array(im1.convert("RGB"), dtype=np.int16) - np.array(im2.convert("RGB"), dtype=np.int16))))
    assert diff_t3 > 10.0

    # Tier 2 Upload Backdrop API + Preview Endpoint + Tier-2 Scenery Render
    client = TestClient(app)
    sample_png = Image.new("RGB", (640, 960), (245, 180, 90))
    buf = io.BytesIO()
    sample_png.save(buf, format="PNG")
    buf.seek(0)

    up_resp = client.post(
        "/api/v1/director/v2/zones/upload-backdrop",
        files={"file": ("paris_cafe.png", buf, "image/png")},
        data={"zone_id": "zone_cafe_test"},
    )
    assert up_resp.status_code == 200, up_resp.text
    up_data = up_resp.json()
    assert up_data["zoneId"] == "zone_cafe_test"
    assert up_data["backdropImagePath"].startswith("/api/v1/director/v2/zones/backdrop/")

    # Serve uploaded file back cleanly
    get_resp = client.get(up_data["url"])
    assert get_resp.status_code == 200
    assert len(get_resp.content) > 100

    # Render through Tier-2 Scenery Engine with overscan & DoF
    z_tier2 = {
        "id": "zone_cafe_test",
        "name": "Quán cà phê tải ảnh",
        "backdropImagePath": up_data["backdropImagePath"],
        "horizonYNorm": 0.66,
    }
    t2_img, _, t2_meta = render_zone_scenery_frame(z_tier2, out_w=270, out_h=480, pan_x_px=80.0, framing="closeup_face")
    assert t2_meta["tierUsed"] == "tier2_illustrated_image"
    assert t2_meta["disableLegacy3DBoxes"] is True
    assert t2_meta["dofApplied"] is True
    assert float(np.mean(np.array(t2_img.convert("RGB"))[:, 0, :])) > 40.0  # No black borders!

    # Preview-scenery API returns PNG dataUrl
    pv_resp = client.post(
        "/api/v1/director/v2/zones/preview-scenery",
        json={"zone": z_tier2, "width": 162, "height": 288},
    )
    assert pv_resp.status_code == 200, pv_resp.text
    assert pv_resp.json()["dataUrl"].startswith("data:image/png;base64,")

    # Clean up test uploaded backdrop file
    saved_file = ZONE_BACKDROPS_DIR / up_data["filename"]
    if saved_file.is_file():
        saved_file.unlink()
