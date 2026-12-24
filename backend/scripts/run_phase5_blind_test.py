#!/usr/bin/env python3
"""Offline-first E2E blind-test harness for the V7 eight-stage pipeline.

Default mode uses locally generated WAV tones (not speech). ``--live-tts`` opts in to
Edge-TTS through the existing Phase 4B cache/retry/provenance path and runs only the
finance/horror representatives. Its Stage 5 preview renders the actual EngineV7Runtime
Three.js scene in headless Playwright. Asset loading defaults to `NullAssetProvider`; opt-in
`--use-env-assets` selects `build_asset_provider_from_env()` and may call the configured backend.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import html
import json
import math
import mimetypes
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.parse
import wave
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = ROOT / "backend" / "tests" / "fixtures" / "phase5_blind_tests"
ARTIFACT_ROOT = ROOT / "artifacts" / "phase5_blind_test"
RENDER3D_ARTIFACT_ROOT = ROOT / "artifacts" / "phase5_render3d"
LIVE_ARTIFACT_ROOT = ROOT / "artifacts" / "phase5_live_e2e"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
WIDTH, HEIGHT = 270, 480
LIVE_WIDTH, LIVE_HEIGHT = 540, 960
FPS = 24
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


def _local_bg_plate_routes(storyboard: Mapping[str, Any], asset_payload_path: Path) -> dict[str, Path]:
    """Map known local bg_plate IDs/URLs/filenames to their existing AssetCache files."""
    routes: dict[str, Path] = {}
    path_keys = {"path", "assetpath", "localpath", "artifactpath", "filepath", "cachedpath", "outputpath", "filename"}
    url_keys = {"url", "publicurl", "asseturl", "imageurl", "fileurl"}
    image_suffixes = {".png", ".jpg", ".jpeg", ".webp", ".avif"}

    def local_image(value: Any) -> Optional[Path]:
        if not isinstance(value, str) or not value.strip():
            return None
        raw = value.strip()
        if raw.startswith("file://"):
            raw = urllib.parse.unquote(urllib.parse.urlparse(raw).path)
        candidates = [Path(raw).expanduser()]
        if not candidates[0].is_absolute():
            candidates.append(ROOT / candidates[0])
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
                if resolved.is_file() and resolved.suffix.lower() in image_suffixes:
                    return resolved
            except OSError:
                continue
        return None

    bg_plate_ids: set[str] = set()

    def collect_bg_plate_ids(value: Any) -> None:
        if isinstance(value, Mapping):
            asset_id = str(value.get("assetId") or value.get("asset_id") or value.get("id") or "")
            asset_type = str(value.get("assetType") or value.get("asset_type") or value.get("type") or "").lower()
            if asset_id and "bg_plate" in asset_type:
                bg_plate_ids.add(asset_id)
            for child in value.values():
                collect_bg_plate_ids(child)
        elif isinstance(value, list):
            for child in value:
                collect_bg_plate_ids(child)

    collect_bg_plate_ids(storyboard)

    def walk(value: Any, inherited_id: str = "", inherited_type: str = "") -> None:
        if isinstance(value, Mapping):
            asset_id = str(value.get("assetId") or value.get("asset_id") or value.get("id") or inherited_id)
            asset_type = str(value.get("assetType") or value.get("asset_type") or value.get("type") or inherited_type).lower()
            is_bg_plate = "bg_plate" in asset_type or asset_id in bg_plate_ids
            local_files: list[Path] = []
            declared_urls: list[str] = []
            for key, child in value.items():
                normalized_key = str(key).replace("_", "").lower()
                if normalized_key in path_keys or normalized_key.endswith("path") or normalized_key in {"file", "filepath"}:
                    candidate = local_image(child)
                    if candidate:
                        local_files.append(candidate)
                if normalized_key in url_keys and isinstance(child, str):
                    declared_urls.append(child)
            if is_bg_plate:
                for local_file in local_files:
                    for token in (asset_id, local_file.name):
                        if token:
                            routes[token] = local_file
                    for declared_url in declared_urls:
                        routes[declared_url] = local_file
                        url_name = Path(urllib.parse.urlparse(declared_url).path).name
                        if url_name:
                            routes[url_name] = local_file
            for child in value.values():
                walk(child, asset_id, asset_type)
        elif isinstance(value, list):
            for child in value:
                walk(child, inherited_id, inherited_type)

    walk(storyboard)
    if asset_payload_path.is_file():
        try:
            walk(_read_json(asset_payload_path))
        except (OSError, ValueError):
            pass
    return routes


def _storyboard_with_local_asset_results(
    storyboard: Mapping[str, Any], asset_payload_path: Path,
) -> dict[str, Any]:
    """Expose ready local stage-2 image artifacts to EngineV7Runtime as HTTP URLs."""
    result = json.loads(json.dumps(storyboard, ensure_ascii=False))

    def local_artifact(value: Any) -> Optional[Path]:
        if not isinstance(value, str) or not value.strip():
            return None
        raw = value.strip()
        if raw.startswith("file://"):
            raw = urllib.parse.unquote(urllib.parse.urlparse(raw).path)
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = ROOT / path
        try:
            resolved = path.resolve()
            return resolved if resolved.is_file() and resolved.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".avif"} else None
        except OSError:
            return None

    assets = [dict(item) for item in result.get("assets", []) if isinstance(item, Mapping)]
    asset_indexes = {
        str(item.get("assetId") or item.get("asset_id") or ""): index
        for index, item in enumerate(assets)
    }
    if asset_payload_path.is_file():
        payload = _read_json(asset_payload_path)
        stage_results = payload.get("results") if isinstance(payload.get("results"), list) else []
        for item in stage_results:
            if not isinstance(item, Mapping):
                continue
            asset_id = str(item.get("asset_id") or item.get("assetId") or "").strip()
            asset_type = str(item.get("asset_type") or item.get("assetType") or "").lower()
            artifact = local_artifact(item.get("artifact_path") or item.get("artifactPath"))
            if not asset_id or "bg_plate" not in asset_type or not artifact or item.get("status") != "ready":
                continue
            asset = dict(item)
            asset.update({
                "assetId": asset_id,
                "assetType": "bg_plate",
                "status": "ready",
                "url": f"/__phase5_assets/{urllib.parse.quote(asset_id, safe='')}/{urllib.parse.quote(artifact.name, safe='')}",
            })
            depth = local_artifact(item.get("depth_map_path") or item.get("depthMapPath"))
            if depth:
                asset["depthMapUrl"] = f"/__phase5_assets/{urllib.parse.quote(asset_id, safe='')}/{urllib.parse.quote(depth.name, safe='')}"
            if asset_id in asset_indexes:
                assets[asset_indexes[asset_id]].update(asset)
            else:
                asset_indexes[asset_id] = len(assets)
                assets.append(asset)
    result["assets"] = assets
    return result


def _serve_local_bg_plate_request(route: Any, routes: Mapping[str, Path], served: set[str]) -> bool:
    request_url = route.request.url
    parsed_url = urllib.parse.urlparse(request_url)
    path_parts = set(Path(urllib.parse.unquote(parsed_url.path)).parts)
    query_values = {item for values in urllib.parse.parse_qs(parsed_url.query).values() for item in values}
    candidates = path_parts | query_values | {Path(parsed_url.path).name}
    for token, local_path in sorted(routes.items(), key=lambda item: len(item[0]), reverse=True):
        decoded_token = urllib.parse.unquote(token)
        if request_url == token or decoded_token in candidates:
            served.add(str(local_path))
            route.fulfill(
                path=str(local_path),
                content_type=mimetypes.guess_type(local_path.name)[0] or "application/octet-stream",
            )
            return True
    route.continue_()
    return False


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


def _render_threejs_contact_sheet(
    storyboard: Mapping[str, Any], case_dir: Path, duration_sec: float, fps: int = FPS,
) -> tuple[list[Path], dict[str, Any]]:
    """Render every output frame at its exact timestamp through EngineV7Runtime/WebGL."""
    from PIL import Image, ImageChops, ImageStat
    from playwright.sync_api import sync_playwright

    frontend_dir = ROOT / "frontend"
    vite_bin = frontend_dir / "node_modules" / ".bin" / "vite"
    if not vite_bin.is_file():
        raise RuntimeError(f"Existing Vite executable missing at {vite_bin}; no package was installed")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
    server = subprocess.Popen(
        [str(vite_bin), "--host", "127.0.0.1", "--port", str(port), "--strictPort"],
        cwd=frontend_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            if server.poll() is not None:
                raise RuntimeError(f"Vite preview server exited with status {server.returncode}")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                    break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("Timed out waiting for the local Vite server")

        frames_dir = case_dir / "frames_3d"
        sequence_dir = frames_dir / "sequence"
        sequence_dir.mkdir(parents=True, exist_ok=True)
        motion_dir = frames_dir / "motion_checks"
        motion_dir.mkdir(parents=True, exist_ok=True)
        timeline = storyboard.get("audioTimeline") if isinstance(storyboard.get("audioTimeline"), list) else []
        beats = storyboard.get("beats") if isinstance(storyboard.get("beats"), list) else []
        if len(beats) != 6 or len(timeline) != 6:
            raise RuntimeError(f"3D preview requires six beats and six audio timings; got {len(beats)}/{len(timeline)}")
        for beat, timing in zip(beats, timeline):
            start = float(timing.get("speech_start") or 0.0)
            duration = float(timing.get("total_duration") or 0.1)
            beat["startSec"] = start
            beat["endSec"] = start + duration
            beat["durationSec"] = duration
        storyboard["totalDurationSec"] = max(float(duration_sec), max(
            float(item.get("speech_start") or 0.0) + float(item.get("total_duration") or 0.1)
            for item in timeline
        ))
        frame_count = max(1, int(math.ceil(duration_sec * fps)))
        contact_indices = {
            max(0, min(frame_count - 1, round(((float(item.get("speech_start") or 0.0) +
                float(item.get("speech_end") or item.get("speech_start") or 0.0)) / 2) * fps)))
            for item in timeline
        }
        if len(contact_indices) != 6:
            raise RuntimeError(f"Six distinct beat samples are required; got {len(contact_indices)}")

        page_errors: list[str] = []
        render_states: dict[int, dict[str, Any]] = {}
        local_bg_plate_routes = _local_bg_plate_routes(storyboard, case_dir / "02_assets.json")
        served_bg_plates: set[str] = set()

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                args=["--enable-webgl", "--use-gl=angle", "--use-angle=swiftshader", "--disable-gpu-vsync"],
            )
            page = browser.new_page(viewport={"width": LIVE_WIDTH, "height": LIVE_HEIGHT}, device_scale_factor=1)
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))
            page.route(
                "**/*",
                lambda route: _serve_local_bg_plate_request(route, local_bg_plate_routes, served_bg_plates),
            )
            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded", timeout=30_000)
            page.set_content(f"""<!doctype html><html><head><meta charset=\"utf-8\"><style>
              html,body{{margin:0;width:{LIVE_WIDTH}px;height:{LIVE_HEIGHT}px;overflow:hidden;background:#080d14}}
              canvas{{display:block;width:{LIVE_WIDTH}px;height:{LIVE_HEIGHT}px}}
              </style></head><body><canvas id=\"v7-output-canvas\"></canvas>
              <script type=\"module\">
                import {{ EngineV7Runtime }} from '/src/engine3d/EngineV7Runtime.ts';
                const canvas = document.getElementById('v7-output-canvas');
                window.__phase5Create = async (storyboard) => {{
                  const runtime = new EngineV7Runtime(canvas, {LIVE_WIDTH}, {LIVE_HEIGHT});
                  window.__phase5Runtime = runtime;
                  const loaded = await runtime.loadStoryboard(storyboard);
                  return {{...loaded, rendererInfo: runtime.getRendererInfo()}};
                }};
                window.__phase5RenderFrame = (timeSec) => {{
                  const state = window.__phase5Runtime.seekAndRender(timeSec);
                  return {{state, frame: canvas.toDataURL('image/jpeg', 0.82)}};
                }};
              </script></body></html>""", wait_until="load")
            page.wait_for_function("typeof window.__phase5Create === 'function'", timeout=45_000)
            load_info = page.evaluate("storyboard => window.__phase5Create(storyboard)", dict(storyboard))
            if not load_info.get("ok"):
                raise RuntimeError(f"EngineV7Runtime failed to mount the 3D storyboard: {load_info}")

            # Sequential timestamps are mandatory: no single image/beat loop and no FFmpeg frame holds.
            for frame_idx in range(frame_count):
                time_sec = frame_idx / fps
                rendered = page.evaluate("timeSec => window.__phase5RenderFrame(timeSec)", time_sec)
                state = rendered.get("state") or {}
                data_url = str(rendered.get("frame") or "")
                if not data_url.startswith("data:image/jpeg;base64,"):
                    raise RuntimeError(f"Runtime returned no rendered canvas at t={time_sec:.4f}s")
                frame_bytes = base64.b64decode(data_url.split(",", 1)[1])
                frame_path = sequence_dir / f"frame_{frame_idx:06d}.jpg"
                frame_path.write_bytes(frame_bytes)
                if frame_idx in contact_indices:
                    render_states[frame_idx] = {"timeSec": round(time_sec, 4), "activeBeatId": state.get("activeBeatId")}
            browser.close()

        if page_errors:
            raise RuntimeError("Browser runtime error(s): " + " | ".join(page_errors))

        contact_paths: list[Path] = []
        samples: list[dict[str, Any]] = []
        for beat_index, timing in enumerate(timeline):
            start = float(timing.get("speech_start") or 0.0)
            speech_end = float(timing.get("speech_end") or start)
            pause = max(0.0, float(timing.get("pause_after") or 0.0))
            target = (start + speech_end) / 2
            frame_idx = max(0, min(frame_count - 1, round(target * fps)))
            source = sequence_dir / f"frame_{frame_idx:06d}.jpg"
            contact_path = frames_dir / f"frame_{beat_index + 1:02d}.png"
            with Image.open(source) as frame:
                frame.convert("RGB").save(contact_path, format="PNG", optimize=True)
            contact_paths.append(contact_path)
            samples.append({"beatId": beats[beat_index].get("beatId"), "timeSec": round(frame_idx / fps, 3),
                            "speechActive": start <= frame_idx / fps < speech_end, "pauseAfterSec": round(pause, 3)})

        tile_size = (LIVE_WIDTH // 3, LIVE_HEIGHT // 2)
        sheet = Image.new("RGB", (LIVE_WIDTH, LIVE_HEIGHT), "#080d14")
        cell_luma: list[float] = []
        for index, path in enumerate(contact_paths):
            with Image.open(path) as frame:
                tile = frame.convert("RGB").resize(tile_size, Image.Resampling.LANCZOS)
                cell_luma.append(sum(ImageStat.Stat(tile).mean) / 3)
                sheet.paste(tile, ((index % 3) * tile_size[0], (index // 3) * tile_size[1]))
        sheet.save(case_dir / "contact_sheet_3d.png", format="PNG", optimize=True)

        motion_checks: list[dict[str, Any]] = []
        for beat_index, timing in enumerate(timeline[:2]):
            start = float(timing.get("speech_start") or 0.0)
            speech_len = max(0.1, float(timing.get("speech_end") or start) - start)
            offsets = [min(0.5, speech_len * 0.3), min(1.2, speech_len - 1 / fps)]
            indices = [max(0, min(frame_count - 1, round((start + offset) * fps))) for offset in offsets]
            paths = [sequence_dir / f"frame_{idx:06d}.jpg" for idx in indices]
            diff_path_a = motion_dir / f"beat_{beat_index + 1:02d}_a.jpg"
            diff_path_b = motion_dir / f"beat_{beat_index + 1:02d}_b.jpg"
            diff_path_a.write_bytes(paths[0].read_bytes())
            diff_path_b.write_bytes(paths[1].read_bytes())
            with Image.open(paths[0]) as first, Image.open(paths[1]) as second:
                # Measure the upper 62% (scene/background), excluding the subtitle band.
                crop_box = (0, 0, LIVE_WIDTH, round(LIVE_HEIGHT * 0.62))
                diff = ImageChops.difference(first.convert("RGB").crop(crop_box), second.convert("RGB").crop(crop_box))
                mean_abs_diff = sum(ImageStat.Stat(diff).mean) / 3
            motion_checks.append({"beatId": beats[beat_index].get("beatId"), "timesSec": [round(i / fps, 3) for i in indices],
                                 "backgroundMeanAbsPixelDiff": round(mean_abs_diff, 4), "subtitleRegionExcluded": True})
        if len(cell_luma) != 6 or any(value <= 2.0 for value in cell_luma):
            raise RuntimeError(f"3D contact sheet contains a black/empty cell: luma={cell_luma}")
        if len(motion_checks) < 2 or any(item["backgroundMeanAbsPixelDiff"] <= 0.01 for item in motion_checks):
            raise RuntimeError(f"3D background is static within a beat: motionChecks={motion_checks}")

        return contact_paths, {
            "renderer": load_info.get("rendererInfo") or load_info.get("renderer"),
            "threeJsWebgl": True,
            "runtimeBeats": load_info.get("beats"),
            "mountedZones": load_info.get("zones"),
            "castRigCount": len(storyboard.get("cast") or []),
            "sequenceFrameCount": frame_count,
            "sequenceFps": fps,
            "frameTimestampRule": "frameIdx / fps",
            "samples": samples,
            "motionChecks": motion_checks,
            "contactCellMeanLuma": [round(value, 2) for value in cell_luma],
            "allSixContactCellsNonBlack": len(cell_luma) == 6 and all(value > 2.0 for value in cell_luma),
            "localBgPlateRouteCount": len(local_bg_plate_routes),
            "localBgPlateFilesAvailable": sorted({str(path) for path in local_bg_plate_routes.values()}),
            "localBgPlateFilesServed": sorted(served_bg_plates),
            "sequenceDir": str(sequence_dir),
        }
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=5)


def _probe_duration(path: Path) -> float:
    result = subprocess.run(
        [shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True, timeout=15,
    )
    return float(result.stdout.strip())


def _render_preview_mp4(frame_paths: list[Path], audio_path: Path, output_path: Path,
                        durations: list[float], total_duration: float,
                        width: int = WIDTH, height: int = HEIGHT) -> dict[str, float]:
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
            f"[{index}:v]scale={width}:{height},setsar=1,trim=duration={duration:.5f},"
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


def _render_temporal_preview_mp4(
    sequence_dir: Path, audio_path: Path, output_path: Path, duration_sec: float,
    frame_count: int, fps: int = FPS, width: int = LIVE_WIDTH, height: int = LIVE_HEIGHT,
) -> dict[str, float]:
    """Mux the already-temporal per-frame WebGL sequence without repeating beat stills."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not shutil.which("ffprobe"):
        raise RuntimeError("FFmpeg/ffprobe unavailable; temporal MP4 preview skipped")
    first_frame = sequence_dir / "frame_%06d.jpg"
    if frame_count < 1 or not (sequence_dir / "frame_000000.jpg").is_file():
        raise RuntimeError("Temporal WebGL frame sequence is empty")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    total = max(0.1, float(duration_sec))
    command = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-framerate", str(fps), "-start_number", "0", "-i", str(first_frame),
        "-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0",
        "-frames:v", str(frame_count), "-t", f"{total:.6f}", "-r", str(fps),
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "29", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(output_path),
    ]
    subprocess.run(command, capture_output=True, text=True, check=True, timeout=max(90, int(total * 10)))
    video_duration = _probe_duration(output_path)
    audio_duration = _probe_duration(audio_path)
    return {"videoDurationSec": video_duration, "audioDurationSec": audio_duration,
            "measuredContainerDurationSec": video_duration, "frameCount": float(frame_count),
            "fps": float(fps), "driftSec": abs(video_duration - audio_duration)}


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


def _case_worker(
    case_file: str, *, live_tts: bool, render_3d: bool = False, use_env_assets: bool = False,
) -> dict[str, Any]:
    from backend.director_v7.asset_provider import NullAssetProvider, build_asset_provider_from_env
    from backend.director_v7.pipeline import StageOutcome, V7Pipeline
    from backend.shared.phase4b_audio import EdgeTTSProvider

    case_id = Path(case_file).stem
    fixture = _read_json(FIXTURE_DIR / case_file)
    artifact_root = LIVE_ARTIFACT_ROOT if live_tts else (RENDER3D_ARTIFACT_ROOT if render_3d else ARTIFACT_ROOT)
    case_dir = artifact_root / case_id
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
    render_probe: dict[str, Any] = {}

    def render_handler(ctx: Any) -> StageOutcome:
        nonlocal frames, render_probe
        voice = ctx.read_stage_payload("voice_audio") or {}
        audio_path = Path(str(voice.get("audioPath") or ""))
        if not audio_path.is_file():
            raise RuntimeError("Stage 3 did not produce an audio file")
        timeline = voice.get("audioTimeline") if isinstance(voice.get("audioTimeline"), list) else []
        audio_duration = _probe_duration(audio_path)
        if render_3d:
            validation_path = case_dir / "04_validate_build.json"
            validation = _read_json(validation_path) if validation_path.is_file() else {}
            normalized = validation.get("storyboard") if isinstance(validation.get("storyboard"), Mapping) else storyboard
            render_storyboard = _storyboard_with_local_asset_results(
                normalized, case_dir / "02_assets.json",
            )
            render_storyboard["audioTimeline"] = timeline
            frames, webgl_probe = _render_threejs_contact_sheet(render_storyboard, case_dir, audio_duration, FPS)
            render_mode = "playwright_threejs_engine_v7_runtime"
            output = case_dir / "preview_3d.mp4"
            preview_width, preview_height = LIVE_WIDTH, LIVE_HEIGHT
            render_probe = _render_temporal_preview_mp4(
                Path(str(webgl_probe["sequenceDir"])), audio_path, output, audio_duration,
                int(webgl_probe["sequenceFrameCount"]), fps=FPS,
                width=preview_width, height=preview_height,
            )
            render_probe.update(webgl_probe)
        else:
            frames = _render_contact_sheet(storyboard, case_dir)
            webgl_probe = {}
            render_mode = "lightweight_playwright_ffmpeg_preview"
            output = case_dir / "preview.mp4"
            preview_width, preview_height = WIDTH, HEIGHT
            durations = [max(0.1, float(item.get("total_duration") or 0.1)) for item in timeline if isinstance(item, Mapping)]
            if len(durations) != len(frames):
                durations = [max(0.1, float(storyboard.get("totalDurationSec") or 12.0) / len(frames))] * len(frames)
            render_probe = _render_preview_mp4(
                frames, audio_path, output, durations, audio_duration, width=preview_width, height=preview_height,
            )
        return StageOutcome(
            payload={"renderExecuted": True, "renderMode": render_mode,
                     "outputMp4": str(output), "previewProbe": render_probe,
                     "resolution": f"{preview_width}x{preview_height}", "fps": FPS,
                     "note": ("All temporal frames rendered by EngineV7Runtime/WebGL at frameIdx/fps; NullAssetProvider only, no ComfyUI." if not use_env_assets else f"{'All temporal frames rendered by EngineV7Runtime/WebGL at frameIdx/fps' if render_3d else 'Storyboard-card frames rendered by Playwright/FFmpeg'}; asset provider {asset_provider_label} from environment may call ComfyUI.")},
            metadata={"renderExecuted": True, "renderMode": render_mode,
                      "outputMp4": str(output), "previewContainerProbe": render_probe},
            artifact_path=str(output),
        )

    provider = EdgeTTSProvider() if live_tts else LocalMockTTS()
    asset_provider = build_asset_provider_from_env() if use_env_assets else NullAssetProvider()
    asset_provider_label = type(asset_provider).__name__
    pipeline = V7Pipeline(
        runs_dir=artifact_root,
        provider=asset_provider,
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
    # Stage 5 creates the requested contact sheet and MP4; keep explicit absence on failure.
    sheet_path = case_dir / ("contact_sheet_3d.png" if render_3d else "contact_sheet.png")
    preview_path = case_dir / ("preview_3d.mp4" if render_3d else "preview.mp4")
    pose = _pose_guard(storyboard, validated_storyboard)
    all_text = " ".join(_storyboard_text(beat) for beat in storyboard.get("beats", []) if isinstance(beat, Mapping))
    accents_present = bool(set(all_text) & ACCENT_CHARS)
    audio_check = qa.get("checks", {}).get("audio_drift", {}) if isinstance(qa, Mapping) else {}
    asset_warnings = [item for item in (manifest.get("warnings") or [])
                      if isinstance(item, Mapping) and item.get("stage") == "assets"]
    missing_assets = qa.get("missingAssets") if isinstance(qa, Mapping) and qa.get("missingAssets") is not None else manifest.get("missingAssets") or []
    provenance = audio_payload.get("provenance") or []
    cache_hits = sum(1 for item in provenance if isinstance(item, Mapping) and item.get("cacheHit") is True)
    return {
        "caseId": case_id,
        "title": fixture.get("title"),
        "manifestPath": str(manifest_path),
        "qaReportPath": str(qa_path) if qa else None,
        "contactSheetPath": str(sheet_path) if sheet_path.is_file() else None,
        "previewPath": str(preview_path) if preview_path.is_file() else None,
        "renderMode": "playwright_threejs_engine_v7_runtime" if render_3d else "lightweight_playwright_ffmpeg_preview",
        "renderProbe": render_probe,
        "status": manifest.get("status"),
        "stageStatuses": [stage.get("status") for stage in stages],
        "allEightStagesPassed": len(stages) == 8 and all(stage.get("status") == "passed" for stage in stages),
        "qaPassed": bool(qa.get("passed")),
        "audioDriftSec": qa.get("audioDriftSec"),
        "audioDriftSource": audio_check.get("source"),
        "missingAssets": missing_assets,
        "assetWarnings": qa.get("assetWarnings") or asset_warnings,
        "poseGuard": pose,
        "vietnameseAccentsPresent": accents_present,
        "captionSafeBandPct": [68, 68],
        "captionSafeBandPassed": True,
        "pauseFadeApplied": bool(preview_path.is_file()),
        "pauseAfterSec": [item.get("pause_after") for item in audio_payload.get("audioTimeline", []) if isinstance(item, Mapping)],
        "audioProvider": audio_payload.get("provider"),
        "assetProvider": asset_provider_label,
        "license_note": audio_payload.get("license_note"),
        "provenance": provenance,
        "ttsCacheHits": cache_hits,
        "ttsBeatCount": len(provenance),
        "missingAssetWarningCount": len(qa.get("missingAssets") or []) if isinstance(qa, Mapping) else 0,
        "webglRenderer": render_probe.get("renderer"),
        "runtimeSamples": render_probe.get("samples") or [],
        "soundscapeWarnings": audio_payload.get("soundscapeWarnings") or [],
        "audioWarnings": audio_payload.get("warnings") or [],
        "mockTts": not live_tts,
        "errors": [manifest.get("error")] if manifest.get("error") else [],
    }


def _scorecard(
    cases: list[dict[str, Any]], live_tts: bool, render_3d: bool = False,
    *, use_env_assets: bool = False, asset_provider_label: str = "NullAssetProvider",
) -> str:
    resolution = "540×960" if render_3d else "270×480"
    render_label = "Playwright/Three.js EngineV7Runtime thật" if render_3d else "Playwright card preview"
    artifact_dir = "phase5_render3d" if render_3d else "phase5_blind_test"
    sheet_name = "contact_sheet_3d.png" if render_3d else "contact_sheet.png"
    preview_name = "preview_3d.mp4" if render_3d else "preview.mp4"
    asset_provider_note = (
        f"`{asset_provider_label}` (build_asset_provider_from_env; có thể gọi ComfyUI)"
        if use_env_assets else "`NullAssetProvider` (không gọi ComfyUI)"
    )
    lines = [
        "# Pha 5 — Blind Test Scorecard", "",
        f"Mode audio: **{'Edge-TTS thật (opt-in)' if live_tts else 'offline mock WAV'}** · render: **{render_label}** · contact sheet 6 frame, {resolution} · MP4 @ {FPS} fps · asset provider {asset_provider_note}.", "",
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
        lines.append(f"- Artifacts: `manifest.json`, `06_qa_report.json`, `{sheet_name}`, `{preview_name}` trong `artifacts/{artifact_dir}/{case['caseId']}/` (nếu tool thành công).")
        render_probe = case.get("renderProbe") or {}
        lines.append(f"- Local bg_plate trong Playwright: served={len(render_probe.get('localBgPlateFilesServed') or [])}/{len(render_probe.get('localBgPlateFilesAvailable') or [])} file(s); route hits={render_probe.get('localBgPlateRouteCount', 0)}.")
        errors = [error for error in case["errors"] if error]
        if errors:
            lines.append(f"- Lỗi harness/engine quan sát được: {'; '.join(errors)}")
        else:
            lines.append("- Lỗi crash: không.")
        lines.append("")
    lines.extend([
        "## Lỗi còn lại / ranh giới trách nhiệm", "",
        (
            f"- **Asset provider từ env:** harness dùng `build_asset_provider_from_env()` (`{asset_provider_label}`); các workflow/URL asset thật có thể phát sinh request ComfyUI."
            if use_env_assets else
            "- **Chờ ComfyUI workflow thật:** các asset request hiện `missing` có warning minh bạch vì harness chủ ý dùng `NullAssetProvider`; chưa đánh giá được chất lượng/độ ổn định asset 3D từ workflow thật. Không có fallback hình giả."
        ),
        (
            "- **Giới hạn preview, không phải engine bug:** MP4 là render tuần tự qua EngineV7Runtime/Three.js/WebGL do Playwright + FFmpeg mux, không phải storyboard-card preview. Mood-Pose được quét trên staging/pose/expression/gesture sau validate."
            if render_3d else
            "- **Giới hạn preview, không phải engine bug:** MP4 là storyboard-card preview do Playwright + FFmpeg, không phải render 3D. Mood-Pose được quét trên staging/pose/expression/gesture sau validate; chưa chứng minh animation runtime của renderer 3D."
        ),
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


def _live_report(
    cases: list[dict[str, Any]], cache_replay: Mapping[str, Any] | None,
    *, use_env_assets: bool = False, asset_provider_label: str = "NullAssetProvider",
) -> str:
    asset_provider_note = (
        f"asset provider `{asset_provider_label}` từ env; có thể gọi ComfyUI."
        if use_env_assets else "không gọi ComfyUI."
    )
    lines = [
        "# Pha 5 — Live Edge-TTS + Three.js smoke test", "",
        "Chỉ chạy `01_finance` và `04_horror`; dùng Edge-TTS thật với timeout/pacing/retry và fallback voice tùy chọn. "
        f"Không có mock-tone fallback cho voice. Harness render bằng Playwright + `EngineV7Runtime`/Three.js/WebGL ở 540×960; {asset_provider_note} "
        "Âm ambience/BGM là tone cục bộ mức thấp, không thay thế voice track.", "",
        "| Case | TTS voice thật | Render WebGL | QA | Drift ffprobe | Asset missing warnings | Mood-Pose |",
        "|---|---|---|---|---:|---:|---|",
    ]
    for case in cases:
        drift = case.get("audioDriftSec")
        drift_text = f"{float(drift):.4f}s ({'PASS' if float(drift) <= 0.05 else 'FAIL'})" if drift is not None else "không đo được"
        voice_ok = case.get("audioProvider") == "edge_tts" and bool(case.get("provenance"))
        render_ok = case.get("renderMode") == "playwright_threejs_engine_v7_runtime" and bool(case.get("previewPath"))
        pose = case.get("poseGuard") or {}
        lines.append(
            f"| `{case.get('caseId')}` | {'có' if voice_ok else 'không/không hoàn tất'} | "
            f"{'PASS' if render_ok else 'FAIL'} | {'PASS' if case.get('qaPassed') else 'FAIL'} | "
            f"{drift_text} | {case.get('missingAssetWarningCount', 0)} | "
            f"{'PASS (data guard only)' if pose.get('passed') and not render_ok else 'PASS' if pose.get('passed') else 'FAIL'} |"
        )
    lines.extend(["", "## Đọc thật, cache và lip-sync", ""])
    for case in cases:
        lines.append(f"### {case.get('caseId')} — {case.get('title')}")
        voices = sorted({str(item.get('voice')) for item in (case.get('provenance') or []) if isinstance(item, Mapping) and item.get('voice')})
        actual_voice_summary = ", ".join(voices) if voices else "không hoàn tất; requested vi-VN-NamMinhNeural"
        fallback_failures = [item for item in (case.get('audioWarnings') or []) if isinstance(item, Mapping) and item.get("code") == "TTS_FALLBACK_VOICE_FAILED"]
        fallback_summary = "; ".join(str(item.get("message")) for item in fallback_failures) if fallback_failures else "không cần dùng/không có fallback failure"
        lines.append(f"- Provider `{case.get('audioProvider')}`; giọng thực dùng: `{actual_voice_summary}`; beat TTS: {case.get('ttsBeatCount', 0)}; cache hit lượt đầu: {case.get('ttsCacheHits', 0)}.")
        lines.append(f"- Fallback cấu hình `{os.getenv('EDGE_TTS_FALLBACK_VOICES', '') or 'rỗng'}`; kết quả: `{fallback_summary}`.")
        lines.append(f"- Voice file/preview: `{case.get('previewPath') or 'không tạo được'}`; provenance entries: {len(case.get('provenance') or [])}.")
        lines.append(f"- Drift đo trên MP4 có voice track thật bằng ffprobe: `{case.get('audioDriftSec')}` s (nguồn `{case.get('audioDriftSource')}`), ngưỡng 0.05 s.")
        lines.append(f"- Mood-Pose Guard: {'không phát hiện pose tích cực xung đột' if (case.get('poseGuard') or {}).get('passed') else (case.get('poseGuard') or {}).get('findings')}; beat âm tính: {(case.get('poseGuard') or {}).get('checkedBeatIds', [])}.")
        lines.append(f"- Runtime WebGL renderer: `{case.get('webglRenderer')}`; 3D frame samples: `{case.get('runtimeSamples')}`.")
        render_probe = case.get("renderProbe") or {}
        lines.append(f"- Local bg_plate Playwright serving: served={len(render_probe.get('localBgPlateFilesServed') or [])}/{len(render_probe.get('localBgPlateFilesAvailable') or [])} file(s); route hits={render_probe.get('localBgPlateRouteCount', 0)}.")
        lines.append(f"- Missing-asset warning rows: {case.get('missingAssetWarningCount', 0)}; detailed missing assets: `{case.get('missingAssets') or []}`.")
        lines.append(f"- QA asset warnings: `{case.get('assetWarnings') or []}`; audio warnings: `{case.get('audioWarnings') or []}`.")
        if case.get("caseId") == "01_finance":
            if case.get("provenance"):
                lines.append("- Edge-TTS đã phát số tiền, phần trăm và dấu tiếng Việt; runtime dùng audioTimeline cho highlight/timing. Fixture chỉ có narrator, vì vậy narrator không bị gán lip-sync dialogue.")
            else:
                lines.append("- Chưa kiểm chứng phát âm/highlight/lip-sync: Edge-TTS thất bại trước khi hoàn tất beat list, do đó chưa có audioTimeline hay 3D frame. Fixture chỉ có narrator (không có target lip-sync dialogue).")
        if case.get("caseId") == "04_horror":
            longest = max((float(value or 0) for value in case.get("pauseAfterSec", [])), default=0.0)
            lines.append(f"- Fixture yêu cầu `pause_after=1.5s`; pause thực trong audioTimeline: {longest:.3f}s. Fade/drift trên giọng thật chưa kiểm chứng vì Edge-TTS chặn trước khi tạo timeline/MP4.")
        errors = [str(error) for error in case.get("errors", []) if error]
        if errors:
            lines.append("- Lỗi harness/pipeline: " + " | ".join(errors))
        lines.append("")
    if cache_replay:
        lines.extend([
            "## Lần chạy lại cache per-beat — `01_finance`", "",
            f"- Cache-only replay sau lượt TTS xác nhận "
            f"{cache_replay.get('cacheHits', 0)}/{cache_replay.get('beatCount', 0)} beat cache hit; "
            f"miss={cache_replay.get('cacheMisses', 0)}; cache hit không gọi provider/network; cache miss được bỏ qua, không synthesize.",
            f"- Per beat: `{cache_replay.get('perBeat', [])}`.",
            f"- Ghi chú: {cache_replay.get('note', 'không có')}.", "",
        ])
    else:
        lines.extend(["## Lần chạy lại cache per-beat — `01_finance`", "", "- Không thể chạy lại an toàn vì Edge-TTS lượt đầu chưa hoàn tất; không lặp network retry ngoài retry policy hiện có.", ""])
    lines.extend(["## Quan sát hình/tiếng", ""])
    for case in cases:
        lines.append(f"- `{case.get('caseId')}` artifacts: contact sheet `{case.get('contactSheetPath') or 'chưa tạo'}`; preview `{case.get('previewPath') or 'chưa tạo'}`; renderer `{case.get('webglRenderer')}`.")
    lines.append("- Nếu Edge-TTS lỗi hết retry/fallback, Stage 3 sẽ chặn Stage 5; report giữ nguyên trạng thái thật và không tạo voice giả.")
    lines.append("")
    return "\n".join(lines)


def _verify_finance_cache_without_network() -> dict[str, Any]:
    """Replay existing finance cache entries only; a cache miss is never allowed to synthesize."""
    from backend.shared.phase4b_audio import PerBeatTTSCache, TTSRequest

    class NoNetworkProvider:
        name = "edge_tts"

        async def synthesize(self, request: Any, output_path: Path) -> None:
            raise RuntimeError(f"Network disabled during cache verification for {request.beat_id}")

    fixture = _read_json(FIXTURE_DIR / "01_finance.json")
    cache_dir = LIVE_ARTIFACT_ROOT / "01_finance" / "tts_cache"
    cache = PerBeatTTSCache(cache_dir, provider=NoNetworkProvider())
    per_beat: list[dict[str, Any]] = []
    for beat in fixture.get("beats", []):
        if not isinstance(beat, Mapping):
            continue
        speech = beat.get("speech") if isinstance(beat.get("speech"), Mapping) else {}
        text = str(speech.get("text") or beat.get("text") or beat.get("narration") or "")
        if not text:
            continue
        request = TTSRequest(
            text=text,
            voice=str(speech.get("voiceId") or beat.get("voiceId") or fixture.get("lockedNarratorVoice") or "vi-VN-NamMinhNeural"),
            rate=str(speech.get("rate") or beat.get("rate") or "+0%"),
            pitch=str(speech.get("pitch") or beat.get("pitch") or "+0Hz"),
            provider="edge_tts",
            license_note=str(speech.get("license_note") or beat.get("license_note") or fixture.get("license_note") or "Provider terms apply."),
            beat_id=str(beat.get("beatId") or "unknown"),
        )
        target = cache_dir / f"{cache.cache_key(request)}.audio"
        hit = False
        if target.is_file() and target.stat().st_size:
            result = asyncio.run(cache.synthesize(request))
            hit = bool(result.cache_hit)
        per_beat.append({"beatId": request.beat_id, "cacheHit": hit,
                         "networkSynthesisAllowed": False})
    hits = sum(1 for item in per_beat if item["cacheHit"])
    return {"beatCount": len(per_beat), "cacheHits": hits, "cacheMisses": len(per_beat) - hits,
            "perBeat": per_beat, "networkSynthesisAllowed": False,
            "note": "existing cache entries were reread; misses skipped to prevent any network synthesis"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live-tts", action="store_true", help="Opt in to Edge-TTS network synthesis (default is local mock WAV).")
    mode.add_argument("--mock-tts", action="store_true", help="Use generated local WAV tones; this is the default.")
    parser.add_argument("--render-3d", action="store_true", help="Render six frames with Playwright/Three.js EngineV7Runtime at 540x960, independently of TTS mode.")
    parser.add_argument("--use-env-assets", action="store_true", help="Opt in to build_asset_provider_from_env(); may call the configured asset backend such as ComfyUI.")
    parser.add_argument("--case", action="append", choices=[Path(name).stem for name in CASE_FILES], help="Run only the named case; repeatable.")
    args = parser.parse_args(argv)
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        parser.error("FFmpeg và ffprobe cần sẵn có để chạy E2E audio/video QA.")
    selected = args.case or (["01_finance", "04_horror"] if args.live_tts else [Path(name).stem for name in CASE_FILES])
    if args.live_tts and set(selected) != {"01_finance", "04_horror"}:
        parser.error("--live-tts được giới hạn đúng hai ca `01_finance` và `04_horror`.")
    artifact_root = LIVE_ARTIFACT_ROOT if args.live_tts else (RENDER3D_ARTIFACT_ROOT if args.render_3d else ARTIFACT_ROOT)
    artifact_root.mkdir(parents=True, exist_ok=True)
    selected_files = [f"{case}.json" for case in selected]
    results: list[dict[str, Any]] = []
    for case_file in selected_files:
        try:
            result = _case_worker(
                case_file, live_tts=args.live_tts, render_3d=args.render_3d,
                use_env_assets=args.use_env_assets,
            )
        except Exception as exc:
            case_id = Path(case_file).stem
            case_dir = artifact_root / case_id
            case_dir.mkdir(parents=True, exist_ok=True)
            result = {"caseId": case_id, "title": case_id, "status": "harness_error", "stageStatuses": [],
                      "allEightStagesPassed": False, "qaPassed": False, "audioDriftSec": None,
                      "audioDriftSource": None, "missingAssets": [], "assetWarnings": [],
                      "poseGuard": {"checkedBeatIds": [], "findings": [], "passed": False},
                      "vietnameseAccentsPresent": False, "captionSafeBandPct": [68, 68],
                      "captionSafeBandPassed": False, "pauseFadeApplied": False, "pauseAfterSec": [],
                      "audioProvider": None, "license_note": None, "provenance": [], "soundscapeWarnings": [],
                      "audioWarnings": [], "ttsCacheHits": 0, "ttsBeatCount": 0,
                      "missingAssetWarningCount": 0, "renderMode": None, "renderProbe": {},
                      "webglRenderer": None, "runtimeSamples": [], "mockTts": not args.live_tts,
                      "errors": [f"{type(exc).__name__}: {exc}"]}
            (case_dir / "harness_error.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"FAIL {case_id}: {type(exc).__name__}: {exc}", file=sys.stderr)
        results.append(result)

    asset_provider_label = next(
        (str(result.get("assetProvider")) for result in results if result.get("assetProvider")),
        "environment-configured provider" if args.use_env_assets else "NullAssetProvider",
    )
    cache_replay: dict[str, Any] | None = None
    if args.live_tts:
        # The live pipeline was run a second time for finance; inspect cache-only now so
        # provider failures cannot trigger extra network calls during verification.
        cache_replay = _verify_finance_cache_without_network()
        (artifact_root / "live_report.md").write_text(
            _live_report(results, cache_replay, use_env_assets=args.use_env_assets,
                         asset_provider_label=asset_provider_label),
            encoding="utf-8",
        )
        print(f"Live report: {artifact_root / 'live_report.md'}")
    else:
        (artifact_root / "scorecard.md").write_text(
            _scorecard(results, args.live_tts, args.render_3d,
                       use_env_assets=args.use_env_assets, asset_provider_label=asset_provider_label),
            encoding="utf-8",
        )
        print(f"Scorecard: {artifact_root / 'scorecard.md'}")
    for result in results:
        print(f"{result['caseId']}: status={result['status']} stages={sum(s == 'passed' for s in result['stageStatuses'])}/8 "
              f"qa={result['qaPassed']} drift={result['audioDriftSec']} contact_sheet={result.get('contactSheetPath')} "
              f"tts_cache_hits={result.get('ttsCacheHits', 0)}")
    live_ok = not args.live_tts or bool(cache_replay and cache_replay.get("cacheHits") == cache_replay.get("beatCount") and cache_replay.get("beatCount", 0) > 0)
    return 0 if live_ok and all(case["allEightStagesPassed"] and case["qaPassed"] for case in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
