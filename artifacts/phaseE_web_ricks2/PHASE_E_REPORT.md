# Phase E + E.2 ("Ricks Clips 2.0" Live Web Production & High-Density Multi-Camera) — Verification Report

**Branch:** `feat/ricks-clips-25d-engine`  
**Live Workflow Tested:** Real FastAPI (`uvicorn backend.main:app`) + Real Vite Frontend (`/studio-25d` -> `StoryStudio25DPage.tsx`) -> Live `POST /api/v1/director/story-25d/plan` -> Live WebGL Storyboard & Browser WebCodecs **Render MP4** export (zero standalone render hacks).  
**Test Script:** *"Đôi Mắt Sau Tấm Ảnh Thờ"* (6-line Vietnamese horror script mixing third-person narration AND quoted character dialogue by **Bà Lão** and **Minh**).  
**Exported MP4:** `artifacts/phaseE_web_ricks2/web_exported_ricks2.mp4`

---

## 1. Technical, High-Density Rapid-Cut & M3 8GB RAM Telemetry (`ffprobe` + EBU R128)

| Metric | Measured Result | Status |
| :--- | :--- | :--- |
| Resolution & Frame Rate | `1080×1920` (9:16 vertical), `30 fps`, `1,472` frames (`49.07s`) | PASS |
| **Rapid-Cut Multi-Camera Density (Phase E.2)** | **`21` rapid shots** across `49.07s` -> **`2.34s` average per shot** (`25.7 shots/min`, within `@RicksClips3000`'s 20–32 shots/min target!) | PASS |
| **Reusable `locations[]` & Zero-Rebuild Cache** | **`4` reusable 3D locations** (`loc_mansion_ext`, `loc_altar_hall`, `loc_corridor_dark`, `loc_moonlight_room`) with `foregroundFrameStyle` (`pillar`, `curtain`, `doorframe`); **`13` location builds across `21` shots** (8 full 3D set rebuilds skipped in GPU memory!) | PASS |
| Browser Export Speed & Peak RAM | `19.05s` wall clock (**~77.3 FPS** with `EffectComposer` + `UnrealBloomPass` + `768×1536` close-up character textures), Peak JS Heap **`89.8 MB`** | PASS |
| Video & Audio Streams | H.264 High (`avc1.640028` / `yuv420p`, `45.19 MB`) + AAC-LC (`48 kHz` stereo, `mp4a.40.2`) | PASS |
| TTS Engine & Single-Voice Lock | `edge_tts_neural` (`21/21` shots, `0` fallbacks); Narrator strictly locked to **`vi-VN-NamMinhNeural`** (`single_voice_locked: true`, `15` narrator segments, `0` gender switches) | PASS |
| Distinct Character Dialogue Voices | `6` rapid dialogue segments across **`vi-VN-HoaiMyNeural`** (Bà Lão, elder warm pitch-shift `-1.6` st) & **`vi-VN-NamMinhNeural`** (Minh, youthful presence pitch-shift `+1.8` st), batched by voice | PASS |
| Multi-Layer Foley & Ambience | `22` word-synced real Foley cues (`thunder_distant`, `match_ignite`, `clock_chime_midnight`, `whisper_eerie`, `door_creak_heavy`, `breath_gasp_fear`, `heartbeat_slow`) + `0.4s` crossfaded ambience beds | PASS |
| EBU R128 Loudness (Measured on MP4) | Integrated: **`-14.0 LUFS`**, True Peak: **`-1.9 dBFS`** (`<= -1.0 dBTP`, zero clipping) | PASS |
| Frontend Production Build | `cd frontend && npm run build` — `0` errors (`2.40s`) | PASS |
| Backend Regression Suite | `pytest backend/tests/` — **121 passed**, `0` failed (`23.10s`) | PASS |

---

## 2. Visual Proof Inspection (Extracted Directly from `web_exported_ricks2.mp4`)

### Phase E.2 High-Density Framing Presets & `microBeats[]`
- **`proof_E2_extreme_eyes.png` (`extreme_eyes`):** Eye-height-calibrated (`getEyeHeightMeters()`) ultra-tight horror/drama cut framing Bà Lão's razor-sharp `768×1536` radial-gradient eyes, brows, rim light, and open speaking mouth (`BÀ LÃO` `"NHÌN VÀO ĐÔI"`) dead center.
- **`proof_E2_closeup_face.png` (`closeup_face`):** Razor-sharp face & shoulder close-up with hand near collar, warm golden veranda rim light, **100% CLOSED mouth during narrator VO**, cleanly above `"THU DỌN DI"`.
- **`proof_B2_other_speaker_dialogue.png` (`medium_chest` / `closeup_face` dialogue):** Tight dramatic close-up of Minh bathed in moonlight bloom + chromatic edge burst, trembling hands raised, rounded `small_o` cartoon viseme speaking `"BÀ ƠI,"` above the cyan `MINH` speaker pill.
- **`proof_E2_dutch_tilt.png` (`dutch_tilt`):** Crisp `±8°` tilted horizon inside the enclosed antique corridor with warm volumetric sconce rays and both characters framed chest-up with 100% closed mouths during narrator VO.
- **`proof_E2_over_shoulder.png` (`over_shoulder`):** Foreground/midground depth framing with layered velvet curtain edge and antique room parallax. *(Honest critique: in 2-character OTS shots where both characters share similar height, pushing the foreground character slightly further left (`-0.25m` X offset during OTS) will expose even more of the midground character's face.)*
- **`contact_sheet_web_e2e.png` (16-panel 4×4 rapid-cut overview):** Confirms dynamic shot-to-shot contrast (`wide_establishing` -> `over_shoulder` -> `closeup_face` -> `low_angle_hero` -> `dutch_tilt` -> `medium_chest` -> `extreme_eyes` -> `macro_prop`), live hand-inked `callout_pop` micro-beats (`KẸT MỞ!`, `BẤT NGỜ!`), periodic eye blinks, zero smiles or comic bubbles in horror, and zero bare-box sky gaps.
- **`web_ui_storyboard.png`:** Real live `/studio-25d` Web UI displaying the **Reusable 3D Locations Strip** (`4 Locations · Zero-Rebuild Cache · Avg 2.34s / shot · 21 rapid cuts`), bespoke Character Cast Sheet, and per-shot `WIDE`/`OTS`/`CLOSEUP`/`LOW`/`CHEST`/`EYES`/`DUTCH` badges + `NARRATOR (Silent)` / `DIALOGUE (Lip-Sync: ...)` pills.

### Strict Narrator vs. Dialogue Lip-Sync Gate
- **Narrator VO (`proof_A_narrator_closed_mouth.png`, `proof_E2_closeup_face.png`, `proof_E2_dutch_tilt.png`):** All on-screen characters keep mouths **100% strictly CLOSED** while acting expressively with eyes, brows, blinks, and gestures.
- **Quoted Dialogue (`proof_B_dialogue_speaking_vs_listener.png`, `proof_B2_other_speaker_dialogue.png`, `proof_E2_extreme_eyes.png`):** ONLY `speakerCharacterId` animates snappy 5-shape cartoon visemes (`A`, `E`, `O`, `M`, `rest`) above their cyan speaker caption pill while listeners stay strictly closed-mouth.

---

## 3. Files Delivered in Phase E.2

- `frontend/src/engine25d/types25d.ts` — Added `FramingPreset` (8 camera presets), `LocationSpec`, `ForegroundFrameStyle`, `MicroBeatSpec` (5 kinetic micro-beat actions), and `locations[]` + `shots[]` on `Story25DManifest`.
- `backend/providers/story_art_director.py` — Added `_split_script_into_rapid_shots` (`<= 3.5s` soft max, 20–32 shots/min), `_build_reusable_locations` (3–5 reusable sets), `sanitize_locations`, `sanitize_micro_beats`, `_pick_contrasting_framing_preset`, `_build_shot_micro_beats`, and dual-schema import (`{ locations[], shots[] }` + backward-compatible `{ scenes[] }`).
- `backend/providers/audio_mastering.py` — Batched character dialogue synthesis by voice (matching narrator batching for fast 20–32 shot TTS), tightened same-location cut gaps, and mirrored `manifest["shots"] = scenes`.
- `frontend/src/engine25d/cutoutCharacter.ts` — Upgraded to `1.5×` supersampled `768×1536` character textures with radial iris gradients, dual catchlights, lash/lid ink accents, nose-bridge shadow, distance-scaled `inkScale`, and `getEyeHeightMeters()`.
- `frontend/src/engine25d/Story25DEngine.ts` & `frontend/src/engine25d/worldAssembler.ts` — Implemented Zero-Rebuild Location Caching (`activeLocationKey` + `clearActiveShotOverlays()`), all 8 `framingPreset` eye-calibrated cameras, layered foreground architectural edge framing (`doorframe`/`curtain`/`pillar`), and deterministic in-shot `microBeats[]` (`camera_punch`, `pose_snap`, `light_flicker`, `gaze_shift`, `callout_pop`).
- `frontend/src/pages/StoryStudio25DPage.tsx` — Added Reusable 3D Locations Strip, per-shot `framingPreset` & `microBeats` badges, `locationBuilds` export telemetry, and Phase E.2 Free AI Bridge prompt.
- `backend/tests/test_phase_e_ricks2.py` & `backend/tests/test_story_art_director_25d.py` — Added Phase E.2 tests for high-density rapid shot splitting, contrasting framing presets, `locations[]`/`shots[]` import, and `microBeats[]` validation.
