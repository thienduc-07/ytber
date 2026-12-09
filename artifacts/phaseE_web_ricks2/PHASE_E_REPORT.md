# Phase E ("Ricks Clips 2.0" Live Web Production Pipeline) — Verification Report

**Branch:** `feat/ricks-clips-25d-engine`  
**Live Workflow Tested:** Real FastAPI (`uvicorn backend.main:app`) + Real Vite Frontend (`/studio-25d` -> `StoryStudio25DPage.tsx`) -> Live `POST /api/v1/director/story-25d/plan` -> Live WebGL Storyboard & Browser WebCodecs **Render MP4** export (zero standalone render hacks).  
**Test Script:** *"Đôi Mắt Sau Tấm Ảnh Thờ"* (6-line Vietnamese horror script mixing third-person narration AND quoted character dialogue by **Bà Lão** and **Minh**).  
**Exported MP4:** `artifacts/phaseE_web_ricks2/web_exported_ricks2.mp4`

---

## 1. Technical, Audio & M3 8GB RAM Telemetry (`ffprobe` + EBU R128 on Live Web MP4)

| Metric | Measured Result | Status |
| :--- | :--- | :--- |
| Resolution & Frame Rate | `1080×1920` (9:16 vertical), `30 fps`, `1,376` frames (`45.87s`) | PASS |
| Video Stream | H.264 High (`avc1.640028` / `yuv420p`, `7.53 Mbps`, progressive, bt709) | PASS |
| Audio Stream | AAC-LC (`mp4a.40.2`, `48 kHz` stereo, `174 kbps`, `45.93s`) | PASS |
| File Size | `42.12 MB` (`44,165,447` bytes) | PASS |
| Browser Export Speed & Peak RAM | `16.55s` wall clock (**~83.1 FPS** with `EffectComposer` + `UnrealBloomPass` + GLSL grading), Peak JS Heap **`85.9 MB`** | PASS |
| TTS Engine & Single-Voice Lock | `edge_tts_neural` (`10/10` scenes, `0` fallbacks); Narrator strictly locked to **`vi-VN-NamMinhNeural`** (`single_voice_locked: true`, `10` narrator segments, `0` gender switches) | PASS |
| Distinct Character Dialogue Voices | `3` quoted dialogue segments across **`vi-VN-HoaiMyNeural`** (Bà Lão, elder warm pitch-shift `-1.6` st) & **`vi-VN-NamMinhNeural`** (Minh, youthful presence pitch-shift `+1.8` st) | PASS |
| Multi-Layer Foley & Ambience | `12` word-synced real Foley cues (`thunder_distant`, `match_ignite`, `clock_chime_midnight`, `whisper_eerie`, `door_creak_heavy`, `breath_gasp_fear`, `heartbeat_slow`) + `0.4s` crossfaded ambience beds (`rain_night_heavy`, `eerie_house_drone`, `warm_hearth`, `forest_night_crickets`, `city_traffic_distant`) | PASS |
| EBU R128 Loudness (Measured on MP4) | Integrated: **`-14.1 LUFS`**, True Peak: **`-2.1 dBFS`** (`<= -1.0 dBTP`, zero clipping) | PASS |
| Frontend Production Build | `cd frontend && npm run build` — `0` errors (`2.32s`) | PASS |
| Backend Regression Suite | `pytest backend/tests/` — **119 passed**, `0` failed (`25.00s`) | PASS |

---

## 2. Visual Proof Inspection (Extracted Directly from `web_exported_ricks2.mp4`)

### Frame Proof A — During Third-Person Narrator Voice-Over (`proof_A_narrator_closed_mouth.png`, `t = 3.668s`)
- **Active Audio Segment:** `kind: "narrator"` (*"Minh bước vào gian nhà gỗ cũ kỹ cuối làng để thu dọn di vật,"* spoken by locked `vi-VN-NamMinhNeural`).
- **Verified Visual Behavior:** BOTH **Bà Lão** (foreground-left, pointing expressively with furrowed brows) AND **Minh** (midground-right, holding glowing lantern, worried brows) keep their mouths **100% strictly CLOSED**. Zero unintended lip-sync during narrator voice-over.

### Frame Proof B — During Quoted Character Dialogue (`proof_B_dialogue_speaking_vs_listener.png` & `proof_B2_other_speaker_dialogue.png`)
- **`proof_B` (`t = 21.816s`, `Bà Lão` speaking `"MẮT SAU TẤM"`):** **ONLY Bà Lão's mouth is open & animating** (`wide_a` cartoon viseme with upper teeth & tongue) above the distinct cyan `BÀ LÃO` speaker caption pill; the listening **ghost apparition** in midground keeps a **100% CLOSED** mouth with zero window-bar Z-bleed.
- **`proof_B2` (`t = 29.009s`, `Minh` speaking `"RA TRONG CĂN"`):** **ONLY Minh's mouth is open & animating** (`wide_a` viseme, short male hair, worried furrowed brows, glancing right toward Bà Lão) above the cyan `MINH` speaker caption pill; **Bà Lão** listening in midground-right keeps her mouth **100% CLOSED**, glancing left back toward Minh.

### Frame Proof C — Live Web 3D Graphics, Architecture & Framing (`proof_C1_exterior_facade.png`, `contact_sheet_web_e2e.png`, `web_ui_storyboard.png`)
- **Exterior (`proof_C1_exterior_facade.png`, `t = 0.87s`):** Automatically generated 3-story French colonial mansion in pouring rain with glowing terracotta attic dormer, shuttered windows, arched veranda columns, glowing gateposts, soft Fresnel volumetric amber light shafts, and wet blue cobblestones — with zero standalone scripts or manual overrides.
- **Enclosed Interior (`proof_A`, `proof_B`, `proof_B2`, `contact_sheet_web_e2e.png`):** Every indoor scene automatically renders inside an enclosed 4-sided ceiling-beamed antique Saigon room/corridor with damask wallpaper, wainscoting, cobwebs, flickering brass oil sconces, volumetric rays, grounded ink-outlined prop stands, and centered 2-character depth framing. Zero bare-box sky gaps, zero floating props, zero cheerful smiles or comic thought bubbles in horror.
- **Live Web UI (`web_ui_storyboard.png`):** Shows bespoke Character Cast Sheet (`Bà Lão`, `Minh`, `Bóng người Giấu mặt`), 1-frame WebGL thumbnails, `WIDE`/`CHARACTER` shot badges, `NARRATOR (Silent)` / `DIALOGUE (Lip-Sync: ...)` pills, ambience bed + SFX count badges, locked TTS engine status, and the toggleable Kinetic Captions control.

### Honest Visual Critiques & Remaining Polish Opportunities
1. **Scene 8 (`macro_insert` door creak in `contact_sheet_web_e2e.png`):** The macro close-up on the creaking wooden door zooms very tightly onto the lower brass doorknob edge, making the dark door face read quite dark. Pulling `macro_insert` default distance slightly back (`+0.55m`) for `wooden_door_frame` will frame the full door edge + light crack even better.
2. **Scene 5 & 7 (`propSpec` sign on the right edge):** Auto-generated `warning_sign` / `document` props on the right pedestal sit close to the right edge of the 9:16 frame when two characters are on screen simultaneously, partially cropping the headline text. Suppressing generic text pedestals on 2-character dialogue scenes (when no explicit `customSvgProp` is present) will keep dialogue frames even cleaner.

---

## 3. Production Files Updated in Phase E

- `frontend/src/engine25d/types25d.ts` — Added `SpeechSegmentSpec`, `GazeTarget`, `cameraPunchAtSec`, `showCaptions`, and caption `kind`/`speakerName`.
- `backend/providers/story_art_director.py` — Added quote-safe Vietnamese scene splitting, `parse_vietnamese_speech_segments`, `sanitize_speech_segments`, strictly dialogue-gated viseme generation, named character cast profiling (`Bà Lão`, `Minh`), horror folklore keyword expansion, and horror-safe secondary poses.
- `backend/providers/audio_mastering.py` — Strict single-voice narrator lock across all `narrator` segments + distinct Neural character dialogue synthesis (`_select_dialogue_voice_and_shift`, `_apply_dialogue_character_fx`) + RMS amplitude-gated 5-shape cartoon visemes strictly inside `dialogue` windows.
- `frontend/src/engine25d/cutoutCharacter.ts` — Hard `isSpeakingDialogue` lip-sync gate (100% closed mouths during narrator VO & silent listening across humans & ghosts), 5-shape snappy cartoon visemes (`closed`, `tense_m`, `small_o`, `teeth_e`, `wide_a`), deterministic periodic eye blinks, directional eye-gaze (`camera | left | right | prop | down`), 2-frame squash-and-stretch pops, and subtle horror micro-tremble.
- `frontend/src/engine25d/Story25DEngine.ts` & `frontend/src/engine25d/worldAssembler.ts` — Live speech-segment lip-sync gate, 2-character depth-framing guard, `cameraPunch` micro-zoom, toggleable Kinetic Vietnamese Captions (with distinct narrator vs cyan dialogue speaker pills), and automatic enclosed interior / colonial exterior diorama selection for pasted scripts.
- `frontend/src/pages/StoryStudio25DPage.tsx` & `frontend/vite.config.ts` — Upgraded Free AI Bridge prompt (`speechSegments` + Foley + 4 shot types), Storyboard `NARRATOR (Silent)` / `DIALOGUE (Lip-Sync: <Name>)` & ambience/SFX badges, Kinetic Captions toggle, live preset *"Đôi Mắt Sau Tấm Ảnh Thờ"*, and 240s dev-proxy timeout for long Neural TTS runs.
- `backend/tests/test_phase_e_ricks2.py` — 6 new unit tests verifying quote segmentation, narrator zero-viseme gate, explicit JSON import backward compatibility, single-voice narrator lock + distinct dialogue voice delivery, and EBU R128 loudness bounds.
- `scripts/verify_phaseE_live_web_e2e.py` — Full live FastAPI + Vite + Chromium `/studio-25d` E2E verifier.
