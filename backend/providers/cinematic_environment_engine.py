"""
Multi-Layer Cinematic Environment, Depth-Aware Parallax, Camera & Lighting Engine (YTBER Phase 3).

Implements:
- 6 composable visual depth layers:
  1. Sky / Backdrop (z=0.05)
  2. Distant Background (z=0.20)
  3. Midground Architecture / Terrain (z=0.55)
  4. Environmental Objects & Props (z=0.90)
  5. Foreground Occlusion Framing (z=1.35)
  6. Atmospheric Particles & Dynamic Lighting Overlay
- CameraRig2D supporting 10 narrative camera modes:
  dolly_in, dolly_out, tracking, pan, tilt, crane, orbit, follow,
  focus_transition, dynamic_framing.
- Procedural Environmental Animations:
  rain, snow, fog, smoke, wind, clouds, water, fire, flicker, vegetation.
- Dynamic Lighting:
  ambient, directional, rim, shadows, volumetric, day_night_transition.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Any
import numpy as np
import cv2


CAMERA_MODES = (
    "dolly_in", "dolly_out", "tracking", "pan", "tilt",
    "crane", "orbit", "follow", "focus_transition", "dynamic_framing"
)

WEATHER_EFFECTS = (
    "rain", "snow", "fog", "smoke", "wind",
    "clouds", "water", "fire", "flicker", "vegetation"
)

ENVIRONMENT_PRESETS = (
    "moonlit_village_horror",
    "mountain_battlefield_dawn",
    "bioluminescent_forest_rain",
    "cyber_research_lab_snow",
    "coastal_storm_campfire",
)


@dataclass
class CameraState2D:
    x: float = 0.0
    y: float = 0.0
    zoom: float = 1.0
    rotation_deg: float = 0.0
    focus_depth: float = 0.90   # 0.0..1.5; layers far from focus_depth receive DOF blur
    dof_strength: float = 0.0   # 0.0..1.0


class CameraRig2D:
    """Evaluates narrative-motivated camera trajectories with smooth easing."""

    @staticmethod
    def smootherstep(t: float) -> float:
        c = max(0.0, min(1.0, t))
        return c * c * c * (c * (c * 6.0 - 15.0) + 10.0)

    @classmethod
    def evaluate(
        cls,
        mode: str,
        local_t: float,
        target_x: float = 0.0,
        target_y: float = 0.0
    ) -> CameraState2D:
        s = cls.smootherstep(local_t)
        cam = CameraState2D()

        if mode == "dolly_in":
            cam.zoom = 1.0 + 0.24 * s
            cam.y = -24.0 * s
        elif mode == "dolly_out":
            cam.zoom = 1.24 - 0.24 * s
            cam.y = -24.0 * (1.0 - s)
        elif mode == "tracking":
            cam.x = (s - 0.5) * 260.0
            cam.zoom = 1.06
        elif mode == "pan":
            cam.x = -180.0 + 360.0 * s
            cam.zoom = 1.08
        elif mode == "tilt":
            cam.y = -140.0 + 280.0 * s
            cam.zoom = 1.10
        elif mode == "crane":
            cam.y = 110.0 - 240.0 * s
            cam.x = -70.0 + 140.0 * s
            cam.zoom = 1.16 - 0.14 * s
        elif mode == "orbit":
            ang = local_t * math.pi * 2.0
            cam.x = math.sin(ang) * 140.0
            cam.y = math.cos(ang) * 35.0
            cam.zoom = 1.08 + 0.05 * math.sin(ang)
            cam.rotation_deg = math.sin(ang) * 2.2
        elif mode == "follow":
            cam.x = target_x * 0.85
            cam.y = target_y * 0.4
            cam.zoom = 1.12
        elif mode == "focus_transition":
            cam.zoom = 1.05 + 0.10 * s
            cam.focus_depth = 0.25 + 1.05 * s  # rack focus from background to foreground
            cam.dof_strength = 0.85
        elif mode == "dynamic_framing":
            cam.x = math.sin(s * math.pi) * 90.0
            cam.y = -math.sin(s * math.pi) * 40.0
            cam.zoom = 1.04 + 0.16 * s
            cam.rotation_deg = math.sin(s * math.pi) * 3.0
        else:
            cam.zoom = 1.0 + 0.12 * s

        return cam


class CinematicEnvironmentEngine:
    """
    Renders rich 6-layer animated 2.5D environments with depth-coupled parallax,
    environmental animations (rain/snow/fog/smoke/wind/clouds/water/fire/flicker/vegetation),
    and dynamic lighting (ambient, directional, rim, shadows, volumetric, day/night).
    """

    @staticmethod
    def _lerp_color(c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
        u = max(0.0, min(1.0, t))
        return (
            int(c1[0] + (c2[0] - c1[0]) * u),
            int(c1[1] + (c2[1] - c1[1]) * u),
            int(c1[2] + (c2[2] - c1[2]) * u),
        )

    @classmethod
    def render_scene_frame(
        cls,
        width: int,
        height: int,
        preset: str,
        camera_mode: str,
        local_t: float,
        global_t: float,
        effects: Optional[List[str]] = None,
        day_night_progress: float = 0.0,  # 0=night/initial, 1=dawn/day
        target_offset: Tuple[float, float] = (0.0, 0.0)
    ) -> Tuple[np.ndarray, CameraState2D]:
        cam = CameraRig2D.evaluate(camera_mode, local_t, target_offset[0], target_offset[1])
        active_fx = set(effects or [])

        # Allocate BGR frame
        frame = np.zeros((height, width, 3), dtype=np.uint8)

        # -----------------------------------------------------------------
        # LAYER 1: SKY / BACKDROP + DAY/NIGHT TRANSITION + MOVING CLOUDS (z=0.05)
        # -----------------------------------------------------------------
        if preset == "mountain_battlefield_dawn":
            top_n, bot_n = (30, 18, 12), (70, 45, 35)
            top_d, bot_d = (140, 80, 40), (90, 180, 250)
        elif preset == "bioluminescent_forest_rain":
            top_n, bot_n = (22, 14, 6), (48, 42, 14)
            top_d, bot_d = (70, 55, 20), (110, 125, 50)
        elif preset == "cyber_research_lab_snow":
            top_n, bot_n = (34, 16, 10), (75, 42, 18)
            top_d, bot_d = (95, 58, 26), (145, 110, 62)
        elif preset == "coastal_storm_campfire":
            top_n, bot_n = (28, 16, 10), (62, 34, 24)
            top_d, bot_d = (110, 65, 38), (150, 125, 95)
        else:  # moonlit_village_horror
            top_n, bot_n = (16, 8, 8), (38, 22, 20)
            top_d, bot_d = (68, 48, 36), (120, 100, 90)

        sky_top = cls._lerp_color(top_n, top_d, day_night_progress)
        sky_bot = cls._lerp_color(bot_n, bot_d, day_night_progress)
        ys = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
        grad = (np.array(sky_top, dtype=np.float32) * (1.0 - ys) + np.array(sky_bot, dtype=np.float32) * ys)
        frame[:, :, :] = np.broadcast_to(grad, (height, width, 3)).astype(np.uint8)

        # Celestial Sun / Moon with directional light anchor
        px_sky = int(-cam.x * 0.08)
        py_sky = int(-cam.y * 0.06)
        moon_x = int(width * 0.74) + px_sky
        moon_y = int(height * (0.20 - 0.06 * day_night_progress)) + py_sky
        cel_color = (180, 235, 255) if day_night_progress > 0.5 else (210, 240, 254)
        for rad, alpha in ((140, 0.14), (85, 0.25), (42, 0.92)):
            ov = frame.copy()
            cv2.circle(ov, (moon_x, moon_y), rad, cel_color, -1, cv2.LINE_AA)
            cv2.addWeighted(ov, alpha, frame, 1.0 - alpha, 0, frame)

        # Moving Clouds
        if "clouds" in active_fx or True:
            ov = frame.copy()
            for idx in range(5):
                cx = int(((idx * 310 + global_t * (18 + idx * 5)) % (width + 360)) - 180) + px_sky
                cy = int(height * (0.12 + (idx % 3) * 0.07)) + py_sky
                cv2.ellipse(ov, (cx, cy), (145, 34), 0, 0, 360, (130, 145, 170), -1, cv2.LINE_AA)
            cv2.addWeighted(ov, 0.22, frame, 0.78, 0, frame)

        # -----------------------------------------------------------------
        # LAYER 2: DISTANT MOUNTAINS / HORIZON (z=0.20 parallax)
        # -----------------------------------------------------------------
        px_bg = int(-cam.x * 0.22)
        py_bg = int(-cam.y * 0.16)
        mtn_y = int(height * 0.56) + py_bg
        mtn_pts = np.array([
            [-200 + px_bg, height],
            [-200 + px_bg, mtn_y],
            [int(width * 0.16) + px_bg, mtn_y - 210],
            [int(width * 0.42) + px_bg, mtn_y - 95],
            [int(width * 0.68) + px_bg, mtn_y - 245],
            [int(width * 0.94) + px_bg, mtn_y - 135],
            [width + 260 + px_bg, mtn_y - 50],
            [width + 260 + px_bg, height],
        ], dtype=np.int32)
        cv2.fillPoly(frame, [mtn_pts], cls._lerp_color((28, 22, 18), (78, 62, 48), day_night_progress), cv2.LINE_AA)

        # Optional DOF blur on background during focus_transition
        if cam.dof_strength > 0.2 and abs(cam.focus_depth - 0.20) > 0.35:
            k = 9
            frame = cv2.GaussianBlur(frame, (k, k), 0)

        # -----------------------------------------------------------------
        # LAYER 3: MIDGROUND TERRAIN, ARCHITECTURE, WATER & VEGETATION (z=0.55)
        # -----------------------------------------------------------------
        px_mid = int(-cam.x * 0.58)
        py_mid = int(-cam.y * 0.42)
        ground_y = int(height * 0.74) + py_mid

        # Ground plane
        cv2.rectangle(frame, (0, ground_y), (width, height), cls._lerp_color((18, 22, 16), (40, 52, 34), day_night_progress), -1)

        if "water" in active_fx or preset == "coastal_storm_campfire":
            water_top = ground_y - 45
            cv2.rectangle(frame, (0, water_top), (width, ground_y + 90), (54, 34, 16), -1)
            for r in range(14):
                wy = water_top + r * 9
                wave_shift = int(math.sin(global_t * 3.5 + r * 0.8) * 32) + px_mid // 2
                cv2.line(frame, (max(0, 80 + wave_shift), wy), (min(width, width - 80 + wave_shift), wy), (140, 180, 210), 2, cv2.LINE_AA)

        # Midground Architectural Hero Structure per preset
        if preset == "moonlit_village_horror":
            hx, hy = int(width * 0.50) + px_mid, ground_y
            cv2.rectangle(frame, (hx - 170, hy - 220), (hx + 170, hy), (18, 16, 24), -1)
            roof = np.array([[hx - 230, hy - 205], [hx, hy - 340], [hx + 230, hy - 205]], dtype=np.int32)
            cv2.fillPoly(frame, [roof], (12, 12, 18), cv2.LINE_AA)
            # Flickering warm window light
            flk = 0.65 + 0.35 * math.sin(global_t * 14.0) if "flicker" in active_fx else 0.85
            win_col = (int(45 * flk), int(140 * flk), int(245 * flk))
            cv2.rectangle(frame, (hx - 48, hy - 145), (hx + 48, hy - 55), win_col, -1)
            cv2.rectangle(frame, (hx - 48, hy - 145), (hx + 48, hy - 55), (10, 10, 14), 4)
        elif preset == "cyber_research_lab_snow":
            for b in range(5):
                bx = int(width * (0.12 + b * 0.2)) + px_mid
                bh = 240 + (b % 3) * 90
                cv2.rectangle(frame, (bx - 55, ground_y - bh), (bx + 55, ground_y), (34, 24, 20), -1)
                cv2.rectangle(frame, (bx - 42, ground_y - bh + 24), (bx + 42, ground_y - bh + 44), (245, 200, 40), -1)
        elif preset == "mountain_battlefield_dawn":
            # Fortified sandbag parapet & banner pole
            for s in range(7):
                sx = int(width * 0.14 + s * 120) + px_mid
                cv2.ellipse(frame, (sx, ground_y - 14), (66, 26), 0, 0, 360, (46, 62, 74), -1, cv2.LINE_AA)
            pole_x = int(width * 0.65) + px_mid
            cv2.line(frame, (pole_x, ground_y), (pole_x, ground_y - 310), (140, 150, 165), 6, cv2.LINE_AA)
            wave = int(math.sin(global_t * 6.5) * 14)
            flag_pts = np.array([
                [pole_x, ground_y - 310],
                [pole_x + 120, ground_y - 295 + wave],
                [pole_x + 120, ground_y - 220 + wave],
                [pole_x, ground_y - 235],
            ], dtype=np.int32)
            cv2.fillPoly(frame, [flag_pts], (35, 38, 220), cv2.LINE_AA)

        # Wind-driven swaying vegetation (trees/reeds)
        if "vegetation" in active_fx or "wind" in active_fx or preset in ("bioluminescent_forest_rain", "moonlit_village_horror"):
            sway_amp = 26.0 if "wind" in active_fx else 12.0
            for t_idx in range(6):
                tx = int(width * (0.06 + t_idx * 0.18)) + px_mid
                sway = int(math.sin(global_t * 2.8 + t_idx * 1.1) * sway_amp)
                cv2.line(frame, (tx, ground_y + 10), (tx + sway // 2, ground_y - 210), (22, 34, 24), 12, cv2.LINE_AA)
                cv2.circle(frame, (tx + sway, ground_y - 245), 68, (24, 58, 32), -1, cv2.LINE_AA)

        # -----------------------------------------------------------------
        # LAYER 4: ENVIRONMENTAL OBJECTS (FIRE / CAMPFIRE / SMOKE) (z=0.90)
        # -----------------------------------------------------------------
        px_obj = int(-cam.x * 0.92)
        py_obj = int(-cam.y * 0.72)
        if "fire" in active_fx or preset == "coastal_storm_campfire":
            fx = int(width * 0.50) + px_obj
            fy = ground_y + 65 + py_obj
            flick = 0.8 + 0.35 * math.sin(global_t * 16.0)
            ov = frame.copy()
            cv2.circle(ov, (fx, fy - 35), int(150 * flick), (30, 120, 255), -1, cv2.LINE_AA)
            cv2.addWeighted(ov, 0.35, frame, 0.65, 0, frame)
            flame = np.array([
                [fx - 34, fy],
                [fx + int(math.sin(global_t * 12.0) * 14), fy - int(110 * flick)],
                [fx + 34, fy],
            ], dtype=np.int32)
            cv2.fillPoly(frame, [flame], (45, 195, 255), cv2.LINE_AA)
            inner = np.array([[fx - 16, fy], [fx, fy - int(68 * flick)], [fx + 16, fy]], dtype=np.int32)
            cv2.fillPoly(frame, [inner], (190, 245, 255), cv2.LINE_AA)

        if "smoke" in active_fx or "fire" in active_fx:
            ov = frame.copy()
            for sp in range(9):
                age = (global_t * 0.45 + sp / 9.0) % 1.0
                sx = int(width * 0.50 + math.sin(age * 6.0 + sp) * 45) + px_obj
                sy = int(ground_y + 20 - age * 380) + py_obj
                sr = int(20 + age * 65)
                cv2.circle(ov, (sx, sy), sr, (115, 122, 130), -1, cv2.LINE_AA)
            cv2.addWeighted(ov, 0.25, frame, 0.75, 0, frame)

        # -----------------------------------------------------------------
        # LAYER 5: FOREGROUND FRAMING SILHOUETTES (z=1.35 Fast Parallax)
        # -----------------------------------------------------------------
        px_fg = int(-cam.x * 1.42)
        py_fg = int(-cam.y * 1.15)
        fg_col = (8, 10, 14)
        left_fg = np.array([[0, height], [0, height - 340 + py_fg], [160 + px_fg, height - 180 + py_fg], [220 + px_fg, height]], dtype=np.int32)
        right_fg = np.array([[width, height], [width, height - 360 + py_fg], [width - 170 + px_fg, height - 200 + py_fg], [width - 230 + px_fg, height]], dtype=np.int32)
        cv2.fillPoly(frame, [left_fg, right_fg], fg_col, cv2.LINE_AA)

        # -----------------------------------------------------------------
        # LAYER 6: WEATHER PARTICLES (RAIN, SNOW, FOG) & VOLUMETRIC LIGHTING
        # -----------------------------------------------------------------
        if "rain" in active_fx:
            for r in range(85):
                rx = int((r * 73 + global_t * 240) % (width + 120)) - 60
                ry = int((r * 131 + global_t * 1450) % (height + 100)) - 50
                cv2.line(frame, (rx, ry), (rx - 10, ry + 36), (220, 200, 175), 2, cv2.LINE_AA)

        if "snow" in active_fx:
            for sn in range(70):
                sx = int((sn * 97 + math.sin(global_t * 2.0 + sn) * 45) % width)
                sy = int((sn * 149 + global_t * (120 + (sn % 4) * 35)) % height)
                cv2.circle(frame, (sx, sy), 3 + (sn % 4), (245, 248, 255), -1, cv2.LINE_AA)

        if "fog" in active_fx:
            ov = frame.copy()
            for fl in range(4):
                fy = int(height * (0.64 + fl * 0.08))
                fx_shift = int(((global_t * (28 + fl * 14)) % (width + 320)) - 160)
                cv2.ellipse(ov, (fx_shift, fy), (360, 62), 0, 0, 360, (175, 185, 200), -1, cv2.LINE_AA)
            cv2.addWeighted(ov, 0.24, frame, 0.76, 0, frame)

        # Volumetric Directional Light Shafts (God Rays) + Rim Tint
        ov = frame.copy()
        ray_pts = np.array([
            [moon_x - 30, moon_y],
            [moon_x + 55, moon_y],
            [max(0, moon_x - 420), height],
            [max(0, moon_x - 620), height],
        ], dtype=np.int32)
        cv2.fillPoly(ov, [ray_pts], cel_color, cv2.LINE_AA)
        cv2.addWeighted(ov, 0.11, frame, 0.89, 0, frame)

        # Apply camera zoom & subtle roll transform
        if abs(cam.zoom - 1.0) > 1e-4 or abs(cam.rotation_deg) > 1e-4:
            M = cv2.getRotationMatrix2D((width / 2.0, height / 2.0), cam.rotation_deg, cam.zoom)
            frame = cv2.warpAffine(frame, M, (width, height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)

        return frame, cam
