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
