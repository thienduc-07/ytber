"""
Real Asset & Scene Compiler (`backend/core/asset_scene_compiler.py`).

Replaces generic display plinths and printed text cards completely with:
  1. Genuine flat-cartoon transparent SVG vector illustrations (`#18181D` ink outlines,
     ZERO printed text plaques!) & multi-part cel-shaded 3D primitive assemblies.
  2. Structured per-zone AND per-beat `environment` specs (`skyTop`, `skyBottom`,
     `horizonColor`, `starfieldOpacity`, `groundType`, `groundColor`, `ambientLight`,
     `sunIntensity`, `fogDensity`).
  3. Multi-depth parallax `backdropSvg` layers (`far_bg`, `mid_bg`, `fg_prop`) matching
     the actual location (beach/ocean, city/skyscrapers, starry space, lab, cracked earth).
  4. Optional disk-cached Gemini AI Visual Art Compiler (SHA-256 cached in
     `backend/storage/visual_cache/` so re-renders spend $0 quota) + instant zero-cost
     hand-crafted flat-cartoon SVG & 3D asset library fallback.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

from backend.core.json_extractor import (
    as_dict,
    as_list,
    normalize_palette_to_dict,
    parse_position_3d,
    safe_float,
)
from backend.providers.svg_prop_renderer import sanitize_svg_markup

logger = logging.getLogger(__name__)

# Keep generated assets outside the Python source tree so `uvicorn --reload` never
# watches or restarts because an SVG cache entry was written.
VISUAL_CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "assets" / "visual_cache"
LEGACY_VISUAL_CACHE_DIR = Path(__file__).resolve().parents[1] / "storage" / "visual_cache"
BAD_PROP_CACHE_BACKUP_DIR = Path(os.getenv("YTBSHORTS_BAD_PROP_CACHE_DIR", "/tmp/ytbshorts_bad_prop_cache"))
GEMINI_GENERATE_CONTENT_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"


# ---------------------------------------------------------------------------
# 1. Hand-Crafted Flat-Cartoon SVG Asset Library (ZERO Text Plaques!)
# ---------------------------------------------------------------------------


def svg_beach_umbrella(primary: str = "#EF4444", stripe: str = "#FFFBEB") -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<ellipse cx="128" cy="236" rx="68" ry="12" fill="rgba(15,23,42,0.22)"/>'
        '<line x1="128" y1="88" x2="118" y2="236" stroke="#18181D" stroke-width="14" stroke-linecap="round"/>'
        '<line x1="128" y1="88" x2="118" y2="236" stroke="#D97706" stroke-width="7" stroke-linecap="round"/>'
        f'<path d="M22,108 C32,36 224,36 234,108 Q208,94 182,108 Q155,94 128,108 Q101,94 74,108 Q48,94 22,108 Z" fill="{primary}" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        f'<path d="M74,108 C82,56 105,40 128,40 C151,40 174,56 182,108 Q155,94 128,108 Q101,94 74,108 Z" fill="{stripe}" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        f'<path d="M104,104 C108,60 118,40 128,40 C138,40 148,60 152,104 Q140,98 128,106 Q116,98 104,104 Z" fill="{primary}" stroke="#18181D" stroke-width="6"/>'
        '<circle cx="128" cy="36" r="9" fill="#FACC15" stroke="#18181D" stroke-width="6"/>'
        '</svg>'
    )


def svg_palm_tree() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<ellipse cx="122" cy="240" rx="50" ry="10" fill="rgba(15,23,42,0.20)"/>'
        '<path d="M114,240 Q106,162 138,88 L156,94 Q130,164 138,240 Z" fill="#92400E" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        '<path d="M144,86 C100,56 54,66 26,96 C66,86 106,86 140,96 Z" fill="#16A34A" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        '<path d="M148,84 C118,34 72,22 36,36 C78,42 114,62 142,90 Z" fill="#22C55E" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        '<path d="M150,86 C178,34 218,28 242,56 C208,52 178,66 154,92 Z" fill="#22C55E" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        '<path d="M152,92 C192,76 226,94 242,130 C210,110 180,104 148,102 Z" fill="#15803D" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        '<circle cx="136" cy="98" r="10" fill="#78350F" stroke="#18181D" stroke-width="5"/>'
        '<circle cx="152" cy="102" r="10" fill="#78350F" stroke="#18181D" stroke-width="5"/>'
        '</svg>'
    )


def svg_beach_chair() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<ellipse cx="128" cy="222" rx="82" ry="12" fill="rgba(15,23,42,0.20)"/>'
        '<line x1="68" y1="168" x2="54" y2="220" stroke="#18181D" stroke-width="11" stroke-linecap="round"/>'
        '<line x1="184" y1="176" x2="198" y2="220" stroke="#18181D" stroke-width="11" stroke-linecap="round"/>'
        '<path d="M36,104 L96,168 L214,168 L194,190 L82,190 L22,120 Z" fill="#38BDF8" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M50,118 L104,174 L196,174" fill="none" stroke="#F8FAFC" stroke-width="8" stroke-linecap="round"/>'
        '</svg>'
    )


def svg_stopwatch() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<rect x="110" y="20" width="36" height="22" rx="8" fill="#94A3B8" stroke="#18181D" stroke-width="7"/>'
        '<line x1="186" y1="54" x2="206" y2="36" stroke="#18181D" stroke-width="14" stroke-linecap="round"/>'
        '<line x1="186" y1="54" x2="206" y2="36" stroke="#EF4444" stroke-width="6" stroke-linecap="round"/>'
        '<circle cx="128" cy="144" r="90" fill="#CBD5E1" stroke="#18181D" stroke-width="9"/>'
        '<circle cx="128" cy="144" r="72" fill="#F8FAFC" stroke="#18181D" stroke-width="6"/>'
        '<path d="M128,144 L128,84 A60,60 0 0,1 182,120 Z" fill="#FDE047" opacity="0.85"/>'
        '<line x1="128" y1="80" x2="128" y2="94" stroke="#18181D" stroke-width="6" stroke-linecap="round"/>'
        '<line x1="128" y1="194" x2="128" y2="208" stroke="#18181D" stroke-width="6" stroke-linecap="round"/>'
        '<line x1="64" y1="144" x2="78" y2="144" stroke="#18181D" stroke-width="6" stroke-linecap="round"/>'
        '<line x1="178" y1="144" x2="192" y2="144" stroke="#18181D" stroke-width="6" stroke-linecap="round"/>'
        '<line x1="128" y1="144" x2="168" y2="112" stroke="#EF4444" stroke-width="8" stroke-linecap="round"/>'
        '<circle cx="128" cy="144" r="11" fill="#18181D"/>'
        '</svg>'
    )


def svg_ozone_earth() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<circle cx="128" cy="128" r="108" fill="none" stroke="#38BDF8" stroke-width="14" stroke-dasharray="26 14" opacity="0.9"/>'
        '<circle cx="128" cy="128" r="96" fill="none" stroke="#BAE6FD" stroke-width="5" opacity="0.7"/>'
        '<circle cx="128" cy="128" r="76" fill="#0284C7" stroke="#18181D" stroke-width="8"/>'
        '<path d="M84,96 Q112,72 142,88 Q156,112 132,126 Q104,132 88,118 Z" fill="#22C55E" stroke="#18181D" stroke-width="5"/>'
        '<path d="M138,142 Q168,132 184,158 Q170,186 142,178 Q126,162 138,142 Z" fill="#22C55E" stroke="#18181D" stroke-width="5"/>'
        '<path d="M74,148 Q96,144 104,168 Q88,184 72,170 Z" fill="#16A34A" stroke="#18181D" stroke-width="5"/>'
        '<path d="M196,42 L152,86 M218,64 L174,108" stroke="#FACC15" stroke-width="8" stroke-linecap="round"/>'
        '</svg>'
    )


def svg_oxygen_molecule() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<line x1="86" y1="116" x2="170" y2="116" stroke="#18181D" stroke-width="14" stroke-linecap="round"/>'
        '<line x1="86" y1="142" x2="170" y2="142" stroke="#18181D" stroke-width="14" stroke-linecap="round"/>'
        '<line x1="86" y1="116" x2="170" y2="116" stroke="#CBD5E1" stroke-width="6" stroke-linecap="round"/>'
        '<line x1="86" y1="142" x2="170" y2="142" stroke="#CBD5E1" stroke-width="6" stroke-linecap="round"/>'
        '<circle cx="76" cy="128" r="46" fill="#38BDF8" stroke="#18181D" stroke-width="8"/>'
        '<circle cx="62" cy="112" r="12" fill="#E0F2FE"/>'
        '<circle cx="180" cy="128" r="46" fill="#0EA5E9" stroke="#18181D" stroke-width="8"/>'
        '<circle cx="166" cy="112" r="12" fill="#E0F2FE"/>'
        '</svg>'
    )


def svg_water_molecule() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<line x1="128" y1="108" x2="68" y2="172" stroke="#18181D" stroke-width="16" stroke-linecap="round"/>'
        '<line x1="128" y1="108" x2="188" y2="172" stroke="#18181D" stroke-width="16" stroke-linecap="round"/>'
        '<circle cx="128" cy="100" r="48" fill="#EF4444" stroke="#18181D" stroke-width="8"/>'
        '<circle cx="114" cy="84" r="12" fill="#FCA5A5"/>'
        '<circle cx="64" cy="178" r="30" fill="#F8FAFC" stroke="#18181D" stroke-width="8"/>'
        '<circle cx="192" cy="178" r="30" fill="#F8FAFC" stroke="#18181D" stroke-width="8"/>'
        '</svg>'
    )


def svg_crumbling_skyscraper() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<polygon points="48,244 48,46 122,46 112,92 146,118 134,158 172,172 172,244" fill="#64748B" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<polygon points="132,32 204,48 194,114 146,96" fill="#94A3B8" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<rect x="66" y="70" width="24" height="22" rx="3" fill="#BAE6FD" stroke="#18181D" stroke-width="4"/>'
        '<rect x="66" y="108" width="24" height="22" rx="3" fill="#BAE6FD" stroke="#18181D" stroke-width="4"/>'
        '<rect x="66" y="148" width="24" height="22" rx="3" fill="#38BDF8" stroke="#18181D" stroke-width="4"/>'
        '<rect x="112" y="182" width="24" height="22" rx="3" fill="#BAE6FD" stroke="#18181D" stroke-width="4"/>'
        '<path d="M98,128 L122,150 L108,184 L132,216" fill="none" stroke="#18181D" stroke-width="6" stroke-linecap="round"/>'
        '<polygon points="190,144 218,136 226,162 200,170" fill="#475569" stroke="#18181D" stroke-width="6"/>'
        '<polygon points="204,190 228,186 232,208 210,214" fill="#94A3B8" stroke="#18181D" stroke-width="6"/>'
        '</svg>'
    )


def svg_uv_sun() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<circle cx="128" cy="128" r="96" fill="rgba(250,204,21,0.28)"/>'
        '<g stroke="#18181D" stroke-width="10" stroke-linecap="round">'
        '<line x1="128" y1="16" x2="128" y2="48"/><line x1="128" y1="208" x2="128" y2="240"/>'
        '<line x1="16" y1="128" x2="48" y2="128"/><line x1="208" y1="128" x2="240" y2="128"/>'
        '<line x1="48" y1="48" x2="72" y2="72"/><line x1="184" y1="184" x2="208" y2="208"/>'
        '<line x1="208" y1="48" x2="184" y2="72"/><line x1="72" y1="184" x2="48" y2="208"/>'
        '</g>'
        '<circle cx="128" cy="128" r="56" fill="#FACC15" stroke="#18181D" stroke-width="8"/>'
        '<circle cx="128" cy="128" r="38" fill="#F97316"/>'
        '</svg>'
    )


def svg_lab_flask() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<ellipse cx="128" cy="232" rx="64" ry="12" fill="rgba(15,23,42,0.22)"/>'
        '<path d="M104,34 L152,34 L152,96 L204,202 C210,214 202,226 188,226 L68,226 C54,226 46,214 52,202 L104,96 Z" fill="#E0F2FE" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M74,160 L182,160 L200,200 C204,210 198,220 186,220 L70,220 C58,220 52,210 56,200 Z" fill="#38BDF8" stroke="#18181D" stroke-width="6"/>'
        '<circle cx="112" cy="188" r="9" fill="#F8FAFC" stroke="#18181D" stroke-width="4"/>'
        '<circle cx="144" cy="176" r="12" fill="#F8FAFC" stroke="#18181D" stroke-width="4"/>'
        '<rect x="96" y="24" width="64" height="16" rx="8" fill="#94A3B8" stroke="#18181D" stroke-width="6"/>'
        '</svg>'
    )


def svg_vapor_cloud() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<path d="M52,188 C28,188 22,152 46,142 C42,110 74,88 104,98 C118,68 164,68 178,100 C208,96 232,126 218,154 C236,168 222,192 198,192 Z" fill="#F8FAFC" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M84,234 Q94,208 84,188 M128,238 Q140,210 128,188 M172,234 Q182,208 172,188" fill="none" stroke="#BAE6FD" stroke-width="9" stroke-linecap="round"/>'
        '</svg>'
    )


def svg_car_silhouette(color: str = "#EF4444") -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<ellipse cx="128" cy="204" rx="94" ry="12" fill="rgba(15,23,42,0.22)"/>'
        f'<path d="M28,152 L46,112 C56,96 76,88 104,88 L158,88 C184,88 202,98 214,116 L232,148 L232,186 L24,186 Z" fill="{color}" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M62,118 L82,98 L166,98 L190,118 Z" fill="#BAE6FD" stroke="#18181D" stroke-width="6" stroke-linejoin="round"/>'
        '<circle cx="74" cy="186" r="24" fill="#1E293B" stroke="#18181D" stroke-width="8"/>'
        '<circle cx="74" cy="186" r="10" fill="#CBD5E1"/>'
        '<circle cx="184" cy="186" r="24" fill="#1E293B" stroke="#18181D" stroke-width="8"/>'
        '<circle cx="184" cy="186" r="10" fill="#CBD5E1"/>'
        '<rect x="212" y="148" width="16" height="12" rx="4" fill="#FACC15" stroke="#18181D" stroke-width="4"/>'
        '</svg>'
    )


def svg_car_stalled_on_overpass() -> str:
    """Procedural cutaway art: a stalled car visibly sits on a raised city overpass."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<rect width="256" height="256" fill="#BAE6FD"/>'
        '<circle cx="210" cy="46" r="25" fill="#FDE68A"/>'
        '<path d="M0 150 L42 126 L70 150 L111 117 L148 150 L190 120 L256 151 L256 210 L0 210 Z" fill="#94A3B8" stroke="#18181D" stroke-width="7"/>'
        '<path d="M0 166 L256 166 L256 207 L0 207 Z" fill="#334155" stroke="#18181D" stroke-width="8"/>'
        '<path d="M0 188 L256 188" stroke="#FDE68A" stroke-width="6" stroke-dasharray="18 13"/>'
        '<path d="M50 207 L43 250 M205 207 L213 250" stroke="#475569" stroke-width="15"/>'
        '<path d="M78 161 L91 135 Q97 126 114 126 L153 126 Q167 126 176 141 L188 161 L188 180 L73 180 Z" fill="#EF4444" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        '<path d="M101 141 L110 132 L148 132 L160 145 Z" fill="#E0F2FE" stroke="#18181D" stroke-width="5"/>'
        '<circle cx="99" cy="181" r="12" fill="#1E293B" stroke="#18181D" stroke-width="5"/><circle cx="163" cy="181" r="12" fill="#1E293B" stroke="#18181D" stroke-width="5"/>'
        '<path d="M71 145 L58 133 M190 140 L204 127" stroke="#FACC15" stroke-width="7" stroke-linecap="round"/>'
        '</svg>'
    )


def svg_cold_welding_metals() -> str:
    """Procedural scientific illustration of two clean metal bars cold-welded together."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<path d="M24 92 L118 92 L140 112 L118 132 L24 132 Z" fill="#94A3B8" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M232 92 L138 92 L116 112 L138 132 L232 132 Z" fill="#CBD5E1" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M32 101 L108 101 M224 101 L148 101" stroke="#F8FAFC" stroke-width="7" stroke-linecap="round"/>'
        '<path d="M126 44 L126 78 M96 53 L109 82 M157 53 L143 82 M85 151 L103 139 M171 151 L151 139" stroke="#FACC15" stroke-width="7" stroke-linecap="round"/>'
        '<circle cx="128" cy="112" r="17" fill="#38BDF8" stroke="#18181D" stroke-width="7"/>'
        '<path d="M54 174 L202 174 L220 214 L38 214 Z" fill="#475569" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M72 184 L184 184" stroke="#CBD5E1" stroke-width="7" stroke-linecap="round"/>'
        '</svg>'
    )


def svg_concrete_molecule_cutaway() -> str:
    """Concrete cross-section with a visible bonded molecular lattice."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<path d="M22 68 L128 34 L234 70 L234 203 L128 235 L22 201 Z" fill="#94A3B8" stroke="#18181D" stroke-width="9" stroke-linejoin="round"/>'
        '<path d="M22 112 L128 145 L234 112 M128 145 L128 235" fill="none" stroke="#64748B" stroke-width="8"/>'
        '<path d="M128 74 L78 104 L128 134 L178 104 Z M78 104 L78 164 L128 194 L178 164 L178 104" fill="none" stroke="#38BDF8" stroke-width="8" stroke-linejoin="round"/>'
        '<circle cx="128" cy="74" r="15" fill="#FACC15" stroke="#18181D" stroke-width="6"/>'
        '<circle cx="78" cy="104" r="14" fill="#EF4444" stroke="#18181D" stroke-width="6"/>'
        '<circle cx="178" cy="104" r="14" fill="#EF4444" stroke="#18181D" stroke-width="6"/>'
        '<circle cx="128" cy="134" r="15" fill="#FACC15" stroke="#18181D" stroke-width="6"/>'
        '<circle cx="78" cy="164" r="14" fill="#EF4444" stroke="#18181D" stroke-width="6"/>'
        '<circle cx="178" cy="164" r="14" fill="#EF4444" stroke="#18181D" stroke-width="6"/>'
        '<circle cx="128" cy="194" r="15" fill="#FACC15" stroke="#18181D" stroke-width="6"/>'
        '</svg>'
    )


def svg_earth_crust_cutaway() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<path d="M24,118 Q128,88 232,118 L232,158 Q128,136 24,158 Z" fill="#A16207" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M24,158 Q128,136 232,158 L232,206 Q128,186 24,206 Z" fill="#EA580C" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M24,206 Q128,186 232,206 L232,238 L24,238 Z" fill="#FACC15" stroke="#18181D" stroke-width="8"/>'
        '<path d="M126,102 L112,144 L138,176 L118,224" fill="none" stroke="#18181D" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/>'
        '</svg>'
    )


def svg_science_monitor(accent: str = "#38BDF8") -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<rect x="24" y="34" width="208" height="146" rx="18" fill="#1E293B" stroke="#18181D" stroke-width="9"/>'
        '<rect x="38" y="48" width="180" height="118" rx="10" fill="#0F172A" stroke="#334155" stroke-width="4"/>'
        f'<polyline points="48,134 82,102 108,122 146,72 176,94 206,62" fill="none" stroke="{accent}" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="146" cy="72" r="8" fill="#FACC15"/>'
        '<rect x="110" y="180" width="36" height="32" fill="#475569" stroke="#18181D" stroke-width="7"/>'
        '<rect x="74" y="210" width="108" height="18" rx="8" fill="#64748B" stroke="#18181D" stroke-width="7"/>'
        '</svg>'
    )


def svg_airplane_silhouette() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<path d="M22,132 L106,114 L152,42 L176,46 L154,114 L218,108 L234,86 L246,90 L236,124 L246,154 L232,158 L216,138 L154,142 L176,208 L152,212 L106,144 L22,146 Z" fill="#F8FAFC" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M56,126 L196,126" stroke="#0284C7" stroke-width="7" stroke-linecap="round"/>'
        '</svg>'
    )


def svg_coffee_cup() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<ellipse cx="122" cy="224" rx="76" ry="14" fill="#CBD5E1" stroke="#18181D" stroke-width="7"/>'
        '<path d="M62,108 L182,108 L170,212 C168,220 158,224 146,224 L98,224 C86,224 76,220 74,212 Z" fill="#FFFBEB" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M178,128 C214,128 214,186 172,188" fill="none" stroke="#18181D" stroke-width="18" stroke-linecap="round"/>'
        '<path d="M178,128 C214,128 214,186 172,188" fill="none" stroke="#FFFBEB" stroke-width="8" stroke-linecap="round"/>'
        '<ellipse cx="122" cy="108" rx="60" ry="16" fill="#78350F" stroke="#18181D" stroke-width="7"/>'
        '<path d="M96,84 Q86,58 100,36 M124,78 Q114,50 128,28 M150,84 Q140,58 154,36" fill="none" stroke="#F8FAFC" stroke-width="8" stroke-linecap="round"/>'
        '</svg>'
    )


def svg_glowing_sword() -> str:
    """Crisp flat-cartoon glowing golden sword SVG (`Thuận Thiên`)."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<circle cx="128" cy="118" r="76" fill="#FEF08A" opacity="0.45"/>'
        '<circle cx="128" cy="118" r="52" fill="#38BDF8" opacity="0.28"/>'
        '<polygon points="128,22 144,54 140,158 116,158 112,54" fill="#E0F2FE" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        '<line x1="128" y1="36" x2="128" y2="152" stroke="#38BDF8" stroke-width="6" stroke-linecap="round"/>'
        '<path d="M84,158 Q128,144 172,158 L166,174 Q128,162 90,174 Z" fill="#FACC15" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        '<rect x="119" y="170" width="18" height="44" rx="6" fill="#92400E" stroke="#18181D" stroke-width="7"/>'
        '<circle cx="128" cy="222" r="14" fill="#FACC15" stroke="#18181D" stroke-width="7"/>'
        '<polygon points="62,68 68,82 82,88 68,94 62,108 56,94 42,88 56,82" fill="#FEF08A" stroke="#18181D" stroke-width="4"/>'
        '<polygon points="196,48 201,60 213,65 201,70 196,82 191,70 179,65 191,60" fill="#FEF08A" stroke="#18181D" stroke-width="4"/>'
        '</svg>'
    )


def svg_golden_turtle() -> str:
    """Crisp flat-cartoon Golden Turtle (`Rùa Vàng / Kim Quy`) on lake ripples."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<ellipse cx="128" cy="196" rx="98" ry="22" fill="#0EA5E9" opacity="0.45" stroke="#BAE6FD" stroke-width="5"/>'
        '<ellipse cx="128" cy="196" rx="74" ry="14" fill="none" stroke="#E0F2FE" stroke-width="5"/>'
        '<path d="M52,166 C52,104 92,76 132,76 C174,76 206,104 206,166 Z" fill="#D97706" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M74,158 C78,116 104,94 132,94 C160,94 184,116 188,158 Z" fill="#FACC15" stroke="#18181D" stroke-width="6"/>'
        '<polygon points="132,98 154,116 146,144 118,144 110,116" fill="#F59E0B" stroke="#18181D" stroke-width="5"/>'
        '<path d="M188,144 Q224,132 232,110 Q236,92 214,88 Q196,86 186,112 Z" fill="#FDE047" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        '<circle cx="216" cy="102" r="5" fill="#18181D"/>'
        '<ellipse cx="76" cy="176" rx="22" ry="12" fill="#F59E0B" stroke="#18181D" stroke-width="6"/>'
        '<ellipse cx="176" cy="176" rx="22" ry="12" fill="#F59E0B" stroke="#18181D" stroke-width="6"/>'
        '</svg>'
    )


def svg_wooden_dragon_boat() -> str:
    """Crisp cel-shaded wooden / dragon river boat SVG."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<ellipse cx="128" cy="196" rx="108" ry="18" fill="#0284C7" opacity="0.5"/>'
        '<path d="M24,156 Q50,192 128,192 Q206,192 232,156 L212,134 L44,134 Z" fill="#92400E" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M40,148 L216,148" stroke="#FACC15" stroke-width="8" stroke-linecap="round"/>'
        '<path d="M24,156 Q16,120 38,98 Q52,92 52,114 L44,134 Z" fill="#FACC15" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        '<rect x="86" y="96" width="84" height="38" rx="6" fill="#DC2626" stroke="#18181D" stroke-width="7"/>'
        '<path d="M72,98 L128,68 L184,98 Z" fill="#FACC15" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        '</svg>'
    )


def svg_historical_camp_or_lantern() -> str:
    """Warm timber mountain camp / historical pavilion & lantern SVG."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<path d="M26,204 L128,74 L230,204 Z" fill="#78350F" stroke="#18181D" stroke-width="8" stroke-linejoin="round"/>'
        '<path d="M52,204 L128,106 L204,204 Z" fill="#B45309" stroke="#18181D" stroke-width="6"/>'
        '<polygon points="104,204 128,136 152,204" fill="#1E1B18" stroke="#18181D" stroke-width="6"/>'
        '<circle cx="194" cy="116" r="22" fill="#EF4444" stroke="#18181D" stroke-width="6"/>'
        '<rect x="184" y="90" width="20" height="8" rx="3" fill="#FACC15" stroke="#18181D" stroke-width="4"/>'
        '<path d="M188,186 Q194,158 202,186 Q208,168 212,196 L176,196 Z" fill="#F97316" stroke="#18181D" stroke-width="5"/>'
        '</svg>'
    )


def svg_stylized_emblem_fallback(primary: str, accent: str) -> str:
    """Clean geometric cel-shaded emblem with ZERO printed text (never a text plaque!)."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        f'<polygon points="128,26 218,78 218,178 128,230 38,178 38,78" fill="{primary}" stroke="#18181D" stroke-width="9" stroke-linejoin="round"/>'
        f'<polygon points="128,58 188,92 188,164 128,198 68,164 68,92" fill="{accent}" stroke="#18181D" stroke-width="7" stroke-linejoin="round"/>'
        '<circle cx="128" cy="128" r="24" fill="#F8FAFC" stroke="#18181D" stroke-width="7"/>'
        '</svg>'
    )


# ---------------------------------------------------------------------------
# 2. Multi-Layer Parallax `backdropSvg` Generators (`far_bg`, `mid_bg`, `fg_prop`)
#    (ZERO 2-triangle boxes, ZERO giant zone-name text signs!)
# ---------------------------------------------------------------------------


def build_parallax_backdrop_layers(ground_type: str, pal: Dict[str, str]) -> List[Dict[str, Any]]:
    accent = pal.get("accent") or "#FACC15"
    wall = pal.get("wall") or "#1E3A5F"

    if ground_type == "beach_sand_ocean":
        # Horizon ocean waves ONLY (sky sun/clouds/stars are dynamically rendered by SkyDome so dark-sky beats have ZERO daytime cloud smudges!)
        far_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 320">'
            '<path d="M0,214 Q160,192 320,214 T640,214 L640,320 L0,320 Z" fill="#0284C7" stroke="#18181D" stroke-width="6"/>'
            '<path d="M0,250 Q120,234 240,250 T480,250 T640,250" fill="none" stroke="#BAE6FD" stroke-width="7" stroke-linecap="round"/>'
            '<path d="M0,284 Q160,268 320,284 T640,284 L640,320 L0,320 Z" fill="#38BDF8" stroke="#18181D" stroke-width="5"/>'
            '</svg>'
        )
        return [{"id": "far_beach_ocean", "depth": "far_bg", "z": -16.0, "svgMarkup": far_svg}]

    if ground_type == "asphalt_city":
        far_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 320">'
            '<rect x="18" y="88" width="76" height="232" fill="#475569" stroke="#18181D" stroke-width="6"/>'
            '<rect x="108" y="42" width="92" height="278" fill="#64748B" stroke="#18181D" stroke-width="6"/>'
            '<rect x="216" y="106" width="84" height="214" fill="#334155" stroke="#18181D" stroke-width="6"/>'
            '<rect x="314" y="28" width="102" height="292" fill="#475569" stroke="#18181D" stroke-width="6"/>'
            '<rect x="432" y="76" width="86" height="244" fill="#64748B" stroke="#18181D" stroke-width="6"/>'
            '<rect x="532" y="114" width="90" height="206" fill="#334155" stroke="#18181D" stroke-width="6"/>'
            '<g fill="#BAE6FD" stroke="#18181D" stroke-width="3">'
            '<rect x="124" y="64" width="22" height="24"/><rect x="160" y="64" width="22" height="24"/>'
            '<rect x="124" y="104" width="22" height="24"/><rect x="160" y="104" width="22" height="24"/>'
            '<rect x="334" y="54" width="24" height="26"/><rect x="372" y="54" width="24" height="26"/>'
            '<rect x="334" y="96" width="24" height="26"/><rect x="372" y="96" width="24" height="26"/>'
            '<rect x="450" y="98" width="22" height="24"/><rect x="484" y="98" width="22" height="24"/>'
            '</g>'
            '</svg>'
        )
        return [{"id": "far_city_skyline", "depth": "far_bg", "z": -16.0, "svgMarkup": far_svg}]

    if ground_type == "space_void":
        far_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 320">'
            '<circle cx="110" cy="86" r="46" fill="#1D4ED8" stroke="#18181D" stroke-width="6"/>'
            '<ellipse cx="110" cy="86" rx="76" ry="18" fill="none" stroke="#38BDF8" stroke-width="7"/>'
            '<circle cx="516" cy="112" r="28" fill="#A855F7" stroke="#18181D" stroke-width="6"/>'
            '<g fill="#FFFFFF">'
            '<circle cx="230" cy="48" r="4"/><circle cx="310" cy="92" r="3"/><circle cx="420" cy="54" r="5"/>'
            '<circle cx="264" cy="168" r="3"/><circle cx="388" cy="144" r="4"/><circle cx="574" cy="56" r="4"/>'
            '</g>'
            '</svg>'
        )
        return [{"id": "far_space_cosmos", "depth": "far_bg", "z": -18.0, "svgMarkup": far_svg}]

    if ground_type == "cracked_earth":
        far_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 320">'
            '<polygon points="0,320 96,162 214,320" fill="#78350F" stroke="#18181D" stroke-width="6"/>'
            '<polygon points="154,320 318,128 468,320" fill="#92400E" stroke="#18181D" stroke-width="6"/>'
            '<polygon points="392,320 532,168 640,320" fill="#78350F" stroke="#18181D" stroke-width="6"/>'
            '<path d="M290,180 L312,226 L284,268 L308,318" fill="none" stroke="#18181D" stroke-width="7"/>'
            '</svg>'
        )
        return [{"id": "far_cracked_earth", "depth": "far_bg", "z": -16.0, "svgMarkup": far_svg}]

    if ground_type == "water_lake":
        far_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 320">'
            '<polygon points="0,236 118,118 248,236" fill="#115E59" stroke="#18181D" stroke-width="6"/>'
            '<polygon points="164,236 332,96 492,236" fill="#0F766E" stroke="#18181D" stroke-width="6"/>'
            '<polygon points="390,236 532,126 640,236" fill="#115E59" stroke="#18181D" stroke-width="6"/>'
            '<path d="M0,236 L640,236 L640,320 L0,320 Z" fill="#0E7490" stroke="#18181D" stroke-width="5"/>'
            '<path d="M24,268 Q160,254 310,268 T620,268" fill="none" stroke="#99F6E4" stroke-width="6" stroke-linecap="round"/>'
            '</svg>'
        )
        return [{"id": "far_lake_mountains", "depth": "far_bg", "z": -16.0, "svgMarkup": far_svg}]

    if ground_type in ("forest_grass", "historic_courtyard"):
        fill_hill = "#166534" if ground_type == "forest_grass" else "#92400E"
        fill_mid = "#15803D" if ground_type == "forest_grass" else "#B45309"
        far_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 320">'
            f'<path d="M0,230 Q140,118 300,210 Q460,110 640,216 L640,320 L0,320 Z" fill="{fill_hill}" stroke="#18181D" stroke-width="6"/>'
            f'<path d="M0,258 Q190,178 380,248 Q520,188 640,252 L640,320 L0,320 Z" fill="{fill_mid}" stroke="#18181D" stroke-width="5"/>'
            '</svg>'
        )
        return [{"id": f"far_{ground_type}", "depth": "far_bg", "z": -16.0, "svgMarkup": far_svg}]

    # Generic interiors get their walls and palette from the topology. Never invent
    # laboratory monitors, charts, or story props for underspecified input.
    return []


# ---------------------------------------------------------------------------
# 3. Real Environment & GroundType Inference (Per-Zone AND Per-Beat!)
# ---------------------------------------------------------------------------


def infer_environment_spec(
    zone_or_beat: Dict[str, Any],
    base_env: Optional[Dict[str, Any]] = None,
    text_hint: str = "",
) -> Dict[str, Any]:
    """
    Produces a complete `environment` object (`skyTop`, `skyBottom`, `horizonColor`,
    `starfieldOpacity`, `groundType`, `groundColor`, `ambientLight`, `sunIntensity`, `fogDensity`)
    matching real physical scenery — NEVER falling back to yellow grass + pine trees on a beach or city!
    """
    explicit = as_dict(zone_or_beat.get("environment"))
    pal = normalize_palette_to_dict(zone_or_beat.get("palette"))
    blob = " ".join(
        [
            str(zone_or_beat.get("environmentType") or ""),
            str(zone_or_beat.get("setting") or ""),
            str(zone_or_beat.get("location") or ""),
            str(zone_or_beat.get("locationType") or ""),
            str(zone_or_beat.get("name") or ""),
            str(zone_or_beat.get("description") or ""),
            str(zone_or_beat.get("visual_prompt") or ""),
            str(zone_or_beat.get("visualPrompt") or ""),
            str(zone_or_beat.get("narration") or ""),
            str(zone_or_beat.get("_storyGenre") or zone_or_beat.get("genre") or ""),
            str(zone_or_beat.get("_storyMood") or zone_or_beat.get("mood") or ""),
            str(as_dict(zone_or_beat.get("visual")).get("actionDescription") or ""),
            str(as_dict(zone_or_beat.get("visual")).get("visual_prompt") or ""),
            str(as_dict(zone_or_beat.get("visual")).get("visualPrompt") or ""),
            str(as_dict(zone_or_beat.get("visual")).get("lighting") or ""),
            str(as_dict(zone_or_beat.get("speech")).get("text") or ""),
            str(text_hint or ""),
        ]
    ).lower()

    # Start from `base_env` if compiling a per-beat override
    if base_env:
        env = dict(base_env)
    else:
        # Classify real groundType & bright default sky from semantic zone context
        if any(k in blob for k in ("phòng thí nghiệm", "thí nghiệm", "phòng lab", "laboratory", "lab_floor", " lab ", "lab_", "hospital", "bệnh viện", "phòng nghiên cứu", "clinic", "phòng khám")):
            env = {
                "skyTop": "#0284C7",
                "skyBottom": "#E0F2FE",
                "horizonColor": "#BAE6FD",
                "starfieldOpacity": 0.0,
                "groundType": "lab_floor",
                "groundColor": "#E2E8F0",
                "ambientLight": 0.96,
                "sunIntensity": 1.65,
                "fogDensity": 0.0025,
            }
        elif any(k in blob for k in ("hồ gươm", "lục thủy", "mặt hồ", "trên hồ", "dưới sông", "kéo lưới", "trên sông", "thuyền rồng", "bến nước", "rùa vàng", "lake", "river", "pond", "sampan")):
            is_night_water = any(k in blob for k in ("ban đêm", "đêm", "trăng", "night", "moonlight"))
            env = {
                "skyTop": "#0F172A" if is_night_water else "#0284C7",
                "skyBottom": "#1E3A8A" if is_night_water else "#BAE6FD",
                "horizonColor": "#38BDF8" if is_night_water else "#5EEAD4",
                "starfieldOpacity": 0.72 if is_night_water else 0.0,
                "groundType": "water_lake",
                "groundColor": "#0E7490",
                "ambientLight": 0.65 if is_night_water else 0.92,
                "sunIntensity": 1.15 if is_night_water else 1.62,
                "fogDensity": 0.004 if is_night_water else 0.0025,
            }
        elif any(k in blob for k in ("beach", "bãi biển", "coast", "biển", "ocean", "đại dương", "sand_ocean", "shore", "island", "đảo")):
            env = {
                "skyTop": "#0284C7",
                "skyBottom": "#BAE6FD",
                "horizonColor": "#7DD3FC",
                "starfieldOpacity": 0.0,
                "groundType": "beach_sand_ocean",
                "groundColor": "#F3D39C",
                "ambientLight": 0.95,
                "sunIntensity": 1.72,
                "fogDensity": 0.0025,
            }
        elif any(k in blob for k in ("space", "vũ trụ", "cosmos", "orbit", "quỹ đạo", "earth_orbit", "galaxy", "ngoài không gian", "tầng khí quyển ngoài")):
            env = {
                "skyTop": "#030712",
                "skyBottom": "#0F172A",
                "horizonColor": "#1E1B4B",
                "starfieldOpacity": 1.0,
                "groundType": "space_void",
                "groundColor": "#030712",
                "ambientLight": 0.55,
                "sunIntensity": 1.25,
                "fogDensity": 0.002,
            }
        elif any(k in blob for k in ("cracked", "nứt", "crust", "vỏ trái đất", "sụp đổ", "rơi xuống", "chasm", "canyon", "desert", "sa mạc", "volcano")):
            env = {
                "skyTop": "#B45309",
                "skyBottom": "#FDE68A",
                "horizonColor": "#F59E0B",
                "starfieldOpacity": 0.0,
                "groundType": "cracked_earth",
                "groundColor": "#A16207",
                "ambientLight": 0.82,
                "sunIntensity": 1.55,
                "fogDensity": 0.005,
            }
        elif any(k in blob for k in ("forest", "rừng", "núi rừng", "lam sơn", "lán trại", "jungle", "woodland", "park", "công viên", "meadow", "đồng cỏ", "chiến trường")):
            is_gloomy = any(k in blob for k in ("u ám", "đêm", "khó khăn", "mù", "tối"))
            env = {
                "skyTop": "#1E293B" if is_gloomy else "#0284C7",
                "skyBottom": "#94A3B8" if is_gloomy else "#DBEAFE",
                "horizonColor": "#CBD5E1" if is_gloomy else "#93C5FD",
                "starfieldOpacity": 0.0,
                "groundType": "forest_grass",
                "groundColor": "#365314" if is_gloomy else "#4D7C0F",
                "ambientLight": 0.72 if is_gloomy else 0.90,
                "sunIntensity": 1.25 if is_gloomy else 1.60,
                "fogDensity": 0.008 if is_gloomy else 0.0035,
            }
        elif any(k in blob for k in ("city", "thành phố", "street", "phố", "urban", "highway", "cao tốc", "building", "tòa nhà", "concrete", "bê tông", "road", "đường")):
            env = {
                "skyTop": "#0EA5E9",
                "skyBottom": "#E0F2FE",
                "horizonColor": "#BAE6FD",
                "starfieldOpacity": 0.0,
                "groundType": "asphalt_city",
                "groundColor": "#475569",
                "ambientLight": 0.90,
                "sunIntensity": 1.65,
                "fogDensity": 0.0035,
            }
        elif any(k in blob for k in ("cổ trang", "lịch sử", "sự tích", "truyền thuyết", "hoàng cung", "cung điện", "triều đình", "đền", "chùa", "đình", "làng", "lê lợi", "ancient", "palace", "historic", "temple", "cổ")):
            env = {
                "skyTop": "#92400E",
                "skyBottom": "#FDE68A",
                "horizonColor": "#F59E0B",
                "starfieldOpacity": 0.0,
                "groundType": "historic_courtyard",
                "groundColor": pal.get("floor") or "#A16207",
                "ambientLight": 0.88,
                "sunIntensity": 1.45,
                "fogDensity": 0.003,
            }
        elif any(k in blob for k in ("cafe", "quán", "wood", "gỗ", "house", "nhà", "home", "kitchen")):
            env = {
                "skyTop": "#1E3A5F",
                "skyBottom": "#93C5FD",
                "horizonColor": "#BAE6FD",
                "starfieldOpacity": 0.0,
                "groundType": "wood_interior",
                "groundColor": pal.get("floor") or "#8B5E3C",
                "ambientLight": 0.88,
                "sunIntensity": 1.50,
                "fogDensity": 0.004,
            }
        else:
            env = {
                "skyTop": "#0284C7",
                "skyBottom": "#E0F2FE",
                "horizonColor": "#BAE6FD",
                "starfieldOpacity": 0.0,
                # Unknown settings use a warm studio timber look instead of bleak flat gray.
                "groundType": "wood_interior",
                "groundColor": pal.get("floor") or "#8B5E3C",
                "ambientLight": 0.92,
                "sunIntensity": 1.60,
                "fogDensity": 0.003,
            }

    genre_blob = " ".join((str(zone_or_beat.get("_storyGenre") or ""), str(zone_or_beat.get("genre") or ""), str(zone_or_beat.get("_storyMood") or ""), str(zone_or_beat.get("mood") or ""))).lower()
    if any(k in genre_blob for k in ("horror", "kinh dị", "urban_legend", "truyền thuyết đô thị", "dark_fantasy")):
        env.update({
            "skyTop": "#111827", "skyBottom": "#263449", "horizonColor": "#526172",
            "ambientLight": 0.34, "sunIntensity": 0.55, "fogDensity": 0.022,
        })
    elif any(k in genre_blob for k in ("history", "historical", "lịch sử", "cổ trang")):
        if env.get("groundType") not in ("water_lake", "forest_grass"):
            env.update({
                "skyTop": "#704214", "skyBottom": "#E9C98A", "horizonColor": "#C78A50",
                "ambientLight": 0.86, "sunIntensity": 1.25, "fogDensity": 0.003,
            })
    elif any(k in genre_blob for k in ("science", "khoa học", "explainer")):
        env.update({"ambientLight": 0.96, "sunIntensity": 1.75, "fogDensity": 0.0025})

    # A zone palette is the visual source of truth for sky, horizon, and floor colors
    # (ignoring generic gray/neutral placeholders so rich semantic skies aren't flattened).
    _neutral_placeholders = {"#777777", "#888888", "#aaaaaa", "#77716b", "#8b8177", "#81796f", "#938b82", "#a89d91"}
    if pal.get("wall") and pal["wall"].lower() not in _neutral_placeholders:
        env["skyTop"] = pal["wall"]
        if pal.get("floor") and pal["floor"].lower() != pal["wall"].lower():
            env["skyBottom"] = pal["accent"] or pal["wall"]
        else:
            env["skyBottom"] = pal["wall"]
        env["horizonColor"] = pal.get("accent") or pal["wall"]
    if pal.get("floor") and pal["floor"].lower() not in _neutral_placeholders:
        env["groundColor"] = pal["floor"]
    if pal.get("accent") and "horror" in genre_blob:
        env["horizonColor"] = pal["accent"]

    # Dramatic per-beat sky darkening / black starry daytime sky detection!
    dark_sky_cues = (
        "tối đen", "đen kịt", "trời đen", "bầu trời chuyển đen", "tắt sáng", "mất ánh sáng",
        "đầy sao", "nhìn thấy sao", "ngôi sao giữa ban ngày", "pitch black", "black sky",
        "dark sky", "stars in daylight", "starfield", "không còn tán xạ", "rayleigh",
    )
    if any(k in blob for k in dark_sky_cues):
        env["skyTop"] = "#030712"
        env["skyBottom"] = "#090E1A"
        env["horizonColor"] = "#0F172A"
        env["starfieldOpacity"] = 1.0
        env["ambientLight"] = 0.42
        env["sunIntensity"] = 0.65
        env["fogDensity"] = 0.005

    # Scorching UV / Ozone-gone beat lighting shift!
    if any(k in blob for k in ("tia uv", "cực tím", "cháy nắng", "ozone", "ô-zôn", "sunburn", "uv_rays", "sun_burn", "rát da")):
        if env.get("starfieldOpacity", 0.0) < 0.5:
            env["skyTop"] = "#1E1B4B"
            env["skyBottom"] = "#9A3412"
            env["horizonColor"] = "#F97316"
        env["sunIntensity"] = 2.05

    # Explicit overrides from incoming JSON ALWAYS take top priority
    for k in (
        "skyTop", "skyBottom", "horizonColor", "groundType", "groundColor",
    ):
        if explicit.get(k):
            env[k] = str(explicit[k])
    for k, lo, hi in (
        ("starfieldOpacity", 0.0, 1.0),
        ("ambientLight", 0.1, 2.0),
        ("sunIntensity", 0.15, 3.5),
        ("fogDensity", 0.0, 0.08),
    ):
        if explicit.get(k) is not None:
            env[k] = safe_float(explicit.get(k), float(env.get(k, 0.5)), lo, hi)

    return env


def infer_beat_vfx_effects(beat: Dict[str, Any], text_hint: str = "") -> List[str]:
    """
    Extracts explicit VFX tags from `beat.vfx` / `beat.visual.vfx` AND infers unmistakably visible
    dynamic VFX layers (`uv_rays`, `sun_burn`, `pressure_wave`, `dust_crumble`, `vapor_rise`,
    `speed_lines_soft`, `freeze_desaturate`, `vignette_focus`) from beat action/narration.
    """
    effects: List[str] = []
    valid_map = {
        "uv_rays": "uv_rays", "uv": "uv_rays", "ultraviolet": "uv_rays",
        "sun_burn": "sun_burn", "sunburn": "sun_burn", "solar_burn": "sun_burn",
        "pressure_wave": "pressure_wave", "shockwave": "pressure_wave", "shock_wave": "pressure_wave", "pressure": "pressure_wave",
        "dust_crumble": "dust_crumble", "debris": "dust_crumble", "crumble": "dust_crumble", "rubble": "dust_crumble", "concrete_dust": "dust_crumble",
        "vapor_rise": "vapor_rise", "steam": "vapor_rise", "evaporate": "vapor_rise", "vapor": "vapor_rise",
        "speed_lines_soft": "speed_lines_soft", "speed_lines": "speed_lines_soft", "fall_lines": "speed_lines_soft",
        "freeze_desaturate": "freeze_desaturate", "freeze": "freeze_desaturate", "desaturate": "freeze_desaturate",
        "vignette_focus": "vignette_focus", "vignette": "vignette_focus",
    }

    def _add(tag: str) -> None:
        if tag and tag not in effects:
            effects.append(tag)

    # 1. Explicit VFX array or dict on beat / visual
    raw_vfx = beat.get("vfx")
    for item in as_list(raw_vfx):
        if isinstance(item, str):
            k = item.strip().lower().replace("-", "_").replace(" ", "_")
            if k in valid_map:
                _add(valid_map[k])
        elif isinstance(item, dict):
            for fk in ("type", "kind", "effect", "name"):
                val = str(item.get(fk) or "").strip().lower().replace("-", "_").replace(" ", "_")
                if val in valid_map:
                    _add(valid_map[val])
            for e_tag in as_list(item.get("effects")):
                k = str(e_tag or "").strip().lower().replace("-", "_").replace(" ", "_")
                if k in valid_map:
                    _add(valid_map[k])

    # 2. Semantic narration & visual action cues
    vis = as_dict(beat.get("visual"))
    blob = " ".join([
        str(text_hint or ""),
        str(vis.get("actionDescription") or ""),
        str(vis.get("focusObject") or ""),
        str(beat.get("moodPreset") or ""),
    ]).lower()

    if any(k in blob for k in ("tia uv", "cực tím", "cháy nắng", "rát da", "ozone", "ô-zôn", "bức xạ mặt trời")):
        _add("uv_rays")
        _add("sun_burn")
    if any(k in blob for k in ("màng nhĩ", "vỡ màng nhĩ", "sóng xung kích", "áp suất giảm", "-21%", "tụt áp", "nổ tai", "shockwave")):
        _add("pressure_wave")
        _add("vignette_focus")
    if any(k in blob for k in ("bê tông", "vỡ vụn", "hóa bụi", "sụp đổ", "đổ sập", "mảnh vỡ", "nứt toác", "crumble", "debris")):
        _add("dust_crumble")
    if any(k in blob for k in ("bốc hơi", "đại dương sôi", "hơi nước", "bốc khói", "evaporat", "vapor", "bay hơi")):
        _add("vapor_rise")
    if any(k in blob for k in ("rơi tự do", "rơi xuống", "rơi thẳng", "tụt xuống", "lao xuống", "falling", "panic_fall")):
        _add("speed_lines_soft")
    if any(k in blob for k in ("đứng hình", "đóng băng", "twist_freeze")):
        _add("freeze_desaturate")
    if any(k in blob for k in ("tối đen", "đen kịt", "nguy hiểm", "căng thẳng", "cảnh báo")):
        _add("vignette_focus")

    return effects


# ---------------------------------------------------------------------------
# 4. Real Prop Compiler (Flat-Cartoon SVG + Multi-Part 3D — ZERO Text Plaques!)
# ---------------------------------------------------------------------------


def is_surface_or_sky_descriptor(label: str, ground_type: str = "") -> bool:
    """
    Returns True if a prop label merely describes the 3D ground, ocean surface, sky, or ambient cloud
    already rendered natively by `topologyBuilder.ts` (prevents floating vapor clouds or redundant sky plaques!).
    """
    low = str(label or "").strip().lower()
    if not low:
        return True
    # Pure surface/water/sky descriptors should NEVER become floating billboard props on a beach!
    if any(k in low for k in (
        "mặt nước đại dương", "mặt nước biển", "sóng biển", "nước biển", "bờ biển",
        "cát vàng", "bãi cát", "bầu trời", "trời xanh", "mặt đất", "chân trời",
        "đám mây", "mây trắng", "clouds", "blue sky", "ocean surface", "sea water",
    )):
        # Allow actual evaporation/vapor cloud ONLY when explicitly describing boiling/evaporating!
        if not any(k in low for k in ("bốc hơi", "hơi nước", "evaporat", "vapor", "steam", "sôi")):
            return True
    if ground_type == "beach_sand_ocean":
        # Never permanently mount cracked skyscrapers or concrete rubble onto a beach zone!
        if any(k in low for k in ("tòa nhà", "chọc trời", "skyscraper", "bê tông", "concrete", "building")):
            return True
    return False


def compile_real_prop_to_object3d(
    prop_raw: Any,
    slot_idx: int,
    zone_idx: int,
    pal: Dict[str, str],
    ai_svg_map: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Compiles ANY prop descriptor (`keyProps`, `focusObject`, `props[]`) into a genuine
    flat-cartoon illustrated 3D object (`parts[]` with real 3D geometry and/or clean transparent
    vector `plane_svg` — ZERO yellow plinths, ZERO printed text cards!).
    """
    if isinstance(prop_raw, dict):
        label = str(prop_raw.get("label") or prop_raw.get("name") or prop_raw.get("id") or f"prop_{slot_idx}").strip()
        oid = str(prop_raw.get("id") or re.sub(r"[^a-z0-9_]+", "_", label.lower()).strip("_") or f"prop_{zone_idx}_{slot_idx}")
        pos = parse_position_3d(prop_raw.get("position") or prop_raw.get("localPos"), default=(0.0, 0.0, -2.2), index=slot_idx)
        scale_val = safe_float(prop_raw.get("scale"), 1.0, 0.25, 3.5)
        anim = str(prop_raw.get("animation") or "none").strip().lower()
        explicit_svg = sanitize_svg_markup(prop_raw.get("svgMarkup")) if prop_raw.get("svgMarkup") else None
        prim_group = prop_raw.get("primitiveGroup") if isinstance(prop_raw.get("primitiveGroup"), list) else None
    else:
        label = str(prop_raw or f"prop_{slot_idx}").strip()
        slug = re.sub(r"[^a-z0-9_]+", "_", label.lower()).strip("_")[:28]
        oid = f"prop_{zone_idx}_{slot_idx}_{slug or 'asset'}"
        # Natural scenic placement inside the 9:16 portrait cone (framing hero cleanly without half-cropping!)
        slots_xz = (
            (-1.85, -2.0),
            (2.05, -2.2),
            (-1.35, -3.1),
            (1.65, -2.9),
            (0.0, -3.5),
            (-2.6, -2.9),
            (2.6, -2.9),
        )
        sx, sz = slots_xz[slot_idx % len(slots_xz)]
        pos = [sx, 0.0, sz]
        scale_val = 1.0
        anim = "none"
        explicit_svg = None
        prim_group = None

    primary = pal.get("floor") or "#2563EB"
    accent = pal.get("accent") or "#FACC15"
    low = label.lower()

    # Check AI Visual Compiler cache first if available
    cached_ai_svg = (ai_svg_map or {}).get(low)
    chosen_svg = explicit_svg or cached_ai_svg

    # If explicit 3D `primitiveGroup` provided, use it directly
    if prim_group:
        return {
            "id": oid,
            "label": label,
            "position": pos,
            "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val],
            "visible": True,
            "animation": anim,
            "parts": prim_group,
        }

    # Real semantic 3D/SVG asset construction (NO text boards, NO yellow pedestals!)
    if any(k in low for k in ("hàn lạnh", "cold weld", "hàn nguội", "kim loại tự hàn")):
        svg_m = chosen_svg or svg_cold_welding_metals()
        return {
            "id": oid, "label": label, "position": [pos[0], 1.9, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "pulse", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [2.5, 2.5, 0.1], "svgMarkup": svg_m}],
        }

    if "phân tử" in low and any(k in low for k in ("bê tông", "concrete", "vỏ trái đất", "crust")):
        svg_m = chosen_svg or svg_concrete_molecule_cutaway()
        return {
            "id": oid, "label": label, "position": [pos[0], 1.9, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "float", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [2.5, 2.5, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("ô che", "dù", "umbrella", "parasol")):
        # Real 3D striped beach umbrella (tilted wood pole + scalloped bright red/white canopy!)
        parts = [
            {"id": f"{oid}_pole", "shape": "cylinder", "position": [0.0, 1.45, 0.0], "rotation": [0.0, 0.0, 0.08], "scale": [0.12, 2.9, 0.12], "color": "#B45309"},
            {"id": f"{oid}_canopy", "shape": "cone", "position": [-0.1, 2.85, 0.0], "rotation": [0.0, 0.0, 0.08], "scale": [3.2, 0.95, 3.2], "color": "#EF4444", "surface": {"pattern": "striped_awning", "baseColor": "#EF4444", "accentColor": "#FFFBEB", "scale": 2.0}},
            {"id": f"{oid}_finial", "shape": "sphere", "position": [-0.14, 3.36, 0.0], "scale": [0.22, 0.22, 0.22], "color": "#FACC15"},
        ]
        return {"id": oid, "label": label, "position": pos, "rotation": [0.0, 0.0, 0.0], "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim, "parts": parts}

    if any(k in low for k in ("cây dừa", "palm", "dừa")):
        svg_m = chosen_svg or svg_palm_tree()
        return {
            "id": oid, "label": label, "position": [pos[0], 0.0, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim, "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 2.4, 0.0], "scale": [3.6, 4.8, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("ghế bãi biển", "ghế tắm nắng", "tắm nắng", "ghế nằm", "beach chair", "lounger", "sunbed", "khăn tắm")):
        svg_m = chosen_svg or svg_beach_chair()
        return {
            "id": oid, "label": label, "position": pos, "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim, "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.95, 0.0], "scale": [2.2, 1.9, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("đồng hồ", "bấm giờ", "stopwatch", "timer", "5 giây", "clock")):
        svg_m = chosen_svg or svg_stopwatch()
        return {
            "id": oid, "label": label, "position": [pos[0], 1.85, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "pulse", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [1.85, 1.85, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("ozone", "ô-zôn", "trái đất", "earth", "khí quyển", "hành tinh", "planet")):
        svg_m = chosen_svg or svg_ozone_earth()
        return {
            "id": oid, "label": label, "position": [pos[0], 2.2, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "float", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [2.6, 2.6, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("o2", "oxy", "oxygen", "phân tử", "nguyên tử", "molecule", "atom")):
        svg_m = chosen_svg or svg_oxygen_molecule()
        return {
            "id": oid, "label": label, "position": [pos[0], 2.1, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "float", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [2.0, 2.0, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("bốc hơi", "hơi nước", "vapor", "steam", "evaporat", "khói", "sương mù")):
        svg_m = chosen_svg or svg_vapor_cloud()
        return {
            "id": oid, "label": label, "position": [pos[0], 2.2, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "float", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [2.2, 2.0, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("h2o", "hydro", "phân tử nước", "water molecule")):
        svg_m = chosen_svg or svg_water_molecule()
        return {
            "id": oid, "label": label, "position": [pos[0], 2.0, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "float", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [2.0, 2.0, 0.1], "svgMarkup": svg_m}],
        }

    is_vehicle = any(k in low for k in ("xe", "ô tô", "car", "truck", "bus", "động cơ đốt"))
    if any(k in low for k in ("tòa nhà", "chọc trời", "skyscraper", "building", "bê tông", "concrete", "đập", "dam")) or (
        not is_vehicle and any(k in low for k in ("cầu", "bridge"))
    ):
        if any(k in low for k in ("vỡ", "sụp", "bụi", "bê tông", "crumble", "concrete")):
            svg_m = chosen_svg or svg_crumbling_skyscraper()
            return {
                "id": oid, "label": label, "position": [pos[0], 0.0, pos[2]], "rotation": [0.0, 0.0, 0.0],
                "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "crumble", "svgMarkup": svg_m,
                "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 2.3, 0.0], "scale": [3.2, 4.4, 0.1], "svgMarkup": svg_m}],
            }
        # Real 3D cel-shaded skyscraper with glowing glass tile pattern
        parts = [
            {"id": f"{oid}_tower", "shape": "box", "position": [0.0, 2.8, 0.0], "scale": [1.9, 5.6, 1.7], "color": "#64748B", "surface": {"pattern": "tiles", "baseColor": "#64748B", "accentColor": "#BAE6FD", "scale": 1.6}},
            {"id": f"{oid}_roof", "shape": "rounded_box", "position": [0.0, 5.75, 0.0], "scale": [1.5, 0.35, 1.3], "color": "#334155"},
            {"id": f"{oid}_spire", "shape": "cylinder", "position": [0.0, 6.4, 0.0], "scale": [0.1, 1.1, 0.1], "color": "#FACC15"},
        ]
        return {"id": oid, "label": label, "position": pos, "rotation": [0.0, 0.0, 0.0], "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim, "parts": parts}

    if any(k in low for k in ("mặt trời", "sun", "tia uv", "cực tím", "chớp", "lightning", "flash")):
        svg_m = chosen_svg or svg_uv_sun()
        return {
            "id": oid, "label": label, "position": [pos[0], 3.4, -4.5], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "pulse", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [2.2, 2.2, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("vỏ trái đất", "crust", "nứt", "ground", "đất", "lõi")):
        svg_m = chosen_svg or svg_earth_crust_cutaway()
        return {
            "id": oid, "label": label, "position": [pos[0], 1.4, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "crumble", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [3.0, 2.6, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("máy bay", "airplane", "plane", "cánh", "động cơ phản lực", "jet")):
        svg_m = chosen_svg or svg_airplane_silhouette()
        return {
            "id": oid, "label": label, "position": [pos[0], 2.9, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "float", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [2.8, 2.4, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("xe", "ô tô", "car", "truck", "bus", "động cơ đốt")):
        svg_m = chosen_svg or (svg_car_stalled_on_overpass() if any(k in low for k in ("cầu vượt", "overpass", "bridge")) else svg_car_silhouette("#EF4444"))
        return {
            "id": oid, "label": label, "position": [pos[0], 0.0, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim, "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 1.1, 0.0], "scale": [2.8, 2.2, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("cà phê", "coffee", "cốc", "ly", "cup", "trà", "phở")):
        svg_m = chosen_svg or svg_coffee_cup()
        return {
            "id": oid, "label": label, "position": [pos[0], 0.9, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "float", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.5, 0.0], "scale": [1.8, 1.8, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("thí nghiệm", "ống nghiệm", "flask", "beaker", "lab", "hóa chất")):
        svg_m = chosen_svg or svg_lab_flask()
        return {
            "id": oid, "label": label, "position": [pos[0], 0.0, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "pulse", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 1.25, 0.0], "scale": [2.0, 2.2, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("gươm", "kiếm", "thuận thiên", "sword", "blade")):
        svg_m = chosen_svg or svg_glowing_sword()
        return {
            "id": oid, "label": label, "position": [pos[0], 1.75, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "float", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [2.2, 2.5, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("rùa", "kim quy", "turtle", "tortoise")):
        svg_m = chosen_svg or svg_golden_turtle()
        return {
            "id": oid, "label": label, "position": [pos[0], 0.0, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "float", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 1.1, 0.0], "scale": [2.9, 2.4, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("thuyền", "đò", "tàu gỗ", "sampan", "boat", "lưới", "kéo lưới")):
        svg_m = chosen_svg or svg_wooden_dragon_boat()
        return {
            "id": oid, "label": label, "position": [pos[0], 0.0, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "float", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 1.15, 0.0], "scale": [3.4, 2.4, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("lán trại", "trại", "lều", "đèn lồng", "lantern", "camp", "tent", "đình", "chùa", "cung điện", "hoàng cung")):
        svg_m = chosen_svg or svg_historical_camp_or_lantern()
        return {
            "id": oid, "label": label, "position": [pos[0], 0.0, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim, "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 1.5, 0.0], "scale": [3.2, 3.0, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("núi", "rừng", "mountain", "forest", "tre", "bamboo", "cây xanh")):
        parts = [
            {"id": f"{oid}_m1", "shape": "cone", "position": [-0.5, 1.9, -0.4], "scale": [2.2, 3.8, 2.2], "color": "#15803D"},
            {"id": f"{oid}_m2", "shape": "cone", "position": [0.7, 1.4, 0.2], "scale": [1.7, 2.8, 1.7], "color": "#166534"},
        ]
        return {"id": oid, "label": label, "position": pos, "rotation": [0.0, 0.0, 0.0], "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim, "parts": parts}

    if any(k in low for k in ("màn hình", "screen", "monitor", "radar", "biểu đồ", "nhiệt", "dashboard", "bảng")):
        svg_m = chosen_svg or svg_science_monitor(accent)
        return {
            "id": oid, "label": label, "position": [pos[0], 0.0, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim, "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 1.45, 0.0], "scale": [2.4, 2.2, 0.1], "svgMarkup": svg_m}],
        }

    if any(k in low for k in ("bàn", "desk", "table", "quầy", "counter")):
        parts = [
            {"id": f"{oid}_top", "shape": "rounded_box", "position": [0.0, 0.96, 0.0], "scale": [2.4, 0.18, 1.1], "color": "#92400E"},
            {"id": f"{oid}_l1", "shape": "cylinder", "position": [-1.0, 0.48, 0.0], "scale": [0.14, 0.96, 0.14], "color": "#451A03"},
            {"id": f"{oid}_l2", "shape": "cylinder", "position": [1.0, 0.48, 0.0], "scale": [0.14, 0.96, 0.14], "color": "#451A03"},
        ]
        return {"id": oid, "label": label, "position": pos, "rotation": [0.0, 0.0, 0.0], "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim, "parts": parts}

    if any(k in low for k in ("cửa sổ", "window", "cổng", "arch", "gate")):
        parts = [
            {"id": f"{oid}_arch", "shape": "arch", "position": [0.0, 0.0, 0.0], "scale": [2.4, 3.0, 0.45], "color": primary},
        ]
        return {"id": oid, "label": label, "position": pos, "rotation": [0.0, 0.0, 0.0], "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim, "parts": parts}

    if any(k in low for k in ("khói", "hơi", "mây", "cloud", "vapor", "steam")):
        svg_m = chosen_svg or svg_vapor_cloud()
        return {
            "id": oid, "label": label, "position": [pos[0], 2.5, pos[2]], "rotation": [0.0, 0.0, 0.0],
            "scale": [scale_val, scale_val, scale_val], "visible": True, "animation": anim if anim != "none" else "float", "svgMarkup": svg_m,
            "parts": [{"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [2.4, 2.0, 0.1], "svgMarkup": svg_m}],
        }

    # Final clean fallback: AI SVG (if available) OR clean geometric cel-shaded emblem — NEVER a plinth + text card!
    svg_m = chosen_svg or svg_stylized_emblem_fallback(primary, accent)
    return {
        "id": oid,
        "label": label,
        "position": [pos[0], 1.5, pos[2]],
        "rotation": [0.0, 0.0, 0.0],
        "scale": [scale_val, scale_val, scale_val],
        "visible": True,
        "animation": anim if anim != "none" else "float",
        "svgMarkup": svg_m,
        "parts": [
            {"id": f"{oid}_svg", "shape": "plane_svg", "position": [0.0, 0.0, 0.0], "scale": [1.8, 1.8, 0.1], "svgMarkup": svg_m}
        ],
    }


def default_scenery_props_for_ground_type(ground_type: str) -> List[str]:
    """Supplies authentic real-world props (NOT zone-name text signs!) when a zone lacks explicit props."""
    if ground_type == "beach_sand_ocean":
        return ["Ô che nắng bãi biển", "Cây dừa nhiệt đới", "Ghế bãi biển"]
    if ground_type == "asphalt_city":
        return ["Tòa nhà chọc trời", "Xe ô tô thành phố"]
    if ground_type == "space_void":
        return ["Trái đất tầng Ozone", "Phân tử O2"]
    if ground_type == "cracked_earth":
        return ["Vỏ trái đất nứt vỡ", "Tòa nhà bê tông vỡ vụn"]
    if ground_type == "lab_floor":
        return ["Màn hình phân tích", "Bình thí nghiệm"]
    if ground_type == "wood_interior":
        return ["Bàn gỗ ấm áp", "Cốc cà phê nóng"]
    if ground_type == "water_lake":
        return ["Thuyền gỗ trên hồ"]
    if ground_type == "forest_grass":
        return ["Núi rừng xanh"]
    if ground_type == "historic_courtyard":
        return ["Lán trại và đèn lồng"]
    return ["Màn hình phân tích", "Bàn gỗ"]


def extract_visual_prop_hints_from_text(text: str) -> List[str]:
    """Extracts concrete visual prop/object phrases from freeform `visual_prompt` or `description`."""
    low = str(text or "").lower()
    if not low.strip():
        return []
    catalog = (
        (("gươm thần", "thanh gươm", "kiếm", "thuận thiên", "sword"), "Thanh gươm phát sáng"),
        (("rùa vàng", "kim quy", "rùa khổng lồ", "turtle"), "Rùa Vàng nổi lên mặt nước"),
        (("thuyền rồng", "thuyền", "dạo thuyền", "đò", "boat"), "Thuyền rồng vàng trên hồ"),
        (("kéo lưới", "tấm lưới", "lưới"), "Thuyền kéo lưới trên sông"),
        (("lán trại", "trại", "lều", "camp"), "Lán trại nghĩa quân"),
        (("núi rừng", "lam sơn", "rừng", "mountain", "forest"), "Núi rừng hùng vĩ"),
        (("cung điện", "hoàng cung", "triều đình", "đình", "chùa", "palace", "temple"), "Cung điện cổ trang"),
        (("đèn lồng", "đèn dầu", "lantern"), "Đèn lồng cổ"),
        (("ô tô", "xe hơi", "cầu vượt"), "Ô tô trên cầu vượt"),
        (("tòa nhà", "bê tông"), "Tòa nhà bê tông"),
        (("bãi biển", "ô che", "cây dừa"), "Cây dừa nhiệt đới"),
        (("máy bay", "cánh"), "Máy bay phản lực"),
        (("phòng thí nghiệm", "bình thí nghiệm", "ống nghiệm"), "Bình thí nghiệm"),
    )
    out: List[str] = []
    for kws, label in catalog:
        if any(kw in low for kw in kws) and label not in out:
            out.append(label)
        if len(out) >= 3:
            break
    return out


# ---------------------------------------------------------------------------
# 5. Optional Disk-Cached Gemini Visual Art Compiler (Flat-Cartoon SVG ONLY!)
# ---------------------------------------------------------------------------


def _cache_key_for_props(topic: str, prop_names: List[str]) -> str:
    raw = json.dumps({"topic": topic.strip().lower(), "props": sorted(p.strip().lower() for p in prop_names)}, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def _asset_cache_key(asset_kind: str, description: str, palette: Dict[str, str]) -> str:
    """Stable per-asset cache key: kind + visual description + normalized palette."""
    canonical = {
        "kind": str(asset_kind or "prop").strip().lower(),
        "description": " ".join(str(description or "").casefold().split()),
        "palette": dict(sorted(normalize_palette_to_dict(palette).items())),
        "style": "cinematic-hybrid-ink-18181d-v2",
    }
    raw = json.dumps(canonical, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _asset_cache_path(asset_kind: str, description: str, palette: Dict[str, str]) -> Path:
    return VISUAL_CACHE_DIR / f"asset_{_asset_cache_key(asset_kind, description, palette)}.json"


def _is_quality_svg(svg_markup: Optional[str], asset_kind: str = "prop") -> bool:
    """Accept only well-formed, visibly drawn SVGs; text labels cannot pass as artwork."""
    if not svg_markup:
        return False
    try:
        root = ET.fromstring(svg_markup)
    except (ET.ParseError, ValueError):
        return False
    if root.tag.rsplit("}", 1)[-1].lower() != "svg":
        return False
    if any(el.tag.rsplit("}", 1)[-1].lower() == "text" for el in root.iter()):
        return False
    view_box = next((v for k, v in root.attrib.items() if k.lower() == "viewbox"), "")
    values = re.findall(r"[-+]?\d+(?:\.\d+)?", view_box)
    if len(values) != 4:
        return False
    try:
        if float(values[2]) <= 0 or float(values[3]) <= 0:
            return False
    except ValueError:
        return False

    visual_tags = {"path", "circle", "ellipse", "rect", "polygon", "polyline", "line"}
    non_rendered_containers = {"defs", "clippath", "mask", "pattern", "lineargradient", "radialgradient", "symbol", "filter"}
    rendered_elements: List[ET.Element] = []

    def _collect_rendered(node: ET.Element) -> None:
        tag = node.tag.rsplit("}", 1)[-1].lower()
        if tag in non_rendered_containers:
            return
        rendered_elements.append(node)
        for child in list(node):
            _collect_rendered(child)

    _collect_rendered(root)
    geometry: List[ET.Element] = []
    complex_paths = 0
    for el in rendered_elements:
        tag = el.tag.rsplit("}", 1)[-1].lower()
        if tag not in visual_tags:
            continue
        if tag == "path":
            d = el.attrib.get("d", "")
            if len(d) >= 30 and len(re.findall(r"[MmLlHhVvCcSsQqTtAaZz]", d)) >= 5:
                complex_paths += 1
        geometry.append(el)
    if asset_kind == "zone_bg":
        # Scene plates need actual layered artwork, not a generic icon, UI, chart, or
        # monitor. Text is rejected above; reject six-sided polygon motifs as well.
        for el in geometry:
            if el.tag.rsplit("}", 1)[-1].lower() != "polygon":
                continue
            pts = re.findall(r"[-+]?\d+(?:\.\d+)?\s*,\s*[-+]?\d+(?:\.\d+)?", el.attrib.get("points", ""))
            if len(pts) == 6:
                return False
        rich_geometry = sum(el.tag.rsplit("}", 1)[-1].lower() in {"path", "polygon"} for el in geometry)
        return len(geometry) >= 25 and rich_geometry >= 12 and complex_paths >= 4
    # Audit A2 preventive prop gate: transparent props must NEVER contain an opaque
    # full-canvas background rectangle/ellipse (e.g. solid `#090d16`) or root background.
    root_style = str(root.attrib.get("style") or "").lower()
    if "background" in root_style and "transparent" not in root_style and "none" not in root_style:
        return False
    if _prop_has_opaque_full_canvas_background(root, geometry, values):
        return False
    # Multiple primitives or one sufficiently detailed path; a lone box/circle is a placeholder.
    return len(geometry) >= 3 or (len(geometry) >= 1 and complex_paths >= 1)


def _svg_paint_is_opaque(value: Optional[str]) -> bool:
    # SVG default fill is black when the attribute is omitted.
    if value is None:
        return True
    low = str(value).strip().lower()
    if not low or low in {"none", "transparent"}:
        return False
    if "rgba(" in low and re.search(r",\s*0(?:\.0+)?\s*\)", low):
        return False
    return True


def _prop_has_opaque_full_canvas_background(
    root: ET.Element,
    geometry: List[ET.Element],
    viewbox_values: List[str],
) -> bool:
    try:
        vb_x, vb_y, vb_w, vb_h = (float(v) for v in viewbox_values)
    except (TypeError, ValueError):
        return False
    if vb_w <= 0 or vb_h <= 0:
        return False

    def _f(el: ET.Element, name: str, default: float = 0.0) -> float:
        raw = el.attrib.get(name)
        if raw is None:
            return default
        try:
            return float(re.findall(r"[-+]?\d+(?:\.\d+)?", str(raw))[0])
        except (ValueError, IndexError):
            return default

    def _opaque(el: ET.Element) -> bool:
        for attr in ("opacity", "fill-opacity"):
            if attr in el.attrib:
                try:
                    if float(re.findall(r"[-+]?\d+(?:\.\d+)?", el.attrib[attr])[0]) <= 0.05:
                        return False
                except (ValueError, IndexError):
                    pass
        style = str(el.attrib.get("style") or "").lower()
        if "fill:none" in style.replace(" ", "") or "opacity:0" in style.replace(" ", ""):
            return False
        return _svg_paint_is_opaque(el.attrib.get("fill"))

    for el in geometry:
        tag = el.tag.rsplit("}", 1)[-1].lower()
        fill = str(el.attrib.get("fill") or "").strip().lower()
        if tag == "rect":
            x, y = _f(el, "x", 0.0), _f(el, "y", 0.0)
            w, h = _f(el, "width", 0.0), _f(el, "height", 0.0)
            covers_w = w >= vb_w * 0.92
            covers_h = h >= vb_h * 0.92
            starts_top = x <= vb_x + vb_w * 0.08 and y <= vb_y + vb_h * 0.08
            if covers_w and covers_h and starts_top and _opaque(el):
                return True
            if fill in {"#090d16", "090d16"} and w * h >= vb_w * vb_h * 0.5:
                return True
        elif tag == "ellipse":
            cx, cy = _f(el, "cx", 0.0), _f(el, "cy", 0.0)
            rx, ry = _f(el, "rx", 0.0), _f(el, "ry", 0.0)
            if rx >= vb_w * 0.46 and ry >= vb_h * 0.46 and _opaque(el):
                return True
        elif tag == "path":
            # Catch a single giant background path filled with the bad solid color.
            if fill in {"#090d16", "090d16"}:
                d = str(el.attrib.get("d") or "")
                if len(d) > 20 and ("h" in d.lower() or "v" in d.lower() or "z" in d.lower()):
                    return True
    return False


def _quarantine_bad_prop_cache(path: Path, reason: str) -> Optional[Path]:
    """Moves an invalid `kind:"prop"` cache JSON to `/tmp/ytbshorts_bad_prop_cache`."""
    try:
        backup_dir = BAD_PROP_CACHE_BACKUP_DIR
        backup_dir.mkdir(parents=True, exist_ok=True)
        dest = backup_dir / path.name
        if dest.exists():
            dest = backup_dir / f"{path.stem}_{int(time.time() * 1000)}{path.suffix}"
        shutil.move(str(path), str(dest))
        logger.warning("Audit A2: prop cache lỗi (%s) đã chuyển backup %s → %s", reason, path, dest)
        return dest
    except Exception as exc:
        logger.error("Audit A2: không chuyển được prop cache lỗi %s: %s", path, exc)
        return None


def _read_svg_cache(path: Path, asset_kind: str = "prop") -> Optional[str]:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        svg = sanitize_svg_markup(data.get("svg") if isinstance(data, dict) else None)
        if svg and _is_quality_svg(svg, asset_kind=asset_kind):
            return svg
        reason = "opaque background/text/sparse SVG" if svg else "missing or malformed SVG markup"
        if asset_kind == "prop":
            _quarantine_bad_prop_cache(path, reason)
        return None
    except Exception as exc:
        if asset_kind == "prop":
            _quarantine_bad_prop_cache(path, f"unreadable JSON: {type(exc).__name__}")
        return None


def _write_svg_cache(asset_kind: str, description: str, palette: Dict[str, str], svg: str) -> None:
    if asset_kind == "prop" and not _is_quality_svg(svg, asset_kind="prop"):
        logger.warning("Audit A2: từ chối ghi prop cache không đạt chuẩn trong suốt/chất lượng: %r", description)
        raise ValueError(f"Refusing to cache invalid/opaque prop SVG for {description!r}")
    path = _asset_cache_path(asset_kind, description, palette)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        tmp.write(json.dumps({"kind": asset_kind, "description": description, "svg": svg}, ensure_ascii=False))
        temp_path = Path(tmp.name)
    os.replace(temp_path, path)


def load_cached_visual_svgs(
    topic: str,
    prop_names: List[str],
    palette: Optional[Dict[str, str]] = None,
    asset_kind: str = "prop",
) -> Dict[str, str]:
    """Loads per-asset hash entries and old batch-cache entries for backward compatibility."""
    if not prop_names:
        return {}
    clean_palette = normalize_palette_to_dict(palette or {})
    out: Dict[str, str] = {}
    for name in prop_names:
        if not isinstance(name, str) or not name.strip():
            continue
        cached = _read_svg_cache(_asset_cache_path(asset_kind, name, clean_palette), asset_kind=asset_kind)
        if cached:
            out[name.strip().lower()] = cached

    # Read the former grouped cache format while old deployments transition to item hashes.
    legacy_name = f"vis_{_cache_key_for_props(topic, prop_names)}.json"
    for root in (LEGACY_VISUAL_CACHE_DIR, VISUAL_CACHE_DIR):
        path = root / legacy_name
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for key, raw in data.items():
                    safe = sanitize_svg_markup(raw) if isinstance(raw, str) else None
                    if safe and _is_quality_svg(safe, asset_kind=asset_kind):
                        out.setdefault(str(key).strip().lower(), safe)
        except Exception:
            continue
    return out


def _decode_gemini_svg_map(raw_text: str, requested_names: List[str]) -> Dict[str, str]:
    text = str(raw_text or "").strip()
    text = re.sub(r"^```(?:json|svg)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = None
        # Gemini occasionally wraps one SVG in prose despite responseMimeType.
        if len(requested_names) == 1 and "<svg" in text.lower():
            return {requested_names[0].lower(): text}
        # Salvage individual JSON string values without accepting malformed markup as valid.
        salvaged: Dict[str, str] = {}
        for match in re.finditer(r'"([^"\n]+)"\s*:\s*("(?:\\.|[^"\\])*")', text):
            try:
                salvaged[match.group(1).strip().lower()] = json.loads(match.group(2))
            except json.JSONDecodeError:
                continue
        return salvaged
    if not isinstance(parsed, dict):
        return {requested_names[0].lower(): text} if len(requested_names) == 1 and "<svg" in text.lower() else {}
    return {str(k).strip().lower(): str(v) for k, v in parsed.items() if isinstance(v, str)}


def _http_error_details(exc: BaseException) -> Tuple[Optional[int], str]:
    resp = getattr(exc, "response", None)
    status = getattr(resp, "status_code", None)
    body = ""
    try:
        if resp is not None and hasattr(resp, "text"):
            body = " ".join(str(resp.text or "").split())[:280]
    except Exception:
        body = ""
    return status, body


async def compile_visual_svgs_with_gemini_cached(
    topic: str,
    prop_names: List[str],
    gemini_api_key: str,
    timeout_sec: float = 20.0,
    *,
    palette: Optional[Dict[str, str]] = None,
    asset_kind: str = "prop",
    diagnostics: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, str]:
    """
    When `GEMINI_API_KEY` is configured, compiles crisp flat-cartoon transparent SVG vector art
    for custom props (strictly forbidding `<text>` signboards!) and caches results by SHA-256 hash.
    """
    clean_names = list(dict.fromkeys(p.strip() for p in prop_names if isinstance(p, str) and p.strip()))
    if not clean_names or not gemini_api_key:
        return {}

    clean_palette = normalize_palette_to_dict(palette or {})
    cached = load_cached_visual_svgs(topic, clean_names, clean_palette, asset_kind)
    missing = [name for name in clean_names if name.lower() not in cached]
    url = GEMINI_GENERATE_CONTENT_URL
    result = dict(cached)

    async def request_svg_map(names: List[str], retry: bool = False) -> Dict[str, str]:
        is_scene = asset_kind == "zone_bg"
        detail_instruction = (
            ("RETRY: Previous scene did not pass validation. Build a full layered architectural illustration with at least 25 drawn shapes, including at least 4 detailed paths.\n"
             if is_scene else "RETRY: Previous prop was too sparse. Draw a recognizable layered object with at least 6 visible details.\n")
            if retry else ""
        )
        if is_scene:
            art_instruction = (
                "Create a full-bleed 9:16 cinematic illustrated environment plate, viewBox=\"0 0 360 640\". "
                "Use a clean 2.5D cel-shaded hybrid style, crisp ink outlines, clear shapes, atmospheric lighting, "
                "and the supplied palette. Build distinct sky, architecture, light/shadow, and ground depth layers. "
                "Use at least 25 drawn geometric elements and at least 4 detailed path elements. Keep the scene specific "
                "to the supplied description. Absolutely no text, letters, labels, logo, interface, monitor, chart, graph, "
                "lab grid, hexagon motif, foreground obstruction, or character.\n"
            )
        else:
            art_instruction = (
                "Draw each described prop as clean 2.5D cel-shaded hybrid artwork with a crisp #18181D outline, "
                "transparent background, viewBox=\"0 0 256 256\", and grounded object proportions. No text, label, logo, "
                "display plinth, script, or external URL. Each prop needs at least 3 visible geometric details.\n"
            )
        prompt = (
            "You are a production illustrator for a cohesive 2D/2.5D animated short.\n"
            f"Story context: {topic or 'use only the supplied scene descriptions'}. Asset type: {asset_kind}.\n"
            f"Palette: {json.dumps(clean_palette, ensure_ascii=False)}.\n"
            f"For every exact source description below, return a matching SVG. Descriptions: {json.dumps(names, ensure_ascii=False)}\n"
            f"{detail_instruction}{art_instruction}"
            "Return ONLY a JSON object; preserve each source description exactly as its key and put a complete SVG string as its value."
        )
        async with httpx.AsyncClient(timeout=timeout_sec) as client:
            resp = await client.post(
                url,
                headers={"x-goog-api-key": gemini_api_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2, "maxOutputTokens": 4096},
                },
            )
            resp.raise_for_status()
            text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            return _decode_gemini_svg_map(text, names)

    for offset in range(0, len(missing), 8):
        batch = missing[offset:offset + 8]
        try:
            generated = await request_svg_map(batch)
            invalid: List[str] = []
            for name in batch:
                raw_svg = generated.get(name.lower())
                safe = sanitize_svg_markup(raw_svg) if raw_svg else None
                if safe and _is_quality_svg(safe, asset_kind=asset_kind):
                    result[name.lower()] = safe
                    _write_svg_cache(asset_kind, name, clean_palette, safe)
                else:
                    invalid.append(name)
            # One quality-focused retry for malformed, text-only, or sparse SVGs.
            if invalid:
                retried = await request_svg_map(invalid, retry=True)
                for name in invalid:
                    safe = sanitize_svg_markup(retried.get(name.lower()))
                    if safe and _is_quality_svg(safe, asset_kind=asset_kind):
                        result[name.lower()] = safe
                        _write_svg_cache(asset_kind, name, clean_palette, safe)
        except Exception as exc:
            # Never log request details that could contain credentials.
            _status, _body = _http_error_details(exc)
            _msg = " ".join(str(exc).split())[:240]
            logger.warning(
                "Gemini Visual Art Compiler skipped batch=%s asset_kind=%s: %s%s body=%r (%s)",
                batch[:4], asset_kind, type(exc).__name__,
                f" HTTP {_status}" if _status else " (no HTTP response)",
                _body, _msg,
            )
            if diagnostics is not None:
                diagnostics.append({
                    "batch": batch,
                    "assetKind": asset_kind,
                    "errorType": type(exc).__name__,
                    "httpStatus": _status,
                    "message": _msg,
                    "body": _body,
                })
    return result
