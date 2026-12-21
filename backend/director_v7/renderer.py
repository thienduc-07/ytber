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

import functools
import http.server
import io
import json
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from backend.shared.audio_director import run_mp4_qa_gate
from backend.shared.video_export_jobs import (
    EXPORT_TMP_DIR,
    EXPORT_V7_DIR,
    ensure_export_dirs,
    standard_browser_mp4_video_args,
    verify_valid_mp4_file,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"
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
        except Exception:
            pass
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
        if not (self.dist_dir / "index.html").is_file():
            raise RuntimeError(
                f"frontend/dist chưa được build ({self.dist_dir / 'index.html'}). "
                "Hãy chạy `cd frontend && npm run build` trước khi render V7."
            )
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


def _launch_webgl_browser(playwright_obj: Any):
    """Launches headless Chromium with WebGL enabled (Metal -> SwiftShader fallback)."""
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
    for args in profiles:
        try:
            browser = playwright_obj.chromium.launch(headless=True, args=args)
            return browser
        except Exception as exc:
            last_err = exc

    # Fallback: if `chromium_headless_shell` is missing/broken, try full Chromium binary if installed
    full_candidates = sorted(
        Path.home().glob("Library/Caches/ms-playwright/chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"),
        reverse=True,
    )
    for exe_path in full_candidates:
        if not exe_path.is_file():
            continue
        for args in profiles:
            try:
                browser = playwright_obj.chromium.launch(
                    headless=True,
                    executable_path=str(exe_path),
                    args=["--headless=new", *args],
                )
                return browser
            except Exception as exc:
                last_err = exc

    raise RuntimeError(
        f"Không thể khởi động Playwright Headless Chromium WebGL ({last_err}). "
        "Hãy cài browser đúng venv bằng: `backend/.venv/bin/python -m playwright install chromium`"
    )


def render_v7_frames_png(
    storyboard: Dict[str, Any],
    timestamps_sec: Sequence[float],
    width: Optional[int] = None,
    height: Optional[int] = None,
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

    w = int(width or storyboard.get("width") or 1080)
    h = int(height or storyboard.get("height") or 1920)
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

                url = f"{base_url}/render-v7?w={w}&h={h}"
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


def render_v7_mp4(
    storyboard: Dict[str, Any],
    output_mp4_path: str,
    audio_m4a_path: Optional[str] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    fps: Optional[int] = None,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> Dict[str, Any]:
    """
    Full deterministic V7 MP4 Renderer:
      1. Opens Playwright Chromium `/render-v7`, loads Storyboard V7.
      2. Steps frame 0..total_frames-1 calling `window.__v7SeekAndRender(frame / fps)`.
      3. Pipes PNG bytes to FFmpeg (`h264_videotoolbox` / `libx264`), draining stderr to a
         temp file (Zero Pipe Deadlock!), NEVER using `-shortest`.
      4. Runs `run_mp4_qa_gate()` and returns export metadata + QA report.
    """
    from playwright.sync_api import sync_playwright

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("Không tìm thấy FFmpeg trong hệ thống.")

    w = int(width or storyboard.get("width") or 1080)
    h = int(height or storyboard.get("height") or 1920)
    fps_val = int(fps or storyboard.get("fps") or 30)
    total_dur = float(storyboard.get("totalDurationSec") or 0.0)
    if total_dur <= 0.0:
        beats = storyboard.get("beats") or []
        total_dur = max(1.0, sum(float(b.get("durationSec") or 2.4) for b in beats))
    total_frames = max(1, int(round(total_dur * fps_val)))

    ensure_export_dirs()
    out_path = Path(output_mp4_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Strictly use universal browser-compatible H.264 yuv420p (`libx264` + `yuv420p` + `aac` + `+faststart`)
    encoder_args = standard_browser_mp4_video_args()
    console_errors: List[str] = []

    cmd: List[str] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "warning",
        "-f",
        "image2pipe",
        "-vcodec",
        "png",
        "-framerate",
        str(fps_val),
        "-i",
        "-",
    ]
    has_audio = bool(audio_m4a_path and Path(audio_m4a_path).is_file())
    if has_audio:
        cmd.extend(["-i", str(audio_m4a_path)])
    else:
        # Guarantee every exported MP4 has a valid 48kHz stereo AAC audio stream!
        cmd.extend([
            "-f", "lavfi",
            "-t", f"{max(0.5, total_dur):.3f}",
            "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
        ])

    cmd.extend(encoder_args)
    cmd.extend(["-r", str(fps_val)])
    cmd.extend(["-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"])
    # NEVER pass `-shortest` so video/audio NEVER gets clipped early!
    cmd.extend(["-movflags", "+faststart", str(out_path)])

    with tempfile.NamedTemporaryFile(mode="w+b", suffix=".ffmpeg.log", dir=str(EXPORT_TMP_DIR), delete=False) as err_log:
        err_log_path = Path(err_log.name)

    try:
        with open(err_log_path, "wb") as err_fp:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=err_fp,
            )
            assert proc.stdin is not None
            try:
                with _DistStaticServer() as base_url:
                    with sync_playwright() as p:
                        browser = _launch_webgl_browser(p)
                        try:
                            context = browser.new_context(
                                viewport={"width": w, "height": h},
                                device_scale_factor=1,
                            )
                            page = context.new_page()
                            page.on(
                                "console",
                                lambda msg: console_errors.append(msg.text)
                                if msg.type == "error"
                                else None,
                            )
                            page.on("pageerror", lambda err: console_errors.append(f"PAGEERROR: {err}"))

                            page.goto(f"{base_url}/render-v7?w={w}&h={h}", wait_until="domcontentloaded", timeout=30000)
                            page.wait_for_function("() => window.__v7Ready === true", timeout=20000)
                            page.evaluate("(sb) => window.__v7LoadStoryboard(sb)", storyboard)
                            canvas_loc = page.locator("#v7-output-canvas")

                            for fi in range(total_frames):
                                if cancel_check and cancel_check():
                                    proc.terminate()
                                    try:
                                        proc.wait(timeout=5)
                                    except subprocess.TimeoutExpired:
                                        proc.kill()
                                    out_path.unlink(missing_ok=True)
                                    raise RuntimeError("EXPORT_CANCELLED")
                                t_sec = fi / float(fps_val)
                                page.evaluate("(t) => window.__v7SeekAndRender(t)", t_sec)
                                png_bytes = canvas_loc.screenshot(type="png")
                                proc.stdin.write(png_bytes)
                                if progress_cb and (fi % 15 == 0 or fi == total_frames - 1):
                                    progress_cb(fi + 1, total_frames, f"Render 3D frame {fi + 1}/{total_frames}")
                            context.close()
                        finally:
                            browser.close()
            finally:
                try:
                    proc.stdin.close()
                except Exception:
                    pass

            ret = proc.wait(timeout=180)
            if ret != 0:
                stderr_txt = err_log_path.read_text(encoding="utf-8", errors="ignore")[-1600:]
                raise RuntimeError(f"FFmpeg V7 encode thất bại (code {ret}): {stderr_txt}")
    finally:
        try:
            err_log_path.unlink(missing_ok=True)
        except Exception:
            pass

    file_size_bytes = verify_valid_mp4_file(out_path)
    expected_voice_end = storyboard.get("expectedVoiceEndSec")
    qa_report = run_mp4_qa_gate(
        out_path,
        expected_voice_end_sec=float(expected_voice_end) if expected_voice_end else None,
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
        "qa": qa_report,
    }
