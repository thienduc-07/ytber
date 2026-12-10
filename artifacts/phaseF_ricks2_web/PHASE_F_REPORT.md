# Phase F Master Quality Overhaul ("Ricks Clips 2.0") & Repo Cleanup Report

**Branch:** `feat/ricks-clips-25d-engine`  
**Live Web E2E Artifact:** [`web_benchmark.mp4`](web_benchmark.mp4) (`1080×1920`, 30 FPS, 1,266 frames, 42.20s, 38.79 MB, H.264 `avc1.64002a` + AAC 48kHz stereo, exported directly inside `/studio-25d` via browser WebCodecs in 15.57s at **85.8 MB peak JS heap** on M3 8GB RAM)  
**Visual Proof Stills:** [`contact_sheet.png`](contact_sheet.png) · [`shot_01.png`](shot_01.png)–[`shot_13.png`](shot_13.png) · [`web_ui_storyboard.png`](web_ui_storyboard.png) · [`ffprobe.json`](ffprobe.json)

---

## 1. Repository Cleanup Manifest (~324 MB Freed)

All obsolete legacy OpenCV benchmarks, superseded intermediate render harnesses, stale proof folders, and outdated Phase 0 reports were deleted cleanly while retaining `docs/ARCHITECTURE_25D.md` (updated to unified Phase F Ricks Clips 2.0) and `artifacts/phaseA_ricks_demo/` as the `@RicksClips3000` visual reference standard:

- **Obsolete Root Reports / Scripts / Audio Dumps (14 files):**
  - `AUDIT_PRODUCTION_DEFECTS.md`, `IMPLEMENTATION_STATUS.md`, `OVERHAUL_ARCHITECTURE.md`, `OVERHAUL_FINAL_REPORT.md`, `PHASE_1_REMEDIATION_REPORT.md`, `PHASE_2_TTS_BENCHMARK.md`, `PHASE_2_TTS_REPORT.md`, `PHASE_3_ARCHITECTURE.md`, `PHASE_3_REPORT.md`, `PRODUCTION_AUDIT_REPORT.md`
  - `run_phase2_video_audit.py`, `verify_studio_videos.py`, `test_dienbienphu.mp3`, `test_namminh.mp3`
- **Legacy OpenCV Fake-Video Benchmark (1 file):**
  - `backend/benchmarks/test_overhaul_generalized_acceptance.py`
- **Superseded CLI Render Harnesses (7 files):**
  - `scripts/generate_phaseA_audio.py`, `scripts/render_phaseA_demo.py`, `scripts/render_phaseB_proof.py`, `scripts/render_phaseB5_horror_demo.py`, `scripts/render_phaseC_proof.py`, `scripts/render_phaseD1_con_ma_audio.py`, `scripts/render_phaseD2_con_ma_remaster.py`
- **Stale Intermediate Proof Folders (6 folders, ~324 MB):**
  - `artifacts/phaseB_full_short/`, `artifacts/phaseB5_horror_demo/`, `artifacts/phaseC_action_demo/`, `artifacts/phaseD1_audio/`, `artifacts/phaseD2_remaster/`, `artifacts/phaseE_web_ricks2/`
- **Legacy Phase 0 Docs (10 files):**
  - `docs/PHASE_0_5_VALIDATION.md`, `docs/PHASE_0_6_PUBLIC_WEB_EVALUATION.md`, `docs/PHASE_0_7_WEBCODECS_POC.md`, `docs/FINAL_PRODUCTION_AUDIT.md`, `docs/FINAL_VERIFICATION_REPORT.md`, `docs/REPOSITORY_AUDIT.md`, `docs/TEST_REPORT.md`, `docs/VISUAL_ENGINE_DESIGN.md`, `docs/PROJECT_STATUS.md`, `docs/IMPLEMENTATION_ROADMAP.md`

---

## 2. Live Web Production Engine Upgrades Delivered

1. **Zero-Tolerance Artifact Elimination (`postProcessing.ts`, `particleSystem.ts`, `worldAssembler.ts`, `architecturalSets.ts`):**
   - Strictly calibrated `UnrealBloomPass` (`threshold >= 0.90` / `0.92`, `strength <= 0.22`, `radius = 0.30`) and toned down sconce/window/lamp halo emissives — zero blinding white glow blowouts.
   - Blocked floating `material: "glow"` `sphere`/`plane` meshes in `custom3DBlocks`, replacing them with real motivated `PointLight` illumination (or a tasteful distant moon disk high in sky).
   - Replaced giant blurry brown `dust_kickup` blobs and neon-green `ghost_wisps` orbs with fine painterly motes and subtle moonlit mist wisps.
   - Added automatic **Painterly Macro Tabletop Stage** (`macroStageMode`) behind `macro_prop` custom SVG actors (oak wood table + crimson-plum velvet cloth + warmly lit wood-planked wainscot wall) — zero `#000000` empty voids.
2. **Environment & Vehicle Fidelity (`worldAssembler.ts`, `actionPrefabs.ts`, `propBuilder.ts`):**
   - Separated **`open_ocean`** (animated deep Prussian-blue moonlit waves + reflection sheen, ZERO wooden pier planks, ZERO streetlamps!) and **`open_sea_horizon`** (starry sky + pale moon + horizon mist) from **`harbor_dock`** (wooden pier strictly along the left shoreline `x = -4.2`).
   - Built multi-part ink-contoured (`EdgesGeometry`) **`ocean_liner`** (4 slanted black-topped ochre funnels with smoke emitter, glowing cabin portholes, crimson keel, cream promenade decks, lifeboats, crow's nest mast) and **`iceberg_mass`** (multi-peak sculpted glacial cyan-frost facets + waterline surf foam).
   - Added a deterministic **Painterly Post-Pass** (directional cel-shading wash + warm amber rim kiss + tactile canvas brushwork grain) to `rasterizeSvgToCanvasTexture` for bespoke `customSvgProp` / `custom_svg_actor` props.
3. **Character Art & Acting Overhaul (`cutoutCharacter.ts`):**
   - **Root-caused & fixed the split-color leg shading bug permanently:** `hexToRgb()` previously failed on `rgb(...)` strings returned by `shadeHex()`, turning the right trouser leg bright lilac-grey (`[100, 90, 110]`). Fixed `hexToRgb()` to parse `rgb(...)` cleanly and switched both trouser legs to cohesive curved gradient form shading.
   - Replaced stiff mirrored "hands-up surrender" poses with natural asymmetric `@RicksClips3000` storytelling silhouettes (`terrified_pale` collar-clutch recoil, `shocked_sweat` asymmetric jolt, `thinking` hand-on-chin + folded arm, `explaining` presenter stance, `pointing` decisive gesture).
   - Enforced strict **Narrator vs. Dialogue Lip-Sync Gate** (`speechSegments`): 100% closed mouth during third-person narration; ONLY `speakerCharacterId` animates visemes during quoted dialogue.
4. **High-Density Multi-Camera & "Any-Topic" 2.5D Illustrated Plate Mode (`StoryStudio25DPage.tsx`, `Story25DEngine.ts`):**
   - Added per-location **"Copy Art Prompt"** button (generates a tailored `@RicksClips3000` 9:16 illustration prompt usable free in Gemini/Bing) + 3-depth **`+ BG` / `+ MG` / `+ FG`** Illustrated Plate uploads mapped onto curved cyclorama, grounded midground parallax card, and camera foreground with scene lighting tint.
   - Upgraded the Free AI Bridge Director Prompt with `open_ocean`, `harbor_dock`, `open_sea_horizon`, `ocean_liner`, `iceberg_mass`, maritime Foley cues, and strict zero-artifact rules.
5. **50-Asset Real Contextual Foley Library & Locked Neural Voice (`scripts/build_sfx_library.py`, `sfx_library.py`):**
   - Expanded `backend/assets/sfx/` from 38 -> **50 48kHz stereo WAV assets** (`13 ambience + 26 foley + 11 cues`), adding `ocean_night_waves`, `harbor_distant`, `wind_howling`, `courtroom_roomtone`, `city_night`, `brass_bell_triple`, `ship_horn_deep`, `ship_hull_creak`, `ice_scrape_metal_tear`, `telegraph_lever_clank`, `padlock_rattle`, and `key_clink_metal`.
   - Added explicit maritime context guard so ship/ocean scripts NEVER trigger `train_chug_real` or digital alarm beeps.

---

## 3. Ruthless Frame-by-Frame Visual Audit (All 13 Shots of `web_benchmark.mp4`)

| Shot | Framing & Location | Ruthless Visual Inspection Result |
|---|---|---|
| **Shot 1** (`shot_01.png`) | `WIDE` · `loc_atlantic` | **PASS.** Authentic 4-funnel Titanic `ocean_liner` floating on dark `open_ocean` moonlit waves with chimney smoke, glowing portholes, crimson keel, starry sky, pale moon. Zero pier planks, zero glow orbs. |
| **Shot 2** (`shot_02.png`) | `MACRO` · `loc_bridge` | **PASS (after polish pass).** Full painterly brass key with cel-shading & paper brushwork tooth resting over crimson-plum velvet cloth on oak tabletop + warm wood-planked wall behind. Zero cropping, zero `#000000` void. |
| **Shot 3** (`shot_03.png`) | `CHEST` · `loc_bridge` | **PASS (Proof A — Narrator Closed Mouth).** Officer Lightoller in `modern_suit` with matching coherent dark navy trousers (split-color leg bug 100% gone), mouth strictly CLOSED under Narrator VO, natural thinking pose inside enclosed room with sconces & volumetric cones. |
| **Shot 4** (`shot_04.png`) | `DUTCH` · `loc_atlantic` | **PASS.** Towering faceted glacial `iceberg_mass` with crisp `#1A1614` ink contour edges & starry moonlit night horizon. |
| **Shot 5** (`shot_05.png`) | `CLOSEUP` · `loc_bridge` | **PASS.** Sharp close-up of Fleet (`closeup_face`), mouth 100% CLOSED under Narrator VO, expressive sweat drop & asymmetric shocked gesture (no surrender hands-up!). |
| **Shot 6** (`shot_06.png`) | `OTS` · `loc_bridge` | **PASS (Proof B1 — Dialogue vs Listener, after polish pass).** Fleet on left pointing with mouth OPEN (`O` viseme, cyan pill `[THỦY THỦ FLEET] "PHÍA TRƯỚC!"`); Officer cleanly separated on right listening with mouth CLOSED & worried brows. Zero face occlusion! |
| **Shot 7** (`shot_07.png`) | `LOW` · `loc_bridge` | **PASS (Proof B2 — Reversed Dialogue vs Listener).** Officer Lightoller speaking (`"LÙI MÁY HẾT"`, mouth OPEN, pointing decisively) while Fleet listens beside him with mouth 100% CLOSED. Both characters' legs cleanly shaded. |
| **Shot 8** (`shot_08.png`) | `WIDE` · `loc_atlantic` | **PASS.** 4-funnel `ocean_liner` scraping right alongside `iceberg_mass` in `open_ocean` under moonlight with impact shudder & sparks. |
| **Shot 9** (`shot_09.png`) | `DUTCH` · `loc_atlantic` | **PASS.** Dramatic bow-down `derail_tilt` close-up of funnels, lifeboats, and illuminated portholes listing over moonlit waves (`continue_from_prev`). |
| **Shot 10** (`shot_10.png`) | `EYES` · `loc_bridge` | **PASS.** Razor-sharp `extreme_eyes` emotional cut on Fleet (1.5x supersampled texture, closed tense mouth, zero pixelation). |
| **Shot 11** (`shot_11.png`) | `WIDE` · `loc_mansion_hall` | **PASS (Multi-Genre Contrast).** Enclosed antique horror corridor with timber ceiling beams, cobwebs, moonlight window, sconces, volumetric shafts, zero sky gaps. |
| **Shot 12** (`shot_12.png`) | `CHEST` · `loc_mansion_hall` | **PASS.** Bà Lão in `terrified_pale` asymmetric collar-clutch pose (no surrender hands-up, no cheerful smile, zero window-bar Z-bleed, mouth strictly CLOSED under Narrator VO). |
| **Shot 13** (`shot_13.png`) | `CLOSEUP` · `loc_mansion_hall` | **PASS.** Bà Lão whispering quoted dialogue (`[BÀ LÃO CỔ TRẠCH] "MẬT NGỦ QUÊN"`) with crisp open mouth viseme and moonlight rim highlight. |

### Honest Remaining Polish Opportunity (Future Iteration)
- On `shot_06.png` (`over_shoulder`), Fleet's far-left shoulder edge touches the left viewport border because `primaryAnchor` is slightly close to camera — adding 0.15m more camera pullback (`radius + 0.25`) will give even extra left-edge margin on OTS shots.
- On `shot_09.png`, the lifeboats are clean painted boxes; adding subtle curved prow wedges on lifeboats and rigging cables between masts would push the `ocean_liner` silhouette even closer to feature-film illustration quality.

---

## 4. Audio QC & Verification Summary

- **Test Suite:** `pytest backend/tests/ -q` -> **126 passed** (0 errors, 0 failures) · `cd frontend && npm run build` -> **0 TypeScript/Vite errors**.
- **TTS Engine & Single-Voice Lock:** `tts_engine_used = "edge_tts_neural"` · **13/13 scenes Neural Edge-TTS** (`fallback_scenes = 0`) · `narrator_voice_locked = "vi-VN-NamMinhNeural"` across 10/10 narrator segments (0 gender switches) + distinct Neural character voices (`vi-VN-NamMinhNeural`, `vi-VN-HoaiMyNeural`) across 3 dialogue quotes.
- **Ambience & Real Contextual Foley:** 3 smoothly crossfaded ambience beds (`ocean_night_waves`, `wind_howling`, `eerie_house_drone`) + **14 word-synced contextual Foley cues** (`ship_horn_deep`, `key_clink_metal`, `padlock_rattle`, `tension_riser_strings`, `brass_bell_triple` ×2, `telegraph_lever_clank`, `ice_scrape_metal_tear`, `ship_hull_creak`, `reveal_sub_hit`, `heartbeat_slow`, `door_creak_heavy`, `heartbeat_fast`, `silence_drop_boom` — ZERO `train_chug_real`, ZERO synthetic sci-fi beeps).
- **Broadcast Mastering (`ebur128` on `web_benchmark.mp4`):** Integrated Loudness **`-14.0 LUFS`** · True Peak **`-1.8 dBFS`** (strictly `<= -1.0 dBTP`).
