#!/usr/bin/env python3
"""
Phase F Live Web UI End-to-End Multi-Genre Benchmark (NO Standalone Render Hacks!)

Boots the REAL FastAPI backend + REAL Vite frontend, opens `/studio-25d` in real
headless Chrome, switches to the Free AI Bridge tab, pastes a 13-shot high-density
multi-genre JSON covering BOTH:
  - Maritime/Historical sequence (Titanic 4-funnel `ocean_liner` in `open_ocean`,
    `iceberg_mass`, painterly brass key macro prop on grounded tabletop, Fleet &
    Officer Lightoller narrated silent acting + quoted dialogue exchange, real
    `brass_bell_triple`, `ship_horn_deep`, `ice_scrape_metal_tear`, `ocean_night_waves`)
  - Horror Interior contrast sequence (enclosed antique room with moonlight window,
    Bà Lão asymmetric horror recoil + quoted dialogue, `eerie_house_drone` crossfade)

Clicks the REAL `[data-testid="btn-import-director-json"]` button -> live backend
`/api/v1/director/story-25d/import-json` + real Neural Edge-TTS + 50-asset Foley ->
clicks the REAL `[data-testid="btn-render-mp4"]` WebCodecs browser export button ->
saves `artifacts/phaseF_ricks2_web/web_benchmark.mp4` (`1080x1920@30fps`), extracts
full-resolution stills for ALL 13 shots + Proof A/B + contact sheet + ffprobe + EBU R128!
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "artifacts" / "phaseF_ricks2_web"
OUT_MP4 = OUT_DIR / "web_benchmark.mp4"
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

BRASS_KEY_SVG = (
    '<svg viewBox="0 0 512 512" xmlns="http://www.w3.org/2000/svg">'
    '<g transform="rotate(-18 256 256)">'
    '<ellipse cx="148" cy="256" rx="74" ry="74" fill="#D8A24A" stroke="#1A1614" stroke-width="14"/>'
    '<ellipse cx="148" cy="256" rx="34" ry="34" fill="#2A1F36" stroke="#1A1614" stroke-width="10"/>'
    '<rect x="210" y="236" width="218" height="40" rx="14" fill="#E6B85C" stroke="#1A1614" stroke-width="13"/>'
    '<rect x="336" y="274" width="28" height="66" rx="6" fill="#C9923C" stroke="#1A1614" stroke-width="11"/>'
    '<rect x="382" y="274" width="32" height="84" rx="6" fill="#D8A24A" stroke="#1A1614" stroke-width="11"/>'
    '<path d="M98 228 Q138 192 184 216" fill="none" stroke="#FFF0C4" stroke-width="8" stroke-linecap="round"/>'
    '<line x1="226" y1="248" x2="412" y2="248" stroke="#FFF2CC" stroke-width="6" stroke-linecap="round"/>'
    '<rect x="198" y="224" width="20" height="64" rx="8" fill="#B57E2E" stroke="#1A1614" stroke-width="10"/>'
    '</g></svg>'
)

BENCHMARK_DIRECTOR_JSON = {
    "title": "Bí Mật Chiếc Chìa Khóa Titanic & Lời Nhắc Nửa Đêm",
    "genre": "historical_modern",
    "eraLabel": "Bắc Đại Tây Dương 1912 · Góc Tối Cổ Điển",
    "stylePalette": "mystery_noir",
    "pacingMode": "balanced",
    "cast": [
        {
            "id": "fleet",
            "name": "Thủy thủ Fleet",
            "role": "protagonist",
            "entityType": "human",
            "bodyBuild": "average",
            "skinTone": "#EBC09A",
            "hairStyle": "short",
            "hairColor": "#2C2224",
            "facialHair": "stubble",
            "headgear": "cap",
            "outfitStyle": "worker_vest",
            "primaryColor": "#26364D",
            "secondaryColor": "#D9D0BE",
            "accentColor": "#D89A42",
            "heldProp": "none",
            "rimLightColor": "#8CD4FF",
        },
        {
            "id": "officer",
            "name": "Sĩ quan Lightoller",
            "role": "mentor",
            "entityType": "human",
            "bodyBuild": "tall",
            "skinTone": "#E6B994",
            "hairStyle": "short",
            "hairColor": "#3A2C26",
            "facialHair": "mustache",
            "headgear": "cap",
            "outfitStyle": "modern_suit",
            "primaryColor": "#1A253A",
            "secondaryColor": "#EAE4D6",
            "accentColor": "#E2B24E",
            "heldProp": "none",
            "rimLightColor": "#FFD08A",
        },
        {
            "id": "ba_lao",
            "name": "Bà Lão Cổ Trạch",
            "role": "mentor",
            "entityType": "human",
            "bodyBuild": "slim",
            "skinTone": "#DEC0A4",
            "hairStyle": "bun",
            "hairColor": "#C4C6CE",
            "facialHair": "none",
            "headgear": "none",
            "outfitStyle": "historical_tunic",
            "primaryColor": "#3B2834",
            "secondaryColor": "#C8B8A2",
            "accentColor": "#C98C44",
            "heldProp": "lantern",
            "rimLightColor": "#FFB454",
        },
    ],
    "locations": [
        {
            "id": "loc_atlantic",
            "name": "Bắc Đại Tây Dương đêm trăng lạnh",
            "terrain": "open_ocean",
            "backdrop": "open_sea_horizon",
            "stylePalette": "mystery_noir",
            "dioramaMode": "none",
            "foregroundFrameStyle": "none",
            "ambienceBed": "ocean_night_waves",
            "musicMood": "mystery_tension",
        },
        {
            "id": "loc_bridge",
            "name": "Buồng lái tàu Titanic",
            "terrain": "wooden_hall",
            "backdrop": "corporate_interior",
            "stylePalette": "mystery_noir",
            "dioramaMode": "enclosed_corridor",
            "foregroundFrameStyle": "doorframe",
            "ambienceBed": "wind_howling",
            "musicMood": "mystery_tension",
        },
        {
            "id": "loc_mansion_hall",
            "name": "Hành lang cổ trạch ánh trăng",
            "terrain": "wooden_hall",
            "backdrop": "corporate_interior",
            "stylePalette": "horror_eerie",
            "dioramaMode": "enclosed_moonlight_room",
            "foregroundFrameStyle": "curtain",
            "ambienceBed": "eerie_house_drone",
            "musicMood": "horror_dread",
        },
    ],
    "shots": [
        {
            "title": "Shot 1: Titanic rẽ sóng Bắc Đại Tây Dương",
            "locationId": "loc_atlantic",
            "shotType": "establishing_wide",
            "framingPreset": "wide_establishing",
            "continuity": "fresh",
            "narrationText": "Đêm 14 tháng 4, con tàu Titanic rẽ sóng băng qua Bắc Đại Tây Dương.",
            "speechSegments": [
                {
                    "kind": "narrator",
                    "speakerCharacterId": None,
                    "text": "Đêm 14 tháng 4, con tàu Titanic rẽ sóng băng qua Bắc Đại Tây Dương.",
                }
            ],
            "cameraMove": "orbit",
            "featuredCharacterId": None,
            "actionActors": [
                {
                    "id": "titanic_ship",
                    "prefab": "ocean_liner",
                    "startPos": [-0.8, 0.0, -4.6],
                    "endPos": [0.4, 0.0, -1.8],
                    "rotationY": 0.42,
                    "scale": 0.95,
                    "eventType": "none",
                }
            ],
            "particles": [
                {
                    "kind": "smoke_puffs",
                    "attachToActorId": "titanic_ship",
                    "intensity": 0.85,
                    "colorHex": "#B6C4D8",
                    "seed": 101,
                }
            ],
            "ambienceBed": "ocean_night_waves",
            "sfxCues": [{"type": "ship_horn_deep", "offsetSec": 0.15, "volume": 0.68, "pan": 0.0}],
        },
        {
            "title": "Shot 2: Macro chiếc chìa khóa đồng bị bỏ quên",
            "locationId": "loc_bridge",
            "shotType": "macro_insert",
            "framingPreset": "macro_prop",
            "continuity": "fresh",
            "narrationText": "Nhưng chiếc chìa khóa tủ ống nhòm lại bị bỏ quên trên bờ.",
            "speechSegments": [
                {
                    "kind": "narrator",
                    "speakerCharacterId": None,
                    "text": "Nhưng chiếc chìa khóa tủ ống nhòm lại bị bỏ quên trên bờ.",
                }
            ],
            "cameraMove": "dolly_in",
            "featuredCharacterId": None,
            "actionActors": [
                {
                    "id": "brass_key",
                    "prefab": "custom_svg_actor",
                    "startPos": [0.0, 0.08, 0.0],
                    "endPos": [0.0, 0.12, 0.0],
                    "scale": 1.05,
                    "eventType": "scale_pop",
                    "eventAt": 0.48,
                    "customSvg": BRASS_KEY_SVG,
                }
            ],
            "ambienceBed": "wind_howling",
            "sfxCues": [{"type": "key_clink_metal", "triggerWord": "chìa khóa", "volume": 0.68, "pan": 0.1}],
        },
        {
            "title": "Shot 3: Sĩ quan trầm ngâm (Narrator VO — miệng khép kín)",
            "locationId": "loc_bridge",
            "shotType": "character_beat",
            "framingPreset": "medium_chest",
            "continuity": "fresh",
            "narrationText": "Sĩ quan trực ca trầm ngâm nhìn chiếc tủ khóa chặt trong buồng lái.",
            "speechSegments": [
                {
                    "kind": "narrator",
                    "speakerCharacterId": None,
                    "text": "Sĩ quan trực ca trầm ngâm nhìn chiếc tủ khóa chặt trong buồng lái.",
                }
            ],
            "cameraMove": "orbit",
            "featuredCharacterId": "officer",
            "actingCues": [
                {"characterId": "officer", "pose": "thinking", "gazeTarget": "prop", "triggerSec": 0.0, "leadFrames": 2}
            ],
            "microBeats": [{"triggerAt": 0.55, "action": "gaze_shift", "gazeTarget": "camera"}],
            "ambienceBed": "wind_howling",
            "sfxCues": [{"type": "padlock_rattle", "triggerWord": "khóa chặt", "volume": 0.65, "pan": -0.1}],
        },
        {
            "title": "Shot 4: Tảng băng khổng lồ hiện ra trên biển đêm",
            "locationId": "loc_atlantic",
            "shotType": "action_sequence",
            "framingPreset": "dutch_tilt",
            "continuity": "fresh",
            "narrationText": "Giữa màn đêm đặc quánh, một tảng băng khổng lồ bất ngờ chắn ngang.",
            "speechSegments": [
                {
                    "kind": "narrator",
                    "speakerCharacterId": None,
                    "text": "Giữa màn đêm đặc quánh, một tảng băng khổng lồ bất ngờ chắn ngang.",
                }
            ],
            "cameraMove": "dolly_in",
            "featuredCharacterId": None,
            "actionActors": [
                {
                    "id": "iceberg_hero",
                    "prefab": "iceberg_mass",
                    "startPos": [0.2, 0.0, -3.4],
                    "endPos": [0.0, 0.0, -2.0],
                    "scale": 1.15,
                    "eventType": "none",
                }
            ],
            "ambienceBed": "ocean_night_waves",
            "sfxCues": [{"type": "tension_strings_riser", "offsetSec": 0.1, "volume": 0.62, "pan": 0.0}],
        },
        {
            "title": "Shot 5: Cận mặt Fleet đánh ba tiếng chuông",
            "locationId": "loc_bridge",
            "shotType": "character_beat",
            "framingPreset": "closeup_face",
            "continuity": "fresh",
            "narrationText": "Người gác chòi canh chết lặng, vội gióng ba tiếng chuông cảnh báo.",
            "speechSegments": [
                {
                    "kind": "narrator",
                    "speakerCharacterId": None,
                    "text": "Người gác chòi canh chết lặng, vội gióng ba tiếng chuông cảnh báo.",
                }
            ],
            "cameraMove": "dolly_in",
            "featuredCharacterId": "fleet",
            "actingCues": [
                {"characterId": "fleet", "pose": "shocked_sweat", "gazeTarget": "left", "triggerSec": 0.0, "leadFrames": 2}
            ],
            "microBeats": [{"triggerAt": 0.42, "action": "camera_punch", "intensity": 1.15}],
            "ambienceBed": "wind_howling",
            "sfxCues": [{"type": "brass_bell_triple", "triggerWord": "chuông", "volume": 0.74, "pan": 0.15}],
        },
        {
            "title": "Shot 6: Đối thoại trực tiếp — CHỈ Fleet nói, Sĩ quan nghe",
            "locationId": "loc_bridge",
            "shotType": "character_beat",
            "framingPreset": "over_shoulder",
            "continuity": "fresh",
            "narrationText": '"Tảng băng ngay phía trước! Đánh lái gấp đi!"',
            "speechSegments": [
                {
                    "kind": "dialogue",
                    "speakerCharacterId": "fleet",
                    "text": "Tảng băng ngay phía trước! Đánh lái gấp đi!",
                }
            ],
            "cameraMove": "depth_reveal",
            "featuredCharacterId": "fleet",
            "secondaryCharacterId": "officer",
            "actingCues": [
                {"characterId": "fleet", "pose": "pointing", "gazeTarget": "right", "triggerSec": 0.0, "leadFrames": 2},
                {"characterId": "officer", "pose": "worried", "gazeTarget": "left", "triggerSec": 0.0, "leadFrames": 2},
            ],
            "ambienceBed": "wind_howling",
            "sfxCues": [{"type": "brass_bell_triple", "offsetSec": 0.05, "volume": 0.58, "pan": -0.2}],
        },
        {
            "title": "Shot 7: Đối thoại — CHỈ Sĩ quan ra lệnh gạt điện tín",
            "locationId": "loc_bridge",
            "shotType": "character_beat",
            "framingPreset": "low_angle_hero",
            "continuity": "fresh",
            "narrationText": '"Bẻ hết lái sang trái! Lùi máy hết tốc lực ngay!"',
            "speechSegments": [
                {
                    "kind": "dialogue",
                    "speakerCharacterId": "officer",
                    "text": "Bẻ hết lái sang trái! Lùi máy hết tốc lực ngay!",
                }
            ],
            "cameraMove": "dolly_in",
            "featuredCharacterId": "officer",
            "secondaryCharacterId": "fleet",
            "actingCues": [
                {"characterId": "officer", "pose": "pointing", "gazeTarget": "camera", "triggerSec": 0.0, "leadFrames": 2},
                {"characterId": "fleet", "pose": "worried", "gazeTarget": "left", "triggerSec": 0.0, "leadFrames": 2},
            ],
            "ambienceBed": "wind_howling",
            "sfxCues": [{"type": "telegraph_lever_clank", "triggerWord": "Lùi máy", "volume": 0.72, "pan": 0.12}],
        },
        {
            "title": "Shot 8: Va chạm xé toạc mạn tàu ngoài biển khơi",
            "locationId": "loc_atlantic",
            "shotType": "action_sequence",
            "framingPreset": "wide_establishing",
            "continuity": "fresh",
            "narrationText": "Nhưng quá muộn, khối băng sắc lẹm đã xé toạc mạn thép con tàu.",
            "speechSegments": [
                {
                    "kind": "narrator",
                    "speakerCharacterId": None,
                    "text": "Nhưng quá muộn, khối băng sắc lẹm đã xé toạc mạn thép con tàu.",
                }
            ],
            "cameraMove": "orbit",
            "featuredCharacterId": None,
            "actionActors": [
                {
                    "id": "titanic_crash",
                    "prefab": "ocean_liner",
                    "startPos": [-1.8, 0.0, -3.4],
                    "endPos": [0.2, 0.0, -1.6],
                    "rotationY": 0.55,
                    "scale": 0.92,
                    "eventType": "impact_jolt",
                    "eventAt": 0.45,
                    "shakeIntensity": 0.11,
                    "shakeDecay": 5.5,
                },
                {
                    "id": "iceberg_hit",
                    "prefab": "iceberg_mass",
                    "startPos": [2.2, 0.0, -2.2],
                    "endPos": [2.2, 0.0, -2.2],
                    "scale": 1.05,
                    "eventType": "impact_jolt",
                    "eventAt": 0.45,
                },
            ],
            "particles": [
                {
                    "kind": "sparks_burst",
                    "position": [0.9, 0.5, -1.8],
                    "triggerAt": 0.45,
                    "durationNorm": 0.45,
                    "intensity": 1.15,
                    "seed": 208,
                }
            ],
            "ambienceBed": "ocean_night_waves",
            "sfxCues": [{"type": "ice_scrape_metal_tear", "triggerWord": "xé toạc", "volume": 0.80, "pan": 0.0}],
        },
        {
            "title": "Shot 9: Thân tàu nghiêng hẳn giữa biển đêm",
            "locationId": "loc_atlantic",
            "shotType": "action_sequence",
            "framingPreset": "dutch_tilt",
            "continuity": "continue_from_prev",
            "narrationText": "Thân tàu khổng lồ rên rỉ nghiêng hẳn dưới ánh trăng băng giá.",
            "speechSegments": [
                {
                    "kind": "narrator",
                    "speakerCharacterId": None,
                    "text": "Thân tàu khổng lồ rên rỉ nghiêng hẳn dưới ánh trăng băng giá.",
                }
            ],
            "cameraMove": "crane_down",
            "featuredCharacterId": None,
            "actionActors": [
                {
                    "id": "titanic_crash",
                    "prefab": "ocean_liner",
                    "startPos": [0.2, 0.0, -1.6],
                    "endPos": [0.35, -0.1, -1.4],
                    "rotationY": 0.55,
                    "scale": 0.92,
                    "eventType": "derail_tilt",
                    "eventAt": 0.2,
                }
            ],
            "ambienceBed": "ocean_night_waves",
            "sfxCues": [
                {"type": "ship_hull_creak", "offsetSec": 0.1, "volume": 0.70, "pan": -0.15},
                {"type": "sub_bass_impact", "triggerWord": "nghiêng hẳn", "volume": 0.68, "pan": 0.0},
            ],
        },
        {
            "title": "Shot 10: Cận ánh mắt bàng hoàng của Fleet",
            "locationId": "loc_bridge",
            "shotType": "character_beat",
            "framingPreset": "extreme_eyes",
            "continuity": "fresh",
            "narrationText": "Chỉ một sai sót nhỏ đủ thay đổi cả lịch sử.",
            "speechSegments": [
                {
                    "kind": "narrator",
                    "speakerCharacterId": None,
                    "text": "Chỉ một sai sót nhỏ đủ thay đổi cả lịch sử.",
                }
            ],
            "cameraMove": "dolly_in",
            "featuredCharacterId": "fleet",
            "actingCues": [
                {"characterId": "fleet", "pose": "worried", "gazeTarget": "camera", "triggerSec": 0.0, "leadFrames": 2}
            ],
            "ambienceBed": "wind_howling",
            "sfxCues": [{"type": "heartbeat_slow", "offsetSec": 0.1, "volume": 0.55, "pan": 0.0}],
        },
        {
            "title": "Shot 11: Chuyển bối cảnh Kinh Dị — Hành lang cổ trạch",
            "locationId": "loc_mansion_hall",
            "shotType": "establishing_wide",
            "framingPreset": "wide_establishing",
            "continuity": "fresh",
            "narrationText": "Cũng như trong căn cổ trạch lạnh lẽo cuối con phố cũ.",
            "speechSegments": [
                {
                    "kind": "narrator",
                    "speakerCharacterId": None,
                    "text": "Cũng như trong căn cổ trạch lạnh lẽo cuối con phố cũ.",
                }
            ],
            "cameraMove": "glide_past_foreground",
            "featuredCharacterId": None,
            "ambienceBed": "eerie_house_drone",
            "musicMood": "horror_dread",
            "sfxCues": [{"type": "door_creak_heavy", "offsetSec": 0.25, "volume": 0.66, "pan": -0.2}],
        },
        {
            "title": "Shot 12: Bà Lão kinh hoàng (Narrator VO — không giơ hai tay đầu hàng)",
            "locationId": "loc_mansion_hall",
            "shotType": "character_beat",
            "framingPreset": "medium_chest",
            "continuity": "fresh",
            "narrationText": "Bà lão co rúm siết chặt cổ áo khi ánh đèn dầu chập chờn.",
            "speechSegments": [
                {
                    "kind": "narrator",
                    "speakerCharacterId": None,
                    "text": "Bà lão co rúm siết chặt cổ áo khi ánh đèn dầu chập chờn.",
                }
            ],
            "cameraMove": "orbit",
            "featuredCharacterId": "ba_lao",
            "actingCues": [
                {"characterId": "ba_lao", "pose": "terrified_pale", "gazeTarget": "right", "triggerSec": 0.0, "leadFrames": 2}
            ],
            "microBeats": [{"triggerAt": 0.45, "action": "light_flicker", "intensity": 1.25}],
            "ambienceBed": "eerie_house_drone",
            "musicMood": "horror_dread",
            "sfxCues": [{"type": "heartbeat_fast", "offsetSec": 0.1, "volume": 0.64, "pan": 0.0}],
        },
        {
            "title": "Shot 13: Lời cảnh báo thì thầm của Bà Lão (Dialogue Lip-Sync)",
            "locationId": "loc_mansion_hall",
            "shotType": "character_beat",
            "framingPreset": "closeup_face",
            "continuity": "fresh",
            "narrationText": '"Đừng bao giờ đánh thức bí mật ngủ quên giữa đêm khuya!"',
            "speechSegments": [
                {
                    "kind": "dialogue",
                    "speakerCharacterId": "ba_lao",
                    "text": "Đừng bao giờ đánh thức bí mật ngủ quên giữa đêm khuya!",
                }
            ],
            "cameraMove": "dolly_in",
            "featuredCharacterId": "ba_lao",
            "actingCues": [
                {"characterId": "ba_lao", "pose": "worried", "gazeTarget": "camera", "triggerSec": 0.0, "leadFrames": 2}
            ],
            "microBeats": [{"triggerAt": 0.5, "action": "camera_punch", "intensity": 1.2}],
            "ambienceBed": "eerie_house_drone",
            "musicMood": "horror_dread",
            "sfxCues": [{"type": "silence_drop_hit", "triggerWord": "đêm khuya", "volume": 0.76, "pan": 0.0}],
        },
    ],
}


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_http_ready(url: str, timeout_sec: float = 30.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout_sec:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status < 500:
                    return
        except Exception:
            time.sleep(0.35)
    raise RuntimeError(f"Service did not become ready in time: {url}")


async def _cdp_call(ws, msg_id: int, method: str, params: dict | None = None):
    await ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    while True:
        raw = await ws.recv()
        data = json.loads(raw)
        if data.get("id") == msg_id:
            if "error" in data:
                raise RuntimeError(f"CDP {method} error: {data['error']}")
            return data.get("result", {})


async def run_live_web_e2e(frontend_url: str) -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cdp_port = _find_free_port()
    user_dir = tempfile.mkdtemp(prefix="phaseF_chrome_")
    chrome_proc = subprocess.Popen(
        [
            CHROME_BIN,
            "--headless=new",
            "--disable-gpu-sandbox",
            "--enable-webgl",
            "--use-gl=angle",
            "--use-angle=metal",
            "--ignore-gpu-blocklist",
            "--autoplay-policy=no-user-gesture-required",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={user_dir}",
            "--window-size=1440,1080",
            f"{frontend_url}/studio-25d",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        ws_url = None
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=2) as r:
                    pages = json.loads(r.read().decode())
                    for p in pages:
                        if p.get("type") == "page" and p.get("webSocketDebuggerUrl"):
                            ws_url = p["webSocketDebuggerUrl"]
                            break
                if ws_url:
                    break
            except Exception:
                time.sleep(0.25)
        if not ws_url:
            raise RuntimeError("Headless Chrome CDP did not start cleanly.")

        async with websockets.connect(ws_url, max_size=128 * 1024 * 1024) as ws:
            mid = 1
            await _cdp_call(ws, mid, "Runtime.enable"); mid += 1
            await _cdp_call(ws, mid, "Page.enable"); mid += 1

            # Wait for `/studio-25d` React UI to mount
            for _ in range(60):
                res = await _cdp_call(
                    ws,
                    mid,
                    "Runtime.evaluate",
                    {
                        "expression": "Boolean(document.querySelector('[data-testid=\"btn-generate-storyboard\"]'))",
                        "returnByValue": True,
                    },
                )
                mid += 1
                if res.get("result", {}).get("value") is True:
                    break
                await asyncio.sleep(0.25)
            else:
                raise RuntimeError("`/studio-25d` UI did not mount in time.")

            print("[2/5] Live `/studio-25d` mounted! Switching to Free AI Bridge & importing 13-shot Titanic + Horror JSON...")
            # Spy on `/api/v1/director/story-25d/import-json` response (pure observation)
            await _cdp_call(
                ws,
                mid,
                "Runtime.evaluate",
                {
                    "expression": """
                    (() => {
                      const origFetch = window.fetch.bind(window);
                      window.__E2E_IMPORT_RESPONSE__ = null;
                      window.fetch = async (...args) => {
                        const resp = await origFetch(...args);
                        try {
                          const url = typeof args[0] === 'string' ? args[0] : (args[0]?.url || '');
                          if (url.includes('/api/v1/director/story-25d/import-json')) {
                            const cloned = resp.clone();
                            window.__E2E_IMPORT_RESPONSE__ = await cloned.json();
                          }
                        } catch {}
                        return resp;
                      };
                      return true;
                    })()
                    """,
                    "returnByValue": True,
                },
            )
            mid += 1

            # Switch to Free AI Bridge tab, paste JSON into the real React textarea, and click real Import Director JSON button!
            json_str = json.dumps(BENCHMARK_DIRECTOR_JSON, ensure_ascii=False)
            await _cdp_call(
                ws,
                mid,
                "Runtime.evaluate",
                {
                    "expression": f"""
                    (() => {{
                      const buttons = Array.from(document.querySelectorAll('button'));
                      const bridgeTab = buttons.find(b => b.innerText && b.innerText.includes('Free AI Bridge'));
                      if (bridgeTab) bridgeTab.click();
                      return Boolean(bridgeTab);
                    }})()
                    """,
                    "returnByValue": True,
                },
            )
            mid += 1
            await asyncio.sleep(0.35)

            # Select Balanced pacing mode, populate React-controlled JSON textarea, and click Import!
            js_payload = json.dumps(json_str)
            await _cdp_call(
                ws,
                mid,
                "Runtime.evaluate",
                {
                    "expression": f"""
                    (() => {{
                      const buttons = Array.from(document.querySelectorAll('button'));
                      const balBtn = buttons.find(b => b.innerText && b.innerText.includes('Balanced'));
                      if (balBtn) balBtn.click();

                      const textareas = Array.from(document.querySelectorAll('textarea'));
                      const jsonArea = textareas.find(t => (t.placeholder || '').includes('JSON'));
                      if (!jsonArea) return 'NO_TEXTAREA';
                      const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
                      setter.call(jsonArea, {js_payload});
                      jsonArea.dispatchEvent(new Event('input', {{ bubbles: true }}));
                      return 'OK';
                    }})()
                    """,
                    "returnByValue": True,
                },
            )
            mid += 1
            await asyncio.sleep(0.25)

            await _cdp_call(
                ws,
                mid,
                "Runtime.evaluate",
                {
                    "expression": """
                    (() => {
                      const btn = document.querySelector('[data-testid="btn-import-director-json"]');
                      if (!btn) return false;
                      btn.click();
                      return true;
                    })()
                    """,
                    "returnByValue": True,
                },
            )
            mid += 1

            # Wait for real backend Neural TTS + Storyboard thumbnails + Render MP4 button
            t0 = time.time()
            last_log = 0.0
            val = {}
            while time.time() - t0 < 240:
                res = await _cdp_call(
                    ws,
                    mid,
                    "Runtime.evaluate",
                    {
                        "expression": """
                        (() => {
                          const renderBtn = document.querySelector('[data-testid="btn-render-mp4"]');
                          const impBtn = document.querySelector('[data-testid="btn-import-director-json"]');
                          const imgs = document.querySelectorAll('img[alt]').length;
                          const done = Boolean(renderBtn && impBtn && !impBtn.disabled && window.__E2E_IMPORT_RESPONSE__ && imgs >= 10);
                          const statusP = document.querySelector('p.font-mono')?.innerText || '';
                          return { done, imgs, hasResp: Boolean(window.__E2E_IMPORT_RESPONSE__), hasRenderBtn: Boolean(renderBtn), statusP };
                        })()
                        """,
                        "returnByValue": True,
                    },
                )
                mid += 1
                val = res.get("result", {}).get("value") or {}
                if time.time() - last_log >= 10.0:
                    last_log = time.time()
                    print(f"      ...waiting ({time.time()-t0:.0f}s): hasResp={val.get('hasResp')} imgs={val.get('imgs')} status={str(val.get('statusP',''))[:95]}")
                if val.get("done"):
                    break
                await asyncio.sleep(0.8)
            else:
                raise RuntimeError(f"Timed out waiting for live Import Director JSON + Neural TTS. Last state: {val}")

            shot_res = await _cdp_call(
                ws,
                mid,
                "Page.captureScreenshot",
                {"format": "png", "captureBeyondViewport": False},
            )
            mid += 1
            (OUT_DIR / "web_ui_storyboard.png").write_bytes(base64.b64decode(shot_res["data"]))

            resp_res = await _cdp_call(
                ws,
                mid,
                "Runtime.evaluate",
                {"expression": "window.__E2E_IMPORT_RESPONSE__", "returnByValue": True},
            )
            mid += 1
            import_payload = resp_res.get("result", {}).get("value") or {}
            manifest = import_payload.get("manifest") or {}
            audio_meta = import_payload.get("audio_meta") or {}
            (OUT_DIR / "live_web_import_response.json").write_text(
                json.dumps(import_payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(
                f"      Live Import OK: {len(manifest.get('scenes', []))} shots · "
                f"{manifest.get('totalDurationSec')}s · TTS={import_payload.get('tts_engine_used')} · "
                f"locked={audio_meta.get('locked_voice')} · "
                f"narratorSegs={audio_meta.get('narrator_segments_count')} · "
                f"dialogueSegs={audio_meta.get('dialogue_segments_count')} · "
                f"sfx={audio_meta.get('sfx_events_placed')}"
            )

            # Click the REAL Render MP4 (1080x1920) button in `/studio-25d`!
            print("[3/5] Clicking real `[data-testid=\"btn-render-mp4\"]` button inside `/studio-25d`...")
            await _cdp_call(
                ws,
                mid,
                "Runtime.evaluate",
                {
                    "expression": """
                    (() => {
                      window.__LAST_WEB_EXPORTED_MP4__ = null;
                      const btn = document.querySelector('[data-testid="btn-render-mp4"]');
                      btn.click();
                      return true;
                    })()
                    """,
                    "returnByValue": True,
                },
            )
            mid += 1

            t_exp = time.time()
            export_meta = None
            while time.time() - t_exp < 180:
                res = await _cdp_call(
                    ws,
                    mid,
                    "Runtime.evaluate",
                    {
                        "expression": """
                        (() => {
                          const x = window.__LAST_WEB_EXPORTED_MP4__;
                          if (!x) return null;
                          return {
                            fileSizeBytes: x.fileSizeBytes,
                            totalFrames: x.totalFrames,
                            durationSec: x.durationSec,
                            codecUsed: x.codecUsed,
                            renderSeconds: x.renderSeconds,
                            peakMemoryMb: x.peakMemoryMb,
                            totalShots: x.totalShots,
                            locationBuilds: x.locationBuilds,
                          };
                        })()
                        """,
                        "returnByValue": True,
                    },
                )
                mid += 1
                export_meta = res.get("result", {}).get("value")
                if export_meta:
                    break
                await asyncio.sleep(0.6)
            if not export_meta:
                raise RuntimeError("Timed out waiting for browser Render MP4 export.")

            print(
                f"      Browser MP4 exported: {export_meta['fileSizeBytes'] / (1024 * 1024):.2f} MB · "
                f"{export_meta['totalFrames']} frames ({export_meta['durationSec']:.2f}s) · "
                f"shots={export_meta.get('totalShots')} · locBuilds={export_meta.get('locationBuilds')} · "
                f"codec={export_meta['codecUsed']} · render={export_meta['renderSeconds']}s · "
                f"peakRAM={export_meta['peakMemoryMb']} MB"
            )
            b64_res = await _cdp_call(
                ws,
                mid,
                "Runtime.evaluate",
                {
                    "expression": """
                    (async () => {
                      const buf = await window.__LAST_WEB_EXPORTED_MP4__.blob.arrayBuffer();
                      const bytes = new Uint8Array(buf);
                      const chunkSize = 0x8000;
                      let binary = '';
                      for (let i = 0; i < bytes.length; i += chunkSize) {
                        binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunkSize));
                      }
                      return btoa(binary);
                    })()
                    """,
                    "awaitPromise": True,
                    "returnByValue": True,
                },
            )
            mid += 1
            OUT_MP4.write_bytes(base64.b64decode(b64_res["result"]["value"]))
            print(f"      Saved real browser-exported MP4 -> {OUT_MP4}")
            return {"import_payload": import_payload, "export_meta": export_meta}
    finally:
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=5)
        except Exception:
            chrome_proc.kill()


def extract_frame_from_mp4(mp4_path: Path, timestamp_sec: float, out_png: Path) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-ss", f"{max(0.0, timestamp_sec):.3f}",
            "-i", str(mp4_path),
            "-frames:v", "1", "-q:v", "2", str(out_png),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def main() -> None:
    backend_port = _find_free_port()
    frontend_port = _find_free_port()
    backend_url = f"http://127.0.0.1:{backend_port}"
    frontend_url = f"http://127.0.0.1:{frontend_port}"

    print(f"[1/5] Booting REAL FastAPI backend ({backend_url}) + REAL Vite frontend ({frontend_url})...")
    backend_env = dict(os.environ)
    backend_env["PYTHONPATH"] = str(REPO_ROOT)
    backend_proc = subprocess.Popen(
        [
            str(REPO_ROOT / "backend" / ".venv" / "bin" / "uvicorn"),
            "backend.main:app",
            "--host", "127.0.0.1",
            "--port", str(backend_port),
        ],
        cwd=str(REPO_ROOT),
        env=backend_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    frontend_env = dict(os.environ)
    frontend_env["VITE_BACKEND_URL"] = backend_url
    frontend_proc = subprocess.Popen(
        [
            "npm", "run", "dev", "--",
            "--host", "127.0.0.1",
            "--port", str(frontend_port),
            "--strictPort",
        ],
        cwd=str(REPO_ROOT / "frontend"),
        env=frontend_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        _wait_http_ready(f"{backend_url}/docs", timeout_sec=25.0)
        _wait_http_ready(f"{frontend_url}/studio-25d", timeout_sec=25.0)
        e2e = asyncio.run(run_live_web_e2e(frontend_url))
    finally:
        frontend_proc.terminate()
        backend_proc.terminate()
        for proc in (frontend_proc, backend_proc):
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()

    manifest = e2e["import_payload"]["manifest"]
    scenes = manifest.get("scenes", [])

    print(f"[4/5] Extracting full-res stills for ALL {len(scenes)} shots + Proof A/B + contact sheet directly from web_benchmark.mp4...")
    shot_pngs = []
    for sc in scenes:
        # For dialogue shots, pick an exact open vowel viseme timestamp so lip-sync is clearly visible!
        t_pick = sc["startSec"] + sc["durationSec"] * 0.55
        segs = sc.get("speechSegments") or []
        dlg = next((s for s in segs if s.get("kind") == "dialogue"), None)
        if dlg:
            spk = dlg.get("speakerCharacterId")
            open_vs = [
                v for v in (sc.get("visemes") or [])
                if v.get("speakerId") == spk and v.get("viseme") in ("A", "O", "E")
                and v["startSec"] >= (dlg.get("startSec") or 0)
                and v["endSec"] <= (dlg.get("endSec") or 999)
            ]
            if open_vs:
                chosen = open_vs[len(open_vs) // 2]
                t_pick = 0.5 * (chosen["startSec"] + chosen["endSec"])
        out_p = OUT_DIR / f"shot_{sc['sceneIndex'] + 1:02d}.png"
        extract_frame_from_mp4(OUT_MP4, t_pick, out_p)
        shot_pngs.append(out_p)

    # Build crisp 4-column contact sheet covering all shots
    cols = 4
    rows = (len(shot_pngs) + cols - 1) // cols
    # Pad grid with last shot if needed for clean xstack rectangle
    grid_pngs = list(shot_pngs)
    while len(grid_pngs) < rows * cols:
        grid_pngs.append(shot_pngs[-1])

    inputs = []
    for p in grid_pngs:
        inputs.extend(["-i", str(p)])
    filter_parts = [f"[{i}:v]scale=360:640[v{i}]" for i in range(len(grid_pngs))]
    stack_in = "".join(f"[v{i}]" for i in range(len(grid_pngs)))
    filter_str = ";".join(filter_parts) + f";{stack_in}xstack=inputs={len(grid_pngs)}:layout=" + "|".join(
        f"{(i % cols) * 360}_{(i // cols) * 640}" for i in range(len(grid_pngs))
    ) + "[out]"
    subprocess.run(
        ["ffmpeg", "-y", *inputs, "-filter_complex", filter_str, "-map", "[out]", str(OUT_DIR / "contact_sheet.png")],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    print("[5/5] Running ffprobe + EBU R128 loudness audit directly on web_benchmark.mp4...")
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(OUT_MP4)],
        check=True,
        capture_output=True,
        text=True,
    )
    (OUT_DIR / "ffprobe.json").write_text(probe.stdout, encoding="utf-8")

    ebur = subprocess.run(
        ["ffmpeg", "-i", str(OUT_MP4), "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    m_i = re.findall(r"I:\s*(-?\d+\.\d+)\s*LUFS", ebur.stderr)
    m_p = re.findall(r"Peak:\s*(-?\d+\.\d+)\s*dBFS", ebur.stderr)
    mp4_lufs = float(m_i[-1]) if m_i else None
    mp4_peak = float(m_p[-1]) if m_p else None

    summary = {
        "mp4_path": str(OUT_MP4),
        "total_shots": len(scenes),
        "export_meta": e2e["export_meta"],
        "audio_meta": e2e["import_payload"].get("audio_meta"),
        "tts_engine_used": e2e["import_payload"].get("tts_engine_used"),
        "mp4_measured_lufs": mp4_lufs,
        "mp4_measured_peak_dbfs": mp4_peak,
    }
    (OUT_DIR / "e2e_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("PHASE F LIVE WEB UI E2E BENCHMARK COMPLETE!")


if __name__ == "__main__":
    main()
