# Phase B.5 Verification & Horror Proof Report — Zero-Budget Multi-Genre & Horror Upgrade

**Branch:** `feat/ricks-clips-25d-engine`  
**Demo Mode:** Imported through the **Free AI Bridge JSON Manifest Path** (`import_and_repair_director_json` with markdown ```` ```json ... ``` ```` fences, `pacingMode: "slow_dread"`, `stylePalette: "horror_eerie"`)  
**Deliverables:**
- Rendered Horror MP4 (`1080×1920@30fps`, `21.90s`, `657` frames): [`horror_demo.mp4`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseB5_horror_demo/horror_demo.mp4)
- 4 Full-Res Stills (`1080×1920`):
  - Scene 1 (*Lá Bùa* `customSvgProp` + `terrified_pale`): [`still_01.png`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseB5_horror_demo/still_01.png)
  - Scene 2 (*Gương Nứt* `customSvgProp` + `terrified_pale`): [`still_02.png`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseB5_horror_demo/still_02.png)
  - Scene 3 (`shadow_entity` glowing crimson eyes + Minh in depth): [`still_03.png`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseB5_horror_demo/still_03.png)
  - Scene 4 (`ghost_apparition` semi-translucent spectral figure): [`still_04.png`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseB5_horror_demo/still_04.png)
- Stream & Loudness Metrics: [`ffprobe.json`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseB5_horror_demo/ffprobe.json), [`horror_metrics.json`](file:///Users/thienduc/Desktop/Code/ytbshorts/artifacts/phaseB5_horror_demo/horror_metrics.json)

---

## 1. Empirical Test, Build & Neural TTS Verification

| Check | Measured Result |
|---|---|
| **`edge-tts` Package Version** | `7.4.2` (upgraded in `backend/.venv`) |
| **Verified `tts_engine_used`** | **`edge_tts_neural`** (`4/4` scenes synthesized via **`vi-VN-NamMinhNeural`**, **`0` macOS fallback scenes**) |
| **Audio Pacing & Mastering** | `slow_dread` (`-10%` rate, `0.65s` pre-reveal tension pauses, horror sub-drone + wind + 48 BPM heartbeat + `creak`/`horror_sting` SFX) -> **`-14.07 LUFS`**, True Peak **`-1.71 dBTP`** (strictly `<= -1.0 dBTP`) |
| **Backend Test Suite (`pytest backend/tests/`)** | **105 passed, 0 failed** (including new tests for `sanitize_custom_svg`, `slow_dread` pacing, and `POST /api/v1/director/story-25d/import-json`) |
| **Frontend Build (`tsc -b && vite build`)** | **0 TypeScript errors, 0 Vite errors** (`2.28s`) |
| **WebGL + WebCodecs Export (M3 8GB RAM)** | `657` frames (`21.90s`, `20.38 MB`, `avc1.64002a` High + 48kHz stereo AAC) in **4.16s**, Peak JS Heap: **31.5 MB** |

---

## 2. Honest Visual Inspection of `still_01.png` – `still_04.png`

### What Works Strongly
1. **Sanitized Bespoke `customSvgProp` Integration (`still_01.png` & `still_02.png`):** Both inline SVGs (*Lá Bùa Vàng* Vietnamese talisman with crimson mystic glyphs and *Gương Nứt* cracked mirror with glowing red eyes) passed strict backend + client SVG sanitization, rasterized cleanly at `512×512`, mounted as `alphaTest` 3D billboard props inside the `9:16` frame, and received scene lighting & dense teal fog cleanly with zero cropping.
2. **Horror Character Cutouts (`still_01.png`–`still_04.png`):**
   - `terrified_pale` (`still_01.png`, `still_02.png`): Cold drained bluish-pale skin tint, dark under-eye dread arcs, wide trembling eyes, cold sweat drop, and shiver accents read unmistakably at mobile size.
   - `shadow_entity` (`still_03.png`): Towering dark-indigo silhouette with jagged dark-violet ink aura wisps, clawed hands, piercing glowing red eyes, cold mint moonlit rim light, and frightened Minh clearly visible in midground depth behind.
   - `ghost_apparition` (`still_04.png`): Semi-translucent spectral figure (`opacity 0.8`) where the dark haunted tree trunk subtly ghosts through her pale form, paired with hollow dark sockets and luminous mint pupils.
3. **Dense Colored Fog & Haunted Flicker:** Zero `#000000` shadows; `THREE.FogExp2` (`1.48×` denser teal-indigo mist) + warm-orange/cold-blue flickering `PointLight` give all 4 stills a genuine eerie horror atmosphere totally distinct from Phase A/B's warm sunset and sci-fi looks.

### Honest Limitations & Next Polish Notes
1. **Tree Canopy Silhouettes in `dark_forest`:** The `SphereGeometry` dark tree crowns in the upper frame of `still_01.png`–`still_04.png` look slightly rounded/lollipop-shaped up close; replacing them with gnarled multi-branch twisted trunks + jagged leaf clusters in a future environment pass will elevate outdoor horror backdrops further.
2. **Floor Carpet in `wooden_hall` (`still_01.png` & `still_02.png`):** Reusing `wooden_hall` brings the ceremonial red/gold runner strip alongside the haunted floor; adding a dedicated `haunted_corridor` / `abandoned_house` floorboards floor module (cracked dusty planks without the royal carpet) will make indoor Vietnamese ghost stories feel even more authentic.
3. **Upload Custom PNG Verification:** Per-scene `Upload Custom PNG` is wired in `StoryStudio25DPage.tsx` with `URL.createObjectURL` / `URL.revokeObjectURL` cleanup and shares the exact `buildCustomCutoutBillboardProp` WebGL renderer proved by `still_01.png` and `still_02.png`.
