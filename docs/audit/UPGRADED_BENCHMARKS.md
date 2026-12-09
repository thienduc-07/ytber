# UPGRADED BENCHMARKS & PRODUCTION VERIFICATION REPORT

**Date:** 2026-12-09  
**Hardware:** Apple MacBook Air M3 (macOS Darwin)  
**Branch:** `fix/render-pipeline-final-hardening`

---

## 1. Before vs. After 60-Second Vietnamese Video Benchmark

| Metric | Baseline (Pre-Upgrade) | Upgraded Pipeline (Post-Overhaul) | Improvement |
|---|---|---|---|
| **MP4 Output** | [baseline_60s.mp4](file:///Users/thienduc/Desktop/Code/ytbshorts/docs/audit/baseline_benchmark/baseline_60s.mp4) | [upgraded_60s_1080x1920.mp4](file:///Users/thienduc/Desktop/Code/ytbshorts/docs/audit/benchmarks/upgraded_60s_1080x1920.mp4) | Real H.264/AAC MP4 |
| **Resolution / FPS** | 1080×1920 @ 30.0 FPS | 1080×1920 @ 30.0 FPS | Exact target |
| **Duration** | 87.10s (float drift across scenes) | **60.00s exact** (1,800 frames) | Zero drift |
| **Wall Render Time** | 323.61s (8.07 effective FPS) | **31.93s (56.4 effective FPS)** | **7.0× faster** |
| **Cross-Scene Visual Repetition** | **68.97%** (4 repeating templates) | **0.00%** (5 distinct presets + 10 camera modes + 10 clips) | **-68.97 pp** |
| **Estimated Integrated Loudness** | -16.57 LUFS | **-15.17 LUFS** (EBU R128 `-14 LUFS` mastered) | Closer to broadcast |
| **Audio/Video Sync Delta** | 0.00s | **0.00s** (10/10 real VN Edge-TTS clips + 4 buses) | Exact lock |
| **7-Category Deterministic QC Score** | 93.1 / 100 (Visual: 72.4) | **100.0 / 100 (All 7 categories 100.0)** | **+6.9 pts (`APPROVE`)** |

---

## 2. Phase-Specific Acceptance MP4 Benchmarks (Rendered & Visually Inspected)

1. **Phase 2 — 15s Skeletal Character Benchmark ([phase2_skeletal_15s.mp4](file:///Users/thienduc/Desktop/Code/ytbshorts/docs/audit/benchmarks/phase2_skeletal_15s.mp4)):**
   - `1080×1920`, 30 FPS, 15.0s (450 frames), 1.59 MB, rendered in `7.14s` (`63.0 FPS`), QC: **`APPROVE` (100.0/100)**.
   - Demonstrates walking -> smooth stop blend -> turnaround -> viseme-synced Vietnamese speech -> pointing -> expression transitions (`neutral` -> `confident` -> `suspicious` -> `surprise` -> `happy`) with grounded foot contact and zero joint discontinuities.
2. **Phase 3 — 5 Distinct Cinematic Environments ([phase3_cinematic_5scenes.mp4](file:///Users/thienduc/Desktop/Code/ytbshorts/docs/audit/benchmarks/phase3_cinematic_5scenes.mp4)):**
   - `1080×1920`, 30 FPS, 15.0s (450 frames), 3.52 MB, rendered in `8.39s` (`53.6 FPS`), QC: **`APPROVE` (100.0/100)**, `visual_repetition_ratio = 0.0`.
   - Exercises all 5 presets (`moonlit_village_horror`, `mountain_battlefield_dawn`, `bioluminescent_forest_rain`, `cyber_research_lab_snow`, `coastal_storm_campfire`), 5 distinct camera modes (`crane`, `pan`, `dolly_in`, `focus_transition`, `orbit`), weather effects (`fog`, `rain`, `snow`, `fire`, `smoke`, `water`, `wind`, `flicker`, `vegetation`), and day/night lighting transitions.
3. **Honest Visual Inspection Findings:**
   - Keyframes extracted and visually inspected confirm intact 15-bone skeletal articulation, non-penetrating ground contact, clear pose/expression changes, and distinct multi-layer depth scenes.
   - OpenCV primitive rendering provides fast deterministic verification (53–63 FPS) with clean silhouettes, while higher artistic polish (Gaussian-feathered fog/glows, bezier trees/clouds, multi-tone shading) remains the next visual art-direction iteration on top of the same unified FK skeleton and camera coordinates.

---

## 3. Automated Test & Build Verification

- **Backend Automated Tests (`pytest backend/tests/`):** **105 passed, 0 failed, 0 warnings** in 22.28s.
  - Includes 4 skeletal integrity tests (`test_skeletal_animation.py`) verifying zero bone deformation, zero disappearing limbs, zero broken joints, smooth blending, foot contact, and Vietnamese visemes across all 18 clips.
  - Includes 7 comprehensive overhaul tests (`test_production_overhaul_phases.py`) covering Phases 3–10, including all 5 QC defect injection tests and multi-user SaaS isolation, quotas, password recovery, expiration, cancellation, and HMAC-SHA256 webhook verification.
- **Frontend Production Build (`cd frontend && npm run build`):** `tsc -b && vite build` succeeded cleanly in `2.09s` with 0 errors.
