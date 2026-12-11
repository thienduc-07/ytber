#!/usr/bin/env python3
"""
Engine V2 ("Rick Clips Standard") Live Web UI End-to-End Verification (Test A & Test B)

Boots the REAL FastAPI backend + REAL Vite frontend, opens `/studio-25d` in headless Chrome:
  - Test A (Preset 0 — Truyện Ma Dân Gian Việt Nam: Nhà Gỗ, Bàn Thờ, Đèn Dầu, Bà Lão + Đối thoại):
      Clicks `[data-testid="preset-btn-0"]` -> `[data-testid="btn-generate-storyboard"]`
      (Two-Stage Outline -> Batched Beats -> Semantic Validator -> SSE Neural Edge-TTS + 30fps RMS)
      -> clicks `[data-testid="btn-render-mp4"]` -> saves `artifacts/engine_v2_proof/testA_horror_v2.mp4`
      + extracts key stills + contact sheet + ffprobe + EBU R128!
  - Test B (Preset 1 — Giải Thích Rick Clips: Sóng Ma Giao Thông — Thành Phố, Lái Xe, Bảng Đếm Số, 20+ Beats):
      Clicks `[data-testid="preset-btn-1"]` -> `[data-testid="btn-generate-storyboard"]`
      -> clicks `[data-testid="btn-render-mp4"]` -> saves `artifacts/engine_v2_proof/testB_traffic_v2.mp4`
      + extracts key stills (highway, seated driver Z-depth occlusion, flip counter, balcony, dialogue)
      + contact sheet + ffprobe + EBU R128!
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "artifacts" / "engine_v2_proof"
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_http(url: str, timeout: float = 30.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as r:
                if r.status < 500:
                    return
        except Exception:
            pass
        time.sleep(0.3)
    raise TimeoutError(f"Timed out waiting for {url}")


async def _cdp_call(ws, msg_id: int, method: str, params: dict | None = None) -> dict:
    payload = {"id": msg_id, "method": method, "params": params or {}}
    await ws.send(json.dumps(payload))
    while True:
        raw = await ws.recv()
        data = json.loads(raw)
        if data.get("id") == msg_id:
            if "error" in data:
                raise RuntimeError(f"CDP {method} error: {data['error']}")
            return data.get("result", {})


def _probe_and_loudness(mp4_path: Path) -> tuple[dict, dict]:
    ffp = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(mp4_path),
        ],
        text=True,
    )
    ffprobe_data = json.loads(ffp)

    # EBU R128 integrated loudness & true peak
    r128_proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(mp4_path),
            "-af",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    stderr = r128_proc.stderr
    m_i = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", stderr)
    m_tp = re.findall(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", stderr)
    loudness = {
        "integrated_lufs": float(m_i[-1]) if m_i else None,
        "true_peak_dbtp": float(m_tp[-1]) if m_tp else None,
    }
    return ffprobe_data, loudness


def _extract_still(mp4_path: Path, timestamp_sec: float, out_png: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{max(0.05, timestamp_sec):.3f}",
            "-i",
            str(mp4_path),
            "-frames:v",
            "1",
            str(out_png),
        ],
        check=True,
    )


def _make_contact_sheet(mp4_path: Path, total_duration: float, out_png: Path, cols: int = 5, rows: int = 3) -> None:
    n_frames = cols * rows
    fps_val = max(0.05, n_frames / max(1.0, total_duration))
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(mp4_path),
            "-vf",
            f"fps={fps_val:.4f},scale=360:640,tile={cols}x{rows}",
            "-frames:v",
            "1",
            str(out_png),
        ],
        check=True,
    )


async def _run_preset_scenario(
    ws,
    mid_start: int,
    preset_index: int,
    tag: str,
    out_mp4: Path,
) -> tuple[int, dict]:
    mid = mid_start
    print(f"\n=== [{tag}] Clicking Preset #{preset_index} & Generate Storyboard V2 ===")

    await _cdp_call(
        ws,
        mid,
        "Runtime.evaluate",
        {
            "expression": f"""
            (() => {{
              window.__E2E_V2_STORYBOARD__ = null;
              window.__LAST_WEB_EXPORTED_MP4__ = null;
              const pBtn = document.querySelector('[data-testid="preset-btn-{preset_index}"]');
              if (!pBtn) throw new Error('Preset button {preset_index} not found');
              pBtn.click();
              return true;
            }})()
            """,
            "returnByValue": True,
        },
    )
    mid += 1
    await asyncio.sleep(0.35)

    await _cdp_call(
        ws,
        mid,
        "Runtime.evaluate",
        {
            "expression": """
            (() => {
              const gBtn = document.querySelector('[data-testid="btn-generate-storyboard"]');
              if (!gBtn) throw new Error('Generate button not found');
              gBtn.click();
              return true;
            })()
            """,
            "returnByValue": True,
        },
    )
    mid += 1

    # Wait for Two-Stage Outline -> Batched Beats -> SSE Audio RMS -> WebGL Thumbnails!
    t0 = time.time()
    last_log = 0.0
    state = {}
    while time.time() - t0 < 300:
        res = await _cdp_call(
            ws,
            mid,
            "Runtime.evaluate",
            {
                "expression": """
                (() => {
                  const gBtn = document.querySelector('[data-testid="btn-generate-storyboard"]');
                  const rBtn = document.querySelector('[data-testid="btn-render-mp4"]');
                  const sb = window.__E2E_V2_STORYBOARD__;
                  const imgs = document.querySelectorAll('img[alt]').length;
                  const statusP = document.querySelector('p.font-mono')?.innerText || '';
                  const done = Boolean(sb && rBtn && gBtn && !gBtn.disabled && imgs >= Math.min(8, sb.beats?.length || 1));
                  return {
                    done,
                    hasSb: Boolean(sb),
                    beats: sb?.beats?.length || 0,
                    zones: sb?.world?.zones?.length || 0,
                    imgs,
                    statusP
                  };
                })()
                """,
                "returnByValue": True,
            },
        )
        mid += 1
        state = res.get("result", {}).get("value") or {}
        if time.time() - last_log >= 8.0:
            last_log = time.time()
            print(
                f"  [{tag}] waiting ({time.time() - t0:.0f}s): "
                f"beats={state.get('beats')} zones={state.get('zones')} imgs={state.get('imgs')} "
                f"status={str(state.get('statusP', ''))[:100]}"
            )
        if str(state.get("statusP", "")).startswith("Lỗi"):
            raise RuntimeError(f"[{tag}] UI reported error: {state.get('statusP')}")
        if state.get("done"):
            break
        await asyncio.sleep(0.8)
    else:
        raise RuntimeError(f"[{tag}] Timed out waiting for Two-Stage V2 generation: {state}")

    # Capture live Web UI screenshot showing Cast, Multi-Zone Map, SSE Done, and 20+ Beat Grid
    shot_res = await _cdp_call(
        ws,
        mid,
        "Page.captureScreenshot",
        {"format": "png", "captureBeyondViewport": False},
    )
    mid += 1
    (OUT_DIR / f"web_ui_{tag}.png").write_bytes(base64.b64decode(shot_res["data"]))

    # Pull full StoryboardV2 JSON
    sb_res = await _cdp_call(
        ws,
        mid,
        "Runtime.evaluate",
        {"expression": "window.__E2E_V2_STORYBOARD__", "returnByValue": True},
    )
    mid += 1
    sb = sb_res.get("result", {}).get("value") or {}
    (OUT_DIR / f"{tag}_storyboard.json").write_text(
        json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    beats = sb.get("beats", [])
    zones = sb.get("world", {}).get("zones", [])
    cast = sb.get("cast", [])

    # Audit hard invariants!
    narrator_beats = [b for b in beats if b.get("speech", {}).get("mode") == "narrator"]
    dialogue_beats = [b for b in beats if b.get("speech", {}).get("mode") == "dialogue"]
    narrator_lip_violations = [
        b.get("beatId")
        for b in narrator_beats
        if b.get("speech", {}).get("lipSyncTargetId") is not None
        or any(v > 0.0 for v in (b.get("speech", {}).get("rmsEnvelope") or []))
    ]
    print(
        f"  [{tag}] Storyboard V2 OK: {len(beats)} beats · {sb.get('totalDurationSec', 0):.2f}s · "
        f"{len(zones)} zones ({[z.get('theme') for z in zones]}) · "
        f"cast={[c.get('name') + ':' + c.get('outfitStyle') for c in cast]} · "
        f"narrator={len(narrator_beats)} / dialogue={len(dialogue_beats)} · "
        f"lipViolations={len(narrator_lip_violations)} · TTS={sb.get('ttsEngineUsed')}"
    )

    # Click real Render MP4 (1080x1920) button!
    print(f"  [{tag}] Clicking `[data-testid=\"btn-render-mp4\"]`...")
    await _cdp_call(
        ws,
        mid,
        "Runtime.evaluate",
        {
            "expression": """
            (() => {
              window.__LAST_WEB_EXPORTED_MP4__ = null;
              document.querySelector('[data-testid="btn-render-mp4"]').click();
              return true;
            })()
            """,
            "returnByValue": True,
        },
    )
    mid += 1

    t_exp = time.time()
    last_log = 0.0
    exp_meta = None
    while time.time() - t_exp < 240:
        res = await _cdp_call(
            ws,
            mid,
            "Runtime.evaluate",
            {
                "expression": """
                (() => {
                  const done = window.__LAST_WEB_EXPORTED_MP4__;
                  const banner = document.querySelector('[data-testid="export-result-banner"]')?.innerText || '';
                  if (done) {
                    return {
                      done: true,
                      fileSizeBytes: done.fileSizeBytes,
                      totalFrames: done.totalFrames,
                      durationSec: done.durationSec,
                      codecUsed: done.codecUsed,
                      renderSeconds: done.renderSeconds,
                      peakMemoryMb: done.peakMemoryMb,
                      totalBeats: done.totalBeats,
                      zonesCount: done.zonesCount,
                      banner
                    };
                  }
                  const btn = document.querySelector('[data-testid="btn-render-mp4"]');
                  const prog = document.querySelector('.bg-\\[\\#131020\\] .text-\\[\\#ffd08a\\]')?.innerText || '';
                  return { done: false, disabled: Boolean(btn?.disabled), banner, prog };
                })()
                """,
                "returnByValue": True,
            },
        )
        mid += 1
        val = res.get("result", {}).get("value") or {}
        if val.get("done"):
            exp_meta = val
            break
        if val.get("banner", "").startswith("Lỗi"):
            raise RuntimeError(f"[{tag}] Export error in UI: {val['banner']}")
        if time.time() - last_log >= 8.0:
            last_log = time.time()
            print(f"  [{tag}] exporting MP4 ({time.time()-t_exp:.0f}s): {val.get('prog','')}")
        await asyncio.sleep(0.8)
    else:
        raise RuntimeError(f"[{tag}] Timed out waiting for WebCodecs MP4 export")

    print(
        f"  [{tag}] Exported MP4: {exp_meta['fileSizeBytes']/1024/1024:.2f} MB · "
        f"{exp_meta['totalFrames']} frames · {exp_meta['durationSec']:.2f}s · "
        f"{exp_meta['totalBeats']} beats / {exp_meta['zonesCount']} zones · "
        f"render={exp_meta['renderSeconds']}s · Peak RAM={exp_meta['peakMemoryMb']} MB"
    )

    # Read exported MP4 blob out of Chrome in 1MB chunks cleanly
    chunk_meta = await _cdp_call(
        ws,
        mid,
        "Runtime.evaluate",
        {
            "expression": """
            (async () => {
              const ab = await window.__LAST_WEB_EXPORTED_MP4__.blob.arrayBuffer();
              window.__EXPORT_BYTES__ = new Uint8Array(ab);
              return window.__EXPORT_BYTES__.length;
            })()
            """,
            "awaitPromise": True,
            "returnByValue": True,
        },
    )
    mid += 1
    total_len = int(chunk_meta["result"]["value"])
    raw_chunks = bytearray()
    chunk_size = 768 * 1024
    for offset in range(0, total_len, chunk_size):
        end = min(total_len, offset + chunk_size)
        ch_res = await _cdp_call(
            ws,
            mid,
            "Runtime.evaluate",
            {
                "expression": f"""
                (() => {{
                  const sub = window.__EXPORT_BYTES__.subarray({offset}, {end});
                  let bin = '';
                  for (let i = 0; i < sub.length; i += 0x8000) {{
                    bin += String.fromCharCode.apply(null, sub.subarray(i, i + 0x8000));
                  }}
                  return btoa(bin);
                }})()
                """,
                "returnByValue": True,
            },
        )
        mid += 1
        raw_chunks.extend(base64.b64decode(ch_res["result"]["value"]))

    out_mp4.write_bytes(bytes(raw_chunks))
    await _cdp_call(
        ws,
        mid,
        "Runtime.evaluate",
        {"expression": "window.__EXPORT_BYTES__ = null; true;", "returnByValue": True},
    )
    mid += 1

    # ffprobe + EBU R128 + Contact Sheet
    ffprobe_data, loudness = _probe_and_loudness(out_mp4)
    (OUT_DIR / f"{tag}_ffprobe.json").write_text(json.dumps(ffprobe_data, indent=2), encoding="utf-8")

    dur = float(sb.get("totalDurationSec") or exp_meta.get("durationSec") or 30.0)
    _make_contact_sheet(out_mp4, dur, OUT_DIR / f"{tag}_contact_sheet.png", cols=5, rows=3)

    # Extract targeted key stills from actual beats!
    stills_saved: list[str] = []
    # Pick 6 representative beats spanning zones, dialogue, narrator, prop animations!
    picked: list[tuple[str, dict]] = []
    if beats:
        picked.append(("beat_01_intro", beats[0]))
        # Find first beat with prop animation
        prop_b = next((b for b in beats if b.get("propAnimations")), None)
        if prop_b:
            picked.append((f"prop_{prop_b['propAnimations'][0]['type']}", prop_b))
        # Find first beat with attachedTo (e.g., seated inside car or behind altar/balcony)
        att_b = next(
            (b for b in beats if any(s.get("attachedTo") for s in b.get("staging", []))),
            None,
        )
        if att_b:
            picked.append(("attached_occlusion", att_b))
        # Find first narrator beat with character visible
        nar_char = next(
            (b for b in narrator_beats if b.get("staging")),
            None,
        )
        if nar_char:
            picked.append(("narrator_mouth_closed", nar_char))
        # Find first dialogue beat with peak RMS
        dlg_b = dialogue_beats[0] if dialogue_beats else None
        if dlg_b:
            picked.append(("dialogue_mouth_open", dlg_b))
        # Find distinct late zone beat
        late_b = beats[min(len(beats) - 1, max(1, int(len(beats) * 0.72)))]
        picked.append(("late_zone_beat", late_b))

    for label, b in picked:
        t_start = float(b.get("startSec", 0.0))
        t_end = float(b.get("endSec", t_start + 2.0))
        t_sample = t_start + (t_end - t_start) * 0.55
        if label == "dialogue_mouth_open":
            env = b.get("speech", {}).get("rmsEnvelope") or []
            if env:
                peak_idx = max(range(len(env)), key=lambda idx: env[idx])
                t_sample = min(t_end - 0.06, t_start + peak_idx / 30.0)
        png_path = OUT_DIR / f"{tag}_{label}.png"
        _extract_still(out_mp4, t_sample, png_path)
        stills_saved.append(png_path.name)

    return mid, {
        "tag": tag,
        "beats_count": len(beats),
        "zones_count": len(zones),
        "zone_themes": [z.get("theme") for z in zones],
        "cast": [{"name": c.get("name"), "outfit": c.get("outfitStyle"), "voice": c.get("voiceId")} for c in cast],
        "narrator_beats": len(narrator_beats),
        "dialogue_beats": len(dialogue_beats),
        "narrator_lip_sync_violations": narrator_lip_violations,
        "tts_engine_used": sb.get("ttsEngineUsed"),
        "locked_narrator_voice": sb.get("lockedNarratorVoice"),
        "total_duration_sec": dur,
        "export_meta": exp_meta,
        "loudness": loudness,
        "stills": stills_saved,
    }


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    be_port = _free_port()
    fe_port = _free_port()
    cdp_port = _free_port()
    user_data_dir = tempfile.mkdtemp(prefix="ytber_v2_e2e_")

    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT)

    print(f"[Boot] Starting FastAPI backend on :{be_port} & Vite frontend on :{fe_port}...")
    be_proc = subprocess.Popen(
        [
            str(REPO_ROOT / "backend" / ".venv" / "bin" / "uvicorn"),
            "backend.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(be_port),
        ],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    fe_env = os.environ.copy()
    fe_env["VITE_BACKEND_URL"] = f"http://127.0.0.1:{be_port}"
    fe_proc = subprocess.Popen(
        ["npm", "run", "dev", "--", "--host", "127.0.0.1", "--port", str(fe_port), "--strictPort"],
        cwd=str(REPO_ROOT / "frontend"),
        env=fe_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    chrome_proc = None

    try:
        _wait_http(f"http://127.0.0.1:{be_port}/docs", timeout=35.0)
        _wait_http(f"http://127.0.0.1:{fe_port}/studio-25d", timeout=35.0)
        print("[Boot] Backend & Frontend ready! Launching Chrome...")

        chrome_proc = subprocess.Popen(
            [
                CHROME_BIN,
                "--headless=new",
                f"--remote-debugging-port={cdp_port}",
                f"--user-data-dir={user_data_dir}",
                "--window-size=1480,1080",
                "--use-gl=angle",
                "--use-angle=metal",
                "--enable-webgl",
                "--ignore-gpu-blocklist",
                "--autoplay-policy=no-user-gesture-required",
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_http(f"http://127.0.0.1:{cdp_port}/json/list", timeout=20.0)
        tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list").read().decode())
        ws_url = tabs[0]["webSocketDebuggerUrl"]

        async with websockets.connect(ws_url, max_size=64 * 1024 * 1024) as ws:
            mid = 1
            await _cdp_call(ws, mid, "Page.enable")
            mid += 1
            await _cdp_call(ws, mid, "Runtime.enable")
            mid += 1
            await _cdp_call(ws, mid, "Page.navigate", {"url": f"http://127.0.0.1:{fe_port}/studio-25d"})
            mid += 1
            await asyncio.sleep(2.5)

            mid, res_a = await _run_preset_scenario(
                ws, mid, preset_index=0, tag="testA_horror", out_mp4=OUT_DIR / "testA_horror_v2.mp4"
            )
            mid, res_b = await _run_preset_scenario(
                ws, mid, preset_index=1, tag="testB_traffic", out_mp4=OUT_DIR / "testB_traffic_v2.mp4"
            )
            mid, res_c = await _run_preset_scenario(
                ws, mid, preset_index=2, tag="testC_er_diorama", out_mp4=OUT_DIR / "testC_er_diorama_v2.mp4"
            )

            summary = {"testA_horror": res_a, "testB_traffic": res_b, "testC_er_diorama": res_c}
            (OUT_DIR / "e2e_summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print("\n=== ALL ENGINE V2 CHẶNG 3 LIVE E2E SCENARIOS (A, B, C) COMPLETE ===")
            print(json.dumps(summary, ensure_ascii=False, indent=2))
    finally:
        for p in (chrome_proc, fe_proc, be_proc):
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except Exception:
                    p.kill()


if __name__ == "__main__":
    asyncio.run(main())
