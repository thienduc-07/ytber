"""Offline SVG inspection, asset sizing, and attachment-space QA math."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from backend.director_v7.asset_manifest import AssetManifest, PlacementMode, SIZE_CLASS_RULES, SizeClass

_NUMBER = r"[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?"
_NUMBER_RE = re.compile(_NUMBER)
_PATH_TOKEN_RE = re.compile(rf"[MmLlHhVvCcQqZz]|{_NUMBER}")
_EXTERNAL_URL_RE = re.compile(r"^(?:https?:|//|file:|data:)", re.IGNORECASE)
_URL_FUNCTION_RE = re.compile(r"url\(\s*['\"]?([^)'\"]+)['\"]?\s*\)", re.IGNORECASE)


@dataclass
class SvgInspectResult:
    tight_view_box: Optional[Tuple[float, float, float, float]] = None
    content_bbox: Optional[Tuple[float, float, float, float]] = None
    margin_waste_ratio: float = 1.0
    sanitized_svg: Optional[str] = None
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


@dataclass
class ScaleClampResult:
    applied_scale: float
    final_height: float
    effective_ratio: float
    clamped: bool
    warnings: List[str] = field(default_factory=list)


@dataclass
class MathQAReport:
    passed: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _parse_numbers(value: str, *, expected: Optional[int] = None) -> List[float]:
    vals = [float(item) for item in re.findall(_NUMBER, value or "")]
    residue = re.sub(_NUMBER, "", value or "").replace(",", "").strip()
    if residue or (expected is not None and len(vals) != expected):
        raise ValueError(f"invalid numeric SVG attribute: {value!r}")
    if not all(math.isfinite(v) for v in vals):
        raise ValueError("SVG numeric attributes must be finite")
    return vals


def _unsafe_svg_reason(root: ET.Element) -> Optional[str]:
    for node in root.iter():
        tag = _local_name(node.tag)
        if tag in {"script", "foreignobject"}:
            return f"forbidden SVG element <{tag}>"
        if tag == "image":
            href = next((v for k, v in node.attrib.items() if _local_name(k) == "href"), "")
            if href and _EXTERNAL_URL_RE.match(href.strip()):
                return "external image reference is forbidden"
        for key, raw_value in node.attrib.items():
            name = _local_name(key)
            value = str(raw_value).strip()
            if name.startswith("on"):
                return f"event attribute {name!r} is forbidden"
            if "javascript:" in value.lower():
                return "javascript: references are forbidden"
            if name == "href" and _EXTERNAL_URL_RE.match(value):
                return "external href is forbidden"
            for match in _URL_FUNCTION_RE.finditer(value):
                if _EXTERNAL_URL_RE.match(match.group(1).strip()):
                    return "external CSS url() reference is forbidden"
        if node.text and "javascript:" in node.text.lower():
            return "javascript: references are forbidden"
    return None


def _parse_transform(value: Optional[str]) -> Tuple[float, float, float, float]:
    """Return axis-aligned (sx, sy, tx, ty) for basic SVG translate/scale lists."""
    if not value:
        return 1.0, 1.0, 0.0, 0.0
    matches = list(re.finditer(r"(translate|scale)\s*\(([^)]*)\)", value, re.IGNORECASE))
    residue = value
    for match in reversed(matches):
        residue = residue[:match.start()] + residue[match.end():]
    if residue.replace(",", "").strip():
        raise ValueError(f"unsupported SVG transform: {value!r}")
    sx = sy = 1.0
    tx = ty = 0.0
    for match in matches:
        args = _parse_numbers(match.group(2))
        name = match.group(1).lower()
        if name == "translate" and 1 <= len(args) <= 2:
            # SVG transform lists post-multiply each operation.
            tx += sx * args[0]
            ty += sy * (args[1] if len(args) == 2 else 0.0)
        elif name == "scale" and 1 <= len(args) <= 2:
            sx *= args[0]
            sy *= args[1] if len(args) == 2 else args[0]
        else:
            raise ValueError(f"invalid SVG {name}() transform")
    if not all(math.isfinite(v) for v in (sx, sy, tx, ty)):
        raise ValueError("SVG transform must be finite")
    return sx, sy, tx, ty


def _combine_transform(
    parent: Tuple[float, float, float, float],
    local: Tuple[float, float, float, float],
) -> Tuple[float, float, float, float]:
    psx, psy, ptx, pty = parent
    lsx, lsy, ltx, lty = local
    return psx * lsx, psy * lsy, psx * ltx + ptx, psy * lty + pty


def _transform_bbox(
    bbox: Tuple[float, float, float, float],
    transform: Tuple[float, float, float, float],
) -> Tuple[float, float, float, float]:
    x0, y0, x1, y1 = bbox
    sx, sy, tx, ty = transform
    xs = (x0 * sx + tx, x1 * sx + tx)
    ys = (y0 * sy + ty, y1 * sy + ty)
    return min(xs), min(ys), max(xs), max(ys)


def _curve_extrema_points(points: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """Return endpoints and exact axis extrema for quadratic/cubic Beziers."""
    if len(points) == 3:
        p0, p1, p2 = points
        candidates = {0.0, 1.0}
        for axis in (0, 1):
            denom = p0[axis] - 2.0 * p1[axis] + p2[axis]
            if abs(denom) > 1e-14:
                t = (p0[axis] - p1[axis]) / denom
                if 0.0 < t < 1.0:
                    candidates.add(t)
        return [
            ((1-t)*(1-t)*p0[0] + 2*(1-t)*t*p1[0] + t*t*p2[0],
             (1-t)*(1-t)*p0[1] + 2*(1-t)*t*p1[1] + t*t*p2[1])
            for t in candidates
        ]
    if len(points) == 4:
        p0, p1, p2, p3 = points
        candidates = {0.0, 1.0}
        for axis in (0, 1):
            a = -p0[axis] + 3*p1[axis] - 3*p2[axis] + p3[axis]
            b = 3*p0[axis] - 6*p1[axis] + 3*p2[axis]
            c = -3*p0[axis] + 3*p1[axis]
            qa, qb, qc = 3*a, 2*b, c
            if abs(qa) < 1e-14:
                if abs(qb) > 1e-14:
                    t = -qc / qb
                    if 0.0 < t < 1.0:
                        candidates.add(t)
                continue
            disc = qb*qb - 4*qa*qc
            if disc >= 0.0:
                root = math.sqrt(disc)
                for t in ((-qb-root)/(2*qa), (-qb+root)/(2*qa)):
                    if 0.0 < t < 1.0:
                        candidates.add(t)
        result = []
        for t in candidates:
            mt = 1.0 - t
            result.append((
                mt**3*p0[0] + 3*mt*mt*t*p1[0] + 3*mt*t*t*p2[0] + t**3*p3[0],
                mt**3*p0[1] + 3*mt*mt*t*p1[1] + 3*mt*t*t*p2[1] + t**3*p3[1],
            ))
        return result
    return list(points)


def _path_points(path_data: str) -> List[Tuple[float, float]]:
    tokens = _PATH_TOKEN_RE.findall(path_data or "")
    residue = _PATH_TOKEN_RE.sub("", path_data or "").replace(",", "").strip()
    if residue:
        raise ValueError(f"unsupported path syntax: {residue[:24]!r}")
    points: List[Tuple[float, float]] = []
    current = (0.0, 0.0)
    subpath = current
    command: Optional[str] = None
    index = 0

    def number() -> float:
        nonlocal index
        if index >= len(tokens) or tokens[index].isalpha():
            raise ValueError("incomplete SVG path command")
        value = float(tokens[index])
        index += 1
        if not math.isfinite(value):
            raise ValueError("SVG path values must be finite")
        return value

    while index < len(tokens):
        if tokens[index].isalpha():
            command = tokens[index]
            index += 1
        if command is None:
            raise ValueError("SVG path data must start with a command")
        upper = command.upper()
        relative = command.islower()
        if upper == "Z":
            points.extend((current, subpath))
            current = subpath
            command = None
            continue
        if upper not in {"M", "L", "H", "V", "C", "Q"}:
            raise ValueError(f"unsupported SVG path command {command!r}")

        consumed = False
        while index < len(tokens) and not tokens[index].isalpha():
            consumed = True
            x0, y0 = current
            if upper in {"M", "L"}:
                x, y = number(), number()
                end = (x0 + x, y0 + y) if relative else (x, y)
                if upper == "M":
                    points.append(end)
                    current = end
                    subpath = end
                    command = "l" if relative else "L"
                    upper = "L"
                else:
                    points.extend((current, end))
                    current = end
            elif upper == "H":
                x = number()
                end = (x0 + x, y0) if relative else (x, y0)
                points.extend((current, end))
                current = end
            elif upper == "V":
                y = number()
                end = (x0, y0 + y) if relative else (x0, y)
                points.extend((current, end))
                current = end
            elif upper == "C":
                raw = [number() for _ in range(6)]
                coords = [(raw[i], raw[i+1]) for i in (0, 2, 4)]
                if relative:
                    coords = [(x0+x, y0+y) for x, y in coords]
                curve = [current, coords[0], coords[1], coords[2]]
                points.extend(_curve_extrema_points(curve))
                current = coords[2]
            elif upper == "Q":
                raw = [number() for _ in range(4)]
                coords = [(raw[i], raw[i+1]) for i in (0, 2)]
                if relative:
                    coords = [(x0+x, y0+y) for x, y in coords]
                curve = [current, coords[0], coords[1]]
                points.extend(_curve_extrema_points(curve))
                current = coords[1]
        if not consumed:
            raise ValueError("SVG path command has no parameters")
    return points


def _points_to_bbox(points: Sequence[Tuple[float, float]]) -> Optional[Tuple[float, float, float, float]]:
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _element_bbox(element: ET.Element) -> Optional[Tuple[float, float, float, float]]:
    tag = _local_name(element.tag)
    attrs = element.attrib
    points: List[Tuple[float, float]] = []
    if tag == "rect":
        x = _parse_numbers(attrs.get("x", "0"), expected=1)[0]
        y = _parse_numbers(attrs.get("y", "0"), expected=1)[0]
        w = _parse_numbers(attrs.get("width", "0"), expected=1)[0]
        h = _parse_numbers(attrs.get("height", "0"), expected=1)[0]
        if w <= 0 or h <= 0:
            return None
        points = [(x, y), (x+w, y+h)]
    elif tag in {"circle", "ellipse"}:
        cx = _parse_numbers(attrs.get("cx", "0"), expected=1)[0]
        cy = _parse_numbers(attrs.get("cy", "0"), expected=1)[0]
        if tag == "circle":
            rx = ry = _parse_numbers(attrs.get("r", "0"), expected=1)[0]
        else:
            rx = _parse_numbers(attrs.get("rx", "0"), expected=1)[0]
            ry = _parse_numbers(attrs.get("ry", "0"), expected=1)[0]
        if rx <= 0 or ry <= 0:
            return None
        points = [(cx-rx, cy-ry), (cx+rx, cy+ry)]
    elif tag == "line":
        points = [
            (_parse_numbers(attrs.get("x1", "0"), expected=1)[0], _parse_numbers(attrs.get("y1", "0"), expected=1)[0]),
            (_parse_numbers(attrs.get("x2", "0"), expected=1)[0], _parse_numbers(attrs.get("y2", "0"), expected=1)[0]),
        ]
    elif tag in {"polyline", "polygon"}:
        values = _parse_numbers(attrs.get("points", ""))
        if len(values) < 4 or len(values) % 2:
            return None
        points = [(values[i], values[i+1]) for i in range(0, len(values), 2)]
    elif tag == "path":
        points = _path_points(attrs.get("d", ""))
    else:
        return None

    bbox = _points_to_bbox(points)
    if bbox is None:
        return None
    if attrs.get("stroke") and attrs.get("stroke", "").lower() != "none":
        stroke = _parse_numbers(attrs.get("stroke-width", "1"), expected=1)[0]
        if stroke > 0:
            pad = stroke / 2.0
            bbox = bbox[0]-pad, bbox[1]-pad, bbox[2]+pad, bbox[3]+pad
    return bbox


def sanitize_and_measure_svg(svg_text: str, *, allow_extreme_aspect: bool = False) -> SvgInspectResult:
    """Reject unsafe SVG and return a tight primitive-content bbox in source viewBox coordinates."""
    result = SvgInspectResult()
    if not isinstance(svg_text, str) or not svg_text.strip():
        result.errors.append("SVG input is empty")
        return result
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", svg_text, re.IGNORECASE):
        result.errors.append("DOCTYPE/ENTITY declarations are forbidden")
        return result
    if "javascript:" in svg_text.lower():
        result.errors.append("javascript: references are forbidden")
        return result
    try:
        root = ET.fromstring(svg_text)
    except (ET.ParseError, ValueError) as exc:
        result.errors.append(f"SVG XML parse error: {exc}")
        return result
    if _local_name(root.tag) != "svg":
        result.errors.append("SVG root element must be <svg>")
        return result
    unsafe = _unsafe_svg_reason(root)
    if unsafe:
        result.errors.append(unsafe)
        return result

    try:
        raw_view_box = root.attrib.get("viewBox") or root.attrib.get("viewbox")
        if not raw_view_box:
            raise ValueError("SVG viewBox is required")
        vx, vy, vw, vh = _parse_numbers(raw_view_box, expected=4)
        if vw <= 0 or vh <= 0:
            raise ValueError("SVG viewBox width and height must be positive")
        view_area = vw * vh
        content_boxes: List[Tuple[float, float, float, float]] = []

        def visit(node: ET.Element, parent_transform: Tuple[float, float, float, float]) -> None:
            tag = _local_name(node.tag)
            if tag in {"defs", "clippath", "mask", "symbol", "metadata", "title", "desc", "style"}:
                return
            if node.attrib.get("display", "").lower() == "none" or node.attrib.get("visibility", "").lower() == "hidden":
                return
            try:
                own = _combine_transform(parent_transform, _parse_transform(node.attrib.get("transform")))
                local_bbox = _element_bbox(node)
            except ValueError:
                raise
            if local_bbox:
                transformed = _transform_bbox(local_bbox, own)
                if all(math.isfinite(v) for v in transformed):
                    content_boxes.append(transformed)
            for child in list(node):
                visit(child, own)

        visit(root, (1.0, 1.0, 0.0, 0.0))
        if not content_boxes:
            raise ValueError("SVG has no measurable visible primitive content")
        min_x = min(box[0] for box in content_boxes)
        min_y = min(box[1] for box in content_boxes)
        max_x = max(box[2] for box in content_boxes)
        max_y = max(box[3] for box in content_boxes)
        width = max_x - min_x
        height = max_y - min_y
        if not all(math.isfinite(v) for v in (min_x, min_y, width, height)) or width <= 0 or height <= 0:
            raise ValueError("SVG content bbox is empty, non-finite, or has non-positive area")
        aspect = width / height
        if not allow_extreme_aspect and (aspect > 8.0 or aspect < 1.0 / 8.0):
            raise ValueError(f"SVG content aspect ratio {aspect:.4g} is outside allowed [1:8, 8:1]")
        waste = 1.0 - min(1.0, (width * height) / view_area)
        content_bbox = (min_x, min_y, width, height)
        result.content_bbox = content_bbox
        result.tight_view_box = content_bbox
        result.margin_waste_ratio = max(0.0, min(1.0, waste))
        if root.tag.startswith("{http://www.w3.org/2000/svg}"):
            ET.register_namespace("", "http://www.w3.org/2000/svg")
        result.sanitized_svg = ET.tostring(root, encoding="unicode")
    except (ValueError, OverflowError) as exc:
        result.errors.append(str(exc))
    return result


def compute_clamped_scale(
    raw_height: float,
    char_height: float,
    size_class: SizeClass | str,
    requested_ratio: Optional[float] = None,
) -> ScaleClampResult:
    """Clamp a requested prop/character height ratio and return the resulting uniform scale."""
    raw = float(raw_height)
    character = float(char_height)
    if not math.isfinite(raw) or raw <= 0:
        raise ValueError("raw_height must be finite and positive")
    if not math.isfinite(character) or character <= 0:
        raise ValueError("char_height must be finite and positive")
    key = size_class if isinstance(size_class, SizeClass) else SizeClass(str(size_class))
    rule = SIZE_CLASS_RULES[key]
    requested = rule["default_ratio_h"] if requested_ratio is None else float(requested_ratio)
    if not math.isfinite(requested):
        raise ValueError("requested_ratio must be finite")
    applied = min(rule["max_ratio_h"], max(rule["min_ratio_h"], requested))
    clamped = requested_ratio is not None and not math.isclose(applied, requested, rel_tol=0.0, abs_tol=1e-12)
    final_height = character * applied
    return ScaleClampResult(
        applied_scale=final_height / raw,
        final_height=final_height,
        effective_ratio=final_height / character,
        clamped=clamped,
        warnings=[f"requested ratio {requested:g} clamped to {applied:g}"] if clamped else [],
    )


def _finite_values(values: Sequence[Any], label: str, errors: List[str]) -> Optional[Tuple[float, ...]]:
    try:
        parsed = tuple(float(v) for v in values)
    except (TypeError, ValueError):
        errors.append(f"{label} must contain finite numeric values")
        return None
    if not all(math.isfinite(v) for v in parsed):
        errors.append(f"{label} must contain finite numeric values")
        return None
    return parsed


def _bbox2(value: Any, label: str, errors: List[str]) -> Optional[Tuple[float, float, float, float]]:
    if isinstance(value, Mapping):
        raw = (value.get("x"), value.get("y"), value.get("width"), value.get("height"))
    else:
        raw = value if isinstance(value, (tuple, list)) else ()
    parsed = _finite_values(raw, label, errors)
    if parsed is None or len(parsed) != 4:
        if parsed is not None:
            errors.append(f"{label} must be (x, y, width, height)")
        return None
    x, y, w, h = parsed
    if w <= 0 or h <= 0:
        errors.append(f"{label} width and height must be positive")
        return None
    return x, y, w, h


def _bbox3(value: Any, label: str, errors: List[str]) -> Optional[Tuple[float, ...]]:
    if isinstance(value, Mapping):
        lo = _finite_values(value.get("min", ()), f"{label}.min", errors)
        hi = _finite_values(value.get("max", ()), f"{label}.max", errors)
        if lo is None or hi is None or len(lo) != 3 or len(hi) != 3:
            errors.append(f"{label} must have 3D min/max vectors")
            return None
        parsed = lo + hi
    else:
        parsed_value = _finite_values(value if isinstance(value, (tuple, list)) else (), label, errors)
        if parsed_value is None or len(parsed_value) != 6:
            if parsed_value is not None:
                errors.append(f"{label} must contain minX,minY,minZ,maxX,maxY,maxZ")
            return None
        parsed = parsed_value
    if any(parsed[i+3] <= parsed[i] for i in range(3)):
        errors.append(f"{label} must have positive extents")
        return None
    return parsed


def _transform_2d(
    point: Tuple[float, float],
    pivot: Tuple[float, float],
    transform: Mapping[str, Any],
    default_translation: Tuple[float, float] = (0.0, 0.0),
) -> Tuple[float, float]:
    raw_scale = transform.get("scale", 1.0)
    if isinstance(raw_scale, (tuple, list)):
        sx, sy = float(raw_scale[0]), float(raw_scale[1])
    else:
        sx = sy = float(raw_scale)
    rotation = math.radians(float(transform.get("rotation_deg", transform.get("rotationDeg", 0.0))))
    translation = transform.get("translation")
    if translation is not None:
        tx, ty = float(translation[0]), float(translation[1])
    else:
        tx = float(transform.get("tx", default_translation[0]))
        ty = float(transform.get("ty", default_translation[1]))
    dx = (point[0] - pivot[0]) * sx
    dy = (point[1] - pivot[1]) * sy
    c, s = math.cos(rotation), math.sin(rotation)
    return tx + c*dx - s*dy, ty + s*dx + c*dy


def _transform_3d(
    point: Tuple[float, float, float],
    pivot: Tuple[float, float, float],
    transform: Mapping[str, Any],
    default_translation: Tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> Tuple[float, float, float]:
    raw_scale = transform.get("scale", 1.0)
    if isinstance(raw_scale, (tuple, list)):
        sx, sy, sz = (float(raw_scale[i]) for i in range(3))
    else:
        sx = sy = sz = float(raw_scale)
    raw_translation = transform.get("position", transform.get("translation"))
    if raw_translation is None:
        translation = default_translation
    else:
        translation = tuple(float(raw_translation[i]) for i in range(3))
    yaw = math.radians(float(transform.get("rotation_y_deg", transform.get("rotationYDeg", 0.0))))
    dx = (point[0]-pivot[0]) * sx
    dy = (point[1]-pivot[1]) * sy
    dz = (point[2]-pivot[2]) * sz
    c, s = math.cos(yaw), math.sin(yaw)
    return translation[0] + c*dx + s*dz, translation[1] + dy, translation[2] - s*dx + c*dz


def check_attachment_math(
    manifest: AssetManifest,
    *,
    coordinate_system: str,
    asset_bbox: Any,
    socket_pos: Optional[Sequence[float]] = None,
    surface_top_y: Optional[float] = None,
    head_bbox: Any = None,
    transform: Optional[Mapping[str, Any]] = None,
    world_light_pos: Optional[Sequence[float]] = None,
) -> MathQAReport:
    """Validate grip/contact/overlap/light alignment using 2D Y-down or 3D Y-up coordinates.

    ``asset_bbox`` is (x,y,width,height) for 2D, or a {min:[x,y,z], max:[x,y,z]} mapping
    for 3D. Transform translation/position denotes the world location of the normalized
    grip pivot (held/worn) or base pivot (grounded); rotation is applied around that pivot.
    """
    errors: List[str] = []
    warnings: List[str] = []
    metrics: Dict[str, Any] = {}
    transform = dict(transform or {})
    ratio: Optional[float] = None
    if coordinate_system not in ("2d_y_down", "3d_y_up"):
        return MathQAReport(False, ["coordinate_system must be '2d_y_down' or '3d_y_up'"], [], {})
    is_2d = coordinate_system == "2d_y_down"
    bbox2 = _bbox2(asset_bbox, "asset_bbox", errors) if is_2d else None
    bbox3 = _bbox3(asset_bbox, "asset_bbox", errors) if not is_2d else None
    dim = 2 if is_2d else 3
    socket = _finite_values(socket_pos, "socket_pos", errors) if socket_pos is not None else None
    if socket is not None and len(socket) != dim:
        errors.append(f"socket_pos must have {dim} coordinates for {coordinate_system}")
        socket = None
    surface_y: Optional[float] = None
    if surface_top_y is not None:
        try:
            surface_y = float(surface_top_y)
            if not math.isfinite(surface_y):
                errors.append("surface_top_y must be finite")
                surface_y = None
        except (TypeError, ValueError):
            errors.append("surface_top_y must be finite")
    if manifest.grip_norm is not None and any(not math.isfinite(v) or v < 0 or v > 1 for v in manifest.grip_norm):
        errors.append("grip_norm must be finite and in [0, 1]")
    if any(not math.isfinite(v) or v < 0 or v > 1 for v in manifest.base_norm):
        errors.append("base_norm must be finite and in [0, 1]")

    scale_raw = transform.get("scale", 1.0)
    scale_values = scale_raw if isinstance(scale_raw, (tuple, list)) else (scale_raw,)
    expected_scale_count = 2 if is_2d else 3
    if isinstance(scale_raw, (tuple, list)) and len(scale_values) != expected_scale_count:
        errors.append(f"transform.scale must contain {expected_scale_count} values")
    _finite_values(scale_values, "transform.scale", errors)
    rotation_key = "rotation_deg" if is_2d else "rotation_y_deg"
    rotation_alias = "rotationDeg" if is_2d else "rotationYDeg"
    try:
        rotation = float(transform.get(rotation_key, transform.get(rotation_alias, 0.0)))
        if not math.isfinite(rotation):
            errors.append(f"transform.{rotation_key} must be finite")
    except (TypeError, ValueError):
        rotation = 0.0
        errors.append(f"transform.{rotation_key} must be finite")
    translation_values = transform.get("translation") if is_2d else transform.get("position", transform.get("translation"))
    if translation_values is not None:
        translation = _finite_values(translation_values, "transform.translation", errors)
        if translation is not None and len(translation) != dim:
            errors.append(f"transform.translation must contain {dim} values")
    elif is_2d:
        for key in ("tx", "ty"):
            if key in transform:
                try:
                    if not math.isfinite(float(transform[key])):
                        errors.append(f"transform.{key} must be finite")
                except (TypeError, ValueError):
                    errors.append(f"transform.{key} must be finite")
    if errors or (bbox2 is None and bbox3 is None):
        return MathQAReport(False, errors or ["asset_bbox is invalid"], warnings, metrics)

    grip_norm = manifest.grip_norm
    base_norm = manifest.base_norm
    if manifest.placement in (PlacementMode.HELD, PlacementMode.WORN):
        if grip_norm is None:
            errors.append("grip_norm is required for held/worn attachment QA")
        if socket is None:
            errors.append("socket_pos is required for held/worn attachment QA")
        swing = abs(rotation)
        max_swing = float(manifest.max_swing_deg or 0.0)
        if swing > max_swing + 1e-9:
            message = "keep_upright attachment exceeds its allowed swing" if manifest.keep_upright else f"rotation {swing:g}° exceeds max_swing_deg {max_swing:g}°"
            errors.append(message)

    if is_2d and bbox2:
        x, y, width, height = bbox2
        pivot_norm = grip_norm if manifest.placement in (PlacementMode.HELD, PlacementMode.WORN) and grip_norm else base_norm
        pivot = (x + pivot_norm[0]*width, y + pivot_norm[1]*height)
        if transform.get("translation") is None and socket is not None:
            default_translation = (socket[0], socket[1])
        else:
            default_translation = (0.0, 0.0)
        def apply2(point: Tuple[float, float]) -> Tuple[float, float]:
            return _transform_2d(point, pivot, transform, default_translation)
        prop_corners = [apply2((x,y)), apply2((x+width,y)), apply2((x,y+height)), apply2((x+width,y+height))]
        pminx, pmaxx = min(p[0] for p in prop_corners), max(p[0] for p in prop_corners)
        pminy, pmaxy = min(p[1] for p in prop_corners), max(p[1] for p in prop_corners)
        metrics["prop_world_bbox"] = (pminx, pminy, pmaxx-pminx, pmaxy-pminy)
        if manifest.placement in (PlacementMode.HELD, PlacementMode.WORN) and grip_norm and socket:
            grip_local = (x + grip_norm[0]*width, y + grip_norm[1]*height)
            grip_world = apply2(grip_local)
            distance = math.dist(grip_world, socket)
            metrics["grip_world"] = grip_world
            metrics["grip_socket_distance"] = distance
            if distance > 1.0:
                errors.append(f"2D grip/socket distance {distance:.6g}px exceeds 1px")
        if manifest.placement == PlacementMode.GROUNDED:
            if surface_top_y is None:
                errors.append("surface_top_y is required for grounded attachment QA")
            else:
                base_local = (x + base_norm[0]*width, y + base_norm[1]*height)
                base_world = apply2(base_local)
                gap = base_world[1] - float(surface_y)
                metrics["ground_gap"] = gap
                if abs(gap) > 2.0:
                    errors.append(f"ground contact gap {gap:.6g}px exceeds ±2px tolerance")
        world_prop_bbox = (pminx, pminy, pmaxx-pminx, pmaxy-pminy)
        apply_light = apply2
        local_point = lambda norm: (x + norm[0]*width, y + norm[1]*height)
    else:
        assert bbox3 is not None
        min_x, min_y, min_z, max_x, max_y, max_z = bbox3
        width3, height3, depth3 = max_x-min_x, max_y-min_y, max_z-min_z
        pivot_norm3 = grip_norm if manifest.placement in (PlacementMode.HELD, PlacementMode.WORN) and grip_norm else base_norm
        pivot = (min_x+pivot_norm3[0]*width3, max_y-pivot_norm3[1]*height3, min_z+0.5*depth3)
        if translation_values is None and socket is not None:
            default_translation3 = (socket[0], socket[1], socket[2])
        else:
            default_translation3 = (0.0, 0.0, 0.0)
        def apply3(point: Tuple[float, float, float]) -> Tuple[float, float, float]:
            return _transform_3d(point, pivot, transform, default_translation3)
        corners3 = [apply3((xv,yv,zv)) for xv in (min_x,max_x) for yv in (min_y,max_y) for zv in (min_z,max_z)]
        pminx, pminy, pminz = (min(p[i] for p in corners3) for i in range(3))
        pmaxx, pmaxy, pmaxz = (max(p[i] for p in corners3) for i in range(3))
        metrics["prop_world_bbox"] = {"min": (pminx,pminy,pminz), "max": (pmaxx,pmaxy,pmaxz)}
        if manifest.placement in (PlacementMode.HELD, PlacementMode.WORN) and grip_norm and socket:
            grip_local3 = (min_x+grip_norm[0]*width3, max_y-grip_norm[1]*height3, min_z+0.5*depth3)
            grip_world3 = apply3(grip_local3)
            distance3 = math.dist(grip_world3, socket)
            metrics["grip_world"] = grip_world3
            metrics["grip_socket_distance"] = distance3
            if distance3 > 0.01:
                errors.append(f"3D grip/socket distance {distance3:.6g}m exceeds 0.01m")
        if manifest.placement == PlacementMode.GROUNDED:
            if surface_top_y is None:
                errors.append("surface_top_y is required for grounded attachment QA")
            else:
                base_local3 = (min_x+base_norm[0]*width3, min_y, min_z+base_norm[1]*depth3)
                base_world3 = apply3(base_local3)
                gap3 = base_world3[1] - float(surface_y)
                metrics["ground_gap"] = gap3
                if abs(gap3) > 0.005:
                    errors.append(f"ground contact gap {gap3:.6g}m exceeds ±0.005m tolerance")
        world_prop_bbox = {"min": (pminx,pminy,pminz), "max": (pmaxx,pmaxy,pmaxz)}
        apply_light = apply3
        local_point = lambda norm: (min_x+norm[0]*width3, max_y-norm[1]*height3, min_z+0.5*depth3)

    if head_bbox is not None:
        if is_2d:
            head = _bbox2(head_bbox, "head_bbox", errors)
            if head:
                hx, hy, hw, hh = head
                px, py, pw, ph = world_prop_bbox
                overlap = max(0.0, min(hx+hw, px+pw)-max(hx,px)) * max(0.0, min(hy+hh, py+ph)-max(hy,py))
                ratio = overlap / (hw*hh)
        else:
            head3 = _bbox3(head_bbox, "head_bbox", errors)
            if head3:
                hmin = head3[:3]
                hmax = head3[3:]
                pmin = world_prop_bbox["min"]
                pmax = world_prop_bbox["max"]
                overlap = math.prod(max(0.0, min(hmax[i],pmax[i])-max(hmin[i],pmin[i])) for i in range(3))
                head_volume = math.prod(hmax[i]-hmin[i] for i in range(3))
                ratio = overlap / head_volume
        if ratio is not None:
            metrics["head_overlap_ratio"] = ratio
            attach_socket = manifest.attach_to.rsplit(".",1)[-1]
            worn_head_mount = manifest.placement == PlacementMode.WORN and attach_socket in {"head_top","eyes","neck"}
            if ratio > 0.15 and not (manifest.allow_head_overlap or worn_head_mount):
                errors.append(f"head overlap ratio {ratio:.6g} exceeds 0.15")

    if manifest.light_source is not None:
        if is_2d:
            assert bbox2 is not None
            light_local = local_point(manifest.light_source.norm_pos)
        else:
            light_local = local_point(manifest.light_source.norm_pos)
        expected_light = apply_light(light_local)
        metrics["world_light_pos"] = expected_light
        if world_light_pos is not None:
            actual_light = _finite_values(world_light_pos, "world_light_pos", errors)
            if actual_light is not None:
                if len(actual_light) != len(expected_light):
                    errors.append(f"world_light_pos must contain {len(expected_light)} coordinates")
                else:
                    light_error = math.dist(expected_light, actual_light)
                    metrics["light_position_error"] = light_error
                    if light_error > 1e-4:
                        errors.append(f"light source is detached from its prop transform by {light_error:.6g}")

    return MathQAReport(not errors, errors, warnings, metrics)
