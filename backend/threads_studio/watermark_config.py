"""Persistent channel watermark configuration stored in `assets/watermark_config.json`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .paths import WATERMARK_CONFIG_FILE, ensure_threads_directories
from .schemas import WatermarkConfig


def load_watermark_config(config_path: Optional[Path] = None) -> WatermarkConfig:
    """Read channel watermark config from JSON file, returning crisp defaults if absent/corrupt."""
    target = config_path or WATERMARK_CONFIG_FILE
    if not target.is_file():
        return WatermarkConfig()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return WatermarkConfig(**raw)
    except Exception:
        pass
    return WatermarkConfig()


def save_watermark_config(cfg: WatermarkConfig, config_path: Optional[Path] = None) -> WatermarkConfig:
    """Validate and persist channel watermark config cleanly to JSON."""
    ensure_threads_directories()
    target = config_path or WATERMARK_CONFIG_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    clean = WatermarkConfig(**cfg.model_dump())
    target.write_text(
        json.dumps(clean.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return clean
