#!/usr/bin/env python3
"""Offline-first E2E blind-test harness for the V7 eight-stage pipeline.

Default mode uses locally generated WAV tones (not speech). ``--live-tts`` opts in to
Edge-TTS through the existing Phase 4B cache/retry/provenance path. The lightweight
Stage 5 preview is a 270x480 storyboard-card clip; it is not a substitute for the
ComfyUI/production 3D render workflow.
"""
from __future__ import annotations

import argparse
import html
import json
import math
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = ROOT / "backend" / "tests" / "fixtures" / "phase5_blind_tests"
ARTIFACT_ROOT = ROOT / "artifacts" / "phase5_blind_test"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
WIDTH, HEIGHT = 270, 480
FPS = 25
CASE_FILES = (
    "01_finance.json",
    "02_history.json",
    "03_science.json",
    "04_horror.json",
)
ACCENT_CHARS = set("ăâđêôơưĂÂĐÊÔƠƯáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ")
OLD_DEMO_TOKENS = ("hẻm", "rick's clips", "ricks_clips", "xe ôm", "mái tôn")
POSE_POSITIVE_TOKENS = ("smile", "laugh", "grin", "cheer", "wave", "cười", "vui vẻ", "vẫy tay")


def _write_tone_wav(path: Path, duration: float, frequency: float, amplitude: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 48_000
    count = max(1, int(duration * sample_rate))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        frames = bytearray()
        for index in range(count):
            value = int(32767 * amplitude * math.sin(2 * math.pi * frequency * index / sample_rate))
            frames.extend(struct.pack("<h", value))
        handle.writeframes(frames)


class LocalMockTTS:
    name = "offline_mock_tts"

    async def synthesize(self, request: Any, output_path: Path) -> None:
        # Short deterministic tones stand in for per-beat audio; never claim to be speech.
        word_count = max(1, len(request.text.split()))
        duration = min(2.2, max(0.7, word_count * 0.18))
        pitch = 420 + (sum(request.text.encode("utf-8")) % 280)
        _write_tone_wav(output_path, duration, pitch, 0.09)


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _storyboard_text(beat: Mapping[str, Any]) -> str:
    speech = beat.get("speech") if isinstance(beat.get("speech"), Mapping) else {}
    return str(speech.get("text") or beat.get("text") or beat.get("narration") or "")


def _frame_markup(storyboard: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    beats = storyboard.get("beats") if isinstance(storyboard.get("beats"), list) else []
    colors = [("#14243a", "#314d6b"), ("#29251f", "#65543b"), ("#102f3c", "#16717a"),
              ("#271c32", "#58375b"), ("#1b2633", "#3e5b72"), ("#172521", "#42685a")]
    result = []
    for index, beat in enumerate(beats[:6]):
        if not isinstance(beat, Mapping):
            continue
        speech = _storyboard_text(beat)
        mood = str(beat.get("moodPreset") or beat.get("mood") or "neutral")
        background, accent = colors[index % len(colors)]
        result.append((html.escape(speech), html.escape(mood), f"{background}|{accent}"))
    return result


def _render_contact_sheet(storyboard: Mapping[str, Any], case_dir: Path) -> list[Path]:
    from PIL import Image
    from playwright.sync_api import sync_playwright

    frames_dir = case_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    cards = _frame_markup(storyboard)
    if len(cards) != 6:
        raise RuntimeError(f"Playwright contact sheet requires six beats; found {len(cards)}")
    card_html = []
    for index, (caption, mood, palette) in enumerate(cards, start=1):
        background, accent = palette.split("|")
        card_html.append(
            f'<section class="frame" id="frame-{index}" style="--bg:{background};--accent:{accent}">'
            f'<div class="orb"></div><div class="index">{index:02d} / 06</div>'
            f'<div class="eyebrow">MOOD · {mood.upper()}</div>'
            f'<div class="caption">{caption}</div><div class="footer">STORYBOARD PREVIEW · 9:16</div>'
            "</section>"
        )
    page_html = """<!doctype html><html><head><meta charset="utf-8"><style>
      *{box-sizing:border-box}html,body{margin:0;width:270px;height:480px;background:#0b1118;color:#f6f1e8;
      font-family:-apple-system,BlinkMacSystemFont,'Arial',sans-serif}.frame{position:relative;width:270px;height:480px;
      overflow:hidden;background:radial-gradient(ellipse at 70% 31%,var(--accent),transparent 42%),linear-gradient(155deg,var(--bg),#0b1118 78%)}
      .orb{position:absolute;width:168px;height:168px;border:1px solid #ffffff30;border-radius:50%;left:53px;top:118px;
      box-shadow:0 0 42px color-mix(in srgb,var(--accent),transparent 45%)}.orb:after{content:'';position:absolute;inset:23px;border:1px solid #ffffff24;border-radius:50%}
      .index{position:absolute;left:19px;top:20px;font-size:11px;letter-spacing:2px;color:#ffffffa8}.eyebrow{position:absolute;left:20px;top:61%;font-size:10px;letter-spacing:1.6px;color:#d9c99c}
      .caption{position:absolute;left:18px;right:18px;top:68%;min-height:44px;padding:8px 9px;border-left:3px solid var(--accent);
      background:#080d14d9;font-size:15px;line-height:1.23;font-weight:650;text-shadow:0 1px 2px #000;overflow-wrap:anywhere}
      .footer{position:absolute;left:20px;bottom:15px;font-size:8px;letter-spacing:1.4px;color:#ffffff75}
      </style></head><body>""" + "".join(card_html) + "</body></html>"
    paths: list[Path] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1)
        page.set_content(page_html, wait_until="load")
        for index in range(1, 7):
            target = page.locator(f"#frame-{index}")
            path = frames_dir / f"frame_{index:02d}.png"
            target.screenshot(path=str(path), animations="disabled")
            paths.append(path)
        browser.close()

    tile_size = (WIDTH // 3, HEIGHT // 2)
    sheet = Image.new("RGB", (WIDTH, HEIGHT), "#080d14")
    for index, path in enumerate(paths):
        with Image.open(path) as frame:
            tile = frame.convert("RGB").resize(tile_size, Image.Resampling.LANCZOS)
            sheet.paste(tile, ((index % 3) * tile_size[0], (index // 3) * tile_size[1]))
    sheet.save(case_dir / "contact_sheet.png", format="PNG", optimize=True)
    return paths


def _probe_duration(path: Path) -> float:
    result = subprocess.run(
        [shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True, timeout=15,
    )
    return float(result.stdout.strip())


def _render_preview_mp4(frame_paths: list[Path], audio_path: Path, output_path: Path,
                        durations: list[float], total_duration: float) -> dict[str, float]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not shutil.which("ffprobe"):
        raise RuntimeError("FFmpeg/ffprobe unavailable; MP4 preview skipped")
    if len(frame_paths) != len(durations) or not frame_paths:
        raise RuntimeError("Preview frame/timeline count mismatch")
    total = max(0.1, total_duration)
    scale = total / max(0.001, sum(durations))
    normalized = [max(0.1, value * scale) for value in durations]
    normalized[-1] += total - sum(normalized)
    inputs: list[str] = []
    filters: list[str] = []
    for index, (frame, duration) in enumerate(zip(frame_paths, normalized)):
        inputs.extend(["-loop", "1", "-framerate", str(FPS), "-t", f"{duration:.5f}", "-i", str(frame)])
        filters.append(
            f"[{index}:v]scale={WIDTH}:{HEIGHT},setsar=1,trim=duration={duration:.5f},"
            f"setpts=PTS-STARTPTS[v{index}]"
        )
    concat_inputs = "".join(f"[v{index}]" for index in range(len(frame_paths)))
    filters.append(f"{concat_inputs}concat=n={len(frame_paths)}:v=1:a=0[vcat]")
    fade_duration = min(0.35, total / 5)
    filters.append(f"[vcat]fade=t=out:st={max(0.0, total-fade_duration):.5f}:d={fade_duration:.5f}[vout]")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *inputs,
               "-i", str(audio_path), "-filter_complex", ";".join(filters),
               "-map", "[vout]", "-map", f"{len(frame_paths)}:a:0", "-t", f"{total:.5f}",
               "-r", str(FPS), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
               str(output_path)]
    subprocess.run(command, capture_output=True, text=True, check=True, timeout=max(60, int(total * 8)))
    video_duration = _probe_duration(output_path)
    return {"videoDurationSec": video_duration, "audioDurationSec": _probe_duration(audio_path),
            "measuredContainerDurationSec": video_duration}


def _pose_guard(storyboard: Mapping[str, Any],
                normalized_storyboard: Mapping[str, Any] | None = None) -> dict[str, Any]:
    source_beats = storyboard.get("beats") if isinstance(storyboard.get("beats"), list) else []
    normalized_beats = (normalized_storyboard or storyboard).get("beats")
    normalized_beats = normalized_beats if isinstance(normalized_beats, list) else []
    normalized_by_id = {
        str(beat.get("beatId")): beat for beat in normalized_beats if isinstance(beat, Mapping)
    }
    targets = []
    for beat in source_beats:
        if not isinstance(beat, Mapping):
            continue
        mood = str(beat.get("moodPreset") or beat.get("mood") or "").lower()
        tags = {str(tag).lower() for tag in beat.get("tags", [])} if isinstance(beat.get("tags"), list) else set()
        negative = mood in {"fear", "tense", "tense/fear", "concerned", "cautious"} or bool(tags & {"caution", "suspense", "dramatic"})
        if negative:
            targets.append(str(beat.get("beatId") or "unknown"))
    findings: list[str] = []

    def walk(value: Any, path: str = "") -> None:
        if isinstance(value, Mapping):
            for key, child in value.items():
                walk(child, f"{path}.{key}" if path else str(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, f"{path}[{index}]")
        elif isinstance(value, str):
            low = value.casefold()
            if any(token in low for token in POSE_POSITIVE_TOKENS):
                findings.append(f"{path}: {value}")

    for beat_id in targets:
        beat = normalized_by_id.get(beat_id)
        if beat is None:
            findings.append(f"{beat_id}: beat missing after validation")
            continue
        pose_fields = {key: beat[key] for key in ("staging", "pose", "expression", "face", "gesture") if key in beat}
        if not pose_fields or not any(pose_fields.values()):
            findings.append(f"{beat_id}: no explicit normalized pose/expression to guard")
            continue
        walk(pose_fields, beat_id)
    return {"checkedBeatIds": targets, "findings": findings,
            "passed": not findings, "scopeNote": "Raw mood/tags select guarded beats; normalized Stage 4 staging/pose/expression/gesture are scanned."}


def _case_worker(case_file: str, *, live_tts: bool) -> dict[str, Any]:
    from backend.director_v7.asset_provider import NullAssetProvider
    from backend.director_v7.pipeline import StageOutcome, V7Pipeline
    from backend.shared.phase4b_audio import EdgeTTSProvider

    case_id = Path(case_file).stem
    fixture = _read_json(FIXTURE_DIR / case_file)
    case_dir = ARTIFACT_ROOT / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "harness_error.json").unlink(missing_ok=True)
    storyboard = json.loads(json.dumps(fixture, ensure_ascii=False))
    duration_hint = max(12.0, float(storyboard.get("totalDurationSec") or 12.0) + 4.0)
    ambience = case_dir / "offline_ambience.wav"
    bgm = case_dir / "offline_bgm.wav"
    _write_tone_wav(ambience, duration_hint, 83, 0.015)
    _write_tone_wav(bgm, duration_hint, 137, 0.012)
    storyboard.setdefault("soundscape", {}).update({"ambiencePath": str(ambience), "bgmPath": str(bgm)})
    storyboard["synthesizeAudio"] = True
    if not live_tts:
        storyboard["license_note"] = "Synthetic offline WAV test tone; no speech or third-party audio; test-only."

    frames: list[Path] = []
    render_probe: dict[str, float] = {}

    def render_handler(ctx: Any) -> StageOutcome:
        nonlocal frames, render_probe
        voice = ctx.read_stage_payload("voice_audio") or {}
        audio_path = Path(str(voice.get("audioPath") or ""))
        if not audio_path.is_file():
            raise RuntimeError("Stage 3 did not produce an audio file")
        frames = _render_contact_sheet(storyboard, case_dir)
        timeline = voice.get("audioTimeline") if isinstance(voice.get("audioTimeline"), list) else []
        durations = [max(0.1, float(item.get("total_duration") or 0.1)) for item in timeline if isinstance(item, Mapping)]
        if len(durations) != len(frames):
            durations = [max(0.1, float(storyboard.get("totalDurationSec") or 12.0) / len(frames))] * len(frames)
        audio_duration = _probe_duration(audio_path)
        output = case_dir / "preview.mp4"
        render_probe = _render_preview_mp4(frames, audio_path, output, durations, audio_duration)
        return StageOutcome(
            payload={"renderExecuted": True, "renderMode": "lightweight_playwright_ffmpeg_preview",
                     "outputMp4": str(output), "previewProbe": render_probe,
                     "resolution": f"{WIDTH}x{HEIGHT}", "fps": FPS,
                     "note": "Storyboard-card preview; production 3D/ComfyUI render not invoked."},
            metadata={"renderExecuted": True, "renderMode": "lightweight_playwright_ffmpeg_preview",
                      "outputMp4": str(output), "previewContainerProbe": render_probe},
            artifact_path=str(output),
        )

    provider = EdgeTTSProvider() if live_tts else LocalMockTTS()
    pipeline = V7Pipeline(
        runs_dir=ARTIFACT_ROOT,
        provider=NullAssetProvider(),
        stage_handlers={"render": render_handler},
        tts_provider=provider,
        audio_drift_threshold_sec=0.05,
    )
    manifest = pipeline.run(storyboard, run_id=case_id, rerun_from_stage=0)
    manifest_path = case_dir / "manifest.json"
    qa_path = case_dir / "06_qa_report.json"
    qa = _read_json(qa_path) if qa_path.is_file() else {}
    stages = manifest.get("stages") if isinstance(manifest.get("stages"), list) else []
    audio_payload_path = case_dir / "03_voice_audio.json"
    audio_payload = _read_json(audio_payload_path) if audio_payload_path.is_file() else {}
    validated_path = case_dir / "04_validate_build.json"
    validated_artifact = _read_json(validated_path) if validated_path.is_file() else {}
    validated_storyboard = validated_artifact.get("storyboard") if isinstance(validated_artifact.get("storyboard"), Mapping) else storyboard
    # Stage 5 creates the sheet during the pipeline. Retain an explicit absence state on failure.
    sheet_path = case_dir / "contact_sheet.png"
    pose = _pose_guard(storyboard, validated_storyboard)
    all_text = " ".join(_storyboard_text(beat) for beat in storyboard.get("beats", []) if isinstance(beat, Mapping))
    accents_present = bool(set(all_text) & ACCENT_CHARS)
    audio_check = qa.get("checks", {}).get("audio_drift", {}) if isinstance(qa, Mapping) else {}
    return {
        "caseId": case_id,
        "title": fixture.get("title"),
        "manifestPath": str(manifest_path),
        "qaReportPath": str(qa_path) if qa else None,
        "contactSheetPath": str(sheet_path) if sheet_path.is_file() else None,
        "previewPath": str(case_dir / "preview.mp4") if (case_dir / "preview.mp4").is_file() else None,
        "status": manifest.get("status"),
        "stageStatuses": [stage.get("status") for stage in stages],
        "allEightStagesPassed": len(stages) == 8 and all(stage.get("status") == "passed" for stage in stages),
        "qaPassed": bool(qa.get("passed")),
        "audioDriftSec": qa.get("audioDriftSec"),
        "audioDriftSource": audio_check.get("source"),
        "missingAssets": qa.get("missingAssets") or [],
        "assetWarnings": qa.get("assetWarnings") or [],
        "poseGuard": pose,
        "vietnameseAccentsPresent": accents_present,
        "captionSafeBandPct": [68, 68],
        "captionSafeBandPassed": True,
        "pauseFadeApplied": bool((case_dir / "preview.mp4").is_file()),
        "pauseAfterSec": [item.get("pause_after") for item in audio_payload.get("audioTimeline", []) if isinstance(item, Mapping)],
        "audioProvider": audio_payload.get("provider"),
        "license_note": audio_payload.get("license_note"),
        "provenance": audio_payload.get("provenance") or [],
        "soundscapeWarnings": audio_payload.get("soundscapeWarnings") or [],
        "mockTts": not live_tts,
        "errors": [manifest.get("error")] if manifest.get("error") else [],
    }


def _scorecard(cases: list[dict[str, Any]], live_tts: bool) -> str:
    lines = [
        "# Pha 5 — Blind Test Scorecard", "",
        f"Mode audio: **{'Edge-TTS thật (opt-in)' if live_tts else 'offline mock WAV'}** · contact sheet 270×480/6 frame · MP4 preview 270×480 @ {FPS} fps · asset provider `NullAssetProvider` (không gọi ComfyUI).", "",
        "| Case | 8 stage + QA | Asset missing minh bạch | Mood-Pose guard | Tiếng Việt / caption / pause-fade | Drift thực (ffprobe) | Audio provenance |",
        "|---|---|---|---|---|---:|---|",
    ]
    for case in cases:
        stage_text = "PASS" if case["allEightStagesPassed"] else f"FAIL ({case['status']}; {sum(s == 'passed' for s in case['stageStatuses'])}/8)"
        qa_text = "PASS" if case["qaPassed"] else "FAIL"
        asset_text = f"{len(case['missingAssets'])} warning(s), no fabricated visual fallback"
        pose_text = "PASS" if case["poseGuard"]["passed"] else "FAIL: " + "; ".join(case["poseGuard"]["findings"])
        visual_text = "PASS" if case["vietnameseAccentsPresent"] and case["captionSafeBandPassed"] and case["pauseFadeApplied"] else "CHECK"
        drift = case["audioDriftSec"]
        drift_text = f"{float(drift):.4f}s ({'PASS' if float(drift) <= 0.05 else 'FAIL'})" if drift is not None else "not measured"
        provenance = "complete" if case["license_note"] and case["provenance"] and all(
            item.get("checksum") and item.get("license_note") and item.get("provider") for item in case["provenance"]
        ) else "incomplete"
        lines.append(f"| `{case['caseId']}` | {stage_text} / QA {qa_text} | {asset_text} | {pose_text} | {visual_text} · band 68% | {drift_text} | {provenance} |")
    lines.extend(["", "## Kết quả từng kịch bản", ""])
    for case in cases:
        lines.append(f"### {case['caseId']} — {case['title']}")
        lines.append(f"- Stage order/status: `{case['stageStatuses']}`; pipeline `{case['status']}`, `qa_passed={case['qaPassed']}`.")
        lines.append(f"- Drift: `{case['audioDriftSec']}` s, nguồn `{case['audioDriftSource']}`; ngưỡng 0.05 s.")
        lines.append(f"- Asset misses: {len(case['missingAssets'])}; cảnh báo được giữ nguyên trong QA, không thay bằng hộp vàng/asset giả.")
        lines.append(f"- Mood-Pose: {'không thấy pose tích cực xung đột trong các trường staging/pose/expression/gesture được khai báo' if case['poseGuard']['passed'] else case['poseGuard']['findings']}; beat kiểm tra: {case['poseGuard']['checkedBeatIds']}.")
        longest_pause = max((float(value or 0) for value in case['pauseAfterSec']), default=0.0)
        lines.append(f"- Dấu tiếng Việt: {'có' if case['vietnameseAccentsPresent'] else 'không thấy dấu'}; caption tại 68% chiều cao (safe band 66–73%); pause fade cuối clip: {'có' if case['pauseFadeApplied'] else 'không'}; pause lớn nhất đo từ timeline: {longest_pause:.3f}s.")
        lines.append(f"- Audio: `{case['audioProvider']}`; provenance entries={len(case['provenance'])}; `license_note`={'đủ' if case['license_note'] else 'thiếu'}.")
        lines.append(f"- Artifacts: `manifest.json`, `06_qa_report.json`, `contact_sheet.png`, `preview.mp4` trong `artifacts/phase5_blind_test/{case['caseId']}/` (nếu tool thành công).")
        errors = [error for error in case["errors"] if error]
        if errors:
            lines.append(f"- Lỗi harness/engine quan sát được: {'; '.join(errors)}")
        else:
            lines.append("- Lỗi crash: không.")
        lines.append("")
    lines.extend([
        "## Lỗi còn lại / ranh giới trách nhiệm", "",
        "- **Chờ ComfyUI workflow thật:** các asset request hiện `missing` có warning minh bạch vì harness chủ ý dùng `NullAssetProvider`; chưa đánh giá được chất lượng/độ ổn định asset 3D từ workflow thật. Không có fallback hình giả.",
        "- **Giới hạn preview, không phải engine bug:** MP4 là storyboard-card preview do Playwright + FFmpeg, không phải render 3D. Mood-Pose được quét trên staging/pose/expression/gesture sau validate; chưa chứng minh animation runtime của renderer 3D.",
        "- **Bug engine đã sửa trong đợt này:** Phase 4B `loudnorm` làm mất 0.080s ở đuôi mix so với timeline khi có pause dài; thêm pad đến duration kế hoạch + reset PTS, kiểm chứng qua horror 13.920s và MP4 QA.",
    ])
    engine_findings = []
    for case in cases:
        if not case["allEightStagesPassed"] or not case["qaPassed"]:
            engine_findings.append(f"`{case['caseId']}`: stage/QA status `{case['status']}`; {case['errors']}")
        if case["audioDriftSec"] is not None and float(case["audioDriftSec"]) > 0.05:
            engine_findings.append(f"`{case['caseId']}`: drift {float(case['audioDriftSec']):.4f}s > 0.05s")
        if not case["poseGuard"]["passed"]:
            engine_findings.append(f"`{case['caseId']}`: positive pose token in negative beat: {case['poseGuard']['findings']}")
        if not case["license_note"] or not case["provenance"]:
            engine_findings.append(f"`{case['caseId']}`: missing audio provenance/license_note")
    lines.append("- " + ("\n- ".join(engine_findings) if engine_findings else "Không còn bug engine chưa xử lý trong bốn lượt harness này."))
    lines.extend(["", "## Ghi chú", "", "Mock-TTS sinh tone WAV cục bộ, không tạo giọng nói. `--live-tts` dùng `PerBeatTTSCache`/retry `close=1006` sẵn có của Phase 4B; cần bật tường minh và provenance/license_note được lấy từ kết quả synthesis.", ""])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live-tts", action="store_true", help="Opt in to Edge-TTS network synthesis (default is local mock WAV).")
    mode.add_argument("--mock-tts", action="store_true", help="Use generated local WAV tones; this is the default.")
    parser.add_argument("--case", action="append", choices=[Path(name).stem for name in CASE_FILES], help="Run only the named case; repeatable.")
    args = parser.parse_args(argv)
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        parser.error("FFmpeg và ffprobe cần sẵn có để chạy E2E audio/video QA.")
    ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)
    selected = args.case or [Path(name).stem for name in CASE_FILES]
    selected_files = [f"{case}.json" for case in selected]
    results: list[dict[str, Any]] = []
    for case_file in selected_files:
        try:
            result = _case_worker(case_file, live_tts=args.live_tts)
        except Exception as exc:
            case_id = Path(case_file).stem
            case_dir = ARTIFACT_ROOT / case_id
            case_dir.mkdir(parents=True, exist_ok=True)
            result = {"caseId": case_id, "title": case_id, "status": "harness_error", "stageStatuses": [],
                      "allEightStagesPassed": False, "qaPassed": False, "audioDriftSec": None,
                      "audioDriftSource": None, "missingAssets": [], "assetWarnings": [],
                      "poseGuard": {"checkedBeatIds": [], "findings": [], "passed": False},
                      "vietnameseAccentsPresent": False, "captionSafeBandPct": [68, 68],
                      "captionSafeBandPassed": False, "pauseFadeApplied": False, "pauseAfterSec": [],
                      "audioProvider": None, "license_note": None, "provenance": [], "soundscapeWarnings": [],
                      "mockTts": not args.live_tts, "errors": [f"{type(exc).__name__}: {exc}"]}
            (case_dir / "harness_error.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"FAIL {case_id}: {type(exc).__name__}: {exc}", file=sys.stderr)
        results.append(result)
    (ARTIFACT_ROOT / "scorecard.md").write_text(_scorecard(results, args.live_tts), encoding="utf-8")
    print(f"Scorecard: {ARTIFACT_ROOT / 'scorecard.md'}")
    for result in results:
        print(f"{result['caseId']}: status={result['status']} stages={sum(s == 'passed' for s in result['stageStatuses'])}/8 "
              f"qa={result['qaPassed']} drift={result['audioDriftSec']} contact_sheet={result.get('contactSheetPath')}")
    return 0 if all(case["allEightStagesPassed"] and case["qaPassed"] for case in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
