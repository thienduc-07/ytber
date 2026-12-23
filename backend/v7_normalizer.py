"""
Universal External-AI JSON Normalizer, Shot-Variety Balancer, Gemini AI Auto-Adapt Fallback,
and Live Schema-Driven Prompt Template Generator (`backend/v7_normalizer.py`).

Purpose:
  Runs BEFORE Pydantic `StoryboardV7.model_validate()` on every V7 Import/Validate call so
  ANY external AI-generated JSON (Gemini, ChatGPT, Claude, DeepSeek) — even when it uses
  non-standard keys (`scenes`, `sceneId`, `actors`, `audio.tracks`, `custom3DBlocks`,
  `customSvgSceneryLayers`, `schemaVersion`, string `topology`, long >3.5s scenes) — is
  deterministically transformed into a crisp, valid, shot-varied Engine V7 storyboard
  without EVER crashing with `HTTP 500` or `Storyboard V7 has no beats`.
"""

from __future__ import annotations

import copy
import json
import logging
import math
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, get_args

import httpx
from pydantic import ValidationError

from backend.core.asset_scene_compiler import (
    GEMINI_GENERATE_CONTENT_URL,
    build_parallax_backdrop_layers,
    compile_real_prop_to_object3d,
    default_scenery_props_for_ground_type,
    extract_visual_prop_hints_from_text,
    infer_beat_vfx_effects,
    infer_environment_spec,
    is_surface_or_sky_descriptor,
    load_cached_visual_svgs,
)
from backend.core.config import settings
from backend.core.json_extractor import (
    as_dict,
    as_list,
    map_overlay_position_safe_zone,
    normalize_named_collection_to_list,
    normalize_palette_to_dict,
    parse_position_3d,
    safe_float,
    safe_int,
)
from backend.director_v7.schemas import (
    AmbientParticleV7,
    CeilingStyleV7,
    ExpressionV7,
    FaceTintV7,
    GroundStyleV7,
    HorizonProfileV7,
    ModifierKindV7,
    PURE_CHARACTER_SHOT_TYPES,
    PartShapeV7,
    ShotTypeV7,
    StoryboardV7,
    SurfacePatternV7,
    TopologyTypeV7,
    TwoHandActionKindV7,
    is_audio_locked_storyboard_v7,
)

logger = logging.getLogger(__name__)

# Alternating 3D spatial/mechanism camera shots (ensures >= 60% spatial & zero >2 streaks)
_SPATIAL_SHOT_ROTATION: Tuple[str, ...] = (
    "crane_wide_3d",
    "macro_detail_3d",
    "explainer_diagram_3d",
    "scale_compare_3d",
    "metaphor_aerial_3d",
    "character_two_hand_demo",
    "diegetic_screen_push",
)

_SHOT_CAMERA_PRESETS: Dict[str, Dict[str, Any]] = {
    "crane_wide_3d": {
        "fromPos": [-4.2, 4.8, 10.6],
        "toPos": [-1.8, 4.0, 9.0],
        "fromTarget": [0.0, 1.8, -1.2],
        "toTarget": [0.0, 1.9, -1.2],
        "fov": 45.0,
    },
    "macro_detail_3d": {
        "fromPos": [1.8, 2.2, 5.4],
        "toPos": [1.1, 2.0, 4.3],
        "fromTarget": [0.0, 1.6, -0.8],
        "toTarget": [0.0, 1.6, -0.8],
        "fov": 36.0,
    },
    "diegetic_screen_push": {
        "fromPos": [2.2, 2.4, 6.4],
        "toPos": [2.5, 2.3, 5.2],
        "fromTarget": [2.6, 2.2, 0.5],
        "toTarget": [2.6, 2.2, 0.5],
        "fov": 40.0,
    },
    "explainer_diagram_3d": {
        "fromPos": [0.0, 3.6, 9.6],
        "toPos": [2.0, 3.1, 8.2],
        "fromTarget": [0.0, 1.7, -0.5],
        "toTarget": [0.0, 1.7, -0.5],
        "fov": 44.0,
    },
    "scale_compare_3d": {
        "fromPos": [-3.4, 3.3, 10.4],
        "toPos": [-2.8, 3.1, 9.2],
        "fromTarget": [-1.2, 2.2, -1.2],
        "toTarget": [-1.2, 2.2, -1.2],
        "fov": 46.0,
    },
    "metaphor_aerial_3d": {
        "fromPos": [3.8, 5.6, 10.2],
        "toPos": [1.4, 4.6, 8.4],
        "fromTarget": [0.0, 1.8, -1.0],
        "toTarget": [0.0, 1.8, -1.0],
        "fov": 46.0,
    },
    "character_two_hand_demo": {
        "fromPos": [0.2, 1.85, 6.2],
        "toPos": [0.0, 1.8, 5.4],
        "fromTarget": [0.0, 1.55, 1.4],
        "toTarget": [0.0, 1.55, 1.4],
        "fov": 40.0,
    },
    "character_reaction": {
        "fromPos": [-0.3, 1.9, 5.4],
        "toPos": [0.2, 1.9, 4.8],
        "fromTarget": [0.0, 1.7, 1.2],
        "toTarget": [0.0, 1.7, 1.2],
        "fov": 38.0,
    },
    "split_screen_vs": {
        "fromPos": [0.0, 2.6, 8.4],
        "toPos": [0.0, 2.4, 7.6],
        "fromTarget": [0.0, 1.6, 0.0],
        "toTarget": [0.0, 1.6, 0.0],
        "fov": 44.0,
    },
}

_TOPOLOGY_STRING_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "enclosed_box": {
        "type": "enclosed_box",
        "dimensions": [14.0, 7.5, 16.0],
        "ceilingStyle": "open_rafters",
        "openings": [
            {"wall": "back", "shape": "arch", "position": [0.0, 3.6], "size": [3.2, 2.6], "frameColor": "#451A03", "mullions": 2}
        ],
        "floorSurface": {"pattern": "wood_planks", "baseColor": "#8B5E3C", "accentColor": "#5C3D24", "scale": 1.5},
        "wallSurface": {"pattern": "wood_planks", "baseColor": "#9A6B46", "accentColor": "#6B4423", "scale": 1.4},
        "ceilingSurface": {"pattern": "wood_planks", "baseColor": "#6B4423", "accentColor": "#451A03", "scale": 1.2},
    },
    "open_horizon": {
        "type": "open_horizon",
        "dimensions": [30.0, 12.0, 30.0],
        "groundStyle": "road_marked",
        "horizonProfile": "city_skyline",
        "floorSurface": {"pattern": "road_asphalt", "baseColor": "#475569", "accentColor": "#FACC15", "scale": 1.4},
        "wallSurface": {"pattern": "solid", "baseColor": "#CBD5E1", "accentColor": "#64748B", "scale": 1.0},
    },
    "corridor_tunnel": {
        "type": "corridor_tunnel",
        "dimensions": [7.5, 6.2, 22.0],
        "bayCount": 6,
        "bayLength": 3.4,
        "floorSurface": {"pattern": "road_asphalt", "baseColor": "#475569", "accentColor": "#94A3B8", "scale": 1.4},
        "wallSurface": {"pattern": "bricks", "baseColor": "#FEF3C7", "accentColor": "#D97706", "scale": 1.4},
    },
    "aerial_void": {
        "type": "aerial_void",
        "dimensions": [26.0, 16.0, 26.0],
        "floatingElements": [
            {"kind": "cloud", "count": 14, "color": "#FFFFFF", "accentColor": "#BAE6FD", "spread": [22.0, 10.0, 22.0], "speed": 1.0, "seed": 42}
        ],
    },
    "windowed_interior": {
        "type": "windowed_interior",
        "dimensions": [8.5, 5.4, 10.0],
        "openings": [
            {"wall": "back", "shape": "oval", "position": [0.0, 2.35], "size": [1.9, 2.4], "frameColor": "#CBD5E1", "mullions": 0}
        ],
        "floorSurface": {"pattern": "tiles", "baseColor": "#1E3A5F", "accentColor": "#334155", "scale": 1.2},
        "wallSurface": {"pattern": "metal_panels", "baseColor": "#E2E8F0", "accentColor": "#CBD5E1", "scale": 1.2},
        "exteriorScrollSpeed": 3.8,
    },
}

_TOPO_ALIAS_LOOKUP: Dict[str, str] = {
    "enclosed_box": "enclosed_box", "indoor": "enclosed_box", "room": "enclosed_box", "interior": "enclosed_box",
    "enclosed_room": "enclosed_box", "hangar": "enclosed_box", "hall": "enclosed_box", "lab": "enclosed_box",
    "studio": "enclosed_box", "office": "enclosed_box", "box": "enclosed_box", "hospital": "enclosed_box",
    "open_horizon": "open_horizon", "outdoor": "open_horizon", "exterior": "open_horizon", "street": "open_horizon",
    "nature": "open_horizon", "landscape": "open_horizon", "open": "open_horizon", "city": "open_horizon",
    "corridor_tunnel": "corridor_tunnel", "corridor": "corridor_tunnel", "tunnel": "corridor_tunnel",
    "alley": "corridor_tunnel", "hallway": "corridor_tunnel", "cave": "corridor_tunnel", "subway": "corridor_tunnel",
    "aerial_void": "aerial_void", "aerial": "aerial_void", "sky": "aerial_void", "space": "aerial_void",
    "ocean": "aerial_void", "underwater": "aerial_void", "void": "aerial_void", "cosmos": "aerial_void",
    "windowed_interior": "windowed_interior", "windowed": "windowed_interior", "cabin": "windowed_interior",
    "vehicle": "windowed_interior", "car": "windowed_interior", "cockpit": "windowed_interior", "train": "windowed_interior",
}


def _resolve_topology_type_str(raw_val: Any) -> str:
    s = str(raw_val or "").strip().lower().replace("-", "_").replace(" ", "_")
    if s in _TOPO_ALIAS_LOOKUP:
        return _TOPO_ALIAS_LOOKUP[s]
    for tok, mapped in _TOPO_ALIAS_LOOKUP.items():
        if tok and tok in s:
            return mapped
    return "enclosed_box"


def _expand_topology_from_string_or_dict(raw_topo: Any, zone_hint: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    """
    Converts string topology, missing topology, or semantic `environmentType`/`setting`/`name`
    into a rich `TopologySpecV7` aligned with `infer_environment_spec` (NEVER puts pine trees
    or yellow grass on a beach, city, lab, or space scene!).
    """
    pal = normalize_palette_to_dict(zone_hint.get("palette"))
    env_spec = infer_environment_spec(zone_hint)
    ground_type = str(env_spec.get("groundType") or "wood_interior")
    env_blob = " ".join(
        str(zone_hint.get(k) or "")
        for k in ("environmentType", "setting", "locationType", "topologyType", "shellType", "theme", "name", "description")
    ).strip()

    def _topology_for_ground_type(gt: str) -> str:
        if gt == "space_void":
            return "aerial_void"
        if gt in ("beach_sand_ocean", "water_lake", "asphalt_city", "cracked_earth", "forest_grass", "historic_courtyard"):
            return "open_horizon"
        return "enclosed_box"

    def _apply_env_and_palette(expanded: Dict[str, Any], t_type: str) -> Dict[str, Any]:
        low = env_blob.lower()
        if pal.get("floor") and "floorSurface" in expanded:
            expanded["floorSurface"]["baseColor"] = pal["floor"]
        if pal.get("wall") and "wallSurface" in expanded:
            expanded["wallSurface"]["baseColor"] = pal["wall"]
        if pal.get("accent") and "floorSurface" in expanded:
            expanded["floorSurface"]["accentColor"] = pal["accent"]
        if pal.get("trim") and "wallSurface" in expanded:
            expanded["wallSurface"]["accentColor"] = pal["trim"]

        expanded["groundType"] = ground_type
        if t_type == "open_horizon":
            if ground_type == "beach_sand_ocean":
                expanded["groundStyle"] = "flat"
                expanded["horizonProfile"] = "coastline"
                expanded["floorSurface"] = {
                    "pattern": "sand_dunes",
                    "baseColor": env_spec.get("groundColor") or "#F3D39C",
                    "accentColor": "#E5B974",
                    "scale": 1.6,
                }
            elif ground_type == "water_lake":
                expanded["groundStyle"] = "water_ripples"
                expanded["horizonProfile"] = "mountains"
                expanded["floorSurface"] = {
                    "pattern": "water_ripples",
                    "baseColor": env_spec.get("groundColor") or "#0E7490",
                    "accentColor": "#5EEAD4",
                    "scale": 1.6,
                }
            elif ground_type == "historic_courtyard":
                expanded["groundStyle"] = "flat"
                expanded["horizonProfile"] = "mountains"
                expanded["floorSurface"] = {
                    "pattern": "stone_blocks",
                    "baseColor": env_spec.get("groundColor") or "#A16207",
                    "accentColor": "#D97706",
                    "scale": 1.5,
                }
            elif ground_type == "asphalt_city":
                expanded["groundStyle"] = "road_marked"
                expanded["horizonProfile"] = "city_skyline"
                expanded["floorSurface"] = {
                    "pattern": "road_asphalt",
                    "baseColor": "#475569",
                    "accentColor": "#FACC15",
                    "scale": 1.4,
                }
            elif ground_type == "cracked_earth":
                expanded["groundStyle"] = "rolling_hills"
                expanded["horizonProfile"] = "mountains"
                expanded["floorSurface"] = {
                    "pattern": "stone_blocks",
                    "baseColor": env_spec.get("groundColor") or "#92400E",
                    "accentColor": "#18181D",
                    "scale": 1.6,
                }
            elif ground_type == "forest_grass":
                expanded["groundStyle"] = "rolling_hills"
                expanded["horizonProfile"] = "forest"
                expanded["floorSurface"] = {
                    "pattern": "grass_field",
                    "baseColor": "#4D7C0F",
                    "accentColor": "#84CC16",
                    "scale": 1.5,
                }
            else:
                expanded["groundStyle"] = "road_marked"
                expanded["horizonProfile"] = "city_skyline"
                expanded["floorSurface"]["pattern"] = "road_asphalt"
        elif t_type == "aerial_void":
            if any(k in low for k in ("ocean", "sea", "biển", "underwater", "abyss", "sub", "tàu ngầm")):
                expanded["floatingElements"] = [
                    {"kind": "bubble", "count": 22, "color": "#BAE6FD", "accentColor": "#38BDF8", "spread": [20.0, 12.0, 20.0], "speed": 1.1, "seed": 77}
                ]
            elif ground_type == "space_void" or any(k in low for k in ("space", "cosmos", "vũ trụ", "planet", "galaxy", "ozone", "orbit")):
                expanded["floatingElements"] = [
                    {"kind": "planet", "count": 8, "color": pal.get("accent") or "#38BDF8", "accentColor": "#A855F7", "spread": [28.0, 14.0, 26.0], "speed": 0.35, "seed": 91}
                ]
            elif any(k in low for k in ("blood", "máu", "cell", "tế bào", "micro", "dna", "virus")):
                expanded["floatingElements"] = [
                    {"kind": "cell", "count": 18, "color": pal.get("accent") or "#EF4444", "accentColor": "#FCA5A5", "spread": [18.0, 10.0, 18.0], "speed": 0.9, "seed": 53}
                ]
        elif t_type == "enclosed_box":
            if ground_type == "wood_interior":
                expanded["floorSurface"]["pattern"] = "wood_planks"
                expanded["wallSurface"]["pattern"] = "wood_planks"
                expanded["ceilingStyle"] = "open_rafters"
            elif ground_type == "lab_floor" or any(k in low for k in ("lab", "hospital", "bệnh viện", "science", "phòng thí nghiệm", "tech")):
                expanded["floorSurface"] = {"pattern": "tiles", "baseColor": "#E2E8F0", "accentColor": "#94A3B8", "scale": 1.4}
                expanded["wallSurface"] = {"pattern": "metal_panels", "baseColor": "#F1F5F9", "accentColor": "#CBD5E1", "scale": 1.3}
                expanded["ceilingStyle"] = "flat"
            elif any(k in low for k in ("office", "văn phòng", "studio", "class", "school", "bank", "shop")):
                expanded["floorSurface"]["pattern"] = "tiles"
                expanded["wallSurface"]["pattern"] = "solid"
                expanded["ceilingStyle"] = "flat"
    # Semantic defaults above choose a suitable material family; the input zone
        # palette always supplies its final colors (unless it is just a gray placeholder).
        _neutral_pal = {"#777777", "#888888", "#aaaaaa", "#77716b", "#8b8177", "#81796f", "#938b82", "#a89d91"}
        if pal.get("floor") and expanded.get("floorSurface") and pal["floor"].lower() not in _neutral_pal:
            expanded["floorSurface"]["baseColor"] = pal["floor"]
        if pal.get("accent") and expanded.get("floorSurface") and pal["accent"].lower() not in _neutral_pal:
            expanded["floorSurface"]["accentColor"] = pal["accent"]
        if pal.get("wall") and expanded.get("wallSurface") and pal["wall"].lower() not in _neutral_pal:
            expanded["wallSurface"]["baseColor"] = pal["wall"]
        if pal.get("trim") and expanded.get("wallSurface") and pal["trim"].lower() not in _neutral_pal:
            expanded["wallSurface"]["accentColor"] = pal["trim"]
        return expanded

    if isinstance(raw_topo, str):
        t_type = _resolve_topology_type_str(raw_topo)
        expanded = _apply_env_and_palette(copy.deepcopy(_TOPOLOGY_STRING_DEFAULTS[t_type]), t_type)
        return expanded, True

    if isinstance(raw_topo, dict):
        topo = copy.deepcopy(raw_topo)
        t_type = _resolve_topology_type_str(topo.get("type") or env_blob or _topology_for_ground_type(ground_type))
        defaults = _apply_env_and_palette(copy.deepcopy(_TOPOLOGY_STRING_DEFAULTS[t_type]), t_type)
        topo["type"] = t_type
        for k, v in defaults.items():
            if topo.get(k) is None:
                topo[k] = copy.deepcopy(v)
        return topo, False

    t_type = _topology_for_ground_type(ground_type) if not any(k in env_blob.lower() for k in ("corridor", "alley", "tunnel", "cabin", "cockpit")) else _resolve_topology_type_str(env_blob)
    expanded = _apply_env_and_palette(copy.deepcopy(_TOPOLOGY_STRING_DEFAULTS[t_type]), t_type)
    return expanded, True


def _build_procedural_atmosphere(zone_hint: Dict[str, Any], topo_type: str) -> Dict[str, Any]:
    """Synthesizes bright, high-contrast cel-shaded atmosphere synced 1:1 with `infer_environment_spec`."""
    existing = as_dict(zone_hint.get("atmosphere"))
    env_spec = infer_environment_spec(zone_hint)
    defaults = {
        "skyTop": env_spec["skyTop"],
        "skyHorizon": env_spec["horizonColor"],
        "skyBottom": env_spec["skyBottom"],
        "fogColor": env_spec["horizonColor"],
        "fogDensity": env_spec["fogDensity"],
        "sunColor": "#FFFBEB",
        "sunIntensity": env_spec["sunIntensity"],
        "hemiSkyColor": "#E0F2FE" if env_spec["starfieldOpacity"] < 0.5 else "#334155",
        "hemiGroundColor": "#475569" if env_spec["starfieldOpacity"] < 0.5 else "#0F172A",
        "ambientParticles": "stars" if (env_spec["starfieldOpacity"] >= 0.5 and topo_type != "enclosed_box") else ("dust" if topo_type == "enclosed_box" else "none"),
        "particleColor": "#FFFFFF",
        "particleOpacity": 0.35 if env_spec["starfieldOpacity"] >= 0.5 else 0.14,
    }
    merged = dict(defaults)
    for k, v in existing.items():
        if v is not None and v != "":
            merged[k] = v
    return merged


_FEMALE_WORD_RE = re.compile(
    r"\b(female|woman|girl|nữ|cô|bà|chị|lan|linh|mai|hoa|my|trang|nhi|thảo|ngọc|hương|hà|vy|trinh|ngân|yến|queen|princess|mom|mother|mrs|ms)\b",
    flags=re.IGNORECASE,
)
_MALE_WORD_RE = re.compile(
    r"\b(male|man|boy|nam|anh|ông|chú|bác|cậu|khoa|minh|an|hùng|tuấn|hải|đức|bảo|phong|quân|long|khánh|tùng|sơn|huy|hoàng|dũng|tiến|king|prince|dad|father|mr)\b",
    flags=re.IGNORECASE,
)


def _enrich_cast_member_dna(c: Dict[str, Any], idx: int) -> Dict[str, Any]:
    """
    Strictly maps `gender`, `appearance`, `outfit`, `glasses`, and colors from `cast[]`:
      - Uses word-boundary regex (`\\b`) so male names like `"Tiến sĩ Khoa"` NEVER match `"hoa"`!
      - Lab coat / scientist / doctor -> crisp WHITE lab coat `#F8FAFC` + dark blue shirt + glasses!
    """
    palette_presets = (
        ("#2563EB", "#F8FAFC", "#FACC15", "casual_street", "short"),
        ("#7C3AED", "#F8FAFC", "#38BDF8", "casual_street", "short"),
        ("#EA580C", "#FEF3C7", "#FACC15", "casual_street", "messy"),
        ("#1E293B", "#F8FAFC", "#FACC15", "casual_street", "short"),
        ("#15803D", "#FEF9C3", "#F97316", "casual_street", "short"),
    )
    p_col, s_col, a_col, def_outfit, def_hair = palette_presets[idx % len(palette_presets)]

    name_str = str(c.get("name") or "")
    appearance_str = " ".join(
        str(c.get(k) or "")
        for k in ("name", "role", "appearance", "description", "outfit", "outfitStyle", "clothing", "uniform", "visualDescription")
    ).lower()

    # 1. Strict Gender Resolution (explicit `gender` ALWAYS wins; word-boundary regex fallback!)
    raw_gender = str(c.get("gender") or "").strip().lower()
    if raw_gender in ("male", "nam", "man", "boy", "m"):
        gender = "male"
    elif raw_gender in ("female", "nữ", "nu", "woman", "girl", "f"):
        gender = "female"
    elif _MALE_WORD_RE.search(name_str) or _MALE_WORD_RE.search(appearance_str):
        gender = "male"
    elif _FEMALE_WORD_RE.search(name_str) or _FEMALE_WORD_RE.search(appearance_str) or any(k in appearance_str for k in ("tiểu thư", "cô gái", "nữ sinh")):
        gender = "female"
    else:
        gender = "male"

    c["gender"] = gender
    if not c.get("voiceId"):
        c["voiceId"] = "vi-VN-HoaiMyNeural" if gender == "female" else "vi-VN-NamMinhNeural"

    # 2. Strict Outfit Style Resolution
    # Explicit Vietnamese costume descriptions beat broad role defaults. In particular,
    # a white áo dài is not a lab coat and a security guard is not a scientist.
    if "áo dài" in appearance_str or "ao dai" in appearance_str:
        c["outfitStyle"] = "ao_dai"
    elif any(k in appearance_str for k in ("bảo vệ", "security guard", "guard uniform", "đồng phục bảo vệ")):
        c["outfitStyle"] = "guard_uniform"
    elif not c.get("outfitStyle") or c.get("outfitStyle") in ("casual_street", "worker_vest"):
        if any(k in appearance_str for k in ("áo khoác lab", "lab coat", "lab_coat", "tiến sĩ", "scientist", "nhà khoa học", "bác sĩ", "doctor", "blouse", "phòng thí nghiệm")):
            c["outfitStyle"] = "lab_coat"
        elif any(k in appearance_str for k in ("ceo", "boss", "giám đốc", "lawyer", "luật sư", "suit", "vest", "doanh nhân", "banker")):
            c["outfitStyle"] = "modern_suit"
        elif any(k in appearance_str for k in ("kỹ sư", "engineer", "worker", "công nhân", "builder", "vest bảo hộ")):
            c["outfitStyle"] = "worker_vest"
        elif any(k in appearance_str for k in ("king", "vua", "lê lợi", "lê thái tổ", "hoàng đế", "long quân", "hoàng hậu", "công chúa", "lê thận", "ngư dân", "nông dân", "cổ trang", "tiên")):
            c["outfitStyle"] = "historical_tunic"
        elif any(k in appearance_str for k in ("tướng", "soldier", "lính", "chiến binh", "nghĩa quân", "cảnh sát", "police", "armor")):
            c["outfitStyle"] = "armor_uniform"
        elif any(k in appearance_str for k in ("t-shirt", "áo phông", "áo thun", "sơ mi", "shirt", "casual", "du lịch", "bãi biển", "beach", "tourist", "shorts")):
            c["outfitStyle"] = "casual_street"
        else:
            c["outfitStyle"] = def_outfit

    # 3. Strict Headgear / Glasses Resolution
    if not c.get("headgear"):
        if any(k in appearance_str for k in ("kỹ sư", "engineer", "builder", "hard_hat", "mũ bảo hộ")):
            c["headgear"] = "hard_hat"
        elif any(k in appearance_str for k in ("vua", "lê thái tổ", "hoàng đế", "king", "crown", "long quân")):
            c["headgear"] = "crown"
        elif any(k in appearance_str for k in ("lê lợi", "tướng", "nghĩa quân", "turban", "khăn đóng")):
            c["headgear"] = "turban"
        elif any(k in appearance_str for k in ("lê thận", "ngư dân", "nông dân", "nón", "conical_hat")):
            c["headgear"] = "conical_hat"
        elif any(k in appearance_str for k in ("glasses", "đeo kính", "kính cận", "kính trắng", "mắt kính", "tiến sĩ", "bác sĩ", "scientist", "doctor")):
            c["headgear"] = "glasses"
        elif any(k in appearance_str for k in ("mũ lưỡi trai", "cap", "pilot", "captain", "thuyền trưởng")):
            c["headgear"] = "cap"
        else:
            c["headgear"] = "none"

    # 4. Strict Hair Style Resolution (male scientists NEVER get long female hair!)
    if not c.get("hairStyle"):
        if any(k in appearance_str for k in ("bald", "hói", "trọc")):
            c["hairStyle"] = "bald"
        elif any(k in appearance_str for k in ("bun", "búi")):
            c["hairStyle"] = "bun"
        elif any(k in appearance_str for k in ("messy", "xù", "rối")):
            c["hairStyle"] = "messy"
        elif any(k in appearance_str for k in ("tóc dài", "long hair")):
            c["hairStyle"] = "long"
        else:
            c["hairStyle"] = "long" if gender == "female" else "short"

    # 5. Accurate Outfit Colors (`lab_coat` MUST be crisp white `#F8FAFC`, never random teal!)
    char_pal = normalize_palette_to_dict(c.get("palette") or c.get("colors"))
    c.setdefault("skinTone", "#F4C9A8")
    c.setdefault("hairColor", "#1E1B18")
    if "áo dài trắng" in appearance_str or "white áo dài" in appearance_str or "white ao dai" in appearance_str:
        c["primaryColor"] = "#F8FAFC"
    elif any(k in appearance_str for k in ("đồng phục xanh", "áo bảo vệ xanh", "xanh nhạt", "light blue uniform")):
        c["primaryColor"] = "#7DB7D8"
    elif not c.get("primaryColor"):
        if c["outfitStyle"] == "lab_coat":
            c["primaryColor"] = "#F8FAFC"
            c.setdefault("secondaryColor", "#1E3A8A")
            c.setdefault("accentColor", "#0284C7")
        elif c["outfitStyle"] == "historical_tunic":
            c["primaryColor"] = char_pal.get("wall") or ("#B45309" if any(k in appearance_str for k in ("vua", "lê lợi", "long quân")) else "#0F766E")
            c.setdefault("secondaryColor", "#FEF3C7")
            c.setdefault("accentColor", "#FACC15")
        elif c["outfitStyle"] == "armor_uniform":
            c["primaryColor"] = char_pal.get("wall") or "#991B1B"
            c.setdefault("secondaryColor", "#475569")
            c.setdefault("accentColor", "#FACC15")
        elif any(k in appearance_str for k in ("áo vàng", "yellow shirt", "áo cam", "orange shirt", "hawaii")):
            c["primaryColor"] = "#F59E0B"
        elif any(k in appearance_str for k in ("áo đỏ", "red")):
            c["primaryColor"] = "#DC2626"
        elif any(k in appearance_str for k in ("áo xanh lá", "green")):
            c["primaryColor"] = "#16A34A"
        elif any(k in appearance_str for k in ("áo trắng", "white shirt")):
            c["primaryColor"] = "#F8FAFC"
        elif any(k in appearance_str for k in ("áo đen", "black")):
            c["primaryColor"] = "#1E293B"
        else:
            c["primaryColor"] = char_pal.get("wall") or char_pal.get("primary") or p_col

    c.setdefault("secondaryColor", s_col)
    c.setdefault("accentColor", char_pal.get("accent") or a_col)
    return c


def _compile_procedural_3d_zone(
    zone: Dict[str, Any],
    zone_idx: int,
    raw_beats_in_zone: List[Dict[str, Any]],
    topic_title: str = "",
) -> Tuple[Dict[str, Any], bool]:
    """
    Real Asset & Scene Compiler (Tier 1, instant, $0 API):
      - Attaches structured `zone["environment"]` + real cel-shaded `objects3D[]` (from
        `asset_scene_compiler.py` flat-cartoon SVG & 3D library, ZERO plinths / ZERO text plaques!)
        + multi-depth parallax `backdropSvg[]` / `backdropLayers[]`.
      - Preserves explicit native V7 `objects3D` & `backdropLayers` completely untouched!
    """
    compiled = False
    topo = as_dict(zone.get("topology"))
    topo_type = str(topo.get("type") or "enclosed_box")
    pal = normalize_palette_to_dict(zone.get("palette"))
    if not pal:
        fs = as_dict(topo.get("floorSurface"))
        ws = as_dict(topo.get("wallSurface"))
        pal = {
            "wall": str(ws.get("baseColor") or "#1E3A5F"),
            "floor": str(fs.get("baseColor") or "#2563EB"),
            "accent": str(fs.get("accentColor") or "#FACC15"),
        }

    # Attach structured real `environment` spec onto zone
    zone_env = infer_environment_spec(zone)
    zone["environment"] = zone_env
    ground_type = str(zone_env.get("groundType") or "wood_interior")

    if not zone.get("atmosphere") or not isinstance(zone.get("atmosphere"), dict) or not zone["atmosphere"].get("skyHorizon"):
        zone["atmosphere"] = _build_procedural_atmosphere(zone, topo_type)
        compiled = True

    objs = list(zone.get("objects3D") or [])
    existing_ids = {str(o.get("id") or "") for o in objs if isinstance(o, dict)}
    existing_labels = {str(o.get("label") or "").strip().lower() for o in objs if isinstance(o, dict)}

    # Collect zone-permanent props (`keyProps`, `props`, `elements`, `landmarks`)
    # separately from beat-specific `focusObject` props (which get `visibleBeatIds` so they
    # ONLY appear on the beats that actually reference them — ZERO unrelated prop clutter!)
    zone_base_hints: List[Any] = []
    for k in ("keyProps", "props", "elements", "landmarks"):
        for item in as_list(zone.get(k)):
            if item is not None and str(item).strip():
                zone_base_hints.append(item)
    # Extract concrete visual props from freeform `visual_prompt` / `visualPrompt` / `description`
    zone_desc_txt = " ".join(str(zone.get(k) or "") for k in ("description", "visual_prompt", "visualPrompt", "setting")).strip()
    if zone_desc_txt and not zone_base_hints:
        for hint_label in extract_visual_prop_hints_from_text(zone_desc_txt):
            zone_base_hints.append(hint_label)

    zone_base_keys: set[str] = set()
    unique_base_hints: List[Any] = []
    for ph in zone_base_hints:
        lbl = str(ph.get("label") or ph.get("name") or ph.get("id") or "").strip() if isinstance(ph, dict) else str(ph).strip()
        key = lbl.lower()
        if not key or key in zone_base_keys or key in existing_labels:
            continue
        if not isinstance(ph, dict) and is_surface_or_sky_descriptor(lbl, ground_type=ground_type):
            continue
        zone_base_keys.add(key)
        unique_base_hints.append(ph)

    beat_only_map: Dict[str, Tuple[Any, List[str]]] = {}
    hand_props: List[Tuple[Dict[str, Any], Dict[str, Any], str]] = []
    for bi_local, rb in enumerate(raw_beats_in_zone):
        rb_id = str(rb.get("beatId") or rb.get("sceneId") or rb.get("shotId") or rb.get("id") or f"beat_{bi_local + 1:02d}")
        vis = as_dict(rb.get("visual"))
        cands: List[Any] = []
        fo = vis.get("focusObject") or rb.get("focusObject")
        if fo is not None and str(fo).strip():
            cands.append(fo)
        for vp in as_list(vis.get("props") or rb.get("keyProps")):
            if vp is not None and str(vp).strip():
                cands.append(vp)
        vp_text = str(
            rb.get("visual_prompt")
            or rb.get("visualPrompt")
            or vis.get("visual_prompt")
            or vis.get("visualPrompt")
            or vis.get("actionDescription")
            or ""
        ).strip()
        if vp_text and not cands:
            for hint_label in extract_visual_prop_hints_from_text(vp_text):
                cands.append(hint_label)
        for stage in as_list(rb.get("staging")):
            stage_obj = as_dict(stage)
            action = as_dict(stage_obj.get("twoHandAction"))
            prop_label = str(action.get("propLabel") or stage_obj.get("heldPropLabel") or "").strip()
            if prop_label:
                hand_props.append((stage_obj, action, prop_label))
        for ph in cands:
            lbl = str(ph.get("label") or ph.get("name") or ph.get("id") or "").strip() if isinstance(ph, dict) else str(ph).strip()
            key = lbl.lower()
            if not key or key in zone_base_keys or key in existing_labels:
                continue
            if not isinstance(ph, dict) and is_surface_or_sky_descriptor(lbl, ground_type=ground_type):
                continue
            if key not in beat_only_map:
                beat_only_map[key] = (ph, [rb_id])
            elif rb_id not in beat_only_map[key][1]:
                beat_only_map[key][1].append(rb_id)

    all_hint_items = list(unique_base_hints[:4]) + [v[0] for v in list(beat_only_map.values())[:5]]
    # Check disk-cached AI SVGs for any custom prop labels
    str_labels = [
        str(ph.get("label") or ph.get("name") or "") if isinstance(ph, dict) else str(ph)
        for ph in all_hint_items
    ]
    ai_svg_map = load_cached_visual_svgs(
        topic_title or str(zone.get("name") or ""),
        str_labels + [label for _, _, label in hand_props],
        palette=pal,
        asset_kind="prop",
    )

    for stage_obj, action, prop_label in hand_props:
        svg = ai_svg_map.get(prop_label.casefold())
        if svg:
            if action:
                action.setdefault("propSvg", svg)
                stage_obj["twoHandAction"] = action
            else:
                stage_obj.setdefault("heldPropSvg", svg)


    # Compile real flat-cartoon 3D/SVG props (ZERO plinths, ZERO text cards!)
    if len(objs) < 2:
        slot = len(objs)
        for ph in unique_base_hints[:4]:
            synthesized = compile_real_prop_to_object3d(ph, slot, zone_idx, pal, ai_svg_map=ai_svg_map)
            if synthesized["id"] not in existing_ids:
                objs.append(synthesized)
                existing_ids.add(synthesized["id"])
                slot += 1
                compiled = True

        # Compile beat-specific hero focus props WITH `visibleBeatIds` so they ONLY appear in their own beats!
        beat_prop_slots = (
            (1.65, -2.0),
            (-1.55, -2.1),
            (1.75, -2.6),
            (-1.65, -2.6),
            (0.0, -2.8),
        )
        for bp_i, (_k, (ph, beat_ids)) in enumerate(list(beat_only_map.items())[:5]):
            synthesized = compile_real_prop_to_object3d(ph, slot, zone_idx, pal, ai_svg_map=ai_svg_map)
            if synthesized["id"] not in existing_ids:
                bx, bz = beat_prop_slots[bp_i % len(beat_prop_slots)]
                cur_y = float(synthesized.get("position", [0, 0, 0])[1])
                synthesized["position"] = [bx, cur_y, bz]
                synthesized["visibleBeatIds"] = list(beat_ids)
                objs.append(synthesized)
                existing_ids.add(synthesized["id"])
                slot += 1
                compiled = True

        # Seed authentic groundType scenery ONLY for underspecified / non-empty narrative zones
        # (preserves explicit native `objects3D: []` tests while ensuring freeform stories aren't bare!).
        if len(objs) < 2 and (bool(zone.get("_autoCreatedZone")) or bool(zone_desc_txt) or bool(raw_beats_in_zone)):
            is_explicit_native_box = (
                bool(zone.get("_explicitTopologyDict"))
                and not zone_desc_txt
                and not zone_base_hints
                and not beat_only_map
            )
            if not is_explicit_native_box:
                for def_prop in default_scenery_props_for_ground_type(ground_type):
                    if len(objs) >= 2:
                        break
                    synthesized = compile_real_prop_to_object3d(def_prop, len(objs), zone_idx, pal, ai_svg_map=ai_svg_map)
                    if synthesized["id"] not in existing_ids:
                        objs.append(synthesized)
                        existing_ids.add(synthesized["id"])
                        compiled = True

    # Attach real parallax `backdropSvg` / `backdropLayers` (clean illustration, ZERO giant text board!)
    bl = list(zone.get("backdropLayers") or []) if isinstance(zone.get("backdropLayers"), list) else []
    explicit_bg_svg = as_list(zone.get("backdropSvg"))
    if explicit_bg_svg and not bl:
        for bi, b_item in enumerate(explicit_bg_svg):
            if isinstance(b_item, dict) and b_item.get("svgMarkup"):
                bl.append(dict(b_item))
            elif isinstance(b_item, str) and "<svg" in b_item:
                bl.append({"id": f"bg_svg_{zone_idx}_{bi}", "depth": "far_bg", "z": -15.0 - bi * 2.0, "svgMarkup": b_item})
    if not bl and (compiled or len(objs) < 2):
        bl = build_parallax_backdrop_layers(ground_type, pal)
        # Mount clean far parallax horizon SVG ONLY for indoor/space/cracked zones where 3D horizon isn't already drawn
        if ground_type == "space_void" and bl and bl[0].get("svgMarkup"):
            lid = bl[0]["id"]
            if f"obj_{lid}" not in existing_ids:
                objs.append({
                    "id": f"obj_{lid}",
                    "label": lid,
                    "position": [0.0, 3.2, -14.0],
                    "rotation": [0.0, 0.0, 0.0],
                    "scale": [1.0, 1.0, 1.0],
                    "visible": True,
                    "svgMarkup": bl[0]["svgMarkup"],
                    "parts": [
                        {
                            "id": f"{lid}_plane",
                            "shape": "plane_svg",
                            "position": [0.0, 0.0, 0.0],
                            "scale": [9.5, 4.8, 0.1],
                            "svgMarkup": bl[0]["svgMarkup"],
                        }
                    ],
                })
        compiled = True

    # Use a cached Gemini scene illustration only for custom locations outside the procedural kit.
    # It is mounted behind this zone's props, so it cannot leak into another zone or beat.
    zone_visual_description = " ".join(
        str(zone.get(k) or "") for k in ("visual_prompt", "visualPrompt", "description", "visualDescription", "name")
    ).strip()
    if zone_visual_description:
        bg_svg = load_cached_visual_svgs(
            topic_title or str(zone.get("name") or ""),
            [zone_visual_description[:220]],
            palette=pal,
            asset_kind="zone_bg",
        ).get(zone_visual_description[:220].lower())
        if bg_svg and not any(str(o.get("id") or "").startswith("ai_scene_bg_") for o in objs):
            slug = re.sub(r"[^a-z0-9_]+", "_", zone_visual_description.lower()).strip("_")[:28] or str(zone_idx)
            bg_id = f"ai_scene_bg_{slug}"
            objs.append({
                "id": bg_id,
                "label": "scene illustration",
                "position": [0.0, 2.7, -12.0],
                "rotation": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
                "visible": True,
                "svgMarkup": bg_svg,
                "parts": [{
                    "id": f"{bg_id}_plane",
                    "shape": "plane_svg",
                    "position": [0.0, 0.0, 0.0],
                    "scale": [10.0, 5.5, 0.1],
                    "svgMarkup": bg_svg,
                }],
            })
            compiled = True

    cutaway_modes = {
        info["displayMode"]
        for raw_beat in raw_beats_in_zone
        if (info := _extract_cutaway_fields(raw_beat)) is not None
    }
    zone_modifiers = [m for m in as_list(zone.get("modifiers")) if isinstance(m, dict)]
    existing_modifier_ids = {str(m.get("id") or "") for m in zone_modifiers}
    for display_mode in sorted(cutaway_modes):
        modifier_id = f"cutaway_{zone_idx}_{display_mode}"
        if modifier_id in existing_modifier_ids:
            continue
        zone_modifiers.append({
            "id": modifier_id,
            "kind": "diegetic_screen",
            "targetObjectId": f"cutaway_target_{zone_idx}",
            "triggerNorm": 0.0,
            "durationNorm": 1.0,
            "mode": "visual_feed",
            "displayMode": display_mode,
            "beaconAlarm": False,
        })
        existing_modifier_ids.add(modifier_id)
        compiled = True

    zone["objects3D"] = objs
    zone["modifiers"] = zone_modifiers
    zone["backdropLayers"] = bl
    zone["backdropSvg"] = bl
    return zone, compiled


def _short_cutaway_line(value: Any, max_chars: int = 52) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= max_chars:
        return text
    words = text.split()
    out = ""
    for word in words:
        candidate = f"{out} {word}".strip()
        if len(candidate) > max_chars - 1:
            break
        out = candidate
    return f"{out.rstrip(' .,;:!?')}…" if out else text[:max_chars - 1].rstrip() + "…"


def _extract_cutaway_fields(beat: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Resolves TV/polaroid content and beat-specific label without substituting beat IDs."""
    visual = as_dict(beat.get("visual") or beat.get("visuals"))
    camera = as_dict(beat.get("camera"))
    cut = (
        visual.get("cutawayVisual") or visual.get("cutaway_visual") or visual.get("cutaway")
        or beat.get("cutawayVisual") or beat.get("cutaway_visual") or beat.get("cutaway")
    )
    cut_dict = as_dict(cut)
    raw_theme = str(
        cut_dict.get("displayMode") or cut_dict.get("theme") or cut_dict.get("type")
        or camera.get("cutawayTheme") or beat.get("cutawayTheme") or ""
    ).strip().lower()
    if not raw_theme and cut is None:
        return None
    if any(token in raw_theme for token in ("diagram", "cross_section", "cross-section", "blueprint", "sơ đồ", "mặt cắt")):
        display = "scientific_diagram"
    elif "polaroid" in raw_theme or "photo" in raw_theme or "ảnh" in raw_theme:
        display = "polaroid"
    else:
        display = "tv_news"

    description: Any = cut if isinstance(cut, str) else None
    if isinstance(cut, dict):
        for key in ("visualPrompt", "visualDescription", "visual", "scene", "description", "content", "imageDescription", "focusObject"):
            candidate = cut.get(key)
            if isinstance(candidate, str) and candidate.strip():
                description = candidate
                break
    if not description:
        description = visual.get("focusObject") or beat.get("focusObject") or visual.get("actionDescription")
    speech = as_dict(beat.get("speech"))
    speech_text = speech.get("text") or beat.get("voiceover") or beat.get("speech") or beat.get("narration") or beat.get("text")
    if isinstance(speech_text, dict):
        speech_text = speech_text.get("text")
    if not description:
        description = speech_text
    description = " ".join(str(description or "").split())[:220]
    if not description:
        return None

    ticker = (
        cut_dict.get("tickerText") or cut_dict.get("ticker") or cut_dict.get("headline")
        or camera.get("cutawayLabel") or beat.get("cutawayLabel") or cut_dict.get("title")
    )
    if not ticker:
        ticker = speech_text or description
    caption = cut_dict.get("captionText") or cut_dict.get("caption") or cut_dict.get("title") or camera.get("cutawayLabel")
    if not caption:
        caption = description
    return {
        "displayMode": display,
        "description": description,
        "tickerText": _short_cutaway_line(ticker, 47),
        "captionText": _short_cutaway_line(caption, 58),
    }


def _convert_custom_3d_blocks_to_objects3d(blocks: Any, zone_idx: int) -> List[Dict[str, Any]]:
    """Converts external AI `custom3DBlocks[]` into native V7 `objects3D[]`."""
    if not isinstance(blocks, list):
        return []
    out: List[Dict[str, Any]] = []
    for bi, blk in enumerate(blocks):
        if not isinstance(blk, dict):
            continue
        oid = str(blk.get("id") or blk.get("blockId") or f"custom_block_{zone_idx}_{bi}")
        label = str(blk.get("label") or blk.get("name") or oid)
        pos = blk.get("position") or blk.get("pos") or blk.get("localPos") or [0.0, 0.5, -2.0]
        rot = blk.get("rotation") or blk.get("rot") or [0.0, 0.0, 0.0]
        sc = blk.get("scale") or blk.get("size") or [1.2, 1.2, 1.2]
        if isinstance(blk.get("parts"), list) and blk["parts"]:
            out.append({
                "id": oid,
                "label": label,
                "position": pos,
                "rotation": rot,
                "scale": sc,
                "visible": blk.get("visible", True),
                "parts": blk["parts"],
                "instanceRule": blk.get("instanceRule"),
            })
        else:
            shape = str(blk.get("shape") or blk.get("geometry") or blk.get("kind") or blk.get("type") or "rounded_box")
            color = str(blk.get("color") or blk.get("baseColor") or "#E2E8F0")
            out.append({
                "id": oid,
                "label": label,
                "position": pos,
                "rotation": rot,
                "scale": [1.0, 1.0, 1.0],
                "visible": blk.get("visible", True),
                "parts": [
                    {
                        "id": f"{oid}_part",
                        "shape": shape,
                        "position": [0.0, 0.0, 0.0],
                        "scale": sc,
                        "color": color,
                        "surface": blk.get("surface"),
                        "svgPath": blk.get("svgPath"),
                        "svgMarkup": blk.get("svgMarkup"),
                        "depth": blk.get("depth", 0.4),
                        "flexRole": blk.get("flexRole", "none"),
                    }
                ],
                "instanceRule": blk.get("instanceRule"),
            })
    return out


def _convert_svg_scenery_layers(layers: Any, zone_idx: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Maps `customSvgSceneryLayers[]` -> BOTH `backdropLayers[]` (for schema continuity)
    AND depth-layered `plane_svg` objects inside `objects3D[]` so Three.js renders them cleanly!
    """
    if not isinstance(layers, list):
        return [], []
    backdrop_layers: List[Dict[str, Any]] = []
    plane_objs: List[Dict[str, Any]] = []
    depth_z_map = {
        "far": -9.0, "far_backdrop": -9.0, "back": -7.5, "background": -7.5,
        "mid": -4.8, "mid_architecture": -4.8, "midground": -4.8,
        "near": -2.4, "set_props": -2.4, "front": 1.6, "foreground": 1.6,
    }
    for li, lyr in enumerate(layers):
        if not isinstance(lyr, dict):
            continue
        svg = lyr.get("svgMarkup") or lyr.get("svg") or lyr.get("markup")
        depth_name = str(lyr.get("depth") or lyr.get("layer") or lyr.get("layerDepth") or "mid").lower()
        z_val = float(lyr.get("z")) if isinstance(lyr.get("z"), (int, float)) else depth_z_map.get(depth_name, -5.5 - li * 1.4)
        lid = str(lyr.get("id") or f"scenery_layer_{zone_idx}_{li}")
        backdrop_layers.append({
            "id": lid,
            "depth": depth_name,
            "z": z_val,
            "svgMarkup": svg,
            "label": str(lyr.get("label") or lyr.get("name") or lid),
        })
        if isinstance(svg, str) and "<svg" in svg:
            w = float(lyr.get("width") or 6.0)
            h = float(lyr.get("height") or 3.6)
            y = float(lyr.get("y") if isinstance(lyr.get("y"), (int, float)) else h * 0.5)
            x = float(lyr.get("x") if isinstance(lyr.get("x"), (int, float)) else 0.0)
            plane_objs.append({
                "id": f"obj_{lid}",
                "label": str(lyr.get("label") or lyr.get("name") or lid),
                "position": [x, y, z_val],
                "rotation": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
                "visible": True,
                "svgMarkup": svg,
                "parts": [
                    {
                        "id": f"{lid}_plane",
                        "shape": "plane_svg",
                        "position": [0.0, 0.0, 0.0],
                        "scale": [w, h, 0.1],
                        "svgMarkup": svg,
                    }
                ],
            })
    return backdrop_layers, plane_objs


def _split_vietnamese_clauses(text: str, target_segments: int) -> List[str]:
    """Splits a long narration/dialogue string cleanly into `target_segments` snappy Vietnamese beats."""
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []
    clean = re.sub(r"\s+", " ", raw).strip()
    if target_segments <= 1:
        return [clean]

    def _pack_parts(parts: List[str], n: int) -> List[str]:
        items = [re.sub(r"\s+", " ", p).strip() for p in parts if p and p.strip()]
        if not items or n <= 1 or len(items) <= 1:
            return items or [clean]
        n_eff = min(n, len(items))
        # Balance packed chunks by word count so tiny intro clauses ("Vào thế kỷ XV,")
        # aren't isolated into 3-word micro-beats!
        total_words = sum(max(1, len(it.split())) for it in items)
        target_words = max(5.0, total_words / float(n_eff))
        packed: List[str] = []
        buf: List[str] = []
        buf_words = 0
        for idx_p, it in enumerate(items):
            rem_items = len(items) - idx_p
            rem_slots = n_eff - len(packed)
            w_cnt = max(1, len(it.split()))
            if buf and rem_slots > 1 and ((rem_items < rem_slots and buf_words >= 2) or (buf_words >= 5 and (buf_words + w_cnt > target_words * 1.15 or rem_items == rem_slots))):
                packed.append(" ".join(buf).strip())
                buf = [it]
                buf_words = w_cnt
            else:
                buf.append(it)
                buf_words += w_cnt
        if buf:
            packed.append(" ".join(buf).strip())
        return packed or [clean]

    def _split_by_regex(src: str, pattern: re.Pattern[str], *, outside_quotes_only: bool) -> List[str]:
        if not outside_quotes_only:
            out: List[str] = []
            last = 0
            for m in pattern.finditer(src):
                part = src[last:m.start()].strip() if m.groupdict().get("drop") else src[last:m.end()].strip()
                if part:
                    out.append(part)
                last = m.end()
            tail = src[last:].strip()
            if tail:
                out.append(tail)
            return out or [src]

        quote_active: List[bool] = [False] * len(src)
        straight_open = False
        curly_depth = 0
        for idx, ch in enumerate(src):
            in_q = straight_open or (curly_depth > 0)
            quote_active[idx] = in_q
            if ch == '"':
                straight_open = not straight_open
            elif ch in ("“", "«"):
                curly_depth += 1
            elif ch in ("”", "»"):
                curly_depth = max(0, curly_depth - 1)

        out = []
        last = 0
        for m in pattern.finditer(src):
            # Inspect quote state after closing delimiter/whitespace so `"Sentence." Next` splits cleanly
            # while commas inside `"Phrase, continued"` remain protected until outside-quote boundaries.
            pos = max(0, min(len(src) - 1, m.end() - 1))
            if quote_active[pos]:
                continue
            part = src[last:m.start()].strip() if m.groupdict().get("drop") else src[last:m.end()].strip()
            if part:
                out.append(part)
            last = m.end()
        tail = src[last:].strip()
        if tail:
            out.append(tail)
        return out or [src]

    # 1. Respect explicit line breaks first (before flattening whitespace)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw.split("\n") if ln.strip()]
    if len(lines) >= target_segments:
        return _pack_parts(lines, target_segments)

    sentence_re = re.compile(r'(?:\.\.\.|…|[!?]+|(?<!\d)\.(?!\d))["”»]?\s+')
    clause_re = re.compile(r'(?P<drop>\s+[—–]\s+)|[,;:]\s+')

    # 2. Try strong sentence delimiters across explicit lines (preferring boundaries outside quotes)
    for respect_quotes in (True, False):
        sentences: List[str] = []
        for ln in (lines or [clean]):
            sentences.extend(_split_by_regex(ln, sentence_re, outside_quotes_only=respect_quotes))
        if len(sentences) >= target_segments:
            return _pack_parts(sentences, target_segments)

        # 3. Split clauses using em-dash/en-dash, semicolons, colons, commas
        clauses: List[str] = []
        for sent in (sentences or [clean]):
            clauses.extend(_split_by_regex(sent, clause_re, outside_quotes_only=respect_quotes))
        if len(clauses) >= target_segments:
            return _pack_parts(clauses, target_segments)

    # 4. Balanced word split (ensuring natural 6–14 word chunks)
    words = clean.split()
    if len(words) <= 6:
        return [clean]
    seg_n = min(target_segments, max(1, len(words) // 5))
    per_w = len(words) / float(seg_n)
    out = []
    for i in range(seg_n):
        w0 = int(round(i * per_w))
        w1 = int(round((i + 1) * per_w)) if i < seg_n - 1 else len(words)
        chunk = " ".join(words[w0:w1]).strip()
        if chunk:
            out.append(chunk)
    return out or [clean]


_DUMMY_SPEECH_RE = re.compile(r"^(?:beat|scene|cảnh|nhịp|b|sc)[\s_-]*\d+\.?$", flags=re.IGNORECASE)


def _pick_non_empty_text(obj: Any) -> str:
    """Safely extracts the first non-empty speech string from a dict, list, or string."""
    if isinstance(obj, str):
        return obj.strip()
    if isinstance(obj, dict):
        for k in ("text", "line", "transcript", "content", "script", "narration", "dialogue", "caption"):
            v = obj.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return ""
    if isinstance(obj, list):
        parts = [_pick_non_empty_text(x) for x in obj]
        return " ".join(p for p in parts if p).strip()
    return ""


def extract_speech_text(
    beat: Dict[str, Any],
    default_cast_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Universal Speech Extractor for ANY external AI JSON (`UniversalShortsV1`, V7, V2–V6, custom).
    Checks ALL priority branches without ever stopping early on an empty dict `{}`:
      1. `speech.text` (or `speech` string)
      2. `voiceover.text` / `voiceOver.text` (or string)
      3. `narration` / `narrationText` / `vo` / `voiceText`
      4. `dialogue` (dict or string)
      5. `audio.tracks[].text` / `audioTracks[].text` / `speechSegments[].text`
      6. `text` / `line` / `script` / `content`
      7. `caption` / `captions` (dict `.text`, list, or string)
    STRICTLY FORBIDS fabricating dummy `"Beat 1"` / `"b01"` text when real Vietnamese text exists!
    Returns `{"mode": "narrator"|"dialogue", "speakerId": Optional[str], "lipSyncTargetId": Optional[str], "text": str}`.
    """
    if not isinstance(beat, dict):
        return {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": ""}

    def _resolve_mode_and_speaker(src: Dict[str, Any], force_dialogue: bool = False) -> Tuple[str, Optional[str]]:
        raw_mode = str(src.get("mode") or src.get("type") or src.get("role") or src.get("kind") or "").strip().lower()
        spk = str(
            src.get("speakerId")
            or src.get("lipSyncTargetId")
            or src.get("speakerCharacterId")
            or src.get("characterId")
            or src.get("actorId")
            or src.get("speaker")
            or ""
        ).strip() or None
        if spk and spk.lower() in ("narrator", "narration", "voiceover", "vo", "none", "null"):
            spk = None
        is_dlg = (
            force_dialogue
            or raw_mode in ("dialogue", "dialog", "character", "actor", "speech_dialogue", "spoken")
            or (bool(spk) and raw_mode not in ("narrator", "narration", "voiceover", "vo"))
        )
        if is_dlg and not spk and default_cast_ids:
            spk = default_cast_ids[0]
        if is_dlg and spk:
            return "dialogue", spk
        return "narrator", None

    # Branch 1 & 2 & 4: structured speech / voiceover / dialogue containers
    for key, force_dlg in (
        ("speech", False),
        ("voiceover", False),
        ("voiceOver", False),
        ("dialogue", True),
        ("narration", False),
        ("narrationText", False),
        ("vo", False),
        ("voiceText", False),
    ):
        val = beat.get(key)
        if val is None:
            continue
        if isinstance(val, dict):
            txt = _pick_non_empty_text(val)
            if txt:
                mode, spk = _resolve_mode_and_speaker(val, force_dialogue=force_dlg)
                return {"mode": mode, "speakerId": spk, "lipSyncTargetId": spk, "text": txt}
        elif isinstance(val, str) and val.strip():
            mode = "dialogue" if force_dlg else "narrator"
            spk = str(beat.get("speakerId") or beat.get("characterId") or "").strip() or None
            if mode != "dialogue" or not spk:
                mode, spk = "narrator", None
            return {"mode": mode, "speakerId": spk, "lipSyncTargetId": spk, "text": val.strip()}
        elif isinstance(val, list) and val:
            txt = _pick_non_empty_text(val)
            if txt:
                first_d = next((x for x in val if isinstance(x, dict)), {})
                mode, spk = _resolve_mode_and_speaker(first_d, force_dialogue=force_dlg)
                return {"mode": mode, "speakerId": spk, "lipSyncTargetId": spk, "text": txt}

    # Branch 5: `audio.tracks[]` / `audioTracks[]` / `speechSegments[]`
    audio_obj = beat.get("audio")
    tracks = None
    if isinstance(audio_obj, dict) and isinstance(audio_obj.get("tracks"), list):
        tracks = audio_obj["tracks"]
    elif isinstance(audio_obj, list):
        tracks = audio_obj
    elif isinstance(beat.get("audioTracks"), list):
        tracks = beat["audioTracks"]
    elif isinstance(beat.get("speechSegments"), list):
        tracks = beat["speechSegments"]
    if isinstance(tracks, list):
        for tr in tracks:
            if not isinstance(tr, dict):
                continue
            tk = str(tr.get("type") or tr.get("kind") or tr.get("role") or "").lower()
            if tk in ("sfx", "foley", "sound_effect", "effect", "bgm", "music", "ambience", "ambient"):
                continue
            txt = _pick_non_empty_text(tr)
            if txt:
                mode, spk = _resolve_mode_and_speaker(tr)
                return {"mode": mode, "speakerId": spk, "lipSyncTargetId": spk, "text": txt}

    # Branch 6: plain text keys (`text`, `line`, `script`, `content`)
    for key in ("text", "line", "script", "content"):
        v = beat.get(key)
        if isinstance(v, str) and v.strip():
            return {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": v.strip()}

    # Branch 7: `caption` / `captions`
    for key in ("caption", "captions"):
        txt = _pick_non_empty_text(beat.get(key))
        if txt:
            return {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": txt}

    # Last-resort real descriptive text (NEVER dummy "Beat 1" if description/visual action exists!)
    vis_desc = str(as_dict(beat.get("visual")).get("actionDescription") or "").strip()
    desc = str(beat.get("description") or vis_desc or "").strip()
    if desc and not _DUMMY_SPEECH_RE.match(desc):
        return {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": desc}

    title = str(beat.get("title") or "").strip()
    if title and not _DUMMY_SPEECH_RE.match(title):
        return {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": title}

    return {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": ""}


def _extract_speech_items_and_audio_cues(scene: Dict[str, Any], default_cast_ids: List[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
    """
    Extracts ordered speech items (`[{mode, speakerId, lipSyncTargetId, text, durationSec}]`),
    SFX cues, and optional BGM mood from ANY external AI audio/speech layout:
      - `audio: { tracks: [...] }` / `audioTracks: [...]`
      - `speechSegments: [...]`
      - `speech` / `voiceover` / `voiceOver` / `dialogue` / `narration` / `text` / `caption`
    Strictly enforces narrator lip-sync lock (`lipSyncTargetId = None`).
    """
    speech_items: List[Dict[str, Any]] = []
    sfx_cues: List[Dict[str, Any]] = []
    bgm_mood: Optional[str] = None

    # 1. Existing scene-level SFX (supports `list[dict]`, `dict`, `list[str]`, `str`)
    for s in as_list(scene.get("sfx")):
        if isinstance(s, dict):
            sfx_cues.append(dict(s))
        elif isinstance(s, str) and s.strip():
            sfx_cues.append({"kind": s.strip(), "atNorm": 0.15})

    # 2. Check `audio.tracks`, `audio` as list directly, or `audioTracks`
    audio_obj = scene.get("audio")
    tracks = None
    if isinstance(audio_obj, dict) and isinstance(audio_obj.get("tracks"), list):
        tracks = audio_obj["tracks"]
        if audio_obj.get("bgmMood"):
            bgm_mood = str(audio_obj["bgmMood"])
    elif isinstance(audio_obj, list):
        tracks = audio_obj
    elif isinstance(scene.get("audioTracks"), list):
        tracks = scene["audioTracks"]

    if isinstance(tracks, list) and tracks:
        for tr in tracks:
            if not isinstance(tr, dict):
                continue
            t_kind = str(tr.get("type") or tr.get("kind") or tr.get("role") or tr.get("channel") or "narrator").strip().lower()
            if t_kind in ("sfx", "foley", "sound_effect", "effect"):
                sfx_cues.append({
                    "kind": str(tr.get("sfx") or tr.get("name") or tr.get("id") or tr.get("cue") or "wind_whoosh_soft"),
                    "atNorm": safe_float(tr.get("atNorm"), 0.2, 0.0, 1.0),
                })
                continue
            if t_kind in ("bgm", "music", "ambience", "ambient"):
                if tr.get("mood") or tr.get("name"):
                    bgm_mood = str(tr.get("mood") or tr.get("name"))
                continue
            txt = _pick_non_empty_text(tr)
            if not txt:
                continue
            speaker = str(tr.get("speakerId") or tr.get("characterId") or tr.get("actorId") or "").strip() or None
            if speaker and speaker.lower() in ("narrator", "narration", "voiceover", "vo", "none", "null"):
                speaker = None
            is_dlg = t_kind in ("dialogue", "dialog", "character", "actor", "speech_dialogue") or (
                bool(speaker) and t_kind not in ("narrator", "narration", "voiceover", "vo")
            )
            if is_dlg and not speaker and default_cast_ids:
                speaker = default_cast_ids[0]
            dur = None
            if isinstance(tr.get("durationSec"), (int, float)) and tr["durationSec"] > 0:
                dur = float(tr["durationSec"])
            elif isinstance(tr.get("startSec"), (int, float)) and isinstance(tr.get("endSec"), (int, float)) and tr["endSec"] > tr["startSec"]:
                dur = float(tr["endSec"] - tr["startSec"])
            speech_items.append({
                "mode": "dialogue" if (is_dlg and speaker) else "narrator",
                "speakerId": speaker if (is_dlg and speaker) else None,
                "lipSyncTargetId": speaker if (is_dlg and speaker) else None,
                "text": txt,
                "durationSec": dur,
            })

    # 3. Check `speechSegments`
    if not speech_items and isinstance(scene.get("speechSegments"), list):
        for seg in scene["speechSegments"]:
            if not isinstance(seg, dict):
                continue
            txt = _pick_non_empty_text(seg)
            if not txt:
                continue
            kind = str(seg.get("kind") or seg.get("mode") or "narrator").lower()
            spk = str(seg.get("speakerCharacterId") or seg.get("speakerId") or "").strip() or None
            is_dlg = kind == "dialogue" and bool(spk)
            speech_items.append({
                "mode": "dialogue" if is_dlg else "narrator",
                "speakerId": spk if is_dlg else None,
                "lipSyncTargetId": spk if is_dlg else None,
                "text": txt,
                "durationSec": float(seg["endSec"] - seg["startSec"]) if (isinstance(seg.get("startSec"), (int, float)) and isinstance(seg.get("endSec"), (int, float)) and seg["endSec"] > seg["startSec"]) else None,
            })

    # 4. Check list-shaped `speech` / `voiceover` directly
    if not speech_items:
        for sp_key in ("speech", "voiceover", "voiceOver"):
            raw_sp = scene.get(sp_key)
            if isinstance(raw_sp, list) and raw_sp:
                for item in raw_sp:
                    if isinstance(item, dict):
                        txt = _pick_non_empty_text(item)
                        if not txt:
                            continue
                        mode = str(item.get("mode") or item.get("role") or "narrator").lower()
                        spk = str(item.get("speakerId") or item.get("characterId") or "").strip() or None
                        is_dlg = mode == "dialogue" and bool(spk)
                        speech_items.append({"mode": "dialogue" if is_dlg else "narrator", "speakerId": spk if is_dlg else None, "lipSyncTargetId": spk if is_dlg else None, "text": txt, "durationSec": None})
                    elif isinstance(item, str) and item.strip():
                        speech_items.append({"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": item.strip(), "durationSec": None})
                if speech_items:
                    break

    # 5. Universal Priority Extractor (`speech` -> `voiceover` -> `narration` -> `dialogue` -> `text` -> `caption`)
    # NEVER stops early on an empty `speech: {}` dict!
    if not speech_items:
        extracted = extract_speech_text(scene, default_cast_ids=default_cast_ids)
        if extracted["text"]:
            speech_items.append({
                "mode": extracted["mode"],
                "speakerId": extracted["speakerId"],
                "lipSyncTargetId": extracted["lipSyncTargetId"],
                "text": extracted["text"],
                "durationSec": None,
            })

    return speech_items, sfx_cues, bgm_mood


def _extract_scene_staging(
    scene: Dict[str, Any],
    cast_name_to_id: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """
    Extracts `staging[]` from `staging`, `actors`, `characters`, `characterStates`, or
    `visual.characters` (list or dict), mapping string positions (`'center'`, `'left'`, `'right'`, ...)
    into real 3D coordinates `[x, y, z]` and matching character names/aliases against `cast[]`.
    """
    visual_obj = as_dict(scene.get("visual"))
    raw = (
        scene.get("staging")
        or scene.get("actors")
        or scene.get("characters")
        or scene.get("character")
        or scene.get("characterStates")
        or visual_obj.get("characters")
        or visual_obj.get("actors")
        or []
    )
    items = normalize_named_collection_to_list(raw, id_key="characterId")
    out: List[Dict[str, Any]] = []
    name_lookup = cast_name_to_id or {}
    for idx, item in enumerate(items):
        st = copy.deepcopy(item)
        raw_cid = str(
            st.get("characterId")
            or st.get("actorId")
            or st.get("id")
            or st.get("name")
            or ""
        ).strip()
        if not raw_cid:
            continue
        cid = name_lookup.get(raw_cid.lower(), raw_cid)
        st["characterId"] = cid
        raw_pos = st.get("position") if st.get("position") is not None else (st.get("pos") if st.get("pos") is not None else st.get("localPos"))
        st["position"] = parse_position_3d(raw_pos, default=(((idx % 3) - 1) * 1.15, 0.0, 1.5), index=idx)
        if "expression" not in st and (st.get("mood") or st.get("emotion") or st.get("pose")):
            st["expression"] = st.get("mood") or st.get("emotion") or st.get("pose")
        if not st.get("action") and st.get("pose"):
            st["action"] = str(st.get("pose"))
        out.append(st)
    return out


def _aim_camera_at_beat_subject(
    cam: Dict[str, Any],
    staging: List[Dict[str, Any]],
    zone: Optional[Dict[str, Any]],
    shot_type: str,
    beat_idx: int,
    beat_env: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Guarantees every beat's 3D camera aims directly at its real visible subject
    (staged characters OR hero 3D zone objects) when no explicit numeric `fromPos` was provided.
    """
    out = copy.deepcopy(cam) if isinstance(cam, dict) else {}
    has_explicit_coords = (
        (
            isinstance(out.get("fromPos"), (list, tuple))
            and len(out["fromPos"]) == 3
            and isinstance(out.get("fromTarget"), (list, tuple))
            and len(out["fromTarget"]) == 3
        )
        or (out.get("position") is not None and (out.get("target") is not None or out.get("lookAt") is not None))
    )
    if has_explicit_coords:
        out["shotType"] = shot_type
        return out

    preset = copy.deepcopy(_SHOT_CAMERA_PRESETS.get(shot_type, _SHOT_CAMERA_PRESETS["crane_wide_3d"]))
    explicit_fov = out.get("fov")
    # Determine focal center from staged characters or hero zone prop
    tx, ty, tz = 0.0, 1.55, 0.4
    if staging:
        xs = [safe_float(s["position"][0], 0.0) for s in staging if isinstance(s.get("position"), (list, tuple)) and len(s["position"]) >= 3]
        zs = [safe_float(s["position"][2], 1.5) for s in staging if isinstance(s.get("position"), (list, tuple)) and len(s["position"]) >= 3]
        if xs and zs:
            tx = sum(xs) / float(len(xs))
            tz = sum(zs) / float(len(zs))
            ty = 1.55 if shot_type in ("character_reaction", "character_two_hand_demo") else 1.45
    elif zone and isinstance(zone.get("objects3D"), list) and zone["objects3D"]:
        hero_obj = zone["objects3D"][0]
        hp = hero_obj.get("position")
        if isinstance(hp, (list, tuple)) and len(hp) >= 3:
            tx = safe_float(hp[0], 0.0)
            ty = max(1.3, safe_float(hp[1], 0.0) + 1.35)
            tz = safe_float(hp[2], -2.0)

    sign = 1.0 if beat_idx % 2 == 0 else -1.0
    if shot_type in ("character_reaction", "character_two_hand_demo"):
        dist = 4.6 if shot_type == "character_reaction" else 5.4
        out["fromPos"] = [round(tx + 0.5 * sign, 2), round(ty + 0.25, 2), round(tz + dist, 2)]
        out["toPos"] = [round(tx - 0.35 * sign, 2), round(ty + 0.2, 2), round(tz + dist - 0.7, 2)]
        out["fromTarget"] = [round(tx, 2), round(ty, 2), round(tz, 2)]
        out["toTarget"] = [round(tx, 2), round(ty, 2), round(tz, 2)]
        out["fov"] = explicit_fov if explicit_fov is not None else 40.0
    elif shot_type in ("macro_detail_3d", "diegetic_screen_push"):
        # Aim toward hero prop while keeping any staged foreground character cleanly visible in 9:16!
        ptx, pty, ptz = tx, ty, tz
        if zone and isinstance(zone.get("objects3D"), list) and zone["objects3D"]:
            hp = zone["objects3D"][0].get("position")
            if isinstance(hp, (list, tuple)) and len(hp) >= 3:
                hx, hy, hz = safe_float(hp[0], 0.0), max(1.5, safe_float(hp[1], 0.0) + 1.4), safe_float(hp[2], -2.0)
                if staging:
                    ptx = (hx * 0.52 + tx * 0.48)
                    pty = (hy * 0.52 + ty * 0.48)
                    ptz = (hz * 0.5 + tz * 0.5)
                else:
                    ptx, pty, ptz = hx, hy, hz
        dist_m = 6.2 if staging else 5.0
        out["fromPos"] = [round(ptx + 0.9 * sign, 2), round(pty + 0.35, 2), round(ptz + dist_m, 2)]
        out["toPos"] = [round(ptx + 0.3 * sign, 2), round(pty + 0.25, 2), round(ptz + dist_m - 0.9, 2)]
        out["fromTarget"] = [round(ptx, 2), round(pty, 2), round(ptz, 2)]
        out["toTarget"] = [round(ptx, 2), round(pty, 2), round(ptz, 2)]
        out["fov"] = explicit_fov if explicit_fov is not None else (46.0 if staging else 38.0)
    else:
        # When looking up at a starry dark sky beat (`starfieldOpacity >= 0.6`), tilt camera subtly upward so the pitch-black starfield fills ~40% of the 9:16 frame!
        is_starry_sky = bool(beat_env and safe_float(beat_env.get("starfieldOpacity"), 0.0) >= 0.6)
        sky_cam_y = 1.95 if is_starry_sky else round(preset["fromPos"][1] * 0.85, 2)
        sky_cam_y_to = 1.85 if is_starry_sky else round(preset["toPos"][1] * 0.85, 2)
        sky_tgt_y = round(ty + 0.95, 2) if is_starry_sky else round(ty, 2)
        out["fromPos"] = [round(tx + preset["fromPos"][0] * 0.65 * sign, 2), sky_cam_y, round(max(6.8, tz + 6.4), 2)]
        out["toPos"] = [round(tx + preset["toPos"][0] * 0.5 * sign, 2), sky_cam_y_to, round(max(5.8, tz + 5.4), 2)]
        out["fromTarget"] = [round(tx, 2), sky_tgt_y, round(min(tz, 0.2), 2)]
        out["toTarget"] = [round(tx, 2), sky_tgt_y, round(min(tz, 0.2), 2)]
        out["fov"] = explicit_fov if explicit_fov is not None else (48.0 if is_starry_sky else preset["fov"])
    out["shotType"] = shot_type
    return out


def _apply_camera_for_shot(base_cam: Optional[Dict[str, Any]], shot_type: str, sub_idx: int) -> Dict[str, Any]:
    """Builds a crisp 3D camera directive tailored to `shot_type`, varying orbit smoothly across split beats."""
    preset = copy.deepcopy(_SHOT_CAMERA_PRESETS.get(shot_type, _SHOT_CAMERA_PRESETS["crane_wide_3d"]))
    cam = copy.deepcopy(base_cam) if isinstance(base_cam, dict) else {}
    cam["shotType"] = shot_type
    if sub_idx > 0 or not cam.get("fromPos"):
        # Shift horizontal angle gently so consecutive split beats always feel like fresh camera cuts!
        sign = 1.0 if sub_idx % 2 == 0 else -1.0
        cam["fromPos"] = [round(preset["fromPos"][0] * sign, 2), preset["fromPos"][1], preset["fromPos"][2]]
        cam["toPos"] = [round(preset["toPos"][0] * sign, 2), preset["toPos"][1], preset["toPos"][2]]
        cam["fromTarget"] = list(preset["fromTarget"])
        cam["toTarget"] = list(preset["toTarget"])
        cam["fov"] = preset["fov"]
    return cam


def _enforce_shot_variety_and_anti_streak(beats: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
    """
    Guarantees EVERY normalized storyboard passes V7 Shot Variety rules BEFORE Pydantic/Validator:
      - `3D Spatial/Mechanism >= 60%` (`pureCharacterRatio <= 0.40`)
      - Zero streaks of `> 2` consecutive identical `shotType`s!
    Returns `(balanced_beats, adjusted_count)`.
    """
    if not beats:
        return beats, 0

    adjusted = 0
    rot_i = 0

    # Pass 1: Break any consecutive streak >= 3 (max allowed = 2)
    for i in range(len(beats)):
        cam = as_dict(beats[i].get("camera"))
        beats[i]["camera"] = cam
        cur = str(cam.get("shotType") or "crane_wide_3d")
        prev1 = str(as_dict(beats[i - 1].get("camera")).get("shotType") or "") if i >= 1 else ""
        prev2 = str(as_dict(beats[i - 2].get("camera")).get("shotType") or "") if i >= 2 else ""
        if cur == prev1 and cur == prev2:
            nxt = _SPATIAL_SHOT_ROTATION[rot_i % len(_SPATIAL_SHOT_ROTATION)]
            while nxt == prev1:
                rot_i += 1
                nxt = _SPATIAL_SHOT_ROTATION[rot_i % len(_SPATIAL_SHOT_ROTATION)]
            beats[i]["camera"] = _apply_camera_for_shot(cam, nxt, i + 1)
            rot_i += 1
            adjusted += 1

    # Pass 2: Enforce `pureCharacterRatio <= 0.40` (i.e. spatial/mechanism >= 60%)
    total = len(beats)
    max_pure_char = int(math.floor(total * 0.40 + 1e-9))
    pure_indices = [
        i for i, b in enumerate(beats)
        if str(as_dict(b.get("camera")).get("shotType") or "") in PURE_CHARACTER_SHOT_TYPES
    ]
    if len(pure_indices) > max_pure_char:
        narrator_pure = [i for i in pure_indices if as_dict(beats[i].get("speech")).get("mode") != "dialogue"]
        dialogue_pure = [i for i in pure_indices if as_dict(beats[i].get("speech")).get("mode") == "dialogue"]
        convert_order = narrator_pure + dialogue_pure
        need_convert = len(pure_indices) - max_pure_char
        for idx in convert_order[:need_convert]:
            prev_st = str(as_dict(beats[idx - 1].get("camera")).get("shotType") or "") if idx >= 1 else ""
            next_st = str(as_dict(beats[idx + 1].get("camera")).get("shotType") or "") if idx + 1 < total else ""
            cand = _SPATIAL_SHOT_ROTATION[rot_i % len(_SPATIAL_SHOT_ROTATION)]
            for _ in range(len(_SPATIAL_SHOT_ROTATION)):
                if cand != prev_st and cand != next_st:
                    break
                rot_i += 1
                cand = _SPATIAL_SHOT_ROTATION[rot_i % len(_SPATIAL_SHOT_ROTATION)]
            beats[idx]["camera"] = _apply_camera_for_shot(as_dict(beats[idx].get("camera")), cand, idx + 1)
            rot_i += 1
            adjusted += 1

    # Pass 3: Re-check no streak > 2 after spatial conversions
    for i in range(2, len(beats)):
        cur = str(as_dict(beats[i].get("camera")).get("shotType") or "")
        p1 = str(as_dict(beats[i - 1].get("camera")).get("shotType") or "")
        p2 = str(as_dict(beats[i - 2].get("camera")).get("shotType") or "")
        if cur == p1 and cur == p2:
            cand = _SPATIAL_SHOT_ROTATION[(rot_i + 1) % len(_SPATIAL_SHOT_ROTATION)]
            if cand == p1:
                cand = _SPATIAL_SHOT_ROTATION[(rot_i + 2) % len(_SPATIAL_SHOT_ROTATION)]
            beats[i]["camera"] = _apply_camera_for_shot(beats[i].get("camera"), cand, i + 1)
            rot_i += 1
            adjusted += 1

    return beats, adjusted


def normalize_external_v7_json(
    raw: Dict[str, Any],
    channel_brand: Optional[str] = None,
    enforce_shot_balance: bool = True,
    preserve_beat_structure: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Universal pre-validation normalizer for external AI JSON -> native Engine V7 Storyboard.
    Handles:
      - `schemaVersion` -> `version`/`engine`
      - `scenes` / `shots` -> `beats`, `sceneId` -> `beatId`, `actors` -> `staging`,
        `audio.tracks` -> `speech` + `sfx`
      - `custom3DBlocks` -> `objects3D`, `customSvgSceneryLayers` -> `backdropLayers` + `objects3D`
      - string `world.zones[].topology` (e.g. `"enclosed_box"`, `"aerial_void"`) -> full TopologySpecV7
      - Auto-splitting long scenes (`> 3.5s` or multi-track) into snappy `1.5–2.8s` V7 beats
      - Strict narrator lip-sync lock (`lipSyncTargetId = None`)
      - Automatic 3D shot variety balancing (`>= 60%` spatial/mechanism, max streak `<= 2`)
    """
    if not isinstance(raw, dict):
        raise ValueError("JSON đầu vào phải là một đối tượng `{...}`.")

    data = copy.deepcopy(raw)
    effective_preserve_beats = bool(preserve_beat_structure) or is_audio_locked_storyboard_v7(raw)
    actions: List[str] = []
    normalized = False

    # 1. Version / Engine / Metadata keys
    if "schemaVersion" in data or "schema_version" in data:
        actions.append(f"Chuẩn hóa `schemaVersion` -> `version: 7.0`, `engine: v7_3d_hybrid`.")
        normalized = True
    data["version"] = "7.0"
    data["engine"] = "v7_3d_hybrid"
    story_meta = as_dict(data.get("meta"))
    story_genre = str(story_meta.get("genre") or data.get("genre") or "").strip()
    story_mood = str(story_meta.get("mood") or data.get("mood") or "").strip()
    if not story_genre:
        story_text_peek = f"{data.get('title') or ''} {json.dumps(data.get('scenes') or data.get('beats') or [], ensure_ascii=False)[:1800]}".lower()
        if any(k in story_text_peek for k in ("sự tích", "truyền thuyết", "lịch sử", "cổ trang", "thế kỷ", "lê lợi", "nghĩa quân", "hoàng cung", "vua ", "triều đình")):
            story_genre = "historical"
        elif any(k in story_text_peek for k in ("kinh dị", "ma quái", "bóng trắng", "truyền thuyết đô thị", "rùng rợn")):
            story_genre = "horror"
    if story_genre:
        data["genre"] = story_genre
    elif not data.get("genre"):
        data["genre"] = "explainer_general"
    if not data.get("pacingMode"):
        genre_hint = f"{story_genre} {story_mood}".lower()
        if any(k in genre_hint for k in ("horror", "kinh dị", "urban_legend", "truyền thuyết đô thị", "mystery", "bí ẩn")):
            data["pacingMode"] = "slow_dread"
        elif any(k in genre_hint for k in ("science", "khoa học", "comedy", "hài", "short", "ngắn")):
            data["pacingMode"] = "fast_viral"
        else:
            data["pacingMode"] = "balanced"
    if not data.get("storyId"):
        data["storyId"] = str(data.get("projectId") or data.get("id") or "story_v7_imported")
    if not data.get("title"):
        _meta_d = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
        data["title"] = str(data.get("projectTitle") or data.get("videoTitle") or data.get("name") or _meta_d.get("title") or _meta_d.get("projectTitle") or "Infinite 3D Story")
    if channel_brand and channel_brand.strip():
        data["channelBrand"] = channel_brand.strip()[:24]
    elif not data.get("channelBrand"):
        data["channelBrand"] = "YTBER"

    # Aspect ratio / export frame normalization (`meta.aspectRatio` + root overrides).
    # Import locally to avoid any circular import cost at module load.
    from backend.director_v7.aspect import align_aspect_and_dimensions, extract_explicit_aspect_ratio

    explicit_aspect = extract_explicit_aspect_ratio(data)
    if explicit_aspect is not None or data.get("width") is not None or data.get("height") is not None:
        raw_w = data.get("width") if data.get("width") is not None else 1080
        raw_h = data.get("height") if data.get("height") is not None else 1920
        ratio, aligned_w, aligned_h = align_aspect_and_dimensions(raw_w, raw_h, explicit_aspect)
        if data.get("aspectRatio") != ratio or data.get("width") != aligned_w or data.get("height") != aligned_h:
            actions.append(f"Chuẩn hóa tỉ lệ khung hình {ratio} ({aligned_w}x{aligned_h}).")
            normalized = True
        data["aspectRatio"] = ratio
        data["width"] = aligned_w
        data["height"] = aligned_h

    # 2. Extract & Normalize Zones (`world.zones` as list OR dict[id, dict] / `zones` / `locations` / `environments`)
    raw_world = data.get("world")
    if isinstance(raw_world, list):
        raw_zones = normalize_named_collection_to_list(raw_world, id_key="id")
        normalized = True
    elif isinstance(raw_world, dict) and raw_world.get("zones") is not None:
        if isinstance(raw_world.get("zones"), dict):
            normalized = True
        raw_zones = normalize_named_collection_to_list(raw_world.get("zones"), id_key="id", wrapper_keys=("zones",))
    elif isinstance(raw_world, dict) and raw_world.get("locations") is not None:
        raw_zones = normalize_named_collection_to_list(raw_world.get("locations"), id_key="id", wrapper_keys=("locations",))
        actions.append("Chuyển đổi `world.locations` -> `world.zones`.")
        normalized = True
    elif data.get("zones") is not None:
        raw_zones = normalize_named_collection_to_list(data.get("zones"), id_key="id", wrapper_keys=("zones",))
        actions.append("Đưa `zones` ở cấp gốc vào `world.zones`.")
        normalized = True
    elif data.get("locations") is not None:
        raw_zones = normalize_named_collection_to_list(data.get("locations"), id_key="id", wrapper_keys=("locations",))
        actions.append("Chuyển đổi `locations` -> `world.zones`.")
        normalized = True
    elif data.get("environments") is not None:
        raw_zones = normalize_named_collection_to_list(data.get("environments"), id_key="id", wrapper_keys=("environments",))
        actions.append("Chuyển đổi `environments` -> `world.zones`.")
        normalized = True
    else:
        raw_zones = []

    norm_zones: List[Dict[str, Any]] = []
    zone_ids_seen: set[str] = set()
    for zi, z_raw in enumerate(raw_zones):
        if not isinstance(z_raw, dict):
            continue
        z = copy.deepcopy(z_raw)
        if story_genre and not z.get("_storyGenre"):
            z["_storyGenre"] = story_genre
        if story_mood and not z.get("_storyMood"):
            z["_storyMood"] = story_mood
        zid = str(z.get("id") or z.get("zoneId") or z.get("locationId") or f"zone_{zi + 1}")
        z["id"] = zid
        z["name"] = str(z.get("name") or z.get("title") or zid)
        zone_ids_seen.add(zid)

        if z.get("palette") is not None:
            z["palette"] = normalize_palette_to_dict(z.get("palette"))
        if isinstance(z.get("topology"), dict) and z["topology"].get("type"):
            z["_explicitTopologyDict"] = True

        topo_obj, topo_was_expanded = _expand_topology_from_string_or_dict(z.get("topology"), z)
        z["topology"] = topo_obj
        if topo_was_expanded:
            actions.append(f"Mở rộng `topology` dạng chuỗi của zone '{zid}' thành object `{topo_obj['type']}` chuẩn V7.")
            normalized = True

        # Merge `objects3D` (list OR dict[id, dict]) + `custom3DBlocks` + `props3D`
        objs = normalize_named_collection_to_list(z.get("objects3D"), id_key="id")
        for extra_key in ("custom3DBlocks", "blocks3D", "props3D"):
            if isinstance(z.get(extra_key), list) and z[extra_key]:
                converted = _convert_custom_3d_blocks_to_objects3d(z[extra_key], zi)
                objs.extend(converted)
                actions.append(f"Chuyển đổi {len(converted)} khối `{extra_key}` trong zone '{zid}' -> `objects3D`.")
                normalized = True

        # Convert `customSvgSceneryLayers` -> `backdropLayers` + depth-layered `plane_svg` objects
        for svg_key in ("customSvgSceneryLayers", "sceneryLayers", "svgLayers"):
            if isinstance(z.get(svg_key), list) and z[svg_key]:
                bl, plane_objs = _convert_svg_scenery_layers(z[svg_key], zi)
                _cur_bl = list(z.get("backdropLayers") or []) if isinstance(z.get("backdropLayers"), list) else []
                _seen_bl_ids = {str(x.get("id") or "") for x in _cur_bl if isinstance(x, dict) and x.get("id")}
                z["backdropLayers"] = _cur_bl + [x for x in bl if not (isinstance(x, dict) and str(x.get("id") or "") in _seen_bl_ids)]
                objs.extend(plane_objs)
                actions.append(f"Chuyển đổi {len(bl)} lớp `{svg_key}` trong zone '{zid}' -> `backdropLayers` & `objects3D`.")
                normalized = True

        z["objects3D"] = objs
        z["modifiers"] = normalize_named_collection_to_list(z.get("modifiers"), id_key="id")
        z["atmosphere"] = as_dict(z.get("atmosphere"))
        norm_zones.append(z)

    # 3. Extract & Normalize Cast (`list[dict]`, `dict[id, dict]`, or `{"characters": [...]}`!)
    raw_cast = normalize_named_collection_to_list(data.get("cast"), id_key="id", wrapper_keys=("characters", "cast", "actors"))
    if not raw_cast:
        for alt_cast_key in ("characters", "actors"):
            cand_cast = normalize_named_collection_to_list(data.get(alt_cast_key), id_key="id", wrapper_keys=("characters", "actors"))
            if cand_cast:
                raw_cast = cand_cast
                actions.append(f"Chuyển đổi `{alt_cast_key}` -> `cast`.")
                normalized = True
                break
    norm_cast: List[Dict[str, Any]] = []
    cast_ids_seen: set[str] = set()
    cast_name_to_id: Dict[str, str] = {}
    for ci, c_raw in enumerate(raw_cast):
        if not isinstance(c_raw, dict):
            continue
        c = copy.deepcopy(c_raw)
        cid = str(c.get("id") or c.get("characterId") or c.get("actorId") or f"char_{ci + 1}")
        c["id"] = cid
        c["name"] = str(c.get("name") or cid)
        c = _enrich_cast_member_dna(c, ci)
        cast_ids_seen.add(cid)
        cast_name_to_id[cid.lower()] = cid
        cast_name_to_id[c["name"].strip().lower()] = cid
        norm_cast.append(c)

    # 4. Extract Source Sequence (`beats` OR external `scenes` / `shots` / `segments` / `timeline`)
    using_external_scenes = False
    raw_items: List[Dict[str, Any]] = []
    if isinstance(data.get("beats"), list) and len(data["beats"]) > 0:
        raw_items = [x for x in data["beats"] if isinstance(x, dict)]
    else:
        for seq_key in ("scenes", "shots", "segments", "timeline", "frames"):
            if isinstance(data.get(seq_key), list) and len(data[seq_key]) > 0:
                raw_items = [x for x in data[seq_key] if isinstance(x, dict)]
                using_external_scenes = True
                normalized = True
                actions.append(f"Ánh xạ `{seq_key}` ({len(raw_items)} cảnh) -> `beats` chuẩn V7.")
                break

    # Auto-register any inline zones/environments declared directly on scenes!
    for si, sc in enumerate(raw_items):
        if isinstance(sc.get("topology"), (str, dict)) and not sc.get("zoneId") and not sc.get("locationId"):
            inline_zid = str(sc.get("sceneId") or sc.get("id") or f"zone_scene_{si + 1}")
            if inline_zid not in zone_ids_seen:
                topo_obj, _ = _expand_topology_from_string_or_dict(sc.get("topology"), sc)
                objs = _convert_custom_3d_blocks_to_objects3d(sc.get("custom3DBlocks"), si)
                bl, plane_objs = _convert_svg_scenery_layers(sc.get("customSvgSceneryLayers"), si)
                norm_zones.append({
                    "id": inline_zid,
                    "name": str(sc.get("title") or inline_zid),
                    "topology": topo_obj,
                    "atmosphere": sc.get("atmosphere") if isinstance(sc.get("atmosphere"), dict) else {},
                    "objects3D": objs + plane_objs,
                    "backdropLayers": bl,
                    "modifiers": list(sc.get("modifiers") or []) if isinstance(sc.get("modifiers"), list) else [],
                })
                zone_ids_seen.add(inline_zid)
                sc["zoneId"] = inline_zid
                normalized = True

    # Inline zones created from scene data receive the same story-wide style context.
    for z in norm_zones:
        if story_genre and not z.get("_storyGenre"):
            z["_storyGenre"] = story_genre
        if story_mood and not z.get("_storyMood"):
            z["_storyMood"] = story_mood

    for si, sc in enumerate(raw_items):
        # Also pick up scene-level `custom3DBlocks` / `customSvgSceneryLayers` into the referenced zone
        ref_zid = str(sc.get("zoneId") or sc.get("locationId") or sc.get("zone") or (norm_zones[0]["id"] if norm_zones else "zone_1"))
        target_z = next((z for z in norm_zones if z["id"] == ref_zid), None)
        if target_z is not None:
            if isinstance(sc.get("custom3DBlocks"), list) and sc["custom3DBlocks"]:
                added = _convert_custom_3d_blocks_to_objects3d(sc["custom3DBlocks"], si + 50)
                target_z["objects3D"].extend(added)
                normalized = True
            if isinstance(sc.get("customSvgSceneryLayers"), list) and sc["customSvgSceneryLayers"]:
                bl, plane_objs = _convert_svg_scenery_layers(sc["customSvgSceneryLayers"], si + 50)
                target_z.setdefault("backdropLayers", []).extend(bl)
                target_z["objects3D"].extend(plane_objs)
                normalized = True

    # Auto-register per-scene zones when external scenes provide distinct `visual_prompt` /
    # `visualPrompt` / `setting` / `location` descriptions WITHOUT explicit `world.zones[]`!
    if not norm_zones and raw_items:
        seen_scene_desc: Dict[str, str] = {}
        for si, sc in enumerate(raw_items):
            if sc.get("zoneId") or sc.get("locationId") or sc.get("zone"):
                continue
            sc_vis_txt = str(
                sc.get("visual_prompt")
                or sc.get("visualPrompt")
                or sc.get("setting")
                or sc.get("location")
                or sc.get("background")
                or as_dict(sc.get("visual")).get("visual_prompt")
                or as_dict(sc.get("visual")).get("actionDescription")
                or ""
            ).strip()
            if not sc_vis_txt:
                continue
            dedupe_k = " ".join(sc_vis_txt.lower().split())[:140]
            if dedupe_k in seen_scene_desc:
                sc["zoneId"] = seen_scene_desc[dedupe_k]
                continue
            sz_id = str(sc.get("sceneId") or sc.get("id") or f"zone_scene_{si + 1}")
            if not sz_id.startswith("zone_"):
                sz_id = f"zone_scene_{si + 1}_{re.sub(r'[^a-z0-9_]+', '_', sz_id.lower()).strip('_')[:16]}"
            zone_hint = {
                "id": sz_id,
                "name": str(sc.get("title") or sc_vis_txt[:48]),
                "description": sc_vis_txt,
                "visual_prompt": sc_vis_txt,
                "_storyGenre": story_genre,
                "_storyMood": story_mood,
                "_autoCreatedZone": True,
                "keyProps": extract_visual_prop_hints_from_text(sc_vis_txt),
            }
            topo_obj, _ = _expand_topology_from_string_or_dict(sc.get("topology"), zone_hint)
            norm_zones.append({
                **zone_hint,
                "topology": topo_obj,
                "atmosphere": sc.get("atmosphere") if isinstance(sc.get("atmosphere"), dict) else {},
                "objects3D": _convert_custom_3d_blocks_to_objects3d(sc.get("custom3DBlocks"), si),
                "modifiers": [],
            })
            zone_ids_seen.add(sz_id)
            seen_scene_desc[dedupe_k] = sz_id
            sc["zoneId"] = sz_id
            normalized = True
        if norm_zones:
            actions.append(f"Tự động dựng {len(norm_zones)} zone 3D riêng biệt từ `visual_prompt`/`setting` của từng cảnh.")

    if not norm_zones:
        norm_zones.append({
            "id": "zone_default",
            "name": "Không gian 3D mặc định",
            "topology": copy.deepcopy(_TOPOLOGY_STRING_DEFAULTS["enclosed_box"]),
            "atmosphere": {},
            "objects3D": [],
            "modifiers": [],
        })
        zone_ids_seen.add("zone_default")
        actions.append("Tạo `zone_default` (`enclosed_box`) do JSON thiếu định nghĩa không gian.")
        normalized = True

    for z in norm_zones:
        if story_genre and not z.get("_storyGenre"):
            z["_storyGenre"] = story_genre
        if story_mood and not z.get("_storyMood"):
            z["_storyMood"] = story_mood

    # Auto-register any actors referenced in scenes/beats that weren't listed in `cast[]`
    for sc in raw_items:
        for st in _extract_scene_staging(sc, cast_name_to_id=cast_name_to_id):
            cid = st["characterId"]
            if cid and cid not in cast_ids_seen:
                cast_ids_seen.add(cid)
                new_cm = _enrich_cast_member_dna({"id": cid, "name": cid.replace("_", " ").title()}, len(norm_cast))
                cast_name_to_id[cid.lower()] = cid
                cast_name_to_id[new_cm["name"].lower()] = cid
                norm_cast.append(new_cm)
                normalized = True

    default_zone_id = norm_zones[0]["id"]
    cast_id_list = [c["id"] for c in norm_cast]

    def _resolve_beat_zone_id(sc_dict: Dict[str, Any]) -> str:
        vis_d = as_dict(sc_dict.get("visual"))
        raw_z = str(
            sc_dict.get("zoneId")
            or sc_dict.get("locationId")
            or sc_dict.get("zone")
            or sc_dict.get("setId")
            or vis_d.get("zoneId")
            or vis_d.get("locationId")
            or vis_d.get("zone")
            or ""
        ).strip()
        if raw_z in zone_ids_seen:
            return raw_z
        if raw_z:
            low_z = raw_z.lower()
            slug_z = re.sub(r"[^a-z0-9]+", "", low_z)
            for z_item in norm_zones:
                zid_cand = str(z_item["id"])
                zname_cand = str(z_item.get("name") or "").lower()
                if zid_cand.lower() == low_z or re.sub(r"[^a-z0-9]+", "", zid_cand.lower()) == slug_z:
                    return zid_cand
                if low_z in zname_cand or (len(slug_z) >= 4 and slug_z in re.sub(r"[^a-z0-9]+", "", zid_cand.lower())):
                    return zid_cand
        return default_zone_id

    # Tier 1 Procedural 3D Scene Compiler: ensure EVERY zone has real 3D scenery (`objects3D` + `backdropLayers` + `atmosphere`)!
    raw_beats_by_zone: Dict[str, List[Dict[str, Any]]] = {z["id"]: [] for z in norm_zones}
    for sc in raw_items:
        rz = _resolve_beat_zone_id(sc)
        raw_beats_by_zone[rz].append(sc)

    procedural_compiled_zones = 0
    for zi, z in enumerate(norm_zones):
        z, was_compiled = _compile_procedural_3d_zone(
            z, zi, raw_beats_by_zone.get(z["id"], []), topic_title=str(data.get("title") or "")
        )
        z.pop("_storyGenre", None)
        z.pop("_storyMood", None)
        z.pop("_explicitTopologyDict", None)
        z.pop("_autoCreatedZone", None)
        if was_compiled:
            procedural_compiled_zones += 1
            normalized = True

    # Attach any cached Gemini prop artwork to cast members who carry it.
    for cast_member in norm_cast:
        held_label = str(cast_member.get("heldPropLabel") or "").strip()
        if not held_label or cast_member.get("heldPropSvg"):
            continue
        for zone in norm_zones:
            zone_id = str(zone.get("id") or "")
            staged_here = any(
                str(as_dict(stage).get("characterId") or "") == str(cast_member.get("id") or "")
                for raw_beat in raw_beats_by_zone.get(zone_id, [])
                for stage in as_list(raw_beat.get("staging"))
            )
            if not staged_here:
                continue
            cached_prop = load_cached_visual_svgs(
                str(data.get("title") or zone.get("name") or ""),
                [held_label],
                palette=normalize_palette_to_dict(zone.get("palette")),
                asset_kind="prop",
            ).get(held_label.casefold())
            if cached_prop:
                cast_member["heldPropSvg"] = cached_prop
                break
    if procedural_compiled_zones > 0:
        actions.append(
            f"Asset & Scene Compiler: đã dựng bối cảnh thật, vật dụng 3D/SVG & nền parallax cho {procedural_compiled_zones} zone."
        )
    zones_by_id_norm: Dict[str, Dict[str, Any]] = {z["id"]: z for z in norm_zones}

    # 5. Convert & Split Scenes -> Snappy V7 Beats (1.5–2.8s per beat when splitting long scenes!)
    norm_beats: List[Dict[str, Any]] = []
    source_scene_count = len(raw_items)
    already_paced_beats = (not using_external_scenes) and source_scene_count >= 8
    split_occurred = False
    global_shot_cursor = 0

    for si, sc in enumerate(raw_items):
        base_id = str(sc.get("beatId") or sc.get("sceneId") or sc.get("shotId") or sc.get("id") or f"beat_{si + 1:02d}")
        zid = _resolve_beat_zone_id(sc)

        scene_dur = safe_float(sc.get("durationSec") or sc.get("duration"), 2.4, 0.8, 30.0)
        scene_staging = _extract_scene_staging(sc, cast_name_to_id=cast_name_to_id)
        if any(k in sc for k in ("actors", "characters", "characterStates")) and "staging" not in sc:
            normalized = True
        # [auto-stage cast fallback]
        if (
            not scene_staging
            and cast_id_list
            and "staging" not in sc
            and not sc.get("actors")
            and not sc.get("characters")
            and not sc.get("characterStates")
        ):
            import unicodedata as _ud

            def _fold_vi(s: str) -> str:
                s_n = _ud.normalize("NFKD", str(s or "").replace("đ", "d").replace("Đ", "D"))
                return "".join(ch for ch in s_n if not _ud.combining(ch)).lower()

            _vis_d = as_dict(sc.get("visual"))
            _scene_blob = _fold_vi(" ".join([
                str(sc.get("title") or ""),
                str(sc.get("chapter") or ""),
                str(sc.get("location") or ""),
                str(sc.get("narration") or ""),
                str(sc.get("description") or ""),
                str(sc.get("visual_prompt") or sc.get("visualPrompt") or ""),
                str(_vis_d.get("actionDescription") or ""),
                str(_vis_d.get("setting") or ""),
            ]))
            _matched_cids: List[str] = []
            _aliases = sorted(
                ((str(k), str(v)) for k, v in cast_name_to_id.items() if k and v and len(str(k).strip()) >= 3),
                key=lambda kv: len(kv[0]),
                reverse=True,
            )
            for _alias_raw, _cid in _aliases:
                _alias_f = _fold_vi(_alias_raw).strip()
                if len(_alias_f) < 3 or _alias_f in ("narrator", "character", "nguoi dan chuyen"):
                    continue
                if re.search(rf"(?<!\w){re.escape(_alias_f)}(?!\w)", _scene_blob):
                    if _cid not in _matched_cids:
                        _matched_cids.append(_cid)
                if len(_matched_cids) >= 3:
                    break
            if not _matched_cids:
                _matched_cids = [cast_id_list[0]]
            _pos_map = {
                1: [(0.0, 0.0, 1.5)],
                2: [(-0.85, 0.0, 1.5), (0.85, 0.0, 1.5)],
                3: [(-1.2, 0.0, 1.5), (0.0, 0.0, 1.65), (1.2, 0.0, 1.5)],
            }
            _coords = _pos_map[min(3, len(_matched_cids))]
            for _ci, _cid in enumerate(_matched_cids):
                scene_staging.append({
                    "characterId": _cid,
                    "position": list(_coords[_ci]),
                    "expression": "calm_smile",
                })
            normalized = True
        if "audio" in sc or "audioTracks" in sc or "speechSegments" in sc or "voiceover" in sc:
            normalized = True

        speech_items, scene_sfx, scene_bgm = _extract_speech_items_and_audio_cues(sc, cast_id_list)
        if not speech_items:
            vis_desc = str(as_dict(sc.get("visual")).get("actionDescription") or "").strip()
            fallback_line = vis_desc or str(sc.get("description") or "").strip()
            if not fallback_line:
                t_cand = str(sc.get("title") or "").strip()
                fallback_line = t_cand if (t_cand and not _DUMMY_SPEECH_RE.match(t_cand)) else f"Diễn biến tại {zones_by_id_norm.get(zid, {}).get('name', 'bối cảnh')}."
            speech_items = [{"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": fallback_line, "durationSec": None}]

        # Expand long single speech items into snappy 1.5–2.8s sub-beats ONLY during initial import
        # (NEVER re-split after TTS/audio locking or when preserve_beat_structure is enabled!)
        expanded_sub_speeches: List[Dict[str, Any]] = []
        per_item_est = scene_dur / float(max(1, len(speech_items)))
        if effective_preserve_beats:
            raw_sp = sc.get("speech") if isinstance(sc.get("speech"), dict) else None
            if raw_sp is not None:
                sp_mode = "dialogue" if str(raw_sp.get("mode") or "narrator").strip().lower() == "dialogue" else "narrator"
                sp_id = str(raw_sp.get("speakerId") or "").strip() if sp_mode == "dialogue" else None
                locked_dur = safe_float(sc.get("durationSec"), per_item_est, 0.5, 12.0)
                expanded_sub_speeches.append({
                    "mode": sp_mode,
                    "speakerId": sp_id or None,
                    "lipSyncTargetId": (str(raw_sp.get("lipSyncTargetId") or sp_id or "").strip() or None) if sp_mode == "dialogue" else None,
                    "text": str(raw_sp.get("text") or "").strip(),
                    "durationSec": round(locked_dur, 3),
                    "audioDurationSec": raw_sp.get("audioDurationSec"),
                    "actualDurationSec": raw_sp.get("actualDurationSec"),
                })
            else:
                first_item = speech_items[0]
                locked_dur = safe_float(sc.get("durationSec") or first_item.get("durationSec"), per_item_est, 0.5, 12.0)
                expanded_sub_speeches.append({
                    "mode": first_item["mode"],
                    "speakerId": first_item["speakerId"] if first_item["mode"] == "dialogue" else None,
                    "lipSyncTargetId": first_item["lipSyncTargetId"] if first_item["mode"] == "dialogue" else None,
                    "text": first_item["text"],
                    "durationSec": round(locked_dur, 3),
                })
        else:
            for item in speech_items:
                item_dur = safe_float(item.get("durationSec"), per_item_est, 0.8, 30.0)
                words_n = len(str(item.get("text") or "").split())
                should_split = (
                    (item_dur > 6.5)
                    if already_paced_beats
                    else (item_dur > 3.5 or (using_external_scenes and words_n > 22))
                )
                if should_split:
                    # Target ~2.2s per V7 beat (strictly inside 1.5–2.8s rhythm!)
                    n_chunks = max(2, int(round(max(item_dur / 2.2, words_n / 13.0))))
                    n_chunks = min(6, n_chunks)
                    clauses = _split_vietnamese_clauses(item["text"], n_chunks)
                    sub_dur = max(1.5, min(2.8, item_dur / float(max(1, len(clauses)))))
                    if len(clauses) > 1:
                        split_occurred = True
                        normalized = True
                    for cl in clauses:
                        expanded_sub_speeches.append({
                            "mode": item["mode"],
                            "speakerId": item["speakerId"] if item["mode"] == "dialogue" else None,
                            "lipSyncTargetId": item["lipSyncTargetId"] if item["mode"] == "dialogue" else None,
                            "text": cl,
                            "durationSec": round(sub_dur, 2),
                        })
                else:
                    # Preserve exact native beat duration if already valid V7, clamp to [1.5, 2.8] when splitting external scenes
                    d_clamped = max(1.5, min(2.8, item_dur)) if (using_external_scenes and len(speech_items) > 1) else max(0.8, min(10.0, item_dur))
                    if len(speech_items) > 1:
                        split_occurred = True
                        normalized = True
                    expanded_sub_speeches.append({
                        "mode": item["mode"],
                        "speakerId": item["speakerId"] if item["mode"] == "dialogue" else None,
                        "lipSyncTargetId": item["lipSyncTargetId"] if item["mode"] == "dialogue" else None,
                        "text": item["text"],
                        "durationSec": round(d_clamped, 2),
                    })

        # Ensure any dialogue speaker exists in cast[] (resolving name aliases cleanly!)
        for sub_sp in expanded_sub_speeches:
            if sub_sp["mode"] == "dialogue" and sub_sp["speakerId"]:
                resolved_spk = cast_name_to_id.get(str(sub_sp["speakerId"]).strip().lower(), str(sub_sp["speakerId"]).strip())
                sub_sp["speakerId"] = resolved_spk
                sub_sp["lipSyncTargetId"] = resolved_spk
                if resolved_spk not in cast_ids_seen:
                    cast_ids_seen.add(resolved_spk)
                    new_cm = _enrich_cast_member_dna({"id": resolved_spk, "name": resolved_spk.replace("_", " ").title()}, len(norm_cast))
                    cast_name_to_id[resolved_spk.lower()] = resolved_spk
                    norm_cast.append(new_cm)

        visual_obj = as_dict(sc.get("visual"))
        base_cam = as_dict(sc.get("camera")) or as_dict(visual_obj.get("camera"))
        base_shot = str(
            base_cam.get("shotType")
            or base_cam.get("framing")
            or visual_obj.get("shotType")
            or visual_obj.get("framing")
            or ""
        ).strip()

        # Extract UniversalShortsV1 `explainerOverlay` (singular dict OR list) + `explainerOverlays`
        # HARD RULE: if `enabled === false` (or `show === false`), mark `explainerDisabled = True` -> ZERO overlay!
        raw_expl = sc.get("explainerOverlays") if sc.get("explainerOverlays") is not None else sc.get("explainerOverlay")
        explainer_disabled = False
        scene_explainers: List[Dict[str, Any]] = []
        if isinstance(raw_expl, dict) and (raw_expl.get("enabled") is False or raw_expl.get("show") is False):
            explainer_disabled = True
        elif raw_expl is False:
            explainer_disabled = True
        else:
            for x in as_list(raw_expl):
                if not isinstance(x, dict):
                    continue
                if x.get("enabled") is False or x.get("show") is False:
                    explainer_disabled = True
                    continue
                ov_copy = copy.deepcopy(x)
                if ov_copy.get("position") is not None:
                    ov_copy["position"] = map_overlay_position_safe_zone(ov_copy.get("position"))
                scene_explainers.append(ov_copy)

        # Extract UniversalShortsV1 `captions` (dict `{text, highlightWords}`, list[dict], list[str], or str)
        raw_caps = sc.get("captions")
        scene_hl_words = [str(w) for w in as_list(sc.get("highlightWords")) if isinstance(w, str) and w.strip()]
        scene_captions: List[Dict[str, Any]] = []
        if isinstance(raw_caps, dict):
            if raw_caps.get("highlightWords"):
                scene_hl_words.extend(
                    str(w) for w in as_list(raw_caps.get("highlightWords")) if isinstance(w, str) and w.strip()
                )
            if raw_caps.get("text"):
                scene_captions.append({"text": str(raw_caps["text"])})
        elif isinstance(raw_caps, list):
            for c_item in raw_caps:
                if isinstance(c_item, dict):
                    scene_captions.append(copy.deepcopy(c_item))
                elif isinstance(c_item, str) and c_item.strip():
                    scene_captions.append({"text": c_item.strip()})
        elif isinstance(raw_caps, str) and raw_caps.strip():
            scene_captions.append({"text": raw_caps.strip()})

        # Safely normalize `vfx` (dict OR list[dict] OR list[str]) + Real Dynamic VFX Engine effects!
        # V6 called this payload `moodVfx`; lift it directly into the Master/V7 renderer contract.
        raw_vfx = sc.get("vfx") if sc.get("vfx") is not None else sc.get("moodVfx") or sc.get("mood_vfx")
        scene_vfx: Dict[str, Any] = {}
        if isinstance(raw_vfx, dict):
            scene_vfx = copy.deepcopy(raw_vfx)
        elif isinstance(raw_vfx, list):
            for vi in raw_vfx:
                if isinstance(vi, dict):
                    if vi.get("type") == "vignette" and vi.get("strength") is not None:
                        scene_vfx["vignette"] = safe_float(vi["strength"], 0.18, 0.0, 0.5)
                    else:
                        scene_vfx.update(vi)

        shot_style = str(as_dict(sc.get("camera")).get("shotStyle") or sc.get("shotStyle") or "").strip().lower()
        def add_scene_effect(effect: str) -> None:
            effects = [str(x) for x in as_list(scene_vfx.get("effects")) if x]
            if effect not in effects:
                effects.append(effect)
            scene_vfx["effects"] = effects

        if shot_style in {"spotlight_dramatic", "spotlight", "dramatic_spotlight"}:
            add_scene_effect("spotlight_dramatic")
        elif shot_style in {"crash_zoom", "zoom_crash"}:
            add_scene_effect("crash_zoom")
            scene_vfx.setdefault("kenBurns", 0.06)
            scene_vfx.setdefault("microShakeSec", 0.22)

        raw_tr_val = sc.get("transition")
        beat_entry_transition = str(
            sc.get("entryTransition")
            or sc.get("transitionIn")
            or (raw_tr_val if isinstance(raw_tr_val, str) else as_dict(raw_tr_val).get("type"))
            or as_dict(sc.get("camera")).get("entryTransition")
            or as_dict(sc.get("camera")).get("transitionType")
            or sc.get("transitionType")
            or "hard_cut"
        ).strip().lower()

        # Enrich staging poses & expressions from beat-level cues AND normalize ALL pose synonyms!
        beat_text_preview = " ".join(str(x.get("text") or "") for x in expanded_sub_speeches)
        beat_vp_raw = str(
            sc.get("visual_prompt")
            or sc.get("visualPrompt")
            or visual_obj.get("visual_prompt")
            or visual_obj.get("visualPrompt")
            or visual_obj.get("actionDescription")
            or ""
        ).strip()
        beat_action_blob = f"{beat_vp_raw} {beat_text_preview}".lower()
        cutaway_info = _extract_cutaway_fields(sc)
        canonical_poses = {
            "cover_ears", "shield_head", "panic_fall", "point_up", "hold_tablet", "deep_breath", "idle_confident",
            "fear_crouch", "run_crouch", "hold_flashlight", "hold_doll",
        }
        for st in scene_staging:
            raw_pose = str(st.get("pose") or "").strip().lower()
            raw_act = str(st.get("action") or "").strip().lower()
            pose_blob = f"{raw_pose} {raw_act}".strip()
            cur_expr = str(st.get("expression") or "").strip().lower()

            if raw_pose not in canonical_poses:
                # 1. First map explicit pose/action synonyms (`covering_ears`, `hands_on_ears`, `pointing_up`, `falling`, etc.)
                if any(k in pose_blob for k in ("cover_ear", "covering_ear", "hands_on_ear", "hold_ear", "ear", "ôm tai", "bịt tai")):
                    st["pose"] = "cover_ears"
                elif any(k in pose_blob for k in ("shield_head", "shielding", "protect_head", "hands_on_head", "cover_head", "duck", "cower", "che đầu")):
                    st["pose"] = "shield_head"
                elif any(k in pose_blob for k in ("panic_fall", "falling", "free_fall", "fall", "flail", "arms_up", "rơi", "ngã")):
                    st["pose"] = "panic_fall"
                elif any(k in pose_blob for k in ("point_up", "pointing_up", "point_sky", "pointing", "point", "look_up", "chỉ lên", "chỉ tay")):
                    st["pose"] = "point_up"
                    st.setdefault("gazeTarget", "up")
                elif any(k in pose_blob for k in ("hold_tablet", "holding_tablet", "tablet", "clipboard", "hold_prop", "present", "máy tính bảng")):
                    st["pose"] = "hold_tablet"
                elif any(k in pose_blob for k in ("flashlight", "đèn pin", "rọi đèn")):
                    st["pose"] = "hold_flashlight"
                elif any(k in pose_blob for k in ("ôm búp bê", "búp bê", "hold_doll", "cradle_doll")):
                    st["pose"] = "hold_doll"
                elif any(k in pose_blob for k in ("chạy", "running", "run_crouch")):
                    st["pose"] = "run_crouch"
                elif any(k in pose_blob for k in ("khụy gối", "khuỵu gối", "co rúm", "fear_crouch")):
                    st["pose"] = "fear_crouch"
                elif any(k in pose_blob for k in ("deep_breath", "breathing", "inhale", "relieved", "relief", "celebrat", "arms_wide", "thở phào", "hít sâu")):
                    st["pose"] = "deep_breath"
                elif any(k in pose_blob for k in ("idle_confident", "confident", "hands_on_hips", "akimbo", "smug", "tự tin", "chống nạnh")):
                    st["pose"] = "idle_confident"
                # 2. Still generic/neutral? Infer directly from beat actionDescription & speech!
                elif any(k in beat_action_blob for k in ("ôm tai", "bịt tai", "cover_ears", "màng nhĩ", "vỡ tai")):
                    st["pose"] = "cover_ears"
                elif any(k in beat_action_blob for k in ("che đầu", "shield_head", "tia uv", "cực tím", "cháy nắng", "rát da")):
                    st["pose"] = "shield_head"
                elif any(k in beat_action_blob for k in ("rơi xuống", "rơi tự do", "panic_fall", "sụp xuống")):
                    st["pose"] = "panic_fall"
                elif any(k in beat_action_blob for k in ("chỉ lên", "nhìn lên", "ngước nhìn", "point_up", "bầu trời")):
                    st["pose"] = "point_up"
                    st.setdefault("gazeTarget", "up")
                elif any(k in beat_action_blob for k in ("máy tính bảng", "tablet", "hold_tablet", "bảng số liệu")):
                    st["pose"] = "hold_tablet"
                elif any(k in beat_action_blob for k in ("thở phào", "hít sâu", "deep_breath", "trở lại bình thường")):
                    st["pose"] = "deep_breath"
                elif any(k in beat_action_blob for k in ("đèn pin", "rọi đèn")):
                    st["pose"] = "hold_flashlight"
                elif any(k in beat_action_blob for k in ("ôm búp bê", "búp bê")):
                    st["pose"] = "hold_doll"
                elif any(k in beat_action_blob for k in ("chạy", "bỏ chạy", "quay đầu chạy")):
                    st["pose"] = "run_crouch"
                elif any(k in beat_action_blob for k in ("khụy gối", "khuỵu gối", "co rúm")):
                    st["pose"] = "fear_crouch"
                elif any(k in beat_action_blob for k in ("tự tin", "chống nạnh", "khoanh tay", "idle_confident", "tự đắc")):
                    st["pose"] = "idle_confident"
            if st.get("pose") == "point_up":
                st.setdefault("gazeTarget", "up")
            emotion_blob = f"{cur_expr} {beat_action_blob}"
            if any(k in emotion_blob for k in ("kinh hoàng", "hoảng loạn", "sợ hãi", "hoảng sợ", "bóng trắng", "ma xuất hiện", "terrified", "horrified")):
                st["expression"] = "panic"
                st["faceTint"] = "pale_blue"
                st["faceEffect"] = "sweat_drop"
            elif any(k in emotion_blob for k in ("bàng hoàng", "sốc", "giật mình", "shocked", "stunned")):
                st["expression"] = "shocked"
            elif any(k in emotion_blob for k in ("u uất", "u ám", "nghiêm túc", "đau buồn", "serious")):
                st["expression"] = "serious"
                if "u uất" in emotion_blob or "u ám" in emotion_blob:
                    st["faceTint"] = "pale_blue"
            elif not cur_expr or cur_expr in ("neutral", "calm_smile"):
                if any(k in beat_action_blob for k in ("ôm tai", "màng nhĩ", "đau đớn", "nhăn mặt", "cháy nắng", "rát", "pain")):
                    st["expression"] = "pain"
                elif any(k in beat_action_blob for k in ("hoảng loạn", "hét", "rơi tự do", "panic", "kinh hoàng")):
                    st["expression"] = "panic"
                elif any(k in beat_action_blob for k in ("sốc", "bàng hoàng", "tối đen", "đen kịt", "shock")):
                    st["expression"] = "shocked"
                elif any(k in beat_action_blob for k in ("thở phào", "nhẹ nhõm", "relieved", "an toàn")):
                    st["expression"] = "relieved"
                elif any(k in beat_action_blob for k in ("tự tin", "tự đắc", "smug", "nhếch mép")):
                    st["expression"] = "smug"
                elif any(k in beat_action_blob for k in ("nghiêm túc", "cảnh báo", "serious")):
                    st["expression"] = "serious"

        for sub_i, sub_sp in enumerate(expanded_sub_speeches):
            beat_id = base_id if len(expanded_sub_speeches) == 1 else f"{base_id}_{sub_i + 1}"
            # Compute real per-beat environment & dynamic VFX layers!
            zone_ref = zones_by_id_norm.get(zid) or {}
            beat_env = infer_environment_spec(sc, base_env=as_dict(zone_ref.get("environment")), text_hint=sub_sp["text"])
            dyn_effects = infer_beat_vfx_effects(sc, text_hint=sub_sp["text"])
            horror_style = any(k in f"{story_genre} {story_mood}".lower() for k in ("horror", "kinh dị", "urban_legend", "truyền thuyết đô thị", "dark_fantasy"))
            if horror_style and "vignette_focus" not in dyn_effects:
                dyn_effects.append("vignette_focus")
            beat_vfx_out = copy.deepcopy(scene_vfx) if scene_vfx else {}
            if dyn_effects:
                prev_effs = [str(e) for e in as_list(beat_vfx_out.get("effects")) if e]
                for ef in dyn_effects:
                    if ef not in prev_effs:
                        prev_effs.append(ef)
                beat_vfx_out["effects"] = prev_effs
            if "pressure_wave" in dyn_effects and not beat_vfx_out.get("microShakeSec"):
                beat_vfx_out["microShakeSec"] = 0.35
            if "freeze_desaturate" in dyn_effects:
                beat_vfx_out.setdefault("desaturate", 0.35)
                beat_vfx_out.setdefault("transitionFlashSec", 0.07)
            if "vignette_focus" in dyn_effects:
                beat_vfx_out.setdefault("vignette", 0.38 if horror_style else 0.28)
            # Choose shotType: keep native shot on sub_i == 0 if specified, rotate 3D spatial shots on split sub-beats!
            if sub_i == 0 and base_shot:
                chosen_shot = base_shot
                cam_out = _aim_camera_at_beat_subject(
                    base_cam, scene_staging, zones_by_id_norm.get(zid), chosen_shot, len(norm_beats), beat_env=beat_env
                )
                if horror_style:
                    cam_out.setdefault("microDrift", 0.006)
                    cam_out.setdefault("ease", "cubic")
            else:
                if sub_sp["mode"] == "dialogue" and sub_i % 2 == 1:
                    chosen_shot = "character_two_hand_demo"
                else:
                    chosen_shot = _SPATIAL_SHOT_ROTATION[global_shot_cursor % len(_SPATIAL_SHOT_ROTATION)]
                    global_shot_cursor += 1
                cam_out = _aim_camera_at_beat_subject(
                    _apply_camera_for_shot(base_cam, chosen_shot, sub_i) if base_cam.get("fromPos") else {},
                    scene_staging,
                    zones_by_id_norm.get(zid),
                    chosen_shot,
                    len(norm_beats),
                    beat_env=beat_env,
                )

            active_modifier_ids = [str(x) for x in as_list(sc.get("activeModifiers")) if x]
            modifier_overrides = [m for m in as_list(sc.get("modifierOverrides")) if isinstance(m, dict)]
            if cutaway_info:
                display_mode = cutaway_info["displayMode"]
                zone_index = next((zi for zi, z in enumerate(norm_zones) if str(z.get("id")) == zid), 0)
                modifier_id = f"cutaway_{zone_index}_{display_mode}"
                zone_palette = normalize_palette_to_dict(zone_ref.get("palette"))
                desc = cutaway_info["description"]
                cached_cutaway = load_cached_visual_svgs(
                        str(data.get("title") or zone_ref.get("name") or ""),
                    [desc],
                    palette=zone_palette,
                    asset_kind="prop",
                ).get(desc.lower())
                if not cached_cutaway:
                    cutaway_object = compile_real_prop_to_object3d(desc, 0, zone_index, zone_palette)
                    cached_cutaway = cutaway_object.get("svgMarkup")

                # Keep the TV/photo subject in a deliberate close shot and isolate its feed to this beat.
                chosen_shot = "diegetic_screen_push"
                cam_out = {
                    **cam_out,
                    "shotType": chosen_shot,
                    "fromPos": [0.0, 2.75, 7.2],
                    "toPos": [0.0, 2.65, 5.4],
                    "fromTarget": [0.0, 2.25, 0.0],
                    "toTarget": [0.0, 2.25, 0.0],
                    "fov": 37.0,
                    "focusTargetId": None,
                }
                if modifier_id not in active_modifier_ids:
                    active_modifier_ids.append(modifier_id)
                modifier_overrides.append({
                    "id": modifier_id,
                    "mode": "visual_feed",
                    "displayMode": display_mode,
                    "screenSvg": cached_cutaway,
                    "tickerText": cutaway_info["tickerText"],
                    "captionText": cutaway_info["captionText"],
                })

            # Enforce STRICT narrator lip-sync lock!
            if sub_sp["mode"] != "dialogue":
                speech_clean = {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": sub_sp["text"],
                }
            else:
                speech_clean = {
                    "mode": "dialogue",
                    "speakerId": sub_sp["speakerId"],
                    "lipSyncTargetId": sub_sp["speakerId"],
                    "text": sub_sp["text"],
                }
            if sub_sp.get("audioDurationSec") is not None:
                speech_clean["audioDurationSec"] = sub_sp["audioDurationSec"]
            if sub_sp.get("actualDurationSec") is not None:
                speech_clean["actualDurationSec"] = sub_sp["actualDurationSec"]

            beat_obj: Dict[str, Any] = {
                "beatId": beat_id,
                "beatIndex": len(norm_beats),
                "title": str(sc.get("title") or f"Beat {len(norm_beats) + 1}"),
                "zoneId": zid,
                "durationSec": sub_sp["durationSec"],
                "speech": speech_clean,
                "camera": cam_out,
                "environment": beat_env,
                "staging": copy.deepcopy(scene_staging),
                "crowdGroups": [g for g in as_list(sc.get("crowdGroups")) if isinstance(g, dict)],
                "groupReaction": sc.get("groupReaction") or "none",
                "activeModifiers": active_modifier_ids,
                "modifierOverrides": modifier_overrides,
                "propOverrides": [p for p in as_list(sc.get("propOverrides")) if isinstance(p, dict)],
                "topPillLabel": sc.get("topPillLabel") if sub_i == 0 else None,
                "highlightWords": list(scene_hl_words) if sub_i == 0 else [],
                "explainerDisabled": explainer_disabled,
                "explainerOverlays": [] if explainer_disabled else (copy.deepcopy(scene_explainers) if sub_i == 0 else []),
                "moodPreset": sc.get("moodPreset"),
                "vfx": beat_vfx_out or None,
                "entryTransition": beat_entry_transition if sub_i == 0 else "hard_cut",
                "actionOverlays": [ov for ov in as_list(sc.get("actionOverlays")) if ov is not None] if sub_i == 0 else [],
                "customParticles": [p for p in as_list(sc.get("customParticles")) if isinstance(p, dict)],
                "sfx": copy.deepcopy(scene_sfx) if sub_i == 0 else [],
                "bgmMood": str(scene_bgm or sc.get("bgmMood") or "explainer_bright"),
                "energy": sc.get("energy") or "normal",
                "transitionType": str(sc.get("transitionType") or "none") if sub_i == len(expanded_sub_speeches) - 1 else "none",
                "captions": copy.deepcopy(scene_captions) if len(expanded_sub_speeches) == 1 else [],
                "rmsEnvelope": list(sc.get("rmsEnvelope") or []) if (len(expanded_sub_speeches) == 1 and isinstance(sc.get("rmsEnvelope"), list)) else [],
            }
            if beat_vp_raw:
                beat_obj["visualPrompt"] = beat_vp_raw
            raw_fo = visual_obj.get("focusObject") or sc.get("focusObject")
            if raw_fo is not None:
                beat_obj["focusObject"] = raw_fo
            if effective_preserve_beats and len(expanded_sub_speeches) == 1:
                for timing_key in ("startSec", "endSec", "audioEndSec", "startFrame", "endFrame"):
                    if sc.get(timing_key) is not None:
                        beat_obj[timing_key] = sc.get(timing_key)
            norm_beats.append(beat_obj)

    # 6. Zero Empty Beats Guarantee (prevents `Storyboard V7 has no beats` forever!)
    if not norm_beats:
        fallback_script = str(data.get("script") or data.get("narration") or data.get("synopsis") or data.get("title") or "Khởi đầu câu chuyện 3D.").strip()
        clauses = _split_vietnamese_clauses(fallback_script, max(1, min(4, len(fallback_script.split()) // 10 or 1)))
        for ci, cl in enumerate(clauses):
            st_shot = _SPATIAL_SHOT_ROTATION[ci % len(_SPATIAL_SHOT_ROTATION)]
            norm_beats.append({
                "beatId": f"beat_{ci + 1:02d}",
                "beatIndex": ci,
                "title": f"Beat {ci + 1}",
                "zoneId": default_zone_id,
                "durationSec": 2.2,
                "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": cl},
                "camera": _apply_camera_for_shot(None, st_shot, ci),
                "staging": [],
                "bgmMood": "explainer_bright",
                "transitionType": "iris_wipe" if ci == len(clauses) - 1 else "none",
            })
        actions.append(f"Tự động tạo {len(norm_beats)} beats từ nội dung văn bản vì JSON đầu vào không có `beats`/`scenes`.")
        normalized = True

    # 7. Guarantee Shot Variety (`>= 60%` 3D Spatial/Mechanism & max streak `<= 2`) when adapting external AI JSON!
    shot_adjustments = 0
    if enforce_shot_balance and not effective_preserve_beats and (using_external_scenes or split_occurred or normalized):
        norm_beats, shot_adjustments = _enforce_shot_variety_and_anti_streak(norm_beats)
        if shot_adjustments > 0:
            actions.append(f"Luân phiên {shot_adjustments} góc máy 3D để đạt chuẩn >= 60% Spatial/Mechanism và không lặp góc.")

    data["world"] = {"zones": norm_zones}
    data["cast"] = norm_cast
    data["beats"] = norm_beats
    # Clean superseded alias keys at root to keep output spotless
    for dead_key in ("scenes", "shots", "segments", "timeline", "locations", "environments", "schemaVersion", "schema_version"):
        data.pop(dead_key, None)

    if split_occurred or using_external_scenes:
        summary = f"Đã tự động chuyển đổi từ {source_scene_count} scenes sang {len(norm_beats)} beats chuẩn V7"
    elif normalized:
        summary = f"Đã tự động chuẩn hóa cấu trúc JSON sang chuẩn V7 ({len(norm_beats)} beats · {len(norm_zones)} zones)"
    else:
        summary = ""

    report = {
        "normalized": normalized,
        "sourceKind": "external_scenes_v7" if using_external_scenes else ("normalized_v7" if normalized else "native_v7"),
        "sourceSceneCount": source_scene_count,
        "outputBeatCount": len(norm_beats),
        "splitOccurred": split_occurred,
        "shotAdjustments": shot_adjustments,
        "proceduralCompiledZones": procedural_compiled_zones,
        "preserveBeatStructure": effective_preserve_beats,
        "summary": summary,
        "actions": actions,
        "usedAiAutoAdapt": False,
    }
    return data, report


# ---------------------------------------------------------------------------
# Vietnamese Pydantic ValidationError Formatter (HTTP 422, NEVER HTTP 500)
# ---------------------------------------------------------------------------


def format_pydantic_errors_vi(exc: ValidationError) -> Dict[str, Any]:
    """Converts Pydantic `ValidationError` into clear, field-level Vietnamese diagnostics for HTTP 422."""
    items: List[Dict[str, str]] = []
    for err in exc.errors():
        loc_parts = []
        for seg in err.get("loc") or ():
            if isinstance(seg, int):
                if loc_parts:
                    loc_parts[-1] = f"{loc_parts[-1]}[{seg}]"
                else:
                    loc_parts.append(f"[{seg}]")
            else:
                loc_parts.append(str(seg))
        field_path = ".".join(loc_parts) or "root"
        msg = str(err.get("msg") or "Giá trị không hợp lệ")
        err_type = str(err.get("type") or "")
        if "missing" in err_type:
            vi_msg = f"Thiếu trường bắt buộc `{field_path}`."
        elif "literal_error" in err_type:
            vi_msg = f"Giá trị không hợp lệ tại `{field_path}` ({msg})."
        elif "greater_than" in err_type or "less_than" in err_type:
            vi_msg = f"Giá trị số vượt phạm vi cho phép tại `{field_path}` ({msg})."
        elif "list_type" in err_type or "dict_type" in err_type:
            vi_msg = f"Sai kiểu dữ liệu tại `{field_path}` ({msg})."
        else:
            vi_msg = f"Lỗi tại `{field_path}`: {msg}."
        items.append({"field": field_path, "message": vi_msg, "type": err_type})

    headline = items[0]["message"] if items else f"JSON không khớp chuẩn StoryboardV7: {exc}"
    if len(items) > 1:
        headline = f"{headline} (và {len(items) - 1} lỗi trường khác)"
    return {
        "detail": headline,
        "errors": items[:15],
    }


# ---------------------------------------------------------------------------
# Gemini AI Auto-Adapt Fallback (uses live `StoryboardV7.model_json_schema()`)
# ---------------------------------------------------------------------------


def _resolve_gemini_api_key() -> str:
    key = (os.getenv("GEMINI_API_KEY") or settings.GEMINI_API_KEY or "").strip()
    if key:
        return key
    # Also check `backend/.env` if running from project root
    env_file = Path(__file__).resolve().parent / ".env"
    if env_file.is_file():
        try:
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith("GEMINI_API_KEY="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        return val
        except Exception:
            pass
    return ""


def enforce_verbatim_speeches_on_v7(
    candidate_sb: Dict[str, Any],
    original_speeches: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    HARD VERBATIM SPEECH LOCK:
    Guarantees that after ANY Tier-2 Gemini AI upgrade / auto-adapt pass, EVERY beat retains
    100% verbatim original Vietnamese speech text, `mode`, `speakerId`, and `lipSyncTargetId`
    (so an LLM can NEVER shorten, paraphrase, or corrupt dialogue into `"Beat 1..17"`!).
    """
    out = copy.deepcopy(candidate_sb)
    beats = as_list(out.get("beats"))
    if not original_speeches or not beats:
        return out
    for idx, orig in enumerate(original_speeches):
        if idx >= len(beats) or not isinstance(beats[idx], dict):
            break
        orig_txt = str(orig.get("text") or "").strip()
        if not orig_txt:
            continue
        orig_mode = "dialogue" if str(orig.get("mode") or "narrator").lower() == "dialogue" else "narrator"
        orig_spk = orig.get("speakerId") if orig_mode == "dialogue" else None
        beats[idx]["speech"] = {
            "mode": orig_mode,
            "speakerId": orig_spk,
            "lipSyncTargetId": orig_spk if orig_mode == "dialogue" else None,
            "text": orig_txt,
        }
    out["beats"] = beats
    return out


async def ai_auto_adapt_to_v7_with_gemini(
    raw_json: Dict[str, Any],
    error_summary: str,
    channel_brand: str = "YTBER",
    timeout_sec: float = 28.0,
) -> Optional[Dict[str, Any]]:
    """
    Fallback AI Auto-Adapt: when deterministic normalization still fails Pydantic validation
    AND `GEMINI_API_KEY` is available, asks Gemini to repair the JSON strictly against
    `StoryboardV7.model_json_schema()` while locking 100% verbatim Vietnamese speech.
    """
    gemini_key = _resolve_gemini_api_key()
    if not gemini_key:
        return None

    orig_items = as_list(raw_json.get("beats") or raw_json.get("scenes") or [])
    orig_speeches = [
        extract_speech_text(b) for b in orig_items if isinstance(b, dict)
    ]

    schema_json = json.dumps(StoryboardV7.model_json_schema(), ensure_ascii=False)
    input_snippet = json.dumps(raw_json, ensure_ascii=False)[:22000]

    prompt = (
        "Bạn là bộ chuyển đổi JSON tự động cho Engine V7 (`v7_3d_hybrid`).\n"
        "Hãy chuyển đổi/sửa JSON đầu vào bên dưới về đúng 100% JSON Schema `StoryboardV7`.\n"
        "BẮT BUỘC:\n"
        "- Trả về DUY NHẤT 1 JSON object hợp lệ (không giải thích, không markdown).\n"
        "- `version`: \"7.0\", `engine`: \"v7_3d_hybrid\", `channelBrand`: \"" + channel_brand + "\".\n"
        "- GIỮ NGUYÊN VĂN 100% lời thoại tiếng Việt của từng beat/scene gốc — TUYỆT ĐỐI KHÔNG rút gọn hay đổi thành 'Beat 1..N'.\n"
        "- Phải có `world.zones[]` (mỗi zone có `topology` object hợp lệ + `objects3D` phong phú) và `beats[]` (tối thiểu 60% góc máy 3D Spatial/Mechanism, không lặp >2 beat liên tiếp cùng `shotType`).\n"
        "- Khóa lip-sync: mọi beat `narrator` bắt buộc `speakerId: null, lipSyncTargetId: null`.\n\n"
        f"LỖI VALIDATION CẦN SỬA:\n{error_summary}\n\n"
        f"JSON SCHEMA StoryboardV7:\n{schema_json}\n\n"
        f"JSON ĐẦU VÀO CẦN CHUYỂN ĐỔI:\n{input_snippet}"
    )

    url = GEMINI_GENERATE_CONTENT_URL
    try:
        async with httpx.AsyncClient(timeout=timeout_sec) as client:
            resp = await client.post(
                url,
                headers={"x-goog-api-key": gemini_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.15},
                },
            )
            if resp.status_code != 200:
                _body = " ".join(str(getattr(resp, "text", "") or "").split())[:240]
                logger.warning("Gemini V7 Auto-Adapt returned HTTP %s body=%r", resp.status_code, _body)
                return None
            payload = resp.json()
            text = payload["candidates"][0]["content"]["parts"][0]["text"]
            adapted = json.loads(text)
            if isinstance(adapted, dict):
                if orig_speeches and len(as_list(adapted.get("beats"))) == len(orig_speeches):
                    adapted = enforce_verbatim_speeches_on_v7(adapted, orig_speeches)
                return adapted
    except Exception as exc:
        _resp = getattr(exc, "response", None)
        _status = getattr(_resp, "status_code", None)
        _body = ""
        try:
            if _resp is not None and hasattr(_resp, "text"):
                _body = " ".join(str(_resp.text or "").split())[:240]
        except Exception:
            _body = ""
        logger.warning(
            "Gemini V7 Auto-Adapt fallback failed: %s%s body=%r (%s)",
            type(exc).__name__, f" HTTP {_status}" if _status else "", _body, str(exc)[:160],
        )
    return None


async def ai_upgrade_sparse_v7_with_gemini(
    base_v7_sb: Dict[str, Any],
    raw_source: Dict[str, Any],
    channel_brand: str = "YTBER",
    timeout_sec: float = 24.0,
    diagnostics: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Tier-2 AI Director Upgrade (runs ONLY when `GEMINI_API_KEY` is configured AND `autoDirector=True`
    AND the raw source JSON lacked detailed 3D `objects3D`/SVG scenery):
      - Asks Gemini to upgrade `world.zones[].objects3D`, `backdropLayers` SVG, and `beats[].staging`/`camera`
        for cinematic 3D richness.
      - **HARD SPEECH LOCK:** Snapshots exact original Vietnamese `speech` for EVERY beat beforehand and
        restores it verbatim afterward so Gemini can NEVER shorten or replace text with `"Beat 1..17"`!
    """
    gemini_key = _resolve_gemini_api_key()
    if not gemini_key:
        if diagnostics is not None:
            diagnostics["error"] = "GEMINI_API_KEY chưa cấu hình — bỏ qua Tier-2 nâng cấp 3D"
        return None

    orig_beats = as_list(base_v7_sb.get("beats"))
    if not orig_beats:
        return None
    orig_speeches = [copy.deepcopy(as_dict(b.get("speech"))) for b in orig_beats if isinstance(b, dict)]

    # Compact visual-only summary so Gemini upgrades visuals cleanly without exceeding token limits
    compact_payload = {
        "title": base_v7_sb.get("title"),
        "zones": [
            {
                "id": z.get("id"),
                "name": z.get("name"),
                "topology": as_dict(z.get("topology")).get("type"),
                "palette": z.get("palette"),
                "keyProps": z.get("keyProps"),
            }
            for z in as_list(as_dict(base_v7_sb.get("world")).get("zones"))
            if isinstance(z, dict)
        ],
        "cast": [
            {"id": c.get("id"), "name": c.get("name"), "role": c.get("role"), "gender": c.get("gender")}
            for c in as_list(base_v7_sb.get("cast"))
            if isinstance(c, dict)
        ],
        "beats": [
            {
                "beatId": b.get("beatId"),
                "zoneId": b.get("zoneId"),
                "speechText": as_dict(b.get("speech")).get("text"),
                "shotType": as_dict(b.get("camera")).get("shotType"),
            }
            for b in orig_beats
            if isinstance(b, dict)
        ],
    }

    prompt = (
        "Bạn là Đạo diễn 3D Cel-Shaded cho Engine V7 (`v7_3d_hybrid`).\n"
        "Hãy nâng cấp phần HÌNH ẢNH 3D (`world.zones[].objects3D`, `world.zones[].backdropLayers` SVG gọn, "
        "và `beats[].camera` / `beats[].staging`) cho storyboard bên dưới.\n"
        "QUY TẮC TUYỆT ĐỐI:\n"
        f"- Giữ ĐÚNG {len(orig_beats)} beats theo thứ tự gốc và GIỮ NGUYÊN VĂN 100% lời thoại tiếng Việt từng beat.\n"
        "- Trả về JSON object chứa khóa `zones` (theo đúng `id` zone) có `objects3D[]` (13 shapes V7: box, rounded_box, cylinder, capsule, sphere, cone, torus, arch, truss_beam, plane_svg) và `backdropLayers[]` SVG gọn.\n"
        "- Không markdown, không giải thích.\n\n"
        f"DỮ LIỆU NGUỒN:\n{json.dumps(compact_payload, ensure_ascii=False)[:18000]}"
    )

    url = GEMINI_GENERATE_CONTENT_URL
    try:
        async with httpx.AsyncClient(timeout=timeout_sec) as client:
            resp = await client.post(
                url,
                headers={"x-goog-api-key": gemini_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
                },
            )
            if resp.status_code != 200:
                body_snip = " ".join(str(getattr(resp, "text", "") or "").split())[:240]
                logger.warning(
                    "Gemini V7 Tier-2 visual upgrade skipped: HTTP %s body=%r",
                    resp.status_code, body_snip,
                )
                if diagnostics is not None:
                    diagnostics["error"] = f"HTTP {resp.status_code}: {body_snip[:140]}"
                return None
            payload = resp.json()
            text = payload["candidates"][0]["content"]["parts"][0]["text"]
            upgraded = json.loads(text)
            if not isinstance(upgraded, dict):
                logger.warning("Gemini V7 Tier-2 visual upgrade returned non-object JSON (%s)", type(upgraded).__name__)
                if diagnostics is not None:
                    diagnostics["error"] = f"Gemini trả JSON không phải object ({type(upgraded).__name__})"
                return None

            merged = copy.deepcopy(base_v7_sb)
            up_zones = normalize_named_collection_to_list(
                upgraded.get("zones") or as_dict(upgraded.get("world")).get("zones"),
                id_key="id",
            )
            up_by_id = {str(z.get("id") or ""): z for z in up_zones if isinstance(z, dict) and z.get("id")}
            for z in as_list(as_dict(merged.get("world")).get("zones")):
                if not isinstance(z, dict):
                    continue
                uz = up_by_id.get(str(z.get("id") or ""))
                if not uz:
                    continue
                if isinstance(uz.get("objects3D"), list) and len(uz["objects3D"]) > 0:
                    z["objects3D"] = uz["objects3D"]
                _has_src_bl = bool(isinstance(z.get("backdropLayers"), list) and len(z["backdropLayers"]) > 0) or any(
                    isinstance(z.get(k), list) and len(z[k]) > 0 for k in ("customSvgSceneryLayers", "sceneryLayers", "svgLayers")
                )
                if not _has_src_bl and isinstance(uz.get("backdropLayers"), list) and len(uz["backdropLayers"]) > 0:
                    _valid_bls = [
                        bl_item for bl_item in uz["backdropLayers"]
                        if isinstance(bl_item, dict) and isinstance(bl_item.get("svgMarkup"), str) and "<svg" in bl_item["svgMarkup"]
                    ]
                    if _valid_bls:
                        z["backdropLayers"] = _valid_bls

            # Enforce 100% verbatim original Vietnamese speeches unconditionally!
            merged = enforce_verbatim_speeches_on_v7(merged, orig_speeches)
            if diagnostics is not None:
                diagnostics["used"] = True
                diagnostics["zonesUpgraded"] = sorted(up_by_id.keys())
            return merged
    except Exception as exc:
        _resp = getattr(exc, "response", None)
        _status = getattr(_resp, "status_code", None)
        _body = ""
        try:
            if _resp is not None and hasattr(_resp, "text"):
                _body = " ".join(str(_resp.text or "").split())[:240]
        except Exception:
            _body = ""
        logger.warning(
            "Gemini V7 Tier-2 visual upgrade skipped: %s%s body=%r (%s)",
            type(exc).__name__, f" HTTP {_status}" if _status else "", _body, str(exc)[:180],
        )
        if diagnostics is not None:
            diagnostics["error"] = f"{type(exc).__name__}" + (f" HTTP {_status}" if _status else "") + (f": {_body[:120]}" if _body else "")
    return None


# ---------------------------------------------------------------------------
# Live Schema-Driven "Copy Prompt Chuẩn V7" Generator (`GET /api/v7/prompt-template`)
# ---------------------------------------------------------------------------


def build_v7_prompt_template_from_schema(
    channel_brand: str = "YTBER",
    topic_hint: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generates an always-in-sync Vietnamese AI Director V7 prompt + minimal valid JSON example
    directly from live Pydantic types in `backend/director_v7/schemas.py`!
    """
    topologies = list(get_args(TopologyTypeV7))
    ceilings = list(get_args(CeilingStyleV7))
    grounds = list(get_args(GroundStyleV7))
    horizons = list(get_args(HorizonProfileV7))
    patterns = list(get_args(SurfacePatternV7))
    particles = list(get_args(AmbientParticleV7))
    shapes = list(get_args(PartShapeV7))
    modifiers = list(get_args(ModifierKindV7))
    shots = list(get_args(ShotTypeV7))
    expressions = list(get_args(ExpressionV7))
    face_tints = list(get_args(FaceTintV7))
    two_hands = list(get_args(TwoHandActionKindV7))

    sample_json = {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "story_v7_custom",
        "title": "Tiêu đề ngắn gọn, cuốn hút",
        "genre": "theo_kich_ban",
        "pacingMode": "balanced",
        "bgmPack": "auto_story",
        "lockedNarratorVoice": "vi-VN-NamMinhNeural",
        "fps": 30,
        "width": 1080,
        "height": 1920,
        "world": {
            "zones": [
                {
                    "id": "zone_1",
                    "name": "Bối cảnh được suy ra từ kịch bản",
                    "topology": {
                        "type": "enclosed_box",
                        "dimensions": [12.0, 7.0, 14.0],
                        "floorSurface": {"pattern": "solid", "baseColor": "#777777", "accentColor": "#AAAAAA"},
                        "wallSurface": {"pattern": "solid", "baseColor": "#888888", "accentColor": "#AAAAAA"},
                    },
                    "palette": {"wall": "#888888", "floor": "#777777", "accent": "#AAAAAA"},
                    "objects3D": [],
                    "modifiers": [],
                }
            ]
        },
        "cast": [
            {
                "id": "char_1",
                "name": "Nhân vật theo kịch bản",
                "gender": "neutral",
                "voiceId": "vi-VN-NamMinhNeural",
            }
        ],
        "beats": [
            {
                "beatId": "b1",
                "beatIndex": 0,
                "zoneId": "zone_1",
                "durationSec": 2.3,
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Giữ nguyên câu kể đầu tiên của beat này.",
                },
                "camera": {
                    "shotType": "crane_wide_3d",
                    "fromPos": [-4.5, 4.8, 10.5],
                    "toPos": [-2.0, 4.0, 8.8],
                    "fromTarget": [0.0, 1.8, -1.5],
                    "toTarget": [0.0, 1.8, -1.5],
                    "fov": 44.0,
                },
                "staging": [{"characterId": "char_1", "position": [0.0, 0.0, 1.5], "expression": "calm_smile"}],
                "activeModifiers": [],
                "sfx": [{"kind": "wind_whoosh_soft", "atNorm": 0.1}],
                "bgmMood": "genre_appropriate",
            },
            {
                "beatId": "b2",
                "beatIndex": 1,
                "zoneId": "zone_1",
                "durationSec": 2.4,
                "speech": {
                    "mode": "dialogue",
                    "speakerId": "char_1",
                    "lipSyncTargetId": "char_1",
                    "text": "Giữ nguyên câu thoại của đúng nhân vật trong beat này.",
                },
                "camera": {
                    "shotType": "character_two_hand_demo",
                    "fromPos": [0.0, 3.1, 9.2],
                    "toPos": [0.0, 3.0, 8.8],
                    "fromTarget": [0.0, 1.6, 1.5],
                    "toTarget": [0.0, 1.6, 1.5],
                    "fov": 44.0,
                },
                "staging": [{"characterId": "char_1", "position": [0.0, 0.0, 1.5], "expression": "calm_smile"}],
                "activeModifiers": [],
                "transitionType": "iris_wipe",
                "sfx": [],
                "bgmMood": "genre_appropriate",
            },
        ],
    }

    script_block = (topic_hint or "").strip() or "(Dán kịch bản / ý tưởng tiếng Việt của bạn vào đây)"
    prompt_text = f"""Bạn là Đạo diễn hoạt hình **2.5D Hybrid** cho Engine V7 (`v7_3d_hybrid`, 1080×1920 @ 30fps).
Hãy chuyển kịch bản dưới đây thành **DUY NHẤT 1 JSON object hợp lệ** khớp 100% schema `StoryboardV7` (KHÔNG viết thêm lời giải thích ngoài JSON).

## 1. QUY TẮC CỐT LÕI (BẮT BUỘC ĐỂ QUA KIỂM ĐỊNH V7)
- **Dùng đúng tên trường gốc:** `world.zones[]`, `cast[]`, `beats[]` (KHÔNG dùng `scenes`, `actors`, `audio.tracks`, `schemaVersion`).
- **Nhịp dựng linh hoạt:** Số beat và thời lượng theo độ dài lời thoại/tổng thời lượng; nhanh gọn cho kịch bản ngắn, chậm có khoảng nghỉ cho kinh dị/kể chuyện dài, cân bằng cho thể loại còn lại. Mỗi beat bám một mệnh đề có nghĩa.
- **Luật Đa dạng Góc máy 3D (CHỐNG ZOOM MẶT NGƯỜI):**
  - Tối thiểu **60% số beat** PHẢI dùng góc máy 3D/cơ chế/minh họa (`crane_wide_3d`, `macro_detail_3d`, `diegetic_screen_push`, `explainer_diagram_3d`, `scale_compare_3d`, `metaphor_aerial_3d`, `character_two_hand_demo`, `split_screen_vs`).
  - Tối đa **40% số beat** dùng `character_reaction`, và **KHÔNG lặp quá 2 beat liên tiếp** cùng một `shotType`.
- **Khóa Lip-Sync Tuyệt Đối:**
  - Beat dẫn chuyện (`mode: "narrator"`): BẮT BUỘC `"speakerId": null, "lipSyncTargetId": null` (khóa miệng 100% nhân vật).
  - Beat lời thoại (`mode: "dialogue"`): BẮT BUỘC ghi đúng `"speakerId": "<id>"` và `"lipSyncTargetId": "<id>"`. Nhân vật nữ ghi `"gender": "female", "voiceId": "vi-VN-HoaiMyNeural"`.
- **Beat cuối cùng** đặt `"transitionType": "iris_wipe"`.
- **Phong cách chung:** nền 3D cel-shaded sạch, mảng màu rõ và ánh sáng nhất quán; nhân vật 2D viền đen, biểu cảm rõ và cầm đúng đạo cụ của beat.
- Chọn bối cảnh, kiến trúc, đạo cụ và focus object từ chính dữ liệu kịch bản. Không thêm cảnh trí, màn hình, chữ nền, thương hiệu hoặc tài sản của chủ đề khác nếu JSON không yêu cầu.
- Đưa mô tả môi trường cụ thể và `palette` phù hợp vào từng zone để visual compiler dựng đúng cảnh, ánh sáng và màu.
- Chọn ánh sáng, grading và màu nhấn theo `genre`/`meta.genre`, mood và `world.zones[].palette`. Horror có thể tối, sương và vignette; lịch sử dùng sắc ấm; khoa học dùng sáng tương phản cao. Không ép một chủ đề hay bảng màu cho toàn bộ video.
- Luân phiên toàn cảnh, trung cảnh giữ trọn người trong vùng an toàn giữa khung, và cận cảnh vật thể/biểu cảm. Camera êm, không để vật thể tiền cảnh chắn ống kính. Nhịp cắt, khoảng nghỉ và transition phải phù hợp genre/thời lượng.
- Narrator không nhép miệng; chỉ nhân vật của beat `dialogue` được nhép miệng. Phụ đề ngắn 2–4 từ mỗi nhịp, rõ ở vùng 1/3 dưới và đồng bộ speech; số năm lịch sử không dùng dấu phân tách hàng nghìn.

## 2. DANH SÁCH ENUM HỢP LỆ (ĐỒNG BỘ TRỰC TIẾP TỪ `schemas.py`)
- **`topology.type` (object, không dùng string đơn):** {", ".join(f"`{x}`" for x in topologies)}
- **`ceilingStyle`:** {", ".join(f"`{x}`" for x in ceilings)} | **`groundStyle`:** {", ".join(f"`{x}`" for x in grounds)} | **`horizonProfile`:** {", ".join(f"`{x}`" for x in horizons)}
- **`surface.pattern` (15 họa tiết):** {", ".join(f"`{x}`" for x in patterns)}
- **`ambientParticles` (không dùng `stars` trong nhà kín):** {", ".join(f"`{x}`" for x in particles)}
- **`objects3D[].parts[].shape` (13 khối 3D):** {", ".join(f"`{x}`" for x in shapes)}
- **`modifiers[].kind` (5 modifier 3D):** {", ".join(f"`{x}`" for x in modifiers)}
- **`camera.shotType`:** {", ".join(f"`{x}`" for x in shots)}
- **`staging[].expression`:** {", ".join(f"`{x}`" for x in expressions)} | **`faceTint`:** {", ".join(f"`{x}`" for x in face_tints)}
- **`twoHandAction.kind`:** {", ".join(f"`{x}`" for x in two_hands)}

## 3. CẤU TRÚC JSON MẪU CHUẨN V7 (CHỈ MINH HỌA CẤU TRÚC; thay toàn bộ nội dung theo kịch bản)
```json
{json.dumps(sample_json, ensure_ascii=False, indent=2)}
```

## 4. KỊCH BẢN / CHỦ ĐỀ TIẾNG VIỆT CẦN CHUYỂN THÀNH JSON V7:
{script_block}
"""

    return {
        "schemaVersion": "7.0",
        "channelBrand": channel_brand,
        "prompt": prompt_text,
        "sampleJson": sample_json,
        "enums": {
            "topologyTypes": topologies,
            "surfacePatterns": patterns,
            "partShapes": shapes,
            "modifierKinds": modifiers,
            "shotTypes": shots,
            "expressions": expressions,
            "twoHandActions": two_hands,
        },
        "jsonSchema": StoryboardV7.model_json_schema(),
    }
