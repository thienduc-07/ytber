"""
Engine V7 Shot Variety Validator & 11-Rule Zero-Regression Gate (`backend/director_v7/validator.py`).

Enforces at architecture level BEFORE rendering:
  1. **Shot Variety Validator (Anti-"Zoom on Person" Rule):**
       - Flags & optionally auto-diversifies scripts where >40% of beats are pure character shots
         (`character_reaction`) instead of >=60% 3D spatial / macro / diegetic / diagram / scale / two-hand.
       - Prevents repeating the exact same `shotType` >2 consecutive beats.
  2. **Active Zone Isolation & Clean Atmosphere:**
       - `enclosed_box` / `windowed_interior` and daytime scenes cap `particleOpacity <= 0.25`
         and NEVER expose night stars indoors.
  3. **Strict Single-Instance Character Lock:**
       - Deduplicates `beat.staging[]` strictly per `characterId` so ZERO ghost clones can ever exist.
  4. **Sticky vs. Non-Sticky State Timeline (`resolve_v7_character_timeline`):**
       - Sticky: `hairStyle`, `outfitStyle`, `headgear`, and `heldPropSvg` transferred via `pass_to_character`.
       - Non-Sticky (STRICTLY resets to `none`/`normal` on beat i+1!): `faceEffect` (`sweat_drop`,
         `tear_drop`, `dizzy_stars`, `angry_vein`) and `faceTint` (`sick_green`, `pale_blue`, `blush_red`).
  5. **Headcount Auto-Sync & No-Occlusion Crowd Column (`|dx| >= 0.58m`) across all depth rows.**
  6. **SVG Sanitization, Prop Rotation Clamp (`[-12°, +12°]`), Auto-Hide (`exit_offscreen`),
       Cap Color Sync (`primaryColor` + `accentColor` emblem), Callout Title Auto-Fit & Dedupe,
       and Final Beat `iris_wipe` Default.**
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from backend.core.json_extractor import (
    as_dict,
    as_list,
    parse_position_3d,
    safe_float,
)
from backend.providers.director_v2 import (
    _auto_sync_beat_headcount,
    resolve_non_overlapping_crowd_positions,
)
from backend.providers.svg_prop_renderer import (
    clamp_prop_animation_rotation_deg,
    resolve_cap_colors_v6,
    sanitize_svg_markup,
)
from backend.director_v7.schemas import (
    PURE_CHARACTER_SHOT_TYPES,
    SPATIAL_MECHANISM_SHOT_TYPES,
    StoryboardV7,
    convert_v6_to_v7_storyboard,
    is_audio_locked_storyboard_v7,
)

_DIVERSIFY_CYCLE = (
    "crane_wide_3d",
    "macro_detail_3d",
    "diegetic_screen_push",
    "explainer_diagram_3d",
    "scale_compare_3d",
    "metaphor_aerial_3d",
    "character_two_hand_demo",
)

_FLEEING_RE = re.compile(
    r"chạy mất|chạy thoát|biến mất|rút lui|bỏ chạy|vụt mất|chạy vụt|tẩu thoát",
    flags=re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Resilient Pre-Validation LLM JSON Normalizer (Zero HTTP 500 on AI-Generated JSON!)
# ---------------------------------------------------------------------------


def _clamp_f(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        if val is None or isinstance(val, bool):
            return default
        f = float(val)
        if f != f:  # NaN
            return default
        return max(lo, min(hi, f))
    except Exception:
        return default


def _clamp_i(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        if val is None or isinstance(val, bool):
            return default
        return max(lo, min(hi, int(round(float(val)))))
    except Exception:
        return default


def _coerce_vec(val: Any, length: int, default: List[float], allow_scalar: bool = False) -> List[float]:
    if val is None:
        return list(default)
    if allow_scalar and isinstance(val, (int, float)) and not isinstance(val, bool):
        f = float(val)
        return [f] * length
    if isinstance(val, str):
        if length == 3:
            return parse_position_3d(val, default=(default[0], default[1], default[2]))
        return list(default)
    if isinstance(val, dict):
        keys = ("x", "y", "z")[:length]
        return [_clamp_f(val.get(k), -1e5, 1e5, default[i]) for i, k in enumerate(keys)]
    if isinstance(val, (list, tuple)):
        out = []
        for i in range(length):
            item = val[i] if i < len(val) else default[i]
            out.append(_clamp_f(item, -1e5, 1e5, default[i]))
        return out
    return list(default)


def _match_enum(val: Any, valid: Tuple[str, ...], aliases: Dict[str, str], default: str) -> str:
    raw = str(val or "").strip().lower().replace("-", "_").replace(" ", "_")
    if raw in valid:
        return raw
    if raw in aliases:
        return aliases[raw]
    for tok, mapped in aliases.items():
        if tok and tok in raw:
            return mapped
    return default


_TOPOLOGY_VALID = ("enclosed_box", "open_horizon", "corridor_tunnel", "aerial_void", "windowed_interior")
_TOPOLOGY_ALIASES = {
    "indoor": "enclosed_box", "room": "enclosed_box", "enclosed_room": "enclosed_box",
    "interior": "enclosed_box", "hangar": "enclosed_box", "hall": "enclosed_box",
    "box": "enclosed_box", "lab": "enclosed_box", "office": "enclosed_box", "house": "enclosed_box",
    "outdoor": "open_horizon", "exterior": "open_horizon", "street": "open_horizon",
    "landscape": "open_horizon", "nature": "open_horizon", "open": "open_horizon",
    "city": "open_horizon", "field": "open_horizon", "desert": "open_horizon",
    "corridor": "corridor_tunnel", "tunnel": "corridor_tunnel", "alley": "corridor_tunnel",
    "hallway": "corridor_tunnel", "subway": "corridor_tunnel", "cave": "corridor_tunnel",
    "aerial": "aerial_void", "sky": "aerial_void", "space": "aerial_void",
    "ocean": "aerial_void", "underwater": "aerial_void", "void": "aerial_void",
    "cosmos": "aerial_void", "bloodstream": "aerial_void", "abyss": "aerial_void",
    "windowed": "windowed_interior", "cabin": "windowed_interior", "vehicle": "windowed_interior",
    "car": "windowed_interior", "cockpit": "windowed_interior", "train": "windowed_interior",
}

_SURFACE_VALID = (
    "solid", "tiles", "wood_planks", "bricks", "metal_panels", "concrete_stripes",
    "road_asphalt", "water_ripples", "grass_field", "sand_dunes", "stone_blocks",
    "striped_awning", "circuit_grid", "organic_membrane", "custom_svg",
)
_SURFACE_ALIASES = {
    "tile": "tiles", "ceramic": "tiles", "checker": "tiles",
    "wood": "wood_planks", "plank": "wood_planks", "timber": "wood_planks", "parquet": "wood_planks",
    "brick": "bricks", "masonry": "bricks",
    "metal": "metal_panels", "steel": "metal_panels", "iron": "metal_panels", "aluminum": "metal_panels",
    "concrete": "concrete_stripes", "cement": "concrete_stripes", "industrial": "concrete_stripes",
    "asphalt": "road_asphalt", "road": "road_asphalt", "pavement": "road_asphalt", "street": "road_asphalt",
    "water": "water_ripples", "sea": "water_ripples", "ocean": "water_ripples", "river": "water_ripples",
    "grass": "grass_field", "lawn": "grass_field", "turf": "grass_field",
    "sand": "sand_dunes", "desert": "sand_dunes", "dune": "sand_dunes", "dirt": "sand_dunes",
    "stone": "stone_blocks", "rock": "stone_blocks", "cobble": "stone_blocks", "marble": "stone_blocks",
    "awning": "striped_awning", "stripe": "striped_awning", "fabric": "striped_awning",
    "circuit": "circuit_grid", "grid": "circuit_grid", "tech": "circuit_grid", "cyber": "circuit_grid",
    "organic": "organic_membrane", "cell": "organic_membrane", "tissue": "organic_membrane",
    "svg": "custom_svg", "plaster": "solid", "paint": "solid", "flat": "solid",
}

_SHAPE_VALID = (
    "box", "rounded_box", "cylinder", "capsule", "sphere", "cone", "torus",
    "arch", "truss_beam", "tube_spline", "curved_ribbon", "extrude_svg", "plane_svg",
)
_SHAPE_ALIASES = {
    "cube": "box", "rect": "box", "rectangle": "box", "panel": "box", "wall": "box", "slab": "box", "plate": "box",
    "rounded": "rounded_box", "bevel_box": "rounded_box", "rbox": "rounded_box",
    "pipe": "cylinder", "pillar": "cylinder", "column": "cylinder", "rod": "cylinder", "pole": "cylinder", "tube": "cylinder",
    "pill": "capsule", "fuselage": "capsule",
    "ball": "sphere", "orb": "sphere", "dome": "sphere", "ellipsoid": "sphere",
    "pyramid": "cone", "roof": "cone", "spike": "cone", "prism": "cone",
    "ring": "torus", "donut": "torus", "wheel": "torus", "tire": "torus",
    "arc": "arch", "bridge": "arch",
    "truss": "truss_beam", "girder": "truss_beam", "scaffold": "truss_beam", "beam": "truss_beam",
    "spline": "tube_spline", "wire": "tube_spline", "cable": "tube_spline", "hose": "tube_spline", "curve": "tube_spline",
    "ribbon": "curved_ribbon", "wave": "curved_ribbon", "flag": "curved_ribbon", "banner": "curved_ribbon",
    "extrude": "extrude_svg", "svg_extrude": "extrude_svg", "3d_svg": "extrude_svg",
    "plane": "plane_svg", "billboard": "plane_svg", "sign": "plane_svg", "poster": "plane_svg",
    "custom_svg": "plane_svg", "svg": "plane_svg", "quad": "plane_svg",
}

_MODIFIER_VALID = ("flex_bend", "crack_spread", "force_arrows_3d", "scale_ruler_compare", "diegetic_screen")
_MODIFIER_ALIASES = {
    "flex": "flex_bend", "bend": "flex_bend", "wing_flex": "flex_bend",
    "crack": "crack_spread", "fracture": "crack_spread", "break": "crack_spread",
    "arrow": "force_arrows_3d", "arrows": "force_arrows_3d", "force_arrows": "force_arrows_3d", "airflow": "force_arrows_3d",
    "ruler": "scale_ruler_compare", "scale": "scale_ruler_compare", "compare": "scale_ruler_compare", "measure": "scale_ruler_compare",
    "screen": "diegetic_screen", "led": "diegetic_screen", "monitor": "diegetic_screen", "gauge": "diegetic_screen", "display": "diegetic_screen",
}

_SHOT_VALID = (
    "crane_wide_3d", "macro_detail_3d", "diegetic_screen_push", "explainer_diagram_3d",
    "scale_compare_3d", "metaphor_aerial_3d", "character_two_hand_demo", "character_reaction",
    "split_screen_vs",
)
_SHOT_ALIASES = {
    "wide": "crane_wide_3d", "establishing": "crane_wide_3d", "crane": "crane_wide_3d", "pan": "crane_wide_3d", "dolly": "crane_wide_3d",
    "macro": "macro_detail_3d", "detail": "macro_detail_3d", "insert": "macro_detail_3d", "closeup_prop": "macro_detail_3d",
    "screen": "diegetic_screen_push", "led": "diegetic_screen_push", "monitor": "diegetic_screen_push", "diegetic": "diegetic_screen_push",
    "diagram": "explainer_diagram_3d", "explainer": "explainer_diagram_3d", "arrows": "explainer_diagram_3d",
    "scale": "scale_compare_3d", "compare": "scale_compare_3d", "ruler": "scale_compare_3d",
    "aerial": "metaphor_aerial_3d", "metaphor": "metaphor_aerial_3d", "sky": "metaphor_aerial_3d", "fly": "metaphor_aerial_3d",
    "two_hand": "character_two_hand_demo", "demo": "character_two_hand_demo", "prop_demo": "character_two_hand_demo",
    "split": "split_screen_vs", "vs": "split_screen_vs", "versus": "split_screen_vs",
    "character": "character_reaction", "reaction": "character_reaction", "closeup": "character_reaction",
    "medium": "character_reaction", "portrait": "character_reaction", "face": "character_reaction",
}

_EXPR_VALID = (
    "calm_smile", "smug_half_lid", "wide_shock", "nervous_wavy",
    "angry_brow", "happy_arc", "open_gasp", "speaking",
    "smug", "serious", "shocked", "pain", "panic", "relieved",
)
_EXPR_ALIASES = {
    "neutral": "calm_smile", "calm": "calm_smile", "smile": "calm_smile", "normal": "calm_smile", "explaining": "calm_smile", "thinking": "calm_smile",
    "smug": "smug", "confident": "smug", "sly": "smug", "skeptical": "smug_half_lid", "cocky": "smug",
    "shocked": "shocked", "shock": "shocked", "surprise": "shocked", "surprised": "shocked", "amazed": "shocked", "stunned": "shocked",
    "pain": "pain", "hurt": "pain", "agony": "pain", "grimace": "pain", "wince": "pain", "ear_pain": "pain", "suffer": "pain",
    "panic": "panic", "terrified": "panic", "scared": "panic", "fear": "panic", "horrified": "panic", "scream": "panic",
    "serious": "serious", "stern": "serious", "determined": "serious", "focused": "serious", "concerned": "serious",
    "angry": "angry_brow", "furious": "angry_brow", "mad": "angry_brow",
    "nervous": "nervous_wavy", "worried": "nervous_wavy", "anxious": "nervous_wavy", "sweat": "nervous_wavy", "confused": "nervous_wavy", "sad": "nervous_wavy",
    "relieved": "relieved", "relief": "relieved", "happy": "relieved", "joy": "relieved", "excited": "happy_arc", "laugh": "happy_arc", "celebrat": "happy_arc",
    "gasp": "open_gasp", "wow": "open_gasp",
    "speak": "speaking", "talk": "speaking",
}

_TWOHAND_VALID = (
    "none", "twirl_prop", "bend_and_snap_back", "snap_in_half",
    "hold_and_squeeze", "present_board", "pass_to_character", "count_fingers",
)
_TWOHAND_ALIASES = {
    "twirl": "twirl_prop", "spin": "twirl_prop",
    "bend": "bend_and_snap_back", "flex": "bend_and_snap_back",
    "snap": "snap_in_half", "break": "snap_in_half", "crack": "snap_in_half",
    "squeeze": "hold_and_squeeze", "crush": "hold_and_squeeze", "hold": "hold_and_squeeze", "grip": "hold_and_squeeze",
    "board": "present_board", "present": "present_board", "show": "present_board", "chart": "present_board",
    "pass": "pass_to_character", "hand_over": "pass_to_character", "give": "pass_to_character",
    "count": "count_fingers", "finger": "count_fingers",
}


def _coerce_surface(raw: Any, default_pattern: str = "solid", default_base: str = "#CBD5E1", default_accent: str = "#64748B") -> Dict[str, Any]:
    if isinstance(raw, str):
        s = raw.strip()
        if s.startswith("#"):
            return {"pattern": default_pattern, "baseColor": s, "accentColor": default_accent, "scale": 1.0, "roughness": 0.75}
        return {
            "pattern": _match_enum(s, _SURFACE_VALID, _SURFACE_ALIASES, default_pattern),
            "baseColor": default_base,
            "accentColor": default_accent,
            "scale": 1.0,
            "roughness": 0.75,
        }
    d = dict(raw) if isinstance(raw, dict) else {}
    d["pattern"] = _match_enum(d.get("pattern"), _SURFACE_VALID, _SURFACE_ALIASES, default_pattern)
    d["baseColor"] = str(d.get("baseColor") or d.get("color") or default_base)
    d["accentColor"] = str(d.get("accentColor") or default_accent)
    d["scale"] = _clamp_f(d.get("scale"), 0.1, 20.0, 1.0)
    d["roughness"] = _clamp_f(d.get("roughness"), 0.0, 1.0, 0.75)
    if d.get("svgMarkup") is not None and not isinstance(d.get("svgMarkup"), str):
        d["svgMarkup"] = None
    if d.get("decalSvg") is not None and not isinstance(d.get("decalSvg"), str):
        d["decalSvg"] = None
    return d


def _coerce_raw_v7_payload(raw: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """
    Normalizes any messy LLM-generated V7 JSON BEFORE Pydantic `StoryboardV7.model_validate()`
    so typos, enum synonyms, `{x,y,z}` dicts, out-of-range numbers, and `null`s NEVER cause HTTP 500!
    """
    notes: List[str] = []
    d = copy.deepcopy(raw) if isinstance(raw, dict) else {}
    raw_beats_for_content = d.get("beats") if isinstance(d.get("beats"), list) else []
    source_text_for_content = " ".join(
        str(as_dict(beat.get("speech")).get("text") or "")
        for beat in raw_beats_for_content
        if isinstance(beat, dict)
    )
    source_mentions_7m = bool(re.search(r"(?<!\d)7\s*(?:m|mét)(?!\w)", source_text_for_content, flags=re.IGNORECASE))

    d["version"] = "7.0"
    d["engine"] = "v7_3d_hybrid"
    d["storyId"] = str(d.get("storyId") or d.get("id") or "story_v7_custom")
    d["title"] = str(d.get("title") or "Infinite 3D Story")
    d["genre"] = str(d.get("genre") or "explainer_general")
    d["pacingMode"] = _match_enum(
        d.get("pacingMode"),
        ("fast_viral", "slow_dread", "balanced"),
        {"fast": "fast_viral", "viral": "fast_viral", "slow": "slow_dread", "horror": "slow_dread", "dread": "slow_dread", "mystery": "slow_dread"},
        "fast_viral",
    )
    d["bgmPack"] = str(d.get("bgmPack") or "auto_story")
    d["channelBrand"] = str(d.get("channelBrand") or "YTBER")
    d["lockedNarratorVoice"] = str(d.get("lockedNarratorVoice") or "vi-VN-NamMinhNeural")
    d["ttsEngineUsed"] = str(d.get("ttsEngineUsed") or "none")
    d["fps"] = _clamp_i(d.get("fps"), 12, 60, 30)
    d["width"] = _clamp_i(d.get("width"), 360, 2160, 1080)
    d["height"] = _clamp_i(d.get("height"), 360, 2160, 1920)
    d["totalDurationSec"] = _clamp_f(d.get("totalDurationSec"), 0.0, 3600.0, 0.0)
    d["totalFrames"] = _clamp_i(d.get("totalFrames"), 0, 216000, 0)
    d["showCaptions"] = bool(True if d.get("showCaptions") is None else d.get("showCaptions"))

    # Normalize `world.zones[]` (also accepts top-level `zones[]` or `world: [...]`)
    raw_world = d.get("world")
    if isinstance(raw_world, list):
        raw_zones = raw_world
    elif isinstance(raw_world, dict) and isinstance(raw_world.get("zones"), list):
        raw_zones = raw_world["zones"]
    elif isinstance(d.get("zones"), list):
        raw_zones = d["zones"]
        notes.append("V7 Auto-Repair: Chuẩn hóa trường `zones` ở root vào `world.zones`.")
    else:
        raw_zones = []

    clean_zones: List[Dict[str, Any]] = []
    for zi, z_item in enumerate(raw_zones):
        if not isinstance(z_item, dict):
            continue
        z = dict(z_item)
        zid = str(z.get("id") or z.get("zoneId") or f"zone_{zi + 1}")
        z["id"] = zid
        z["name"] = str(z.get("name") or zid)
        z["ambienceBed"] = str(z.get("ambienceBed") or "warm_hearth")

        # Topology
        topo = dict(z.get("topology")) if isinstance(z.get("topology"), dict) else {}
        topo["type"] = _match_enum(topo.get("type") or z.get("topologyType"), _TOPOLOGY_VALID, _TOPOLOGY_ALIASES, "enclosed_box")
        topo["dimensions"] = _coerce_vec(topo.get("dimensions"), 3, [16.0, 8.0, 18.0])
        topo["ceilingStyle"] = _match_enum(
            topo.get("ceilingStyle"),
            ("flat", "arched", "truss_beams", "domed", "open_rafters"),
            {"truss": "truss_beams", "beam": "truss_beams", "industrial": "truss_beams", "arch": "arched", "vault": "arched", "dome": "domed", "rafter": "open_rafters"},
            "truss_beams" if topo["type"] == "enclosed_box" else "flat",
        )
        topo["groundStyle"] = _match_enum(
            topo.get("groundStyle"),
            ("flat", "rolling_hills", "water_ripples", "road_marked"),
            {"hill": "rolling_hills", "terrain": "rolling_hills", "water": "water_ripples", "ocean": "water_ripples", "road": "road_marked", "asphalt": "road_marked", "street": "road_marked"},
            "flat",
        )
        topo["heightNoise"] = _clamp_f(topo.get("heightNoise"), 0.0, 3.0, 0.0)
        topo["horizonProfile"] = _match_enum(
            topo.get("horizonProfile"),
            ("none", "mountains", "city_skyline", "sand_dunes", "coastline", "forest"),
            {"mountain": "mountains", "hill": "mountains", "city": "city_skyline", "skyline": "city_skyline", "building": "city_skyline", "urban": "city_skyline", "sand": "sand_dunes", "desert": "sand_dunes", "dune": "sand_dunes", "coast": "coastline", "sea": "coastline", "ocean": "coastline", "beach": "coastline", "forest": "forest", "tree": "forest", "wood": "forest"},
            "none",
        )
        topo["bayCount"] = _clamp_i(topo.get("bayCount"), 2, 20, 7)
        topo["bayLength"] = _clamp_f(topo.get("bayLength"), 1.2, 12.0, 3.2)
        topo["exteriorScrollSpeed"] = _clamp_f(topo.get("exteriorScrollSpeed"), 0.0, 30.0, 3.0)
        topo["exteriorSkyTop"] = str(topo.get("exteriorSkyTop") or "#0EA5E9")
        topo["exteriorSkyHorizon"] = str(topo.get("exteriorSkyHorizon") or "#E0F2FE")
        topo["exteriorGroundColor"] = str(topo.get("exteriorGroundColor") or "#22C55E")
        topo["floorSurface"] = _coerce_surface(topo.get("floorSurface"), "concrete_stripes", "#5B7B8C", "#FACC15")
        topo["wallSurface"] = _coerce_surface(topo.get("wallSurface"), "metal_panels", "#234876", "#1E3A5F")
        topo["ceilingSurface"] = _coerce_surface(topo.get("ceilingSurface"), "metal_panels", "#162B4D", "#0F1D36")

        # Openings
        clean_openings: List[Dict[str, Any]] = []
        for op in (topo.get("openings") or []) if isinstance(topo.get("openings"), list) else []:
            if not isinstance(op, dict):
                continue
            clean_openings.append({
                "wall": _match_enum(op.get("wall"), ("back", "left", "right", "front"), {"rear": "back"}, "back"),
                "shape": _match_enum(op.get("shape"), ("rect", "oval", "arch"), {"rectangle": "rect", "square": "rect", "box": "rect", "circle": "oval", "round": "oval", "ellipse": "oval", "arched": "arch"}, "rect"),
                "position": _coerce_vec(op.get("position"), 2, [0.0, 2.2]),
                "size": _coerce_vec(op.get("size"), 2, [2.4, 2.0]),
                "frameColor": str(op.get("frameColor") or "#1E293B"),
                "mullions": _clamp_i(op.get("mullions"), 0, 8, 2),
            })
        topo["openings"] = clean_openings

        # Floating elements
        clean_float: List[Dict[str, Any]] = []
        for fl in (topo.get("floatingElements") or []) if isinstance(topo.get("floatingElements"), list) else []:
            if not isinstance(fl, dict):
                continue
            clean_float.append({
                "kind": _match_enum(
                    fl.get("kind"),
                    ("cloud", "island", "planet", "bubble", "cell", "molecule", "debris"),
                    {"clouds": "cloud", "islands": "island", "planets": "planet", "star": "planet", "asteroid": "planet", "bubbles": "bubble", "cells": "cell", "blood": "cell", "molecules": "molecule", "atom": "molecule"},
                    "cloud",
                ),
                "count": _clamp_i(fl.get("count"), 1, 60, 12),
                "color": str(fl.get("color") or "#E0F2FE"),
                "accentColor": str(fl.get("accentColor") or "#38BDF8"),
                "spread": _coerce_vec(fl.get("spread"), 3, [24.0, 12.0, 26.0]),
                "speed": _clamp_f(fl.get("speed"), 0.0, 20.0, 0.6),
                "seed": _clamp_i(fl.get("seed"), 1, 100000, 42),
            })
        topo["floatingElements"] = clean_float
        z["topology"] = topo

        # Atmosphere
        atmo = dict(z.get("atmosphere")) if isinstance(z.get("atmosphere"), dict) else {}
        atmo["skyTop"] = str(atmo.get("skyTop") or "#1D4ED8")
        atmo["skyHorizon"] = str(atmo.get("skyHorizon") or "#7DD3FC")
        atmo["skyBottom"] = str(atmo.get("skyBottom") or "#E0F2FE")
        atmo["fogColor"] = str(atmo.get("fogColor") or "#93C5FD")
        atmo["fogDensity"] = _clamp_f(atmo.get("fogDensity"), 0.0, 0.12, 0.008)
        atmo["sunDirection"] = _coerce_vec(atmo.get("sunDirection"), 3, [8.0, 14.0, 10.0])
        atmo["sunColor"] = str(atmo.get("sunColor") or "#FFF7ED")
        atmo["sunIntensity"] = _clamp_f(atmo.get("sunIntensity"), 0.2, 4.0, 1.55)
        atmo["hemiSkyColor"] = str(atmo.get("hemiSkyColor") or "#E0F2FE")
        atmo["hemiGroundColor"] = str(atmo.get("hemiGroundColor") or "#334155")
        atmo["ambientParticles"] = _match_enum(
            atmo.get("ambientParticles"),
            ("none", "dust", "rain", "snow", "bubbles", "embers", "stars", "pollen"),
            {"spark": "embers", "fire": "embers", "ash": "embers", "bubble": "bubbles", "mote": "dust", "star": "stars", "drizzle": "rain", "leaf": "pollen", "leaves": "pollen", "firefl": "pollen"},
            "none",
        )
        atmo["particleColor"] = str(atmo.get("particleColor") or "#FFFFFF")
        atmo["particleOpacity"] = _clamp_f(atmo.get("particleOpacity"), 0.0, 0.5, 0.22)
        z["atmosphere"] = atmo

        # Objects3D
        clean_objs: List[Dict[str, Any]] = []
        raw_objs = z.get("objects3D") if isinstance(z.get("objects3D"), list) else []
        for oi, o_item in enumerate(raw_objs):
            if not isinstance(o_item, dict):
                continue
            obj = dict(o_item)
            obj["id"] = str(obj.get("id") or obj.get("objectId") or f"obj_{zi}_{oi}")
            obj["label"] = str(obj.get("label") or obj.get("name") or obj["id"])
            obj["position"] = _coerce_vec(obj.get("position") or obj.get("localPos"), 3, [0.0, 0.0, 0.0])
            obj["rotation"] = _coerce_vec(obj.get("rotation"), 3, [0.0, 0.0, 0.0])
            obj["scale"] = _coerce_vec(obj.get("scale"), 3, [1.0, 1.0, 1.0], allow_scalar=True)
            obj["visible"] = bool(True if obj.get("visible") is None else obj.get("visible"))
            if isinstance(obj.get("visibleBeatIds"), list) and obj["visibleBeatIds"]:
                obj["visibleBeatIds"] = [str(bid) for bid in obj["visibleBeatIds"] if bid]
            if obj.get("animation") is not None:
                obj["animation"] = str(obj["animation"]).strip().lower()
            if obj.get("diegeticBrandSlot") is not None:
                obj["diegeticBrandSlot"] = str(obj["diegeticBrandSlot"])

            clean_parts: List[Dict[str, Any]] = []
            for pi, p_item in enumerate(obj.get("parts") or [] if isinstance(obj.get("parts"), list) else []):
                if not isinstance(p_item, dict):
                    continue
                part = dict(p_item)
                part["shape"] = _match_enum(part.get("shape") or part.get("type"), _SHAPE_VALID, _SHAPE_ALIASES, "box")
                part["position"] = _coerce_vec(part.get("position"), 3, [0.0, 0.0, 0.0])
                part["rotation"] = _coerce_vec(part.get("rotation"), 3, [0.0, 0.0, 0.0])
                part["scale"] = _coerce_vec(part.get("scale"), 3, [1.0, 1.0, 1.0], allow_scalar=True)
                part["color"] = str(part.get("color") or "#E2E8F0")
                if part.get("accentColor") is not None:
                    part["accentColor"] = str(part["accentColor"])
                if part.get("surface") is not None:
                    part["surface"] = _coerce_surface(part["surface"], "solid", part["color"], part.get("accentColor") or "#64748B")
                part["depth"] = _clamp_f(part.get("depth"), 0.02, 10.0, 0.35)
                part["bevel"] = _clamp_f(part.get("bevel"), 0.0, 0.5, 0.03)
                part["radius"] = _clamp_f(part.get("radius"), 0.01, 4.0, 0.14)
                if isinstance(part.get("points"), list):
                    part["points"] = [_coerce_vec(pt, 3, [0.0, 0.0, 0.0]) for pt in part["points"]]
                else:
                    part["points"] = None
                part["outline"] = bool(True if part.get("outline") is None else part.get("outline"))
                part["castShadow"] = bool(True if part.get("castShadow") is None else part.get("castShadow"))
                part["receiveShadow"] = bool(True if part.get("receiveShadow") is None else part.get("receiveShadow"))
                part["flexRole"] = _match_enum(
                    part.get("flexRole"),
                    ("none", "left_wing", "right_wing", "beam", "rod"),
                    {"wing_left": "left_wing", "wing_right": "right_wing", "wing": "beam"},
                    "none",
                )
                clean_parts.append(part)
            obj["parts"] = clean_parts

            if isinstance(obj.get("instanceRule"), dict):
                ir = dict(obj["instanceRule"])
                ir["mode"] = _match_enum(
                    ir.get("mode"),
                    ("grid", "along_path", "scatter"),
                    {"path": "along_path", "line": "along_path", "row": "along_path", "random": "scatter"},
                    "grid",
                )
                ir["rows"] = _clamp_i(ir.get("rows"), 1, 20, 2)
                ir["cols"] = _clamp_i(ir.get("cols"), 1, 20, 4)
                ir["spacingX"] = _clamp_f(ir.get("spacingX"), 0.2, 50.0, 3.0)
                ir["spacingZ"] = _clamp_f(ir.get("spacingZ"), 0.2, 50.0, 3.0)
                ir["count"] = _clamp_i(ir.get("count"), 1, 80, 8)
                if isinstance(ir.get("pathPoints"), list):
                    ir["pathPoints"] = [_coerce_vec(pt, 3, [0.0, 0.0, 0.0]) for pt in ir["pathPoints"]]
                else:
                    ir["pathPoints"] = None
                ir["areaSize"] = _coerce_vec(ir.get("areaSize"), 3, [18.0, 0.0, 18.0])
                ir["minScale"] = _clamp_f(ir.get("minScale"), 0.1, 5.0, 0.85)
                ir["maxScale"] = _clamp_f(ir.get("maxScale"), 0.1, 5.0, 1.15)
                ir["randomYaw"] = bool(ir.get("randomYaw", False))
                ir["seed"] = _clamp_i(ir.get("seed"), 1, 100000, 101)
                obj["instanceRule"] = ir
            else:
                obj["instanceRule"] = None

            clean_objs.append(obj)
        z["objects3D"] = clean_objs

        # Modifiers
        default_target_obj = clean_objs[0]["id"] if clean_objs else "obj_0"
        clean_mods: List[Dict[str, Any]] = []
        for mi, m_item in enumerate(z.get("modifiers") or [] if isinstance(z.get("modifiers"), list) else []):
            if not isinstance(m_item, dict):
                continue
            m = dict(m_item)
            m["id"] = str(m.get("id") or f"mod_{zi}_{mi}")
            m["kind"] = _match_enum(m.get("kind") or m.get("type"), _MODIFIER_VALID, _MODIFIER_ALIASES, "diegetic_screen")
            m["targetObjectId"] = str(m.get("targetObjectId") or m.get("targetId") or default_target_obj)
            m["triggerNorm"] = _clamp_f(m.get("triggerNorm"), 0.0, 1.0, 0.0)
            m["durationNorm"] = _clamp_f(m.get("durationNorm"), 0.05, 1.0, 0.85)
            m["maxBendY"] = _clamp_f(m.get("maxBendY"), -10.0, 10.0, 2.4)
            m["axis"] = "z" if str(m.get("axis") or "x").strip().lower() == "z" else "x"
            m["snapBack"] = bool(m.get("snapBack", False))
            m["crackColor"] = str(m.get("crackColor") or "#18181D")
            m["crackLength"] = _clamp_f(m.get("crackLength"), 0.2, 20.0, 1.6)
            m["crackOffset"] = _coerce_vec(m.get("crackOffset"), 3, [0.0, 0.35, 0.0])
            if isinstance(m.get("arrowPoints"), list):
                m["arrowPoints"] = [_coerce_vec(pt, 3, [0.0, 0.0, 0.0]) for pt in m["arrowPoints"]]
            else:
                m["arrowPoints"] = None
            arrow_color = str(m.get("arrowColor") or "").strip()
            m["arrowColor"] = arrow_color or None
            m["arrowCount"] = _clamp_i(m.get("arrowCount"), 1, 20, 6)
            m["rulerHeight"] = _clamp_f(m.get("rulerHeight"), 0.4, 30.0, 4.2)
            ruler_label = str(m.get("rulerLabel") or m.get("label") or "").strip()
            if ruler_label.casefold() == "7 m" and not source_mentions_7m:
                ruler_label = ""
                notes.append(f"Deny-by-default: removed stale rulerLabel '7 m' from modifier {m['id']} because no spoken beat contains that measurement.")
            if not ruler_label and m.get("value") is not None:
                value_txt = str(m.get("value")).strip()
                unit_txt = str(m.get("rulerUnit") or m.get("unit") or "").strip()
                ruler_label = f"{value_txt}{(' ' + unit_txt) if unit_txt else ''}"
            if ruler_label.casefold() == "7 m":
                ruler_label = "7 m" if spoken_7m else ""
            m["rulerLabel"] = ruler_label or None
            m["rulerValue"] = _clamp_f(m.get("rulerValue", m.get("value")), -1e9, 1e9, 0.0) if m.get("rulerValue", m.get("value")) is not None else None
            m["rulerUnit"] = str(m.get("rulerUnit") or m.get("unit") or "").strip() or None
            m["rulerOrientation"] = "horizontal" if str(m.get("rulerOrientation") or "vertical").lower().startswith("h") else "vertical"
            m["rulerOffset"] = _coerce_vec(m.get("rulerOffset"), 3, [2.2, 0.0, 0.0])
            m["screenTitle"] = str(m.get("screenTitle") or "").strip()
            m["displayMode"] = str(m.get("displayMode") or "screen").strip().lower()
            if m["displayMode"] not in ("screen", "tv_news", "polaroid"):
                m["displayMode"] = "screen"
            if m.get("screenSvg"):
                m["screenSvg"] = sanitize_svg_markup(str(m["screenSvg"]))
            else:
                m["screenSvg"] = None
            m["tickerText"] = str(m.get("tickerText") or "")
            m["captionText"] = str(m.get("captionText") or "")
            m["fromValue"] = _clamp_f(m.get("fromValue"), -1e6, 1e6, 0.0) if m.get("fromValue") is not None else None
            m["toValue"] = _clamp_f(m.get("toValue"), -1e6, 1e6, 0.0) if m.get("toValue") is not None else None
            m["unit"] = str(m.get("unit")).strip() if m.get("unit") is not None else None
            default_gauge = max(1.0, abs(float(m["toValue"]))) if m["toValue"] is not None else None
            m["maxGauge"] = _clamp_f(m.get("maxGauge"), 1.0, 1e6, default_gauge or 1.0) if m.get("maxGauge") is not None else default_gauge
            m["countdownDots"] = _clamp_i(m.get("countdownDots"), 0, 5, 0)
            m["beaconAlarm"] = bool(m.get("beaconAlarm", False))
            m["mode"] = _match_enum(
                m.get("mode"),
                ("gauge", "line_chart", "status_card", "visual_feed"),
                {"chart": "line_chart", "graph": "line_chart", "line": "line_chart", "status": "status_card", "card": "status_card", "alert": "status_card", "feed": "visual_feed", "image": "visual_feed"},
                "gauge",
            )
            clean_mods.append(m)
        z["modifiers"] = clean_mods

        clean_zones.append(z)
    d["world"] = {"zones": clean_zones}

    # Cast
    clean_cast: List[Dict[str, Any]] = []
    for ci, c_item in enumerate(d.get("cast") or [] if isinstance(d.get("cast"), list) else []):
        if not isinstance(c_item, dict):
            continue
        c = dict(c_item)
        cid = str(c.get("id") or c.get("characterId") or f"char_{ci + 1}")
        c["id"] = cid
        c["name"] = str(c.get("name") or cid)
        c["role"] = str(c.get("role") or "protagonist")
        c["gender"] = _match_enum(
            c.get("gender"),
            ("male", "female", "neutral"),
            {"nam": "male", "man": "male", "boy": "male", "nữ": "female", "nu": "female", "woman": "female", "girl": "female"},
            "female" if "HoaiMy" in str(c.get("voiceId") or "") else "male",
        )
        c["skinTone"] = str(c.get("skinTone") or "#F0C4A0")
        c["hairStyle"] = str(c.get("hairStyle") or "short")
        c["hairColor"] = str(c.get("hairColor") or "#2A1F1D")
        c["facialHair"] = str(c.get("facialHair") or "none")
        c["headgear"] = str(c.get("headgear") or "none")
        c["outfitStyle"] = str(c.get("outfitStyle") or "worker_vest")
        c["primaryColor"] = str(c.get("primaryColor") or "#1E3A5F")
        c["secondaryColor"] = str(c.get("secondaryColor") or "#F8FAFC")
        c["accentColor"] = str(c.get("accentColor") or "#FACC15")
        c["voiceId"] = str(c.get("voiceId") or ("vi-VN-HoaiMyNeural" if c["gender"] == "female" else "vi-VN-NamMinhNeural"))
        c["voicePitchShift"] = _clamp_f(c.get("voicePitchShift"), -6.0, 6.0, 0.0)
        clean_cast.append(c)
    d["cast"] = clean_cast

    # Beats
    default_zid = clean_zones[0]["id"] if clean_zones else "zone_default"
    clean_beats: List[Dict[str, Any]] = []
    for bi, b_item in enumerate(d.get("beats") or [] if isinstance(d.get("beats"), list) else []):
        if not isinstance(b_item, dict):
            continue
        b = dict(b_item)
        b["beatId"] = str(b.get("beatId") or b.get("id") or f"beat_{bi + 1:02d}")
        b["beatIndex"] = _clamp_i(b.get("beatIndex"), 0, 10000, bi)
        b["title"] = str(b.get("title") or "")
        b["zoneId"] = str(b.get("zoneId") or b.get("zone") or default_zid)
        b["durationSec"] = _clamp_f(b.get("durationSec"), 0.5, 12.0, 2.4)
        b["startSec"] = _clamp_f(b.get("startSec"), 0.0, 3600.0, 0.0)
        b["endSec"] = _clamp_f(b.get("endSec"), 0.0, 3600.0, b["durationSec"])
        b["startFrame"] = _clamp_i(b.get("startFrame"), 0, 216000, 0)
        b["endFrame"] = _clamp_i(b.get("endFrame"), 0, 216000, 72)

        # Speech normalization (NEVER loses `voiceover.text` if `speech` is empty/missing!)
        from backend.v7_normalizer import extract_speech_text as _extract_sp_v7
        raw_sp = b.get("speech")
        if isinstance(raw_sp, str) and raw_sp.strip():
            b["speech"] = {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": raw_sp.strip()}
        elif isinstance(raw_sp, dict) and str(raw_sp.get("text") or "").strip():
            sp = dict(raw_sp)
            sp["text"] = str(sp.get("text") or "").strip()
            sp["mode"] = "dialogue" if str(sp.get("mode") or "narrator").lower() == "dialogue" else "narrator"
            b["speech"] = sp
        else:
            b["speech"] = _extract_sp_v7(b)

        # Camera normalization
        cam = dict(b.get("camera")) if isinstance(b.get("camera"), dict) else {}
        cam["shotType"] = _match_enum(cam.get("shotType") or cam.get("framing"), _SHOT_VALID, _SHOT_ALIASES, "crane_wide_3d")
        cam["fromPos"] = _coerce_vec(cam.get("fromPos") or cam.get("position"), 3, [0.0, 4.2, 10.5])
        cam["toPos"] = _coerce_vec(cam.get("toPos") or cam["fromPos"], 3, cam["fromPos"])
        cam["fromTarget"] = _coerce_vec(cam.get("fromTarget") or cam.get("target") or cam.get("lookAt"), 3, [0.0, 1.8, 0.0])
        cam["toTarget"] = _coerce_vec(cam.get("toTarget") or cam["fromTarget"], 3, cam["fromTarget"])
        cam["fov"] = _clamp_f(cam.get("fov"), 18.0, 72.0, 44.0)
        cam["ease"] = _match_enum(
            cam.get("ease"),
            ("cubic", "quartic", "linear", "back"),
            {"ease_in_out": "cubic", "easeinout": "cubic", "smooth": "cubic", "quad": "cubic", "sine": "cubic", "ease_out": "quartic", "easeout": "quartic", "bounce": "back", "overshoot": "back"},
            "cubic",
        )
        cam["microDrift"] = _clamp_f(cam.get("microDrift"), 0.0, 0.35, 0.04)
        cam["shakeIntensity"] = _clamp_f(cam.get("shakeIntensity"), 0.0, 0.4, 0.0)
        cam["transitionDurationSec"] = _clamp_f(cam.get("transitionDurationSec"), 0.08, 1.5, 0.35)
        cam["dutchDeg"] = _clamp_f(cam.get("dutchDeg"), -18.0, 18.0, 0.0)
        b["camera"] = cam

        # Staging normalization
        clean_staging: List[Dict[str, Any]] = []
        for s_item in (b.get("staging") or []) if isinstance(b.get("staging"), list) else []:
            if not isinstance(s_item, dict):
                continue
            st = dict(s_item)
            cid = str(st.get("characterId") or st.get("id") or "")
            if not cid:
                continue
            st["characterId"] = cid
            st["position"] = _coerce_vec(st.get("position") or st.get("localPos"), 3, [0.0, 0.0, 0.0])
            ep = st.get("endPosition") or st.get("endLocalPos")
            st["endPosition"] = _coerce_vec(ep, 3, st["position"]) if ep is not None else None
            st["rotationY"] = _clamp_f(st.get("rotationY") or st.get("facingYaw"), -6.3, 6.3, 0.0)
            st["action"] = str(st.get("action") or "idle")
            st["pose"] = str(st.get("pose") or "neutral")
            st["expression"] = _match_enum(st.get("expression"), _EXPR_VALID, _EXPR_ALIASES, "calm_smile")
            st["gazeTarget"] = _match_enum(
                st.get("gazeTarget") if isinstance(st.get("gazeTarget"), str) else "camera",
                ("camera", "up", "down", "left", "right", "prop"),
                {"front": "camera", "forward": "camera", "viewer": "camera", "center": "camera", "hand": "prop", "object": "prop", "screen": "prop"},
                "camera",
            )
            st["faceTint"] = _match_enum(
                st.get("faceTint"),
                ("normal", "pale_blue", "sick_green", "blush_red"),
                {"none": "normal", "green": "sick_green", "sick": "sick_green", "nausea": "sick_green", "pale": "pale_blue", "blue": "pale_blue", "red": "blush_red", "blush": "blush_red"},
                "normal",
            )
            st["faceEffect"] = str(st.get("faceEffect") or "none")
            st["attachSlot"] = _match_enum(
                st.get("attachSlot"),
                ("standing", "seated"),
                {"sit": "seated", "sitting": "seated", "seat": "seated", "chair": "seated"},
                "standing",
            )
            st["seatbelt"] = bool(st.get("seatbelt", False))
            st["entryMotion"] = _match_enum(
                st.get("entryMotion"),
                ("none", "enter_from_side", "exit_offscreen", "pass_across"),
                {"enter": "enter_from_side", "slide": "enter_from_side", "walk_in": "enter_from_side", "exit": "exit_offscreen", "leave": "exit_offscreen", "pass": "pass_across", "cross": "pass_across"},
                "none",
            )
            st["entryDirection"] = "right" if str(st.get("entryDirection") or "left").lower().startswith("r") else "left"

            raw_tha = st.get("twoHandAction")
            if isinstance(raw_tha, list):
                raw_tha = raw_tha[0] if raw_tha else None
            if isinstance(raw_tha, str):
                st["twoHandAction"] = {
                    "kind": _match_enum(raw_tha, _TWOHAND_VALID, _TWOHAND_ALIASES, "none"),
                    "propColor": "#FACC15",
                    "triggerNorm": 0.25,
                    "durationNorm": 0.55,
                    "countMax": 3,
                }
            elif isinstance(raw_tha, dict):
                tha = dict(raw_tha)
                tha["kind"] = _match_enum(tha.get("kind") or tha.get("action"), _TWOHAND_VALID, _TWOHAND_ALIASES, "none")
                tha["propColor"] = str(tha.get("propColor") or "#FACC15")
                tha["triggerNorm"] = _clamp_f(tha.get("triggerNorm"), 0.0, 0.95, 0.25)
                tha["durationNorm"] = _clamp_f(tha.get("durationNorm"), 0.1, 1.0, 0.55)
                tha["countMax"] = _clamp_i(tha.get("countMax"), 1, 5, 3)
                st["twoHandAction"] = tha
            else:
                st["twoHandAction"] = None
            # Guard `appearanceOverride`: MUST be dict or None (never list/str!)
            if st.get("appearanceOverride") is not None and not isinstance(st.get("appearanceOverride"), dict):
                st["appearanceOverride"] = None
            clean_staging.append(st)
        b["staging"] = clean_staging

        b["crowdGroups"] = [g for g in (b.get("crowdGroups") or []) if isinstance(g, dict)] if isinstance(b.get("crowdGroups"), list) else []
        b["groupReaction"] = _match_enum(
            b.get("groupReaction"),
            ("none", "gasp_look_up", "count_123", "cheer_jump", "murmur"),
            {"gasp": "gasp_look_up", "count": "count_123", "cheer": "cheer_jump", "whisper": "murmur"},
            "none",
        )
        b["activeModifiers"] = [str(x) for x in (b.get("activeModifiers") or []) if x] if isinstance(b.get("activeModifiers"), list) else []
        b["modifierOverrides"] = [m for m in (b.get("modifierOverrides") or []) if isinstance(m, dict)] if isinstance(b.get("modifierOverrides"), list) else []
        for modifier_override in b["modifierOverrides"]:
            if modifier_override.get("screenSvg"):
                modifier_override["screenSvg"] = sanitize_svg_markup(str(modifier_override["screenSvg"]))
            if modifier_override.get("tickerText") is not None:
                modifier_override["tickerText"] = str(modifier_override["tickerText"])
            if modifier_override.get("captionText") is not None:
                modifier_override["captionText"] = str(modifier_override["captionText"])


        clean_po: List[Dict[str, Any]] = []
        for po in (b.get("propOverrides") or []) if isinstance(b.get("propOverrides"), list) else []:
            if not isinstance(po, dict):
                continue
            pid = str(po.get("propId") or po.get("objectId") or po.get("id") or "")
            if not pid:
                continue
            p_clean: Dict[str, Any] = {"propId": pid}
            if po.get("visible") is not None:
                p_clean["visible"] = bool(po["visible"])
            if po.get("position") is not None:
                p_clean["position"] = _coerce_vec(po["position"], 3, [0.0, 0.0, 0.0])
            if po.get("scale") is not None:
                p_clean["scale"] = _clamp_f(po["scale"], 0.05, 20.0, 1.0)
            if po.get("targetState") is not None:
                p_clean["targetState"] = str(po["targetState"])
            if po.get("motion") is not None:
                p_clean["motion"] = _match_enum(
                    po.get("motion"),
                    ("none", "exit_offscreen", "enter_from_side", "pass_across", "swing_use", "shake_vibrate"),
                    {"exit": "exit_offscreen", "enter": "enter_from_side", "pass": "pass_across", "swing": "swing_use", "shake": "shake_vibrate"},
                    "none",
                )
            if po.get("rotationDeg") is not None:
                p_clean["rotationDeg"] = _clamp_f(po["rotationDeg"], -180.0, 180.0, 0.0)
            clean_po.append(p_clean)
        b["propOverrides"] = clean_po

        if b.get("topPillLabel") is not None:
            tpl = str(b["topPillLabel"]).strip()
            b["topPillLabel"] = tpl or None

        b["actionOverlays"] = [
            ov if isinstance(ov, dict) else {"text": str(ov)}
            for ov in (b.get("actionOverlays") or [])
            if ov is not None
        ] if isinstance(b.get("actionOverlays"), list) else []
        b["customParticles"] = [p for p in (b.get("customParticles") or []) if isinstance(p, dict)] if isinstance(b.get("customParticles"), list) else []
        b["sfx"] = [
            s if isinstance(s, dict) else {"kind": str(s), "atNorm": 0.1}
            for s in as_list(b.get("sfx"))
            if s is not None
        ]
        if b.get("vfx") is not None and not isinstance(b.get("vfx"), dict):
            merged_vfx: Dict[str, Any] = {}
            for vi in as_list(b.get("vfx")):
                if isinstance(vi, dict):
                    merged_vfx.update(vi)
            b["vfx"] = merged_vfx or None
        if b.get("explainerOverlay") is not None and not b.get("explainerOverlays"):
            b["explainerOverlays"] = [x for x in as_list(b.get("explainerOverlay")) if isinstance(x, dict)]
        elif b.get("explainerOverlays") is not None and not isinstance(b.get("explainerOverlays"), list):
            b["explainerOverlays"] = [x for x in as_list(b.get("explainerOverlays")) if isinstance(x, dict)]
        b["bgmMood"] = str(b.get("bgmMood") or "explainer_bright")
        b["energy"] = _match_enum(
            b.get("energy"),
            ("normal", "excited", "reflective"),
            {"high": "excited", "fast": "excited", "dramatic": "excited", "low": "reflective", "calm": "reflective", "slow": "reflective", "sad": "reflective"},
            "normal",
        )
        b["transitionType"] = str(b.get("transitionType") or "none")
        b["captions"] = [
            c if isinstance(c, dict) else {"text": str(c)}
            for c in (b.get("captions") or [])
            if c is not None
        ] if isinstance(b.get("captions"), list) else []
        b["rmsEnvelope"] = [
            _clamp_f(v, 0.0, 1.0, 0.0)
            for v in (b.get("rmsEnvelope") or [])
        ] if isinstance(b.get("rmsEnvelope"), list) else []

        clean_beats.append(b)
    d["beats"] = clean_beats
    return d, notes


def evaluate_shot_variety(beats: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Audits the Anti-"Zoom on Person" Rule:
      - `pureCharacterRatio <= 0.40` (spatial/mechanism/2-hand ratio `>= 0.60`)
      - Zero streaks of `> 2` identical consecutive `shotType`s.
    """
    total = len(beats)
    if total == 0:
        return {
            "totalBeats": 0,
            "pureCharacterBeats": 0,
            "spatialMechanismBeats": 0,
            "pureCharacterRatio": 0.0,
            "spatialRatio": 1.0,
            "spatialMechanismRatio": 1.0,
            "maxConsecutiveSameShot": 0,
            "passed": True,
            "passesVarietyRule": True,
            "warnings": [],
        }

    pure_char = 0
    spatial_mech = 0
    max_streak = 0
    cur_streak = 0
    prev_st = None
    streak_violations: List[Tuple[int, str]] = []

    for i, b in enumerate(beats):
        st = str(as_dict(b.get("camera")).get("shotType") or "crane_wide_3d")
        if st in PURE_CHARACTER_SHOT_TYPES:
            pure_char += 1
        elif st in SPATIAL_MECHANISM_SHOT_TYPES:
            spatial_mech += 1
        else:
            spatial_mech += 1

        if st == prev_st:
            cur_streak += 1
        else:
            cur_streak = 1
            prev_st = st
        if cur_streak > max_streak:
            max_streak = cur_streak
        if cur_streak == 3:
            streak_violations.append((i, st))

    pure_ratio = pure_char / float(total)
    spatial_ratio = spatial_mech / float(total)
    warns: List[str] = []
    if pure_ratio > 0.40 + 1e-6:
        warns.append(
            f"Shot Variety Warning: {pure_char}/{total} ({pure_ratio * 100:.0f}%) beat là góc nhân vật thuần túy (> 40% giới hạn) — "
            "cần tối thiểu 60% cảnh 3D không gian, cận cơ chế, màn hình diegetic, mũi tên lực hoặc đạo cụ 2 tay!"
        )
    for b_idx, st_name in streak_violations:
        warns.append(
            f"Shot Variety Warning: Beat #{b_idx + 1} lặp quá 2 beat liên tiếp cùng shotType '{st_name}'."
        )

    return {
        "totalBeats": total,
        "pureCharacterBeats": pure_char,
        "spatialMechanismBeats": spatial_mech,
        "pureCharacterRatio": round(pure_ratio, 3),
        "spatialRatio": round(spatial_ratio, 3),
        "spatialMechanismRatio": round(spatial_ratio, 3),
        "maxConsecutiveSameShot": max_streak,
        "passed": len(warns) == 0,
        "passesVarietyRule": len(warns) == 0,
        "warnings": warns,
    }


def resolve_v7_character_timeline(
    cast: List[Dict[str, Any]],
    beats: List[Dict[str, Any]],
) -> List[Dict[str, Dict[str, Any]]]:
    """
    Computes V7 sticky vs. non-sticky per-beat character state (Zero-Regression Rule 7.4):
      - STICKY (persists into beat i+1): `hairStyle`, `outfitStyle`, `headgear`, `customHeadgearSvg`,
        and `heldPropSvg` when transferred via `twoHandAction.kind == "pass_to_character"`.
      - NON-STICKY (STRICTLY resets to `none` / `normal` on beat i+1 unless explicitly set again!):
        `faceEffect` (`sweat_drop`, `tear_drop`, `dizzy_stars`, `angry_vein`), `faceTint` (`sick_green`, `pale_blue`, `blush_red`).
    """
    sticky: Dict[str, Dict[str, Any]] = {}
    for c in cast:
        cid = str(c.get("id") or "")
        sticky[cid] = {
            "hairStyle": c.get("hairStyle") or "short",
            "outfitStyle": c.get("outfitStyle") or "worker_vest",
            "headgear": c.get("headgear") or "none",
            "customHeadgearSvg": c.get("customHeadgearSvg"),
            "primaryColor": c.get("primaryColor") or "#1E3A5F",
            "accentColor": c.get("accentColor") or "#FACC15",
            "heldPropSvg": c.get("heldPropSvg"),
            "heldPropLabel": c.get("heldPropLabel"),
        }

    timeline: List[Dict[str, Dict[str, Any]]] = []
    for beat in beats:
        # Step 1: Start beat with ONLY sticky physical traits; reset ALL transient faceEffect/faceTint cleanly!
        snap: Dict[str, Dict[str, Any]] = {}
        for cid, st_phys in sticky.items():
            snap[cid] = {
                **st_phys,
                "faceEffect": "none",
                "faceTint": "normal",
            }

        pending_passes: List[Tuple[str, str, Optional[str], Optional[str]]] = []
        for st in beat.get("staging") or []:
            cid = str(st.get("characterId") or "")
            if cid not in sticky:
                continue
            cur = snap[cid]
            phys = sticky[cid]

            # Apply transient per-beat faceEffect & faceTint (DO NOT copy into `sticky`!)
            if st.get("faceEffect") and st.get("faceEffect") != "none":
                cur["faceEffect"] = str(st["faceEffect"])
            if st.get("faceTint") and st.get("faceTint") != "normal":
                cur["faceTint"] = str(st["faceTint"])

            ov = st.get("appearanceOverride")
            if isinstance(ov, dict):
                for k in ("hairStyle", "outfitStyle", "headgear", "customHeadgearSvg", "primaryColor"):
                    if ov.get(k) is not None:
                        phys[k] = ov[k]
                        cur[k] = ov[k]
                if ov.get("faceEffect"):
                    cur["faceEffect"] = str(ov["faceEffect"])
                if ov.get("faceTint"):
                    cur["faceTint"] = str(ov["faceTint"])

            # Check `pass_to_character` -> receiver inherits `heldPropSvg` starting next beat!
            tha = st.get("twoHandAction")
            if isinstance(tha, dict) and tha.get("kind") == "pass_to_character":
                tgt_id = str(tha.get("targetCharacterId") or "")
                if tgt_id in sticky:
                    passed_svg = tha.get("propSvg") or phys.get("heldPropSvg")
                    passed_lbl = tha.get("propLabel") or phys.get("heldPropLabel")
                    pending_passes.append((cid, tgt_id, passed_svg, passed_lbl))

        timeline.append(snap)

        # Propagate `pass_to_character` continuity forward into subsequent beats!
        for src_id, dst_id, p_svg, p_lbl in pending_passes:
            sticky[src_id]["heldPropSvg"] = None
            sticky[src_id]["heldPropLabel"] = None
            sticky[dst_id]["heldPropSvg"] = p_svg
            sticky[dst_id]["heldPropLabel"] = p_lbl

    return timeline


def resolve_active_zone_visibility_v7(
    zones: List[Dict[str, Any]],
    active_zone_id: str,
    prev_zone_id: Optional[str] = None,
    in_cross_zone_transition: bool = False,
) -> Dict[str, bool]:
    """
    Zero-Regression Rule 7.1 — Strict 100% Active Zone Isolation:
      Only `active_zone_id` is `True` (plus `prev_zone_id` strictly during cross-zone transition).
      Every other zone is strictly `False` so ZERO meshes ever bleed through gaps/windows!
    """
    vis: Dict[str, bool] = {}
    for z in zones:
        zid = str(z.get("id") or "") if isinstance(z, dict) else str(z or "")
        vis[zid] = (zid == active_zone_id) or (
            bool(in_cross_zone_transition) and bool(prev_zone_id) and zid == prev_zone_id
        )
    return vis


def validate_and_repair_v7_storyboard(
    raw_storyboard: Dict[str, Any],
    channel_brand: Optional[str] = None,
    auto_diversify_shots: bool = False,
) -> Tuple[Dict[str, Any], List[str], Dict[str, Any]]:
    """
    Validates, sanitizes, and enforces ALL Engine V7 + 11 Zero-Regression rules.
    Accepts native V7 JSON, external AI JSON (`scenes`, `actors`, `audio.tracks`, string `topology`,
    `custom3DBlocks`, `customSvgSceneryLayers`), AND legacy V2–V6 JSON.
    Returns `(validated_dict, warnings, shot_variety_report)`.
    """
    sb, warnings, variety_report, _norm_report = validate_v7_with_normalization(
        raw_storyboard,
        channel_brand=channel_brand,
        auto_diversify_shots=auto_diversify_shots,
    )
    return sb, warnings, variety_report


def validate_v7_with_normalization(
    raw_storyboard: Dict[str, Any],
    channel_brand: Optional[str] = None,
    auto_diversify_shots: bool = False,
    preserve_beat_structure: bool = False,
) -> Tuple[Dict[str, Any], List[str], Dict[str, Any], Dict[str, Any]]:
    """
    Full V7 Import pipeline:
      1. Detects legacy V2–V6 vs external AI JSON vs native V7.
      2. Runs `backend.v7_normalizer.normalize_external_v7_json()` (maps `scenes -> beats`,
         `actors -> staging`, `audio.tracks -> speech`, string `topology -> object`, splits >3.5s
         scenes into 1.5–2.8s V7 beats, balances 3D shots >= 60%, locks narrator lip-sync).
      3. Coerces field bounds/synonyms & validates via Pydantic `StoryboardV7`.
      4. Applies all 11 Zero-Regression rules & returns `(sb, warnings, variety_report, norm_report)`.
    """
    from backend.v7_normalizer import normalize_external_v7_json

    data = copy.deepcopy(raw_storyboard) if isinstance(raw_storyboard, dict) else {}
    raw_world = data.get("world")
    raw_zones = raw_world.get("zones") if isinstance(raw_world, dict) else (raw_world if isinstance(raw_world, list) else [])
    raw_beats_peek = as_list(data.get("beats"))
    has_external_keys = (
        any(
            k in data
            for k in ("scenes", "shots", "schemaVersion", "schema_version", "schema", "format", "locations", "environments")
        )
        or any(
            isinstance(z, dict)
            and any(zk in z for zk in ("topology", "custom3DBlocks", "customSvgSceneryLayers", "environmentType", "keyProps"))
            for z in as_list(raw_zones)
        )
        or any(
            isinstance(b, dict)
            and any(bk in b for bk in ("voiceover", "voiceOver", "visual", "explainerOverlay", "audio", "actors"))
            for b in raw_beats_peek
        )
    )
    is_v7 = (
        str(data.get("version") or "").startswith("7")
        or str(data.get("version") or "").startswith("1")
        or data.get("engine") == "v7_3d_hybrid"
        or has_external_keys
    )

    legacy_upgraded = False
    if not is_v7:
        data = convert_v6_to_v7_storyboard(data)
        legacy_upgraded = True

    effective_preserve_beats = bool(preserve_beat_structure) or is_audio_locked_storyboard_v7(raw_storyboard)
    data, norm_report = normalize_external_v7_json(
        data,
        channel_brand=channel_brand,
        enforce_shot_balance=True,
        preserve_beat_structure=effective_preserve_beats,
    )
    norm_report["preserveBeatStructure"] = effective_preserve_beats
    if legacy_upgraded:
        norm_report["normalized"] = True
        norm_report["sourceKind"] = "legacy_v6_upgraded"
        if not norm_report.get("summary"):
            norm_report["summary"] = (
                f"Đã tự động nâng cấp JSON V2–V6 cũ sang chuẩn V7 ({norm_report['outputBeatCount']} beats)."
            )

    if channel_brand and channel_brand.strip():
        data["channelBrand"] = channel_brand.strip()[:24]

    # Pre-normalize messy LLM JSON BEFORE Pydantic validation so synonyms/bounds/nulls NEVER 500!
    data, coerce_notes = _coerce_raw_v7_payload(data)

    # Parse through Pydantic StoryboardV7 for schema normalization & defaults
    model = StoryboardV7.model_validate(data)
    sb = model.model_dump()
    warnings: List[str] = list(coerce_notes)

    # Migrate stale generic/demo labels that older validators injected into saved storyboards.
    # These are cleared only as exact legacy defaults; authored script content remains intact.
    story_text_parts = [str(sb.get("title") or "")]
    story_text_parts.extend(
        str(as_dict(beat.get("speech")).get("text") or "")
        for beat in (sb.get("beats") or [])
        if isinstance(beat, dict)
    )
    story_text = " ".join(story_text_parts)
    spoken_7m = bool(re.search(r"(?<!\d)7\s*(?:m|mét)(?!\w)", story_text, flags=re.IGNORECASE))
    for zone in as_list(as_dict(sb.get("world")).get("zones")):
        if not isinstance(zone, dict):
            continue
        for modifier in as_list(zone.get("modifiers")):
            if not isinstance(modifier, dict):
                continue
            kind = str(modifier.get("kind") or "")
            if kind == "scale_ruler_compare" and str(modifier.get("rulerLabel") or "").strip().casefold() == "7 m" and not spoken_7m:
                modifier["rulerLabel"] = None
                if modifier.get("rulerValue") is None and modifier.get("value") is None:
                    modifier["rulerUnit"] = None
                    modifier["unit"] = None
                warnings.append(f"Deny-by-default: đã xóa rulerLabel legacy '7 m' khỏi modifier {modifier.get('id')} vì lời thoại không có số đo này.")
            if kind == "diegetic_screen":
                title_text = str(modifier.get("screenTitle") or "").strip().casefold()
                if title_text in {"chỉ số", "tin nóng", "sơ đồ khoa học"}:
                    modifier["screenTitle"] = ""
                    warnings.append(f"Deny-by-default: đã xóa screenTitle legacy {title_text!r} khỏi modifier {modifier.get('id')}.")
                if str(modifier.get("tickerText") or "").strip().casefold() == "tin nóng":
                    modifier["tickerText"] = ""
                    warnings.append(f"Deny-by-default: đã xóa tickerText legacy 'TIN NÓNG' khỏi modifier {modifier.get('id')}.")

    for beat in (sb.get("beats") or []):
        if not isinstance(beat, dict):
            continue
        cam = beat.get("camera") if isinstance(beat.get("camera"), dict) else {}
        if str(cam.get("cutawayLabel") or "").strip().upper() in {"CAM-01", "CAM-02"}:
            cam["cutawayLabel"] = None
            warnings.append(f"Deny-by-default: đã xóa cutawayLabel legacy {beat.get('beatId')}.")
        if str(beat.get("topPillLabel") or "").strip().casefold() in {"giây thứ 1", "giây thứ 1 · bí ẩn"}:
            beat["topPillLabel"] = None
            warnings.append(f"Deny-by-default: đã xóa topPillLabel legacy {beat.get('beatId')}.")
        beat_speech_text = str(as_dict(beat.get("speech")).get("text") or "").strip()
        for modifier_override in as_list(beat.get("modifierOverrides")):
            if not isinstance(modifier_override, dict):
                continue
            override_title = str(modifier_override.get("screenTitle") or "").strip().casefold()
            if override_title in {"chỉ số", "tin nóng", "sơ đồ khoa học"}:
                modifier_override["screenTitle"] = ""
                warnings.append(f"Deny-by-default: đã xóa screenTitle legacy ở modifier override của {beat.get('beatId')}.")
            if str(modifier_override.get("tickerText") or "").strip().casefold() == "tin nóng":
                modifier_override["tickerText"] = ""
                warnings.append(f"Deny-by-default: đã xóa tickerText legacy ở modifier override của {beat.get('beatId')}.")
            ticker_text = str(modifier_override.get("tickerText") or "").strip()
            if ticker_text.endswith(("…", "...")):
                modifier_override["tickerText"] = beat_speech_text
                warnings.append(f"Deny-by-default: đã thay ticker bị cắt bằng lời thoại đầy đủ trên {beat.get('beatId')}.")
            caption_text = str(modifier_override.get("captionText") or "").strip()
            if caption_text.endswith(("…", "...")):
                modifier_override["captionText"] = beat_speech_text
                warnings.append(f"Deny-by-default: đã thay caption bị cắt bằng lời thoại đầy đủ trên {beat.get('beatId')}.")
        overlays = beat.get("explainerOverlays") if isinstance(beat.get("explainerOverlays"), list) else []
        for overlay in overlays:
            if not isinstance(overlay, dict):
                continue
            text_label = str(overlay.get("headline") or overlay.get("label") or "").strip().casefold()
            if text_label in {"giây thứ 1", "giây thứ 1 · bí ẩn"}:
                overlay["enabled"] = False
                warnings.append(f"Deny-by-default: đã tắt chapter_stamp legacy trên {beat.get('beatId')}.")

    zones = as_list(as_dict(sb.get("world")).get("zones"))
    if not zones:
        zones = [
            {
                "id": "zone_default",
                "name": "Không gian 3D mặc định",
                "topology": {"type": "enclosed_box"},
                "atmosphere": {},
                "objects3D": [],
                "modifiers": [],
                "ambienceBed": "warm_hearth",
            }
        ]
        sb["world"] = {"zones": zones}
        warnings.append("V7 Repair: Thiếu world.zones — đã tạo zone 3D mặc định.")

    zone_ids = set()
    zones_by_id: Dict[str, Dict[str, Any]] = {}
    for z in zones:
        zid = str(z.get("id") or "zone_1")
        zone_ids.add(zid)
        zones_by_id[zid] = z
        topo = z.get("topology") or {}
        atmo = z.get("atmosphere") or {}
        # Rule 7.1: Enclosed indoor rooms NEVER show starry night skies or harsh dust dots!
        if topo.get("type") in ("enclosed_box", "windowed_interior"):
            if atmo.get("ambientParticles") == "stars":
                atmo["ambientParticles"] = "dust"
                warnings.append(f"V7 Rule 7.1: Zone '{zid}' là phòng kín — đã đổi ambientParticles 'stars' -> 'dust'.")
            atmo["particleOpacity"] = min(0.25, float(atmo.get("particleOpacity") or 0.20))

        # Sanitize all inline SVGs inside surfaces & 3D objects
        for surf_key in ("floorSurface", "wallSurface", "ceilingSurface"):
            surf = topo.get(surf_key)
            if isinstance(surf, dict):
                if surf.get("svgMarkup"):
                    surf["svgMarkup"] = sanitize_svg_markup(surf["svgMarkup"])
                if surf.get("decalSvg"):
                    surf["decalSvg"] = sanitize_svg_markup(surf["decalSvg"])

        for obj in z.get("objects3D") or []:
            if obj.get("svgMarkup"):
                obj["svgMarkup"] = sanitize_svg_markup(obj["svgMarkup"])
            if isinstance(obj.get("svgStates"), dict):
                obj["svgStates"] = {
                    str(k): safe_v
                    for k, v in obj["svgStates"].items()
                    if (safe_v := sanitize_svg_markup(v))
                }
            for part in obj.get("parts") or []:
                if part.get("svgMarkup"):
                    part["svgMarkup"] = sanitize_svg_markup(part["svgMarkup"])
                if isinstance(part.get("surface"), dict):
                    if part["surface"].get("svgMarkup"):
                        part["surface"]["svgMarkup"] = sanitize_svg_markup(part["surface"]["svgMarkup"])
                    if part["surface"].get("decalSvg"):
                        part["surface"]["decalSvg"] = sanitize_svg_markup(part["surface"]["decalSvg"])

    cast = sb.get("cast") or []
    cast_ids = set()
    for c in cast:
        cid = str(c.get("id") or "char_1")
        cast_ids.add(cid)
        if c.get("customHeadgearSvg"):
            c["customHeadgearSvg"] = sanitize_svg_markup(c["customHeadgearSvg"])
        if c.get("customBadgeSvg"):
            c["customBadgeSvg"] = sanitize_svg_markup(c["customBadgeSvg"])
        if c.get("heldPropSvg"):
            c["heldPropSvg"] = sanitize_svg_markup(c["heldPropSvg"])
        # Rule 7.4: Cap uniform color synchronization metadata
        if c.get("headgear") == "cap":
            c["capColorsResolved"] = resolve_cap_colors_v6(c)

    default_zone_id = zones[0]["id"]
    default_char_id = cast[0]["id"] if cast else None
    beats = sb.get("beats") or []
    fps = int(sb.get("fps") or 30)
    cursor_frame = 0

    for idx, b in enumerate(beats):
        b["beatIndex"] = idx
        b["beatId"] = str(b.get("beatId") or f"beat_{idx + 1:02d}")
        if b.get("zoneId") not in zone_ids:
            b["zoneId"] = default_zone_id

        # Hard Narrator vs Dialogue Lip-Sync Lock
        sp = b.get("speech") or {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": ""}
        mode = "dialogue" if str(sp.get("mode") or "narrator").lower() == "dialogue" else "narrator"
        if mode == "narrator":
            sp["mode"] = "narrator"
            sp["speakerId"] = None
            sp["lipSyncTargetId"] = None
        else:
            tgt = sp.get("lipSyncTargetId") or sp.get("speakerId")
            if tgt not in cast_ids:
                tgt = default_char_id
            sp["mode"] = "dialogue"
            sp["speakerId"] = tgt
            sp["lipSyncTargetId"] = tgt
        b["speech"] = sp

        # Rule 7.2: Strict Single-Instance Character Deduplication per `characterId`!
        dedup_staging: List[Dict[str, Any]] = []
        seen_cids: set[str] = set()
        for st in b.get("staging") or []:
            cid = str(st.get("characterId") or "")
            if cid not in cast_ids or cid in seen_cids:
                continue
            seen_cids.add(cid)
            tha = st.get("twoHandAction")
            if isinstance(tha, dict) and tha.get("propSvg"):
                tha["propSvg"] = sanitize_svg_markup(tha["propSvg"])
            dedup_staging.append(st)
        b["staging"] = dedup_staging

        # Rule 7.5: Headcount Auto-Sync & No-Occlusion Crowd Column (`|dx| >= 0.58m`)!
        compat_staging = [
            {"characterId": s["characterId"], "localPos": list(s.get("position") or [0.0, 0.0, 0.0])}
            for s in dedup_staging
        ]
        temp_beat_compat = {
            "speech": sp,
            "camera": {"framing": "medium_chest"},
            "staging": compat_staging,
            "crowdGroups": b.get("crowdGroups") or [],
        }
        hc_warn = _auto_sync_beat_headcount(temp_beat_compat, cast, sb.get("genre", "explainer_general"), idx)
        if hc_warn:
            warnings.append(hc_warn)
        b["crowdGroups"] = temp_beat_compat["crowdGroups"]
        resolve_non_overlapping_crowd_positions(compat_staging, b["crowdGroups"], min_dx=0.58, hero_clearance_x=0.58)
        for s_orig, s_comp in zip(dedup_staging, compat_staging):
            s_orig["position"] = s_comp["localPos"]

        # Rule 7.3: Clamp prop oscillation angles `[-12°, +12°]` & Auto-Hide fleeing entities
        for po in b.get("propOverrides") or []:
            if po.get("motion") in ("swing_use", "shake_vibrate") and po.get("rotationDeg") is not None:
                po["rotationDeg"] = clamp_prop_animation_rotation_deg(str(po["motion"]), float(po["rotationDeg"]))

        sp_txt = str(sp.get("text") or "")
        if _FLEEING_RE.search(sp_txt):
            cur_z = zones_by_id.get(b["zoneId"])
            focus_id = str(as_dict(b.get("camera")).get("focusTargetId") or "")
            existing_po_ids = {str(po.get("propId") or "") for po in (b.get("propOverrides") or [])}
            if cur_z:
                for obj in cur_z.get("objects3D") or []:
                    oid = str(obj.get("id") or "")
                    olow = f"{oid} {obj.get('label', '')}".lower()
                    if oid and oid != focus_id and oid not in existing_po_ids and re.search(
                        r"emu|đà điểu|bird|chim|car|xe|truck|ship|tàu|animal|dog|horse", olow
                    ):
                        b.setdefault("propOverrides", []).append({"propId": oid, "motion": "exit_offscreen"})
                        existing_po_ids.add(oid)

        # Rule 7.7: Final Beat default `iris_wipe` unless explicit `fade_black`
        is_last = idx == len(beats) - 1
        raw_tr = str(b.get("transitionType") or "").strip().lower()
        if is_last and raw_tr in ("", "none", "cut"):
            b["transitionType"] = "iris_wipe"

        # Frame cursor bookkeeping
        dur = max(0.8, min(10.0, float(b.get("durationSec") or 2.4)))
        fc = max(24, int(round(dur * fps)))
        b["startFrame"] = cursor_frame
        b["endFrame"] = cursor_frame + fc
        b["startSec"] = round(cursor_frame / float(fps), 3)
        b["endSec"] = round((cursor_frame + fc) / float(fps), 3)
        b["durationSec"] = round(fc / float(fps), 3)
        cursor_frame += fc

    # Evaluate Anti-"Zoom on Person" Shot Variety Rule!
    variety_report = evaluate_shot_variety(beats)
    warnings.extend(variety_report["warnings"])

    if auto_diversify_shots and not variety_report["passesVarietyRule"]:
        # Automatically diversify excess consecutive/pure character shots into varied 3D camera shots
        cyc_i = 0
        for i, b in enumerate(beats):
            cam = b.get("camera") or {}
            st = str(cam.get("shotType") or "crane_wide_3d")
            prev1 = str((beats[i - 1].get("camera") or {}).get("shotType") or "") if i >= 1 else ""
            prev2 = str((beats[i - 2].get("camera") or {}).get("shotType") or "") if i >= 2 else ""
            if (st in PURE_CHARACTER_SHOT_TYPES and i % 2 == 0) or (st == prev1 and st == prev2):
                cand = _DIVERSIFY_CYCLE[cyc_i % len(_DIVERSIFY_CYCLE)]
                if cand == prev1:
                    cyc_i += 1
                    cand = _DIVERSIFY_CYCLE[cyc_i % len(_DIVERSIFY_CYCLE)]
                cam["shotType"] = cand
                cyc_i += 1
        variety_report = evaluate_shot_variety(beats)

    sb["totalFrames"] = cursor_frame
    sb["totalDurationSec"] = round(cursor_frame / float(fps), 3)
    sb["characterTimeline"] = resolve_v7_character_timeline(cast, beats)
    return sb, warnings, variety_report, norm_report
