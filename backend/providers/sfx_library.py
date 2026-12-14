"""
Phase D1: Cinematic Foley & Ambience Library (`backend/providers/sfx_library.py`)

Loads 38+ realistic 48kHz stereo WAV assets from `backend/assets/sfx/` organized into
3 distinct audio buses:
  1. Continuous Ambience Beds (`ambience/`): seamlessly looped & 0.4s equal-power crossfaded
     across scenes (ZERO abrupt cuts or repetitive transition beeps).
  2. Contextual Action Foley (`foley/`): realistic physical sounds (footsteps, heavy creaks,
     wooden tray sliding, porcelain bowl clinks, thunder, water drips, clock chimes, etc.).
  3. Emotional / Horror / Dramatic Cues (`cues/`): heartbeats, bowed-string risers,
     sul-ponticello horror violin sting, muffled distant sobbing, eerie whispers, sub-booms.

Includes Vietnamese keyword -> contextual word-synced Foley auto-mapping and
backward-compatible aliasing for all legacy Phase B/C SFX names.
"""

from __future__ import annotations

import json
import math
import os
import re
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

SAMPLE_RATE = 48000
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SFX_ROOT = REPO_ROOT / "backend" / "assets" / "sfx"
MANIFEST_PATH = SFX_ROOT / "library_manifest.json"

AMBIENCE_BEDS = (
    "rain_night_heavy",
    "rain_on_window",
    "eerie_house_drone",
    "wind_canyon",
    "city_traffic_distant",
    "lab_hum",
    "warm_hearth",
    "forest_night_crickets",
    "ocean_night_waves",
    "harbor_distant",
    "wind_howling",
    "courtroom_roomtone",
    "city_night",
)

ACTION_FOLEY = (
    "footsteps_wood_slow",
    "footsteps_gravel_fast",
    "door_creak_heavy",
    "door_rattle_locked",
    "door_slam_heavy",
    "wood_slide_floor",
    "ceramic_bowl_clink",
    "clock_tick_slow",
    "clock_chime_midnight",
    "paper_rustle",
    "match_ignite",
    "water_drip",
    "thunder_distant",
    "thunder_crack",
    "train_chug_real",
    "metal_groan_deep",
    "crash_debris",
    "cloth_rustle",
    "key_lock_turn",
    "brass_bell_triple",
    "ship_horn_deep",
    "ship_hull_creak",
    "ice_scrape_metal_tear",
    "telegraph_lever_clank",
    "padlock_rattle",
    "key_clink_metal",
)

EMOTIONAL_CUES = (
    "heartbeat_slow",
    "heartbeat_fast",
    "tension_riser_strings",
    "silence_drop_boom",
    "horror_violin_sting",
    "muffled_sobbing_distant",
    "whisper_eerie",
    "whoosh_soft_air",
    "reveal_sub_hit",
    "piano_dissonant_note",
    "breath_gasp_fear",
)

ALL_VALID_SFX_ASSETS = ACTION_FOLEY + EMOTIONAL_CUES + AMBIENCE_BEDS

# Backward-compatible aliases so legacy Phase B / B.5 / C manifests upgrade cleanly
# to realistic film Foley with ZERO cartoon oscillator beeps!
LEGACY_SFX_ALIASES: Dict[str, str] = {
    "whoosh": "whoosh_soft_air",
    "pop": "paper_rustle",
    "impact": "reveal_sub_hit",
    "paper_flip": "paper_rustle",
    "alarm": "clock_chime_midnight",
    "horror_sting": "horror_violin_sting",
    "creak": "door_creak_heavy",
    "heartbeat": "heartbeat_slow",
    "train_chug": "train_chug_real",
    "metal_groan": "metal_groan_deep",
    "derail_crash": "crash_debris",
    # Phase F ergonomic aliases
    "sub_bass_impact": "reveal_sub_hit",
    "silence_drop_hit": "silence_drop_boom",
    "tension_strings_riser": "tension_riser_strings",
    "soft_air_whoosh": "whoosh_soft_air",
    "footsteps_wood": "footsteps_wood_slow",
    "ceramic_clink": "ceramic_bowl_clink",
}

MUSIC_MOODS = (
    "none",
    "horror_dread",
    "mystery_tension",
    "historical_epic",
    "science_wonder",
    "drama_cinematic",
)


class CinematicSFXLibrary:
    """Thread-safe cached loader and stereo mixer for `backend/assets/sfx/` WAV assets."""

    def __init__(self, sfx_root: Path = SFX_ROOT):
        self.sfx_root = Path(sfx_root)
        self._cache: Dict[str, np.ndarray] = {}
        self._manifest: Optional[Dict[str, Any]] = None

    def ensure_library_present(self) -> Dict[str, Any]:
        if self._manifest is not None:
            return self._manifest
        mpath = self.sfx_root / "library_manifest.json"
        if not mpath.exists():
            # Build deterministic library on demand if missing
            import importlib.util

            builder_path = REPO_ROOT / "scripts" / "build_sfx_library.py"
            if builder_path.exists():
                spec = importlib.util.spec_from_file_location("build_sfx_library", str(builder_path))
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    mod.build_all(preserve_existing=True)
        if mpath.exists():
            self._manifest = json.loads(mpath.read_text(encoding="utf-8"))
        else:
            self._manifest = {"assets": {}}
        return self._manifest

    def list_assets(self) -> List[str]:
        m = self.ensure_library_present()
        return sorted((m.get("assets") or {}).keys())

    def resolve_name(self, raw_name: str) -> str:
        key = (raw_name or "").strip().lower()
        if key in LEGACY_SFX_ALIASES:
            key = LEGACY_SFX_ALIASES[key]
        m = self.ensure_library_present()
        assets = m.get("assets") or {}
        if key in assets:
            return key
        # Fuzzy fallback by bus keyword
        if "rain" in key or "mưa" in key:
            return "rain_night_heavy"
        if "thunder" in key or "sấm" in key:
            return "thunder_distant"
        if "footstep" in key or "bước" in key:
            return "footsteps_wood_slow"
        if "door" in key or "cửa" in key:
            return "door_creak_heavy"
        if "heart" in key or "tim" in key:
            return "heartbeat_slow"
        if "sting" in key or "violin" in key or "horror" in key:
            return "horror_violin_sting"
        if "bell" in key or "chuông" in key:
            return "brass_bell_triple"
        if "horn" in key or "còi" in key:
            return "ship_horn_deep"
        if "ice" in key or "băng" in key:
            return "ice_scrape_metal_tear"
        if "ocean" in key or "biển" in key or "wave" in key:
            return "ocean_night_waves"
        if "key" in key or "chìa" in key:
            return "key_clink_metal"
        if "lock" in key or "khóa" in key:
            return "padlock_rattle"
        if "boom" in key or "hit" in key or "drop" in key:
            return "reveal_sub_hit"
        return "whoosh_soft_air"

    def load_stereo_f32(self, name: str) -> np.ndarray:
        raw_key = str(name or "").strip().lower()
        # V4.1: Serve clean neutral everyday SFX & softened crisp bell directly so brass bells never ring piercingly!
        if raw_key in (
            "pop_soft",
            "whoosh_clean",
            "paper_flip",
            "stamp_thud",
            "cash_chime",
            "wood_tap",
            "crowd_gasp_soft",
            "brass_bell_triple",
            "chime_bright",
            "bell",
        ):
            cache_k = f"v41_{raw_key}"
            if cache_k in self._cache:
                return self._cache[cache_k]
            from backend.shared.audio_director import synthesize_everyday_sfx_stereo

            synth = synthesize_everyday_sfx_stereo(raw_key, sample_rate=SAMPLE_RATE)
            if synth is not None:
                self._cache[cache_k] = synth
                return synth

        resolved = self.resolve_name(name)
        if resolved in self._cache:
            return self._cache[resolved]

        m = self.ensure_library_present()
        asset_meta = (m.get("assets") or {}).get(resolved)
        if asset_meta and asset_meta.get("path"):
            wav_path = self.sfx_root / asset_meta["path"]
        else:
            # Direct folder scan fallback
            wav_path = None
            for bus in ("ambience", "foley", "cues"):
                cand = self.sfx_root / bus / f"{resolved}.wav"
                if cand.exists():
                    wav_path = cand
                    break

        if wav_path is None or not wav_path.exists():
            raise FileNotFoundError(f"SFX asset '{resolved}' not found under {self.sfx_root}")

        with wave.open(str(wav_path), "rb") as wf:
            n_ch = wf.getnchannels()
            sw = wf.getsampwidth()
            fr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())

        if sw == 2:
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        elif sw == 4:
            arr = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
        else:
            arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0

        if n_ch == 1:
            stereo = np.stack([arr, arr], axis=-1)
        else:
            stereo = arr.reshape(-1, n_ch)[:, :2]

        # Simple linear resample if an external CC0 asset has non-48kHz sample rate
        if fr != SAMPLE_RATE and len(stereo) > 2:
            new_len = int(round(len(stereo) * SAMPLE_RATE / float(fr)))
            old_x = np.linspace(0.0, 1.0, len(stereo), dtype=np.float64)
            new_x = np.linspace(0.0, 1.0, new_len, dtype=np.float64)
            stereo = np.stack(
                [
                    np.interp(new_x, old_x, stereo[:, 0]).astype(np.float32),
                    np.interp(new_x, old_x, stereo[:, 1]).astype(np.float32),
                ],
                axis=-1,
            )

        self._cache[resolved] = stereo.astype(np.float32)
        return self._cache[resolved]

    def mix_cue_into_bus(
        self,
        sfx_l: np.ndarray,
        sfx_r: np.ndarray,
        start_sample: int,
        sfx_name: str,
        volume: float = 0.6,
        pan: float = 0.0,
    ) -> str:
        """Mixes a real stereo WAV cue into `(sfx_l, sfx_r)` with constant-power stereo panning."""
        resolved = self.resolve_name(sfx_name)
        total = len(sfx_l)
        if start_sample >= total or start_sample < -SAMPLE_RATE:
            return resolved
        clip = self.load_stereo_f32(resolved)
        if start_sample < 0:
            clip = clip[-start_sample:]
            start_sample = 0
        n = min(len(clip), total - start_sample)
        if n <= 0:
            return resolved

        # Equal-power pan (-1.0 = full left, 0.0 = center, +1.0 = full right)
        p = max(-1.0, min(1.0, float(pan)))
        angle = (p + 1.0) * (math.pi * 0.25)
        gain_l = math.cos(angle) * math.sqrt(2.0)
        gain_r = math.sin(angle) * math.sqrt(2.0)
        vol = max(0.05, min(1.4, float(volume)))

        sfx_l[start_sample : start_sample + n] += clip[:n, 0] * vol * gain_l
        sfx_r[start_sample : start_sample + n] += clip[:n, 1] * vol * gain_r
        return resolved

    def build_crossfaded_ambience_bus(
        self,
        scene_spans: List[Tuple[int, int, str]],  # (start_sample, end_sample, ambience_bed_name)
        total_samples: int,
        crossfade_sec: float = 0.4,
        base_gain: float = 0.34,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Builds a continuous stereo ambience bus that:
        1. Merges adjacent scenes sharing the SAME `ambienceBed` into one continuous
           phase-locked loop (ZERO cuts between consecutive rain/house scenes!).
        2. Applies a smooth `0.4s` equal-power crossfade whenever `ambienceBed` transitions.
        """
        amb_l = np.zeros(total_samples, dtype=np.float32)
        amb_r = np.zeros(total_samples, dtype=np.float32)
        if not scene_spans or total_samples <= 0:
            return amb_l, amb_r

        # Merge contiguous scenes with identical ambienceBed so beds flow uninterrupted!
        merged: List[List[Any]] = []
        for s_start, s_end, bed in scene_spans:
            resolved = bed if bed in AMBIENCE_BEDS else self.resolve_name(bed or "eerie_house_drone")
            if resolved not in AMBIENCE_BEDS:
                resolved = "eerie_house_drone"
            if merged and merged[-1][2] == resolved:
                merged[-1][1] = max(merged[-1][1], s_end)
            else:
                merged.append([max(0, s_start), min(total_samples, s_end), resolved])

        cf_samples = max(16, int(round(crossfade_sec * SAMPLE_RATE)))

        for idx, (seg_s, seg_e, bed_name) in enumerate(merged):
            # Extend boundaries by half-crossfade into neighboring segments for smooth equal-power overlap
            ext_s = max(0, seg_s - (cf_samples // 2 if idx > 0 else 0))
            ext_e = min(total_samples, seg_e + (cf_samples // 2 if idx < len(merged) - 1 else 0))
            seg_len = ext_e - ext_s
            if seg_len <= 0:
                continue

            bed_clip = self.load_stereo_f32(bed_name)
            clip_len = len(bed_clip)
            # Tile seamlessly from continuous global offset so bed phase never resets awkwardly
            reps = (seg_len // clip_len) + 2
            tiled = np.tile(bed_clip, (reps, 1))
            offset = ext_s % clip_len
            chunk = tiled[offset : offset + seg_len].copy()

            # Equal-power fade-in / fade-out envelope
            env = np.ones(seg_len, dtype=np.float32)
            fi = min(cf_samples if idx > 0 else int(0.6 * SAMPLE_RATE), seg_len // 3)
            fo = min(cf_samples if idx < len(merged) - 1 else int(0.8 * SAMPLE_RATE), seg_len // 3)
            if fi > 4:
                env[:fi] *= np.sin(np.linspace(0.0, math.pi * 0.5, fi, dtype=np.float32))
            if fo > 4:
                env[-fo:] *= np.cos(np.linspace(0.0, math.pi * 0.5, fo, dtype=np.float32))

            amb_l[ext_s:ext_e] += chunk[:, 0] * env * base_gain
            amb_r[ext_s:ext_e] += chunk[:, 1] * env * base_gain

        return amb_l, amb_r


_DEFAULT_LIBRARY: Optional[CinematicSFXLibrary] = None


def get_sfx_library() -> CinematicSFXLibrary:
    global _DEFAULT_LIBRARY
    if _DEFAULT_LIBRARY is None:
        _DEFAULT_LIBRARY = CinematicSFXLibrary()
    return _DEFAULT_LIBRARY


# ---------------------------------------------------------------------------
# Vietnamese Narrative Keyword -> Contextual Word-Synced Foley Auto-Mapper
# ---------------------------------------------------------------------------
_VIET_FOLEY_RULES: List[Tuple[List[str], str, float, float]] = [
    # (vietnamese_keywords, sfx_asset_name, default_volume, default_pan)
    # Phase F Maritime / Historical Physical Foley (prioritized BEFORE rail/generic rules!)
    (["ba tiếng chuông", "gióng chuông", "đánh chuông", "chuông cảnh báo", "chuông tàu", "tiếng chuông"], "brass_bell_triple", 0.72, 0.12),
    (["còi tàu", "hú còi", "tiếng còi"], "ship_horn_deep", 0.70, 0.0),
    (["tảng băng", "băng trôi", "xé toạc", "xé rách", "mạn tàu", "va vào băng", "cọ xát"], "ice_scrape_metal_tear", 0.78, 0.0),
    (["tay gạt", "điện tín", "máy lùi", "bẻ lái", "bánh lái"], "telegraph_lever_clank", 0.68, 0.15),
    (["tủ khóa", "khóa tủ", "ống nhòm", "ổ khóa sắt"], "padlock_rattle", 0.64, -0.1),
    (["chìa khóa đồng", "chiếc chìa khóa", "chìa khóa"], "key_clink_metal", 0.62, 0.1),
    (["thân tàu", "vỏ tàu", "nghiêng hẳn", "boong tàu"], "ship_hull_creak", 0.62, -0.15),
    # Horror / Interior / Drama Physical Foley
    (["lỗ khóa", "áp sát", "ghé mắt", "nhìn qua khe", "một con mắt", "nhìn thẳng"], "heartbeat_fast", 0.68, 0.0),
    (["mắt đỏ", "trừng trừng", "không phải", "cổ họng", "chết lặng", "rụng rời", "kinh hoàng", "hét lên"], "horror_violin_sting", 0.72, 0.0),
    (["đẩy mâm", "mâm cơm", "trượt trên sàn", "khe cửa"], "wood_slide_floor", 0.68, -0.18),
    (["chén cơm", "bát cơm", "bát sứ", "chén đũa", "đũa"], "ceramic_bowl_clink", 0.62, 0.16),
    (["tiếng khóc", "khóc nức nở", "thút thít", "khóc văng vẳng", "nức nở", "tiếng rên"], "muffled_sobbing_distant", 0.64, -0.35),
    (["bước chân", "bước đi", "hành lang", "cầu thang", "sàn gỗ", "tiến lại gần", "đi dọc"], "footsteps_wood_slow", 0.62, -0.2),
    (["sấm sét", "sét đánh", "chớp lóe", "sấm nổ"], "thunder_crack", 0.72, 0.0),
    (["tiếng sấm", "mưa bão", "mưa rơi", "đêm mưa", "mưa tầm tã"], "thunder_distant", 0.56, 0.2),
    (["cửa khóa", "khóa chặt", "lay cửa", "đập cửa", "khóa trái"], "door_rattle_locked", 0.66, 0.15),
    (["ổ khóa", "mở khóa", "vặn khóa"], "key_lock_turn", 0.60, 0.12),
    (["đóng sầm", "sập cửa", "đóng mạnh"], "door_slam_heavy", 0.75, 0.0),
    (["cánh cửa", "mở cửa", "cửa gỗ", "kẹt cửa", "bản lề"], "door_creak_heavy", 0.64, -0.22),
    (["đồng hồ", "điểm 12 giờ", "nửa đêm", "12 giờ đêm", "chuông điểm"], "clock_chime_midnight", 0.62, 0.28),
    (["tích tắc", "từng giây", "chờ đợi", "mười phút"], "clock_tick_slow", 0.52, 0.25),
    (["bật diêm", "đèn dầu", "thắp nến", "que diêm", "ngọn lửa"], "match_ignite", 0.58, -0.15),
    (["giọt nước", "nhỏ giọt", "ẩm ướt", "mái dột"], "water_drip", 0.56, 0.3),
    (["thì thầm", "gọi tên", "văng vẳng", "tiếng nói lạ"], "whisper_eerie", 0.60, -0.3),
    (["tờ giấy", "lá bùa", "bức thư", "hồ sơ", "tờ báo", "bản đồ", "cuốn sổ", "chiếu chỉ"], "paper_rustle", 0.58, 0.18),
    (["tàu hỏa", "đoàn tàu hỏa", "đầu máy hơi nước"], "train_chug_real", 0.70, 0.0),
    (["đường ray", "khe hở", "ken két", "vặn xoắn", "uốn cong"], "metal_groan_deep", 0.68, 0.0),
    (["trật bánh", "đâm sầm", "sụp đổ", "nổ tung", "vỡ tan"], "crash_debris", 0.80, 0.0),
    (["giật mình", "tái mặt", "lạnh gáy", "rợn tóc gáy", "nín thở"], "breath_gasp_fear", 0.58, 0.0),
    (["bí mật", "sự thật", "hóa ra", "chính là", "nhưng", "bất ngờ"], "reveal_sub_hit", 0.56, 0.0),
]


def infer_ambience_bed_for_scene(text: str, domain: str, terrain: str = "", backdrop: str = "") -> str:
    low = (text or "").lower()
    if terrain == "open_ocean" or backdrop == "open_sea_horizon" or any(
        w in low for w in ["đại dương", "biển đêm", "đại tây dương", "titanic", "tảng băng", "chòi canh", "boong tàu", "mặt biển"]
    ):
        return "ocean_night_waves"
    if terrain in ("harbor_dock", "water_dock") or any(w in low for w in ["bến cảng", "cảng biển", "bến tàu", "southampton"]):
        return "harbor_distant"
    if any(w in low for w in ["gió rít", "bão tuyết", "gió lạnh", "gió hú"]):
        return "wind_howling"
    if any(w in low for w in ["tòa án", "pháp đình", "phiên tòa"]):
        return "courtroom_roomtone"
    if any(w in low for w in ["cửa sổ", "trong phòng", "gác xép", "phòng ngủ", "nhìn ra ngoài"]) and any(w in low for w in ["mưa", "bão"]):
        return "rain_on_window"
    if any(w in low for w in ["mưa", "bão", "tầm tã", "sấm", "gió giật"]):
        return "rain_night_heavy"
    if any(w in low for w in ["lửa", "bếp", "đèn dầu", "lò sưởi"]):
        return "warm_hearth"
    if any(w in low for w in ["hẻm núi", "đường sắt", "đỉnh núi", "sa mạc"]) or terrain == "canyon_earth":
        return "wind_canyon"
    if any(w in low for w in ["phòng thí nghiệm", "vũ trụ", "trạm không gian", "lò phản ứng"]) or terrain == "sci_fi_deck":
        return "lab_hum"
    if any(w in low for w in ["thành phố", "tập đoàn", "phòng họp", "phố đêm", "công ty"]) or backdrop in ("city_buildings", "corporate_interior"):
        return "city_traffic_distant"
    if domain == "horror_folklore":
        if any(w in low for w in ["rừng", "làng", "đình", "nghĩa địa", "bụi tre"]):
            return "forest_night_crickets"
        return "eerie_house_drone"
    if domain == "mystery_noir":
        return "rain_on_window"
    if domain == "historical_ancient":
        return "warm_hearth"
    return "eerie_house_drone"


def infer_vietnamese_foley_cues(
    narration_text: str,
    domain: str = "horror_folklore",
    pacing_mode: str = "slow_dread",
    max_cues: int = 4,
) -> List[Dict[str, Any]]:
    """
    Auto-maps Vietnamese narration keywords into 1–4 word-synced contextual Foley cues
    with realistic stereo panning and silence-drop dramatic timing (ZERO cartoon bonks!).
    """
    low = (narration_text or "").lower()
    is_maritime = any(
        w in low
        for w in ["titanic", "tàu thủy", "con tàu", "đại dương", "biển đêm", "tảng băng", "boong tàu", "chòi canh", "thuyền trưởng"]
    )
    cues: List[Dict[str, Any]] = []
    seen_types = set()

    for keywords, sfx_type, vol, pan in _VIET_FOLEY_RULES:
        if is_maritime and sfx_type == "train_chug_real":
            continue
        matched_kw = next((kw for kw in keywords if kw in low), None)
        if matched_kw and sfx_type not in seen_types:
            cue: Dict[str, Any] = {
                "type": sfx_type,
                "triggerWord": matched_kw,
                "volume": vol,
                "pan": pan,
            }
            # Dramatic 0.55s total silence drop right before climax horror reveal!
            if sfx_type == "horror_violin_sting" and any(
                w in low for w in ["lỗ khóa", "áp sát", "mắt đỏ", "trừng trừng", "một con mắt", "chết lặng", "kinh hoàng"]
            ):
                cue["silenceDropBeforeSec"] = 0.55
            cues.append(cue)
            seen_types.add(sfx_type)
            # Pair climax horror sting with a deep cinema silence_drop_boom!
            if cue.get("silenceDropBeforeSec") and "silence_drop_boom" not in seen_types and len(cues) < max_cues:
                cues.append(
                    {
                        "type": "silence_drop_boom",
                        "triggerWord": matched_kw,
                        "offsetSec": 0.04,
                        "volume": 0.78,
                        "pan": 0.0,
                    }
                )
                seen_types.add("silence_drop_boom")
        if len(cues) >= max_cues:
            break

    # If a horror scene builds suspense without an explicit physical object keyword, add subtle atmospheric cue
    if not cues:
        if pacing_mode == "slow_dread" or "horror" in domain:
            cues.append({"type": "heartbeat_slow", "offsetSec": 0.35, "volume": 0.45, "pan": 0.0})
        else:
            cues.append({"type": "whoosh_soft_air", "offsetSec": 0.12, "volume": 0.35, "pan": 0.0})

    return cues[:max_cues]


def find_trigger_word_time_sec(
    trigger_word: Optional[str],
    timed_words: List[Dict[str, Any]],
    scene_start_sec: float,
    speech_start_sec: float,
    speech_dur_sec: float,
    fallback_offset_sec: Optional[float] = None,
) -> float:
    """Finds exact global timestamp (seconds) for a cue's `triggerWord` inside timed Vietnamese narration."""
    if trigger_word and timed_words:
        needle = re.sub(r"[^\wÀ-ỹ\s]", "", trigger_word.lower()).strip()
        if needle:
            # Match multi-word phrase across consecutive timed words
            phrase_tokens = needle.split()
            norm_words = [
                re.sub(r"[^\wÀ-ỹ]", "", str(tw.get("word") or "").lower())
                for tw in timed_words
            ]
            plen = len(phrase_tokens)
            for i in range(max(0, len(norm_words) - plen + 1)):
                if all(phrase_tokens[j] in norm_words[i + j] for j in range(plen)):
                    return float(timed_words[i]["start"])
            # Fallback: match any significant token of the triggerWord
            for tok in phrase_tokens:
                if len(tok) < 2:
                    continue
                for i, nw in enumerate(norm_words):
                    if tok in nw:
                        return float(timed_words[i]["start"])

    if fallback_offset_sec is not None:
        return scene_start_sec + max(0.0, float(fallback_offset_sec))
    return speech_start_sec + speech_dur_sec * 0.25
