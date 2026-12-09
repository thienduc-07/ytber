"""
Phase B: AI Story Art-Director (`story_art_director.py`)

Reads ANY Vietnamese script and invents:
1. A unique `cast` array of parametric `CharacterDNASpec` objects tailored to the script's
   era, roles, and characters (never recycled generic templates).
2. A cohesive `stylePalette` and `worldSpec` matching the genre, era, and mood.
3. An 8–15 scene `Story25DManifest` (55–70s target) with distinct 3D camera moves,
   9 snappy character poses triggered 2 frames BEFORE key spoken words, dynamic
   Vietnamese 3D prop headlines, and motivated SFX cues.

Supports configurable LLM generation via `GEMINI_API_KEY`, `OPENAI_API_KEY`, or
local `OLLAMA_URL` (from `.env` or per-request config), with a rich entity-, era-,
and genre-aware local Story Art-Director fallback when no API key is configured.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

import httpx
from pydantic import BaseModel, Field

from backend.core.config import settings
from backend.providers.audio_mastering import vietnamese_word_to_visemes
from backend.providers.sfx_library import (
    ALL_VALID_SFX_ASSETS,
    AMBIENCE_BEDS,
    LEGACY_SFX_ALIASES,
    MUSIC_MOODS,
    infer_ambience_bed_for_scene,
    infer_vietnamese_foley_cues,
)

logger = logging.getLogger(__name__)

VALID_BODY_BUILDS = ("slim", "average", "stocky", "tall")
VALID_HAIR_STYLES = ("short", "long", "bun", "bald", "messy", "braid")
VALID_FACIAL_HAIR = ("none", "mustache", "beard", "stubble")
VALID_HEADGEARS = (
    "none",
    "pith_helmet",
    "bowler_hat",
    "crown_turban",
    "astronaut_visor",
    "hood",
    "cap",
    "glasses",
)
VALID_OUTFITS = (
    "modern_suit",
    "historical_tunic",
    "lab_coat",
    "casual_street",
    "armor_uniform",
    "worker_vest",
)
VALID_HELD_PROPS = (
    "none",
    "scroll",
    "blueprint",
    "tablet",
    "lantern",
    "sword_hilt",
    "newspaper",
    "flask",
    "briefcase",
    "bolt",
)
VALID_POSES = (
    "neutral",
    "explaining",
    "pointing",
    "shocked_sweat",
    "furious_purple_steam",
    "smug",
    "worried",
    "thinking",
    "celebrating",
    "terrified_pale",
)
VALID_ENTITY_TYPES = ("human", "shadow_entity", "ghost_apparition")
VALID_PACING_MODES = ("fast_viral", "slow_dread", "balanced")
VALID_TERRAINS = (
    "cobblestone_street",
    "wooden_hall",
    "canyon_earth",
    "marble_palace",
    "sci_fi_deck",
    "grass_hill",
    "water_dock",
)
VALID_BACKDROPS = (
    "historical_pavilion",
    "city_buildings",
    "canyon_cliffs",
    "laboratory_shelves",
    "dark_forest",
    "corporate_interior",
    "cosmic_horizon",
)
VALID_PALETTES = (
    "historical_warm",
    "mystery_noir",
    "science_vibrant",
    "horror_eerie",
    "drama_golden",
)
VALID_CAMERA_MOVES = (
    "glide_past_foreground",
    "orbit",
    "depth_reveal",
    "dolly_in",
    "crane_down",
)
VALID_PROP_KINDS = (
    "newspaper",
    "scroll",
    "blueprint",
    "warning_sign",
    "document",
    "chest",
    "glowing_artifact",
)
VALID_SFX = tuple(sorted(set(ALL_VALID_SFX_ASSETS) | set(LEGACY_SFX_ALIASES.keys())))
VALID_AMBIENCE_BEDS = AMBIENCE_BEDS
VALID_MUSIC_MOODS = MUSIC_MOODS
VALID_SHOT_TYPES = ("establishing_wide", "action_sequence", "macro_insert", "character_beat")
VALID_CONTINUITY = ("fresh", "continue_from_prev")
VALID_ACTION_PREFABS = (
    "steam_train",
    "buckling_rail_track",
    "wooden_door_frame",
    "sailing_ship",
    "retro_car",
    "rocket_craft",
    "animated_clock_dial",
    "custom_svg_actor",
)
VALID_PHYSICAL_EVENTS = (
    "none",
    "derail_tilt",
    "buckle_bend",
    "hinge_open",
    "impact_jolt",
    "float_glide",
    "fall_drop",
    "scale_pop",
)
VALID_SPEED_CURVES = ("linear", "ease_in", "ease_out", "ease_in_out")
VALID_PARTICLE_KINDS = (
    "smoke_puffs",
    "sparks_burst",
    "fire_embers",
    "dust_kickup",
    "rain_streaks",
    "ghost_wisps",
)
VALID_CUSTOM_SHAPES = ("box", "cylinder", "cone", "sphere", "arch", "plane")
VALID_CUSTOM_MATERIALS = (
    "wood",
    "stone",
    "metal",
    "brick",
    "plaster",
    "water",
    "ice",
    "foliage",
    "organic",
    "glow",
)
VALID_SCENERY_DEPTHS = ("foreground", "midground", "background")
VALID_SPEECH_KINDS = ("narrator", "dialogue")
VALID_GAZE_TARGETS = ("camera", "left", "right", "prop", "down")
MAX_CUSTOM_3D_BLOCKS = 30
MAX_SVG_SCENERY_LAYERS = 3


def _match_speaker_character_id(
    hint_text: str,
    cast: List[Dict[str, Any]],
    featured_id: Optional[str],
    secondary_id: Optional[str],
) -> Optional[str]:
    """Matches a Vietnamese speaker intro or label (e.g. 'Bà Lão thì thầm:', 'Minh:') to a cast character ID."""
    if not cast:
        return featured_id
    low = (hint_text or "").strip().lower()
    if low:
        # Direct full-name or significant token match against cast names (prefer longest/exact match)
        best_id: Optional[str] = None
        best_score = 0
        for c in cast:
            cid = str(c.get("id") or "")
            cname = str(c.get("name") or "").strip().lower()
            if not cid or not cname:
                continue
            if cname in low:
                score = len(cname) + 20
                if score > best_score:
                    best_score = score
                    best_id = cid
                continue
            # Check meaningful individual tokens (>= 2 chars, e.g. 'minh', 'lão', 'lan', 'hùng')
            tokens = [t for t in re.findall(r"[a-zà-ỹđ]+", cname) if len(t) >= 2]
            for tok in tokens:
                if tok in ("người", "nhà", "đêm", "trẻ", "trưởng"):
                    continue
                if re.search(rf"(?<!\w){re.escape(tok)}(?!\w)", low):
                    score = len(tok) + 5
                    if score > best_score:
                        best_score = score
                        best_id = cid
        if best_id:
            return best_id

        # Role / gender / archetype heuristics for Vietnamese storytelling
        if any(kw in low for kw in ("bà lão", "cụ bà", "bà cụ", "cụ già", "ông lão", "tiểu thư", "cô gái", "ma nữ")):
            for c in cast:
                cn = str(c.get("name") or "").lower()
                if any(k in cn for k in ("bà", "cụ", "lão", "nữ", "tiểu thư", "mentor")) or c.get("role") in ("mentor", "apparition"):
                    return str(c["id"])
            if secondary_id:
                return secondary_id
        if any(kw in low for kw in ("bóng đen", "ác quỷ", "con ma", "hắn", "gã", "chủ tịch", "quản đốc")):
            for c in cast:
                if c.get("role") == "antagonist" or c.get("entityType") in ("shadow_entity", "ghost_apparition"):
                    return str(c["id"])
            if secondary_id:
                return secondary_id
        if any(kw in low for kw in ("cậu", "anh", "cô ấy", "hỏi", "đáp", "run rẩy", "thét lên")):
            if featured_id:
                return featured_id

    return featured_id or str(cast[0]["id"])


def parse_vietnamese_speech_segments(
    narration_text: str,
    cast: List[Dict[str, Any]],
    featured_id: Optional[str] = None,
    secondary_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Parses any Vietnamese scene line into ordered `narrator` vs `dialogue` segments.
    Supports:
      - Quoted dialogue: `"..."`, `“...”`, `«...»`
      - Direct speaker prefix: `Bà Lão: "Đừng nhìn sau tấm ảnh!"` or `Minh: "..."`
      - Pure third-person narration (returns single `kind: "narrator"`, `speakerCharacterId: None`).
    """
    raw = (narration_text or "").strip()
    if not raw:
        return []

    # Pattern matches quoted dialogue spans `"..."`, `“...”`, `«...»`
    quote_pat = re.compile(r'(?:"([^"]+)"|“([^”]+)”|«([^»]+)»)')
    matches = list(quote_pat.finditer(raw))
    if not matches:
        # Check `SpeakerName: Spoken line` without quotes (only when prefix looks like a character name, <= 24 chars)
        colon_m = re.match(r"^([A-ZĐÀ-Ỹ][^\n:]{1,24}):\s*(.+)$", raw)
        if colon_m:
            prefix, spoken = colon_m.group(1).strip(), colon_m.group(2).strip()
            matched_id = _match_speaker_character_id(prefix, cast, None, None)
            if matched_id:
                return [
                    {
                        "kind": "dialogue",
                        "speakerCharacterId": matched_id,
                        "text": spoken,
                    }
                ]
        return [
            {
                "kind": "narrator",
                "speakerCharacterId": None,
                "text": raw,
            }
        ]

    segments: List[Dict[str, Any]] = []
    pos = 0
    for m in matches:
        before = raw[pos : m.start()].strip()
        quote_body = (m.group(1) or m.group(2) or m.group(3) or "").strip()

        # Check if `before` ends with a bare speaker label like `Bà Lão:` (<= 3 words, NO narrative speech verbs!)
        bare_label_m = re.match(r"^([A-ZĐÀ-Ỹ][^\n:]{1,24}):\s*$", before)
        _speech_verbs = (
            "thì thầm", "nói", "hỏi", "đáp", "gào", "quát", "hét", "kêu",
            "lẩm bẩm", "nhắc", "bảo", "trả lời", "run", "thở", "khẽ", "cười",
        )
        is_bare_label = bool(
            bare_label_m
            and len(bare_label_m.group(1).split()) <= 3
            and not any(v in bare_label_m.group(1).lower() for v in _speech_verbs)
        )
        if is_bare_label and bare_label_m:
            speaker_hint = bare_label_m.group(1).strip()
        else:
            speaker_hint = before
            if before:
                # Strip trailing colon before quote for cleaner narrator TTS
                clean_narr = re.sub(r"[:\-\s]+$", "", before).strip()
                if clean_narr:
                    if not re.search(r"[.!?…]$", clean_narr):
                        clean_narr += "."
                    segments.append(
                        {
                            "kind": "narrator",
                            "speakerCharacterId": None,
                            "text": clean_narr,
                        }
                    )

        if quote_body:
            # Also peek slightly after the quote for post-quote attribution (e.g. `"...!" — Bà Lão gào lên.`)
            after_peek = raw[m.end() : m.end() + 48]
            speaker_id = _match_speaker_character_id(
                f"{speaker_hint} {after_peek}", cast, featured_id, secondary_id
            )
            segments.append(
                {
                    "kind": "dialogue",
                    "speakerCharacterId": speaker_id,
                    "text": quote_body,
                }
            )
        pos = m.end()

    tail = raw[pos:].strip()
    # Strip leading em-dash attribution separator if present
    tail = re.sub(r"^[—–\-,\s]+", "", tail).strip()
    if tail:
        segments.append(
            {
                "kind": "narrator",
                "speakerCharacterId": None,
                "text": tail,
            }
        )

    return segments or [{"kind": "narrator", "speakerCharacterId": None, "text": raw}]


def sanitize_speech_segments(
    raw_segments: Any,
    narration_text: str,
    cast: List[Dict[str, Any]],
    featured_id: Optional[str] = None,
    secondary_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Validates explicit `speechSegments` from LLM / Free AI Bridge JSON, or automatically
    parses legacy `narrationText` into strict `narrator` vs `dialogue` segments.
    """
    cast_ids = {str(c.get("id") or "") for c in cast}
    cleaned: List[Dict[str, Any]] = []
    if isinstance(raw_segments, list) and len(raw_segments) > 0:
        for seg in raw_segments[:8]:
            if not isinstance(seg, dict):
                continue
            txt = str(seg.get("text") or "").strip()
            if not txt:
                continue
            kind = _clamp_choice(seg.get("kind"), VALID_SPEECH_KINDS, "narrator")
            spk_raw = seg.get("speakerCharacterId")
            if kind == "narrator":
                spk_id: Optional[str] = None
            else:
                spk_str = str(spk_raw).strip() if spk_raw else ""
                if spk_str in cast_ids:
                    spk_id = spk_str
                else:
                    spk_id = _match_speaker_character_id(spk_str or txt, cast, featured_id, secondary_id)
            item: Dict[str, Any] = {
                "kind": kind,
                "speakerCharacterId": spk_id,
                "text": txt,
            }
            if seg.get("voicePitchShift") is not None:
                try:
                    item["voicePitchShift"] = round(max(-8.0, min(8.0, float(seg["voicePitchShift"]))), 2)
                except (TypeError, ValueError):
                    pass
            if seg.get("startSec") is not None:
                try:
                    item["startSec"] = round(max(0.0, float(seg["startSec"])), 3)
                except (TypeError, ValueError):
                    pass
            if seg.get("endSec") is not None:
                try:
                    item["endSec"] = round(max(0.0, float(seg["endSec"])), 3)
                except (TypeError, ValueError):
                    pass
            cleaned.append(item)

    if cleaned:
        return cleaned
    return parse_vietnamese_speech_segments(narration_text, cast, featured_id, secondary_id)


def _clamp_vec3(raw: Any, default: List[float], lo: float = -24.0, hi: float = 24.0) -> List[float]:
    if isinstance(raw, (list, tuple)) and len(raw) >= 3:
        out: List[float] = []
        for i in range(3):
            try:
                v = float(raw[i])
                out.append(round(max(lo, min(hi, v)), 3))
            except (TypeError, ValueError):
                out.append(default[i])
        return out
    return list(default)


def sanitize_custom_3d_blocks(raw_blocks: Any, warnings: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Strictly validates declarative `custom3DBlocks` (enum shapes/materials only, max 30 per scene)."""
    if not isinstance(raw_blocks, list):
        return []
    if len(raw_blocks) > MAX_CUSTOM_3D_BLOCKS and warnings is not None:
        warnings.append(f"`custom3DBlocks` vượt quá {MAX_CUSTOM_3D_BLOCKS} khối — đã giới hạn tối đa {MAX_CUSTOM_3D_BLOCKS} khối.")
    out: List[Dict[str, Any]] = []
    for blk in raw_blocks[:MAX_CUSTOM_3D_BLOCKS]:
        if not isinstance(blk, dict):
            continue
        shape = _clamp_choice(blk.get("shape"), VALID_CUSTOM_SHAPES, "box")
        mat = _clamp_choice(blk.get("material"), VALID_CUSTOM_MATERIALS, "stone")
        item: Dict[str, Any] = {
            "shape": shape,
            "position": _clamp_vec3(blk.get("position"), [0.0, 1.0, -4.0], -24.0, 24.0),
            "scale": _clamp_vec3(blk.get("scale"), [1.0, 1.0, 1.0], 0.05, 18.0),
            "color": _valid_hex(blk.get("color"), "#A67858"),
            "material": mat,
            "castShadow": bool(blk.get("castShadow", True)),
        }
        if blk.get("rotation") is not None:
            item["rotation"] = _clamp_vec3(blk.get("rotation"), [0.0, 0.0, 0.0], -6.283, 6.283)
        out.append(item)
    return out


def sanitize_custom_svg_scenery_layers(raw_layers: Any, warnings: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Validates & sanitizes up to 3 `customSvgSceneryLayers` (`foreground` | `midground` | `background`)."""
    if not isinstance(raw_layers, list):
        return []
    out: List[Dict[str, Any]] = []
    for layer in raw_layers[:MAX_SVG_SCENERY_LAYERS]:
        if not isinstance(layer, dict):
            continue
        safe_svg = sanitize_custom_svg(layer.get("svg"))
        if not safe_svg:
            if warnings is not None:
                warnings.append("Một lớp `customSvgSceneryLayers` bị loại bỏ do SVG không hợp lệ.")
            continue
        depth = _clamp_choice(layer.get("depth"), VALID_SCENERY_DEPTHS, "midground")
        out.append(
            {
                "depth": depth,
                "svg": safe_svg,
                "yOffset": round(max(-4.0, min(6.0, float(layer.get("yOffset") or 0.0))), 3),
                "scale": round(max(0.3, min(2.4, float(layer.get("scale") or 1.0))), 3),
            }
        )
    return out


def sanitize_action_actors(raw_actors: Any, warnings: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Validates Phase C `actionActors` (3D prefabs & animated custom SVG cutouts)."""
    if not isinstance(raw_actors, list):
        return []
    out: List[Dict[str, Any]] = []
    for idx, act in enumerate(raw_actors[:8]):
        if not isinstance(act, dict):
            continue
        prefab = _clamp_choice(act.get("prefab"), VALID_ACTION_PREFABS, "steam_train")
        ev_type = _clamp_choice(act.get("eventType"), VALID_PHYSICAL_EVENTS, "none")
        speed_curve = _clamp_choice(act.get("speedCurve"), VALID_SPEED_CURVES, "linear")
        start_pos = _clamp_vec3(act.get("startPos"), [0.0, 0.0, -4.0], -30.0, 30.0)
        end_pos = _clamp_vec3(act.get("endPos"), start_pos, -30.0, 30.0)
        safe_svg = sanitize_custom_svg(act.get("customSvg")) if act.get("customSvg") else None
        if act.get("customSvg") and not safe_svg and warnings is not None:
            warnings.append(f"Actor `{act.get('id', idx)}`: `customSvg` bị loại bỏ do không hợp lệ.")
        item: Dict[str, Any] = {
            "id": str(act.get("id") or f"actor_{idx + 1}")[:32],
            "prefab": prefab,
            "startPos": start_pos,
            "endPos": end_pos,
            "scale": round(max(0.2, min(4.0, float(act.get("scale") or 1.0))), 3),
            "speedCurve": speed_curve,
            "bobAmplitude": round(max(0.0, min(0.8, float(act.get("bobAmplitude") or 0.0))), 3),
            "eventType": ev_type,
            "eventAt": round(max(0.0, min(1.0, float(act.get("eventAt") if act.get("eventAt") is not None else 0.5))), 3),
            "shakeIntensity": round(max(0.0, min(0.45, float(act.get("shakeIntensity") or 0.0))), 3),
            "shakeDecay": round(max(1.0, min(16.0, float(act.get("shakeDecay") or 4.8))), 3),
            "initialEventProgress": round(max(0.0, min(1.0, float(act.get("initialEventProgress") or 0.0))), 3),
        }
        if act.get("rotationY") is not None:
            item["rotationY"] = round(max(-6.283, min(6.283, float(act["rotationY"]))), 3)
        if act.get("colorTint"):
            item["colorTint"] = _valid_hex(act.get("colorTint"), "#A67858")
        if safe_svg:
            item["customSvg"] = safe_svg
        out.append(item)
    return out


def sanitize_particles(raw_particles: Any) -> List[Dict[str, Any]]:
    """Validates Phase C deterministic pooled `particles` emitters."""
    if not isinstance(raw_particles, list):
        return []
    out: List[Dict[str, Any]] = []
    for idx, p in enumerate(raw_particles[:6]):
        if not isinstance(p, dict):
            continue
        kind = _clamp_choice(p.get("kind"), VALID_PARTICLE_KINDS, "smoke_puffs")
        item: Dict[str, Any] = {
            "kind": kind,
            "triggerAt": round(max(0.0, min(1.0, float(p.get("triggerAt") or 0.0))), 3),
            "durationNorm": round(max(0.08, min(1.0, float(p.get("durationNorm") or 1.0))), 3),
            "intensity": round(max(0.3, min(2.2, float(p.get("intensity") or 1.0))), 3),
            "seed": int(p.get("seed") or (4201 + idx * 131)),
        }
        if p.get("position") is not None:
            item["position"] = _clamp_vec3(p.get("position"), [0.0, 1.0, 0.0], -20.0, 20.0)
        if p.get("attachToActorId"):
            item["attachToActorId"] = str(p.get("attachToActorId"))[:32]
        if p.get("attachOffset") is not None:
            item["attachOffset"] = _clamp_vec3(p.get("attachOffset"), [0.0, 0.0, 0.0], -5.0, 5.0)
        if p.get("colorHex"):
            item["colorHex"] = _valid_hex(p.get("colorHex"), "#FFD884")
        out.append(item)
    return out


def sanitize_sfx_cues(raw_cues: Any, fallback_legacy_cue: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """
    Validates Phase D1 multi-SFX per-scene word-synced `sfxCues` array
    (backward compatible with legacy single `sfxCue`).
    """
    items: List[Dict[str, Any]] = []
    src = raw_cues if isinstance(raw_cues, list) else []
    if not src and isinstance(fallback_legacy_cue, dict) and fallback_legacy_cue.get("type"):
        src = [fallback_legacy_cue]

    for c in src[:6]:
        if not isinstance(c, dict):
            continue
        raw_t = str(c.get("type") or "").strip().lower()
        if not raw_t:
            continue
        sfx_t = _clamp_choice(raw_t, VALID_SFX, "whoosh_soft_air")
        entry: Dict[str, Any] = {
            "type": sfx_t,
            "volume": round(max(0.08, min(1.3, float(c.get("volume") if c.get("volume") is not None else 0.6))), 2),
            "pan": round(max(-1.0, min(1.0, float(c.get("pan") if c.get("pan") is not None else 0.0))), 2),
        }
        if c.get("triggerWord"):
            entry["triggerWord"] = str(c["triggerWord"]).strip()[:48]
        if c.get("offsetSec") is not None:
            entry["offsetSec"] = round(max(-0.5, min(15.0, float(c["offsetSec"]))), 3)
        if c.get("silenceDropBeforeSec") is not None:
            sd = float(c["silenceDropBeforeSec"])
            if sd > 0.05:
                entry["silenceDropBeforeSec"] = round(max(0.2, min(1.2, sd)), 3)
        items.append(entry)
    return items


def _infer_phase_c_shot_and_action(
    text: str,
    idx: int,
    total_scenes: int,
    domain: str,
    prev_shot_type: Optional[str],
    prev_action_actors: List[Dict[str, Any]],
) -> Tuple[str, str, List[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
    """
    Infers cinematic `shotType`, `continuity`, `actionActors`, `particles`, and optional SFX override
    so local Story Art-Director actively mixes establishing_wide, macro_insert, action_sequence,
    and character_beat shots instead of keeping talking characters on screen constantly!
    """
    low = text.lower()
    actors: List[Dict[str, Any]] = []
    particles: List[Dict[str, Any]] = []
    sfx_override: Optional[str] = None
    continuity = "fresh"

    # Scene 0 opening vista when narration describes a setting/time/location
    if idx == 0 and any(w in low for w in ["năm ", "giữa", "bờ sông", "đêm khuya", "ngôi nhà", "hẻm núi", "đường ray", "phòng họp", "vũ trụ"]):
        shot_type = "establishing_wide"
        if any(w in low for w in ["mưa", "bão"]):
            particles.append({"kind": "rain_streaks", "position": [0.0, 0.0, 0.0], "intensity": 1.1, "seed": 5101})
        elif domain == "horror_folklore":
            particles.append({"kind": "ghost_wisps", "position": [0.0, 0.5, -2.0], "intensity": 0.9, "seed": 5102})
        return shot_type, continuity, actors, particles, sfx_override

    # Train / railroad buckling & derailment keywords
    if any(w in low for w in ["đường ray", "khe hở", "nở ra", "uốn cong", "vặn xoắn"]):
        if any(w in low for w in ["trật bánh", "lật", "lao ra", "đâm"]):
            shot_type = "action_sequence"
            if any(a.get("prefab") == "steam_train" for a in prev_action_actors):
                continuity = "continue_from_prev"
            actors = [
                {
                    "id": "track_1",
                    "prefab": "buckling_rail_track",
                    "startPos": [0.0, 0.0, 0.0],
                    "endPos": [0.0, 0.0, 0.0],
                    "eventType": "buckle_bend",
                    "eventAt": 0.12,
                    "initialEventProgress": 0.4,
                },
                {
                    "id": "train_1",
                    "prefab": "steam_train",
                    "startPos": [0.0, 0.0, -5.0],
                    "endPos": [0.0, 0.0, 3.6],
                    "eventType": "derail_tilt",
                    "eventAt": 0.42,
                    "shakeIntensity": 0.22,
                    "shakeDecay": 4.2,
                },
            ]
            particles = [
                {"kind": "sparks_burst", "attachToActorId": "track_1", "triggerAt": 0.42, "intensity": 1.5, "seed": 701},
                {"kind": "dust_kickup", "attachToActorId": "train_1", "attachOffset": [0.4, -2.1, -0.5], "triggerAt": 0.44, "intensity": 1.4, "seed": 702},
            ]
            sfx_override = "derail_crash"
            return shot_type, continuity, actors, particles, sfx_override
        shot_type = "macro_insert"
        actors = [
            {
                "id": "track_1",
                "prefab": "buckling_rail_track",
                "startPos": [0.0, 0.0, 0.0],
                "endPos": [0.0, 0.0, 0.0],
                "eventType": "buckle_bend",
                "eventAt": 0.05,
                "initialEventProgress": 0.0,
            }
        ]
        sfx_override = "metal_groan"
        return shot_type, continuity, actors, particles, sfx_override

    if any(w in low for w in ["đoàn tàu", "tàu hỏa", "đầu máy"]):
        shot_type = "action_sequence"
        actors = [
            {
                "id": "train_1",
                "prefab": "steam_train",
                "startPos": [0.0, 0.0, -10.5],
                "endPos": [0.0, 0.0, -2.5],
                "eventType": "none",
                "eventAt": 0.5,
            }
        ]
        particles = [
            {"kind": "smoke_puffs", "attachToActorId": "train_1", "triggerAt": 0.0, "intensity": 1.25, "seed": 703}
        ]
        sfx_override = "train_chug"
        return shot_type, continuity, actors, particles, sfx_override

    if any(w in low for w in ["tên lửa", "động cơ đẩy", "phóng lên", "con tàu vũ trụ"]):
        shot_type = "action_sequence"
        actors = [
            {
                "id": "rocket_1",
                "prefab": "rocket_craft",
                "startPos": [0.0, 0.2, -3.5],
                "endPos": [0.0, 4.6, -3.5],
                "speedCurve": "ease_in",
                "eventType": "scale_pop",
                "eventAt": 0.2,
                "shakeIntensity": 0.12,
            }
        ]
        particles = [
            {"kind": "fire_embers", "attachToActorId": "rocket_1", "triggerAt": 0.0, "intensity": 1.3, "seed": 704},
            {"kind": "smoke_puffs", "attachToActorId": "rocket_1", "triggerAt": 0.0, "intensity": 1.2, "seed": 705},
        ]
        return shot_type, continuity, actors, particles, sfx_override

    if any(w in low for w in ["chiến thuyền", "con tàu", "vượt sông", "ra khơi"]):
        shot_type = "action_sequence"
        actors = [
            {
                "id": "ship_1",
                "prefab": "sailing_ship",
                "startPos": [-2.2, 0.0, -6.5],
                "endPos": [1.8, 0.0, 0.5],
                "eventType": "float_glide",
                "bobAmplitude": 0.08,
            }
        ]
        return shot_type, continuity, actors, particles, sfx_override

    if any(w in low for w in ["cánh cửa", "mở cửa", "cửa gỗ"]):
        shot_type = "macro_insert"
        actors = [
            {
                "id": "door_1",
                "prefab": "wooden_door_frame",
                "startPos": [0.0, 0.0, -1.6],
                "endPos": [0.0, 0.0, -1.6],
                "eventType": "hinge_open",
                "eventAt": 0.22,
            }
        ]
        if domain == "horror_folklore":
            particles.append({"kind": "ghost_wisps", "attachToActorId": "door_1", "triggerAt": 0.25, "intensity": 1.0, "seed": 706})
        sfx_override = "creak"
        return shot_type, continuity, actors, particles, sfx_override

    if any(w in low for w in ["đồng hồ", "mười phút", "thời gian", "chậm lại", "một giờ"]):
        shot_type = "macro_insert"
        actors = [
            {
                "id": "clock_1",
                "prefab": "animated_clock_dial",
                "startPos": [0.0, 0.1, -1.2],
                "endPos": [0.0, 0.1, -1.2],
                "eventType": "scale_pop",
                "eventAt": 0.35,
            }
        ]
        return shot_type, continuity, actors, particles, sfx_override

    return "character_beat", continuity, actors, particles, sfx_override


def _infer_custom_any_topic_scenery(
    full_script: str, scene_text: str
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Automatically builds declarative `custom3DBlocks`, `customSvgSceneryLayers`, and
    optional animated `custom_svg_actor`s whenever a Vietnamese script's setting falls
    outside the 7 built-in preset worlds (e.g., Vietnamese bamboo village, human bloodstream,
    submarine interior, ancient courtroom, alien ice planet).
    """
    low = f"{full_script} {scene_text}".lower()

    # 1. Human Bloodstream / Cells ("mạch máu", "hồng cầu", "tế bào", "động mạch")
    if any(w in low for w in ["mạch máu", "hồng cầu", "tế bào", "động mạch", "huyết tương"]):
        blocks = [
            {"shape": "arch", "position": [0.0, 1.2, 1.0], "scale": [5.0, 4.2, 2.0], "color": "#8E1D34", "material": "organic"},
            {"shape": "arch", "position": [0.0, 1.35, -2.2], "scale": [4.6, 4.0, 2.0], "color": "#A3223C", "material": "organic"},
            {"shape": "arch", "position": [0.0, 1.45, -5.4], "scale": [4.2, 3.7, 2.0], "color": "#7A162C", "material": "organic"},
            {"shape": "box", "position": [0.0, 0.08, -3.0], "scale": [6.2, 0.28, 14.0], "color": "#5C1024", "material": "organic"},
            {"shape": "sphere", "position": [-1.2, 2.2, -2.5], "scale": [0.35, 0.35, 0.35], "color": "#FFB8A8", "material": "glow"},
            {"shape": "sphere", "position": [1.1, 2.4, -4.8], "scale": [0.4, 0.4, 0.4], "color": "#FFD8C2", "material": "glow"},
        ]
        bg_svg = sanitize_custom_svg(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
            '<rect width="512" height="512" fill="#4A0E22"/>'
            '<circle cx="256" cy="256" r="190" fill="#8C1A30" stroke="#1A1614" stroke-width="10"/>'
            '<circle cx="256" cy="256" r="100" fill="#E66862"/>'
            '</svg>'
        )
        rbc_svg = sanitize_custom_svg(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
            '<ellipse cx="256" cy="256" rx="185" ry="130" fill="#D92B38" stroke="#1A1614" stroke-width="14"/>'
            '<ellipse cx="256" cy="256" rx="105" ry="62" fill="#8C1422" stroke="#1A1614" stroke-width="9"/>'
            '</svg>'
        )
        layers = [{"depth": "background", "svg": bg_svg, "yOffset": -1.4, "scale": 1.3}] if bg_svg else []
        extra_actors = (
            [
                {
                    "id": "rbc_auto_1",
                    "prefab": "custom_svg_actor",
                    "startPos": [-0.8, 1.2, -4.2],
                    "endPos": [0.3, 1.4, 0.4],
                    "scale": 0.85,
                    "bobAmplitude": 0.14,
                    "eventType": "float_glide",
                    "customSvg": rbc_svg,
                }
            ]
            if rbc_svg
            else []
        )
        return blocks, layers, extra_actors

    # 2. Ancient Vietnamese Bamboo Village ("làng quê", "cổng làng", "lũy tre", "đèn dầu", "giếng làng")
    if any(w in low for w in ["làng quê", "cổng làng", "lũy tre", "giếng làng", "đình làng"]):
        blocks = [
            {"shape": "box", "position": [0.0, 0.06, -1.5], "scale": [2.4, 0.12, 12.0], "color": "#B8845A", "material": "brick"},
            {"shape": "box", "position": [-1.55, 1.75, -3.6], "scale": [0.78, 3.5, 0.78], "color": "#C8A472", "material": "plaster"},
            {"shape": "box", "position": [1.55, 1.75, -3.6], "scale": [0.78, 3.5, 0.78], "color": "#C8A472", "material": "plaster"},
            {"shape": "arch", "position": [0.0, 2.35, -3.6], "scale": [2.7, 2.2, 1.4], "color": "#B57852", "material": "brick"},
            {"shape": "cone", "position": [0.0, 4.35, -3.6], "rotation": [0.0, 0.785, 0.0], "scale": [5.4, 1.4, 3.1], "color": "#A6382B", "material": "brick"},
            {"shape": "sphere", "position": [-1.55, 2.65, -3.1], "scale": [0.34, 0.42, 0.34], "color": "#FFC458", "material": "glow"},
            {"shape": "sphere", "position": [1.55, 2.65, -3.1], "scale": [0.34, 0.42, 0.34], "color": "#FFC458", "material": "glow"},
            {"shape": "cylinder", "position": [-2.7, 2.6, -2.5], "scale": [0.16, 5.2, 0.16], "color": "#588E46", "material": "foliage"},
            {"shape": "cylinder", "position": [2.8, 2.7, -2.4], "scale": [0.16, 5.4, 0.16], "color": "#588E46", "material": "foliage"},
        ]
        bamboo_svg = sanitize_custom_svg(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
            '<path d="M46,508 Q58,320 74,78 M466,508 Q452,315 436,76" fill="none" stroke="#4D7E42" stroke-width="18" stroke-linecap="round"/>'
            '<ellipse cx="96" cy="148" rx="46" ry="12" fill="#5E9949" stroke="#1A1614" stroke-width="5"/>'
            '<ellipse cx="412" cy="148" rx="46" ry="12" fill="#5E9949" stroke="#1A1614" stroke-width="5"/>'
            '</svg>'
        )
        layers = [{"depth": "midground", "svg": bamboo_svg, "yOffset": 0.4, "scale": 1.15}] if bamboo_svg else []
        return blocks, layers, []

    # 3. Submarine / Underwater Ocean ("tàu ngầm", "đáy biển", "đại dương sâu")
    if any(w in low for w in ["tàu ngầm", "đáy biển", "khoang tàu ngầm", "biển sâu"]):
        blocks = [
            {"shape": "arch", "position": [0.0, 1.3, -1.8], "scale": [4.8, 4.0, 1.6], "color": "#2E4258", "material": "metal"},
            {"shape": "arch", "position": [0.0, 1.3, -5.0], "scale": [4.6, 3.8, 1.6], "color": "#26384C", "material": "metal"},
            {"shape": "cylinder", "position": [0.0, 2.0, -6.2], "rotation": [1.57, 0.0, 0.0], "scale": [2.2, 0.3, 2.2], "color": "#4AD8E8", "material": "water"},
            {"shape": "sphere", "position": [-1.5, 2.8, -2.8], "scale": [0.28, 0.28, 0.28], "color": "#FF6848", "material": "glow"},
        ]
        porthole_svg = sanitize_custom_svg(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
            '<circle cx="256" cy="256" r="196" fill="#184C68" stroke="#1A1614" stroke-width="18"/>'
            '<circle cx="256" cy="256" r="160" fill="#2A7A9C" stroke="#D9A84E" stroke-width="12"/>'
            '</svg>'
        )
        layers = [{"depth": "background", "svg": porthole_svg, "yOffset": 0.0, "scale": 1.0}] if porthole_svg else []
        return blocks, layers, []

    return [], [], []


def sanitize_custom_svg(raw_svg: Any) -> Optional[str]:
    """
    Strictly sanitizes inline `<svg>` strings for `customSvgProp`:
    - Must contain `<svg` ... `</svg>`
    - Strips `<script>`, `<foreignObject>`, `<iframe>`, `<object>`, `<embed>`, `<style>`
    - Strips all inline event handlers (`on*=...`), `javascript:` URIs, and external
      `http(s)://` or `data:` URLs on `href`/`xlink:href`/`src` attributes.
    """
    if not isinstance(raw_svg, str):
        return None
    s = raw_svg.strip()
    if not s or len(s) > 45_000:
        return None
    m = re.search(r"<svg\b[\s\S]*?</svg>", s, flags=re.IGNORECASE)
    if not m:
        return None
    svg = m.group(0)

    # Remove dangerous tags entirely (both paired and self-closing)
    for tag in ("script", "foreignObject", "iframe", "object", "embed", "image", "audio", "video", "link", "meta"):
        svg = re.sub(rf"<{tag}\b[^>]*>[\s\S]*?</{tag}>", "", svg, flags=re.IGNORECASE)
        svg = re.sub(rf"<{tag}\b[^>]*/?>", "", svg, flags=re.IGNORECASE)

    # Strip inline event handlers (onclick=..., onload=..., onerror=...)
    svg = re.sub(r"""\s+on[a-zA-Z0-9_-]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", "", svg, flags=re.IGNORECASE)

    # Strip javascript: and external http(s):// or data: URLs in href/xlink:href/src/style
    svg = re.sub(
        r"""\s+(?:xlink:)?(?:href|src)\s*=\s*(?:"\s*(?:https?:|data:|javascript:)[^"]*"|'\s*(?:https?:|data:|javascript:)[^']*')""",
        "",
        svg,
        flags=re.IGNORECASE,
    )
    svg = re.sub(r"url\(\s*['\"]?\s*(?:https?:|data:|javascript:)[^)]*\)", "none", svg, flags=re.IGNORECASE)
    svg = re.sub(r"javascript:", "", svg, flags=re.IGNORECASE)

    # Ensure viewBox exists so canvas rasterization scales cleanly to 512x512
    if "viewbox" not in svg.lower():
        svg = re.sub(r"<svg\b", '<svg viewBox="0 0 512 512"', svg, count=1, flags=re.IGNORECASE)
    if "xmlns=" not in svg.lower():
        svg = re.sub(r"<svg\b", '<svg xmlns="http://www.w3.org/2000/svg"', svg, count=1, flags=re.IGNORECASE)

    return svg.strip()


class LLMConfig(BaseModel):
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    ollama_url: Optional[str] = None
    ollama_model: str = "llama3.1"


def _clamp_choice(val: Any, allowed: Tuple[str, ...], default: str) -> str:
    s = str(val or "").strip().lower()
    return s if s in allowed else default


def _valid_hex(val: Any, default: str) -> str:
    s = str(val or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", s):
        return s.upper()
    return default


def _script_hash_int(text: str) -> int:
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:12], 16)


def _detect_story_domain(script_text: str) -> Dict[str, Any]:
    """Deep Vietnamese era, genre, and visual-world classifier."""
    low = script_text.lower()

    domain_keywords = {
        "historical_ancient": [
            "triều đại", "hoàng đế", "vua", "tướng quân", "đại việt", "nhà lý", "nhà trần",
            "nhà lê", "nhà nguyễn", "bạch đằng", "sông như nguyệt", "lý thường kiệt",
            "trần hưng đạo", "cổ trang", "triều đình", "thành thăng long", "chiếu chỉ",
            "giặc tống", "mông nguyên", "cung điện", "sứ giả", "kiếm", "chiến thuyền", "cổ đại",
        ],
        "historical_modern": [
            "1954", "điện biên phủ", "đường ray", "kháng chiến", "kỹ sư", "quản đốc",
            "thế kỷ 19", "thế kỷ 20", "tàu hỏa", "hẻm núi", "thuộc địa", "pháo binh",
        ],
        "science_space": [
            "vũ trụ", "hành tinh", "sao hỏa", "lỗ đen", "phi hành gia", "tàu vũ trụ",
            "thiên hà", "trọng lực", "ánh sáng", "lượng tử", "thí nghiệm", "phòng thí nghiệm",
            "tiến sĩ", "nhà khoa học", "trạm không gian", "nasa", "tế bào", "dna", "trí tuệ nhân tạo",
            "robot", "chip", "thuật toán", "khoa học", "bức xạ",
        ],
        "horror_folklore": [
            "ngôi nhà hoang", "ma", "quỷ", "rùng rợn", "bóng đen", "nghĩa địa", "rừng sâu",
            "đêm khuya", "lời nguyền", "oan hồn", "bí ẩn rùng rợn", "máu", "rợn gáy", "cấm địa",
            "ảnh thờ", "bàn thờ", "đèn dầu", "nửa đêm", "sợ hãi", "tái mặt", "thì thầm",
            "hơi lạnh", "kẹt mở", "chớp mắt", "bà lão", "nhà gỗ", "đêm mưa bão", "lỗ khóa",
        ],
        "mystery_noir": [
            "vụ án", "thám tử", "điều tra", "hiện trường", "nghi phạm", "cảnh sát", "manh mối",
            "mật mã", "mất tích", "kẻ sát nhân", "phá án", "hồ sơ mật", "gián điệp",
        ],
        "business_drama": [
            "công ty", "giám đốc", "chủ tịch", "startup", "tỷ đô", "phá sản", "cổ phiếu",
            "ngân hàng", "hợp đồng", "thương vụ", "thị trường", "lạm phát", "kinh doanh",
            "tập đoàn", "sếp", "nhân viên", "đầu tư", "đời thường", "khởi nghiệp",
        ],
    }

    scores = {k: sum(1 for kw in kws if kw in low) for k, kws in domain_keywords.items()}
    best = max(scores, key=lambda k: scores[k])
    if scores[best] == 0:
        best = "business_drama"

    return {"domain": best, "scores": scores}


def _extract_vietnamese_character_names(script_text: str, domain: str) -> List[Tuple[str, str]]:
    """Extracts named characters or prominent Vietnamese story roles directly from the script."""
    low = script_text.lower()
    found: List[Tuple[str, str]] = []

    # Check explicit Vietnamese historical/dramatic proper nouns & role pairs (case-sensitive proper names!)
    role_patterns = [
        (r"(Lý Thường Kiệt|Trần Hưng Đạo|Lê Lợi|Nguyễn Huệ|Quang Trung|Hai Bà Trưng)", "protagonist", re.IGNORECASE),
        (r"(Tiến sĩ\s+(?:[A-ZĐÀ-Ỹ][a-zà-ỹ]+\s+){0,2}[A-ZĐÀ-Ỹ][a-zà-ỹ]+)", "protagonist", 0),
        (r"(Giáo sư\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+|Phi hành gia\s+(?:trưởng\s+)?[A-ZĐÀ-Ỹ][a-zà-ỹ]+)", "mentor", 0),
        (r"(Thám tử\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+|Thanh tra\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+)", "protagonist", 0),
        (r"(Giám đốc\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+|Chủ tịch\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+|CEO\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+)", "antagonist", 0),
        (r"\b(Bà Lão|Cụ Bà|Bà Cụ|Ông Lão|Cụ Ông|Cụ Già)\b", "mentor", re.IGNORECASE),
        (r"\b(Minh|Lan|Hùng|An|Linh|Nam|Tuấn|Hương|Mai|Tâm|Hoàng)\b", "protagonist", 0),
    ]
    for pat, role, flg in role_patterns:
        for m in re.finditer(pat, script_text, flags=flg):
            name = m.group(1).strip()
            if name and all(name.lower() != x[0].lower() for x in found):
                found.append((name, role))

    # Also detect explicit `SpeakerName: "..."` dialogue prefixes directly in script
    for dm in re.finditer(r"(?:^|\n)\s*([A-ZĐÀ-Ỹ][A-Za-zÀ-ỹĐđ\s]{1,22}):\s*[\"\u201c«]", script_text):
        sp_name = dm.group(1).strip()
        if sp_name and all(sp_name.lower() != x[0].lower() for x in found):
            sp_role = "mentor" if any(k in sp_name.lower() for k in ("bà", "ông", "cụ", "lão")) else "protagonist"
            found.append((sp_name, sp_role))

    # Role-based Vietnamese extraction fallback tailored strictly to domain
    if domain == "historical_ancient":
        defaults = [
            ("Thái úy Lý Thường Kiệt" if "lý thường kiệt" in low else "Đại Tướng Quân", "protagonist"),
            ("Sứ giả Triều Tống" if "tống" in low else "Đô đốc Đối phương", "antagonist"),
            ("Quân sư Đại Việt" if "đại việt" in low else "Sử gia Hoàng triều", "mentor"),
        ]
    elif domain == "historical_modern":
        defaults = [
            ("Kỹ sư Trẻ", "protagonist"),
            ("Gã Quản đốc", "antagonist"),
            ("Chỉ huy Công trường", "mentor"),
        ]
    elif domain == "science_space":
        defaults = [
            ("Tiến sĩ Thiên văn Minh", "protagonist"),
            ("Phi hành gia Trưởng Lan", "mentor"),
            ("Giám đốc Trạm Vũ trụ", "antagonist"),
        ]
    elif domain == "horror_folklore":
        defaults = [
            ("Nhà báo Đêm khuya", "protagonist"),
            ("Bóng người Giấu mặt", "antagonist"),
            ("Cụ già Giữ làng", "mentor"),
        ]
    elif domain == "mystery_noir":
        defaults = [
            ("Thám tử Hoàng", "protagonist"),
            ("Nghi phạm Áo đen", "antagonist"),
            ("Phóng viên Điều tra", "mentor"),
        ]
    else:
        defaults = [
            ("Nhà sáng lập Trẻ", "protagonist"),
            ("Chủ tịch Tập đoàn", "antagonist"),
            ("Chuyên gia Tài chính", "mentor"),
        ]

    for name, role in defaults:
        if len(found) >= 3:
            break
        if all(r != role for _, r in found):
            found.append((name, role))

    return found[:3]


def _build_unique_cast(script_text: str, domain: str) -> List[Dict[str, Any]]:
    """Constructs 3 distinct parametric CharacterDNASpec objects unique to this script."""
    h = _script_hash_int(script_text)
    roles = _extract_vietnamese_character_names(script_text, domain)

    skin_tones = ["#F8C69B", "#F0BA8E", "#E8AD84", "#F6C9A5"]
    hair_colors = ["#231B1E", "#3A2622", "#1B1B26", "#4A3128", "#6B6774"]

    presets_by_domain: Dict[str, List[Dict[str, Any]]] = {
        "historical_ancient": [
            {
                "bodyBuild": "tall",
                "hairStyle": "bun",
                "facialHair": "beard",
                "headgear": "crown_turban",
                "outfitStyle": "armor_uniform",
                "primaryColor": "#8C2224",
                "secondaryColor": "#D9A94C",
                "accentColor": "#F2C75C",
                "heldProp": "sword_hilt",
                "rimLightColor": "#FFD08A",
            },
            {
                "bodyBuild": "stocky",
                "hairStyle": "bun",
                "facialHair": "mustache",
                "headgear": "crown_turban",
                "outfitStyle": "historical_tunic",
                "primaryColor": "#2E3B5C",
                "secondaryColor": "#E8D5A8",
                "accentColor": "#C83E32",
                "heldProp": "scroll",
                "rimLightColor": "#FFD08A",
            },
            {
                "bodyBuild": "slim",
                "hairStyle": "long",
                "facialHair": "none",
                "headgear": "none",
                "outfitStyle": "historical_tunic",
                "primaryColor": "#28685B",
                "secondaryColor": "#F5E4BA",
                "accentColor": "#D99B38",
                "heldProp": "scroll",
                "rimLightColor": "#FFD08A",
            },
        ],
        "historical_modern": [
            {
                "bodyBuild": "average",
                "hairStyle": "short",
                "facialHair": "none",
                "headgear": "pith_helmet",
                "outfitStyle": "worker_vest",
                "primaryColor": "#4B3A38",
                "secondaryColor": "#F6EAD5",
                "accentColor": "#CC5839",
                "heldProp": "blueprint",
                "rimLightColor": "#FFD08A",
            },
            {
                "bodyBuild": "stocky",
                "hairStyle": "short",
                "facialHair": "mustache",
                "headgear": "bowler_hat",
                "outfitStyle": "modern_suit",
                "primaryColor": "#562F3E",
                "secondaryColor": "#F7EFE2",
                "accentColor": "#C83232",
                "heldProp": "briefcase",
                "rimLightColor": "#FFD08A",
            },
            {
                "bodyBuild": "tall",
                "hairStyle": "messy",
                "facialHair": "stubble",
                "headgear": "cap",
                "outfitStyle": "worker_vest",
                "primaryColor": "#3C4E42",
                "secondaryColor": "#EAE0CC",
                "accentColor": "#D98A36",
                "heldProp": "lantern",
                "rimLightColor": "#FFD08A",
            },
        ],
        "science_space": [
            {
                "bodyBuild": "slim",
                "hairStyle": "messy",
                "facialHair": "none",
                "headgear": "glasses",
                "outfitStyle": "lab_coat",
                "primaryColor": "#22589E",
                "secondaryColor": "#EAF4FF",
                "accentColor": "#38E8FF",
                "heldProp": "tablet",
                "rimLightColor": "#7EF4FF",
            },
            {
                "bodyBuild": "tall",
                "hairStyle": "short",
                "facialHair": "none",
                "headgear": "astronaut_visor",
                "outfitStyle": "armor_uniform",
                "primaryColor": "#D8E4F2",
                "secondaryColor": "#2E4474",
                "accentColor": "#FF7A3D",
                "heldProp": "flask",
                "rimLightColor": "#7EF4FF",
            },
            {
                "bodyBuild": "stocky",
                "hairStyle": "bald",
                "facialHair": "beard",
                "headgear": "glasses",
                "outfitStyle": "modern_suit",
                "primaryColor": "#283254",
                "secondaryColor": "#EBF2FA",
                "accentColor": "#B852FF",
                "heldProp": "tablet",
                "rimLightColor": "#7EF4FF",
            },
        ],
        "horror_folklore": [
            {
                "entityType": "human",
                "bodyBuild": "slim",
                "hairStyle": "messy",
                "facialHair": "none",
                "headgear": "hood",
                "outfitStyle": "casual_street",
                "primaryColor": "#2B3D46",
                "secondaryColor": "#D6CEBA",
                "accentColor": "#E68A3E",
                "heldProp": "lantern",
                "rimLightColor": "#9EF5CE",
            },
            {
                "entityType": "shadow_entity",
                "bodyBuild": "tall",
                "hairStyle": "long",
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
                "entityType": "ghost_apparition",
                "bodyBuild": "slim",
                "hairStyle": "long",
                "facialHair": "none",
                "headgear": "none",
                "outfitStyle": "historical_tunic",
                "primaryColor": "#8ECFC6",
                "secondaryColor": "#D6FAF0",
                "accentColor": "#72FFE0",
                "heldProp": "none",
                "rimLightColor": "#9EF5CE",
            },
        ],
        "mystery_noir": [
            {
                "bodyBuild": "tall",
                "hairStyle": "short",
                "facialHair": "stubble",
                "headgear": "bowler_hat",
                "outfitStyle": "modern_suit",
                "primaryColor": "#2D364C",
                "secondaryColor": "#EAE4D6",
                "accentColor": "#D9822B",
                "heldProp": "newspaper",
                "rimLightColor": "#8CD4FF",
            },
            {
                "bodyBuild": "stocky",
                "hairStyle": "short",
                "facialHair": "mustache",
                "headgear": "cap",
                "outfitStyle": "modern_suit",
                "primaryColor": "#3C2836",
                "secondaryColor": "#E5DDD0",
                "accentColor": "#B8343C",
                "heldProp": "briefcase",
                "rimLightColor": "#8CD4FF",
            },
            {
                "bodyBuild": "slim",
                "hairStyle": "braid",
                "facialHair": "none",
                "headgear": "glasses",
                "outfitStyle": "casual_street",
                "primaryColor": "#4E3A54",
                "secondaryColor": "#F2E9DC",
                "accentColor": "#46B8E6",
                "heldProp": "newspaper",
                "rimLightColor": "#8CD4FF",
            },
        ],
        "business_drama": [
            {
                "bodyBuild": "average",
                "hairStyle": "short",
                "facialHair": "none",
                "headgear": "glasses",
                "outfitStyle": "modern_suit",
                "primaryColor": "#23426B",
                "secondaryColor": "#F8F4EC",
                "accentColor": "#E69B38",
                "heldProp": "briefcase",
                "rimLightColor": "#FFD594",
            },
            {
                "bodyBuild": "stocky",
                "hairStyle": "bald",
                "facialHair": "mustache",
                "headgear": "none",
                "outfitStyle": "modern_suit",
                "primaryColor": "#4F2B38",
                "secondaryColor": "#F7EFE2",
                "accentColor": "#C93232",
                "heldProp": "newspaper",
                "rimLightColor": "#FFD594",
            },
            {
                "bodyBuild": "slim",
                "hairStyle": "long",
                "facialHair": "none",
                "headgear": "none",
                "outfitStyle": "casual_street",
                "primaryColor": "#2B6E68",
                "secondaryColor": "#FAF2E4",
                "accentColor": "#F0A842",
                "heldProp": "tablet",
                "rimLightColor": "#FFD594",
            },
        ],
    }

    # Slight hash-seeded hue shifts so two scripts in the same domain still get distinct color palettes
    alt_primaries = {
        "historical_ancient": ["#8C2224", "#6E2842", "#9A3C22", "#344E41"],
        "science_space": ["#22589E", "#3B389A", "#1B6B7A", "#5A2E8A"],
        "business_drama": ["#23426B", "#2D5248", "#3B355C", "#5E3A2E"],
        "mystery_noir": ["#2D364C", "#3A2D46", "#263D42", "#46342C"],
        "horror_folklore": ["#2B3D46", "#382B42", "#2D3B2E", "#442C32"],
        "historical_modern": ["#4B3A38", "#3A443C", "#4C362C", "#383B4A"],
    }

    templates = presets_by_domain.get(domain, presets_by_domain["business_drama"])
    cast: List[Dict[str, Any]] = []
    for idx, (name, role) in enumerate(roles):
        base = dict(templates[idx % len(templates)])
        name_low = name.lower()
        # Keep explicitly named human characters (e.g., Bà Lão, Cụ Già, Minh, Lan) as expressive humans!
        if any(k in name_low for k in ("bà lão", "cụ bà", "bà cụ", "cụ già")):
            base.update(
                {
                    "entityType": "human",
                    "bodyBuild": "slim",
                    "hairStyle": "bun",
                    "hairColor": "#C4C6D2",
                    "facialHair": "none",
                    "headgear": "none",
                    "outfitStyle": "historical_tunic",
                    "primaryColor": "#4A3642",
                    "secondaryColor": "#D6CEBA",
                    "accentColor": "#C48A47",
                    "heldProp": "none",
                    "rimLightColor": "#FFB454",
                }
            )
        elif any(k in name_low for k in ("ông lão", "cụ ông")):
            base.update(
                {
                    "entityType": "human",
                    "bodyBuild": "average",
                    "hairStyle": "short",
                    "hairColor": "#C4C6D2",
                    "facialHair": "beard",
                    "headgear": "none",
                    "outfitStyle": "historical_tunic",
                    "primaryColor": "#3C3836",
                    "secondaryColor": "#DCD2BC",
                    "accentColor": "#B87A3A",
                    "heldProp": "lantern",
                    "rimLightColor": "#FFB454",
                }
            )
        elif any(k in name_low for k in ("minh", "hùng", "nam", "tuấn", "hoàng")):
            base.update(
                {
                    "entityType": "human",
                    "bodyBuild": "average",
                    "hairStyle": "short",
                    "hairColor": "#1C1820",
                    "facialHair": "none",
                    "headgear": "none",
                    "outfitStyle": "casual_street" if domain == "horror_folklore" else base.get("outfitStyle", "casual_street"),
                    "primaryColor": "#283948",
                    "secondaryColor": "#DCE0E6",
                    "accentColor": "#D9863B",
                    "heldProp": "lantern" if domain == "horror_folklore" else base.get("heldProp", "none"),
                    "rimLightColor": "#FFB454" if domain == "horror_folklore" else base.get("rimLightColor", "#FFD08A"),
                }
            )
        elif any(k in name_low for k in ("lan", "an", "linh", "hương", "mai")):
            base["entityType"] = "human"
            base["hairStyle"] = "long"
            base["headgear"] = "none"
            base["rimLightColor"] = "#FFB454" if domain == "horror_folklore" else base.get("rimLightColor", "#FFD08A")

        if idx == 0:
            pool = alt_primaries.get(domain, ["#23426B"])
            base["primaryColor"] = pool[(h + idx) % len(pool)]
        cast.append(
            {
                "id": f"char_{idx + 1}",
                "name": name,
                "role": role,
                "entityType": base.get("entityType", "human"),
                "skinTone": skin_tones[(h + idx) % len(skin_tones)],
                "hairColor": base.get("hairColor") or hair_colors[(h + idx * 2) % len(hair_colors)],
                **base,
            }
        )
    return cast


def _split_script_into_scenes(script_text: str, target_scenes: int = 10) -> List[str]:
    """
    Splits a Vietnamese script cleanly into tight narrative beats while STRICTLY
    preserving quoted dialogue (`"..."`, `“...”`, `«...»`) + speaker intros intact!
    """
    # Step 1: Split by non-empty lines first, then split long non-quoted lines on sentence punctuation outside quotes
    raw_lines = [ln.strip() for ln in script_text.strip().splitlines() if len(ln.strip()) > 3]
    raw_sentences: List[str] = []
    for ln in raw_lines:
        if any(q in ln for q in ('"', "“", "«")):
            # Keep speaker intro + quoted dialogue together as one cohesive cinematic beat!
            raw_sentences.append(ln)
        else:
            parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", ln) if len(s.strip()) > 3]
            raw_sentences.extend(parts or [ln])

    if not raw_sentences:
        raw_sentences = [script_text.strip()]

    # Step 2: Further split very long non-quoted narrator sentences at commas/semicolons
    beats: List[str] = []
    for sent in raw_sentences:
        has_quote = any(q in sent for q in ('"', "“", "«"))
        if not has_quote and len(sent.split()) > 22:
            parts = [p.strip() for p in re.split(r"(?<=[,;:])\s+", sent) if len(p.strip()) > 4]
            beats.extend(parts)
        else:
            beats.append(sent)

    # Step 3: Merge tiny non-quoted fragments if more than 14 beats
    while len(beats) > 14:
        best_i = min(range(len(beats) - 1), key=lambda i: len(beats[i]) + len(beats[i + 1]))
        beats[best_i] = f"{beats[best_i]} {beats[best_i + 1]}"
        beats.pop(best_i + 1)

    # Step 4: Expand gracefully if script is short — NEVER chop through a quoted dialogue beat!
    while len(beats) < min(8, target_scenes):
        splittable = [
            i for i, b in enumerate(beats)
            if not any(q in b for q in ('"', "“", "«")) and len(b.split()) >= 10
        ]
        if not splittable:
            break
        longest_i = max(splittable, key=lambda i: len(beats[i].split()))
        words = beats[longest_i].split()
        mid = len(words) // 2
        beats[longest_i : longest_i + 1] = [" ".join(words[:mid]), " ".join(words[mid:])]

    return beats[:15]


def _infer_pose_for_vietnamese_text(text: str, scene_idx: int, total_scenes: int) -> str:
    low = text.lower()
    if any(w in low for w in ["kinh hãi", "tái mặt", "rợn tóc gáy", "bóng đen", "hồn ma", "lạnh gáy", "gương nứt", "lá bùa", "tiếng gọi tên"]):
        return "terrified_pale"
    if any(w in low for w in ["nổi điên", "gào thét", "phẫn nộ", "tức giận", "đập bàn", "quát", "phản bội", "xâm lược"]):
        return "furious_purple_steam"
    if any(w in low for w in ["kinh hoàng", "sốc", "chấn động", "bất ngờ", "sập", "khủng hoảng", "phá sản", "kinh hãi", "không thể tin"]):
        return "shocked_sweat"
    if any(w in low for w in ["mỉm cười", "bí mật", "cao tay", "bẫy", "đã tháo", "lật ngược", "thắng thế", "đột phá"]):
        return "smug"
    if any(w in low for w in ["chỉ tay", "nhìn xem", "bằng chứng", "chính là", "ngay tại", "phát hiện", "chốt sắt", "cọc gỗ"]):
        return "pointing"
    if any(w in low for w in ["chiến thắng", "toàn thắng", "kỷ lục", "vinh quang", "thành công", "tự hào", "hào hùng"]):
        return "celebrating"
    if any(w in low for w in ["lo lắng", "nguy hiểm", "nguy cơ", "cảnh báo", "đe dọa", "rùng rợn", "bóng tối"]):
        return "worried"
    if any(w in low for w in ["suy nghĩ", "tính toán", "chiến lược", "tại sao", "bí ẩn", "giả thuyết", "phân tích"]):
        return "thinking"
    if any(w in low for w in ["bởi vì", "thực tế", "nguyên lý", "cho thấy", "giải thích", "cách thức"]):
        return "explaining"
    if scene_idx == total_scenes - 1:
        return "celebrating"
    return ("explaining", "pointing", "thinking", "smug")[scene_idx % 4]


def _extract_prop_headline(text: str) -> str:
    clean = re.sub(r"[^\w\sÀ-ỹà-ỹ0-9]", " ", text).strip()
    words = [w for w in clean.split() if len(w) > 1]
    if len(words) <= 4:
        return " ".join(words).upper() or "BÍ MẬT LỊCH SỬ"
    # Pick punchy 3-4 word phrase from the middle/climax of the line
    start = min(max(0, len(words) // 3), len(words) - 4)
    return " ".join(words[start : start + 4]).upper()


def _estimate_scene_captions_and_visemes(
    text: str,
    start_sec: float,
    duration_sec: float,
    speaker_id: str,
    speech_segments: Optional[List[Dict[str, Any]]] = None,
    cast: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Builds word-timed Vietnamese captions AND strictly dialogue-gated visemes:
    - During `kind == "narrator"` segments: ZERO lip-sync visemes are emitted (characters stay closed-mouth).
    - During `kind == "dialogue"` segments: ONLY `speakerCharacterId` receives snappy 5-shape visemes.
    Also populates estimated `[startSec, endSec]` directly on each `speech_segments` entry.
    """
    cast_name_by_id = {str(c.get("id") or ""): str(c.get("name") or "") for c in (cast or [])}
    segs = (
        speech_segments
        if (isinstance(speech_segments, list) and len(speech_segments) > 0)
        else [{"kind": "narrator", "speakerCharacterId": None, "text": text}]
    )

    seg_words: List[Tuple[Dict[str, Any], List[str], List[float]]] = []
    total_w = 0.0
    for seg in segs:
        ws = [w for w in re.findall(r"[^\s]+", str(seg.get("text") or "").strip()) if w]
        wts = [max(1.0, len(re.sub(r"[^\wÀ-ỹ]", "", w))) for w in ws]
        total_w += sum(wts)
        seg_words.append((seg, ws, wts))
    if total_w <= 0.0:
        return [], []

    usable = max(0.8, duration_sec - 0.16)
    cursor = start_sec + 0.06
    captions: List[Dict[str, Any]] = []
    visemes: List[Dict[str, Any]] = []

    for seg, ws, wts in seg_words:
        if not ws:
            continue
        seg_kind = str(seg.get("kind") or "narrator")
        seg_spk = seg.get("speakerCharacterId") if seg_kind == "dialogue" else None
        seg_spk_name = cast_name_by_id.get(str(seg_spk or ""), None) if seg_spk else None
        seg_start = cursor
        seg_timed_words: List[Dict[str, Any]] = []

        for w, wt in zip(ws, wts):
            d = usable * (wt / total_w)
            s = cursor
            e = cursor + d
            seg_timed_words.append({"word": w, "start": s, "end": e})
            # HARD LIP-SYNC GATE: ONLY emit speech visemes for character DIALOGUE segments!
            if seg_kind == "dialogue" and seg_spk:
                vseq = vietnamese_word_to_visemes(w)
                step = d / max(1, len(vseq))
                for i, v in enumerate(vseq):
                    visemes.append(
                        {
                            "viseme": v,
                            "startSec": round(s + i * step, 3),
                            "endSec": round(s + (i + 1) * step, 3),
                            "speakerId": str(seg_spk),
                        }
                    )
            cursor = e

        seg["startSec"] = round(seg_start, 3)
        seg["endSec"] = round(cursor, 3)

        buf: List[Dict[str, Any]] = []

        def flush_seg():
            if not buf:
                return
            chunk = " ".join(x["word"] for x in buf)
            if seg_kind == "dialogue":
                display_txt = f'"{chunk}"'
            else:
                display_txt = chunk
            emph = "!" in chunk or seg_kind == "dialogue" or any(
                kw in chunk.lower()
                for kw in ["chết", "sập", "nổi điên", "bí mật", "tỷ", "thắng", "lỗ đen", "phá sản", "sốc", "đừng"]
            )
            captions.append(
                {
                    "text": display_txt,
                    "startSec": round(buf[0]["start"], 3),
                    "endSec": round(buf[-1]["end"], 3),
                    "emphasis": emph,
                    "speakerId": str(seg_spk) if seg_spk else None,
                    "kind": seg_kind,
                    "speakerName": seg_spk_name,
                }
            )
            buf.clear()

        for tw in seg_timed_words:
            buf.append(tw)
            has_punct = bool(re.search(r"[,!.?:;]$", tw["word"]))
            if len(buf) >= 3 or (len(buf) >= 2 and has_punct):
                flush_seg()
        flush_seg()

    return captions, visemes


def _world_kits_for_domain(domain: str) -> Tuple[str, str, List[Tuple[str, str]], str]:
    """Returns (eraLabel, stylePalette, list of (terrain, backdrop) scene variations, propKind)."""
    if domain == "historical_ancient":
        return (
            "Đại Việt Cổ Trang · Lịch Sử Hào Hùng",
            "historical_warm",
            [
                ("marble_palace", "historical_pavilion"),
                ("water_dock", "historical_pavilion"),
                ("wooden_hall", "historical_pavilion"),
                ("grass_hill", "canyon_cliffs"),
            ],
            "scroll",
        )
    if domain == "historical_modern":
        return (
            "Thế Kỷ 19–20 · Ký Ức Công Trình & Chiến Dịch",
            "historical_warm",
            [
                ("canyon_earth", "canyon_cliffs"),
                ("cobblestone_street", "city_buildings"),
                ("wooden_hall", "historical_pavilion"),
            ],
            "blueprint",
        )
    if domain == "science_space":
        return (
            "Kỷ Nguyên Không Gian & Khoa Học Đột Phá",
            "science_vibrant",
            [
                ("sci_fi_deck", "cosmic_horizon"),
                ("sci_fi_deck", "laboratory_shelves"),
                ("marble_palace", "laboratory_shelves"),
                ("sci_fi_deck", "cosmic_horizon"),
            ],
            "glowing_artifact",
        )
    if domain == "horror_folklore":
        return (
            "Truyền Thuyết Đêm Khuya · Kinh Dị Dân Gian",
            "horror_eerie",
            [
                ("cobblestone_street", "city_buildings"),
                ("wooden_hall", "dark_forest"),
                ("wooden_hall", "dark_forest"),
                ("wooden_hall", "dark_forest"),
            ],
            "warning_sign",
        )
    if domain == "mystery_noir":
        return (
            "Hồ Sơ Trinh Thám · Đêm Đô Thị Noir",
            "mystery_noir",
            [
                ("cobblestone_street", "city_buildings"),
                ("wooden_hall", "corporate_interior"),
                ("water_dock", "city_buildings"),
            ],
            "newspaper",
        )
    return (
        "Thương Trường Đương Đại · Drama Kinh Doanh",
        "drama_golden",
        [
            ("wooden_hall", "corporate_interior"),
            ("cobblestone_street", "city_buildings"),
            ("marble_palace", "corporate_interior"),
        ],
        "newspaper",
    )


async def _try_llm_story_plan(
    script_text: str, llm_cfg: Optional[LLMConfig]
) -> Optional[Tuple[Dict[str, Any], str]]:
    """Attempts LLM JSON Art-Director generation if Gemini / OpenAI / Ollama is configured."""
    gemini_key = (llm_cfg.gemini_api_key if llm_cfg else None) or settings.GEMINI_API_KEY
    openai_key = (llm_cfg.openai_api_key if llm_cfg else None) or settings.OPENAI_API_KEY
    ollama_url = (llm_cfg.ollama_url if llm_cfg else None) or settings.OLLAMA_URL
    ollama_model = (llm_cfg.ollama_model if llm_cfg else "llama3.1") or "llama3.1"

    if not (gemini_key or openai_key or ollama_url):
        return None

    system_prompt = (
        "You are a 2.5D Animation Story Art-Director for @RicksClips3000-style Vietnamese Shorts. "
        "Given a Vietnamese script, return ONLY valid JSON with keys: "
        "title, genre, eraLabel, stylePalette (historical_warm|mystery_noir|science_vibrant|horror_eerie|drama_golden), "
        "cast (array of 2-3 objects: id, name, role, bodyBuild[slim|average|stocky|tall], skinTone[#hex], "
        "hairStyle[short|long|bun|bald|messy|braid], hairColor[#hex], facialHair[none|mustache|beard|stubble], "
        "headgear[none|pith_helmet|bowler_hat|crown_turban|astronaut_visor|hood|cap|glasses], "
        "outfitStyle[modern_suit|historical_tunic|lab_coat|casual_street|armor_uniform|worker_vest], "
        "primaryColor[#hex], secondaryColor[#hex], accentColor[#hex], "
        "heldProp[none|scroll|blueprint|tablet|lantern|sword_hilt|newspaper|flask|briefcase|bolt]), "
        "scenes (array of 8-12 objects covering the whole script: title, narrationText, terrain, backdrop, "
        "cameraMove[orbit|dolly_in|glide_past_foreground|depth_reveal|crane_down], featuredCharacterId, "
        "secondaryCharacterId, pose[neutral|explaining|pointing|shocked_sweat|furious_purple_steam|smug|worried|thinking|celebrating], "
        "propKind[newspaper|scroll|blueprint|warning_sign|document|chest|glowing_artifact], propHeadline, "
        "sfxType[whoosh|pop|impact|paper_flip|alarm])."
    )
    user_prompt = f"Kịch bản tiếng Việt:\n{script_text.strip()}"

    try:
        async with httpx.AsyncClient(timeout=28.0) as client:
            if gemini_key:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}"
                resp = await client.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}],
                        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7},
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    raw = data["candidates"][0]["content"]["parts"][0]["text"]
                    return json.loads(raw), "gemini"
            if openai_key:
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openai_key}"},
                    json={
                        "model": "gpt-4o-mini",
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                if resp.status_code == 200:
                    raw = resp.json()["choices"][0]["message"]["content"]
                    return json.loads(raw), "openai"
            if ollama_url:
                resp = await client.post(
                    f"{ollama_url.rstrip('/')}/api/generate",
                    json={
                        "model": ollama_model,
                        "prompt": f"{system_prompt}\n\n{user_prompt}",
                        "format": "json",
                        "stream": False,
                    },
                )
                if resp.status_code == 200:
                    return json.loads(resp.json()["response"]), "ollama"
    except Exception as exc:
        logger.warning("LLM Story Art-Director fallback triggered: %s", exc)
    return None


class StoryArtDirector:
    """Builds complete, unique Story25DManifest specs for any Vietnamese script."""

    async def generate_story_25d_manifest(
        self,
        script_text: str,
        target_duration_sec: float = 60.0,
        llm_cfg: Optional[LLMConfig] = None,
        pacing_mode_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        clean_script = (script_text or "").strip()
        if len(clean_script) < 10:
            raise ValueError("Kịch bản tiếng Việt phải có ít nhất 10 ký tự.")

        domain_info = _detect_story_domain(clean_script)
        domain = domain_info["domain"]
        h = _script_hash_int(clean_script)

        # Auto-select genre-adaptive pacingMode unless explicitly overridden
        default_pacing = (
            "slow_dread"
            if domain in ("horror_folklore", "mystery_noir")
            else "fast_viral"
        )
        pacing_mode = (
            _clamp_choice(pacing_mode_override, VALID_PACING_MODES, default_pacing)
            if pacing_mode_override
            else default_pacing
        )

        # Attempt LLM art direction if key/Ollama configured
        llm_result = await _try_llm_story_plan(clean_script, llm_cfg)
        source_engine = "local_art_director"
        llm_data: Optional[Dict[str, Any]] = None
        if llm_result:
            llm_data, source_engine = llm_result

        era_label, style_palette, world_variations, default_prop_kind = _world_kits_for_domain(domain)
        cast = _build_unique_cast(clean_script, domain)

        # Merge validated LLM cast & palette if available
        if llm_data:
            style_palette = _clamp_choice(llm_data.get("stylePalette"), VALID_PALETTES, style_palette)
            if llm_data.get("eraLabel"):
                era_label = str(llm_data["eraLabel"])[:80]
            llm_cast = llm_data.get("cast")
            if isinstance(llm_cast, list) and len(llm_cast) >= 2:
                sanitized_cast = []
                for i, c in enumerate(llm_cast[:3]):
                    if not isinstance(c, dict):
                        continue
                    fb = cast[i % len(cast)]
                    sanitized_cast.append(
                        {
                            "id": str(c.get("id") or f"char_{i+1}"),
                            "name": str(c.get("name") or fb["name"])[:40],
                            "role": str(c.get("role") or fb["role"])[:24],
                            "bodyBuild": _clamp_choice(c.get("bodyBuild"), VALID_BODY_BUILDS, fb["bodyBuild"]),
                            "skinTone": _valid_hex(c.get("skinTone"), fb["skinTone"]),
                            "hairStyle": _clamp_choice(c.get("hairStyle"), VALID_HAIR_STYLES, fb["hairStyle"]),
                            "hairColor": _valid_hex(c.get("hairColor"), fb["hairColor"]),
                            "facialHair": _clamp_choice(c.get("facialHair"), VALID_FACIAL_HAIR, fb["facialHair"]),
                            "headgear": _clamp_choice(c.get("headgear"), VALID_HEADGEARS, fb["headgear"]),
                            "outfitStyle": _clamp_choice(c.get("outfitStyle"), VALID_OUTFITS, fb["outfitStyle"]),
                            "primaryColor": _valid_hex(c.get("primaryColor"), fb["primaryColor"]),
                            "secondaryColor": _valid_hex(c.get("secondaryColor"), fb["secondaryColor"]),
                            "accentColor": _valid_hex(c.get("accentColor"), fb["accentColor"]),
                            "heldProp": _clamp_choice(c.get("heldProp"), VALID_HELD_PROPS, fb["heldProp"]),
                            "rimLightColor": fb.get("rimLightColor", "#FFD08A"),
                        }
                    )
                if len(sanitized_cast) >= 2:
                    cast = sanitized_cast

        # Build 8–15 scenes
        beats = _split_script_into_scenes(clean_script, target_scenes=10)
        if llm_data and isinstance(llm_data.get("scenes"), list) and len(llm_data["scenes"]) >= 6:
            llm_scenes = [s for s in llm_data["scenes"][:15] if isinstance(s, dict) and s.get("narrationText")]
        else:
            llm_scenes = []

        scene_texts = [s["narrationText"] for s in llm_scenes] if llm_scenes else beats
        n_scenes = len(scene_texts)
        target_dur = max(30.0, min(70.0, float(target_duration_sec)))

        # Distribute scene durations proportionally by syllable count, bounded to 3.8–8.0s
        word_counts = [max(6, len(t.split())) for t in scene_texts]
        total_words = sum(word_counts)
        fps = 30

        scenes: List[Dict[str, Any]] = []
        cursor_sec = 0.0
        cursor_frame = 0

        for idx, text in enumerate(scene_texts):
            llm_sc = llm_scenes[idx] if idx < len(llm_scenes) else {}
            est_dur = round(max(3.6, min(8.2, target_dur * (word_counts[idx] / total_words))), 2)
            frame_count = max(90, int(round(est_dur * fps)))
            actual_dur = round(frame_count / float(fps), 3)
            start_sec = round(cursor_sec, 3)
            end_sec = round(cursor_sec + actual_dur, 3)

            var_terrain, var_backdrop = world_variations[idx % len(world_variations)]
            terrain = _clamp_choice(llm_sc.get("terrain"), VALID_TERRAINS, var_terrain)
            backdrop = _clamp_choice(llm_sc.get("backdrop"), VALID_BACKDROPS, var_backdrop)

            camera_move = _clamp_choice(
                llm_sc.get("cameraMove"),
                VALID_CAMERA_MOVES,
                VALID_CAMERA_MOVES[(idx + h) % len(VALID_CAMERA_MOVES)],
            )

            # Alternate featured cast naturally based on dramatic tone (antagonist on furious/conflict lines!)
            inferred_pose = _clamp_choice(
                llm_sc.get("pose"),
                VALID_POSES,
                _infer_pose_for_vietnamese_text(text, idx, n_scenes),
            )
            if inferred_pose in ("furious_purple_steam", "worried") and len(cast) >= 2:
                feat_id = cast[1]["id"]
                sec_id = cast[0]["id"]
            elif idx % 3 == 2 and len(cast) >= 3:
                feat_id = cast[2]["id"]
                sec_id = cast[0]["id"]
            else:
                feat_id = cast[0]["id"]
                sec_id = cast[1]["id"] if len(cast) > 1 else None

            if llm_sc.get("featuredCharacterId") and any(c["id"] == llm_sc["featuredCharacterId"] for c in cast):
                feat_id = llm_sc["featuredCharacterId"]

            # Build acting cues triggered 2 frames BEFORE dramatic mid-scene beat!
            mid_trigger = round(actual_dur * 0.28, 3)
            acting_cues = [
                {
                    "characterId": feat_id,
                    "pose": "neutral" if idx == 0 else "explaining",
                    "triggerSec": 0.0,
                    "leadFrames": 2,
                },
                {
                    "characterId": feat_id,
                    "pose": inferred_pose,
                    "triggerSec": mid_trigger,
                    "leadFrames": 2,
                },
            ]
            if sec_id:
                if domain == "horror_folklore" or pacing_mode == "slow_dread":
                    sec_pose = "terrified_pale" if inferred_pose == "terrified_pale" else "worried" if inferred_pose in ("shocked_sweat", "pointing") else "thinking"
                else:
                    sec_pose = "furious_purple_steam" if inferred_pose == "smug" else "worried" if inferred_pose == "pointing" else "neutral"
                acting_cues.append(
                    {
                        "characterId": sec_id,
                        "pose": sec_pose,
                        "triggerSec": round(actual_dur * 0.35, 3),
                        "leadFrames": 2,
                    }
                )

            # Custom contextual 3D Vietnamese prop tailored to this scene's text
            prop_kind = _clamp_choice(
                llm_sc.get("propKind"),
                VALID_PROP_KINDS,
                default_prop_kind if idx % 2 == 0 else VALID_PROP_KINDS[(idx + h) % len(VALID_PROP_KINDS)],
            )
            prop_headline = str(llm_sc.get("propHeadline") or _extract_prop_headline(text))[:46]
            prop_spec = {
                "kind": prop_kind,
                "headline": prop_headline,
                "subtitle": era_label[:30],
                "accentColor": cast[0]["accentColor"],
                "placement": ("midground", "hero_pedestal", "foreground")[idx % 3],
            }

            # Motivated SFX trigger
            sfx_type = _clamp_choice(
                llm_sc.get("sfxType"),
                VALID_SFX,
                "horror_sting"
                if (pacing_mode == "slow_dread" and inferred_pose in ("terrified_pale", "shocked_sweat"))
                else "creak"
                if (pacing_mode == "slow_dread" and idx % 2 == 0)
                else "heartbeat"
                if pacing_mode == "slow_dread"
                else "impact"
                if inferred_pose in ("furious_purple_steam", "shocked_sweat")
                else "paper_flip"
                if prop_kind in ("newspaper", "scroll", "document")
                else "alarm"
                if prop_kind == "warning_sign"
                else "pop"
                if inferred_pose in ("smug", "celebrating")
                else "whoosh",
            )

            # Parse strict narrator vs character dialogue segments (auto-detects Vietnamese quotes!)
            speech_segments = sanitize_speech_segments(
                llm_sc.get("speechSegments"),
                text,
                cast,
                feat_id,
                sec_id,
            )
            dialogue_speakers = [
                str(s["speakerCharacterId"])
                for s in speech_segments
                if s.get("kind") == "dialogue" and s.get("speakerCharacterId")
            ]

            prev_shot = scenes[-1].get("shotType") if scenes else None
            prev_actors = scenes[-1].get("actionActors") or [] if scenes else []
            inf_shot, inf_cont, inf_actors, inf_particles, inf_sfx = _infer_phase_c_shot_and_action(
                text, idx, n_scenes, domain, prev_shot, prev_actors
            )
            shot_type = _clamp_choice(llm_sc.get("shotType"), VALID_SHOT_TYPES, inf_shot)
            # If a character speaks direct quoted dialogue, ensure we cut to `character_beat` with speaker on screen!
            if dialogue_speakers and shot_type != "character_beat":
                shot_type = "character_beat"
            if dialogue_speakers:
                primary_spk = dialogue_speakers[0]
                if primary_spk != feat_id:
                    sec_id = feat_id
                    feat_id = primary_spk
                if len(dialogue_speakers) > 1 and dialogue_speakers[1] != feat_id:
                    sec_id = dialogue_speakers[1]
                # Ensure acting cues reference the mounted featured character
                for ac in acting_cues:
                    if ac["characterId"] not in (feat_id, sec_id):
                        ac["characterId"] = feat_id

            # Assign natural directional eye-gaze targets for living silent acting!
            for ac_i, ac in enumerate(acting_cues):
                if not ac.get("gazeTarget"):
                    if dialogue_speakers and sec_id:
                        ac["gazeTarget"] = "right" if ac["characterId"] == feat_id else "left"
                    elif ac.get("pose") in ("thinking", "worried"):
                        ac["gazeTarget"] = "down" if ac_i == 0 else "left"
                    elif ac.get("pose") in ("pointing", "explaining"):
                        ac["gazeTarget"] = "prop" if ac_i == 0 else "camera"
                    else:
                        ac["gazeTarget"] = "camera"

            captions, visemes = _estimate_scene_captions_and_visemes(
                text, start_sec, actual_dur, feat_id, speech_segments=speech_segments, cast=cast
            )
            custom_svg = sanitize_custom_svg(llm_sc.get("customSvgProp"))

            continuity = _clamp_choice(llm_sc.get("continuity"), VALID_CONTINUITY, inf_cont)
            action_actors = sanitize_action_actors(llm_sc.get("actionActors")) or inf_actors
            particles = sanitize_particles(llm_sc.get("particles")) or inf_particles
            custom_3d_blocks = sanitize_custom_3d_blocks(llm_sc.get("custom3DBlocks"))
            custom_svg_layers = sanitize_custom_svg_scenery_layers(llm_sc.get("customSvgSceneryLayers"))
            if not custom_3d_blocks and not custom_svg_layers:
                auto_blocks, auto_layers, auto_extra_actors = _infer_custom_any_topic_scenery(clean_script, text)
                if auto_blocks or auto_layers:
                    custom_3d_blocks = auto_blocks
                    custom_svg_layers = auto_layers
                    if auto_extra_actors and not action_actors:
                        action_actors = auto_extra_actors
                        if shot_type == "character_beat" and idx % 2 == 0 and not dialogue_speakers:
                            shot_type = "action_sequence"
            # Phase D1 contextual multi-SFX & continuous crossfaded ambience bed!
            ambience_bed = _clamp_choice(
                llm_sc.get("ambienceBed"),
                VALID_AMBIENCE_BEDS,
                infer_ambience_bed_for_scene(text, domain, terrain, backdrop),
            )
            default_music_mood = (
                "horror_dread"
                if (pacing_mode == "slow_dread" or domain == "horror_folklore")
                else "mystery_tension"
                if domain == "mystery_noir"
                else "science_wonder"
                if domain == "science_space"
                else "historical_epic"
                if "historical" in domain
                else "drama_cinematic"
            )
            music_mood = _clamp_choice(llm_sc.get("musicMood"), VALID_MUSIC_MOODS, default_music_mood)

            sfx_cues = sanitize_sfx_cues(llm_sc.get("sfxCues"))
            if not sfx_cues:
                sfx_cues = infer_vietnamese_foley_cues(text, domain=domain, pacing_mode=pacing_mode)
            if inf_sfx and not any(c.get("type") == inf_sfx for c in sfx_cues):
                sfx_cues.insert(0, {"type": inf_sfx, "offsetSec": round(mid_trigger, 3), "volume": 0.68, "pan": 0.0})
            if llm_sc.get("sfxType") and not llm_sc.get("sfxCues"):
                sfx_cues = [
                    {
                        "type": _clamp_choice(llm_sc.get("sfxType"), VALID_SFX, "whoosh_soft_air"),
                        "offsetSec": round(mid_trigger, 3),
                        "volume": 0.6,
                        "pan": 0.0,
                    }
                ]
            primary_sfx = sfx_cues[0] if sfx_cues else {"type": "whoosh_soft_air", "offsetSec": round(mid_trigger, 3), "volume": 0.45}

            punch_at = (
                round(mid_trigger, 3)
                if inferred_pose in ("terrified_pale", "shocked_sweat", "furious_purple_steam", "pointing")
                else None
            )

            scenes.append(
                {
                    "sceneIndex": idx,
                    "title": str(llm_sc.get("title") or f"Cảnh {idx + 1}: {prop_headline[:26]}"),
                    "narrationText": text,
                    "speechSegments": speech_segments,
                    "startSec": start_sec,
                    "endSec": end_sec,
                    "durationSec": actual_dur,
                    "startFrame": cursor_frame,
                    "endFrame": cursor_frame + frame_count,
                    "worldSpec": {
                        "terrain": terrain,
                        "backdrop": backdrop,
                        "stylePalette": style_palette,
                        "eraLabel": era_label,
                        "moodSummary": f"{domain} · {terrain} + {backdrop}",
                        "seed": (h + idx * 97) % 100000,
                    },
                    "shotType": shot_type,
                    "continuity": continuity,
                    "cameraMove": camera_move,
                    "cameraSeed": idx + 1,
                    "cameraPunchAtSec": punch_at,
                    "featuredCharacterId": feat_id if shot_type == "character_beat" else None,
                    "secondaryCharacterId": sec_id if shot_type == "character_beat" else None,
                    "actingCues": acting_cues,
                    "actionActors": action_actors,
                    "particles": particles,
                    "custom3DBlocks": custom_3d_blocks,
                    "customSvgSceneryLayers": custom_svg_layers,
                    "propSpec": prop_spec,
                    "customSvgProp": custom_svg,
                    "ambienceBed": ambience_bed,
                    "musicMood": music_mood,
                    "sfxCues": sfx_cues,
                    "sfxCue": primary_sfx,
                    "captions": captions,
                    "visemes": visemes,
                }
            )
            cursor_sec = end_sec
            cursor_frame += frame_count

        first_line = clean_script.split("\n")[0].strip()
        title = str((llm_data or {}).get("title") or " ".join(first_line.split()[:8]))[:72]

        return {
            "storyId": f"story25d_{uuid.uuid4().hex[:10]}",
            "title": title,
            "genre": domain,
            "eraLabel": era_label,
            "stylePalette": style_palette,
            "pacingMode": pacing_mode,
            "sourceEngine": source_engine,
            "ttsEngineUsed": "none",
            "fps": fps,
            "width": 1080,
            "height": 1920,
            "totalDurationSec": round(cursor_sec, 3),
            "totalFrames": cursor_frame,
            "audioUrl": None,
            "cast": cast,
            "worldSpec": scenes[0]["worldSpec"],
            "scenes": scenes,
        }

    def import_and_repair_director_json(
        self,
        raw_text: str,
        pacing_mode_override: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], List[str]]:
        """
        Zero-Budget AI Bridge Importer:
        Strips markdown code fences and surrounding prose from any pasted free-LLM
        JSON response (Gemini / Claude / ChatGPT), validates every field, repairs
        omissions gracefully, and strictly sanitizes all `customSvgProp` entries.
        """
        warnings: List[str] = []
        txt = (raw_text or "").strip()
        if not txt:
            raise ValueError("Vui lòng dán nội dung JSON từ AI trước khi Import.")

        # Strip ```json ... ``` markdown fences if present
        fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", txt, flags=re.IGNORECASE)
        if fence_match:
            txt = fence_match.group(1).strip()

        # Extract outermost JSON object `{ ... }`
        first_brace = txt.find("{")
        last_brace = txt.rfind("}")
        if first_brace == -1 or last_brace <= first_brace:
            raise ValueError("Không tìm thấy khối JSON hợp lệ `{...}` trong văn bản đã dán.")
        json_slice = txt[first_brace : last_brace + 1]

        try:
            raw_obj = json.loads(json_slice)
        except json.JSONDecodeError as exc:
            # Attempt gentle repair of trailing commas before `}` or `]`
            repaired = re.sub(r",\s*([}\]])", r"\1", json_slice)
            try:
                raw_obj = json.loads(repaired)
                warnings.append("Đã tự động sửa dấu phẩy thừa trong JSON.")
            except json.JSONDecodeError:
                raise ValueError(f"JSON không hợp lệ: {exc.msg} (line {exc.lineno}, col {exc.colno})")

        if not isinstance(raw_obj, dict):
            raise ValueError("JSON gốc phải là một object `{...}`.")

        raw_scenes = raw_obj.get("scenes")
        if not isinstance(raw_scenes, list) or len(raw_scenes) == 0:
            raise ValueError("JSON thiếu mảng `scenes` hoặc danh sách cảnh rỗng.")

        # Detect fallback domain from combined scene narration
        combined_text = " ".join(str(s.get("narrationText") or s.get("narration") or "") for s in raw_scenes if isinstance(s, dict))
        domain = str(raw_obj.get("genre") or _detect_story_domain(combined_text)["domain"])
        era_default, pal_default, world_vars, prop_default = _world_kits_for_domain(domain)

        style_palette = _clamp_choice(raw_obj.get("stylePalette"), VALID_PALETTES, pal_default)
        era_label = str(raw_obj.get("eraLabel") or era_default)[:80]
        default_pacing = "slow_dread" if ("horror" in domain or style_palette in ("horror_eerie", "mystery_noir")) else "fast_viral"
        pacing_mode = _clamp_choice(
            pacing_mode_override or raw_obj.get("pacingMode"),
            VALID_PACING_MODES,
            default_pacing,
        )

        # Validate & repair cast
        fallback_cast = _build_unique_cast(combined_text or era_label, domain if domain in ("historical_ancient", "historical_modern", "science_space", "horror_folklore", "mystery_noir", "business_drama") else "horror_folklore")
        raw_cast = raw_obj.get("cast")
        cast: List[Dict[str, Any]] = []
        if isinstance(raw_cast, list) and len(raw_cast) > 0:
            for i, c in enumerate(raw_cast[:4]):
                if not isinstance(c, dict):
                    continue
                fb = fallback_cast[i % len(fallback_cast)]
                cast.append(
                    {
                        "id": str(c.get("id") or f"char_{i + 1}"),
                        "name": str(c.get("name") or fb["name"])[:44],
                        "role": str(c.get("role") or fb["role"])[:28],
                        "entityType": _clamp_choice(c.get("entityType"), VALID_ENTITY_TYPES, fb.get("entityType", "human")),
                        "bodyBuild": _clamp_choice(c.get("bodyBuild"), VALID_BODY_BUILDS, fb["bodyBuild"]),
                        "skinTone": _valid_hex(c.get("skinTone"), fb["skinTone"]),
                        "hairStyle": _clamp_choice(c.get("hairStyle"), VALID_HAIR_STYLES, fb["hairStyle"]),
                        "hairColor": _valid_hex(c.get("hairColor"), fb["hairColor"]),
                        "facialHair": _clamp_choice(c.get("facialHair"), VALID_FACIAL_HAIR, fb["facialHair"]),
                        "headgear": _clamp_choice(c.get("headgear"), VALID_HEADGEARS, fb["headgear"]),
                        "outfitStyle": _clamp_choice(c.get("outfitStyle"), VALID_OUTFITS, fb["outfitStyle"]),
                        "primaryColor": _valid_hex(c.get("primaryColor"), fb["primaryColor"]),
                        "secondaryColor": _valid_hex(c.get("secondaryColor"), fb["secondaryColor"]),
                        "accentColor": _valid_hex(c.get("accentColor"), fb["accentColor"]),
                        "heldProp": _clamp_choice(c.get("heldProp"), VALID_HELD_PROPS, fb["heldProp"]),
                        "rimLightColor": _valid_hex(c.get("rimLightColor"), fb.get("rimLightColor", "#FFD08A")),
                    }
                )
        if not cast:
            cast = fallback_cast
            warnings.append("JSON thiếu mảng `cast` — đã tự động sinh dàn nhân vật tương ứng.")

        cast_ids = [c["id"] for c in cast]
        fps = 30
        cursor_frame = 0
        scenes: List[Dict[str, Any]] = []

        for idx, rs in enumerate(raw_scenes[:18]):
            if not isinstance(rs, dict):
                continue
            narration = str(rs.get("narrationText") or rs.get("narration") or f"Cảnh {idx + 1}.").strip()
            dur_raw = float(rs.get("durationSec") or max(3.5, min(7.5, len(narration.split()) * 0.34)))
            frame_count = max(75, int(round(dur_raw * fps)))
            actual_dur = round(frame_count / float(fps), 3)
            start_sec = round(cursor_frame / float(fps), 3)
            end_sec = round((cursor_frame + frame_count) / float(fps), 3)

            ws_in = rs.get("worldSpec") if isinstance(rs.get("worldSpec"), dict) else {}
            vt, vb = world_vars[idx % len(world_vars)]
            terrain = _clamp_choice(ws_in.get("terrain") or rs.get("terrain"), VALID_TERRAINS, vt)
            backdrop = _clamp_choice(ws_in.get("backdrop") or rs.get("backdrop"), VALID_BACKDROPS, vb)
            sc_pal = _clamp_choice(ws_in.get("stylePalette") or rs.get("stylePalette"), VALID_PALETTES, style_palette)

            feat_id = str(rs.get("featuredCharacterId") or cast_ids[0])
            if feat_id not in cast_ids:
                feat_id = cast_ids[0]
            sec_raw = rs.get("secondaryCharacterId")
            sec_id = str(sec_raw) if (sec_raw and str(sec_raw) in cast_ids and str(sec_raw) != feat_id) else None

            cam_move = _clamp_choice(rs.get("cameraMove"), VALID_CAMERA_MOVES, VALID_CAMERA_MOVES[idx % len(VALID_CAMERA_MOVES)])

            # Parse acting cues (repairing leadFrames = 2 & optional gazeTarget)
            raw_cues = rs.get("actingCues")
            acting_cues: List[Dict[str, Any]] = []
            if isinstance(raw_cues, list) and raw_cues:
                for cue in raw_cues:
                    if not isinstance(cue, dict):
                        continue
                    cid = str(cue.get("characterId") or feat_id)
                    if cid not in cast_ids:
                        cid = feat_id
                    cue_item: Dict[str, Any] = {
                        "characterId": cid,
                        "pose": _clamp_choice(cue.get("pose"), VALID_POSES, "neutral"),
                        "triggerSec": round(max(0.0, float(cue.get("triggerSec") or 0.0)), 3),
                        "leadFrames": int(cue.get("leadFrames") if cue.get("leadFrames") is not None else 2),
                    }
                    if cue.get("gazeTarget"):
                        cue_item["gazeTarget"] = _clamp_choice(cue.get("gazeTarget"), VALID_GAZE_TARGETS, "camera")
                    acting_cues.append(cue_item)
            else:
                pose_val = _clamp_choice(rs.get("pose"), VALID_POSES, _infer_pose_for_vietnamese_text(narration, idx, len(raw_scenes)))
                acting_cues = [
                    {"characterId": feat_id, "pose": "neutral", "triggerSec": 0.0, "leadFrames": 2, "gazeTarget": "camera"},
                    {"characterId": feat_id, "pose": pose_val, "triggerSec": round(actual_dur * 0.28, 3), "leadFrames": 2, "gazeTarget": "camera"},
                ]

            # Dynamic 3D prop & sanitized inline customSvgProp
            ps_in = rs.get("propSpec") if isinstance(rs.get("propSpec"), dict) else None
            prop_spec = None
            if ps_in:
                prop_spec = {
                    "kind": _clamp_choice(ps_in.get("kind"), VALID_PROP_KINDS, prop_default),
                    "headline": str(ps_in.get("headline") or _extract_prop_headline(narration))[:46],
                    "subtitle": str(ps_in.get("subtitle") or era_label)[:30],
                    "accentColor": _valid_hex(ps_in.get("accentColor"), cast[0]["accentColor"]),
                    "placement": ps_in.get("placement") if ps_in.get("placement") in ("foreground", "midground", "hero_pedestal") else "midground",
                }
            elif rs.get("propHeadline") or rs.get("propKind"):
                prop_spec = {
                    "kind": _clamp_choice(rs.get("propKind"), VALID_PROP_KINDS, prop_default),
                    "headline": str(rs.get("propHeadline") or _extract_prop_headline(narration))[:46],
                    "subtitle": era_label[:30],
                    "accentColor": cast[0]["accentColor"],
                    "placement": "midground",
                }

            raw_svg = rs.get("customSvgProp")
            custom_svg = sanitize_custom_svg(raw_svg) if raw_svg else None
            if raw_svg and not custom_svg:
                warnings.append(f"Cảnh {idx + 1}: `customSvgProp` bị loại bỏ do không phải thẻ `<svg>` hợp lệ.")

            ambience_bed = _clamp_choice(
                rs.get("ambienceBed"),
                VALID_AMBIENCE_BEDS,
                infer_ambience_bed_for_scene(narration, domain, terrain, backdrop),
            )
            default_mm = "horror_dread" if (pacing_mode == "slow_dread" or "horror" in domain) else "drama_cinematic"
            music_mood = _clamp_choice(rs.get("musicMood") or raw_obj.get("musicMood"), VALID_MUSIC_MOODS, default_mm)

            sfx_in = rs.get("sfxCue") if isinstance(rs.get("sfxCue"), dict) else None
            legacy_cue = None
            if sfx_in or rs.get("sfxType"):
                legacy_cue = {
                    "type": _clamp_choice((sfx_in or {}).get("type") or rs.get("sfxType"), VALID_SFX, "whoosh_soft_air"),
                    "offsetSec": round(float((sfx_in or {}).get("offsetSec") or actual_dur * 0.25), 3),
                    "volume": float((sfx_in or {}).get("volume") or 0.58),
                }
            sfx_cues = sanitize_sfx_cues(rs.get("sfxCues"), fallback_legacy_cue=legacy_cue)
            if not sfx_cues:
                sfx_cues = infer_vietnamese_foley_cues(narration, domain=domain, pacing_mode=pacing_mode)
            sfx_cue = sfx_cues[0] if sfx_cues else {"type": "whoosh_soft_air", "offsetSec": round(actual_dur * 0.25, 3), "volume": 0.48}

            shot_type = _clamp_choice(rs.get("shotType"), VALID_SHOT_TYPES, "character_beat")
            continuity = _clamp_choice(rs.get("continuity"), VALID_CONTINUITY, "fresh")
            action_actors = sanitize_action_actors(rs.get("actionActors"), warnings)
            particles = sanitize_particles(rs.get("particles"))
            custom_3d_blocks = sanitize_custom_3d_blocks(rs.get("custom3DBlocks"), warnings)
            custom_svg_layers = sanitize_custom_svg_scenery_layers(rs.get("customSvgSceneryLayers"), warnings)
            cam_target_override = (
                _clamp_vec3(rs.get("cameraTargetOverride"), [0.0, 1.0, 0.0], -24.0, 24.0)
                if rs.get("cameraTargetOverride") is not None
                else None
            )

            # Respect explicit null featuredCharacterId on non-character shots!
            feat_raw = rs.get("featuredCharacterId")
            if feat_raw is None and shot_type != "character_beat":
                feat_id_out: Optional[str] = None
            else:
                feat_id_out = feat_id

            speech_segments = sanitize_speech_segments(
                rs.get("speechSegments"),
                narration,
                cast,
                feat_id_out or feat_id,
                sec_id,
            )
            # Re-hydrate narrationText from speechSegments if JSON provided speechSegments without narrationText
            if not rs.get("narrationText") and not rs.get("narration") and speech_segments:
                narration = " ".join(s["text"] for s in speech_segments).strip()

            captions, visemes = _estimate_scene_captions_and_visemes(
                narration,
                start_sec,
                actual_dur,
                feat_id_out or feat_id,
                speech_segments=speech_segments,
                cast=cast,
            )

            cam_punch_at = (
                round(max(0.0, float(rs["cameraPunchAtSec"])), 3)
                if rs.get("cameraPunchAtSec") is not None
                else None
            )

            scenes.append(
                {
                    "sceneIndex": idx,
                    "title": str(rs.get("title") or f"Cảnh {idx + 1}")[:64],
                    "narrationText": narration,
                    "speechSegments": speech_segments,
                    "startSec": start_sec,
                    "endSec": end_sec,
                    "durationSec": actual_dur,
                    "startFrame": cursor_frame,
                    "endFrame": cursor_frame + frame_count,
                    "worldSpec": {
                        "terrain": terrain,
                        "backdrop": backdrop,
                        "stylePalette": sc_pal,
                        "eraLabel": era_label,
                        "moodSummary": str(ws_in.get("moodSummary") or f"{domain} · {terrain} + {backdrop}")[:80],
                        "seed": int(ws_in.get("seed") or (idx + 1) * 137),
                    },
                    "shotType": shot_type,
                    "continuity": continuity,
                    "cameraMove": cam_move,
                    "cameraSeed": int(rs.get("cameraSeed") or idx + 1),
                    "cameraTargetOverride": cam_target_override,
                    "cameraPunchAtSec": cam_punch_at,
                    "featuredCharacterId": feat_id_out,
                    "secondaryCharacterId": sec_id if feat_id_out else None,
                    "actingCues": acting_cues,
                    "actionActors": action_actors,
                    "particles": particles,
                    "custom3DBlocks": custom_3d_blocks,
                    "customSvgSceneryLayers": custom_svg_layers,
                    "propSpec": prop_spec,
                    "customSvgProp": custom_svg,
                    "ambienceBed": ambience_bed,
                    "musicMood": music_mood,
                    "sfxCues": sfx_cues,
                    "sfxCue": sfx_cue,
                    "captions": captions,
                    "visemes": visemes,
                }
            )
            cursor_frame += frame_count

        if not scenes:
            raise ValueError("Không có cảnh hợp lệ nào trong JSON đã dán.")

        manifest = {
            "storyId": f"story25d_import_{uuid.uuid4().hex[:8]}",
            "title": str(raw_obj.get("title") or "Kịch bản 2.5D Imported")[:72],
            "genre": domain,
            "eraLabel": era_label,
            "stylePalette": style_palette,
            "pacingMode": pacing_mode,
            "sourceEngine": "free_ai_bridge_import",
            "ttsEngineUsed": "none",
            "fps": fps,
            "width": 1080,
            "height": 1920,
            "totalDurationSec": round(cursor_frame / float(fps), 3),
            "totalFrames": cursor_frame,
            "audioUrl": None,
            "cast": cast,
            "worldSpec": scenes[0]["worldSpec"],
            "scenes": scenes,
        }
        return manifest, warnings

    def regenerate_scene(
        self,
        manifest: Dict[str, Any],
        scene_index: int,
        camera_move: Optional[str] = None,
        pose: Optional[str] = None,
        terrain: Optional[str] = None,
        backdrop: Optional[str] = None,
        prop_headline: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Regenerates ONE individual scene (fresh angle, seed, pose, or world variation)."""
        scenes = manifest.get("scenes") or []
        if scene_index < 0 or scene_index >= len(scenes):
            raise ValueError(f"scene_index {scene_index} out of range (0..{len(scenes)-1})")

        sc = dict(scenes[scene_index])
        new_seed = int(sc.get("cameraSeed", scene_index + 1)) + 1
        sc["cameraSeed"] = new_seed

        # Cycle to a fresh camera move unless user picked one explicitly
        if camera_move and camera_move in VALID_CAMERA_MOVES:
            sc["cameraMove"] = camera_move
        else:
            cur_idx = VALID_CAMERA_MOVES.index(sc.get("cameraMove", "orbit")) if sc.get("cameraMove") in VALID_CAMERA_MOVES else 0
            sc["cameraMove"] = VALID_CAMERA_MOVES[(cur_idx + 1) % len(VALID_CAMERA_MOVES)]

        ws = dict(sc.get("worldSpec") or manifest.get("worldSpec") or {})
        ws["seed"] = int(ws.get("seed", 100)) + 31
        if terrain and terrain in VALID_TERRAINS:
            ws["terrain"] = terrain
        if backdrop and backdrop in VALID_BACKDROPS:
            ws["backdrop"] = backdrop
        sc["worldSpec"] = ws

        if pose and pose in VALID_POSES:
            feat_id = sc.get("featuredCharacterId")
            cues = list(sc.get("actingCues") or [])
            if cues:
                cues[-1] = {**cues[-1], "characterId": feat_id, "pose": pose, "leadFrames": 2}
            else:
                cues = [{"characterId": feat_id, "pose": pose, "triggerSec": 0.2, "leadFrames": 2}]
            sc["actingCues"] = cues

        prop = dict(sc.get("propSpec") or {"kind": "document", "headline": "BÍ MẬT", "placement": "midground"})
        if prop_headline is not None and prop_headline.strip():
            prop["headline"] = prop_headline.strip().upper()[:46]
        else:
            placements = ("foreground", "midground", "hero_pedestal")
            cur_p = placements.index(prop.get("placement", "midground")) if prop.get("placement") in placements else 0
            prop["placement"] = placements[(cur_p + 1) % len(placements)]
        sc["propSpec"] = prop

        updated = dict(manifest)
        new_scenes = list(scenes)
        new_scenes[scene_index] = sc
        updated["scenes"] = new_scenes
        return updated
