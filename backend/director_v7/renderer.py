"""
Engine V7 Deterministic Headless WebGL -> FFmpeg VideoToolbox Renderer (`backend/director_v7/renderer.py`).

Architecture:
  - Serves built `frontend/dist` via an ephemeral SPA-capable localhost HTTP server
    (or uses `V7_RENDER_BASE_URL` when pointing at a live Vite dev server).
  - Launches Playwright Headless Chromium with WebGL enabled (Apple Metal first,
    automatic SwiftShader fallback if GPU unavailable).
  - Navigates to `/render-v7?w={width}&h={height}`, injects the validated Storyboard V7
    via `window.__v7LoadStoryboard(sb)`, and deterministically steps frame-by-frame
    using `window.__v7SeekAndRender(t)` (`t = frameIdx / fps`, ZERO RAF drift).
  - Pipes lossless PNG frames directly into FFmpeg (`h264_videotoolbox` on macOS,
    `libx264` fallback), draining `stderr` to a temp log file (ZERO pipe deadlock!),
    NEVER passing `-shortest`, and runs `run_mp4_qa_gate()` before returning.
"""

from __future__ import annotations

import base64
import collections
import functools
import gc
import http.server
import inspect
import io
import json
import logging
import math
import os
import shutil
import socketserver
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Sequence, Tuple

from backend.director_v7.aspect import (
    infer_aspect_ratio_from_dimensions,
    resolve_v7_render_dimensions,
)
from backend.shared.audio_director import run_mp4_qa_gate
from backend.shared.video_export_jobs import (
    EXPORT_TMP_DIR,
    EXPORT_V7_DIR,
    ensure_export_dirs,
    standard_browser_mp4_video_args,
    verify_valid_mp4_file,
)

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"
FRONTEND_SRC_DIR = PROJECT_ROOT / "frontend" / "src"
# Strictly OUTSIDE source tree so `uvicorn --reload` NEVER restarts mid-export!
V7_RENDERS_DIR = EXPORT_V7_DIR

_H264_ENCODER_CACHE: Optional[List[str]] = None


def detect_best_h264_encoder_args(bitrate: str = "7M") -> List[str]:
    """Use Apple Silicon hardware `h264_videotoolbox` when available, else fast `libx264`."""
    global _H264_ENCODER_CACHE
    if _H264_ENCODER_CACHE is not None:
        return list(_H264_ENCODER_CACHE)
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        try:
            probe = subprocess.run(
                [ffmpeg, "-hide_banner", "-encoders"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if "h264_videotoolbox" in (probe.stdout or ""):
                # Quick smoke check that videotoolbox initializes in this session
                test = subprocess.run(
                    [
                        ffmpeg,
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        "color=c=black:s=64x64:d=0.1",
                        "-c:v",
                        "h264_videotoolbox",
                        "-b:v",
                        "1M",
                        "-f",
                        "null",
                        "-",
                    ],
                    capture_output=True,
                    timeout=8,
                )
                if test.returncode == 0:
                    _H264_ENCODER_CACHE = ["-c:v", "h264_videotoolbox", "-b:v", bitrate, "-allow_sw", "1"]
                    return list(_H264_ENCODER_CACHE)
        except Exception as probe_exc:
            logger.warning("VideoToolbox encoder probe failed; falling back to libx264: %s", probe_exc)
    _H264_ENCODER_CACHE = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
    return list(_H264_ENCODER_CACHE)


class _QuietSPAHandler(http.server.SimpleHTTPRequestHandler):
    """Serves `frontend/dist` with SPA fallback so `/render-v7` resolves to `index.html`."""

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:
        raw_path = self.path.split("?", 1)[0]
        rel = raw_path.lstrip("/")
        candidate = Path(self.directory) / rel
        if rel and candidate.is_file():
            return super().do_GET()
        self.path = "/index.html"
        return super().do_GET()


class _FastThreadingHTTPServer(http.server.ThreadingHTTPServer):
    """Avoids slow `HTTPServer.server_bind()` `socket.getfqdn('127.0.0.1')` reverse-DNS blocks on macOS."""

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host or "127.0.0.1")
        self.server_port = int(port)


def _check_frontend_dist_freshness(
    dist_dir: Path = FRONTEND_DIST_DIR,
    src_dir: Path = FRONTEND_SRC_DIR,
) -> Optional[str]:
    """Returns an actionable error when `frontend/dist` is missing or older than `frontend/src`."""
    index_path = dist_dir / "index.html"
    if not index_path.is_file():
        return (
            f"frontend/dist chưa được build ({index_path}). "
            "Hãy chạy `cd frontend && npm run build` trước khi render V7."
        )
    if not src_dir.is_dir():
        return None
    try:
        index_mtime = index_path.stat().st_mtime
    except OSError as exc:
        return f"Không đọc được mtime của {index_path}: {exc}"
    newest_mtime = index_mtime
    newest_path: Optional[Path] = None
    for src_path in src_dir.rglob("*"):
        if not src_path.is_file():
            continue
        try:
            rel_parts = src_path.relative_to(src_dir).parts
        except ValueError:
            rel_parts = src_path.parts
        # Ignore hidden files/directories (`.DS_Store`, editor swap files, VCS metadata).
        if any(part.startswith(".") for part in rel_parts):
            continue
        try:
            src_mtime = src_path.stat().st_mtime
        except OSError:
            continue
        if src_mtime > newest_mtime:
            newest_mtime = src_mtime
            newest_path = src_path
    if newest_path is not None:
        try:
            rel_src = newest_path.relative_to(PROJECT_ROOT)
        except ValueError:
            rel_src = newest_path
        return (
            "frontend/dist đã cũ hơn mã nguồn frontend/src "
            f"({index_path.name}: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(index_mtime))}, "
            f"{rel_src}: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(newest_mtime))}). "
            "Hãy chạy `cd frontend && npm run build` trước khi render V7 để tránh dùng bundle cũ."
        )
    return None


class _DistStaticServer:
    """Ephemeral localhost HTTP server serving `frontend/dist` on a free port."""

    def __init__(self, dist_dir: Path = FRONTEND_DIST_DIR):
        self.dist_dir = dist_dir
        self._httpd: Optional[socketserver.TCPServer] = None
        self._thread: Optional[threading.Thread] = None
        self.base_url: str = ""

    def __enter__(self) -> str:
        env_url = str(os.getenv("V7_RENDER_BASE_URL") or "").strip().rstrip("/")
        if env_url:
            self.base_url = env_url
            return self.base_url
        freshness_error = _check_frontend_dist_freshness(self.dist_dir)
        if freshness_error:
            raise RuntimeError(freshness_error)
        handler = functools.partial(_QuietSPAHandler, directory=str(self.dist_dir))
        socketserver.TCPServer.allow_reuse_address = True
        self._httpd = _FastThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = self._httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.base_url

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None


def _launch_webgl_browser(playwright_obj: Any, diagnostics: Optional[List[str]] = None):
    """Launches headless Chromium with WebGL; every fallback is logged and returned to the job."""
    profiles = [
        [
            "--enable-webgl",
            "--ignore-gpu-blocklist",
            "--use-gl=angle",
            "--use-angle=metal",
            "--no-sandbox",
        ],
        [
            "--enable-webgl",
            "--ignore-gpu-blocklist",
            "--use-gl=angle",
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
            "--no-sandbox",
        ],
    ]
    last_err: Optional[Exception] = None
    deadline = time.monotonic() + 24.0
    for args in profiles:
        remaining_ms = int(max(0.0, deadline - time.monotonic()) * 1000)
        if remaining_ms < 1000:
            break
        try:
            browser = playwright_obj.chromium.launch(
                headless=True,
                args=args,
                timeout=min(12_000, remaining_ms),
            )
            return browser
        except Exception as exc:
            last_err = exc
            detail = f"Chromium WebGL launch profile {args} failed: {type(exc).__name__}: {exc}"
            if diagnostics is not None:
                diagnostics.append(detail)
            logger.warning("%s", detail)

    # Fallback: if `chromium_headless_shell` is missing/broken, try full Chromium binary if installed
    full_candidates = sorted(
        Path.home().glob("Library/Caches/ms-playwright/chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"),
        reverse=True,
    )
    for exe_path in full_candidates:
        if time.monotonic() >= deadline:
            break
        if not exe_path.is_file():
            continue
        for args in profiles:
            remaining_ms = int(max(0.0, deadline - time.monotonic()) * 1000)
            if remaining_ms < 1000:
                break
            try:
                browser = playwright_obj.chromium.launch(
                    headless=True,
                    executable_path=str(exe_path),
                    args=["--headless=new", *args],
                    timeout=min(8_000, remaining_ms),
                )
                return browser
            except Exception as exc:
                last_err = exc
                detail = f"Chromium fallback {exe_path.name} profile {args} failed: {type(exc).__name__}: {exc}"
                if diagnostics is not None:
                    diagnostics.append(detail)
                logger.warning("%s", detail)

    raise RuntimeError(
        f"Không thể khởi động Playwright Headless Chromium WebGL ({last_err}). "
        "Hãy cài browser đúng venv bằng: `backend/.venv/bin/python -m playwright install chromium`"
    )


def render_v7_frames_png(
    storyboard: Dict[str, Any],
    timestamps_sec: Sequence[float],
    width: Optional[int] = None,
    height: Optional[int] = None,
    aspect_ratio: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Renders a list of deterministic timestamps via Playwright + Three.js `/render-v7`.
    Returns:
      {
        "frames": [bytes_png, ...],
        "debugStates": [dict, ...],
        "consoleErrors": [str, ...],
        "webglRenderer": str,
      }
    """
    from playwright.sync_api import sync_playwright

    w, h = resolve_v7_render_dimensions(storyboard, width, height, aspect_ratio=aspect_ratio)
    render_aspect = infer_aspect_ratio_from_dimensions(w, h)
    frames_out: List[bytes] = []
    debug_states: List[Dict[str, Any]] = []
    console_errors: List[str] = []
    webgl_info = ""

    with _DistStaticServer() as base_url:
        with sync_playwright() as p:
            browser = _launch_webgl_browser(p)
            try:
                context = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1)
                page = context.new_page()
                page.on(
                    "console",
                    lambda msg: console_errors.append(msg.text)
                    if msg.type == "error"
                    else None,
                )
                page.on("pageerror", lambda err: console_errors.append(f"PAGEERROR: {err}"))

                query = urllib.parse.urlencode({"w": w, "h": h, "aspectRatio": render_aspect})
                url = f"{base_url}/render-v7?{query}"
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_function("() => window.__v7Ready === true", timeout=20000)

                load_info = page.evaluate(
                    "(sb) => window.__v7LoadStoryboard(sb)",
                    storyboard,
                )
                webgl_info = str((load_info or {}).get("renderer") or "")
                canvas_loc = page.locator("#v7-output-canvas")

                for ts in timestamps_sec:
                    state = page.evaluate("(t) => window.__v7SeekAndRender(t)", float(ts))
                    png_bytes = canvas_loc.screenshot(type="png")
                    frames_out.append(png_bytes)
                    debug_states.append(state or {})
                context.close()
            finally:
                browser.close()

    return {
        "frames": frames_out,
        "debugStates": debug_states,
        "consoleErrors": console_errors,
        "webglRenderer": webgl_info,
    }


def _probe_audio_file(audio_path: str) -> Tuple[bool, str]:
    """Validates an audio input BEFORE launching FFmpeg so bad audio never surfaces as BrokenPipe."""
    p = Path(audio_path)
    if not p.is_file():
        return False, f"tệp không tồn tại: {p}"
    try:
        size = p.stat().st_size
    except OSError as exc:
        return False, f"không đọc được tệp: {exc}"
    if size < 1024:
        return False, f"tệp rỗng/quá nhỏ ({size} bytes)"
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return True, f"ok (không có ffprobe để kiểm tra sâu, size={size} bytes)"
    try:
        pr = subprocess.run(
            [
                ffprobe, "-v", "error", "-select_streams", "a:0",
                "-show_entries", "stream=codec_name,sample_rate,channels,duration",
                "-show_entries", "format=duration", "-of", "json", str(p),
            ],
            capture_output=True,
            text=True,
            timeout=12,
        )
        if pr.returncode != 0:
            return False, f"ffprobe lỗi (code {pr.returncode}): {(pr.stderr or '').strip()[:240]}"
        info = json.loads(pr.stdout or "{}")
        streams = info.get("streams") or []
        if not streams:
            return False, "không có audio stream trong tệp"
        st = streams[0]
        dur = float(st.get("duration") or (info.get("format") or {}).get("duration") or 0.0)
        if dur < 0.2:
            return False, f"audio stream quá ngắn ({dur:.2f}s)"
        return True, (
            f"codec={st.get('codec_name')} sr={st.get('sample_rate')} "
            f"ch={st.get('channels')} dur={dur:.2f}s size={size} bytes"
        )
    except Exception as exc:
        return False, f"ffprobe exception: {type(exc).__name__}: {exc}"


def _probe_audio_duration_sec(audio_path: str) -> float:
    """Returns ffprobe's presentation duration for the first audio stream; errors are not hidden."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("Không tìm thấy ffprobe để đồng bộ số frame video với audio.")
    result = subprocess.run(
        [
            ffprobe, "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=duration", "-show_entries", "format=duration",
            "-of", "json", audio_path,
        ],
        capture_output=True,
        text=True,
        timeout=12,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Không đo được audio duration bằng ffprobe (rc={result.returncode}): "
            f"{(result.stderr or '')[-300:]}"
        )
    info = json.loads(result.stdout or "{}")
    streams = info.get("streams") or []
    duration = float(
        (streams[0].get("duration") if streams else None)
        or (info.get("format") or {}).get("duration")
        or 0.0
    )
    if not math.isfinite(duration) or duration <= 0.0:
        raise RuntimeError(f"ffprobe trả audio duration không hợp lệ: {duration!r} s")
    return duration


def _frame_count_for_duration(duration_sec: float, fps: int) -> int:
    """Nearest whole-frame duration (half-up) bounds video/audio mismatch to 0.5 frame."""
    if not math.isfinite(duration_sec) or duration_sec <= 0 or fps <= 0:
        raise ValueError(f"Invalid duration/fps for frame count: duration={duration_sec!r}, fps={fps!r}")
    return max(1, int(math.floor(duration_sec * fps + 0.5)))


def _build_audio_timeline_filter(total_dur: float) -> str:
    """Pad/trim/align the audio timeline to the exact video duration, compensating AAC priming."""
    dur = max(0.016, float(total_dur))
    return (
        "aresample=async=1:first_pts=0,"
        f"apad=whole_dur={dur:.6f},"
        f"atrim=start=0:end={dur:.6f},"
        "asetpts=PTS-STARTPTS"
    )


def _drain_ffmpeg_stderr(pipe: Any, log_path: Path, tail: Deque[str]) -> None:
    """Background stderr reader thread: prevents pipe-buffer deadlock AND preserves diagnostics."""
    try:
        with open(log_path, "ab") as lf:
            while True:
                chunk = pipe.readline()
                if not chunk:
                    break
                text = chunk.decode("utf-8", errors="replace").rstrip()
                if text:
                    tail.append(text)
                    lf.write((text + "\n").encode("utf-8"))
                    lf.flush()
    except Exception as exc:
        logger.warning("Lỗi luồng đọc FFmpeg stderr: %s", exc)
    finally:
        try:
            pipe.close()
        except Exception:
            pass


def _format_ffmpeg_failure(ffmpeg_tail: Deque[str], n_lines: int = 40) -> str:
    lines = list(ffmpeg_tail)[-n_lines:]
    if not lines:
        return "(ffmpeg stderr trống)"
    return f"--- {len(lines)} dòng cuối ffmpeg stderr ---\n" + "\n".join(lines)


def _normalize_render_dimensions(w: int, h: int) -> Tuple[int, int, bool]:
    """libx264 + yuv420p requires strictly positive even dimensions."""
    if w <= 0 or h <= 0:
        raise RuntimeError(f"Kích thước render không hợp lệ: {w}x{h}.")
    adjusted = (w % 2 != 0) or (h % 2 != 0)
    return w - (w % 2), h - (h % 2), adjusted


def _callable_accepts_n_positional_args(fn: Callable[..., Any], count: int) -> bool:
    """True when `fn` can be called with at least `count` positional arguments (supports *args)."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    total = 0
    for p in sig.parameters.values():
        if p.kind == inspect.Parameter.VAR_POSITIONAL:
            return True
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD):
            total += 1
    return total >= count


def _build_beat_frame_spans(
    storyboard: Dict[str, Any],
    fps_val: int,
    total_frames: int,
) -> List[Tuple[int, int, str]]:
    """Maps beat metadata to [startFrame, endFrame) spans for real-time progress reporting."""
    beats = storyboard.get("beats") or []
    spans: List[Tuple[int, int, str]] = []
    cursor_sec = 0.0
    for idx, beat in enumerate(beats):
        if not isinstance(beat, dict):
            continue
        beat_id = str(beat.get("beatId") or f"beat_{idx + 1:02d}")
        sf = beat.get("startFrame")
        ef = beat.get("endFrame")
        if isinstance(sf, (int, float)) and isinstance(ef, (int, float)) and float(ef) > float(sf):
            start = int(sf)
            end = int(ef)
        else:
            start_sec = beat.get("startSec")
            end_sec = beat.get("endSec")
            if start_sec is None:
                start_sec = cursor_sec
            start_sec_f = float(start_sec)
            if end_sec is None:
                end_sec_f = start_sec_f + float(beat.get("durationSec") or 2.4)
            else:
                end_sec_f = float(end_sec)
            cursor_sec = end_sec_f
            start = int(round(start_sec_f * fps_val))
            end = int(round(end_sec_f * fps_val))
        start = max(0, min(total_frames, start))
        end = max(start, min(total_frames, end))
        if end > start:
            spans.append((start, end, beat_id))
    return spans


def _resolve_beat_id(
    spans: List[Tuple[int, int, str]],
    frame_index: int,
    cursor: int,
) -> Tuple[Optional[str], int]:
    if not spans:
        return None, cursor
    cursor = max(0, min(cursor, len(spans) - 1))
    while cursor < len(spans) - 1 and frame_index >= spans[cursor][1]:
        cursor += 1
    start, end, beat_id = spans[cursor]
    if start <= frame_index < end:
        return beat_id, cursor
    if frame_index < spans[0][0]:
        return spans[0][2], 0
    return spans[-1][2], cursor


def _terminate_ffmpeg(proc: Optional[subprocess.Popen], err_thread: Optional[threading.Thread]) -> None:
    """Guarantees no orphan ffmpeg process or dangling pipe/thread survives a failed/cancelled render."""
    if proc is not None:
        try:
            if proc.stdin is not None and not proc.stdin.closed:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
        except Exception:
            pass
        if proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=3)
                except Exception:
                    pass
    if err_thread is not None and err_thread.is_alive():
        err_thread.join(timeout=3)


def render_v7_mp4(
    storyboard: Dict[str, Any],
    output_mp4_path: str,
    audio_m4a_path: Optional[str] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    fps: Optional[int] = None,
    progress_cb: Optional[Callable[..., None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
    aspect_ratio: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Full deterministic V7 MP4 Renderer (streaming, memory-safe & transparent diagnostics):
      1. Validates audio input + even dimensions BEFORE launching FFmpeg.
      2. Opens Playwright Chromium `/render-v7`, loads Storyboard V7.
      3. Steps frame 0..total_frames-1 calling `window.__v7SeekAndRender(frame / fps)`
         and captures the lossless PNG via `canvas.toDataURL('image/png')` inside the
         same evaluate call (A5 benchmark: ~45ms/frame vs ~145ms Playwright screenshot,
         pixel-identical), writing each PNG frame straight into FFmpeg stdin then
         releasing the buffer (never accumulates frames in RAM).
      4. Drains FFmpeg stderr on a background thread; ANY BrokenPipe / non-zero exit /
         early exit raises a detailed error containing the last 40 stderr lines.
      5. Always terminates FFmpeg + browser and removes partial MP4 on failure/cancel.
      6. Reports real per-frame progress metadata (frame/totalFrames/beatId/currentFps/
         etaSec/elapsedSec/captureMode/phase) when `progress_cb` accepts a 4th dict arg;
         legacy 3-arg callbacks `(frame, total, message)` remain supported.
      7. Runs `run_mp4_qa_gate()` and returns export metadata + QA report.
    """
    from playwright.sync_api import sync_playwright

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("Không tìm thấy FFmpeg trong hệ thống.")

    w, h = resolve_v7_render_dimensions(storyboard, width, height, aspect_ratio=aspect_ratio)
    nw, nh, dims_adjusted = _normalize_render_dimensions(w, h)
    if dims_adjusted:
        logger.warning(
            "Kích thước render %dx%d là số lẻ — tự động làm tròn xuống %dx%d vì libx264/yuv420p bắt buộc chẵn.",
            w, h, nw, nh,
        )
        w, h = nw, nh
    render_aspect = infer_aspect_ratio_from_dimensions(w, h)
    fps_val = int(fps or storyboard.get("fps") or 30)
    if fps_val <= 0:
        raise RuntimeError(f"FPS render không hợp lệ: {fps_val}.")
    storyboard_duration_sec = float(storyboard.get("totalDurationSec") or 0.0)
    if storyboard_duration_sec <= 0.0:
        beats = storyboard.get("beats") or []
        storyboard_duration_sec = max(1.0, sum(float(b.get("durationSec") or 2.4) for b in beats))

    ensure_export_dirs()
    out_path = Path(output_mp4_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Validate audio BEFORE FFmpeg starts: invalid audio makes FFmpeg exit instantly and the
    # next stdin.write() would otherwise throw a cryptic `BrokenPipeError`.
    audio_ok_detail = "không truyền audio → dùng anullsrc 48kHz stereo (video không tiếng)"
    checked_audio_path: Optional[str] = None
    audio_duration_sec: Optional[float] = None
    if audio_m4a_path:
        audio_ok, audio_detail = _probe_audio_file(str(audio_m4a_path))
        if not audio_ok:
            logger.error("Audio đầu vào không hợp lệ cho render V7 (%s): %s", audio_m4a_path, audio_detail)
            raise RuntimeError(
                f"Audio đầu vào không hợp lệ cho render V7 ({audio_m4a_path}): {audio_detail}. "
                "Hãy tạo lại audio (Build Preview/TTS) trước khi xuất MP4."
            )
        checked_audio_path = str(audio_m4a_path)
        audio_ok_detail = audio_detail
        audio_duration_sec = _probe_audio_duration_sec(checked_audio_path)
    else:
        logger.warning("Render V7 không có audio đầu vào → dùng anullsrc (video sẽ không có tiếng nói/BGM).")

    timeline_duration_sec = audio_duration_sec if audio_duration_sec is not None else storyboard_duration_sec
    total_frames = _frame_count_for_duration(timeline_duration_sec, fps_val)
    total_dur = total_frames / float(fps_val)
    logger.info(
        "V7 frame alignment: storyboard=%.3fs · audio=%s · output=%d frames/%.3fs @ %dfps · aspect=%s",
        storyboard_duration_sec,
        f"{audio_duration_sec:.3f}s" if audio_duration_sec is not None else "n/a",
        total_frames,
        total_dur,
        fps_val,
        render_aspect,
    )

    # Strictly use universal browser-compatible H.264 yuv420p (`libx264` + `yuv420p` + `aac` + `+faststart`)
    encoder_args = standard_browser_mp4_video_args()
    console_errors: List[str] = []
    render_warnings: List[str] = []
    webgl_info = ""
    capture_mode = "canvas_toDataURL_png"
    beat_spans = _build_beat_frame_spans(storyboard, fps_val, total_frames)
    beat_cursor = 0
    progress_accepts_meta = _callable_accepts_n_positional_args(progress_cb, 4) if progress_cb else False
    last_beat_id: Optional[str] = None
    last_current_fps: Optional[float] = None
    capture_fps_avg = 0.0
    loop_elapsed = 0.0

    cmd: List[str] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "warning",
        "-nostats",
        "-f",
        "image2pipe",
        "-vcodec",
        "png",
        "-framerate",
        str(fps_val),
        "-i",
        "-",
    ]
    if checked_audio_path:
        cmd.extend(["-i", checked_audio_path])
    else:
        # Guarantee every exported MP4 has a valid 48kHz stereo AAC audio stream!
        cmd.extend([
            "-f", "lavfi",
            "-t", f"{max(0.5, total_dur):.3f}",
            "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
        ])

    cmd.extend(encoder_args)
    cmd.extend(["-r", str(fps_val)])
    cmd.extend(["-map", "0:v:0", "-map", "1:a:0"])
    # Align audio exactly to `total_frames / fps` so AAC encoder priming cannot cause A/V drift.
    cmd.extend(["-af", _build_audio_timeline_filter(total_dur)])
    cmd.extend(["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"])
    # NEVER pass `-shortest` so video/audio NEVER gets clipped early!
    cmd.extend(["-movflags", "+faststart", str(out_path)])

    with tempfile.NamedTemporaryFile(mode="wb", suffix=".ffmpeg.log", dir=str(EXPORT_TMP_DIR), delete=False) as err_log:
        err_log_path = Path(err_log.name)

    proc: Optional[subprocess.Popen] = None
    err_thread: Optional[threading.Thread] = None
    ffmpeg_tail: Deque[str] = collections.deque(maxlen=240)
    render_completed = False
    render_started_monotonic = time.monotonic()
    logger.info(
        "V7 render bắt đầu: %dx%d @ %dfps · %d frames (%.2fs) · audio=%s · encoder=%s · capture=%s · ffmpeg=%s",
        w, h, fps_val, total_frames, total_dur, audio_ok_detail, " ".join(encoder_args), capture_mode, ffmpeg,
    )

    def _make_progress_meta(
        frame_done: int,
        beat_id: Optional[str],
        current_fps: Optional[float],
        fps_avg: Optional[float],
        eta_sec: Optional[float],
        loop_elapsed_sec: float,
        phase: str,
    ) -> Dict[str, Any]:
        return {
            "frame": int(frame_done),
            "totalFrames": int(total_frames),
            "beatId": beat_id,
            "currentFps": None if current_fps is None else round(float(current_fps), 2),
            "renderFpsAvg": None if fps_avg is None else round(float(fps_avg), 2),
            "etaSec": None if eta_sec is None else round(float(eta_sec), 1),
            "elapsedSec": round(float(loop_elapsed_sec), 2),
            "renderElapsedSec": round(time.monotonic() - render_started_monotonic, 2),
            "captureMode": capture_mode,
            "phase": phase,
        }

    def _emit_progress(
        frame_done: int,
        msg: str,
        beat_id: Optional[str],
        current_fps: Optional[float],
        fps_avg: Optional[float],
        eta_sec: Optional[float],
        loop_elapsed_sec: float,
        phase: str,
    ) -> None:
        if not progress_cb:
            return
        meta = _make_progress_meta(
            frame_done, beat_id, current_fps, fps_avg, eta_sec, loop_elapsed_sec, phase
        )
        if progress_accepts_meta:
            progress_cb(frame_done, total_frames, msg, meta)
        else:
            progress_cb(frame_done, total_frames, msg)

    try:
        _emit_progress(0, "Đang khởi chạy Chromium/WebGL...", None, None, None, None, 0.0, "launching_browser")
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        assert proc.stdin is not None and proc.stderr is not None
        err_thread = threading.Thread(
            target=_drain_ffmpeg_stderr,
            args=(proc.stderr, err_log_path, ffmpeg_tail),
            daemon=True,
            name="v7-ffmpeg-stderr",
        )
        err_thread.start()

        try:
            with _DistStaticServer() as base_url:
                with sync_playwright() as p:
                    browser = _launch_webgl_browser(p, diagnostics=render_warnings)
                    try:
                        _emit_progress(0, "Chromium đã khởi chạy · đang tải scene/WebGL...", None, None, None, None, 0.0, "loading_scene")
                        context = browser.new_context(
                            viewport={"width": w, "height": h},
                            device_scale_factor=1,
                        )
                        page = context.new_page()
                        page.set_default_timeout(12_000)
                        page.on(
                            "console",
                            lambda msg: console_errors.append(msg.text)
                            if msg.type == "error"
                            else None,
                        )
                        page.on("pageerror", lambda err: console_errors.append(f"PAGEERROR: {err}"))

                        try:
                            query = urllib.parse.urlencode({"w": w, "h": h, "aspectRatio": render_aspect})
                            page.goto(f"{base_url}/render-v7?{query}", wait_until="domcontentloaded", timeout=15_000)
                            page.wait_for_function("() => window.__v7Ready === true", timeout=12_000)
                            load_info = page.evaluate("(sb) => window.__v7LoadStoryboard(sb)", storyboard)
                        except Exception as scene_exc:
                            page_errors = [e for e in console_errors if e.startswith("PAGEERROR:")]
                            detail = "; ".join(page_errors[-3:]) if page_errors else f"{type(scene_exc).__name__}: {scene_exc}"
                            raise RuntimeError(f"Lỗi tải scene/WebGL V7 trong phase loading_scene: {detail}") from scene_exc
                        webgl_info = str(load_info.get("renderer") or "") if isinstance(load_info, dict) else str(load_info or "")[:80]
                        if console_errors:
                            raise RuntimeError(
                                "JavaScript/WebGL console error khi khởi tạo scene: "
                                + " | ".join(console_errors[-5:])
                            )
                        _emit_progress(0, "Scene đã tải · bắt đầu render frame...", None, None, None, None, 0.0, "rendering")

                        loop_t0 = time.monotonic()
                        frame_times: Deque[float] = collections.deque(maxlen=11)
                        for fi in range(total_frames):
                            if cancel_check and cancel_check():
                                raise RuntimeError("EXPORT_CANCELLED")
                            poll_rc = proc.poll()
                            if poll_rc is not None:
                                raise RuntimeError(
                                    f"FFmpeg V7 thoát sớm (returncode={poll_rc}) trước khi ghi frame {fi + 1}/{total_frames}.\n"
                                    + _format_ffmpeg_failure(ffmpeg_tail)
                                )
                            t_sec = fi / float(fps_val)
                            try:
                                frame_ev = page.evaluate(
                                    """(t) => {
                                        const a = performance.now();
                                        const state = window.__v7SeekAndRender(t);
                                        const b = performance.now();
                                        const canvas = document.getElementById('v7-output-canvas');
                                        if (!canvas) throw new Error('Không tìm thấy #v7-output-canvas');
                                        const url = canvas.toDataURL('image/png');
                                        const c = performance.now();
                                        return { state, url, drawMs: b - a, encodeMs: c - b };
                                    }""",
                                    t_sec,
                                )
                            except Exception as page_exc:
                                raise RuntimeError(
                                    f"Playwright/WebGL lỗi tại frame {fi + 1}/{total_frames} (t={t_sec:.3f}s): "
                                    f"{type(page_exc).__name__}: {page_exc}"
                                ) from page_exc
                            if console_errors:
                                raise RuntimeError(
                                    f"JavaScript/WebGL console error tại frame {fi + 1}/{total_frames}: "
                                    + " | ".join(console_errors[-5:])
                                )
                            data_url = str((frame_ev or {}).get("url") or "")
                            if not data_url.startswith("data:image/png;base64,"):
                                raise RuntimeError(
                                    f"Frame {fi + 1}/{total_frames} (t={t_sec:.3f}s): canvas.toDataURL không trả về PNG base64 hợp lệ "
                                    f"(prefix={(data_url[:40] or '(rỗng)')!r})."
                                )
                            try:
                                png_bytes = base64.b64decode(data_url.split(",", 1)[1], validate=True)
                            except Exception as decode_exc:
                                raise RuntimeError(
                                    f"Frame {fi + 1}/{total_frames} (t={t_sec:.3f}s): không giải mã được PNG base64 từ canvas: "
                                    f"{type(decode_exc).__name__}: {decode_exc}"
                                ) from decode_exc
                            if not png_bytes or len(png_bytes) < 128:
                                raise RuntimeError(
                                    f"Frame {fi + 1}/{total_frames} rỗng/không hợp lệ ({len(png_bytes or b'')} bytes)."
                                )
                            if fi == 0:
                                if png_bytes[:8] != b"\x89PNG\r\n\x1a\n":
                                    raise RuntimeError("Frame đầu tiên từ Chromium không phải PNG hợp lệ.")
                                fw, fh = struct.unpack(">II", png_bytes[16:24])
                                if (fw, fh) != (w, h):
                                    raise RuntimeError(
                                        f"Kích thước frame PNG {fw}x{fh} không khớp cấu hình {w}x{h} — "
                                        "kiểm tra CSS canvas #v7-output-canvas để tránh FFmpeg lỗi kích thước."
                                    )
                            try:
                                proc.stdin.write(png_bytes)
                            except (BrokenPipeError, OSError) as pipe_exc:
                                rc = proc.poll()
                                if rc is None:
                                    try:
                                        rc = proc.wait(timeout=2)
                                    except Exception:
                                        rc = proc.poll()
                                raise RuntimeError(
                                    f"FFmpeg V7 đứt pipe (BrokenPipeError) tại frame {fi + 1}/{total_frames} "
                                    f"(t={t_sec:.3f}s · {len(png_bytes)} bytes PNG · ffmpeg returncode={rc}).\n"
                                    + _format_ffmpeg_failure(ffmpeg_tail)
                                ) from pipe_exc
                            del png_bytes, data_url, frame_ev
                            now_mono = time.monotonic()
                            frame_times.append(now_mono)
                            loop_elapsed = max(1e-6, now_mono - loop_t0)
                            frames_done = fi + 1
                            capture_fps_avg = frames_done / loop_elapsed
                            current_fps = capture_fps_avg
                            if len(frame_times) >= 2:
                                win_span = frame_times[-1] - frame_times[0]
                                if win_span > 1e-6:
                                    current_fps = (len(frame_times) - 1) / win_span
                            last_current_fps = current_fps
                            beat_id, beat_cursor = _resolve_beat_id(beat_spans, fi, beat_cursor)
                            last_beat_id = beat_id
                            remaining_frames = total_frames - frames_done
                            eta_sec = remaining_frames / max(1e-6, capture_fps_avg) if remaining_frames > 0 else 0.0
                            if progress_cb and (fi == 0 or frames_done % 5 == 0 or fi == total_frames - 1):
                                progress_msg = (
                                    f"Render 3D frame {frames_done}/{total_frames} · {beat_id or '—'} · "
                                    f"{current_fps:.1f} fps · ETA {eta_sec:.0f}s"
                                )
                                _emit_progress(
                                    frames_done,
                                    progress_msg,
                                    beat_id,
                                    current_fps,
                                    capture_fps_avg,
                                    eta_sec,
                                    loop_elapsed,
                                    "rendering",
                                )
                            if fi > 0 and fi % 300 == 0:
                                gc.collect()
                        context.close()
                    finally:
                        try:
                            browser.close()
                        except Exception as close_exc:
                            logger.warning("Lỗi đóng Playwright browser: %s", close_exc)
        finally:
            try:
                if proc.stdin is not None and not proc.stdin.closed:
                    proc.stdin.close()
            except (BrokenPipeError, OSError) as close_exc:
                logger.error("FFmpeg V7 đóng stdin bị đứt pipe: %s\n%s", close_exc, _format_ffmpeg_failure(ffmpeg_tail))

        _emit_progress(
            total_frames,
            f"Đang hoàn tất encode FFmpeg & đóng Chromium (frame {total_frames}/{total_frames})...",
            last_beat_id,
            last_current_fps,
            capture_fps_avg,
            0.0,
            loop_elapsed,
            "finalizing",
        )
        finalize_deadline = time.monotonic() + 90.0
        last_file_size = out_path.stat().st_size if out_path.exists() else 0
        last_file_growth = time.monotonic()
        last_finalize_heartbeat = last_file_growth
        while proc.poll() is None:
            if cancel_check and cancel_check():
                raise RuntimeError("EXPORT_CANCELLED")
            now_mono = time.monotonic()
            current_size = out_path.stat().st_size if out_path.exists() else 0
            if current_size > last_file_size:
                last_file_size = current_size
                last_file_growth = now_mono
            if current_size > 0 and now_mono - last_finalize_heartbeat >= 3.0 and now_mono - last_file_growth < 3.5:
                _emit_progress(
                    total_frames,
                    f"FFmpeg đang hoàn tất MP4 · file {current_size / (1024 * 1024):.1f} MB...",
                    last_beat_id,
                    last_current_fps,
                    capture_fps_avg,
                    None,
                    loop_elapsed,
                    "finalizing",
                )
                last_finalize_heartbeat = now_mono
            if now_mono - last_file_growth > 45.0:
                raise RuntimeError(
                    "FFmpeg finalize không ghi thêm dữ liệu trong 45s; render được xem là stalled.\n"
                    + _format_ffmpeg_failure(ffmpeg_tail)
                )
            remaining = finalize_deadline - now_mono
            if remaining <= 0:
                raise RuntimeError(
                    "FFmpeg V7 không kết thúc sau 90s chờ finalize MP4.\n"
                    + _format_ffmpeg_failure(ffmpeg_tail)
                )
            try:
                proc.wait(timeout=min(1.0, remaining))
            except subprocess.TimeoutExpired:
                continue
        ret = proc.returncode
        if ret != 0:
            raise RuntimeError(
                f"FFmpeg V7 encode thất bại (returncode={ret}).\n" + _format_ffmpeg_failure(ffmpeg_tail)
            )
        render_completed = True
    except RuntimeError as exc:
        if str(exc) != "EXPORT_CANCELLED":
            logger.error("V7 render thất bại sau %.1fs: %s", time.monotonic() - render_started_monotonic, exc)
        else:
            logger.info("V7 render đã hủy theo yêu cầu tại %.1fs.", time.monotonic() - render_started_monotonic)
        raise
    except Exception as exc:
        detail = f"Render V7 thất bại ({type(exc).__name__}): {exc}"
        if ffmpeg_tail:
            detail += "\n" + _format_ffmpeg_failure(ffmpeg_tail)
        logger.exception(detail)
        raise RuntimeError(detail) from exc
    finally:
        if err_thread is not None and err_thread.is_alive() and proc is not None and proc.poll() is None:
            _terminate_ffmpeg(proc, None)
        if not render_completed:
            _terminate_ffmpeg(proc, err_thread)
            try:
                out_path.unlink(missing_ok=True)
            except Exception:
                pass
        elif err_thread is not None:
            err_thread.join(timeout=5)
        try:
            err_log_path.unlink(missing_ok=True)
        except Exception:
            pass

    file_size_bytes = verify_valid_mp4_file(out_path)
    expected_voice_end = storyboard.get("expectedVoiceEndSec")
    _emit_progress(
        total_frames,
        f"Đang kiểm tra QA MP4 (đồng bộ thời lượng · true peak · âm lượng)...",
        last_beat_id,
        last_current_fps,
        capture_fps_avg,
        0.0,
        loop_elapsed,
        "qa",
    )
    qa_report = run_mp4_qa_gate(
        out_path,
        expected_voice_end_sec=float(expected_voice_end) if expected_voice_end else None,
    )
    total_render_elapsed = time.monotonic() - render_started_monotonic
    render_fps_avg = total_frames / max(total_render_elapsed, 1e-6)
    logger.info(
        "V7 render hoàn tất: %s · %.2f MB · %.1fs · %.2f fps (capture %.2f fps · %s) · QA=%s · webgl=%s",
        out_path.name, file_size_bytes / (1024 * 1024), total_render_elapsed,
        render_fps_avg, capture_fps_avg, capture_mode,
        qa_report.get("passed"), webgl_info or "n/a",
    )
    return {
        "outputPath": str(out_path),
        "fileSizeBytes": file_size_bytes,
        "width": w,
        "height": h,
        "fps": fps_val,
        "totalFrames": total_frames,
        "durationSec": round(total_dur, 3),
        "consoleErrors": console_errors,
        "warnings": render_warnings,
        "webglRenderer": webgl_info,
        "captureMode": capture_mode,
        "captureFpsAvg": round(capture_fps_avg, 2),
        "renderFpsAvg": round(render_fps_avg, 2),
        "renderElapsedSec": round(total_render_elapsed, 2),
        "qa": qa_report,
    }
