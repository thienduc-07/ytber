#!/usr/bin/env python3
"""
Deterministic Headless Chrome WebGL + WebCodecs Renderer for Phase A Demo.

Serves `frontend/dist`, opens `/preview-25d` in headless Chrome (Metal WebGL),
invokes `window.__PHASE_A_EXPORT_MP4_TO_URL__` to render all 300 frames at 1080x1920@30fps
through the real Three.js WebGL + WebCodecs H.264/AAC pipeline, saves
`artifacts/phaseA_ricks_demo/ricks_demo_10s.mp4`, runs `ffprobe`, and extracts
the 3 full-resolution stills + 10-frame contact sheet.
"""

from __future__ import annotations

import asyncio
import http.server
import json
import mimetypes
import os
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import websockets

REPO_ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = REPO_ROOT / "frontend" / "dist"
OUT_DIR = REPO_ROOT / "artifacts" / "phaseA_ricks_demo"
OUT_MP4 = OUT_DIR / "ricks_demo_10s.mp4"
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def make_handler(dist_dir: Path, out_mp4: Path):
    class SpaHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path == "/save_mp4":
                length = int(self.headers.get("Content-Length", "0"))
                data = self.rfile.read(length)
                out_mp4.parent.mkdir(parents=True, exist_ok=True)
                out_mp4.write_bytes(data)
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(b"OK")
                return
            self.send_response(404)
            self.end_headers()

        def do_GET(self):
            clean_path = self.path.split("?", 1)[0].lstrip("/")
            candidate = dist_dir / clean_path if clean_path else dist_dir / "index.html"
            if not candidate.exists() or candidate.is_dir():
                candidate = dist_dir / "index.html"

            ctype, _ = mimetypes.guess_type(str(candidate))
            if not ctype:
                if candidate.suffix == ".m4a":
                    ctype = "audio/mp4"
                else:
                    ctype = "application/octet-stream"

            body = candidate.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "credentialless")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return SpaHandler


async def cdp_call(ws, msg_id: int, method: str, params: dict | None = None):
    payload = {"id": msg_id, "method": method}
    if params:
        payload["params"] = params
    await ws.send(json.dumps(payload))
    while True:
        raw = await ws.recv()
        msg = json.loads(raw)
        if msg.get("id") == msg_id:
            if "error" in msg:
                raise RuntimeError(f"CDP error on {method}: {msg['error']}")
            return msg.get("result", {})


async def drive_chrome_render(port: int, debug_port: int) -> dict:
    # Wait for DevTools endpoint
    ws_url = None
    for _ in range(30):
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{debug_port}/json/new", method="PUT")
            with urllib.request.urlopen(req, timeout=2) as res:
                ws_url = json.loads(res.read().decode())["webSocketDebuggerUrl"]
                break
        except Exception:
            await asyncio.sleep(0.25)
    if not ws_url:
        raise RuntimeError("Could not connect to Chrome DevTools debugging port")

    async with websockets.connect(ws_url, max_size=None) as ws:
        mid = 1
        await cdp_call(ws, mid, "Page.enable")
        mid += 1
        await cdp_call(ws, mid, "Runtime.enable")
        mid += 1

        url = f"http://127.0.0.1:{port}/preview-25d"
        print(f"[Phase A Render] Navigating headless Chrome to {url} ...")
        await cdp_call(ws, mid, "Page.navigate", {"url": url})
        mid += 1

        # Wait for window.__PHASE_A_READY__ === true
        ready = False
        for _ in range(60):
            res = await cdp_call(
                ws,
                mid,
                "Runtime.evaluate",
                {"expression": "Boolean(window.__PHASE_A_READY__)", "returnByValue": True},
            )
            mid += 1
            if res.get("result", {}).get("value") is True:
                ready = True
                break
            await asyncio.sleep(0.25)

        if not ready:
            # Capture any console/runtime errors
            err_res = await cdp_call(
                ws,
                mid,
                "Runtime.evaluate",
                {"expression": "document.body.innerText", "returnByValue": True},
            )
            raise RuntimeError(f"/preview-25d did not become ready. Page text: {err_res}")

        print("[Phase A Render] Three.js 2.5D engine ready! Starting 300-frame WebCodecs H.264/AAC export...")
        t0 = time.time()
        upload_url = f"http://127.0.0.1:{port}/save_mp4"
        export_res = await cdp_call(
            ws,
            mid,
            "Runtime.evaluate",
            {
                "expression": f"window.__PHASE_A_EXPORT_MP4_TO_URL__({json.dumps(upload_url)})",
                "awaitPromise": True,
                "returnByValue": True,
            },
        )
        mid += 1

        if "exceptionDetails" in export_res:
            raise RuntimeError(f"Browser export exception: {json.dumps(export_res['exceptionDetails'], indent=2)}")

        val = export_res.get("result", {}).get("value")
        elapsed = time.time() - t0
        print(f"[Phase A Render] Export finished in {elapsed:.2f}s -> {val}")
        return val


def extract_visual_proofs(mp4_path: Path, out_dir: Path) -> None:
    print("[Phase A Render] Running ffprobe and extracting stills + 10-frame contact sheet...")

    # 1. ffprobe.json
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(mp4_path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    (out_dir / "ffprobe.json").write_text(probe.stdout, encoding="utf-8")

    # 2. Extract 3 full-resolution 1080x1920 stills at t=2.0s, t=5.0s, t=8.5s
    stills = [
        ("still_02s.png", "2.000"),
        ("still_05s.png", "5.000"),
        ("still_08s.png", "8.500"),
    ]
    for fname, ts in stills:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                ts,
                "-i",
                str(mp4_path),
                "-frames:v",
                "1",
                str(out_dir / fname),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )

    # 3. Extract 10-frame contact sheet (1 fps, 5x2 grid at 360x640 per tile -> 1800x1280)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(mp4_path),
            "-vf",
            "fps=1,scale=360:640,tile=5x2:padding=8:margin=8:color=#1a1624",
            "-frames:v",
            "1",
            str(out_dir / "contact_sheet_10s.png"),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    print(f"[Phase A Render] Extracted stills, contact_sheet_10s.png, and ffprobe.json in {out_dir}")


def main() -> None:
    if not DIST_DIR.exists():
        raise RuntimeError(f"Frontend dist missing at {DIST_DIR}. Run `npm run build` first.")
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    port = 8897
    debug_port = 9233
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), make_handler(DIST_DIR, OUT_MP4))
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    profile_dir = tempfile.mkdtemp(prefix="chrome_phaseA_")
    chrome_proc = subprocess.Popen(
        [
            CHROME_BIN,
            "--headless=new",
            "--enable-webgl",
            "--use-gl=angle",
            "--use-angle=metal",
            "--ignore-gpu-blocklist",
            "--autoplay-policy=no-user-gesture-required",
            f"--remote-debugging-port={debug_port}",
            f"--user-data-dir={profile_dir}",
            "--window-size=1280,900",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        asyncio.run(drive_chrome_render(port, debug_port))
        if not OUT_MP4.exists() or OUT_MP4.stat().st_size < 10_000:
            raise RuntimeError(f"Rendered MP4 missing or invalid at {OUT_MP4}")
        extract_visual_proofs(OUT_MP4, OUT_DIR)
    finally:
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=5)
        except Exception:
            chrome_proc.kill()
        server.shutdown()


if __name__ == "__main__":
    main()
