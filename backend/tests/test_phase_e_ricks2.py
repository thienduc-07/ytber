"""
Phase E Unit Tests — Strict Narrator vs. Character Dialogue Separation,
Lip-Sync Gate, Locked Single-Voice Narrator + Distinct Dialogue Delivery,
Multi-SFX / Ambience Crossfade, and Free AI Bridge Backward Compatibility.
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, patch

import numpy as np

from backend.providers.audio_mastering import (
    _select_dialogue_voice_and_shift,
    synthesize_and_master_story_25d_audio,
)
from backend.providers.story_art_director import (
    StoryArtDirector,
    parse_vietnamese_speech_segments,
    sanitize_speech_segments,
)


def _mock_speech_pcm(duration_sec: float = 1.6, sr: int = 48000, freq: float = 180.0) -> np.ndarray:
    n = int(round(duration_sec * sr))
    t = np.arange(n, dtype=np.float32) / float(sr)
    # Voiced syllabic bursts separated by brief quiet breaths
    env = (0.55 + 0.45 * np.sin(2.0 * np.pi * 3.8 * t)).astype(np.float32)
    return (0.35 * np.sin(2.0 * np.pi * freq * t) * env).astype(np.float32)


def test_parse_vietnamese_speech_segments_narrator_and_quotes():
    cast = [
        {"id": "char_minh", "name": "Minh", "role": "protagonist", "entityType": "human"},
        {"id": "char_balao", "name": "Bà Lão", "role": "mentor", "entityType": "human"},
    ]
    line = 'Bà Lão bước tới sau lưng, khàn giọng thì thầm: "Đừng bao giờ nhìn vào tấm ảnh thờ!"'
    segs = parse_vietnamese_speech_segments(line, cast, "char_minh", "char_balao")

    assert len(segs) == 2
    assert segs[0]["kind"] == "narrator"
    assert segs[0]["speakerCharacterId"] is None
    assert "Bà Lão bước tới" in segs[0]["text"]

    assert segs[1]["kind"] == "dialogue"
    assert segs[1]["speakerCharacterId"] == "char_balao"
    assert "Đừng bao giờ nhìn vào tấm ảnh thờ!" in segs[1]["text"]


def test_parse_vietnamese_guillemets_and_bare_speaker_prefix():
    cast = [
        {"id": "char_minh", "name": "Minh", "role": "protagonist", "entityType": "human"},
        {"id": "char_balao", "name": "Bà Lão", "role": "mentor", "entityType": "human"},
    ]
    segs = parse_vietnamese_speech_segments('Minh: «Chuyện gì đang xảy ra vậy bà?»', cast, "char_minh", "char_balao")
    assert len(segs) == 1
    assert segs[0]["kind"] == "dialogue"
    assert segs[0]["speakerCharacterId"] == "char_minh"
    assert "Chuyện gì đang xảy ra vậy bà?" in segs[0]["text"]


def test_pure_narrator_line_emits_zero_visemes():
    director = StoryArtDirector()
    raw_json = json.dumps(
        {
            "title": "Silent Narration Proof",
            "genre": "horror_folklore",
            "stylePalette": "horror_eerie",
            "pacingMode": "slow_dread",
            "cast": [
                {"id": "char_minh", "name": "Minh", "role": "protagonist"},
                {"id": "char_balao", "name": "Bà Lão", "role": "mentor"},
            ],
            "scenes": [
                {
                    "title": "Cảnh 1 — Kể chuyện câm",
                    "shotType": "character_beat",
                    "featuredCharacterId": "char_minh",
                    "narrationText": "Đêm mưa lạnh buốt, Minh lặng lẽ soi đèn vào tấm ảnh thờ phủ bụi.",
                },
                {
                    "title": "Cảnh 2 — Đối thoại",
                    "shotType": "character_beat",
                    "featuredCharacterId": "char_minh",
                    "secondaryCharacterId": "char_balao",
                    "narrationText": 'Bà Lão thì thầm: "Đừng quay đầu lại!"',
                },
            ],
        },
        ensure_ascii=False,
    )
    manifest, _ = director.import_and_repair_director_json(raw_json)
    sc0 = manifest["scenes"][0]
    sc1 = manifest["scenes"][1]

    # Scene 0 is 100% narrator -> ZERO visemes emitted!
    assert len(sc0["speechSegments"]) == 1
    assert sc0["speechSegments"][0]["kind"] == "narrator"
    assert sc0["visemes"] == []

    # Scene 1 has narrator intro + Bà Lão dialogue -> visemes ONLY for char_balao, ONLY inside dialogue window!
    assert len(sc1["speechSegments"]) == 2
    assert sc1["speechSegments"][0]["kind"] == "narrator"
    assert sc1["speechSegments"][1]["kind"] == "dialogue"
    assert sc1["speechSegments"][1]["speakerCharacterId"] == "char_balao"
    assert len(sc1["visemes"]) > 0
    assert all(v["speakerId"] == "char_balao" for v in sc1["visemes"])
    dlg_start = sc1["speechSegments"][1]["startSec"]
    assert all(v["startSec"] >= dlg_start - 0.01 for v in sc1["visemes"])


def test_import_json_explicit_speech_segments_and_gaze_target():
    director = StoryArtDirector()
    payload = {
        "title": "Explicit Segments",
        "genre": "horror_folklore",
        "cast": [
            {"id": "c_minh", "name": "Minh", "role": "protagonist"},
            {"id": "c_ba", "name": "Bà Lão", "role": "mentor"},
        ],
        "scenes": [
            {
                "title": "Cảnh đối thoại",
                "shotType": "character_beat",
                "featuredCharacterId": "c_minh",
                "secondaryCharacterId": "c_ba",
                "actingCues": [
                    {"characterId": "c_minh", "pose": "worried", "gazeTarget": "right", "triggerSec": 0.0}
                ],
                "speechSegments": [
                    {"kind": "narrator", "speakerCharacterId": None, "text": "Trong bóng tối mịt mù."},
                    {"kind": "dialogue", "speakerCharacterId": "c_ba", "text": "Cậu không nên ở đây!", "voicePitchShift": -1.5},
                ],
            }
        ],
    }
    manifest, _ = director.import_and_repair_director_json(json.dumps(payload, ensure_ascii=False))
    sc = manifest["scenes"][0]
    assert sc["actingCues"][0]["gazeTarget"] == "right"
    assert len(sc["speechSegments"]) == 2
    assert sc["speechSegments"][0]["kind"] == "narrator"
    assert sc["speechSegments"][1]["kind"] == "dialogue"
    assert sc["speechSegments"][1]["speakerCharacterId"] == "c_ba"
    assert sc["speechSegments"][1]["voicePitchShift"] == -1.5
    assert "Trong bóng tối" in sc["narrationText"]
    assert all(v["speakerId"] == "c_ba" for v in sc["visemes"])


def test_audio_mastering_locked_narrator_plus_distinct_dialogue_and_viseme_gate(tmp_path):
    director = StoryArtDirector()
    script = (
        'Đêm mưa bão năm ấy, Minh bước vào gian nhà gỗ cũ kỹ cuối làng.\n'
        'Bà Lão hàng xóm thì thầm: "Đừng bao giờ nhìn vào đôi mắt sau tấm ảnh thờ!"\n'
        'Minh run giọng hỏi lại: "Bà ơi, chuyện gì đã xảy ra trong căn phòng này?"'
    )
    manifest = asyncio.run(
        director.generate_story_25d_manifest(script_text=script, target_duration_sec=20.0, pacing_mode_override="slow_dread")
    )

    recorded_calls = []

    async def _fake_tts(norm_text, locked_voice, rate, tmp_dir, scene_idx, sample_rate=48000):
        recorded_calls.append((locked_voice, norm_text))
        return _mock_speech_pcm(1.35, sr=sample_rate)

    out_wav = str(tmp_path / "phase_e_mix.wav")
    with (
        patch("backend.providers.audio_mastering._synthesize_sentence_edge_tts_locked", side_effect=_fake_tts),
        patch("backend.providers.audio_mastering._synthesize_batch_chunks_locked", new=AsyncMock(return_value=None)),
    ):
        meta = asyncio.run(
            synthesize_and_master_story_25d_audio(
                manifest=manifest,
                output_m4a_path=out_wav,
                voice="vi-VN-NamMinhNeural",
                target_lufs=-14.0,
            )
        )

    assert meta["tts_engine_used"] == "edge_tts_neural"
    assert meta["single_voice_locked"] is True
    assert meta["narrator_voice_locked"] == "vi-VN-NamMinhNeural"
    assert meta["narrator_segments_count"] >= 2
    assert meta["dialogue_segments_count"] >= 2
    assert meta["true_peak_dbtp"] <= -1.0
    assert -16.5 <= meta["integrated_lufs"] <= -11.5
    assert meta["sfx_events_placed"] >= 2
    assert len(meta["ambience_beds_used"]) >= 1

    # Verify strict lip-sync gate across every scene after audio mastering!
    for sc in manifest["scenes"]:
        narr_spans = [
            (s["startSec"], s["endSec"])
            for s in sc["speechSegments"]
            if s["kind"] == "narrator"
        ]
        dlg_speakers = {
            s["speakerCharacterId"]
            for s in sc["speechSegments"]
            if s["kind"] == "dialogue" and s.get("speakerCharacterId")
        }
        for v in sc["visemes"]:
            # Every emitted viseme MUST belong to an active dialogue speaker and NEVER fall inside narrator span!
            assert v["speakerId"] in dlg_speakers
            assert v["viseme"] in ("rest", "A", "E", "O", "M")
            mid = 0.5 * (v["startSec"] + v["endSec"])
            for ns0, ns1 in narr_spans:
                assert not (ns0 + 0.02 < mid < ns1 - 0.02), f"Viseme leaked into narrator window ({ns0}..{ns1}) at {mid}!"


def test_select_dialogue_voice_separates_female_elder_and_male_characters():
    balao = {"id": "c2", "name": "Bà Lão", "role": "mentor", "entityType": "human", "hairStyle": "bun", "facialHair": "none"}
    minh = {"id": "c1", "name": "Minh", "role": "protagonist", "entityType": "human", "hairStyle": "short", "facialHair": "none"}

    v_ba, shift_ba, eq_ba = _select_dialogue_voice_and_shift(balao, "vi-VN-NamMinhNeural")
    v_minh, shift_minh, eq_minh = _select_dialogue_voice_and_shift(minh, "vi-VN-NamMinhNeural")

    assert v_ba == "vi-VN-HoaiMyNeural"
    assert shift_ba < 0.0
    assert eq_ba == "elder_warm"
    assert v_minh == "vi-VN-NamMinhNeural"
    assert shift_minh > 0.0  # Distinct pitch separation from deep narrator voice!
    assert eq_minh == "dialogue_presence"


def test_phase_e2_high_density_rapid_shots_locations_and_micro_beats():
    """Phase E.2: Auto-splits script into rapid 1.8–3.5s shots referencing 3–5 reusable locations + contrasting framings + microBeats."""
    director = StoryArtDirector()
    script = (
        "Đêm mưa bão năm ấy, Minh bước vào gian nhà gỗ cũ kỹ cuối làng để thu dọn di vật, tiếng mưa gõ lộp độp ngoài hiên.\n"
        "Trong ánh đèn dầu chập chờn trước bàn thờ cổ, Minh khẽ nhíu mày nhìn tấm ảnh thờ phủ bụi trên vách gỗ.\n"
        'Bà Lão hàng xóm bước tới sau lưng, giọng khàn đặc thì thầm: "Đừng bao giờ nhìn vào đôi mắt sau tấm ảnh thờ sau nửa đêm!"\n'
        'Minh quay sang, nén nỗi sợ hãi mà hỏi lại: "Bà ơi, rốt cuộc chuyện gì đã xảy ra trong căn phòng này vậy?"\n'
        "Bỗng tiếng cánh cửa gỗ sau lưng kẹt mở chậm rãi, hơi lạnh ùa vào làm ngọn đèn dầu chao đảo dữ dội.\n"
        'Bà Lão tái mặt, run rẩy nói nhỏ: "Chạy ngay đi Minh, nó vừa chớp mắt nhìn cậu rồi!"'
    )
    m = asyncio.run(
        director.generate_story_25d_manifest(
            script_text=script,
            target_duration_sec=48.0,
            pacing_mode_override="slow_dread",
        )
    )

    assert "locations" in m and 3 <= len(m["locations"]) <= 5
    assert "shots" in m and len(m["shots"]) == len(m["scenes"])
    # High-density rapid cuts (~16–26 shots for 48s => ~20–32 shots/min!)
    assert len(m["shots"]) >= 14
    avg_dur = m["totalDurationSec"] / float(len(m["shots"]))
    assert 1.5 <= avg_dur <= 3.5

    loc_ids = {loc["id"] for loc in m["locations"]}
    framings = set()
    prev_f = None
    repeated_consecutive = 0
    for sh in m["shots"]:
        assert sh["locationId"] in loc_ids
        assert sh["framingPreset"] in (
            "wide_establishing",
            "medium_chest",
            "closeup_face",
            "extreme_eyes",
            "over_shoulder",
            "low_angle_hero",
            "dutch_tilt",
            "macro_prop",
        )
        assert sh["durationSec"] <= 3.6
        assert isinstance(sh.get("microBeats"), list) and len(sh["microBeats"]) >= 1
        framings.add(sh["framingPreset"])
        if prev_f is not None and sh["framingPreset"] == prev_f:
            repeated_consecutive += 1
        prev_f = sh["framingPreset"]

    # Must actively mix contrasting framing presets (at least 4 distinct framings, minimal consecutive repeats)
    assert len(framings) >= 4
    assert repeated_consecutive <= 1


def test_phase_e2_import_json_supports_new_locations_shots_schema():
    """Phase E.2: Free AI Bridge importer accepts `{ locations[], shots[] }` with framingPreset & microBeats."""
    director = StoryArtDirector()
    payload = {
        "title": "High-Density Multi-Camera Import",
        "genre": "horror_folklore",
        "stylePalette": "horror_eerie",
        "pacingMode": "slow_dread",
        "cast": [
            {"id": "c_minh", "name": "Minh", "role": "protagonist"},
            {"id": "c_ba", "name": "Bà Lão", "role": "mentor"},
        ],
        "locations": [
            {
                "id": "loc_hall",
                "name": "Hành Lang Cổ",
                "terrain": "wooden_hall",
                "backdrop": "dark_forest",
                "dioramaMode": "enclosed_corridor",
                "foregroundFrameStyle": "doorframe",
                "ambienceBed": "eerie_house_drone",
            },
            {
                "id": "loc_ext",
                "name": "Mặt Tiền Mưa",
                "terrain": "cobblestone_street",
                "backdrop": "city_buildings",
                "dioramaMode": "colonial_mansion",
                "foregroundFrameStyle": "pillar",
                "ambienceBed": "rain_night_heavy",
            },
        ],
        "shots": [
            {
                "title": "Shot 1 Wide",
                "locationId": "loc_ext",
                "shotType": "establishing_wide",
                "framingPreset": "wide_establishing",
                "durationSec": 2.2,
                "narrationText": "Đêm mưa bão ập xuống ngôi nhà cổ.",
                "microBeats": [{"triggerAt": 0.4, "action": "light_flicker", "intensity": 1.1}],
            },
            {
                "title": "Shot 2 Chest",
                "locationId": "loc_hall",
                "shotType": "character_beat",
                "framingPreset": "medium_chest",
                "durationSec": 2.4,
                "featuredCharacterId": "c_minh",
                "secondaryCharacterId": "c_ba",
                "narrationText": "Minh bước chầm chậm dọc hành lang gỗ.",
                "microBeats": [{"triggerAt": 0.5, "action": "gaze_shift", "gazeTarget": "left"}],
            },
            {
                "title": "Shot 3 Eyes",
                "locationId": "loc_hall",
                "shotType": "character_beat",
                "framingPreset": "extreme_eyes",
                "durationSec": 2.1,
                "featuredCharacterId": "c_ba",
                "speechSegments": [{"kind": "dialogue", "speakerCharacterId": "c_ba", "text": "Đừng nhìn lên!"}],
                "microBeats": [
                    {"triggerAt": 0.35, "action": "camera_punch", "intensity": 1.2},
                    {"triggerAt": 0.6, "action": "callout_pop", "calloutText": "ĐỪNG NHÌN!"},
                ],
            },
        ],
    }
    manifest, warnings = director.import_and_repair_director_json(json.dumps(payload, ensure_ascii=False))
    assert len(manifest["locations"]) == 2
    assert manifest["locations"][0]["foregroundFrameStyle"] == "doorframe"
    assert len(manifest["shots"]) == 3
    assert len(manifest["scenes"]) == 3
    assert manifest["shots"][0]["framingPreset"] == "wide_establishing"
    assert manifest["shots"][1]["locationId"] == "loc_hall"
    assert manifest["shots"][2]["locationId"] == "loc_hall"
    assert manifest["shots"][2]["framingPreset"] == "extreme_eyes"
    assert manifest["shots"][2]["microBeats"][1]["action"] == "callout_pop"
    assert manifest["shots"][2]["microBeats"][1]["calloutText"] == "ĐỪNG NHÌN!"
    assert warnings == []

