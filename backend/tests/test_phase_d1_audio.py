"""
Phase D1 Unit Tests: Cinematic Foley Library, Strict Single-Voice Lock,
Multi-SFX Word Sync, 0.4s Ambience Crossfade, Silence Drop & -14 LUFS / <= -1.0 dBTP QC.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from unittest.mock import AsyncMock, patch

import numpy as np
import pytest

from backend.director_v7.audio_pipeline import _run_subprocess_without_blocking_event_loop
from backend.providers.audio_mastering import (
    FourBusAudioMaster,
    _apply_silence_drop_notch,
    synthesize_and_master_story_25d_audio,
)
from backend.providers.sfx_library import (
    CinematicSFXLibrary,
    get_sfx_library,
    infer_ambience_bed_for_scene,
    infer_vietnamese_foley_cues,
)
from backend.providers.story_art_director import StoryArtDirector


def test_v7_mastering_subprocess_does_not_block_status_heartbeat_loop():
    def blocking_run(*args, **kwargs):
        time.sleep(0.35)
        return subprocess.CompletedProcess(args=args, returncode=0, stdout=b"", stderr=b"")

    async def exercise():
        with patch("backend.director_v7.audio_pipeline.subprocess.run", side_effect=blocking_run):
            task = asyncio.create_task(_run_subprocess_without_blocking_event_loop(["fake-ffmpeg"]))
            heartbeat_ticks = 0
            while not task.done():
                heartbeat_ticks += 1
                await asyncio.sleep(0.02)
            result = await task
        return heartbeat_ticks, result

    ticks, result = asyncio.run(exercise())
    assert result.returncode == 0
    assert ticks >= 8, f"Event loop did not stay responsive during blocking FFmpeg stub: ticks={ticks}"


def test_sfx_library_has_at_least_35_valid_stereo_48khz_assets():
    lib = get_sfx_library()
    assets = lib.list_assets()
    assert len(assets) >= 35, f"Expected >= 35 Foley/Ambience assets, got {len(assets)}"

    for name in assets:
        stereo = lib.load_stereo_f32(name)
        assert stereo.ndim == 2 and stereo.shape[1] == 2
        assert stereo.shape[0] > 4800  # at least 0.1s
        assert np.all(np.isfinite(stereo)), f"Non-finite samples in {name}"
        pk = float(np.max(np.abs(stereo)))
        assert 0.01 < pk <= 0.999, f"Unexpected peak {pk} in {name}"

    # Verify legacy aliases resolve to realistic WAV assets cleanly (no cartoon synth)
    assert lib.resolve_name("horror_sting") == "horror_violin_sting"
    assert lib.resolve_name("creak") == "door_creak_heavy"
    assert lib.resolve_name("pop") == "paper_rustle"
    assert lib.resolve_name("train_chug") == "train_chug_real"


def test_vietnamese_foley_keyword_automapping_and_silence_drop():
    cues_tray = infer_vietnamese_foley_cues(
        "Mỗi tối đúng bảy giờ, người hầu phải đẩy mâm cơm cùng hai chén cơm nóng qua khe cửa gỗ.",
        domain="horror_folklore",
        pacing_mode="slow_dread",
    )
    types_tray = {c["type"] for c in cues_tray}
    assert "wood_slide_floor" in types_tray
    assert "ceramic_bowl_clink" in types_tray

    cues_keyhole = infer_vietnamese_foley_cues(
        "Cậu áp sát mắt vào lỗ khóa lạnh buốt và chết lặng khi đối diện một con mắt đỏ trừng trừng!",
        domain="horror_folklore",
        pacing_mode="slow_dread",
    )
    types_kh = {c["type"] for c in cues_keyhole}
    assert "heartbeat_fast" in types_kh
    assert "horror_violin_sting" in types_kh
    assert "silence_drop_boom" in types_kh
    sting = next(c for c in cues_keyhole if c["type"] == "horror_violin_sting")
    assert float(sting.get("silenceDropBeforeSec") or 0) >= 0.5

    assert infer_ambience_bed_for_scene("Ngoài trời mưa tầm tã sấm rền vang.", "horror_folklore") == "rain_night_heavy"
    assert infer_ambience_bed_for_scene("Bên trong phòng ngủ nhìn ra cửa sổ mưa rơi.", "horror_folklore") == "rain_on_window"


def test_ambience_crossfade_continuity_and_silence_drop_notch():
    lib = CinematicSFXLibrary()
    sr = 48000
    total = sr * 6
    spans = [
        (0, sr * 2, "rain_night_heavy"),
        (sr * 2, sr * 4, "rain_night_heavy"),  # identical adjacent -> merged continuously!
        (sr * 4, sr * 6, "eerie_house_drone"),  # transitions with 0.4s equal-power crossfade
    ]
    amb_l, amb_r = lib.build_crossfaded_ambience_bus(spans, total_samples=total, crossfade_sec=0.40)
    assert amb_l.shape == (total,) and amb_r.shape == (total,)
    # Energy should be smooth across the 2s boundary (no sudden zero gap) and across 4s crossfade
    assert float(np.sqrt(np.mean(amb_l[sr * 2 - 4800 : sr * 2 + 4800] ** 2))) > 0.01
    assert float(np.sqrt(np.mean(amb_l[sr * 4 - 4800 : sr * 4 + 4800] ** 2))) > 0.005

    # Silence drop notch carves 0.55s of exact silence in the middle of the notch
    _apply_silence_drop_notch([amb_l, amb_r], int(sr * 3.0), int(sr * 3.55), sr)
    mid_rms = float(np.sqrt(np.mean(amb_l[int(sr * 3.1) : int(sr * 3.45)] ** 2)))
    assert mid_rms == 0.0


def test_strict_single_voice_lock_chunk_recovery_and_zero_clipping(tmp_path):
    """
    Simulates an Edge-TTS failure on scene 2 of 4:
    - Verifies chunked recovery runs on the EXACT SAME locked voice (`vi-VN-NamMinhNeural`),
      NEVER mixing with `macos_Linh` or `vi-VN-HoaiMyNeural`.
    - Verifies multi-SFX cues mix cleanly and mastered WAV stays strictly <= -1.0 dBTP!
    """
    sr = FourBusAudioMaster.SAMPLE_RATE
    # Realistic speech-like synthetic vocal test signal (broadband modulated signal, non-zero RMS)
    rng = np.random.default_rng(777)

    def _fake_voice_pcm(dur_s: float = 2.0) -> np.ndarray:
        n = int(dur_s * sr)
        t = np.arange(n, dtype=np.float32) / sr
        env = (0.5 + 0.5 * np.sin(2 * np.pi * 3.8 * t)) * 0.45
        sig = (np.sin(2 * np.pi * 165 * t) * 0.5 + rng.standard_normal(n).astype(np.float32) * 0.15) * env
        return sig.astype(np.float32)

    director = StoryArtDirector()
    raw_json = """
    {
      "title": "Test Single Voice Lock",
      "genre": "horror_folklore",
      "pacingMode": "slow_dread",
      "scenes": [
        {
          "title": "S1",
          "narrationText": "Đêm mưa tầm tã bên căn biệt thự cổ.",
          "ambienceBed": "rain_night_heavy",
          "sfxCues": [
            {"type": "thunder_distant", "triggerWord": "mưa", "volume": 0.65, "pan": -0.2},
            {"type": "footsteps_wood_slow", "offsetSec": 0.8, "volume": 0.55, "pan": 0.2}
          ]
        },
        {
          "title": "S2",
          "narrationText": "Người hầu đẩy mâm cơm cùng hai chén cơm nóng qua khe cửa.",
          "ambienceBed": "rain_on_window",
          "sfxCues": [
            {"type": "wood_slide_floor", "triggerWord": "đẩy mâm", "volume": 0.65},
            {"type": "ceramic_bowl_clink", "triggerWord": "chén cơm", "volume": 0.6}
          ]
        },
        {
          "title": "S3",
          "narrationText": "Tiếng khóc nức nở vang lên sau cánh cửa gỗ khóa chặt.",
          "ambienceBed": "eerie_house_drone",
          "sfxCues": [
            {"type": "muffled_sobbing_distant", "triggerWord": "tiếng khóc", "volume": 0.65, "pan": -0.35},
            {"type": "door_rattle_locked", "triggerWord": "khóa chặt", "volume": 0.6}
          ]
        },
        {
          "title": "S4",
          "narrationText": "Cậu áp sát lỗ khóa và chết lặng trước một con mắt đỏ!",
          "ambienceBed": "eerie_house_drone",
          "sfxCues": [
            {"type": "heartbeat_fast", "triggerWord": "lỗ khóa", "volume": 0.7},
            {"type": "horror_violin_sting", "triggerWord": "mắt đỏ", "volume": 0.72, "silenceDropBeforeSec": 0.55},
            {"type": "silence_drop_boom", "triggerWord": "mắt đỏ", "offsetSec": 0.04, "volume": 0.78}
          ]
        }
      ]
    }
    """
    manifest, _ = director.import_and_repair_director_json(raw_json)

    async def _mock_locked_single(norm_text, locked_voice, rate, tmp_dir, scene_idx, sample_rate=48000):
        # Fail scene index 1 intentionally to verify chunk recovery keeps the SAME locked voice!
        if scene_idx == 1:
            return None
        return _fake_voice_pcm(1.9)

    async def _mock_batch_chunks(scene_texts, locked_voice, rate, tmp_dir, sample_rate=48000, num_chunks=2):
        assert locked_voice == "vi-VN-NamMinhNeural"
        return [_fake_voice_pcm(1.9) for _ in scene_texts]

    out_wav = str(tmp_path / "locked_master.wav")
    with (
        patch("backend.providers.audio_mastering._synthesize_sentence_edge_tts_locked", side_effect=_mock_locked_single),
        patch("backend.providers.audio_mastering._synthesize_batch_chunks_locked", side_effect=_mock_batch_chunks),
    ):
        res = asyncio.run(
            synthesize_and_master_story_25d_audio(
                manifest=manifest,
                output_m4a_path=out_wav,
                voice="vi-VN-NamMinhNeural",
                target_lufs=-14.0,
            )
        )

    assert os.path.exists(out_wav) and os.path.getsize(out_wav) > 100_000
    assert res["single_voice_locked"] is True
    assert res["voices_used"] == ["vi-VN-NamMinhNeural"]
    assert res["tts_engine_used"] == "edge_tts_neural"
    assert res["edge_tts_scenes"] == 4
    assert res["fallback_scenes"] == 0
    assert res["sfx_events_placed"] == 9
    assert res["silence_drops_count"] == 1
    assert set(res["ambience_beds_used"]) == {"rain_night_heavy", "rain_on_window", "eerie_house_drone"}
    assert res["true_peak_dbtp"] <= -1.0, f"True peak exceeded -1.0 dBTP: {res['true_peak_dbtp']}"
    assert -16.0 <= res["integrated_lufs"] <= -12.5


def test_never_mixes_voices_when_edge_tts_completely_down(tmp_path):
    """If ALL Edge-TTS calls fail, aborts cleanly when allow_uniform_fallback=False (NEVER mixes voices!)."""
    director = StoryArtDirector()
    manifest, _ = director.import_and_repair_director_json(
        '{"title":"Outage","scenes":[{"narrationText":"Cảnh một."},{"narrationText":"Cảnh hai."}]}'
    )
    out_wav = str(tmp_path / "outage.wav")
    with (
        patch("backend.providers.audio_mastering._synthesize_sentence_edge_tts_locked", new=AsyncMock(return_value=None)),
        patch("backend.providers.audio_mastering._synthesize_batch_chunks_locked", new=AsyncMock(return_value=None)),
    ):
        with pytest.raises(RuntimeError, match="aborting rather than mixing voices"):
            asyncio.run(
                synthesize_and_master_story_25d_audio(
                    manifest=manifest,
                    output_m4a_path=out_wav,
                    voice="vi-VN-NamMinhNeural",
                    allow_uniform_fallback=False,
                )
            )
