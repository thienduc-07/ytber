#!/usr/bin/env python3
"""
Phase B Acceptance Proof Runner (`scripts/render_phaseB_proof.py`)

1. Generates two completely contrasting 2.5D manifests via StoryArtDirector:
   - Script 1: Historical Ancient Đại Việt 1077 (Sông Như Nguyệt) — FULL 55-70s mastered audio + MP4
   - Script 2: Sci-Fi Space Black Hole Drama — contrasting cast, 3D cosmic/lab world, cyan/magenta palette
2. Drives headless Chrome (Metal WebGL + WebCodecs) on `/studio-25d`:
   - Captures contrasting full-res stills from Script 1 & Script 2 + builds side-by-side comparison PNG
   - Renders the full ~58-65s `1080x1920@30fps` H.264/AAC MP4 to `artifacts/phaseB_full_short/ricks_short_60s.mp4`
3. Extracts `contact_sheet_60s.png` (`fps=0.2` -> ~12 frames) and `ffprobe.json`.
"""

from __future__ import annotations

import asyncio
import base64
import http.server
import json
import mimetypes
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import websockets

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from backend.providers.story_art_director import StoryArtDirector
from backend.providers.audio_mastering import synthesize_and_master_story_25d_audio

DIST_DIR = REPO_ROOT / "frontend" / "dist"
OUT_DIR = REPO_ROOT / "artifacts" / "phaseB_full_short"
OUT_MP4 = OUT_DIR / "ricks_short_60s.mp4"
AUDIO_M4A = OUT_DIR / "script1_historical_60s.m4a"
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

SCRIPT_1_HISTORICAL = """Năm 1077, ba mươi vạn quân Tống ào ạt áp sát bờ bắc sông Như Nguyệt với tham vọng nuốt trọn Đại Việt.
Thái úy Lý Thường Kiệt bình tĩnh đứng trên lầu son, trải rộng tấm bản đồ phòng tuyến bên bờ nam.
Sứ giả triều Tống nổi điên gào thét giữa đại điện, đe dọa san phẳng kinh thành Thăng Long nếu không đầu hàng ngay!
Quân sư Đại Việt lo lắng nhìn dòng nước xiết, bởi lương thảo địch vẫn chất đầy bên kia bờ sông.
Lý Thường Kiệt chỉ mỉm cười, chỉ tay vào hàng nghìn cọc tre vót nhọn và chiến thuyền giấu kín sau lau sậy.
Ông cho đắp lũy đất cao ngất dọc bờ nam, biến dòng sông thành cái bẫy tử thần chặn đứng kỵ binh phương Bắc.
Giữa đêm sương mù mịt, từ trong ngôi đền cổ bên sông bỗng vang lên bài thơ thần Nam Quốc Sơn Hà hào hùng!
Quân Tống kinh hoàng rúng động, ngỡ thần linh nước Nam đang giáng cơn thịnh nộ sấm sét xuống đại doanh.
Ngay khoảnh khắc địch rối loạn, Thái úy Lý Thường Kiệt vung gươm phát lệnh tổng phản công vượt sông trong đêm!
Ngọn lửa chiến thắng bùng cháy rực trời sông Như Nguyệt, đánh tan mộng xâm lược và khắc ghi trang sử vàng ngàn đời.
Hơn chín trăm năm đã trôi qua, bản tuyên ngôn độc lập đầu tiên ấy vẫn mãi là niềm tự hào bất diệt của người Việt Nam."""

SCRIPT_2_SCIFI = """Điều gì thực sự xảy ra nếu một phi hành gia vô tình trôi qua chân trời sự kiện của lỗ đen siêu khối lượng?
Tiến sĩ Thiên văn Minh bước vào phòng thí nghiệm không gian, bật màn hình lượng tử mô phỏng trường hấp dẫn cực đại ngoài quỹ đạo.
Phi hành gia trưởng Lan kiểm tra mũ kính không gian, bàng hoàng nhìn thấy hành tinh khí khổng lồ đang bị xé toạc ngoài cửa kính tàu!
Giám đốc trạm vũ trụ nổi điên gào thét qua bộ đàm khẩn cấp, yêu cầu tắt ngay lò phản ứng trước khi cả con tàu bị nghiền nát.
Tại ranh giới tử thần này, trọng lực mạnh đến mức ngay cả những tia sáng nhanh nhất vũ trụ cũng không thể nào thoát ra ngoài.
Theo thuyết tương đối rộng, thời gian của người rơi vào lỗ đen chậm lại một cách kinh hoàng so với đồng hồ trên Trái Đất!
Chỉ một giờ lơ lửng gần hố đen có thể tương đương với hàng chục năm dài đằng đẵng trôi qua trên hành tinh xanh của chúng ta.
Tiến sĩ Minh mỉm cười chỉ tay vào lõi tinh thể năng lượng lượng tử, phát hiện xung sóng hấp dẫn giúp con tàu xoay trục thoát ly kịp thời!
Động cơ đẩy bùng sáng xanh rực rỡ giữa tinh vân tím thẫm, đưa cả phi hành đoàn vượt qua tử thần trong sự vỡ òa ngoạn mục."""


def make_handler(dist_dir: Path, out_mp4: Path, audio_m4a: Path):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path == "/save_mp4":
                length = int(self.headers.get("Content-Length", "0"))
                data = self.rfile.read(length)
                out_mp4.parent.mkdir(parents=True, exist_ok=True)
                out_mp4.write_bytes(data)
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"OK")
                return
            self.send_response(404)
            self.end_headers()

        def do_GET(self):
            clean = self.path.split("?", 1)[0]
            if clean == "/phaseb_audio.m4a":
                body = audio_m4a.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "audio/mp4")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            rel = clean.lstrip("/")
            cand = dist_dir / rel if rel else dist_dir / "index.html"
            if not cand.exists() or cand.is_dir():
                cand = dist_dir / "index.html"
            ctype, _ = mimetypes.guess_type(str(cand))
            body = cand.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "credentialless")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


async def cdp_call(ws, mid: int, method: str, params: dict | None = None):
    payload = {"id": mid, "method": method}
    if params:
        payload["params"] = params
    await ws.send(json.dumps(payload))
    while True:
        msg = json.loads(await ws.recv())
        if msg.get("id") == mid:
            if "error" in msg:
                raise RuntimeError(f"CDP error on {method}: {msg['error']}")
            return msg.get("result", {})


async def run_browser_renders(port: int, debug_port: int, manifest1: dict, manifest2: dict) -> dict:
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
        raise RuntimeError("Could not connect to Chrome DevTools")

    async with websockets.connect(ws_url, max_size=None) as ws:
        mid = 1
        await cdp_call(ws, mid, "Page.enable")
        mid += 1
        await cdp_call(ws, mid, "Runtime.enable")
        mid += 1

        url = f"http://127.0.0.1:{port}/studio-25d"
        print(f"[Phase B Proof] Opening {url} ...")
        await cdp_call(ws, mid, "Page.navigate", {"url": url})
        mid += 1

        # Wait for window.__STORY_25D_HARNESS__
        for _ in range(60):
            r = await cdp_call(
                ws,
                mid,
                "Runtime.evaluate",
                {"expression": "Boolean(window.__STORY_25D_HARNESS__)", "returnByValue": True},
            )
            mid += 1
            if r.get("result", {}).get("value") is True:
                break
            await asyncio.sleep(0.25)
        else:
            raise RuntimeError("Story25D harness never initialized")

        # 1. Load Script 2 (Sci-Fi Space) first and capture contrasting stills!
        print("[Phase B Proof] Loading Script 2 (Sci-Fi Space) & capturing contrasting stills...")
        await cdp_call(
            ws,
            mid,
            "Runtime.evaluate",
            {
                "expression": f"window.__STORY_25D_HARNESS__.loadManifest({json.dumps(manifest2)})",
                "awaitPromise": True,
                "returnByValue": True,
            },
        )
        mid += 1

        for label, scene_i in [("still_script2_scifi_a.png", 0), ("still_script2_scifi_b.png", 3)]:
            sc = manifest2["scenes"][min(scene_i, len(manifest2["scenes"]) - 1)]
            f_idx = int((sc["startFrame"] + sc["endFrame"]) // 2)
            res = await cdp_call(
                ws,
                mid,
                "Runtime.evaluate",
                {
                    "expression": f"window.__STORY_25D_HARNESS__.renderFrameToPng({f_idx})",
                    "returnByValue": True,
                },
            )
            mid += 1
            if "exceptionDetails" in res:
                raise RuntimeError(f"renderFrameToPng failed: {json.dumps(res['exceptionDetails'], indent=2)}")
            data_url = res["result"]["value"]
            raw_png = base64.b64decode(data_url.split(",", 1)[1])
            (OUT_DIR / label).write_bytes(raw_png)

        # 2. Load Script 1 (Historical Đại Việt 1077 — FULL ~60s) and capture stills + export MP4!
        print(
            f"[Phase B Proof] Loading Script 1 (Historical 1077: {manifest1['totalDurationSec']}s, {manifest1['totalFrames']} frames)..."
        )
        await cdp_call(
            ws,
            mid,
            "Runtime.evaluate",
            {
                "expression": f"window.__STORY_25D_HARNESS__.loadManifest({json.dumps(manifest1)})",
                "awaitPromise": True,
                "returnByValue": True,
            },
        )
        mid += 1

        for label, scene_i in [("still_script1_hist_a.png", 0), ("still_script1_hist_b.png", 2)]:
            sc = manifest1["scenes"][min(scene_i, len(manifest1["scenes"]) - 1)]
            f_idx = int((sc["startFrame"] + sc["endFrame"]) // 2)
            res = await cdp_call(
                ws,
                mid,
                "Runtime.evaluate",
                {
                    "expression": f"window.__STORY_25D_HARNESS__.renderFrameToPng({f_idx})",
                    "returnByValue": True,
                },
            )
            mid += 1
            if "exceptionDetails" in res:
                raise RuntimeError(f"renderFrameToPng failed: {json.dumps(res['exceptionDetails'], indent=2)}")
            data_url = res["result"]["value"]
            raw_png = base64.b64decode(data_url.split(",", 1)[1])
            (OUT_DIR / label).write_bytes(raw_png)

        print("[Phase B Proof] Exporting FULL ~60s 1080x1920@30fps H.264/AAC MP4 via Three.js + WebCodecs...")
        t0 = time.time()
        upload_url = f"http://127.0.0.1:{port}/save_mp4"
        exp = await cdp_call(
            ws,
            mid,
            "Runtime.evaluate",
            {
                "expression": f"window.__STORY_25D_HARNESS__.exportMp4ToUrl({json.dumps(upload_url)})",
                "awaitPromise": True,
                "returnByValue": True,
            },
        )
        mid += 1
        if "exceptionDetails" in exp:
            raise RuntimeError(f"Export exception: {json.dumps(exp['exceptionDetails'], indent=2)}")
        val = exp["result"]["value"]
        print(f"[Phase B Proof] Full 60s MP4 exported in {time.time() - t0:.2f}s -> {val}")
        return val


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    director = StoryArtDirector()

    print("[Phase B Proof] Planning Script 1 (Historical Đại Việt 1077) & Script 2 (Sci-Fi Black Hole)...")
    manifest1 = await director.generate_story_25d_manifest(SCRIPT_1_HISTORICAL, target_duration_sec=60.0)
    manifest2 = await director.generate_story_25d_manifest(SCRIPT_2_SCIFI, target_duration_sec=60.0)

    print(
        f"  Script 1: genre={manifest1['genre']}, palette={manifest1['stylePalette']}, "
        f"world={manifest1['worldSpec']['terrain']}/{manifest1['worldSpec']['backdrop']}, "
        f"cast={[c['name'] + '(' + c['outfitStyle'] + '/' + c['headgear'] + ')' for c in manifest1['cast']]}"
    )
    print(
        f"  Script 2: genre={manifest2['genre']}, palette={manifest2['stylePalette']}, "
        f"world={manifest2['worldSpec']['terrain']}/{manifest2['worldSpec']['backdrop']}, "
        f"cast={[c['name'] + '(' + c['outfitStyle'] + '/' + c['headgear'] + ')' for c in manifest2['cast']]}"
    )

    reuse_audio = "--reuse-audio" in sys.argv and AUDIO_M4A.exists() and (OUT_DIR / "manifest_script1_historical.json").exists()
    if reuse_audio:
        print("[Phase B Proof] Reusing already-mastered 60s Vietnamese audio & manifest...")
        manifest1 = json.loads((OUT_DIR / "manifest_script1_historical.json").read_text(encoding="utf-8"))
        audio_meta = {
            "output_path": str(AUDIO_M4A),
            "duration_seconds": manifest1["totalDurationSec"],
            "total_frames": manifest1["totalFrames"],
            "max_pause_sec": 0.18,
            "target_lufs": -14.0,
            "scenes_synthesized": len(manifest1["scenes"]),
        }
    else:
        print("[Phase B Proof] Synthesizing real Vietnamese Edge-TTS + <=0.18s trim + -14 LUFS 4-bus audio for Script 1...")
        audio_meta = await synthesize_and_master_story_25d_audio(
            manifest=manifest1,
            output_m4a_path=str(AUDIO_M4A),
            voice="vi-VN-NamMinhNeural",
            max_pause_sec=0.18,
            target_lufs=-14.0,
        )
        manifest1["audioUrl"] = "/phaseb_audio.m4a"
    print(f"  Audio mastered: {audio_meta}")

    (OUT_DIR / "manifest_script1_historical.json").write_text(
        json.dumps(manifest1, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "manifest_script2_scifi.json").write_text(
        json.dumps(manifest2, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    port = 8899
    debug_port = 9237
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", port), make_handler(DIST_DIR, OUT_MP4, AUDIO_M4A)
    )
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    profile_dir = tempfile.mkdtemp(prefix="chrome_phaseB_")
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
        export_summary = await run_browser_renders(port, debug_port, manifest1, manifest2)
    finally:
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=5)
        except Exception:
            chrome_proc.kill()
        server.shutdown()

    # Run ffprobe -> ffprobe.json
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(OUT_MP4)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    (OUT_DIR / "ffprobe.json").write_text(probe.stdout, encoding="utf-8")

    # Extract 12-frame contact sheet (`fps=0.2` -> 1 frame every 5s, 4x3 grid!)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(OUT_MP4),
            "-vf",
            "fps=0.2,scale=360:640,tile=4x3:padding=8:margin=8:color=#151120",
            "-frames:v",
            "1",
            str(OUT_DIR / "contact_sheet_60s.png"),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )

    # Create 4-panel contrasting comparison sheet: [Hist A, Hist B | SciFi A, SciFi B]
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(OUT_DIR / "still_script1_hist_a.png"),
            "-i",
            str(OUT_DIR / "still_script1_hist_b.png"),
            "-i",
            str(OUT_DIR / "still_script2_scifi_a.png"),
            "-i",
            str(OUT_DIR / "still_script2_scifi_b.png"),
            "-filter_complex",
            "[0:v]scale=450:800[v0];[1:v]scale=450:800[v1];[2:v]scale=450:800[v2];[3:v]scale=450:800[v3];[v0][v1][v2][v3]hstack=inputs=4",
            str(OUT_DIR / "contrasting_scripts_comparison.png"),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )

    # Measure final MP4 audio loudness via ffmpeg loudnorm
    lufs_res = subprocess.run(
        ["ffmpeg", "-i", str(OUT_MP4), "-af", "loudnorm=I=-14:TP=-1.0:LRA=9:print_format=json", "-f", "null", "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    import re
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", lufs_res.stderr, re.DOTALL)
    lufs_json = json.loads(m.group(0)) if m else {}

    summary = {
        "export": export_summary,
        "audio_meta": audio_meta,
        "final_mp4_loudness": lufs_json,
    }
    (OUT_DIR / "render_metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("[Phase B Proof] ALL ARTIFACTS GENERATED:", json.dumps(summary, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
