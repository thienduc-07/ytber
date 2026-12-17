"""
Engine V6 2D Legacy Deterministic Headless WebGL -> FFmpeg Browser-Standard MP4 Renderer
(`backend/providers/v6_renderer.py`).

Captures exact frames from `/render-v6` (`RickClipsEngineV2`) via Playwright Chromium,
pipes lossless PNG frames directly into FFmpeg with guaranteed browser compatibility:
  `-c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart`
writes strictly OUTSIDE source code (`EXPORT_V6_DIR`), verifies `size > 10240`, and runs QA Gate.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from backend.director_v7.renderer import _DistStaticServer, _launch_webgl_browser
from backend.shared.audio_director import run_mp4_qa_gate
from backend.shared.video_export_jobs import (
    EXPORT_TMP_DIR,
    ensure_export_dirs,
    standard_browser_mp4_video_args,
    verify_valid_mp4_file,
)


def render_v6_mp4(
    storyboard: Dict[str, Any],
    output_mp4_path: str,
    audio_m4a_path: Optional[str] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    fps: Optional[int] = None,
    watermark: Optional[Dict[str, Any]] = None,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> Dict[str, Any]:
    """
    Deterministic Headless V6 2D Legacy MP4 Renderer.
    Always produces a browser-compatible MP4 with BOTH `h264 (yuv420p)` video AND `aac` audio!
    """
    from playwright.sync_api import sync_playwright

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("Không tìm thấy FFmpeg trong hệ thống.")

    ensure_export_dirs()
    w = int(width or storyboard.get("width") or 1080)
    h = int(height or storyboard.get("height") or 1920)
    fps_val = int(fps or storyboard.get("fps") or 30)

    total_dur = float(storyboard.get("totalDurationSec") or 0.0)
    if total_dur <= 0.0:
        beats = storyboard.get("beats") or []
        total_dur = max(1.0, sum(float(b.get("durationSec") or 2.4) for b in beats))
    total_frames = max(1, int(round(total_dur * fps_val)))

    out_path = Path(output_mp4_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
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
        cmd.extend([
            "-f", "lavfi",
            "-t", f"{max(0.5, total_dur):.3f}",
            "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
        ])

    cmd.extend(standard_browser_mp4_video_args())
    cmd.extend(["-r", str(fps_val)])
    cmd.extend(["-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"])
    cmd.extend(["-movflags", "+faststart", str(out_path)])

    with tempfile.NamedTemporaryFile(mode="w+b", suffix=".v6.ffmpeg.log", dir=str(EXPORT_TMP_DIR), delete=False) as err_log:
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

                            page.goto(f"{base_url}/render-v6?w={w}&h={h}", wait_until="domcontentloaded", timeout=30000)
                            page.wait_for_function("() => window.__v6Ready === true", timeout=20000)
                            load_info = page.evaluate(
                                "([sb, wm]) => window.__v6LoadStoryboard(sb, wm)",
                                [storyboard, watermark],
                            )
                            loaded_frames = int((load_info or {}).get("totalFrames") or total_frames)
                            frames_to_render = max(total_frames, loaded_frames)
                            canvas_loc = page.locator("#v6-output-canvas")

                            for fi in range(frames_to_render):
                                if cancel_check and cancel_check():
                                    proc.terminate()
                                    try:
                                        proc.wait(timeout=5)
                                    except subprocess.TimeoutExpired:
                                        proc.kill()
                                    out_path.unlink(missing_ok=True)
                                    raise RuntimeError("EXPORT_CANCELLED")
                                page.evaluate("(f) => window.__v6RenderFrame(f)", fi)
                                png_bytes = canvas_loc.screenshot(type="png")
                                proc.stdin.write(png_bytes)
                                if progress_cb and (fi % 15 == 0 or fi == frames_to_render - 1):
                                    progress_cb(fi + 1, frames_to_render, f"Render 2D V6 frame {fi + 1}/{frames_to_render}")
                            total_frames = frames_to_render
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
                raise RuntimeError(f"FFmpeg V6 2D encode thất bại (code {ret}): {stderr_txt}")
    finally:
        try:
            err_log_path.unlink(missing_ok=True)
        except Exception:
            pass

    file_size = verify_valid_mp4_file(out_path)
    expected_voice_end = storyboard.get("expectedVoiceEndSec")
    qa_report = run_mp4_qa_gate(
        out_path,
        expected_voice_end_sec=float(expected_voice_end) if expected_voice_end else None,
    )
    return {
        "outputPath": str(out_path),
        "fileSizeBytes": file_size,
        "width": w,
        "height": h,
        "fps": fps_val,
        "totalFrames": total_frames,
        "durationSec": round(total_frames / float(fps_val), 3),
        "consoleErrors": console_errors,
        "qa": qa_report,
    }
