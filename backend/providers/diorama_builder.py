"""
Pure-Code Universal 2.5D Diorama Builder & Dual-Mode Smart Script Parser
(`backend/providers/diorama_builder.py`).

100% Procedural SVG/Three.js (ZERO AI image generation):
  1. `parse_structured_tagged_script(script_text)`:
     Supports BOTH free-form Vietnamese prose AND lightweight director tags:
       - `[BỐI CẢNH]: ...`
       - `[NHÂN VẬT]: ...`
       - `[KỂ]: ...` (HARD LOCKS mode='narrator', lipSyncTargetId=None)
       - `[THOẠI - Tên nhân vật]: ...` (HARD LOCKS mode='dialogue', exact speakerId)
       - Optional inline directives `(Hình: ... | SFX: ...)`
  2. `build_universal_diorama_zones(script_text, setting_hint, title)`:
     Dynamically creates `universal_diorama` 3D zones combining 1 of 5 parametric
     3D shells (`indoor_room`, `street_exterior`, `open_nature`, `water_vessel`,
     `vehicle_cabin`) with 4 crisp `#1A1614`-outlined layered SVG planes at real
     3D Z-depths (`far_backdrop` z=-10, `mid_architecture` z=-5.5,
     `set_props` z=-2.5, `foreground_frame` z=+1.5) for authentic 3D parallax
     on ANY story topic (Emergency Room, Ancient Egypt, Street Cafe, Classroom,
     Submarine, Temple, or completely novel user topics — NEVER falling back
     to modern office/city!).
"""

from __future__ import annotations

import html
import re
from typing import Any, Dict, List, Optional, Tuple


_TAG_LINE_RE = re.compile(
    r"^\s*\[(BỐI\s*CẢNH|BOI\s*CANH|NHÂN\s*VẬT|NHAN\s*VAT|KỂ|KE|THOẠI|THOAI)"
    r"(?:\s*[-–—:]\s*([^\]]+))?\]\s*:?\s*(.*)$",
    flags=re.IGNORECASE,
)

_DIRECTIVE_RE = re.compile(r"\(([^()]{3,180})\)\s*$")


def _extract_inline_directive(text: str) -> Tuple[str, Dict[str, str]]:
    """
    Splits trailing `(Hình: ... | SFX: ...)` out of a tagged line while keeping
    clean spoken narration/dialogue text untouched.
    """
    raw = (text or "").strip()
    m = _DIRECTIVE_RE.search(raw)
    if not m:
        return raw, {}
    inside = m.group(1).strip()
    low = inside.lower()
    if not any(k in low for k in ("hình:", "hinh:", "sfx:", "âm thanh:", "cam:", "góc:")):
        return raw, {}

    spoken = raw[: m.start()].strip()
    directives: Dict[str, str] = {}
    for part in re.split(r"\s*\|\s*", inside):
        if ":" in part:
            k, v = part.split(":", 1)
            kl = k.strip().lower()
            val = v.strip()
            if kl in ("hình", "hinh", "cam", "góc", "visual"):
                directives["visual"] = val
            elif kl in ("sfx", "âm thanh", "am thanh", "sound"):
                directives["sfx"] = val
        elif part.strip():
            directives["visual"] = (directives.get("visual", "") + " " + part.strip()).strip()
    return spoken, directives


def parse_structured_tagged_script(script_text: str) -> Dict[str, Any]:
    """
    Dual-mode script parser:
      - Returns `is_tagged=True` when the user included `[KỂ]:` / `[THOẠI - Name]:`
        (and optional `[BỐI CẢNH]:`, `[NHÂN VẬT]:`) tags.
      - Returns `is_tagged=False` for normal free-form prose so existing NLP runs unchanged.
    """
    lines = [ln.strip() for ln in re.split(r"\n+", (script_text or "").strip()) if ln.strip()]
    setting_hints: List[str] = []
    character_hints: List[str] = []
    tagged_entries: List[Dict[str, Any]] = []
    has_speech_tag = False

    for ln in lines:
        m = _TAG_LINE_RE.match(ln)
        if not m:
            if tagged_entries:
                # Continuation line of previous tagged speech block
                spoken, dirs = _extract_inline_directive(ln)
                if spoken:
                    tagged_entries[-1]["text"] = f"{tagged_entries[-1]['text']} {spoken}".strip()
                if dirs:
                    tagged_entries[-1]["directives"].update(dirs)
            continue

        tag_raw = re.sub(r"\s+", "", m.group(1).upper())
        tag_arg = (m.group(2) or "").strip()
        body = (m.group(3) or "").strip()

        if tag_raw in ("BỐICẢNH", "BOICANH"):
            if body:
                setting_hints.append(body)
        elif tag_raw in ("NHÂNVẬT", "NHANVAT"):
            if body:
                character_hints.append(body)
        elif tag_raw in ("KỂ", "KE"):
            has_speech_tag = True
            spoken, dirs = _extract_inline_directive(body)
            if spoken:
                tagged_entries.append(
                    {
                        "mode": "narrator",
                        "speakerName": None,
                        "text": spoken,
                        "directives": dirs,
                    }
                )
        elif tag_raw in ("THOẠI", "THOAI"):
            has_speech_tag = True
            spoken, dirs = _extract_inline_directive(body)
            # Strip outer quotes if user wrapped dialogue text in "..."
            spoken = re.sub(r'^["\u201c«]\s*|\s*["\u201d»]$', "", spoken).strip()
            speaker_name = tag_arg
            if not speaker_name and ":" in spoken[:28]:
                maybe_spk, rest = spoken.split(":", 1)
                if len(maybe_spk.split()) <= 4:
                    speaker_name = maybe_spk.strip()
                    spoken = rest.strip()
            if spoken:
                tagged_entries.append(
                    {
                        "mode": "dialogue",
                        "speakerName": speaker_name or None,
                        "text": spoken,
                        "directives": dirs,
                    }
                )

    is_tagged = bool(has_speech_tag and tagged_entries)
    return {
        "is_tagged": is_tagged,
        "setting_hint": " · ".join(setting_hints).strip(),
        "character_hints": character_hints,
        "entries": tagged_entries,
    }


def _esc(text: str, max_len: int = 26) -> str:
    clean = re.sub(r"\s+", " ", (text or "").strip())[:max_len]
    return html.escape(clean, quote=True)


def _detect_diorama_archetype(low: str) -> str:
    """Detects rich pure-code SVG diorama archetype for topics outside the specialized 3D rooms."""
    if any(w in low for w in ("cấp cứu", "bệnh viện", "bác sĩ", "y tá", "phòng mổ", "máy đo nhịp tim", "giường bệnh", "hồi sức", "xe cứu thương", "ecg")):
        return "hospital_er"
    if any(w in low for w in ("kim tự tháp", "ai cập", "pharaoh", "sa mạc", "nhân sư", "cát vàng", "ốc đảo")):
        return "egypt_pyramid"
    if any(w in low for w in ("quán ăn", "quán phở", "nhà hàng", "quán cà phê", "bếp", "đầu bếp", "chợ đêm", "hàng rong")):
        return "street_cafe"
    if any(w in low for w in ("trường học", "lớp học", "bảng đen", "giáo viên", "học sinh", "thư viện", "đại học")):
        return "classroom_school"
    if any(w in low for w in ("tàu ngầm", "đáy biển", "san hô", "thợ lặn", "dưới nước", "đại dương sâu")):
        return "submarine_deep"
    return "generic_custom"


def make_custom_prop_svg(prop_kind: str, label: str = "") -> str:
    """Generates a crisp `#1A1614` ink-outlined SVG handheld/set prop (zero AI images!)."""
    if prop_kind == "stethoscope":
        return (
            '<svg viewBox="0 0 256 256" xmlns="http://www.w3.org/2000/svg">'
            '<path d="M74 44 C56 108 66 164 128 164 C190 164 200 108 182 44" fill="none" stroke="#1A1614" stroke-width="18" stroke-linecap="round"/>'
            '<path d="M74 44 C56 108 66 164 128 164 C190 164 200 108 182 44" fill="none" stroke="#38B2AC" stroke-width="10" stroke-linecap="round"/>'
            '<path d="M128 164 L128 206" stroke="#1A1614" stroke-width="16" stroke-linecap="round"/>'
            '<circle cx="128" cy="212" r="24" fill="#D4E2EC" stroke="#1A1614" stroke-width="10"/>'
            '<circle cx="128" cy="212" r="10" fill="#5CE1FF"/>'
            '<circle cx="74" cy="40" r="12" fill="#2A3442" stroke="#1A1614" stroke-width="6"/>'
            '<circle cx="182" cy="40" r="12" fill="#2A3442" stroke="#1A1614" stroke-width="6"/>'
            '</svg>'
        )
    if prop_kind == "ecg_monitor":
        lbl = _esc(label or "NHỊP TIM · 142 BPM", 20)
        return (
            '<svg viewBox="0 0 512 340" xmlns="http://www.w3.org/2000/svg">'
            '<rect x="18" y="18" width="476" height="304" rx="22" fill="#1C2736" stroke="#1A1614" stroke-width="14"/>'
            '<rect x="40" y="42" width="432" height="210" rx="12" fill="#0B1922" stroke="#2D4A5C" stroke-width="6"/>'
            '<g stroke="#173847" stroke-width="2">'
            '<line x1="40" y1="94" x2="472" y2="94"/><line x1="40" y1="146" x2="472" y2="146"/><line x1="40" y1="198" x2="472" y2="198"/>'
            '<line x1="126" y1="42" x2="126" y2="252"/><line x1="212" y1="42" x2="212" y2="252"/><line x1="298" y1="42" x2="298" y2="252"/><line x1="384" y1="42" x2="384" y2="252"/>'
            '</g>'
            '<polyline points="48,162 128,162 152,140 168,176 190,74 214,224 236,154 268,162 332,162 356,136 376,78 400,218 424,160 464,162" fill="none" stroke="#39FF9C" stroke-width="9" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<text x="256" y="294" text-anchor="middle" fill="#6FFFE9" font-family="Arial,sans-serif" font-weight="900" font-size="26">{lbl}</text>'
            '</svg>'
        )
    if prop_kind == "ancient_papyrus":
        lbl = _esc(label or "BẢN VẼ KIM TỰ THÁP", 22)
        return (
            '<svg viewBox="0 0 420 320" xmlns="http://www.w3.org/2000/svg">'
            '<rect x="28" y="24" width="364" height="272" rx="16" fill="#E6C98F" stroke="#1A1614" stroke-width="12"/>'
            '<polygon points="210,64 330,224 90,224" fill="#C9964C" stroke="#1A1614" stroke-width="9"/>'
            '<line x1="130" y1="170" x2="290" y2="170" stroke="#7A5226" stroke-width="5"/>'
            '<line x1="162" y1="126" x2="258" y2="126" stroke="#7A5226" stroke-width="5"/>'
            f'<text x="210" y="268" text-anchor="middle" fill="#3B2514" font-family="Arial,sans-serif" font-weight="900" font-size="22">{lbl}</text>'
            '</svg>'
        )
    lbl = _esc(label or "HỒ SƠ BÍ MẬT", 18)
    return (
        '<svg viewBox="0 0 360 280" xmlns="http://www.w3.org/2000/svg">'
        '<rect x="24" y="24" width="312" height="232" rx="18" fill="#EFE4C8" stroke="#1A1614" stroke-width="12"/>'
        '<line x1="56" y1="86" x2="304" y2="86" stroke="#8C6D46" stroke-width="8" stroke-linecap="round"/>'
        '<line x1="56" y1="128" x2="274" y2="128" stroke="#8C6D46" stroke-width="8" stroke-linecap="round"/>'
        '<line x1="56" y1="170" x2="236" y2="170" stroke="#8C6D46" stroke-width="8" stroke-linecap="round"/>'
        f'<text x="180" y="224" text-anchor="middle" fill="#1A1614" font-family="Arial,sans-serif" font-weight="900" font-size="22">{lbl}</text>'
        '</svg>'
    )


def build_universal_diorama_zones(
    script_text: str,
    setting_hint: str = "",
    title: str = "",
) -> List[Dict[str, Any]]:
    """
    Constructs 2–3 interconnected `universal_diorama` 3D zones for ANY topic outside
    the built-in specialized 3D rooms, using 5 parametric base shells + 4 crisp
    parallax SVG layers (`far_backdrop`, `mid_architecture`, `set_props`, `foreground_frame`)
    with dynamic Vietnamese labels from the script!
    """
    combined = f"{setting_hint} {title} {script_text}".strip()
    low = combined.lower()
    arch = _detect_diorama_archetype(low)
    sign_title = _esc((setting_hint or title or "BỐI CẢNH 2.5D").upper(), 24)

    if arch == "hospital_er":
        # Emergency Room at 3:00 AM — sterile teal/indigo lights, crimson ER sign, ECG monitor, hospital corridor!
        er_sign = _esc("PHÒNG CẤP CỨU · 03:00", 24)
        far_svg = (
            '<svg viewBox="0 0 1024 1024" xmlns="http://www.w3.org/2000/svg">'
            '<rect x="0" y="0" width="1024" height="1024" fill="#142333"/>'
            '<rect x="64" y="130" width="896" height="580" rx="18" fill="#1C3144" stroke="#1A1614" stroke-width="14"/>'
            '<rect x="128" y="190" width="240" height="330" rx="10" fill="#22455E" stroke="#1A1614" stroke-width="10"/>'
            '<rect x="656" y="190" width="240" height="330" rx="10" fill="#22455E" stroke="#1A1614" stroke-width="10"/>'
            '<rect x="330" y="76" width="364" height="72" rx="12" fill="#8C1D28" stroke="#1A1614" stroke-width="10"/>'
            f'<text x="512" y="124" text-anchor="middle" fill="#FFE6E6" font-family="Arial,sans-serif" font-weight="900" font-size="30">{er_sign}</text>'
            '<circle cx="512" cy="315" r="54" fill="#EAF4FA" stroke="#1A1614" stroke-width="10"/>'
            '<line x1="512" y1="315" x2="512" y2="278" stroke="#1A1614" stroke-width="8" stroke-linecap="round"/>'
            '<line x1="512" y1="315" x2="546" y2="315" stroke="#D93848" stroke-width="8" stroke-linecap="round"/>'
            '</svg>'
        )
        mid_svg = (
            '<svg viewBox="0 0 1024 1024" xmlns="http://www.w3.org/2000/svg">'
            # Left glass double-door bay & right medical cabinet
            '<rect x="52" y="210" width="286" height="680" rx="14" fill="#27475E" stroke="#1A1614" stroke-width="12"/>'
            '<rect x="86" y="254" width="218" height="340" rx="10" fill="#63B8D4" fill-opacity="0.34" stroke="#1A1614" stroke-width="8"/>'
            '<line x1="195" y1="210" x2="195" y2="890" stroke="#1A1614" stroke-width="10"/>'
            '<rect x="690" y="260" width="280" height="630" rx="14" fill="#D4E2EA" stroke="#1A1614" stroke-width="12"/>'
            '<rect x="720" y="300" width="220" height="170" rx="8" fill="#183244" stroke="#1A1614" stroke-width="8"/>'
            '<polyline points="736,390 778,390 796,340 816,434 836,372 868,390 924,390" fill="none" stroke="#39FF9C" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>'
            '<rect x="794" y="535" width="72" height="22" rx="4" fill="#D93848" stroke="#1A1614" stroke-width="5"/>'
            '<rect x="819" y="510" width="22" height="72" rx="4" fill="#D93848" stroke="#1A1614" stroke-width="5"/>'
            '</svg>'
        )
        props_svg = (
            '<svg viewBox="0 0 1024 768" xmlns="http://www.w3.org/2000/svg">'
            # Hospital ER bed + IV pole + teal medical privacy curtain edge
            '<line x1="146" y1="90" x2="146" y2="710" stroke="#1A1614" stroke-width="16" stroke-linecap="round"/>'
            '<line x1="146" y1="90" x2="146" y2="710" stroke="#BFD4E0" stroke-width="8" stroke-linecap="round"/>'
            '<rect x="116" y="132" width="60" height="92" rx="12" fill="#A5F3FC" stroke="#1A1614" stroke-width="8"/>'
            '<rect x="276" y="458" width="484" height="120" rx="18" fill="#EBF4F8" stroke="#1A1614" stroke-width="12"/>'
            '<rect x="292" y="438" width="124" height="46" rx="16" fill="#FFFFFF" stroke="#1A1614" stroke-width="9"/>'
            '<rect x="260" y="566" width="516" height="44" rx="10" fill="#5D7485" stroke="#1A1614" stroke-width="10"/>'
            '<line x1="300" y1="610" x2="300" y2="720" stroke="#1A1614" stroke-width="14"/>'
            '<line x1="736" y1="610" x2="736" y2="720" stroke="#1A1614" stroke-width="14"/>'
            '</svg>'
        )
        fg_svg = (
            '<svg viewBox="0 0 1024 1024" xmlns="http://www.w3.org/2000/svg">'
            # Left & right draped medical privacy curtains framing the 9:16 lens for strong parallax!
            '<path d="M0 0 L135 0 Q105 420 158 1024 L0 1024 Z" fill="#1F5668" stroke="#1A1614" stroke-width="14"/>'
            '<path d="M1024 0 L889 0 Q919 420 866 1024 L1024 1024 Z" fill="#1F5668" stroke="#1A1614" stroke-width="14"/>'
            '<rect x="0" y="0" width="1024" height="44" fill="#142333" stroke="#1A1614" stroke-width="10"/>'
            '</svg>'
        )
        return [
            {
                "id": "zone_er_main",
                "name": "Phòng Cấp Cứu · 03:00 Sáng",
                "theme": "universal_diorama",
                "worldOffset": [0.0, 0.0, 0.0],
                "lightingMood": "neon_sci_fi",
                "skyStyle": "interior_enclosed",
                "ambienceBed": "lab_hum",
                "accentHex": "#39FF9C",
                "universalStage": {
                    "shell": "indoor_room",
                    "floorColor": "#283947",
                    "wallColor": "#182838",
                    "accentColor": "#39FF9C",
                    "weather": "dust",
                },
                "dioramaLayers": [
                    {"depthBand": "far_backdrop", "z": -9.5, "yOffset": 2.4, "scale": 1.35, "svg": far_svg},
                    {"depthBand": "mid_architecture", "z": -5.2, "yOffset": 2.1, "scale": 1.08, "svg": mid_svg},
                    {"depthBand": "set_props", "z": -2.4, "yOffset": 1.45, "scale": 0.92, "svg": props_svg},
                    {"depthBand": "foreground_frame", "z": 1.7, "yOffset": 2.1, "scale": 1.15, "svg": fg_svg},
                ],
                "props": [
                    {
                        "id": "prop_er_ecg",
                        "kind": "custom_svg_prop",
                        "label": "MÁY ĐO NHỊP TIM",
                        "localPos": [1.55, 1.45, -1.6],
                        "rotationY": -0.22,
                        "scale": 1.05,
                        "customSvg": make_custom_prop_svg("ecg_monitor", "NHỊP TIM · 142 BPM"),
                    },
                    {
                        "id": "prop_er_counter",
                        "kind": "flip_counter_board",
                        "label": "CA CẤP CỨU 3H",
                        "localPos": [-1.55, 2.05, -2.1],
                        "rotationY": 0.18,
                        "scale": 0.85,
                        "initialValue": "003",
                        "targetValue": "019",
                    },
                ],
            },
            {
                "id": "zone_er_corridor",
                "name": "Hành Lang Hồi Sức Đêm Khuya",
                "theme": "universal_diorama",
                "worldOffset": [48.0, 0.0, 0.0],
                "lightingMood": "moonlit_cold",
                "skyStyle": "interior_enclosed",
                "ambienceBed": "eerie_house_drone",
                "accentHex": "#68D8FF",
                "universalStage": {
                    "shell": "indoor_room",
                    "floorColor": "#233240",
                    "wallColor": "#14202E",
                    "accentColor": "#5CE1FF",
                    "weather": "none",
                },
                "dioramaLayers": [
                    {"depthBand": "far_backdrop", "z": -9.5, "yOffset": 2.4, "scale": 1.35, "svg": far_svg},
                    {"depthBand": "mid_architecture", "z": -5.2, "yOffset": 2.1, "scale": 1.08, "svg": mid_svg},
                    {"depthBand": "foreground_frame", "z": 1.7, "yOffset": 2.1, "scale": 1.15, "svg": fg_svg},
                ],
                "props": [
                    {
                        "id": "prop_er_clock",
                        "kind": "grandfather_clock",
                        "label": "ĐỒNG HỒ 3 GIỜ SÁNG",
                        "localPos": [1.8, 0.0, -2.2],
                        "rotationY": -0.25,
                        "scale": 0.9,
                    },
                ],
            },
        ]

    if arch == "egypt_pyramid":
        far_svg = (
            '<svg viewBox="0 0 1024 1024" xmlns="http://www.w3.org/2000/svg">'
            '<polygon points="512,180 960,820 64,820" fill="#D49A4A" stroke="#1A1614" stroke-width="14"/>'
            '<polygon points="512,180 960,820 512,820" fill="#B07732" stroke="#1A1614" stroke-width="10"/>'
            '<polygon points="180,380 420,820 -40,820" fill="#C48A3E" stroke="#1A1614" stroke-width="12"/>'
            '<circle cx="790" cy="210" r="78" fill="#FFE08C" stroke="#1A1614" stroke-width="10"/>'
            '</svg>'
        )
        mid_svg = (
            '<svg viewBox="0 0 1024 768" xmlns="http://www.w3.org/2000/svg">'
            '<rect x="70" y="420" width="260" height="190" rx="8" fill="#C99A5B" stroke="#1A1614" stroke-width="12"/>'
            '<rect x="680" y="380" width="270" height="230" rx="8" fill="#B8874A" stroke="#1A1614" stroke-width="12"/>'
            '<line x1="70" y1="515" x2="330" y2="515" stroke="#1A1614" stroke-width="8"/>'
            '<line x1="680" y1="495" x2="950" y2="495" stroke="#1A1614" stroke-width="8"/>'
            '</svg>'
        )
        props_svg = (
            '<svg viewBox="0 0 1024 512" xmlns="http://www.w3.org/2000/svg">'
            '<path d="M120 420 L420 420 L450 380 L150 380 Z" fill="#8C5932" stroke="#1A1614" stroke-width="10"/>'
            '<rect x="180" y="250" width="210" height="140" rx="6" fill="#D8AD6C" stroke="#1A1614" stroke-width="10"/>'
            '</svg>'
        )
        fg_svg = (
            '<svg viewBox="0 0 1024 1024" xmlns="http://www.w3.org/2000/svg">'
            '<polygon points="0,120 110,160 130,1024 0,1024" fill="#6E4A2C" stroke="#1A1614" stroke-width="14"/>'
            '<polygon points="1024,180 914,220 894,1024 1024,1024" fill="#6E4A2C" stroke="#1A1614" stroke-width="14"/>'
            '</svg>'
        )
        return [
            {
                "id": "zone_egypt_desert",
                "name": "Công Trường Kim Tự Tháp Ai Cập",
                "theme": "universal_diorama",
                "worldOffset": [0.0, 0.0, 0.0],
                "lightingMood": "golden_daylight",
                "skyStyle": "sunset_warm",
                "ambienceBed": "wind_canyon",
                "accentHex": "#FFD08A",
                "universalStage": {
                    "shell": "open_nature",
                    "floorColor": "#C89552",
                    "wallColor": "#A8743A",
                    "accentColor": "#FFD08A",
                    "weather": "dust",
                },
                "dioramaLayers": [
                    {"depthBand": "far_backdrop", "z": -10.0, "yOffset": 2.6, "scale": 1.45, "svg": far_svg},
                    {"depthBand": "mid_architecture", "z": -5.5, "yOffset": 1.6, "scale": 1.05, "svg": mid_svg},
                    {"depthBand": "set_props", "z": -2.5, "yOffset": 1.1, "scale": 0.9, "svg": props_svg},
                    {"depthBand": "foreground_frame", "z": 1.6, "yOffset": 2.0, "scale": 1.1, "svg": fg_svg},
                ],
                "props": [
                    {
                        "id": "prop_egypt_blocks",
                        "kind": "flip_counter_board",
                        "label": "KHỐI ĐÁ (TRIỆU)",
                        "localPos": [1.75, 2.0, -2.3],
                        "rotationY": -0.22,
                        "scale": 0.9,
                        "initialValue": "0.1",
                        "targetValue": "2.3",
                    },
                    {
                        "id": "prop_egypt_plan",
                        "kind": "custom_svg_prop",
                        "label": "BẢN VẼ CỔ",
                        "localPos": [-1.5, 1.35, -1.7],
                        "rotationY": 0.2,
                        "scale": 0.95,
                        "customSvg": make_custom_prop_svg("ancient_papyrus", "KIM TỰ THÁP GIZA"),
                    },
                ],
            }
        ]

    # Generalized Procedural Universal 2.5D Diorama for ANY arbitrary novel setting!
    is_outdoor = any(w in low for w in ("đường", "phố", "chợ", "biển", "núi", "rừng", "ngoài trời", "sân", "vườn", "công viên"))
    is_water = any(w in low for w in ("tàu ngầm", "đáy biển", "thuyền", "sông", "hồ", "bến"))
    shell = "water_vessel" if is_water else ("street_exterior" if is_outdoor else "indoor_room")
    is_night = any(w in low for w in ("đêm", "khuya", "3 giờ", "nửa đêm", "tối", "bí ẩn"))
    accent = "#5CE1FF" if is_night else "#FFB854"
    wall_col = "#1E2A3D" if is_night else "#3B4A5E"
    floor_col = "#2A3242" if is_night else "#4D4642"

    far_svg = (
        '<svg viewBox="0 0 1024 1024" xmlns="http://www.w3.org/2000/svg">'
        f'<rect x="48" y="140" width="928" height="640" rx="20" fill="{wall_col}" stroke="#1A1614" stroke-width="14"/>'
        f'<rect x="212" y="76" width="600" height="78" rx="14" fill="#2A2038" stroke="#1A1614" stroke-width="10"/>'
        f'<text x="512" y="128" text-anchor="middle" fill="{accent}" font-family="Arial,sans-serif" font-weight="900" font-size="30">{sign_title}</text>'
        '<rect x="120" y="230" width="240" height="320" rx="12" fill="#2C4966" stroke="#1A1614" stroke-width="10"/>'
        '<rect x="664" y="230" width="240" height="320" rx="12" fill="#2C4966" stroke="#1A1614" stroke-width="10"/>'
        '</svg>'
    )
    mid_svg = (
        '<svg viewBox="0 0 1024 768" xmlns="http://www.w3.org/2000/svg">'
        '<rect x="64" y="180" width="250" height="520" rx="14" fill="#46556B" stroke="#1A1614" stroke-width="12"/>'
        '<rect x="710" y="180" width="250" height="520" rx="14" fill="#46556B" stroke="#1A1614" stroke-width="12"/>'
        '<rect x="360" y="390" width="304" height="310" rx="12" fill="#5D483A" stroke="#1A1614" stroke-width="12"/>'
        '</svg>'
    )
    fg_svg = (
        '<svg viewBox="0 0 1024 1024" xmlns="http://www.w3.org/2000/svg">'
        '<rect x="0" y="0" width="108" height="1024" fill="#1B2230" stroke="#1A1614" stroke-width="14"/>'
        '<rect x="916" y="0" width="108" height="1024" fill="#1B2230" stroke="#1A1614" stroke-width="14"/>'
        '</svg>'
    )
    return [
        {
            "id": "zone_diorama_main",
            "name": (setting_hint or title or "Bối Cảnh 2.5D Tùy Biến")[:64],
            "theme": "universal_diorama",
            "worldOffset": [0.0, 0.0, 0.0],
            "lightingMood": "moonlit_cold" if is_night else "warm_interior",
            "skyStyle": "night_stars" if is_night else "interior_enclosed",
            "ambienceBed": "eerie_house_drone" if is_night else "warm_hearth",
            "accentHex": accent,
            "universalStage": {
                "shell": shell,
                "floorColor": floor_col,
                "wallColor": wall_col,
                "accentColor": accent,
                "weather": "dust",
            },
            "dioramaLayers": [
                {"depthBand": "far_backdrop", "z": -9.8, "yOffset": 2.4, "scale": 1.35, "svg": far_svg},
                {"depthBand": "mid_architecture", "z": -5.4, "yOffset": 1.9, "scale": 1.05, "svg": mid_svg},
                {"depthBand": "foreground_frame", "z": 1.6, "yOffset": 2.0, "scale": 1.12, "svg": fg_svg},
            ],
            "props": [
                {
                    "id": "prop_custom_card",
                    "kind": "custom_svg_prop",
                    "label": sign_title,
                    "localPos": [1.55, 1.4, -1.7],
                    "rotationY": -0.22,
                    "scale": 1.0,
                    "customSvg": make_custom_prop_svg("generic", sign_title),
                },
            ],
        }
    ]
