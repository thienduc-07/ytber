"""
Engine V7 — Infinite 3D Hybrid Studio (`backend/director_v7/`).

Data-driven Three.js WebGL Cel-Shaded + 2D Expressive Character Studio capable of
rendering ANY topic on earth purely from declarative JSON (zero hardcoded themes):
  - 5 universal 3D topologies (`enclosed_box`, `open_horizon`, `corridor_tunnel`,
    `aerial_void`, `windowed_interior`)
  - 15 procedural surface patterns + SVG decals + atmosphere & 3D ambient particles
  - Infinite 3D object assembly (`extrude_svg`, `plane_svg`, 11 primitives, `instancedScatter`)
  - 5 universal physics/visual modifiers (`flex_bend`, `crack_spread`, `force_arrows_3d`,
    `scale_ruler_compare`, `diegetic_screen`)
  - Expressive 2D-in-3D cartoon characters with 2-hand prop actions (`twoHandAction`)
  - 7-shot 3D Camera Director with mandatory >=60% spatial/mechanism variety rule
  - Deterministic Playwright Headless WebGL -> FFmpeg VideoToolbox pipeline + QA Gate
"""

from .schemas import StoryboardV7, convert_v6_to_v7_storyboard
from .validator import validate_and_repair_v7_storyboard

__all__ = [
    "StoryboardV7",
    "convert_v6_to_v7_storyboard",
    "validate_and_repair_v7_storyboard",
]
