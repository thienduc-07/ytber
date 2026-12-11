"""Cross-platform path configuration for Threads Reader Studio."""

from __future__ import annotations

from pathlib import Path
from typing import Tuple

REPO_ROOT: Path = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR: Path = REPO_ROOT / "backend"
ASSETS_DIR: Path = REPO_ROOT / "assets"
STICKERS_DIR: Path = ASSETS_DIR / "stickers"
BGM_DIR: Path = ASSETS_DIR / "bgm"
BACKGROUNDS_DIR: Path = ASSETS_DIR / "backgrounds"
BACKGROUNDS_THUMBS_DIR: Path = BACKGROUNDS_DIR / ".thumbs"
BACKGROUNDS_META_FILE: Path = BACKGROUNDS_DIR / "backgrounds_meta.json"
SFX_DIR: Path = ASSETS_DIR / "sfx"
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


def ensure_threads_directories() -> None:
    """Create all required asset, cache, and static output directories cleanly."""
    for d in (
        ASSETS_DIR,
        STICKERS_DIR,
        BGM_DIR,
        BACKGROUNDS_DIR,
        BACKGROUNDS_THUMBS_DIR,
        SFX_DIR,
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
