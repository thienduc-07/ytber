from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any

from backend.director_v7.pipeline import StageOutcome, V7Pipeline


class LocalMockTTS:
    name = "offline_mock_tts"

    def __init__(self) -> None:
        self.texts: list[str] = []

    async def synthesize(self, request: Any, output_path: Path) -> None:
        self.texts.append(request.text)
        _write_tone_wav(output_path, duration=0.36, frequency=520 + (len(self.texts) * 70))


def _write_tone_wav(path: Path, *, duration: float, frequency: float, amplitude: float = 0.20) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 48_000
    frames = bytearray()
    count = int(duration * sample_rate)
    for i in range(count):
        sample = int(32767 * amplitude * math.sin(2 * math.pi * frequency * i / sample_rate))
        frames.extend(struct.pack("<h", sample))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(frames)


def _base_storyboard(*, synthesize: bool) -> dict[str, Any]:
    return {
        "storyId": "phase4b-dot2-local-test",
        "title": "Kiểm thử tiếng Việt",
        "synthesizeAudio": synthesize,
        "fps": 30,
        "totalDurationSec": 2.0,
        "world": {"zones": []},
        "cast": [],
        "beats": [
            {
                "beatId": "beat-a", "durationSec": 1.0, "zoneId": "zone-a",
                "speech": {"mode": "narrator", "text": "Việt Nam giữ nguyên dấu, giá 1.250.000 đồng!"},
                "sfx": [{"type": "impact", "path": "missing-impact.wav"}],
            },
            {
                "beatId": "beat-b", "durationSec": 1.0, "zoneId": "zone-a",
                "speech": {"mode": "narrator", "text": "Cà phê sữa đá — câu chuyện tiếp tục."},
            },
        ],
        "soundscape": {
            "ambiencePath": None,
            "ambienceMood": "dramatic",
            "bgmPath": None,
            "sfxEvents": [],
        },
    }


def _schema_ok(storyboard: dict[str, Any]):
    return storyboard, [], {}


def test_synthesis_is_opt_in_and_default_keeps_offline_dry_run(tmp_path: Path) -> None:
    provider = LocalMockTTS()

    def dry_render(_ctx):
        return StageOutcome(
            payload={"renderExecuted": False},
            metadata={"videoDurationSec": 2.0, "audioDurationSec": 2.0, "audioDriftSec": 0.0},
        )

    pipeline = V7Pipeline(
        runs_dir=tmp_path / "runs", stage_handlers={"render": dry_render},
        tts_provider=provider, freshness_checker=lambda: None, schema_validator=_schema_ok,
    )
    manifest = pipeline.run(_base_storyboard(synthesize=False), run_id="dry-run-opt-out")
    stage3 = json.loads((pipeline.get_run_dir("dry-run-opt-out") / "03_voice_audio.json").read_text(encoding="utf-8"))

    assert manifest["status"] == "completed"
    assert stage3["audioAvailable"] is False
    assert stage3["source"] == "not_provided"
    assert provider.texts == []


def test_opt_in_audio_mixes_locally_and_stage6_measures_real_mp4_drift(tmp_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg, "FFmpeg is required for the local audio integration test"
    provider = LocalMockTTS()
    assets = tmp_path / "sound-assets"
    ambience = assets / "ambience.wav"
    bgm = assets / "bgm.wav"
    _write_tone_wav(ambience, duration=1.5, frequency=95, amplitude=0.015)
    _write_tone_wav(bgm, duration=1.5, frequency=180, amplitude=0.025)
    storyboard = _base_storyboard(synthesize=True)
    storyboard["soundscape"].update({"ambiencePath": str(ambience), "bgmPath": str(bgm)})

    def render_fixture(ctx):
        voice = ctx.read_stage_payload("voice_audio")
        output = ctx.run_dir / "qa-fixture.mp4"
        duration = float(voice["actualDurationSec"])
        cmd = [
            ffmpeg, "-y", "-v", "error",
            "-f", "lavfi", "-i", f"color=c=navy:s=270x480:r=30:d={duration:.3f}",
            "-i", voice["audioPath"],
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-t", f"{duration:.3f}", str(output),
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=60)
        return StageOutcome(
            payload={"outputMp4": str(output), "renderExecuted": True},
            metadata={"outputMp4": str(output)},
            artifact_path=str(output),
        )

    pipeline = V7Pipeline(
        runs_dir=tmp_path / "runs", stage_handlers={"render": render_fixture},
        tts_provider=provider, freshness_checker=lambda: None, schema_validator=_schema_ok,
    )
    manifest = pipeline.run(storyboard, run_id="opt-in-real-ffmpeg")
    run_dir = pipeline.get_run_dir("opt-in-real-ffmpeg")
    stage3_path = run_dir / "03_voice_audio.json"
    stage3 = json.loads(stage3_path.read_text(encoding="utf-8"))
    qa = json.loads((run_dir / "06_qa_report.json").read_text(encoding="utf-8"))
    actual_mp4_qa = qa["checks"]["audio_drift"]["mp4QaReport"]

    assert manifest["status"] == "completed", manifest.get("error")
    assert stage3["audioAvailable"] is True
    assert Path(stage3["audioPath"]).is_file()
    assert stage3["actualDurationSec"] > 0
    assert stage3["provider"] == "offline_mock_tts"
    assert len(stage3["provenance"]) == 2
    assert all(item["checksum"] and item["license_note"] for item in stage3["provenance"])
    assert [item["text"] for item in stage3["audioTimeline"]] == [
        "Việt Nam giữ nguyên dấu, giá 1.250.000 đồng!",
        "Cà phê sữa đá — câu chuyện tiếp tục.",
    ]
    assert any(item["code"] == "SOUNDSCAPE_SFX_MISSING" for item in stage3["soundscapeWarnings"])
    assert qa["audioDriftSec"] is not None
    assert actual_mp4_qa["driftSec"] <= 0.05
    assert qa["checks"]["audio_drift"]["source"] == "mp4_qa_gate"
