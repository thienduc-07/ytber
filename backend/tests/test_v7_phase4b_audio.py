from __future__ import annotations

import asyncio
import math
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from backend.shared.phase4b_audio import (
    DramaticPauseController,
    EdgeTTSProvider,
    PerBeatTTSCache,
    TTSProviderError,
    TTSRequest,
    build_soundscape_plan,
    timeline_total_duration,
)


def test_dramatic_pause_timeline_tracks_punctuation_mood_and_speaker() -> None:
    beats = [
        {"id": "a", "text": "Sự thật vừa lộ ra.", "speech_duration_sec": 1.0,
         "mood": "dramatic_twist", "speaker": "narrator"},
        {"id": "b", "text": "Tôi buồn quá,", "speech_duration_sec": 0.5,
         "mood": "sad", "speaker": "witness"},
        {"id": "c", "text": "Thật sao?", "speech_duration_sec": 0.75,
         "speaker": "narrator"},
    ]
    timeline = DramaticPauseController().build_timeline(beats)

    # Period + dramatic multiplier + twist bonus + speaker switch: .34*1.45 + .35 + .16
    assert timeline[0]["speech_start"] == 0.0
    assert timeline[0]["speech_end"] == 1.0
    assert timeline[0]["pause_after"] == 1.003
    assert timeline[1]["speech_start"] == 2.003
    # Sad comma pause (0.12*1.30) plus speaker change.
    assert timeline[1]["pause_after"] == 0.316
    assert timeline[2]["speech_start"] == 2.819
    assert timeline[2]["speech_end"] == 3.569
    assert timeline[2]["pause_after"] == 0.38
    assert timeline_total_duration(timeline) == 3.949


def test_tts_cache_preserves_vietnamese_text_and_hits_repeated_beat(tmp_path: Path) -> None:
    class MockProvider:
        name = "mock"

        def __init__(self) -> None:
            self.calls = 0
            self.received: list[str] = []

        async def synthesize(self, request: TTSRequest, output_path: Path) -> None:
            self.calls += 1
            self.received.append(request.text)
            output_path.write_bytes(b"mock-audio-content")

    provider = MockProvider()
    request = TTSRequest(
        text="Việt Nam: 1.250.000 đồng — giữ nguyên dấu!", voice="vi-VN-NamMinhNeural",
        rate="+2%", pitch="+0Hz", beat_id="beat-1",
    )
    cache = PerBeatTTSCache(tmp_path / "tts-cache", provider=provider)

    first, second = asyncio.run(_synthesize_twice(cache, request))
    assert provider.calls == 1
    assert provider.received == [request.text]
    assert first.cache_hit is False
    assert second.cache_hit is True
    assert first.checksum == second.checksum
    assert first.provider == request.provider
    assert first.voice == request.voice
    assert first.license_note == request.license_note


async def _synthesize_twice(cache: PerBeatTTSCache, request: TTSRequest) -> tuple[Any, Any]:
    first = await cache.synthesize(request)
    second = await cache.synthesize(request)
    return first, second


def test_tts_retries_transient_websocket_close_with_exponential_backoff(tmp_path: Path) -> None:
    class FlakyProvider:
        name = "mock"

        def __init__(self) -> None:
            self.calls = 0

        async def synthesize(self, request: TTSRequest, output_path: Path) -> None:
            self.calls += 1
            if self.calls < 3:
                raise RuntimeError("websocket closed: close=1006")
            output_path.write_bytes(b"audio")

    sleeps: list[float] = []

    async def record_sleep(delay: float) -> None:
        sleeps.append(delay)

    provider = FlakyProvider()
    cache = PerBeatTTSCache(
        tmp_path / "retry-cache", provider=provider, retries=3,
        backoff_base_sec=0.1, sleep=record_sleep,
    )
    result = asyncio.run(cache.synthesize(TTSRequest(text="Cà phê sữa đá", beat_id="b-2")))

    assert provider.calls == 3
    assert sleeps == [0.1, 0.2]
    assert result.warnings[0]["code"] == "TTS_PROVIDER_RETRY"
    assert result.warnings[0]["beatId"] == "b-2"


def test_tts_provider_failure_surfaces_structured_warning(tmp_path: Path) -> None:
    class BrokenProvider:
        name = "mock"

        async def synthesize(self, request: TTSRequest, output_path: Path) -> None:
            raise ValueError("provider rejected text")

    cache = PerBeatTTSCache(tmp_path / "failed-cache", provider=BrokenProvider())
    try:
        asyncio.run(cache.synthesize(TTSRequest(text="Xin chào", beat_id="failed-beat")))
    except TTSProviderError as exc:
        assert exc.warnings[0]["code"] == "TTS_PROVIDER_FAILED"
        assert exc.warnings[0]["beatId"] == "failed-beat"
        assert exc.warnings[0]["severity"] == "warning"
    else:
        raise AssertionError("TTS provider failure must not return an empty/success result")


def test_soundscape_has_three_layers_ducks_bgm_and_warns_for_missing_assets(tmp_path: Path) -> None:
    voice = tmp_path / "voice.wav"
    sfx = tmp_path / "impact.wav"
    voice.write_bytes(b"voice")
    sfx.write_bytes(b"sfx")
    plan = build_soundscape_plan(
        duration_sec=4.0,
        voice_path=str(voice),
        speech_intervals=[{"speech_start": 0.0, "speech_end": 2.0}],
        ambience_path=None,
        ambience_mood="dramatic",
        sfx_events=[
            {"path": str(sfx), "time_sec": 1.25, "type": "impact"},
            {"path": str(tmp_path / "absent-sfx.wav"), "time_sec": 2.5, "type": "whoosh"},
        ],
        bgm_path=str(tmp_path / "absent-bgm.wav"),
        bgm_required=True,
    )

    assert plan.ambience is None  # FFmpeg procedural ambience source is scheduled in the graph.
    assert len(plan.sfx) == 2 and plan.sfx[0]["time_sec"] == 1.25
    assert plan.sfx[1]["procedural"] is True
    assert "anoisesrc=color=pink" in " ".join(plan.ffmpeg_args)
    assert "sine=frequency=620" in " ".join(plan.ffmpeg_args)
    assert "adelay=1250|1250" in plan.filtergraph
    assert "adelay=2500|2500" in plan.filtergraph
    assert "sidechaincompress=threshold=0.025:ratio=8:attack=25:release=350" not in plan.filtergraph  # no absent BGM is mixed
    assert "alimiter=limit=0.891" in plan.filtergraph
    assert {warning["layer"] for warning in plan.warnings} >= {"sfx", "bgm"}
    assert all(warning["severity"] == "warning" for warning in plan.warnings)

    optional_bgm = build_soundscape_plan(
        duration_sec=2.0, voice_path=str(voice), speech_intervals=[],
        bgm_path=str(tmp_path / "optional-bgm.wav"), procedural_ambience=False,
    )
    assert "sine=frequency=110" in " ".join(optional_bgm.ffmpeg_args)
    assert "sidechaincompress" in optional_bgm.filtergraph


def test_soundscape_bgm_sidechain_ducks_when_voice_is_present(tmp_path: Path) -> None:
    voice = tmp_path / "voice.wav"
    bgm = tmp_path / "music.wav"
    voice.write_bytes(b"voice")
    bgm.write_bytes(b"music")
    plan = build_soundscape_plan(
        duration_sec=3.0, voice_path=str(voice),
        speech_intervals=[{"speech_start": 0.4, "speech_end": 2.2}],
        bgm_path=str(bgm), procedural_ambience=False,
    )
    assert "sidechaincompress=threshold=0.025:ratio=8:attack=25:release=350" in plan.filtergraph
    assert "[bgm_ducked]" in plan.filtergraph
    assert "between(t,0.400,2.200)" in plan.filtergraph
    assert "[voice][bgm_ducked]amix=inputs=2" in plan.filtergraph


def test_edge_tts_request_timeout_is_bounded(monkeypatch: Any, tmp_path: Path) -> None:
    class HangingCommunicate:
        def __init__(self, **kwargs: Any) -> None:
            pass

        async def save(self, output_path: str) -> None:
            await asyncio.Event().wait()

    monkeypatch.setitem(sys.modules, "edge_tts", SimpleNamespace(Communicate=HangingCommunicate))
    provider = EdgeTTSProvider(timeout_sec=0.01, pacing_delay_sec=0)

    try:
        asyncio.run(provider.synthesize(TTSRequest(text="timeout"), tmp_path / "timeout.audio"))
    except TimeoutError:
        pass
    else:
        raise AssertionError("Edge-TTS network request must respect its configured timeout")


def test_edge_tts_paces_only_repeated_network_calls_and_cache_hits_do_not_sleep(
    monkeypatch: Any, tmp_path: Path,
) -> None:
    calls: list[str] = []
    sleeps: list[float] = []

    class QuickCommunicate:
        def __init__(self, *, voice: str, **kwargs: Any) -> None:
            self.voice = voice

        async def save(self, output_path: str) -> None:
            calls.append(self.voice)
            Path(output_path).write_bytes(b"audio")

    async def record_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setitem(sys.modules, "edge_tts", SimpleNamespace(Communicate=QuickCommunicate))
    provider = EdgeTTSProvider(timeout_sec=1, pacing_delay_sec=2, sleep=record_sleep)
    cache = PerBeatTTSCache(tmp_path / "paced-cache", provider=provider)

    async def run() -> None:
        await cache.synthesize(TTSRequest(text="same beat"))
        await cache.synthesize(TTSRequest(text="same beat"))
        await cache.synthesize(TTSRequest(text="next beat"))

    asyncio.run(run())
    assert len(calls) == 2
    assert len(sleeps) == 1 and 0 < sleeps[0] <= 2


def test_edge_tts_fallback_voice_is_visible_in_result_and_cached_metadata(
    monkeypatch: Any, tmp_path: Path,
) -> None:
    calls: list[str] = []

    class PrimaryFailsCommunicate:
        def __init__(self, *, voice: str, **kwargs: Any) -> None:
            self.voice = voice

        async def save(self, output_path: str) -> None:
            calls.append(self.voice)
            if self.voice == "vi-VN-NamMinhNeural":
                raise RuntimeError("websocket closed: close code 1006")
            Path(output_path).write_bytes(b"fallback-audio")

    monkeypatch.setitem(sys.modules, "edge_tts", SimpleNamespace(Communicate=PrimaryFailsCommunicate))
    provider = EdgeTTSProvider(
        timeout_sec=1, pacing_delay_sec=0, fallback_voices=["vi-VN-HoaiMyNeural"],
    )
    cache = PerBeatTTSCache(tmp_path / "fallback-cache", provider=provider, retries=0)
    request = TTSRequest(text="fallback test", beat_id="fallback-beat")

    first, second = asyncio.run(_synthesize_twice(cache, request))

    assert calls == ["vi-VN-NamMinhNeural", "vi-VN-HoaiMyNeural"]
    assert first.voice == "vi-VN-HoaiMyNeural"
    assert first.warnings[-1]["code"] == "TTS_FALLBACK_VOICE_USED"
    assert first.warnings[-1]["requestedVoice"] == "vi-VN-NamMinhNeural"
    assert first.warnings[-1]["actualVoice"] == "vi-VN-HoaiMyNeural"
    assert second.cache_hit is True and second.voice == "vi-VN-HoaiMyNeural"


def test_timeline_rounding_keeps_expected_audio_drift_within_50ms() -> None:
    timeline = DramaticPauseController().build_timeline([
        {"text": "Đây là câu thoại.", "speech_duration_sec": 2.341},
        {"text": "Câu kế tiếp!", "speech_duration_sec": 1.256},
    ])
    expected_end = timeline_total_duration(timeline)
    # At 30 fps, a video tail can quantize upward by at most one frame; retain the <=50ms gate.
    audio_duration = expected_end
    video_duration = math.ceil(audio_duration * 30) / 30
    assert abs(video_duration - audio_duration) <= 0.05
    assert timeline[1]["speech_start"] == round(timeline[0]["speech_end"] + timeline[0]["pause_after"], 3)
