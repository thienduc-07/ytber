"""Vietnamese text normalization, multi-voice assignment, and emotion/sticker planning."""

from __future__ import annotations

import json
import os
import re
from typing import Dict, List, Optional, Tuple

import httpx

from .reactions_manager import resolve_reaction_for_emotion, resolve_real_reaction_for_emotion
from .schemas import (
    ADAM_ELEVEN_VOICE_ID,
    AnchorCorner,
    AttachedMediaSpec,
    EmotionType,
    MemePairSpec,
    ReactionPunchlineSpec,
    StickerPlacement,
    ThreadsItem,
    ThreadsPostData,
    VoiceProfile,
    WiggleStyle,
)

# 15 Standardized Inline Audio Tags (shared across ElevenLabs v3 & Edge-TTS Expressive)
EMOTION_TAGS: Dict[str, str] = {
    "shouting": "hô to",
    "screaming": "hét to",
    "excited": "hào hứng",
    "energetic": "nhiệt huyết",
    "explaining": "giảng giải",
    "raised": "lên giọng",
    "annoyed": "khó chịu",
    "scolding": "quát mắng",
    "sigh": "thở dài",
    "whisper": "nói thầm",
    "happy": "vui vẻ",
    "sad": "buồn bã",
    "shock": "sốc",
    "relief": "nhẹ nhõm",
    "chuckles": "cười khúc khích",
}

_VIET_FEMALE_NAMES = {
    "lan", "hương", "huong", "linh", "mai", "ngọc", "ngoc", "trang", "thảo", "thao",
    "hà", "ha", "my", "duyên", "duyen", "chi", "yến", "yen", "nhi", "vy", "ngân", "ngan",
    "phương", "phuong", "tuyết", "tuyet", "quyên", "quyen", "trâm", "tram", "anh", "thư",
    "thu", "hoa", "hồng", "hong", "nhung", "dung", "hiền", "hien", "tâm", "tam", "oanh",
    "nữ", "nu", "bích", "bich", "vân", "van", "khuê", "khue", "trinh", "na",
}

_VIET_MALE_NAMES = {
    "tuấn", "tuan", "hùng", "hung", "dũng", "dung_m", "khoa", "nam", "hải", "hai",
    "đức", "duc", "hoàng", "hoang", "long", "khánh", "khanh", "thành", "thanh", "phong",
    "đạt", "dat", "tài", "tai", "quân", "quan", "huy", "hiếu", "hieu", "khang", "bảo",
    "bao", "cường", "cuong", "tuấn_anh", "sơn", "son", "trung", "vũ", "vu", "lâm", "lam",
    "nhật", "nhat", "tân", "tan", "phúc", "phuc", "thịnh", "thinh", "triết", "triet",
}

ADAM_FREE_PROFILE = VoiceProfile(
    voiceId="vi-VN-NamMinhNeural",
    rate="+2%",
    pitch="-4Hz",
    label="🔥 Adam Biểu Cảm · Miễn phí (Nam Trầm Vang)",
    personaId="adam_viral_free",
    eqPreset="adam_narrator",
    pitchFactor=0.92,
)

ADAM_ELEVEN_PROFILE = VoiceProfile(
    voiceId=ADAM_ELEVEN_VOICE_ID,
    rate="+0%",
    pitch="+0Hz",
    label="🔥 Adam Viral Narrator · ElevenLabs (pNInz6…)",
    personaId="adam_eleven_viral",
    eqPreset="adam_narrator",
    pitchFactor=1.0,
)

_MALE_PROFILES: List[VoiceProfile] = [
    ADAM_FREE_PROFILE,
    VoiceProfile(
        voiceId="vi-VN-NamMinhNeural", rate="+2%", pitch="+0Hz",
        label="Nam Chill · Trầm ấm (Nam)", personaId="male_chill",
        eqPreset="warm_story", pitchFactor=1.0,
    ),
    VoiceProfile(
        voiceId="vi-VN-NamMinhNeural", rate="+12%", pitch="+3Hz",
        label="Nam Tăng Động · Hài nhanh (Nam)", personaId="male_hyper",
        eqPreset="bright_pop", pitchFactor=1.02,
    ),
    VoiceProfile(
        voiceId="vi-VN-NamMinhNeural", rate="-2%", pitch="-5Hz",
        label="Nam Trầm Sâu · Ông Anh (Nam)", personaId="male_deep_uncle",
        eqPreset="deep_uncle", pitchFactor=0.95,
    ),
    VoiceProfile(
        voiceId="vi-VN-NamMinhNeural", rate="+6%", pitch="+1Hz",
        label="Nam Tếu · Cà Khịa (Nam)", personaId="male_sarcastic",
        eqPreset="crisp_sarcastic", pitchFactor=0.99,
    ),
    VoiceProfile(
        voiceId="vi-VN-NamMinhNeural", rate="+8%", pitch="-2Hz",
        label="Nam MC Kịch Tính · Dẫn truyện (Nam)", personaId="male_drama_host",
        eqPreset="dramatic_mid", pitchFactor=0.97,
    ),
]

_FEMALE_PROFILES: List[VoiceProfile] = [
    VoiceProfile(
        voiceId="vi-VN-HoaiMyNeural", rate="+4%", pitch="+0Hz",
        label="Nữ Kể Chuyện · Tự nhiên (Nữ)", personaId="female_storyteller",
        eqPreset="warm_story", pitchFactor=1.0,
    ),
    VoiceProfile(
        voiceId="vi-VN-HoaiMyNeural", rate="+10%", pitch="+4Hz",
        label="Nữ Nhí Nhảnh · Năng động (Nữ)", personaId="female_energetic",
        eqPreset="bright_pop", pitchFactor=1.02,
    ),
    VoiceProfile(
        voiceId="vi-VN-HoaiMyNeural", rate="+0%", pitch="-2Hz",
        label="Nữ Trầm Cà Khịa · Đanh đá (Nữ)", personaId="female_sarcastic",
        eqPreset="crisp_sarcastic", pitchFactor=0.97,
    ),
    VoiceProfile(
        voiceId="vi-VN-HoaiMyNeural", rate="+7%", pitch="+6Hz",
        label="Nữ Dramatic · Dễ sốc (Nữ)", personaId="female_high_drama",
        eqPreset="dramatic_mid", pitchFactor=1.03,
    ),
    VoiceProfile(
        voiceId="vi-VN-HoaiMyNeural", rate="+5%", pitch="+2Hz",
        label="Nữ Viral Shorts · Cuốn hút (Nữ)", personaId="female_viral_narrator",
        eqPreset="bright_pop", pitchFactor=1.01,
    ),
]

# 12 Total Personas (10+ Expressive Voices with Adam prominently first)
ALL_VOICE_PERSONAS: List[VoiceProfile] = [
    ADAM_FREE_PROFILE,
    ADAM_ELEVEN_PROFILE,
    _FEMALE_PROFILES[0],
    _MALE_PROFILES[1],
    _FEMALE_PROFILES[1],
    _MALE_PROFILES[2],
    _FEMALE_PROFILES[2],
    _MALE_PROFILES[3],
    _FEMALE_PROFILES[3],
    _MALE_PROFILES[4],
    _FEMALE_PROFILES[4],
    _MALE_PROFILES[5],
]

# Configurable Vietnamese Threads/social slang normalization dictionary (V4 expanded)
VIETNAMESE_SLANG_DICT: Dict[str, str] = {
    "ko": "không",
    "k": "không",
    "kh": "không",
    "khum": "không",
    "hok": "không",
    "hong": "không",
    "hông": "không",
    "dc": "được",
    "đc": "được",
    "dk": "được",
    "mn": "mọi người",
    "mng": "mọi người",
    "ng": "người",
    "ngta": "người ta",
    "nta": "người ta",
    "cx": "cũng",
    "vs": "với",
    "j": "gì",
    "z": "vậy",
    "v": "vậy",
    "ntn": "như thế nào",
    "kbh": "không bao giờ",
    "bh": "bao giờ",
    "đh": "đại học",
    "dh": "đại học",
    "ny": "người yêu",
    "ck": "chồng",
    "vk": "vợ",
    "t": "tui",
    "m": "mày",
    "b": "bạn",
    "e": "em",
    "a": "anh",
    "c": "chị",
    "mk": "mình",
    "ae": "anh em",
    "ce": "chị em",
    "cmt": "bình luận",
    "rep": "trả lời",
    "ib": "nhắn tin",
    "fl": "theo dõi",
    "avt": "ảnh đại diện",
    "vid": "video",
    "fb": "phây búc",
    "ig": "in xta gram",
    "tt": "tích tóc",
    "ad": "quản trị viên",
    "r": "rồi",
    "rùi": "rồi",
    "rui": "rồi",
    "nma": "nhưng mà",
    "nhma": "nhưng mà",
    "hqua": "hôm qua",
    "hnay": "hôm nay",
    "mìn": "mình",
    "zz": "vậy",
    "wtf": "cái quái gì vậy",
    "hếc": "hết",
    "hớt": "hết",
    "trơi": "trời",
    "toi": "tôi",
    "bcvl": "buồn cười vãi",
    "tn": "tự nhiên",
    "dcm": "đờ cờ mờ",
    "ji": "gì",
    "lun": "luôn",
    "lunn": "luôn",
    "thiệc": "thiệt",
    "trc": "trước",
    "ns": "nói",
    "nc": "nói chuyện",
    "đg": "đang",
    "dg": "đang",
    "đag": "đang",
    "dag": "đang",
    "bt": "biết",
    "bth": "bình thường",
    "wc": "nhà vệ sinh",
    "lp": "lớp",
    "trg": "trong",
    "thg": "thằng",
    "bn": "bao nhiêu",
    "nhiu": "nhiêu",
    "vl": "vãi chưởng",
    "vcl": "vãi chưởng",
    "cl": "cái gì",
    "đm": "trời ơi",
    "dm": "trời ơi",
    "lm": "làm",
    "oke": "ô kê",
    "ok": "ô kê",
    "sp": "sản phẩm",
    "dt": "điện thoại",
    "đt": "điện thoại",
    "bs": "bác sĩ",
    "gv": "giáo viên",
    "hs": "học sinh",
    "sv": "sinh viên",
    "cty": "công ty",
    "nv": "nhân viên",
    "tk": "tài khoản",
    "pass": "mật khẩu",
    "ch": "chưa",
    "zậy": "vậy",
    # Common English words lightly phonetized for natural Vietnamese Edge-TTS pronunciation
    "fuji": "phu di",
    "kitchen": "kít chần",
    "free": "phờ ri",
    "combo": "com bô",
    "joke": "dốc",
    "review": "rì viu",
    "crush": "cờ rớt",
    "deadline": "đét lai",
    "chill": "chiu",
    "drama": "đờ ra ma",
}

_DAY_OF_WEEK_MAP: Dict[str, str] = {
    "t2": "thứ hai",
    "t3": "thứ ba",
    "t4": "thứ tư",
    "t5": "thứ năm",
    "t6": "thứ sáu",
    "t7": "thứ bảy",
    "cn": "chủ nhật",
}

_VN_ADDRESS_LETTER_MAP: Dict[str, str] = {
    "A": "a",
    "B": "bê",
    "C": "xê",
    "D": "đê",
    "E": "e",
    "F": "ép",
    "G": "gờ",
    "H": "hát",
    "K": "ca",
    "L": "lờ",
    "M": "mờ",
    "N": "nờ",
    "P": "pê",
    "Q": "quy",
    "T": "tê",
}

_ENGLISH_DOUBLE_LETTER_SAFE = {
    "free", "chill", "pass", "cool", "good", "look", "book", "feel", "food",
    "boss", "coffee", "comment", "happy", "funny", "sorry", "hello", "still", "full",
}

OP_VOICE_PROFILE = _FEMALE_PROFILES[0].model_copy(
    update={"label": "Nữ Kể Chuyện · Chủ thớt"}
)

COMMENTER_VOICE_PROFILES: List[VoiceProfile] = [
    ADAM_FREE_PROFILE,
    _MALE_PROFILES[1],
    _FEMALE_PROFILES[1],
    _MALE_PROFILES[2],
    _FEMALE_PROFILES[2],
    _MALE_PROFILES[3],
    _FEMALE_PROFILES[3],
    _MALE_PROFILES[4],
    _FEMALE_PROFILES[4],
    _MALE_PROFILES[5],
]

_DIGITS_VI = {
    "0": "không",
    "1": "một",
    "2": "hai",
    "3": "ba",
    "4": "bốn",
    "5": "năm",
    "6": "sáu",
    "7": "bảy",
    "8": "tám",
    "9": "chín",
}


def _read_small_int_vi(n: int) -> str:
    if 0 <= n <= 9:
        return _DIGITS_VI[str(n)]
    if n == 10:
        return "mười"
    if 10 < n < 20:
        unit = n % 10
        return f"mười {'lăm' if unit == 5 else _DIGITS_VI[str(unit)]}"
    if 20 <= n <= 99:
        tens, unit = divmod(n, 10)
        head = f"{_DIGITS_VI[str(tens)]} mươi"
        if unit == 0:
            return head
        if unit == 1:
            return f"{head} mốt"
        if unit == 4:
            return f"{head} tư"
        if unit == 5:
            return f"{head} lăm"
        return f"{head} {_DIGITS_VI[str(unit)]}"
    return str(n)


def _decimal_repl(match: re.Match) -> str:
    whole_s = match.group(1)
    frac_s = match.group(2)
    whole_i = int(whole_s)
    whole_word = _read_small_int_vi(whole_i) if whole_i < 100 else whole_s
    if len(frac_s) == 1:
        frac_word = _DIGITS_VI.get(frac_s, frac_s)
    elif len(frac_s) == 2:
        frac_word = _read_small_int_vi(int(frac_s)) if frac_s[0] != "0" else f"không {_DIGITS_VI.get(frac_s[1], frac_s[1])}"
    else:
        frac_word = " ".join(_DIGITS_VI.get(d, d) for d in frac_s)
    return f"{whole_word} phẩy {frac_word}"


def normalize_vietnamese_for_tts(text: str, extra_dict: Optional[Dict[str, str]] = None) -> str:
    """
    Convert Threads Vietnamese display text into natural TTS text while keeping original text intact:
      - Removes URLs and unreadable emoji/symbols
      - Converts decimal numbers (`2,5` -> `hai phẩy năm`)
      - Converts shorthand money (`55k` -> `55 nghìn`, `2tr` -> `2 triệu`)
      - Expands Vietnamese Threads abbreviations (`ko/k`, `dc/đc`, `mn`, `cx`, `vs`, ...)
    """
    if not text:
        return ""

    s = str(text)
    # Convert punchline reveal delimiter `||` to brief comma pause for smooth TTS
    s = re.sub(r"\s*\|\|\s*", ", ", s)
    # Remove URLs and hashtags markers
    s = re.sub(r"https?://\S+|www\.\S+", " ", s)
    s = re.sub(r"#([0-9A-Za-zÀ-ỹà-ỹ_]+)", r"\1", s)

    # Rejoin censored dot/dash-split words (`d.a.o` -> `dao`, `ch.ết` -> `chết`, `g.i.ế.t` -> `giết`, `s.e.x` -> `chuyện nhạy cảm`)
    def _unobfuscate(m: re.Match) -> str:
        joined = re.sub(r"[.\-_]", "", m.group(1))
        if joined.lower() == "sex":
            return "chuyện nhạy cảm"
        return joined

    s = re.sub(
        r"(?<![\d.])([A-Za-zÀ-ỹà-ỹ]{1,2}(?:[.\-_][A-Za-zÀ-ỹà-ỹ]{1,4})+)(?![\d.])",
        _unobfuscate,
        s,
    )

    # Multi-word colloquial & English phrases before single-token expansion
    s = re.sub(r"(?i)\bsao\s+[zv]\b", "sao vậy", s)
    s = re.sub(r"(?i)\bplot\s+twist\b", "pờ lót tuýt", s)
    s = re.sub(r"(?i)\bk\s+nhất\b", "không nhất", s)

    # Convert Threads laugh emoticons (`=)))`, `:)))`, `kk`, `haha`, `hâhhah`) to expressive `[chuckles]` cue
    s = re.sub(
        r"(?:[:=]\){2,}|(?<![A-Za-zÀ-ỹà-ỹ])(?:kk+|h[aâ]h[aâh]+|hihi+)(?![A-Za-zÀ-ỹà-ỹ]))",
        " [chuckles] ",
        s,
        flags=re.I,
    )

    # Protect inline [tag] markers before Unicode symbol stripping
    protected_tags: Dict[str, str] = {}

    def _stash_tag(m: re.Match) -> str:
        tok = f"__ATAG_{len(protected_tags)}__"
        protected_tags[tok] = m.group(0).lower()
        return tok

    s = re.sub(r"\[[a-zA-Z_]{2,24}\]", _stash_tag, s)

    # Strip unreadable emojis / symbol codepoints (>= U+2600) while preserving Vietnamese Latin
    s = "".join(
        ch if (ord(ch) < 0x2600 or ch in "“”‘’–—…•") else " "
        for ch in s
    )

    # Days of week shorthand (`t2..t7`, `cn`) standing alone
    s = re.sub(
        r"(?<![0-9A-Za-zÀ-ỹà-ỹ_])(t[2-7]|cn)(?![0-9A-Za-zÀ-ỹà-ỹ_])",
        lambda m: _DAY_OF_WEEK_MAP.get(m.group(1).lower(), m.group(1)),
        s,
        flags=re.IGNORECASE,
    )

    # Time vs Street Address (`10h30` -> `10 giờ 30`; `10H Nguyễn Trãi` / `số 10H` -> `mười hát`; `10h`/`10H tối` -> `10 giờ`)
    s = re.sub(r"(?<!\d)(\d{1,2})[hH](\d{2})(?!\d)", r"\1 giờ \2", s)

    def _addr_or_hour_repl(m: re.Match) -> str:
        prefix = (m.group(1) or "").strip().lower()
        num_s = m.group(2)
        let = m.group(3)
        after = m.group(4) or ""
        after_first = (after.strip().split()[:1] or [""])[0].lower()
        time_cues = {"sáng", "trưa", "chiều", "tối", "đêm", "khuya", "kém", "hơn", "rưỡi", "đúng", "rồi", "luôn", "nữa"}
        is_addr_prefix = prefix in {"số", "địa chỉ", "hẻm", "ngõ", "đường", "nhà", "lô", "quán", "ở", "tại"}
        is_cap_street = bool(re.match(r"^\s+[A-ZÀ-Ỹ][a-zà-ỹA-ZÀ-Ỹ]+", after)) and after_first not in time_cues
        if let.isupper() and (is_addr_prefix or is_cap_street or let != "H") and after_first not in time_cues:
            num_i = int(num_s)
            num_word = _read_small_int_vi(num_i) if num_i < 100 else num_s
            let_word = _VN_ADDRESS_LETTER_MAP.get(let, let.lower())
            pre_sp = f"{m.group(1)}" if m.group(1) else ""
            return f"{pre_sp}{num_word} {let_word}{after}"
        if let.lower() == "h":
            pre_sp = f"{m.group(1)}" if m.group(1) else ""
            return f"{pre_sp}{num_s} giờ{after}"
        return m.group(0)

    s = re.sub(
        r"((?:số|địa chỉ|hẻm|ngõ|đường|nhà|lô|quán|ở|tại)\s+)?(?<!\d)(\d{1,4})([A-Za-z])(\s+[A-Za-zÀ-ỹà-ỹ]+)?",
        _addr_or_hour_repl,
        s,
    )

    # Collapse Vietnamese drawn-out / elongated letters (`ạa`->`ạ`, `thiệccc`->`thiệt`, `nhaaaa`->`nha`, `oii`->`ơi`, `luônnn`->`luôn`)
    def _collapse_viet_word(m: re.Match) -> str:
        w = m.group(0)
        wl = w.lower()
        if wl in _ENGLISH_DOUBLE_LETTER_SAFE or wl in ("zz", "kk"):
            return w
        # Specific Vietnamese elongated spelling fixes first
        if re.fullmatch(r"ạa+", wl):
            return "ạ"
        if re.fullmatch(r"[oơ]i{2,}", wl):
            return "ơi"
        if re.fullmatch(r"thiệ[ct]+", wl):
            return "thiệt"
        if re.fullmatch(r"luô?n{2,}", wl):
            return "luôn"
        if re.fullmatch(r"nhiềuu+", wl):
            return "nhiều"
        if re.fullmatch(r"nha{2,}", wl):
            return "nha"
        if re.fullmatch(r"quáa+", wl):
            return "quá"
        if re.fullmatch(r"đẹp{2,}", wl):
            return "đẹp"
        if re.fullmatch(r"tr[oơờ]i{2,}", wl):
            return "trời"
        # General collapse of 2+ identical trailing letters (e.g. `ơii`->`ơi`, `quáaa`->`quá`, `nhéee`->`nhé`)
        w_collapsed = re.sub(r"([A-Za-zÀ-ỹà-ỹ])\1+$", r"\1", w)
        # Also collapse 3+ identical letters inside word (`thiệccc`->`thiệc`)
        w_collapsed = re.sub(r"([A-Za-zÀ-ỹà-ỹ])\1{2,}", r"\1", w_collapsed)
        return w_collapsed

    s = re.sub(r"(?<![0-9A-Za-zÀ-ỹà-ỹ_])([A-Za-zÀ-ỹà-ỹ]{2,18})(?![0-9A-Za-zÀ-ỹà-ỹ_])", _collapse_viet_word, s)

    # Decimal conversion BEFORE stripping punctuation (`2,5` or `2.5` -> `hai phẩy năm`)
    s = re.sub(r"(?<!\d)(\d{1,3})[,.](\d{1,2})(?!\d)", _decimal_repl, s)

    # Vietnamese currency/quantity shorthand (`55k`, `2tr`, `10m`)
    s = re.sub(r"\b(\d+)\s*k\b", r"\1 nghìn", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(\d+)\s*tr\b", r"\1 triệu", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(\d+)\s*củ\b", r"\1 triệu", s, flags=re.IGNORECASE)

    # Protect @mentions before slang expansion so `@b` or `@t` never expands to `bạn bạn`
    protected_mentions: Dict[str, str] = {}

    def _stash_mention(m: re.Match) -> str:
        tok = f"__MENTION_{len(protected_mentions)}__"
        protected_mentions[tok] = f"bạn {m.group(1)}"
        return tok

    s = re.sub(r"@([A-Za-z0-9_.]+)", _stash_mention, s)

    # Apply multi-word user custom pronunciation mappings first (case-insensitive)
    custom_single: Dict[str, str] = {}
    if extra_dict:
        for raw_k, raw_v in extra_dict.items():
            ck = (raw_k or "").strip().lower()
            cv = (raw_v or "").strip()
            if not ck or not cv:
                continue
            if " " in ck:
                s = re.sub(rf"(?i)(?<![0-9A-Za-zÀ-ỹà-ỹ_]){re.escape(ck)}(?![0-9A-Za-zÀ-ỹà-ỹ_])", cv, s)
            else:
                custom_single[ck] = cv

    # Token-level slang replacement preserving surrounding punctuation
    vocab = dict(VIETNAMESE_SLANG_DICT)
    vocab.update(custom_single)
    # Context-aware `t` -> `tao` when talking tough/peer with `mày`/`nó`/`thg`/`con`, else `tui`
    has_casual_tao_cue = bool(re.search(r"(?<![0-9A-Za-zÀ-ỹà-ỹ_])(mày|may|thg|thằng|nó|no|con|m)(?![0-9A-Za-zÀ-ỹà-ỹ_])", s.lower()))

    def _expand_token(m: re.Match) -> str:
        tok = m.group(0)
        low_t = tok.lower()
        if low_t in custom_single:
            return custom_single[low_t]
        if low_t == "t":
            return "tao" if has_casual_tao_cue else "tui"
        rep = vocab.get(low_t)
        return rep if rep is not None else tok

    # Match standalone Latin+Vietnamese tokens bounded by non-word boundaries
    s = re.sub(r"(?<![0-9A-Za-zÀ-ỹà-ỹ_])([A-Za-zÀ-ỹà-ỹ]{1,12})(?![0-9A-Za-zÀ-ỹà-ỹ_])", _expand_token, s)

    for tok, replacement in protected_mentions.items():
        s = s.replace(tok, replacement)
    for tok, replacement in protected_tags.items():
        s = s.replace(tok, replacement)

    # Cleanup repeated punctuation / spacing
    s = re.sub(r"([!?.,]){2,}", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    if s and s[-1] not in ".!?":
        s += "."
    return s


_EMOTION_RULES: List[Tuple[EmotionType, Tuple[str, ...], Tuple[str, ...]]] = [
    (
        "laugh",
        ("😂", "🤣", "😆", "😹"),
        ("haha", "hihi", "hahaha", "cười", "xỉu", "mắc cười", "tấu hài", "bá đạo", "trà sữa", "bay màu", "nhức nách", "vãi"),
    ),
    (
        "shock",
        ("😱", "🤯", "💀", "😳", "👀"),
        ("sốc", "tận óc", "hoảng", "không thể tin", "hả", "trời ơi", "úa", "ủA", "giật mình", "chết tiệt", "bật ngửa", "toang"),
    ),
    (
        "angry",
        ("😡", "🤬", "😤", "💢"),
        ("tức", "cọc", "phẫn nộ", "bực", "vô lý", "chịu nổi", "khó chịu", "điên tiết", "bất công", "kém duyên"),
    ),
    (
        "sad",
        ("😭", "😢", "😔", "💔", "🥺"),
        ("buồn", "thương", "tủi", "khóc", "hết tiền", "mì gói", "cô đơn", "khổ", "tội nghiệp", "mệt mỏi", "khó khăn"),
    ),
    (
        "love",
        ("❤️", "❤", "💕", "😍", "🥰", "👏", "💯", "✨"),
        ("thương", "yêu", "ngọt", "dễ thương", "tuyệt vời", "đáng yêu", "bí quyết", "hữu ích", "cảm ơn", "xuất sắc"),
    ),
    (
        "sarcastic",
        ("😏", "🙄", "🤡"),
        ("cà khịa", "chắc luôn", "ảo thật", "làm quá", "ghê chưa", "tự tin ghê", "ai mượn", "ngây thơ"),
    ),
    (
        "thinking",
        ("🤔", "🧐"),
        ("tại sao", "bao giờ", "như thế nào", "không hiểu", "liệu", "thử nghĩ", "ủa sao", "người yêu", "?"),
    ),
]

EMOTION_TO_WIGGLE: Dict[EmotionType, WiggleStyle] = {
    "laugh": "bounce_hop",
    "shock": "shake_intense",
    "angry": "shake_intense",
    "sad": "float_wobble",
    "love": "float_wobble",
    "thinking": "wiggle_pendulum",
    "sarcastic": "wiggle_pendulum",
    "neutral": "wiggle_pendulum",
}

CORNER_ROTATION: Tuple[AnchorCorner, ...] = ("bottom_right", "top_right", "bottom_left")


def classify_emotion_local(text: str) -> EmotionType:
    """Fast zero-cost local emoji + Vietnamese keyword emotion classifier."""
    raw = str(text or "")
    low = raw.lower()
    scores: Dict[EmotionType, int] = {e: 0 for e, _, _ in _EMOTION_RULES}

    for emo, emojis, keywords in _EMOTION_RULES:
        for em in emojis:
            if em in raw:
                scores[emo] += 4
        for kw in keywords:
            if kw.lower() in low:
                scores[emo] += 2

    best_emo: EmotionType = "neutral"
    best_score = 0
    for emo, sc in scores.items():
        if sc > best_score:
            best_score = sc
            best_emo = emo
    return best_emo


async def classify_emotions_with_optional_llm(texts: List[str], enable_llm: bool = False) -> List[EmotionType]:
    """Use local classifier immediately, optionally refining via Groq/OpenAI if key exists."""
    local_results = [classify_emotion_local(t) for t in texts]
    if not enable_llm:
        return local_results

    api_key = os.getenv("OPENAI_API_KEY") or os.getenv("GROQ_API_KEY") or ""
    if not api_key:
        return local_results

    base_url = "https://api.groq.com/openai/v1" if os.getenv("GROQ_API_KEY") else "https://api.openai.com/v1"
    model = "llama-3.1-8b-instant" if os.getenv("GROQ_API_KEY") else "gpt-4o-mini"
    allowed = {"laugh", "shock", "angry", "sad", "love", "thinking", "sarcastic", "neutral"}
    prompt = (
        "Classify each Vietnamese Threads text into exactly one label from "
        "[laugh, shock, angry, sad, love, thinking, sarcastic, neutral]. "
        "Return a strict JSON array of strings matching input length.\nInputs:\n"
        + json.dumps(texts, ensure_ascii=False)
    )
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.1},
            )
            if resp.status_code == 200:
                content = resp.json()["choices"][0]["message"]["content"].strip()
                if content.startswith("```"):
                    content = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", content).strip()
                arr = json.loads(content)
                if isinstance(arr, list) and len(arr) == len(texts):
                    return [a if a in allowed else local_results[i] for i, a in enumerate(arr)]
    except Exception:
        pass
    return local_results


def estimate_speech_seconds(tts_text: str) -> float:
    """Estimate natural Vietnamese Edge-TTS duration + 0.35s card breathing pause."""
    words = max(1, len((tts_text or "").split()))
    return round(max(2.2, words / 2.85 + 0.35), 2)


def select_balanced_comments(
    comments: List[ThreadsItem],
    max_comments: int = 7,
    target_duration_sec: int = 50,
    op_tts_text: str = "",
) -> List[ThreadsItem]:
    """Select top comments fitting gracefully inside 35-65s Shorts sweet spot."""
    if not comments:
        return []
    total_sec = estimate_speech_seconds(op_tts_text)
    selected: List[ThreadsItem] = []
    min_keep = min(3, len(comments), max_comments)

    for c in comments[:max_comments]:
        c_tts = c.ttsText or normalize_vietnamese_for_tts(c.displayText)
        est = estimate_speech_seconds(c_tts)
        if len(selected) >= min_keep and (total_sec + est) > max(float(target_duration_sec) + 8.0, 62.0):
            break
        selected.append(c)
        total_sec += est
    return selected


def infer_vietnamese_gender(display_name: str, username: str) -> str:
    """Infer likely Vietnamese narrator/commenter gender from name tokens cleanly."""
    tokens = re.findall(r"[A-Za-zÀ-ỹà-ỹ]+", f"{display_name} {username}".lower())
    # Compound hints like "tuấn anh", "minh anh", "mỹ duyên" -> check distinct tokens
    male_hits = sum(1 for t in tokens if t in _VIET_MALE_NAMES)
    female_hits = sum(1 for t in tokens if t in _VIET_FEMALE_NAMES)
    # Disambiguate "Anh": if paired with Tuấn/Đức/Hoàng/Quốc/Hùng -> male; else neutral/female cue
    last_tok = tokens[-1] if tokens else ""
    if "anh" in tokens and any(m in tokens for m in ("tuan", "tuấn", "duc", "đức", "hoang", "hoàng", "nam", "minh_t")):
        return "male"
    if last_tok in _VIET_MALE_NAMES and last_tok not in _VIET_FEMALE_NAMES:
        return "male"
    if last_tok in _VIET_FEMALE_NAMES and last_tok not in _VIET_MALE_NAMES:
        return "female"
    if male_hits > female_hits:
        return "male"
    if female_hits > male_hits:
        return "female"
    return "neutral"


def format_tts_prosody(
    normalized_text: str,
    emotion: EmotionType,
    auto_prosody_tags: bool = True,
    auto_elongate_emphasis: bool = False,
) -> str:
    """
    Auto Prosody Formatter:
      - Adds subtle `, ` clause breaks before long Vietnamese conjunctions
      - Prepends matching `[tag]` audio emotion cue (e.g., `[chuckles]`, `[shock]`, `[sigh]`)
      - Optionally elongates trailing expressive vowel for ElevenLabs v3
    """
    s = (normalized_text or "").strip()
    if not s:
        return s

    # Optimize phrasing pauses on long comma-less clauses
    s = re.sub(
        r"(?<![,.!?])\s+(nhưng mà|vậy mà|xong rồi|ai ngờ|thế là|cho nên|nên là)\b",
        r", \1",
        s,
        flags=re.IGNORECASE,
    )

    if auto_elongate_emphasis:
        elong_map = {
            "quá": "quáaa",
            "xỉu": "xỉuuu",
            "luôn": "luônnn",
            "trời": "trờiii",
            "đỉnh": "đỉnhhh",
            "ghê": "ghêee",
            "thật": "thậttt",
        }
        for k, v in elong_map.items():
            s = re.sub(rf"\b{k}(?=[.!?,\s]|$)", v, s, count=1, flags=re.IGNORECASE)

    # Prepend contextual tag if text does not already start/contain a tag
    if auto_prosody_tags and not re.search(r"\[[a-zA-Z_]+\]", s):
        low = s.lower()
        tag_map: Dict[EmotionType, str] = {
            "laugh": "chuckles",
            "shock": "shock" if "sốc" in low or "trời" in low else "raised",
            "angry": "scolding" if "!" in s else "annoyed",
            "sad": "sigh",
            "love": "happy",
            "thinking": "explaining",
            "sarcastic": "raised",
            "neutral": "whisper" if len(s.split()) >= 16 and ("tâm sự" in low or "thương" in low) else "",
        }
        chosen = tag_map.get(emotion, "")
        if chosen in EMOTION_TAGS:
            s = f"[{chosen}] {s}"

    return s


async def plan_single_items_batch(
    items: List[ThreadsItem],
    enable_llm: bool = False,
    default_wiggle: Optional[WiggleStyle] = None,
    sticker_resolver=None,
    auto_prosody_tags: bool = True,
    auto_elongate_emphasis: bool = False,
    prefer_adam_op: bool = False,
    custom_pronunciation_dict: Optional[Dict[str, str]] = None,
    start_idx: int = 0,
) -> List[ThreadsItem]:
    """Plan emotions, ttsText, contrasting personas, stickers, and reaction punchlines on any list of items."""
    if not items:
        return []
    emotions = await classify_emotions_with_optional_llm([i.displayText for i in items], enable_llm=enable_llm)
    last_two_personas: List[str] = []
    male_rot = start_idx
    female_rot = start_idx
    sfx_rot = ("pop_bright.wav", "whoosh_fast.wav", "swish_card.wav")
    meme_styles = ("kinetic_slam", "zoom_shake", "comic_burst", "vhs_glitch")

    for local_i, item in enumerate(items):
        idx = start_idx + local_i
        emo = emotions[local_i]
        item.emotion = emo
        item.wiggleStyle = default_wiggle or EMOTION_TO_WIGGLE.get(emo, "wiggle_pendulum")
        item.anchorCorner = CORNER_ROTATION[idx % len(CORNER_ROTATION)]
        item.gender = infer_vietnamese_gender(item.displayName, item.username)  # type: ignore[assignment]

        base_tts = item.ttsText.strip() or normalize_vietnamese_for_tts(
            item.displayText, extra_dict=custom_pronunciation_dict
        )
        item.ttsText = format_tts_prosody(
            base_tts,
            emotion=emo,
            auto_prosody_tags=auto_prosody_tags,
            auto_elongate_emphasis=auto_elongate_emphasis,
        )

        if item.role == "op" or item.isAuthorReply:
            item.voiceProfile = (
                ADAM_FREE_PROFILE.model_copy(update={"label": "🔥 Adam Biểu Cảm · Chủ thớt"})
                if prefer_adam_op
                else OP_VOICE_PROFILE.model_copy()
            )
        else:
            pool = (
                _MALE_PROFILES if item.gender == "male"
                else _FEMALE_PROFILES if item.gender == "female"
                else [vp for vp in ALL_VOICE_PERSONAS if vp.personaId != "adam_eleven_viral"]
            )
            picked_vp: Optional[VoiceProfile] = None
            start_cursor = male_rot if item.gender == "male" else (female_rot if item.gender == "female" else idx)
            for offset in range(len(pool)):
                cand = pool[(start_cursor + offset) % len(pool)]
                if cand.personaId not in last_two_personas:
                    picked_vp = cand.model_copy()
                    break
            if picked_vp is None:
                picked_vp = pool[start_cursor % len(pool)].model_copy()
            if item.gender == "male":
                male_rot += 1
            elif item.gender == "female":
                female_rot += 1
            item.voiceProfile = picked_vp
            if picked_vp.personaId:
                last_two_personas = (last_two_personas + [picked_vp.personaId])[-2:]

        if not item.sfxTransitionId:
            item.sfxTransitionId = "pop_bright.wav" if idx == 0 and item.role == "op" else sfx_rot[idx % len(sfx_rot)]

        # Auto-detect 2-stage Punchline Reveal (`||` marker or multi-line joke `?` + short answer line)
        raw_disp = (item.displayText or "").strip()
        if "||" in raw_disp:
            item.punchlineReveal = True
        elif "\n" in raw_disp:
            d_lines = [ln.strip() for ln in raw_disp.splitlines() if ln.strip()]
            if len(d_lines) >= 2 and ("?" in d_lines[-2] or "?" in d_lines[0]) and len(d_lines[-1]) <= 70:
                item.punchlineReveal = True

        # Auto-mark Stacked Reply when this comment is author reply or replies to the immediately preceding comment
        if local_i > 0 and item.role != "op":
            prev_item = items[local_i - 1]
            if prev_item.role != "op" and (
                item.isAuthorReply or (item.parentCommentId and item.parentCommentId == prev_item.id)
            ):
                item.stackedWithPrev = True

        # V6.1 Attached Media Auto-Enable + Anti-Clutter Rule:
        # When OP or Comment carries attached image(s), auto-enable 2-phase reveal (`after_text`)
        # and auto-disable competing memePair/reactionPunchline on that comment so the real image is the punchline!
        has_attached_img = bool(item.localMediaPaths or item.mediaUrls)
        if item.localMediaPaths and not item.mediaPreviewUrls:
            from pathlib import Path as _Path
            item.mediaPreviewUrls = [f"/api/v1/threads/media/{_Path(p).name}" for p in item.localMediaPaths]
        if has_attached_img:
            cur_am = getattr(item, "attachedMedia", None)
            if cur_am is None or (not cur_am.enabled and cur_am.revealMode != "off"):
                img_count = len(item.localMediaPaths or item.mediaUrls)
                item.attachedMedia = AttachedMediaSpec(
                    enabled=True,
                    revealMode="after_text",
                    displayDurationSec=2.6 if img_count >= 2 else 2.2,
                    sfxId="pop_bright.wav",
                )
        if has_attached_img and not (item.displayText or "").strip() and not item.ttsText.strip():
            item.ttsText = f"{item.displayName} gửi tấm ảnh này."

        attached_active = bool(
            has_attached_img
            and item.attachedMedia
            and item.attachedMedia.enabled
            and item.attachedMedia.revealMode != "off"
        )

        # Smart V5/V6.1 Meme Allocation:
        # - If comment already has its own attached image active -> disable duplicate reaction/memePair automatically!
        # - Otherwise enable ONLY on 30-50% high-punchline comments (never spam every comment!).
        if item.role != "op" and attached_active:
            item.memePair = MemePairSpec(mode="none")
            item.reactionPunchline = ReactionPunchlineSpec(
                enabled=False,
                reactionId="smart_sfx_only",
                durationSec=1.25,
                sfxId="laugh_burst.wav",
                placement="below_card",
            )
        elif item.role != "op" and (item.reactionPunchline is None or item.reactionPunchline.reactionId == "auto"):
            comment_count = max(1, sum(1 for x in items if x.role != "op"))
            max_memes = max(1, int(round(comment_count * 0.45)))
            enabled_so_far = sum(
                1 for prev in items[:local_i]
                if prev.role != "op" and prev.reactionPunchline and prev.reactionPunchline.enabled
            )
            is_last_comment = local_i == len(items) - 1
            is_punchy = emo in ("laugh", "shock", "angry", "sarcastic") or item.punchlineReveal or is_last_comment
            auto_on = is_punchy and (enabled_so_far < max_memes) and (local_i == 1 or local_i % 2 == 0 or is_last_comment)

            real_rx = resolve_real_reaction_for_emotion(emo, idx)
            sfx_by_emo = {
                "laugh": "laugh_burst.wav",
                "shock": "huh_chime.wav",
                "angry": "record_scratch.wav",
                "sarcastic": "bruh_drop.wav",
                "sad": "vine_boom.wav",
            }
            item.reactionPunchline = ReactionPunchlineSpec(
                enabled=auto_on,
                reactionId=(real_rx.id if real_rx else "smart_sfx_only"),
                durationSec=(real_rx.durationSec if real_rx else 1.25),
                sfxId=(real_rx.defaultSfxId if real_rx else sfx_by_emo.get(emo, "laugh_burst.wav")),
                memeStyle=meme_styles[idx % len(meme_styles)],  # type: ignore[arg-type]
                placement="below_card",
                chromaKeyGreen=False,
                assetPath=(real_rx.filePath if real_rx else None),
                assetUrl=(real_rx.url if real_rx else None),
                emotion=(real_rx.emotion if real_rx else emo),
                type=(real_rx.type if real_rx else "none"),
                useAssetAudio=True,
            )

        if sticker_resolver is not None and not item.stickerPath:
            st_info = sticker_resolver(emo, idx)
            if st_info:
                item.stickerId = st_info["id"]
                item.stickerPath = st_info["path"]
                item.stickerUrl = st_info["url"]
                if not item.stickers:
                    item.stickers = [
                        StickerPlacement(
                            stickerId=st_info["id"],
                            stickerPath=st_info["path"],
                            stickerUrl=st_info["url"],
                            wiggleStyle=item.wiggleStyle,
                            zone="auto_free_space",
                        )
                    ]
    return items


async def plan_threads_items(
    post: ThreadsPostData,
    max_comments: int = 7,
    target_duration_sec: int = 50,
    enable_llm: bool = False,
    default_wiggle: Optional[WiggleStyle] = None,
    sticker_resolver=None,
    auto_prosody_tags: bool = True,
    auto_elongate_emphasis: bool = False,
    prefer_adam_op: bool = False,
    custom_pronunciation_dict: Optional[Dict[str, str]] = None,
) -> Tuple[ThreadsPostData, float]:
    """
    Normalize text, classify emotions, infer gender + assign contrasting TTS voices,
    insert optional emotion audio tags, pick sticker placements (`auto_free_space`),
    balance active `comments`, and keep remaining real comments pre-planned in `commentPool`.
    """
    raw_op_norm = normalize_vietnamese_for_tts(post.op.displayText, extra_dict=custom_pronunciation_dict)

    # Combine active comments + any existing commentPool before balanced selection so zero scraped comments are lost
    seen_ids = set()
    all_candidates: List[ThreadsItem] = []
    for c in [*post.comments, *(post.commentPool or [])]:
        if c.id in seen_ids:
            continue
        seen_ids.add(c.id)
        if not c.ttsText.strip():
            c.ttsText = normalize_vietnamese_for_tts(c.displayText, extra_dict=custom_pronunciation_dict)
        all_candidates.append(c)

    chosen_comments = select_balanced_comments(
        all_candidates,
        max_comments=max_comments,
        target_duration_sec=target_duration_sec,
        op_tts_text=raw_op_norm,
    )
    chosen_ids = {c.id for c in chosen_comments}
    reserve_pool = [c for c in all_candidates if c.id not in chosen_ids]

    post.comments = chosen_comments
    post.commentPool = reserve_pool

    # Auto build punchy short Topic Hook title for OP if unset
    if not post.topicTitle and not post.op.topicTitle:
        raw_words = [
            w for w in re.split(r"\s+", re.sub(r"https?://\S+", "", post.op.displayText))
            if w and ord(w[0]) < 0x2600
        ]
        auto_title = " ".join(raw_words[:10]) + ("..." if len(raw_words) > 10 else "")
        post.op.topicTitle = auto_title
        post.topicTitle = auto_title
    else:
        shared_title = (post.topicTitle or post.op.topicTitle or "").strip()
        post.topicTitle = shared_title
        post.op.topicTitle = shared_title

    all_active: List[ThreadsItem] = [post.op, *post.comments]
    await plan_single_items_batch(
        all_active,
        enable_llm=enable_llm,
        default_wiggle=default_wiggle,
        sticker_resolver=sticker_resolver,
        auto_prosody_tags=auto_prosody_tags,
        auto_elongate_emphasis=auto_elongate_emphasis,
        prefer_adam_op=prefer_adam_op,
        custom_pronunciation_dict=custom_pronunciation_dict,
        start_idx=0,
    )
    if post.commentPool:
        await plan_single_items_batch(
            post.commentPool,
            enable_llm=False,
            default_wiggle=default_wiggle,
            sticker_resolver=sticker_resolver,
            auto_prosody_tags=auto_prosody_tags,
            auto_elongate_emphasis=auto_elongate_emphasis,
            prefer_adam_op=prefer_adam_op,
            custom_pronunciation_dict=custom_pronunciation_dict,
            start_idx=len(all_active),
        )

    est_total = sum(estimate_speech_seconds(i.ttsText) for i in all_active if i.enabled) + 1.2
    return post, round(est_total, 2)
