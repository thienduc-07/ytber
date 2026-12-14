"""Cross-platform path configuration for Threads Reader Studio V3."""

from __future__ import annotations

from pathlib import Path
from typing import Tuple

REPO_ROOT: Path = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR: Path = REPO_ROOT / "backend"
ASSETS_DIR: Path = REPO_ROOT / "assets"
STICKERS_DIR: Path = ASSETS_DIR / "stickers"
REACTIONS_DIR: Path = ASSETS_DIR / "reactions"
REACTIONS_THUMBS_DIR: Path = REACTIONS_DIR / ".thumbs"
REACTIONS_META_FILE: Path = REACTIONS_DIR / "reactions_meta.json"
BGM_DIR: Path = ASSETS_DIR / "bgm"
BACKGROUNDS_DIR: Path = ASSETS_DIR / "backgrounds"
BACKGROUNDS_THUMBS_DIR: Path = BACKGROUNDS_DIR / ".thumbs"
BACKGROUNDS_META_FILE: Path = BACKGROUNDS_DIR / "backgrounds_meta.json"
SFX_DIR: Path = ASSETS_DIR / "sfx"
SFX_META_FILE: Path = SFX_DIR / "sfx_meta.json"
WATERMARK_CONFIG_FILE: Path = ASSETS_DIR / "watermark_config.json"
THREADS_MEDIA_DIR: Path = ASSETS_DIR / "threads_media"
FONTS_DIR: Path = ASSETS_DIR / "fonts"

# Existing sound library can act as fallback SFX source
BACKEND_SFX_DIR: Path = BACKEND_DIR / "assets" / "sfx"

# Static output folder mounted at /static for direct MP4 playback
STATIC_DIR: Path = REPO_ROOT / "static"
THREADS_JOBS_DIR: Path = REPO_ROOT / "data" / "threads_studio" / "jobs"
CACHE_DIR: Path = REPO_ROOT / "data" / "threads_studio" / "cache"
AVATARS_CACHE_DIR: Path = CACHE_DIR / "avatars"
MEDIA_CACHE_DIR: Path = CACHE_DIR / "media"
TTS_PREVIEW_DIR: Path = CACHE_DIR / "tts_preview"

EMOTIONS: Tuple[str, ...] = (
    "laugh",
    "shock",
    "angry",
    "sad",
    "love",
    "thinking",
    "sarcastic",
    "neutral",
)

REACTION_EMOTIONS: Tuple[str, ...] = (
    "laugh",
    "shock",
    "disgust",
    "cry",
    "angry",
    "slap",
    "plot_twist",
)


def ensure_threads_directories() -> None:
    """Create all required asset, reaction, cache, and static output directories cleanly."""
    for d in (
        ASSETS_DIR,
        STICKERS_DIR,
        REACTIONS_DIR,
        REACTIONS_THUMBS_DIR,
        BGM_DIR,
        BACKGROUNDS_DIR,
        BACKGROUNDS_THUMBS_DIR,
        SFX_DIR,
        THREADS_MEDIA_DIR,
        FONTS_DIR,
        STATIC_DIR,
        THREADS_JOBS_DIR,
        CACHE_DIR,
        AVATARS_CACHE_DIR,
        MEDIA_CACHE_DIR,
        TTS_PREVIEW_DIR,
    ):
        d.mkdir(parents=True, exist_ok=True)
    for emotion in EMOTIONS:
        (STICKERS_DIR / emotion).mkdir(parents=True, exist_ok=True)
    for r_emo in REACTION_EMOTIONS:
        (REACTIONS_DIR / r_emo).mkdir(parents=True, exist_ok=True)
