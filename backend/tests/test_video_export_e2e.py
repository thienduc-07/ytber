"""
End-to-End Export, Preview, Download & Visual Isolation Verification Suite
(`backend/tests/test_video_export_e2e.py`).

Tests BOTH:
  1. Engine V7 3D Async MP4 Export (`/api/v1/director/v7/render-mp4/start` -> poll `/status/{job_id}`)
  2. Engine V6 2D Legacy Async MP4 Export (`/api/v1/director/v2/render-mp4/start` -> poll `/status/{job_id}`)
And verifies:
  - Output MP4 is stored strictly OUTSIDE source repo (immune to `uvicorn --reload`).
  - `ffprobe` confirms valid H.264 (`yuv420p`) video stream + AAC audio stream + size > 10KB.
  - `GET preview_url` returns HTTP 200 (`Content-Type: video/mp4`, inline, no `attachment`),
    and `Range: bytes=0-4095` returns HTTP 206 Partial Content!
  - `GET download_url` returns HTTP 200 (`Content-Type: video/mp4`, `Content-Disposition: attachment`).
  - V7 zone prop isolation (no concrete buildings / no floating clouds leaking onto `zone_beach`)
    + articulated pose synonym normalization (`cover_ears`, `shield_head`, `point_up`, `panic_fall`, `deep_breath`).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict

from fastapi.testclient import TestClient

from backend.main import app
from backend.shared.video_export_jobs import EXPORT_ROOT_DIR, EXPORT_V6_DIR, EXPORT_V7_DIR


def _ffprobe_streams(mp4_path: Path) -> Dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    assert ffprobe, "ffprobe is required for MP4 stream verification"
    res = subprocess.run(
        [
            ffprobe,
            "-v", "quiet",
            "-print_format", "json",
            "-show_streams",
            "-show_format",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res.returncode == 0, f"ffprobe failed on {mp4_path}: {res.stderr}"
    return json.loads(res.stdout)


def _poll_until_done(client: TestClient, status_url: str, timeout_sec: float = 120.0) -> Dict[str, Any]:
    t0 = time.monotonic()
    last_job: Dict[str, Any] = {}
    while time.monotonic() - t0 < timeout_sec:
        r = client.get(status_url)
        assert r.status_code == 200, f"Status poll failed {r.status_code}: {r.text}"
        last_job = r.json()
        if last_job.get("status") in ("completed", "failed"):
            return last_job
        time.sleep(0.6)
    raise AssertionError(f"Export job timed out after {timeout_sec}s: {last_job}")


def _verify_preview_and_download_http(client: TestClient, preview_url: str, download_url: str) -> None:
    # 1. Preview URL -> HTTP 200, Content-Type: video/mp4, inline (NOT attachment!)
    r_prev = client.get(preview_url)
    assert r_prev.status_code == 200, f"Preview GET failed ({r_prev.status_code}): {r_prev.text}"
    assert "video/mp4" in (r_prev.headers.get("content-type") or "").lower()
    disp_prev = (r_prev.headers.get("content-disposition") or "").lower()
    assert "attachment" not in disp_prev, f"Preview URL MUST NOT force attachment: {disp_prev}"
    assert len(r_prev.content) > 10240

    # 2. HTTP Range Request on Preview URL -> HTTP 206 Partial Content (Chrome/Safari scrubbing!)
    r_range = client.get(preview_url, headers={"Range": "bytes=0-4095"})
    assert r_range.status_code == 206, f"Expected 206 Partial Content on Range preview, got {r_range.status_code}"
    assert len(r_range.content) == 4096
    assert "bytes 0-4095/" in (r_range.headers.get("content-range") or "").lower()

    # 3. Download URL -> HTTP 200, Content-Type: video/mp4, Content-Disposition: attachment
    r_dl = client.get(download_url)
    assert r_dl.status_code == 200, f"Download GET failed ({r_dl.status_code}): {r_dl.text}"
    assert "video/mp4" in (r_dl.headers.get("content-type") or "").lower()
    disp_dl = (r_dl.headers.get("content-disposition") or "").lower()
    assert "attachment" in disp_dl, f"Download URL MUST set Content-Disposition: attachment, got {disp_dl!r}"
    assert len(r_dl.content) > 10240


def _assert_ffprobe_browser_standard(mp4_path: Path) -> None:
    project_root = Path(__file__).resolve().parents[2]
    assert not mp4_path.resolve().is_relative_to(project_root), (
        f"Exported MP4 MUST be stored outside source tree to avoid uvicorn --reload: {mp4_path}"
    )
    assert mp4_path.is_file() and mp4_path.stat().st_size > 10240

    probe = _ffprobe_streams(mp4_path)
    streams = probe.get("streams") or []
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]

    assert len(video_streams) >= 1, f"Missing video stream in {mp4_path}"
    assert len(audio_streams) >= 1, f"Missing audio stream in {mp4_path}"
    assert video_streams[0].get("codec_name") == "h264", f"Expected h264, got {video_streams[0].get('codec_name')}"
    assert video_streams[0].get("pix_fmt") == "yuv420p", f"Expected yuv420p, got {video_streams[0].get('pix_fmt')}"
    assert audio_streams[0].get("codec_name") == "aac", f"Expected aac, got {audio_streams[0].get('codec_name')}"
    dur = float((probe.get("format") or {}).get("duration") or 0.0)
    assert dur >= 0.8, f"Expected valid duration >= 0.8s, got {dur}"


def test_v7_3d_async_mp4_export_ffprobe_preview_and_download():
    """Real V7 3D Async Export -> poll -> ffprobe (h264/yuv420p + aac) -> HTTP 200/206 preview & attachment download."""
    with TestClient(app) as client:
        # Build a clean 2-beat Oxygen V7 storyboard via the real import endpoint
        sample_json = {
            "schemaVersion": "UniversalShortsV1",
            "meta": {"title": "Test V7 Export", "aspectRatio": "9:16", "fps": 15},
            "cast": [{"id": "minh", "name": "Minh", "gender": "male", "palette": ["#38BDF8", "#0F172A", "#FACC15"]}],
            "world": {
                "zones": [
                    {
                        "id": "zone_beach",
                        "name": "Bãi biển nắng vàng",
                        "description": "Bãi biển cát vàng sóng biển xanh",
                        "keyProps": ["Ô che nắng bãi biển", "Cây dừa"],
                    }
                ]
            },
            "beats": [
                {
                    "id": "b01",
                    "zoneId": "zone_beach",
                    "durationSec": 1.2,
                    "voiceover": {"mode": "narrator", "text": "Bãi biển nắng vàng trong lành."},
                    "visual": {"characters": [{"id": "minh", "position": "center", "pose": "idle_confident", "expression": "smug"}]},
                    "explainerOverlay": {"enabled": False},
                },
                {
                    "id": "b02",
                    "zoneId": "zone_beach",
                    "durationSec": 1.2,
                    "voiceover": {"mode": "narrator", "text": "Áp suất giảm mạnh khiến màng nhĩ đau nhói!"},
                    "visual": {"characters": [{"id": "minh", "position": "center", "pose": "cover_ears", "expression": "pain"}]},
                    "explainerOverlay": {"enabled": True, "type": "stat_counter", "headline": "-21% ÁP SUẤT", "subtext": "Đau tai tức thì"},
                    "vfx": ["pressure_wave"],
                },
            ],
        }
        val_r = client.post(
            "/api/v1/director/v7/validate",
            json={"raw_json_text": json.dumps(sample_json, ensure_ascii=False), "enableAiAutoAdapt": False},
        )
        assert val_r.status_code == 200, val_r.text
        sb = val_r.json()["storyboard"]

        t0 = time.monotonic()
        start_r = client.post(
            "/api/v1/director/v7/render-mp4/start",
            json={
                "storyboard": sb,
                "width": 360,
                "height": 640,
                "fps": 15,
                "skipAudioSynthesis": True,
            },
        )
        start_elapsed = time.monotonic() - t0
        assert start_r.status_code == 200, start_r.text
        assert start_elapsed < 3.0, f"/render-mp4/start should return immediately, took {start_elapsed:.2f}s"
        start_data = start_r.json()
        job_id = start_data["job_id"]
        assert job_id.startswith("v7_")

        final_job = _poll_until_done(client, f"/api/v1/director/v7/render-mp4/status/{job_id}")
        assert final_job["status"] == "completed", f"V7 export failed: {final_job.get('error')} | {final_job}"
        assert final_job["progress"] == 100
        assert final_job["fileSizeBytes"] > 10240

        mp4_path = EXPORT_V7_DIR / final_job["filename"]
        _assert_ffprobe_browser_standard(mp4_path)
        _verify_preview_and_download_http(client, final_job["preview_url"], final_job["download_url"])


def test_v6_2d_legacy_async_mp4_export_ffprobe_preview_and_download():
    """Real V6 2D Legacy Async Export -> poll -> ffprobe (h264/yuv420p + aac) -> HTTP 200/206 preview & attachment download."""
    with TestClient(app) as client:
        sample_2d_json = {
            "schemaVersion": "UniversalShortsV1",
            "meta": {"title": "Test V6 Legacy Export", "aspectRatio": "9:16", "fps": 15},
            "cast": [{"id": "minh", "name": "Minh", "gender": "male"}],
            "world": {
                "zones": [
                    {
                        "id": "zone_beach",
                        "name": "Bãi biển nắng vàng",
                        "description": "Bãi biển cát vàng",
                        "keyProps": ["Ô che nắng bãi biển"],
                    }
                ]
            },
            "beats": [
                {
                    "id": "b01",
                    "zoneId": "zone_beach",
                    "durationSec": 1.2,
                    "voiceover": {"mode": "narrator", "text": "Bãi biển nắng vàng bình yên."},
                    "visual": {"characters": [{"id": "minh", "position": "center", "pose": "idle_confident", "expression": "smug"}]},
                    "explainerOverlay": {"enabled": False},
                },
                {
                    "id": "b02",
                    "zoneId": "zone_beach",
                    "durationSec": 1.2,
                    "voiceover": {"mode": "narrator", "text": "Bầu trời bỗng tối sầm lại!"},
                    "visual": {"characters": [{"id": "minh", "position": "center", "pose": "point_up", "expression": "shocked"}]},
                    "explainerOverlay": {"enabled": True, "type": "stat_counter", "headline": "-21% ÁP SUẤT", "subtext": "Áp suất sụt giảm"},
                },
            ],
        }
        imp_r = client.post(
            "/api/v1/director/v2/import-json",
            json={"raw_json_text": json.dumps(sample_2d_json, ensure_ascii=False), "auto_director": True, "enable_explainer": True},
        )
        assert imp_r.status_code == 200, imp_r.text
        sb_v6 = imp_r.json()["storyboard"]

        t0 = time.monotonic()
        start_r = client.post(
            "/api/v1/director/v2/render-mp4/start",
            json={
                "storyboard": sb_v6,
                "width": 360,
                "height": 640,
                "fps": 15,
                "skipAudioSynthesis": True,
            },
        )
        start_elapsed = time.monotonic() - t0
        assert start_r.status_code == 200, start_r.text
        assert start_elapsed < 3.0, f"V6 /render-mp4/start should return immediately, took {start_elapsed:.2f}s"
        job_id = start_r.json()["job_id"]
        assert job_id.startswith("v6_")

        final_job = _poll_until_done(client, f"/api/v1/director/v2/render-mp4/status/{job_id}")
        assert final_job["status"] == "completed", f"V6 export failed: {final_job.get('error')} | {final_job}"
        assert final_job["progress"] == 100
        assert final_job["fileSizeBytes"] > 10240

        mp4_path = EXPORT_V6_DIR / final_job["filename"]
        _assert_ffprobe_browser_standard(mp4_path)
        _verify_preview_and_download_http(client, final_job["preview_url"], final_job["download_url"])


def test_v7_zone_prop_isolation_and_pose_synonym_normalization():
    """
    Verifies both small V7 visual fixes:
      1. `zone_beach` NEVER receives floating clouds from `"Mặt nước đại dương"` nor cracked concrete buildings
         leaked from a city beat (even with case/alias `zoneId` mismatch!).
      2. Synonym poses (`covering_ears`, `shielding_head`, `pointing_up`, `falling_panic`, `breathing_relief`)
         ALL normalize cleanly into canonical articulated poses (`cover_ears`, `shield_head`, `point_up`,
         `panic_fall`, `deep_breath`).
    """
    client = TestClient(app)
    payload = {
        "schemaVersion": "UniversalShortsV1",
        "meta": {"title": "Zone Isolation & Pose Synonyms"},
        "cast": [{"id": "minh", "name": "Minh", "gender": "male"}],
        "world": {
            "zones": [
                {
                    "id": "zone_beach",
                    "name": "Bãi biển nắng vàng",
                    "description": "Bãi biển cát vàng nhiệt đới",
                    "keyProps": ["Ô che nắng bãi biển", "Mặt nước đại dương", "Cây dừa", "Tòa nhà bê tông"],
                },
                {
                    "id": "zone_city",
                    "name": "Thành phố bê tông",
                    "description": "Phố nhựa và tòa nhà cao tầng",
                    "keyProps": ["Tòa nhà bê tông nứt vỡ"],
                },
            ]
        },
        "beats": [
            {
                "id": "b1",
                "zoneId": "zone_beach",
                "durationSec": 2.0,
                "voiceover": {"mode": "narrator", "text": "Bãi biển đẹp tuyệt vời."},
                "visual": {"characters": [{"id": "minh", "position": "center", "pose": "covering_ears", "expression": "pain"}]},
            },
            {
                "id": "b2",
                "zoneId": "zone_beach",
                "durationSec": 2.0,
                "voiceover": {"mode": "narrator", "text": "Tia UV chói chang."},
                "visual": {"characters": [{"id": "minh", "position": "center", "pose": "shielding_head", "expression": "pain"}]},
            },
            {
                "id": "b3",
                "zoneId": "zone_beach",
                "durationSec": 2.0,
                "voiceover": {"mode": "narrator", "text": "Nhìn lên bầu trời tối đen."},
                "visual": {"characters": [{"id": "minh", "position": "center", "pose": "pointing_up", "expression": "shocked"}]},
            },
            {
                "id": "b4",
                "zoneId": "ZONE_CITY",  # Different casing — MUST resolve to `zone_city`, NOT leak into `zone_beach`!
                "durationSec": 2.0,
                "voiceover": {"mode": "narrator", "text": "Tòa nhà sụp đổ!"},
                "visual": {
                    "focusObject": "Tòa nhà bê tông nứt vỡ",
                    "characters": [{"id": "minh", "position": "center", "pose": "falling_panic", "expression": "panic"}],
                },
            },
            {
                "id": "b5",
                "zoneId": "zone_beach",
                "durationSec": 2.0,
                "voiceover": {"mode": "narrator", "text": "Thở phào nhẹ nhõm."},
                "visual": {"characters": [{"id": "minh", "position": "center", "pose": "breathing_relief", "expression": "relieved"}]},
            },
        ],
    }

    r = client.post(
        "/api/v1/director/v7/validate",
        json={"raw_json_text": json.dumps(payload, ensure_ascii=False), "enableAiAutoAdapt": False},
    )
    assert r.status_code == 200, r.text
    sb = r.json()["storyboard"]

    zones = {z["id"]: z for z in sb["world"]["zones"]}
    beach_labels = [str(o.get("label") or "").lower() for o in zones["zone_beach"]["objects3D"]]
    assert not any("bê tông" in l or "tòa nhà" in l for l in beach_labels), f"Building leaked into beach: {beach_labels}"
    assert not any("đại dương" in l or "mây" in l for l in beach_labels), f"Floating cloud/ocean cutout leaked into beach: {beach_labels}"

    beats = {b["beatId"]: b for b in sb["beats"]}
    assert beats["b4"]["zoneId"] == "zone_city", f"ZONE_CITY fell back to wrong zone: {beats['b4']['zoneId']}"
    assert beats["b1"]["staging"][0]["pose"] == "cover_ears"
    assert beats["b2"]["staging"][0]["pose"] == "shield_head"
    assert beats["b3"]["staging"][0]["pose"] == "point_up"
    assert beats["b4"]["staging"][0]["pose"] == "panic_fall"
    assert beats["b5"]["staging"][0]["pose"] == "deep_breath"
