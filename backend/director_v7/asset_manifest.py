"""Shared, versioned asset-manifest contract for authored/generated 2D and 3D props.

Coordinate convention: SVG/Canvas 2D uses Y-down; Three.js 3D uses Y-up.
"""

from __future__ import annotations

import math
import re
from enum import Enum
from pathlib import PurePosixPath
from typing import Any, Dict, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class AssetKind(str, Enum):
    SVG_PROP = "svg_prop"
    SVG_ACCESSORY = "svg_accessory"
    SVG_BG_LAYER = "svg_bg_layer"
    PREFAB_3D = "prefab_3d"


class SizeClass(str, Enum):
    HAND_SMALL = "hand_small"
    HAND_MEDIUM = "hand_medium"
    HAND_LARGE = "hand_large"
    FURNITURE = "furniture"
    STRUCTURE = "structure"


class PlacementMode(str, Enum):
    HELD = "held"
    GROUNDED = "grounded"
    WORN = "worn"
    BACKGROUND = "background"


class SocketName(str, Enum):
    HAND_L = "hand_L"
    HAND_R = "hand_R"
    HEAD_TOP = "head_top"
    EYES = "eyes"
    NECK = "neck"
    BACK = "back"
    WAIST = "waist"
    SURFACE_TOP = "surface_top"
    GROUND = "ground"


class ZLayer(str, Enum):
    BEHIND_BODY = "behind_body"
    BEHIND_HAND = "behind_hand"
    BETWEEN_PALM_AND_FINGERS = "between_palm_and_fingers"
    IN_FRONT_OF_FINGERS = "in_front_of_fingers"
    ON_GROUND = "on_ground"


class AssetStatus(str, Enum):
    DRAFT = "draft"
    VERIFIED = "verified"
    REJECTED = "rejected"


class AssetSource(str, Enum):
    AUTHORED = "authored"
    GENERATED = "generated"
    CC0 = "cc0"


SIZE_CLASS_RULES: Dict[SizeClass, Dict[str, float]] = {
    SizeClass.HAND_SMALL: {"min_ratio_h": 0.06, "max_ratio_h": 0.14, "default_ratio_h": 0.10, "ref_char_height_m": 1.7},
    SizeClass.HAND_MEDIUM: {"min_ratio_h": 0.16, "max_ratio_h": 0.28, "default_ratio_h": 0.22, "ref_char_height_m": 1.7},
    SizeClass.HAND_LARGE: {"min_ratio_h": 0.38, "max_ratio_h": 0.65, "default_ratio_h": 0.50, "ref_char_height_m": 1.7},
    SizeClass.FURNITURE: {"min_ratio_h": 0.40, "max_ratio_h": 0.90, "default_ratio_h": 0.62, "ref_char_height_m": 1.7},
    SizeClass.STRUCTURE: {"min_ratio_h": 1.50, "max_ratio_h": 4.50, "default_ratio_h": 2.40, "ref_char_height_m": 1.7},
}

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
_SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")
_HEX_COLOR_RE = re.compile(r"^#[a-fA-F0-9]{6}$")
_ENTITY_SOCKET_RE = re.compile(r"^([a-z0-9][a-z0-9_-]{1,63})\.([A-Za-z_]+)$")


def _finite_pair(value: Any, label: str, *, normalized: bool = False) -> Tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{label} must contain exactly two finite numbers")
    pair = (float(value[0]), float(value[1]))
    if not all(math.isfinite(v) for v in pair):
        raise ValueError(f"{label} must contain only finite numbers")
    if normalized and any(v < 0.0 or v > 1.0 for v in pair):
        raise ValueError(f"{label} values must be in [0, 1]")
    return pair


class LightSourceAnchor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    norm_pos: Tuple[float, float]
    color: str = Field(pattern=r"^#[a-fA-F0-9]{6}$")
    radius_ratio: float = 1.0
    intensity: float = 0.5

    @field_validator("norm_pos", mode="before")
    @classmethod
    def validate_norm_pos(cls, value: Any) -> Tuple[float, float]:
        return _finite_pair(value, "norm_pos", normalized=True)

    @field_validator("radius_ratio", mode="before")
    @classmethod
    def clamp_radius_ratio(cls, value: Any) -> float:
        radius = float(value)
        if not math.isfinite(radius):
            raise ValueError("radius_ratio must be finite")
        return min(5.0, max(0.2, radius))

    @field_validator("intensity", mode="before")
    @classmethod
    def clamp_intensity(cls, value: Any) -> float:
        intensity = float(value)
        if not math.isfinite(intensity):
            raise ValueError("intensity must be finite")
        return min(1.0, max(0.0, intensity))


class AssetManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,63}$")
    kind: AssetKind
    size_class: SizeClass
    requested_height_ratio: Optional[float] = None
    placement: PlacementMode
    attach_to: str
    grip_norm: Optional[Tuple[float, float]] = None
    base_norm: Tuple[float, float] = (0.5, 1.0)
    keep_upright: Optional[bool] = None
    max_swing_deg: Optional[float] = None
    allow_head_overlap: bool = False
    z_layer: ZLayer = ZLayer.ON_GROUND
    light_source: Optional[LightSourceAnchor] = None
    relative_asset_path: Optional[str] = None
    content_hash: Optional[str] = None
    version: str = "1.0"
    tags: list[str] = Field(default_factory=list)
    status: AssetStatus = AssetStatus.DRAFT
    source: AssetSource = AssetSource.AUTHORED
    qa_report: Optional[Dict[str, Any]] = None

    @field_validator("attach_to")
    @classmethod
    def validate_attach_to(cls, value: str) -> str:
        if value in {item.value for item in SocketName}:
            return value
        match = _ENTITY_SOCKET_RE.fullmatch(value)
        if not match or match.group(2) not in {item.value for item in SocketName}:
            raise ValueError("attach_to must be a SocketName or '<entity_slug>.<SocketName>'")
        return value

    @field_validator("grip_norm", "base_norm", mode="before")
    @classmethod
    def validate_normalized_points(cls, value: Any, info: Any) -> Optional[Tuple[float, float]]:
        if value is None and info.field_name == "grip_norm":
            return None
        return _finite_pair(value, info.field_name, normalized=True)

    @field_validator("requested_height_ratio", "max_swing_deg", mode="before")
    @classmethod
    def finite_optional_numbers(cls, value: Any, info: Any) -> Optional[float]:
        if value is None:
            return None
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"{info.field_name} must be finite")
        return number

    @field_validator("relative_asset_path")
    @classmethod
    def validate_relative_path(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = value.replace("\\", "/")
        path = PurePosixPath(normalized)
        if not normalized or normalized in (".", "./") or path.is_absolute() or re.match(r"^[A-Za-z]:", normalized):
            raise ValueError("relative_asset_path must be relative")
        if any(part in ("..", "") for part in path.parts):
            raise ValueError("relative_asset_path cannot contain empty or '..' path segments")
        return path.as_posix()

    @field_validator("content_hash")
    @classmethod
    def validate_content_hash(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not _SHA256_RE.fullmatch(value):
            raise ValueError("content_hash must be a 64-character SHA-256 hex digest")
        return value.lower()

    @model_validator(mode="after")
    def apply_placement_and_size_rules(self) -> "AssetManifest":
        if self.placement in (PlacementMode.HELD, PlacementMode.WORN) and self.grip_norm is None:
            raise ValueError("grip_norm is required for held and worn assets")

        if self.keep_upright is None:
            object.__setattr__(self, "keep_upright", self.placement in (PlacementMode.HELD, PlacementMode.GROUNDED))
        default_swing = 8.0 if self.placement == PlacementMode.HELD else 0.0
        swing = default_swing if self.max_swing_deg is None else min(45.0, max(0.0, self.max_swing_deg))
        object.__setattr__(self, "max_swing_deg", swing)

        if self.requested_height_ratio is not None:
            rule = SIZE_CLASS_RULES[self.size_class]
            clamped = min(rule["max_ratio_h"], max(rule["min_ratio_h"], self.requested_height_ratio))
            object.__setattr__(self, "requested_height_ratio", clamped)
        return self
