#!/usr/bin/env python3
"""
Phase D2 Visual Proof Runner — 10-Scene "Con Ma Nhà Họ Hứa" Cinematic Remaster

Uses the EXACT 10-scene Phase D1 manifest + mastered single-voice Neural Edge-TTS WAV
(`artifacts/phaseD1_audio/con_ma_audio_master.wav`, 10/10 `vi-VN-NamMinhNeural`,
25 word-synced real Foley cues, -14.0 LUFS, -1.80 dBTP) and renders the full 72.4s
`1080x1920@30fps` remastered MP4 through our upgraded Three.js Phase D2 engine:
  - EffectComposer + UnrealBloomPass + GLSL film grain/split-tone/vignette/chromatic burst
  - Detailed 3-story French Colonial Mansion exterior diorama (Scenes 1 & 10)
  - Enclosed 4-sided ceiling-beamed antique Saigon corridor & moonlight room (Scenes 2-8)
  - Auto-safe centered character framing & horror tone-locked acting (ZERO smiles/bubbles!)
  - Grounded props & strict Z-separation for Ghost Girl (ZERO window-bar Z-bleed!)
  - Camera-attached brass-rimmed keyhole lens mask + locked terrifying pale eye (Scene 9!)

Outputs:
  - `artifacts/phaseD2_remaster/con_ma_remaster.mp4`
  - `artifacts/phaseD2_remaster/scene_01.png` .. `scene_10.png`
  - `artifacts/phaseD2_remaster/contact_sheet_10scenes.png`
  - `artifacts/phaseD2_remaster/ffprobe.json`
"""

from __future__ import annotations

import asyncio
import base64
import http.server
import json
import mimetypes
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

DIST_DIR = REPO_ROOT / "frontend" / "dist"
PHASE_D1_DIR = REPO_ROOT / "artifacts" / "phaseD1_audio"
D1_MANIFEST_PATH = PHASE_D1_DIR / "con_ma_manifest.json"
D1_AUDIO_WAV = PHASE_D1_DIR / "con_ma_audio_master.wav"

OUT_DIR = REPO_ROOT / "artifacts" / "phaseD2_remaster"
OUT_MP4 = OUT_DIR / "con_ma_remaster.mp4"
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# Bespoke SVG #1: Wooden tray with two steaming porcelain rice bowls ("Mâm cơm 2 chén")
SVG_RICE_TRAY_FULL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    # Shadow under wooden tray
    '<ellipse cx="256" cy="404" rx="205" ry="34" fill="#131826" opacity="0.55"/>'
    # Dark mahogany antique wooden tray
    '<path d="M52,356 L92,312 L420,312 L460,356 L444,394 L68,394 Z" fill="#633A26" stroke="#1A1614" stroke-width="11" stroke-linejoin="round"/>'
    '<path d="M84,324 L428,324 L444,358 L68,358 Z" fill="#824F34" stroke="#1A1614" stroke-width="7"/>'
    # Left porcelain rice bowl (steaming hot!)
    '<path d="M126,292 Q126,350 184,350 Q242,350 242,292 Z" fill="#E6E0D2" stroke="#1A1614" stroke-width="9"/>'
    '<ellipse cx="184" cy="292" rx="58" ry="18" fill="#FFFDF6" stroke="#1A1614" stroke-width="8"/>'
    '<path d="M138,290 Q184,250 230,290 Z" fill="#F7F4EA" stroke="#1A1614" stroke-width="6"/>'
    '<path d="M144,322 Q184,334 224,322" fill="none" stroke="#2D5A88" stroke-width="6"/>'
    # Right porcelain rice bowl + wooden chopsticks
    '<path d="M270,292 Q270,350 328,350 Q386,350 386,292 Z" fill="#E6E0D2" stroke="#1A1614" stroke-width="9"/>'
    '<ellipse cx="328" cy="292" rx="58" ry="18" fill="#FFFDF6" stroke="#1A1614" stroke-width="8"/>'
    '<path d="M282,290 Q328,252 374,290 Z" fill="#F7F4EA" stroke="#1A1614" stroke-width="6"/>'
    '<path d="M288,322 Q328,334 368,322" fill="none" stroke="#2D5A88" stroke-width="6"/>'
    '<line x1="252" y1="304" x2="412" y2="274" stroke="#3D2418" stroke-width="9" stroke-linecap="round"/>'
    '<line x1="256" y1="316" x2="414" y2="294" stroke="#3D2418" stroke-width="9" stroke-linecap="round"/>'
    # Soft rising steam wisps
    '<path d="M174,242 Q158,205 182,174 M202,246 Q216,210 194,182 M320,242 Q306,204 332,172" '
    'fill="none" stroke="#DCEAF5" stroke-width="7" stroke-linecap="round" opacity="0.72"/>'
    '</svg>'
)

# Bespoke SVG #2: Empty wooden rice tray pushed back outside in the morning
SVG_RICE_TRAY_EMPTY = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    '<ellipse cx="256" cy="404" rx="205" ry="34" fill="#131826" opacity="0.55"/>'
    '<path d="M52,356 L92,312 L420,312 L460,356 L444,394 L68,394 Z" fill="#5A3422" stroke="#1A1614" stroke-width="11" stroke-linejoin="round"/>'
    '<path d="M84,324 L428,324 L444,358 L68,358 Z" fill="#784830" stroke="#1A1614" stroke-width="7"/>'
    # Empty bowls (hollow interior visible!)
    '<path d="M126,292 Q126,350 184,350 Q242,350 242,292 Z" fill="#DED8CA" stroke="#1A1614" stroke-width="9"/>'
    '<ellipse cx="184" cy="292" rx="58" ry="18" fill="#A69F92" stroke="#1A1614" stroke-width="8"/>'
    '<path d="M270,292 Q270,350 328,350 Q386,350 386,292 Z" fill="#DED8CA" stroke="#1A1614" stroke-width="9"/>'
    '<ellipse cx="328" cy="292" rx="58" ry="18" fill="#A69F92" stroke="#1A1614" stroke-width="8"/>'
    '<line x1="258" y1="322" x2="418" y2="334" stroke="#3D2418" stroke-width="8" stroke-linecap="round"/>'
    '</svg>'
)

# Bespoke SVG #3: Scene 9 Climax — Terrifying Bloodshot Pale Horror Eye bullseye-centered at (256, 256)!
SVG_PALE_EYE_REVEAL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    '<rect x="0" y="0" width="512" height="512" fill="#181C2A"/>'
    '<radialGradient id="skin" cx="50%" cy="50%" r="52%">'
    '<stop offset="0%" stop-color="#E4EAEE"/>'
    '<stop offset="56%" stop-color="#92A0B0"/>'
    '<stop offset="100%" stop-color="#1E2334"/>'
    '</radialGradient>'
    '<ellipse cx="256" cy="256" rx="236" ry="220" fill="url(#skin)"/>'
    # Heavy bruised eye socket shadows framing the eye tightly
    '<path d="M142,286 Q256,348 370,286 Q256,322 142,286 Z" fill="#2A2642" opacity="0.88"/>'
    '<path d="M146,204 Q256,162 366,204" fill="none" stroke="#1A1614" stroke-width="9" stroke-linecap="round"/>'
    # Wide bloodshot white sclera dead-center at y=256 (fits completely inside brass keyhole circle!)
    '<path d="M158,256 Q256,194 354,256 Q256,318 158,256 Z" fill="#FAF0E8" stroke="#1A1614" stroke-width="10" stroke-linejoin="round"/>'
    # Vivid crimson bloodshot veins radiating inward from corners
    '<g stroke="#C6222E" stroke-width="4" fill="none" stroke-linecap="round" opacity="0.92">'
    '<path d="M172,254 L212,248 M182,268 L216,262 M192,240 L220,244"/>'
    '<path d="M340,254 L300,248 M330,268 L296,262 M320,240 L292,244"/>'
    '</g>'
    # Unblinking eerie crimson iris + pinpoint dark pupil staring dead-on!
    '<circle cx="256" cy="256" r="38" fill="#A61C24" stroke="#1A1614" stroke-width="7"/>'
    '<circle cx="256" cy="256" r="26" fill="#E33B2E"/>'
    '<circle cx="256" cy="256" r="13" fill="#0E0A14"/>'
    # Cold moonlight specular catchlights
    '<circle cx="244" cy="244" r="6.5" fill="#FFFDF6"/>'
    '<circle cx="268" cy="266" r="3.5" fill="#FFD28A" opacity="0.9"/>'
    '</svg>'
)

# Bespoke SVG #4: Scene 9 Camera-Attached Brass-Rimmed Keyhole Mask (aperture circle centered at y=250!)
SVG_BRASS_KEYHOLE_MASK = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    # Solid dark antique iron lock-plate surrounding the wide keyhole aperture (transparent hole via evenodd!)
    '<path fill="#0C0F19" fill-rule="evenodd" d="'
    'M0,0 H512 V512 H0 Z '
    'M256,174 A76,76 0 1,0 256,326 A76,76 0 1,0 256,174 Z '
    'M222,306 L198,408 L314,408 L290,306 Z'
    '"/>'
    # Ornate hammered antique brass rim around the keyhole opening!
    '<path fill="none" stroke="#D4A048" stroke-width="14" stroke-linejoin="round" d="'
    'M222,308 A77,77 0 1,1 290,308 L315,409 L197,409 Z'
    '"/>'
    '<path fill="none" stroke="#1A1614" stroke-width="5" stroke-linejoin="round" d="'
    'M215,310 A83,83 0 1,1 297,310 L322,414 L190,414 Z'
    '"/>'
    '<path fill="none" stroke="#FFE6A4" stroke-width="4.5" stroke-linecap="round" opacity="0.82" d="'
    'M198,214 A72,72 0 0,1 312,210'
    '"/>'
    # Vintage brass escutcheon screws
    '<circle cx="256" cy="108" r="11" fill="#8C652A" stroke="#1A1614" stroke-width="4"/>'
    '<line x1="248" y1="108" x2="264" y2="108" stroke="#1A1614" stroke-width="3"/>'
    '<circle cx="256" cy="452" r="11" fill="#8C652A" stroke="#1A1614" stroke-width="4"/>'
    '<line x1="248" y1="452" x2="264" y2="452" stroke="#1A1614" stroke-width="3"/>'
    '</svg>'
)


def enrich_con_ma_manifest_for_phase_d2(base_manifest: dict) -> dict:
    """
    Preserves the EXACT 10-scene Phase D1 narration, frame boundaries, captions,
    visemes, and locked audio timings while upgrading visual scene staging to showcase
    every single Phase D2 graphic fix!
    """
    m = json.loads(json.dumps(base_manifest))
    m["storyId"] = "con_ma_nha_ho_hua_phaseD2_remaster"
    m["stylePalette"] = "horror_eerie"
    m["pacingMode"] = "slow_dread"

    # Richer horror cast DNA (warm amber rim light matching corridor sconces)
    m["cast"] = [
        {
            "id": "char_servant",
            "name": "Người Hầu Trẻ",
            "role": "protagonist",
            "entityType": "human",
            "bodyBuild": "slim",
            "skinTone": "#ECC29E",
            "hairStyle": "messy",
            "hairColor": "#1C1820",
            "facialHair": "none",
            "headgear": "none",
            "outfitStyle": "historical_tunic",
            "primaryColor": "#2C3545",
            "secondaryColor": "#D6CEBD",
            "accentColor": "#C47D3B",
            "heldProp": "lantern",
            "rimLightColor": "#FFB454",
        },
        {
            "id": "char_daughter",
            "name": "Tiểu Thư Nhà Họ Hứa",
            "role": "apparition",
            "entityType": "ghost_apparition",
            "bodyBuild": "slim",
            "skinTone": "#DCEEF2",
            "hairStyle": "long",
            "hairColor": "#141A28",
            "facialHair": "none",
            "headgear": "none",
            "outfitStyle": "historical_tunic",
            "primaryColor": "#8ECFC6",
            "secondaryColor": "#E4FBF5",
            "accentColor": "#8CFFE2",
            "heldProp": "none",
            "rimLightColor": "#7BC8FF",
        },
    ]

    scs = m["scenes"]
    assert len(scs) == 10

    # Scene 1: Grand 3-story French Colonial Mansion exterior in pouring rain + glowing attic + volumetric lamps
    scs[0]["shotType"] = "establishing_wide"
    scs[0]["featuredCharacterId"] = None
    scs[0]["secondaryCharacterId"] = None
    scs[0]["worldSpec"].update({
        "terrain": "cobblestone_street",
        "backdrop": "city_buildings",
        "stylePalette": "horror_eerie",
        "eraLabel": "Sài Gòn Xưa · Biệt Thự Nhà Họ Hứa Đêm Mưa",
        "moodSummary": "colonial_mansion exterior rain storm",
        "seed": 101,
    })
    scs[0]["cameraTargetOverride"] = [0.0, 3.85, -7.8]
    scs[0]["particles"] = [
        {"kind": "rain_streaks", "position": [0.0, 0.0, -1.5], "triggerAt": 0.0, "intensity": 1.45, "seed": 1101}
    ]

    # Scene 2: Enclosed 4-sided antique corridor, centered servant (`thinking` -> NO smile, NO thought bubbles!)
    scs[1]["shotType"] = "character_beat"
    scs[1]["cameraMove"] = "dolly_in"
    scs[1]["featuredCharacterId"] = "char_servant"
    scs[1]["secondaryCharacterId"] = None
    scs[1]["worldSpec"].update({
        "terrain": "wooden_hall",
        "backdrop": "dark_forest",
        "stylePalette": "horror_eerie",
        "moodSummary": "enclosed_corridor antique mansion",
        "seed": 202,
    })
    scs[1]["actingCues"] = [
        {"characterId": "char_servant", "pose": "thinking", "triggerSec": 0.0, "leadFrames": 2},
        {"characterId": "char_servant", "pose": "worried", "triggerSec": 2.2, "leadFrames": 2},
    ]
    scs[1]["propSpec"] = None
    scs[1]["customSvgProp"] = None

    # Scene 3: Dark wooden corridor action sequence — heavy door creaking / wisps & sconce light
    scs[2]["shotType"] = "action_sequence"
    scs[2]["featuredCharacterId"] = None
    scs[2]["secondaryCharacterId"] = None
    scs[2]["worldSpec"].update({
        "terrain": "wooden_hall",
        "backdrop": "dark_forest",
        "stylePalette": "horror_eerie",
        "moodSummary": "enclosed_corridor midnight footsteps",
        "seed": 303,
    })
    scs[2]["actionActors"] = [
        {
            "id": "corridor_door",
            "prefab": "wooden_door_frame",
            "startPos": [0.0, 0.0, -2.4],
            "endPos": [0.0, 0.0, -2.4],
            "scale": 1.15,
            "eventType": "hinge_open",
            "eventAt": 0.35,
            "colorTint": "#5E3724",
        }
    ]
    scs[2]["particles"] = [
        {"kind": "ghost_wisps", "attachToActorId": "corridor_door", "triggerAt": 0.25, "intensity": 1.1, "seed": 1303}
    ]

    # Scene 4: Macro insert — steaming wooden rice tray sliding smoothly across floorboards (grounded on floor!)
    scs[3]["shotType"] = "macro_insert"
    scs[3]["featuredCharacterId"] = None
    scs[3]["secondaryCharacterId"] = None
    scs[3]["worldSpec"].update({
        "terrain": "wooden_hall",
        "backdrop": "dark_forest",
        "stylePalette": "horror_eerie",
        "moodSummary": "enclosed_corridor rice tray slide",
        "seed": 404,
    })
    scs[3]["actionActors"] = [
        {
            "id": "rice_tray_in",
            "prefab": "custom_svg_actor",
            "startPos": [0.0, 0.02, 0.8],
            "endPos": [0.0, 0.02, -1.3],
            "scale": 1.15,
            "speedCurve": "ease_out",
            "eventType": "none",
            "customSvg": SVG_RICE_TRAY_FULL,
        }
    ]

    # Scene 5: Ghost Girl in enclosed moonlight attic room — ZERO window-bar Z-bleed!
    scs[4]["shotType"] = "character_beat"
    scs[4]["cameraMove"] = "orbit"
    scs[4]["featuredCharacterId"] = "char_daughter"
    scs[4]["secondaryCharacterId"] = None
    scs[4]["worldSpec"].update({
        "terrain": "wooden_hall",
        "backdrop": "dark_forest",
        "stylePalette": "horror_eerie",
        "moodSummary": "enclosed_moonlight_room ghost crying",
        "seed": 505,
    })
    scs[4]["actingCues"] = [
        {"characterId": "char_daughter", "pose": "worried", "triggerSec": 0.0, "leadFrames": 2},
        {"characterId": "char_daughter", "pose": "terrified_pale", "triggerSec": 2.4, "leadFrames": 2},
    ]
    scs[4]["propSpec"] = None
    scs[4]["particles"] = [
        {"kind": "ghost_wisps", "position": [-0.15, 0.8, 0.8], "triggerAt": 0.0, "intensity": 1.0, "seed": 1505}
    ]

    # Scene 6: Macro insert — empty rice tray & clean bowls outside locked door!
    scs[5]["shotType"] = "macro_insert"
    scs[5]["featuredCharacterId"] = None
    scs[5]["secondaryCharacterId"] = None
    scs[5]["worldSpec"].update({
        "terrain": "wooden_hall",
        "backdrop": "dark_forest",
        "stylePalette": "horror_eerie",
        "moodSummary": "enclosed_corridor empty rice tray",
        "seed": 606,
    })
    scs[5]["actionActors"] = [
        {
            "id": "rice_tray_out",
            "prefab": "custom_svg_actor",
            "startPos": [0.0, 0.02, -1.1],
            "endPos": [0.0, 0.02, 0.45],
            "scale": 1.15,
            "speedCurve": "ease_out",
            "eventType": "none",
            "customSvg": SVG_RICE_TRAY_EMPTY,
        }
    ]

    # Scene 7: Midnight storm rattling locked door (action sequence + rain)
    scs[6]["shotType"] = "action_sequence"
    scs[6]["featuredCharacterId"] = None
    scs[6]["secondaryCharacterId"] = None
    scs[6]["worldSpec"].update({
        "terrain": "wooden_hall",
        "backdrop": "dark_forest",
        "stylePalette": "horror_eerie",
        "moodSummary": "enclosed_corridor locked door rattle",
        "seed": 707,
    })
    scs[6]["actionActors"] = [
        {
            "id": "locked_door_7",
            "prefab": "wooden_door_frame",
            "startPos": [0.0, 0.0, -2.0],
            "endPos": [0.0, 0.0, -2.0],
            "scale": 1.18,
            "eventType": "impact_jolt",
            "eventAt": 0.42,
            "shakeIntensity": 0.12,
            "shakeDecay": 5.5,
            "colorTint": "#4D2C1E",
        }
    ]
    scs[6]["particles"] = [
        {"kind": "ghost_wisps", "position": [0.0, 1.0, -1.5], "triggerAt": 0.1, "intensity": 0.9, "seed": 1707}
    ]

    # Scene 8: Centered terrified servant leaning toward keyhole (NO smile, NO floating props, NO thought bubbles!)
    scs[7]["shotType"] = "character_beat"
    scs[7]["cameraMove"] = "dolly_in"
    scs[7]["featuredCharacterId"] = "char_servant"
    scs[7]["secondaryCharacterId"] = None
    scs[7]["worldSpec"].update({
        "terrain": "wooden_hall",
        "backdrop": "dark_forest",
        "stylePalette": "horror_eerie",
        "moodSummary": "enclosed_corridor keyhole suspense",
        "seed": 808,
    })
    scs[7]["actingCues"] = [
        {"characterId": "char_servant", "pose": "worried", "triggerSec": 0.0, "leadFrames": 2},
        {"characterId": "char_servant", "pose": "terrified_pale", "triggerSec": 2.0, "leadFrames": 2},
    ]
    scs[7]["propSpec"] = None
    scs[7]["customSvgProp"] = None

    # Scene 9: CLIMAX MACRO INSERT — Brass-rimmed keyhole lens mask framing terrifying bloodshot pale eye dead center!
    scs[8]["shotType"] = "macro_insert"
    scs[8]["featuredCharacterId"] = None
    scs[8]["secondaryCharacterId"] = None
    scs[8]["worldSpec"].update({
        "terrain": "wooden_hall",
        "backdrop": "dark_forest",
        "stylePalette": "horror_eerie",
        "moodSummary": "enclosed_corridor keyhole eye climax",
        "seed": 909,
    })
    scs[8]["actionActors"] = [
        {
            "id": "pale_eye_reveal",
            "prefab": "custom_svg_actor",
            "startPos": [0.0, 0.72, -1.4],
            "endPos": [0.0, 0.72, -1.12],
            "scale": 0.68,
            "speedCurve": "ease_in_out",
            "eventType": "scale_pop",
            "eventAt": 0.56,
            "shakeIntensity": 0.16,
            "shakeDecay": 4.2,
            "customSvg": SVG_PALE_EYE_REVEAL,
        }
    ]
    scs[8]["customSvgSceneryLayers"] = [
        {"depth": "foreground", "svg": SVG_BRASS_KEYHOLE_MASK, "yOffset": 0.0, "scale": 1.0}
    ]

    # Scene 10: Closing wide shot of rain-soaked French Colonial Mansion with glowing attic window
    scs[9]["shotType"] = "establishing_wide"
    scs[9]["featuredCharacterId"] = None
    scs[9]["secondaryCharacterId"] = None
    scs[9]["worldSpec"].update({
        "terrain": "cobblestone_street",
        "backdrop": "city_buildings",
        "stylePalette": "horror_eerie",
        "eraLabel": "Sài Gòn Xưa · Biệt Thự Nhà Họ Hứa Đêm Mưa",
        "moodSummary": "colonial_mansion exterior closing rain",
        "seed": 1010,
    })
    scs[9]["cameraSeed"] = 1010
    scs[9]["cameraTargetOverride"] = [0.0, 4.15, -7.8]
    scs[9]["particles"] = [
        {"kind": "rain_streaks", "position": [0.0, 0.0, -1.5], "triggerAt": 0.0, "intensity": 1.35, "seed": 2010}
    ]

    return m


def start_local_server(dist_dir: Path, audio_dir: Path, upload_target: Path):
    upload_done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            req_path = self.path.split("?", 1)[0]
            if req_path.startswith("/audio/"):
                fp = audio_dir / Path(req_path[len("/audio/"):]).name
            else:
                fp = dist_dir / req_path.lstrip("/")
                if not fp.exists() or fp.is_dir():
                    fp = dist_dir / "index.html"
            if not fp.exists():
                self.send_response(404)
                self.end_headers()
                return
            data = fp.read_bytes()
            ctype, _ = mimetypes.guess_type(str(fp))
            self.send_response(200)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            if self.path.startswith("/upload-mp4"):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                upload_target.parent.mkdir(parents=True, exist_ok=True)
                upload_target.write_bytes(body)
                upload_done.set()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"ok": True, "bytes": len(body)}).encode())
                return
            self.send_response(404)
            self.end_headers()

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port, upload_done


async def cdp_eval(ws, msg_id: int, expr: str, await_promise: bool = True):
    await ws.send(
        json.dumps(
            {
                "id": msg_id,
                "method": "Runtime.evaluate",
                "params": {
                    "expression": expr,
                    "awaitPromise": await_promise,
                    "returnByValue": True,
                },
            }
        )
    )
    while True:
        raw = await ws.recv()
        msg = json.loads(raw)
        if msg.get("id") == msg_id:
            if "exceptionDetails" in msg.get("result", {}):
                raise RuntimeError(f"JS exception: {msg['result']['exceptionDetails']}")
            return msg.get("result", {}).get("result", {}).get("value")


def save_data_url_png(data_url: str, out_path: Path):
    b64 = data_url.split(",", 1)[1]
    out_path.write_bytes(base64.b64decode(b64))


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    assert D1_MANIFEST_PATH.exists(), f"Missing Phase D1 manifest: {D1_MANIFEST_PATH}"
    assert D1_AUDIO_WAV.exists(), f"Missing Phase D1 mastered WAV: {D1_AUDIO_WAV}"

    print("[1/4] Loading Phase D1 10-scene manifest + mastered audio and applying Phase D2 remaster staging...")
    base_manifest = json.loads(D1_MANIFEST_PATH.read_text(encoding="utf-8"))
    manifest = enrich_con_ma_manifest_for_phase_d2(base_manifest)

    httpd, http_port, upload_done = start_local_server(DIST_DIR, PHASE_D1_DIR, OUT_MP4)
    manifest["audioUrl"] = f"http://127.0.0.1:{http_port}/audio/{D1_AUDIO_WAV.name}"
    (OUT_DIR / "con_ma_remaster_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))

    cdp_port = 9236
    user_data = tempfile.mkdtemp(prefix="chrome_phaseD2_")
    chrome_proc = subprocess.Popen(
        [
            CHROME_BIN,
            "--headless=new",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={user_data}",
            "--enable-webgl",
            "--use-gl=angle",
            "--use-angle=metal",
            "--ignore-gpu-blocklist",
            "--autoplay-policy=no-user-gesture-required",
            "--window-size=1280,1000",
            f"http://127.0.0.1:{http_port}/studio-25d",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        ws_url = None
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=1) as r:
                    tabs = json.loads(r.read().decode())
                    for tab in tabs:
                        if tab.get("type") == "page" and "webSocketDebuggerUrl" in tab:
                            ws_url = tab["webSocketDebuggerUrl"]
                            break
                if ws_url:
                    break
            except Exception:
                pass
            time.sleep(0.2)
        if not ws_url:
            raise RuntimeError("Could not connect to Chrome CDP endpoint")

        async with websockets.connect(ws_url, max_size=50 * 1024 * 1024) as ws:
            mid = 1
            ready = False
            for _ in range(60):
                ready = await cdp_eval(ws, mid, "Boolean(window.__STORY_25D_HARNESS__)", False)
                mid += 1
                if ready:
                    break
                await asyncio.sleep(0.15)
            if not ready:
                raise RuntimeError("window.__STORY_25D_HARNESS__ never became ready")

            print("[2/4] Loading 10-scene remaster into Three.js WebGL + EffectComposer & exporting 1080x1920@30fps MP4...")
            load_res = await cdp_eval(
                ws, mid, f"window.__STORY_25D_HARNESS__.loadManifest({json.dumps(manifest)})"
            )
            mid += 1
            print(f"      Harness loaded: {load_res}")

            export_res = await cdp_eval(
                ws,
                mid,
                f"window.__STORY_25D_HARNESS__.exportMp4ToUrl('http://127.0.0.1:{http_port}/upload-mp4')",
            )
            mid += 1
            upload_done.wait(timeout=30)
            print(
                f"      MP4 exported: {export_res['size'] / (1024*1024):.2f} MB · "
                f"{export_res['totalFrames']} frames ({export_res['durationSec']:.2f}s) · "
                f"codec={export_res['codecUsed']} · render={export_res['renderSeconds']}s · "
                f"peakRAM={export_res['peakMemoryMb']} MB"
            )

            print("[3/4] Capturing all 10 full-resolution 1080x1920 stills (scene_01.png .. scene_10.png)...")
            for idx, sc in enumerate(manifest["scenes"]):
                # Sample key expressive/climax frame per scene (62% through scene, or 68% on Scene 9 peak pop!)
                frac = 0.68 if idx == 8 else 0.58
                fidx = int(sc["startFrame"] + (sc["endFrame"] - sc["startFrame"]) * frac)
                png_url = await cdp_eval(ws, mid, f"window.__STORY_25D_HARNESS__.renderFrameToPng({fidx})", False)
                mid += 1
                fname = f"scene_{idx + 1:02d}.png"
                save_data_url_png(png_url, OUT_DIR / fname)
                print(f"      Saved {fname} (frame {fidx}, shotType={sc['shotType']})")
    finally:
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=5)
        except Exception:
            chrome_proc.kill()
        httpd.shutdown()

    print("[4/4] Building 5x2 contact_sheet_10scenes.png & ffprobe.json...")
    inputs = []
    for i in range(1, 11):
        inputs.extend(["-i", str(OUT_DIR / f"scene_{i:02d}.png")])
    subprocess.run(
        [
            "ffmpeg", "-y",
            *inputs,
            "-filter_complex",
            "[0:v]scale=324:576[v0];[1:v]scale=324:576[v1];[2:v]scale=324:576[v2];[3:v]scale=324:576[v3];[4:v]scale=324:576[v4];"
            "[5:v]scale=324:576[v5];[6:v]scale=324:576[v6];[7:v]scale=324:576[v7];[8:v]scale=324:576[v8];[9:v]scale=324:576[v9];"
            "[v0][v1][v2][v3][v4]hstack=inputs=5[top];"
            "[v5][v6][v7][v8][v9]hstack=inputs=5[bot];"
            "[top][bot]vstack=inputs=2",
            str(OUT_DIR / "contact_sheet_10scenes.png"),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(OUT_MP4)],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    (OUT_DIR / "ffprobe.json").write_text(probe.stdout)
    print("ALL PHASE D2 REMASTER ARTIFACTS GENERATED SUCCESSFULLY!")


if __name__ == "__main__":
    asyncio.run(main())
