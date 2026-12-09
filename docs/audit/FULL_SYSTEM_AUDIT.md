# FULL SYSTEM AUDIT — YTBER AI Video Studio

**Repository:** `https://github.com/thienduc-07/ytber`  
**Audited Branch / Baseline Commit:** `fix/render-pipeline-final-hardening` (`8440dc9`)  
**Audit Date:** 2026-12-09  
**Audit Methodology:** Direct inspection of source code, runtime execution paths, database schema, frontend/backend wiring, test suites, and real 60-second baseline video generation.

---

## Executive Summary: Why Current Video Output Does Not Meet Professional Production Standards

Direct source-code inspection across all 20 subsystems reveals five structural root causes explaining why YTBER's current output looks primitive compared to a professionally directed animated Short:

1. **Split-Brain Rendering Architecture:** YTBER runs two disconnected rendering pipelines—Backend `HyperFramesAdapter` (SVG/HTML/GSAP + Headless Chromium + FFmpeg) and Frontend `AnimationEngine` + `WebCodecsRenderer` (Canvas 2D + `mp4-muxer`). Neither shares a unified scene graph, skeletal character engine, or audio mix graph. What the user sees in the browser preview (`RemotionPlayer` -> `AnimationEngine`) is visually different from what the backend exports (`HyperFramesAdapter` -> Chromium).
2. **Template-Bound Visuals & Absence of Skeletal Animation:** `CharacterRig2D` (`backend/providers/character_rig_2d.py`) contains only 5 hardcoded SVG archetypes with fixed paths and simple GSAP `scaleY` mouth flapping—no hierarchical skeleton, no forward kinematics, no reusable clip library (walk/run/turn/point/sit/emotion), no blending, and no object interaction. `EnvironmentBuilder2D` contains only 5 static SVG backdrops.
3. **Keyword-Driven Director & Static Research:** `AIDirectorEngine` (`backend/providers/director_engine.py`) classifies topics using static keyword lists (`HISTORICAL_TRIGGERS`, `HORROR_TRIGGERS`, etc.), outputs identical visual descriptions per genre, and rotates camera movements via `CAM_ROTATION[(scene_idx - 1) % len(CAM_ROTATION)]` (line 568) regardless of story context. `AIResearchEngine` (`backend/providers/research_engine.py`) returns hardcoded topic dossiers with generic homepage URLs.
4. **Synthetic Sine-Wave BGM/SFX & Unconditional Footsteps:** `HyperFramesAdapter.synthesize_acoustic_asset()` generates BGM and SFX using raw `ffmpeg aevalsrc=sin(...)` chords, while `SoundDesignEngine.ts` (line 147) contains `|| true` on `isWalking`, injecting footsteps into every scene regardless of action. True LUFS loudness normalization, clipping prevention, and viseme-driven lip sync are missing.
5. **Missing Commercial SaaS & Strict QC Infrastructure:** `ALLOW_DEMO_AUTH` defaults to `True` (`backend/core/config.py:9`), there are no subscription tiers, monthly quota tables, billing webhooks, or observability metrics, and `QualityControlEngine` lacks deterministic black-frame, corrupted-frame, clipping, LUFS, visual-repetition, and weighted multi-category gating.

---

## Detailed Audit of All 20 Systems

### 1. AI Director (`backend/providers/director_engine.py`, `backend/routers/director.py`)
- **Existing Implementation:** `AIDirectorEngine` (841 lines) provides `analyze_topic_semantics()`, `build_character_registry()`, `direct_scene_production()`, `generate_film_blueprint()`, and `analyze_and_direct()`.
- **Actual Execution Path:** `POST /api/v1/director/generate-movie` -> `generate_film_blueprint()` -> per-scene TTS synthesis -> optional Wikimedia/Openverse asset download -> `AISoundscapeDirector` -> `RenderWorker.create_job_async()`.
- **Dependencies:** Pydantic, `genre_intelligence.py`, `ai_base.py`.
- **Known Defects:**
  - `analyze_topic_semantics()` relies solely on keyword counts (`HISTORICAL_TRIGGERS`, etc.).
  - `direct_scene_production()` generates identical `vis_desc` and `props` for all scenes in a genre (e.g., lines 476–488 for horror).
  - Line 568 unconditionally overwrites camera direction with `CAM_ROTATION[(scene_idx - 1) % len(CAM_ROTATION)]`, breaking narrative motivation.
  - Hardcodes `preferred_aspect_ratio="9:16"` at line 610 even for `long-form`.
- **Missing Functionality:** True narrative entity/conflict/beat extraction from arbitrary Vietnamese prose, visual metaphor selection, non-literal storytelling directives, schema validation rejecting impossible actions/contradictory characters.
- **Performance Bottlenecks:** Synchronous regex/loop processing is fast (<10ms), but `director.py` runs per-scene TTS and asset discovery sequentially in a `for` loop instead of bounded concurrency.
- **Integration Problems:** `director.py` passes `visual_method` values (`toon`, `anatomy`, `horror`) that map inconsistently between `HyperFramesAdapter` and frontend `AnimationEngine`.
- **Test Coverage:** `test_director_engine.py` (4 tests), `test_director_router.py` (2 tests).
- **Production Readiness:** **45% (Prototype / Rule-Based)**.

### 2. Script Analysis (`backend/providers/ai_rule_based.py`, `backend/providers/ai_groq.py`, `backend/routers/script.py`)
- **Existing Implementation:** `GroqScriptProvider` with automatic fallback to `RuleBasedScriptProvider` (517 lines), including structured screenplay parsing (`PHÂN CẢNH` blocks).
- **Actual Execution Path:** `POST /api/v1/script/analyze` -> `GroqScriptProvider.analyze_script()` -> falls back to `RuleBasedScriptProvider` whenever `GROQ_API_KEY` is empty or placeholder.
- **Dependencies:** `httpx`, `AIDirectorEngine`, `genre_intelligence.py`.
- **Known Defects:** When unstructured text is submitted, splits strictly on sentence punctuation `[.!?\n]+`, creating choppy scenes without story-arc grouping. `GroqScriptProvider` system prompt only lists 9 legacy visual methods and omits character/lighting/sound fields.
- **Missing Functionality:** Story-arc classification (`hook`, `introduction`, `rising_action`, `conflict`, `climax`, `resolution`, `cta`), emotional curve extraction, automatic hook rewriting.
- **Performance Bottlenecks:** Negligible in rule-based mode; Groq HTTP timeout unprotected by retry/backoff.
- **Integration Problems:** Frontend `ScriptStudioPage.tsx` duplicates client-side screenplay parsing (`parseClientScreenplay`) creating schema drift risk.
- **Test Coverage:** `test_script_engine.py` (5 tests).
- **Production Readiness:** **60%**.

### 3. Scene Planning (`backend/providers/ai_base.py`, `backend/providers/director_engine.py`)
- **Existing Implementation:** `ScenePlan` Pydantic model holds 17+ fields (`narrative_purpose`, `environment`, `character_poses`, `props`, `camera_angle`, `camera_movement`, `animation_instructions`, `lighting`, `sound_design`).
- **Actual Execution Path:** Populated by `AIDirectorEngine` and serialized into `manifest_json`.
- **Known Defects:** Many fields (`character_poses`, `props`, `lighting`, `camera_angle`) are populated with descriptive Vietnamese prose strings that downstream renderers (`HyperFramesAdapter`, `AnimationEngine`) ignore!
- **Missing Functionality:** Machine-executable character action timelines (start/end frames, pose clips, positions, interaction targets), validated transition types, duration-to-intensity pacing adaptation.
- **Integration Problems:** Downstream renderers re-parse `narration_text` with keywords instead of obeying structured scene-plan directives.
- **Test Coverage:** Covered indirectly by `test_director_engine.py`.
- **Production Readiness:** **40%**.

### 4. Character Registry (`backend/providers/director_engine.py`, `frontend/src/types/database.ts`)
- **Existing Implementation:** `build_character_registry()` creates static `CharacterProfile` objects per genre (e.g., `char_soldier_01`, `char_economist_01`).
- **Actual Execution Path:** Stored in `manifest["character_registry"]` and passed to `AnimationEngine.renderScene()`.
- **Known Defects:** Never extracts actual character names from the user's script (e.g., "Minh", "Cô bé", "Người mẹ") into structured rigs with persistent palettes, proportions, and clothing specs. `HyperFramesAdapter` ignores `character_registry` completely.
- **Missing Functionality:** Persistent skeletal rig profile (bone lengths, head ratio, palette, clothing layers, facial defaults, animation profile) shared across all scenes and both renderers.
- **Test Coverage:** Minimal (unit test checks dict non-empty).
- **Production Readiness:** **35%**.

### 5. Character Animation (`backend/providers/character_rig_2d.py`, `frontend/src/services/animationEngine.ts`)
- **Existing Implementation:** `CharacterRig2D` generates static SVG groups for 5 archetypes (`horror_investigator`, `shadow_entity`, `military_commander`, `artillery_soldier`, `expert_presenter`) with basic GSAP tweens. Frontend `AnimationEngine` draws hardcoded Canvas 2D primitives.
- **Actual Execution Path:** Called from `HyperFramesAdapter._render_grammar_scene()` and `AnimationEngine.renderScene()`.
- **Known Defects:**
  - Zero skeletal hierarchy or forward kinematics (limbs cannot articulate cleanly around elbow/knee/ankle joints).
  - No animation clip library (missing `idle`, `walk`, `run`, `jump`, `fall`, `talk`, `point`, `wave`, `sit`, `stand`, `turn`, `look_around`, `cry`, `laugh`, `fear`, `surprise`, `attack`, `interact`).
  - No clip blending, foot-contact IK/grounding, root motion, or secondary motion (hair/coat follow-through).
  - Facial animation is limited to simple `scaleY` mouth flapping; no viseme shapes or eye gaze direction.
  - No object interaction (doors, tables, chairs, phones, tools, character-to-character).
- **Test Coverage:** **0% dedicated skeletal/deformation tests**.
- **Production Readiness:** **25% (Critical Gap)**.

### 6. Visual Asset Discovery (`backend/providers/asset_discovery.py`, `backend/providers/asset_downloader.py`, `backend/providers/visual_classifier.py`)
- **Existing Implementation:** Aggregates Wikimedia Commons, Openverse, and optional Pexels API, filtering via `AnimatedStyleValidator` and downloading locally with SHA-256 hashing into `AssetModel`.
- **Actual Execution Path:** `POST /api/v1/assets/search`, `POST /api/v1/assets/download`, or called inside `director.py` when `visual_method in ("photo", "stock", "archival")`.
- **Known Defects:**
  - `AnimatedStyleValidator` uses keyword matching on titles/URLs, rejecting valid illustrations or letting noisy results pass.
  - No semantic relevance scoring against scene subject/environment/palette (hardcoded `0.95` in `director.py:186`!).
  - No resolution/aspect-ratio/artifact quality gate or commercial-license compliance verifier.
  - Cache invalidation / TTL and deduplication across scenes are incomplete.
- **Test Coverage:** `test_asset_discovery_production.py` (9 tests), `test_visual_classifier.py` (3 tests).
- **Production Readiness:** **55%**.

### 7. Background Generation (`backend/providers/environment_builder_2d.py`, `frontend/src/services/animationEngine.ts`)
- **Existing Implementation:** 5 hardcoded SVG scenes in `EnvironmentBuilder2D` (`old_wooden_bedroom`, `dark_corridor`, `command_bunker`, `victory_roof`, `mountain_battlefield`) and procedural Canvas functions in `AnimationEngine`.
- **Known Defects:** No composable 6-layer environment architecture (background sky, distant, midground, foreground, atmospheric, lighting). Missing procedural rain, snow, smoke, water reflections, dynamic fire, wind-driven vegetation, and day/night lighting transitions.
- **Test Coverage:** **0% dedicated environment tests**.
- **Production Readiness:** **35%**.

### 8. Camera Animation (`frontend/src/services/animationEngine.ts`, `backend/providers/hyperframes_adapter.py`)
- **Existing Implementation:** `AnimationEngine` applies basic `scale` and `panX`/`panY` transforms for 4 strings (`slow_push_in`, `pan_right`, `tilt_up`, `tracking`). `HyperFramesAdapter` applies one fixed GSAP `scale: 1.05` or `x += 6` shake.
- **Known Defects:** Missing `dolly_in`, `dolly_out`, `pan_left`, `tilt_down`, `crane`, `orbit`, `follow_camera`, `focus_transition` (DOF), and dynamic framing composition rules. Camera movements do not drive multi-layer parallax speeds.
- **Test Coverage:** **0%**.
- **Production Readiness:** **30%**.

### 9. Parallax Engine (`frontend/src/services/animationEngine.ts`)
- **Existing Implementation:** Hardcoded parallax multipliers in a few methods (`(localT - 0.5) * 40`, foreground `1.35x`).
- **Known Defects:** Not decoupled into a reusable depth-plane parallax engine (`zDepth` 0.0–2.0); camera pan/dolly/crane/follow does not proportionally shift layers by depth.
- **Test Coverage:** **0%**.
- **Production Readiness:** **30%**.

### 10. Vietnamese TTS (`backend/providers/tts_engine.py`, `backend/providers/tts_chunker.py`, `backend/providers/mp3_stitcher.py`, `backend/routers/tts.py`)
- **Existing Implementation:** `UnifiedTTSProvider` with VoiceStudio (primary if running) -> Edge-TTS (secondary, real Microsoft Neural Vietnamese voices: `NamMinhNeural`, `HoaiMyNeural`, plus prosody variants), zero-mock policy, Vietnamese number/loanword normalizer, SHA-256 disk caching, and chunking + MP3 stitching.
- **Actual Execution Path:** `POST /api/v1/tts/synthesize` and `director.py`.
- **Dependencies:** `edge-tts`, `mutagen`/`ffprobe`, `httpx`.
- **Known Defects:**
  - `VoiceStudioProvider` fails fast when local port 3900 is absent (good failover), but Edge-TTS network calls lack exponential jitter backoff on transient 429/503.
  - Emotional delivery presets (`tense`, `heroic`, `calm`, `whisper`) are not automatically mapped from scene narrative emotion to rate/pitch prosody.
  - No phoneme/viseme timeline emitted for true lip synchronization.
- **Test Coverage:** `test_tts_production.py` (10 tests), `test_voicestudio_integration.py` (4 tests).
- **Production Readiness:** **75% (Functional Core, Needs Visemes & Emotion Prosody)**.

### 11. Word-Level Subtitle Synchronization (`backend/providers/tts_engine.py`, `backend/providers/hyperframes_adapter.py`, `frontend/src/components/video/RemotionPlayer.tsx`)
- **Existing Implementation:** Edge-TTS returns sentence/word boundary events when available, falling back to `generate_syllable_timings()` with character/punctuation weighting. Subtitles render in lower-third clean typography (no bounding boxes).
- **Known Defects:**
  - `HyperFramesAdapter` re-computes word timings from `narration` if `subtitles_json` is empty or uses `duration_seconds` instead of actual measured speech activity window (ignoring leading/trailing silence offsets in MP3).
  - No automated overlap validator or maximum-CPS (characters per second) readability guard.
- **Test Coverage:** Basic unit checks in `test_tts_production.py`.
- **Production Readiness:** **65%**.

### 12. Soundscape Engine (`backend/providers/soundscape_engine.py`, `backend/providers/hyperframes_adapter.py`, `frontend/src/services/soundDesignEngine.ts`)
- **Existing Implementation:** `AISoundscapeDirector` outputs structured `SceneSoundscapeSpec` JSON, while `HyperFramesAdapter.synthesize_acoustic_asset()` creates raw sine-wave MP3s and frontend `SoundDesignEngine.ts` synthesizes PCM audio buffers.
- **Known Defects:**
  - **Critical Defect:** `HyperFramesAdapter` ignores most of `SceneSoundscapeSpec` and plays simple `aevalsrc=sin(...)` chords!
  - **Critical Bug:** `frontend/src/services/soundDesignEngine.ts:147` has `|| true`, forcing footsteps into every scene even on infographics/space scenes.
  - No integrated LUFS loudness normalization (`-14 LUFS`), true-peak limiting (`-1.0 dBTP`), clipping detection, or FFmpeg 4-bus sidechain ducking mix pipeline on the backend.
- **Test Coverage:** `test_soundscape_engine.py` (5 tests), `test_soundscape_router.py` (4 tests).
- **Production Readiness:** **40%**.

### 13. Timeline Management (`frontend/src/components/storyboard/TimelineEditor.tsx`, `frontend/src/types/database.ts`)
- **Existing Implementation:** React UI with V1/T1/A1/A2/A3 tracks, drag-to-reorder V1 clips, continuous playhead scrubbing, and trim handles.
- **Known Defects:**
  - **No authoritative backend/shared Master Timeline model.** Timeline math is scattered across `ScriptStudioPage.tsx`, `TimelineEditor.tsx`, `RemotionPlayer.tsx`, `webcodecsRenderer.ts`, and `hyperframes_adapter.py`.
  - Uses floating-point `duration_seconds` sums causing cumulative rounding drift vs integer frame indices (`start_frame`/`end_frame`).
  - No schema versioning (`schema_version`) or automatic migration for legacy manifests.
  - No automated gap/overlap/black-frame prevention validator.
- **Test Coverage:** **0% automated timeline integrity tests**.
- **Production Readiness:** **45%**.

### 14. WebCodecs Renderer (`frontend/src/services/webcodecsRenderer.ts`, `frontend/src/services/webcodecs.ts`)
- **Existing Implementation:** Browser-side Canvas 2D -> `VideoEncoder` (H.264) + `AudioEncoder` (AAC 48kHz) -> `mp4-muxer` (`ArrayBufferTarget`).
- **Known Defects (Critical for MacBook Air M3 8GB RAM):**
  - Preloads ALL `ImageBitmap` assets and ALL `AudioBuffer` assets simultaneously and never calls `bmp.close()` per finished scene (memory leak until render ends or OOMs on 60s+ videos).
  - `AudioEncoder` loop pushes all 60 seconds of PCM without checking `audioEncoder.encodeQueueSize` backpressure.
  - `VideoEncoder` backpressure uses `setTimeout(4)` once instead of `while (videoEncoder.encodeQueueSize > MAX_QUEUE)` bounded wait.
  - Hardcodes `hardwareAcceleration: 'prefer-hardware'` without software fallback if hardware encoder rejects config.
  - No memory telemetry or fallback to backend HyperFrames render when `VideoEncoder` is unavailable.
- **Test Coverage:** Manual Python Playwright script (`frontend/verify_mp4_muxing.py`).
- **Production Readiness:** **50%**.

### 15. MP4 Export (`backend/providers/render_worker.py`, `backend/providers/hyperframes_adapter.py`)
- **Existing Implementation:** Backend runs `npx --yes hyperframes@0.9.72 render -o output_temp.mp4 --fps 30 --format mp4 --low-memory-mode`, validates via FFprobe + FFmpeg decode, renames atomically to `output.mp4`.
- **Known Defects:** Audio mixing relies on HyperFrames internal HTML `<audio>` mixing without explicit FFmpeg LUFS loudness mastering or faststart `+faststart` moov verification; composition visuals are restricted to `HyperFramesAdapter` SVG templates.
- **Test Coverage:** `test_render_pipeline_reliability.py` (6 tests), `test_render_router.py` (2 tests).
- **Production Readiness:** **75% (Reliable Transport, Needs Audio Mastering & Upgraded Visuals)**.

### 16. Quality Control (`backend/services/quality_control.py`)
- **Existing Implementation:** Checks ISOBMFF boxes (`ftyp`/`moov`/`mdat`), OpenCV frame delta, histogram entropy heuristic, basic RMS audio energy, and bandpass speech RMS.
- **Known Defects:**
  - Missing black-frame detection, corrupted-frame detection, duplicate-frame ratio, audio clipping detection, integrated LUFS check, audio/video duration sync delta, subtitle overlap/readability check, and visual repetition check.
  - Missing weighted 7-category scoring rubric (Visual 25%, Animation 20%, Audio 15%, Storytelling 15%, Character Consistency 10%, Subtitle 10%, Technical 5%).
  - Does not distinguish deterministic technical checks from heuristic evaluations.
  - Not wired as an automatic blocking gate in `RenderWorker` before marking jobs `completed`.
- **Test Coverage:** `test_quality_control.py` (8 tests).
- **Production Readiness:** **45%**.

### 17. Render Queue (`backend/providers/render_worker.py`, `backend/worker.py`)
- **Existing Implementation:** SQLAlchemy-backed `render_jobs` table with atomic claiming, lease expiration, heartbeat supervision, stale-job crash recovery, process-group SIGTERM/SIGKILL cancellation, and overall + inactivity timeouts.
- **Known Defects:** No job priority ordering (`priority` column for Pro/Business tiers vs Free), no persistent render metrics/cost telemetry, and `backend/main.py:99` unconditionally starts inline worker loop without respecting `settings.RENDER_WORKER_MODE == "external"`.
- **Test Coverage:** `test_render_pipeline_reliability.py` (6 tests).
- **Production Readiness:** **80%**.

### 18. Backend API (`backend/main.py`, `backend/routers/*.py`)
- **Existing Implementation:** FastAPI 1.1.0 with 8 routers (`script`, `assets`, `tts`, `projects`, `research`, `director`, `soundscape`, `render`), CORS, security headers, and in-memory IP rate limiting.
- **Known Defects:**
  - Rate limiter is process-local `_RATE_LIMIT_BUCKET` (resets on restart, doesn't share across replicas) and uses 1200 req/min globally without endpoint-specific strict limits on heavy endpoints (`/director/generate-movie`, `/render/start`).
  - Missing `/api/v1/auth/*` (account profile, password recovery), `/api/v1/billing/*` (plans, subscriptions, webhooks, invoices), `/api/v1/usage/*` (quotas), and `/api/v1/observability/metrics` endpoints.
- **Test Coverage:** 94 pytest tests across routers and providers.
- **Production Readiness:** **65%**.

### 19. Frontend Workflow (`frontend/src/pages/ScriptStudioPage.tsx`, `DashboardPage.tsx`, `RenderModal.tsx`, `RemotionPlayer.tsx`)
- **Existing Implementation:** Complete React + Vite + Tailwind studio with Dashboard, Script Studio, Timeline/Storyboard toggle, Canvas preview player with Space/Backtick shortcuts, and HyperFrames RenderModal.
- **Known Defects:**
  - Project persistence relies heavily on browser `localStorage` fallback rather than guaranteed backend DB sync.
  - No subscription/plan badge, quota meter, or billing portal UI hooks.
  - `RemotionPlayer` and `RenderModal` still represent two divergent visual pipelines (Canvas 2D vs HyperFrames SVG).
- **Test Coverage:** TypeScript `tsc -b` + Vite build passes; 0 automated Jest/Vitest unit tests.
- **Production Readiness:** **65%**.

### 20. Authentication and Storage (`backend/core/security.py`, `backend/core/config.py`, `backend/models/db_models.py`, `frontend/src/contexts/AuthContext.tsx`)
- **Existing Implementation:** Fail-closed Supabase JWT verifier (`HS256`/`RS256`, `exp`, `sub`, `aud`, `iss`) in `security.py`, tenant isolation on projects/audio/assets/render jobs, local filesystem storage in `./data/`.
- **Known Defects:**
  - `ALLOW_DEMO_AUTH: bool = True` by default in `config.py:9` — dangerous if deployed without setting `ALLOW_DEMO_AUTH=false` and `ENVIRONMENT=production`.
  - Frontend local fallback stores plaintext passwords in `localStorage` (`ytber_local_users`).
  - No server-side user/account table, password hashing (PBKDF2/scrypt), password reset token flow, storage quota accounting, retention cleanup worker, or S3/object-storage abstraction layer.
- **Test Coverage:** `test_auth_security.py` (6 tests), `test_projects_api.py` (4 tests).
- **Production Readiness:** **55% (Needs Commercial SaaS Hardening)**.
