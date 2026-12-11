"""Vietnamese text normalization, multi-voice assignment, and emotion/sticker planning."""

from __future__ import annotations

import json
import os
import re
from typing import Dict, List, Optional, Tuple

import httpx

from .reactions_manager import resolve_reaction_for_emotion
from .schemas import (
    AnchorCorner,
    EmotionType,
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

_MALE_PROFILES: List[VoiceProfile] = [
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
        eqPreset="deep_uncle", pitchFactor=0.96,
    ),
    VoiceProfile(
        voiceId="vi-VN-NamMinhNeural", rate="+6%", pitch="+1Hz",
        label="Nam Tếu · Cà Khịa (Nam)", personaId="male_sarcastic",
        eqPreset="crisp_sarcastic", pitchFactor=0.99,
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
        label="Nữ Trầm Cà Khịa (Nữ)", personaId="female_sarcastic",
        eqPreset="crisp_sarcastic", pitchFactor=0.97,
    ),
    VoiceProfile(
        voiceId="vi-VN-HoaiMyNeural", rate="+7%", pitch="+6Hz",
        label="Nữ Dramatic · Dễ sốc (Nữ)", personaId="female_high_drama",
        eqPreset="dramatic_mid", pitchFactor=1.03,
    ),
]

ALL_VOICE_PERSONAS: List[VoiceProfile] = [
    _FEMALE_PROFILES[0],
    _MALE_PROFILES[0],
    _FEMALE_PROFILES[1],
    _MALE_PROFILES[1],
    _FEMALE_PROFILES[2],
    _MALE_PROFILES[2],
    _FEMALE_PROFILES[3],
    _MALE_PROFILES[3],
]

# Configurable Vietnamese Threads/social slang normalization dictionary
VIETNAMESE_SLANG_DICT: Dict[str, str] = {
    "ko": "không",
    "k": "không",
    "kh": "không",
    "khum": "không",
    "hong": "không",
    "hông": "không",
    "dc": "được",
    "đc": "được",
    "mn": "mọi người",
    "mng": "mọi người",
    "ng": "người",
    "ngta": "người ta",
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
    "mk": "mình",
    "ae": "anh em",
    "ce": "chị em",
    "cmt": "bình luận",
    "rep": "trả lời",
    "ib": "nhắn tin",
    "ad": "admin",
    "r": "rồi",
    "nma": "nhưng mà",
    "trc": "trước",
    "ns": "nói",
    "nc": "nói chuyện",
    "đg": "đang",
    "dg": "đang",
    "bt": "biết",
    "bth": "bình thường",
    "wc": "nhà vệ sinh",
    "lp": "lớp",
    "trg": "trong",
    "thg": "thằng",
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
}

OP_VOICE_PROFILE = _FEMALE_PROFILES[0].model_copy(
    update={"label": "Nữ Kể Chuyện · Chủ thớt"}
)

COMMENTER_VOICE_PROFILES: List[VoiceProfile] = [
    _MALE_PROFILES[0],
    _FEMALE_PROFILES[1],
    _MALE_PROFILES[1],
    _FEMALE_PROFILES[2],
    _MALE_PROFILES[2],
    _FEMALE_PROFILES[3],
    _MALE_PROFILES[3],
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
    # Remove URLs and hashtags markers
    s = re.sub(r"https?://\S+|www\.\S+", " ", s)
    s = re.sub(r"#([0-9A-Za-zÀ-ỹà-ỹ_]+)", r"\1", s)

    # Rejoin censored dot-split words (`d.a.o` -> `dao`, `ch.ết` -> `chết`, `t.ử` -> `tử`) while sparing decimals
    s = re.sub(
        r"(?<![\d.])([A-Za-zÀ-ỹà-ỹ]{1,2}(?:\.[A-Za-zÀ-ỹà-ỹ]{1,4})+)(?![\d.])",
        lambda m: m.group(1).replace(".", ""),
        s,
    )

    # Convert Threads laugh emoticons (`=)))`, `:)))`, `kk`, `haha`) to expressive `[chuckles]` cue
    s = re.sub(r"(?:[:=]\){2,}|(?<![A-Za-zÀ-ỹà-ỹ])(?:kk+|haha+|hihi+)(?![A-Za-zÀ-ỹà-ỹ]))", " [chuckles] ", s, flags=re.I)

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

    # Token-level slang replacement preserving surrounding punctuation
    vocab = dict(VIETNAMESE_SLANG_DICT)
    if extra_dict:
        vocab.update({k.lower(): v for k, v in extra_dict.items()})
    # Context-aware `t` -> `tao` when talking tough/peer with `mày`/`nó`/`thg`, else `tui`
    has_casual_tao_cue = bool(re.search(r"\b(mày|may|thg|thằng|nó|no|m)\b", s.lower()))

    def _expand_token(m: re.Match) -> str:
        tok = m.group(0)
        low_t = tok.lower()
        if low_t == "t":
            return "tao" if has_casual_tao_cue else "tui"
        rep = vocab.get(low_t)
        return rep if rep is not None else tok

    # Match standalone Latin+Vietnamese tokens bounded by non-word boundaries
    s = re.sub(r"(?<![0-9A-Za-zÀ-ỹà-ỹ_])([A-Za-zÀ-ỹà-ỹ]{1,8})(?![0-9A-Za-zÀ-ỹà-ỹ_])", _expand_token, s)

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


async def plan_threads_items(
    post: ThreadsPostData,
    max_comments: int = 7,
    target_duration_sec: int = 50,
    enable_llm: bool = False,
    default_wiggle: Optional[WiggleStyle] = None,
    sticker_resolver=None,
    auto_prosody_tags: bool = True,
    auto_elongate_emphasis: bool = False,
) -> Tuple[ThreadsPostData, float]:
    """
    Normalize text, classify emotions, infer gender + assign contrasting TTS voices,
    insert optional emotion audio tags, pick sticker placements (`auto_free_space`),
    and balance duration.
    """
    # Normalize OP & comments
    raw_op_norm = normalize_vietnamese_for_tts(post.op.displayText)
    for c in post.comments:
        if not c.ttsText.strip():
            c.ttsText = normalize_vietnamese_for_tts(c.displayText)

    post.comments = select_balanced_comments(
        post.comments,
        max_comments=max_comments,
        target_duration_sec=target_duration_sec,
        op_tts_text=raw_op_norm,
    )

    all_items: List[ThreadsItem] = [post.op, *post.comments]
    emotions = await classify_emotions_with_optional_llm([i.displayText for i in all_items], enable_llm=enable_llm)

    last_comment_persona: Optional[str] = None
    last_two_personas: List[str] = []
    male_rot = 0
    female_rot = 0
    sfx_rot = ("pop_bright.wav", "whoosh_fast.wav", "swish_card.wav")

    # Auto build punchy short Topic Hook title for OP if unset
    if not post.op.topicTitle:
        raw_words = [
            w for w in re.split(r"\s+", re.sub(r"https?://\S+", "", post.op.displayText))
            if w and ord(w[0]) < 0x2600
        ]
        post.op.topicTitle = " ".join(raw_words[:10]) + ("..." if len(raw_words) > 10 else "")

    for idx, item in enumerate(all_items):
        emo = emotions[idx]
        item.emotion = emo
        item.wiggleStyle = default_wiggle or EMOTION_TO_WIGGLE.get(emo, "wiggle_pendulum")
        item.anchorCorner = CORNER_ROTATION[idx % len(CORNER_ROTATION)]
        item.gender = infer_vietnamese_gender(item.displayName, item.username)  # type: ignore[assignment]

        base_tts = item.ttsText.strip() or normalize_vietnamese_for_tts(item.displayText)
        item.ttsText = format_tts_prosody(
            base_tts,
            emotion=emo,
            auto_prosody_tags=auto_prosody_tags,
            auto_elongate_emphasis=auto_elongate_emphasis,
        )

        if item.role == "op" or item.isAuthorReply:
            item.voiceProfile = OP_VOICE_PROFILE.model_copy()
        else:
            pool = (
                _MALE_PROFILES if item.gender == "male"
                else _FEMALE_PROFILES if item.gender == "female"
                else ALL_VOICE_PERSONAS
            )
            # Pick a persona NEVER equal to any of the last 2 commenters!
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
            last_comment_persona = picked_vp.personaId
            if last_comment_persona:
                last_two_personas = (last_two_personas + [last_comment_persona])[-2:]

        if not item.sfxTransitionId:
            item.sfxTransitionId = "alert_ding.wav" if idx == 0 else sfx_rot[idx % len(sfx_rot)]

        # Auto-pair Reaction Meme Cutaway on high-energy / expressive comments
        if idx > 0 and (item.reactionPunchline is None or item.reactionPunchline.reactionId == "auto"):
            rx = resolve_reaction_for_emotion(emo, idx)
            if rx is not None:
                item.reactionPunchline = ReactionPunchlineSpec(
                    enabled=(item.reactionPunchline.enabled if item.reactionPunchline else True),
                    reactionId=rx.id,
                    durationSec=rx.durationSec,
                    sfxId=rx.defaultSfxId,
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

    est_total = sum(estimate_speech_seconds(i.ttsText) for i in all_items if i.enabled) + 1.2
    return post, round(est_total, 2)
