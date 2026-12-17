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

from backend.core.config import settings
from backend.core.json_extractor import (
    as_dict,
    as_list,
    normalize_named_collection_to_list,
    normalize_palette_to_dict,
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
        "dimensions": [16.0, 8.5, 18.0],
        "ceilingStyle": "truss_beams",
        "openings": [
            {"wall": "back", "shape": "rect", "position": [0.0, 4.2], "size": [4.2, 2.2], "frameColor": "#1E293B", "mullions": 3}
        ],
        "floorSurface": {"pattern": "concrete_stripes", "baseColor": "#5B7B8C", "accentColor": "#FACC15", "scale": 1.5},
        "wallSurface": {"pattern": "metal_panels", "baseColor": "#234876", "accentColor": "#1E3A5F", "scale": 1.4},
        "ceilingSurface": {"pattern": "metal_panels", "baseColor": "#162B4D", "accentColor": "#0F1D36", "scale": 1.2},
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
    """Converts string topology (e.g. `"enclosed_box"` / `"aerial_void"`) into a full TopologySpecV7 dict."""
    pal = normalize_palette_to_dict(zone_hint.get("palette"))
    if isinstance(raw_topo, str):
        t_type = _resolve_topology_type_str(raw_topo)
        expanded = copy.deepcopy(_TOPOLOGY_STRING_DEFAULTS[t_type])
        if pal.get("floor") and "floorSurface" in expanded:
            expanded["floorSurface"]["baseColor"] = pal["floor"]
        if pal.get("wall") and "wallSurface" in expanded:
            expanded["wallSurface"]["baseColor"] = pal["wall"]
        if pal.get("accent") and "floorSurface" in expanded:
            expanded["floorSurface"]["accentColor"] = pal["accent"]
        return expanded, True

    if isinstance(raw_topo, dict):
        topo = copy.deepcopy(raw_topo)
        t_type = _resolve_topology_type_str(topo.get("type") or zone_hint.get("topologyType") or zone_hint.get("shellType"))
        defaults = _TOPOLOGY_STRING_DEFAULTS[t_type]
        topo["type"] = t_type
        for k, v in defaults.items():
            if topo.get(k) is None:
                topo[k] = copy.deepcopy(v)
        return topo, False

    t_type = _resolve_topology_type_str(zone_hint.get("topologyType") or zone_hint.get("shellType") or zone_hint.get("theme"))
    expanded = copy.deepcopy(_TOPOLOGY_STRING_DEFAULTS[t_type])
    if pal.get("floor") and "floorSurface" in expanded:
        expanded["floorSurface"]["baseColor"] = pal["floor"]
    if pal.get("wall") and "wallSurface" in expanded:
        expanded["wallSurface"]["baseColor"] = pal["wall"]
    if pal.get("accent") and "floorSurface" in expanded:
        expanded["floorSurface"]["accentColor"] = pal["accent"]
    return expanded, True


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
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean or target_segments <= 1:
        return [clean] if clean else []

    # 1. Try splitting at strong sentence delimiters first
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", clean) if s.strip()]
    if len(sentences) >= target_segments:
        # Pack evenly into `target_segments`
        out: List[str] = []
        per = len(sentences) / float(target_segments)
        for i in range(target_segments):
            s0 = int(round(i * per))
            s1 = int(round((i + 1) * per)) if i < target_segments - 1 else len(sentences)
            chunk = " ".join(sentences[s0:max(s0 + 1, s1)]).strip()
            if chunk:
                out.append(chunk)
        return out or [clean]

    # 2. Try splitting at commas/semicolons/colons
    clauses = [c.strip() for c in re.split(r"(?<=[,;:])\s+", clean) if c.strip()]
    if len(clauses) >= target_segments:
        out = []
        per = len(clauses) / float(target_segments)
        for i in range(target_segments):
            c0 = int(round(i * per))
            c1 = int(round((i + 1) * per)) if i < target_segments - 1 else len(clauses)
            chunk = " ".join(clauses[c0:max(c0 + 1, c1)]).strip()
            if chunk:
                out.append(chunk)
        return out or [clean]

    # 3. Balanced word split (ensuring natural 6–14 word chunks)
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


def _extract_speech_items_and_audio_cues(scene: Dict[str, Any], default_cast_ids: List[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
    """
    Extracts ordered speech items (`[{mode, speakerId, lipSyncTargetId, text, durationSec}]`),
    SFX cues, and optional BGM mood from ANY external AI audio/speech layout:
      - `speech: { mode, speakerId, lipSyncTargetId, text }`
      - `speechSegments: [...]`
      - `audio: { tracks: [...] }` / `audioTracks: [...]`
      - `voiceover` / `narration` / `narrationText` / `dialogue` / `text`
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
                    "atNorm": float(tr.get("atNorm") or 0.2),
                })
                continue
            if t_kind in ("bgm", "music", "ambience", "ambient"):
                if tr.get("mood") or tr.get("name"):
                    bgm_mood = str(tr.get("mood") or tr.get("name"))
                continue
            txt = str(tr.get("text") or tr.get("transcript") or tr.get("line") or tr.get("script") or "").strip()
            if not txt:
                continue
            is_dlg = t_kind in ("dialogue", "dialog", "character", "actor", "speech_dialogue") or bool(
                tr.get("speakerId") or tr.get("characterId") or tr.get("actorId")
            ) and t_kind not in ("narrator", "narration", "voiceover", "vo")
            speaker = str(tr.get("speakerId") or tr.get("characterId") or tr.get("actorId") or "").strip() or None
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
            txt = str(seg.get("text") or "").strip()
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

    # 4. Standard `speech` OR `voiceover` field (dict, list[dict], or string — UniversalShortsV1!)
    if not speech_items:
        raw_sp = scene.get("speech") if scene.get("speech") is not None else scene.get("voiceover")
        if isinstance(raw_sp, list) and raw_sp:
            for item in raw_sp:
                if isinstance(item, dict):
                    txt = str(item.get("text") or item.get("line") or "").strip()
                    if not txt:
                        continue
                    mode = str(item.get("mode") or "narrator").lower()
                    spk = str(item.get("speakerId") or item.get("characterId") or "").strip() or None
                    is_dlg = mode == "dialogue" and bool(spk)
                    speech_items.append({"mode": "dialogue" if is_dlg else "narrator", "speakerId": spk if is_dlg else None, "lipSyncTargetId": spk if is_dlg else None, "text": txt, "durationSec": None})
                elif isinstance(item, str) and item.strip():
                    speech_items.append({"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": item.strip(), "durationSec": None})
        elif isinstance(raw_sp, str) and raw_sp.strip():
            speech_items.append({"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": raw_sp.strip(), "durationSec": None})
        elif isinstance(raw_sp, dict):
            txt = str(raw_sp.get("text") or raw_sp.get("line") or raw_sp.get("transcript") or "").strip()
            mode = str(raw_sp.get("mode") or raw_sp.get("role") or "narrator").lower()
            spk = str(raw_sp.get("speakerId") or raw_sp.get("characterId") or raw_sp.get("actorId") or "").strip() or None
            is_dlg = mode == "dialogue" and bool(spk)
            if txt:
                speech_items.append({
                    "mode": "dialogue" if is_dlg else "narrator",
                    "speakerId": spk if is_dlg else None,
                    "lipSyncTargetId": spk if is_dlg else None,
                    "text": txt,
                    "durationSec": None,
                })

    # 5. Fallback plain keys (`narration`, `narrationText`, `dialogue`, `text`)
    if not speech_items:
        fallback_txt = str(
            scene.get("narration")
            or scene.get("narrationText")
            or scene.get("text")
            or scene.get("description")
            or scene.get("title")
            or ""
        ).strip()
        if fallback_txt:
            speech_items.append({
                "mode": "narrator",
                "speakerId": None,
                "lipSyncTargetId": None,
                "text": fallback_txt,
                "durationSec": None,
            })

    return speech_items, sfx_cues, bgm_mood


def _extract_scene_staging(scene: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extracts `staging[]` from `staging`, `actors`, `characters`, `characterStates`, or `visual.characters` (list or dict)."""
    visual_obj = as_dict(scene.get("visual"))
    raw = (
        scene.get("staging")
        or scene.get("actors")
        or scene.get("characters")
        or scene.get("characterStates")
        or visual_obj.get("characters")
        or visual_obj.get("actors")
        or []
    )
    items = normalize_named_collection_to_list(raw, id_key="characterId")
    out: List[Dict[str, Any]] = []
    for idx, item in enumerate(items):
        st = copy.deepcopy(item)
        cid = str(st.get("characterId") or st.get("actorId") or st.get("id") or "").strip()
        if not cid:
            continue
        st["characterId"] = cid
        if "position" not in st:
            st["position"] = st.get("pos") or st.get("localPos") or [((idx % 3) - 1) * 1.1, 0.0, 1.4]
        if "expression" not in st and (st.get("mood") or st.get("emotion")):
            st["expression"] = st.get("mood") or st.get("emotion")
        out.append(st)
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
    actions: List[str] = []
    normalized = False

    # 1. Version / Engine / Metadata keys
    if "schemaVersion" in data or "schema_version" in data:
        actions.append(f"Chuẩn hóa `schemaVersion` -> `version: 7.0`, `engine: v7_3d_hybrid`.")
        normalized = True
    data["version"] = "7.0"
    data["engine"] = "v7_3d_hybrid"
    if not data.get("storyId"):
        data["storyId"] = str(data.get("projectId") or data.get("id") or "story_v7_imported")
    if not data.get("title"):
        data["title"] = str(data.get("projectTitle") or data.get("videoTitle") or data.get("name") or "Infinite 3D Story")
    if channel_brand and channel_brand.strip():
        data["channelBrand"] = channel_brand.strip()[:24]
    elif not data.get("channelBrand"):
        data["channelBrand"] = "YTBER"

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
        zid = str(z.get("id") or z.get("zoneId") or z.get("locationId") or f"zone_{zi + 1}")
        z["id"] = zid
        z["name"] = str(z.get("name") or z.get("title") or zid)
        zone_ids_seen.add(zid)

        if z.get("palette") is not None:
            z["palette"] = normalize_palette_to_dict(z.get("palette"))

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
                z["backdropLayers"] = (list(z.get("backdropLayers") or []) if isinstance(z.get("backdropLayers"), list) else []) + bl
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
    for ci, c_raw in enumerate(raw_cast):
        if not isinstance(c_raw, dict):
            continue
        c = copy.deepcopy(c_raw)
        cid = str(c.get("id") or c.get("characterId") or c.get("actorId") or f"char_{ci + 1}")
        c["id"] = cid
        c["name"] = str(c.get("name") or cid)
        cast_ids_seen.add(cid)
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

    # Auto-register any actors referenced in scenes/beats that weren't listed in `cast[]`
    for sc in raw_items:
        for st in _extract_scene_staging(sc):
            cid = st["characterId"]
            if cid and cid not in cast_ids_seen:
                cast_ids_seen.add(cid)
                norm_cast.append({"id": cid, "name": cid.replace("_", " ").title()})
                normalized = True

    default_zone_id = norm_zones[0]["id"]
    cast_id_list = [c["id"] for c in norm_cast]

    # 5. Convert & Split Scenes -> Snappy V7 Beats (1.5–2.8s per beat when splitting long scenes!)
    norm_beats: List[Dict[str, Any]] = []
    source_scene_count = len(raw_items)
    split_occurred = False
    global_shot_cursor = 0

    for si, sc in enumerate(raw_items):
        base_id = str(sc.get("beatId") or sc.get("sceneId") or sc.get("shotId") or sc.get("id") or f"beat_{si + 1:02d}")
        zid = str(sc.get("zoneId") or sc.get("locationId") or sc.get("zone") or sc.get("setId") or default_zone_id)
        if zid not in zone_ids_seen:
            zid = default_zone_id

        scene_dur = float(sc.get("durationSec") or sc.get("duration") or 2.4)
        scene_staging = _extract_scene_staging(sc)
        if any(k in sc for k in ("actors", "characters", "characterStates")) and "staging" not in sc:
            normalized = True
        if "audio" in sc or "audioTracks" in sc or "speechSegments" in sc:
            normalized = True

        speech_items, scene_sfx, scene_bgm = _extract_speech_items_and_audio_cues(sc, cast_id_list)
        if not speech_items:
            speech_items = [{"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": str(sc.get("title") or f"Cảnh {si + 1}."), "durationSec": None}]

        # Expand long single speech items (> 3.5s or > 24 words) into snappy 1.5–2.8s sub-beats!
        expanded_sub_speeches: List[Dict[str, Any]] = []
        per_item_est = scene_dur / float(max(1, len(speech_items)))
        for item in speech_items:
            item_dur = float(item.get("durationSec") or per_item_est)
            words_n = len(str(item.get("text") or "").split())
            if item_dur > 3.5 or (using_external_scenes and words_n > 22):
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

        # Ensure any dialogue speaker exists in cast[]
        for sub_sp in expanded_sub_speeches:
            if sub_sp["mode"] == "dialogue" and sub_sp["speakerId"] and sub_sp["speakerId"] not in cast_ids_seen:
                cid = sub_sp["speakerId"]
                cast_ids_seen.add(cid)
                norm_cast.append({"id": cid, "name": cid.replace("_", " ").title()})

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
        raw_expl = sc.get("explainerOverlays") if sc.get("explainerOverlays") is not None else sc.get("explainerOverlay")
        scene_explainers = [x for x in as_list(raw_expl) if isinstance(x, dict)]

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

        # Safely normalize `vfx` (dict OR list[dict] -> dict)
        raw_vfx = sc.get("vfx")
        scene_vfx: Optional[Dict[str, Any]] = None
        if isinstance(raw_vfx, dict):
            scene_vfx = copy.deepcopy(raw_vfx)
        elif isinstance(raw_vfx, list):
            merged_vfx: Dict[str, Any] = {}
            for vi in raw_vfx:
                if isinstance(vi, dict):
                    if vi.get("type") == "vignette" and vi.get("strength") is not None:
                        merged_vfx["vignette"] = float(vi["strength"])
                    else:
                        merged_vfx.update(vi)
            scene_vfx = merged_vfx or None

        for sub_i, sub_sp in enumerate(expanded_sub_speeches):
            beat_id = base_id if len(expanded_sub_speeches) == 1 else f"{base_id}_{sub_i + 1}"
            # Choose shotType: keep native shot on sub_i == 0 if specified, rotate 3D spatial shots on split sub-beats!
            if sub_i == 0 and base_shot:
                chosen_shot = base_shot
                cam_out = copy.deepcopy(base_cam)
                cam_out["shotType"] = chosen_shot
            else:
                if sub_sp["mode"] == "dialogue" and sub_i % 2 == 1:
                    chosen_shot = "character_two_hand_demo"
                else:
                    chosen_shot = _SPATIAL_SHOT_ROTATION[global_shot_cursor % len(_SPATIAL_SHOT_ROTATION)]
                    global_shot_cursor += 1
                cam_out = _apply_camera_for_shot(base_cam, chosen_shot, sub_i)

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

            beat_obj: Dict[str, Any] = {
                "beatId": beat_id,
                "beatIndex": len(norm_beats),
                "title": str(sc.get("title") or f"Beat {len(norm_beats) + 1}"),
                "zoneId": zid,
                "durationSec": sub_sp["durationSec"],
                "speech": speech_clean,
                "camera": cam_out,
                "staging": copy.deepcopy(scene_staging),
                "crowdGroups": [g for g in as_list(sc.get("crowdGroups")) if isinstance(g, dict)],
                "groupReaction": sc.get("groupReaction") or "none",
                "activeModifiers": [str(x) for x in as_list(sc.get("activeModifiers")) if x],
                "modifierOverrides": [m for m in as_list(sc.get("modifierOverrides")) if isinstance(m, dict)],
                "propOverrides": [p for p in as_list(sc.get("propOverrides")) if isinstance(p, dict)],
                "topPillLabel": sc.get("topPillLabel") if sub_i == 0 else None,
                "highlightWords": list(scene_hl_words) if sub_i == 0 else [],
                "explainerOverlays": copy.deepcopy(scene_explainers) if sub_i == 0 else [],
                "moodPreset": sc.get("moodPreset"),
                "vfx": copy.deepcopy(scene_vfx),
                "actionOverlays": [ov for ov in as_list(sc.get("actionOverlays")) if ov is not None] if sub_i == 0 else [],
                "customParticles": [p for p in as_list(sc.get("customParticles")) if isinstance(p, dict)],
                "sfx": copy.deepcopy(scene_sfx) if sub_i == 0 else [],
                "bgmMood": str(scene_bgm or sc.get("bgmMood") or "explainer_bright"),
                "energy": sc.get("energy") or "normal",
                "transitionType": str(sc.get("transitionType") or "none") if sub_i == len(expanded_sub_speeches) - 1 else "none",
                "captions": copy.deepcopy(scene_captions) if len(expanded_sub_speeches) == 1 else [],
                "rmsEnvelope": list(sc.get("rmsEnvelope") or []) if (len(expanded_sub_speeches) == 1 and isinstance(sc.get("rmsEnvelope"), list)) else [],
            }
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
    if enforce_shot_balance and (using_external_scenes or split_occurred or normalized):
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


async def ai_auto_adapt_to_v7_with_gemini(
    raw_json: Dict[str, Any],
    error_summary: str,
    channel_brand: str = "YTBER",
    timeout_sec: float = 28.0,
) -> Optional[Dict[str, Any]]:
    """
    Fallback AI Auto-Adapt: when deterministic normalization still fails Pydantic validation
    AND `GEMINI_API_KEY` is available, asks Gemini to repair the JSON strictly against
    `StoryboardV7.model_json_schema()`.
    """
    gemini_key = _resolve_gemini_api_key()
    if not gemini_key:
        return None

    schema_json = json.dumps(StoryboardV7.model_json_schema(), ensure_ascii=False)
    input_snippet = json.dumps(raw_json, ensure_ascii=False)[:22000]

    prompt = (
        "Bạn là bộ chuyển đổi JSON tự động cho Engine V7 (`v7_3d_hybrid`).\n"
        "Hãy chuyển đổi/sửa JSON đầu vào bên dưới về đúng 100% JSON Schema `StoryboardV7`.\n"
        "BẮT BUỘC:\n"
        "- Trả về DUY NHẤT 1 JSON object hợp lệ (không giải thích, không markdown).\n"
        "- `version`: \"7.0\", `engine`: \"v7_3d_hybrid\", `channelBrand`: \"" + channel_brand + "\".\n"
        "- Phải có `world.zones[]` (mỗi zone có `topology` object hợp lệ) và `beats[]` (nhịp 1.5–2.8s/beat, tối thiểu 60% góc máy 3D Spatial/Mechanism, không lặp >2 beat liên tiếp cùng `shotType`).\n"
        "- Khóa lip-sync: mọi beat `narrator` bắt buộc `speakerId: null, lipSyncTargetId: null`.\n\n"
        f"LỖI VALIDATION CẦN SỬA:\n{error_summary}\n\n"
        f"JSON SCHEMA StoryboardV7:\n{schema_json}\n\n"
        f"JSON ĐẦU VÀO CẦN CHUYỂN ĐỔI:\n{input_snippet}"
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}"
    try:
        async with httpx.AsyncClient(timeout=timeout_sec) as client:
            resp = await client.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.15},
                },
            )
            if resp.status_code != 200:
                logger.warning("Gemini V7 Auto-Adapt returned HTTP %s", resp.status_code)
                return None
            payload = resp.json()
            text = payload["candidates"][0]["content"]["parts"][0]["text"]
            adapted = json.loads(text)
            if isinstance(adapted, dict):
                return adapted
    except Exception as exc:
        logger.warning("Gemini V7 Auto-Adapt fallback failed cleanly: %s", exc)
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
        "genre": "explainer_science",
        "pacingMode": "fast_viral",
        "bgmPack": "auto_story",
        "channelBrand": channel_brand,
        "lockedNarratorVoice": "vi-VN-NamMinhNeural",
        "fps": 30,
        "width": 1080,
        "height": 1920,
        "world": {
            "zones": [
                {
                    "id": "zone_1",
                    "name": "Tên khu vực 3D",
                    "topology": {
                        "type": "enclosed_box",
                        "dimensions": [16.0, 8.5, 18.0],
                        "ceilingStyle": "truss_beams",
                        "openings": [
                            {"wall": "back", "shape": "rect", "position": [0.0, 4.2], "size": [4.0, 2.2], "mullions": 3}
                        ],
                        "floorSurface": {"pattern": "concrete_stripes", "baseColor": "#5B7B8C", "accentColor": "#FACC15"},
                        "wallSurface": {"pattern": "metal_panels", "baseColor": "#234876", "accentColor": "#1E3A5F"},
                    },
                    "atmosphere": {
                        "skyTop": "#0284C7",
                        "skyHorizon": "#BAE6FD",
                        "fogDensity": 0.005,
                        "ambientParticles": "dust",
                        "particleOpacity": 0.16,
                    },
                    "objects3D": [
                        {
                            "id": "obj_main",
                            "label": "Vật thể 3D trung tâm",
                            "position": [0.0, 1.2, -1.5],
                            "diegeticBrandSlot": "A-01",
                            "parts": [
                                {"shape": "rounded_box", "position": [0.0, 0.5, 0.0], "scale": [2.4, 1.2, 1.2], "color": "#F8FAFC"},
                                {"shape": "truss_beam", "position": [0.0, -0.5, 0.0], "scale": [0.35, 1.2, 0.35], "color": "#F59E0B"},
                            ],
                        }
                    ],
                    "modifiers": [
                        {
                            "id": "mod_led",
                            "kind": "diegetic_screen",
                            "targetObjectId": "obj_main",
                            "screenTitle": "CHỈ SỐ",
                            "fromValue": 0,
                            "toValue": 100,
                            "unit": "%",
                            "maxGauge": 100,
                            "beaconAlarm": True,
                            "mode": "gauge",
                        }
                    ],
                }
            ]
        },
        "cast": [
            {
                "id": "char_1",
                "name": "Nhân vật chính",
                "gender": "male",
                "headgear": "hard_hat",
                "outfitStyle": "worker_vest",
                "primaryColor": "#1D4ED8",
                "secondaryColor": "#F8FAFC",
                "accentColor": "#FACC15",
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
                    "text": "Câu mở màn ngắn gọn 10–15 chữ giới thiệu bối cảnh 3D.",
                },
                "camera": {
                    "shotType": "crane_wide_3d",
                    "fromPos": [-4.5, 4.8, 10.5],
                    "toPos": [-2.0, 4.0, 8.8],
                    "fromTarget": [0.0, 1.8, -1.5],
                    "toTarget": [0.0, 1.8, -1.5],
                    "fov": 44.0,
                },
                "staging": [{"characterId": "char_1", "position": [1.8, 0.0, 2.0], "expression": "calm_smile"}],
                "activeModifiers": [],
                "sfx": [{"kind": "wind_whoosh_soft", "atNorm": 0.1}],
                "bgmMood": "explainer_bright",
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
                    "text": "Nhìn màn hình chỉ số nhảy vọt ngay trước mắt kìa!",
                },
                "camera": {
                    "shotType": "diegetic_screen_push",
                    "fromPos": [1.8, 2.4, 6.2],
                    "toPos": [2.2, 2.3, 5.2],
                    "fromTarget": [0.0, 2.0, -1.5],
                    "toTarget": [0.0, 2.0, -1.5],
                    "fov": 40.0,
                },
                "staging": [{"characterId": "char_1", "position": [1.8, 0.0, 2.0], "expression": "wide_shock", "gazeTarget": "prop"}],
                "activeModifiers": ["mod_led"],
                "topPillLabel": "100% TẢI",
                "transitionType": "iris_wipe",
                "sfx": [{"kind": "digital_tick_rise", "atNorm": 0.15}],
                "bgmMood": "tension_build",
            },
        ],
    }

    script_block = (topic_hint or "").strip() or "(Dán kịch bản / ý tưởng tiếng Việt của bạn vào đây)"
    prompt_text = f"""Bạn là Đạo Diễn Phim Hoạt Hình 3D Cel-Shaded cho **Engine V7 (`v7_3d_hybrid`, 1080×1920 @ 30fps)**.
Hãy chuyển kịch bản dưới đây thành **DUY NHẤT 1 JSON object hợp lệ** khớp 100% schema `StoryboardV7` (KHÔNG viết thêm lời giải thích ngoài JSON).

## 1. QUY TẮC CỐT LÕI (BẮT BUỘC ĐỂ QUA KIỂM ĐỊNH V7)
- **Dùng đúng tên trường gốc:** `world.zones[]`, `cast[]`, `beats[]` (KHÔNG dùng `scenes`, `actors`, `audio.tracks`, `schemaVersion`).
- **Nhịp dựng Visual Beats:** Chia thành **16–28 `beats[]` ngắn**, mỗi beat dài **`1.5s – 2.8s`** khớp đúng từng mệnh đề lời kể/thoại.
- **Luật Đa dạng Góc máy 3D (CHỐNG ZOOM MẶT NGƯỜI):**
  - Tối thiểu **60% số beat** PHẢI dùng góc máy 3D/cơ chế/minh họa (`crane_wide_3d`, `macro_detail_3d`, `diegetic_screen_push`, `explainer_diagram_3d`, `scale_compare_3d`, `metaphor_aerial_3d`, `character_two_hand_demo`, `split_screen_vs`).
  - Tối đa **40% số beat** dùng `character_reaction`, và **KHÔNG lặp quá 2 beat liên tiếp** cùng một `shotType`.
- **Khóa Lip-Sync Tuyệt Đối:**
  - Beat dẫn chuyện (`mode: "narrator"`): BẮT BUỘC `"speakerId": null, "lipSyncTargetId": null` (khóa miệng 100% nhân vật).
  - Beat lời thoại (`mode: "dialogue"`): BẮT BUỘC ghi đúng `"speakerId": "<id>"` và `"lipSyncTargetId": "<id>"`. Nhân vật nữ ghi `"gender": "female", "voiceId": "vi-VN-HoaiMyNeural"`.
- **Beat cuối cùng** đặt `"transitionType": "iris_wipe"`.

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

## 3. CẤU TRÚC JSON MẪU CHUẨN V7 (RÚT TRỰC TIẾP TỪ `StoryboardV7`)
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
