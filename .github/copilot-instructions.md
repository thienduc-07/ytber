# ytber (Engine V7) — Engineering Invariants
- Target machine: MacBook Air M3, 8GB RAM, macOS. Run Python via `backend/.venv/bin/python`.
- Never push git without explicit user confirmation. Never edit `backend/tests/test_universal_import.py`. Never commit temp audio/video files.
- **ZERO OVERFITTING (SCRIPT-AGNOSTIC):** Every fix/feature must work for ANY valid `StoryboardV7` (any genre, era, setting, object, cast, aspectRatio `9:16|16:9|1:1`, or duration). NEVER add `if genre == ...` / `if storyId == ...` / keyword-specific demo hacks.
- **STYLE-PROFILE DRIVEN:** Read visual rules from `styleBible` JSON (default `ricks_clips.json`), never scatter magic hex codes inside renderer components.
- **DENY-BY-DEFAULT:** Missing data hides the component or emits a structured warning — NEVER silently inject fallback yellow boxes, demo strings, fake labels, or auto-generated props.
- Preserve safety locks: `preserveBeatStructure` / `audioSpeechHash` (409 on mismatch), 100% Vietnamese TTS token guard, `canvas.toDataURL('image/png')`, FFmpeg stderr draining, `alimiter level=disabled` (-14 LUFS, true peak <= -1.0 dBTP), clean cancel with 0 orphan Chromium/FFmpeg processes.
- Compliance: block hate speech, racism, regional discrimination, or illegal/offensive attacks per Vietnamese & international law. No manual affiliate features.
- Workflow discipline: inspect target files first, touch only what the current phase asks for, run relevant tests, report exact `file:line` & real command outputs, then STOP.
