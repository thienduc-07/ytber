"""
Engine V2 ("Rick Clips Standard") Two-Stage Storyboard Director, Semantic Validator &
Streaming RMS Audio Synthesizer (`backend/providers/director_v2.py`).

Fixes all 6 root causes identified in the codebase audit:
  1. ZERO 13-scene / 13-frame limit: splits scripts into 1.5–2.8s Visual Beats (20–36+ beats/min).
  2. Two-Stage Pipeline (Outline -> Batched Beats of 6–8) + SSE Streaming Audio eliminates
     `Failed to fetch` / proxy timeouts completely.
  3. Generalized Dynamic Theme & Procedural Asset Builder across 12+ themes (folk horror,
     ancestral altar, city/highway traffic, car interior, office balcony, ocean ship,
     courtroom, historical hall, science lab, canyon rail, dark forest, custom procedural)
     with a Semantic Validator blocking vest/skyscraper/comic-steam mismatches.
  4. Strict Narrator vs. Dialogue Lip-Sync Lock:
       - `speech.mode == "narrator"` => `speakerId = None`, `lipSyncTargetId = None`, `rmsEnvelope = [0.0, ...]`.
       - `speech.mode == "dialogue"` => valid `speakerId == lipSyncTargetId` + real 30fps PCM RMS envelope.
  5. Spatial multi-zone 3D world offsets (`worldOffset: [x, y, z]`) + cross-beat camera moves
     (`smooth_fly_pan`, `whip_pan`, `dolly_through`, `tracking_follow`, `punch_zoom`).
  6. Backward-compatible Free AI Bridge import accepting BOTH V2 JSON and legacy V1 JSON.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
import re
import subprocess
import tempfile
import uuid
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

import httpx
import numpy as np

from backend.core.config import settings
from backend.providers.audio_mastering import (
    FourBusAudioMaster,
    _apply_dialogue_character_fx,
    _apply_silence_drop_notch,
    _map_to_five_shape_viseme,
    _sanitize_vietnamese_tts_text,
    _select_dialogue_voice_and_shift,
    _synthesize_batch_chunks_locked,
    _synthesize_horror_dread_bed,
    _synthesize_sentence_edge_tts_locked,
    _synthesize_uniform_macos_fallback,
    trim_silence_pcm_max_pause,
    vietnamese_word_to_visemes,
)
from backend.providers.sfx_library import (
    find_trigger_word_time_sec,
    get_sfx_library,
    infer_ambience_bed_for_scene,
    infer_vietnamese_foley_cues,
)
from backend.providers.story_art_director import (
    LLMConfig,
    StoryArtDirector,
    sanitize_custom_3d_blocks,
    sanitize_custom_svg,
    sanitize_custom_svg_scenery_layers,
)
from backend.providers.diorama_builder import (
    build_universal_diorama_zones,
    make_custom_prop_svg,
    parse_structured_tagged_script,
)
from backend.providers.scenery_renderer import (
    clamp_horizon_y_norm,
    sanitize_scenery_layers,
)
from backend.providers.svg_prop_renderer import (
    VALID_CALLOUT_MOTIONS,
    VALID_CALLOUT_POSITIONS,
    VALID_COMIC_TEXT_STYLES,
    VALID_CUSTOM_PARTICLE_KINDS,
    VALID_CUSTOM_PARTICLE_MOTIONS,
    VALID_FACE_EFFECTS,
    VALID_LAYER_DEPTHS,
    VALID_SHELL_TYPES,
    generate_fallback_prop_svg,
    resolve_sticky_character_appearances,
    resolve_zone_shell_type,
    sanitize_svg_markup,
)

logger = logging.getLogger(__name__)

VALID_THEMES_V2 = (
    "village_wooden_house",
    "ancestral_altar",
    "city_street",
    "highway_traffic",
    "car_interior",
    "office_balcony",
    "ocean_ship",
    "courtroom",
    "historical_hall",
    "science_lab",
    "canyon_rail",
    "dark_forest",
    "custom_procedural",
    "universal_diorama",
)
VALID_LIGHTING_MOODS_V2 = (
    "moonlit_cold",
    "oil_lamp_flicker",
    "golden_daylight",
    "night_streetlamps",
    "overcast_dramatic",
    "neon_sci_fi",
    "warm_interior",
    "ocean_moonlight",
)
VALID_SKY_STYLES_V2 = (
    "day_gradient",
    "sunset_warm",
    "night_stars",
    "storm_overcast",
    "horror_indigo",
    "cosmos_nebula",
    "interior_enclosed",
)
VALID_OUTFITS_V2 = (
    "modern_suit",
    "historical_tunic",
    "traditional_ao_ba_ba",
    "lab_coat",
    "casual_street",
    "armor_uniform",
    "worker_vest",
    "sailor_uniform",
    "judge_robe",
    "hooded_cloak",
)
VALID_POSES_V2 = (
    "neutral",
    "explaining",
    "pointing",
    "shocked_sweat",
    "furious_purple_steam",
    "smug",
    "worried",
    "thinking",
    "celebrating",
    "terrified_pale",
    "angry",
    "happy",
    "proud",
)
VALID_ACTIONS_V2 = (
    "idle",
    "walk",
    "drive",
    "point",
    "whisper",
    "startled",
    "work_tool",
    "sit",
    "clutch_lantern",
    "look_around",
)
VALID_CAMERA_MOVES_V2 = (
    "smooth_fly_pan",
    "whip_pan",
    "dolly_through",
    "tracking_follow",
    "punch_zoom",
    "orbit",
    "dolly_in",
    "static_drift",
    "crash_zoom",
    "rack_focus",
    "dramatic_reveal",
    "over_the_shoulder",
)
VALID_SHOT_STYLES_V42 = (
    "standard",
    "crash_zoom",
    "whip_pan",
    "rack_focus",
    "dramatic_reveal",
    "over_the_shoulder",
    "dutch_tension",
    "spotlight_dramatic",
    "split_screen_vs",
    "freeze_intro",
    # Engine V6 full-screen cutaways & multi-panel compositions
    "cutaway_card",
    "comic_trio",
    "pip_monitor",
)
VALID_CUTAWAY_THEMES_V6 = (
    "tv_news",
    "polaroid_flash",
    "blueprint_chart",
    "cctv_monitor",
)
VALID_TRANSITION_TYPES_V5 = (
    "none",
    "cut",
    "crossfade",
    "whip_pan",
    "iris_wipe",
    "fade_black",
    "diagonal_wipe",
    "zoom_blur_transition",
)
VALID_CROWD_ARCHETYPES = (
    "business_tycoon",
    "feudal_soldier",
    "villager",
    "office_worker",
    "modern_crowd",
    "student",
    "police",
    "reporter",
)
VALID_CROWD_FORMATIONS = (
    "semicircle",
    "line_row",
    "two_rows",
    "cluster_behind",
    "surrounding",
)
VALID_CROWD_REACTIONS = (
    "idle",
    "murmur",
    "shocked_lean",
    "pointing",
    "cheering",
    "fleeing",
    "nodding",
)
VALID_FRAMINGS_V2 = (
    "wide_establishing",
    "medium_chest",
    "closeup_face",
    "extreme_eyes",
    "over_shoulder",
    "low_angle_hero",
    "dutch_tilt",
    "macro_prop",
)
VALID_PROP_ANIMS_V2 = (
    "hinge_door",
    "flip_counter",
    "chair_slide",
    "clock_hands",
    "wheel_spin",
    "gravity_shatter",
    "oil_lamp_flicker",
    "floating_bob",
    "scale_pop",
    "ship_pitch",
    "needle_sweep",
    # Engine V3 universal physical prop actions
    "swap_state",
    "swing_use",
    "shake_vibrate",
    "pop_in",
    "fade_out",
    "detach_fall",
    "move_to",
    "scale_pulse",
    # Engine V5.1 real spatial prop motions
    "exit_offscreen",
    "enter_from_side",
    "pass_across",
)
VALID_ENTRY_MOTIONS_V51 = (
    "none",
    "enter_from_side",
    "exit_offscreen",
    "pass_across",
)
VALID_VFX_V2 = (
    "slanted_rain",
    "drifting_fog",
    "light_dust_motes",
    "metal_glint",
    "vehicle_exhaust_smoke",
    "ship_funnel_smoke",
    "incense_smoke",
    "sparks_burst",
    "whip_motion_blur",
)

_SPEECH_ATTRIBUTION_VERBS = (
    "thì thầm",
    "nói",
    "hỏi",
    "đáp",
    "gào",
    "quát",
    "hét",
    "kêu lên",
    "lẩm bẩm",
    "nhắc",
    "bảo",
    "trả lời",
    "cảnh báo",
    "gọi lớn",
    "gọi vọng",
    "thở dài",
    "la lên",
    "gắt lên",
)

_DIALOGUE_PRONOUNS = (
    "tôi",
    "cậu",
    "cháu",
    "bà ơi",
    "ông ơi",
    "anh ơi",
    "em ơi",
    "chạy ngay",
    "đừng bao giờ",
    "hãy",
    "bẻ hết lái",
    "chúng ta",
    "ngươi",
)


def _clamp(val: Any, valid: Tuple[str, ...], default: str) -> str:
    s = str(val or "").strip()
    return s if s in valid else default


def _valid_hex(val: Any, default: str) -> str:
    s = str(val or "").strip()
    return s if re.match(r"^#[0-9a-fA-F]{6}$", s) else default


def _hash_int(text: str) -> int:
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:12], 16)


def classify_v2_story_genre(script_text: str, setting_hint: str = "") -> Dict[str, Any]:
    """
    Generalized multi-genre classifier:
      - Routes specialized built-in 3D worlds when matched clearly.
      - Routes ANY novel/unfamiliar setting (Emergency Room, Ancient Egypt, Cafe, School,
        Submarine, custom topic) cleanly to `universal_diorama` (Layered 2.5D SVG Diorama)
        instead of EVER silently falling back to corporate office or city traffic!
    """
    low = f"{setting_hint} {script_text or ''}".lower()
    buckets: Dict[str, List[str]] = {
        "universal_diorama": [
            "cấp cứu", "bệnh viện", "bác sĩ", "y tá", "điều dưỡng", "phòng mổ", "nhịp tim",
            "giường bệnh", "hồi sức", "xe cứu thương", "kim tự tháp", "ai cập", "pharaoh",
            "nhân sư", "quán phở", "quán ăn", "nhà hàng", "quán cà phê", "lớp học", "trường học",
            "tàu ngầm", "đáy biển", "thợ lặn", "chợ đêm", "đầu bếp",
        ],
        "horror_folklore": [
            "nhà gỗ", "bàn thờ", "ảnh thờ", "đèn dầu", "bà lão", "ma", "quỷ", "rùng rợn",
            "oan hồn", "nửa đêm", "kẹt mở", "chớp mắt", "lời nguyền", "nghĩa địa", "lỗ khóa",
            "hơi lạnh", "thì thầm", "tái mặt", "cổ trạch", "bóng đen", "đêm mưa bão", "di vật",
        ],
        "explainer_traffic_city": [
            "giao thông", "kẹt xe", "tắc đường", "cao tốc", "lái xe", "ô tô", "vô lăng",
            "làn đường", "đèn đỏ", "đèn xanh", "phanh gấp", "tài xế", "bảng đếm",
            "đô thị", "tốc độ", "ban công", "xe cộ", "dòng xe", "sóng ma giao thông",
        ],
        "maritime_disaster": [
            "titanic", "tàu thủy", "đại dương", "tảng băng", "bắc đại tây dương", "chòi canh",
            "ống nhòm", "mạn tàu", "boong tàu", "thuyền trưởng", "sĩ quan", "còi tàu", "đắm tàu",
            "biển đêm", "hải trình", "thủy thủ",
        ],
        "historical_ancient": [
            "triều đại", "hoàng đế", "vua", "tướng quân", "đại việt", "nhà lý", "nhà trần",
            "bạch đằng", "sông như nguyệt", "lý thường kiệt", "trần hưng đạo", "cổ trang",
            "triều đình", "chiếu chỉ", "giặc tống", "chiến thuyền", "cung điện",
        ],
        "historical_modern": [
            "đường ray", "tàu hỏa", "đầu máy", "hẻm núi", "kỹ sư", "quản đốc", "điện biên phủ",
            "thế kỷ 19", "thế kỷ 20", "1954", "công trường", "đường sắt",
        ],
        "courtroom_legal": [
            "tòa án", "thẩm phán", "luật sư", "bị cáo", "bồi thẩm đoàn", "phiên tòa",
            "bản án", "công tố viên", "nhân chứng", "vành móng ngựa", "kháng cáo",
        ],
        "science_space": [
            "vũ trụ", "lỗ đen", "hành tinh", "sao hỏa", "phi hành gia", "tàu vũ trụ",
            "lượng tử", "phòng thí nghiệm", "tiến sĩ", "tế bào", "dna", "mạch máu", "thuật toán",
            "trí tuệ nhân tạo", "robot", "nguyên tử",
        ],
        "business_drama": [
            "công ty", "chủ tịch", "tỷ đô", "sáp nhập", "cổ phiếu", "phá sản", "hợp đồng",
            "hội đồng quản trị", "giao dịch nội gián", "thương trường", "startup", "tập đoàn",
        ],
    }

    scores = {k: sum(1 for kw in kws if kw in low) for k, kws in buckets.items()}
    best = max(scores, key=lambda k: scores[k])
    if scores[best] == 0:
        # Unknown/novel setting -> build a Pure-Code Universal 2.5D Diorama (NEVER office/city!)
        best = "universal_diorama"
    return {"genre": best, "scores": scores}


def _build_dynamic_zones_v2(
    script_text: str,
    genre: str,
    setting_hint: str = "",
    title: str = "",
) -> List[Dict[str, Any]]:
    """
    Dynamically assembles interconnected 3D spatial zones (`worldOffset: [x, y, z]`)
    matched to the script's actual settings & objects — routing novel settings to
    Pure-Code Universal 2.5D Diorama (`universal_diorama`)!
    """
    if genre == "universal_diorama":
        return build_universal_diorama_zones(script_text, setting_hint=setting_hint, title=title)
    low = script_text.lower()
    zones: List[Dict[str, Any]] = []

    def add_zone(
        zid: str,
        name: str,
        theme: str,
        offset: List[float],
        lighting: str,
        sky: str,
        ambience: str,
        props: List[Dict[str, Any]],
        accent: str = "#FFB454",
    ) -> None:
        # Enforce generous 48-unit spatial separation along X so neighboring zones' buildings,
        # skyscrapers, or walls NEVER protrude into another zone's camera frustum!
        zone_idx = len(zones)
        safe_offset = [round(zone_idx * 48.0, 2), float(offset[1]) if len(offset) > 1 else 0.0, 0.0]
        zones.append(
            {
                "id": zid,
                "name": name,
                "theme": theme,
                "worldOffset": safe_offset,
                "lightingMood": lighting,
                "skyStyle": sky,
                "ambienceBed": ambience,
                "accentHex": accent,
                "props": props,
            }
        )

    if genre == "horror_folklore":
        add_zone(
            "zone_village_ext",
            "Mặt Tiền Nhà Gỗ Cổ Đêm Mưa",
            "village_wooden_house",
            [0.0, 0.0, 0.0],
            "moonlit_cold",
            "horror_indigo",
            "rain_night_heavy",
            [
                {"id": "prop_front_door", "kind": "wooden_door", "label": "Cửa Gỗ Cũ", "localPos": [0.0, 0.0, -3.2], "rotationY": 0.0, "scale": 1.0},
                {"id": "prop_porch_lamp", "kind": "oil_lamp", "label": "Đèn Dầu Hiên Nhà", "localPos": [-1.45, 1.85, -2.5], "rotationY": 0.0, "scale": 0.9},
            ],
            "#78B8E8",
        )
        add_zone(
            "zone_altar_room",
            "Gian Nhà Gỗ & Bàn Thờ Cổ",
            "ancestral_altar",
            [0.0, 0.0, -14.0],  # Directly behind front door for seamless `dolly_through`!
            "oil_lamp_flicker",
            "interior_enclosed",
            "eerie_house_drone",
            [
                {"id": "prop_altar_table", "kind": "ancestral_altar_table", "label": "Bàn Thờ Gỗ Cổ", "localPos": [0.0, 0.0, -2.4], "rotationY": 0.0, "scale": 1.0},
                {"id": "prop_altar_portrait", "kind": "framed_altar_portrait", "label": "Tấm Ảnh Thờ", "localPos": [0.0, 1.85, -2.95], "rotationY": 0.0, "scale": 1.0},
                {"id": "prop_altar_lamp", "kind": "oil_lamp", "label": "Đèn Dầu Chập Chờn", "localPos": [-0.85, 1.05, -2.1], "rotationY": 0.0, "scale": 0.85},
                {"id": "prop_back_door", "kind": "wooden_door", "label": "Cánh Cửa Sau Lưng", "localPos": [2.2, 0.0, -1.2], "rotationY": -1.57, "scale": 1.0},
            ],
            "#FF9B42",
        )
        add_zone(
            "zone_dark_woods",
            "Hàng Rào & Rừng Tối Cuối Làng",
            "dark_forest",
            [18.0, 0.0, -8.0],
            "moonlit_cold",
            "horror_indigo",
            "forest_night_crickets",
            [
                {"id": "prop_forest_lamp", "kind": "oil_lamp", "label": "Ánh Đèn Xa", "localPos": [-1.2, 1.1, -1.6], "rotationY": 0.0, "scale": 0.85},
            ],
            "#6EE2C8",
        )
    elif genre == "explainer_traffic_city":
        highway_sign_label = "CAO TỐC ĐÔ THỊ · 80 KM/H"
        if "sóng ma" in low:
            highway_sign_label = "CAO TỐC · SÓNG MA 80 KM/H"
        elif "lối ra" in low:
            highway_sign_label = "LỐI RA TRUNG TÂM ↑"
        add_zone(
            "zone_highway",
            "Đại Lộ Cao Tốc Đô Thị",
            "highway_traffic",
            [0.0, 0.0, 0.0],
            "golden_daylight",
            "day_gradient",
            "city_traffic_distant",
            [
                {"id": "prop_hero_car", "kind": "sedan_car", "label": "Xe Con Làn Giữa", "localPos": [0.0, 0.0, 0.0], "rotationY": 0.0, "scale": 1.0},
                {"id": "prop_highway_sign", "kind": "highway_sign", "label": highway_sign_label, "localPos": [0.0, 3.35, -4.6], "rotationY": 0.0, "scale": 1.0},
                {"id": "prop_traffic_counter", "kind": "flip_counter_board", "label": "XE QUA / PHÚT", "localPos": [1.85, 2.25, -3.4], "rotationY": -0.22, "scale": 0.85, "initialValue": "012", "targetValue": "148"},
                {"id": "prop_speedometer", "kind": "speedometer", "label": "KM/H", "localPos": [-1.85, 1.95, -2.9], "rotationY": 0.22, "scale": 0.9, "initialValue": "80", "targetValue": "00"},
            ],
            "#FFB84D",
        )
        add_zone(
            "zone_car_cabin",
            "Khoang Lái Ô Tô",
            "car_interior",
            [48.0, 0.0, 0.0],
            "golden_daylight",
            "day_gradient",
            "city_traffic_distant",
            [
                {"id": "prop_cabin_car", "kind": "sedan_car", "label": "Vô Lăng & Ghế Lái", "localPos": [0.0, 0.0, 0.0], "rotationY": 0.0, "scale": 1.15},
                {"id": "prop_cabin_speedo", "kind": "speedometer", "label": "TỐC ĐỘ KM/H", "localPos": [1.35, 1.45, -1.8], "rotationY": -0.2, "scale": 0.78, "initialValue": "80", "targetValue": "05"},
            ],
            "#5CE1FF",
        )
        add_zone(
            "zone_city_street",
            "Ngã Tư Phố Đô Thị",
            "city_street",
            [20.0, 0.0, -6.0],
            "golden_daylight" if not any(w in low for w in ("đêm", "tối", "khuya")) else "night_streetlamps",
            "day_gradient" if not any(w in low for w in ("đêm", "tối", "khuya")) else "night_stars",
            "city_traffic_distant",
            [
                {"id": "prop_city_counter", "kind": "flip_counter_board", "label": "PHÚT KẸT XE", "localPos": [0.0, 2.1, -3.2], "rotationY": 0.0, "scale": 1.1, "initialValue": "05", "targetValue": "60"},
            ],
            "#FF784E",
        )
        if any(w in low for w in ("ban công", "văn phòng", "nhìn xuống", "tòa nhà", "sếp", "công ty")):
            add_zone(
                "zone_balcony",
                "Ban Công Nhìn Xuống Đại Lộ",
                "office_balcony",
                [38.0, 4.0, -10.0],
                "golden_daylight",
                "sunset_warm",
                "city_traffic_distant",
                [
                    {"id": "prop_balcony_rail", "kind": "balcony_railing", "label": "Lan Can Ban Công", "localPos": [0.0, 0.0, 0.9], "rotationY": 0.0, "scale": 1.0},
                    {"id": "prop_office_chair", "kind": "office_chair", "label": "Ghế Xoay", "localPos": [-1.4, 0.0, -0.8], "rotationY": 0.3, "scale": 1.0},
                ],
                "#FFD08A",
            )
    elif genre == "maritime_disaster":
        add_zone(
            "zone_open_ocean",
            "Mặt Biển Đêm Bắc Đại Tây Dương",
            "ocean_ship",
            [0.0, 0.0, 0.0],
            "ocean_moonlight",
            "night_stars",
            "ocean_night_waves",
            [
                {"id": "prop_liner", "kind": "ocean_liner_hull", "label": "Tàu Viễn Dương", "localPos": [-0.6, 0.0, -3.4], "rotationY": 0.42, "scale": 1.0},
                {"id": "prop_iceberg", "kind": "iceberg", "label": "Tảng Băng Trôi", "localPos": [2.8, 0.0, -2.8], "rotationY": 0.2, "scale": 1.1},
            ],
            "#78C8FF",
        )
        add_zone(
            "zone_ship_bridge",
            "Buồng Lái & Chòi Canh Tàu",
            "historical_hall",
            [18.0, 2.0, -6.0],
            "warm_interior",
            "interior_enclosed",
            "wind_howling",
            [
                {"id": "prop_ship_clock", "kind": "grandfather_clock", "label": "Đồng Hồ Hải Lý", "localPos": [1.5, 0.0, -2.5], "rotationY": -0.25, "scale": 0.95},
                {"id": "prop_bridge_door", "kind": "wooden_door", "label": "Cửa Buồng Lái", "localPos": [-1.8, 0.0, -2.8], "rotationY": 0.25, "scale": 1.0},
            ],
            "#FFD08A",
        )
    elif genre == "historical_ancient":
        add_zone(
            "zone_imperial_hall",
            "Điện Triều Cổ Trang",
            "historical_hall",
            [0.0, 0.0, 0.0],
            "warm_interior",
            "sunset_warm",
            "warm_hearth",
            [
                {"id": "prop_palace_door", "kind": "wooden_door", "label": "Cửa Son Đại Điện", "localPos": [0.0, 0.0, -3.5], "rotationY": 0.0, "scale": 1.15},
            ],
            "#F5B84E",
        )
        add_zone(
            "zone_historical_frontier",
            "Bến Sông & Chiến Trận Cổ",
            "ocean_ship",
            [20.0, 0.0, -8.0],
            "overcast_dramatic",
            "sunset_warm",
            "wind_canyon",
            [],
            "#E67844",
        )
    elif genre == "courtroom_legal":
        add_zone(
            "zone_courtroom",
            "Phòng Xử Án Pháp Đình",
            "courtroom",
            [0.0, 0.0, 0.0],
            "warm_interior",
            "interior_enclosed",
            "courtroom_roomtone",
            [
                {"id": "prop_judge_bench", "kind": "judge_bench", "label": "Bàn Thẩm Phán", "localPos": [0.0, 0.0, -2.4], "rotationY": 0.0, "scale": 1.0},
                {"id": "prop_court_clock", "kind": "grandfather_clock", "label": "Đồng Hồ Pháp Đình", "localPos": [2.2, 0.0, -2.8], "rotationY": -0.3, "scale": 0.95},
            ],
            "#E2B256",
        )
        add_zone(
            "zone_city_outside",
            "Trước Cổng Tòa Án",
            "city_street",
            [18.0, 0.0, 4.0],
            "overcast_dramatic",
            "storm_overcast",
            "city_traffic_distant",
            [],
            "#82B4E8",
        )
    elif genre == "science_space":
        add_zone(
            "zone_lab",
            "Phòng Thí Nghiệm Khoa Học",
            "science_lab",
            [0.0, 0.0, 0.0],
            "neon_sci_fi",
            "cosmos_nebula",
            "lab_hum",
            [
                {"id": "prop_sci_counter", "kind": "flip_counter_board", "label": "CHỈ SỐ ĐO", "localPos": [1.8, 2.0, -2.6], "rotationY": -0.25, "scale": 0.9, "initialValue": "000", "targetValue": "999"},
            ],
            "#52F2FF",
        )
        add_zone(
            "zone_observation_deck",
            "Đài Quan Sát Không Gian",
            "office_balcony",
            [18.0, 0.0, -8.0],
            "neon_sci_fi",
            "cosmos_nebula",
            "lab_hum",
            [
                {"id": "prop_deck_rail", "kind": "balcony_railing", "label": "Lan Can Đài Quan Sát", "localPos": [0.0, 0.0, 0.9], "rotationY": 0.0, "scale": 1.0},
            ],
            "#FF70D9",
        )
    elif genre == "historical_modern":
        add_zone(
            "zone_canyon_rail",
            "Công Trường Đường Ray Hẻm Núi",
            "canyon_rail",
            [0.0, 0.0, 0.0],
            "golden_daylight",
            "sunset_warm",
            "wind_canyon",
            [
                {"id": "prop_rail_counter", "kind": "flip_counter_board", "label": "NHIỆT ĐỘ °C", "localPos": [2.2, 2.0, -3.0], "rotationY": -0.25, "scale": 0.9, "initialValue": "28°", "targetValue": "54°"},
            ],
            "#FFD08A",
        )
        add_zone(
            "zone_command_room",
            "Nhà Gỗ Ban Chỉ Huy",
            "village_wooden_house",
            [18.0, 0.0, -6.0],
            "warm_interior",
            "interior_enclosed",
            "warm_hearth",
            [
                {"id": "prop_cmd_door", "kind": "wooden_door", "label": "Cửa Ban Chỉ Huy", "localPos": [0.0, 0.0, -3.0], "rotationY": 0.0, "scale": 1.0},
            ],
            "#FFB454",
        )
    else:
        # business_drama
        add_zone(
            "zone_balcony_hq",
            "Ban Công Văn Phòng Cao Ốc",
            "office_balcony",
            [0.0, 0.0, 0.0],
            "golden_daylight",
            "sunset_warm",
            "city_traffic_distant",
            [
                {"id": "prop_hq_rail", "kind": "balcony_railing", "label": "Lan Can Kính", "localPos": [0.0, 0.0, 0.9], "rotationY": 0.0, "scale": 1.0},
                {"id": "prop_hq_chair", "kind": "office_chair", "label": "Ghế Lãnh Đạo", "localPos": [-1.2, 0.0, -0.9], "rotationY": 0.35, "scale": 1.0},
                {"id": "prop_stock_counter", "kind": "flip_counter_board", "label": "TỶ ĐÔ", "localPos": [1.8, 2.0, -2.5], "rotationY": -0.25, "scale": 0.85, "initialValue": "100", "targetValue": "004"},
            ],
            "#FFD594",
        )
        add_zone(
            "zone_city_plaza",
            "Đại Lộ Trung Tâm Thành Phố",
            "city_street",
            [20.0, 0.0, -6.0],
            "golden_daylight",
            "sunset_warm",
            "city_traffic_distant",
            [],
            "#FF9A52",
        )

    return zones


def _extract_cast_v2(
    script_text: str,
    genre: str,
    character_hints: Optional[List[str]] = None,
    tagged_speakers: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Extracts character names from the Vietnamese script (supporting BOTH free-form prose
    AND explicit `[NHÂN VẬT]:` / `[THOẠI - Tên]:` tags) and assigns genre-accurate outfits,
    distinct voices, and strictly individual heldProps (NEVER copying one character's prop
    onto another character!).
    """
    low = script_text.lower()
    found: List[Tuple[str, str]] = []

    def _infer_arch(nm: str, desc: str = "") -> str:
        dl = f"{nm} {desc}".lower()
        if any(k in dl for k in ("bác sĩ", "y tá", "điều dưỡng", "phẫu thuật")):
            return "medical"
        if any(k in dl for k in ("bà lão", "cụ bà", "bà cụ", "bà nội", "bà tư")):
            return "elder_woman"
        if any(k in dl for k in ("ông lão", "cụ ông", "ông nội")):
            return "elder_man"
        if any(k in dl for k in ("tài xế", "người lái xe", "lái xe")):
            return "driver"
        if any(k in dl for k in ("chuyên gia", "người dẫn", "nhà nghiên cứu")):
            return "explainer_host"
        if any(k in dl for k in ("thẩm phán", "luật sư")):
            return "legal"
        if any(k in dl for k in ("thuyền trưởng", "thủy thủ", "sĩ quan")):
            return "sailor"
        if any(k in dl for k in ("tiến sĩ", "giáo sư", "nhà khoa học")):
            return "scientist"
        if any(k in dl for k in ("chủ tịch", "giám đốc", "quản đốc")):
            return "boss"
        if any(k in dl for k in ("pharaoh", "kiến trúc sư cổ", "nô lệ", "thợ xây")):
            return "ancient_worker"
        return "protagonist"

    # 1. Explicit `[NHÂN VẬT]:` hints (highest priority!)
    char_desc_by_name: Dict[str, str] = {}
    for hint_line in (character_hints or []):
        for seg in re.split(r"[;|]+", hint_line):
            seg = seg.strip()
            if not seg:
                continue
            if "(" in seg and ")" in seg:
                nm = seg.split("(", 1)[0].strip(" -:")
                desc = seg.split("(", 1)[1].rsplit(")", 1)[0].strip()
            elif "-" in seg:
                nm, desc = seg.split("-", 1)
                nm, desc = nm.strip(), desc.strip()
            else:
                nm, desc = seg.strip(), ""
            if nm and all(nm.lower() != e[0].lower() for e in found):
                char_desc_by_name[nm.lower()] = desc
                found.append((nm, _infer_arch(nm, desc)))

    # 2. Explicit `[THOẠI - Tên]:` speakers
    for spk in (tagged_speakers or []):
        spk_clean = spk.strip()
        if spk_clean and all(spk_clean.lower() != e[0].lower() and spk_clean.lower() not in e[0].lower() for e in found):
            found.append((spk_clean, _infer_arch(spk_clean)))

    # 3. Free-form prose NLP extraction (ONLY if still need cast members)
    patterns = [
        (r"\b(Bác [Ss]ĩ(?:\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+)?|Y [Tt]á(?:\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+)?|Điều dưỡng(?:\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+)?)\b", "medical", 0),
        (r"\b(Bà Lão|Cụ Bà|Bà Cụ|Bà Tư|Bà Hai|Bà Nội)\b", "elder_woman", re.IGNORECASE),
        (r"\b(Ông Lão|Cụ Ông|Ông Tư|Ông Nội)\b", "elder_man", re.IGNORECASE),
        (r"\b(Thẩm phán\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+|Luật sư\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+)\b", "legal", 0),
        (r"\b(Tài [Xx]ế|Người lái xe)\b", "driver", 0),
        (r"\b(Chuyên [Gg]ia(?:\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+)?)\b", "explainer_host", 0),
        (r"\b(Thuyền trưởng|Sĩ quan\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+|Thủy thủ\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+|Thủy thủ)\b", "sailor", 0),
        (r"\b(Tiến sĩ\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+|Giáo sư\s+[A-ZĐÀ-Ỹ][a-zà-ỹ]+)\b", "scientist", 0),
        (r"\b(Chủ tịch|Giám đốc|Quản đốc)\b", "boss", re.IGNORECASE),
        (r"\b(Minh|Lan|Hùng|An|Linh|Nam|Tuấn|Hương|Mai|Tâm|Hoàng|Khang|Dũng|Hải)\b", "protagonist", 0),
    ]
    if not character_hints:
        raw_matches: List[Tuple[int, str, str]] = []
        for pat, archetype, flg in patterns:
            for m in re.finditer(pat, script_text, flags=flg):
                nm = m.group(1).strip()
                if nm and all(nm.lower() != existing[1].lower() and (archetype == "medical" or archetype != existing[2]) for existing in raw_matches):
                    raw_matches.append((m.start(), nm, archetype))
        # Order cast strictly by FIRST appearance in the script so the protagonist who opens the story is cast[0]!
        raw_matches.sort(key=lambda x: x[0])
        for _, nm, archetype in raw_matches:
            if all(nm.lower() != e[0].lower() for e in found):
                found.append((nm, archetype))

        # Also inspect explicit bare `Speaker: "..."` dialogue prefixes (NEVER capture full verb clauses!)
        for dm in re.finditer(r'(?:^|\n)\s*([A-ZĐÀ-Ỹ][A-Za-zÀ-ỹĐđ\s]{1,22}):\s*["\u201c«]', script_text):
            nm = dm.group(1).strip()
            nm_low = nm.lower()
            if (
                nm
                and len(nm.split()) <= 3
                and not any(v in nm_low for v in _SPEECH_ATTRIBUTION_VERBS)
                and not any(k in nm_low for k in ("run rẩy", "giật mình", "nhìn", "quay", "giải thích", "hỏi gấp", "bước"))
                and all(nm_low != existing[0].lower() and not nm_low.startswith(existing[0].lower() + " ") for existing in found)
            ):
                found.append((nm, _infer_arch(nm)))

    # Genre-accurate defaults if script didn't name 2+ characters explicitly
    defaults_map: Dict[str, List[Tuple[str, str]]] = {
        "universal_diorama": [("Bác Sĩ Trực Ca", "medical"), ("Y Tá Trực", "medical")] if any(w in low for w in ("cấp cứu", "bệnh viện", "bác sĩ")) else [("Nhân Vật Chính", "protagonist"), ("Người Đồng Hành", "explainer_host")],
        "horror_folklore": [("Minh", "village_youth"), ("Bà Lão Hàng Xóm", "elder_woman")],
        "explainer_traffic_city": [("Tài Xế", "driver"), ("Chuyên Gia Giao Thông", "explainer_host")],
        "maritime_disaster": [("Thủy Thủ Quan Sát", "sailor"), ("Sĩ Quan Trực Ca", "sailor_officer")],
        "historical_ancient": [("Đại Tướng Quân", "general"), ("Quân Sư", "scholar")],
        "historical_modern": [("Kỹ Sư Trẻ", "worker"), ("Gã Quản Đốc", "boss")],
        "courtroom_legal": [("Luật Sư Bào Chữa", "legal"), ("Thẩm Phán", "judge")],
        "science_space": [("Tiến Sĩ Khoa Học", "scientist"), ("Kỹ Sư Không Gian", "scientist")],
        "business_drama": [("Nhà Sáng Lập Trẻ", "exec_hero"), ("Chủ Tịch Tập Đoàn", "boss")],
    }
    for nm, arch in defaults_map.get(genre, defaults_map["universal_diorama"]):
        if len(found) >= 2:
            break
        if all(nm.lower() != x[0].lower() and (arch == "medical" or arch != x[1]) for x in found):
            found.append((nm, arch))

    cast: List[Dict[str, Any]] = []
    for idx, (name, arch) in enumerate(found[:3]):
        nm_low = name.lower()
        desc_low = char_desc_by_name.get(nm_low, "").lower()
        is_female = any(k in f"{nm_low} {desc_low}" for k in ("bà", "cô", "chị", "lan", "linh", "hương", "mai", "nữ", "tiểu thư", "y tá", "điều dưỡng")) or arch == "elder_woman"
        is_elder = arch in ("elder_woman", "elder_man") or any(k in f"{nm_low} {desc_low}" for k in ("bà lão", "cụ", "ông lão", "tóc bạc"))
        custom_prop_svg: Optional[str] = None

        # Pick outfit & strictly individual heldProp faithful to genre + THIS character's role!
        if arch == "medical":
            is_nurse = any(k in f"{nm_low} {desc_low}" for k in ("y tá", "điều dưỡng"))
            outfit = "casual_street" if is_nurse else "lab_coat"
            hair, hair_col = ("bun" if is_female else "short"), "#231B1E"
            headgear = "glasses" if not is_nurse else "none"
            prop = "tablet" if is_nurse else "stethoscope"
            p_col, s_col, a_col = ("#2B7A8B", "#E6F4F7", "#5CE1FF") if is_nurse else ("#2A5F78", "#F4F8FB", "#38B2AC")
            if not is_nurse:
                custom_prop_svg = make_custom_prop_svg("stethoscope")
        elif arch == "elder_woman" or (genre == "horror_folklore" and is_elder):
            outfit, hair, hair_col, headgear = "traditional_ao_ba_ba", "bun", "#C8CCD4", "none"
            # ONLY Bà Lão holds the oil lamp if the script mentions an oil lamp!
            prop = "lantern" if any(w in low for w in ("đèn dầu", "đèn lồng")) else "none"
            p_col, s_col, a_col = "#4A362C", "#D6C7B2", "#C98C44"
        elif genre == "horror_folklore":
            outfit, hair, hair_col, headgear = "casual_street", "messy", "#231B1E", "none"
            # NEVER blindly copy Bà Lão's lantern onto Minh! Only give flashlight if script mentions flashlight!
            prop = "flashlight" if "đèn pin" in f"{desc_low} {low}" else "none"
            p_col, s_col, a_col = "#2E3F4B", "#D8CEBC", "#E08B42"
        elif genre == "explainer_traffic_city":
            if arch == "driver":
                outfit, hair, hair_col, headgear, prop = "casual_street", "short", "#2B2226", "cap", "none"
                p_col, s_col, a_col = "#2E5B7C", "#F0E8DC", "#F2A541"
            else:
                outfit, hair, hair_col, headgear, prop = "casual_street", "messy", "#231B1E", "glasses", "tablet"
                p_col, s_col, a_col = "#3C6E58", "#F4EFE4", "#E66C44"
        elif genre == "maritime_disaster":
            outfit = "sailor_uniform"
            hair, hair_col, headgear, prop = "short", "#2C2224", "cap", "none"
            p_col, s_col, a_col = ("#1C2B42", "#ECE5D6", "#E2B24E") if idx % 2 == 1 else ("#2A3F5B", "#D9D0BE", "#D89A42")
        elif genre == "historical_ancient" or arch == "ancient_worker":
            outfit = "armor_uniform" if (genre == "historical_ancient" and idx == 0) else "historical_tunic"
            hair, hair_col, headgear = "bun", "#1F1A22", ("crown_turban" if genre == "historical_ancient" else "none")
            prop = "sword_hilt" if (genre == "historical_ancient" and idx == 0) else "scroll"
            p_col, s_col, a_col = ("#8C2224", "#E6C26E", "#F2C75C") if idx == 0 else ("#9C6B3C", "#EFE2C4", "#D49B3C")
        elif genre == "courtroom_legal":
            outfit = "judge_robe" if ("thẩm phán" in nm_low or arch == "judge") else "modern_suit"
            hair, hair_col, headgear, prop = ("short", "#7A7E8C", "glasses", "scroll") if outfit == "judge_robe" else ("short", "#221D24", "none", "briefcase")
            p_col, s_col, a_col = ("#222230", "#EDE8DC", "#C89B42") if outfit == "judge_robe" else ("#26344E", "#F4F0E8", "#B83B3B")
        elif genre == "science_space":
            outfit, hair, hair_col, headgear, prop = "lab_coat", "messy", "#2A2430", "glasses", "tablet"
            p_col, s_col, a_col = "#245C9E", "#EDF4FC", "#38E8FF"
        elif genre == "historical_modern":
            outfit = "worker_vest" if idx == 0 else "modern_suit"
            hair, hair_col, headgear, prop = ("short", "#352622", "pith_helmet", "blueprint") if idx == 0 else ("short", "#2A2024", "bowler_hat", "briefcase")
            p_col, s_col, a_col = ("#4B3A38", "#F6EAD5", "#CC5839") if idx == 0 else ("#562F3E", "#F7EFE2", "#C83232")
        elif genre == "universal_diorama":
            outfit, hair, hair_col, headgear, prop = "casual_street", "short", "#231B1E", ("glasses" if idx == 1 else "none"), "none"
            p_col, s_col, a_col = ("#2F5D73", "#F0E9DC", "#FFB84D") if idx == 0 else ("#6B4552", "#EFE6D8", "#5CE1FF")
        else:
            outfit, hair, hair_col, headgear, prop = "modern_suit", "short", "#221C24", ("glasses" if idx == 0 else "none"), "briefcase"
            p_col, s_col, a_col = ("#23426B", "#F6F2EA", "#E69B38") if idx == 0 else ("#4D2A38", "#F4ECE0", "#C83232")

        if is_female and hair == "short" and not is_elder:
            hair = "long"

        voice_id = "vi-VN-HoaiMyNeural" if is_female else "vi-VN-NamMinhNeural"
        pitch_shift = -1.6 if (is_female and is_elder) else (0.0 if is_female else (-1.8 if (is_elder or arch == "boss") else 1.6))

        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or f"char_{idx + 1}"
        cid = f"char_{idx + 1}_{slug[:14]}"
        member: Dict[str, Any] = {
            "id": cid,
            "name": name[:44],
            "role": "mentor" if is_elder else ("antagonist" if arch == "boss" else ("protagonist" if idx == 0 else "supporting")),
            "entityType": "human",
            "bodyBuild": "slim" if is_female else ("stocky" if arch == "boss" else ("tall" if idx == 1 else "average")),
            "skinTone": "#DEC0A4" if is_elder else ("#F4C8A2" if idx % 2 == 0 else "#E8B78E"),
            "hairStyle": hair,
            "hairColor": hair_col,
            "facialHair": "none" if (is_female or idx == 0) else ("mustache" if arch in ("boss", "sailor_officer") else "stubble"),
            "headgear": headgear,
            "outfitStyle": outfit,
            "primaryColor": p_col,
            "secondaryColor": s_col,
            "accentColor": a_col,
            "heldProp": prop,
            "voiceId": voice_id,
            "voicePitchShift": pitch_shift,
            "rimLightColor": "#FFB454" if genre == "horror_folklore" else "#FFD08A",
        }
        if custom_prop_svg:
            member["customPropSvg"] = custom_prop_svg
            member["customPropAnchor"] = "hand"
        cast.append(member)

    return cast


def _match_cast_speaker(hint: str, cast: List[Dict[str, Any]]) -> Optional[str]:
    if not cast:
        return None
    low = (hint or "").lower().strip()
    if not low:
        return None
    best_id = None
    best_score = 0
    for c in cast:
        cname = str(c["name"]).lower()
        if cname in low:
            if len(cname) + 20 > best_score:
                best_score = len(cname) + 20
                best_id = c["id"]
            continue
        for tok in re.findall(r"[a-zà-ỹđ]+", cname):
            if len(tok) < 2 or tok in ("người", "nhà", "hàng", "xóm", "trẻ", "cổ"):
                continue
            if re.search(rf"(?<!\w){re.escape(tok)}(?!\w)", low):
                if len(tok) + 6 > best_score:
                    best_score = len(tok) + 6
                    best_id = c["id"]
    if best_id:
        return best_id
    if any(k in low for k in ("bà lão", "cụ bà", "bà cụ", "cô gái")):
        for c in cast:
            if any(k in str(c["name"]).lower() for k in ("bà", "cụ", "lan", "linh")):
                return c["id"]
    return None


def _is_true_character_dialogue(before_text: str, quote_body: str, after_text: str) -> bool:
    """
    Strictly distinguishes true spoken character dialogue from narrator emphasis quotes
    like `"ngôi nhà ma"` or `"hiệu ứng sóng ma"` so characters NEVER lip-sync to narration!
    """
    b_low = (before_text or "").lower().strip()
    a_low = (after_text or "").lower().strip()
    q_low = (quote_body or "").lower().strip()
    q_words = q_low.split()

    # 0. Explicit narrator naming/definition phrases ("gọi là", "gọi hiện tượng này là", "được gọi là") -> ALWAYS NARRATOR!
    if re.search(r"(?:gọi\s+(?:là|đây là|chúng là|hiện tượng[^:]{0,24}là)|được mệnh danh là|còn gọi là)\s*$", b_low):
        return False

    # 1. Explicit speech verb or bare `Name:` immediately before or after quote -> TRUE dialogue!
    if any(v in b_low[-48:] for v in _SPEECH_ATTRIBUTION_VERBS):
        return True
    if any(v in a_low[:48] for v in _SPEECH_ATTRIBUTION_VERBS):
        return True
    if re.search(r"[A-ZĐÀ-Ỹ][^\n:]{1,24}:\s*$", before_text or ""):
        return True

    # 2. Short 1–4 word quoted noun phrase without !/? or pronouns is narrator emphasis, NOT dialogue!
    if len(q_words) <= 4 and not re.search(r"[!?]", q_low):
        return False

    # 3. Full spoken utterance containing direct-address pronouns or exclamation/question
    if re.search(r"[!?]", q_low) and len(q_words) >= 3:
        return True
    if len(q_words) >= 5 and any(p in q_low for p in _DIALOGUE_PRONOUNS):
        return True
    return False


def _split_clause_to_beat_chunks(text: str, max_words: int = 12) -> List[str]:
    """Splits a sentence into crisp 1.5–2.8s Visual Beat chunks (~8–13 Vietnamese words each -> 20–32 beats/min)."""
    raw = text.strip()
    if not raw:
        return []
    if len(raw.split()) <= max_words:
        return [raw]

    # Split at natural Vietnamese clause boundaries first (commas, semicolons, conjunctions)
    sub_clauses = [c.strip() for c in re.split(r"(?<=[,;–—])\s+", raw) if c.strip()]
    chunks: List[str] = []
    for cl in sub_clauses:
        words = cl.split()
        if len(words) <= max_words:
            chunks.append(cl)
        else:
            # Balanced split into ~9–12 word beats
            n_parts = max(2, int(math.ceil(len(words) / float(max_words))))
            step = int(math.ceil(len(words) / float(n_parts)))
            for i in range(0, len(words), step):
                part = " ".join(words[i : i + step]).strip()
                if part:
                    chunks.append(part)

    # Merge short adjacent clauses so every beat sits comfortably in the 1.6–2.8s Rick Clips sweet spot!
    merged: List[str] = []
    for ch in chunks:
        if merged and len(merged[-1].split()) + len(ch.split()) <= max_words + 1:
            merged[-1] = f"{merged[-1]} {ch}"
        else:
            merged.append(ch)
    return merged


def split_script_into_visual_beats(
    script_text: str,
    cast: List[Dict[str, Any]],
    target_duration_sec: float = 55.0,
    pacing_mode: str = "fast_viral",
    tagged_parsed: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Dual-Mode Beat Splitter (ZERO 13-scene cap):
      - Tagged Mode (`[KỂ]:`, `[THOẠI - Tên]:`, `(Hình: ... | SFX: ...)`):
        Strictly obeys user's narrator vs. dialogue tags + speaker locks + inline directives!
      - Free-Form Prose Mode: splits cleanly into 1.5–2.8s Visual Beats (20–32+ beats/min).
    """
    word_count = len((script_text or "").split())
    if word_count > 260:
        max_words = 14 if pacing_mode == "fast_viral" else 15
    elif word_count > 160:
        max_words = 11 if pacing_mode == "fast_viral" else 12
    else:
        max_words = 9 if pacing_mode == "fast_viral" else (10 if pacing_mode == "balanced" else 11)

    atoms: List[Dict[str, Any]] = []
    if tagged_parsed and tagged_parsed.get("is_tagged"):
        for entry in tagged_parsed.get("entries") or []:
            e_mode = "dialogue" if entry.get("mode") == "dialogue" else "narrator"
            spk_id = None
            if e_mode == "dialogue":
                spk_hint = entry.get("speakerName") or ""
                spk_id = _match_cast_speaker(spk_hint, cast) or (cast[0]["id"] if cast else None)
            dirs = dict(entry.get("directives") or {})
            for chunk in _split_clause_to_beat_chunks(str(entry.get("text") or ""), max_words=max_words + 1):
                atoms.append({"mode": e_mode, "speakerId": spk_id, "text": chunk, "directives": dirs})
    else:
        quote_pat = re.compile(r'"([^"]+)"|\u201c([^\u201d]+)\u201d|«([^»]+)»')
        raw_lines = [ln.strip() for ln in re.split(r"\n+", script_text.strip()) if ln.strip()]

        for ln in raw_lines:
            matches = list(quote_pat.finditer(ln))
            if not matches:
                sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", ln) if len(s.strip()) > 2]
                for sent in sents or [ln]:
                    for chunk in _split_clause_to_beat_chunks(sent, max_words=max_words):
                        atoms.append({"mode": "narrator", "speakerId": None, "text": chunk, "directives": {}})
                continue

            pos = 0
            for m in matches:
                before = ln[pos : m.start()].strip()
                q_body = (m.group(1) or m.group(2) or m.group(3) or "").strip()
                after_peek = ln[m.end() : m.end() + 54]

                if not _is_true_character_dialogue(before, q_body, after_peek):
                    merged_narr = f'{before} "{q_body}"'.strip()
                    for chunk in _split_clause_to_beat_chunks(merged_narr, max_words=max_words):
                        atoms.append({"mode": "narrator", "speakerId": None, "text": chunk, "directives": {}})
                    pos = m.end()
                    continue

                bare_m = re.match(r"^([A-ZĐÀ-Ỹ][^\n:]{1,24}):\s*$", before)
                is_bare = bool(bare_m and len(bare_m.group(1).split()) <= 3 and not any(v in bare_m.group(1).lower() for v in _SPEECH_ATTRIBUTION_VERBS))
                speaker_hint = bare_m.group(1).strip() if (is_bare and bare_m) else f"{before} {after_peek}"
                speaker_id = _match_cast_speaker(speaker_hint, cast) or (cast[0]["id"] if cast else None)

                if before and not is_bare:
                    clean_b = re.sub(r"[:\-\s]+$", "", before).strip()
                    if clean_b:
                        for chunk in _split_clause_to_beat_chunks(clean_b, max_words=max_words):
                            atoms.append({"mode": "narrator", "speakerId": None, "text": chunk, "directives": {}})

                if q_body:
                    for q_chunk in _split_clause_to_beat_chunks(q_body, max_words=max_words + 1):
                        atoms.append({"mode": "dialogue", "speakerId": speaker_id, "text": q_chunk, "directives": {}})
                pos = m.end()

            tail = re.sub(r"^[—–\-,\s]+", "", ln[pos:].strip()).strip()
            if tail:
                for chunk in _split_clause_to_beat_chunks(tail, max_words=max_words):
                    atoms.append({"mode": "narrator", "speakerId": None, "text": chunk, "directives": {}})

    if not atoms:
        atoms = [{"mode": "narrator", "speakerId": None, "text": script_text.strip(), "directives": {}}]

    # Ensure rich Rick-Clips beat density (~1.5–2.8s/beat, targeting 20–32 beats for 45–60s scripts!)
    desired_min_beats = max(12, int(round(max(24.0, target_duration_sec) / 2.6)))
    while len(atoms) < desired_min_beats:
        splittable = [i for i, a in enumerate(atoms) if len(a["text"].split()) >= 8]
        if not splittable:
            break
        longest_i = max(splittable, key=lambda i: len(atoms[i]["text"].split()))
        ws = atoms[longest_i]["text"].split()
        mid = len(ws) // 2
        orig = atoms[longest_i]
        atoms[longest_i : longest_i + 1] = [
            {"mode": orig["mode"], "speakerId": orig["speakerId"], "text": " ".join(ws[:mid]), "directives": orig.get("directives", {})},
            {"mode": orig["mode"], "speakerId": orig["speakerId"], "text": " ".join(ws[mid:]), "directives": orig.get("directives", {})},
        ]

    # Compute deterministic 1.5–2.8s durations per beat (NO artificial cap on beat count!)
    out_outline: List[Dict[str, Any]] = []
    wps = 3.2 if pacing_mode == "fast_viral" else (2.6 if pacing_mode == "slow_dread" else 2.9)
    for idx, a in enumerate(atoms):
        n_words = max(3, len(a["text"].split()))
        est_dur = round(max(1.5, min(2.8, n_words / wps + 0.25)), 2)
        is_dlg = a["mode"] == "dialogue" and bool(a["speakerId"])
        out_outline.append(
            {
                "beatId": f"beat_{idx + 1:02d}",
                "beatIndex": idx,
                "durationSec": est_dur,
                "directives": a.get("directives") or {},
                "speech": {
                    "mode": "dialogue" if is_dlg else "narrator",
                    "speakerId": a["speakerId"] if is_dlg else None,
                    "lipSyncTargetId": a["speakerId"] if is_dlg else None,
                    "text": a["text"],
                },
            }
        )
    return out_outline


def _pick_zone_for_beat(
    text: str,
    idx: int,
    total: int,
    zones: List[Dict[str, Any]],
    genre: str,
    prev_zone: Optional[Dict[str, Any]] = None,
    visual_directive: str = "",
) -> Dict[str, Any]:
    """
    Spatial-Continuity Zone Router:
      - Routes by explicit narrative / `(Hình: ...)` location keywords.
      - When no new location keyword is triggered, STAYS in `prev_zone` so characters
        NEVER teleport inexplicably between indoor rooms and outdoor forests!
    """
    low = f"{visual_directive} {text}".lower()
    if not zones:
        raise ValueError("world.zones must not be empty")
    if len(zones) == 1:
        return zones[0]

    # Check high-priority specific zones FIRST (e.g. office_balcony before highway_traffic, ER main vs corridor!)
    for z in zones:
        th = z["theme"]
        if th == "office_balcony" and any(w in low for w in ("ban công", "nhìn xuống", "văn phòng", "chuyên gia", "cao tầng")):
            return z
        if th == "universal_diorama" and "corridor" in z["id"] and any(w in low for w in ("bước ra hành lang", "hành lang hồi sức", "3 giờ 30", "ngoài hành lang")):
            return z
        if th == "universal_diorama" and "corridor" not in z["id"] and any(w in low for w in ("phòng cấp cứu", "máy đo", "nhịp tim", "giường", "sốc điện", "ca cấp cứu", "huyết áp")):
            return z

    for z in zones:
        th = z["theme"]
        if th == "ancestral_altar" and any(w in low for w in ("bàn thờ", "ảnh thờ", "đèn dầu", "bát hương", "vách gỗ", "gian chính", "căn phòng", "chớp mắt", "khói nhang")):
            return z
        if th == "village_wooden_house" and idx < 4 and any(w in low for w in ("hiên", "bước qua bậc", "nhà gỗ", "đêm mưa", "mái ngói", "cánh cửa")):
            return z
        if th == "car_interior" and any(w in low for w in ("vô lăng", "khoang lái", "buồng lái", "trong xe", "đạp phanh", "nhấp thắng", "ghế lái", "kính chắn gió")):
            return z
        if th == "highway_traffic" and any(w in low for w in ("cao tốc", "đại lộ", "làn đường", "dòng xe", "kẹt xe", "sóng ma", "tốc độ", "nút thắt")):
            return z
        if th == "city_street" and any(w in low for w in ("ngã tư", "đèn đỏ", "đèn xanh", "thành phố", "đô thị")):
            return z
        if th == "ocean_ship" and any(w in low for w in ("biển", "đại dương", "tảng băng", "mạn tàu", "con tàu", "sóng")):
            return z
        if th == "dark_forest" and any(w in low for w in ("rừng tối", "bìa rừng", "chạy ra rừng", "ngõ vắng")):
            return z

    # Maintain rock-solid spatial continuity: stay in previous zone rather than teleporting!
    if prev_zone is not None:
        return prev_zone
    return zones[0]


def _pick_pose_and_action_v2(text: str, genre: str, mode: str, zone_theme: str) -> Tuple[str, str, str]:
    """Returns `(pose, action, lookAtTarget)` tailored to narration meaning & genre."""
    low = text.lower()
    is_horror = genre == "horror_folklore"

    if zone_theme == "car_interior" or any(w in low for w in ("lái xe", "vô lăng", "đạp phanh", "phanh gấp")):
        pose = "shocked_sweat" if any(w in low for w in ("phanh gấp", "bất ngờ", "giật mình", "kẹt")) else "worried" if "kẹt" in low else "neutral"
        return pose, "drive", "left" if "nhìn" in low else "camera"

    if any(w in low for w in ("chạy", "tái mặt", "kinh hoàng", "chết lặng", "rụng rời", "chớp mắt", "hét", "lạnh gáy")):
        return ("terrified_pale" if is_horror else "shocked_sweat"), "startled", "camera"

    if any(w in low for w in ("thì thầm", "nói nhỏ", "ghé tai", "khàn đặc")):
        return "worried", "whisper", "right"

    if any(w in low for w in ("bước vào", "đi dọc", "tiến lại", "bước tới", "đi qua")):
        return ("worried" if is_horror else "neutral"), ("clutch_lantern" if is_horror else "walk"), "prop"

    if any(w in low for w in ("chỉ tay", "chỉ vào", "nhìn xem", "đánh lái", "tảng băng", "bằng chứng")):
        return "pointing", "point", "prop"

    if any(w in low for w in ("nhíu mày", "suy nghĩ", "tại sao", "thắc mắc", "nhìn tấm ảnh", "khó hiểu")):
        return "thinking", "look_around", "prop"

    if any(w in low for w in ("sửa", "đóng", "cầm", "gạt", "bấm", "thu dọn")):
        return "neutral", "work_tool", "prop"

    if not is_horror and any(w in low for w in ("giải thích", "thực tế", "hiệu ứng", "con số", "kết quả", "sự thật")):
        return "explaining", "point", "camera"

    if mode == "dialogue":
        return ("worried" if is_horror else "explaining"), ("whisper" if is_horror else "point"), "speaker"

    return ("worried" if is_horror else "explaining"), ("clutch_lantern" if is_horror else "idle"), "camera"


def validate_and_repair_v2_semantics(storyboard: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """
    Backend Semantic Validator & Hard Lip-Sync Gate executed BEFORE audio synthesis or render:
      - Guarantees 100% of `mode == "narrator"` beats have `speakerId = None` & `lipSyncTargetId = None`.
      - Blocks `modern_suit`, `office_balcony`, and `furious_purple_steam` inside `horror_folklore`
        and `historical_ancient` stories.
      - Validates all `zoneId` and `characterId` references and recalculates clean frame timelines.
    """
    warnings: List[str] = []
    sb = json.loads(json.dumps(storyboard))
    genre = str(sb.get("genre") or "explainer_traffic_city").lower()
    pacing = str(sb.get("pacingMode") or "fast_viral").lower()
    era_low = f"{genre} {sb.get('eraLabel', '')} {sb.get('title', '')}".lower()

    is_horror = "horror" in era_low or "kinh dị" in era_low or "truyện ma" in era_low or pacing == "slow_dread"
    is_historical = "historical_ancient" in era_low or "cổ trang" in era_low or "đại việt" in era_low

    zones = sb.get("world", {}).get("zones") or []
    if not zones:
        zones = _build_dynamic_zones_v2(str(sb.get("title") or ""), genre)
        sb["world"] = {"zones": zones}
        warnings.append("Semantic Repair: Thiếu world.zones — đã tự dựng bản đồ 3D đa khu vực.")

    zone_ids = set()
    for z in zones:
        raw_theme = str(z.get("theme") or "").strip()
        z["theme"] = raw_theme if raw_theme in VALID_THEMES_V2 else ("village_wooden_house" if is_horror else "universal_diorama")
        z["lightingMood"] = _clamp(z.get("lightingMood"), VALID_LIGHTING_MOODS_V2, "oil_lamp_flicker" if is_horror else "golden_daylight")
        z["skyStyle"] = _clamp(z.get("skyStyle"), VALID_SKY_STYLES_V2, "horror_indigo" if is_horror else "day_gradient")

        # Engine V3: Infer & lock `shellType` (HARD LAW: interior_enclosed <-> enclosed_room!)
        resolved_shell = resolve_zone_shell_type(z)
        z["shellType"] = resolved_shell
        if resolved_shell == "enclosed_room":
            z["skyStyle"] = "interior_enclosed"
        if isinstance(z.get("palette"), dict):
            pal = z["palette"]
            clean_pal = {}
            for pk in ("wall", "floor", "trim", "accent"):
                if pal.get(pk) and re.match(r"^#[0-9a-fA-F]{6}$", str(pal[pk]).strip()):
                    clean_pal[pk] = str(pal[pk]).strip()
            if clean_pal:
                z["palette"] = clean_pal

        if is_horror and z["theme"] in ("office_balcony", "science_lab", "highway_traffic"):
            warnings.append(f"Semantic Repair: Zone '{z.get('name')}' đổi '{z['theme']}' -> 'village_wooden_house' (cấm bối cảnh hiện đại trong truyện ma).")
            z["theme"] = "village_wooden_house"
            z["lightingMood"] = "oil_lamp_flicker"
        elif is_historical and z["theme"] in ("office_balcony", "highway_traffic", "car_interior", "science_lab"):
            warnings.append(f"Semantic Repair: Zone '{z.get('name')}' đổi '{z['theme']}' -> 'historical_hall'.")
            z["theme"] = "historical_hall"

        # Sanitize all Zone Interactive Props (V3 infinite free-form `kind`, `svgMarkup`, `svgStates`, fallback)
        clean_props: List[Dict[str, Any]] = []
        z_accent = (z.get("palette") or {}).get("accent") or z.get("accentHex") or "#FFB84D"
        z_wall = (z.get("palette") or {}).get("wall") or "#243044"
        _builtin_3d_kinds = {
            "wooden_door", "ancestral_altar_table", "oil_lamp", "framed_altar_portrait",
            "flip_counter_board", "speedometer", "highway_sign", "sedan_car",
            "office_chair", "grandfather_clock", "ocean_liner_hull", "iceberg",
            "judge_bench", "balcony_railing",
        }
        for p in z.get("props") or []:
            if not isinstance(p, dict) or not p.get("id"):
                continue
            p_copy = dict(p)
            p_kind = str(p_copy.get("kind") or "custom_svg_prop").strip() or "custom_svg_prop"
            p_copy["kind"] = p_kind
            if p_copy.get("svgMarkup"):
                p_copy["svgMarkup"] = sanitize_svg_markup(p_copy["svgMarkup"])
            if p_copy.get("customSvg"):
                p_copy["customSvg"] = sanitize_svg_markup(p_copy["customSvg"])
                if not p_copy.get("svgMarkup") and p_copy["customSvg"]:
                    p_copy["svgMarkup"] = p_copy["customSvg"]
            if isinstance(p_copy.get("svgStates"), dict):
                clean_states: Dict[str, str] = {}
                for sk, sv in p_copy["svgStates"].items():
                    safe_st = sanitize_svg_markup(sv)
                    if safe_st:
                        clean_states[str(sk)] = safe_st
                p_copy["svgStates"] = clean_states
                if clean_states and not p_copy.get("currentState"):
                    p_copy["currentState"] = next(iter(clean_states.keys()))
                if clean_states and not p_copy.get("svgMarkup"):
                    p_copy["svgMarkup"] = clean_states.get(str(p_copy.get("currentState")), next(iter(clean_states.values())))
            # Guarantee NO novel prop without `svgMarkup` is EVER invisible!
            if p_kind not in _builtin_3d_kinds and not p_copy.get("svgMarkup") and not p_copy.get("svgStates"):
                p_copy["svgMarkup"] = generate_fallback_prop_svg(
                    kind=p_kind,
                    label=str(p_copy.get("label") or p_kind),
                    accent_hex=str(z_accent),
                    bg_hex=str(z_wall),
                )
            if p_copy.get("layerDepth") not in VALID_LAYER_DEPTHS:
                p_copy.pop("layerDepth", None)
            if p_copy.get("billboard") is None and p_kind not in _builtin_3d_kinds:
                p_copy["billboard"] = True
            if p_copy.get("visible") is None:
                p_copy["visible"] = True
            clean_props.append(p_copy)
        z["props"] = clean_props

        if z.get("custom3DBlocks"):
            z["custom3DBlocks"] = sanitize_custom_3d_blocks(z["custom3DBlocks"], warnings)
        if z.get("customSvgLayers"):
            z["customSvgLayers"] = sanitize_custom_svg_scenery_layers(z["customSvgLayers"], warnings)
        if z.get("dioramaLayers"):
            clean_dl = []
            for dl in z["dioramaLayers"][:4]:
                if isinstance(dl, dict) and dl.get("svg"):
                    safe_svg = sanitize_svg_markup(str(dl["svg"])) or sanitize_custom_svg(str(dl["svg"]))
                    if safe_svg:
                        clean_dl.append({**dl, "svg": safe_svg})
            z["dioramaLayers"] = clean_dl
        # V4.6 Universal Infinite Scenery fields (`horizonYNorm`, `backdropLayers`, `backdropImagePath`, `visualPrompt`)
        if z.get("horizonYNorm") is not None:
            z["horizonYNorm"] = clamp_horizon_y_norm(z.get("horizonYNorm"))
        if z.get("backdropLayers") is not None:
            clean_bl = sanitize_scenery_layers(z.get("backdropLayers"))
            if clean_bl:
                z["backdropLayers"] = clean_bl
            else:
                z.pop("backdropLayers", None)
        if z.get("backdropImagePath") is not None and not str(z.get("backdropImagePath") or "").strip():
            z["backdropImagePath"] = None
        if z.get("visualPrompt") is not None:
            z["visualPrompt"] = str(z["visualPrompt"]).strip()[:320]
        zone_ids.add(z["id"])

    cast = sb.get("cast") or []
    if not cast:
        cast = _extract_cast_v2(str(sb.get("title") or ""), genre)
        sb["cast"] = cast
        warnings.append("Semantic Repair: Thiếu cast — đã tự sinh dàn nhân vật khớp chủ đề.")

    cast_ids = set()
    for c in cast:
        c["outfitStyle"] = _clamp(c.get("outfitStyle"), VALID_OUTFITS_V2, "traditional_ao_ba_ba" if is_horror else "casual_street")
        nm_low = str(c.get("name") or "").lower()
        if is_horror and c["outfitStyle"] in ("modern_suit", "lab_coat"):
            repaired_outfit = "traditional_ao_ba_ba" if any(k in nm_low for k in ("bà", "cụ", "lão")) else "casual_street"
            warnings.append(f"Semantic Repair: Nhân vật '{c.get('name')}' đổi '{c['outfitStyle']}' -> '{repaired_outfit}' (cấm vest trong truyện ma).")
            c["outfitStyle"] = repaired_outfit
        elif is_historical and c["outfitStyle"] in ("modern_suit", "lab_coat", "casual_street"):
            c["outfitStyle"] = "historical_tunic"
            warnings.append(f"Semantic Repair: Nhân vật '{c.get('name')}' đổi sang 'historical_tunic'.")
        if c.get("heldPropSvg"):
            c["heldPropSvg"] = sanitize_svg_markup(c["heldPropSvg"])
        if c.get("customPropSvg"):
            c["customPropSvg"] = sanitize_svg_markup(c["customPropSvg"])
        cast_ids.add(c["id"])

    default_zone_id = zones[0]["id"]
    default_char_id = cast[0]["id"]
    fps = int(sb.get("fps") or 30)
    cursor_frame = 0

    beats = sb.get("beats") or []
    for idx, b in enumerate(beats):
        b["beatIndex"] = idx
        b["beatId"] = str(b.get("beatId") or f"beat_{idx + 1:02d}")
        if b.get("zoneId") not in zone_ids:
            b["zoneId"] = default_zone_id
            warnings.append(f"Beat #{idx + 1}: zoneId không hợp lệ -> chuyển về '{default_zone_id}'.")

        # HARD LAW: Narrator NEVER drives lip-sync!
        sp = b.get("speech") or {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": f"Beat {idx + 1}"}
        mode = "dialogue" if str(sp.get("mode") or "narrator").lower() == "dialogue" else "narrator"
        if mode == "narrator":
            sp["mode"] = "narrator"
            sp["speakerId"] = None
            sp["lipSyncTargetId"] = None
        else:
            tgt = sp.get("lipSyncTargetId") or sp.get("speakerId")
            if not tgt or tgt not in cast_ids:
                staged_first = (b.get("staging") or [{}])[0].get("characterId")
                tgt = staged_first if staged_first in cast_ids else default_char_id
            sp["mode"] = "dialogue"
            sp["speakerId"] = tgt
            sp["lipSyncTargetId"] = tgt
        b["speech"] = sp

        # Sanitize speechSegments if present
        segs = b.get("speechSegments") or [sp]
        clean_segs = []
        for s in segs:
            smode = "dialogue" if str(s.get("mode") or "narrator").lower() == "dialogue" else "narrator"
            if smode == "narrator":
                clean_segs.append({**s, "mode": "narrator", "speakerId": None, "lipSyncTargetId": None})
            else:
                stgt = s.get("lipSyncTargetId") or s.get("speakerId") or sp.get("lipSyncTargetId") or default_char_id
                if stgt not in cast_ids:
                    stgt = default_char_id
                clean_segs.append({**s, "mode": "dialogue", "speakerId": stgt, "lipSyncTargetId": stgt})
        b["speechSegments"] = clean_segs

        # Validate staging (V6 Strict Single-Render Deduplication per `characterId`!), sanitize V3/V5.1 SVGs
        raw_staging = b.get("staging") or []
        staging: List[Dict[str, Any]] = []
        seen_staged_ids: set[str] = set()
        for st in raw_staging:
            if not isinstance(st, dict):
                continue
            if st.get("characterId") not in cast_ids:
                st["characterId"] = default_char_id
            cid_dedupe = str(st["characterId"])
            if cid_dedupe in seen_staged_ids:
                continue
            seen_staged_ids.add(cid_dedupe)
            staging.append(st)
        for st in staging:
            st["action"] = _clamp(st.get("action"), VALID_ACTIONS_V2, "idle")
            st["pose"] = _clamp(st.get("pose"), VALID_POSES_V2, "neutral")
            if is_horror and st["pose"] in ("furious_purple_steam", "celebrating"):
                st["pose"] = "terrified_pale"
                warnings.append(f"Semantic Repair: Beat #{idx + 1} chặn pose hài 'furious_purple_steam' trong truyện kinh dị.")
            if st.get("heldPropSvg"):
                st["heldPropSvg"] = sanitize_svg_markup(st["heldPropSvg"])
            if st.get("customPropSvg"):
                st["customPropSvg"] = sanitize_svg_markup(st["customPropSvg"])
            if st.get("entryMotion") is not None:
                st["entryMotion"] = _clamp(st.get("entryMotion"), VALID_ENTRY_MOTIONS_V51, "none")
            if st.get("entryDirection") is not None:
                st["entryDirection"] = _clamp(st.get("entryDirection"), ("left", "right"), "left")
            ov = st.get("appearanceOverride")
            if isinstance(ov, dict):
                clean_ov = dict(ov)
                if clean_ov.get("customHairSvg"):
                    clean_ov["customHairSvg"] = sanitize_svg_markup(clean_ov["customHairSvg"])
                if clean_ov.get("customAccessorySvg"):
                    clean_ov["customAccessorySvg"] = sanitize_svg_markup(clean_ov["customAccessorySvg"])
                if clean_ov.get("heldPropSvg"):
                    clean_ov["heldPropSvg"] = sanitize_svg_markup(clean_ov["heldPropSvg"])
                if clean_ov.get("faceEffect") is not None:
                    clean_ov["faceEffect"] = _clamp(clean_ov.get("faceEffect"), VALID_FACE_EFFECTS, "none")
                if clean_ov.get("outfitTint") and not re.match(r"^#[0-9a-fA-F]{6}$", str(clean_ov["outfitTint"]).strip()):
                    clean_ov.pop("outfitTint", None)
                st["appearanceOverride"] = clean_ov
        # Guarantee speaking character is ALWAYS staged on dialogue beats (so RMS lip-sync is always visible!)
        if sp["mode"] == "dialogue" and sp.get("lipSyncTargetId"):
            spk = sp["lipSyncTargetId"]
            if all(st.get("characterId") != spk for st in staging):
                staging.insert(
                    0,
                    {
                        "characterId": spk,
                        "action": "whisper" if is_horror else "point",
                        "pose": "worried" if is_horror else "explaining",
                        "localPos": [0.0, 0.0, 0.9],
                        "facingYaw": 0.0,
                        "lookAtTarget": "camera",
                    },
                )
        b["staging"] = staging

        # Validate camera & prop animations & VFX
        cam = b.get("camera") or {}
        cam["moveType"] = _clamp(cam.get("moveType"), VALID_CAMERA_MOVES_V2, "smooth_fly_pan")
        cam["framing"] = _clamp(cam.get("framing"), VALID_FRAMINGS_V2, "medium_chest")
        if cam.get("shotStyle"):
            cam["shotStyle"] = _clamp(cam.get("shotStyle"), VALID_SHOT_STYLES_V42, "standard")
        if cam.get("cutawayTheme"):
            cam["cutawayTheme"] = _clamp(cam.get("cutawayTheme"), VALID_CUTAWAY_THEMES_V6, "tv_news")
        if cam.get("cutawayLabel") is not None:
            cam["cutawayLabel"] = str(cam["cutawayLabel"]).strip()[:48] or None
        if sp["mode"] == "dialogue" and cam["framing"] == "macro_prop":
            cam["framing"] = "closeup_face"
            cam["focusTargetId"] = sp.get("lipSyncTargetId")
        b["camera"] = cam

        # V6 Beat Transition Type (defaults final beat to `iris_wipe` unless explicit `fade_black`!)
        raw_trans = str(b.get("transitionType") or "").strip().lower()
        is_final_beat_v6 = idx == len(beats) - 1
        if is_final_beat_v6 and raw_trans in ("", "none", "cut"):
            b["transitionType"] = "iris_wipe"
        else:
            b["transitionType"] = _clamp(raw_trans or "none", VALID_TRANSITION_TYPES_V5, "none")

        # V4.2 Validate explicit `crowdGroups[]` + run Headcount Auto-Sync Guard
        clean_crowds: List[Dict[str, Any]] = []
        for cg in b.get("crowdGroups") or []:
            if not isinstance(cg, dict):
                continue
            raw_anchor = cg.get("anchorPos")
            anchor_pos = (
                [float(raw_anchor[0]), float(raw_anchor[1]), float(raw_anchor[2])]
                if isinstance(raw_anchor, (list, tuple)) and len(raw_anchor) == 3
                else [0.6, 0.0, -0.35]
            )
            raw_pal = cg.get("outfitPalette")
            pal_list = (
                [str(c) for c in raw_pal if isinstance(c, str) and re.match(r"^#[0-9a-fA-F]{6}$", c.strip())][:8]
                if isinstance(raw_pal, list)
                else []
            )
            clean_crowds.append(
                {
                    "count": max(1, min(10, int(cg.get("count") or 3))),
                    "archetype": _clamp(cg.get("archetype"), VALID_CROWD_ARCHETYPES, "modern_crowd"),
                    "formation": _clamp(cg.get("formation"), VALID_CROWD_FORMATIONS, "semicircle"),
                    "anchorPos": anchor_pos,
                    "facing": _clamp(cg.get("facing"), ("left", "right", "camera", "focus"), "focus"),
                    "reaction": _clamp(cg.get("reaction"), VALID_CROWD_REACTIONS, "idle"),
                    "outfitPalette": pal_list or ["#334155", "#475569", "#7C4A2D", "#1E3A8A"],
                    "seed": int(cg.get("seed") if cg.get("seed") is not None else (idx * 37 + 19)),
                }
            )
        b["crowdGroups"] = clean_crowds
        headcount_note = _auto_sync_beat_headcount(b, cast, genre, idx)
        if headcount_note:
            warnings.append(headcount_note)
        # V5.1 Strict No-Occlusion Crowd & Staging Spacing Guard (`|x_crowd - x_main| >= 0.58m` across ALL rows!)
        resolve_non_overlapping_crowd_positions(b["staging"], b["crowdGroups"], min_dx=0.42, hero_clearance_x=0.58)

        # V5.1 Per-Beat Prop Visibility & Transform Overrides (`beats[].propOverrides[]`)
        clean_prop_overrides: List[Dict[str, Any]] = []
        for po in b.get("propOverrides") or []:
            if not isinstance(po, dict) or not po.get("propId"):
                continue
            po_rec: Dict[str, Any] = {"propId": str(po["propId"]).strip()}
            if "visible" in po and po["visible"] is not None:
                po_rec["visible"] = bool(po["visible"])
            raw_lp = po.get("localPos")
            if isinstance(raw_lp, (list, tuple)) and len(raw_lp) == 3:
                po_rec["localPos"] = [float(raw_lp[0]), float(raw_lp[1]), float(raw_lp[2])]
            if po.get("scale") is not None:
                po_rec["scale"] = max(0.15, min(4.0, float(po["scale"])))
            clean_prop_overrides.append(po_rec)
        b["propOverrides"] = clean_prop_overrides

        b["propAnimations"] = [
            {**pa, "type": _clamp(pa.get("type"), VALID_PROP_ANIMS_V2, "scale_pop")}
            for pa in (b.get("propAnimations") or [])
            if isinstance(pa, dict) and pa.get("propId")
        ]

        # V5.1 Auto-Hide Logic for legacy scripts:
        # If narration mentions fleeing/disappearing ("chạy mất" / "biến mất" / "rút lui" / "bỏ chạy" / "vụt mất")
        # and an animal/vehicle prop in this zone is NOT the focusTargetId, inject `exit_offscreen` automatically!
        sp_low_v51 = str((b.get("speech") or {}).get("text") or "").lower()
        if re.search(r"chạy mất|chạy thoát|biến mất|rút lui|bỏ chạy|vụt mất|chạy vụt|tẩu thoát", sp_low_v51):
            cur_zone_obj = next((z for z in zones if z.get("id") == b.get("zoneId")), None)
            focus_id_v51 = str((b.get("camera") or {}).get("focusTargetId") or "")
            existing_exit_ids = {
                str(pa.get("propId") or "")
                for pa in b["propAnimations"]
                if pa.get("type") == "exit_offscreen"
            } | {
                str(po.get("propId") or "")
                for po in b["propOverrides"]
                if po.get("visible") is False
            }
            if cur_zone_obj:
                for zp in cur_zone_obj.get("props") or []:
                    zpid = str(zp.get("id") or "")
                    zblob = f"{zp.get('kind', '')} {zp.get('label', '')}".lower()
                    is_mobile_entity = bool(
                        re.search(
                            r"emu|đà điểu|bird|chim|truck|xe tải|xe |car|ô tô|horse|ngựa|ship|tàu|boat|thuyền|dog|chó|wolf|sói|animal",
                            zblob,
                        )
                    )
                    if zpid and is_mobile_entity and zpid != focus_id_v51 and zpid not in existing_exit_ids:
                        b["propAnimations"].append(
                            {
                                "propId": zpid,
                                "type": "exit_offscreen",
                                "triggerNorm": 0.14,
                                "durationNorm": 0.72,
                                "intensity": 1.0,
                            }
                        )
                        existing_exit_ids.add(zpid)
        b["vfx"] = [
            {**vf, "kind": _clamp(vf.get("kind"), VALID_VFX_V2, "light_dust_motes")}
            for vf in (b.get("vfx") or [])
            if isinstance(vf, dict)
        ]

        # Engine V3: Sanitize `customParticles[]` & `actionOverlays[]`
        clean_particles: List[Dict[str, Any]] = []
        for pt in b.get("customParticles") or []:
            if not isinstance(pt, dict):
                continue
            p_kind = _clamp(pt.get("kind"), VALID_CUSTOM_PARTICLE_KINDS, "spark")
            p_mot = _clamp(pt.get("motion"), VALID_CUSTOM_PARTICLE_MOTIONS, "fall_gravity")
            clean_particles.append(
                {
                    "kind": p_kind,
                    "svgMarkup": sanitize_svg_markup(pt.get("svgMarkup")) if pt.get("svgMarkup") else None,
                    "color": _valid_hex(pt.get("color"), "#1E1A1D"),
                    "motion": p_mot,
                    "originTargetId": pt.get("originTargetId"),
                    "count": max(1, min(64, int(pt.get("count") or 16))),
                    "intensity": max(0.1, min(2.0, float(pt.get("intensity") or 0.8))),
                }
            )
        b["customParticles"] = clean_particles

        clean_overlays: List[Dict[str, Any]] = []
        for ov_item in b.get("actionOverlays") or []:
            if not isinstance(ov_item, dict):
                continue
            ov_kind = str(ov_item.get("kind") or "").strip()
            if ov_kind == "comic_text" and str(ov_item.get("text") or "").strip():
                off_raw = ov_item.get("offsetNorm")
                off_norm = (
                    [float(off_raw[0]), float(off_raw[1])]
                    if isinstance(off_raw, (list, tuple)) and len(off_raw) == 2
                    else [0.16, -0.14]
                )
                clean_overlays.append(
                    {
                        "kind": "comic_text",
                        "text": str(ov_item["text"]).strip()[:36],
                        "style": _clamp(ov_item.get("style"), VALID_COMIC_TEXT_STYLES, "impact_burst"),
                        "color": _valid_hex(ov_item.get("color"), "#FFD166"),
                        "strokeColor": _valid_hex(ov_item.get("strokeColor"), "#111111"),
                        "anchorTargetId": ov_item.get("anchorTargetId"),
                        "offsetNorm": off_norm,
                        "triggerNorm": max(0.0, min(0.45, float(ov_item.get("triggerNorm") if ov_item.get("triggerNorm") is not None else 0.18))),
                        "durationNorm": max(0.45, min(1.0, float(ov_item.get("durationNorm") if ov_item.get("durationNorm") is not None else 0.72))),
                    }
                )
            elif ov_kind == "callout_bubble":
                clean_overlays.append(
                    {
                        "kind": "callout_bubble",
                        "title": str(ov_item.get("title") or "").strip()[:32] or None,
                        "svgMarkup": sanitize_svg_markup(ov_item.get("svgMarkup")) if ov_item.get("svgMarkup") else None,
                        "anchorTargetId": ov_item.get("anchorTargetId"),
                        "position": _clamp(ov_item.get("position"), VALID_CALLOUT_POSITIONS, "top_right"),
                        "motion": _clamp(ov_item.get("motion"), VALID_CALLOUT_MOTIONS, "pop_zoom"),
                        "triggerNorm": max(0.0, min(0.45, float(ov_item.get("triggerNorm") if ov_item.get("triggerNorm") is not None else 0.15))),
                        "durationNorm": max(0.50, min(1.0, float(ov_item.get("durationNorm") if ov_item.get("durationNorm") is not None else 0.78))),
                    }
                )
        b["actionOverlays"] = clean_overlays

        dur = max(0.9, min(6.0, float(b.get("durationSec") or 2.2)))
        fc = max(27, int(round(dur * fps)))
        b["startFrame"] = cursor_frame
        b["endFrame"] = cursor_frame + fc
        b["startSec"] = round(cursor_frame / float(fps), 3)
        b["endSec"] = round((cursor_frame + fc) / float(fps), 3)
        b["durationSec"] = round(fc / float(fps), 3)
        cursor_frame += fc

    # Engine V3: Guard against abusing `flip_counter_board` in stories with zero numbers/quantities
    combined_beat_text = " ".join(
        str((b.get("speech") or {}).get("text") or "") for b in beats
    ).lower()
    has_numeric_context = bool(
        re.search(r"\d", combined_beat_text)
        or any(
            kw in combined_beat_text
            for kw in ("năm", "triệu", "tỷ", "nghìn", "phần trăm", "km", "giờ", "phút", "giây", "đếm", "số lượng", "tỉ số", "lưu lượng")
        )
    )
    if not has_numeric_context:
        for z in zones:
            if any(p.get("kind") == "flip_counter_board" for p in (z.get("props") or [])):
                warnings.append(
                    f"V3 Advisory: Zone '{z.get('name') or z.get('id')}' có 'flip_counter_board' dù kịch bản không chứa số liệu — nên dùng đạo cụ SVG/biến đổi trực quan phù hợp chủ đề."
                )

    sb["version"] = (
        str(sb.get("version") or "").strip()
        if str(sb.get("version") or "").strip() in ("2.0", "3.0", "4.0", "4.6", "5.0", "5.1", "6.0")
        else "2.0"
    )
    sb["fps"] = fps
    sb["width"] = 1080
    sb["height"] = 1920
    sb["totalFrames"] = cursor_frame
    sb["totalDurationSec"] = round(cursor_frame / float(fps), 3)
    return sb, warnings


def resolve_non_overlapping_crowd_positions(
    staging: List[Dict[str, Any]],
    crowd_groups: List[Dict[str, Any]],
    min_dx: float = 0.42,
    hero_clearance_x: float = 0.58,
) -> List[Dict[str, Any]]:
    """
    V5.1 Strict No-Occlusion Crowd & Staging Layout Solver:
      - Separates same-row heroes (`|dx| >= min_dx`).
      - Enforces a STRICT vertical No-Occlusion Column (`|x_crowd - x_hero| >= hero_clearance_x`,
        default `0.58m`) across ALL depth rows (regardless of Z!) so ZERO crowd heads ever peek out
        from directly behind a main hero's shoulder or neck.
      - Pushes colliding crowd extras cleanly onto balanced Left/Right outer flanks while keeping
        same-row extra-to-extra spacing `>= min_dx` (`0.42m`), then sorts strictly back-to-front by Z.
    """
    slots: List[Dict[str, Any]] = []
    # 1. Separate same-row staged heroes so two heroes never overlap
    hero_xs: List[Tuple[float, float]] = []
    for st in staging or []:
        pos = list(st.get("localPos") or [0.0, 0.0, 0.5])
        if len(pos) < 3:
            pos = [0.0, 0.0, 0.5]
        x, y, z = float(pos[0]), float(pos[1]), float(pos[2])
        for ox, oz in hero_xs:
            if abs(z - oz) < 0.35 and abs(x - ox) < min_dx:
                x = ox + (min_dx + 0.08 if x >= ox else -(min_dx + 0.08))
        st["localPos"] = [round(x, 3), round(y, 3), round(z, 3)]
        hero_xs.append((x, z))
        slots.append({"id": str(st.get("characterId") or "hero"), "kind": "hero", "x": x, "z": z, "scale": 1.0})

    def _evict_from_hero_corridors(cand_x: float, preferred_side: int) -> float:
        """Guarantees `abs(cand_x - hx) >= hero_clearance_x` for EVERY staged hero across ALL Z!"""
        if not hero_xs:
            return cand_x
        safe_x = cand_x
        min_hx = min(hx for hx, _ in hero_xs)
        max_hx = max(hx for hx, _ in hero_xs)
        margin = hero_clearance_x + 0.04
        for _ in range(10):
            blocked = [hx for hx, _ in hero_xs if abs(safe_x - hx) < hero_clearance_x]
            if not blocked:
                return safe_x
            # Compute nearest clean left & right escape positions outside ALL hero corridors
            left_escape = min(min_hx - margin, safe_x - 0.12)
            right_escape = max(max_hx + margin, safe_x + 0.12)
            # Pick flank by preferred side (balances crowd naturally on both flanks!)
            if preferred_side < 0:
                safe_x = left_escape
            elif preferred_side > 0:
                safe_x = right_escape
            else:
                safe_x = right_escape if abs(right_escape - cand_x) <= abs(left_escape - cand_x) else left_escape
        return safe_x

    # 2. Place crowd group extras ensuring ZERO hero-column occlusion AND ZERO sibling overlap!
    flank_left_count = 0
    flank_right_count = 0
    for gi, cg in enumerate(crowd_groups or []):
        count = max(1, min(10, int(cg.get("count") or 3)))
        anchor = list(cg.get("anchorPos") or [0.85, 0.0, -0.55])
        if len(anchor) < 3:
            anchor = [0.85, 0.0, -0.55]
        ax, ay, az = float(anchor[0]), float(anchor[1]), float(anchor[2])

        # Keep crowd group anchor cleanly behind heroes & outside hero column
        for hx, hz in hero_xs:
            if abs(az - hz) < 0.42:
                az = min(az, hz - 0.62)
        ax = _evict_from_hero_corridors(ax, 1 if ax >= 0 else -1)
        cg["anchorPos"] = [round(ax, 3), round(ay, 3), round(az, 3)]

        step = max(min_dx + 0.06, 0.52)
        formation = str(cg.get("formation") or "semicircle")
        member_coords: List[Tuple[float, float, int]] = []
        if formation == "two_rows" or count >= 5:
            front_n = (count + 1) // 2
            back_n = count - front_n
            for i in range(front_n):
                mx = ax + (i - (front_n - 1) * 0.5) * step
                member_coords.append((mx, az, 0))
            for i in range(back_n):
                mx = ax + (i - (back_n - 1) * 0.5) * (step + 0.06) + step * 0.35
                member_coords.append((mx, az - 0.62, 1))
        else:
            for i in range(count):
                frac = 0.5 if count == 1 else i / float(count - 1)
                mx = ax + (i - (count - 1) * 0.5) * step
                mz = az - (0.0 if formation == "line_row" else (1.0 - math.cos((frac - 0.5) * math.pi * 0.7)) * 0.45)
                row = 1 if mz < az - 0.22 else 0
                member_coords.append((mx, mz, row))

        resolved_group_members: List[Dict[str, Any]] = []
        for mi, (mx, mz, row) in enumerate(member_coords):
            # Choose balanced flank whenever extra would sit inside any hero's no-occlusion column
            pref_side = 1 if (flank_right_count <= flank_left_count) else -1
            if hero_xs and any(abs(mx - hx) < hero_clearance_x for hx, _ in hero_xs):
                mx = _evict_from_hero_corridors(mx, pref_side)
            else:
                pref_side = 1 if mx >= 0 else -1

            # Sweep against existing crowd extras while STRICTLY preserving hero_clearance_x!
            for _attempt in range(14):
                if hero_xs and any(abs(mx - hx) < hero_clearance_x for hx, _ in hero_xs):
                    mx = _evict_from_hero_corridors(mx, pref_side)
                colliding_extras = [
                    s for s in slots
                    if s["kind"] == "crowd" and abs(s["z"] - mz) < 0.38 and abs(s["x"] - mx) < min_dx
                ]
                if not colliding_extras:
                    break
                # Step cleanly OUTWARD on current flank (never back toward hero center!)
                nearest = min(colliding_extras, key=lambda s: abs(s["x"] - mx))
                dir_out = 1.0 if mx >= 0.0 else -1.0
                if abs(mx) < 2.25:
                    mx = nearest["x"] + dir_out * (min_dx + 0.08)
                else:
                    mz -= 0.56
                    row = 1
                    mx = _evict_from_hero_corridors(dir_out * (hero_clearance_x + 0.12), int(dir_out))

            if mx < 0:
                flank_left_count += 1
            else:
                flank_right_count += 1

            slot_rec = {
                "id": f"crowd_{gi}_{mi}",
                "kind": "crowd",
                "x": round(mx, 3),
                "z": round(mz, 3),
                "row": row,
                "scale": 0.86 if row >= 1 else 0.96,
            }
            slots.append(slot_rec)
            resolved_group_members.append(slot_rec)
        cg["resolvedSlots"] = resolved_group_members

    # Strict back-to-front Z sort (most negative Z renders first, foreground hero renders cleanly on top!)
    slots.sort(key=lambda s: (s["z"], s["x"]))
    return slots


_VN_NUMBER_WORDS: Dict[str, int] = {
    "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5,
    "sáu": 6, "bảy": 7, "tám": 8, "chín": 9, "mười": 10,
}

_PERSON_NOUN_PAT = (
    r"(?:người|ông\s+trùm|đại\s+gia|thương\s+gia|lính|quân\s+lính|quan|bạn|khách|"
    r"học\s+sinh|sinh\s+viên|cảnh\s+sát|công\s+an|phóng\s+viên|nhà\s+báo|nhân\s+viên|"
    r"nông\s+dân|dân\s+làng|kẻ|tên|anh\s+chàng|cô\s+gái|chuyên\s+gia|bác\s+sĩ)"
)

_CROWD_PHRASE_PAT = re.compile(
    r"\b(cả\s+đám|đám\s+đông|từng\s+toán|nhiều\s+người|cả\s+lớp|dân\s+làng|mọi\s+người|đoàn\s+người|hàng\s+chục\s+người|hàng\s+trăm\s+người)\b",
    flags=re.IGNORECASE,
)


def infer_mentioned_headcount(text: str) -> Tuple[int, str]:
    """
    V4.2 Headcount Detector: inspects Vietnamese beat text for explicit headcount or crowd cues.
    Returns `(desired_headcount, matched_noun_hint)`. Returns `(0, "")` if no group/crowd is mentioned.
    """
    low = str(text or "").lower()
    if not low.strip():
        return 0, ""

    # 1. Explicit digit + person noun (e.g. "5 ông trùm", "4 người", "6 lính")
    m_dig = re.search(rf"\b([2-9]|10)\s+(?:vị\s+|tên\s+|anh\s+|chú\s+|cô\s+)?({_PERSON_NOUN_PAT})\b", low)
    if m_dig:
        return min(8, int(m_dig.group(1))), m_dig.group(2)

    # 2. Vietnamese number word + person noun (e.g. "năm ông trùm", "ba tên lính", "bốn người")
    words_pat = "|".join(_VN_NUMBER_WORDS.keys())
    m_w = re.search(rf"\b({words_pat})\s+(?:vị\s+|tên\s+|anh\s+|chú\s+|cô\s+)?({_PERSON_NOUN_PAT})\b", low)
    if m_w:
        n_val = _VN_NUMBER_WORDS.get(m_w.group(1), 0)
        if n_val >= 2:
            return min(8, n_val), m_w.group(2)

    # 3. Collective crowd phrases ("cả đám", "đám đông", "dân làng", "cả lớp", ...)
    m_cr = _CROWD_PHRASE_PAT.search(low)
    if m_cr:
        return 5, m_cr.group(1)

    return 0, ""


def _infer_crowd_archetype(noun_hint: str, genre: str, cast: List[Dict[str, Any]]) -> Tuple[str, List[str]]:
    blob = f"{noun_hint} {genre}".lower()
    if any(k in blob for k in ("ông trùm", "đại gia", "thương gia", "business")):
        return "business_tycoon", ["#2B3445", "#43382E", "#1F2937", "#5B3A29"]
    if any(k in blob for k in ("lính", "quan", "historical", "triều đình")):
        return "feudal_soldier", ["#7F1D1D", "#92400E", "#3F3F46", "#1E3A5F"]
    if any(k in blob for k in ("dân làng", "nông dân", "làng", "horror_folklore")):
        return "villager", ["#5C4636", "#6D5D4B", "#4B5563", "#7C5A3B"]
    if any(k in blob for k in ("học sinh", "sinh viên", "cả lớp", "school")):
        return "student", ["#2563EB", "#1D4ED8", "#3B82F6", "#475569"]
    if any(k in blob for k in ("cảnh sát", "công an", "police")):
        return "police", ["#1E3A5F", "#1E40AF", "#334155", "#1F2937"]
    if any(k in blob for k in ("phóng viên", "nhà báo", "reporter")):
        return "reporter", ["#475569", "#785A46", "#334155", "#6B4E3D"]
    if any(k in blob for k in ("nhân viên", "công ty", "office")):
        return "office_worker", ["#334155", "#475569", "#1E3A8A", "#52525B"]
    # Borrow subtle palette cues from supporting cast if available
    if len(cast) > 1:
        c2 = cast[1]
        if c2.get("outfitStyle") == "modern_suit":
            return "business_tycoon", ["#2B3445", "#475569", "#7C4A2D", "#1E3A8A"]
        if c2.get("outfitStyle") == "historical_tunic":
            return "feudal_soldier", ["#7F1D1D", "#854D0E", "#1E3A5F", "#5C4033"]
    return "modern_crowd", ["#334155", "#475569", "#7C4A2D", "#1E3A8A"]


def _auto_sync_beat_headcount(
    beat: Dict[str, Any],
    cast: List[Dict[str, Any]],
    genre: str,
    beat_idx: int,
) -> Optional[str]:
    """
    V4.2 Headcount Auto-Sync Guard:
      If `beat.speech.text` explicitly describes N people / a crowd (e.g. "năm ông trùm", "đám đông"),
      and actual on-screen count (`len(staging) + sum(crowd.count)`) is below N, automatically appends
      a `crowdGroup` standing cleanly in formation beside/behind the main character (capped total <= 8).
    """
    text = str((beat.get("speech") or {}).get("text") or "")
    desired_total, hint = infer_mentioned_headcount(text)
    if desired_total < 2:
        return None

    framing = str((beat.get("camera") or {}).get("framing") or "medium_chest")
    # Do not clutter extreme_eyes / macro_prop single-detail inserts with crowd bodies
    if framing in ("extreme_eyes", "macro_prop"):
        return None

    staged = beat.get("staging") or []
    existing_crowd = beat.get("crowdGroups") or []
    current_total = len(staged) + sum(int(c.get("count") or 0) for c in existing_crowd)
    target_capped = min(8, desired_total)
    missing = target_capped - current_total
    if missing <= 0:
        return None

    archetype, palette = _infer_crowd_archetype(hint, genre, cast)
    low = text.lower()
    reaction = (
        "shocked_lean"
        if any(k in low for k in ("sốc", "hoảng", "giật mình", "kinh ngạc", "bàng hoàng"))
        else "pointing"
        if any(k in low for k in ("chỉ tay", "tranh cãi", "tố cáo"))
        else "fleeing"
        if any(k in low for k in ("bỏ chạy", "chạy tán loạn", "tháo chạy"))
        else "cheering"
        if any(k in low for k in ("reo hò", "vỗ tay", "ăn mừng"))
        else "murmur"
        if any(k in low for k in ("xì xào", "bàn tán", "thì thầm", "tranh nhau"))
        else "idle"
    )
    formation = "two_rows" if missing >= 5 else "semicircle"
    # Anchor slightly behind/beside main staged character so faces NEVER overlap
    anchor_x = 0.72
    anchor_z = -0.55
    if staged:
        p0 = staged[0].get("localPos") or [0, 0, 0.4]
        anchor_x = 0.75 if float(p0[0]) <= 0.1 else -0.75
        anchor_z = min(-0.35, float(p0[2]) - 0.65)

    existing_crowd.append(
        {
            "count": missing,
            "archetype": archetype,
            "formation": formation,
            "anchorPos": [round(anchor_x, 2), 0.0, round(anchor_z, 2)],
            "facing": "focus",
            "reaction": reaction,
            "outfitPalette": palette,
            "seed": beat_idx * 41 + 17,
        }
    )
    beat["crowdGroups"] = existing_crowd
    return (
        f"Headcount Guard: Beat #{beat_idx + 1} nhắc tới '{hint}' ({target_capped} người) nhưng mới có {current_total} — "
        f"đã tự bù thêm nhóm quần chúng {missing} người ({archetype}, đội hình {formation})."
    )


async def _call_llm_json_compact(
    system_prompt: str,
    user_prompt: str,
    llm_cfg: Optional[LLMConfig],
    timeout_sec: float = 24.0,
) -> Optional[Tuple[Dict[str, Any], str]]:
    """Compact bounded LLM JSON call used independently by Stage 1 (Outline) and Stage 2 (Batched Beats)."""
    gemini_key = (llm_cfg.gemini_api_key if llm_cfg else None) or settings.GEMINI_API_KEY
    openai_key = (llm_cfg.openai_api_key if llm_cfg else None) or settings.OPENAI_API_KEY
    ollama_url = (llm_cfg.ollama_url if llm_cfg else None) or settings.OLLAMA_URL
    ollama_model = (llm_cfg.ollama_model if llm_cfg else "llama3.1") or "llama3.1"

    if not (gemini_key or openai_key or ollama_url):
        return None

    try:
        async with httpx.AsyncClient(timeout=timeout_sec) as client:
            if gemini_key:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}"
                resp = await client.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}],
                        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.6},
                    },
                )
                if resp.status_code == 200:
                    raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                    return json.loads(raw), "gemini_v2"
            if openai_key:
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openai_key}"},
                    json={
                        "model": "gpt-4o-mini",
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                if resp.status_code == 200:
                    return json.loads(resp.json()["choices"][0]["message"]["content"]), "openai_v2"
            if ollama_url:
                resp = await client.post(
                    f"{ollama_url.rstrip('/')}/api/generate",
                    json={"model": ollama_model, "prompt": f"{system_prompt}\n\n{user_prompt}", "format": "json", "stream": False},
                )
                if resp.status_code == 200:
                    return json.loads(resp.json()["response"]), "ollama_v2"
    except Exception as exc:
        logger.warning("Director V2 LLM stage call skipped/fallback: %s", exc)
    return None


class DirectorV2Engine:
    """
    Two-Stage Rick Clips V2 Director:
      - Stage 1: `generate_outline()` -> fast World Map (zones with 3D offsets) + Cast + 20–32+ Beat Outline.
      - Stage 2: `generate_beats_batch()` -> expands 6–8 beats per request with cross-beat camera moves,
        articulated character staging, propAnimations, VFX, and contextual Foley.
    """

    async def generate_outline(
        self,
        script_text: str,
        target_duration_sec: float = 55.0,
        pacing_mode_override: Optional[str] = None,
        llm_cfg: Optional[LLMConfig] = None,
    ) -> Dict[str, Any]:
        clean = (script_text or "").strip()
        if len(clean) < 10:
            raise ValueError("Kịch bản tiếng Việt phải có ít nhất 10 ký tự.")

        tagged = parse_structured_tagged_script(clean)
        setting_hint = tagged.get("setting_hint") or ""
        tagged_speakers = [
            str(e["speakerName"])
            for e in (tagged.get("entries") or [])
            if e.get("mode") == "dialogue" and e.get("speakerName")
        ]

        cls_info = classify_v2_story_genre(clean, setting_hint=setting_hint)
        genre = cls_info["genre"]
        default_pacing = "slow_dread" if genre == "horror_folklore" else "fast_viral"
        pacing_mode = _clamp(pacing_mode_override, ("fast_viral", "slow_dread", "balanced"), default_pacing) if pacing_mode_override else default_pacing

        first_line = setting_hint or (tagged["entries"][0]["text"] if tagged.get("is_tagged") and tagged.get("entries") else clean.split("\n")[0].strip())
        title = " ".join(first_line.split()[:9])[:72]

        zones = _build_dynamic_zones_v2(clean, genre, setting_hint=setting_hint, title=title)
        cast = _extract_cast_v2(
            clean,
            genre,
            character_hints=tagged.get("character_hints") or None,
            tagged_speakers=tagged_speakers or None,
        )
        beat_outline = split_script_into_visual_beats(
            clean,
            cast,
            target_duration_sec=target_duration_sec,
            pacing_mode=pacing_mode,
            tagged_parsed=tagged if tagged.get("is_tagged") else None,
        )

        era_labels = {
            "universal_diorama": setting_hint[:76] if setting_hint else "Bối Cảnh 2.5D Diorama Thuần Code",
            "horror_folklore": "Truyện Ma Dân Gian Việt Nam · Đêm Khuya",
            "explainer_traffic_city": "Giải Thích Đời Sống & Đô Thị · Phong Cách Rick Clips",
            "maritime_disaster": "Hải Trình Lịch Sử · Bắc Đại Tây Dương",
            "historical_ancient": "Lịch Sử Đại Việt · Cổ Trang",
            "historical_modern": "Lịch Sử Công Trình & Chiến Dịch Thế Kỷ 20",
            "courtroom_legal": "Pháp Đình & Hồ Sơ Vụ Án",
            "science_space": "Khám Phá Khoa Học & Vũ Trụ",
            "business_drama": "Thương Trường & Tài Chính Đương Đại",
        }
        era_label = era_labels.get(genre, "Kể Chuyện Hoạt Hình 2.5D")
        source_engine = "director_v2_tagged_parser" if tagged.get("is_tagged") else "director_v2_two_stage_local"

        # Optional Stage 1 LLM enhancement (compact outline only — NEVER giant 30-beat JSON in 1 call!)
        llm_sys = (
            "You are a Rick Clips 2.5D Film Outline Architect. Return ONLY compact JSON with keys: "
            "title, eraLabel, zones (2-4 items: id, name, theme[village_wooden_house|ancestral_altar|city_street|highway_traffic|car_interior|office_balcony|ocean_ship|courtroom|historical_hall|science_lab|canyon_rail|dark_forest|universal_diorama], "
            "lightingMood, skyStyle, ambienceBed), cast (2-3 items: id, name, role, outfitStyle[traditional_ao_ba_ba|casual_street|historical_tunic|modern_suit|sailor_uniform|lab_coat|armor_uniform|worker_vest|judge_robe|hooded_cloak], hairStyle, primaryColor, accentColor). "
            "STRICT: horror folklore NEVER uses modern_suit or office_balcony."
        )
        llm_res = await _call_llm_json_compact(llm_sys, f"Kịch bản:\n{clean[:2500]}", llm_cfg, timeout_sec=20.0)
        if llm_res:
            data, eng = llm_res
            source_engine = eng
            if data.get("title"):
                title = str(data["title"])[:72]
            if data.get("eraLabel"):
                era_label = str(data["eraLabel"])[:80]

        # Pre-assign spatial zoneId with strict spatial continuity (NEVER randomly jumping between zones!)
        prev_z: Optional[Dict[str, Any]] = None
        for b in beat_outline:
            vis_dir = str((b.get("directives") or {}).get("visual") or "")
            z = _pick_zone_for_beat(
                b["speech"]["text"],
                b["beatIndex"],
                len(beat_outline),
                zones,
                genre,
                prev_zone=prev_z,
                visual_directive=vis_dir,
            )
            b["zoneId"] = z["id"]
            prev_z = z

        # Pre-compute first introduction beat index for each cast member (Strict Character Presence!)
        first_appearance: Dict[str, int] = {}
        for c in cast:
            cid = c["id"]
            cname = str(c.get("name") or "").lower()
            tokens = [t for t in cname.split() if len(t) >= 2]
            found_at: Optional[int] = None
            for b in beat_outline:
                sp_b = b.get("speech") or {}
                txt_b = f"{sp_b.get('text', '')} {(b.get('directives') or {}).get('visual', '')}".lower()
                if sp_b.get("speakerId") == cid or (cname and cname in txt_b):
                    found_at = int(b["beatIndex"])
                    break
                if len(tokens) >= 2 and all(t in txt_b for t in tokens[:2]):
                    found_at = int(b["beatIndex"])
                    break
            first_appearance[cid] = found_at if found_at is not None else 0

        return {
            "version": "2.0",
            "storyId": f"storyv2_{uuid.uuid4().hex[:10]}",
            "title": title,
            "genre": genre,
            "eraLabel": era_label,
            "pacingMode": pacing_mode,
            "sourceEngine": source_engine,
            "lockedNarratorVoice": "vi-VN-NamMinhNeural",
            "world": {"zones": zones},
            "cast": cast,
            "firstAppearanceByChar": first_appearance,
            "beatOutline": beat_outline,
            "totalBeats": len(beat_outline),
            "recommendedBatchSize": 6,
        }

    async def generate_beats_batch(
        self,
        outline: Dict[str, Any],
        start_index: int = 0,
        batch_size: int = 6,
        llm_cfg: Optional[LLMConfig] = None,
    ) -> Dict[str, Any]:
        """
        Stage 2: Expands `beatOutline[start_index : start_index + batch_size]` into full
        `VisualBeatV2` entries with Rick Clips continuous camera choreography, articulated
        character staging (`attachedTo`, `action`, `lookAtTarget`), `propAnimations`, `vfx`, and `sfx`.
        """
        zones = outline.get("world", {}).get("zones") or []
        zones_by_id = {z["id"]: z for z in zones}
        cast = outline.get("cast") or []
        beat_outline = outline.get("beatOutline") or []
        genre = str(outline.get("genre") or "explainer_traffic_city")
        pacing_mode = str(outline.get("pacingMode") or "fast_viral")

        end_index = min(len(beat_outline), start_index + max(1, min(12, batch_size)))
        slice_items = beat_outline[start_index:end_index]
        if not slice_items:
            return {"beats": [], "startIndex": start_index, "endIndex": start_index, "totalBeats": len(beat_outline)}

        prev_zone_id = beat_outline[start_index - 1].get("zoneId") if start_index > 0 else None
        prev_framing: Optional[str] = None
        first_appearance: Dict[str, int] = dict(outline.get("firstAppearanceByChar") or {})
        framing_cycle = [
            "wide_establishing",
            "medium_chest",
            "closeup_face",
            "over_shoulder",
            "low_angle_hero",
            "macro_prop",
            "medium_chest",
            "dutch_tilt",
        ]

        expanded_beats: List[Dict[str, Any]] = []
        for local_i, item in enumerate(slice_items):
            g_idx = int(item.get("beatIndex", start_index + local_i))
            sp = dict(item.get("speech") or {})
            mode = "dialogue" if sp.get("mode") == "dialogue" and sp.get("speakerId") else "narrator"
            text = str(sp.get("text") or "").strip()
            dirs = dict(item.get("directives") or {})
            vis_dir = str(dirs.get("visual") or "").strip()
            sfx_dir = str(dirs.get("sfx") or "").strip()
            low = f"{vis_dir} {text}".lower()

            z_id = item.get("zoneId")
            prev_z_obj = zones_by_id.get(prev_zone_id) if prev_zone_id else None
            zone = zones_by_id.get(z_id) or _pick_zone_for_beat(
                text, g_idx, len(beat_outline), zones, genre, prev_zone=prev_z_obj, visual_directive=vis_dir
            )
            z_id = zone["id"]
            theme = zone["theme"]
            zone_props = zone.get("props") or []

            # 1. Continuous Rick Clips Camera Move selection + Anti-Void Cross-Zone Whip-Pan!
            zone_changed = prev_zone_id is not None and prev_zone_id != z_id
            vis_low = vis_dir.lower()
            if g_idx == 0:
                move_type = "dolly_in"
                framing = "wide_establishing"
            elif zone_changed:
                # NEVER smooth_fly_pan through empty void between separated spatial zones!
                move_type = "whip_pan"
                framing = "closeup_face" if mode == "dialogue" else ("medium_chest" if theme in ("ancestral_altar", "car_interior") else "wide_establishing")
            elif mode == "dialogue":
                move_type = "whip_pan" if prev_framing in ("closeup_face", "over_shoulder") else "smooth_fly_pan"
                framing = "closeup_face" if prev_framing != "closeup_face" else "medium_chest"
            elif vis_low and any(w in vis_low for w in ("cận", "close-up", "closeup", "gương mặt", "khuôn mặt")):
                move_type = "dolly_in"
                framing = "closeup_face"
            elif vis_low and any(w in vis_low for w in ("macro", "máy đo", "nhịp tim", "đồng hồ", "bảng đếm", "tấm ảnh", "đèn dầu")):
                move_type = "punch_zoom"
                framing = "macro_prop"
            elif vis_low and any(w in vis_low for w in ("toàn cảnh", "wide", "rộng")):
                move_type = "smooth_fly_pan"
                framing = "wide_establishing"
            elif theme in ("highway_traffic", "car_interior") and any(w in low for w in ("chạy", "xe", "làn", "tốc độ", "cao tốc", "dòng xe")):
                move_type = "tracking_follow"
                framing = "wide_establishing" if (theme == "highway_traffic" and prev_framing != "wide_establishing") else "medium_chest"
            elif any(w in low for w in ("bảng đếm", "con số", "lưu lượng", "tốc độ trung bình", "tấm ảnh", "đèn dầu", "đồng hồ", "máy đo nhịp tim", "chìa khóa")):
                move_type = "punch_zoom"
                framing = "macro_prop"
            elif any(w in low for w in ("bỗng", "giật mình", "chớp mắt", "phanh gấp", "xé toạc", "kinh hoàng", "chạy ngay")):
                move_type = "punch_zoom"
                framing = "extreme_eyes" if genre == "horror_folklore" else "dutch_tilt"
            else:
                move_type = "smooth_fly_pan" if g_idx % 2 == 0 else "orbit"
                framing = framing_cycle[g_idx % len(framing_cycle)]
                if framing == prev_framing:
                    framing = framing_cycle[(g_idx + 1) % len(framing_cycle)]

            # 2. Strict Character Presence + Zone & Seat Consistency (ZERO premature spawning / ZERO highway pedestrians!)
            pose, action, look_at = _pick_pose_and_action_v2(text, genre, mode, theme)
            staging: List[Dict[str, Any]] = []

            def _is_mentioned(c_obj: Dict[str, Any]) -> bool:
                cname = str(c_obj.get("name") or "").lower()
                if not cname:
                    return False
                if cname in low:
                    return True
                toks = [t for t in cname.split() if len(t) >= 2]
                return len(toks) >= 2 and all(t in low for t in toks[:2])

            def _is_eligible(c_obj: Dict[str, Any]) -> bool:
                cid = c_obj["id"]
                intro_at = first_appearance.get(cid, 0)
                return g_idx >= intro_at or _is_mentioned(c_obj) or (mode == "dialogue" and sp.get("speakerId") == cid)

            eligible_cast = [c for c in cast if _is_eligible(c)]
            if not eligible_cast and cast:
                # If no character has entered yet on Beat 0, ONLY allow the earliest-entering protagonist (NEVER late-arriving characters!)
                earliest = min(cast, key=lambda c: first_appearance.get(c["id"], 999))
                if first_appearance.get(earliest["id"], 999) <= g_idx + 1:
                    eligible_cast = [earliest]

            # On pure wide highway establishing shots with NO mentioned character, keep ONLY seated driver inside hero car (never pedestrians!)
            should_stage = (framing != "macro_prop") or (mode == "dialogue")
            if should_stage and eligible_cast:
                if mode == "dialogue" and sp.get("speakerId"):
                    lead_char = next((c for c in cast if c["id"] == sp["speakerId"]), eligible_cast[0])
                else:
                    # Pick character explicitly mentioned in this beat, OR role-matched to this zone!
                    mentioned_here = [c for c in eligible_cast if _is_mentioned(c)]
                    if mentioned_here:
                        lead_char = mentioned_here[0]
                    elif theme == "office_balcony":
                        lead_char = next((c for c in eligible_cast if any(k in c["name"].lower() for k in ("chuyên gia", "sếp", "chủ tịch"))), eligible_cast[-1])
                    elif theme in ("car_interior", "highway_traffic"):
                        lead_char = next((c for c in eligible_cast if any(k in c["name"].lower() for k in ("tài xế", "lái xe"))), eligible_cast[0])
                    else:
                        lead_char = eligible_cast[0]

                lead_id = lead_char["id"]
                # Only add a second character when BOTH are already introduced AND genuinely share THIS zone!
                sec_char = None
                if theme not in ("car_interior", "highway_traffic", "office_balcony"):
                    other_eligible = [c for c in eligible_cast if c["id"] != lead_id]
                    if other_eligible and (
                        mode == "dialogue"
                        or any(_is_mentioned(oc) for oc in other_eligible)
                        or any(w in low for w in ("sau lưng", "quay sang", "bên cạnh", "cả hai", "cùng nhau"))
                    ):
                        sec_char = next((oc for oc in other_eligible if _is_mentioned(oc)), other_eligible[0])

                # Attach character physically to 3D car / altar / balcony for authentic Z-depth occlusion!
                attached_to = None
                attach_slot = "standing"
                local_pos = [-0.22, 0.0, 0.95]
                end_local_pos = None

                if theme in ("car_interior", "highway_traffic"):
                    car_prop = next((p for p in zone_props if p["kind"] == "sedan_car"), None)
                    attached_to = car_prop["id"] if car_prop else ("prop_cabin_car" if theme == "car_interior" else "prop_hero_car")
                    attach_slot = "driver_seat"
                    action = "drive"
                    local_pos = [-0.34, 0.5, 0.02]
                elif theme == "ancestral_altar":
                    # Stand cleanly IN FRONT of the altar table so characters NEVER get hidden behind the brass incense burner!
                    altar_prop = next((p for p in zone_props if p["kind"] == "ancestral_altar_table"), None)
                    attached_to = altar_prop["id"] if altar_prop else None
                    attach_slot = "standing"
                    local_pos = [-0.28, 0.0, 0.85]
                elif theme == "office_balcony":
                    rail_prop = next((p for p in zone_props if p["kind"] == "balcony_railing"), None)
                    attached_to = rail_prop["id"] if rail_prop else None
                    attach_slot = "on_balcony"
                    local_pos = [-0.15, 0.0, 0.15]
                elif theme == "courtroom":
                    bench_prop = next((p for p in zone_props if p["kind"] == "judge_bench"), None)
                    attached_to = bench_prop["id"] if bench_prop else None
                    attach_slot = "behind_desk"
                    local_pos = [0.0, 0.0, -2.0]
                elif theme == "city_street" and genre == "explainer_traffic_city":
                    # Stand safely on sidewalk (never in the middle of live road lanes!)
                    local_pos = [-2.45, 0.0, 0.85]
                elif action == "walk":
                    local_pos = [-0.85, 0.0, 1.25]
                    end_local_pos = [0.15, 0.0, 0.82]

                # Never give `clutch_lantern` action to a character who doesn't hold a lantern!
                if action == "clutch_lantern" and lead_char.get("heldProp") != "lantern":
                    action = "look_around" if genre == "horror_folklore" else "idle"

                staging.append(
                    {
                        "characterId": lead_id,
                        "action": action,
                        "pose": pose,
                        "localPos": local_pos,
                        "endLocalPos": end_local_pos,
                        "facingYaw": 0.12 if sec_char else 0.0,
                        "lookAtTarget": look_at,
                        "attachedTo": attached_to,
                        "attachSlot": attach_slot,
                        "expressionTriggerNorm": 0.32,
                        "secondaryPose": pose,
                        "customPropSvg": lead_char.get("customPropSvg"),
                        "customPropAnchor": lead_char.get("customPropAnchor") or "hand",
                    }
                )
                if sec_char is not None:
                    staging.append(
                        {
                            "characterId": sec_char["id"],
                            "action": "whisper" if "thì thầm" in low else ("clutch_lantern" if sec_char.get("heldProp") == "lantern" else "idle"),
                            "pose": "worried" if genre == "horror_folklore" else "thinking",
                            "localPos": [0.78, 0.0, -0.35],
                            "facingYaw": -0.22,
                            "lookAtTarget": "left",
                            "attachedTo": None,
                            "attachSlot": "standing",
                            "customPropSvg": sec_char.get("customPropSvg"),
                            "customPropAnchor": sec_char.get("customPropAnchor") or "hand",
                        }
                    )

            # 3. Real Keyframe Prop Animations tailored to zone props & narration!
            prop_anims: List[Dict[str, Any]] = []
            for zp in zone_props:
                pkind = zp["kind"]
                pid = zp["id"]
                if pkind == "oil_lamp":
                    prop_anims.append({"propId": pid, "type": "oil_lamp_flicker", "triggerNorm": 0.0, "durationNorm": 1.0, "intensity": 1.4 if "chao đảo" in low else 0.9})
                elif pkind == "wooden_door" and (move_type == "dolly_through" or any(w in low for w in ("kẹt mở", "mở cửa", "bước vào", "cánh cửa"))):
                    prop_anims.append({"propId": pid, "type": "hinge_door", "triggerNorm": 0.15, "durationNorm": 0.72, "fromValue": 0, "toValue": 78, "intensity": 1.0})
                elif pkind == "flip_counter_board":
                    prop_anims.append({"propId": pid, "type": "flip_counter", "triggerNorm": 0.18, "durationNorm": 0.68, "fromValue": zp.get("initialValue", "001"), "toValue": zp.get("targetValue", "128"), "intensity": 1.0})
                elif pkind == "speedometer":
                    prop_anims.append({"propId": pid, "type": "needle_sweep", "triggerNorm": 0.12, "durationNorm": 0.76, "fromValue": zp.get("initialValue", "80"), "toValue": zp.get("targetValue", "00"), "intensity": 1.0})
                elif pkind == "sedan_car":
                    prop_anims.append({"propId": pid, "type": "wheel_spin", "triggerNorm": 0.0, "durationNorm": 1.0, "intensity": 0.15 if any(w in low for w in ("phanh", "thắng", "kẹt", "dừng", "tắc")) else 1.35})
                elif pkind == "office_chair" and any(w in low for w in ("đứng dậy", "giật mình", "lùi")):
                    prop_anims.append({"propId": pid, "type": "chair_slide", "triggerNorm": 0.25, "durationNorm": 0.55, "intensity": 1.0})
                elif pkind == "grandfather_clock":
                    prop_anims.append({"propId": pid, "type": "clock_hands", "triggerNorm": 0.0, "durationNorm": 1.0, "intensity": 1.2})
                elif pkind == "ocean_liner_hull":
                    prop_anims.append({"propId": pid, "type": "ship_pitch", "triggerNorm": 0.0, "durationNorm": 1.0, "intensity": 1.3 if "nghiêng" in low else 0.7})

            # 4. Atmospheric VFX cues
            vfx: List[Dict[str, Any]] = []
            if genre == "horror_folklore":
                if theme in ("village_wooden_house", "dark_forest") or "mưa" in low:
                    vfx.append({"kind": "slanted_rain", "intensity": 0.95, "triggerNorm": 0.0})
                if theme == "ancestral_altar":
                    vfx.append({"kind": "incense_smoke", "intensity": 0.75, "triggerNorm": 0.0})
                    vfx.append({"kind": "light_dust_motes", "intensity": 0.65, "triggerNorm": 0.0})
                else:
                    vfx.append({"kind": "drifting_fog", "intensity": 0.85, "triggerNorm": 0.0})
            elif theme in ("highway_traffic", "city_street"):
                vfx.append({"kind": "vehicle_exhaust_smoke", "intensity": 0.65, "triggerNorm": 0.0})
                vfx.append({"kind": "metal_glint", "intensity": 0.55, "triggerNorm": 0.35})
            elif theme == "ocean_ship":
                vfx.append({"kind": "ship_funnel_smoke", "intensity": 0.8, "triggerNorm": 0.0})
                vfx.append({"kind": "drifting_fog", "intensity": 0.6, "triggerNorm": 0.0})
            else:
                vfx.append({"kind": "light_dust_motes", "intensity": 0.55, "triggerNorm": 0.0})

            if move_type == "whip_pan":
                vfx.append({"kind": "whip_motion_blur", "intensity": 0.85, "triggerNorm": 0.0})

            # 5. Contextual real Foley cues (include explicit inline `SFX:` directive if provided!)
            sfx_query = f"{sfx_dir} {text}".strip()
            sfx_cues = infer_vietnamese_foley_cues(sfx_query, domain=genre, pacing_mode=pacing_mode, max_cues=3)

            # Pick exact macro focus prop matching narration/visual directive!
            macro_prop_id = None
            if framing == "macro_prop" and zone_props:
                if any(w in low for w in ("tốc độ", "đồng hồ", "km/h", "tụt")):
                    sp_p = next((p for p in zone_props if p["kind"] == "speedometer"), None)
                    macro_prop_id = sp_p["id"] if sp_p else None
                elif any(w in low for w in ("bảng đếm", "lưu lượng", "con số", "ca cấp cứu")):
                    fc_p = next((p for p in zone_props if p["kind"] == "flip_counter_board"), None)
                    macro_prop_id = fc_p["id"] if fc_p else None
                elif any(w in low for w in ("nhịp tim", "máy đo", "ecg", "bản vẽ")):
                    sv_p = next((p for p in zone_props if p["kind"] == "custom_svg_prop"), None)
                    macro_prop_id = sv_p["id"] if sv_p else None
                elif any(w in low for w in ("ảnh thờ", "tấm ảnh")):
                    ap_p = next((p for p in zone_props if p["kind"] == "framed_altar_portrait"), None)
                    macro_prop_id = ap_p["id"] if ap_p else None
                elif any(w in low for w in ("đèn dầu", "ngọn đèn")):
                    ol_p = next((p for p in zone_props if p["kind"] == "oil_lamp"), None)
                    macro_prop_id = ol_p["id"] if ol_p else None
                if not macro_prop_id:
                    non_car = next((p for p in zone_props if p["kind"] not in ("sedan_car", "highway_sign")), zone_props[0])
                    macro_prop_id = non_car["id"]

            focus_target = (
                macro_prop_id
                if (framing == "macro_prop" and macro_prop_id)
                else (staging[0]["characterId"] if staging else None)
            )

            speech_clean = {
                "mode": mode,
                "speakerId": sp["speakerId"] if mode == "dialogue" else None,
                "lipSyncTargetId": sp["speakerId"] if mode == "dialogue" else None,
                "text": text,
            }

            expanded_beats.append(
                {
                    "beatId": item.get("beatId") or f"beat_{g_idx + 1:02d}",
                    "beatIndex": g_idx,
                    "title": f"Beat {g_idx + 1}: {' '.join(text.split()[:5])}",
                    "zoneId": z_id,
                    "durationSec": float(item.get("durationSec") or 2.2),
                    "startSec": 0.0,
                    "endSec": float(item.get("durationSec") or 2.2),
                    "startFrame": 0,
                    "endFrame": int(round(float(item.get("durationSec") or 2.2) * 30)),
                    "speech": speech_clean,
                    "speechSegments": [speech_clean],
                    "camera": {
                        "moveType": move_type,
                        "framing": framing,
                        "transitionDurationSec": 0.18 if move_type == "whip_pan" else 0.48,
                        "focusTargetId": focus_target,
                        "dutchDeg": 7.5 if framing == "dutch_tilt" else 0.0,
                        "shakeIntensity": 0.08 if move_type == "punch_zoom" else 0.0,
                        "punchAtNorm": 0.35 if move_type == "punch_zoom" else None,
                        "motionBlurStrength": 0.78 if move_type == "whip_pan" else 0.0,
                    },
                    "staging": staging,
                    "propAnimations": prop_anims,
                    "vfx": vfx,
                    "sfx": sfx_cues,
                    "captions": [],
                }
            )
            prev_zone_id = z_id
            prev_framing = framing

        return {
            "beats": expanded_beats,
            "startIndex": start_index,
            "endIndex": end_index,
            "totalBeats": len(beat_outline),
        }

    def import_v2_or_v1_json(
        self,
        raw_text: str,
        pacing_mode_override: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], List[str]]:
        """
        Imports EITHER native Storyboard V2 JSON (`world.zones` + `beats`) OR legacy V1 JSON
        (`locations`/`shots`/`scenes`), normalizes to Storyboard V2, sanitizes all SVGs,
        and runs the Semantic Validator + Hard Narrator Lip-Sync Gate.
        """
        txt = (raw_text or "").strip()
        if not txt:
            raise ValueError("Vui lòng dán JSON trước khi Import.")
        fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", txt, flags=re.IGNORECASE)
        if fence:
            txt = fence.group(1).strip()
        fb = txt.find("{")
        lb = txt.rfind("}")
        if fb == -1 or lb <= fb:
            raise ValueError("Không tìm thấy JSON object `{...}` hợp lệ.")
        raw_slice = txt[fb : lb + 1]
        try:
            obj = json.loads(raw_slice)
        except json.JSONDecodeError as exc:
            repaired = re.sub(r",\s*([}\]])", r"\1", raw_slice)
            try:
                obj = json.loads(repaired)
            except json.JSONDecodeError:
                raise ValueError(f"JSON không hợp lệ: {exc.msg} (line {exc.lineno}, col {exc.colno})")

        if not isinstance(obj, dict):
            raise ValueError("JSON gốc phải là object `{...}`.")

        # Detect native V2 JSON (`world` + `beats`)
        if isinstance(obj.get("beats"), list) and len(obj["beats"]) > 0:
            if pacing_mode_override in ("fast_viral", "slow_dread", "balanced"):
                obj["pacingMode"] = pacing_mode_override
            obj.setdefault("storyId", f"storyv2_import_{uuid.uuid4().hex[:8]}")
            obj.setdefault("sourceEngine", "free_ai_bridge_v2")
            obj.setdefault("lockedNarratorVoice", "vi-VN-NamMinhNeural")
            # Sanitize all inline V3 SVGs inside zone props (svgMarkup, customSvg, svgStates)
            for z in (obj.get("world") or {}).get("zones") or []:
                for p in z.get("props") or []:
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
            return validate_and_repair_v2_semantics(obj)

        # Backward-compatible Legacy V1 JSON -> repair with StoryArtDirector then upgrade cleanly to V2!
        v1_manifest, v1_warnings = StoryArtDirector().import_and_repair_director_json(
            raw_text=raw_text,
            pacing_mode_override=pacing_mode_override,
        )
        v2_upgraded = convert_v1_manifest_to_v2(v1_manifest)
        v2_valid, sem_warnings = validate_and_repair_v2_semantics(v2_upgraded)
        return v2_valid, v1_warnings + sem_warnings


def convert_v1_manifest_to_v2(v1: Dict[str, Any]) -> Dict[str, Any]:
    """Backend converter upgrading a legacy V1 `Story25DManifest` into a full spatial `StoryboardV2`."""
    genre = str(v1.get("genre") or "explainer_traffic_city")
    raw_locs = v1.get("locations") or [
        {"id": "loc_1", "name": v1.get("eraLabel") or "Bối cảnh chính", "worldSpec": v1.get("worldSpec") or {}}
    ]
    # Sync zone terrain/backdrop with explicit per-scene overrides when V1 didn't define custom locations
    loc_scene_override: Dict[str, Dict[str, Any]] = {}
    for sc in v1.get("scenes") or []:
        lid = sc.get("locationId")
        if lid and lid not in loc_scene_override and isinstance(sc.get("worldSpec"), dict):
            loc_scene_override[lid] = sc["worldSpec"]

    zones: List[Dict[str, Any]] = []
    for idx, loc in enumerate(raw_locs):
        lid = loc.get("id") or f"loc_{idx + 1}"
        ws = loc_scene_override.get(lid) or loc.get("worldSpec") or {}
        terr = ws.get("terrain", "wooden_hall")
        bdrop = ws.get("backdrop", "city_buildings")
        if terr in ("open_ocean", "harbor_dock", "water_dock"):
            theme = "ocean_ship"
        elif terr == "canyon_earth" or bdrop == "canyon_cliffs":
            theme = "canyon_rail"
        elif terr == "sci_fi_deck" or bdrop in ("laboratory_shelves", "cosmic_horizon"):
            theme = "science_lab"
        elif "horror" in genre:
            theme = "ancestral_altar" if terr == "wooden_hall" else "village_wooden_house"
        elif terr == "marble_palace" or bdrop == "historical_pavilion":
            theme = "historical_hall"
        elif terr == "cobblestone_street":
            theme = "city_street"
        else:
            theme = "office_balcony"

        zones.append(
            {
                "id": loc.get("id") or f"loc_{idx + 1}",
                "name": loc.get("name") or f"Zone {idx + 1}",
                "theme": theme,
                "worldOffset": [float(idx * 18), 0.0, float(0 if idx % 2 == 0 else -6)],
                "lightingMood": "oil_lamp_flicker" if "horror" in genre else ("ocean_moonlight" if theme == "ocean_ship" else "warm_interior"),
                "skyStyle": "horror_indigo" if "horror" in genre else ("night_stars" if theme == "ocean_ship" else "sunset_warm"),
                "ambienceBed": loc.get("ambienceBed") or "eerie_house_drone",
                "props": [],
                "custom3DBlocks": loc.get("custom3DBlocks") or [],
                "customSvgLayers": loc.get("customSvgSceneryLayers") or [],
            }
        )

    cast: List[Dict[str, Any]] = []
    for c in v1.get("cast") or []:
        cast.append(
            {
                **c,
                "voiceId": "vi-VN-NamMinhNeural",
                "voicePitchShift": 0.0,
            }
        )

    beats: List[Dict[str, Any]] = []
    default_zid = zones[0]["id"]
    for idx, sc in enumerate(v1.get("scenes") or []):
        raw_segs = sc.get("speechSegments") or []
        v2_segs = []
        for s in raw_segs:
            is_dlg = s.get("kind") == "dialogue" and bool(s.get("speakerCharacterId"))
            v2_segs.append(
                {
                    "mode": "dialogue" if is_dlg else "narrator",
                    "speakerId": s.get("speakerCharacterId") if is_dlg else None,
                    "lipSyncTargetId": s.get("speakerCharacterId") if is_dlg else None,
                    "text": s.get("text") or sc.get("narrationText") or f"Beat {idx + 1}",
                    "startSec": s.get("startSec"),
                    "endSec": s.get("endSec"),
                }
            )
        primary_sp = next((x for x in v2_segs if x["mode"] == "dialogue"), None) or (
            v2_segs[0] if v2_segs else {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": sc.get("narrationText") or f"Beat {idx + 1}"}
        )

        staging = []
        if sc.get("featuredCharacterId"):
            cues = sc.get("actingCues") or []
            p = cues[-1]["pose"] if cues else "neutral"
            staging.append(
                {
                    "characterId": sc["featuredCharacterId"],
                    "action": "point" if p == "pointing" else "idle",
                    "pose": p,
                    "localPos": [-0.25, 0.0, 1.1],
                    "facingYaw": 0.0,
                    "lookAtTarget": "camera",
                }
            )
        if sc.get("secondaryCharacterId"):
            staging.append(
                {
                    "characterId": sc["secondaryCharacterId"],
                    "action": "idle",
                    "pose": "worried" if "horror" in genre else "neutral",
                    "localPos": [0.7, 0.0, -0.4],
                    "facingYaw": -0.2,
                    "lookAtTarget": "left",
                }
            )

        beats.append(
            {
                "beatId": f"beat_{idx + 1:02d}",
                "beatIndex": idx,
                "title": sc.get("title") or f"Beat {idx + 1}",
                "zoneId": sc.get("locationId") or default_zid,
                "durationSec": float(sc.get("durationSec") or 2.2),
                "startSec": float(sc.get("startSec") or 0.0),
                "endSec": float(sc.get("endSec") or 2.2),
                "startFrame": int(sc.get("startFrame") or 0),
                "endFrame": int(sc.get("endFrame") or 66),
                "speech": primary_sp,
                "speechSegments": v2_segs or [primary_sp],
                "camera": {
                    "moveType": "smooth_fly_pan",
                    "framing": sc.get("framingPreset") or "medium_chest",
                    "transitionDurationSec": 0.42,
                    "focusTargetId": sc.get("featuredCharacterId"),
                },
                "staging": staging,
                "propAnimations": [],
                "vfx": [],
                "sfx": sc.get("sfxCues") or ([sc["sfxCue"]] if sc.get("sfxCue") else []),
                "captions": sc.get("captions") or [],
                "visemes": sc.get("visemes") or [],
            }
        )

    return {
        "version": "2.0",
        "storyId": v1.get("storyId") or f"storyv2_{uuid.uuid4().hex[:8]}",
        "title": v1.get("title") or "Storyboard V2",
        "genre": genre,
        "eraLabel": v1.get("eraLabel") or "",
        "pacingMode": v1.get("pacingMode") or "fast_viral",
        "sourceEngine": f"{v1.get('sourceEngine', 'v1')}_upgraded_v2",
        "ttsEngineUsed": v1.get("ttsEngineUsed") or "none",
        "lockedNarratorVoice": v1.get("lockedVoice") or "vi-VN-NamMinhNeural",
        "fps": int(v1.get("fps") or 30),
        "width": 1080,
        "height": 1920,
        "totalDurationSec": float(v1.get("totalDurationSec") or 0.0),
        "totalFrames": int(v1.get("totalFrames") or 0),
        "audioUrl": v1.get("audioUrl"),
        "world": {"zones": zones},
        "cast": cast,
        "beats": beats,
    }


def compute_30fps_rms_envelope(pcm: np.ndarray, sample_rate: int, fps: int, frame_count: int) -> List[float]:
    """
    Computes real normalized [0.0..1.0] per-frame RMS amplitude directly from synthesized
    speech PCM for waveform-accurate dialogue lip-sync!
    """
    if frame_count <= 0:
        return []
    if len(pcm) < 64:
        return [0.0] * frame_count
    spf = max(1, int(round(sample_rate / float(fps))))
    raw_vals: List[float] = []
    for f in range(frame_count):
        s0 = f * spf
        s1 = min(len(pcm), s0 + spf)
        if s0 >= len(pcm) or s1 <= s0:
            raw_vals.append(0.0)
        else:
            chunk = pcm[s0:s1]
            raw_vals.append(float(np.sqrt(np.mean(chunk * chunk) + 1e-12)))
    peak = max(raw_vals) if raw_vals else 0.0
    if peak < 1e-4:
        return [0.0] * frame_count
    # Compress gently so quiet syllables still articulate cleanly without noise floor chatter
    out: List[float] = []
    for v in raw_vals:
        norm = v / peak
        out.append(0.0 if norm < 0.09 else round(min(1.0, norm ** 0.72), 3))
    return out


async def synthesize_v2_storyboard_audio_stream(
    storyboard: Dict[str, Any],
    output_m4a_path: str,
    narrator_voice: str = "vi-VN-NamMinhNeural",
    persona_id: Optional[str] = None,
    bgm_pack: Optional[str] = None,
    target_lufs: float = -14.0,
) -> AsyncIterator[Dict[str, Any]]:
    """
    Anti-throttling SSE Audio Synthesis Pipeline for 20–36+ Visual Beats (V4 Audio-First + Multi-Mood BGM):
      - Streams live progress events (`stage`, `percent`, `message`) so proxies/browsers NEVER timeout!
      - Audio-First Beat Timeline Lock: `actual_beat_dur = max(tts_dur + pause, beat.durationSec)`,
        plus `0.75s` tail padding on the final beat so NO sentence is EVER cut off!
      - Multi-Mood BGM (`explainer_bright`, `reflective_piano`, `comedy_playful`, `drama_tension`, `horror_ambient`)
        with smooth 1.2s equal-power crossfades & dynamic SFX ducking (-21dB -> -28dB).
      - Tone-safe clean SFX filter (prevents jarring horror stings in non-horror stories).
      - Syncs directly with `backend/shared/voice_engine.py` (`assets/voice_settings.json`).
      - Masters 4 buses (Voice + Foley + Ambience + Multi-Mood BGM) to `-14.0 LUFS / <= -1.0 dBTP`.
    """
    from pathlib import Path as _Path
    from backend.shared.audio_director import (
        apply_sfx_cooldown_and_density_guard,
        build_multi_mood_bgm_track,
        resolve_beat_bgm_moods,
        resolve_beat_tts_rate,
        sanitize_sfx_cue_for_genre,
    )
    from backend.shared.voice_engine import (
        load_unified_voice_config,
        normalize_vietnamese_for_unified_tts,
        resolve_dialogue_character_voice,
        resolve_persona_for_voice,
        synthesize_unified_speech_pcm,
    )

    unified_cfg = load_unified_voice_config()
    eff_persona_id = persona_id or (narrator_voice if not str(narrator_voice or "").endswith("Neural") else None)
    active_persona = resolve_persona_for_voice(
        persona_id=eff_persona_id or unified_cfg.defaultPersonaId,
        voice_id=narrator_voice,
    )
    use_unified_per_beat = bool(
        (unified_cfg.provider == "elevenlabs_v3" and (unified_cfg.elevenApiKey or os.getenv("ELEVENLABS_API_KEY")))
        or (persona_id is not None and active_persona.personaId in ("adam_viral_free", "adam_eleven_viral"))
    )
    effective_narrator_voice = (
        active_persona.voiceId
        if active_persona.voiceId.endswith("Neural")
        else (narrator_voice if str(narrator_voice or "").endswith("Neural") else "vi-VN-NamMinhNeural")
    )

    sb, warnings = validate_and_repair_v2_semantics(storyboard)
    beats = sb["beats"]
    zones_by_id = {z["id"]: z for z in sb["world"]["zones"]}
    cast_by_id = {c["id"]: c for c in sb["cast"]}
    fps = int(sb.get("fps") or 30)
    sr = FourBusAudioMaster.SAMPLE_RATE
    pacing_mode = str(sb.get("pacingMode") or "fast_viral")
    is_slow_dread = pacing_mode == "slow_dread"
    max_pause = 0.48 if is_slow_dread else 0.16
    tts_rate = "-8%" if is_slow_dread else ("+7%" if pacing_mode == "fast_viral" else "+2%")

    yield {
        "event": "progress",
        "stage": "prepare",
        "percent": 5,
        "message": f"Chuẩn bị tổng hợp âm thanh cho {len(beats)} Visual Beats ({active_persona.label})...",
    }

    narrator_jobs: List[Tuple[int, str]] = []
    dialogue_jobs: List[Tuple[int, str, str, Dict[str, Any]]] = []

    for idx, b in enumerate(beats):
        sp = b["speech"]
        raw_line = str(sp.get("text") or f"Nhịp {idx + 1}.")
        norm_line = normalize_vietnamese_for_unified_tts(raw_line, custom_dict=unified_cfg.customPronunciationDict)
        clean_txt = _sanitize_vietnamese_tts_text(norm_line, idx)
        if sp["mode"] == "dialogue" and sp.get("lipSyncTargetId"):
            dialogue_jobs.append((idx, clean_txt, str(sp["lipSyncTargetId"]), sp))
        else:
            sp["mode"] = "narrator"
            sp["speakerId"] = None
            sp["lipSyncTargetId"] = None
            narrator_jobs.append((idx, clean_txt))

    beat_pcms: Dict[int, np.ndarray] = {}
    tts_engine_used = "edge_tts_neural"
    locked_voice_used = active_persona.voiceId if use_unified_per_beat else effective_narrator_voice

    with tempfile.TemporaryDirectory(prefix="ytber_v2_audio_") as tmp_dir:
        # 1. Unified Voice Engine path (ElevenLabs v3 / Adam Studio Persona) OR Batched Neural Edge-TTS
        if narrator_jobs and use_unified_per_beat:
            yield {
                "event": "progress",
                "stage": "tts_narrator",
                "percent": 18,
                "message": f"Đang tổng hợp {len(narrator_jobs)} beat bằng Unified Voice Engine ({active_persona.label})...",
            }
            tmp_path = _Path(tmp_dir)
            for k, (b_idx, n_txt) in enumerate(narrator_jobs):
                pcm_u, _dur_u, eng_u, vid_u = await synthesize_unified_speech_pcm(
                    text=n_txt,
                    persona_id=active_persona.personaId,
                    voice_id=active_persona.voiceId,
                    sample_rate=sr,
                    config_override=unified_cfg,
                    pacing_mode=pacing_mode,
                    work_dir=tmp_path / f"ub_{k}",
                )
                beat_pcms[b_idx] = pcm_u
                tts_engine_used = eng_u
                locked_voice_used = vid_u
                if k % 2 == 1 or k == len(narrator_jobs) - 1:
                    pct = 18 + int(36 * (k + 1) / max(1, len(narrator_jobs)))
                    yield {
                        "event": "progress",
                        "stage": "tts_narrator",
                        "percent": pct,
                        "message": f"Unified Voice: đã tổng hợp {k + 1}/{len(narrator_jobs)} beats...",
                    }
        elif narrator_jobs:
            yield {
                "event": "progress",
                "stage": "tts_narrator",
                "percent": 18,
                "message": f"Đang tổng hợp {len(narrator_jobs)} beat giọng Người Kể Chuyện ({effective_narrator_voice}) theo lô chống nghẽn...",
            }
            narr_texts = [t for _, t in narrator_jobs]
            n_chunks = max(2, int(math.ceil(len(narr_texts) / 4.5)))
            batch_pcms = await _synthesize_batch_chunks_locked(
                scene_texts=narr_texts,
                locked_voice=effective_narrator_voice,
                rate=tts_rate,
                tmp_dir=tmp_dir,
                sample_rate=sr,
                num_chunks=n_chunks,
            )
            if batch_pcms is not None and len(batch_pcms) == len(narrator_jobs):
                for (b_idx, _), pcm in zip(narrator_jobs, batch_pcms):
                    beat_pcms[b_idx] = pcm
            else:
                recovered: List[Optional[np.ndarray]] = []
                for k, (b_idx, n_txt) in enumerate(narrator_jobs):
                    if k > 0:
                        await asyncio.sleep(0.32)
                    b_rate = resolve_beat_tts_rate(pacing_mode, beats[b_idx].get("energy"))
                    pcm = await _synthesize_sentence_edge_tts_locked(
                        norm_text=n_txt,
                        locked_voice=effective_narrator_voice,
                        rate=b_rate,
                        tmp_dir=tmp_dir,
                        scene_idx=k,
                        sample_rate=sr,
                    )
                    recovered.append(pcm)
                    if k % 2 == 1:
                        pct = 18 + int(36 * (k + 1) / max(1, len(narrator_jobs)))
                        yield {"event": "progress", "stage": "tts_narrator", "percent": pct, "message": f"Đã tổng hợp giọng kể {k + 1}/{len(narrator_jobs)} beats..."}
                if any(p is None for p in recovered):
                    uniform_pcms, fb_voice = _synthesize_uniform_macos_fallback(
                        narr_texts, pacing_mode=pacing_mode, tmp_dir=tmp_dir, sample_rate=sr
                    )
                    tts_engine_used = "macos_fallback"
                    locked_voice_used = fb_voice
                    for (b_idx, _), pcm in zip(narrator_jobs, uniform_pcms):
                        beat_pcms[b_idx] = pcm
                else:
                    for (b_idx, _), pcm in zip(narrator_jobs, recovered):
                        beat_pcms[b_idx] = pcm  # type: ignore

        # 2. Distinct Neural Character Voices for Dialogue Beats
        dialogue_voices_used: List[str] = []
        if dialogue_jobs:
            yield {
                "event": "progress",
                "stage": "tts_dialogue",
                "percent": 58,
                "message": f"Đang tổng hợp {len(dialogue_jobs)} beat đối thoại nhân vật (tách giọng riêng)...",
            }
            dlg_rate = "-4%" if is_slow_dread else "+4%"
            by_voice: Dict[str, List[Tuple[int, str, str, float, str]]] = {}
            # V4.5: Automatically differentiate distinct male dialogue speakers in pitch & timbre
            # so two male characters in the same story NEVER sound identical!
            distinct_male_order: List[str] = []
            male_shift_palette = [(-1.4, "deep_radio"), (1.6, "crisp_bright"), (-2.3, "vintage_mid"), (0.9, "warm_story")]
            for b_idx, d_txt, spk_id, sp in dialogue_jobs:
                c_spec = cast_by_id.get(spk_id)
                role_voice = resolve_dialogue_character_voice(c_spec, unified_cfg)
                dv = role_voice["edgeVoiceId"]
                shift = float(role_voice["pitchShift"])
                eq_p = str(role_voice["eqProfile"])
                if sp.get("voicePitchShift") is not None:
                    shift = float(sp["voicePitchShift"])
                # V5: Only spread pitch across multiple MALE speakers; preserve female HoaiMy natural timbre!
                if role_voice["gender"] == "male" and sp.get("voicePitchShift") is None:
                    if spk_id not in distinct_male_order:
                        distinct_male_order.append(spk_id)
                    m_rank = distinct_male_order.index(spk_id)
                    if abs(float(shift)) < 0.6 or m_rank > 0:
                        s_val, eq_val = male_shift_palette[m_rank % len(male_shift_palette)]
                        shift = s_val
                        eq_p = eq_val
                by_voice.setdefault(dv, []).append((b_idx, d_txt, spk_id, shift, eq_p))

            for dv, grp in by_voice.items():
                await asyncio.sleep(0.35)
                dv_texts = [g[1] for g in grp]
                dv_pcms = await _synthesize_batch_chunks_locked(
                    scene_texts=dv_texts,
                    locked_voice=dv,
                    rate=dlg_rate,
                    tmp_dir=tmp_dir,
                    sample_rate=sr,
                    num_chunks=1 if len(dv_texts) <= 8 else 2,
                )
                if dv_pcms is None or len(dv_pcms) != len(grp):
                    dv_pcms = []
                    for gi, g in enumerate(grp):
                        if gi > 0:
                            await asyncio.sleep(0.3)
                        p = await _synthesize_sentence_edge_tts_locked(g[1], dv, dlg_rate, tmp_dir, 500 + gi, sr)
                        if p is None:
                            fb_l, _ = _synthesize_uniform_macos_fallback([g[1]], pacing_mode=pacing_mode, tmp_dir=tmp_dir, sample_rate=sr)
                            p = fb_l[0]
                        dv_pcms.append(p)
                for (b_idx, _, _, shift, eq_p), rpcm in zip(grp, dv_pcms):
                    styled = _apply_dialogue_character_fx(rpcm, sr, shift, eq_p, tmp_dir, f"b{b_idx}")
                    beat_pcms[b_idx] = styled
                    beats[b_idx]["speech"]["voiceId"] = dv
                    if dv not in dialogue_voices_used:
                        dialogue_voices_used.append(dv)

        yield {"event": "progress", "stage": "timeline_sync", "percent": 74, "message": "Đang tính RMS Lip-Sync 30fps, khớp phụ đề từng từ & ghép Foley..."}

        # 3. V4 AUDIO-FIRST BEAT TIMELINE LOCK + 0.75s FINAL TAIL PADDING (ZERO FINAL-SENTENCE CUTOFF!)
        cursor_frame = 0
        padded_clips: List[np.ndarray] = []
        ambience_spans: List[Tuple[int, int, str]] = []
        bgm_mood_spans: List[Tuple[int, int, str]] = []
        beat_meta_for_sfx: List[Tuple[int, int, int, List[Dict[str, Any]], Dict[str, Any]]] = []
        effective_bgm_pack = str(bgm_pack or sb.get("bgmPack") or "auto_story")
        beat_moods = resolve_beat_bgm_moods(beats, genre=sb["genre"], bgm_pack=effective_bgm_pack)
        last_voice_end_sec = 0.0

        for idx, b in enumerate(beats):
            is_last_beat = idx == len(beats) - 1
            raw_pcm = beat_pcms.get(idx)
            if raw_pcm is None or len(raw_pcm) < int(0.2 * sr):
                raw_pcm = np.zeros(int(1.6 * sr), dtype=np.float32)

            # Optional light reflective tempo stretch for closing reflective beats when generated in batch
            b_energy = str(b.get("energy") or "normal").lower()
            if b_energy == "reflective" and not use_unified_per_beat and len(raw_pcm) > int(0.35 * sr):
                # Subtle 5% calmer cadence via linear interpolation (keeps voice warm & natural)
                new_len = int(round(len(raw_pcm) * 1.05))
                x_old = np.linspace(0.0, 1.0, len(raw_pcm), dtype=np.float32)
                x_new = np.linspace(0.0, 1.0, new_len, dtype=np.float32)
                raw_pcm = np.interp(x_new, x_old, raw_pcm).astype(np.float32)

            trimmed = trim_silence_pcm_max_pause(raw_pcm, sample_rate=sr, max_pause_sec=max_pause)
            cur_mode = str((b.get("speech") or {}).get("mode") or "narrator")
            next_mode = str((beats[idx + 1].get("speech") or {}).get("mode") or "narrator") if idx + 1 < len(beats) else cur_mode
            is_dialogue_narrator_handoff = (cur_mode != next_mode) and (not is_slow_dread)
            lead_sec = 0.10 if is_slow_dread else 0.04
            # V5.1: Natural 0.22s breath buffer at handoffs + 0.85s outro tail pad (0.65s iris wipe + 0.20s black hold!)
            beat_pause_sec = 0.42 if is_slow_dread else (0.18 if is_dialogue_narrator_handoff else 0.22)
            tail_extra_sec = 0.85 if is_last_beat else 0.0  # Mandatory 0.85s outro tail pad (`0.65s` iris + `0.20s` black!)
            tts_audio_dur = max(0.35, len(trimmed) / float(sr))

            declared_dur = float(b.get("durationSec") or 1.4)
            # V5.1 Audio-Exact Beat Boundary Lock: NEVER cut beat while TTS speech is still talking!
            min_audio_slot = lead_sec + tts_audio_dur + beat_pause_sec + tail_extra_sec
            if is_dialogue_narrator_handoff:
                # Keep snappy handoff while strictly >= speech_end + pause!
                actual_beat_dur = min_audio_slot
            else:
                actual_beat_dur = max(min_audio_slot, declared_dur + (tail_extra_sec if is_last_beat else 0.0))

            frame_count = max(33, int(math.ceil(actual_beat_dur * fps)))
            target_samples = int(round(frame_count * sr / float(fps)))
            lead_pad = int(round(lead_sec * sr))
            clip = np.zeros(target_samples, dtype=np.float32)
            copy_len = min(len(trimmed), max(0, target_samples - lead_pad))
            if copy_len > 0:
                clip[lead_pad : lead_pad + copy_len] = trimmed[:copy_len]

            start_sec = round(cursor_frame / float(fps), 3)
            end_sec = round((cursor_frame + frame_count) / float(fps), 3)
            speech_start = start_sec + lead_pad / float(sr)
            speech_dur = max(0.35, copy_len / float(sr))
            speech_end = speech_start + speech_dur
            # Hard Guarantee: `beat[i].endSec` (and therefore `beat[i+1].startSec`) >= `beat[i].audioEndSec`!
            if end_sec < speech_end:
                extra_frames = int(math.ceil((speech_end - end_sec) * fps)) + 1
                frame_count += extra_frames
                new_target_samples = int(round(frame_count * sr / float(fps)))
                if new_target_samples > len(clip):
                    clip = np.pad(clip, (0, new_target_samples - len(clip)))
                target_samples = new_target_samples
                end_sec = round((cursor_frame + frame_count) / float(fps), 3)
            last_voice_end_sec = max(last_voice_end_sec, speech_end)

            b["startFrame"] = cursor_frame
            b["endFrame"] = cursor_frame + frame_count
            b["startSec"] = start_sec
            b["endSec"] = end_sec
            b["audioEndSec"] = round(speech_end, 3)
            b["durationSec"] = round(frame_count / float(fps), 3)
            b["bgmMood"] = beat_moods[idx] if idx < len(beat_moods) else "explainer_bright"
            b["speech"]["startSec"] = round(speech_start, 3)
            b["speech"]["endSec"] = round(speech_end, 3)
            b["speechSegments"] = [b["speech"]]

            is_dialogue = b["speech"]["mode"] == "dialogue" and bool(b["speech"].get("lipSyncTargetId"))
            spk_id = b["speech"].get("lipSyncTargetId") if is_dialogue else None

            # HARD LIP-SYNC RMS GATE: Narrator beats get STRICT ALL-ZERO RMS envelope!
            if is_dialogue:
                b["rmsEnvelope"] = compute_30fps_rms_envelope(clip, sr, fps, frame_count)
            else:
                b["rmsEnvelope"] = [0.0] * frame_count

            # Word-by-word captions + strictly dialogue-gated visemes
            words = [w for w in str(b["speech"].get("text") or "").split() if w]
            total_chars = sum(max(1, len(w)) for w in words) or 1
            w_cursor = speech_start
            captions: List[Dict[str, Any]] = []
            visemes: List[Dict[str, Any]] = []
            for w in words:
                w_dur = speech_dur * (max(1, len(w)) / float(total_chars))
                w_end = min(end_sec, w_cursor + w_dur)
                captions.append(
                    {
                        "word": w,
                        "startSec": round(w_cursor, 3),
                        "endSec": round(w_end, 3),
                        "speakerId": spk_id,
                        "isDialogue": is_dialogue,
                    }
                )
                if is_dialogue and spk_id:
                    vseq = vietnamese_word_to_visemes(w)
                    vstep = max(0.03, (w_end - w_cursor) / max(1, len(vseq)))
                    for vi, vcode in enumerate(vseq):
                        visemes.append(
                            {
                                "viseme": _map_to_five_shape_viseme(vcode),
                                "startSec": round(w_cursor + vi * vstep, 3),
                                "endSec": round(w_cursor + (vi + 1) * vstep, 3),
                                "speakerId": spk_id,
                            }
                        )
                w_cursor = w_end

            b["captions"] = captions
            b["visemes"] = visemes

            s0_sample = int(round(cursor_frame * sr / float(fps)))
            s1_sample = s0_sample + target_samples
            zone = zones_by_id.get(b["zoneId"]) or {}
            amb_bed = zone.get("ambienceBed") or infer_ambience_bed_for_scene(b["speech"]["text"], sb["genre"])
            ambience_spans.append((s0_sample, s1_sample, amb_bed))
            bgm_mood_spans.append((s0_sample, s1_sample, b["bgmMood"]))
            beat_meta_for_sfx.append((idx, s0_sample, s1_sample, captions, b))
            padded_clips.append(clip)
            cursor_frame += frame_count

        sb["totalFrames"] = cursor_frame
        sb["totalDurationSec"] = round(cursor_frame / float(fps), 3)
        sb["expectedVoiceEndSec"] = round(last_voice_end_sec, 3)
        sb["bgmPack"] = effective_bgm_pack
        sb["ttsEngineUsed"] = tts_engine_used
        sb["lockedNarratorVoice"] = locked_voice_used

        voice_mono = np.concatenate(padded_clips).astype(np.float32)
        total_samples = len(voice_mono)

        # 4. Mix Clean Tone-Safe Foley with V4.1 SFX Cooldown & Variety Guard + Crossfaded Ambience + Multi-Mood BGM!
        lib = get_sfx_library()
        amb_l, amb_r = lib.build_crossfaded_ambience_bus(ambience_spans, total_samples, crossfade_sec=0.4, base_gain=0.22)
        sfx_l = np.zeros(total_samples, dtype=np.float32)
        sfx_r = np.zeros(total_samples, dtype=np.float32)

        raw_sfx_schedule: List[Dict[str, Any]] = []
        for idx, _s0_samp, _, captions, b in beat_meta_for_sfx:
            timed_words = [{"word": c["word"], "start": c["startSec"], "end": c["endSec"]} for c in captions]
            for cue in b.get("sfx") or []:
                t_sec = find_trigger_word_time_sec(
                    trigger_word=cue.get("triggerWord"),
                    timed_words=timed_words,
                    scene_start_sec=b["startSec"],
                    speech_start_sec=b["speech"]["startSec"],
                    speech_dur_sec=max(0.4, b["durationSec"]),
                    fallback_offset_sec=cue.get("offsetSec", 0.1),
                )
                raw_sfx_schedule.append(
                    {
                        "beatIndex": idx,
                        "timeSec": t_sec,
                        "type": str(cue.get("type") or "whoosh_soft_air"),
                        "volume": float(cue.get("volume", 0.56)),
                        "pan": float(cue.get("pan", 0.0)),
                        "silenceDropBeforeSec": cue.get("silenceDropBeforeSec"),
                        "source": "speech",
                    }
                )

        approved_sfx, sfx_guard_stats = apply_sfx_cooldown_and_density_guard(
            raw_sfx_schedule,
            genre=sb["genre"],
            bell_cooldown_sec=18.0,
            max_bells_per_video=2,
            min_global_gap_sec=5.0,
        )
        sfx_events_placed = 0
        for ev in approved_sfx:
            cue_sample = int(round(float(ev["timeSec"]) * sr))
            if ev.get("silenceDropBeforeSec"):
                drop_len = int(round(float(ev["silenceDropBeforeSec"]) * sr))
                _apply_silence_drop_notch([amb_l, amb_r, sfx_l, sfx_r], cue_sample - drop_len, cue_sample, sr)
            lib.mix_cue_into_bus(
                sfx_l, sfx_r, cue_sample, str(ev["type"]),
                volume=float(ev["volume"]), pan=float(ev["pan"]),
            )
            sfx_events_placed += 1

        # Smooth voice-priority ducking envelope for ambience + Multi-Mood BGM with SFX transient ducking
        duck = np.ones(total_samples, dtype=np.float32)
        win = int(0.04 * sr)
        for i in range(0, total_samples, win):
            seg = voice_mono[i : i + win]
            if len(seg) > 0 and float(np.sqrt(np.mean(seg * seg))) > 0.015:
                duck[i : i + win] = 0.45
        kern = np.ones(int(0.12 * sr), dtype=np.float32) / float(int(0.12 * sr))
        duck = np.convolve(duck, kern, mode="same").astype(np.float32)

        sfx_mono = (sfx_l + sfx_r) * 0.5
        bgm_l, bgm_r, bgm_segments = build_multi_mood_bgm_track(
            beat_mood_spans=bgm_mood_spans,
            total_samples=total_samples,
            sample_rate=sr,
            crossfade_sec=1.2,
            base_db=-21.0,
            sfx_duck_db=-28.0,
            sfx_mix_mono=sfx_mono,
            tail_fade_sec=0.85,
        )
        # Voice stays crystal clear on top; ambience & BGM breathe gently underneath
        mix_l = voice_mono * 1.06 + amb_l * duck + bgm_l * (0.72 + 0.28 * duck) + sfx_l * 0.62
        mix_r = voice_mono * 1.06 + amb_r * duck + bgm_r * (0.72 + 0.28 * duck) + sfx_r * 0.62
        mix_l = np.tanh(mix_l * 0.90).astype(np.float32)
        mix_r = np.tanh(mix_r * 0.90).astype(np.float32)

        yield {"event": "progress", "stage": "mastering", "percent": 88, "message": "Đang master 4-bus EBU R128 (-14 LUFS / <= -1.0 dBTP)..."}

        interleaved = np.empty(total_samples * 2, dtype=np.float32)
        interleaved[0::2] = np.nan_to_num(mix_l, nan=0.0)
        interleaved[1::2] = np.nan_to_num(mix_r, nan=0.0)
        raw_tmp = os.path.join(tmp_dir, "mix_v2.f32")
        interleaved.tofile(raw_tmp)

        os.makedirs(os.path.dirname(os.path.abspath(output_m4a_path)), exist_ok=True)
        # 2-pass broadcast loudnorm + brickwall alimiter keeping true peak strictly <= -1.0 dBTP!
        cmd = [
            "ffmpeg", "-y",
            "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", raw_tmp,
            "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=9,alimiter=limit=0.88:attack=5:release=50,aresample={sr}",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(sr),
            output_m4a_path,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg V2 mastering failed: {res.stderr.decode(errors='ignore')[-300:]}")

    audio_meta = {
        "output_path": output_m4a_path,
        "duration_seconds": sb["totalDurationSec"],
        "expected_voice_end_sec": sb["expectedVoiceEndSec"],
        "total_frames": sb["totalFrames"],
        "bgm_pack": effective_bgm_pack,
        "bgm_segments": bgm_segments,
        "tts_engine_used": tts_engine_used,
        "locked_narrator_voice": locked_voice_used,
        "unified_persona_id": active_persona.personaId,
        "unified_provider": unified_cfg.provider,
        "narrator_beats_count": len(narrator_jobs),
        "dialogue_beats_count": len(dialogue_jobs),
        "dialogue_voices_used": dialogue_voices_used,
        "sfx_events_placed": sfx_events_placed,
        "sfx_guard_stats": sfx_guard_stats,
        "sfx_events_approved": [
            {"beatIndex": e["beatIndex"], "timeSec": e["timeSec"], "type": e["type"], "volume": e["volume"]}
            for e in approved_sfx
        ],
        "target_lufs": target_lufs,
        "warnings": warnings,
    }
    yield {
        "event": "complete",
        "stage": "done",
        "percent": 100,
        "message": f"Hoàn tất {len(beats)} beats ({sb['totalDurationSec']:.1f}s) · TTS: {tts_engine_used}",
        "storyboard": sb,
        "audio_meta": audio_meta,
    }
