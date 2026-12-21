"""Comprehensive V4 verification tests:
  1. Active Zone Isolation (zero zone bleed-through across non-adjacent scenes)
  2. Non-Sticky `faceEffect` & beat-level `heldPropSvg` + Sticky Physical Overrides + 4 Historical Headgears
  3. Audio-First Beat Timeline Lock (anti-cutoff + 0.75s final tail) & Mandatory Pre-Export MP4 QA Gate
  4. Shared Multi-Mood BGM 1.2s Crossfade, Genre-Safe SFX Softening & Per-Beat Energy TTS Rate
  5. No Duplicate Callout Bubble Text (`should_render_callout_title`)
"""

from __future__ import annotations

import asyncio
import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.providers import director_v2
from backend.providers.svg_prop_renderer import (
    resolve_sticky_character_appearances,
    resolve_visible_zone_ids_for_beat,
    should_render_callout_title,
)
from backend.shared.audio_director import (
    build_multi_mood_bgm_track,
    resolve_beat_bgm_moods,
    resolve_beat_tts_rate,
    run_mp4_qa_gate,
    sanitize_sfx_cue_for_genre,
)


def test_v4_active_zone_isolation():
    """Active Zone Isolation: only `beat.zoneId` renders, except brief transition window on dolly_through/smooth_fly_pan."""
    beats = [
        {"beatId": "b1", "zoneId": "zone_market", "camera": {"moveType": "dolly_in", "transitionDurationSec": 0.45}},
        {
            "beatId": "b2",
            "zoneId": "zone_palace",
            "camera": {"moveType": "dolly_through", "transitionDurationSec": 0.50},
        },
        {
            "beatId": "b3",
            "zoneId": "zone_street",
            "camera": {"moveType": "punch_zoom", "transitionDurationSec": 0.45},
        },
    ]

    # Beat 0: strictly only zone_market
    assert resolve_visible_zone_ids_for_beat(beats, 0, beat_local_sec=0.1) == ["zone_market"]

    # Beat 1 (dolly_through from zone_market -> zone_palace):
    #   Inside transition window (<= 0.50s): both active + immediate previous allowed
    assert resolve_visible_zone_ids_for_beat(beats, 1, beat_local_sec=0.20) == ["zone_palace", "zone_market"]
    #   After transition window (> 0.50s): strictly ONLY zone_palace (zero zone_market bleed-through!)
    assert resolve_visible_zone_ids_for_beat(beats, 1, beat_local_sec=0.65) == ["zone_palace"]

    # Beat 2 (punch_zoom cut from zone_palace -> zone_street): NEVER keeps zone_palace even at t=0.05s!
    assert resolve_visible_zone_ids_for_beat(beats, 2, beat_local_sec=0.05) == ["zone_street"]


def test_v4_non_sticky_face_effect_and_historical_headgears():
    """Physical appearance changes stick across beats; transient `faceEffect` & beat `heldPropSvg` reset cleanly."""
    hair_svg = '<svg viewBox="0 0 128 128"><path d="M24 68 Q64 18 104 68 Z" fill="#1A1614"/></svg>'
    scroll_svg = '<svg viewBox="0 0 128 128"><rect x="30" y="34" width="68" height="60" rx="8" fill="#FDE68A"/></svg>'
    fan_svg = '<svg viewBox="0 0 128 128"><path d="M24 90 Q64 24 104 90 Z" fill="#F97316"/></svg>'

    cast = [
        {
            "id": "char_scholar",
            "name": "Trạng Quỳnh",
            "hairStyle": "bun",
            "headgear": "conical_leaf_hat",
            "outfitStyle": "historical_tunic",
            "primaryColor": "#1E3A5F",
            "heldPropSvg": fan_svg,
            "heldPropLabel": "Quạt giấy",
        }
    ]
    beats = [
        {
            "beatId": "b1",
            "staging": [
                {
                    "characterId": "char_scholar",
                    "action": "point",
                    "pose": "shocked_sweat",
                    "heldPropSvg": scroll_svg,
                    "heldPropLabel": "Chiếu chỉ",
                    "appearanceOverride": {
                        "hairStyle": "custom_svg",
                        "customHairSvg": hair_svg,
                        "headgear": "mandarin_hat",
                        "outfitTint": "#7F1D1D",
                        "faceEffect": "sweat_drop",
                    },
                }
            ],
        },
        {
            "beatId": "b2",
            "staging": [
                {
                    "characterId": "char_scholar",
                    "action": "idle",
                    "pose": "happy",
                }
            ],
        },
    ]

    timeline = resolve_sticky_character_appearances(cast, beats)
    # Beat 1 has both physical changes AND transient sweat_drop + beat-level scroll prop
    assert timeline[0]["char_scholar"]["hairStyle"] == "custom_svg"
    assert timeline[0]["char_scholar"]["customHairSvg"] == hair_svg
    assert timeline[0]["char_scholar"]["headgear"] == "mandarin_hat"
    assert timeline[0]["char_scholar"]["outfitTint"] == "#7F1D1D"
    assert timeline[0]["char_scholar"]["faceEffect"] == "sweat_drop"
    assert timeline[0]["char_scholar"]["heldPropSvg"] == scroll_svg

    # Beat 2 MUST keep sticky physical changes (hair/headgear/outfitTint) while resetting faceEffect & heldPropSvg!
    assert timeline[1]["char_scholar"]["hairStyle"] == "custom_svg"
    assert timeline[1]["char_scholar"]["customHairSvg"] == hair_svg
    assert timeline[1]["char_scholar"]["headgear"] == "mandarin_hat"
    assert timeline[1]["char_scholar"]["outfitTint"] == "#7F1D1D"
    assert timeline[1]["char_scholar"]["faceEffect"] == "none"
    assert timeline[1]["char_scholar"]["heldPropSvg"] == fan_svg

    # Verify all 4 V4 historical headgears + V4 poses survive semantic validation & import endpoint
    v4_payload = {
        "version": "4.0",
        "title": "Hào khí Đại Việt",
        "genre": "historical_ancient",
        "bgmPack": "auto_story",
        "world": {
            "zones": [
                {
                    "id": "z_hall",
                    "name": "Triều đình",
                    "theme": "historical_hall",
                    "shellType": "enclosed_room",
                    "worldOffset": [0, 0, 0],
                    "props": [],
                }
            ]
        },
        "cast": [
            {"id": "c1", "name": "Quân lính", "headgear": "conical_soldier_hat", "outfitStyle": "armor_uniform"},
            {"id": "c2", "name": "Quan đại thần", "headgear": "mandarin_hat", "outfitStyle": "historical_tunic"},
            {"id": "c3", "name": "Nông dân", "headgear": "conical_leaf_hat", "outfitStyle": "traditional_ao_ba_ba"},
            {"id": "c4", "name": "Đức Vua", "headgear": "royal_crown", "outfitStyle": "historical_tunic"},
        ],
        "beats": [
            {
                "beatId": "beat_01",
                "beatIndex": 0,
                "zoneId": "z_hall",
                "durationSec": 2.0,
                "energy": "excited",
                "bgmMood": "explainer_bright",
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": "Bốn nhân vật lịch sử."},
                "camera": {"moveType": "dolly_in", "framing": "wide_establishing"},
                "staging": [
                    {"characterId": "c1", "pose": "proud", "localPos": [-1.0, 0, 0.2]},
                    {"characterId": "c4", "pose": "angry", "localPos": [0.9, 0, 0.2]},
                ],
            }
        ],
    }
    client = TestClient(app)
    resp = client.post(
        "/api/v1/director/v2/import-json",
        json={"raw_json_text": json.dumps(v4_payload, ensure_ascii=False), "pacing_mode": "fast_viral"},
    )
    assert resp.status_code == 200, resp.text
    sb = resp.json()["storyboard"]
    assert sb["version"] == "4.0"
    assert [c["headgear"] for c in sb["cast"]] == [
        "conical_soldier_hat",
        "mandarin_hat",
        "conical_leaf_hat",
        "royal_crown",
    ]
    assert sb["beats"][0]["staging"][0]["pose"] == "proud"
    assert sb["beats"][0]["staging"][1]["pose"] == "angry"


def test_v4_anti_cutoff_timeline_lock_and_mp4_qa_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """
    Audio-First Beat Timeline Lock + Mandatory Pre-Export MP4 QA Gate:
      1. Final beat declares artificially short `durationSec=0.7` while TTS audio is `2.3s`.
      2. Audio-First lock MUST expand final beat >= `2.3 + 0.24 + 0.75 = 3.29s` and expose `expectedVoiceEndSec`.
      3. Real FFmpeg MP4 mux passes `run_mp4_qa_gate()` (`drift <= 0.35s`, `video >= expectedVoiceEnd`, `maxVol > -35dB`).
      4. Truncated MP4 and silent MP4 both FAIL `run_mp4_qa_gate()` cleanly.
      5. `/api/v1/dashboard/videos/save-25d` returns verified `qa` report in JSON response.
    """
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg/ffprobe required for MP4 QA gate test")

    sr = 48000

    async def _fake_batch_tts(scene_texts, locked_voice, rate, tmp_dir, sample_rate=48000, num_chunks=2):
        del locked_voice, rate, tmp_dir, num_chunks
        out = []
        # Beat 0 = 1.4s voice, Beat 1 (final) = 2.3s voice (much longer than declared 0.7s!)
        durs = [1.4, 2.3]
        for idx, _ in enumerate(scene_texts):
            d = durs[idx] if idx < len(durs) else 1.5
            n = int(round(d * sample_rate))
            t = np.arange(n, dtype=np.float32) / float(sample_rate)
            # Audible voice-like formant wave (~220Hz + 440Hz)
            wave = (0.32 * np.sin(2.0 * math.pi * 220.0 * t) + 0.16 * np.sin(2.0 * math.pi * 440.0 * t)).astype(np.float32)
            out.append(wave)
        return out

    monkeypatch.setattr(director_v2, "_synthesize_batch_chunks_locked", _fake_batch_tts)

    sb_input: Dict[str, Any] = {
        "version": "4.0",
        "storyId": "qa_gate_test_story",
        "title": "Kiểm thử chống cắt cụt câu cuối",
        "genre": "historical_ancient",
        "pacingMode": "fast_viral",
        "bgmPack": "auto_story",
        "world": {
            "zones": [
                {
                    "id": "z_outdoor",
                    "name": "Cổng làng sáng sủa",
                    "theme": "village_wooden_house",
                    "shellType": "outdoor_nature",
                    "skyStyle": "day_gradient",
                    "lightingMood": "golden_daylight",
                    "worldOffset": [0, 0, 0],
                    "props": [],
                }
            ]
        },
        "cast": [{"id": "c1", "name": "Ông Đồ", "headgear": "conical_leaf_hat", "outfitStyle": "historical_tunic"}],
        "beats": [
            {
                "beatId": "beat_01",
                "beatIndex": 0,
                "zoneId": "z_outdoor",
                "durationSec": 1.0,
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": "Câu mở đầu sáng rõ ngoài trời."},
                "camera": {"moveType": "dolly_in", "framing": "wide_establishing"},
                "staging": [{"characterId": "c1", "pose": "neutral", "localPos": [0, 0, 0.2]}],
                "sfx": [{"type": "horror_violin_sting", "offsetSec": 0.1, "volume": 0.7}],
            },
            {
                "beatId": "beat_02",
                "beatIndex": 1,
                "zoneId": "z_outdoor",
                "durationSec": 0.7,  # Intentionally too short! Must auto-expand >= 2.3 + 0.24 + 0.75!
                "energy": "reflective",
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": "Và bài học lịch sử này vẫn còn nguyên giá trị đến tận hôm nay."},
                "camera": {"moveType": "dolly_in", "framing": "closeup_face"},
                "staging": [{"characterId": "c1", "pose": "happy", "localPos": [0, 0, 0.2]}],
            },
        ],
    }

    out_m4a = tmp_path / "master_v4.m4a"

    async def _run_stream():
        complete_ev = None
        async for ev in director_v2.synthesize_v2_storyboard_audio_stream(
            storyboard=sb_input,
            output_m4a_path=str(out_m4a),
            narrator_voice="vi-VN-NamMinhNeural",
            persona_id=None,
            bgm_pack="auto_story",
        ):
            if ev.get("event") == "complete":
                complete_ev = ev
        return complete_ev

    res = asyncio.run(_run_stream())
    assert res is not None, "Expected complete SSE event"
    sb_out = res["storyboard"]
    assert out_m4a.is_file() and out_m4a.stat().st_size > 2000

    # Verify Audio-First Beat Timeline Lock expanded Beat 2 cleanly beyond 2.3s + 0.24s + 0.75s
    beat2_dur = float(sb_out["beats"][1]["durationSec"])
    assert beat2_dur >= 3.25, f"Final beat was not expanded with anti-cutoff tail: {beat2_dur}s"
    expected_voice_end = float(sb_out["expectedVoiceEndSec"])
    assert sb_out["totalDurationSec"] >= expected_voice_end + 0.70

    # Mux a real MP4 matching the full mastered timeline duration
    good_mp4 = tmp_path / "good_v4.mp4"
    dur_str = f"{sb_out['totalDurationSec']:.3f}"
    mux_good = subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"color=c=#1E3A5F:s=360x640:r=30:d={dur_str}",
            "-i", str(out_m4a),
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            str(good_mp4),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert mux_good.returncode == 0, mux_good.stderr

    qa_good = run_mp4_qa_gate(good_mp4, expected_voice_end_sec=expected_voice_end)
    assert qa_good["passed"] is True, qa_good
    assert qa_good["driftSec"] <= 0.35
    assert qa_good["videoDurationSec"] >= expected_voice_end - 0.05
    assert qa_good["maxVolumeDb"] > -35.0

    # Truncated MP4 (cuts off final sentence!) MUST FAIL QA Gate
    cut_mp4 = tmp_path / "truncated.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=#1E3A5F:s=360x640:r=30:d=2.0",
            "-i", str(out_m4a),
            "-t", "2.0",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            str(cut_mp4),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    qa_cut = run_mp4_qa_gate(cut_mp4, expected_voice_end_sec=expected_voice_end)
    assert qa_cut["passed"] is False
    assert any("cắt cụt" in e or "ngắn hơn" in e for e in qa_cut["errors"])

    # Silent MP4 MUST FAIL QA Gate
    silent_mp4 = tmp_path / "silent.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"color=c=#1E3A5F:s=360x640:r=30:d={dur_str}",
            "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={dur_str}",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            str(silent_mp4),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    qa_silent = run_mp4_qa_gate(silent_mp4, expected_voice_end_sec=expected_voice_end)
    assert qa_silent["passed"] is False
    assert any("nhỏ" in e or "câm" in e for e in qa_silent["errors"])

    # Verify `/api/v1/dashboard/videos/save-25d` attaches real QA report to response
    client = TestClient(app)
    with open(good_mp4, "rb") as fh:
        up = client.post(
            "/api/v1/dashboard/videos/save-25d",
            files={"file": ("qa_gate_test_story_v4.mp4", fh, "video/mp4")},
            data={"storyId": "qa_gate_test_story", "expectedVoiceEndSec": f"{expected_voice_end:.3f}"},
        )
    assert up.status_code == 200, up.text
    saved_item = up.json()
    assert saved_item["qa"]["passed"] is True
    assert saved_item["qa"]["maxVolumeDb"] > -35.0
    # Clean up test file from dashboard library
    client.delete(f"/api/v1/dashboard/videos/{saved_item['filename']}")


def test_v4_qa_gate_rejects_hot_peak_above_broadcast_ceiling(tmp_path: Path):
    """Audit A4 regression: QA gate measures EBU R128 true peak and rejects peaks above -0.9 dBFS."""
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg/ffprobe required for true-peak QA gate test")
    import wave

    sr = 48000
    dur = 1.6
    t = np.arange(int(sr * dur), dtype=np.float32) / float(sr)

    def _write_pcm_wav(path: Path, amplitude: float) -> None:
        mono = (amplitude * np.sin(2.0 * math.pi * 440.0 * t)).astype(np.float32)
        pcm = np.repeat(
            np.clip(mono * 32767.0, -32768, 32767).astype("<i2"),
            2,
        )
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm.tobytes())

    hot_wav = tmp_path / "hot.wav"
    safe_wav = tmp_path / "safe.wav"
    _write_pcm_wav(hot_wav, 0.995)
    _write_pcm_wav(safe_wav, 0.75)

    mp4s: Dict[str, Path] = {}
    for label, wav in (("hot", hot_wav), ("safe", safe_wav)):
        mp4 = tmp_path / f"{label}.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", f"color=c=#1E3A5F:s=360x640:r=30:d={dur}",
                "-i", str(wav),
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                str(mp4),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        mp4s[label] = mp4

    qa_hot = run_mp4_qa_gate(mp4s["hot"], expected_voice_end_sec=dur - 0.1)
    assert qa_hot["passed"] is False
    assert any("vượt ngưỡng an toàn" in e for e in qa_hot["errors"]), qa_hot["errors"]
    assert qa_hot["truePeakDb"] is not None and qa_hot["truePeakDb"] > -0.9
    assert qa_hot["maxPeakLimitDb"] == -0.9
    assert qa_hot["integratedLufs"] is not None

    qa_safe = run_mp4_qa_gate(mp4s["safe"], expected_voice_end_sec=dur - 0.1)
    assert qa_safe["passed"] is True, qa_safe
    assert qa_safe["truePeakDb"] is not None and qa_safe["truePeakDb"] <= -0.9
    assert qa_safe["maxVolumeDb"] <= -0.9
    assert qa_safe["integratedLufs"] is not None

    qa_strict = run_mp4_qa_gate(mp4s["safe"], max_peak_db=-6.0)
    assert qa_strict["passed"] is False
    assert any("vượt ngưỡng an toàn" in e for e in qa_strict["errors"])

    drift_mp4 = tmp_path / "drift_100ms.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#1E3A5F:s=360x640:r=30:d=1.5",
            "-i", str(safe_wav),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            str(drift_mp4),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    qa_drift = run_mp4_qa_gate(drift_mp4)
    assert qa_drift["passed"] is False
    assert qa_drift["driftSec"] > 0.05, qa_drift
    assert any("Lệch thời lượng" in e for e in qa_drift["errors"]), qa_drift["errors"]


def test_v4_multi_mood_bgm_crossfade_and_tone_safe_sfx():
    """Shared Multi-Mood BGM switches acts smoothly (~78% bright -> ~22% reflective piano) with 1.2s crossfade & safe SFX."""
    beats_10 = [{"beatId": f"b{i}"} for i in range(10)]
    moods = resolve_beat_bgm_moods(beats_10, genre="historical_ancient", bgm_pack="auto_story")
    assert len(moods) == 10
    assert moods[:7] == ["explainer_bright"] * 7
    assert moods[-2:] == ["reflective_piano", "reflective_piano"]

    # Horror story uses horror_ambient; bgm_pack="none" disables BGM cleanly
    assert resolve_beat_bgm_moods(beats_10, genre="horror_folklore", bgm_pack="auto_story") == ["horror_ambient"] * 10
    assert resolve_beat_bgm_moods(beats_10, genre="historical_ancient", bgm_pack="none") == ["none"] * 10

    # Render a 6.0s two-act stereo BGM with 1.2s crossfade + SFX ducking + tail fade
    sr = 48000
    total_samples = 6 * sr
    spans = [(0, 3 * sr, "explainer_bright"), (3 * sr, 6 * sr, "reflective_piano")]
    sfx_pulse = np.zeros(total_samples, dtype=np.float32)
    sfx_pulse[int(1.2 * sr) : int(1.6 * sr)] = 0.45  # trigger ducking window

    bgm_l, bgm_r, meta = build_multi_mood_bgm_track(
        beat_mood_spans=spans,
        total_samples=total_samples,
        sample_rate=sr,
        crossfade_sec=1.2,
        base_db=-21.0,
        sfx_duck_db=-28.0,
        sfx_mix_mono=sfx_pulse,
        tail_fade_sec=0.72,
    )
    assert len(meta) == 2
    assert meta[0]["mood"] == "explainer_bright"
    assert meta[1]["mood"] == "reflective_piano"
    # Audible energy in both Act 1, crossfade zone (around 3.0s), and Act 2
    assert float(np.sqrt(np.mean(bgm_l[: 2 * sr] ** 2))) > 0.002
    assert float(np.sqrt(np.mean(bgm_l[int(2.6 * sr) : int(3.4 * sr)] ** 2))) > 0.002
    assert float(np.sqrt(np.mean(bgm_r[int(3.6 * sr) : int(5.0 * sr)] ** 2))) > 0.002
    # Clean fade-out at the very tail (last 30ms near zero)
    assert float(np.max(np.abs(bgm_l[-int(0.03 * sr) :]))) < 0.006

    # Tone-safe SFX filter softens horror violin in non-horror genres, preserves in horror_folklore
    safe_cue, safe_vol = sanitize_sfx_cue_for_genre("horror_violin_sting", genre="historical_ancient", volume=0.8)
    assert safe_cue != "horror_violin_sting"
    assert safe_vol <= 0.45
    hor_cue, _ = sanitize_sfx_cue_for_genre("horror_violin_sting", genre="horror_folklore", volume=0.8)
    assert hor_cue == "horror_violin_sting"

    # Per-beat energy rate modulation (`excited` faster, `reflective` slower)
    r_norm = int(resolve_beat_tts_rate("balanced", "normal").replace("%", ""))
    r_exc = int(resolve_beat_tts_rate("balanced", "excited").replace("%", ""))
    r_ref = int(resolve_beat_tts_rate("balanced", "reflective").replace("%", ""))
    assert r_exc == r_norm + 6
    assert r_ref == r_norm - 6


def test_v4_callout_bubble_no_duplicate_text():
    """Callout Bubble Dedupe: suppress bottom title pill when `svgMarkup` already contains matching `<text>`."""
    svg_with_title = (
        '<svg viewBox="0 0 128 128">'
        '<rect x="8" y="20" width="112" height="88" rx="16" fill="#FEF08A" stroke="#1A1614" stroke-width="5"/>'
        '<text x="64" y="72" text-anchor="middle" font-size="24" font-weight="bold">THUẾ 30%</text>'
        "</svg>"
    )
    svg_icon_only = (
        '<svg viewBox="0 0 128 128">'
        '<circle cx="64" cy="64" r="44" fill="#FEF08A" stroke="#1A1614" stroke-width="5"/>'
        '<path d="M44 76 L64 38 L84 76 Z" fill="#EF4444"/>'
        "</svg>"
    )

    # Matching text (even with punctuation/case variation) -> suppress duplicate bottom caption!
    assert should_render_callout_title(svg_with_title, "Thuế 30%!") is False
    assert should_render_callout_title(svg_with_title, "THUẾ 30%") is False

    # Pure icon SVG without text -> keep helpful bottom title pill!
    assert should_render_callout_title(svg_icon_only, "VẾT NỨT SÂU!") is True

    # Empty title -> never render empty pill
    assert should_render_callout_title(svg_icon_only, "") is False
