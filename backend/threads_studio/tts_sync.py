"""Dual-Engine TTS Synthesizer (ElevenLabs v3 + Edge-TTS Expressive) with CapCut Post-Processing."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import platform
import random
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import numpy as np

from .audio_postprocess import (
    SAMPLE_RATE,
    measure_wav_ms,
    postprocess_tts_audio,
    read_stereo_f32,
    verify_audio_audible,
    write_stereo_wav,
)
from .paths import CACHE_DIR, TTS_PREVIEW_DIR, ensure_threads_directories
from .schemas import ElevenVoiceInfo, TTSEngineConfig, ThreadsItem, WordTiming

TTS_CACHE_DIR = CACHE_DIR / "tts"

# Mapping inline [tag] -> localized Edge-TTS rate/pitch deltas
_TAG_PROSODY_DELTAS: Dict[str, Tuple[int, int]] = {
    "shouting": (+12, +6),
    "screaming": (+14, +8),
    "excited": (+9, +4),
    "energetic": (+8, +3),
    "explaining": (+0, +0),
    "raised": (+6, +5),
    "annoyed": (+5, -2),
    "scolding": (+9, -3),
    "sigh": (-10, -4),
    "whisper": (-8, -5),
    "happy": (+6, +3),
    "sad": (-9, -4),
    "shock": (+9, +6),
    "relief": (-4, +1),
    "chuckles": (+7, +4),
}

_STABILITY_VALUES: Dict[str, float] = {
    "creative": 0.0,
    "natural": 0.5,
    "robust": 1.0,
}

_ELONGATION_VOWELS = set("aeiouyáàảãạăắằẳẵặâấầẩẫậéèẻẽẹêếềểễệíìỉĩịóòỏõọôốồổỗộơớờởỡợúùủũụưứừửữựýỳỷỹỵ")


def strip_audio_tags(text: str) -> str:
    """Remove all `[tag]` emotion tags cleanly before Edge-TTS or visible subtitles."""
    cleaned = re.sub(r"\[[a-zA-Z_]{2,24}\]\s*", "", str(text or ""))
    return re.sub(r"\s+", " ", cleaned).strip()


def collapse_elongated_vietnamese(text: str) -> str:
    """Normalize intentional ElevenLabs elongation (`quáaa` -> `quá`, `nhấnnnn` -> `nhấn`) for Edge-TTS."""
    import unicodedata

    def _base_char(ch: str) -> str:
        nfd = unicodedata.normalize("NFD", ch.lower())
        return nfd[0] if nfd else ch.lower()

    s = str(text or "")
    # Pass 1: Collapse runs of 3+ identical characters (`nhấnnnn` -> `nhấn`, `Trờiii` -> `Trời`)
    s = re.sub(r"([A-Za-zÀ-ỹà-ỹ])\1{2,}", r"\1", s)
    # Pass 2: Collapse accented Vietnamese vowel + 2+ trailing copies of its base ASCII vowel (`quáaa` -> `quá`)
    out: List[str] = []
    i = 0
    while i < len(s):
        ch = s[i]
        base = _base_char(ch)
        if ch.isalpha() and i + 2 < len(s) and s[i + 1].lower() == base and s[i + 2].lower() == base:
            out.append(ch)
            i += 1
            while i < len(s) and s[i].lower() == base:
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


_DRAMATIC_PIVOT_RE = re.compile(
    r"(?i)(?=\b(?:ai ngờ|tự nhiên|đùng cái|nhưng mà|cuối cùng|hóa ra|thế là|vậy mà|ai dè)\b)"
)


def parse_edge_tts_tagged_segments(
    text: str,
    base_rate: str = "+4%",
    base_pitch: str = "+0Hz",
    dramatic_pacing: bool = True,
    is_adam: bool = False,
) -> List[Dict[str, Any]]:
    """
    Split text by inline `[tag]` markers AND Vietnamese dramatic storytelling pivots
    (`ai ngờ`, `tự nhiên`, `đùng cái`, `nhưng mà`, `cuối cùng`, `hóa ra`, `thế là`)
    into expressive Edge-TTS chunks with natural pause beats (`pauseBeforeMs`) and dynamic rate/pitch.
    """
    def _parse_pct(s: str) -> int:
        try:
            return int(re.sub(r"[^0-9+-]", "", s or "0"))
        except Exception:
            return 0

    def _parse_hz(s: str) -> int:
        try:
            return int(re.sub(r"[^0-9+-]", "", s or "0"))
        except Exception:
            return 0

    b_rate = _parse_pct(base_rate)
    b_pitch = _parse_hz(base_pitch)

    parts = re.split(r"(\[[a-zA-Z_]{2,24}\])", str(text or ""))
    cur_tag = ""
    segments: List[Dict[str, Any]] = []
    for part in parts:
        part_s = part.strip()
        if not part_s:
            continue
        m = re.match(r"^\[([a-zA-Z_]{2,24})\]$", part_s)
        if m:
            cur_tag = m.group(1).lower()
            continue
        clean_seg = collapse_elongated_vietnamese(strip_audio_tags(part_s))
        if not clean_seg:
            continue
        dr, dp = _TAG_PROSODY_DELTAS.get(cur_tag, (0, 0))

        # Split longer lines on Vietnamese dramatic pivot words for gripping storytelling rhythm
        sub_clauses: List[Tuple[str, bool]] = []
        if dramatic_pacing and len(clean_seg.split()) >= 7 and _DRAMATIC_PIVOT_RE.search(clean_seg):
            raw_splits = [c.strip(" ,;–—") for c in _DRAMATIC_PIVOT_RE.split(clean_seg) if c and c.strip(" ,;–—")]
            if len(raw_splits) >= 2:
                for ci, cl in enumerate(raw_splits):
                    sub_clauses.append((cl, ci > 0))
            else:
                sub_clauses.append((clean_seg, False))
        else:
            sub_clauses.append((clean_seg, False))

        for c_idx, (clause, is_pivot) in enumerate(sub_clauses):
            extra_r = 0
            extra_p = 0
            pause_ms = 0
            if is_pivot:
                pause_ms = 200 if is_adam else 155
                extra_r += 10 if is_adam else 6
                extra_p += 2
            elif is_adam and len(sub_clauses) > 1 and c_idx == 0:
                extra_r -= 3  # Measured suspenseful setup before twist
            if clause.endswith("!"):
                extra_r += 8 if is_adam else 4
                extra_p += 2
            elif clause.endswith("?"):
                extra_p += 4

            r_val = max(-25, min(35, b_rate + dr + extra_r))
            p_val = max(-15, min(15, b_pitch + dp + extra_p))
            segments.append(
                {
                    "text": clause,
                    "tag": cur_tag,
                    "rate": f"{r_val:+d}%",
                    "pitch": f"{p_val:+d}Hz",
                    "pauseBeforeMs": pause_ms if segments else 0,
                }
            )
    if not segments:
        fallback = collapse_elongated_vietnamese(strip_audio_tags(text)) or "Bình luận."
        segments.append(
            {"text": fallback, "tag": "", "rate": f"{b_rate:+d}%", "pitch": f"{b_pitch:+d}Hz", "pauseBeforeMs": 0}
        )
    return segments


def prepare_tts_input_text(text: str, provider: str) -> str:
    """
    Prepare exact payload sent to TTS provider:
      - `elevenlabs_v3`: KEEP `[tag]` and elongated emphasis untouched!
      - `edge_tts_expressive`: STRIP `[tag]` and collapse elongated letters so Edge-TTS reads cleanly!
    """
    if provider == "elevenlabs_v3":
        return str(text or "").strip() or "Bình luận."
    return collapse_elongated_vietnamese(strip_audio_tags(text)) or "Bình luận."


def measure_audio_duration_ms(audio_path: Path) -> int:
    """Measure exact audio duration in milliseconds via ffprobe, with mutagen/wave fallbacks."""
    if not audio_path.is_file():
        return 0
    ms = measure_wav_ms(audio_path)
    if ms > 0:
        return ms
    try:
        import mutagen

        mf = mutagen.File(str(audio_path))
        if mf is not None and mf.info is not None and mf.info.length > 0.01:
            return int(round(float(mf.info.length) * 1000.0))
    except Exception:
        pass
    return 0


def _decode_to_stereo_wav(src_path: Path, out_wav: Path, sr: int = SAMPLE_RATE) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not src_path.is_file():
        return False
    res = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src_path),
            "-ar",
            str(sr),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
        timeout=20,
    )
    return res.returncode == 0 and out_wav.is_file() and out_wav.stat().st_size > 128


def _synthesize_fallback_cadence_wav(text: str, out_wav: Path, sr: int = SAMPLE_RATE) -> Tuple[int, List[WordTiming]]:
    clean = strip_audio_tags(text)
    words = [w for w in re.split(r"\s+", clean) if w] or ["tin", "nhắn"]
    timings: List[WordTiming] = []
    chunks: List[np.ndarray] = [np.zeros(int(0.06 * sr), dtype=np.float32)]
    cursor_ms = 60

    for idx, w in enumerate(words):
        dur_ms = max(180, min(420, 120 + len(w) * 48))
        n = int(dur_ms * sr / 1000.0)
        t = np.linspace(0.0, dur_ms / 1000.0, n, endpoint=False)
        base_f = 195.0 + (idx % 4) * 18.0
        env = np.sin(np.pi * np.linspace(0.0, 1.0, n)) ** 0.7
        tone = 0.12 * (np.sin(2.0 * np.pi * base_f * t) + 0.35 * np.sin(2.0 * np.pi * base_f * 2.0 * t)) * env
        chunks.append(tone.astype(np.float32))
        timings.append(WordTiming(word=w, startMs=cursor_ms, endMs=cursor_ms + dur_ms))
        cursor_ms += dur_ms
        chunks.append(np.zeros(int(0.035 * sr), dtype=np.float32))
        cursor_ms += 35

    chunks.append(np.zeros(int(0.08 * sr), dtype=np.float32))
    mono = np.concatenate(chunks)
    pcm = np.stack([mono, mono], axis=-1)
    write_stereo_wav(out_wav, pcm, sr=sr)
    return int(round(len(mono) * 1000.0 / sr)), timings


def _concat_pcm_with_crossfade(chunks: List[np.ndarray], sr: int = SAMPLE_RATE, fade_ms: int = 15) -> np.ndarray:
    """Join multi-sentence TTS chunks using a buttery 15ms linear crossfade to eliminate clicks or breath breaks."""
    valid = [c for c in chunks if len(c) > 0]
    if not valid:
        return np.zeros((0, 2), dtype=np.float32)
    if len(valid) == 1:
        return valid[0]
    fade_n = max(4, int(round((fade_ms / 1000.0) * sr)))
    out = valid[0].copy()
    for nxt in valid[1:]:
        n_xf = min(fade_n, len(out) // 3, len(nxt) // 3)
        if n_xf >= 4:
            ramp_out = np.linspace(1.0, 0.0, n_xf, dtype=np.float32)[:, None]
            ramp_in = np.linspace(0.0, 1.0, n_xf, dtype=np.float32)[:, None]
            blended = out[-n_xf:] * ramp_out + nxt[:n_xf] * ramp_in
            out = np.concatenate([out[:-n_xf], blended, nxt[n_xf:]], axis=0)
        else:
            out = np.concatenate([out, nxt], axis=0)
    return out


def _split_long_text_by_sentences(text: str, max_chars: int = 215) -> List[str]:
    """Keep short comments (<220 chars) completely intact in 1 smooth breath; split only long blocks at `.!?\\n`."""
    s = (text or "").strip()
    if len(s) <= max_chars:
        return [s] if s else []
    sentences = [p.strip() for p in re.split(r"(?<=[.!?\n])\s+", s) if p.strip()]
    grouped: List[str] = []
    buf = ""
    for sent in sentences:
        if not buf:
            buf = sent
        elif len(buf) + 1 + len(sent) <= max_chars:
            buf = f"{buf} {sent}"
        else:
            grouped.append(buf)
            buf = sent
    if buf:
        grouped.append(buf)
    return grouped or [s]


def _fill_proportional_word_timings(text: str, duration_ms: int) -> List[WordTiming]:
    clean = strip_audio_tags(text)
    words = [w for w in re.split(r"\s+", clean) if w]
    if not words or duration_ms <= 0:
        return []
    weights = [max(1, len(re.sub(r"[^0-9A-Za-zÀ-ỹ]", "", w)) or 1) for w in words]
    total_w = float(sum(weights))
    start_pad = min(40, int(duration_ms * 0.03))
    usable = max(80, duration_ms - start_pad * 2)
    cursor = float(start_pad)
    out: List[WordTiming] = []
    for w, wt in zip(words, weights):
        span = usable * (wt / total_w)
        s_ms = int(round(cursor))
        e_ms = int(round(cursor + span))
        out.append(WordTiming(word=w, startMs=s_ms, endMs=max(s_ms + 35, e_ms)))
        cursor += span
    return out


async def _edge_tts_synthesize_single(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    out_mp3: Path,
) -> Tuple[bool, List[WordTiming]]:
    """Synthesize a single clean text block with Edge-TTS + WordBoundary capture."""
    import edge_tts

    for attempt in range(3):
        if attempt > 0:
            await asyncio.sleep(0.35 * attempt + random.uniform(0.05, 0.2))
        try:
            kwargs: Dict[str, Any] = {"boundary": "WordBoundary"}
            if rate and rate != "+0%":
                kwargs["rate"] = rate
            if pitch and pitch != "+0Hz":
                kwargs["pitch"] = pitch

            comm = edge_tts.Communicate(text=text, voice=voice, **kwargs)
            audio_buf = bytearray()
            boundaries: List[WordTiming] = []

            async def _collect():
                async for ch in comm.stream():
                    ctype = ch.get("type")
                    if ctype == "audio":
                        audio_buf.extend(ch["data"])
                    elif ctype in ("WordBoundary", "SentenceBoundary"):
                        w_txt = str(ch.get("text") or "").strip()
                        if w_txt:
                            s_ms = int(round(float(ch.get("offset") or 0) / 10_000.0))
                            d_ms = max(40, int(round(float(ch.get("duration") or 0) / 10_000.0)))
                            boundaries.append(WordTiming(word=w_txt, startMs=s_ms, endMs=s_ms + d_ms))

            await asyncio.wait_for(_collect(), timeout=22.0)
            if len(audio_buf) >= 512:
                out_mp3.write_bytes(bytes(audio_buf))
                return True, boundaries
        except Exception:
            continue
    return False, []


def _parse_eleven_alignment_words(
    full_text: str,
    alignment: Dict[str, Any],
) -> List[WordTiming]:
    """Convert ElevenLabs character-level alignment into WordTiming while skipping `[tag]` markers."""
    chars = alignment.get("characters") or []
    starts = alignment.get("character_start_times_seconds") or []
    ends = alignment.get("character_end_times_seconds") or []
    if not chars or len(chars) != len(starts) or len(chars) != len(ends):
        return []

    words: List[WordTiming] = []
    cur_word: List[str] = []
    w_start_ms: Optional[int] = None
    w_end_ms: int = 0
    in_tag = False

    for ch, s_sec, e_sec in zip(chars, starts, ends):
        if ch == "[":
            if cur_word and w_start_ms is not None:
                words.append(WordTiming(word="".join(cur_word), startMs=w_start_ms, endMs=max(w_start_ms + 30, w_end_ms)))
                cur_word = []
                w_start_ms = None
            in_tag = True
            continue
        if ch == "]":
            in_tag = False
            continue
        if in_tag:
            continue
        if ch.isspace():
            if cur_word and w_start_ms is not None:
                words.append(WordTiming(word="".join(cur_word), startMs=w_start_ms, endMs=max(w_start_ms + 30, w_end_ms)))
                cur_word = []
                w_start_ms = None
        else:
            ms_s = int(round(float(s_sec) * 1000.0))
            ms_e = int(round(float(e_sec) * 1000.0))
            if w_start_ms is None:
                w_start_ms = ms_s
            cur_word.append(ch)
            w_end_ms = max(w_end_ms, ms_e)

    if cur_word and w_start_ms is not None:
        words.append(WordTiming(word="".join(cur_word), startMs=w_start_ms, endMs=max(w_start_ms + 30, w_end_ms)))
    return words


async def fetch_elevenlabs_voices(
    api_key: str,
    base_url: str = "https://api.elevenlabs.io",
) -> List[ElevenVoiceInfo]:
    """Fetch voices dynamically from ElevenLabs or custom proxy (e.g., GenMax) `/v1/voices`."""
    clean_base = (base_url or "https://api.elevenlabs.io").strip().rstrip("/")
    headers = {"xi-api-key": api_key.strip(), "Accept": "application/json"}
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{clean_base}/v1/voices", headers=headers)
        if resp.status_code != 200:
            raise RuntimeError(f"ElevenLabs API trả mã {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        voices_raw = data.get("voices") or []
        out: List[ElevenVoiceInfo] = []
        for v in voices_raw:
            vid = str(v.get("voice_id") or "").strip()
            if not vid:
                continue
            labels = {str(k): str(val) for k, val in (v.get("labels") or {}).items()}
            out.append(
                ElevenVoiceInfo(
                    voiceId=vid,
                    name=str(v.get("name") or vid),
                    category=str(v.get("category") or "custom"),
                    labels=labels,
                    previewUrl=v.get("preview_url"),
                )
            )
        return out


def build_elevenlabs_payload(text_with_tags: str, voice_id: str, cfg: TTSEngineConfig) -> Dict[str, Any]:
    """Build ElevenLabs v3 / multilingual_v2 request payload with dedicated expressive Adam settings."""
    from .schemas import ADAM_ELEVEN_VOICE_ID

    model_id = cfg.elevenModelId or "eleven_v3"
    is_adam = voice_id == ADAM_ELEVEN_VOICE_ID

    if is_adam and model_id == "eleven_multilingual_v2":
        voice_settings: Dict[str, Any] = {
            "stability": 0.35,
            "similarity_boost": 0.80,
            "style": 0.68,
            "use_speaker_boost": True,
        }
    elif is_adam:
        voice_settings = {
            "stability": _STABILITY_VALUES.get(cfg.stabilityMode, 0.0),
            "similarity_boost": 0.80,
            "use_speaker_boost": True,
            "speed": 1.0,
        }
    else:
        voice_settings = {
            "stability": _STABILITY_VALUES.get(cfg.stabilityMode, 0.0),
            "similarity_boost": 0.78,
            "speed": 1.0,
        }

    return {
        "text": text_with_tags,
        "model_id": model_id,
        "voice_settings": voice_settings,
    }


async def _elevenlabs_synthesize(
    text_with_tags: str,
    voice_id: str,
    cfg: TTSEngineConfig,
    out_audio: Path,
) -> Tuple[bool, List[WordTiming]]:
    """Call ElevenLabs v3 / multilingual_v2 (or custom proxy baseUrl) keeping inline `[tag]` & Adam expressive tuning."""
    api_key = (cfg.elevenApiKey or os.getenv("ELEVENLABS_API_KEY") or "").strip()
    if not api_key:
        return False, []
    if not voice_id or voice_id.endswith("Neural"):
        return False, []

    base = (cfg.elevenBaseUrl or "https://api.elevenlabs.io").strip().rstrip("/")
    payload = build_elevenlabs_payload(text_with_tags, voice_id, cfg)
    headers = {"xi-api-key": api_key, "Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=35.0) as client:
            # 1. Try `/with-timestamps` first for exact subtitle alignment
            resp = await client.post(
                f"{base}/v1/text-to-speech/{voice_id}/with-timestamps",
                headers=headers,
                json=payload,
            )
            if resp.status_code == 200:
                ct = resp.headers.get("content-type", "")
                if "application/json" in ct:
                    j = resp.json()
                    b64 = j.get("audio_base64")
                    if b64:
                        out_audio.write_bytes(base64.b64decode(b64))
                        align = j.get("alignment") or j.get("normalized_alignment") or {}
                        wt = _parse_eleven_alignment_words(text_with_tags, align)
                        return True, wt
                elif len(resp.content) > 512:
                    out_audio.write_bytes(resp.content)
                    return True, []

            # 2. Fallback to standard `/v1/text-to-speech/{voice_id}` MP3 stream
            resp2 = await client.post(
                f"{base}/v1/text-to-speech/{voice_id}",
                headers={**headers, "Accept": "audio/mpeg"},
                json=payload,
            )
            if resp2.status_code == 200 and len(resp2.content) > 512:
                out_audio.write_bytes(resp2.content)
                return True, []
    except Exception:
        pass
    return False, []


def _pick_eleven_voice_id(item: ThreadsItem, cfg: TTSEngineConfig, item_index: int = 0) -> str:
    if item.voiceProfile.voiceId and not item.voiceProfile.voiceId.endswith("Neural"):
        return item.voiceProfile.voiceId
    male_pool = [v.strip() for v in (getattr(cfg, "maleVoiceIds", None) or []) if v and v.strip()]
    if not male_pool and cfg.maleVoiceId and cfg.maleVoiceId.strip():
        male_pool = [cfg.maleVoiceId.strip()]
    female_pool = [v.strip() for v in (getattr(cfg, "femaleVoiceIds", None) or []) if v and v.strip()]
    if not female_pool and cfg.femaleVoiceId and cfg.femaleVoiceId.strip():
        female_pool = [cfg.femaleVoiceId.strip()]

    if item.gender == "male":
        if male_pool:
            return male_pool[item_index % len(male_pool)]
        if female_pool:
            return female_pool[item_index % len(female_pool)]
        default_males = ["ErXwobaYiN019PkySvjV", "TxGEqnHWrfWFTfGW9XjX", "VR6AewLTigWG4xSOukaG"]
        return default_males[item_index % len(default_males)]

    if female_pool:
        return female_pool[item_index % len(female_pool)]
    if male_pool:
        return male_pool[item_index % len(male_pool)]
    default_females = ["21m00Tcm4TlvDq8ikWAM", "EXAVITQu4vr4xnSDxMaL", "MF3mGyEYCl7XYWbV9V6O"]
    return default_females[item_index % len(default_females)]


async def synthesize_item_tts(
    item: ThreadsItem,
    work_dir: Path,
    item_index: int,
    sample_rate: int = SAMPLE_RATE,
    tts_config: Optional[TTSEngineConfig] = None,
) -> Tuple[Path, int, str]:
    """
    Synthesize Dual-Engine TTS (ElevenLabs v3 keeping `[tag]` OR Edge-TTS stripping `[tag]`
    with multi-segment expressive prosody) -> apply CapCut post-processing (`smart_trim_silence`,
    pitch-preserving `atempo`, manual trim/cutRanges, and exact `wordTimings` remapping).
    """
    ensure_threads_directories()
    TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    cfg = tts_config or TTSEngineConfig()
    raw_tts_text = (item.ttsText or item.displayText or "").strip() or "Bình luận."
    vp = item.voiceProfile

    cuts_sig = json.dumps(item.cutRanges or [])
    vp_persona = getattr(vp, "personaId", "custom") or "custom"
    vp_eq = getattr(vp, "eqPreset", "neutral") or "neutral"
    vp_pf = float(getattr(vp, "pitchFactor", 1.0) or 1.0)
    el_vid = _pick_eleven_voice_id(item, cfg, item_index=item_index) if cfg.provider == "elevenlabs_v3" else ""
    sig = hashlib.sha1(
        f"{raw_tts_text}|{cfg.provider}|{vp.voiceId}|{vp.rate}|{vp.pitch}|{vp_persona}|{vp_eq}|{vp_pf:.3f}|{el_vid}|{cfg.elevenModelId}|{cfg.stabilityMode}|{cfg.postSpeed:.3f}|{cfg.smartTrimSilence}|{item.trimStartMs}|{item.trimEndMs}|{cuts_sig}|{sample_rate}".encode(
            "utf-8"
        )
    ).hexdigest()[:18]

    cached_final_wav = TTS_CACHE_DIR / f"tts_v2_{sig}.wav"
    cached_meta = TTS_CACHE_DIR / f"tts_v2_{sig}.json"

    if cached_final_wav.is_file() and cached_meta.is_file():
        try:
            meta = json.loads(cached_meta.read_text(encoding="utf-8"))
            cached_eng = str(meta.get("engine") or "")
            allow_synth_cache = bool(os.getenv("THREADS_DISABLE_MAC_SAY"))
            dur_ms = int(meta.get("durationMs") or measure_audio_duration_ms(cached_final_wav))
            if (
                dur_ms > 180
                and (allow_synth_cache or cached_eng != "synthetic_offline_fallback")
                and verify_audio_audible(cached_final_wav, min_max_db=-52.0, min_duration_sec=0.18)["audible"]
            ):
                timings = [WordTiming(**wt) for wt in (meta.get("wordTimings") or [])]
                item.audioDurationMs = dur_ms
                item.wordTimings = timings or _fill_proportional_word_timings(raw_tts_text, dur_ms)
                item.waveformPeaks = list(meta.get("waveformPeaks") or [])
                return cached_final_wav, dur_ms, str(cached_eng or cfg.provider)
        except Exception:
            pass

    raw_wav = work_dir / f"raw_{item_index:02d}_{sig}.wav"
    raw_timings: List[WordTiming] = []
    engine_used = cfg.provider
    synth_ok = False

    # 1A. ElevenLabs v3 path (keeps `[tag]` and elongated vowels intact)
    if cfg.provider == "elevenlabs_v3":
        el_mp3 = work_dir / f"el_{item_index:02d}_{sig}.mp3"
        el_text = prepare_tts_input_text(raw_tts_text, "elevenlabs_v3")
        ok_el, el_wt = await _elevenlabs_synthesize(el_text, el_vid, cfg, el_mp3)
        if ok_el and _decode_to_stereo_wav(el_mp3, raw_wav, sr=sample_rate):
            if verify_audio_audible(raw_wav, min_max_db=-55.0, min_duration_sec=0.18)["audible"]:
                synth_ok = True
                dur_raw = measure_audio_duration_ms(raw_wav)
                raw_timings = el_wt if len(el_wt) >= 1 else _fill_proportional_word_timings(raw_tts_text, dur_raw)
                engine_used = "elevenlabs_v3"

    # 1B. Edge-TTS Expressive Smooth Continuous Path (NO choppy micro-slicing on comments < 220 chars!)
    if not synth_ok:
        is_adam_persona = (vp_persona in ("adam_viral_free", "adam_eleven_viral") or vp_eq == "adam_narrator")
        if is_adam_persona and not vp.voiceId.endswith("Neural"):
            vp_eq = "adam_narrator"
            vp_pf = 0.93
        edge_voice = (
            vp.voiceId
            if vp.voiceId.endswith("Neural")
            else ("vi-VN-NamMinhNeural" if (is_adam_persona or item.gender == "male") else "vi-VN-HoaiMyNeural")
        )
        stripped_for_len = collapse_elongated_vietnamese(strip_audio_tags(raw_tts_text)).strip()
        all_tags_found = re.findall(r"\[([a-zA-Z_]{2,24})\]", raw_tts_text)
        has_mid_tags = len(all_tags_found) > 1 or (
            len(all_tags_found) == 1 and not raw_tts_text.lstrip().startswith("[")
        )
        # Keep short comments (<220 chars) with <=1 leading tag as ONE continuous smooth Edge-TTS utterance!
        if len(stripped_for_len) < 220 and not has_mid_tags:
            lead_tag = all_tags_found[0].lower() if all_tags_found else ""
            dr, dp = _TAG_PROSODY_DELTAS.get(lead_tag, (0, 0))
            try:
                br = int(re.sub(r"[^0-9+-]", "", vp.rate or "0"))
            except Exception:
                br = 0
            try:
                bp = int(re.sub(r"[^0-9+-]", "", vp.pitch or "0"))
            except Exception:
                bp = 0
            tagged_segs = [
                {
                    "text": stripped_for_len or "Bình luận.",
                    "tag": lead_tag,
                    "rate": f"{max(-20, min(35, br + dr)):+d}%",
                    "pitch": f"{max(-12, min(12, bp + dp)):+d}Hz",
                    "pauseBeforeMs": 0,
                }
            ]
        else:
            raw_tagged = parse_edge_tts_tagged_segments(
                raw_tts_text,
                base_rate=vp.rate,
                base_pitch=vp.pitch,
                dramatic_pacing=bool(getattr(cfg, "dramaticPacing", True)),
                is_adam=is_adam_persona,
            )
            tagged_segs = []
            for seg in raw_tagged:
                for sub_i, sub_txt in enumerate(_split_long_text_by_sentences(str(seg["text"]), max_chars=215)):
                    tagged_segs.append(
                        {
                            **seg,
                            "text": sub_txt,
                            "pauseBeforeMs": seg.get("pauseBeforeMs", 0) if sub_i == 0 else 0,
                        }
                    )

        seg_pcms: List[np.ndarray] = []
        acc_timings: List[WordTiming] = []
        cursor_ms = 0
        all_segs_ok = True

        for s_idx, seg in enumerate(tagged_segs):
            pause_before = int(seg.get("pauseBeforeMs") or 0)
            if pause_before > 0 and s_idx > 0:
                pause_arr = np.zeros((int(round(pause_before / 1000.0 * sample_rate)), 2), dtype=np.float32)
                seg_pcms.append(pause_arr)
                cursor_ms += pause_before

            seg_mp3 = work_dir / f"edge_{item_index:02d}_{s_idx}_{sig}.mp3"
            seg_wav = work_dir / f"edge_{item_index:02d}_{s_idx}_{sig}.wav"
            ok_s, boundaries = await _edge_tts_synthesize_single(
                text=str(seg["text"]),
                voice=edge_voice,
                rate=str(seg["rate"]),
                pitch=str(seg["pitch"]),
                out_mp3=seg_mp3,
            )
            if not ok_s or not _decode_to_stereo_wav(seg_mp3, seg_wav, sr=sample_rate):
                all_segs_ok = False
                break
            pcm_s, sr_s = read_stereo_f32(seg_wav)
            seg_dur_ms = int(round(len(pcm_s) * 1000.0 / sr_s))
            seg_pcms.append(pcm_s)
            local_wt = boundaries if len(boundaries) >= 1 else _fill_proportional_word_timings(str(seg["text"]), seg_dur_ms)
            for wt in local_wt:
                acc_timings.append(
                    WordTiming(word=wt.word, startMs=cursor_ms + wt.startMs, endMs=cursor_ms + wt.endMs)
                )
            cursor_ms += seg_dur_ms

        if all_segs_ok and seg_pcms:
            combined = _concat_pcm_with_crossfade(seg_pcms, sr=sample_rate, fade_ms=15)
            write_stereo_wav(raw_wav, combined, sr=sample_rate)
            if verify_audio_audible(raw_wav, min_max_db=-55.0, min_duration_sec=0.18)["audible"]:
                raw_timings = acc_timings
                engine_used = "adam_viral_free" if is_adam_persona else "edge_tts_expressive"
                synth_ok = True

        # V6 Chốt 1 Clean Retry: if Edge-TTS failed or returned silent audio, retry ONCE with clean neutral settings
        if not synth_ok:
            retry_text = collapse_elongated_vietnamese(strip_audio_tags(raw_tts_text)).strip() or "Bình luận."
            retry_mp3 = work_dir / f"edge_retry_{item_index:02d}_{sig}.mp3"
            ok_r, r_bounds = await _edge_tts_synthesize_single(
                text=retry_text,
                voice=edge_voice,
                rate="+0%",
                pitch="+0Hz",
                out_mp3=retry_mp3,
            )
            if (
                ok_r
                and _decode_to_stereo_wav(retry_mp3, raw_wav, sr=sample_rate)
                and verify_audio_audible(raw_wav, min_max_db=-55.0, min_duration_sec=0.18)["audible"]
            ):
                dur_r = measure_audio_duration_ms(raw_wav)
                raw_timings = r_bounds if len(r_bounds) >= 1 else _fill_proportional_word_timings(retry_text, dur_r)
                engine_used = "edge_tts_clean_retry"
                synth_ok = True

    # 1C. Offline fallbacks (macOS `say` Linh or synthetic cadence for CI)
    if not synth_ok:
        clean_fallback_text = prepare_tts_input_text(raw_tts_text, "edge_tts_expressive")
        mac_say_ok = False
        if platform.system() == "Darwin" and shutil.which("say") and not os.getenv("THREADS_DISABLE_MAC_SAY"):
            aiff_tmp = work_dir / f"say_{item_index:02d}_{sig}.aiff"
            try:
                res = subprocess.run(
                    ["say", "-v", "Linh", "-o", str(aiff_tmp), clean_fallback_text],
                    capture_output=True,
                    timeout=18,
                )
                if res.returncode == 0 and _decode_to_stereo_wav(aiff_tmp, raw_wav, sr=sample_rate):
                    mac_say_ok = True
            except Exception:
                mac_say_ok = False
        if mac_say_ok:
            engine_used = "macos_say_offline_fallback"
            raw_timings = _fill_proportional_word_timings(clean_fallback_text, measure_audio_duration_ms(raw_wav))
        else:
            engine_used = "synthetic_offline_fallback"
            dur_syn, raw_timings = _synthesize_fallback_cadence_wav(clean_fallback_text, raw_wav, sr=sample_rate)

    # 2. CapCut Post-Processing (NEVER cache synthetic fallback into shared TTS_CACHE_DIR!)
    target_out_wav = cached_final_wav if engine_used != "synthetic_offline_fallback" else (work_dir / f"syn_{item_index:02d}_{sig}.wav")
    final_ms, final_timings, peaks = postprocess_tts_audio(
        raw_wav=raw_wav,
        final_wav=target_out_wav,
        word_timings=raw_timings,
        smart_trim=cfg.smartTrimSilence,
        post_speed=cfg.postSpeed,
        trim_start_ms=item.trimStartMs,
        trim_end_ms=item.trimEndMs,
        cut_ranges=item.cutRanges,
        eq_preset=vp_eq,
        pitch_factor=vp_pf,
        work_dir=work_dir,
    )

    # V6 Chốt 1 Final Audibility Recovery: if post-processing produced silence, preserve raw audible TTS!
    qa_final = verify_audio_audible(target_out_wav, min_max_db=-55.0, min_duration_sec=0.18)
    if not qa_final["audible"]:
        qa_raw = verify_audio_audible(raw_wav, min_max_db=-55.0, min_duration_sec=0.18)
        if qa_raw["audible"]:
            shutil.copy2(raw_wav, target_out_wav)
            final_ms = measure_audio_duration_ms(target_out_wav)
            final_timings = raw_timings or _fill_proportional_word_timings(raw_tts_text, final_ms)
        else:
            final_ms, final_timings = _synthesize_fallback_cadence_wav(raw_tts_text, target_out_wav, sr=sample_rate)
            engine_used = "synthetic_offline_fallback"

    if not final_timings:
        final_timings = _fill_proportional_word_timings(raw_tts_text, final_ms)

    item.audioDurationMs = final_ms
    item.wordTimings = final_timings
    item.waveformPeaks = peaks

    if target_out_wav == cached_final_wav:
        try:
            cached_meta.write_text(
                json.dumps(
                    {
                        "durationMs": final_ms,
                        "engine": engine_used,
                        "wordTimings": [wt.model_dump() for wt in final_timings],
                        "waveformPeaks": peaks,
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    return target_out_wav, final_ms, engine_used


async def synthesize_all_items(
    items: List[ThreadsItem],
    work_dir: Path,
    sample_rate: int = SAMPLE_RATE,
    on_progress=None,
    tts_config: Optional[TTSEngineConfig] = None,
) -> Tuple[List[Tuple[ThreadsItem, Path, int]], Dict[str, Any]]:
    results: List[Tuple[ThreadsItem, Path, int]] = []
    engines: List[str] = []
    enabled_items = [it for it in items if it.enabled]

    for idx, item in enumerate(enabled_items):
        wav_path, dur_ms, eng = await synthesize_item_tts(
            item=item,
            work_dir=work_dir,
            item_index=idx,
            sample_rate=sample_rate,
            tts_config=tts_config,
        )
        results.append((item, wav_path, dur_ms))
        engines.append(eng)
        if on_progress is not None:
            on_progress(idx + 1, len(enabled_items))
        if idx < len(enabled_items) - 1:
            await asyncio.sleep(0.12)

    meta = {
        "enginesUsed": sorted(set(engines)),
        "edgeTtsCount": sum(1 for e in engines if e.startswith("edge_tts")),
        "elevenLabsCount": sum(1 for e in engines if e.startswith("elevenlabs")),
        "totalItems": len(enabled_items),
    }
    return results, meta
