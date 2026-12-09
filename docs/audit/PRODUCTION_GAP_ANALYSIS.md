# PRODUCTION GAP ANALYSIS & PRIORITIZED REMEDIATION ROADMAP

**Baseline Commit:** `8440dc9`  
**Date:** 2026-12-09

---

## 1. Current State vs. Production Target Matrix

| Domain | Current Baseline | Commercial Production Target | Gap Severity |
|---|---|---|---|
| **Character Animation** | 5 static SVG templates, `scaleY` mouth flap, 0 bones | Hierarchical 2D skeletal rig (15+ bones), 18 animation clips, smooth blending, foot contact, secondary motion, viseme lip-sync, object interaction | **CRITICAL (P0)** |
| **Environments & Camera** | 5 static SVG rooms, basic zoom/pan, uncoupled layers | 6-layer composable scenes, depth-aware parallax, 10 camera modes (dolly/track/pan/tilt/crane/orbit/follow/focus), weather & dynamic lighting | **CRITICAL (P0)** |
| **AI Film Director** | Keyword-count classifier, hardcoded visual text, modulo camera rotation | Deep narrative extraction (characters/conflicts/beats), 7-stage story arc, visual metaphors, strict continuity & validation | **CRITICAL (P0)** |
| **Audio & Lip Sync** | Edge-TTS works, but sine-wave BGM/SFX, `isWalking \|\| true`, no LUFS/visemes | Emotion-aware Vietnamese prosody, phoneme/viseme timeline, 4-bus FFmpeg mastering (-14 LUFS, -1 dBTP, ducking, clipping check) | **HIGH (P0)** |
| **Master Timeline** | Scattered floating-point `duration_seconds` across 5 files | Single authoritative frame-exact `MasterTimeline` (8 tracks, v2.0 schema + v1 migration, gap/overlap/black-frame prevention) | **HIGH (P1)** |
| **Quality Control** | 5 basic checks (ISOBMFF, motion delta, entropy, RMS) | Automated 7-category weighted QC gate (Visual 25%, Anim 20%, Audio 15%, Story 15%, Char 10%, Sub 10%, Tech 5%) with critical blockers | **HIGH (P0)** |
| **Asset Discovery** | Basic Wikimedia/Openverse search, hardcoded `0.95` relevance | Semantic scene matcher, resolution/aspect/license verifier, persistent hash deduplication cache, procedural fallback | **MEDIUM (P1)** |
| **WebCodecs Pipeline** | Leaks `ImageBitmap`s, unbounded audio queue, no fallback | M3 8GB RAM-safe streaming bitmap disposal, strict queue backpressure, memory telemetry, codec + backend fallback | **HIGH (P0)** |
| **SaaS Infrastructure** | `ALLOW_DEMO_AUTH=True`, no plans/quotas/billing/observability | Multi-tenant auth (JWT + PBKDF2 + reset), Free/Starter/Pro/Business tiers, monthly/storage/concurrency quotas, HMAC billing webhooks, observability | **CRITICAL (P0)** |

---

## 2. Prioritized Remediation Roadmap

### Phase 2 — Professional 2D Skeletal Character Animation Engine (P0)
- Build `backend/providers/skeletal_animation_engine.py` & `frontend/src/services/skeletalAnimationEngine.ts`:
  - Full hierarchical 2D skeleton (root, pelvis, torso, neck, head, upper/forearms, hands, upper/lower legs, feet, facial rig).
  - Persistent `CharacterIdentity` (proportions, palette, clothing, facial traits, animation profile).
  - 18 reusable animation clips (`idle`, `walk`, `run`, `jump`, `fall`, `talk`, `point`, `wave`, `sit`, `stand`, `turn`, `look_around`, `cry`, `laugh`, `fear`, `surprise`, `attack`, `interact`).
  - Motion blender (cross-fade interpolation, easing curves, foot-ground contact clamping, root motion, secondary hair/cloth lag).
  - Viseme-driven lip sync, blinking, gaze, eyebrow expressions, and prop interaction anchors (doors, tables, chairs, phones, tools, other characters).
  - Automated geometry/joint/deformation unit tests + **15-second rendered MP4 benchmark**.

### Phase 3 — Multi-Layer Environments, Parallax & Cinematography Engine (P0)
- Build `backend/providers/cinematic_environment_engine.py` & `frontend/src/services/cinematicEnvironmentEngine.ts`:
  - 6 depth-ordered layers (sky/backdrop, background, midground, environmental objects, foreground, atmospheric + lighting).
  - Depth-aware parallax matrix driven by `CameraRig2D` supporting all 10 camera modes (`dolly_in`, `dolly_out`, `tracking`, `pan`, `tilt`, `crane`, `orbit`, `follow`, `focus_transition`, `dynamic_framing`).
  - Procedural environmental animations (`rain`, `snow`, `fog`, `smoke`, `wind`, `clouds`, `water`, `fire`, `flicker`, `vegetation`).
  - Dynamic lighting (`ambient`, `directional`, `rim`, `shadows`, `volumetric`, `day_night_transition`).
  - **5-scene cinematic MP4 benchmark** rendered and inspected.

### Phase 4 — Upgraded AI Film Director (P0)
- Upgrade `backend/providers/director_engine.py`:
  - Narrative understanding (extracts named characters, supporting cast, locations, objects, conflicts, emotional progression, visual metaphors).
  - 7-stage story structure (`hook`, `introduction`, `rising_action`, `conflict`, `climax`, `resolution`, `cta`).
  - Schema validator rejecting incomplete plans, contradictory character identities, or impossible actions.
  - Preserve full backward compatibility with existing `SceneManifest`.
  - **3-genre acceptance test** (Horror, History, Science) with rendered outputs.

### Phase 5 — Semantic Asset Discovery & License Governance (P1)
- Upgrade `backend/providers/asset_discovery.py` & `backend/providers/asset_downloader.py`:
  - Multi-factor semantic scorer (subject, environment, objects, style, composition, palette).
  - Quality gate (resolution, aspect ratio, transparency/artifact score) & commercial license metadata verifier.
  - Persistent SHA-256 deduplication cache + TTL invalidation + guaranteed procedural rig/environment fallback.
  - **10-scene relevance/duplicate/license measurement test**.

### Phase 6 — Audio Mastering, Viseme Lip-Sync & 4-Bus Soundscape (P0)
- Upgrade `backend/providers/tts_engine.py`, `backend/providers/soundscape_engine.py`, `frontend/src/services/soundDesignEngine.ts`:
  - Emotion-aware Vietnamese prosody + phoneme/viseme timeline extraction from Vietnamese syllables.
  - Fix `soundDesignEngine.ts` `isWalking || true` bug.
  - Build FFmpeg 4-bus audio mastering pipeline (Voiceover, BGM, Ambience, Action SFX) with dynamic ducking, fade in/out, `-14 LUFS` loudness normalization, `-1.0 dBTP` peak limiter, and clipping/gap validator.
  - **60-second Vietnamese audio inspection benchmark**.

### Phase 7 — Authoritative Frame-Exact Master Timeline (P1)
- Build `backend/providers/master_timeline.py` & `frontend/src/services/masterTimeline.ts`:
  - Schema v2.0 with integer frame timecodes (`fps=30`), 8 synchronized tracks (video, character, background, voice, music, sfx, subtitle, transition), transition definitions (`cut`, `dissolve`, `fade`, `wipe`, `motion`), automatic gap/overlap/black-frame prevention, and v1->v2 migration.
  - **60-second multi-track synchronization verification test**.

### Phase 8 — Deterministic 7-Category Automated Quality Control Gate (P0)
- Upgrade `backend/services/quality_control.py`:
  - Video checks (resolution, FPS, duration, codec, corrupted frames, black frames, missing scenes, duplicate frames, aspect ratio).
  - Audio checks (missing audio, silent segments, clipping, integrated LUFS, duration sync).
  - Visual & Story checks (character consistency, visual repetition, animation activity, subtitle readability/overlap, scene continuity).
  - Weighted scoring (25/20/15/15/10/10/5) + critical technical defect hard-block + timestamped remediation report.
  - **5-case negative/positive acceptance suite** (good, missing audio, black frames, subtitle timing defect, static visual repetition).

### Phase 9 — WebCodecs Pipeline Optimization for MacBook Air M3 8GB RAM (P0)
- Upgrade `frontend/src/services/webcodecsRenderer.ts`:
  - Per-scene streaming bitmap decode & immediate `ImageBitmap.close()`.
  - Bounded `VideoEncoder` & `AudioEncoder` backpressure queues, hardware->software fallback, memory monitor, clean cancellation disposal, and automatic backend HyperFrames fallback.
  - **60-second 1080x1920 benchmark + independent FFprobe verification**.

### Phase 10 — Commercial Multi-User SaaS Platform Infrastructure (P0)
- Build `backend/services/saas_service.py` & `backend/routers/saas.py` + DB migrations:
  - Fail-closed production auth (`ALLOW_DEMO_AUTH=False` when `ENVIRONMENT=production`), PBKDF2-HMAC-SHA256 user accounts, password recovery tokens, account management.
  - Subscription tiers (`Free`, `Starter`, `Pro`, `Business`), monthly generation/render/storage/concurrency quotas, job priority queues.
  - Real HMAC-SHA256 payment webhook verification + idempotent invoice & subscription lifecycle transitions (never fake payment bypasses).
  - Storage abstraction + retention policies + per-endpoint rate limiting + `/api/v1/observability/metrics`.
  - **Multi-user isolation, quota, expiration, cancellation & webhook acceptance tests**.
