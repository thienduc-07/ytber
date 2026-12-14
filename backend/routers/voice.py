"""Unified Voice Engine API Router (`/api/v1/voice/*`) shared by Threads Studio & 2.5D Story Studio."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.shared.voice_engine import (
    UnifiedVoiceConfig,
    fetch_elevenlabs_voices,
    get_unified_emotion_tags,
    get_unified_personas,
    load_unified_voice_config,
    save_unified_voice_config,
    synthesize_unified_preview,
)
from backend.threads_studio.schemas import ElevenVoicesRequest

router = APIRouter(prefix="/api/v1/voice", tags=["Unified Voice Engine"])


class UnifiedVoicePreviewRequest(BaseModel):
    text: str = Field(
        default="Xin chào! Đây là giọng đọc chuẩn hợp nhất cho cả Threads Studio và 2.5D Story Studio."
    )
    personaId: Optional[str] = None
    voiceId: Optional[str] = None
    config: Optional[UnifiedVoiceConfig] = None


@router.get("/config", response_model=UnifiedVoiceConfig)
async def get_unified_voice_config():
    """Return global voice configuration synced across Threads Reader Studio and 2.5D Story Studio."""
    return load_unified_voice_config()


@router.put("/config", response_model=UnifiedVoiceConfig)
async def update_unified_voice_config(req: UnifiedVoiceConfig):
    """Save and broadcast global voice configuration across Threads Reader Studio and 2.5D Story Studio."""
    try:
        return save_unified_voice_config(req)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi lưu cấu hình giọng chung: {exc}") from exc


@router.get("/personas")
async def list_unified_voice_personas():
    """Return all 12 Unified Voice Personas, 15 Emotion Audio Tags, and active global config."""
    return {
        "personas": [p.model_dump() for p in get_unified_personas()],
        "emotionTags": get_unified_emotion_tags(),
        "config": load_unified_voice_config().model_dump(),
    }


@router.post("/preview")
async def preview_unified_voice(req: UnifiedVoicePreviewRequest):
    """Synthesize a quick audible preview sample using the Unified Voice Engine."""
    try:
        return await synthesize_unified_preview(
            text=req.text,
            persona_id=req.personaId,
            voice_id=req.voiceId,
            config_override=req.config,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Lỗi nghe thử giọng Unified Voice: {exc}") from exc


@router.post("/elevenlabs/voices")
async def fetch_unified_elevenlabs_voices(req: ElevenVoicesRequest):
    """Fetch voices dynamically from ElevenLabs or GenMax proxy using the Unified Voice router."""
    try:
        return await fetch_elevenlabs_voices(api_key=req.apiKey, base_url=req.baseUrl)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
