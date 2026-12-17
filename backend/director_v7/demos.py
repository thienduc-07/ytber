"""
3 Infinite Declarative V7 JSON Demos (`backend/director_v7/demos.py`).

Proves ZERO topic hardcoding: 3 radically different 3D worlds built purely from JSON
using the 5 Physical Topologies, 15 Surface Patterns, 13 Object3D Part Shapes (incl.
`extrude_svg`, `tube_spline`, `truss_beam`), `instancedScatter`, and 5 Modifiers:
  1. `demo_wing_test_v7`  — Aircraft Hangar Wing Stress Test (`enclosed_box` + `aerial_void` + `windowed_interior`)
  2. `demo_deep_ocean_v7` — Abyssal Submarine Dive (`aerial_void` underwater + `extrude_svg` hull + `crack_spread`)
  3. `demo_saigon_alley_v7` — Saigon Alley Street Story (`corridor_tunnel` + `along_path` shophouses + `open_horizon`)
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List


_PENCIL_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 36">'
    '<rect x="18" y="8" width="112" height="20" rx="3" fill="#FACC15" stroke="#18181D" stroke-width="4"/>'
    '<polygon points="130,8 154,18 130,28" fill="#FDE68A" stroke="#18181D" stroke-width="4"/>'
    '<polygon points="146,14 154,18 146,22" fill="#18181D"/>'
    '<rect x="6" y="8" width="14" height="20" rx="3" fill="#F472B6" stroke="#18181D" stroke-width="4"/>'
    '</svg>'
)

_RULER_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 40">'
    '<rect x="6" y="8" width="148" height="24" rx="4" fill="#38BDF8" stroke="#18181D" stroke-width="4"/>'
    '<line x1="28" y1="8" x2="28" y2="20" stroke="#18181D" stroke-width="3"/>'
    '<line x1="52" y1="8" x2="52" y2="24" stroke="#18181D" stroke-width="3"/>'
    '<line x1="76" y1="8" x2="76" y2="20" stroke="#18181D" stroke-width="3"/>'
    '<line x1="100" y1="8" x2="100" y2="24" stroke="#18181D" stroke-width="3"/>'
    '<line x1="124" y1="8" x2="124" y2="20" stroke="#18181D" stroke-width="3"/>'
    '</svg>'
)

_SUBMARINE_EXTRUDE_PATH = (
    "M -2.6 0.0 "
    "C -2.6 0.95 -1.4 1.1 0.2 1.1 "
    "L 0.4 1.7 L 1.1 1.7 L 1.25 1.05 "
    "C 2.2 0.95 2.7 0.55 2.7 0.0 "
    "C 2.7 -0.65 2.1 -1.0 0.8 -1.05 "
    "L -1.4 -1.0 C -2.2 -0.95 -2.6 -0.55 -2.6 0.0 Z"
)

_PHO_SIGN_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 96">'
    '<rect x="4" y="4" width="232" height="88" rx="12" fill="#FEF08A" stroke="#18181D" stroke-width="6"/>'
    '<rect x="12" y="12" width="216" height="72" rx="8" fill="#DC2626" stroke="#18181D" stroke-width="3"/>'
    '<text x="120" y="60" text-anchor="middle" font-family="Arial Black, sans-serif" font-size="36" font-weight="900" fill="#FEF08A">PHỞ BÒ</text>'
    '</svg>'
)

_CAFE_SIGN_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 96">'
    '<rect x="4" y="4" width="232" height="88" rx="12" fill="#BAE6FD" stroke="#18181D" stroke-width="6"/>'
    '<rect x="12" y="12" width="216" height="72" rx="8" fill="#0369A1" stroke="#18181D" stroke-width="3"/>'
    '<text x="120" y="46" text-anchor="middle" font-family="Arial Black, sans-serif" font-size="24" font-weight="900" fill="#FFFFFF">CÀ PHÊ</text>'
    '<text x="120" y="74" text-anchor="middle" font-family="Arial Black, sans-serif" font-size="22" font-weight="900" fill="#FACC15">SỮA ĐÁ</text>'
    '</svg>'
)

_PHO_BOWL_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
    '<path d="M18 54 H110 C108 92 88 108 64 108 C40 108 20 92 18 54 Z" fill="#F8FAFC" stroke="#18181D" stroke-width="6"/>'
    '<ellipse cx="64" cy="54" rx="46" ry="12" fill="#F59E0B" stroke="#18181D" stroke-width="5"/>'
    '<path d="M44 34 Q48 22 44 12 M64 32 Q68 18 64 8 M84 34 Q88 22 84 12" fill="none" stroke="#FFFFFF" stroke-width="5" stroke-linecap="round"/>'
    '</svg>'
)


def build_demo_wing_test_v7(channel_brand: str = "YTBER") -> Dict[str, Any]:
    """Demo 1: Hangar Wing Stress Test — `enclosed_box` + `aerial_void` + `windowed_interior`."""
    return {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "demo_wing_test_v7",
        "title": "Thử Nghiệm Bẻ Cong Cánh Máy Bay 150%",
        "genre": "explainer_science",
        "pacingMode": "fast_viral",
        "bgmPack": "explainer_bright",
        "channelBrand": channel_brand,
        "lockedNarratorVoice": "vi-VN-NamMinhNeural",
        "fps": 30,
        "width": 1080,
        "height": 1920,
        "world": {
            "zones": [
                {
                    "id": "zone_hangar",
                    "name": "Nhà Chứa Thử Nghiệm Kết Cấu",
                    "ambienceBed": "lab_hum",
                    "topology": {
                        "type": "enclosed_box",
                        "dimensions": [18.0, 9.0, 20.0],
                        "ceilingStyle": "truss_beams",
                        "openings": [
                            {
                                "wall": "back",
                                "shape": "rect",
                                "position": [-4.5, 4.4],
                                "size": [3.8, 2.2],
                                "frameColor": "#1E293B",
                                "mullions": 3,
                            },
                            {
                                "wall": "back",
                                "shape": "rect",
                                "position": [4.5, 4.4],
                                "size": [3.8, 2.2],
                                "frameColor": "#1E293B",
                                "mullions": 3,
                            },
                        ],
                        "floorSurface": {
                            "pattern": "concrete_stripes",
                            "baseColor": "#5B7B8C",
                            "accentColor": "#FACC15",
                            "scale": 1.6,
                        },
                        "wallSurface": {
                            "pattern": "metal_panels",
                            "baseColor": "#234876",
                            "accentColor": "#1E3A5F",
                            "scale": 1.5,
                        },
                        "ceilingSurface": {
                            "pattern": "metal_panels",
                            "baseColor": "#162B4D",
                            "accentColor": "#0F1D36",
                            "scale": 1.2,
                        },
                    },
                    "atmosphere": {
                        "skyTop": "#38BDF8",
                        "skyHorizon": "#BAE6FD",
                        "skyBottom": "#E0F2FE",
                        "fogColor": "#CBD5E1",
                        "fogDensity": 0.004,
                        "sunDirection": [7.0, 14.0, 9.0],
                        "sunColor": "#FFFBEB",
                        "sunIntensity": 1.65,
                        "hemiSkyColor": "#E0F2FE",
                        "hemiGroundColor": "#475569",
                        "ambientParticles": "dust",
                        "particleOpacity": 0.16,
                    },
                    "objects3D": [
                        {
                            "id": "obj_aircraft",
                            "label": "Khung Máy Bay Thử Nghiệm",
                            "position": [0.0, 1.5, -1.8],
                            "diegeticBrandSlot": "A-07",
                            "parts": [
                                {
                                    "id": "fuselage",
                                    "shape": "capsule",
                                    "position": [0.0, 0.4, 0.0],
                                    "rotation": [1.5708, 0.0, 0.0],
                                    "scale": [0.95, 2.8, 0.95],
                                    "color": "#F8FAFC",
                                },
                                {
                                    "id": "nose_stripe",
                                    "shape": "cylinder",
                                    "position": [0.0, 0.42, 1.7],
                                    "rotation": [1.5708, 0.0, 0.0],
                                    "scale": [0.92, 0.35, 0.92],
                                    "color": "#2563EB",
                                },
                                {
                                    "id": "tail_fin",
                                    "shape": "box",
                                    "position": [0.0, 1.65, -2.6],
                                    "scale": [0.22, 1.9, 1.4],
                                    "color": "#2563EB",
                                },
                                {
                                    "id": "wing_left",
                                    "shape": "box",
                                    "position": [-3.4, 0.2, -0.2],
                                    "scale": [5.6, 0.22, 1.25],
                                    "color": "#E2E8F0",
                                    "flexRole": "left_wing",
                                },
                                {
                                    "id": "wing_right",
                                    "shape": "box",
                                    "position": [3.4, 0.2, -0.2],
                                    "scale": [5.6, 0.22, 1.25],
                                    "color": "#E2E8F0",
                                    "flexRole": "right_wing",
                                },
                                {
                                    "id": "rig_stand_l",
                                    "shape": "truss_beam",
                                    "position": [-1.2, -0.75, 0.0],
                                    "scale": [0.35, 1.6, 0.35],
                                    "color": "#F59E0B",
                                },
                                {
                                    "id": "rig_stand_r",
                                    "shape": "truss_beam",
                                    "position": [1.2, -0.75, 0.0],
                                    "scale": [0.35, 1.6, 0.35],
                                    "color": "#F59E0B",
                                },
                            ],
                        },
                        {
                            "id": "obj_led_board",
                            "label": "Màn Hình Tải Trọng Cánh",
                            "position": [3.8, 0.0, 1.5],
                            "rotation": [0.0, -0.32, 0.0],
                            "parts": [
                                {
                                    "id": "stand_base",
                                    "shape": "rounded_box",
                                    "position": [0.0, 0.14, 0.0],
                                    "scale": [1.8, 0.28, 0.9],
                                    "color": "#334155",
                                },
                                {
                                    "id": "stand_pole",
                                    "shape": "cylinder",
                                    "position": [0.0, 1.0, 0.0],
                                    "scale": [0.16, 1.6, 0.16],
                                    "color": "#475569",
                                },
                            ],
                        },
                        {
                            "id": "obj_compare_house",
                            "label": "Nhà 2 Tầng So Sánh",
                            "position": [-6.2, 0.0, -1.6],
                            "visible": True,
                            "parts": [
                                {
                                    "shape": "rounded_box",
                                    "position": [0.0, 2.0, 0.0],
                                    "scale": [3.2, 4.0, 2.8],
                                    "color": "#FDE68A",
                                    "surface": {
                                        "pattern": "bricks",
                                        "baseColor": "#FDE68A",
                                        "accentColor": "#D97706",
                                        "scale": 1.4,
                                    },
                                },
                                {
                                    "shape": "cone",
                                    "position": [0.0, 4.8, 0.0],
                                    "rotation": [0.0, 0.7854, 0.0],
                                    "scale": [2.7, 1.7, 2.7],
                                    "color": "#DC2626",
                                },
                            ],
                        },
                    ],
                    "modifiers": [
                        {
                            "id": "mod_wing_flex",
                            "kind": "flex_bend",
                            "targetObjectId": "obj_aircraft",
                            "triggerNorm": 0.05,
                            "durationNorm": 0.85,
                            "maxBendY": 2.9,
                            "axis": "x",
                            "snapBack": False,
                        },
                        {
                            "id": "mod_led_load",
                            "kind": "diegetic_screen",
                            "targetObjectId": "obj_led_board",
                            "screenTitle": "TẢI CÁNH",
                            "fromValue": 100.0,
                            "toValue": 150.0,
                            "unit": "%",
                            "maxGauge": 150.0,
                            "countdownDots": 3,
                            "beaconAlarm": True,
                            "mode": "gauge",
                        },
                        {
                            "id": "mod_house_ruler",
                            "kind": "scale_ruler_compare",
                            "targetObjectId": "obj_compare_house",
                            "rulerHeight": 4.4,
                            "rulerLabel": "7 m",
                            "rulerOrientation": "vertical",
                            "rulerOffset": [2.2, 0.0, 0.8],
                        },
                        {
                            "id": "mod_wing_crack",
                            "kind": "crack_spread",
                            "targetObjectId": "obj_aircraft",
                            "triggerNorm": 0.25,
                            "durationNorm": 0.65,
                            "crackColor": "#18181D",
                            "crackLength": 2.1,
                            "crackOffset": [1.8, 0.45, 0.3],
                        },
                    ],
                },
                {
                    "id": "zone_aerial_sky",
                    "name": "Bầu Trời Khí Động Học",
                    "ambienceBed": "wind_canyon",
                    "topology": {
                        "type": "aerial_void",
                        "dimensions": [24.0, 14.0, 24.0],
                        "floatingElements": [
                            {
                                "kind": "cloud",
                                "count": 14,
                                "color": "#FFFFFF",
                                "accentColor": "#E0F2FE",
                                "spread": [22.0, 10.0, 22.0],
                                "speed": 1.2,
                                "seed": 77,
                            },
                            {
                                "kind": "island",
                                "count": 3,
                                "color": "#4ADE80",
                                "accentColor": "#92400E",
                                "spread": [16.0, 4.0, 14.0],
                                "speed": 0.35,
                                "seed": 99,
                            },
                        ],
                    },
                    "atmosphere": {
                        "skyTop": "#0284C7",
                        "skyHorizon": "#7DD3FC",
                        "skyBottom": "#E0F2FE",
                        "fogColor": "#BAE6FD",
                        "fogDensity": 0.005,
                        "ambientParticles": "none",
                    },
                    "objects3D": [
                        {
                            "id": "obj_sky_plane",
                            "label": "Máy Bay Đang Bay",
                            "position": [0.0, 1.2, 0.0],
                            "parts": [
                                {
                                    "shape": "capsule",
                                    "position": [0.0, 0.0, 0.0],
                                    "rotation": [1.5708, 0.0, 0.0],
                                    "scale": [0.75, 2.4, 0.75],
                                    "color": "#F8FAFC",
                                },
                                {
                                    "shape": "box",
                                    "position": [-2.8, 0.0, 0.0],
                                    "scale": [4.8, 0.18, 1.05],
                                    "color": "#E2E8F0",
                                    "flexRole": "left_wing",
                                },
                                {
                                    "shape": "box",
                                    "position": [2.8, 0.0, 0.0],
                                    "scale": [4.8, 0.18, 1.05],
                                    "color": "#E2E8F0",
                                    "flexRole": "right_wing",
                                },
                            ],
                        }
                    ],
                    "modifiers": [
                        {
                            "id": "mod_lift_arrows",
                            "kind": "force_arrows_3d",
                            "targetObjectId": "obj_sky_plane",
                            "arrowColor": "#FACC15",
                            "arrowCount": 6,
                            "arrowLabel": "LỰC NÂNG",
                            "arrowPoints": [
                                [-2.5, -1.2, 0.0],
                                [-1.8, 0.2, 0.0],
                                [-1.5, 1.8, 0.0],
                                [1.5, 1.8, 0.0],
                                [1.8, 0.2, 0.0],
                                [2.5, -1.2, 0.0],
                            ],
                        }
                    ],
                },
                {
                    "id": "zone_cabin",
                    "name": "Khoang Hành Khách Nhìn Ra Cánh",
                    "ambienceBed": "wind_canyon",
                    "topology": {
                        "type": "windowed_interior",
                        "dimensions": [8.0, 5.2, 10.0],
                        "openings": [
                            {
                                "wall": "back",
                                "shape": "oval",
                                "position": [0.0, 2.35],
                                "size": [1.9, 2.4],
                                "frameColor": "#CBD5E1",
                                "mullions": 0,
                            }
                        ],
                        "floorSurface": {
                            "pattern": "tiles",
                            "baseColor": "#1E3A5F",
                            "accentColor": "#334155",
                        },
                        "wallSurface": {
                            "pattern": "metal_panels",
                            "baseColor": "#E2E8F0",
                            "accentColor": "#CBD5E1",
                        },
                        "exteriorScrollSpeed": 4.2,
                        "exteriorSkyTop": "#0284C7",
                        "exteriorSkyHorizon": "#E0F2FE",
                    },
                    "atmosphere": {
                        "skyTop": "#0284C7",
                        "skyHorizon": "#BAE6FD",
                        "skyBottom": "#F0F9FF",
                        "fogColor": "#E0F2FE",
                        "fogDensity": 0.002,
                        "ambientParticles": "none",
                    },
                    "objects3D": [
                        {
                            "id": "obj_seat_6a",
                            "label": "Ghế Hành Khách 6A",
                            "position": [0.0, 0.0, 0.6],
                            "diegeticBrandSlot": "6A",
                            "parts": [
                                {
                                    "shape": "rounded_box",
                                    "position": [0.0, 0.9, 0.0],
                                    "scale": [1.65, 1.85, 0.42],
                                    "color": "#1D4ED8",
                                },
                                {
                                    "shape": "rounded_box",
                                    "position": [0.0, 0.32, 0.55],
                                    "scale": [1.65, 0.35, 1.1],
                                    "color": "#1E40AF",
                                },
                            ],
                        }
                    ],
                    "modifiers": [],
                },
            ]
        },
        "cast": [
            {
                "id": "char_engineer",
                "name": "Kỹ sư Minh",
                "role": "protagonist",
                "gender": "male",
                "skinTone": "#F4C9A8",
                "hairStyle": "short",
                "hairColor": "#1E1B18",
                "headgear": "hard_hat",
                "outfitStyle": "worker_vest",
                "primaryColor": "#1D4ED8",
                "secondaryColor": "#F8FAFC",
                "accentColor": "#FACC15",
                "voiceId": "vi-VN-NamMinhNeural",
            },
            {
                "id": "char_passenger",
                "name": "Hành khách Linh",
                "role": "secondary",
                "gender": "female",
                "skinTone": "#F6D0B4",
                "hairStyle": "long",
                "hairColor": "#2A1F1D",
                "headgear": "none",
                "outfitStyle": "casual_street",
                "primaryColor": "#EC4899",
                "secondaryColor": "#FFFFFF",
                "accentColor": "#FACC15",
                "voiceId": "vi-VN-HoaiMyNeural",
            },
        ],
        "beats": [
            {
                "beatId": "b1",
                "beatIndex": 0,
                "zoneId": "zone_hangar",
                "durationSec": 2.6,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Trong nhà thử nghiệm khổng lồ, kỹ sư kéo cong đôi cánh máy bay lên tận trời.",
                },
                "camera": {
                    "shotType": "crane_wide_3d",
                    "fromPos": [-5.2, 5.4, 11.2],
                    "toPos": [-2.8, 4.4, 9.4],
                    "fromTarget": [0.0, 2.0, -1.6],
                    "toTarget": [0.0, 2.2, -1.6],
                    "fov": 44.0,
                },
                "staging": [
                    {
                        "characterId": "char_engineer",
                        "position": [2.2, 0.0, 2.4],
                        "expression": "calm_smile",
                        "gazeTarget": "up",
                    }
                ],
                "activeModifiers": ["mod_wing_flex"],
                "sfx": [{"kind": "hydraulic_tension", "atNorm": 0.1}],
                "bgmMood": "explainer_bright",
            },
            {
                "beatId": "b2",
                "beatIndex": 1,
                "zoneId": "zone_hangar",
                "durationSec": 2.5,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Bảng điện tử nhảy vọt từ một trăm phần trăm lên ngưỡng cực hạn một trăm năm mươi phần trăm.",
                },
                "camera": {
                    "shotType": "diegetic_screen_push",
                    "fromPos": [2.0, 2.55, 6.8],
                    "toPos": [2.4, 2.45, 5.7],
                    "fromTarget": [3.8, 2.35, 1.5],
                    "toTarget": [3.8, 2.35, 1.5],
                    "fov": 44.0,
                },
                "staging": [],
                "activeModifiers": ["mod_led_load", "mod_wing_flex"],
                "sfx": [{"kind": "digital_tick_rise", "atNorm": 0.15}, {"kind": "alarm_soft_beep", "atNorm": 0.72}],
                "bgmMood": "tension_build",
            },
            {
                "beatId": "b3",
                "beatIndex": 2,
                "zoneId": "zone_hangar",
                "durationSec": 2.6,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Đầu cánh uốn vút lên cao hơn bảy mét, ngang hẳn nóc một căn nhà hai tầng.",
                },
                "camera": {
                    "shotType": "scale_compare_3d",
                    "fromPos": [-3.6, 3.4, 11.4],
                    "toPos": [-3.2, 3.2, 10.2],
                    "fromTarget": [-4.0, 2.4, -1.4],
                    "toTarget": [-3.9, 2.5, -1.4],
                    "fov": 46.0,
                },
                "staging": [],
                "activeModifiers": ["mod_wing_flex", "mod_house_ruler"],
                "topPillLabel": "HƠN 7 MÉT",
                "sfx": [{"kind": "wind_whoosh_soft", "atNorm": 0.1}],
                "bgmMood": "explainer_bright",
            },
            {
                "beatId": "b4",
                "beatIndex": 3,
                "zoneId": "zone_hangar",
                "durationSec": 2.7,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Nếu cánh cứng đờ như cây bút chì này, chỉ cần một cơn gió giật là gãy đôi ngay lập tức.",
                },
                "camera": {
                    "shotType": "character_two_hand_demo",
                    "fromPos": [2.2, 1.75, 6.6],
                    "toPos": [2.2, 1.72, 5.8],
                    "fromTarget": [2.2, 1.5, 2.4],
                    "toTarget": [2.2, 1.5, 2.4],
                    "fov": 40.0,
                },
                "staging": [
                    {
                        "characterId": "char_engineer",
                        "position": [2.2, 0.0, 2.4],
                        "expression": "wide_shock",
                        "gazeTarget": "prop",
                        "twoHandAction": {
                            "kind": "snap_in_half",
                            "propSvg": _PENCIL_SVG,
                            "propLabel": "Bút chì cứng",
                            "propColor": "#FACC15",
                            "triggerNorm": 0.35,
                            "durationNorm": 0.45,
                        },
                    }
                ],
                "activeModifiers": ["mod_wing_crack"],
                "sfx": [{"kind": "pencil_snap_crack", "atNorm": 0.52}],
                "bgmMood": "explainer_bright",
            },
            {
                "beatId": "b5",
                "beatIndex": 4,
                "zoneId": "zone_aerial_sky",
                "durationSec": 2.4,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Nhờ độ dẻo hoàn hảo, luồng khí nâng trải đều giúp máy bay lướt êm qua vùng nhiễu động.",
                },
                "camera": {
                    "shotType": "explainer_diagram_3d",
                    "fromPos": [0.0, 3.2, 9.6],
                    "toPos": [2.2, 2.8, 8.2],
                    "fromTarget": [0.0, 1.2, 0.0],
                    "toTarget": [0.0, 1.2, 0.0],
                    "fov": 44.0,
                },
                "staging": [],
                "activeModifiers": ["mod_lift_arrows"],
                "sfx": [{"kind": "wind_whoosh_soft", "atNorm": 0.12}],
                "bgmMood": "triumph_warm",
            },
            {
                "beatId": "b6",
                "beatIndex": 5,
                "zoneId": "zone_cabin",
                "durationSec": 2.6,
                "speech": {
                    "mode": "dialogue",
                    "speakerId": "char_passenger",
                    "lipSyncTargetId": "char_passenger",
                    "text": "Trời ơi, cánh ngoài cửa sổ rung lên như thước nhựa vậy!",
                },
                "camera": {
                    "shotType": "character_reaction",
                    "fromPos": [0.0, 2.0, 4.4],
                    "toPos": [0.2, 2.1, 3.8],
                    "fromTarget": [0.0, 1.9, 0.4],
                    "toTarget": [0.0, 1.9, 0.4],
                    "fov": 40.0,
                },
                "staging": [
                    {
                        "characterId": "char_passenger",
                        "position": [0.0, 0.0, 1.0],
                        "expression": "nervous_wavy",
                        "faceTint": "sick_green",
                        "attachSlot": "seated",
                        "seatbelt": True,
                        "gazeTarget": "left",
                    }
                ],
                "activeModifiers": [],
                "transitionType": "iris_wipe",
                "sfx": [{"kind": "ruler_twang", "atNorm": 0.25}],
                "bgmMood": "triumph_warm",
            },
        ],
    }


def build_demo_deep_ocean_v7(channel_brand: str = "YTBER") -> Dict[str, Any]:
    """Demo 2: Abyssal Submarine — `aerial_void` underwater + `extrude_svg` hull + `crack_spread`."""
    return {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "demo_deep_ocean_v7",
        "title": "Áp Suất 3.800 Mét Dưới Đáy Đại Dương",
        "genre": "explainer_ocean",
        "pacingMode": "fast_viral",
        "bgmPack": "mystery_tense",
        "channelBrand": channel_brand,
        "lockedNarratorVoice": "vi-VN-NamMinhNeural",
        "fps": 30,
        "width": 1080,
        "height": 1920,
        "world": {
            "zones": [
                {
                    "id": "zone_abyss",
                    "name": "Đáy Biển Sâu 3.800m",
                    "ambienceBed": "eerie_house_drone",
                    "topology": {
                        "type": "aerial_void",
                        "dimensions": [26.0, 16.0, 26.0],
                        "floatingElements": [
                            {
                                "kind": "bubble",
                                "count": 26,
                                "color": "#BAE6FD",
                                "accentColor": "#38BDF8",
                                "spread": [20.0, 14.0, 20.0],
                                "speed": 1.1,
                                "seed": 202,
                            }
                        ],
                    },
                    "atmosphere": {
                        "skyTop": "#082F49",
                        "skyHorizon": "#0C4A6E",
                        "skyBottom": "#020617",
                        "fogColor": "#0C4A6E",
                        "fogDensity": 0.014,
                        "sunDirection": [4.0, 16.0, 6.0],
                        "sunColor": "#7DD3FC",
                        "sunIntensity": 1.45,
                        "hemiSkyColor": "#38BDF8",
                        "hemiGroundColor": "#0F172A",
                        "ambientParticles": "bubbles",
                        "particleColor": "#BAE6FD",
                        "particleOpacity": 0.24,
                    },
                    "objects3D": [
                        {
                            "id": "obj_submarine",
                            "label": "Tàu Lặn Thân Đùn 3D",
                            "position": [0.0, 1.4, -1.0],
                            "diegeticBrandSlot": "SUB-09",
                            "parts": [
                                {
                                    "id": "sub_hull_extrude",
                                    "shape": "extrude_svg",
                                    "position": [0.0, 0.0, 0.0],
                                    "scale": [1.1, 1.1, 1.1],
                                    "color": "#FACC15",
                                    "svgPath": _SUBMARINE_EXTRUDE_PATH,
                                    "depth": 1.4,
                                    "bevel": 0.08,
                                },
                                {
                                    "id": "sub_viewport",
                                    "shape": "sphere",
                                    "position": [2.25, 0.0, 0.0],
                                    "scale": [0.65, 0.65, 0.65],
                                    "color": "#38BDF8",
                                },
                            ],
                        },
                        {
                            "id": "obj_pressure_led",
                            "label": "Đồng Hồ Áp Suất Đáy Biển",
                            "position": [3.4, 0.2, 1.6],
                            "rotation": [0.0, -0.35, 0.0],
                            "parts": [
                                {
                                    "shape": "rounded_box",
                                    "position": [0.0, 0.14, 0.0],
                                    "scale": [1.6, 0.28, 0.8],
                                    "color": "#1E293B",
                                }
                            ],
                        },
                    ],
                    "modifiers": [
                        {
                            "id": "mod_hull_crack",
                            "kind": "crack_spread",
                            "targetObjectId": "obj_submarine",
                            "triggerNorm": 0.1,
                            "durationNorm": 0.8,
                            "crackColor": "#18181D",
                            "crackLength": 2.4,
                            "crackOffset": [0.2, 0.1, 0.85],
                        },
                        {
                            "id": "mod_depth_ruler",
                            "kind": "scale_ruler_compare",
                            "targetObjectId": "obj_submarine",
                            "rulerHeight": 4.6,
                            "rulerLabel": "3.800 m",
                            "rulerOrientation": "vertical",
                            "rulerOffset": [-3.4, -1.0, 0.0],
                        },
                        {
                            "id": "mod_pressure_screen",
                            "kind": "diegetic_screen",
                            "targetObjectId": "obj_pressure_led",
                            "screenTitle": "ÁP SUẤT",
                            "fromValue": 120.0,
                            "toValue": 380.0,
                            "unit": " ATM",
                            "maxGauge": 400.0,
                            "beaconAlarm": True,
                            "mode": "gauge",
                        },
                    ],
                }
            ]
        },
        "cast": [
            {
                "id": "char_diver",
                "name": "Thuyền trưởng Hải",
                "role": "protagonist",
                "gender": "male",
                "skinTone": "#F0C4A0",
                "hairStyle": "short",
                "hairColor": "#18181D",
                "headgear": "cap",
                "outfitStyle": "worker_vest",
                "primaryColor": "#0369A1",
                "secondaryColor": "#F8FAFC",
                "accentColor": "#FACC15",
                "voiceId": "vi-VN-NamMinhNeural",
            }
        ],
        "beats": [
            {
                "beatId": "o1",
                "beatIndex": 0,
                "zoneId": "zone_abyss",
                "durationSec": 2.5,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Ở độ sâu ba nghìn tám trăm mét dưới đáy đại dương, con tàu lặn phải gánh áp suất khủng khiếp.",
                },
                "camera": {
                    "shotType": "scale_compare_3d",
                    "fromPos": [-1.8, 2.4, 9.8],
                    "toPos": [-0.8, 2.0, 8.4],
                    "fromTarget": [-0.4, 1.4, -1.0],
                    "toTarget": [-0.4, 1.4, -1.0],
                    "fov": 44.0,
                },
                "staging": [],
                "activeModifiers": ["mod_depth_ruler"],
                "topPillLabel": "3.800 MÉT",
                "sfx": [{"kind": "water_bubble_deep", "atNorm": 0.1}],
                "bgmMood": "mystery_tense",
            },
            {
                "beatId": "o2",
                "beatIndex": 1,
                "zoneId": "zone_abyss",
                "durationSec": 2.4,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Đồng hồ áp suất đỏ rực vọt lên ba trăm tám mươi lần khí quyển bình thường.",
                },
                "camera": {
                    "shotType": "diegetic_screen_push",
                    "fromPos": [2.2, 2.2, 5.8],
                    "toPos": [3.0, 2.0, 4.3],
                    "fromTarget": [3.4, 2.0, 1.6],
                    "toTarget": [3.4, 2.0, 1.6],
                    "fov": 38.0,
                },
                "staging": [],
                "activeModifiers": ["mod_pressure_screen"],
                "sfx": [{"kind": "alarm_soft_beep", "atNorm": 0.4}],
                "bgmMood": "tension_build",
            },
            {
                "beatId": "o3",
                "beatIndex": 2,
                "zoneId": "zone_abyss",
                "durationSec": 2.5,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Một vết nứt siêu nhỏ lan dọc vỏ thép chỉ trong tích tắc dưới áp lực khổng lồ.",
                },
                "camera": {
                    "shotType": "macro_detail_3d",
                    "fromPos": [0.4, 1.8, 7.2],
                    "toPos": [0.2, 1.6, 5.8],
                    "fromTarget": [0.2, 1.4, -1.0],
                    "toTarget": [0.2, 1.4, -1.0],
                    "fov": 42.0,
                    "shakeIntensity": 0.08,
                },
                "staging": [],
                "activeModifiers": ["mod_hull_crack"],
                "sfx": [{"kind": "pencil_snap_crack", "atNorm": 0.5}],
                "bgmMood": "tension_build",
            },
            {
                "beatId": "o4",
                "beatIndex": 3,
                "zoneId": "zone_abyss",
                "durationSec": 2.6,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Hãy tưởng tượng vỏ tàu bị bóp nghẹt mạnh như ép nát một lon nhôm rỗng.",
                },
                "camera": {
                    "shotType": "character_two_hand_demo",
                    "fromPos": [-2.2, 1.85, 5.2],
                    "toPos": [-2.2, 1.85, 4.5],
                    "fromTarget": [-2.2, 1.65, 2.2],
                    "toTarget": [-2.2, 1.65, 2.2],
                    "fov": 36.0,
                },
                "staging": [
                    {
                        "characterId": "char_diver",
                        "position": [-2.2, 0.0, 2.2],
                        "expression": "nervous_wavy",
                        "gazeTarget": "prop",
                        "twoHandAction": {
                            "kind": "hold_and_squeeze",
                            "propSvg": _RULER_SVG,
                            "propLabel": "Vỏ chịu lực",
                            "propColor": "#38BDF8",
                            "triggerNorm": 0.25,
                            "durationNorm": 0.55,
                        },
                    }
                ],
                "activeModifiers": [],
                "transitionType": "iris_wipe",
                "sfx": [{"kind": "hydraulic_tension", "atNorm": 0.25}],
                "bgmMood": "mystery_tense",
            },
        ],
    }


def build_demo_saigon_alley_v7(channel_brand: str = "YTBER") -> Dict[str, Any]:
    """Demo 3: Saigon Alley — `corridor_tunnel` + `along_path` shophouses + `open_horizon`."""
    return {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "demo_saigon_alley_v7",
        "title": "Bí Mật Con Hẻm Phở Sáng Sài Gòn",
        "genre": "slice_of_life",
        "pacingMode": "fast_viral",
        "bgmPack": "explainer_bright",
        "channelBrand": channel_brand,
        "lockedNarratorVoice": "vi-VN-NamMinhNeural",
        "fps": 30,
        "width": 1080,
        "height": 1920,
        "world": {
            "zones": [
                {
                    "id": "zone_alley",
                    "name": "Hẻm Nhỏ Sài Gòn Sáng Sớm",
                    "ambienceBed": "city_traffic_distant",
                    "topology": {
                        "type": "corridor_tunnel",
                        "dimensions": [7.2, 6.2, 22.0],
                        "bayCount": 6,
                        "bayLength": 3.4,
                        "floorSurface": {
                            "pattern": "road_asphalt",
                            "baseColor": "#475569",
                            "accentColor": "#94A3B8",
                            "scale": 1.4,
                        },
                        "wallSurface": {
                            "pattern": "bricks",
                            "baseColor": "#FEF3C7",
                            "accentColor": "#D97706",
                            "scale": 1.5,
                        },
                    },
                    "atmosphere": {
                        "skyTop": "#38BDF8",
                        "skyHorizon": "#FDE68A",
                        "skyBottom": "#FEF3C7",
                        "fogColor": "#FDE68A",
                        "fogDensity": 0.005,
                        "sunDirection": [6.0, 15.0, 8.0],
                        "sunColor": "#FFF7ED",
                        "sunIntensity": 1.7,
                        "ambientParticles": "none",
                    },
                    "objects3D": [
                        {
                            "id": "obj_shophouse_row",
                            "label": "Dãy Nhà Phố Nhân Bản",
                            "position": [-3.6, 0.0, 0.0],
                            "parts": [
                                {
                                    "shape": "rounded_box",
                                    "position": [0.0, 2.2, 0.0],
                                    "scale": [1.8, 4.4, 2.8],
                                    "color": "#FDE68A",
                                },
                                {
                                    "shape": "box",
                                    "position": [1.05, 2.4, 0.0],
                                    "scale": [0.7, 0.25, 2.6],
                                    "color": "#DC2626",
                                    "surface": {
                                        "pattern": "striped_awning",
                                        "baseColor": "#DC2626",
                                        "accentColor": "#FFFFFF",
                                    },
                                },
                            ],
                            "instanceRule": {
                                "mode": "along_path",
                                "count": 5,
                                "pathPoints": [
                                    [-3.6, 0.0, 2.0],
                                    [-3.6, 0.0, -1.6],
                                    [-3.6, 0.0, -5.2],
                                    [-3.6, 0.0, -8.8],
                                    [-3.6, 0.0, -12.4],
                                ],
                                "seed": 11,
                            },
                        },
                        {
                            "id": "obj_sign_pho",
                            "label": "Biển Hiệu Phở Bò",
                            "position": [-1.25, 3.3, -3.4],
                            "parts": [
                                {
                                    "shape": "plane_svg",
                                    "position": [0.0, 0.0, 0.0],
                                    "scale": [2.0, 0.85, 0.1],
                                    "svgMarkup": _PHO_SIGN_SVG,
                                }
                            ],
                        },
                        {
                            "id": "obj_sign_cafe",
                            "label": "Biển Hiệu Cà Phê Sữa Đá",
                            "position": [1.25, 3.1, -5.8],
                            "parts": [
                                {
                                    "shape": "plane_svg",
                                    "position": [0.0, 0.0, 0.0],
                                    "scale": [2.1, 0.88, 0.1],
                                    "svgMarkup": _CAFE_SIGN_SVG,
                                }
                            ],
                        },
                    ],
                    "modifiers": [],
                },
                {
                    "id": "zone_boulevard",
                    "name": "Đại Lộ Sài Gòn Rực Nắng",
                    "ambienceBed": "city_traffic_distant",
                    "topology": {
                        "type": "open_horizon",
                        "dimensions": [30.0, 12.0, 30.0],
                        "groundStyle": "road_marked",
                        "horizonProfile": "city_skyline",
                        "floorSurface": {
                            "pattern": "road_asphalt",
                            "baseColor": "#475569",
                            "accentColor": "#FACC15",
                        },
                    },
                    "atmosphere": {
                        "skyTop": "#0284C7",
                        "skyHorizon": "#BAE6FD",
                        "skyBottom": "#FEF9C3",
                        "fogColor": "#E0F2FE",
                        "fogDensity": 0.004,
                        "ambientParticles": "pollen",
                        "particleOpacity": 0.16,
                    },
                    "objects3D": [],
                    "modifiers": [],
                },
            ]
        },
        "cast": [
            {
                "id": "char_vendor",
                "name": "Cô Ba Phở",
                "role": "protagonist",
                "gender": "female",
                "skinTone": "#F4C9A8",
                "hairStyle": "bun",
                "hairColor": "#1E1B18",
                "headgear": "none",
                "outfitStyle": "casual_street",
                "primaryColor": "#DC2626",
                "secondaryColor": "#FEF08A",
                "accentColor": "#FACC15",
                "voiceId": "vi-VN-HoaiMyNeural",
            },
            {
                "id": "char_guest",
                "name": "Anh Tuấn",
                "role": "secondary",
                "gender": "male",
                "skinTone": "#E8B796",
                "hairStyle": "short",
                "hairColor": "#1E1B18",
                "headgear": "cap",
                "outfitStyle": "casual_street",
                "primaryColor": "#0EA5E9",
                "secondaryColor": "#FFFFFF",
                "accentColor": "#FACC15",
                "voiceId": "vi-VN-NamMinhNeural",
            },
        ],
        "beats": [
            {
                "beatId": "s1",
                "beatIndex": 0,
                "zoneId": "zone_alley",
                "durationSec": 2.4,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Sáu giờ sáng, con hẻm nhỏ Sài Gòn đã nghi ngút khói phở bò và cà phê sữa đá.",
                },
                "camera": {
                    "shotType": "crane_wide_3d",
                    "fromPos": [0.0, 3.8, 7.6],
                    "toPos": [0.0, 2.8, 4.4],
                    "fromTarget": [0.0, 2.2, -5.0],
                    "toTarget": [0.0, 2.2, -5.0],
                    "fov": 46.0,
                },
                "staging": [],
                "activeModifiers": [],
                "sfx": [{"kind": "wind_whoosh_soft", "atNorm": 0.1}],
                "bgmMood": "explainer_bright",
            },
            {
                "beatId": "s2",
                "beatIndex": 1,
                "zoneId": "zone_alley",
                "durationSec": 2.6,
                "speech": {
                    "mode": "dialogue",
                    "speakerId": "char_vendor",
                    "lipSyncTargetId": "char_vendor",
                    "text": "Phở nóng vừa ra lò đây, cầm chắc kẻo bỏng tay nghe con!",
                },
                "camera": {
                    "shotType": "character_two_hand_demo",
                    "fromPos": [0.0, 1.9, 5.2],
                    "toPos": [0.0, 1.9, 4.6],
                    "fromTarget": [0.0, 1.6, 1.4],
                    "toTarget": [0.0, 1.6, 1.4],
                    "fov": 40.0,
                },
                "staging": [
                    {
                        "characterId": "char_vendor",
                        "position": [-0.9, 0.0, 1.4],
                        "expression": "happy_arc",
                        "twoHandAction": {
                            "kind": "pass_to_character",
                            "propSvg": _PHO_BOWL_SVG,
                            "propLabel": "Tô phở nóng",
                            "targetCharacterId": "char_guest",
                            "triggerNorm": 0.25,
                            "durationNorm": 0.55,
                        },
                    },
                    {
                        "characterId": "char_guest",
                        "position": [0.9, 0.0, 1.4],
                        "expression": "calm_smile",
                    },
                ],
                "activeModifiers": [],
                "sfx": [{"kind": "stamp_thud", "atNorm": 0.6}],
                "bgmMood": "triumph_warm",
            },
            {
                "beatId": "s3",
                "beatIndex": 2,
                "zoneId": "zone_boulevard",
                "durationSec": 2.4,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Ngoài đại lộ nắng vàng, nhịp sống thành phố bắt đầu hối hả một ngày mới.",
                },
                "camera": {
                    "shotType": "crane_wide_3d",
                    "fromPos": [-4.0, 4.2, 10.0],
                    "toPos": [2.0, 3.6, 8.2],
                    "fromTarget": [0.0, 1.8, -4.0],
                    "toTarget": [0.0, 1.8, -4.0],
                    "fov": 45.0,
                },
                "staging": [],
                "activeModifiers": [],
                "transitionType": "iris_wipe",
                "sfx": [{"kind": "crowd_cheer_burst", "atNorm": 0.3}],
                "bgmMood": "triumph_warm",
            },
        ],
    }


DEMO_BUILDERS = {
    "demo_wing_test_v7": build_demo_wing_test_v7,
    "demo_deep_ocean_v7": build_demo_deep_ocean_v7,
    "demo_saigon_alley_v7": build_demo_saigon_alley_v7,
}


def list_v7_demos() -> List[Dict[str, Any]]:
    return [
        {
            "id": "demo_wing_test_v7",
            "title": "Thử Nghiệm Bẻ Cong Cánh Máy Bay 150%",
            "topologies": ["enclosed_box", "aerial_void", "windowed_interior"],
            "description": "Hangar dầm thép + Màn LED 100→150% + So sánh nhà 7m + Bẻ gãy bút chì 2 tay + Cửa sổ khoang máy bay.",
        },
        {
            "id": "demo_deep_ocean_v7",
            "title": "Áp Suất 3.800 Mét Dưới Đáy Đại Dương",
            "topologies": ["aerial_void"],
            "description": "Đáy biển sâu + Tàu lặn đùn 3D từ SVG (`extrude_svg`) + Vết nứt lan tỏa (`crack_spread`) + Thước 3.800m.",
        },
        {
            "id": "demo_saigon_alley_v7",
            "title": "Bí Mật Con Hẻm Phở Sáng Sài Gòn",
            "topologies": ["corridor_tunnel", "open_horizon"],
            "description": "Hẻm phố nhân bản (`along_path`) + Biển hiệu Việt Nam + Chuyền tô phở 2 tay + Giọng nữ Hoài My.",
        },
    ]


def get_v7_demo(demo_id: str, channel_brand: str = "YTBER") -> Dict[str, Any]:
    fn = DEMO_BUILDERS.get(demo_id)
    if fn is None:
        raise KeyError(f"Unknown V7 demo: {demo_id}")
    return copy.deepcopy(fn(channel_brand=channel_brand))
