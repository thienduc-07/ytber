#!/usr/bin/env python3
"""
Phase B.5 Verification & Horror/Ghost (`slow_dread`) Proof Runner

1. Imports a realistic Free-AI-Bridge Director JSON (with markdown code fences,
   `pacingMode: "slow_dread"`, `shadow_entity` + `ghost_apparition` + `terrified_pale`,
   and TWO bespoke inline `customSvgProp` graphics: Vietnamese talisman `lá bùa` and
   cracked haunted mirror `gương nứt`) through `StoryArtDirector.import_and_repair_director_json`.
2. Synthesizes real Neural Vietnamese Edge-TTS (`vi-VN-NamMinhNeural` / `vi-VN-HoaiMyNeural`)
   at `-10%` rate with `slow_dread` tension pauses + horror drone/heartbeat/sting audio bus
   normalized to `-14 LUFS`, and ASSERTS `tts_engine_used == "edge_tts_neural"`.
3. Renders the 15–20s `1080x1920@30fps` H.264/AAC MP4 via headless Chrome Three.js + WebCodecs
   to `artifacts/phaseB5_horror_demo/horror_demo.mp4`.
4. Extracts 4 full-res stills (`still_01.png`–`still_04.png`) + `ffprobe.json`.
"""

from __future__ import annotations

import asyncio
import http.server
import json
import mimetypes
import re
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
OUT_DIR = REPO_ROOT / "artifacts" / "phaseB5_horror_demo"
OUT_MP4 = OUT_DIR / "horror_demo.mp4"
AUDIO_M4A = OUT_DIR / "horror_audio.m4a"
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# Bespoke inline SVG #1: Vietnamese Haunted Yellow Paper Talisman ("Lá Bùa")
SVG_LA_BUA = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    '<polygon points="154,36 358,36 366,464 314,442 262,474 206,446 146,468" '
    'fill="#F2C64B" stroke="#1A1614" stroke-width="12" stroke-linejoin="round"/>'
    '<rect x="176" y="64" width="160" height="360" fill="none" stroke="#B82424" stroke-width="8"/>'
    '<path d="M256,88 L256,392 M204,132 L308,132 M214,178 C242,154 270,202 298,178 '
    'M206,232 L306,232 M224,274 Q256,246 288,274 Q256,304 224,274 '
    'M210,336 L302,336 M226,368 L286,368" '
    'fill="none" stroke="#C62222" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>'
    '<circle cx="256" cy="108" r="14" fill="#C62222" stroke="#1A1614" stroke-width="5"/>'
    '<circle cx="256" cy="402" r="18" fill="none" stroke="#C62222" stroke-width="8"/>'
    '</svg>'
)

# Bespoke inline SVG #2: Haunted Cracked Antique Mirror ("Gương Nứt")
SVG_GUONG_NUT = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    '<ellipse cx="256" cy="256" rx="164" ry="214" fill="#462C26" stroke="#1A1614" stroke-width="14"/>'
    '<ellipse cx="256" cy="256" rx="136" ry="184" fill="#7CA8B8" stroke="#1A1614" stroke-width="10"/>'
    '<ellipse cx="230" cy="212" rx="68" ry="118" fill="#B8E4EE" opacity="0.55"/>'
    '<path d="M256,246 L178,128 M256,246 L348,144 M256,246 L142,272 M256,246 L372,298 '
    'M256,246 L212,418 M256,246 L304,404 M218,188 L156,196 M312,196 L362,216" '
    'fill="none" stroke="#1A1614" stroke-width="8" stroke-linecap="round"/>'
    '<circle cx="256" cy="246" r="14" fill="#1A1614"/>'
    '<circle cx="228" cy="204" r="11" fill="#FF3B4E"/>'
    '<circle cx="284" cy="204" r="11" fill="#FF3B4E"/>'
    '</svg>'
)

# Realistic Free-AI-Bridge Director JSON (wrapped in markdown ```json fences!)
HORROR_IMPORT_JSON_TEXT = "```json\n" + json.dumps(
    {
        "title": "Ngôi Nhà Hoang Cuối Làng — Lá Bùa & Gương Nứt",
        "genre": "horror_folklore",
        "eraLabel": "Đêm Khuya Rùng Rợn · Truyện Ma Dân Gian",
        "stylePalette": "horror_eerie",
        "pacingMode": "slow_dread",
        "cast": [
            {
                "id": "char_minh",
                "name": "Minh",
                "role": "protagonist",
                "entityType": "human",
                "bodyBuild": "slim",
                "skinTone": "#F2C4A0",
                "hairStyle": "messy",
                "hairColor": "#1E1A24",
                "facialHair": "none",
                "headgear": "hood",
                "outfitStyle": "casual_street",
                "primaryColor": "#2A3E48",
                "secondaryColor": "#D6CEBA",
                "accentColor": "#E68A3E",
                "heldProp": "lantern",
                "rimLightColor": "#9EF5CE",
            },
            {
                "id": "char_shadow",
                "name": "Bóng Đen Mắt Đỏ",
                "role": "antagonist",
                "entityType": "shadow_entity",
                "bodyBuild": "tall",
                "skinTone": "#181424",
                "hairStyle": "long",
                "hairColor": "#120F1C",
                "facialHair": "none",
                "headgear": "hood",
                "outfitStyle": "historical_tunic",
                "primaryColor": "#1A1628",
                "secondaryColor": "#3C2858",
                "accentColor": "#FF3B4E",
                "heldProp": "none",
                "rimLightColor": "#9EF5CE",
            },
            {
                "id": "char_ghost",
                "name": "Oan Hồn Áo Trắng",
                "role": "apparition",
                "entityType": "ghost_apparition",
                "bodyBuild": "slim",
                "skinTone": "#DFF5F0",
                "hairStyle": "long",
                "hairColor": "#1E2538",
                "facialHair": "none",
                "headgear": "none",
                "outfitStyle": "historical_tunic",
                "primaryColor": "#8ECFC6",
                "secondaryColor": "#E4FBF5",
                "accentColor": "#8CFFE2",
                "heldProp": "none",
                "rimLightColor": "#9EF5CE",
            },
        ],
        "scenes": [
            {
                "title": "Cảnh 1: Lá Bùa Rung Lên",
                "narrationText": "Đêm khuya mưa rơi tí tách, lá bùa vàng dán trên cửa gỗ mục bỗng rung lên bần bật.",
                "terrain": "wooden_hall",
                "backdrop": "dark_forest",
                "cameraMove": "dolly_in",
                "featuredCharacterId": "char_minh",
                "secondaryCharacterId": None,
                "actingCues": [
                    {"characterId": "char_minh", "pose": "worried", "triggerSec": 0.0, "leadFrames": 2},
                    {"characterId": "char_minh", "pose": "terrified_pale", "triggerSec": 1.6, "leadFrames": 2},
                ],
                "customSvgProp": SVG_LA_BUA,
                "sfxCue": {"type": "creak", "offsetSec": 0.6, "volume": 0.65},
            },
            {
                "title": "Cảnh 2: Tấm Gương Nứt",
                "narrationText": "Minh tái mặt soi đèn vào tấm gương nứt, nhưng bóng mình trong gương lại đang mỉm cười.",
                "terrain": "wooden_hall",
                "backdrop": "dark_forest",
                "cameraMove": "orbit",
                "featuredCharacterId": "char_minh",
                "secondaryCharacterId": "char_shadow",
                "actingCues": [
                    {"characterId": "char_minh", "pose": "terrified_pale", "triggerSec": 0.0, "leadFrames": 2},
                    {"characterId": "char_shadow", "pose": "smug", "triggerSec": 1.1, "leadFrames": 2},
                ],
                "customSvgProp": SVG_GUONG_NUT,
                "sfxCue": {"type": "heartbeat", "offsetSec": 0.4, "volume": 0.7},
            },
            {
                "title": "Cảnh 3: Thực Thể Bóng Đen",
                "narrationText": "Từ màn sương lạnh phía sau, một bóng đen mắt đỏ rực từ từ bước thẳng về phía cậu!",
                "terrain": "grass_hill",
                "backdrop": "dark_forest",
                "cameraMove": "dolly_in",
                "featuredCharacterId": "char_shadow",
                "secondaryCharacterId": "char_minh",
                "actingCues": [
                    {"characterId": "char_shadow", "pose": "neutral", "triggerSec": 0.0, "leadFrames": 2},
                    {"characterId": "char_shadow", "pose": "furious_purple_steam", "triggerSec": 1.0, "leadFrames": 2},
                    {"characterId": "char_minh", "pose": "terrified_pale", "triggerSec": 0.5, "leadFrames": 2},
                ],
                "sfxCue": {"type": "horror_sting", "offsetSec": 0.55, "volume": 0.78},
            },
            {
                "title": "Cảnh 4: Lời Cảnh Báo Nửa Đêm",
                "narrationText": "Đừng bao giờ quay đầu lại khi nghe tiếng thì thầm gọi tên mình lúc nửa đêm.",
                "terrain": "grass_hill",
                "backdrop": "dark_forest",
                "cameraMove": "orbit",
                "featuredCharacterId": "char_ghost",
                "secondaryCharacterId": "char_minh",
                "actingCues": [
                    {"characterId": "char_ghost", "pose": "neutral", "triggerSec": 0.0, "leadFrames": 2},
                    {"characterId": "char_ghost", "pose": "furious_purple_steam", "triggerSec": 1.4, "leadFrames": 2},
                    {"characterId": "char_minh", "pose": "terrified_pale", "triggerSec": 0.0, "leadFrames": 2},
                ],
                "sfxCue": {"type": "horror_sting", "offsetSec": 0.65, "volume": 0.72},
            },
        ],
    },
    ensure_ascii=False,
    indent=2,
) + "\n```"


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
            if clean == "/horror_audio.m4a":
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


async def render_in_headless_chrome(port: int, debug_port: int, manifest: dict) -> dict:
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
        print(f"[Phase B.5 Horror] Opening {url} ...")
        await cdp_call(ws, mid, "Page.navigate", {"url": url})
        mid += 1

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

        print("[Phase B.5 Horror] Loading imported horror manifest & rasterizing customSvgProps...")
        load_res = await cdp_call(
            ws,
            mid,
            "Runtime.evaluate",
            {
                "expression": f"window.__STORY_25D_HARNESS__.loadManifest({json.dumps(manifest)})",
                "awaitPromise": True,
                "returnByValue": True,
            },
        )
        mid += 1
        if "exceptionDetails" in load_res:
            raise RuntimeError(f"loadManifest failed: {json.dumps(load_res['exceptionDetails'], indent=2)}")

        print(f"[Phase B.5 Horror] Exporting {manifest['totalDurationSec']}s ({manifest['totalFrames']} frames) WebGL/WebCodecs MP4...")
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
        print(f"[Phase B.5 Horror] Export finished in {time.time() - t0:.2f}s -> {val}")
        return val


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    director = StoryArtDirector()

    reuse_audio = "--reuse-audio" in sys.argv and AUDIO_M4A.exists() and (OUT_DIR / "horror_manifest.json").exists() and (OUT_DIR / "horror_metrics.json").exists()
    if reuse_audio:
        print("[Phase B.5 Horror] Reusing verified Neural Edge-TTS audio & imported manifest...")
        manifest = json.loads((OUT_DIR / "horror_manifest.json").read_text(encoding="utf-8"))
        prev_metrics = json.loads((OUT_DIR / "horror_metrics.json").read_text(encoding="utf-8"))
        audio_meta = prev_metrics["audio_meta"]
    else:
        print("[Phase B.5 Horror] Importing markdown-fenced Director JSON via StoryArtDirector.import_and_repair_director_json...")
        manifest, warnings = director.import_and_repair_director_json(HORROR_IMPORT_JSON_TEXT)
        print(f"  Imported: title='{manifest['title']}', pacingMode='{manifest['pacingMode']}', scenes={len(manifest['scenes'])}, warnings={warnings}")

        print("[Phase B.5 Horror] Synthesizing Neural Vietnamese Edge-TTS (`vi-VN-NamMinhNeural`, slow_dread)...")
        audio_meta = await synthesize_and_master_story_25d_audio(
            manifest=manifest,
            output_m4a_path=str(AUDIO_M4A),
            voice="vi-VN-NamMinhNeural",
            target_lufs=-14.0,
        )
        print(f"  Audio meta: {json.dumps(audio_meta, ensure_ascii=False)}")

    if audio_meta.get("tts_engine_used") != "edge_tts_neural":
        raise RuntimeError(
            f"MANDATORY CHECK FAILED: expected tts_engine_used=='edge_tts_neural', got {audio_meta.get('tts_engine_used')}"
        )

    manifest["audioUrl"] = "/horror_audio.m4a"
    (OUT_DIR / "horror_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 3. Render in headless Chrome (Metal WebGL + WebCodecs)
    port = 8903
    debug_port = 9241
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", port), make_handler(DIST_DIR, OUT_MP4, AUDIO_M4A)
    )
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    profile_dir = tempfile.mkdtemp(prefix="chrome_phaseB5_")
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
        export_summary = await render_in_headless_chrome(port, debug_port, manifest)
    finally:
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=5)
        except Exception:
            chrome_proc.kill()
        server.shutdown()

    # 4. Run ffprobe -> ffprobe.json
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(OUT_MP4)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    (OUT_DIR / "ffprobe.json").write_text(probe.stdout, encoding="utf-8")

    # 5. Extract 4 full-resolution 1080x1920 stills (one mid-scene from each of the 4 scenes!)
    for idx, sc in enumerate(manifest["scenes"][:4]):
        ts = round(sc["startSec"] + sc["durationSec"] * 0.58, 3)
        out_still = OUT_DIR / f"still_{idx + 1:02d}.png"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{ts:.3f}", "-i", str(OUT_MP4), "-frames:v", "1", str(out_still)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )

    # Measure final MP4 loudness
    lufs_res = subprocess.run(
        ["ffmpeg", "-i", str(OUT_MP4), "-af", "loudnorm=I=-14:TP=-1.0:LRA=9:print_format=json", "-f", "null", "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", lufs_res.stderr, re.DOTALL)
    lufs_json = json.loads(m.group(0)) if m else {}

    metrics = {
        "tts_engine_used": audio_meta["tts_engine_used"],
        "voices_used": audio_meta["voices_used"],
        "audio_meta": audio_meta,
        "export": export_summary,
        "final_mp4_loudness": lufs_json,
    }
    (OUT_DIR / "horror_metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[Phase B.5 Horror] ALL ARTIFACTS GENERATED:", json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
