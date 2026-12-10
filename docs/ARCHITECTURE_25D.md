# YTBER 2.5D Hybrid Architecture Constitution (`@RicksClips3000` / Ricks Clips 2.0)

> **MANDATORY RULE FOR ALL FUTURE ENGINEERING SESSIONS:** Read this document before modifying any visual rendering, scene planning, character, camera, audio, or export code in YTBER. Every visual and audio upgrade MUST execute directly inside the live `/studio-25d` Web pipeline (zero standalone CLI render hacks).

---

## 1. Visual Identity & Non-Negotiable Quality Standards

YTBER produces vertical Shorts (`9:16`, `1080×1920`, `30 FPS`) and long-form (`16:9`, `1920×1080`, `30 FPS`) animated storytelling films using a **2.5D Hybrid Three.js + Hand-Inked Cutout Architecture**:

1. **Real 3D Layered Painterly Worlds (`frontend/src/engine25d/`):**
   - **Zero Pitch-Black Voids (`#000000` BANNED):** Every shot—including `macro_insert` and `character_beat`—sits inside a lit, depth-layered environment (painted sky/ocean horizon dome, 4-wall enclosed architectural interior with wainscoting/moldings/wood grain/curtains/framed art, or grounded wooden tabletop/studio backdrop with colored shadows).
   - **Zero Blinding Glow Orbs / Over-Bloom:** NEVER render floating glowing spheres/planes as light sources. Use motivated `SpotLight` / `PointLight` + physical lamp fixtures and restrained `UnrealBloomPass` (`threshold >= 0.90`, `strength <= 0.22`, `radius <= 0.35`).
   - **Authentic Environments & Hero 3D Prefabs:** Distinct `open_ocean` (animated dark painted waves + moonlight sheen, zero pier planks) vs. `harbor_dock`, multi-part ink-contoured (`EdgesGeometry`) vehicles (`ocean_liner`, `iceberg_mass`, `steam_train`, `wooden_door_frame`, `retro_car`, `rocket_craft`, `animated_clock_dial`), and high-resolution painterly procedural Canvas textures (`1024px` brushwork & AO).
   - **Painterly Macro & Illustrated 2.5D Plates:** `customSvgProp` / `custom_svg_actor` cutouts pass through an offscreen painterly brushwork/paper-grain/cel-shading composite grounded onto real 3D surfaces. Any location also supports 1–3 uploaded **2.5D Illustrated Plate** PNG/JPG layers projected at real 3D Z-depths with camera parallax, scene lighting tint, and animated weather/particles.

2. **Flat 2D Ink-Outlined Cutout Characters (`cutoutCharacter.ts`):**
   - Rendered at supersampled `768×1536` (`#1A1614` ink outlines, smooth organic cel-shading, zero split-leg shading artifacts, natural story-driven silhouettes & gestures, scene-colored rim-light edge integration).
   - **HARD LIP-SYNC GATE (`speechSegments`):**
     - `kind: "narrator"` segments: **ALL on-screen characters stay 100% closed-mouth** with living silent acting (deterministic eye blinks, directional eye-gaze, brow tension, 2-frame squash-pop on expression changes—zero rubbery idle wobble).
     - `kind: "dialogue"` segments: **ONLY `speakerCharacterId`** animates snappy 5-shape cartoon visemes (`rest`, `M`, `O`, `A`, `E`) synced to audio syllable envelopes while listeners stay closed-mouth.
   - **Genre Acting Guard:** Zero cheerful smiles or comic thought bubbles in `horror_eerie`, `mystery_noir`, or tragedy tones.

3. **High-Density Multi-Camera Storytelling (`locations[]` + Rapid `shots[]` + `microBeats[]`):**
   - Decouple **3–5 reusable `locations[]`** (cached on GPU across consecutive shots via Zero-Rebuild Location Caching for M3 8GB RAM discipline) from **20–32 rapid `shots[]` per minute** (`1.8–3.5s` avg per cut) using 8 eye-height-calibrated `framingPreset`s (`wide_establishing`, `medium_chest`, `closeup_face`, `extreme_eyes`, `over_shoulder`, `low_angle_hero`, `dutch_tilt`, `macro_prop`) and in-shot `microBeats[]` (`camera_punch`, `pose_snap`, `light_flicker`, `gaze_shift`, `callout_pop`).

4. **Locked Single-Voice Neural Narration & Contextual Film Foley (`backend/providers/audio_mastering.py` + `sfx_library.py`):**
   - **100% Single-Voice Narrator Lock:** Never mix narrator voices/genders across shots (`vi-VN-NamMinhNeural` or user-selected Neural voice). Distinct Neural voices or pitch/EQ separation apply strictly to `kind: "dialogue"` segments.
   - **35+ Asset Realistic Foley & Ambience Library (`backend/assets/sfx/`):** Continuous `0.4s` crossfaded `ambienceBed` (`ocean_night_waves`, `rain_night_heavy`, `eerie_house_drone`, `wind_howling`, `harbor_distant`, `courtroom_roomtone`, `city_night`, `lab_hum`) + word-synced physical `sfxCues[]` (`brass_bell_triple`, `ship_horn_deep`, `ship_hull_creak`, `ice_scrape_metal_tear`, `telegraph_lever_clank`, `door_creak_heavy`, `padlock_rattle`, `key_clink_metal`, etc.). Mastered to **`-14.0 LUFS`**, true peak **`<= -1.0 dBTP`** in 48 kHz stereo AAC.

---

## 2. Unified Live Production Pipeline (`/studio-25d`)

| Layer | Active Production Modules |
|---|---|
| **Live Web Studio UI** | `frontend/src/pages/StoryStudio25DPage.tsx` (Auto Local/API + Free AI Bridge 0đ + 2.5D Illustrated Plate Upload & Art Prompt Copy + Storyboard + WebCodecs MP4 Export) |
| **Three.js 2.5D Engine** | `frontend/src/engine25d/{Story25DEngine,worldAssembler,architecturalSets,actionPrefabs,actionMotion,cutoutCharacter,propBuilder,particleSystem,painterlyTextures,lightingRig,postProcessing,types25d}.ts` |
| **Story Director & API** | `backend/routers/director.py` (`/api/v1/director/story-25d/plan`, `/import-json`, `/regenerate-scene`, `/audio/{id}`), `backend/providers/story_art_director.py` |
| **Audio & Foley Engine** | `backend/providers/audio_mastering.py`, `backend/providers/sfx_library.py`, `backend/assets/sfx/*.wav`, `scripts/build_sfx_library.py` |
| **QC & Persistence** | `backend/services/quality_control.py`, `backend/services/saas_service.py`, `backend/routers/{auth,projects,saas,tts,render}.py` |

---

## 3. Target Hardware & Cost Budget
- **Apple MacBook Air M3 (8GB Unified RAM)** — Chromium WebGL + WebCodecs at **$0.00 API cost**.
- Quality over speed: prioritize painterly `1024px` surface textures, `768×1536` supersampled characters, real multi-part 3D vehicles/interiors, and Zero-Rebuild Location Caching with strict `.dispose()` on location changes and `VideoFrame.close()` per frame.
