# BASELINE BENCHMARK REPORT — 60s+ Vietnamese Animated Video

**Date:** 2026-12-09  
**Baseline Commit:** `8440dc9` (`fix/render-pipeline-final-hardening`)  
**Hardware:** Apple MacBook Air M3 (macOS Darwin)  
**Job ID:** `523aaee6-565d-4e16-98d2-33429603b9e2`

---

## 1. Benchmark Execution Summary

A real 10-scene Vietnamese historical animated video (*"Chiến Thắng Điện Biên Phủ 1954"*) was generated end-to-end through the unmodified baseline pipeline (`AIDirectorEngine` -> `UnifiedTTSProvider` Edge-TTS -> `AISoundscapeDirector` -> `HyperFramesAdapter` -> `RenderWorker` -> `hyperframes@0.9.72` Headless Chromium + FFmpeg).

| Metric | Measured Result | Requirement | Status |
|---|---|---|---|
| **Final MP4 File** | [baseline_60s.mp4](file:///Users/thienduc/Desktop/Code/ytbshorts/docs/audit/baseline_benchmark/baseline_60s.mp4) | Real MP4 | PASS |
| **Scene Count** | 10 scenes | 8–12 scenes | PASS |
| **Resolution** | 1080 × 1920 (`9:16`, SAR 1:1) | 1080 × 1920 | PASS |
| **Frame Rate** | 30.00 FPS (`30/1`, 2,613 frames) | 30 FPS | PASS |
| **Duration** | 87.10 seconds (TTS-synced) | ≥ 60s | PASS |
| **Video Codec / Bitrate** | H.264 High (`libx264`, `yuv420p`, `bt709`), 2,190 kbps | H.264 | PASS |
| **Audio Codec / Sample Rate** | AAC LC, 48,000 Hz, Stereo, 191 kbps | AAC 48kHz Stereo | PASS |
| **File Size** | 25,998,972 bytes (24.8 MB) | Valid non-empty MP4 | PASS |
| **Container Atom Order** | `ftyp`, `moov`, `free`, `mdat` (Fast-Start) | Valid ISOBMFF | PASS |
| **Total Wall Render Time** | 323.61 seconds (~8.07 effective FPS) | Measured honestly | RECORDED |
| **Corrupted Decode Errors** | 0 errors (`ffmpeg -v error -f null -`) | 0 errors | PASS |
| **Black Frame Ratio** | 0.0000 (0 black samples of 262 sampled) | ≤ 0.10 | PASS |
| **Duplicate Frame Ratio** | 0.0345 (Mean motion delta = 0.01874) | ≤ 0.45 | PASS |
| **Cross-Scene Visual Repetition** | **0.6897 (68.97% windows > 0.992 cosine sim)** | Low visual repetition | **DEFECT FOUND** |
| **Estimated Integrated Loudness** | **-16.57 LUFS** | -14.0 LUFS target | **BELOW TARGET** |
| **Audio Peak / Clipped Samples** | **1.0288 peak (8 clipped samples)** | ≤ -1.0 dBTP (0.891) | **OVERSHOOT** |
| **Audio/Video Duration Sync Delta** | 0.00 seconds (`87.10s` video vs `87.10s` audio) | ≤ 1.5s | PASS |

---

## 2. Saved Baseline Artifacts

All real outputs from the baseline run are preserved in `docs/audit/baseline_benchmark/`:
- **Final MP4:** [baseline_60s.mp4](file:///Users/thienduc/Desktop/Code/ytbshorts/docs/audit/baseline_benchmark/baseline_60s.mp4)
- **Render Manifest:** [render_manifest.json](file:///Users/thienduc/Desktop/Code/ytbshorts/docs/audit/baseline_benchmark/render_manifest.json)
- **Generated HyperFrames HTML Composition:** [composition_index.html](file:///Users/thienduc/Desktop/Code/ytbshorts/docs/audit/baseline_benchmark/composition_index.html)
- **Audio Tracks (10 Vietnamese TTS MP3s):** `docs/audit/baseline_benchmark/audio/scene_01.mp3` .. `scene_10.mp3`
- **Scene Assets (Compiled HyperFrames Audio/Media):** `docs/audit/baseline_benchmark/scene_assets/`
- **Render Logs:** `docs/audit/baseline_benchmark/logs/` (`hyperframes.log`, `ffprobe.log`, `ffmpeg_decode.log`)
- **Baseline Legacy QC Report:** [qc_report.json](file:///Users/thienduc/Desktop/Code/ytbshorts/docs/audit/baseline_benchmark/qc_report.json)
- **Upgraded Deterministic QC Report:** [upgraded_qc_report.json](file:///Users/thienduc/Desktop/Code/ytbshorts/docs/audit/baseline_benchmark/upgraded_qc_report.json)
- **Complete Benchmark Summary & FFprobe JSON:** [benchmark_summary.json](file:///Users/thienduc/Desktop/Code/ytbshorts/docs/audit/baseline_benchmark/benchmark_summary.json)

---

## 3. Root-Cause Findings Revealed by the Baseline Benchmark

1. **High Cross-Scene Visual Repetition (68.97%):** The baseline `HyperFramesAdapter` cycles through only 4 hardcoded historical SVG templates (`history_mountain_artillery`, `history_command_bunker`, `tactical_map`, `history_victory_flag`). Consequently, our deterministic visual-quality inspector scored Visual Quality at only **72.4 / 100**.
2. **TTS Provider Volatility:** During synthesis of the 10 Vietnamese sentences, `vi-VN-NamMinhNeural` failed on one chunk (`No audio was received`) and triggered the automatic alternate-voice failover (`vi-VN-HoaiMyNeural`), causing a mid-video narrator voice switch.
3. **Audio Loudness & Overshoot:** Without an EBU R128 mastering limiter, baseline audio peaked at `1.0288` (8 samples > 0.995) while averaging `-16.57 LUFS` (too quiet for Shorts/TikTok) and relying on raw `aevalsrc=sin(...)` BGM/SFX chords.
4. **Slow Headless Browser Throughput:** Rendering 2,613 frames at 1080×1920 took `323.61s` (~8.1 FPS) via Chromium screenshot capture, proving why an optimized M3-friendly native/WebCodecs + streaming canvas path is critical.
