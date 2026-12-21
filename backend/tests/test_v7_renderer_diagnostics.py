"""
Lỗi B regression tests: renderer validates audio/dimensions before FFmpeg,
drains FFmpeg stderr without deadlock, and reports actionable errors.
"""

from __future__ import annotations

import collections
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from backend.director_v7 import renderer as rd

pytestmark = pytest.mark.skipif(not rd.shutil.which("ffmpeg") or not rd.shutil.which("ffprobe"), reason="needs ffmpeg/ffprobe")


def _write_valid_m4a(path: Path, duration_sec: float = 1.0) -> None:
    proc = subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000:duration=" + str(duration_sec),
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", str(path),
        ],
        capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0, proc.stderr


def test_probe_audio_rejects_missing_truncated_and_accepts_valid(tmp_path):
    ok, detail = rd._probe_audio_file(str(tmp_path / "missing.m4a"))
    assert ok is False and "không tồn tại" in detail

    small = tmp_path / "small.m4a"
    small.write_bytes(b"not audio")
    ok, detail = rd._probe_audio_file(str(small))
    assert ok is False and "quá nhỏ" in detail

    garbage = tmp_path / "garbage.m4a"
    garbage.write_bytes(b"\x00" * 4096)
    ok, detail = rd._probe_audio_file(str(garbage))
    assert ok is False and ("ffprobe" in detail or "audio stream" in detail)

    valid = tmp_path / "valid.m4a"
    _write_valid_m4a(valid, duration_sec=1.0)
    ok, detail = rd._probe_audio_file(str(valid))
    assert ok is True and "codec=aac" in detail and "dur=" in detail


def test_render_rejects_invalid_audio_before_spawning_ffmpeg_or_browser(tmp_path, monkeypatch):
    bad_audio = tmp_path / "broken.m4a"
    bad_audio.write_bytes(b"broken-mp4-bytes" * 100)

    def _must_not_spawn(*args, **kwargs):
        raise AssertionError("FFmpeg/Playwright must not be launched when audio validation fails")

    monkeypatch.setattr(rd.subprocess, "Popen", _must_not_spawn)
    with pytest.raises(RuntimeError) as exc_info:
        rd.render_v7_mp4(
            storyboard={"totalDurationSec": 1.0, "beats": []},
            output_mp4_path=str(tmp_path / "out.mp4"),
            audio_m4a_path=str(bad_audio),
            width=360,
            height=640,
            fps=15,
        )
    msg = str(exc_info.value)
    assert "Audio đầu vào không hợp lệ" in msg
    assert str(bad_audio) in msg
    assert not (tmp_path / "out.mp4").exists()


def test_even_dimension_normalization_guard():
    assert rd._normalize_render_dimensions(1080, 1920) == (1080, 1920, False)
    assert rd._normalize_render_dimensions(541, 961) == (540, 960, True)
    with pytest.raises(RuntimeError, match="Kích thước render không hợp lệ"):
        rd._normalize_render_dimensions(0, 1920)


def test_ffmpeg_stderr_thread_drains_large_output_and_formats_tail(tmp_path):
    script = (
        "import sys\n"
        "for i in range(1, 2001):\n"
        "    sys.stderr.write(f'ffmpeg-line-{i:04d} ' + 'x' * 80 + '\\n')\n"
        "sys.stderr.flush()\n"
        "sys.exit(3)\n"
    )
    proc = subprocess.Popen([sys.executable, "-c", script], stderr=subprocess.PIPE)
    assert proc.stderr is not None
    log_path = tmp_path / "stderr.log"
    tail = collections.deque(maxlen=240)
    th = threading.Thread(target=rd._drain_ffmpeg_stderr, args=(proc.stderr, log_path, tail), daemon=True)
    th.start()
    rc = proc.wait(timeout=20)
    th.join(timeout=10)
    assert rc == 3 and not th.is_alive()
    joined = log_path.read_text(encoding="utf-8")
    assert "ffmpeg-line-2000" in joined and "ffmpeg-line-0001" in joined
    assert len(tail) == 240
    formatted = rd._format_ffmpeg_failure(tail, n_lines=40)
    assert "40 dòng cuối ffmpeg stderr" in formatted
    assert "ffmpeg-line-2000" in formatted
    assert "ffmpeg-line-1961" in formatted
    assert "ffmpeg-line-0001" not in formatted
    assert rd._format_ffmpeg_failure(collections.deque(), n_lines=40) == "(ffmpeg stderr trống)"
