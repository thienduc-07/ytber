"""
Engine V7 Infinite 3D Hybrid Declarative Schemas (`backend/director_v7/schemas.py`).

ZERO hardcoded themes: every location and 3D model on earth is composed purely from:
  - Tier 1: 5 Physical Topologies (`enclosed_box`, `open_horizon`, `corridor_tunnel`,
            `aerial_void`, `windowed_interior`)
  - Tier 2: Procedural Surfaces (15 patterns + `custom_svg` + `decalSvg`) & Atmosphere
  - Tier 3: Infinite 3D Objects (`box`, `rounded_box`, `cylinder`, `capsule`, `sphere`,
            `cone`, `torus`, `arch`, `truss_beam`, `tube_spline`, `curved_ribbon`,
            `extrude_svg`, `plane_svg`) + GPU Instancing (`grid`, `along_path`, `scatter`)
  - Tier 4: 5 Universal Modifiers (`flex_bend`, `crack_spread`, `force_arrows_3d`,
            `scale_ruler_compare`, `diegetic_screen`)
  - Expressive 2D-in-3D Characters (`twoHandAction`, `faceTint`, `customHeadgearSvg`)
  - 7-Shot 3D Camera Director + Full Backward Adapter (`convert_v6_to_v7_storyboard`)
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Any, Dict, List, Literal, Optional, Tuple, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.core.json_extractor import (
    as_dict,
    as_list,
    normalize_named_collection_to_list,
    normalize_palette_to_dict,
    parse_position_3d,
    safe_float,
)
from backend.director_v7.aspect import (
    align_aspect_and_dimensions,
    extract_explicit_aspect_ratio,
    infer_aspect_ratio_from_dimensions,
)

Vec3 = Tuple[float, float, float]

TopologyTypeV7 = Literal[
    "enclosed_box",
    "open_horizon",
    "corridor_tunnel",
    "aerial_void",
    "windowed_interior",
]

CeilingStyleV7 = Literal["flat", "arched", "truss_beams", "domed", "open_rafters"]
GroundStyleV7 = Literal["flat", "rolling_hills", "water_ripples", "road_marked"]
HorizonProfileV7 = Literal["none", "mountains", "city_skyline", "sand_dunes", "coastline", "forest"]

SurfacePatternV7 = Literal[
    "solid",
    "tiles",
    "wood_planks",
    "bricks",
    "metal_panels",
    "concrete_stripes",
    "road_asphalt",
    "water_ripples",
    "grass_field",
    "sand_dunes",
    "stone_blocks",
    "striped_awning",
    "circuit_grid",
    "organic_membrane",
    "custom_svg",
]

AmbientParticleV7 = Literal[
    "none", "dust", "rain", "snow", "bubbles", "embers", "stars", "pollen"
]

PartShapeV7 = Literal[
    "box",
    "rounded_box",
    "cylinder",
    "capsule",
    "sphere",
    "cone",
    "torus",
    "arch",
    "truss_beam",
    "tube_spline",
    "curved_ribbon",
    "extrude_svg",
    "plane_svg",
]

ModifierKindV7 = Literal[
    "flex_bend",
    "crack_spread",
    "force_arrows_3d",
    "scale_ruler_compare",
    "diegetic_screen",
]

FaceTintV7 = Literal["normal", "pale_blue", "sick_green", "blush_red"]

ExpressionV7 = Literal[
    "calm_smile",
    "smug_half_lid",
    "wide_shock",
    "nervous_wavy",
    "angry_brow",
    "happy_arc",
    "open_gasp",
    "speaking",
    "smug",
    "serious",
    "shocked",
    "pain",
    "panic",
    "relieved",
]

TwoHandActionKindV7 = Literal[
    "none",
    "twirl_prop",
    "bend_and_snap_back",
    "snap_in_half",
    "hold_and_squeeze",
    "present_board",
    "pass_to_character",
    "count_fingers",
]

GroupReactionV7 = Literal[
    "none", "gasp_look_up", "count_123", "cheer_jump", "murmur"
]

ShotTypeV7 = Literal[
    "crane_wide_3d",
    "macro_detail_3d",
    "diegetic_screen_push",
    "explainer_diagram_3d",
    "scale_compare_3d",
    "metaphor_aerial_3d",
    "character_two_hand_demo",
    "character_reaction",
    "split_screen_vs",
]

PURE_CHARACTER_SHOT_TYPES = frozenset({"character_reaction"})
SPATIAL_MECHANISM_SHOT_TYPES = frozenset(
    {
        "crane_wide_3d",
        "macro_detail_3d",
        "diegetic_screen_push",
        "explainer_diagram_3d",
        "scale_compare_3d",
        "metaphor_aerial_3d",
        "character_two_hand_demo",
        "split_screen_vs",
    }
)


class SurfaceSpecV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    pattern: SurfacePatternV7 = "solid"
    baseColor: str = "#CBD5E1"
    accentColor: str = "#64748B"
    scale: float = Field(default=1.0, ge=0.1, le=20.0)
    roughness: float = Field(default=0.75, ge=0.0, le=1.0)
    svgMarkup: Optional[str] = None
    decalSvg: Optional[str] = None


class OpeningSpecV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    wall: Literal["back", "left", "right", "front"] = "back"
    shape: Literal["rect", "oval", "arch"] = "rect"
    position: List[float] = Field(default_factory=lambda: [0.0, 2.2])
    size: List[float] = Field(default_factory=lambda: [2.4, 2.0])
    frameColor: str = "#1E293B"
    mullions: int = Field(default=2, ge=0, le=8)


class FloatingElementSpecV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    kind: Literal["cloud", "island", "planet", "bubble", "cell", "molecule", "debris"] = "cloud"
    count: int = Field(default=12, ge=1, le=60)
    color: str = "#E0F2FE"
    accentColor: str = "#38BDF8"
    spread: List[float] = Field(default_factory=lambda: [24.0, 12.0, 26.0])
    speed: float = 0.6
    seed: int = 42


class AtmosphereSpecV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    skyTop: str = "#1D4ED8"
    skyHorizon: str = "#7DD3FC"
    skyBottom: str = "#E0F2FE"
    fogColor: str = "#93C5FD"
    fogDensity: float = Field(default=0.008, ge=0.0, le=0.12)
    sunDirection: List[float] = Field(default_factory=lambda: [8.0, 14.0, 10.0])
    sunColor: str = "#FFF7ED"
    sunIntensity: float = Field(default=1.55, ge=0.2, le=4.0)
    hemiSkyColor: str = "#E0F2FE"
    hemiGroundColor: str = "#334155"
    ambientParticles: AmbientParticleV7 = "none"
    particleColor: str = "#FFFFFF"
    particleOpacity: float = Field(default=0.22, ge=0.0, le=0.5)


class TopologySpecV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: TopologyTypeV7 = "enclosed_box"
    dimensions: List[float] = Field(default_factory=lambda: [16.0, 8.0, 18.0])
    ceilingStyle: CeilingStyleV7 = "truss_beams"
    groundStyle: GroundStyleV7 = "flat"
    heightNoise: float = Field(default=0.0, ge=0.0, le=3.0)
    horizonProfile: HorizonProfileV7 = "none"
    openings: List[OpeningSpecV7] = Field(default_factory=list)
    bayCount: int = Field(default=7, ge=2, le=20)
    bayLength: float = Field(default=3.2, ge=1.2, le=12.0)
    floorSurface: SurfaceSpecV7 = Field(
        default_factory=lambda: SurfaceSpecV7(pattern="concrete_stripes", baseColor="#5B7B8C", accentColor="#FACC15")
    )
    wallSurface: SurfaceSpecV7 = Field(
        default_factory=lambda: SurfaceSpecV7(pattern="metal_panels", baseColor="#234876", accentColor="#1E3A5F")
    )
    ceilingSurface: SurfaceSpecV7 = Field(
        default_factory=lambda: SurfaceSpecV7(pattern="metal_panels", baseColor="#162B4D", accentColor="#0F1D36")
    )
    floatingElements: List[FloatingElementSpecV7] = Field(default_factory=list)
    exteriorScrollSpeed: float = Field(default=3.0, ge=0.0, le=30.0)
    exteriorSkyTop: str = "#0EA5E9"
    exteriorSkyHorizon: str = "#E0F2FE"
    exteriorGroundColor: str = "#22C55E"


class ObjectPartV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: Optional[str] = None
    shape: PartShapeV7 = "box"
    position: List[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    rotation: List[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    scale: List[float] = Field(default_factory=lambda: [1.0, 1.0, 1.0])
    color: str = "#E2E8F0"
    accentColor: Optional[str] = None
    surface: Optional[SurfaceSpecV7] = None
    svgPath: Optional[str] = None
    svgMarkup: Optional[str] = None
    depth: float = Field(default=0.35, ge=0.02, le=10.0)
    bevel: float = Field(default=0.03, ge=0.0, le=0.5)
    points: Optional[List[List[float]]] = None  # For `tube_spline` / `curved_ribbon`
    radius: float = Field(default=0.14, ge=0.01, le=4.0)
    outline: bool = True
    castShadow: bool = True
    receiveShadow: bool = True
    flexRole: Optional[Literal["none", "left_wing", "right_wing", "beam", "rod"]] = "none"


class InstanceRuleV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    mode: Literal["grid", "along_path", "scatter"] = "grid"
    rows: int = Field(default=2, ge=1, le=20)
    cols: int = Field(default=4, ge=1, le=20)
    spacingX: float = 3.0
    spacingZ: float = 3.0
    count: int = Field(default=8, ge=1, le=80)
    pathPoints: Optional[List[List[float]]] = None
    areaSize: List[float] = Field(default_factory=lambda: [18.0, 0.0, 18.0])
    minScale: float = 0.85
    maxScale: float = 1.15
    randomYaw: bool = False
    seed: int = 101


class ModifierSpecV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(default_factory=lambda: f"mod_{uuid.uuid4().hex[:6]}")
    kind: ModifierKindV7
    targetObjectId: str
    triggerNorm: float = Field(default=0.0, ge=0.0, le=1.0)
    durationNorm: float = Field(default=0.85, ge=0.05, le=1.0)
    # `flex_bend` params
    maxBendY: float = 2.4
    axis: Literal["x", "z"] = "x"
    snapBack: bool = False
    # `crack_spread` params
    crackColor: str = "#18181D"
    crackLength: float = 1.6
    crackOffset: List[float] = Field(default_factory=lambda: [0.0, 0.35, 0.0])
    # `force_arrows_3d` params
    arrowPoints: Optional[List[List[float]]] = None
    arrowColor: Optional[str] = None
    arrowCount: int = Field(default=6, ge=1, le=20)
    arrowLabel: Optional[str] = None
    # `scale_ruler_compare` params (measurement text only when supplied by the script)
    rulerHeight: float = 4.2
    rulerLabel: Optional[str] = None
    rulerValue: Optional[float] = None
    rulerUnit: Optional[str] = None
    label: Optional[str] = None
    value: Optional[float] = None
    rulerOrientation: Literal["vertical", "horizontal"] = "vertical"
    rulerOffset: List[float] = Field(default_factory=lambda: [2.2, 0.0, 0.0])
    # `diegetic_screen` params (empty by default; no invented metrics or labels)
    screenTitle: str = ""
    fromValue: Optional[float] = None
    toValue: Optional[float] = None
    unit: Optional[str] = None
    maxGauge: Optional[float] = None
    statusLabel: Optional[str] = None
    countdownDots: int = Field(default=0, ge=0, le=5)
    beaconAlarm: bool = False
    mode: Literal["gauge", "line_chart", "status_card", "visual_feed"] = "gauge"
    fromStatus: Optional[str] = None
    toStatus: Optional[str] = None
    displayMode: Literal["screen", "tv_news", "polaroid", "scientific_diagram"] = "screen"
    screenSvg: Optional[str] = None
    tickerText: Optional[str] = None
    captionText: Optional[str] = None


class Object3DSpecV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    label: str = ""
    visibleBeatIds: Optional[List[str]] = None
    position: List[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    rotation: List[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    scale: List[float] = Field(default_factory=lambda: [1.0, 1.0, 1.0])
    visible: bool = True
    diegeticBrandSlot: Optional[str] = None  # e.g. "A-07", "6A" -> prints `<CHANNEL> / A-07`
    parts: List[ObjectPartV7] = Field(default_factory=list)
    instanceRule: Optional[InstanceRuleV7] = None
    svgMarkup: Optional[str] = None
    svgStates: Optional[Dict[str, str]] = None
    currentState: Optional[str] = None


class ZoneV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    name: str
    topology: TopologySpecV7 = Field(default_factory=TopologySpecV7)
    atmosphere: AtmosphereSpecV7 = Field(default_factory=AtmosphereSpecV7)
    objects3D: List[Object3DSpecV7] = Field(default_factory=list)
    modifiers: List[ModifierSpecV7] = Field(default_factory=list)
    ambienceBed: str = "warm_hearth"


class CastMemberV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    name: str
    role: str = "protagonist"
    isHost: bool = False
    gender: Literal["male", "female", "neutral"] = "male"
    skinTone: str = "#F0C4A0"
    hairStyle: str = "short"
    hairColor: str = "#2A1F1D"
    facialHair: str = "none"
    headgear: str = "none"
    customHeadgearSvg: Optional[str] = None
    customBadgeSvg: Optional[str] = None
    outfitStyle: str = "casual_street"
    primaryColor: str = "#1E3A5F"
    secondaryColor: str = "#F8FAFC"
    accentColor: str = "#FACC15"
    heldPropSvg: Optional[str] = None
    heldPropLabel: Optional[str] = None
    voiceId: str = "vi-VN-NamMinhNeural"
    voicePitchShift: float = 0.0


class TwoHandActionSpecV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    kind: TwoHandActionKindV7 = "none"
    propSvg: Optional[str] = None
    propLabel: Optional[str] = None
    propColor: str = "#FACC15"
    targetCharacterId: Optional[str] = None  # Used by `pass_to_character`
    triggerNorm: float = Field(default=0.25, ge=0.0, le=0.95)
    durationNorm: float = Field(default=0.55, ge=0.1, le=1.0)
    countMax: int = Field(default=3, ge=1, le=5)


class CharacterStagingV7(BaseModel):
    model_config = ConfigDict(extra="allow")

    @model_validator(mode="before")
    @classmethod
    def _coerce_staging_types(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return {"characterId": str(data or "char_1")}
        d = dict(data)
        if d.get("appearanceOverride") is not None and not isinstance(d.get("appearanceOverride"), dict):
            d["appearanceOverride"] = None
        if isinstance(d.get("twoHandAction"), list):
            first = d["twoHandAction"][0] if d["twoHandAction"] else None
            d["twoHandAction"] = first if isinstance(first, dict) else ({"kind": str(first)} if isinstance(first, str) else None)
        elif isinstance(d.get("twoHandAction"), str):
            d["twoHandAction"] = {"kind": d["twoHandAction"]}
        return d

    characterId: str
    position: List[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    endPosition: Optional[List[float]] = None
    rotationY: float = 0.0
    action: str = "idle"
    pose: str = "neutral"
    expression: ExpressionV7 = "calm_smile"
    gazeTarget: Literal["camera", "up", "down", "left", "right", "prop"] = "camera"
    faceTint: FaceTintV7 = "normal"
    faceEffect: str = "none"
    attachSlot: Literal["standing", "seated"] = "standing"
    seatbelt: bool = False
    twoHandAction: Optional[TwoHandActionSpecV7] = None
    entryMotion: Literal["none", "enter_from_side", "exit_offscreen", "pass_across"] = "none"
    entryDirection: Literal["left", "right"] = "left"
    appearanceOverride: Optional[Dict[str, Any]] = None


class CameraDirectiveV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    shotType: ShotTypeV7 = "crane_wide_3d"
    fromPos: List[float] = Field(default_factory=lambda: [0.0, 4.2, 10.5])
    toPos: List[float] = Field(default_factory=lambda: [0.0, 3.6, 8.8])
    fromTarget: List[float] = Field(default_factory=lambda: [0.0, 1.8, 0.0])
    toTarget: List[float] = Field(default_factory=lambda: [0.0, 1.8, 0.0])
    fov: float = Field(default=44.0, ge=18.0, le=72.0)
    ease: Literal["cubic", "quartic", "linear", "back"] = "cubic"
    focusTargetId: Optional[str] = None
    microDrift: float = Field(default=0.04, ge=0.0, le=0.35)
    shakeIntensity: float = Field(default=0.0, ge=0.0, le=0.4)
    transitionDurationSec: float = Field(default=0.35, ge=0.08, le=1.5)
    dutchDeg: float = Field(default=0.0, ge=-18.0, le=18.0)


class PropOverrideV7(BaseModel):
    model_config = ConfigDict(extra="allow")
    propId: str
    visible: Optional[bool] = None
    position: Optional[List[float]] = None
    scale: Optional[float] = None
    targetState: Optional[str] = None
    motion: Optional[Literal["none", "exit_offscreen", "enter_from_side", "pass_across", "swing_use", "shake_vibrate"]] = None
    rotationDeg: Optional[float] = None


class BeatV7(BaseModel):
    model_config = ConfigDict(extra="allow")

    @model_validator(mode="before")
    @classmethod
    def _coerce_beat_types(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if not isinstance(d.get("speech"), dict):
            sp = as_dict(d.get("speech"))
            if not sp:
                sp = {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": str(d.get("speech") or "")}
            d["speech"] = sp
        if not isinstance(d.get("camera"), dict):
            d["camera"] = as_dict(d.get("camera"))
        if d.get("vfx") is not None and not isinstance(d.get("vfx"), dict):
            merged_vfx: Dict[str, Any] = {}
            for item in as_list(d.get("vfx")):
                if isinstance(item, dict):
                    merged_vfx.update(item)
            d["vfx"] = merged_vfx or None
        if d.get("sfx") is not None and not isinstance(d.get("sfx"), list):
            d["sfx"] = [x if isinstance(x, dict) else {"kind": str(x), "atNorm": 0.1} for x in as_list(d.get("sfx"))]
        if d.get("captions") is not None and not isinstance(d.get("captions"), list):
            d["captions"] = [x if isinstance(x, dict) else {"text": str(x)} for x in as_list(d.get("captions"))]
        if d.get("explainerOverlay") is not None and not d.get("explainerOverlays"):
            raw_ov = d.get("explainerOverlay")
            if isinstance(raw_ov, dict) and (raw_ov.get("enabled") is False or raw_ov.get("show") is False):
                d["explainerDisabled"] = True
                d["explainerOverlays"] = []
            else:
                d["explainerOverlays"] = [
                    x for x in as_list(raw_ov)
                    if isinstance(x, dict) and x.get("enabled") is not False and x.get("show") is not False
                ]
        elif d.get("explainerOverlays") is not None and not isinstance(d.get("explainerOverlays"), list):
            d["explainerOverlays"] = [x for x in as_list(d.get("explainerOverlays")) if isinstance(x, dict)]
        return d

    beatId: str
    beatIndex: int = 0
    title: str = ""
    zoneId: str
    durationSec: float = Field(default=2.4, ge=0.5, le=12.0)
    startSec: float = 0.0
    endSec: float = 2.4
    audioEndSec: Optional[float] = None
    startFrame: int = 0
    endFrame: int = 72
    speech: Dict[str, Any] = Field(
        default_factory=lambda: {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": ""}
    )
    camera: CameraDirectiveV7 = Field(default_factory=CameraDirectiveV7)
    comparison: Optional[Dict[str, Any]] = None
    environment: Optional[Dict[str, Any]] = None
    staging: List[CharacterStagingV7] = Field(default_factory=list)
    crowdGroups: List[Dict[str, Any]] = Field(default_factory=list)
    groupReaction: GroupReactionV7 = "none"
    activeModifiers: List[str] = Field(default_factory=list)
    modifierOverrides: List[Dict[str, Any]] = Field(default_factory=list)
    propOverrides: List[PropOverrideV7] = Field(default_factory=list)
    topPillLabel: Optional[str] = None  # Optional short label authored from this beat's story data
    highlightWords: List[str] = Field(default_factory=list)
    explainerDisabled: bool = False
    explainerOverlays: List[Dict[str, Any]] = Field(default_factory=list)
    moodPreset: Optional[str] = None
    vfx: Optional[Dict[str, Any]] = None
    entryTransition: str = "hard_cut"
    ttsRateOffset: Optional[str] = None
    actionOverlays: List[Dict[str, Any]] = Field(default_factory=list)
    customParticles: List[Dict[str, Any]] = Field(default_factory=list)
    sfx: List[Dict[str, Any]] = Field(default_factory=list)
    bgmMood: str = "explainer_bright"
    energy: Literal["normal", "excited", "reflective"] = "normal"
    transitionType: str = "none"
    captions: List[Dict[str, Any]] = Field(default_factory=list)
    rmsEnvelope: List[float] = Field(default_factory=list)


class StoryboardV7(BaseModel):
    model_config = ConfigDict(extra="allow")

    @model_validator(mode="before")
    @classmethod
    def _coerce_root_types(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if isinstance(d.get("world"), list):
            d["world"] = {"zones": d["world"]}
        elif isinstance(d.get("world"), dict):
            w = dict(d["world"])
            if not isinstance(w.get("zones"), list):
                w["zones"] = normalize_named_collection_to_list(w.get("zones"), id_key="id", wrapper_keys=("zones",))
            d["world"] = w
        if d.get("cast") is not None and not isinstance(d.get("cast"), list):
            d["cast"] = normalize_named_collection_to_list(d.get("cast"), id_key="id", wrapper_keys=("characters", "cast", "actors"))
        explicit_aspect = extract_explicit_aspect_ratio(d)
        if explicit_aspect is not None:
            ratio, aligned_w, aligned_h = align_aspect_and_dimensions(
                d.get("width") if d.get("width") is not None else 1080,
                d.get("height") if d.get("height") is not None else 1920,
                explicit_aspect,
            )
            d["aspectRatio"] = ratio
            d["width"] = aligned_w
            d["height"] = aligned_h
        else:
            d.setdefault("width", 1080)
            d.setdefault("height", 1920)
            d["aspectRatio"] = infer_aspect_ratio_from_dimensions(d.get("width"), d.get("height"))
        return d

    version: str = "7.0"
    engine: Literal["v7_3d_hybrid"] = "v7_3d_hybrid"
    renderMode: Literal["kit_3d", "story_2d", "script_3d"] = "kit_3d"
    subtitleStyle: Literal["karaoke_yellow", "clean_cinema"] = "karaoke_yellow"
    storyId: str = Field(default_factory=lambda: f"v7_{uuid.uuid4().hex[:10]}")
    title: str = "Infinite 3D Story"
    genre: str = "explainer_general"
    pacingMode: Literal["fast_viral", "slow_dread", "balanced"] = "fast_viral"
    bgmPack: str = "auto_story"
    channelBrand: str = "YTBER"
    lockedNarratorVoice: str = "vi-VN-NamMinhNeural"
    ttsEngineUsed: str = "none"
    fps: int = 30
    width: int = 1080
    height: int = 1920
    aspectRatio: Literal["9:16", "16:9", "1:1"] = "9:16"
    totalDurationSec: float = 0.0
    totalFrames: int = 0
    expectedVoiceEndSec: Optional[float] = None
    audioUrl: Optional[str] = None
    audioSpeechHash: Optional[str] = None
    showCaptions: bool = True
    world: Dict[str, List[ZoneV7]] = Field(default_factory=lambda: {"zones": []})
    cast: List[CastMemberV7] = Field(default_factory=list)
    beats: List[BeatV7] = Field(default_factory=list)


def compute_storyboard_speech_hash(storyboard: Any) -> str:
    """Compute a deterministic hash locking audio synthesis to exact beat IDs, speakers, and speech text."""
    d = storyboard if isinstance(storyboard, dict) else {}
    beats = d.get("beats") if isinstance(d.get("beats"), list) else []
    beat_rows: List[List[str]] = []
    for idx, raw_b in enumerate(beats):
        b = raw_b if isinstance(raw_b, dict) else {}
        sp = b.get("speech") if isinstance(b.get("speech"), dict) else {}
        text_norm = re.sub(r"\s+", " ", str(sp.get("text") or "")).strip()
        beat_rows.append(
            [
                str(b.get("beatId") or b.get("id") or f"beat_{idx + 1:02d}"),
                str(sp.get("mode") or "narrator").strip().lower(),
                str(sp.get("speakerId") or "").strip(),
                str(sp.get("lipSyncTargetId") or "").strip(),
                text_norm,
            ]
        )
    payload = {
        "voice": str(d.get("lockedNarratorVoice") or "vi-VN-NamMinhNeural"),
        "pacing": str(d.get("pacingMode") or "fast_viral"),
        "beats": beat_rows,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def is_audio_locked_storyboard_v7(payload: Any) -> bool:
    """Return True when payload is already an audio-timed V7 storyboard whose beat count MUST remain immutable."""
    if not isinstance(payload, dict):
        return False
    engine = str(payload.get("engine") or "").strip()
    version = str(payload.get("version") or "").strip()
    if engine != "v7_3d_hybrid" and not version.startswith("7"):
        return False
    beats = payload.get("beats")
    if not isinstance(beats, list) or len(beats) == 0:
        return False
    if bool(payload.get("audioUrl")) or bool(payload.get("audioSpeechHash")):
        return True
    for raw_b in beats:
        if not isinstance(raw_b, dict):
            continue
        sp = raw_b.get("speech")
        if isinstance(sp, dict) and sp.get("audioDurationSec") is not None:
            return True
        if raw_b.get("audioEndSec") is not None:
            return True
        rms = raw_b.get("rmsEnvelope")
        if isinstance(rms, list) and len(rms) > 0:
            return True
    return False


def convert_v6_to_v7_storyboard(v6: Dict[str, Any]) -> Dict[str, Any]:
    """
    Backward-compatibility adapter upgrading legacy Storyboard V2–V6 JSON into valid
    Infinite 3D Hybrid V7 JSON (`5 topologies + cel-shaded 3D objects + 7 shotTypes`).
    """
    world_obj = v6.get("world")
    if isinstance(world_obj, list):
        raw_zones = normalize_named_collection_to_list(world_obj, id_key="id")
    else:
        raw_zones = normalize_named_collection_to_list(
            as_dict(world_obj).get("zones") or v6.get("zones"),
            id_key="id",
            wrapper_keys=("zones",),
        )
    v7_zones: List[Dict[str, Any]] = []
    for zi, z in enumerate(raw_zones):
        if not isinstance(z, dict):
            continue
        shell = str(z.get("shellType") or "").lower()
        theme = str(z.get("theme") or "").lower()
        sky = str(z.get("skyStyle") or "").lower()
        pal = normalize_palette_to_dict(z.get("palette"))
        if shell == "vehicle_interior" or theme == "car_interior":
            topo_type = "windowed_interior"
        elif shell == "open_water" or theme == "ocean_ship" or sky == "cosmos_nebula":
            topo_type = "aerial_void"
        elif shell in ("outdoor_urban", "outdoor_nature") or theme in ("city_street", "highway_traffic", "canyon_rail", "dark_forest"):
            topo_type = "open_horizon"
        else:
            topo_type = "enclosed_box"

        objs: List[Dict[str, Any]] = []
        for pi, p in enumerate(z.get("props") or []):
            if not isinstance(p, dict):
                continue
            lp = parse_position_3d(
                p.get("localPos") if p.get("localPos") is not None else p.get("position"),
                default=(0.0, 0.0, -2.0),
                index=pi,
            )
            svg_m = p.get("svgMarkup") or p.get("customSvg")
            objs.append(
                {
                    "id": str(p.get("id") or f"prop_{zi}_{pi}"),
                    "label": str(p.get("label") or p.get("kind") or "Prop"),
                    "position": [lp[0], max(0.0, lp[1]), lp[2]],
                    "rotation": [0.0, safe_float(p.get("rotationY"), 0.0), 0.0],
                    "scale": [safe_float(p.get("scale"), 1.0, 0.1, 10.0)] * 3,
                    "visible": p.get("visible", True),
                    "svgMarkup": svg_m,
                    "svgStates": p.get("svgStates"),
                    "currentState": p.get("currentState"),
                    "parts": [
                        {
                            "shape": "plane_svg" if svg_m else "rounded_box",
                            "position": [0.0, safe_float(p.get("height"), 1.2) * 0.5, 0.0],
                            "scale": [safe_float(p.get("width"), 1.2), safe_float(p.get("height"), 1.2), 0.25],
                            "color": str(pal.get("accent") or "#FACC15"),
                            "svgMarkup": svg_m,
                        }
                    ],
                }
            )

        is_day = sky in ("day_gradient", "") and str(z.get("lightingMood") or "") != "oil_lamp_flicker"
        v7_zones.append(
            {
                "id": str(z.get("id") or f"zone_{zi + 1}"),
                "name": str(z.get("name") or f"Khu vực {zi + 1}"),
                "topology": {
                    "type": topo_type,
                    "dimensions": [14.0, 7.5, 16.0],
                    "ceilingStyle": "truss_beams" if topo_type == "enclosed_box" else "flat",
                    "groundStyle": "road_marked" if "highway" in theme or "street" in theme else "flat",
                    "horizonProfile": "city_skyline" if "city" in theme else ("mountains" if topo_type == "open_horizon" else "none"),
                    "floorSurface": {
                        "pattern": "wood_planks" if topo_type == "enclosed_box" else "concrete_stripes",
                        "baseColor": str(pal.get("floor") or ("#5B7B8C" if is_day else "#364152")),
                        "accentColor": str(pal.get("accent") or "#FACC15"),
                    },
                    "wallSurface": {
                        "pattern": "metal_panels" if is_day else "wood_planks",
                        "baseColor": str(pal.get("wall") or ("#234876" if is_day else "#2D3748")),
                        "accentColor": str(pal.get("trim") or "#1E3A5F"),
                    },
                },
                "atmosphere": {
                    "skyTop": "#1D4ED8" if is_day else "#0F172A",
                    "skyHorizon": "#7DD3FC" if is_day else "#1E293B",
                    "skyBottom": "#E0F2FE" if is_day else "#0F172A",
                    "fogColor": "#93C5FD" if is_day else "#1E293B",
                    "fogDensity": 0.006 if is_day else 0.012,
                    "ambientParticles": "dust" if topo_type == "enclosed_box" else "none",
                },
                "objects3D": objs,
                "modifiers": [],
                "ambienceBed": str(z.get("ambienceBed") or "warm_hearth"),
            }
        )

    v7_cast: List[Dict[str, Any]] = []
    for c in normalize_named_collection_to_list(v6.get("cast"), id_key="id", wrapper_keys=("characters", "cast", "actors")):
        vid = str(c.get("voiceId") or "vi-VN-NamMinhNeural")
        gender = "female" if "HoaiMy" in vid else "male"
        v7_cast.append(
            {
                "id": str(c.get("id") or "char_1"),
                "name": str(c.get("name") or "Nhân vật"),
                "role": str(c.get("role") or "protagonist"),
                "gender": gender,
                "skinTone": str(c.get("skinTone") or "#F0C4A0"),
                "hairStyle": str(c.get("hairStyle") or "short"),
                "hairColor": str(c.get("hairColor") or "#2A1F1D"),
                "facialHair": str(c.get("facialHair") or "none"),
                "headgear": str(c.get("headgear") or "none"),
                "outfitStyle": str(c.get("outfitStyle") or "casual_street"),
                "primaryColor": str(c.get("primaryColor") or "#1E3A5F"),
                "secondaryColor": str(c.get("secondaryColor") or "#F8FAFC"),
                "accentColor": str(c.get("accentColor") or "#FACC15"),
                "heldPropSvg": c.get("heldPropSvg") or c.get("customPropSvg"),
                "heldPropLabel": c.get("heldPropLabel"),
                "voiceId": vid,
                "voicePitchShift": float(c.get("voicePitchShift") or 0.0),
            }
        )

    shot_cycle = [
        "crane_wide_3d",
        "character_two_hand_demo",
        "macro_detail_3d",
        "character_reaction",
        "explainer_diagram_3d",
        "scale_compare_3d",
    ]
    v7_beats: List[Dict[str, Any]] = []
    for idx, b in enumerate(as_list(v6.get("beats"))):
        if not isinstance(b, dict):
            continue
        cam = as_dict(b.get("camera"))
        old_style = str(cam.get("shotStyle") or "standard")
        old_frame = str(cam.get("framing") or "medium_chest")
        if old_style == "split_screen_vs":
            st_type = "split_screen_vs"
        elif old_frame == "wide_establishing":
            st_type = "crane_wide_3d"
        elif old_frame == "macro_prop":
            st_type = "macro_detail_3d"
        else:
            st_type = shot_cycle[idx % len(shot_cycle)]

        st_out = []
        raw_st_src = b.get("staging") or as_dict(b.get("visual")).get("characters") or b.get("actors") or []
        for s_i, s in enumerate(normalize_named_collection_to_list(raw_st_src, id_key="characterId")):
            lp = parse_position_3d(
                s.get("localPos") if s.get("localPos") is not None else s.get("position"),
                default=(0.0, 0.0, 1.4),
                index=s_i,
            )
            ov = as_dict(s.get("appearanceOverride"))
            st_out.append(
                {
                    "characterId": str(s.get("characterId") or s.get("id") or (v7_cast[0]["id"] if v7_cast else "char_1")),
                    "position": lp,
                    "endPosition": parse_position_3d(s.get("endLocalPos"), default=(lp[0], lp[1], lp[2])) if s.get("endLocalPos") is not None else None,
                    "rotationY": safe_float(s.get("facingYaw"), 0.0),
                    "action": str(s.get("action") or "idle"),
                    "pose": str(s.get("pose") or "neutral"),
                    "expression": "wide_shock" if s.get("pose") == "shocked_sweat" else str(s.get("expression") or "calm_smile"),
                    "gazeTarget": str(s.get("lookAtTarget") or "camera") if str(s.get("lookAtTarget") or "camera") in ("camera", "up", "down", "left", "right", "prop") else "camera",
                    "faceTint": "normal",
                    "faceEffect": str(ov.get("faceEffect") or "none"),
                    "attachSlot": "seated" if s.get("action") == "sit" or s.get("attachSlot") in ("seated", "sitting_chair", "driver_seat") else "standing",
                    "entryMotion": str(s.get("entryMotion") or "none"),
                    "entryDirection": str(s.get("entryDirection") or "left"),
                    "appearanceOverride": ov or None,
                }
            )

        raw_sp_obj = b.get("speech") if (isinstance(b.get("speech"), dict) and str(b["speech"].get("text") or "").strip()) else b.get("voiceover")
        if isinstance(raw_sp_obj, dict) and str(raw_sp_obj.get("text") or "").strip():
            sp_mapped = dict(raw_sp_obj)
        else:
            sp_mapped = {
                "mode": "narrator",
                "speakerId": None,
                "lipSyncTargetId": None,
                "text": str(
                    (raw_sp_obj if isinstance(raw_sp_obj, str) else "")
                    or b.get("narrationText")
                    or b.get("narration")
                    or b.get("text")
                    or ""
                ).strip(),
            }

        v7_beats.append(
            {
                "beatId": str(b.get("beatId") or b.get("id") or f"beat_{idx + 1:02d}"),
                "beatIndex": idx,
                "title": str(b.get("title") or f"Beat {idx + 1}"),
                "zoneId": str(b.get("zoneId") or (v7_zones[0]["id"] if v7_zones else "zone_1")),
                "durationSec": safe_float(b.get("durationSec"), 2.2, 0.8, 12.0),
                "startSec": safe_float(b.get("startSec"), 0.0, 0.0, 3600.0),
                "endSec": safe_float(b.get("endSec"), 2.2, 0.0, 3600.0),
                "audioEndSec": b.get("audioEndSec"),
                "speech": sp_mapped,
                "camera": {
                    "shotType": st_type,
                    "fromPos": [0.0, 3.6 if st_type == "crane_wide_3d" else 2.2, 9.2 if st_type == "crane_wide_3d" else 4.8],
                    "toPos": [0.4 if idx % 2 == 0 else -0.4, 3.2 if st_type == "crane_wide_3d" else 2.1, 7.6 if st_type == "crane_wide_3d" else 4.1],
                    "fromTarget": [0.0, 1.6, 0.0],
                    "toTarget": [0.0, 1.6, 0.0],
                    "fov": 44.0,
                    "focusTargetId": cam.get("focusTargetId"),
                    # Preserve V6 camera language so the shared Master normalizer
                    # can lift its shot treatment and cutaway into the V7 renderer.
                    "shotStyle": cam.get("shotStyle"),
                    "framing": cam.get("framing"),
                    "entryTransition": cam.get("entryTransition") or cam.get("transitionType"),
                    "cutawayTheme": cam.get("cutawayTheme"),
                    "cutawayLabel": cam.get("cutawayLabel"),
                },
                "staging": st_out,
                "crowdGroups": b.get("crowdGroups") or [],
                "propOverrides": b.get("propOverrides") or [],
                "actionOverlays": b.get("actionOverlays") or [],
                "customParticles": b.get("customParticles") or [],
                "sfx": b.get("sfx") or [],
                "bgmMood": str(b.get("bgmMood") or "explainer_bright"),
                "energy": str(b.get("energy") or "normal"),
                "transitionType": str(b.get("transitionType") or "none"),
                # V6 cinematic and Shorts typography fields must survive the
                # schema upgrade before entering the single V7 render pipeline.
                "entryTransition": b.get("entryTransition") or cam.get("entryTransition") or cam.get("transitionType") or "hard_cut",
                "vfx": b.get("vfx") if b.get("vfx") is not None else b.get("moodVfx"),
                "moodPreset": b.get("moodPreset"),
                "explainerDisabled": bool(b.get("explainerDisabled", False)),
                "explainerOverlays": b.get("explainerOverlays") or b.get("explainerOverlay") or [],
                "highlightWords": b.get("highlightWords") or [],
                "topPillLabel": b.get("topPillLabel"),
                "cutawayVisual": b.get("cutawayVisual") or as_dict(b.get("visual")).get("cutawayVisual"),
                "captions": b.get("captions") or [],
                "rmsEnvelope": b.get("rmsEnvelope") or [],
            }
        )

    return {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": str(v6.get("storyId") or f"v7_{uuid.uuid4().hex[:8]}"),
        "title": str(v6.get("title") or "Infinite 3D Story"),
        "genre": str(v6.get("genre") or "explainer_general"),
        "pacingMode": str(v6.get("pacingMode") or "fast_viral"),
        "bgmPack": str(v6.get("bgmPack") or "auto_story"),
        "lockedNarratorVoice": str(v6.get("lockedNarratorVoice") or "vi-VN-NamMinhNeural"),
        "fps": int(v6.get("fps") or 30),
        "width": int(v6.get("width") or 1080),
        "height": int(v6.get("height") or 1920),
        "aspectRatio": infer_aspect_ratio_from_dimensions(
            int(v6.get("width") or 1080), int(v6.get("height") or 1920)
        ),
        "world": {"zones": v7_zones},
        "cast": v7_cast,
        "beats": v7_beats,
    }
