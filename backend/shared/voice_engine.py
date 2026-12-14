"""
Unified Voice Engine (V6) — Single source of truth shared by BOTH:
  - Threads Reader Studio (`/api/v1/threads/*`)
  - 2.5D Story Studio / Director Engine V2 (`/api/v1/director/*`)

Unifies:
  - 12 Expressive Personas (including 🔥 Adam Free & ElevenLabs `pNInz6obpgDQGcFmaJgB`)
  - 15 Emotion Audio Tags (`[shock]`, `[chuckles]`, `[whisper]`, ...)
  - Vietnamese Slang / Address / Phonetics Normalization
  - Dual-Provider TTS (`edge_tts_expressive` smooth continuous + `elevenlabs_v3` / GenMax proxy)
  - CapCut Audio Post-Processing (`postSpeed`, `smartTrimSilence`, Persona EQ, `-15 LUFS`)
  - Global persistent config synced at `assets/voice_settings.json`
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

import numpy as np
from pydantic import BaseModel, Field

from backend.threads_studio.audio_postprocess import (
    SAMPLE_RATE as THREADS_SAMPLE_RATE,
    measure_wav_ms,
    read_stereo_f32,
    verify_audio_audible,
)
from backend.threads_studio.paths import ASSETS_DIR, TTS_PREVIEW_DIR, ensure_threads_directories
from backend.threads_studio.planner import (
    ADAM_ELEVEN_PROFILE,
    ADAM_FREE_PROFILE,
    ALL_VOICE_PERSONAS,
    EMOTION_TAGS,
    OP_VOICE_PROFILE,
    normalize_vietnamese_for_tts,
)
from backend.threads_studio.schemas import (
    ADAM_ELEVEN_VOICE_ID,
    ElevenStabilityMode,
    TTSEngineConfig,
    TTSProviderType,
    ThreadsItem,
    VoiceProfile,
)
from backend.threads_studio.tts_sync import (
    fetch_elevenlabs_voices,
    prepare_tts_input_text,
    synthesize_item_tts,
)

VOICE_SETTINGS_FILE = ASSETS_DIR / "voice_settings.json"


class UnifiedVoiceConfig(BaseModel):
    provider: TTSProviderType = "edge_tts_expressive"
    defaultPersonaId: str = "adam_viral_free"
    defaultVoiceId: str = "vi-VN-NamMinhNeural"
    elevenApiKey: Optional[str] = None
    elevenBaseUrl: str = "https://api.elevenlabs.io"
    elevenModelId: str = "eleven_v3"
    stabilityMode: ElevenStabilityMode = "creative"
    maleVoiceId: Optional[str] = None
    femaleVoiceId: Optional[str] = None
    maleVoiceIds: List[str] = Field(default_factory=list)
    femaleVoiceIds: List[str] = Field(default_factory=list)
    postSpeed: float = Field(default=1.18, ge=0.80, le=1.40)
    smartTrimSilence: bool = True
    autoProsodyTags: bool = True
    autoElongateEmphasis: bool = False
    dramaticPacing: bool = True
    customPronunciationDict: Dict[str, str] = Field(default_factory=dict)


def get_unified_personas() -> List[VoiceProfile]:
    """Return the canonical 12-persona catalog shared across Threads Studio & 2.5D Story Studio."""
    seen: set[str] = set()
    ordered: List[VoiceProfile] = []
    for vp in [ADAM_FREE_PROFILE, ADAM_ELEVEN_PROFILE, OP_VOICE_PROFILE, *ALL_VOICE_PERSONAS]:
        key = str(vp.personaId or vp.label)
        if key in seen:
            continue
        seen.add(key)
        ordered.append(vp)
    return ordered[:12]


def get_unified_emotion_tags() -> Dict[str, str]:
    """Return the canonical 15 Emotion Audio Tags shared across both studios."""
    return dict(EMOTION_TAGS)


def get_persona_by_id(persona_id: Optional[str]) -> Optional[VoiceProfile]:
    if not persona_id:
        return None
    pid = str(persona_id).strip()
    for vp in get_unified_personas():
        if vp.personaId == pid or vp.voiceId == pid:
            return vp.model_copy(deep=True)
    return None


def resolve_persona_for_voice(
    persona_id: Optional[str] = None,
    voice_id: Optional[str] = None,
) -> VoiceProfile:
    """Resolve persona by explicit `persona_id`, falling back to matching `voice_id` or Adam Free."""
    if persona_id:
        found = get_persona_by_id(persona_id)
        if found is not None:
            return found
    if voice_id:
        vid = str(voice_id).strip()
        if vid == ADAM_ELEVEN_VOICE_ID:
            return ADAM_ELEVEN_PROFILE.model_copy(deep=True)
        for vp in get_unified_personas():
            if vp.personaId == vid:
                return vp.model_copy(deep=True)
        if vid == "vi-VN-HoaiMyNeural":
            return OP_VOICE_PROFILE.model_copy(deep=True)
        if vid == "vi-VN-NamMinhNeural":
            return VoiceProfile(
                voiceId="vi-VN-NamMinhNeural",
                rate="+2%",
                pitch="+0Hz",
                label="Nam Minh · Kể chuyện (Nam)",
                personaId="male_chill",
                eqPreset="warm_story",
                pitchFactor=1.0,
            )
    return ADAM_FREE_PROFILE.model_copy(deep=True)


def load_unified_voice_config() -> UnifiedVoiceConfig:
    """Load persistent global voice settings from `assets/voice_settings.json`."""
    ensure_threads_directories()
    if VOICE_SETTINGS_FILE.is_file():
        try:
            raw = json.loads(VOICE_SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return UnifiedVoiceConfig(**raw)
        except Exception:
            pass
    return UnifiedVoiceConfig()


def save_unified_voice_config(cfg: UnifiedVoiceConfig) -> UnifiedVoiceConfig:
    """Persist global voice settings to `assets/voice_settings.json` so Threads & 2.5D stay synced."""
    ensure_threads_directories()
    cleaned = UnifiedVoiceConfig(**cfg.model_dump())
    # Keep defaultVoiceId aligned with defaultPersonaId when valid
    p = get_persona_by_id(cleaned.defaultPersonaId)
    if p is not None and p.voiceId:
        cleaned.defaultVoiceId = p.voiceId
    VOICE_SETTINGS_FILE.write_text(
        json.dumps(cleaned.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return cleaned


def to_threads_tts_config(
    unified: Optional[UnifiedVoiceConfig] = None,
    override: Optional[TTSEngineConfig] = None,
) -> TTSEngineConfig:
    """Merge persisted global UnifiedVoiceConfig with optional per-request TTSEngineConfig override."""
    base = unified or load_unified_voice_config()
    if override is None:
        return TTSEngineConfig(
            provider=base.provider,
            elevenApiKey=base.elevenApiKey,
            elevenBaseUrl=base.elevenBaseUrl,
            elevenModelId=base.elevenModelId,
            stabilityMode=base.stabilityMode,
            maleVoiceId=base.maleVoiceId,
            femaleVoiceId=base.femaleVoiceId,
            maleVoiceIds=list(base.maleVoiceIds or []),
            femaleVoiceIds=list(base.femaleVoiceIds or []),
            postSpeed=base.postSpeed,
            smartTrimSilence=base.smartTrimSilence,
            autoProsodyTags=base.autoProsodyTags,
            autoElongateEmphasis=base.autoElongateEmphasis,
            dramaticPacing=base.dramaticPacing,
            customPronunciationDict=dict(base.customPronunciationDict or {}),
        )
    # Fill unset API key / custom dictionary from global synced voice config
    merged = override.model_copy(deep=True)
    if not merged.elevenApiKey and base.elevenApiKey:
        merged.elevenApiKey = base.elevenApiKey
    if not merged.customPronunciationDict and base.customPronunciationDict:
        merged.customPronunciationDict = dict(base.customPronunciationDict)
    return merged


# V4.5 Built-in International Proper-Noun Phonetics Dictionary (TTS-ONLY! Subtitles keep pristine original spelling!)
BUILTIN_PROPER_NOUN_PHONETICS: Dict[str, str] = {
    "Victor Lustig": "Vích-to Lu-stích",
    "Victor": "Vích-to",
    "Lustig": "Lu-stích",
    "Al Capone": "An Ca-pôn",
    "Sherlock Holmes": "Sơ-lốc Hôm",
    "New York": "Niu Y-oóc",
    "Eiffel": "Ép-phen",
    "Poisson": "Poa-xông",
    "Paris": "Pa-ri",
    "Vienna": "Vi-ên",
    "London": "Luân Đôn",
    "Titanic": "Ti-ta-ních",
    "Einstein": "Anh-xtanh",
    "Newton": "Niu-tơn",
    "Tesla": "Tét-xla",
    "Napoleon": "Na-pô-lê-ông",
    "Mozart": "Mô-da",
    "Beethoven": "Bét-tô-ven",
    "Shakespeare": "Sếch-xpia",
    "Washington": "Oa-sinh-tơn",
    "Hollywood": "Hô-li-út",
    "Google": "Gu-gồ",
    "YouTube": "Diu-túp",
}


def apply_proper_noun_phonetics(
    text: str,
    custom_dict: Optional[Dict[str, str]] = None,
) -> str:
    """
    Replaces known foreign proper nouns with natural Vietnamese TTS phonetic spellings
    (with user `custom_dict` entries taking priority over built-in defaults).
    Strictly used ONLY for TTS synthesis — original subtitle text remains completely untouched!
    """
    out = str(text or "")
    if not out:
        return out
    merged: Dict[str, str] = {**BUILTIN_PROPER_NOUN_PHONETICS}
    if custom_dict:
        for k, v in custom_dict.items():
            if str(k or "").strip() and str(v or "").strip():
                merged[str(k).strip()] = str(v).strip()
    # Apply longest keys first so multi-word names ("Victor Lustig") match before single words
    for src in sorted(merged.keys(), key=len, reverse=True):
        dst = merged[src]
        pattern = re.compile(rf"(?<!\w){re.escape(src)}(?!\w)", flags=re.IGNORECASE)
        out = pattern.sub(dst, out)
    return out


def normalize_vietnamese_for_unified_tts(
    text: str,
    custom_dict: Optional[Dict[str, str]] = None,
) -> str:
    """Normalize Vietnamese slang, addresses, dates, and international proper-noun phonetics for TTS."""
    # Run general Vietnamese normalizer first without custom_dict, then apply unified longest-match
    # proper-noun + custom_dict phonetics so hyphenated Vietnamese syllables ("Vích-to Lu-stích",
    # "Ép-phen", "Poa-xông", "Pa-ri", "Vi-ên") stay crisp and intact for Neural TTS!
    base = normalize_vietnamese_for_tts(text, extra_dict=None)
    return apply_proper_noun_phonetics(base, custom_dict=custom_dict)


def _resample_mono_f32(pcm_mono: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr == dst_sr or len(pcm_mono) == 0:
        return pcm_mono.astype(np.float32)
    dst_len = max(1, int(round(len(pcm_mono) * float(dst_sr) / float(src_sr))))
    x_old = np.linspace(0.0, 1.0, len(pcm_mono), endpoint=False)
    x_new = np.linspace(0.0, 1.0, dst_len, endpoint=False)
    return np.interp(x_new, x_old, pcm_mono).astype(np.float32)


async def synthesize_unified_speech_pcm(
    text: str,
    persona_id: Optional[str] = None,
    voice_id: Optional[str] = None,
    sample_rate: int = 48000,
    config_override: Optional[UnifiedVoiceConfig] = None,
    pacing_mode: str = "fast_viral",
    work_dir: Optional[Path] = None,
) -> Tuple[np.ndarray, int, str, str]:
    """
    Synthesize one Vietnamese narration/dialogue clip through the Unified Voice Engine
    (ElevenLabs v3 / GenMax OR Edge-TTS Expressive + Persona EQ + CapCut speed/trim + Audible Gate)
    and return `(mono_f32_pcm, duration_ms, engine_used, effective_voice_id)`.
    """
    cfg = config_override or load_unified_voice_config()
    vp = resolve_persona_for_voice(persona_id=persona_id or cfg.defaultPersonaId, voice_id=voice_id)

    # Adapt speed gently for 2.5D horror/slow_dread pacing so suspense beats stay atmospheric
    eff_speed = cfg.postSpeed
    if pacing_mode == "slow_dread":
        eff_speed = max(0.88, min(1.02, cfg.postSpeed * 0.85))
    elif pacing_mode == "balanced":
        eff_speed = max(0.95, min(1.12, cfg.postSpeed * 0.94))

    tts_cfg = to_threads_tts_config(cfg)
    tts_cfg.postSpeed = round(eff_speed, 2)
    if vp.personaId == "adam_eleven_viral" and (tts_cfg.elevenApiKey or os.getenv("ELEVENLABS_API_KEY")):
        tts_cfg.provider = "elevenlabs_v3"

    norm_text = normalize_vietnamese_for_unified_tts(text, custom_dict=cfg.customPronunciationDict)
    gender = "female" if "HoaiMy" in vp.voiceId or str(vp.personaId or "").startswith("female") else "male"
    synth_item = ThreadsItem(
        id=f"u_{hashlib.md5((norm_text + str(vp.personaId)).encode('utf-8')).hexdigest()[:8]}",
        role="op",
        username="unified_narrator",
        displayName=vp.label,
        displayText=text,
        ttsText=norm_text,
        gender=gender,  # type: ignore[arg-type]
        voiceProfile=vp,
    )

    tmp_ctx = None
    if work_dir is None:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="ytber_unified_voice_")
        wdir = Path(tmp_ctx.name)
    else:
        wdir = work_dir
        wdir.mkdir(parents=True, exist_ok=True)

    try:
        wav_path, dur_ms, eng_used = await synthesize_item_tts(
            item=synth_item,
            work_dir=wdir,
            item_index=0,
            sample_rate=THREADS_SAMPLE_RATE,
            tts_config=tts_cfg,
        )
        stereo, sr = read_stereo_f32(wav_path)
        mono = np.mean(stereo, axis=1).astype(np.float32) if len(stereo) > 0 else np.zeros(0, dtype=np.float32)
        if sr != sample_rate and len(mono) > 0:
            mono = _resample_mono_f32(mono, sr, sample_rate)
        eff_dur_ms = int(round(len(mono) * 1000.0 / float(sample_rate))) if len(mono) > 0 else dur_ms
        return mono, eff_dur_ms, eng_used, vp.voiceId
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


async def synthesize_unified_preview(
    text: str,
    persona_id: Optional[str] = None,
    voice_id: Optional[str] = None,
    config_override: Optional[UnifiedVoiceConfig] = None,
) -> Dict[str, Any]:
    """Generate a ready-to-play audible preview WAV in `TTS_PREVIEW_DIR` for both Studios."""
    ensure_threads_directories()
    TTS_PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

    cfg = config_override or load_unified_voice_config()
    vp = resolve_persona_for_voice(persona_id=persona_id or cfg.defaultPersonaId, voice_id=voice_id)
    tts_cfg = to_threads_tts_config(cfg)
    if vp.personaId == "adam_eleven_viral" and (tts_cfg.elevenApiKey or os.getenv("ELEVENLABS_API_KEY")):
        tts_cfg.provider = "elevenlabs_v3"

    raw_txt = (text or "").strip() or "Xin chào! Đây là giọng đọc chuẩn hợp nhất cho cả Threads Studio và 2.5D Story Studio."
    norm_txt = normalize_vietnamese_for_unified_tts(raw_txt, custom_dict=cfg.customPronunciationDict)
    gender = "female" if "HoaiMy" in vp.voiceId or str(vp.personaId or "").startswith("female") else "male"
    item = ThreadsItem(
        id="voice_preview",
        role="op",
        username="voice_preview",
        displayName=vp.label,
        displayText=raw_txt,
        ttsText=norm_txt,
        gender=gender,  # type: ignore[arg-type]
        voiceProfile=vp,
    )

    with tempfile.TemporaryDirectory(prefix="ytber_voice_pv_") as td:
        wav_path, dur_ms, eng = await synthesize_item_tts(
            item=item,
            work_dir=Path(td),
            item_index=0,
            sample_rate=THREADS_SAMPLE_RATE,
            tts_config=tts_cfg,
        )
        qa = verify_audio_audible(wav_path, min_max_db=-55.0, min_duration_sec=0.15)
        h = hashlib.md5(f"{norm_txt}|{vp.personaId}|{cfg.provider}|{cfg.postSpeed}".encode("utf-8")).hexdigest()[:12]
        out_name = f"uv_{h}.wav"
        dest = TTS_PREVIEW_DIR / out_name
        shutil.copy2(wav_path, dest)

    return {
        "audioUrl": f"/api/v1/threads/preview-audio/{out_name}",
        "durationMs": dur_ms,
        "engineUsed": eng,
        "personaId": vp.personaId,
        "voiceId": vp.voiceId,
        "effectiveText": prepare_tts_input_text(norm_txt, tts_cfg.provider),
        "audible": qa["audible"],
        "maxDb": qa["maxDb"],
        "meanDb": qa["meanDb"],
    }


def resolve_dialogue_character_voice(
    char_spec: Optional[Dict[str, Any]],
    unified_cfg: Optional[UnifiedVoiceConfig] = None,
) -> Dict[str, Any]:
    """
    V5 Strict Male/Female Character Dialogue Voice Resolver:
      - Dashboard default voice ONLY governs `mode == "narrator"`.
      - For `mode == "dialogue"`, strictly obeys `cast[].voiceId` / gender so a character
        assigned `vi-VN-HoaiMyNeural` ALWAYS speaks with a genuine female voice (or female
        voice from `unified_cfg.femaleVoiceId` / `femaleVoiceIds` pool when using ElevenLabs!),
        NEVER forced back onto the channel's male narrator voice!
    """
    from backend.providers.audio_mastering import _select_dialogue_voice_and_shift

    cfg = unified_cfg or load_unified_voice_config()
    edge_voice, shift, eq_prof = _select_dialogue_voice_and_shift(
        char_spec,
        narrator_voice=cfg.defaultVoiceId or "vi-VN-NamMinhNeural",
        explicit_pitch_shift=(char_spec or {}).get("voicePitchShift"),
    )
    is_female = "hoaimy" in edge_voice.lower()
    gender = "female" if is_female else "male"

    effective_voice_id = edge_voice
    provider_used = cfg.provider
    if cfg.provider == "elevenlabs_v3" and (cfg.elevenApiKey or os.getenv("ELEVENLABS_API_KEY")):
        if is_female:
            pool_f = [v for v in (cfg.femaleVoiceIds or []) if v]
            if cfg.femaleVoiceId:
                effective_voice_id = cfg.femaleVoiceId
            elif pool_f:
                effective_voice_id = pool_f[0]
            else:
                # Safe built-in female ElevenLabs fallback (Rachel / Bella) or Edge female
                effective_voice_id = "EXAVITQu4vr4xnSDxMaL"
        else:
            pool_m = [v for v in (cfg.maleVoiceIds or []) if v]
            if cfg.maleVoiceId:
                effective_voice_id = cfg.maleVoiceId
            elif pool_m:
                effective_voice_id = pool_m[0]
    else:
        provider_used = "edge_tts_expressive"
        effective_voice_id = "vi-VN-HoaiMyNeural" if is_female else "vi-VN-NamMinhNeural"

    return {
        "gender": gender,
        "voiceId": effective_voice_id,
        "edgeVoiceId": edge_voice,
        "pitchShift": shift,
        "eqProfile": eq_prof,
        "provider": provider_used,
    }


__all__ = [
    "ADAM_ELEVEN_VOICE_ID",
    "BUILTIN_PROPER_NOUN_PHONETICS",
    "VOICE_SETTINGS_FILE",
    "UnifiedVoiceConfig",
    "apply_proper_noun_phonetics",
    "fetch_elevenlabs_voices",
    "get_persona_by_id",
    "get_unified_emotion_tags",
    "get_unified_personas",
    "load_unified_voice_config",
    "normalize_vietnamese_for_unified_tts",
    "resolve_dialogue_character_voice",
    "resolve_persona_for_voice",
    "save_unified_voice_config",
    "synthesize_unified_preview",
    "synthesize_unified_speech_pcm",
    "to_threads_tts_config",
]
