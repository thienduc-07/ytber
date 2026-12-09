# Phase D2 Cinematic 2.5D Graphics & Framing Overhaul — Verification Report

**Branch:** `feat/ricks-clips-25d-engine`  
**Story Remastered:** *Con Ma Nhà Họ Hứa* (Exact 10-scene Phase D1 manifest + single-voice locked Neural Edge-TTS & 25-cue Foley WAV `artifacts/phaseD1_audio/con_ma_audio_master.wav`)  
**Master Output:** `artifacts/phaseD2_remaster/con_ma_remaster.mp4`  
**Contact Sheet:** `artifacts/phaseD2_remaster/contact_sheet_10scenes.png` (`5×2` full 10-scene comparison)

---

## 1. Technical & Performance Telemetry (`ffprobe` + M3 8GB RAM)

| Metric | Value | Status |
| :--- | :--- | :--- |
| Resolution & Frame Rate | `1080×1920` (9:16 vertical), `30 fps` (`2,172` frames, `72.40s`) | PASS |
| Video Stream | H.264 High (`avc1.640028` / `yuv420p`, `7.50 Mbps`, progressive, bt709) | PASS |
| Audio Stream | AAC-LC (`mp4a.40.2`, `48 kHz` stereo, `179 kbps`, `72.47s`, locked `vi-VN-NamMinhNeural` + 25 Foley cues, `-14.0 LUFS`) | PASS |
| File Size | `66.27 MB` (`69,485,376` bytes) | PASS |
| Full 72.4s Post-Processed Render Speed | `25.42s` wall clock (**~85.4 FPS** with `EffectComposer` + `UnrealBloomPass` + GLSL cinema grading) | PASS |
| Peak Browser JS Heap (M3 8GB RAM) | `87.2 MB` (explicit `.dispose()` on `EffectComposer`, render targets, shaders, geometries, textures) | PASS |
| Frontend Build (`npm run build`) | `0` TypeScript / Vite errors (`2.58s`) | PASS |
| Backend Regression Suite (`pytest backend/tests/`) | **113 passed**, `0` failed (`25.68s`) | PASS |

---

## 2. Before (`video_1.mp4`) vs. After (`con_ma_remaster.mp4`) — Defect Resolution Audit

| Original Defect in `video_1.mp4` | Phase D2 Architectural Fix | Verified Result in Full-Res Stills |
| :--- | :--- | :--- |
| **1. Broken Framing & Invisible Climax** (Scene 9 stared at blank brown floor; Scenes 2 & 8 cropped characters off left edge) | `Story25DEngine.ts` macro lock-on (`focusOverride = heroActionTarget`), camera-attached screen-space keyhole mask (`camera.add(mesh)`, `renderOrder = 999`, `depthTest = false`), centered `scale_pop` pivot in `actionPrefabs.ts`, and auto-safe centered `character_beat` orbit/dolly bounds | **FIXED:** `scene_09.png` frames the terrifying bloodshot crimson-iris pale eye **100% bullseye dead-center** inside the hammered brass keyhole mask. `scene_02.png` and `scene_08.png` keep the servant centered inside the middle 65% of the 9:16 frame with zero edge cropping. |
| **2. Floating Props & Z-Overlap** (Rice tray floated mid-air next to butler's head; window bars bled through ghost girl's forehead) | Grounded `buildCustomCutoutBillboardProp` at `y = 0` (`propBuilder.ts`), real grounded table/runner anchors (`worldAssembler.ts`), strict Z-separation + `renderOrder = 25` for `ghost_apparition` (`cutoutCharacter.ts`) + recessed moonlight window well behind the character (`architecturalSets.ts`) | **FIXED:** `scene_04.png` and `scene_06.png` ground the steaming/empty wooden rice trays directly on the red corridor runner in front of the glowing threshold crack. `scene_05.png` renders the pale ghost girl cleanly in front of the glowing moonlight window with **zero window-bar Z-bleed**. |
| **3. Mismatched Acting** (Horror characters smiled happily and had comic white thought bubbles above their heads) | Added genre-locked `ActingToneMode` (`'normal' \| 'horror' \| 'noir'`) in `cutoutCharacter.ts` + automatic horror detection in `Story25DEngine.ts` suppressing all smiles and comic thought bubbles in `horror_eerie` / `slow_dread` | **FIXED:** `scene_02.png` shows tense worried brows & taut expression; `scene_08.png` shows pale wide eyes, raised hands, and cold sweat drops (`terrified_pale`). **Zero smiles and zero comic bubbles** across all 10 scenes. |
| **4. Crude Boxy Architecture & Flat Lighting** (Untextured boxes, sky gaps behind interior walls, flat muddy fog, zero bloom/glow) | Built `CinemaPostProcessor` (`postProcessing.ts`: `EffectComposer`, `UnrealBloomPass`, `ACESFilmicToneMapping`, GLSL film grain / warm-cool split-tone / optical vignette / chromatic shock), Fresnel GLSL volumetric shafts (`lightingRig.ts`), and 4-sided enclosed Saigon corridor + 3-story French Colonial Mansion dioramas (`architecturalSets.ts`) | **FIXED:** `scene_01.png` & `scene_10.png` showcase a full 3-story French colonial mansion with terracotta attic dormer, shuttered windows, arched veranda columns, glowing gateposts, Fresnel amber light shafts, rain streaks, and wet blue cobblestones. `scene_02.png`–`scene_08.png` feature ceiling-beamed enclosed antique rooms with damask wallpaper, wainscoting, Saigon cement tiles, cobwebs, flickering brass oil sconces, and deep `#0D1326` indigo shadows vs. `#FFB454` amber pools. |

---

## 3. Scene-by-Scene Honest Visual Inspection (`scene_01.png` – `scene_10.png`)

1. **`scene_01.png` (`establishing_wide`):** Strong cinematic opening. The 3-story French colonial mansion fills the 9:16 frame cleanly from wet cobblestone courtyard up through the arched veranda and glowing attic dormer. Fresnel volumetric amber beams stream softly without hard cone edges, rain streaks catch the light, and dust motes add atmospheric depth.
2. **`scene_02.png` (`character_beat`):** Enclosed antique Saigon corridor with visible damask wallpaper, wooden wainscoting, corner cobweb, Saigon patterned floor tiles, crimson runner, and warm flickering sconce glow. The servant is cleanly centered with a worried horror expression, cold sweat drop, warm amber rim highlight, and zero thought bubbles or floating props.
3. **`scene_03.png` (`action_sequence`):** Heavy dark-wood door frame inside the enclosed antique corridor with eerie floating cyan wisps, cobwebs, warm sconce rays, and glowing under-door crack. *Honest critique:* The front face of the dark wood door is fairly dark in mid-silhouette (relying on the brass knob & under-door glow for contrast); adding a subtle moonlight rim graze across its beveled panels in a future pass would increase wood-grain legibility further.
4. **`scene_04.png` (`macro_insert`):** Crisp close-up of the wooden tray carrying two steaming porcelain rice bowls and chopsticks grounded cleanly on the red runner outside the glowing door threshold. Zero floating or clipping.
5. **`scene_05.png` (`character_beat`):** Semi-translucent ghost girl (`char_daughter`) in pale áo dài centered inside the moonlight room with soft cyan bloom, cobwebs, wainscoted damask walls, and grounded dark wooden side table. **Zero window-bar Z-bleed.** *Honest critique:* The bright cyan moonlight bloom slightly washes out the upper left corner of her hair bangs — intentionally atmospheric for an apparition, though dialing window emissive intensity down ~10% would keep the upper hair outline even crisper.
6. **`scene_06.png` (`macro_insert`):** Clean continuity callback to Scene 4 — the exact same wooden tray now shows hollow empty porcelain bowls and resting chopsticks grounded on the red runner outside the locked door.
7. **`scene_07.png` (`action_sequence`):** Rattling dark locked door surrounded by cyan ghost wisps and antique corridor trim with subtle motion tilt during impact shake. Same minor note as Scene 3 regarding dark-panel specular fill.
8. **`scene_08.png` (`character_beat`):** Centered terrified servant (`terrified_pale`, raised hands, wide pale eyes, sweat drop, warm amber sconce rim light on hair and collar) inside the richly detailed corridor. Zero clipping, zero smiles, strong emotional lead-in to the climax.
9. **`scene_09.png` (`macro_insert` — CLIMAX):** **Complete transformation from `video_1.mp4`.** The ornate hammered brass keyhole mask sits rock-steady in camera screen space with antique escutcheon screws, framing the wide bloodshot white sclera, crimson veins, glowing red iris, and pinpoint dark pupil **dead-center** right above the caption `"MỘT CON MẮT"`.
10. **`scene_10.png` (`establishing_wide`):** Sweeping rainy closing shot of the French Colonial Mansion with glowing warm windows and volumetric shafts tying the visual arc back to Scene 1.

---

## 4. Files Delivered in Phase D2

- `frontend/src/engine25d/postProcessing.ts` — `CinemaPostProcessor` (`EffectComposer`, `RenderPass`, `UnrealBloomPass`, `OutputPass`, custom GLSL grain/split-tone/vignette/chromatic burst + full `.dispose()`).
- `frontend/src/engine25d/architecturalSets.ts` — Detailed 3-story French Colonial Mansion exterior diorama, 4-sided enclosed Saigon antique corridor/moonlight room diorama, and `addInkContourEdges` (`EdgesGeometry` `#1A1614` ink accents).
- `frontend/src/engine25d/lightingRig.ts` — Upgraded `createVolumetricLightShaft` to Fresnel edge-feathered additive GLSL cones (zero hard geometric edges).
- `frontend/src/engine25d/worldAssembler.ts` — Rich `#0D1326` indigo vs `#FFB454` amber `horror_eerie` palette, automatic diorama assembly, grounded prop table anchors, centered `primaryAnchor`, and atmospheric tinting on uploaded cyclorama backdrops.
- `frontend/src/engine25d/propBuilder.ts` — Grounded `buildCustomCutoutBillboardProp` at `y = 0`.
- `frontend/src/engine25d/actionPrefabs.ts` — Center-anchored `scale_pop` on `buildCustomSvgActor` so macro cutouts zoom cleanly in place.
- `frontend/src/engine25d/cutoutCharacter.ts` — Genre-locked `ActingToneMode` (`normal` / `horror` / `noir`) eliminating smiles and comic thought bubbles in horror/noir, plus `renderOrder` depth protection for ghosts.
- `frontend/src/engine25d/Story25DEngine.ts` & `frontend/src/engine25d/types25d.ts` — Integrated `CinemaPostProcessor`, camera-attached keyhole/foreground lens mask mounting, macro lock-on, auto-safe centered framing, chromatic shock bursts, and optional `customForegroundUrl`.
- `frontend/src/pages/StoryStudio25DPage.tsx` — Per-scene `Prop` / `BG` / `FG` illustrated layer uploads with automatic `URL.revokeObjectURL` cleanup.
- `scripts/render_phaseD2_con_ma_remaster.py` — Deterministic end-to-end Phase D2 visual proof runner producing `con_ma_remaster.mp4`, `scene_01.png`–`scene_10.png`, `contact_sheet_10scenes.png`, and `ffprobe.json`.
