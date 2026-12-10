import os
import re
import uuid
import asyncio
import logging
from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import settings
from backend.core.database import get_db
from backend.core.security import get_current_user_id
from backend.models.db_models import AudioFileModel
from backend.providers.director_engine import AIDirectorEngine
from backend.providers.tts_engine import UnifiedTTSProvider
from backend.providers.asset_discovery import AssetDiscoveryService
from backend.providers.asset_downloader import AssetDownloaderService
from backend.providers.soundscape_engine import AISoundscapeDirector
from backend.providers.render_worker import RenderWorker

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/director", tags=["AI Director & Zero-Touch Video Production"])

director_engine = AIDirectorEngine()
voice_provider = UnifiedTTSProvider(allow_offline_fallback=False)
asset_discovery = AssetDiscoveryService()
asset_downloader = AssetDownloaderService()
render_worker = RenderWorker()

class FilmBlueprintRequest(BaseModel):
    script_text: str = Field(..., min_length=10, description="Văn bản kịch bản tiếng Việt")
    genre: str = Field(default="historical_doc", description="Thể loại video")
    video_format: str = Field(default="short-form", description="'short-form' (9:16) hoặc 'long-form' (16:9)")
    visual_style: str = Field(default="2d_cartoon", description="Phong cách hình ảnh")
    target_duration_seconds: Optional[int] = Field(default=None, description="Thời lượng mục tiêu tính bằng giây")

class GenerateMovieRequest(BaseModel):
    script_text: str = Field(..., min_length=10, description="Văn bản kịch bản tiếng Việt đầu vào")
    genre: str = Field(default="historical_doc", description="Thể loại video")
    video_format: str = Field(default="short-form", description="'short-form' (9:16) hoặc 'long-form' (16:9)")
    target_duration_seconds: Optional[int] = Field(default=None, description="Thời lượng mục tiêu tính bằng giây")
    voice: str = Field(default="vi-VN-NamMinhNeural", description="Giọng đọc tiếng Việt")
    rate: str = Field(default="+0%", description="Tốc độ đọc")
    pitch: str = Field(default="+0Hz", description="Cao độ")
    visual_style: str = Field(default="2d_cartoon", description="Phong cách hình ảnh 2.5D/Toon")

@router.post("/blueprint")
async def create_film_blueprint(req: FilmBlueprintRequest):
    """
    Sinh Bản Thiết Kế Điện Ảnh (Film Blueprint) tự động:
    - Cấu trúc kịch tính 5 phần (Hook 3-5s, Setup, Conflict, Climax, Resolution).
    - Character Bible: Thiết lập hồ sơ nhân vật hoạt họa đồng nhất.
    - Environment Bible: Thiết lập bối cảnh, ánh sáng, bảng màu.
    - Từng cảnh có chỉ đạo máy quay, từ khóa tìm tư liệu và hiệu ứng âm thanh SFX.
    """
    try:
        blueprint = director_engine.generate_film_blueprint(
            script_text=req.script_text,
            genre=req.genre,
            video_format=req.video_format,
            visual_style=req.visual_style,
            target_duration_seconds=req.target_duration_seconds
        )
        return blueprint
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Lỗi tạo bản thiết kế điện ảnh: {str(e)}"
        )

@router.post("/generate-movie")
async def generate_movie_zero_touch(
    req: GenerateMovieRequest,
    authorization: Optional[str] = Header(None),
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db)
):
    """
    Quy trình sản xuất phim tự động 100% (Zero-Touch AI Studio):
    1. AI Director phân tích kịch bản và thiết lập Film Blueprint 5 phần.
    2. Tổng hợp giọng đọc tiếng Việt thật qua UnifiedTTSProvider (VoiceStudio / Edge-TTS).
    3. Tự động đồng bộ thời lượng cảnh theo độ dài tệp âm thanh thực tế (Duration Sync).
    4. Tự động tìm kiếm và tải tư liệu thực bản quyền mở (Wikimedia, Openverse, Pexels) kèm đầy đủ siêu dữ liệu nguồn gốc (Provenance).
    5. Thiết lập kiến trúc âm thanh 4 Bus (Voiceover, BGM ducked -17dB, Ambience môi trường đa lớp, Action SFX bước chân 2.2Hz & whoosh).
    6. Tính toán toàn bộ mốc khung hình (start_frame, end_frame, 30 FPS) và trả về SceneManifest hoàn chỉnh.
    """
    try:
        stage = "director_blueprint"
        # 1. Generate Film Blueprint
        blueprint = director_engine.generate_film_blueprint(
            script_text=req.script_text,
            genre=req.genre,
            video_format=req.video_format,
            visual_style=req.visual_style,
            target_duration_seconds=req.target_duration_seconds
        )

        blueprint_scenes = blueprint.get("scenes", [])
        if not blueprint_scenes:
            raise ValueError("Không tạo được danh sách cảnh từ kịch bản")

        auth_token = authorization.split(" ")[1] if (isinstance(authorization, str) and " " in authorization) else "demo-guest-token"
        fps = 30
        is_long = req.video_format == "long-form"
        width = 1920 if is_long else 1080
        height = 1080 if is_long else 1920

        processed_scenes = []
        current_frame = 0

        session_to_use = db
        close_session = False
        if not hasattr(db, "execute"):
            from backend.core.database import AsyncSessionLocal
            session_to_use = AsyncSessionLocal()
            close_session = True

        # 2. Process each scene: TTS, Asset Discovery, and 4-Bus Soundscape
        for idx, bp_sc in enumerate(blueprint_scenes):
            narration = bp_sc.get("narration_text", "").strip()
            sc_order = bp_sc.get("scene_order", idx + 1)
            sc_id = bp_sc.get("scene_id", f"scene_{sc_order:02d}")

            # 2a. Voice Synthesis with Real Duration Measurement
            stage = f"tts_synthesis_scene_{sc_order}"
            tts_res = await voice_provider.synthesize(
                text=narration,
                voice=req.voice,
                rate=req.rate,
                pitch=req.pitch
            )
            real_duration = max(3.0, round(tts_res.duration_seconds, 2))
            audio_filename = getattr(tts_res, "filename", None) or f"{tts_res.audio_id}.mp3"
            audio_file_path = getattr(tts_res, "file_path", None) or os.path.abspath(os.path.join(voice_provider.storage_dir, audio_filename))
            audio_url = f"/api/v1/tts/audio/{audio_filename}"

            # Register audio file in database for authenticated user
            stage = f"audio_registration_scene_{sc_order}"
            stmt = select(AudioFileModel).where(
                AudioFileModel.filename == audio_filename,
                AudioFileModel.user_id == user_id
            )
            existing_audio = (await session_to_use.execute(stmt)).scalar_one_or_none()
            if not existing_audio:
                db_audio = AudioFileModel(
                    id=str(uuid.uuid4()),
                    user_id=user_id,
                    filename=audio_filename,
                    duration_seconds=real_duration
                )
                session_to_use.add(db_audio)
                await session_to_use.commit()

            # 2b. Asset Discovery & Provenance Recording
            stage = f"asset_discovery_scene_{sc_order}"
            scene_assets = []
            visual_config: Dict[str, Any] = {}
            visual_method = bp_sc.get("visual_method", "toon")

            # Only query external image repositories if the visual method is photo/stock/archival
            if visual_method in ("photo", "stock", "archival"):
                query = bp_sc.get("visual_query") or blueprint.get("title") or "Vietnam history"
                try:
                    discovered = await asset_discovery.search(query=query, limit=3, media_type="image")
                    if discovered:
                        top_asset = discovered[0]
                        # Secure download with provenance tracking
                        try:
                            downloaded = await asset_downloader.download_asset(
                                url=top_asset.download_url,
                                user_id=user_id
                            )
                            scene_assets.append({
                                "id": top_asset.asset_id,
                                "asset_type": "image",
                                "source_url": top_asset.source_url,
                                "download_url": top_asset.download_url,
                                "local_url": downloaded["local_url"],
                                "license_type": top_asset.license,
                                "author_name": top_asset.creator,
                                "attribution_text": top_asset.attribution_text,
                                "provider": top_asset.provider,
                                "semantic_relevance_score": 0.95,
                                "cache_path": downloaded["file_path"]
                            })
                            visual_config["imageUrl"] = downloaded["local_url"]
                        except Exception as dl_err:
                            visual_config["procedural"] = True
                    else:
                        visual_config["procedural"] = True
                except Exception as disc_err:
                    visual_config["procedural"] = True

            # 2c. 4-Bus Soundscape Enrichment (Voiceover, BGM ducked, Ambience, SFX)
            stage = f"soundscape_scene_{sc_order}"
            soundscape_spec = AISoundscapeDirector.generate_soundscape_for_scene(
                scene_id=sc_id,
                scene_order=sc_order,
                duration_sec=real_duration,
                visual_description=bp_sc.get("visual_description", ""),
                setting_name=bp_sc.get("environment_setting", ""),
                character_action=bp_sc.get("sfx_cues", [{}])[0].get("sfx_type", "walk") if bp_sc.get("sfx_cues") else "walk",
                genre=req.genre
            )

            # Combine soundscape SFX with blueprint cues
            combined_sfx = [
                {
                    "sfx_id": evt.event_id,
                    "sfx_type": evt.action_type,
                    "description": evt.description,
                    "start_time_offset_ms": evt.timestamp_offset_ms,
                    "volume": evt.volume,
                    "duck_narration": False
                }
                for evt in soundscape_spec.action_sfx_events
            ]
            existing_sfx_ids = {evt.event_id for evt in soundscape_spec.action_sfx_events}
            for cue in bp_sc.get("sfx_cues", []):
                cue_id = cue.get("sfx_id") or f"cue_{cue.get('sfx_type', 'action')}"
                if cue_id not in existing_sfx_ids:
                    existing_sfx_ids.add(cue_id)
                    combined_sfx.append({
                        "sfx_id": cue_id,
                        "sfx_type": cue.get("sfx_type", "action"),
                        "description": cue.get("description", "Hiệu ứng âm thanh từ kịch bản"),
                        "start_time_offset_ms": cue.get("start_time_offset_ms", 300),
                        "volume": cue.get("volume", 0.5),
                        "duck_narration": False
                    })

            # 2d. Frame bounds calculation
            frame_count = int(round(real_duration * fps))
            start_f = current_frame
            end_f = current_frame + frame_count
            current_frame = end_f

            processed_scenes.append({
                "scene_id": sc_id,
                "scene_order": sc_order,
                "scene_type": bp_sc.get("scene_type", "narrative"),
                "narrative_purpose": bp_sc.get("narrative_stage", "narrative"),
                "narration_text": narration,
                "duration_seconds": real_duration,
                "start_frame": start_f,
                "end_frame": end_f,
                "visual_method": visual_method,
                "visual_description": bp_sc.get("visual_description", ""),
                "visual_config": visual_config,
                "camera_direction": bp_sc.get("camera_direction", "slow_push_in"),
                "camera_movement": bp_sc.get("camera_direction", "slow_push_in"),
                "transition": bp_sc.get("transition", "crossfade"),
                "audio_id": tts_res.audio_id,
                "audio_filename": audio_filename,
                "audio_file_path": audio_file_path,
                "audio_url": audio_url,
                "audio_provider": getattr(tts_res, "provider", "edge-tts"),
                "audio_duration_seconds": real_duration,
                "audio_sample_rate": getattr(tts_res, "sample_rate", 24000),
                "audio_format": getattr(tts_res, "format", "mp3"),
                "subtitles_json": [w.model_dump() if hasattr(w, "model_dump") else w for w in tts_res.words],
                "assets": scene_assets,
                "music_direction": soundscape_spec.music_theme,
                "ambient_layers": [l.model_dump() if hasattr(l, "model_dump") else l for l in soundscape_spec.ambient_layers],
                "sound_design": combined_sfx,
                "sound_effects": combined_sfx,
                "sfx_cues": combined_sfx
            })

        total_duration = sum(s["duration_seconds"] for s in processed_scenes)

        stage = "manifest_composition"

        manifest = {
            "episode_id": f"movie_{uuid.uuid4().hex[:12]}",
            "title": blueprint.get("title", "Phim Hoạt Họa AI"),
            "genre": blueprint.get("genre", req.genre),
            "video_format": req.video_format,
            "aspect_ratio": "16:9" if is_long else "9:16",
            "total_duration_sec": round(total_duration, 2),
            "total_frames": current_frame,
            "dramatic_arc": blueprint.get("dramatic_arc", ""),
            "character_bible": blueprint.get("character_bible", {}),
            "environment_bible": blueprint.get("environment_bible", {}),
            "voice_config": {
                "voice": req.voice,
                "rate": req.rate,
                "pitch": req.pitch
            },
            "video_specs": {
                "width": width,
                "height": height,
                "fps": fps
            },
            "audio_specs": {
                "target_lufs": -14.0,
                "true_peak": -1.0,
                "ducking_attenuation_db": -17.0,
                "buses": ["Voiceover", "BackgroundMusic", "EnvironmentalAmbience", "ActionSFX"]
            },
            "scenes": processed_scenes,
            "chapters": []
        }

        return manifest

    except HTTPException:
        raise
    except Exception as e:
        corr_id = uuid.uuid4().hex[:8]
        logger.error(f"[{corr_id}] Production pipeline failed at stage '{stage}': {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "error_code": "PRODUCE_MOVIE_STAGE_FAILED",
                "stage": stage,
                "message": f"Lỗi trong quy trình sản xuất phim tại công đoạn [{stage}]: {str(e)}",
                "retryable": stage.startswith("tts_") or stage.startswith("asset_"),
                "correlation_id": corr_id
            }
        )
    finally:
        if close_session and session_to_use:
            await session_to_use.close()


@router.post("/one-click-produce")
async def one_click_produce_movie(
    req: GenerateMovieRequest,
    authorization: Optional[str] = Header(None),
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db)
):
    """
    Quy trình sản xuất phim 1 chạm duy nhất (True One-Click Zero-Touch):
    1 thao tác từ người dùng -> AI Director -> TTS -> 4-Bus Audio -> HyperFrames -> Bắt đầu kết xuất ngay lập tức -> Trả về job_id để frontend theo dõi tiến độ.
    """
    try:
        manifest = await generate_movie_zero_touch(
            req=req,
            authorization=authorization,
            user_id=user_id,
            db=db
        )
        job = await render_worker.create_job_async(manifest, user_id=user_id)
        return {
            "job_id": job.job_id,
            "status": job.status,
            "stage_text": job.stage_text,
            "progress_percent": job.progress_percent,
            "resolution": job.resolution,
            "video_format": job.video_format,
            "manifest": manifest
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"One-click produce failed for user {user_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi sản xuất phim tự động: {str(e)}"
        )


# ---------------------------------------------------------------------------
# Phase B: Dynamic Story-Driven 2.5D Engine Endpoints
# ---------------------------------------------------------------------------

class Story25DPlanRequest(BaseModel):
    script_text: str = Field(..., min_length=10, description="Kịch bản tiếng Việt bất kỳ")
    target_duration_sec: float = Field(default=60.0, ge=15.0, le=90.0)
    synthesize_audio: bool = Field(default=True, description="Tổng hợp Edge-TTS Neural + pacing thích ứng + Master -14 LUFS")
    voice: str = Field(default="vi-VN-NamMinhNeural")
    pacing_mode: Optional[str] = Field(default=None, description="fast_viral | slow_dread | balanced")
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    ollama_url: Optional[str] = None
    ollama_model: str = Field(default="llama3.1")


class Story25DImportJsonRequest(BaseModel):
    raw_json_text: str = Field(..., min_length=10, description="JSON từ Gemini / Claude / ChatGPT (có thể bọc markdown ```json)")
    synthesize_audio: bool = Field(default=True)
    voice: str = Field(default="vi-VN-NamMinhNeural")
    pacing_mode: Optional[str] = Field(default=None)


class Story25DRegenerateSceneRequest(BaseModel):
    manifest: Dict[str, Any]
    scene_index: int = Field(..., ge=0)
    camera_move: Optional[str] = None
    pose: Optional[str] = None
    terrain: Optional[str] = None
    backdrop: Optional[str] = None
    prop_headline: Optional[str] = None


@router.post("/story-25d/plan")
async def plan_story_25d(req: Story25DPlanRequest):
    """
    Phase B/B.5 Story Art-Director Endpoint:
    1. Generates unique per-script CharacterDNASpec cast, WorldDesignSpec, pacingMode, and scenes.
    2. Optionally synthesizes Neural Edge-TTS audio + genre-adaptive pacing + 4-bus -14 LUFS mastering,
       reporting `tts_engine_used` explicitly (`edge_tts_neural` vs `macos_fallback`).
    """
    try:
        manifest = await director_engine.generate_story_25d_manifest(
            script_text=req.script_text,
            target_duration_sec=req.target_duration_sec,
            gemini_api_key=req.gemini_api_key,
            openai_api_key=req.openai_api_key,
            ollama_url=req.ollama_url,
            ollama_model=req.ollama_model,
            pacing_mode_override=req.pacing_mode,
        )

        audio_meta = None
        tts_engine_used = "none"
        if req.synthesize_audio:
            from backend.providers.audio_mastering import synthesize_and_master_story_25d_audio

            audio_dir = os.path.join(settings.AUDIO_STORAGE_PATH, "story25d")
            os.makedirs(audio_dir, exist_ok=True)
            audio_id = manifest["storyId"]
            out_path = os.path.join(audio_dir, f"{audio_id}.m4a")
            try:
                audio_meta = await synthesize_and_master_story_25d_audio(
                    manifest=manifest,
                    output_m4a_path=out_path,
                    voice=req.voice,
                    target_lufs=-14.0,
                )
                tts_engine_used = str(audio_meta.get("tts_engine_used") or "edge_tts_neural")
                manifest["ttsEngineUsed"] = tts_engine_used
                manifest["audioUrl"] = f"/api/v1/director/story-25d/audio/{audio_id}"
            except Exception as audio_exc:
                logger.warning("Story 2.5D TTS mastering skipped/failed: %s", audio_exc)
                manifest["audioUrl"] = None
                audio_meta = {"warning": str(audio_exc)}

        return {
            "manifest": manifest,
            "audio_meta": audio_meta,
            "tts_engine_used": tts_engine_used,
        }
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as exc:
        logger.error("Story 2.5D plan failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi lập kịch bản 2.5D: {str(exc)}",
        )


@router.post("/story-25d/import-json")
async def import_story_25d_json(req: Story25DImportJsonRequest):
    """
    Phase B.5 Zero-Budget Free AI Bridge Endpoint:
    Strips markdown code fences from pasted LLM JSON, validates & repairs schema fields,
    sanitizes inline `customSvgProp`, optionally synthesizes Neural Edge-TTS audio with
    genre-adaptive pacing, and returns a ready-to-render Story25DManifest.
    """
    try:
        manifest, warnings = director_engine.import_story_25d_json(
            raw_json_text=req.raw_json_text,
            pacing_mode_override=req.pacing_mode,
        )

        audio_meta = None
        tts_engine_used = "none"
        if req.synthesize_audio:
            from backend.providers.audio_mastering import synthesize_and_master_story_25d_audio

            audio_dir = os.path.join(settings.AUDIO_STORAGE_PATH, "story25d")
            os.makedirs(audio_dir, exist_ok=True)
            audio_id = manifest["storyId"]
            out_path = os.path.join(audio_dir, f"{audio_id}.m4a")
            try:
                audio_meta = await synthesize_and_master_story_25d_audio(
                    manifest=manifest,
                    output_m4a_path=out_path,
                    voice=req.voice,
                    target_lufs=-14.0,
                )
                tts_engine_used = str(audio_meta.get("tts_engine_used") or "edge_tts_neural")
                manifest["ttsEngineUsed"] = tts_engine_used
                manifest["audioUrl"] = f"/api/v1/director/story-25d/audio/{audio_id}"
            except Exception as audio_exc:
                logger.warning("Import JSON TTS mastering failed: %s", audio_exc)
                warnings.append(f"Cảnh báo âm thanh: {audio_exc}")
                manifest["audioUrl"] = None
                audio_meta = {"warning": str(audio_exc)}

        return {
            "manifest": manifest,
            "audio_meta": audio_meta,
            "tts_engine_used": tts_engine_used,
            "warnings": warnings,
        }
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as exc:
        logger.error("Import Story 2.5D JSON failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi import JSON 2.5D: {str(exc)}",
        )


@router.post("/story-25d/regenerate-scene")
async def regenerate_story_25d_scene(req: Story25DRegenerateSceneRequest):
    """Regenerates ONE individual scene in a Story25DManifest while preserving cast and other scenes."""
    try:
        updated = director_engine.regenerate_story_25d_scene(
            manifest=req.manifest,
            scene_index=req.scene_index,
            camera_move=req.camera_move,
            pose=req.pose,
            terrain=req.terrain,
            backdrop=req.backdrop,
            prop_headline=req.prop_headline,
        )
        return {"manifest": updated}
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))


@router.get("/story-25d/audio/{audio_id}")
async def serve_story_25d_audio(audio_id: str):
    """Serves the mastered 48kHz stereo AAC Vietnamese audio track for WebGL playback & WebCodecs muxing."""
    from fastapi.responses import FileResponse

    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", audio_id)
    path = os.path.join(settings.AUDIO_STORAGE_PATH, "story25d", f"{safe_id}.m4a")
    if not os.path.exists(path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tệp âm thanh 2.5D")
    return FileResponse(path, media_type="audio/mp4", filename=f"{safe_id}.m4a")


# ---------------------------------------------------------------------------
# Engine V2 ("Rick Clips Standard"): Two-Stage Director + SSE Streaming Audio
# ---------------------------------------------------------------------------

class DirectorV2OutlineRequest(BaseModel):
    script_text: str = Field(..., min_length=10, description="Kịch bản tiếng Việt bất kỳ")
    target_duration_sec: float = Field(default=55.0, ge=15.0, le=180.0)
    pacing_mode: Optional[str] = Field(default=None, description="fast_viral | slow_dread | balanced")
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    ollama_url: Optional[str] = None
    ollama_model: str = Field(default="llama3.1")


class DirectorV2BeatsBatchRequest(BaseModel):
    outline: Dict[str, Any]
    start_index: int = Field(default=0, ge=0)
    batch_size: int = Field(default=6, ge=1, le=12)
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    ollama_url: Optional[str] = None
    ollama_model: str = Field(default="llama3.1")


class DirectorV2ImportRequest(BaseModel):
    raw_json_text: str = Field(..., min_length=10)
    pacing_mode: Optional[str] = None


class DirectorV2AudioRequest(BaseModel):
    storyboard: Dict[str, Any]
    narrator_voice: str = Field(default="vi-VN-NamMinhNeural")
    target_lufs: float = Field(default=-14.0, ge=-20.0, le=-10.0)


@router.post("/v2/outline")
async def create_v2_outline(req: DirectorV2OutlineRequest):
    """
    Engine V2 Stage 1: Lightweight World Map (spatial zones) + Cast + 20–36+ Visual Beat Outline.
    Fast & bounded — eliminates single-request LLM timeouts.
    """
    from backend.providers.director_v2 import DirectorV2Engine
    from backend.providers.story_art_director import LLMConfig

    try:
        llm_cfg = LLMConfig(
            gemini_api_key=req.gemini_api_key,
            openai_api_key=req.openai_api_key,
            ollama_url=req.ollama_url,
            ollama_model=req.ollama_model,
        )
        engine = DirectorV2Engine()
        outline = await engine.generate_outline(
            script_text=req.script_text,
            target_duration_sec=req.target_duration_sec,
            pacing_mode_override=req.pacing_mode,
            llm_cfg=llm_cfg,
        )
        return {"outline": outline}
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as exc:
        logger.error("Director V2 outline failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Lỗi Stage 1 Outline V2: {str(exc)}")


@router.post("/v2/beats-batch")
async def create_v2_beats_batch(req: DirectorV2BeatsBatchRequest):
    """
    Engine V2 Stage 2: Expands 6–8 beats per batch with cross-beat camera moves,
    articulated staging (`attachedTo`, `action`), propAnimations, VFX, and Foley.
    """
    from backend.providers.director_v2 import DirectorV2Engine
    from backend.providers.story_art_director import LLMConfig

    try:
        llm_cfg = LLMConfig(
            gemini_api_key=req.gemini_api_key,
            openai_api_key=req.openai_api_key,
            ollama_url=req.ollama_url,
            ollama_model=req.ollama_model,
        )
        engine = DirectorV2Engine()
        batch = await engine.generate_beats_batch(
            outline=req.outline,
            start_index=req.start_index,
            batch_size=req.batch_size,
            llm_cfg=llm_cfg,
        )
        return batch
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as exc:
        logger.error("Director V2 beats-batch failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Lỗi Stage 2 Beats Batch V2: {str(exc)}")


@router.post("/v2/import-json")
async def import_v2_json(req: DirectorV2ImportRequest):
    """
    Engine V2 Free AI Bridge Importer: Accepts BOTH native V2 JSON (`world.zones` + `beats`)
    AND legacy V1 JSON (`locations`/`shots`/`scenes`), enforces Semantic Validator & Narrator Lip-Sync Lock.
    """
    from backend.providers.director_v2 import DirectorV2Engine

    try:
        engine = DirectorV2Engine()
        storyboard, warnings = engine.import_v2_or_v1_json(
            raw_text=req.raw_json_text,
            pacing_mode_override=req.pacing_mode,
        )
        return {"storyboard": storyboard, "warnings": warnings}
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as exc:
        logger.error("Director V2 import-json failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Lỗi Import JSON V2: {str(exc)}")


@router.post("/v2/audio/stream")
async def synthesize_v2_audio_sse(req: DirectorV2AudioRequest):
    """
    Engine V2 SSE Streaming Audio Pipeline:
    Streams real-time Server-Sent Events (`event: progress` ... `event: complete`) while
    synthesizing 20–36+ beats in anti-throttled batches, computing real 30fps PCM RMS
    lip-sync envelopes, and mastering to -14 LUFS — preventing `Failed to fetch` / proxy timeouts!
    """
    import json as _json
    from fastapi.responses import StreamingResponse
    from backend.providers.director_v2 import synthesize_v2_storyboard_audio_stream

    audio_dir = os.path.join(settings.AUDIO_STORAGE_PATH, "story25d")
    os.makedirs(audio_dir, exist_ok=True)
    story_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(req.storyboard.get("storyId") or f"storyv2_{uuid.uuid4().hex[:8]}"))
    out_path = os.path.join(audio_dir, f"{story_id}.m4a")

    async def event_gen():
        try:
            async for item in synthesize_v2_storyboard_audio_stream(
                storyboard=req.storyboard,
                output_m4a_path=out_path,
                narrator_voice=req.narrator_voice,
                target_lufs=req.target_lufs,
            ):
                if item.get("event") == "complete" and isinstance(item.get("storyboard"), dict):
                    item["storyboard"]["audioUrl"] = f"/api/v1/director/story-25d/audio/{story_id}"
                ev_name = item.get("event", "progress")
                yield f"event: {ev_name}\ndata: {_json.dumps(item, ensure_ascii=False)}\n\n"
        except Exception as exc:
            logger.error("Director V2 SSE audio stream error: %s", exc, exc_info=True)
            err_payload = {"event": "error", "message": f"Lỗi tổng hợp âm thanh V2: {str(exc)}"}
            yield f"event: error\ndata: {_json.dumps(err_payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.post("/v2/audio")
async def synthesize_v2_audio_json(req: DirectorV2AudioRequest):
    """Non-streaming JSON wrapper around the V2 batched RMS audio synthesizer (useful for tests/CLI)."""
    from backend.providers.director_v2 import synthesize_v2_storyboard_audio_stream

    audio_dir = os.path.join(settings.AUDIO_STORAGE_PATH, "story25d")
    os.makedirs(audio_dir, exist_ok=True)
    story_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(req.storyboard.get("storyId") or f"storyv2_{uuid.uuid4().hex[:8]}"))
    out_path = os.path.join(audio_dir, f"{story_id}.m4a")

    final_payload: Optional[Dict[str, Any]] = None
    try:
        async for item in synthesize_v2_storyboard_audio_stream(
            storyboard=req.storyboard,
            output_m4a_path=out_path,
            narrator_voice=req.narrator_voice,
            target_lufs=req.target_lufs,
        ):
            if item.get("event") == "complete":
                final_payload = item
        if not final_payload:
            raise RuntimeError("Audio synthesis completed without final payload.")
        final_payload["storyboard"]["audioUrl"] = f"/api/v1/director/story-25d/audio/{story_id}"
        return {
            "storyboard": final_payload["storyboard"],
            "audio_meta": final_payload["audio_meta"],
            "tts_engine_used": final_payload["audio_meta"].get("tts_engine_used", "edge_tts_neural"),
        }
    except Exception as exc:
        logger.error("Director V2 audio failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Lỗi tổng hợp âm thanh V2: {str(exc)}")
