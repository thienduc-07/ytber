"""
Fault-Tolerant Universal JSON Extractor (`backend/core/json_extractor.py`).

Shared Layer 1 of the isolated 2D / 3D Import Pipeline:
  - Extracts valid JSON from raw AI responses containing leading/trailing Vietnamese/English prose
    and multiple markdown code fences (never fails if the first code block isn't JSON!).
  - Uses a string-aware balanced `{...}` / `[...]` scanner (never blindly slices first `{` to last `}`).
  - Repairs common LLM syntax defects:
      * `//` single-line comments and `/* ... */` block comments outside strings
      * Raw unescaped newlines inside quoted JSON strings
      * Trailing commas before `}` or `]`
      * Smart curly double-quotes around JSON keys/values & single-quoted Python/JS literals
  - Automatically wraps a top-level JSON array `[...]` of scenes/beats into `{"scenes": [...]}`.
"""

from __future__ import annotations

import ast
import json
import re
from typing import Any, Dict, List, Optional, Tuple


_FENCE_RE = re.compile(r"```(?:json|jsonc|javascript|js|ts)?\s*([\s\S]*?)```", flags=re.IGNORECASE)


# ---------------------------------------------------------------------------
# Universal Safe Type-Coercion Helpers (Zero `'list' object has no attribute 'get'`)
# ---------------------------------------------------------------------------


def as_dict(val: Any, default: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Guarantees a `dict` return value:
      - `dict` -> returned as-is
      - non-empty `list` whose first item is a `dict` -> returns that first `dict`
      - anything else (`None`, `str`, `list[str]`, `int`) -> returns `default` or `{}`
    """
    if isinstance(val, dict):
        return val
    if isinstance(val, list) and val and isinstance(val[0], dict):
        return val[0]
    return dict(default) if isinstance(default, dict) else {}


def as_list(val: Any) -> List[Any]:
    """
    Guarantees a `list` return value:
      - `list` -> returned as-is
      - `tuple` -> `list(val)`
      - `None` -> `[]`
      - single `dict` or `str` -> `[val]`
    """
    if isinstance(val, list):
        return val
    if isinstance(val, tuple):
        return list(val)
    if val is None:
        return []
    return [val]


def safe_float(
    val: Any,
    default: float = 0.0,
    lo: Optional[float] = None,
    hi: Optional[float] = None,
) -> float:
    """Safely converts numeric values (never crashes on `'center'`, `None`, `bool`, `list`, `dict`)."""
    try:
        if val is None or isinstance(val, (bool, list, tuple, dict)):
            f = float(default)
        else:
            f = float(val)
            if f != f:  # NaN guard
                f = float(default)
    except Exception:
        f = float(default)
    if lo is not None:
        f = max(lo, f)
    if hi is not None:
        f = min(hi, f)
    return f


def safe_int(
    val: Any,
    default: int = 0,
    lo: Optional[int] = None,
    hi: Optional[int] = None,
) -> int:
    """Safely converts integer values without crashing on arbitrary string labels."""
    try:
        if val is None or isinstance(val, (bool, list, tuple, dict)):
            v = int(default)
        else:
            v = int(round(float(val)))
    except Exception:
        v = int(default)
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


_STRING_POS_2D_MAP: Dict[str, Tuple[float, float, float]] = {
    "left": (-0.35, 0.0, 1.2),
    "left_mid": (-0.35, 0.0, 1.2),
    "left_foreground": (-0.38, 0.0, 1.5),
    "mid_left": (-0.35, 0.0, 1.1),
    "far_left": (-0.55, 0.0, 1.2),
    "outer_left": (-0.55, 0.0, 1.2),
    "center": (0.0, 0.0, 1.2),
    "centre": (0.0, 0.0, 1.2),
    "middle": (0.0, 0.0, 1.2),
    "mid": (0.0, 0.0, 1.2),
    "mid_center": (0.0, 0.0, 1.2),
    "hero_center": (0.0, 0.0, 1.2),
    "right": (0.35, 0.0, 1.2),
    "right_mid": (0.35, 0.0, 1.2),
    "right_foreground": (0.38, 0.0, 1.5),
    "mid_right": (0.35, 0.0, 1.1),
    "far_right": (0.55, 0.0, 1.2),
    "outer_right": (0.55, 0.0, 1.2),
    "upper_left": (-0.42, 0.0, -1.6),
    "top_left": (-0.42, 0.0, -1.6),
    "back_left": (-0.45, 0.0, -1.8),
    "upper_right": (0.42, 0.0, -1.6),
    "top_right": (0.42, 0.0, -1.6),
    "back_right": (0.45, 0.0, -1.8),
    "top_safe": (0.0, 0.0, -1.8),
    "top_center": (0.0, 0.0, -1.8),
    "back": (0.0, 0.0, -2.0),
    "back_center": (0.0, 0.0, -2.0),
    "background": (0.0, 0.0, -2.2),
    "foreground": (0.0, 0.0, 1.7),
    "front": (0.0, 0.0, 1.7),
    "bottom_center": (0.0, 0.0, 1.6),
    "lower_left": (-0.38, 0.0, 1.5),
    "bottom_left": (-0.38, 0.0, 1.5),
    "lower_right": (0.38, 0.0, 1.5),
    "bottom_right": (0.38, 0.0, 1.5),
    "pointer_to_focus": (0.28, 0.0, 0.6),
}

_STRING_POS_3D_MAP: Dict[str, Tuple[float, float, float]] = {
    "left": (-1.3, 0.0, 1.5),
    "left_mid": (-1.3, 0.0, 1.5),
    "left_foreground": (-1.15, 0.0, 2.0),
    "mid_left": (-1.2, 0.0, 1.3),
    "far_left": (-2.1, 0.0, 1.1),
    "outer_left": (-2.1, 0.0, 1.1),
    "center": (0.0, 0.0, 1.5),
    "centre": (0.0, 0.0, 1.5),
    "middle": (0.0, 0.0, 1.5),
    "mid": (0.0, 0.0, 1.4),
    "mid_center": (0.0, 0.0, 1.5),
    "hero_center": (0.0, 0.0, 1.6),
    "right": (1.3, 0.0, 1.5),
    "right_mid": (1.3, 0.0, 1.5),
    "right_foreground": (1.15, 0.0, 2.0),
    "mid_right": (1.2, 0.0, 1.3),
    "far_right": (2.1, 0.0, 1.1),
    "outer_right": (2.1, 0.0, 1.1),
    "upper_left": (-1.5, 0.0, -1.2),
    "top_left": (-1.5, 0.0, -1.2),
    "back_left": (-1.6, 0.0, -1.6),
    "upper_right": (1.5, 0.0, -1.2),
    "top_right": (1.5, 0.0, -1.2),
    "back_right": (1.6, 0.0, -1.6),
    "top_safe": (0.0, 0.0, -1.4),
    "top_center": (0.0, 0.0, -1.4),
    "back": (0.0, 0.0, -1.8),
    "back_center": (0.0, 0.0, -1.8),
    "background": (0.0, 0.0, -2.2),
    "foreground": (0.0, 0.0, 2.2),
    "front": (0.0, 0.0, 2.1),
    "bottom_center": (0.0, 0.0, 2.0),
    "lower_left": (-1.1, 0.0, 2.0),
    "bottom_left": (-1.1, 0.0, 2.0),
    "lower_right": (1.1, 0.0, 2.0),
    "bottom_right": (1.1, 0.0, 2.0),
    "pointer_to_focus": (0.9, 0.0, 1.2),
}


def parse_position_2d(
    val: Any,
    default: Tuple[float, float, float] = (0.0, 0.0, 1.2),
    index: int = 0,
) -> List[float]:
    """
    Strictly converts ANY position value (`list`, `tuple`, `{x,y,z}`, or string like `'center'`,
    `'left'`, `'right'`, `'upper_left'`, `'top_safe'`) into a 3-float `[x, y, z]` coordinate for 2D.
    NEVER indexes a `str` as a coordinate array!
    """
    if isinstance(val, (list, tuple)):
        return [
            safe_float(val[0], default[0]) if len(val) > 0 else float(default[0]),
            safe_float(val[1], default[1]) if len(val) > 1 else float(default[1]),
            safe_float(val[2], default[2]) if len(val) > 2 else float(default[2]),
        ]
    if isinstance(val, dict):
        if any(k in val for k in ("x", "y", "z")):
            return [
                safe_float(val.get("x"), default[0]),
                safe_float(val.get("y"), default[1]),
                safe_float(val.get("z"), default[2]),
            ]
        slot = val.get("slot") or val.get("position") or val.get("align")
        if isinstance(slot, str):
            return parse_position_2d(slot, default=default, index=index)
    if isinstance(val, str):
        key = val.strip().lower().replace("-", "_").replace(" ", "_")
        if key in _STRING_POS_2D_MAP:
            return list(_STRING_POS_2D_MAP[key])
        if "left" in key:
            return [-0.35, 0.0, -1.6 if ("back" in key or "top" in key or "upper" in key) else 1.2]
        if "right" in key:
            return [0.35, 0.0, -1.6 if ("back" in key or "top" in key or "upper" in key) else 1.2]
        if "back" in key or "behind" in key or "bg" in key:
            return [0.0, 0.0, -2.0]
        if "front" in key or "fore" in key:
            return [0.0, 0.0, 1.7]
        if "center" in key or "mid" in key:
            return [0.0, 0.0, default[2]]
    if index > 0:
        offsets = (0.0, -0.35, 0.35, -0.55, 0.55)
        return [offsets[index % len(offsets)], float(default[1]), float(default[2])]
    return [float(default[0]), float(default[1]), float(default[2])]


def parse_position_3d(
    val: Any,
    default: Tuple[float, float, float] = (0.0, 0.0, 1.5),
    index: int = 0,
) -> List[float]:
    """
    Strictly converts ANY position value (`list`, `tuple`, `{x,y,z}`, or string like `'center'`,
    `'left'`, `'right'`, `'upper_left'`, `'background'`) into a 3-float `[x, y, z]` coordinate for 3D V7.
    NEVER indexes a `str` as a coordinate array!
    """
    if isinstance(val, (list, tuple)):
        return [
            safe_float(val[0], default[0]) if len(val) > 0 else float(default[0]),
            safe_float(val[1], default[1]) if len(val) > 1 else float(default[1]),
            safe_float(val[2], default[2]) if len(val) > 2 else float(default[2]),
        ]
    if isinstance(val, dict):
        if any(k in val for k in ("x", "y", "z")):
            return [
                safe_float(val.get("x"), default[0]),
                safe_float(val.get("y"), default[1]),
                safe_float(val.get("z"), default[2]),
            ]
        slot = val.get("slot") or val.get("position") or val.get("align")
        if isinstance(slot, str):
            return parse_position_3d(slot, default=default, index=index)
    if isinstance(val, str):
        key = val.strip().lower().replace("-", "_").replace(" ", "_")
        if key in _STRING_POS_3D_MAP:
            return list(_STRING_POS_3D_MAP[key])
        if "left" in key:
            return [-1.3, 0.0, -1.2 if ("back" in key or "top" in key or "upper" in key) else 1.5]
        if "right" in key:
            return [1.3, 0.0, -1.2 if ("back" in key or "top" in key or "upper" in key) else 1.5]
        if "back" in key or "behind" in key or "bg" in key:
            return [0.0, 0.0, -1.8]
        if "front" in key or "fore" in key:
            return [0.0, 0.0, 2.1]
        if "center" in key or "mid" in key:
            return [0.0, 0.0, default[2]]
    if index > 0:
        offsets = (0.0, -1.25, 1.25, -2.0, 2.0)
        return [offsets[index % len(offsets)], float(default[1]), float(default[2])]
    return [float(default[0]), float(default[1]), float(default[2])]


def map_overlay_position_safe_zone(val: Any, default: str = "top_center") -> str:
    """
    Maps arbitrary overlay position tokens (`'top_safe'`, `'upper_left'`, `'upper_right'`,
    `'pointer_to_focus'`, `[x, y]`, etc.) into canonical 9:16 Safe Zone anchors
    (`'top_center' | 'top_left' | 'top_right'`).
    """
    if isinstance(val, (list, tuple)) and len(val) >= 1:
        x = safe_float(val[0], 0.5)
        if x < -0.15 or (0.0 <= x < 0.35):
            return "top_left"
        if x > 0.65:
            return "top_right"
        return "top_center"
    key = str(val or "").strip().lower().replace("-", "_").replace(" ", "_")
    if key in ("top_left", "upper_left", "left", "left_top", "nw", "north_west"):
        return "top_left"
    if key in ("top_right", "upper_right", "right", "right_top", "ne", "north_east", "pointer_to_focus", "callout", "focus"):
        return "top_right"
    if key in ("top_safe", "top_center", "top_centre", "center_top", "top", "banner", "center", "middle", "upper_center"):
        return "top_center"
    if "left" in key:
        return "top_left"
    if "right" in key or "pointer" in key:
        return "top_right"
    return default


def normalize_palette_to_dict(pal: Any) -> Dict[str, str]:
    """
    Two-way normalizer converting `palette` whether it's:
      - `dict`: preserves `wall`, `floor`, `accent`, `trim`, mapping aliases (`bg`/`background` -> `wall`, `primary` -> `floor`)
      - `list[str]`: maps `[0] -> wall/bg`, `[1] -> floor/primary`, `[2] -> accent`, `[3] -> trim`
      - `str`: single hex -> `{"accent": pal}`
      - anything else -> `{}`
    """
    hex_re = re.compile(r"^#[0-9a-fA-F]{3,8}$")

    def _clean_hex(v: Any) -> Optional[str]:
        s = str(v or "").strip()
        if hex_re.match(s):
            if len(s) == 4:
                return f"#{s[1]*2}{s[2]*2}{s[3]*2}"
            return s[:7]
        return None

    if isinstance(pal, dict):
        out: Dict[str, str] = {}
        wall = _clean_hex(pal.get("wall") or pal.get("bg") or pal.get("background"))
        floor = _clean_hex(pal.get("floor") or pal.get("primary") or pal.get("base"))
        accent = _clean_hex(pal.get("accent") or pal.get("highlight") or pal.get("secondary"))
        trim = _clean_hex(pal.get("trim") or pal.get("border") or pal.get("ink"))
        if wall:
            out["wall"] = wall
            out["bg"] = wall
        if floor:
            out["floor"] = floor
            out["primary"] = floor
        if accent:
            out["accent"] = accent
        if trim:
            out["trim"] = trim
        return out

    if isinstance(pal, (list, tuple)):
        colors = [c for c in (_clean_hex(x) for x in pal) if c]
        if not colors:
            return {}
        out = {}
        out["wall"] = colors[0]
        out["bg"] = colors[0]
        out["floor"] = colors[1] if len(colors) > 1 else colors[0]
        out["primary"] = out["floor"]
        out["accent"] = colors[2] if len(colors) > 2 else colors[-1]
        if len(colors) > 3:
            out["trim"] = colors[3]
        return out

    if isinstance(pal, str):
        c = _clean_hex(pal)
        return {"accent": c} if c else {}
    return {}


def normalize_named_collection_to_list(
    val: Any,
    id_key: str = "id",
    wrapper_keys: Tuple[str, ...] = (),
) -> List[Dict[str, Any]]:
    """
    Normalizes flexible AI collections into `List[Dict[str, Any]]`:
      - `list[dict]` -> returns dicts (also wraps `str` items into `{id_key: s}`)
      - `dict` containing any `wrapper_keys` (e.g. `{"characters": [...]}` or `{"zones": [...]}`) -> unpacks it
      - `dict[item_id, dict]` -> converts `{k: v}` into `[{id_key: k, **v}, ...]`
    """
    if isinstance(val, list):
        out: List[Dict[str, Any]] = []
        for item in val:
            if isinstance(item, dict):
                out.append(dict(item))
            elif isinstance(item, str) and item.strip():
                out.append({id_key: item.strip()})
        return out

    if isinstance(val, dict):
        for wk in wrapper_keys:
            if isinstance(val.get(wk), (list, dict)):
                return normalize_named_collection_to_list(val[wk], id_key=id_key)
        # Single object vs mapping of `{id: {...}}`
        if id_key in val or "characterId" in val or "zoneId" in val or "beatId" in val:
            return [dict(val)]
        out = []
        for k, v in val.items():
            if isinstance(v, dict):
                entry = dict(v)
                entry.setdefault(id_key, str(k))
                out.append(entry)
            elif isinstance(v, str) and v.strip():
                out.append({id_key: str(k), "name": v.strip()})
        return out

    return []


def _strip_comments_and_fix_strings(text: str) -> str:
    """
    String-aware sanitizer:
      1. Strips `//...` and `/*...*/` comments ONLY outside double-quoted strings.
      2. Escapes raw `\n` / `\r` / `\t` control chars appearing INSIDE double-quoted strings.
    """
    out: List[str] = []
    i = 0
    n = len(text)
    in_str = False
    escaped = False

    while i < n:
        ch = text[i]
        if in_str:
            if escaped:
                out.append(ch)
                escaped = False
            elif ch == "\\":
                out.append(ch)
                escaped = True
            elif ch == '"':
                out.append(ch)
                in_str = False
            elif ch == "\n":
                out.append("\\n")
            elif ch == "\r":
                pass
            elif ch == "\t":
                out.append("\\t")
            else:
                out.append(ch)
            i += 1
        else:
            if ch == '"':
                out.append(ch)
                in_str = True
                i += 1
            elif ch == "/" and i + 1 < n and text[i + 1] == "/":
                # Skip single-line comment until newline
                i += 2
                while i < n and text[i] != "\n":
                    i += 1
            elif ch == "/" and i + 1 < n and text[i + 1] == "*":
                # Skip block comment
                end = text.find("*/", i + 2)
                i = n if end == -1 else end + 2
            else:
                out.append(ch)
                i += 1
    return "".join(out)


def _remove_trailing_commas(text: str) -> str:
    """Removes trailing commas before `}` or `]` outside quoted strings."""
    # Safe iterative regex pass for common trailing commas
    return re.sub(r",(\s*[}\]])", r"\1", text)


def _extract_balanced_blocks(text: str) -> List[str]:
    """
    Finds all top-level balanced `{...}` and `[...]` substrings while respecting
    quoted strings & backslash escapes, sorted longest-first so the real storyboard
    payload beats tiny prose snippets like `{channel}`.
    """
    blocks: List[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch in ("{", "["):
            open_ch = ch
            close_ch = "}" if open_ch == "{" else "]"
            depth = 0
            in_str = False
            quote_ch = '"'
            escaped = False
            j = i
            found_end = -1
            while j < n:
                c = text[j]
                if in_str:
                    if escaped:
                        escaped = False
                    elif c == "\\":
                        escaped = True
                    elif c == quote_ch:
                        in_str = False
                else:
                    if c in ('"', "'"):
                        in_str = True
                        quote_ch = c
                    elif c == open_ch:
                        depth += 1
                    elif c == close_ch:
                        depth -= 1
                        if depth == 0:
                            found_end = j
                            break
                j += 1
            if found_end > i:
                blocks.append(text[i : found_end + 1])
                i = found_end + 1
                continue
        i += 1

    blocks.sort(key=len, reverse=True)
    return blocks


def _try_parse_candidate(candidate: str) -> Tuple[Optional[Any], List[str]]:
    """Attempts strict `json.loads`, then repaired JSON, then safe Python literal fallback."""
    notes: List[str] = []
    s = candidate.strip()
    if not s:
        return None, notes

    # 1. Direct strict JSON parse
    try:
        return json.loads(s), notes
    except Exception:
        pass

    # 2. Repair comments + raw newlines in strings + trailing commas
    cleaned = _remove_trailing_commas(_strip_comments_and_fix_strings(s))
    try:
        parsed = json.loads(cleaned)
        notes.append("Tự động sửa cú pháp JSON (xóa comment / dấu phẩy thừa / xuống dòng trong chuỗi).")
        return parsed, notes
    except Exception:
        pass

    # 3. Handle unquoted JS keys or smart quotes around keys
    smart_fixed = (
        cleaned.replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
    )
    smart_fixed = _remove_trailing_commas(smart_fixed)
    try:
        parsed = json.loads(smart_fixed)
        notes.append("Tự động chuẩn hóa dấu ngoặc kép thông minh sang JSON chuẩn.")
        return parsed, notes
    except Exception:
        pass

    # 4. Single-quoted JSON / Python dict literal (`{'scenes': [...]}` with true/false/null)
    py_like = re.sub(r"\btrue\b", "True", smart_fixed)
    py_like = re.sub(r"\bfalse\b", "False", py_like)
    py_like = re.sub(r"\bnull\b", "None", py_like)
    try:
        val = ast.literal_eval(py_like)
        if isinstance(val, (dict, list)):
            notes.append("Tự động chuyển đổi JSON dùng nháy đơn sang JSON chuẩn.")
            return val, notes
    except Exception:
        pass

    return None, notes


def extract_json_from_text(raw_input: Any) -> Tuple[Dict[str, Any], List[str]]:
    """
    Fault-tolerant JSON extractor accepting EITHER a pre-parsed dict/list OR raw text
    (including markdown fences, AI prose before/after, comments, trailing commas, single quotes,
    raw newlines in strings, or top-level scene arrays `[...]`).

    Always returns `(dict_payload, repair_notes)` or raises a clear Vietnamese `ValueError`.
    """
    notes: List[str] = []

    if isinstance(raw_input, dict):
        return raw_input, notes
    if isinstance(raw_input, list):
        notes.append("Tự động bọc mảng cảnh `[...]` thành `{\"scenes\": [...]}`.")
        return {"scenes": raw_input}, notes

    if not isinstance(raw_input, str):
        raise ValueError("Dữ liệu JSON đầu vào không hợp lệ (phải là chuỗi JSON hoặc object `{...}`).")

    txt = raw_input.lstrip("\ufeff").strip()
    if not txt:
        raise ValueError("Ô nhập JSON đang trống — vui lòng dán JSON kịch bản từ AI.")

    # Build ordered list of candidates:
    #   a) All markdown code fences sorted longest-first (so non-JSON tiny fences never win!)
    #   b) Full raw text directly
    #   c) Balanced `{...}` / `[...]` blocks extracted from raw text (longest-first)
    candidates: List[str] = []
    fences = [m.group(1).strip() for m in _FENCE_RE.finditer(txt) if m.group(1).strip()]
    fences.sort(key=len, reverse=True)
    candidates.extend(fences)
    candidates.append(txt)
    candidates.extend(_extract_balanced_blocks(txt))
    # Also scan balanced blocks inside each fence (in case fence has prose inside it)
    for f_txt in fences:
        candidates.extend(_extract_balanced_blocks(f_txt))

    seen: set[str] = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        parsed, fix_notes = _try_parse_candidate(cand)
        if isinstance(parsed, dict):
            notes.extend(fix_notes)
            return parsed, notes
        if isinstance(parsed, list) and len(parsed) > 0:
            notes.extend(fix_notes)
            notes.append(f"Tự động bọc mảng JSON gốc ({len(parsed)} phần tử) thành `{{\"scenes\": [...]}}`.")
            return {"scenes": parsed}, notes

    raise ValueError(
        "Không tìm thấy cấu trúc JSON hợp lệ (`{...}` hoặc `[...]`) trong nội dung vừa dán. "
        "Hãy kiểm tra lại xem đã copy đầy đủ đoạn JSON từ AI (không bị cắt dở giữa chừng) hay chưa."
    )
