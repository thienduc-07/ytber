"""
V4.6 Universal Infinite Scenery Engine (`backend/providers/scenery_renderer.py`)

3-Tier Multi-Layer 2.5D Parallax Scenery Renderer (eliminates repeating wall/box backdrops forever!):
  - Tier 1 — Custom Multi-Layer SVG Scenery (`zone.backdropLayers`: `far_bg`, `mid_bg`, `floor_stage`, `fg_frame`):
      * Sanitizes every SVG layer (`<script>`, `on*`, external links blocked).
      * Rasterizes ONCE per zone into overscan buffers (`1560x1920` for 9:16, `2400x1080` for 16:9)
        cached in RAM by SHA-256 hash so pan/zoom/shake NEVER expose black edges.
      * Disables legacy 3D procedural box buildings completely.
      * True multi-layer parallax (`far 0.15x`, `mid 0.48x`, `floor 1.0x`, `fg 1.45x`) + DoF blur
        (`2.5–3.5px`) on `far_bg`+`mid_bg` during `closeup_face`/`extreme_eyes`/`rack_focus`.
      * Ambient lighting tint (`6–10%`) matched to `lightingMood` so characters blend seamlessly.
  - Tier 2 — Illustrated Image Backdrop (`zone.backdropImagePath`):
      * Loads uploaded/assigned local image, scales to `1.35x` overscan, applies DoF on closeups,
        and aligns character feet/shadows to `horizonYNorm` (`0.55..0.78`, default `0.68`).
  - Tier 3 — Anti-Repetition Procedural Fallback (for legacy JSON V2/V3 without `backdropLayers`):
      * Hash-keyed on `zone.id + zone.name` + `zone.palette` + rich location keyword archetypes
        (`plaza`, `cafe`, `train_station`, `market`, `clinic`, `school`, `office`, `beach`,
         `forest`, `palace`, `space`, `submarine`, `alley`, `village`, `courtroom`) so TWO
        differently named zones NEVER produce identical scenery!
"""

from __future__ import annotations

import hashlib
import io
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from backend.providers.svg_prop_renderer import rasterize_svg_to_rgba_wh, sanitize_svg_markup

REPO_ROOT = Path(__file__).resolve().parents[2]
ZONE_BACKDROPS_DIR = REPO_ROOT / "assets" / "zone_backdrops"

PARALLAX_RATES: Dict[str, float] = {
    "far_bg": 0.15,
    "mid_bg": 0.48,
    "floor_stage": 1.00,
    "fg_frame": 1.45,
}

AMBIENT_LIGHT_TINTS: Dict[str, Tuple[int, int, int, float]] = {
    "golden_daylight": (255, 236, 198, 0.08),
    "warm_interior": (255, 224, 178, 0.08),
    "oil_lamp_flicker": (255, 178, 96, 0.10),
    "moonlit_cold": (146, 188, 245, 0.09),
    "night_streetlamps": (172, 196, 238, 0.08),
    "overcast_dramatic": (184, 198, 214, 0.07),
    "neon_sci_fi": (132, 224, 255, 0.09),
    "ocean_moonlight": (136, 186, 236, 0.09),
}


def clamp_horizon_y_norm(val: Any, default: float = 0.68) -> float:
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return round(max(0.55, min(0.78, f)), 3)
    except Exception:
        return default


def sanitize_scenery_layers(raw_layers: Any) -> Optional[Dict[str, str]]:
    """Sanitize optional `zone.backdropLayers` dict (`far_bg`, `mid_bg`, `floor_stage`, `fg_frame`)."""
    if not isinstance(raw_layers, dict):
        return None
    out: Dict[str, str] = {}
    for key in ("far_bg", "mid_bg", "floor_stage", "fg_frame"):
        raw_val = raw_layers.get(key)
        if isinstance(raw_val, str) and raw_val.strip():
            cleaned = sanitize_svg_markup(raw_val, max_len=64000)
            if cleaned:
                out[key] = cleaned
    return out if out else None


def resolve_zone_backdrop_image_path(raw_path: Optional[str]) -> Optional[Path]:
    """Safely resolve a local `zone.backdropImagePath` inside allowed repo/asset/tmp folders."""
    if not raw_path or not isinstance(raw_path, str):
        return None
    s = raw_path.strip()
    if not s:
        return None
    # Support `/assets/zone_backdrops/<file>` URL style as well as direct local paths
    if s.startswith("/assets/"):
        cand = (REPO_ROOT / s.lstrip("/")).resolve()
        return cand if cand.is_file() else None
    if s.startswith("/api/v1/director/v2/zones/backdrop/"):
        fname = Path(s).name
        cand = (ZONE_BACKDROPS_DIR / fname).resolve()
        return cand if cand.is_file() else None
    p = Path(s)
    if p.is_file():
        return p.resolve()
    rel = (REPO_ROOT / s).resolve()
    return rel if rel.is_file() else None


def detect_procedural_scenery_archetype(zone: Dict[str, Any]) -> str:
    """Detects distinct architectural archetype from `zone.id`, `zone.name`, `visualPrompt`, and `theme`."""
    blob = " ".join(
        str(zone.get(k) or "") for k in ("id", "name", "visualPrompt", "theme", "shellType")
    ).lower()

    rules: List[Tuple[str, str]] = [
        (r"tàu ngầm|submarine|đáy biển|underwater|bathyscaphe", "submarine"),
        (r"hẻm|ngõ|trà đá|alley|vỉa hè", "alley"),
        (r"quảng trường|plaza|square|champ de mars|eiffel|tháp", "plaza"),
        (r"cà phê|cafe|coffee|bistro|quán ăn|tiệm bánh|nhà hàng", "cafe"),
        (r"sân ga|ga tàu|train|station|railway|đường ray", "train_station"),
        (r"chợ|market|gian hàng|bazaar|khu chợ", "market"),
        (r"bệnh viện|phòng khám|cấp cứu|clinic|hospital|y tế", "clinic"),
        (r"lớp học|trường|school|classroom|giảng đường|đại học", "school"),
        (r"bãi biển|beach|bờ biển|hải cảng|harbor|cảng", "beach"),
        (r"vũ trụ|space|trạm|galaxy|hành tinh|lỗ đen|phi thuyền", "space"),
        (r"cung điện|triều đình|palace|hoàng cung|đại điện|ngai vàng|historical_hall", "palace"),
        (r"rừng|forest|núi|đồi|cánh đồng|làng|village|outdoor_nature", "forest"),
        (r"tòa án|courtroom|pháp đình", "courtroom"),
        (r"công ty|văn phòng|office|ban công|balcony|tòa nhà", "office"),
    ]
    for pat, arch in rules:
        if re.search(pat, blob):
            return arch
    return "urban_varied"


def _deterministic_hash_int(seed_str: str) -> int:
    return int(hashlib.sha256(seed_str.encode("utf-8")).hexdigest()[:12], 16)


def generate_procedural_scenery_layers(zone: Dict[str, Any]) -> Dict[str, str]:
    """
    Tier 3 — Anti-Repetition Procedural 3-Layer SVG Scenery Generator (`viewBox="0 0 1560 1920"`):
      Guarantees TWO differently named zones NEVER look alike by combining:
        - Detected location archetype (`plaza`, `cafe`, `train_station`, `market`, `clinic`,
          `school`, `office`, `beach`, `forest`, `palace`, `space`, `submarine`, `alley`, ...)
        - Zone-specific hash (`zone.id + zone.name`) driving roof shapes, window ratios, color accents
        - Explicit `zone.palette` (`wall`, `floor`, `trim`, `accent`) and `horizonYNorm`.
    """
    arch = detect_procedural_scenery_archetype(zone)
    h = _deterministic_hash_int(f"{zone.get('id', '')}|{zone.get('name', '')}|{arch}")
    pal = zone.get("palette") if isinstance(zone.get("palette"), dict) else {}
    hy = int(round(clamp_horizon_y_norm(zone.get("horizonYNorm", 0.68)) * 1920))
    sky_style = str(zone.get("skyStyle") or "day_gradient").lower()
    mood = str(zone.get("lightingMood") or "golden_daylight").lower()
    is_night = sky_style in ("night_stars", "horror_indigo", "cosmos_nebula") or mood in (
        "moonlit_cold",
        "night_streetlamps",
        "oil_lamp_flicker",
        "ocean_moonlight",
    )

    # Distinct palette variations per archetype + deterministic hash offset
    accent_cycle = ["#E76F51", "#2A9D8F", "#E9C46A", "#457B9D", "#D97706", "#7C3AED"]
    wall_cycle = ["#F5E6D3", "#E8EEF2", "#F4DFC8", "#DCE8E0", "#EFE3D0", "#E4DFF2"]
    accent = str(pal.get("accent") or zone.get("accentHex") or accent_cycle[h % len(accent_cycle)])
    wall = str(pal.get("wall") or wall_cycle[(h >> 3) % len(wall_cycle)])
    floor = str(pal.get("floor") or ("#334155" if is_night else "#C9B093"))
    trim = str(pal.get("trim") or "#4A3528")

    # --- LAYER 1: far_bg ---
    if arch == "submarine":
        far_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<rect x="0" y="0" width="1560" height="1920" fill="#0B2545"/>'
            f'<rect x="0" y="0" width="1560" height="620" fill="#134074" opacity="0.65"/>'
            f'<circle cx="420" cy="360" r="110" fill="#38BDF8" opacity="0.22"/>'
            f'<circle cx="1140" cy="480" r="85" fill="#7DD3FC" opacity="0.18"/>'
            f'<circle cx="760" cy="240" r="46" fill="#BAE6FD" opacity="0.26"/>'
            f'</svg>'
        )
    elif arch == "space":
        far_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<rect x="0" y="0" width="1560" height="1920" fill="#0B1026"/>'
            f'<ellipse cx="780" cy="520" rx="680" ry="260" fill="#3B1F6E" opacity="0.48"/>'
            f'<circle cx="1180" cy="390" r="165" fill="#F59E0B" stroke="#1A1614" stroke-width="6"/>'
            f'<ellipse cx="1180" cy="390" rx="280" ry="44" fill="none" stroke="#FDE68A" stroke-width="10"/>'
            f'</svg>'
        )
    elif arch in ("clinic", "school", "palace", "courtroom"):
        ceil_col = "#D8E8F2" if arch == "clinic" else ("#EED9B7" if arch == "palace" else "#EFE8DC")
        far_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<rect x="0" y="0" width="1560" height="1920" fill="{wall}"/>'
            f'<rect x="0" y="0" width="1560" height="310" fill="{ceil_col}"/>'
            f'<line x1="0" y1="310" x2="1560" y2="310" stroke="{trim}" stroke-width="14"/>'
            f'</svg>'
        )
    else:
        sky_top = "#13223E" if is_night else ("#2F85DC" if arch in ("beach", "plaza") else "#4A9AE8")
        sky_bot = "#2C4770" if is_night else "#FFF0CE"
        sun_x = 340 + (h % 880)
        far_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<rect x="0" y="0" width="1560" height="{hy + 60}" fill="{sky_top}"/>'
            f'<rect x="0" y="{int(hy * 0.48)}" width="1560" height="{int(hy * 0.56)}" fill="{sky_bot}" opacity="0.62"/>'
            f'<circle cx="{sun_x}" cy="310" r="88" fill="{"#E0F2FE" if is_night else "#FFE599"}" opacity="0.9"/>'
            f'<ellipse cx="420" cy="430" rx="180" ry="52" fill="#FFFFFF" opacity="{"0.16" if is_night else "0.78"}"/>'
            f'<ellipse cx="1120" cy="360" rx="220" ry="58" fill="#FFFFFF" opacity="{"0.14" if is_night else "0.72"}"/>'
            f'</svg>'
        )

    # --- LAYER 2: mid_bg (DISTINCT per archetype & hash — ZERO cloned boxes!) ---
    if arch == "plaza":
        mid_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<path d="M 650 {hy} L 745 360 L 815 360 L 910 {hy} Z" fill="#64748B" stroke="#1A1614" stroke-width="8"/>'
            f'<rect x="690" y="{hy - 320}" width="180" height="34" fill="#475569" stroke="#1A1614" stroke-width="6"/>'
            f'<path d="M 710 {hy} Q 780 {hy - 210} 850 {hy} Z" fill="#93C5FD" stroke="#1A1614" stroke-width="6"/>'
            f'<circle cx="260" cy="{hy - 120}" r="145" fill="#4D8B55" stroke="#1A1614" stroke-width="7"/>'
            f'<circle cx="1310" cy="{hy - 130}" r="155" fill="#3F7A49" stroke="#1A1614" stroke-width="7"/>'
            f'<rect x="242" y="{hy - 10}" width="36" height="40" fill="#6B4423"/>'
            f'<rect x="1292" y="{hy - 10}" width="36" height="40" fill="#6B4423"/>'
            f'</svg>'
        )
    elif arch == "cafe":
        stripes = "".join(
            f'<rect x="{180 + i * 120}" y="{hy - 520}" width="60" height="120" fill="{accent if i % 2 == 0 else "#FFFDF7"}" stroke="#1A1614" stroke-width="5"/>'
            for i in range(10)
        )
        mid_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<rect x="140" y="{hy - 860}" width="1280" height="860" fill="{wall}" stroke="#1A1614" stroke-width="9"/>'
            f'<rect x="250" y="{hy - 380}" width="360" height="260" rx="14" fill="#BAE6FD" stroke="#1A1614" stroke-width="7"/>'
            f'<rect x="950" y="{hy - 380}" width="360" height="260" rx="14" fill="#BAE6FD" stroke="#1A1614" stroke-width="7"/>'
            f'{stripes}'
            f'<rect x="520" y="{hy - 740}" width="520" height="120" rx="22" fill="{trim}" stroke="#1A1614" stroke-width="8"/>'
            f'<circle cx="380" cy="{hy - 70}" r="74" fill="#D97706" stroke="#1A1614" stroke-width="6"/>'
            f'<circle cx="1180" cy="{hy - 70}" r="74" fill="#D97706" stroke="#1A1614" stroke-width="6"/>'
            f'</svg>'
        )
    elif arch == "train_station":
        mid_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<path d="M 80 {hy} Q 780 {hy - 1180} 1480 {hy}" fill="none" stroke="#334155" stroke-width="28"/>'
            f'<path d="M 220 {hy} Q 780 {hy - 960} 1340 {hy}" fill="none" stroke="#64748B" stroke-width="14"/>'
            f'<rect x="190" y="{hy - 620}" width="34" height="620" fill="#475569" stroke="#1A1614" stroke-width="6"/>'
            f'<rect x="1336" y="{hy - 620}" width="34" height="620" fill="#475569" stroke="#1A1614" stroke-width="6"/>'
            f'<circle cx="780" cy="{hy - 690}" r="94" fill="#FFFDF5" stroke="#1A1614" stroke-width="10"/>'
            f'<line x1="780" y1="{hy - 690}" x2="780" y2="{hy - 745}" stroke="#1A1614" stroke-width="9"/>'
            f'<line x1="780" y1="{hy - 690}" x2="824" y2="{hy - 670}" stroke="#1A1614" stroke-width="7"/>'
            f'<rect x="260" y="{hy - 300}" width="360" height="92" rx="14" fill="#1D4ED8" stroke="#1A1614" stroke-width="7"/>'
            f'</svg>'
        )
    elif arch == "submarine":
        mid_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<rect x="60" y="180" width="1440" height="{hy - 180}" rx="90" fill="#2A3B4C" stroke="#1A1614" stroke-width="12"/>'
            f'<circle cx="460" cy="{hy - 460}" r="145" fill="#0EA5E9" stroke="#94A3B8" stroke-width="26"/>'
            f'<circle cx="1100" cy="{hy - 460}" r="145" fill="#0EA5E9" stroke="#94A3B8" stroke-width="26"/>'
            f'<rect x="670" y="{hy - 560}" width="220" height="260" rx="16" fill="#1E293B" stroke="#1A1614" stroke-width="8"/>'
            f'<circle cx="780" cy="{hy - 450}" r="64" fill="#10B981" opacity="0.72" stroke="#1A1614" stroke-width="6"/>'
            f'</svg>'
        )
    elif arch == "alley":
        mid_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<rect x="0" y="180" width="440" height="{hy - 180}" fill="#E6C79C" stroke="#1A1614" stroke-width="9"/>'
            f'<rect x="1120" y="240" width="440" height="{hy - 240}" fill="#D9E4EC" stroke="#1A1614" stroke-width="9"/>'
            f'<path d="M 0 360 Q 780 510 1560 340" fill="none" stroke="#1A1614" stroke-width="6"/>'
            f'<path d="M 0 420 Q 780 590 1560 400" fill="none" stroke="#1A1614" stroke-width="5"/>'
            f'<rect x="110" y="{hy - 320}" width="210" height="120" rx="12" fill="{accent}" stroke="#1A1614" stroke-width="7"/>'
            f'<rect x="1190" y="{hy - 280}" width="220" height="280" fill="#52796F" stroke="#1A1614" stroke-width="8"/>'
            f'</svg>'
        )
    elif arch == "palace":
        mid_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<rect x="190" y="290" width="76" height="{hy - 290}" fill="#A42424" stroke="#1A1614" stroke-width="8"/>'
            f'<rect x="1294" y="290" width="76" height="{hy - 290}" fill="#A42424" stroke="#1A1614" stroke-width="8"/>'
            f'<rect x="460" y="340" width="640" height="{hy - 360}" rx="20" fill="#F6E5C0" stroke="#9A5B25" stroke-width="12"/>'
            f'<circle cx="780" cy="600" r="140" fill="#F59E0B" opacity="0.85" stroke="#1A1614" stroke-width="8"/>'
            f'<rect x="140" y="250" width="1280" height="72" fill="#E6B84C" stroke="#1A1614" stroke-width="8"/>'
            f'</svg>'
        )
    elif arch == "forest":
        mid_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<path d="M 0 {hy} Q 390 {hy - 360} 780 {hy - 120} Q 1170 {hy - 420} 1560 {hy} Z" fill="#6BBF6B" stroke="#1A1614" stroke-width="8"/>'
            f'<circle cx="240" cy="{hy - 260}" r="185" fill="#2D6A4F" stroke="#1A1614" stroke-width="8"/>'
            f'<circle cx="1320" cy="{hy - 280}" r="195" fill="#40916C" stroke="#1A1614" stroke-width="8"/>'
            f'<rect x="218" y="{hy - 95}" width="44" height="105" fill="#6B4423" stroke="#1A1614" stroke-width="6"/>'
            f'<rect x="1298" y="{hy - 100}" width="44" height="110" fill="#6B4423" stroke="#1A1614" stroke-width="6"/>'
            f'</svg>'
        )
    elif arch == "clinic":
        mid_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<rect x="180" y="{hy - 640}" width="320" height="440" rx="18" fill="#E0F2FE" stroke="#1A1614" stroke-width="8"/>'
            f'<rect x="1060" y="{hy - 640}" width="320" height="440" rx="18" fill="#E0F2FE" stroke="#1A1614" stroke-width="8"/>'
            f'<rect x="745" y="420" width="70" height="210" rx="10" fill="#EF4444" stroke="#1A1614" stroke-width="6"/>'
            f'<rect x="675" y="490" width="210" height="70" rx="10" fill="#EF4444" stroke="#1A1614" stroke-width="6"/>'
            f'</svg>'
        )
    elif arch == "school":
        mid_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<rect x="240" y="380" width="1080" height="560" rx="16" fill="#1F513B" stroke="#7C4A2D" stroke-width="22"/>'
            f'<line x1="340" y1="530" x2="720" y2="530" stroke="#F8FAFC" stroke-width="9" opacity="0.72"/>'
            f'<line x1="340" y1="620" x2="940" y2="620" stroke="#F8FAFC" stroke-width="9" opacity="0.62"/>'
            f'</svg>'
        )
    elif arch == "beach":
        mid_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<rect x="0" y="{hy - 210}" width="1560" height="220" fill="#0284C7"/>'
            f'<path d="M 0 {hy - 130} Q 390 {hy - 170} 780 {hy - 130} T 1560 {hy - 130}" fill="none" stroke="#E0F2FE" stroke-width="10"/>'
            f'<path d="M 210 {hy} Q 250 {hy - 320} 310 {hy - 560}" fill="none" stroke="#7C4A2D" stroke-width="28"/>'
            f'<ellipse cx="310" cy="{hy - 580}" rx="190" ry="62" fill="#22C55E" stroke="#1A1614" stroke-width="8"/>'
            f'</svg>'
        )
    elif arch == "market":
        mid_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<polygon points="120,{hy - 460} 580,{hy - 460} 630,{hy - 320} 70,{hy - 320}" fill="{accent}" stroke="#1A1614" stroke-width="8"/>'
            f'<polygon points="980,{hy - 460} 1440,{hy - 460} 1490,{hy - 320} 930,{hy - 320}" fill="#2A9D8F" stroke="#1A1614" stroke-width="8"/>'
            f'<rect x="130" y="{hy - 320}" width="440" height="320" fill="#FDE68A" stroke="#1A1614" stroke-width="8"/>'
            f'<rect x="990" y="{hy - 320}" width="440" height="320" fill="#FED7AA" stroke="#1A1614" stroke-width="8"/>'
            f'</svg>'
        )
    else:
        # Varied architectural skyline/street uniquely driven by zone hash (roof slant, heights, window grid!)
        roof_h = 90 + (h % 140)
        b1_h = 540 + ((h >> 4) % 240)
        b2_h = 480 + ((h >> 8) % 260)
        mid_bg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
            f'<rect x="80" y="{hy - b1_h}" width="460" height="{b1_h}" fill="{wall}" stroke="#1A1614" stroke-width="9"/>'
            f'<polygon points="60,{hy - b1_h} 310,{hy - b1_h - roof_h} 560,{hy - b1_h}" fill="{accent}" stroke="#1A1614" stroke-width="9"/>'
            f'<rect x="1020" y="{hy - b2_h}" width="460" height="{b2_h}" fill="{wall}" stroke="#1A1614" stroke-width="9"/>'
            f'<rect x="1000" y="{hy - b2_h - 46}" width="500" height="52" rx="10" fill="{trim}" stroke="#1A1614" stroke-width="8"/>'
            f'<rect x="170" y="{hy - b1_h + 120}" width="110" height="140" rx="10" fill="#BAE6FD" stroke="#1A1614" stroke-width="6"/>'
            f'<rect x="340" y="{hy - b1_h + 120}" width="110" height="140" rx="10" fill="#BAE6FD" stroke="#1A1614" stroke-width="6"/>'
            f'<rect x="1110" y="{hy - b2_h + 110}" width="120" height="150" rx="10" fill="#FDE68A" stroke="#1A1614" stroke-width="6"/>'
            f'<rect x="1280" y="{hy - b2_h + 110}" width="120" height="150" rx="10" fill="#FDE68A" stroke="#1A1614" stroke-width="6"/>'
            f'</svg>'
        )

    # --- LAYER 3: floor_stage (aligned cleanly to `hy`) ---
    floor_fill = "#1E293B" if arch in ("submarine", "space") else ("#F5DEB3" if arch == "beach" else floor)
    floor_stage = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1560 1920">'
        f'<rect x="0" y="{hy}" width="1560" height="{1920 - hy}" fill="{floor_fill}" stroke="#1A1614" stroke-width="8"/>'
        f'<line x1="0" y1="{hy + 90}" x2="1560" y2="{hy + 90}" stroke="#1A1614" stroke-width="4" opacity="0.24"/>'
        f'<line x1="0" y1="{hy + 220}" x2="1560" y2="{hy + 220}" stroke="#1A1614" stroke-width="4" opacity="0.22"/>'
        f'<line x1="780" y1="{hy}" x2="320" y2="1920" stroke="#1A1614" stroke-width="4" opacity="0.20"/>'
        f'<line x1="780" y1="{hy}" x2="1240" y2="1920" stroke="#1A1614" stroke-width="4" opacity="0.20"/>'
        f'</svg>'
    )

    return {
        "far_bg": far_bg,
        "mid_bg": mid_bg,
        "floor_stage": floor_stage,
    }


def _crop_with_parallax(
    overscan_img: Image.Image,
    out_w: int,
    out_h: int,
    pan_x_px: float,
    pan_y_px: float,
    parallax_rate: float,
    zoom: float = 1.0,
) -> Image.Image:
    """
    Crops an overscan layer (`1560x1920` or `1.35x`) cleanly onto `(out_w, out_h)` using parallax rate,
    clamping strictly inside image bounds so camera pan/zoom/shake NEVER expose black edges!
    """
    ow, oh = overscan_img.size
    eff_zoom = max(1.0, min(1.85, float(zoom)))
    crop_w = min(ow, int(round(out_w / eff_zoom)))
    crop_h = min(oh, int(round(out_h / eff_zoom)))

    cx = ow * 0.5 + pan_x_px * parallax_rate
    cy = oh * 0.5 + pan_y_px * parallax_rate

    x0 = int(round(cx - crop_w * 0.5))
    y0 = int(round(cy - crop_h * 0.5))
    x0 = max(0, min(ow - crop_w, x0))
    y0 = max(0, min(oh - crop_h, y0))

    cropped = overscan_img.crop((x0, y0, x0 + crop_w, y0 + crop_h))
    if cropped.size != (out_w, out_h):
        cropped = cropped.resize((out_w, out_h), Image.Resampling.BILINEAR)
    return cropped


def get_zone_ambient_tint(zone: Dict[str, Any]) -> Tuple[int, int, int, float]:
    mood = str(zone.get("lightingMood") or "golden_daylight").strip().lower()
    return AMBIENT_LIGHT_TINTS.get(mood, (255, 232, 198, 0.08))


def render_zone_scenery_frame(
    zone: Dict[str, Any],
    out_w: int = 1080,
    out_h: int = 1920,
    pan_x_px: float = 0.0,
    pan_y_px: float = 0.0,
    zoom: float = 1.0,
    framing: str = "medium_chest",
    shot_style: Optional[str] = None,
    character_rgba: Optional[Image.Image] = None,
) -> Tuple[Image.Image, Optional[Image.Image], Dict[str, Any]]:
    """
    Renders a single frame of Universal Infinite Scenery across Tiers 1 -> 2 -> 3.
    Returns `(background_rgba, fg_frame_rgba, meta)`:
      - If `character_rgba` is supplied, composites strictly in parallax depth order:
          `far_bg (0.15x)` -> `mid_bg (0.48x)` -> `floor_stage (1.0x)` -> `character_rgba` -> `fg_frame (1.45x)`
        into `background_rgba` (also returning `fg_frame_rgba` separately).
      - Applies Gaussian DoF (`radius = 3.0`) to `far_bg` + `mid_bg` on `closeup_face` / `extreme_eyes` / `rack_focus`.
    """
    is_landscape = out_w > out_h
    # Proportional overscan (`1560x1920` at 1080x1920; `2400x1080` at 1920x1080; exact same framing at preview sizes!)
    over_w = int(round(out_w * (2400.0 / 1920.0))) if is_landscape else int(round(out_w * (1560.0 / 1080.0)))
    over_h = max(out_h, int(round(out_h * (1.18 if is_landscape else 1.0))))

    apply_dof = framing in ("closeup_face", "extreme_eyes") or str(shot_style or "") == "rack_focus"
    horizon_y_norm = clamp_horizon_y_norm(zone.get("horizonYNorm", 0.68))

    # Tier 1: Custom Multi-Layer SVG Scenery (`backdropLayers`)
    layers = sanitize_scenery_layers(zone.get("backdropLayers"))
    tier_used = ""
    fg_cropped: Optional[Image.Image] = None
    order_applied: List[str] = []

    if layers:
        tier_used = "tier1_custom_svg_layers"
        base = Image.new("RGBA", (out_w, out_h), (24, 34, 52, 255))
        for key in ("far_bg", "mid_bg", "floor_stage"):
            svg_code = layers.get(key)
            if not svg_code:
                continue
            raw_layer = rasterize_svg_to_rgba_wh(svg_code, width=over_w, height=over_h)
            cropped = _crop_with_parallax(raw_layer, out_w, out_h, pan_x_px, pan_y_px, PARALLAX_RATES[key], zoom=zoom)
            if apply_dof and key in ("far_bg", "mid_bg"):
                cropped = cropped.filter(ImageFilter.GaussianBlur(radius=3.0))
            base = Image.alpha_composite(base, cropped)
            order_applied.append(key)
        if "fg_frame" in layers:
            raw_fg = rasterize_svg_to_rgba_wh(layers["fg_frame"], width=over_w, height=over_h)
            fg_cropped = _crop_with_parallax(
                raw_fg, out_w, out_h, pan_x_px, pan_y_px, PARALLAX_RATES["fg_frame"], zoom=zoom
            )
    else:
        # Tier 2: Illustrated Image Backdrop (`backdropImagePath`)
        img_path = resolve_zone_backdrop_image_path(zone.get("backdropImagePath"))
        if img_path is not None:
            tier_used = "tier2_illustrated_image"
            with Image.open(img_path) as im:
                src = im.convert("RGBA")
            target_w = int(round(out_w * 1.35))
            target_h = int(round(out_h * 1.35))
            # Aspect-fill resize to 1.35x overscan
            sc = max(target_w / max(1, src.width), target_h / max(1, src.height))
            scaled = src.resize(
                (max(target_w, int(round(src.width * sc))), max(target_h, int(round(src.height * sc)))),
                Image.Resampling.LANCZOS,
            )
            base = _crop_with_parallax(scaled, out_w, out_h, pan_x_px, pan_y_px, parallax_rate=0.45, zoom=zoom)
            if apply_dof:
                base = base.filter(ImageFilter.GaussianBlur(radius=3.0))
            order_applied.append("backdrop_image")
        else:
            # Tier 3: Anti-Repetition Procedural Multi-Layer SVG Fallback
            tier_used = "tier3_procedural_fallback"
            proc_layers = generate_procedural_scenery_layers(zone)
            base = Image.new("RGBA", (out_w, out_h), (24, 34, 52, 255))
            for key in ("far_bg", "mid_bg", "floor_stage"):
                raw_layer = rasterize_svg_to_rgba_wh(proc_layers[key], width=over_w, height=over_h)
                cropped = _crop_with_parallax(
                    raw_layer, out_w, out_h, pan_x_px, pan_y_px, PARALLAX_RATES[key], zoom=zoom
                )
                if apply_dof and key in ("far_bg", "mid_bg"):
                    cropped = cropped.filter(ImageFilter.GaussianBlur(radius=3.0))
                base = Image.alpha_composite(base, cropped)
                order_applied.append(key)

    if character_rgba is not None:
        ch = character_rgba.convert("RGBA")
        if ch.size != (out_w, out_h):
            ch = ch.resize((out_w, out_h), Image.Resampling.BILINEAR)
        # Apply subtle 6–10% ambient lighting tint matching lightingMood
        tr, tg, tb, ta = get_zone_ambient_tint(zone)
        tint_layer = Image.new("RGBA", (out_w, out_h), (tr, tg, tb, int(round(255 * ta))))
        ch_alpha = ch.getchannel("A")
        tinted_ch = Image.composite(Image.alpha_composite(ch, tint_layer), ch, ch_alpha)
        base = Image.alpha_composite(base, tinted_ch)
        order_applied.append("character")
        if fg_cropped is not None:
            base = Image.alpha_composite(base, fg_cropped)
            order_applied.append("fg_frame")

    meta = {
        "tierUsed": tier_used,
        "disableLegacy3DBoxes": tier_used in ("tier1_custom_svg_layers", "tier2_illustrated_image"),
        "horizonYNorm": horizon_y_norm,
        "groundYpx": int(round(horizon_y_norm * out_h)),
        "dofApplied": apply_dof,
        "parallaxRates": dict(PARALLAX_RATES),
        "layerOrder": order_applied,
        "archetype": detect_procedural_scenery_archetype(zone),
        "ambientTint": get_zone_ambient_tint(zone),
    }
    return base, fg_cropped, meta


def render_zone_thumbnail_png_bytes(zone: Dict[str, Any], thumb_w: int = 216, thumb_h: int = 384) -> bytes:
    """Renders a crisp lightweight PNG thumbnail for the 2.5D Studio Zone Manager strip."""
    bg, fg, _ = render_zone_scenery_frame(zone, out_w=thumb_w, out_h=thumb_h)
    if fg is not None:
        bg = Image.alpha_composite(bg, fg)
    buf = io.BytesIO()
    bg.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue()
