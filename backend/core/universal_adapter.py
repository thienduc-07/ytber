"""
Isolated Universal 2D & 3D V7 Storyboard Adapter + Auto-Director Enrichment Engine
(`backend/core/universal_adapter.py`).

Shared Layer 2 & 3 of the 3-Tier Import Architecture:
  - Strictly isolates **`adapt_to_2d()`** (V2–V6 2D/2.5D Engine) from **`adapt_to_v7()`** (3D V7 Engine)
    so modifying one pipeline NEVER breaks the other.
  - Recognizes ANY external JSON schema (`scenes`, `beats`, `shots`, `timeline`, `script`, `story`,
    `actors`, `audio.tracks`, V1, V2–V6, V7, top-level arrays `[...]`).
  - **Auto-Director Enrichment:** When incoming JSON is barebones (only text/scenes, missing camera,
    mood, VFX, SFX, durations, or overlays), automatically enriches with:
      1. Smart rotating cinematography (never >2 identical consecutive shots; >= 60% 3D Spatial/Mechanism in V7)
      2. **7 Subtle Context-Aware Mood Presets:** `hook_curious`, `science_explain`, `tension_build`,
         `twist_freeze`, `high_impact`, `comedic_beat`, `cinematic_awe`
      3. **2-Layer Text Enrichment:** `highlightWords` for Kinetic Subtitles + safe-zone
         `explainerOverlays` (`stat_counter`, `callout_badge`, `definition_card`, `chapter_stamp`)
      4. Layered subtle SFX (ambience + soft whoosh + crisp overlay pop + climax impact)
      5. Strict Narrator Lip-Sync Lock (`narrator -> lipSyncTargetId = None`)
  - **Unified Schema-Synced Prompt Blueprint Generator (`build_universal_prompt_blueprint(mode="2d"|"3d")`)**
    backing `GET /api/prompt-blueprint?mode=2d|3d`.
"""

from __future__ import annotations

import copy
import inspect
import json
import logging
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from backend.core.json_extractor import (
    as_dict,
    as_list,
    extract_json_from_text,
    map_overlay_position_safe_zone,
    normalize_named_collection_to_list,
    normalize_palette_to_dict,
    parse_position_2d,
    safe_float,
    safe_int,
)
from backend.v7_normalizer import (
    _resolve_gemini_api_key,
    _split_vietnamese_clauses,
    build_v7_prompt_template_from_schema,
    normalize_external_v7_json,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 1. 7 Subtle Context-Aware Mood Presets (Camera + Lighting/VFX + Layered SFX)
# ---------------------------------------------------------------------------

MOOD_PRESETS: Dict[str, Dict[str, Any]] = {
    "hook_curious": {
        "label": "Mở màn tò mò",
        "bgmMood": "explainer_bright",
        "energy": "excited",
        "ttsRateOffset": "+4%",
        "cameraVfx": {"kenBurns": 0.04, "breathing": 0.015, "microShakeSec": 0.0, "freezeSec": 0.0, "desaturate": 0.0},
        "lightVfx": {"vignette": 0.14, "bokehOpacity": 0.14, "softGlow": 0.15, "transitionFlashSec": 0.0},
        "sfx": {"transition": "wind_whoosh_soft", "accent": "pop_soft"},
        "v2CameraMove": "dolly_in",
        "v7ShotHint": "crane_wide_3d",
    },
    "science_explain": {
        "label": "Giải thích khoa học",
        "bgmMood": "explainer_bright",
        "energy": "normal",
        "ttsRateOffset": "+2%",
        "cameraVfx": {"kenBurns": 0.03, "breathing": 0.008, "microShakeSec": 0.0, "freezeSec": 0.0, "desaturate": 0.0},
        "lightVfx": {"vignette": 0.10, "bokehOpacity": 0.12, "softGlow": 0.22, "transitionFlashSec": 0.0},
        "sfx": {"transition": "wind_whoosh_soft", "accent": "digital_tick_rise"},
        "v2CameraMove": "smooth_fly_pan",
        "v7ShotHint": "explainer_diagram_3d",
    },
    "tension_build": {
        "label": "Tăng nhịp hồi hộp",
        "bgmMood": "drama_tension",
        "energy": "reflective",
        "ttsRateOffset": "-5%",
        "cameraVfx": {"kenBurns": 0.05, "breathing": 0.022, "microShakeSec": 0.0, "freezeSec": 0.0, "desaturate": 0.12},
        "lightVfx": {"vignette": 0.25, "bokehOpacity": 0.10, "softGlow": 0.10, "transitionFlashSec": 0.0},
        "sfx": {"transition": "hydraulic_tension", "accent": "alarm_soft_beep"},
        "v2CameraMove": "static_drift",
        "v7ShotHint": "macro_detail_3d",
    },
    "twist_freeze": {
        "label": "Cú twist đứng hình",
        "bgmMood": "drama_tension",
        "energy": "reflective",
        "ttsRateOffset": "-6%",
        "cameraVfx": {"kenBurns": 0.01, "breathing": 0.0, "microShakeSec": 0.0, "freezeSec": 0.45, "desaturate": 0.28},
        "lightVfx": {"vignette": 0.24, "bokehOpacity": 0.08, "softGlow": 0.18, "transitionFlashSec": 0.06},
        "sfx": {"transition": "stamp_thud", "accent": "wind_whoosh_soft"},
        "v2CameraMove": "punch_zoom",
        "v7ShotHint": "diegetic_screen_push",
    },
    "high_impact": {
        "label": "Cao trào va chạm",
        "bgmMood": "drama_tension",
        "energy": "excited",
        "ttsRateOffset": "+5%",
        "cameraVfx": {"kenBurns": 0.06, "breathing": 0.015, "microShakeSec": 0.25, "freezeSec": 0.0, "desaturate": 0.0},
        "lightVfx": {"vignette": 0.20, "bokehOpacity": 0.16, "softGlow": 0.25, "transitionFlashSec": 0.08},
        "sfx": {"transition": "pencil_snap_crack", "accent": "stamp_thud"},
        "v2CameraMove": "whip_pan",
        "v7ShotHint": "macro_detail_3d",
    },
    "comedic_beat": {
        "label": "Nhịp hài hước",
        "bgmMood": "comedy_playful",
        "energy": "excited",
        "ttsRateOffset": "+4%",
        "cameraVfx": {"kenBurns": 0.03, "breathing": 0.01, "microShakeSec": 0.0, "freezeSec": 0.0, "desaturate": 0.0},
        "lightVfx": {"vignette": 0.08, "bokehOpacity": 0.12, "softGlow": 0.12, "transitionFlashSec": 0.0},
        "sfx": {"transition": "ruler_twang", "accent": "crowd_cheer_burst"},
        "v2CameraMove": "punch_zoom",
        "v7ShotHint": "character_two_hand_demo",
    },
    "cinematic_awe": {
        "label": "Điện ảnh choáng ngợp",
        "bgmMood": "reflective_piano",
        "energy": "reflective",
        "ttsRateOffset": "-3%",
        "cameraVfx": {"kenBurns": 0.05, "breathing": 0.012, "microShakeSec": 0.0, "freezeSec": 0.0, "desaturate": 0.0},
        "lightVfx": {"vignette": 0.16, "bokehOpacity": 0.20, "softGlow": 0.24, "transitionFlashSec": 0.0},
        "sfx": {"transition": "wind_whoosh_soft", "accent": "water_bubble_deep"},
        "v2CameraMove": "orbit",
        "v7ShotHint": "metaphor_aerial_3d",
    },
}

_VN_STOPWORDS = frozenset({
    "và", "là", "của", "trong", "cho", "với", "một", "những", "các", "được", "đã", "đang",
    "sẽ", "không", "như", "từ", "về", "tại", "khi", "thì", "mà", "này", "đó", "bị", "vào",
    "ra", "lên", "xuống", "qua", "lại", "rất", "quá", "chỉ", "cũng", "vẫn", "để", "nếu", "vì",
    "nhưng", "hoặc", "hay", "trên", "dưới", "giữa", "sau", "trước", "cùng", "bằng", "nhiều",
})

_STAT_NUMBER_RE = re.compile(
    r"(\d[\d.,]*)\s*(tỷ|tỉ|triệu|nghìn|ngàn|tấn|mét|m|km|cm|mm|kg|%|độ|°c|atm|giây|phút|giờ|năm|lần|triệu đô|tỷ đô)?",
    flags=re.IGNORECASE,
)


def detect_mood_preset(text: str, beat_index: int, total_beats: int) -> str:
    """Infers one of the 7 refined context-aware mood presets from Vietnamese narration/dialogue."""
    low = str(text or "").lower()
    if beat_index == 0:
        return "hook_curious"
    if any(k in low for k in ("bất ngờ", "sự thật", "nhưng thực tế", "hóa ra", "ngược lại", "twist", "đứng hình", "không ngờ")):
        return "twist_freeze"
    if any(k in low for k in ("nổ", "va chạm", "gãy đôi", "đâm", "rơi", "sập", "vỡ tan", "khủng khiếp", "vọt lên", "cực hạn")):
        return "high_impact"
    if any(k in low for k in ("nguy hiểm", "áp suất", "bí ẩn", "bóng tối", "rùng mình", "cảnh báo", "tử thần", "nứt", "đáng sợ")):
        return "tension_build"
    if any(k in low for k in ("buồn cười", "hài", "dở khóc", "trời ơi", "ủa", "mỉm cười", "tếu", "độc lạ")):
        return "comedic_beat"
    if any(k in low for k in ("khổng lồ", "đại dương", "vũ trụ", "kỳ diệu", "hùng vĩ", "tuyệt đẹp", "lịch sử", "huyền thoại")) or beat_index == total_beats - 1:
        return "cinematic_awe"
    return "science_explain"


def extract_highlight_words(text: str, max_words: int = 3) -> List[str]:
    """Selects 1–3 high-impact keywords or numbers for Kinetic Subtitle emphasis pops."""
    raw = re.sub(r'[“”"«»()\[\]]', "", str(text or "")).strip()
    if not raw:
        return []
    tokens = [re.sub(r"^[.,!?;:]+|[.,!?;:]+$", "", w) for w in raw.split()]
    scored: List[Tuple[int, str]] = []
    for tok in tokens:
        if not tok or len(tok) < 2:
            continue
        low = tok.lower()
        if low in _VN_STOPWORDS:
            continue
        score = 0
        if any(ch.isdigit() for ch in tok):
            score += 10
        if tok.isupper() and len(tok) >= 2:
            score += 8
        if low in (
            "150%", "áp", "suất", "tải", "cánh", "gãy", "nứt", "twist", "bí", "mật",
            "tốc", "độ", "lực", "nâng", "nhiệt", "năng", "lượng", "nguy", "hiểm", "thật",
        ):
            score += 6
        if len(tok) >= 5:
            score += 2
        if score > 0:
            scored.append((score, tok))
    scored.sort(key=lambda x: x[0], reverse=True)
    out: List[str] = []
    seen: set[str] = set()
    for _, w in scored:
        lw = w.lower()
        if lw not in seen:
            seen.add(lw)
            out.append(w)
        if len(out) >= max_words:
            break
    return out


_SIGNED_STAT_EXPR_RE = re.compile(
    r"^\s*([+\-−]?)\s*(\d[\d.,]*)\s*(%|°c|°f|atm|km/h|m/s|tỷ|tỉ|triệu|nghìn|ngàn|tấn|mét|km|cm|mm|kg|m|g|j|s|giây|phút|giờ|năm|lần)?\s*(.*)$",
    flags=re.IGNORECASE,
)


def _parse_signed_stat_expression(raw_expr: Any, fallback_unit: str = "", fallback_label: str = "") -> Tuple[Optional[float], str, str, str]:
    """
    Parses signed stat strings like `"-21% ÁP SUẤT"`, `"45% VỎ TRÁI ĐẤT"`, `"+150%"`, `"2,260 J"`
    into `(numeric_value, display_number, unit, remainder_label)`.
    NEVER drops negative signs or gets stuck at `0`!
    """
    if isinstance(raw_expr, (int, float)) and not isinstance(raw_expr, bool):
        f = float(raw_expr)
        disp = str(int(round(f))) if abs(f - round(f)) < 1e-6 else f"{f:.1f}"
        return f, disp, fallback_unit, fallback_label

    s = str(raw_expr or "").strip()
    if not s:
        return None, "", fallback_unit, fallback_label

    # Find first signed number anywhere in string (e.g. "ÁP SUẤT -21%" OR "-21% ÁP SUẤT")
    m = re.search(r"([+\-−]?)\s*(\d[\d.,]*)\s*(%|°c|°f|atm|km/h|m/s|tỷ|tỉ|triệu|nghìn|ngàn|tấn|mét|km|cm|mm|kg|j|s|giây|phút|giờ|năm|lần)?", s, flags=re.IGNORECASE)
    if not m:
        return None, "", fallback_unit, fallback_label or s

    sign_str = "-" if m.group(1) in ("-", "−") else ("+" if m.group(1) == "+" else "")
    num_raw = m.group(2)
    unit_found = (m.group(3) or fallback_unit or "").strip()
    try:
        if num_raw.count(".") >= 1 and len(num_raw.split(".")[-1]) == 3 and "," not in num_raw:
            num_abs = float(num_raw.replace(".", ""))
        elif num_raw.count(",") >= 1 and len(num_raw.split(",")[-1]) == 3 and "." not in num_raw:
            num_abs = float(num_raw.replace(",", ""))
        else:
            num_abs = float(num_raw.replace(",", "."))
        val = -num_abs if sign_str == "-" else num_abs
    except Exception:
        return None, "", fallback_unit, fallback_label or s

    before = s[: m.start()].strip(" :-·")
    after = s[m.end() :].strip(" :-·")
    rem_label = " ".join(p for p in (before, after) if p).strip() or fallback_label
    display_num = f"{sign_str}{num_raw}"
    return val, display_num, unit_found, rem_label


def detect_and_build_explainer_overlays(
    beat: Dict[str, Any],
    beat_index: int,
    total_beats: int,
    mood_preset: str,
    story_title: str = "",
    story_genre: str = "",
) -> List[Dict[str, Any]]:
    """
    Normalizes explicit `explainerOverlays` from JSON OR auto-generates clean, tasteful
    safe-zone Explainer Overlays (`stat_counter`, `callout_badge`, `definition_card`, `chapter_stamp`):
      - HARD RULE: If `beat.explainerDisabled` is True OR `explainerOverlay.enabled === false` ->
        STRICTLY returns `[]` (ZERO overlays, ZERO `"ĐIỂM NỔI BẬT"` trash!).
      - Always preserves BOTH `headline` (`label`/`term`) AND `subtext` (`description`).
      - Parses signed stat numbers (`"-21% ÁP SUẤT"`, `"45% VỎ TRÁI ĐẤT"`) cleanly!
    """
    if beat.get("explainerDisabled") is True:
        return []

    raw_sing = beat.get("explainerOverlay")
    if raw_sing is False or (isinstance(raw_sing, dict) and (raw_sing.get("enabled") is False or raw_sing.get("show") is False)):
        beat["explainerDisabled"] = True
        return []

    existing = beat.get("explainerOverlays") if beat.get("explainerOverlays") is not None else raw_sing
    normalized_existing: List[Dict[str, Any]] = []
    valid_types = ("stat_counter", "callout_badge", "definition_card", "chapter_stamp")
    existing_items = as_list(existing)
    if existing_items:
        for ov in existing_items[:2]:
            if not isinstance(ov, dict):
                continue
            if ov.get("enabled") is False or ov.get("show") is False:
                beat["explainerDisabled"] = True
                return []
            ov_type = str(ov.get("type") or "callout_badge").strip().lower()
            if ov_type not in valid_types:
                ov_type = "callout_badge"

            headline = str(ov.get("headline") or ov.get("label") or ov.get("title") or ov.get("term") or "").strip()
            subtext = str(ov.get("subtext") or ov.get("description") or ov.get("subtitle") or ov.get("body") or ov.get("text") or "").strip()
            raw_val = ov.get("value") if ov.get("value") is not None else ov.get("statValue")
            raw_unit = str(ov.get("unit") or "").strip()

            # Drop completely empty cards (NEVER emit empty box or "ĐIỂM NỔI BẬT"!)
            if not headline and not subtext and raw_val is None:
                continue

            parsed_val: Optional[float] = None
            display_val = str(ov.get("displayValue") or "").strip()
            unit_out = raw_unit
            stat_suffix = ""
            if ov_type == "stat_counter":
                src_for_stat = raw_val if raw_val is not None else headline
                parsed_val, p_disp, p_unit, p_rem = _parse_signed_stat_expression(src_for_stat, fallback_unit=raw_unit, fallback_label="")
                if parsed_val is None and headline and raw_val is not None:
                    parsed_val, p_disp, p_unit, p_rem = _parse_signed_stat_expression(headline, fallback_unit=raw_unit, fallback_label="")
                if not display_val and p_disp:
                    display_val = p_disp
                if not unit_out and p_unit:
                    unit_out = p_unit
                stat_suffix = p_rem

            normalized_existing.append({
                "enabled": True,
                "type": ov_type,
                "headline": headline,
                "label": stat_suffix or headline if ov_type == "stat_counter" else headline,
                "value": parsed_val if parsed_val is not None else raw_val,
                "displayValue": display_val or None,
                "unit": unit_out,
                "suffixText": stat_suffix,
                "term": headline,
                "subtext": subtext,
                "description": subtext,
                "accentColor": str(ov.get("accentColor") or "#FACC15"),
                "position": map_overlay_position_safe_zone(ov.get("position"), default="top_center"),
                "enterNorm": safe_float(ov.get("enterNorm"), 0.06, 0.0, 0.8),
                "exitNorm": safe_float(ov.get("exitNorm"), 0.94, 0.2, 1.0),
            })
        return normalized_existing

    # If the beat explicitly provided an empty `explainerOverlay: {}` with no content, do NOT invent junk
    if isinstance(raw_sing, dict) and not raw_sing:
        return []

    text = str(as_dict(beat.get("speech")).get("text") or "").strip()
    if not text:
        return []

    out: List[Dict[str, Any]] = []

    # 1. Explicit numeric stat -> `stat_counter` (supports negative stats like "-21%" too!)
    m_stat = re.search(
        r"([+\-−]?\d[\d.,]*)\s*(tỷ|tỉ|triệu|nghìn|ngàn|tấn|mét|m|km|cm|mm|kg|%|độ|°c|atm|giây|phút|giờ|năm|lần|triệu đô|tỷ đô)?",
        text,
        flags=re.IGNORECASE,
    )
    if m_stat:
        raw_num = m_stat.group(1)
        unit = (m_stat.group(2) or "").strip().upper()
        clean_num, disp_num, _, _ = _parse_signed_stat_expression(raw_num, fallback_unit=unit)
        if clean_num is not None and (abs(clean_num) >= 2.0 or unit in ("%", "M", "MÉT", "KM", "TẤN", "ATM", "TỶ", "TRIỆU", "GIÂY")):
            out.append({
                "enabled": True,
                "type": "stat_counter",
                "headline": f"{disp_num}{unit}" if unit == "%" else f"{disp_num} {unit}".strip(),
                "label": "CHỈ SỐ THỰC TẾ",
                "value": clean_num,
                "displayValue": disp_num,
                "unit": unit or "",
                "subtext": "",
                "description": "",
                "accentColor": "#FACC15",
                "position": "top_center",
                "enterNorm": 0.08,
                "exitNorm": 0.92,
            })
            return out

    # 2. Opening hook or Twist beat -> `chapter_stamp`
    # Use story's own title/context rather than forcing "GIÂY THỨ 1 · BÍ ẨN" onto historical/folklore stories!
    if beat_index == 0 and not beat.get("topPillLabel"):
        genre_low = str(story_genre or "").lower()
        text_low = text.lower()
        clean_title = re.sub(r"\s+", " ", str(story_title or "")).strip()
        if any(k in genre_low or k in text_low for k in ("historical", "history", "lịch sử", "cổ trang", "sự tích", "truyền thuyết", "thế kỷ", "vua ")):
            stamp = clean_title.upper()[:34] if (clean_title and "infinite 3d" not in clean_title.lower()) else "CÂU CHUYỆN LỊCH SỬ"
            stamp_color = "#FACC15"
        elif any(k in genre_low or k in text_low for k in ("horror", "kinh dị", "mystery", "bí ẩn")):
            stamp = "GIÂY THỨ 1 · BÍ ẨN"
            stamp_color = "#38BDF8"
        else:
            stamp = clean_title.upper()[:34] if (clean_title and "infinite 3d" not in clean_title.lower()) else "MỞ ĐẦU"
            stamp_color = "#38BDF8"
        out.append({
            "enabled": True,
            "type": "chapter_stamp",
            "headline": stamp,
            "label": stamp,
            "subtext": "",
            "description": "",
            "accentColor": stamp_color,
            "position": "top_left",
            "enterNorm": 0.05,
            "exitNorm": 0.85,
        })
        return out
    if mood_preset == "twist_freeze":
        out.append({
            "enabled": True,
            "type": "chapter_stamp",
            "headline": "CÚ TWIST BẤT NGỜ",
            "label": "CÚ TWIST BẤT NGỜ",
            "subtext": "",
            "description": "",
            "accentColor": "#FACC15",
            "position": "top_center",
            "enterNorm": 0.06,
            "exitNorm": 0.88,
        })
        return out

    # 3. Scientific / conceptual keyword -> `definition_card`
    concept_terms = (
        ("lực nâng", "LỰC NÂNG KHÍ ĐỘNG", "Chênh lệch áp suất giúp nâng toàn bộ thân máy bay."),
        ("tầng ozone", "TẦNG OZONE (O₃)", "Lá chắn chặn bức xạ tia cực tím từ Mặt Trời."),
        ("áp suất", "ÁP SUẤT CỰC HẠN", "Lực nén thay đổi đột ngột tác động trực tiếp lên cơ thể."),
        ("sóng ma", "SÓNG MA GIAO THÔNG", "Hiệu ứng phanh dây chuyền lan ngược dòng xe."),
        ("hiệu ứng", "HIỆU ỨNG VẬT LÝ", "Cơ chế phản ứng dây chuyền trong thực tế."),
        ("sonar", "SÓNG SONAR", "Định vị vật thể trong bóng tối bằng sóng âm."),
        ("chân trời sự kiện", "CHÂN TRỜI SỰ KIỆN", "Ranh giới mà ngay cả ánh sáng không thể thoát ra."),
    )
    low = text.lower()
    for kw, title, desc in concept_terms:
        if kw in low:
            out.append({
                "enabled": True,
                "type": "definition_card",
                "headline": title,
                "term": title,
                "subtext": desc,
                "description": desc,
                "accentColor": "#38BDF8",
                "position": "top_center",
                "enterNorm": 0.10,
                "exitNorm": 0.92,
            })
            return out

    return out


def _apply_auto_director_enrichment(
    beats: List[Dict[str, Any]],
    mode: str,
    auto_director: bool = True,
    enable_explainer: bool = True,
    story_title: str = "",
    story_genre: str = "",
) -> Dict[str, Any]:
    """
    Enriches beats in-place with subtle context-aware Mood VFX/SFX presets,
    Kinetic Subtitle `highlightWords`, and safe-zone `explainerOverlays`.
    Returns summary counters for the Frontend UI banner.
    """
    total = len(beats)
    explainer_count = 0
    moods_used: List[str] = []
    v2_move_cycle = ("smooth_fly_pan", "dolly_in", "orbit", "tracking_follow", "punch_zoom", "whip_pan")
    prev_v2_move = ""

    for idx, b in enumerate(beats):
        sp = as_dict(b.get("speech"))
        text = str(sp.get("text") or "")

        # Hard Narrator Lip-Sync Lock across BOTH 2D and 3D!
        if str(sp.get("mode") or "narrator").lower() != "dialogue":
            sp["mode"] = "narrator"
            sp["speakerId"] = None
            sp["lipSyncTargetId"] = None
        else:
            spk = sp.get("speakerId") or sp.get("lipSyncTargetId")
            sp["speakerId"] = spk
            sp["lipSyncTargetId"] = spk
        b["speech"] = sp

        # Highlight words for Kinetic Subtitles (Layer 1)
        if not b.get("highlightWords"):
            b["highlightWords"] = extract_highlight_words(text, max_words=3)

        # Mood Preset & Subtle VFX/SFX (Item 4)
        mood_key = str(b.get("moodPreset") or "").strip().lower()
        if mood_key not in MOOD_PRESETS:
            mood_key = detect_mood_preset(text, idx, total) if auto_director else "science_explain"
        preset = MOOD_PRESETS[mood_key]
        b["moodPreset"] = mood_key
        if mood_key not in moods_used:
            moods_used.append(mood_key)

        if auto_director:
            existing_vfx_dict = b.get("vfx") if isinstance(b.get("vfx"), dict) else {}
            mood_vfx_dict = {
                **preset["cameraVfx"],
                **preset["lightVfx"],
                **(b.get("moodVfx") if isinstance(b.get("moodVfx"), dict) else {}),
            }
            if isinstance(existing_vfx_dict.get("effects"), list) and existing_vfx_dict["effects"]:
                mood_vfx_dict["effects"] = list(existing_vfx_dict["effects"])
            if existing_vfx_dict.get("microShakeSec"):
                mood_vfx_dict["microShakeSec"] = existing_vfx_dict["microShakeSec"]
            b["moodVfx"] = mood_vfx_dict
            if mode == "3d":
                b["vfx"] = {
                    **mood_vfx_dict,
                    **existing_vfx_dict,
                }
            if not b.get("bgmMood"):
                b["bgmMood"] = preset["bgmMood"]
            if not b.get("energy"):
                b["energy"] = preset["energy"]
            b["ttsRateOffset"] = b.get("ttsRateOffset") or preset["ttsRateOffset"]

            # Add subtle layered transition SFX if none explicitly set on beat
            sfx_list = [c for c in as_list(b.get("sfx")) if c is not None]
            if not sfx_list and idx > 0 and idx % 2 == 0:
                if mode == "2d":
                    sfx_list.append({"type": preset["sfx"]["transition"], "offsetSec": 0.08, "volume": 0.35})
                else:
                    sfx_list.append({"kind": preset["sfx"]["transition"], "atNorm": 0.08, "volume": 0.35})
            b["sfx"] = sfx_list

            # In 2D mode, diversify static/missing camera moves cleanly
            if mode == "2d":
                cam = as_dict(b.get("camera"))
                b["camera"] = cam
                cur_move = str(cam.get("moveType") or "")
                if not cur_move or cur_move == prev_v2_move:
                    cand = preset["v2CameraMove"]
                    if cand == prev_v2_move:
                        cand = v2_move_cycle[idx % len(v2_move_cycle)]
                    cam["moveType"] = cand
                prev_v2_move = str(cam.get("moveType") or "")

        # Explainer Overlays (Layer 2)
        if enable_explainer:
            overlays = detect_and_build_explainer_overlays(
                b, idx, total, mood_key, story_title=story_title, story_genre=story_genre
            )
            b["explainerOverlays"] = overlays
            explainer_count += len(overlays)
            # Subtle crisp pop/tick cue when an explainer card enters
            if auto_director and overlays:
                sfx_list = list(b.get("sfx") or [])
                has_accent = any("pop" in str(c) or "tick" in str(c) for c in sfx_list)
                if not has_accent and len(sfx_list) < 2:
                    if mode == "2d":
                        sfx_list.append({"type": "pop_soft", "offsetSec": 0.15, "volume": 0.30})
                    else:
                        sfx_list.append({"kind": "digital_tick_rise" if overlays[0]["type"] == "stat_counter" else "wind_whoosh_soft", "atNorm": 0.12, "volume": 0.28})
                    b["sfx"] = sfx_list
        else:
            b["explainerOverlays"] = []

    return {
        "explainerOverlayCount": explainer_count,
        "moodPresetsApplied": moods_used,
    }


# ---------------------------------------------------------------------------
# 2. Isolated 2D Target Adapter (`adapt_to_2d`) — NEVER touches V7 3D pipeline
# ---------------------------------------------------------------------------


def _map_topology_to_2d_theme_and_shell(topo_type: str, text_hint: str = "") -> Tuple[str, str, str, str]:
    """Maps any V7 topology or external scene description into valid StoryboardV2 `(theme, shellType, lightingMood, skyStyle)`."""
    t = str(topo_type or "").lower()
    h = text_hint.lower()
    if t == "windowed_interior" or any(k in h for k in ("cabin", "xe", "khoang", "buồng lái")):
        return "car_interior", "vehicle_interior", "golden_daylight", "day_gradient"
    if t == "aerial_void" or any(k in h for k in ("biển", "đại dương", "tàu", "vũ trụ", "bầu trời")):
        if any(k in h for k in ("vũ trụ", "lỗ đen", "hành tinh")):
            return "science_lab", "enclosed_room", "neon_sci_fi", "cosmos_nebula"
        return "ocean_ship", "open_water", "ocean_moonlight", "day_gradient"
    if t == "corridor_tunnel" or any(k in h for k in ("hẻm", "phố", "đường", "cao tốc", "thành phố")):
        return "city_street", "outdoor_urban", "golden_daylight", "day_gradient"
    if t == "open_horizon":
        if any(k in h for k in ("rừng", "làng", "núi", "đồng")):
            return "village_wooden_house", "outdoor_nature", "golden_daylight", "day_gradient"
        return "city_street", "outdoor_urban", "golden_daylight", "day_gradient"
    if any(k in h for k in ("ma", "kinh dị", "bàn thờ", "đêm")):
        return "ancestral_altar", "enclosed_room", "oil_lamp_flicker", "horror_indigo"
    if any(k in h for k in ("khoa học", "phòng thí nghiệm", "bệnh viện", "cấp cứu", "hangar", "radar")):
        return "science_lab", "enclosed_room", "warm_interior", "interior_enclosed"
    return "universal_diorama", "enclosed_room", "warm_interior", "interior_enclosed"


def _extract_raw_story_items(raw: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], str]:
    """Finds sequence items under ANY key (`beats`, `scenes`, `shots`, `timeline`, `story`, `script`)."""
    for key in ("beats", "scenes", "shots", "segments", "timeline", "frames"):
        val = raw.get(key)
        if isinstance(val, list) and len(val) > 0:
            return [x for x in val if isinstance(x, dict)], key
    # Check nested `story` / `script` list or string
    for key in ("story", "script"):
        val = raw.get(key)
        if isinstance(val, list) and len(val) > 0:
            return [x if isinstance(x, dict) else {"text": str(x)} for x in val], key
        if isinstance(val, str) and val.strip():
            clauses = _split_vietnamese_clauses(val, max(2, min(8, len(val.split()) // 12 or 2)))
            return [{"id": f"beat_{i+1}", "text": c, "durationSec": 2.4} for i, c in enumerate(clauses)], key
    return [], "none"


def adapt_to_2d(
    raw_input: Any,
    pacing_mode_override: Optional[str] = None,
    auto_director: bool = True,
    enable_explainer: bool = True,
) -> Tuple[Dict[str, Any], List[str], Dict[str, Any]]:
    """
    Isolated 2D/2.5D Universal Adapter (`StoryboardV2` target):
      1. Extracts JSON via `extract_json_from_text` (prose/fences/comments/trailing commas/arrays OK!).
      2. Preserves native V2/V6 storyboards cleanly.
      3. Converts ANY external AI JSON (`scenes`, `actors`, `audio.tracks`, V7 `topology`/`objects3D`,
         top-level arrays, or barebones script JSON) into a 100% Zod-valid `StoryboardV2`.
      4. Runs Auto-Director Enrichment (7 subtle moods, Kinetic Subtitle `highlightWords`,
         Explainer Overlays, strict Narrator Lip-Sync Lock) + `validate_and_repair_v2_semantics`.
    """
    from backend.providers.director_v2 import (
        convert_v1_manifest_to_v2,
        validate_and_repair_v2_semantics,
    )
    from backend.providers.story_art_director import StoryArtDirector
    from backend.providers.svg_prop_renderer import sanitize_svg_markup

    obj, extract_notes = extract_json_from_text(raw_input)
    warnings: List[str] = list(extract_notes)

    world_dict = as_dict(obj.get("world"))
    world_zones_raw = world_dict.get("zones")
    has_universal_v1_fields = (
        str(obj.get("schemaVersion") or obj.get("schema") or obj.get("format") or "").lower().startswith("universal")
        or any(
            isinstance(b, dict) and any(k in b for k in ("voiceover", "voiceOver", "visual", "explainerOverlay"))
            for b in as_list(obj.get("beats"))
        )
        or any(
            isinstance(z, dict)
            and (isinstance(z.get("palette"), list) or "topology" in z or "environmentType" in z or "keyProps" in z)
            for z in as_list(world_zones_raw)
        )
    )
    is_native_v2 = (
        isinstance(obj.get("beats"), list)
        and len(obj["beats"]) > 0
        and isinstance(world_zones_raw, list)
        and obj.get("engine") != "v7_3d_hybrid"
        and not has_universal_v1_fields
    )

    source_count = 0
    adapted_flag = False
    source_kind = "native_2d"

    if is_native_v2:
        v2_candidate = copy.deepcopy(obj)
        source_count = len(v2_candidate["beats"])
    elif (
        isinstance(obj.get("locations"), list)
        and isinstance(obj.get("shots"), list)
        and not any(k in obj for k in ("schemaVersion", "topology"))
    ):
        # Classic V1 `locations` + `shots` manifest
        v1_manifest, v1_warns = StoryArtDirector().import_and_repair_director_json(
            raw_text=json.dumps(obj, ensure_ascii=False),
            pacing_mode_override=pacing_mode_override,
        )
        v2_candidate = convert_v1_manifest_to_v2(v1_manifest)
        warnings.extend(v1_warns)
        source_count = len(obj.get("shots") or [])
        adapted_flag = True
        source_kind = "legacy_v1_to_2d"
    else:
        # Universal External AI JSON OR V7 JSON -> cleanly normalize via `normalize_external_v7_json`
        # to extract scenes/actors/audio.tracks/long-scene splits, then map cleanly to StoryboardV2!
        v7_mid, norm_rep = normalize_external_v7_json(obj, enforce_shot_balance=False)
        source_count = int(norm_rep.get("sourceSceneCount") or len(v7_mid.get("beats") or []))
        adapted_flag = True
        source_kind = "external_or_v7_to_2d"

        # Convert zones into V2 WorldZoneV2 format
        v2_zones: List[Dict[str, Any]] = []
        for zi, z in enumerate(as_list(as_dict(v7_mid.get("world")).get("zones"))):
            if not isinstance(z, dict):
                continue
            topo = as_dict(z.get("topology"))
            topo_type = str(topo.get("type") or "enclosed_box")
            theme, shell_type, light_mood, sky_style = _map_topology_to_2d_theme_and_shell(
                topo_type,
                f"{z.get('name', '')} {v7_mid.get('title', '')}",
            )
            props_v2: List[Dict[str, Any]] = []
            for pi, o3d in enumerate(as_list(z.get("objects3D"))):
                if not isinstance(o3d, dict):
                    continue
                pos = parse_position_2d(
                    o3d.get("position") if o3d.get("position") is not None else o3d.get("localPos"),
                    default=(0.0, 0.0, -2.0),
                    index=pi,
                )
                svg_m = o3d.get("svgMarkup")
                if not svg_m:
                    for p in as_list(o3d.get("parts")):
                        if isinstance(p, dict) and p.get("svgMarkup"):
                            svg_m = p["svgMarkup"]
                            break
                props_v2.append({
                    "id": str(o3d.get("id") or f"prop_{zi}_{pi}"),
                    "kind": "custom_svg_prop" if svg_m else "table",
                    "label": str(o3d.get("label") or o3d.get("id") or "Đạo cụ"),
                    "localPos": pos,
                    "scale": 1.0,
                    "svgMarkup": sanitize_svg_markup(svg_m) if svg_m else None,
                })
            floor_surf = as_dict(topo.get("floorSurface"))
            wall_surf = as_dict(topo.get("wallSurface"))
            pal_norm = normalize_palette_to_dict(z.get("palette"))
            v2_zones.append({
                "id": str(z.get("id") or f"zone_{zi + 1}"),
                "name": str(z.get("name") or f"Khu vực {zi + 1}"),
                "theme": theme,
                "shellType": shell_type,
                "worldOffset": [float(zi * 20), 0.0, 0.0],
                "lightingMood": light_mood,
                "skyStyle": sky_style,
                "ambienceBed": str(z.get("ambienceBed") or "warm_hearth"),
                "palette": {
                    "floor": pal_norm.get("floor") or str(floor_surf.get("baseColor") or "#5B7B8C"),
                    "wall": pal_norm.get("wall") or str(wall_surf.get("baseColor") or "#234876"),
                    "accent": pal_norm.get("accent") or str(floor_surf.get("accentColor") or "#FACC15"),
                },
                "props": props_v2,
            })

        # Convert cast into V2 CastMemberV2 format
        v2_cast: List[Dict[str, Any]] = []
        for c in v7_mid.get("cast") or []:
            gender = str(c.get("gender") or "male").lower()
            vid = str(c.get("voiceId") or ("vi-VN-HoaiMyNeural" if gender == "female" else "vi-VN-NamMinhNeural"))
            v2_cast.append({
                "id": str(c.get("id") or "char_1"),
                "name": str(c.get("name") or "Nhân vật"),
                "role": str(c.get("role") or "protagonist"),
                "skinTone": str(c.get("skinTone") or "#F0C4A0"),
                "hairStyle": str(c.get("hairStyle") or "short"),
                "hairColor": str(c.get("hairColor") or "#2A1F1D"),
                "headgear": str(c.get("headgear") or "none"),
                "outfitStyle": str(c.get("outfitStyle") or "casual_street"),
                "primaryColor": str(c.get("primaryColor") or "#1D4ED8"),
                "secondaryColor": str(c.get("secondaryColor") or "#F8FAFC"),
                "accentColor": str(c.get("accentColor") or "#FACC15"),
                "voiceId": vid,
                "voicePitchShift": safe_float(c.get("voicePitchShift"), 0.0, -6.0, 6.0),
            })

        # Convert beats into V2 VisualBeatV2 format
        shot_to_framing = {
            "crane_wide_3d": "wide_establishing",
            "macro_detail_3d": "macro_prop",
            "diegetic_screen_push": "macro_prop",
            "explainer_diagram_3d": "wide_establishing",
            "scale_compare_3d": "wide_establishing",
            "metaphor_aerial_3d": "wide_establishing",
            "character_two_hand_demo": "medium_chest",
            "character_reaction": "closeup_face",
            "split_screen_vs": "medium_chest",
        }
        v2_beats: List[Dict[str, Any]] = []
        for bi, b in enumerate(v7_mid.get("beats") or []):
            cam = b.get("camera") or {}
            shot_t = str(cam.get("shotType") or "crane_wide_3d")
            staging_v2 = []
            for s_idx, s in enumerate(as_list(b.get("staging"))):
                if not isinstance(s, dict):
                    continue
                pos = parse_position_2d(
                    s.get("position") if s.get("position") is not None else s.get("localPos"),
                    default=(0.0, 0.0, 1.2),
                    index=s_idx,
                )
                expr = str(s.get("expression") or "calm_smile")
                pose_map = {
                    "wide_shock": "shocked_sweat",
                    "open_gasp": "shocked_sweat",
                    "angry_brow": "angry",
                    "happy_arc": "happy",
                    "nervous_wavy": "worried",
                    "smug_half_lid": "smug",
                }
                staging_v2.append({
                    "characterId": str(s.get("characterId") or (v2_cast[0]["id"] if v2_cast else "char_1")),
                    "localPos": pos,
                    "action": "sit" if s.get("attachSlot") == "seated" else "idle",
                    "pose": pose_map.get(expr, "neutral"),
                    "lookAtTarget": str(s.get("gazeTarget") or "camera") if str(s.get("gazeTarget") or "camera") in ("camera", "left", "right", "prop", "down", "up", "speaker") else "camera",
                })
            sfx_v2 = []
            beat_dur_v2 = safe_float(b.get("durationSec"), 2.2, 0.8, 12.0)
            for cue in as_list(b.get("sfx")):
                if isinstance(cue, dict):
                    sfx_v2.append({
                        "type": str(cue.get("type") or cue.get("kind") or "whoosh_clean"),
                        "offsetSec": safe_float(cue.get("offsetSec"), safe_float(cue.get("atNorm"), 0.1, 0.0, 1.0) * beat_dur_v2, 0.0, 12.0),
                        "volume": safe_float(cue.get("volume"), 0.45, 0.0, 1.5),
                    })
            v2_beats.append({
                "beatId": str(b.get("beatId") or f"beat_{bi + 1:02d}"),
                "beatIndex": bi,
                "title": str(b.get("title") or f"Beat {bi + 1}"),
                "zoneId": str(b.get("zoneId") or v2_zones[0]["id"]),
                "durationSec": beat_dur_v2,
                "speech": dict(b.get("speech") or {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": ""}),
                "camera": {
                    "moveType": "smooth_fly_pan" if bi % 2 == 0 else "dolly_in",
                    "framing": shot_to_framing.get(shot_t, "medium_chest"),
                    "shotStyle": "split_screen_vs" if shot_t == "split_screen_vs" else "standard",
                },
                "environment": b.get("environment"),
                "staging": staging_v2,
                "sfx": sfx_v2,
                "bgmMood": str(b.get("bgmMood") or "explainer_bright"),
                "energy": str(b.get("energy") or "normal"),
                "transitionType": str(b.get("transitionType") or "none"),
                "entryTransition": str(b.get("entryTransition") or "hard_cut"),
                "moodVfx": copy.deepcopy(b.get("vfx")) if isinstance(b.get("vfx"), dict) else None,
                "actionOverlays": list(b.get("actionOverlays") or []),
                "explainerDisabled": bool(b.get("explainerDisabled")),
                "explainerOverlays": [] if b.get("explainerDisabled") else list(b.get("explainerOverlays") or []),
            })

        v2_candidate = {
            "version": "2.0",
            "storyId": str(v7_mid.get("storyId") or f"story2d_{uuid.uuid4().hex[:8]}"),
            "title": str(v7_mid.get("title") or "2.5D Story"),
            "genre": str(v7_mid.get("genre") or "explainer_general"),
            "pacingMode": pacing_mode_override or str(v7_mid.get("pacingMode") or "fast_viral"),
            "bgmPack": str(v7_mid.get("bgmPack") or "auto_story"),
            "lockedNarratorVoice": str(v7_mid.get("lockedNarratorVoice") or "vi-VN-NamMinhNeural"),
            "sourceEngine": "universal_adapter_2d",
            "world": {"zones": v2_zones},
            "cast": v2_cast,
            "beats": v2_beats,
        }

    if pacing_mode_override in ("fast_viral", "slow_dread", "balanced"):
        v2_candidate["pacingMode"] = pacing_mode_override
    v2_candidate.setdefault("storyId", f"storyv2_import_{uuid.uuid4().hex[:8]}")
    v2_candidate.setdefault("sourceEngine", "free_ai_bridge_v2")
    v2_candidate.setdefault("lockedNarratorVoice", "vi-VN-NamMinhNeural")

    # Sanitize SVGs & normalize any list-shaped `palette` inside V2 zones
    for z in as_list(as_dict(v2_candidate.get("world")).get("zones")):
        if not isinstance(z, dict):
            continue
        if z.get("palette") is not None:
            z["palette"] = normalize_palette_to_dict(z.get("palette"))
        for p in as_list(z.get("props")):
            if not isinstance(p, dict):
                continue
            if p.get("customSvg"):
                p["customSvg"] = sanitize_svg_markup(p["customSvg"])
            if p.get("svgMarkup"):
                p["svgMarkup"] = sanitize_svg_markup(p["svgMarkup"])
            if isinstance(p.get("svgStates"), dict):
                p["svgStates"] = {
                    str(k): safe_v
                    for k, v in p["svgStates"].items()
                    if (safe_v := sanitize_svg_markup(v))
                }

    # Auto-Director Enrichment (Mood VFX/SFX + Kinetic HighlightWords + Explainer Overlays!)
    enrich_meta = _apply_auto_director_enrichment(
        v2_candidate.get("beats") or [],
        mode="2d",
        auto_director=auto_director,
        enable_explainer=enable_explainer,
    )

    validated_sb, sem_warnings = validate_and_repair_v2_semantics(v2_candidate)
    warnings.extend(sem_warnings)

    total_beats = len(validated_sb.get("beats") or [])
    est_dur = round(sum(float(b.get("durationSec") or 2.2) for b in (validated_sb.get("beats") or [])), 1)
    summary_text = (
        f"Đã tự động chuyển đổi từ {source_count} cảnh sang {total_beats} beats chuẩn 2D ({est_dur}s)"
        if adapted_flag
        else f"Đã nạp thành công {total_beats} beats 2D ({est_dur}s)"
    )

    report = {
        "targetMode": "2d",
        "normalized": adapted_flag or bool(extract_notes),
        "sourceKind": source_kind,
        "sourceSceneCount": source_count,
        "outputBeatCount": total_beats,
        "estimatedDurationSec": est_dur,
        "explainerOverlayCount": enrich_meta["explainerOverlayCount"],
        "moodPresetsApplied": enrich_meta["moodPresetsApplied"],
        "autoDirectorEnabled": auto_director,
        "summary": summary_text,
        "actions": list(extract_notes),
        "usedAiAutoAdapt": False,
    }
    return validated_sb, warnings, report


# ---------------------------------------------------------------------------
# 3. Isolated 3D V7 Target Adapter (`adapt_to_v7`) — NEVER touches 2D pipeline
# ---------------------------------------------------------------------------


def adapt_to_v7(
    raw_input: Any,
    channel_brand: Optional[str] = None,
    auto_director: bool = True,
    enable_explainer: bool = True,
    validator_fn: Optional[Any] = None,
    preserve_beat_structure: bool = False,
) -> Tuple[Dict[str, Any], List[str], Dict[str, Any], Dict[str, Any]]:
    """
    Isolated 3D V7 Universal Adapter (`StoryboardV7` target):
      1. Extracts JSON via `extract_json_from_text` (handles prose, multiple fences, comments,
         trailing commas, single quotes, and top-level scene arrays `[...]`).
      2. Runs `validate_v7_with_normalization()` (`v7_normalizer` + Pydantic `StoryboardV7` +
         11 Zero-Regression Rules + >= 60% 3D Spatial/Mechanism balancing).
      3. Applies Auto-Director Enrichment (7 subtle Mood VFX/SFX presets, `highlightWords`,
         and safe-zone `explainerOverlays`).
    """
    from backend.director_v7.schemas import is_audio_locked_storyboard_v7
    from backend.director_v7.validator import validate_v7_with_normalization

    run_validator = validator_fn or validate_v7_with_normalization
    obj, extract_notes = extract_json_from_text(raw_input)
    effective_preserve_beats = bool(preserve_beat_structure) or is_audio_locked_storyboard_v7(obj)
    val_kwargs: Dict[str, Any] = {"channel_brand": channel_brand}
    try:
        if "preserve_beat_structure" in inspect.signature(run_validator).parameters:
            val_kwargs["preserve_beat_structure"] = effective_preserve_beats
    except (TypeError, ValueError):
        pass
    sb, warnings, variety, norm_report = run_validator(
        obj,
        **val_kwargs,
    )
    warnings = list(extract_notes) + list(warnings)

    enrich_meta = _apply_auto_director_enrichment(
        sb.get("beats") or [],
        mode="3d",
        auto_director=auto_director,
        enable_explainer=enable_explainer,
        story_title=str(sb.get("title") or ""),
        story_genre=str(sb.get("genre") or ""),
    )

    est_dur = round(float(sb.get("totalDurationSec") or sum(float(b.get("durationSec") or 2.2) for b in (sb.get("beats") or []))), 1)
    norm_report["targetMode"] = "3d"
    norm_report["estimatedDurationSec"] = est_dur
    norm_report["explainerOverlayCount"] = enrich_meta["explainerOverlayCount"]
    norm_report["moodPresetsApplied"] = enrich_meta["moodPresetsApplied"]
    norm_report["autoDirectorEnabled"] = auto_director
    if extract_notes:
        norm_report["normalized"] = True
        norm_report["actions"] = list(extract_notes) + list(norm_report.get("actions") or [])
    if not norm_report.get("summary") and norm_report.get("normalized"):
        norm_report["summary"] = f"Đã tự động chuẩn hóa sang {len(sb.get('beats') or [])} beats 3D V7 ({est_dur}s)"

    return sb, warnings, variety, norm_report


# ---------------------------------------------------------------------------
# 4. Unified Prompt Blueprint Generator (`GET /api/prompt-blueprint?mode=2d|3d`)
# ---------------------------------------------------------------------------


def build_universal_prompt_blueprint(
    mode: str = "3d",
    channel_brand: str = "YTBER",
    topic_hint: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generates an always-in-sync Prompt + Universal JSON Template for EITHER `mode="3d"`
    or `mode="2d"` directly from the live backend schemas & mood presets.
    """
    clean_mode = "2d" if str(mode or "3d").strip().lower() == "2d" else "3d"
    moods_str = ", ".join(f"`{k}`" for k in MOOD_PRESETS.keys())
    script_block = (topic_hint or "").strip() or "(Dán kịch bản / ý tưởng tiếng Việt của bạn vào đây)"

    if clean_mode == "3d":
        base = build_v7_prompt_template_from_schema(channel_brand=channel_brand, topic_hint=topic_hint)
        extra_section = (
            "\n## 5. CHỮ GIẢI THÍCH (EXPLAINER OVERLAYS) & HIỆU ỨNG MOOD TINH TẾ\n"
            f"- **`moodPreset` cho từng beat:** {moods_str}\n"
            "- **`explainerOverlays[]` (tùy chọn cho câu có số liệu/khái niệm quan trọng):**\n"
            '  - `{"type": "stat_counter", "label": "TẢI TRỌNG", "value": 150, "unit": "%"}`\n'
            '  - `{"type": "callout_badge", "label": "ĐẦU CÁNH UỐN 7M", "position": "top_right"}`\n'
            '  - `{"type": "definition_card", "term": "LỰC NÂNG", "description": "Chênh lệch áp suất giúp nâng thân máy bay."}`\n'
            '  - `{"type": "chapter_stamp", "label": "GIÂY THỨ 1"}`\n'
            "- **`highlightWords[]`:** Danh sách 1–3 từ khóa đắt giá trong câu để phụ đề Kinetic nổi bật.\n"
        )
        base["mode"] = "3d"
        base["moodPresets"] = list(MOOD_PRESETS.keys())
        base["explainerOverlayTypes"] = ["stat_counter", "callout_badge", "definition_card", "chapter_stamp"]
        base["prompt"] = base["prompt"] + extra_section
        return base

    # Mode = "2d" (Universal 2D/2.5D Engine V2–V6)
    sample_2d = {
        "version": "6.0",
        "storyId": "story_2d_custom",
        "title": "Tiêu đề ngắn gọn, cuốn hút",
        "genre": "explainer_general",
        "pacingMode": "fast_viral",
        "bgmPack": "auto_story",
        "lockedNarratorVoice": "vi-VN-NamMinhNeural",
        "world": {
            "zones": [
                {
                    "id": "zone_1",
                    "name": "Phòng thí nghiệm sáng sủa",
                    "theme": "science_lab",
                    "shellType": "enclosed_room",
                    "lightingMood": "warm_interior",
                    "skyStyle": "interior_enclosed",
                    "props": [],
                }
            ]
        },
        "cast": [
            {
                "id": "char_1",
                "name": "Nhân vật chính",
                "outfitStyle": "lab_coat",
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
                "moodPreset": "hook_curious",
                "speech": {
                    "mode": "narrator",
                    "speakerId": None,
                    "lipSyncTargetId": None,
                    "text": "Bạn có biết một chi tiết nhỏ này thay đổi hoàn toàn lịch sử hàng không?",
                },
                "highlightWords": ["chi tiết", "lịch sử"],
                "explainerOverlays": [{"type": "chapter_stamp", "label": "GIÂY THỨ 1"}],
                "camera": {"moveType": "dolly_in", "framing": "wide_establishing", "shotStyle": "standard"},
                "staging": [{"characterId": "char_1", "localPos": [0.0, 0.0, 1.2], "pose": "explaining"}],
                "bgmMood": "explainer_bright",
            },
            {
                "beatId": "b2",
                "beatIndex": 1,
                "zoneId": "zone_1",
                "durationSec": 2.4,
                "moodPreset": "science_explain",
                "speech": {
                    "mode": "dialogue",
                    "speakerId": "char_1",
                    "lipSyncTargetId": "char_1",
                    "text": "Khi lực nâng vượt mốc 150 phần trăm, kết cấu vẫn giữ nguyên độ đàn hồi!",
                },
                "highlightWords": ["150", "đàn hồi"],
                "explainerOverlays": [{"type": "stat_counter", "label": "TẢI TRỌNG", "value": 150, "unit": "%"}],
                "camera": {"moveType": "smooth_fly_pan", "framing": "medium_chest", "shotStyle": "standard"},
                "staging": [{"characterId": "char_1", "localPos": [0.0, 0.0, 1.2], "pose": "explaining"}],
                "bgmMood": "explainer_bright",
                "transitionType": "iris_wipe",
            },
        ],
    }

    prompt_2d = f"""Bạn là Đạo Diễn Phim Hoạt Hình 2D/2.5D (Shorts 9:16, 1080×1920 @ 30fps).
Hãy chuyển kịch bản dưới đây thành **DUY NHẤT 1 JSON object hợp lệ** chuẩn 2D Storyboard (KHÔNG viết chữ ngoài JSON):

## QUY TẮC BẮT BUỘC
1. Chia thành **14–28 `beats[]` ngắn** (`1.5s – 2.8s/beat`), đổi góc `framing` (`wide_establishing`, `medium_chest`, `closeup_face`, `macro_prop`) và `moveType` (`smooth_fly_pan`, `dolly_in`, `orbit`, `punch_zoom`, `whip_pan`) luân phiên.
2. **Khóa Lip-Sync:** Beat dẫn chuyện (`mode: "narrator"`) BẮT BUỘC `"speakerId": null, "lipSyncTargetId": null`. Beat thoại (`mode: "dialogue"`) ghi đúng `"speakerId"` và `"lipSyncTargetId"`. Nhân vật nữ dùng `"voiceId": "vi-VN-HoaiMyNeural"`.
3. **Mood VFX/SFX tinh tế (`moodPreset`):** {moods_str}.
4. **Chữ 2 lớp:** Thêm `highlightWords[]` (1–3 từ khóa) và `explainerOverlays[]` (`stat_counter`, `callout_badge`, `definition_card`, `chapter_stamp`) cho các câu có số liệu/khái niệm đắt giá.

## KHUNG JSON MẪU CHUẨN 2D:
```json
{json.dumps(sample_2d, ensure_ascii=False, indent=2)}
```

## KỊCH BẢN / Ý TƯỞNG TIẾNG VIỆT:
{script_block}
"""

    return {
        "mode": "2d",
        "schemaVersion": "6.0",
        "channelBrand": channel_brand,
        "prompt": prompt_2d,
        "sampleJson": sample_2d,
        "moodPresets": list(MOOD_PRESETS.keys()),
        "explainerOverlayTypes": ["stat_counter", "callout_badge", "definition_card", "chapter_stamp"],
    }
