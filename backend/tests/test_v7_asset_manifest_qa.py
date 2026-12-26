"""Offline regression tests for the V7 asset manifest, SVG/math QA, TS parity, and prefab store."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.director_v7.asset_manifest import (
    AssetKind,
    AssetManifest,
    AssetSource,
    AssetStatus,
    LightSourceAnchor,
    PlacementMode,
    SIZE_CLASS_RULES,
    SizeClass,
    SocketName,
    ZLayer,
)
from backend.director_v7.asset_qa import (
    MathQAReport,
    check_attachment_math,
    compute_clamped_scale,
    sanitize_and_measure_svg,
)
from backend.director_v7.prefab_store import PrefabStore

REPO_ROOT = Path(__file__).resolve().parents[2]
TS_MANIFEST_PATH = REPO_ROOT / "frontend" / "src" / "engine3d" / "assetManifestV7.ts"


def grounded_manifest(**overrides):
    data = dict(
        id="crate01",
        kind=AssetKind.SVG_PROP,
        size_class=SizeClass.FURNITURE,
        placement=PlacementMode.GROUNDED,
        attach_to="ground",
        base_norm=(0.5, 1.0),
    )
    data.update(overrides)
    return AssetManifest(**data)


def held_manifest(**overrides):
    data = dict(
        id="wand01",
        kind=AssetKind.SVG_PROP,
        size_class=SizeClass.HAND_MEDIUM,
        placement=PlacementMode.HELD,
        attach_to="hero.hand_R",
        grip_norm=(0.5, 0.75),
        max_swing_deg=20.0,
    )
    data.update(overrides)
    return AssetManifest(**data)


def worn_manifest(**overrides):
    data = dict(
        id="crown01",
        kind=AssetKind.SVG_ACCESSORY,
        size_class=SizeClass.HAND_SMALL,
        placement=PlacementMode.WORN,
        attach_to="hero.head_top",
        grip_norm=(0.5, 0.5),
    )
    data.update(overrides)
    return AssetManifest(**data)


def prefab3d_manifest(**overrides):
    data = dict(
        id="prefab01",
        kind=AssetKind.PREFAB_3D,
        size_class=SizeClass.HAND_MEDIUM,
        placement=PlacementMode.HELD,
        attach_to="hero.hand_R",
        grip_norm=(0.5, 0.5),
        max_swing_deg=25.0,
    )
    data.update(overrides)
    return AssetManifest(**data)


# ---------------------------------------------------------------------------
# 1) Size-class clamping + Python/TS contract parity
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("requested", "expected"),
    [(10.0, 0.28), (0.001, 0.16)],
)
def test_hand_medium_requested_ratio_clamped_everywhere(requested, expected):
    manifest = grounded_manifest(
        size_class=SizeClass.HAND_MEDIUM,
        requested_height_ratio=requested,
    )
    assert manifest.requested_height_ratio == pytest.approx(expected, abs=1e-12)

    result = compute_clamped_scale(
        raw_height=100.0,
        char_height=170.0,
        size_class=SizeClass.HAND_MEDIUM,
        requested_ratio=requested,
    )
    assert result.clamped is True
    assert result.effective_ratio == pytest.approx(expected, abs=1e-12)
    assert result.final_height == pytest.approx(170.0 * expected, abs=1e-9)
    assert result.applied_scale == pytest.approx((170.0 * expected) / 100.0, abs=1e-12)
    assert result.warnings


def test_clamp_edge_cases_and_invalid_inputs():
    default = compute_clamped_scale(100.0, 170.0, "hand_medium")
    assert default.effective_ratio == pytest.approx(0.22)
    assert default.final_height == pytest.approx(37.4)
    assert default.applied_scale == pytest.approx(0.374)
    assert default.clamped is False
    assert default.warnings == []

    at_bound = compute_clamped_scale(10.0, 100.0, SizeClass.HAND_LARGE, 0.65)
    assert at_bound.clamped is False
    assert at_bound.effective_ratio == pytest.approx(0.65)

    for raw, char, ratio in [
        (0.0, 170.0, 0.2),
        (-1.0, 170.0, 0.2),
        (10.0, 0.0, 0.2),
        (float("nan"), 170.0, 0.2),
        (10.0, 170.0, float("inf")),
        (10.0, 170.0, float("nan")),
    ]:
        with pytest.raises(ValueError):
            compute_clamped_scale(raw, char, SizeClass.HAND_MEDIUM, ratio)

    with pytest.raises(ValueError):
        compute_clamped_scale(10.0, 170.0, "not_a_size_class", 0.2)


def _parse_ts_size_class_rules() -> dict[str, dict[str, float]]:
    text = TS_MANIFEST_PATH.read_text(encoding="utf-8")
    block = re.search(r"export const SIZE_CLASS_RULES[^{]*\{(.*?)\n\};", text, re.S)
    assert block is not None, "SIZE_CLASS_RULES block missing in TypeScript manifest"
    rows: dict[str, dict[str, float]] = {}
    pattern = re.compile(
        r"^\s*(hand_small|hand_medium|hand_large|furniture|structure):\s*\{\s*"
        r"minRatioH:\s*([0-9.]+),\s*maxRatioH:\s*([0-9.]+),\s*"
        r"defaultRatioH:\s*([0-9.]+),\s*refCharHeightM:\s*([0-9.]+)\s*\}",
        re.MULTILINE,
    )
    for match in pattern.finditer(block.group(1)):
        key, min_h, max_h, default_h, ref_h = match.groups()
        rows[key] = {
            "min_ratio_h": float(min_h),
            "max_ratio_h": float(max_h),
            "default_ratio_h": float(default_h),
            "ref_char_height_m": float(ref_h),
        }
    return rows


def test_size_class_rules_match_typescript_one_to_one():
    expected = {
        "hand_small": {"min_ratio_h": 0.06, "max_ratio_h": 0.14, "default_ratio_h": 0.10, "ref_char_height_m": 1.7},
        "hand_medium": {"min_ratio_h": 0.16, "max_ratio_h": 0.28, "default_ratio_h": 0.22, "ref_char_height_m": 1.7},
        "hand_large": {"min_ratio_h": 0.38, "max_ratio_h": 0.65, "default_ratio_h": 0.50, "ref_char_height_m": 1.7},
        "furniture": {"min_ratio_h": 0.40, "max_ratio_h": 0.90, "default_ratio_h": 0.62, "ref_char_height_m": 1.7},
        "structure": {"min_ratio_h": 1.50, "max_ratio_h": 4.50, "default_ratio_h": 2.40, "ref_char_height_m": 1.7},
    }
    py_rules = {key.value: rule for key, rule in SIZE_CLASS_RULES.items()}
    ts_rules = _parse_ts_size_class_rules()
    assert py_rules == expected
    assert ts_rules == expected
    assert ts_rules == py_rules


def test_ts_unions_match_python_enums():
    text = TS_MANIFEST_PATH.read_text(encoding="utf-8")
    mapping = [
        ("ASSET_KINDS_V7", AssetKind),
        ("SIZE_CLASSES_V7", SizeClass),
        ("PLACEMENT_MODES_V7", PlacementMode),
        ("SOCKET_NAMES_V7", SocketName),
        ("Z_LAYERS_V7", ZLayer),
        ("ASSET_STATUSES_V7", AssetStatus),
        ("ASSET_SOURCES_V7", AssetSource),
    ]
    for const_name, enum_cls in mapping:
        block = re.search(rf"export const {const_name} = \[(.*?)\] as const;", text, re.S)
        assert block is not None, f"{const_name} missing from TypeScript manifest"
        values = re.findall(r"'([^']+)'", block.group(1))
        assert values == [member.value for member in enum_cls]


def test_manifest_contract_validators_and_defaults():
    manifest = grounded_manifest(keep_upright=None, max_swing_deg=None)
    assert manifest.keep_upright is True
    assert manifest.max_swing_deg == 0.0
    assert manifest.status == AssetStatus.DRAFT
    assert manifest.source == AssetSource.AUTHORED

    held = held_manifest(keep_upright=None, max_swing_deg=None)
    assert held.keep_upright is True
    assert held.max_swing_deg == 8.0
    assert held_manifest(max_swing_deg=999.0).max_swing_deg == 45.0
    assert held_manifest(max_swing_deg=-5.0).max_swing_deg == 0.0

    assert grounded_manifest(
        requested_height_ratio=99.0, size_class=SizeClass.STRUCTURE
    ).requested_height_ratio == pytest.approx(4.5)
    normal = grounded_manifest(
        attach_to="floor.ground",
        relative_asset_path="props\\crate.svg",
        content_hash="A" * 64,
    )
    assert normal.relative_asset_path == "props/crate.svg"
    assert normal.content_hash == "a" * 64

    invalid_overrides = [
        {"id": "A"},
        {"id": "../evil"},
        {"id": "x"},
        {"kind": "mesh"},
        {"size_class": "giant"},
        {"placement": "floating"},
        {"attach_to": "hero.unknown"},
        {"attach_to": "unknown_socket"},
        {"relative_asset_path": "../secret.svg"},
        {"relative_asset_path": "/abs/file.svg"},
        {"relative_asset_path": "C:/tmp/file.svg"},
        {"relative_asset_path": "./"},
        {"relative_asset_path": ""},
        {"content_hash": "abc123"},
        {"requested_height_ratio": float("nan")},
        {"max_swing_deg": float("inf")},
        {"unexpected_field": 1},
    ]
    for override in invalid_overrides:
        with pytest.raises(ValidationError):
            grounded_manifest(**override)

    with pytest.raises(ValidationError):
        LightSourceAnchor(norm_pos=(1.2, 0.5), color="#ffaa00")
    with pytest.raises(ValidationError):
        LightSourceAnchor(norm_pos=(0.5, 0.5), color="red")


def test_light_source_anchor_clamps_radius_and_intensity():
    anchor = LightSourceAnchor(
        norm_pos=(0.5, 0.28), color="#ffaa00", radius_ratio=99.0, intensity=5.0
    )
    assert anchor.radius_ratio == 5.0
    assert anchor.intensity == 1.0
    low = LightSourceAnchor(
        norm_pos=(0.5, 0.28), color="#ffaa00", radius_ratio=0.01, intensity=-3.0
    )
    assert low.radius_ratio == 0.2
    assert low.intensity == 0.0
    with pytest.raises(ValidationError):
        LightSourceAnchor(
            norm_pos=(0.5, 0.28), color="#ffaa00", radius_ratio=float("inf")
        )


# ---------------------------------------------------------------------------
# 2) SVG measurement / tight viewBox
# ---------------------------------------------------------------------------


def test_svg_tight_view_box_crops_transparent_padding():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000">'
        '<rect x="300" y="250" width="400" height="500" fill="#336699"/>'
        "</svg>"
    )
    result = sanitize_and_measure_svg(svg)
    assert result.errors == []
    assert result.tight_view_box == pytest.approx((300.0, 250.0, 400.0, 500.0))
    assert result.content_bbox == pytest.approx((300.0, 250.0, 400.0, 500.0))
    assert result.margin_waste_ratio == pytest.approx(0.8, abs=1e-9)
    assert result.sanitized_svg is not None and "<svg" in result.sanitized_svg


def test_svg_nested_transforms_are_applied_to_tight_bounds():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
        '<g transform="translate(20, 30) scale(2)">'
        '<rect x="5" y="10" width="20" height="30" fill="#f00"/>'
        "</g></svg>"
    )
    result = sanitize_and_measure_svg(svg)
    assert result.errors == []
    # x: 5*2+20=30, right: 25*2+20=70; y: 10*2+30=50, bottom: 40*2+30=110
    assert result.tight_view_box == pytest.approx((30.0, 50.0, 40.0, 60.0))
    assert result.margin_waste_ratio == pytest.approx(1.0 - (40.0 * 60.0) / 40000.0)


def test_svg_curve_extrema_relative_paths_and_primitives():
    cubic = (
        '<svg viewBox="0 0 200 200"><path d="M 0 0 C 0 100 100 100 100 0 Z" fill="#000"/></svg>'
    )
    cubic_result = sanitize_and_measure_svg(cubic)
    assert cubic_result.errors == []
    # Cubic arch peaks at t=0.5 with y = 3/4 * 100 = 75.
    assert cubic_result.tight_view_box == pytest.approx((0.0, 0.0, 100.0, 75.0), abs=1e-9)

    quadratic = (
        '<svg viewBox="0 0 100 100"><path d="M 0 0 Q 50 100 100 0 Z" fill="#000"/></svg>'
    )
    quadratic_result = sanitize_and_measure_svg(quadratic)
    assert quadratic_result.errors == []
    assert quadratic_result.tight_view_box == pytest.approx((0.0, 0.0, 100.0, 50.0), abs=1e-9)

    relative_path = (
        '<svg viewBox="0 0 100 100"><path d="M 10 10 h 20 v 30 h -20 z" fill="#000"/></svg>'
    )
    relative_result = sanitize_and_measure_svg(relative_path)
    assert relative_result.errors == []
    assert relative_result.tight_view_box == pytest.approx((10.0, 10.0, 20.0, 30.0), abs=1e-9)

    primitives = (
        '<svg viewBox="0 0 100 100">'
        '<circle cx="50" cy="50" r="10"/>'
        '<ellipse cx="30" cy="30" rx="5" ry="8"/>'
        '<line x1="0" y1="0" x2="20" y2="20"/>'
        '<polygon points="80,80 90,90 80,90"/>'
        '<polyline points="10,80 15,85"/>'
        "</svg>"
    )
    primitives_result = sanitize_and_measure_svg(primitives)
    assert primitives_result.errors == []
    assert primitives_result.tight_view_box == pytest.approx((0.0, 0.0, 90.0, 90.0), abs=1e-9)

    stroked = (
        '<svg viewBox="0 0 100 100">'
        '<rect x="10" y="10" width="20" height="20" stroke="#000" stroke-width="4"/>'
        "</svg>"
    )
    stroked_result = sanitize_and_measure_svg(stroked)
    assert stroked_result.errors == []
    assert stroked_result.tight_view_box == pytest.approx((8.0, 8.0, 24.0, 24.0), abs=1e-9)


def test_svg_extreme_aspect_ratio_requires_override():
    wide = '<svg viewBox="0 0 200 200"><rect x="50" y="95" width="100" height="10"/></svg>'
    rejected = sanitize_and_measure_svg(wide)
    assert rejected.errors and "aspect" in rejected.errors[0]
    assert rejected.tight_view_box is None and rejected.sanitized_svg is None

    allowed = sanitize_and_measure_svg(wide, allow_extreme_aspect=True)
    assert allowed.errors == []
    assert allowed.tight_view_box == pytest.approx((50.0, 95.0, 100.0, 10.0))

    tall = '<svg viewBox="0 0 200 200"><rect x="95" y="50" width="10" height="100"/></svg>'
    assert sanitize_and_measure_svg(tall).errors
    assert sanitize_and_measure_svg(tall, allow_extreme_aspect=True).errors == []


@pytest.mark.parametrize(
    ("bad_svg", "fragment"),
    [
        ("", "empty"),
        ("   ", "empty"),
        ("<svg><rect width='10' height='10'/></svg>", "viewBox is required"),
        (
            "<svg viewBox='0 0 0 100'><rect width='10' height='10'/></svg>",
            "must be positive",
        ),
        ("<svg viewBox='0 0 100 100'></svg>", "no measurable"),
        (
            "<svg viewBox='0 0 100 100'><rect x='0' y='0' width='0' height='10'/></svg>",
            "no measurable",
        ),
        (
            "<svg viewBox='0 0 100 100'><rect x='NaN' y='0' width='10' height='10'/></svg>",
            "invalid numeric",
        ),
        (
            "<svg viewBox='0 0 100 100'><rect x='Infinity' y='0' width='10' height='10'/></svg>",
            "invalid numeric",
        ),
        (
            "<svg viewBox='0 0 100 100'><g transform='rotate(30)'>"
            "<rect width='10' height='10'/></g></svg>",
            "unsupported SVG transform",
        ),
        (
            "<svg viewBox='0 0 100 100'><path d='M 0 0 A 5 5 0 0 1 10 10'/></svg>",
            "unsupported path syntax",
        ),
        (
            "<svg viewBox='0 0 100 100'><rect width='10' height='10' transform='scale(0)'/></svg>",
            "non-positive",
        ),
        ("<html><body/></html>", "root element must be <svg>"),
    ],
)
def test_svg_invalid_geometry_returns_errors_without_crashing(bad_svg, fragment):
    result = sanitize_and_measure_svg(bad_svg)
    assert result.tight_view_box is None
    assert result.sanitized_svg is None
    assert any(fragment in error for error in result.errors), result.errors


# ---------------------------------------------------------------------------
# 3) Dirty / unsafe SVG rejection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("dirty_svg", "fragment"),
    [
        (
            '<!DOCTYPE svg [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
            '<svg viewBox="0 0 10 10"><rect width="10" height="10"/></svg>',
            "DOCTYPE/ENTITY",
        ),
        (
            '<!ENTITY xxe "boom"><svg viewBox="0 0 10 10"><rect width="10" height="10"/></svg>',
            "DOCTYPE/ENTITY",
        ),
        (
            '<svg viewBox="0 0 10 10"><script>alert(1)</script>'
            '<rect width="10" height="10"/></svg>',
            "script",
        ),
        (
            '<svg viewBox="0 0 10 10"><foreignObject><div/></foreignObject>'
            '<rect width="10" height="10"/></svg>',
            "foreignobject",
        ),
        (
            '<svg viewBox="0 0 10 10"><rect width="10" height="10" onclick="alert(1)"/></svg>',
            "event attribute",
        ),
        (
            '<svg viewBox="0 0 10 10"><a href="javascript:alert(1)">'
            '<rect width="10" height="10"/></a></svg>',
            "javascript",
        ),
        (
            '<svg viewBox="0 0 10 10"><image href="https://evil.example/x.png" '
            'width="10" height="10"/></svg>',
            "external image reference",
        ),
        (
            '<svg xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 10 10">'
            '<image xlink:href="https://evil.example/x.png" width="10" height="10"/></svg>',
            "external image reference",
        ),
        (
            '<svg viewBox="0 0 10 10"><image href="//cdn.evil.example/x.png" '
            'width="10" height="10"/></svg>',
            "external image reference",
        ),
        (
            '<svg viewBox="0 0 10 10"><image href="file:///etc/passwd" '
            'width="10" height="10"/></svg>',
            "external image reference",
        ),
        (
            '<svg viewBox="0 0 10 10"><image href="data:image/png;base64,AAAA" '
            'width="10" height="10"/></svg>',
            "external image reference",
        ),
        (
            '<svg viewBox="0 0 10 10"><rect width="10" height="10" '
            'style="fill:url(https://evil.example/p.svg#x)"/></svg>',
            "external CSS url()",
        ),
        (
            '<svg viewBox="0 0 10 10"><rect width="10" height="10"',
            "SVG XML parse error",
        ),
    ],
)
def test_dirty_svg_is_rejected(dirty_svg, fragment):
    result = sanitize_and_measure_svg(dirty_svg)
    assert result.tight_view_box is None
    assert result.sanitized_svg is None
    assert any(fragment in error for error in result.errors), result.errors


# ---------------------------------------------------------------------------
# 4) Held attachment: grip presence, finite inputs, 2D/3D tolerances, swing
# ---------------------------------------------------------------------------


def test_held_manifest_requires_finite_grip_norm():
    with pytest.raises(ValidationError):
        AssetManifest(
            id="wand01",
            kind=AssetKind.SVG_PROP,
            size_class=SizeClass.HAND_MEDIUM,
            placement=PlacementMode.HELD,
            attach_to="hero.hand_R",
        )
    for bad_grip in [
        (float("nan"), 0.5),
        (0.5, float("inf")),
        (-0.1, 0.5),
        (0.5, 1.1),
        (0.5,),
    ]:
        with pytest.raises(ValidationError):
            held_manifest(grip_norm=bad_grip)

    # Even if a manifest instance is mutated past validation, Math QA must fail closed.
    bypass_missing = held_manifest().model_copy(update={"grip_norm": None})
    report = check_attachment_math(
        bypass_missing,
        coordinate_system="2d_y_down",
        asset_bbox=(0, 0, 100, 200),
        socket_pos=(0, 0),
    )
    assert report.passed is False
    assert any("grip_norm is required" in error for error in report.errors)

    bypass_nan = held_manifest().model_copy(
        update={"grip_norm": (float("nan"), 0.5)}
    )
    report_nan = check_attachment_math(
        bypass_nan,
        coordinate_system="2d_y_down",
        asset_bbox=(0, 0, 100, 200),
        socket_pos=(0, 0),
    )
    assert report_nan.passed is False
    assert any("grip_norm" in error for error in report_nan.errors)


def test_held_math_qa_rejects_nonfinite_inputs():
    manifest = held_manifest()
    invalid_calls = [
        {"socket_pos": (float("nan"), 0.0)},
        {"socket_pos": (0.0, float("inf"))},
        {"transform": {"scale": float("inf")}},
        {"transform": {"scale": float("nan")}},
        {"transform": {"rotation_deg": float("nan")}},
        {"transform": {"translation": (float("inf"), 0.0)}},
    ]
    for extra in invalid_calls:
        report = check_attachment_math(
            manifest,
            coordinate_system="2d_y_down",
            asset_bbox=(0, 0, 100, 200),
            **extra,
        )
        assert report.passed is False
        assert report.errors

    report_bad_bbox = check_attachment_math(
        manifest,
        coordinate_system="2d_y_down",
        asset_bbox=(0, 0, float("nan"), 200),
        socket_pos=(0, 0),
    )
    assert report_bad_bbox.passed is False
    assert report_bad_bbox.errors

    report_bad_system = check_attachment_math(
        manifest,
        coordinate_system="isometric",
        asset_bbox=(0, 0, 100, 200),
        socket_pos=(0, 0),
    )
    assert report_bad_system.passed is False
    assert report_bad_system.errors


def test_held_2d_grip_socket_tolerance_and_swing():
    manifest = held_manifest(grip_norm=(0.5, 0.75), max_swing_deg=20.0)
    bbox = (0, 0, 100, 200)  # grip local = (50, 150)
    transform = {"translation": (200.0, 300.0), "scale": 1.0, "rotation_deg": 0.0}

    within = check_attachment_math(
        manifest,
        coordinate_system="2d_y_down",
        asset_bbox=bbox,
        socket_pos=(200.75, 300.0),
        transform=transform,
    )
    assert within.passed is True
    assert within.metrics["grip_world"] == pytest.approx((200.0, 300.0))
    assert within.metrics["grip_socket_distance"] == pytest.approx(0.75)

    outside = check_attachment_math(
        manifest,
        coordinate_system="2d_y_down",
        asset_bbox=bbox,
        socket_pos=(201.5, 300.0),
        transform=transform,
    )
    assert outside.passed is False
    assert any("1px" in error for error in outside.errors)

    too_much_rotation = check_attachment_math(
        manifest,
        coordinate_system="2d_y_down",
        asset_bbox=bbox,
        socket_pos=(200.0, 300.0),
        transform={"translation": (200.0, 300.0), "rotation_deg": 20.001},
    )
    assert too_much_rotation.passed is False
    assert any("swing" in error for error in too_much_rotation.errors)


def test_held_3d_grip_socket_tolerance_and_swing():
    manifest = prefab3d_manifest(id="staff01", grip_norm=(0.5, 0.5), max_swing_deg=25.0)
    bbox = {"min": (0.0, 0.0, 0.0), "max": (0.2, 1.0, 0.2)}
    base_transform = {"position": (1.0, 2.0, 3.0), "scale": 0.5}

    within = check_attachment_math(
        manifest,
        coordinate_system="3d_y_up",
        asset_bbox=bbox,
        socket_pos=(1.0, 2.009, 3.0),
        transform=base_transform,
    )
    assert within.passed is True
    assert within.metrics["grip_world"] == pytest.approx((1.0, 2.0, 3.0))
    assert within.metrics["grip_socket_distance"] == pytest.approx(0.009)

    outside = check_attachment_math(
        manifest,
        coordinate_system="3d_y_up",
        asset_bbox=bbox,
        socket_pos=(1.0, 2.011, 3.0),
        transform=base_transform,
    )
    assert outside.passed is False
    assert any("0.01m" in error for error in outside.errors)

    swung = check_attachment_math(
        manifest,
        coordinate_system="3d_y_up",
        asset_bbox=bbox,
        socket_pos=(1.0, 2.0, 3.0),
        transform={"position": (1.0, 2.0, 3.0), "rotation_y_deg": 25.5},
    )
    assert swung.passed is False
    assert any("swing" in error for error in swung.errors)

    nonfinite = check_attachment_math(
        manifest,
        coordinate_system="3d_y_up",
        asset_bbox={"min": (0.0, 0.0, 0.0), "max": (float("inf"), 1.0, 0.2)},
        socket_pos=(1.0, 2.0, 3.0),
    )
    assert nonfinite.passed is False
    assert nonfinite.errors


# ---------------------------------------------------------------------------
# 5) Grounded contact tolerances
# ---------------------------------------------------------------------------


def test_grounded_2d_hover_penetration_and_tolerance():
    manifest = grounded_manifest(base_norm=(0.5, 1.0))
    bbox = (0, 0, 100, 100)  # base local = (50, 100)

    def run(translation_y, surface_y=100.0):
        return check_attachment_math(
            manifest,
            coordinate_system="2d_y_down",
            asset_bbox=bbox,
            surface_top_y=surface_y,
            transform={"translation": (0.0, translation_y)},
        )

    exact = run(100.0)
    assert exact.passed is True
    assert exact.metrics["ground_gap"] == pytest.approx(0.0)

    for inside_y in (101.5, 98.2):
        report = run(inside_y)
        assert report.passed is True, report.errors

    floating = run(115.0)
    assert floating.passed is False
    assert floating.metrics["ground_gap"] == pytest.approx(15.0)
    assert any("2px" in error for error in floating.errors)

    penetrating = run(90.0)
    assert penetrating.passed is False
    assert penetrating.metrics["ground_gap"] == pytest.approx(-10.0)
    assert any("2px" in error for error in penetrating.errors)

    slightly_off = run(102.5)
    assert slightly_off.passed is False
    assert any("2px" in error for error in slightly_off.errors)

    missing_surface = check_attachment_math(
        manifest,
        coordinate_system="2d_y_down",
        asset_bbox=bbox,
        transform={"translation": (0.0, 100.0)},
    )
    assert missing_surface.passed is False
    assert any("surface_top_y is required" in error for error in missing_surface.errors)

    bad_surface = run(100.0, surface_y=float("nan"))
    assert bad_surface.passed is False
    assert any("surface_top_y" in error for error in bad_surface.errors)


def test_grounded_3d_hover_penetration_and_tolerance():
    manifest = AssetManifest(
        id="crate3d",
        kind=AssetKind.PREFAB_3D,
        size_class=SizeClass.FURNITURE,
        placement=PlacementMode.GROUNDED,
        attach_to="floor.ground",
        base_norm=(0.5, 1.0),
    )
    bbox = {"min": (0.0, 0.0, 0.0), "max": (0.5, 1.0, 0.5)}

    def run(translation_y, surface_y=0.0):
        return check_attachment_math(
            manifest,
            coordinate_system="3d_y_up",
            asset_bbox=bbox,
            surface_top_y=surface_y,
            transform={"position": (0.0, translation_y, 0.0)},
        )

    assert run(0.0).passed is True
    for inside_y in (0.004, -0.0045):
        report = run(inside_y)
        assert report.passed is True, report.errors

    floating = run(0.08)
    assert floating.passed is False
    assert floating.metrics["ground_gap"] == pytest.approx(0.08)
    assert any("0.005m" in error for error in floating.errors)

    penetrating = run(-0.05)
    assert penetrating.passed is False
    assert penetrating.metrics["ground_gap"] == pytest.approx(-0.05)
    assert any("0.005m" in error for error in penetrating.errors)

    beyond_tolerance = run(0.006)
    assert beyond_tolerance.passed is False
    assert any("0.005m" in error for error in beyond_tolerance.errors)

    missing_surface = check_attachment_math(
        manifest,
        coordinate_system="3d_y_up",
        asset_bbox=bbox,
        transform={"position": (0.0, 0.0, 0.0)},
    )
    assert missing_surface.passed is False
    assert any("surface_top_y is required" in error for error in missing_surface.errors)


# ---------------------------------------------------------------------------
# 6) Head overlap guard and worn exemptions
# ---------------------------------------------------------------------------


def test_held_head_overlap_rejects_more_than_fifteen_percent():
    manifest = held_manifest(grip_norm=(0.5, 0.5), max_swing_deg=20.0)
    bbox = (0, 0, 100, 100)  # pivot = (50, 50)
    head_bbox = (0, 0, 100, 100)

    heavy = check_attachment_math(
        manifest,
        coordinate_system="2d_y_down",
        asset_bbox=bbox,
        socket_pos=(50.0, 70.0),
        head_bbox=head_bbox,
        transform={"translation": (50.0, 70.0)},  # prop spans y 20..120 -> 80% overlap
    )
    assert heavy.passed is False
    assert heavy.metrics["head_overlap_ratio"] == pytest.approx(0.8)
    assert any("head overlap" in error for error in heavy.errors)

    allowed = check_attachment_math(
        manifest.model_copy(update={"allow_head_overlap": True}),
        coordinate_system="2d_y_down",
        asset_bbox=bbox,
        socket_pos=(50.0, 70.0),
        head_bbox=head_bbox,
        transform={"translation": (50.0, 70.0)},
    )
    assert allowed.passed is True

    light = check_attachment_math(
        manifest,
        coordinate_system="2d_y_down",
        asset_bbox=bbox,
        socket_pos=(50.0, 140.0),
        head_bbox=head_bbox,
        transform={"translation": (50.0, 140.0)},  # prop spans y 90..190 -> 10% overlap
    )
    assert light.passed is True
    assert light.metrics["head_overlap_ratio"] == pytest.approx(0.1)


def test_worn_head_socket_exempts_head_overlap():
    worn_head = worn_manifest(attach_to="hero.head_top", grip_norm=(0.5, 0.5))
    bbox = (0, 0, 100, 50)  # pivot = (50, 25), prop spans y 25..75
    head_bbox = (0, 0, 100, 100)

    report = check_attachment_math(
        worn_head,
        coordinate_system="2d_y_down",
        asset_bbox=bbox,
        socket_pos=(50.0, 50.0),
        head_bbox=head_bbox,
        transform={"translation": (50.0, 50.0)},
    )
    assert report.passed is True
    assert report.metrics["head_overlap_ratio"] == pytest.approx(0.5)

    worn_waist = worn_manifest(attach_to="hero.waist", grip_norm=(0.5, 0.5))
    report_waist = check_attachment_math(
        worn_waist,
        coordinate_system="2d_y_down",
        asset_bbox=bbox,
        socket_pos=(50.0, 50.0),
        head_bbox=head_bbox,
        transform={"translation": (50.0, 50.0)},
    )
    assert report_waist.passed is False
    assert any("head overlap" in error for error in report_waist.errors)


def test_3d_head_overlap_guard_and_worn_exemption():
    manifest = prefab3d_manifest(grip_norm=(0.5, 0.5), max_swing_deg=25.0)
    bbox = {"min": (0.0, 0.0, 0.0), "max": (1.0, 1.0, 1.0)}
    head_bbox = {"min": (0.0, 0.0, 0.0), "max": (1.0, 1.0, 1.0)}

    report = check_attachment_math(
        manifest,
        coordinate_system="3d_y_up",
        asset_bbox=bbox,
        socket_pos=(0.4, 0.4, 0.4),
        head_bbox=head_bbox,
        transform={"position": (0.4, 0.4, 0.4), "scale": 1.0},
    )
    assert report.passed is False
    assert report.metrics["head_overlap_ratio"] == pytest.approx(0.9**3)
    assert any("head overlap" in error for error in report.errors)

    covered = check_attachment_math(
        manifest.model_copy(update={"allow_head_overlap": True}),
        coordinate_system="3d_y_up",
        asset_bbox=bbox,
        socket_pos=(0.4, 0.4, 0.4),
        head_bbox=head_bbox,
        transform={"position": (0.4, 0.4, 0.4), "scale": 1.0},
    )
    assert covered.passed is True

    worn_head = prefab3d_manifest(
        id="hat3d01",
        kind=AssetKind.SVG_ACCESSORY,
        placement=PlacementMode.WORN,
        attach_to="hero.head_top",
        grip_norm=(0.5, 0.5),
    )
    worn_report = check_attachment_math(
        worn_head,
        coordinate_system="3d_y_up",
        asset_bbox=bbox,
        socket_pos=(0.4, 0.4, 0.4),
        head_bbox=head_bbox,
        transform={"position": (0.4, 0.4, 0.4), "scale": 1.0},
    )
    assert worn_report.passed is True
    assert worn_report.metrics["head_overlap_ratio"] == pytest.approx(0.9**3)


# ---------------------------------------------------------------------------
# 7) Light-source anchor tracks the prop transform
# ---------------------------------------------------------------------------


def test_2d_light_source_tracks_translate_scale_rotate_about_grip():
    manifest = held_manifest(
        grip_norm=(0.5, 0.75),
        max_swing_deg=25.0,
        light_source={
            "norm_pos": (0.5, 0.28),
            "color": "#ffaa00",
            "radius_ratio": 1.2,
            "intensity": 0.8,
        },
    )
    bbox = (0.0, 0.0, 100.0, 200.0)
    scale = 0.75
    rotation_deg = 12.0
    translation = (300.0, 400.0)
    pivot = (50.0, 150.0)
    light_local = (50.0, 56.0)

    rad = math.radians(rotation_deg)
    dx = (light_local[0] - pivot[0]) * scale
    dy = (light_local[1] - pivot[1]) * scale
    expected_light = (
        translation[0] + math.cos(rad) * dx - math.sin(rad) * dy,
        translation[1] + math.sin(rad) * dx + math.cos(rad) * dy,
    )
    transform = {
        "translation": translation,
        "scale": scale,
        "rotation_deg": rotation_deg,
    }

    report = check_attachment_math(
        manifest,
        coordinate_system="2d_y_down",
        asset_bbox=bbox,
        socket_pos=(300.0, 400.0),
        transform=transform,
        world_light_pos=expected_light,
    )
    assert report.passed is True, report.errors
    assert report.metrics["light_position_error"] < 1e-4
    assert report.metrics["world_light_pos"] == pytest.approx(expected_light, abs=1e-9)

    no_explicit_light = check_attachment_math(
        manifest,
        coordinate_system="2d_y_down",
        asset_bbox=bbox,
        socket_pos=(300.0, 400.0),
        transform=transform,
    )
    assert no_explicit_light.passed is True
    assert no_explicit_light.metrics["world_light_pos"] == pytest.approx(
        expected_light, abs=1e-9
    )

    detached = check_attachment_math(
        manifest,
        coordinate_system="2d_y_down",
        asset_bbox=bbox,
        socket_pos=(300.0, 400.0),
        transform=transform,
        world_light_pos=(expected_light[0] + 0.01, expected_light[1]),
    )
    assert detached.passed is False
    assert any("light source" in error for error in detached.errors)


def test_3d_light_source_tracks_scale_yaw_and_translation():
    manifest = prefab3d_manifest(
        max_swing_deg=30.0,
        light_source={"norm_pos": (0.7, 0.28), "color": "#ffcc00"},
    )
    bbox = {"min": (0.0, 0.0, 0.0), "max": (0.2, 1.0, 0.2)}
    scale = 0.5
    rotation_y_deg = 30.0
    position = (1.0, 2.0, 3.0)
    pivot = (0.1, 0.5, 0.1)
    light_local = (0.14, 0.72, 0.1)  # min + 0.7*width, maxY - 0.28*height, center Z
    dx = (light_local[0] - pivot[0]) * scale
    dy = (light_local[1] - pivot[1]) * scale
    dz = (light_local[2] - pivot[2]) * scale
    rad = math.radians(rotation_y_deg)
    expected_light = (
        position[0] + math.cos(rad) * dx + math.sin(rad) * dz,
        position[1] + dy,
        position[2] - math.sin(rad) * dx + math.cos(rad) * dz,
    )
    report = check_attachment_math(
        manifest,
        coordinate_system="3d_y_up",
        asset_bbox=bbox,
        socket_pos=position,
        transform={
            "position": position,
            "scale": scale,
            "rotation_y_deg": rotation_y_deg,
        },
        world_light_pos=expected_light,
    )
    assert report.passed is True, report.errors
    assert report.metrics["light_position_error"] < 1e-4


# ---------------------------------------------------------------------------
# 8) Prefab store: slugs, drafts, promotion gates, tamper detection, cache
# ---------------------------------------------------------------------------


def draft_manifest(asset_id="crate01", **overrides):
    data = dict(
        id=asset_id,
        kind=AssetKind.PREFAB_3D,
        size_class=SizeClass.FURNITURE,
        placement=PlacementMode.GROUNDED,
        attach_to="floor.ground",
    )
    data.update(overrides)
    return AssetManifest(**data)


def test_prefab_store_uses_env_root(tmp_path, monkeypatch):
    target = tmp_path / "env_prefabs"
    monkeypatch.setenv("V7_PREFAB_STORE_DIR", str(target))
    store = PrefabStore()
    assert store.root == target.resolve()
    assert target.is_dir()


def test_prefab_store_blocks_traversal_and_unsafe_slugs(tmp_path):
    store = PrefabStore(tmp_path / "store")
    manifest = draft_manifest()
    evil_manifest = manifest.model_copy(update={"id": "../evil"})
    with pytest.raises(ValueError):
        store.save_draft(evil_manifest, b"payload")
    assert not (tmp_path / "evil").exists()

    with pytest.raises(ValueError):
        store.promote_to_verified("../evil", {"passed": True}, visual_qa_passed=True)
    with pytest.raises(ValueError):
        store.reject("../evil", "bad id")

    for bad_id in ["../evil", "..", "a/b", "/abs", "UPPER", "x", "", "a\\b"]:
        assert store.get_verified(bad_id) is None
        assert store.list_missing([bad_id, "crate01"]) == [bad_id, "crate01"]
    assert list(store.root.iterdir()) == []


def test_prefab_store_save_draft_forces_draft_hash_and_payload(tmp_path):
    store = PrefabStore(tmp_path / "store")
    payload = b"glTF-binary-placeholder"
    manifest = AssetManifest(
        id="lantern01",
        kind=AssetKind.PREFAB_3D,
        size_class=SizeClass.HAND_MEDIUM,
        placement=PlacementMode.HELD,
        attach_to="hero.hand_L",
        grip_norm=(0.5, 0.7),
        status=AssetStatus.VERIFIED,
        relative_asset_path="lantern01/payload.bin",
        content_hash="0" * 64,
        source=AssetSource.GENERATED,
        tags=["prop", "lantern"],
    )
    with pytest.raises(TypeError):
        store.save_draft(manifest, "not-bytes")  # type: ignore[arg-type]

    draft = store.save_draft(manifest, payload)
    assert draft.status == AssetStatus.DRAFT
    assert draft.relative_asset_path == "lantern01/payload.bin"
    assert draft.content_hash == hashlib.sha256(payload).hexdigest()
    assert (store.root / "lantern01" / "payload.bin").read_bytes() == payload
    assert store.get_verified("lantern01") is None

    stored = json.loads((store.root / "lantern01" / "manifest.json").read_text("utf-8"))
    assert stored["status"] == "draft"
    assert stored["content_hash"] == hashlib.sha256(payload).hexdigest()
    assert all(not p.name.endswith(".tmp") for p in (store.root / "lantern01").iterdir())


def test_prefab_store_promotion_requires_math_and_visual_qa(tmp_path):
    store = PrefabStore(tmp_path / "store")
    store.save_draft(draft_manifest("torch01"), b"torch-payload")

    failed_math = MathQAReport(passed=False, errors=["grip offset"])
    with pytest.raises(ValueError, match="math QA"):
        store.promote_to_verified("torch01", failed_math, visual_qa_passed=True)
    with pytest.raises(ValueError, match="math QA"):
        store.promote_to_verified("torch01", {"passed": False}, visual_qa_passed=True)

    passing = MathQAReport(
        passed=True, warnings=["ok"], metrics={"grip_socket_distance": 0.0}
    )
    with pytest.raises(ValueError, match="visual QA"):
        store.promote_to_verified("torch01", passing)
    with pytest.raises(ValueError, match="visual QA"):
        store.promote_to_verified("torch01", passing, visual_qa_passed=False)
    assert store.get_verified("torch01") is None

    verified = store.promote_to_verified("torch01", passing, visual_qa_passed=True)
    assert verified.status == AssetStatus.VERIFIED
    assert verified.qa_report["math"]["passed"] is True
    assert verified.qa_report["math"]["metrics"]["grip_socket_distance"] == 0.0
    assert verified.qa_report["visual_qa_passed"] is True

    fetched = store.get_verified("torch01")
    assert fetched is not None
    got_manifest, payload_path = fetched
    assert got_manifest.status == AssetStatus.VERIFIED
    assert payload_path == (store.root / "torch01" / "payload.bin").resolve()
    assert payload_path.read_bytes() == b"torch-payload"

    store.save_draft(draft_manifest("crate02"), b"crate-payload")
    verified2 = store.promote_to_verified(
        "crate02", {"passed": True, "metrics": {"ok": 1}}, require_visual_qa=False
    )
    assert verified2.status == AssetStatus.VERIFIED
    assert store.get_verified("crate02") is not None


def test_prefab_store_reject_and_tampered_payload_are_never_verified(tmp_path):
    store = PrefabStore(tmp_path / "store")
    store.save_draft(draft_manifest("statue01"), b"genuine")
    rejected = store.reject("statue01", "silhouette mismatch")
    assert rejected.status == AssetStatus.REJECTED
    assert rejected.qa_report["rejection_reason"] == "silhouette mismatch"
    assert store.get_verified("statue01") is None
    with pytest.raises(ValueError, match="rejected"):
        store.promote_to_verified("statue01", {"passed": True}, visual_qa_passed=True)

    store.save_draft(draft_manifest("barrel01"), b"original-bytes")
    store.promote_to_verified("barrel01", {"passed": True}, visual_qa_passed=True)
    assert store.get_verified("barrel01") is not None
    (store.root / "barrel01" / "payload.bin").write_bytes(b"tampered-bytes")
    assert store.get_verified("barrel01") is None

    store.save_draft(draft_manifest("lantern02"), b"original")
    (store.root / "lantern02" / "payload.bin").write_bytes(b"tampered-before-promotion")
    with pytest.raises(ValueError, match="hash mismatch"):
        store.promote_to_verified("lantern02", {"passed": True}, visual_qa_passed=True)


def test_prefab_store_list_missing_returns_exact_missing_ids(tmp_path):
    store = PrefabStore(tmp_path / "store")

    store.save_draft(draft_manifest("verified01"), b"v")
    store.promote_to_verified("verified01", {"passed": True}, visual_qa_passed=True)

    store.save_draft(draft_manifest("draft01"), b"d")

    store.save_draft(draft_manifest("rejected01"), b"r")
    store.reject("rejected01", "bad")

    store.save_draft(draft_manifest("tampered01"), b"t")
    store.promote_to_verified("tampered01", {"passed": True}, visual_qa_passed=True)
    (store.root / "tampered01" / "payload.bin").write_bytes(b"x")

    required = [
        "missing01",
        "verified01",
        "draft01",
        "rejected01",
        "tampered01",
        "../evil",
    ]
    assert store.list_missing(required) == [
        "missing01",
        "draft01",
        "rejected01",
        "tampered01",
        "../evil",
    ]
