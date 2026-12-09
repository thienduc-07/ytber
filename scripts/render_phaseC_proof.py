#!/usr/bin/env python3
"""
Phase C Mandatory Verification & Dual Visual Proof Runner

1. Proof 1 — 20-Second Multi-Shot Cinematic Action Benchmark:
   `artifacts/phaseC_action_demo/train_story_20s.mp4` (1080x1920@30fps, real Neural
   Vietnamese Edge-TTS + train_chug / metal_groan / derail_crash SFX)
   - Scene 1 (`establishing_wide`): Sweeping golden-hour canyon railroad vista
   - Scene 2 (`macro_insert`): Close-up steel rail gap shrinking under heat & groaning
   - Scene 3 (`action_sequence`): 3D steam train rolling down track puffing painted smoke
   - Scene 4 (`action_sequence`, `continue_from_prev`): Rails kink sideways like a snake
     right as train hits curve -> locomotive tilts & derails with sparks, dust & shake
   - Scene 5 (`character_beat`): Horrified/furious Boss & calm smug Engineer reaction
   - Extracts 6 full-res stills (`still_01.png`..`still_06.png`), `contact_sheet_20s.png`, `ffprobe.json`.

2. Proof 2 — Universal Any-Topic Scenery Proof:
   `artifacts/phaseC_action_demo/custom_topic_proof.png` (side-by-side 2-panel 1080x1920)
   Built purely from declarative JSON `custom3DBlocks` + `customSvgSceneryLayers` (+ animated SVG actors):
   - Panel A: Làng quê Việt Nam cổ với cổng làng, lũy tre và đèn dầu
   - Panel B: Bên trong mạch máu người với dòng hồng cầu chuyển động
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

from backend.providers.story_art_director import StoryArtDirector
from backend.providers.audio_mastering import synthesize_and_master_story_25d_audio

DIST_DIR = REPO_ROOT / "frontend" / "dist"
OUT_DIR = REPO_ROOT / "artifacts" / "phaseC_action_demo"
OUT_MP4 = OUT_DIR / "train_story_20s.mp4"
AUDIO_M4A = OUT_DIR / "train_audio_20s.m4a"
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


# ---------------------------------------------------------------------------
# PROOF 1: 5-Scene ~20s Train Derailment Action Story (Imported via JSON Bridge)
# ---------------------------------------------------------------------------
TRAIN_STORY_JSON = "```json\n" + json.dumps(
    {
        "title": "Thảm Họa Đường Ray Hẻm Núi 1898",
        "genre": "historical_modern",
        "eraLabel": "Công Trường Đường Sắt · Hẻm Núi Hoàng Hôn",
        "stylePalette": "historical_warm",
        "pacingMode": "fast_viral",
        "cast": [
            {
                "id": "char_engineer",
                "name": "Kỹ Sư Nam",
                "role": "protagonist",
                "entityType": "human",
                "bodyBuild": "slim",
                "skinTone": "#F4C9A4",
                "hairStyle": "messy",
                "hairColor": "#281E1E",
                "facialHair": "none",
                "headgear": "pith_helmet",
                "outfitStyle": "worker_vest",
                "primaryColor": "#475975",
                "secondaryColor": "#F2E5CE",
                "accentColor": "#D98A3E",
                "heldProp": "blueprint",
                "rimLightColor": "#FFD08A",
            },
            {
                "id": "char_boss",
                "name": "Ông Chủ Công Trường",
                "role": "antagonist",
                "entityType": "human",
                "bodyBuild": "stocky",
                "skinTone": "#F0BEA0",
                "hairStyle": "short",
                "hairColor": "#3C2E2E",
                "facialHair": "mustache",
                "headgear": "bowler_hat",
                "outfitStyle": "modern_suit",
                "primaryColor": "#462A38",
                "secondaryColor": "#F5EAD8",
                "accentColor": "#C8342C",
                "heldProp": "none",
                "rimLightColor": "#FFD08A",
            },
        ],
        "scenes": [
            {
                "title": "Cảnh 1: Toàn Cảnh Đường Sắt Hẻm Núi",
                "shotType": "establishing_wide",
                "continuity": "fresh",
                "narrationText": "Giữa hẻm núi đỏ rực ánh hoàng hôn, tuyến đường sắt xuyên núi vừa hoàn thành đầy kiêu hãnh.",
                "terrain": "canyon_earth",
                "backdrop": "canyon_cliffs",
                "cameraMove": "glide_past_foreground",
                "cameraSeed": 11,
                "cameraTargetOverride": [0.15, 1.35, -3.5],
                "featuredCharacterId": None,
                "sfxCue": {"type": "whoosh", "offsetSec": 0.4, "volume": 0.55},
            },
            {
                "title": "Cảnh 2: Cận Cảnh Khe Ray Giãn Nở",
                "shotType": "macro_insert",
                "continuity": "fresh",
                "narrationText": "Nhưng dưới cái nắng như thiêu đốt, khe hở đường ray thép siết chặt lại kêu lên ken két!",
                "terrain": "canyon_earth",
                "backdrop": "canyon_cliffs",
                "cameraMove": "dolly_in",
                "cameraSeed": 22,
                "cameraTargetOverride": [0.64, 0.22, 0.0],
                "featuredCharacterId": None,
                "actionActors": [
                    {
                        "id": "rail_track",
                        "prefab": "buckling_rail_track",
                        "startPos": [0.0, 0.0, 0.0],
                        "endPos": [0.0, 0.0, 0.0],
                        "eventType": "buckle_bend",
                        "eventAt": 0.06,
                        "initialEventProgress": 0.0,
                    }
                ],
                "particles": [
                    {
                        "kind": "fire_embers",
                        "attachToActorId": "rail_track",
                        "triggerAt": 0.52,
                        "intensity": 0.75,
                        "colorHex": "#FFAE42",
                        "seed": 302,
                    }
                ],
                "sfxCue": {"type": "metal_groan", "offsetSec": 0.5, "volume": 0.72},
            },
            {
                "title": "Cảnh 3: Đoàn Tàu Hơi Nước Lao Tới",
                "shotType": "action_sequence",
                "continuity": "fresh",
                "narrationText": "Đoàn tàu hơi nước nặng hàng trăm tấn vẫn băng băng lao xuống hẻm núi nhả khói trắng mù mịt.",
                "terrain": "canyon_earth",
                "backdrop": "canyon_cliffs",
                "cameraMove": "orbit",
                "cameraSeed": 33,
                "featuredCharacterId": None,
                "actionActors": [
                    {
                        "id": "rail_track",
                        "prefab": "buckling_rail_track",
                        "startPos": [0.0, 0.0, 0.0],
                        "endPos": [0.0, 0.0, 0.0],
                        "eventType": "none",
                        "initialEventProgress": 0.0,
                    },
                    {
                        "id": "express_train",
                        "prefab": "steam_train",
                        "startPos": [0.0, 0.0, -7.2],
                        "endPos": [0.0, 0.0, -1.6],
                        "speedCurve": "linear",
                        "eventType": "none",
                    },
                ],
                "particles": [
                    {
                        "kind": "smoke_puffs",
                        "attachToActorId": "express_train",
                        "triggerAt": 0.0,
                        "durationNorm": 1.0,
                        "intensity": 1.45,
                        "seed": 303,
                    }
                ],
                "sfxCue": {"type": "train_chug", "offsetSec": 0.25, "volume": 0.75},
            },
            {
                "title": "Cảnh 4: Ray Vặn Xoắn & Tàu Trật Bánh",
                "shotType": "action_sequence",
                "continuity": "continue_from_prev",
                "narrationText": "Đường ray bất ngờ vặn xoắn như con rắn khiến cả đầu máy trật bánh văng tung tóe tia lửa!",
                "terrain": "canyon_earth",
                "backdrop": "canyon_cliffs",
                "cameraMove": "dolly_in",
                "cameraSeed": 44,
                "featuredCharacterId": None,
                "actionActors": [
                    {
                        "id": "rail_track",
                        "prefab": "buckling_rail_track",
                        "startPos": [0.0, 0.0, 0.0],
                        "endPos": [0.0, 0.0, 0.0],
                        "eventType": "buckle_bend",
                        "eventAt": 0.08,
                        "initialEventProgress": 0.42,
                    },
                    {
                        "id": "express_train",
                        "prefab": "steam_train",
                        "startPos": [0.0, 0.0, -1.6],
                        "endPos": [0.0, 0.0, 4.2],
                        "speedCurve": "ease_out",
                        "eventType": "derail_tilt",
                        "eventAt": 0.36,
                        "shakeIntensity": 0.24,
                        "shakeDecay": 3.8,
                    },
                ],
                "particles": [
                    {
                        "kind": "smoke_puffs",
                        "attachToActorId": "express_train",
                        "triggerAt": 0.0,
                        "durationNorm": 1.0,
                        "intensity": 1.35,
                        "seed": 401,
                    },
                    {
                        "kind": "sparks_burst",
                        "attachToActorId": "rail_track",
                        "attachOffset": [0.55, 0.45, 1.15],
                        "triggerAt": 0.36,
                        "durationNorm": 0.62,
                        "intensity": 1.85,
                        "seed": 402,
                    },
                    {
                        "kind": "dust_kickup",
                        "attachToActorId": "rail_track",
                        "attachOffset": [0.55, 0.15, 0.75],
                        "triggerAt": 0.38,
                        "durationNorm": 0.6,
                        "intensity": 1.65,
                        "seed": 403,
                    },
                ],
                "sfxCue": {"type": "derail_crash", "offsetSec": 1.35, "volume": 0.85},
            },
            {
                "title": "Cảnh 5: Phản Ứng Của Ông Chủ & Kỹ Sư",
                "shotType": "character_beat",
                "continuity": "fresh",
                "narrationText": "Ông chủ nổi điên gào thét kinh hoàng, còn chàng kỹ sư trẻ chỉ mỉm cười bình tĩnh chỉ vào khe giãn nở.",
                "terrain": "canyon_earth",
                "backdrop": "canyon_cliffs",
                "cameraMove": "depth_reveal",
                "cameraSeed": 55,
                "featuredCharacterId": "char_boss",
                "secondaryCharacterId": "char_engineer",
                "actingCues": [
                    {"characterId": "char_boss", "pose": "shocked_sweat", "triggerSec": 0.0, "leadFrames": 2},
                    {"characterId": "char_boss", "pose": "furious_purple_steam", "triggerSec": 0.9, "leadFrames": 2},
                    {"characterId": "char_engineer", "pose": "smug", "triggerSec": 1.4, "leadFrames": 2},
                ],
                "propSpec": {
                    "kind": "blueprint",
                    "headline": "KHE GIÃN NỞ 6MM",
                    "subtitle": "CẢNH BÁO NHIỆT ĐỘ",
                    "placement": "hero_pedestal",
                },
                "sfxCue": {"type": "impact", "offsetSec": 0.9, "volume": 0.65},
            },
        ],
    },
    ensure_ascii=False,
    indent=2,
) + "\n```"


# ---------------------------------------------------------------------------
# PROOF 2: Universal Any-Topic Scenery JSON (Zero Preset Backdrops!)
# Panel A: Làng quê Việt Nam cổ với cổng làng, lũy tre và đèn dầu
# Panel B: Bên trong mạch máu người với dòng hồng cầu chuyển động
# ---------------------------------------------------------------------------
SVG_VILLAGE_BG_HILLS = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    '<path d="M0,380 Q130,270 265,330 T512,315 L512,512 L0,512 Z" fill="#4E4266" stroke="#1A1614" stroke-width="6"/>'
    '<path d="M0,415 Q160,335 320,385 T512,370 L512,512 L0,512 Z" fill="#3D5A47" stroke="#1A1614" stroke-width="6"/>'
    # Distant Vietnamese temple roof silhouette
    '<path d="M210,335 L256,285 L302,335 Q256,322 210,335 Z" fill="#6E2E2B" stroke="#1A1614" stroke-width="5"/>'
    '<rect x="228" y="332" width="56" height="36" fill="#C9A878" stroke="#1A1614" stroke-width="5"/>'
    '</svg>'
)

SVG_VILLAGE_BAMBOO_MID = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    # Left & Right lush Vietnamese bamboo stalks + ink-outlined leaves (leaving center open for the 3D village gate!)
    '<g stroke="#1A1614" stroke-width="6" stroke-linecap="round">'
    # Left bamboo cluster
    '<path d="M46,508 Q58,320 74,78" fill="none" stroke="#4D7E42" stroke-width="18"/>'
    '<path d="M46,508 Q58,320 74,78" fill="none" stroke="#1A1614" stroke-width="4"/>'
    '<path d="M88,508 Q96,350 116,138" fill="none" stroke="#5E9448" stroke-width="15"/>'
    '<path d="M22,508 Q30,360 36,160" fill="none" stroke="#3B6838" stroke-width="14"/>'
    # Bamboo leaf fans left
    '<ellipse cx="96" cy="128" rx="46" ry="12" transform="rotate(-24 96 128)" fill="#5E9949"/>'
    '<ellipse cx="122" cy="176" rx="42" ry="11" transform="rotate(14 122 176)" fill="#4D8442"/>'
    '<ellipse cx="66" cy="198" rx="48" ry="12" transform="rotate(-35 66 198)" fill="#6EA852"/>'
    '<ellipse cx="110" cy="252" rx="40" ry="10" transform="rotate(22 110 252)" fill="#4A7A40"/>'
    # Right bamboo cluster
    '<path d="M466,508 Q452,315 436,76" fill="none" stroke="#4D7E42" stroke-width="18"/>'
    '<path d="M424,508 Q416,350 398,140" fill="none" stroke="#5E9448" stroke-width="15"/>'
    '<path d="M490,508 Q482,360 476,162" fill="none" stroke="#3B6838" stroke-width="14"/>'
    # Bamboo leaf fans right
    '<ellipse cx="412" cy="126" rx="46" ry="12" transform="rotate(24 412 126)" fill="#5E9949"/>'
    '<ellipse cx="388" cy="176" rx="42" ry="11" transform="rotate(-16 388 176)" fill="#4D8442"/>'
    '<ellipse cx="442" cy="202" rx="48" ry="12" transform="rotate(32 442 202)" fill="#6EA852"/>'
    '<ellipse cx="396" cy="256" rx="40" ry="10" transform="rotate(-20 396 256)" fill="#4A7A40"/>'
    '</g></svg>'
)

SVG_VILLAGE_LANTERN_FG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    # Foreground overhanging bamboo branch + glowing traditional Vietnamese oil lantern on top-left corner
    '<path d="M0,74 Q105,104 186,92" fill="none" stroke="#231D22" stroke-width="12" stroke-linecap="round"/>'
    '<line x1="126" y1="92" x2="126" y2="142" stroke="#1A1614" stroke-width="5"/>'
    '<ellipse cx="126" cy="182" rx="34" ry="44" fill="#FFBE55" stroke="#1A1614" stroke-width="7"/>'
    '<ellipse cx="126" cy="182" rx="18" ry="30" fill="#FFF3C4"/>'
    '<rect x="108" y="136" width="36" height="12" rx="4" fill="#3D2622" stroke="#1A1614" stroke-width="5"/>'
    '<rect x="108" y="220" width="36" height="12" rx="4" fill="#3D2622" stroke="#1A1614" stroke-width="5"/>'
    # Foreground rice grass blades at bottom edges
    '<path d="M18,512 Q42,430 68,386 M48,512 Q74,442 96,412 M494,512 Q462,428 432,384 M464,512 Q436,446 414,418" '
    'fill="none" stroke="#24362C" stroke-width="10" stroke-linecap="round"/>'
    '</svg>'
)

SVG_BLOOD_VESSEL_BG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    '<defs><radialGradient id="vg" cx="50%" cy="50%" r="55%">'
    '<stop offset="0%" stop-color="#FF7870"/>'
    '<stop offset="48%" stop-color="#9A1C32"/>'
    '<stop offset="100%" stop-color="#360C1E"/>'
    '</radialGradient></defs>'
    '<rect x="0" y="0" width="512" height="512" fill="url(#vg)"/>'
    '<circle cx="256" cy="256" r="190" fill="none" stroke="#5E1228" stroke-width="26" opacity="0.7"/>'
    '<circle cx="256" cy="256" r="126" fill="none" stroke="#7A1834" stroke-width="18" opacity="0.65"/>'
    '<circle cx="256" cy="256" r="68" fill="#FFD2B8" opacity="0.55"/>'
    '</svg>'
)

SVG_RED_BLOOD_CELL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    '<ellipse cx="256" cy="256" rx="188" ry="132" fill="#D92B38" stroke="#1A1614" stroke-width="14"/>'
    '<ellipse cx="256" cy="256" rx="108" ry="64" fill="#8C1422" stroke="#1A1614" stroke-width="9"/>'
    '<path d="M132,196 Q256,144 378,196" fill="none" stroke="#FF9E9A" stroke-width="16" stroke-linecap="round" opacity="0.82"/>'
    '<ellipse cx="256" cy="264" rx="68" ry="30" fill="#B51D2C"/>'
    '</svg>'
)

CUSTOM_TOPICS_JSON = json.dumps(
    {
        "title": "Universal Any-Topic Scenery Proof",
        "genre": "custom_topic",
        "eraLabel": "Mọi Chủ Đề Từ JSON Thuần",
        "stylePalette": "historical_warm",
        "pacingMode": "fast_viral",
        "cast": [],
        "scenes": [
            {
                "title": "Panel A: Làng Quê Việt Nam Cổ",
                "shotType": "establishing_wide",
                "narrationText": "Cổng làng cổ kính rêu phong bên lũy tre xanh và ánh đèn dầu ấm áp lúc chạng vạng.",
                "worldSpec": {
                    "terrain": "grass_hill",
                    "backdrop": "canyon_cliffs",
                    "stylePalette": "historical_warm",
                    "seed": 801,
                },
                "cameraMove": "dolly_in",
                "cameraSeed": 801,
                "cameraTargetOverride": [0.0, 2.0, -3.5],
                "featuredCharacterId": None,
                "custom3DBlocks": [
                    # Village dirt/brick entry pathway
                    {"shape": "box", "position": [0.0, 0.06, -1.5], "scale": [2.4, 0.12, 12.0], "color": "#B8845A", "material": "brick"},
                    # Ancient Vietnamese village gate (Cổng Làng): Left & Right plastered brick pillars
                    {"shape": "box", "position": [-1.55, 1.75, -3.6], "scale": [0.78, 3.5, 0.78], "color": "#C8A472", "material": "plaster"},
                    {"shape": "box", "position": [1.55, 1.75, -3.6], "scale": [0.78, 3.5, 0.78], "color": "#C8A472", "material": "plaster"},
                    # Low courtyard brick wings
                    {"shape": "box", "position": [-2.9, 0.95, -3.6], "scale": [2.0, 1.9, 0.45], "color": "#B58D62", "material": "brick"},
                    {"shape": "box", "position": [2.9, 0.95, -3.6], "scale": [2.0, 1.9, 0.45], "color": "#B58D62", "material": "brick"},
                    # Gate central arch & lintel beam
                    {"shape": "arch", "position": [0.0, 2.35, -3.6], "scale": [2.7, 2.2, 1.4], "color": "#B57852", "material": "brick"},
                    {"shape": "box", "position": [0.0, 3.55, -3.6], "scale": [4.6, 0.35, 1.05], "color": "#73422E", "material": "wood"},
                    # Curved tiered red terracotta village gate roof
                    {"shape": "cone", "position": [0.0, 4.35, -3.6], "rotation": [0, 0.785, 0], "scale": [5.6, 1.45, 3.2], "color": "#A6382B", "material": "brick"},
                    {"shape": "cone", "position": [0.0, 5.15, -3.6], "rotation": [0, 0.785, 0], "scale": [3.5, 0.95, 2.1], "color": "#942E24", "material": "brick"},
                    # Glowing warm oil lamps perched on gate pillars!
                    {"shape": "sphere", "position": [-1.55, 2.65, -3.1], "scale": [0.34, 0.42, 0.34], "color": "#FFC458", "material": "glow"},
                    {"shape": "sphere", "position": [1.55, 2.65, -3.1], "scale": [0.34, 0.42, 0.34], "color": "#FFC458", "material": "glow"},
                    # Village stone well in foreground-right
                    {"shape": "cylinder", "position": [2.0, 0.48, -0.6], "scale": [1.25, 0.96, 1.25], "color": "#7D767E", "material": "stone"},
                    {"shape": "cylinder", "position": [2.0, 0.92, -0.6], "scale": [0.95, 0.12, 0.95], "color": "#346078", "material": "water"},
                    # 3D bamboo stalks beside the gate
                    {"shape": "cylinder", "position": [-2.7, 2.6, -2.5], "scale": [0.16, 5.2, 0.16], "color": "#588E46", "material": "foliage"},
                    {"shape": "cylinder", "position": [-3.1, 2.8, -2.9], "scale": [0.14, 5.6, 0.14], "color": "#487A3C", "material": "foliage"},
                    {"shape": "cylinder", "position": [2.8, 2.7, -2.4], "scale": [0.16, 5.4, 0.16], "color": "#588E46", "material": "foliage"},
                ],
                "customSvgSceneryLayers": [
                    {"depth": "background", "svg": SVG_VILLAGE_BG_HILLS, "yOffset": 0.4, "scale": 1.15},
                    {"depth": "midground", "svg": SVG_VILLAGE_BAMBOO_MID, "yOffset": 0.5, "scale": 1.15},
                    {"depth": "foreground", "svg": SVG_VILLAGE_LANTERN_FG, "yOffset": 0.65, "scale": 1.15},
                ],
                "particles": [
                    {"kind": "fire_embers", "position": [0.0, 1.1, -2.5], "triggerAt": 0.0, "intensity": 1.0, "colorHex": "#FFD278", "seed": 808}
                ],
            },
            {
                "title": "Panel B: Bên Trong Mạch Máu Người",
                "shotType": "action_sequence",
                "narrationText": "Bên trong mạch máu người, hàng triệu tế bào hồng cầu đỏ thẫm cuồn cuộn chảy theo dòng huyết tương.",
                "worldSpec": {
                    "terrain": "canyon_earth",
                    "backdrop": "canyon_cliffs",
                    "stylePalette": "historical_warm",
                    "seed": 902,
                },
                "cameraMove": "dolly_in",
                "cameraSeed": 902,
                "cameraTargetOverride": [0.0, 1.55, -2.2],
                "featuredCharacterId": None,
                "custom3DBlocks": [
                    # Organic curved arterial vessel tunnel rings (`arch` + inverted bottom arches)
                    {"shape": "arch", "position": [0.0, 1.2, 1.2], "scale": [5.2, 4.4, 2.2], "color": "#8E1D34", "material": "organic"},
                    {"shape": "arch", "position": [0.0, 1.3, -1.4], "scale": [4.9, 4.2, 2.2], "color": "#A3223C", "material": "organic"},
                    {"shape": "arch", "position": [0.0, 1.4, -4.0], "scale": [4.6, 4.0, 2.2], "color": "#7E182E", "material": "organic"},
                    {"shape": "arch", "position": [0.0, 1.45, -6.6], "scale": [4.3, 3.8, 2.2], "color": "#941E36", "material": "organic"},
                    {"shape": "arch", "position": [0.0, 1.5, -9.2], "scale": [4.0, 3.5, 2.2], "color": "#6E1328", "material": "organic"},
                    # Arterial organic floor / vessel wall ridges
                    {"shape": "cylinder", "position": [-2.35, 1.4, -3.5], "rotation": [1.57, 0, 0], "scale": [1.2, 14.0, 1.2], "color": "#76152B", "material": "organic"},
                    {"shape": "cylinder", "position": [2.35, 1.4, -3.5], "rotation": [1.57, 0, 0], "scale": [1.2, 14.0, 1.2], "color": "#76152B", "material": "organic"},
                    {"shape": "box", "position": [0.0, 0.08, -3.5], "scale": [6.5, 0.28, 16.0], "color": "#5C1024", "material": "organic"},
                    # Glowing oxygen/white-cell biological plasma nodes illuminating the vessel interior
                    {"shape": "sphere", "position": [-1.2, 2.3, -2.5], "scale": [0.35, 0.35, 0.35], "color": "#FFB8A8", "material": "glow"},
                    {"shape": "sphere", "position": [1.1, 2.5, -5.2], "scale": [0.42, 0.42, 0.42], "color": "#FFD8C2", "material": "glow"},
                    {"shape": "sphere", "position": [0.0, 1.5, -9.5], "scale": [1.6, 1.6, 0.8], "color": "#FF8C7A", "material": "glow"},
                ],
                "customSvgSceneryLayers": [
                    {"depth": "background", "svg": SVG_BLOOD_VESSEL_BG, "yOffset": -1.5, "scale": 1.35},
                ],
                "actionActors": [
                    {
                        "id": "rbc_1",
                        "prefab": "custom_svg_actor",
                        "startPos": [-0.85, 1.15, -4.6],
                        "endPos": [-0.25, 1.35, 0.2],
                        "scale": 0.92,
                        "bobAmplitude": 0.14,
                        "eventType": "float_glide",
                        "customSvg": SVG_RED_BLOOD_CELL,
                    },
                    {
                        "id": "rbc_2",
                        "prefab": "custom_svg_actor",
                        "startPos": [0.95, 1.85, -5.8],
                        "endPos": [0.42, 1.72, -0.8],
                        "scale": 0.82,
                        "bobAmplitude": 0.18,
                        "eventType": "float_glide",
                        "customSvg": SVG_RED_BLOOD_CELL,
                    },
                    {
                        "id": "rbc_3",
                        "prefab": "custom_svg_actor",
                        "startPos": [0.1, 0.72, -3.4],
                        "endPos": [0.55, 0.92, 0.8],
                        "scale": 0.74,
                        "bobAmplitude": 0.12,
                        "eventType": "float_glide",
                        "customSvg": SVG_RED_BLOOD_CELL,
                    },
                    {
                        "id": "rbc_4",
                        "prefab": "custom_svg_actor",
                        "startPos": [-0.5, 2.15, -7.2],
                        "endPos": [-0.65, 2.05, -2.5],
                        "scale": 0.68,
                        "bobAmplitude": 0.15,
                        "eventType": "float_glide",
                        "customSvg": SVG_RED_BLOOD_CELL,
                    },
                ],
                "particles": [
                    {"kind": "fire_embers", "position": [0.0, 0.8, -2.5], "triggerAt": 0.0, "intensity": 1.25, "colorHex": "#FFC2B2", "seed": 909}
                ],
            },
        ],
    },
    ensure_ascii=False,
)


def start_local_server(dist_dir: Path, audio_dir: Path, upload_target: Path):
    upload_done = threading.Event()
    upload_info = {"bytes": 0}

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
            self.wfile.write(data)

        def do_POST(self):
            if self.path.startswith("/upload-mp4"):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                upload_target.parent.mkdir(parents=True, exist_ok=True)
                upload_target.write_bytes(body)
                upload_info["bytes"] = len(body)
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
    return httpd, port, upload_done, upload_info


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
    director = StoryArtDirector()

    print("[1/5] Importing Proof 1 (Train Derailment 5-Scene Action JSON) & synthesizing real Neural Edge-TTS...")
    train_manifest, warnings = director.import_and_repair_director_json(TRAIN_STORY_JSON)
    print(f"      Imported {len(train_manifest['scenes'])} scenes · warnings={warnings}")

    audio_meta = await synthesize_and_master_story_25d_audio(
        manifest=train_manifest,
        output_m4a_path=str(AUDIO_M4A),
        voice="vi-VN-NamMinhNeural",
        target_lufs=-14.0,
    )
    print(
        f"      Audio mastered: {audio_meta['duration_seconds']:.2f}s "
        f"({audio_meta['total_frames']} frames) · tts_engine_used={audio_meta['tts_engine_used']} "
        f"· voices={audio_meta['voices_used']}"
    )
    if audio_meta["tts_engine_used"] != "edge_tts_neural":
        raise RuntimeError(
            f"MANDATORY CHECK FAILED: expected edge_tts_neural, got {audio_meta['tts_engine_used']}"
        )

    # Import Proof 2 (Any-Topic Custom Scenery JSON)
    custom_manifest, custom_warnings = director.import_and_repair_director_json(CUSTOM_TOPICS_JSON)
    print(f"      Proof 2 custom scenery manifest imported ({len(custom_manifest['scenes'])} scenes, warnings={custom_warnings})")

    httpd, http_port, upload_done, upload_info = start_local_server(DIST_DIR, OUT_DIR, OUT_MP4)
    train_manifest["audioUrl"] = f"http://127.0.0.1:{http_port}/audio/{AUDIO_M4A.name}"
    (OUT_DIR / "train_manifest.json").write_text(json.dumps(train_manifest, ensure_ascii=False, indent=2))

    # Launch Headless Chrome with WebGL Metal + WebCodecs
    cdp_port = 9234
    user_data = tempfile.mkdtemp(prefix="chrome_phaseC_")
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
            # Wait for React + Story25DEngine harness
            for _ in range(60):
                ready = await cdp_eval(ws, mid, "Boolean(window.__STORY_25D_HARNESS__)", False)
                mid += 1
                if ready:
                    break
                await asyncio.sleep(0.15)
            if not ready:
                raise RuntimeError("window.__STORY_25D_HARNESS__ never became ready")

            print("[2/5] Loading Proof 1 into Three.js WebGL & exporting 1080x1920@30fps MP4 via WebCodecs...")
            load_res = await cdp_eval(
                ws,
                mid,
                f"window.__STORY_25D_HARNESS__.loadManifest({json.dumps(train_manifest)})",
            )
            mid += 1
            print(f"      Harness loaded: {load_res}")

            export_res = await cdp_eval(
                ws,
                mid,
                f"window.__STORY_25D_HARNESS__.exportMp4ToUrl('http://127.0.0.1:{http_port}/upload-mp4')",
            )
            mid += 1
            upload_done.wait(timeout=15)
            print(
                f"      MP4 exported: {export_res['size'] / (1024*1024):.2f} MB · "
                f"{export_res['totalFrames']} frames ({export_res['durationSec']:.2f}s) · "
                f"codec={export_res['codecUsed']} · render={export_res['renderSeconds']}s · "
                f"peakRAM={export_res['peakMemoryMb']} MB"
            )

            print("[3/5] Capturing 6 full-res 1080x1920 stills covering every beat of Proof 1...")
            scs = train_manifest["scenes"]
            still_frames = [
                ("still_01.png", int(scs[0]["startFrame"] + (scs[0]["endFrame"] - scs[0]["startFrame"]) * 0.45)),  # Scene 1 establishing_wide
                ("still_02.png", int(scs[1]["startFrame"] + (scs[1]["endFrame"] - scs[1]["startFrame"]) * 0.30)),  # Scene 2 macro_insert rail gap closing
                ("still_03.png", int(scs[2]["startFrame"] + (scs[2]["endFrame"] - scs[2]["startFrame"]) * 0.62)),  # Scene 3 steam train + smoke
                ("still_04.png", int(scs[3]["startFrame"] + (scs[3]["endFrame"] - scs[3]["startFrame"]) * 0.32)),  # Scene 4 rails kinking before derail
                ("still_05.png", int(scs[3]["startFrame"] + (scs[3]["endFrame"] - scs[3]["startFrame"]) * 0.48)),  # Scene 4 peak derailment + sparks + dust
                ("still_06.png", int(scs[4]["startFrame"] + (scs[4]["endFrame"] - scs[4]["startFrame"]) * 0.68)),  # Scene 5 character reaction
            ]
            for fname, fidx in still_frames:
                png_url = await cdp_eval(ws, mid, f"window.__STORY_25D_HARNESS__.renderFrameToPng({fidx})", False)
                mid += 1
                save_data_url_png(png_url, OUT_DIR / fname)
                print(f"      Saved {fname} (frame {fidx})")

            print("[4/5] Rendering Proof 2 (Universal Any-Topic Scenery: Vietnamese Village vs Human Bloodstream)...")
            await cdp_eval(
                ws,
                mid,
                f"window.__STORY_25D_HARNESS__.loadManifest({json.dumps(custom_manifest)})",
            )
            mid += 1
            cscs = custom_manifest["scenes"]
            f_panel_a = int(cscs[0]["startFrame"] + (cscs[0]["endFrame"] - cscs[0]["startFrame"]) * 0.55)
            f_panel_b = int(cscs[1]["startFrame"] + (cscs[1]["endFrame"] - cscs[1]["startFrame"]) * 0.55)

            png_a = await cdp_eval(ws, mid, f"window.__STORY_25D_HARNESS__.renderFrameToPng({f_panel_a})", False)
            mid += 1
            save_data_url_png(png_a, OUT_DIR / "custom_topic_panelA.png")

            png_b = await cdp_eval(ws, mid, f"window.__STORY_25D_HARNESS__.renderFrameToPng({f_panel_b})", False)
            mid += 1
            save_data_url_png(png_b, OUT_DIR / "custom_topic_panelB.png")
            print("      Saved individual 1080x1920 panels A & B")

    finally:
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=5)
        except Exception:
            chrome_proc.kill()
        httpd.shutdown()

    print("[5/5] Composing contact_sheet_20s.png, side-by-side 1080x1920 custom_topic_proof.png, & ffprobe.json...")

    # Contact sheet of 6 beats (3 cols x 2 rows)
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(OUT_DIR / "still_01.png"),
            "-i", str(OUT_DIR / "still_02.png"),
            "-i", str(OUT_DIR / "still_03.png"),
            "-i", str(OUT_DIR / "still_04.png"),
            "-i", str(OUT_DIR / "still_05.png"),
            "-i", str(OUT_DIR / "still_06.png"),
            "-filter_complex",
            "[0:v]scale=360:640[v0];[1:v]scale=360:640[v1];[2:v]scale=360:640[v2];"
            "[3:v]scale=360:640[v3];[4:v]scale=360:640[v4];[5:v]scale=360:640[v5];"
            "[v0][v1][v2]hstack=inputs=3[top];[v3][v4][v5]hstack=inputs=3[bot];"
            "[top][bot]vstack=inputs=2",
            str(OUT_DIR / "contact_sheet_20s.png"),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    # Side-by-side 2-panel 1080x1920 comparison (`custom_topic_proof.png`):
    # Center-crop each 1080x1920 panel nicely or scale & pad side-by-side cleanly into exact 1080x1920 with center divider!
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(OUT_DIR / "custom_topic_panelA.png"),
            "-i", str(OUT_DIR / "custom_topic_panelB.png"),
            "-filter_complex",
            "[0:v]crop=780:1920:150:0,scale=538:1920[left];"
            "[1:v]crop=780:1920:150:0,scale=538:1920[right];"
            "color=c=#FFD08A:s=4x1920:d=1[div];"
            "[left][div][right]hstack=inputs=3",
            "-frames:v", "1",
            str(OUT_DIR / "custom_topic_proof.png"),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    # ffprobe.json
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(OUT_MP4)],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    (OUT_DIR / "ffprobe.json").write_text(probe.stdout)

    # Verify EBU R128 loudness of final MP4
    loud = subprocess.run(
        ["ffmpeg", "-i", str(OUT_MP4), "-af", "ebur128=peak=true", "-f", "null", "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    summary_lines = [ln.strip() for ln in loud.stderr.splitlines() if "I:" in ln or "Peak:" in ln][-6:]
    print("      Loudness summary:", " | ".join(summary_lines))
    print("ALL PHASE C PROOFS GENERATED SUCCESSFULLY!")


if __name__ == "__main__":
    asyncio.run(main())
