# Phase C Visual & Technical Review Report — Cinematic Action Engine & Universal Any-Topic Scenery

## 1. Executive Summary
Phase C upgrades YTBER's `@RicksClips3000`-style 2.5D Hybrid Engine from talking-character rooms into a **third-person narrated animated film engine** capable of rendering **physical multi-scene action choreography** AND **any storytelling topic** purely from safe declarative JSON (`custom3DBlocks` + `customSvgSceneryLayers` + animated `custom_svg_actor` cutouts + optional curved 3D cyclorama backdrop).

All visuals render 100% through **Three.js (WebGL Metal)** + **WebCodecs (`avc1.64002a` + 48kHz Stereo AAC)** with zero `Math.random()` inside frame render loops (100% deterministic `(t, frameIndex, seed)` evaluation) and strict M3 8GB RAM `.dispose()` hygiene.

---

## 2. Quantitative Verification Summary

| Metric | Measured Result | Target / Constraint | Status |
|---|---|---|---|
| **Backend Test Suite** | `107 passed` (`test_story_art_director_25d.py` + full suite) | Zero regressions + Phase C tests | PASS |
| **Frontend Build** | `tsc -b && vite build` clean (`2.22s`, 0 errors) | Zero TypeScript / Vite errors | PASS |
| **Proof 1 MP4 Resolution & FPS** | `1080×1920`, `30.00 fps` (`658 frames`, `21.93s`) | `1080×1920@30fps` (~20s) | PASS |
| **Proof 1 Video / Audio Codecs** | H.264 High (`avc1.640028`, 7.51 Mbps) + AAC-LC 48kHz Stereo (192.8 kbps) | Standard Shorts H.264/AAC | PASS |
| **Proof 1 Export Speed & RAM** | **4.32s** (~152 FPS) · Peak JS Heap **43.9 MB** | Fast on MacBook Air M3 8GB | PASS |
| **Vietnamese Neural TTS** | `tts_engine_used = "edge_tts_neural"` (`vi-VN-NamMinhNeural`, 5/5 scenes) | Real Neural Edge-TTS (no fallback) | PASS |
| **Audio Loudness** | Integrated `-14.1 LUFS`, LRA `1.7 LU`, True Peak `-0.1 dBFS` (crash transient) | Target `-14 LUFS` | PASS (note below) |
| **Proof 2 Custom Topics** | `custom_topic_proof.png` (`1080×1920` 2-panel side-by-side) | Non-preset topics from JSON only | PASS |

---

## 3. Honest Visual Inspection — Proof 1 (`train_story_20s.mp4`)

All 6 full-resolution `1080×1920` stills (`still_01.png`–`still_06.png`) and `contact_sheet_20s.png` were visually inspected directly:

1. **`still_01.png` — Scene 1 (`establishing_wide`, frame 58):**
   - **What works well:** Clean sweeping golden-hour canyon vista with painterly terracotta earth, timber railway ties, metallic rails receding toward the twilight horizon, warm glowing atmospheric motes, and sculpted smooth sandstone canyon cliffs framing the edges. No character clutters the establishing shot.
   - **Critique:** Horizon line between the far end of the track and the sky dome is slightly abrupt; extending the distant track silhouette or adding one far-horizon mesa silhouettes could deepen the far background even further in future polish.

2. **`still_02.png` — Scene 2 (`macro_insert`, frame 166):**
   - **What works well:** Dramatic extreme close-up centered directly on the steel rail expansion joint with visible dark expansion gap, riveted metallic rail texture, brass fishplate bolts, and painted timber sleepers. Immediately communicates the physics of thermal rail expansion without needing a talking head.
   - **Critique:** In the initial pass the camera aimed between the ties and the rail emissive tint was overly bright orange; after polish (`cameraTargetOverride: [0.64, 0.22, 0.0]` and toned-down emissive intensity), the metallic steel reads authentically while still showing heat stress.

3. **`still_03.png` — Scene 3 (`action_sequence`, frame 330):**
   - **What works well:** Full heroic 3/4 diagonal framing of the multi-car 3D `steam_train` (iron boiler with gleaming brass bands, glowing headlamp halo, crimson engineer cab, coal tender, glowing warm passenger carriage, spoked wheels) rolling along the track while emitting thick, soft painterly gouache `smoke_puffs` rising into the twilight sky.
   - **Critique:** Expanding the `action_sequence` camera radius from `5.45m` to `7.45m` fixed the tight horizontal crop in the first pass so the entire locomotive, tender, carriage, and chimney smoke read clearly at mobile phone size.

4. **`still_04.png` — Scene 4 early (`action_sequence`, `continue_from_prev`, frame 420):**
   - **What works well:** Seamless visual continuation from Scene 3's train position. The segmented steel rails visibly kink sideways into a dramatic S-curve snake right beneath the locomotive's wheels synced to the caption `"NGỜ VẶN XOẮN"`, with rising chimney smoke and canyon mesas in background.

5. **`still_05.png` — Scene 4 peak (`action_sequence`, derailment impact, frame 441):**
   - **What works well:** Multi-car derailment physics (`derail_tilt`) violently pitches and rolls the locomotive off the twisted rails while golden-orange ballistic **`sparks_burst`** streaks arc high across the canyon cliff, earthy **`dust_kickup`** billows near the wheels, and synchronized camera impact shake (`shakeIntensity: 0.24`) tilts the horizon line right on the crash beat.

6. **`still_06.png` — Scene 5 (`character_beat`, frame 610):**
   - **What works well:** Crisp cut back to the ink-outlined 2D cartoon cast (`#1A1614` bold outlines, warm amber rim-light, rolled blueprint prop, smooth canyon cliff behind). A subtle 2px transparent neck gap noticed on the `slim` build in the first pass was fixed in `cutoutCharacter.ts` (`neckHeight = Math.max(76, sY - neckTopY + 18)`) — zero seams remain in the final still.
   - **Critique:** Because `depth_reveal` swings from Boss (foreground) to Engineer (midground), `still_06.png` captures the Engineer reacting calmly while the Boss appears in the first half of Scene 5.

---

## 4. Honest Visual Inspection — Proof 2 (`custom_topic_proof.png`)

Inspected `custom_topic_proof.png` (`1080×1920` side-by-side comparison) plus full-resolution `custom_topic_panelA.png` and `custom_topic_panelB.png` — **both built 100% from declarative JSON `custom3DBlocks` + `customSvgSceneryLayers` (+ animated `custom_svg_actor` cutouts) with zero preset architecture:**

- **Panel A (*Làng quê Việt Nam cổ với cổng làng, lũy tre và đèn dầu*):**
  - Recognizable ancient Vietnamese village brick archway (`arch` + plastered pillars + tiered red terracotta `cone` roofs + brick courtyard pathway + glowing `glow` oil lamps + stone water well) layered seamlessly between 3D Z-depth pop-up SVG layers (distant hills/temple silhouette in `background`, lush ink-outlined bamboo groves in `midground`, overhanging traditional oil lantern & grass blades in `foreground`) with drifting warm fireflies.
- **Panel B (*Bên trong mạch máu người với dòng hồng cầu chuyển động*):**
  - Unmistakable crimson organic arterial vessel tunnel assembled from `material: "organic"` 3D arches, tubular wall ridges, and glowing biological plasma nodes (`material: "glow"`), with 4 bold `#1A1614` ink-outlined biconcave red blood cells (`custom_svg_actor` + `float_glide`) smoothly gliding down the bloodstream!
- **Critique / Next Opportunity:** In `custom_topic_proof.png`, cropping `780px` horizontally from each `1080×1920` panel nicely highlights the central village gate and blood cells side-by-side, though Panel A's far-left foreground oil lantern clips slightly at the left frame edge in the 2-panel crop (it is fully visible in `custom_topic_panelA.png`). Also, adding an optional post-AAC brickwall limiter (`alimiter=limit=-1.2dB`) in `audio_mastering.py` can ensure even extreme `derail_crash` transients stay strictly below `-1.0 dBTP` (currently `-0.1 dBFS` on that single crash spike vs `-1.8 dBFS` in Pass 1).

---

## 5. Artifacts Produced
- `artifacts/phaseC_action_demo/train_story_20s.mp4` (`20.15 MB`, `1080×1920@30fps`, `21.93s`, H.264/AAC)
- `artifacts/phaseC_action_demo/still_01.png` – `still_06.png` (6 full-res `1080×1920` stills covering every beat)
- `artifacts/phaseC_action_demo/contact_sheet_20s.png` (3×2 visual beat grid)
- `artifacts/phaseC_action_demo/custom_topic_proof.png` (side-by-side `1080×1920` Any-Topic comparison)
- `artifacts/phaseC_action_demo/ffprobe.json`
- `artifacts/phaseC_action_demo/PHASE_C_REPORT.md`
