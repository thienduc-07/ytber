import asyncio
import json
import time

from backend.core import asset_scene_compiler as compiler
from backend.core.universal_adapter import adapt_to_v7
from backend.main import app


def test_svg_guardrail_rejects_text_and_sparse_geometry():
    assert not compiler._is_quality_svg('<svg viewBox="0 0 256 256"><text x="1">Ô</text></svg>')
    assert not compiler._is_quality_svg('<svg viewBox="0 0 256 256"><circle cx="10" cy="10" r="2"/></svg>')
    assert not compiler._is_quality_svg('<svg viewBox="0 0 256 256"><path d="M 1 1 L 2 2"/></svg>')

    detailed = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<path d="M20 120 C30 30 220 30 236 120 L210 140 L185 120 L155 142 L128 120 L95 145 L65 120 Z" fill="#38bdf8"/>'
        '<circle cx="90" cy="110" r="12" fill="#facc15"/>'
        '<rect x="40" y="160" width="170" height="18" rx="8" fill="#1e293b"/>'
        '</svg>'
    )
    assert compiler._is_quality_svg(detailed)


def test_visual_cache_is_per_asset_type_description_and_palette(tmp_path, monkeypatch):
    monkeypatch.setattr(compiler, "VISUAL_CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(compiler, "LEGACY_VISUAL_CACHE_DIR", tmp_path / "legacy")
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<path d="M20 120 C30 30 220 30 236 120 L210 140 L185 120 L155 142 L128 120 L95 145 L65 120 Z" fill="#38bdf8"/>'
        '<circle cx="90" cy="110" r="12" fill="#facc15"/>'
        '<rect x="40" y="160" width="170" height="18" rx="8" fill="#1e293b"/>'
        '</svg>'
    )
    palette = {"wall": "#112233", "floor": "#445566", "accent": "#778899"}
    compiler._write_svg_cache("prop", "a detailed car", palette, svg)

    loaded = compiler.load_cached_visual_svgs("story", ["a detailed car"], palette, "prop")
    assert loaded["a detailed car"] == svg
    assert not compiler.load_cached_visual_svgs("story", ["a detailed car"], {"accent": "#ff0000"}, "prop")
    assert not compiler.load_cached_visual_svgs("story", ["a detailed car"], palette, "zone_bg")


def test_gemini_svg_quality_retry_then_persistent_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(compiler, "VISUAL_CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(compiler, "LEGACY_VISUAL_CACHE_DIR", tmp_path / "legacy")
    prompts = []
    invalid_svg = '<svg viewBox="0 0 256 256"><text x="10">A</text></svg>'
    valid_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<path d="M20 120 C30 30 220 30 236 120 L210 140 L185 120 L155 142 L128 120 L95 145 L65 120 Z" fill="#38bdf8"/>'
        '<circle cx="90" cy="110" r="12" fill="#facc15"/>'
        '<rect x="40" y="160" width="170" height="18" rx="8" fill="#1e293b"/>'
        '</svg>'
    )

    class FakeResponse:
        def __init__(self, svg):
            self._svg = svg

        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": json.dumps({"Chiếc xe cổ trên cầu": self._svg})}]}}]}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, _url, json=None, headers=None):
            prompts.append(json["contents"][0]["parts"][0]["text"])
            assert headers == {"x-goog-api-key": "test-key"}
            return FakeResponse(invalid_svg if len(prompts) == 1 else valid_svg)

    monkeypatch.setattr(compiler.httpx, "AsyncClient", lambda **_kwargs: FakeClient())
    palette = {"accent": "#f59e0b"}
    result = asyncio.run(compiler.compile_visual_svgs_with_gemini_cached(
        topic="Oxygen short",
        prop_names=["Chiếc xe cổ trên cầu"],
        gemini_api_key="test-key",
        palette=palette,
    ))

    assert result["chiếc xe cổ trên cầu"] == valid_svg
    assert len(prompts) == 2
    assert "RETRY" in prompts[1]

    cached = asyncio.run(compiler.compile_visual_svgs_with_gemini_cached(
        topic="Different story title",
        prop_names=["Chiếc xe cổ trên cầu"],
        gemini_api_key="test-key",
        palette=palette,
    ))
    assert cached == result
    assert len(prompts) == 2


def test_unified_import_builds_isolated_tv_and_polaroid_cutaways():
    payload = {
        "schemaVersion": "UniversalShortsV1",
        "meta": {"title": "Cảnh thử cutaway", "aspectRatio": "9:16", "fps": 30},
        "cast": [{"id": "minh", "name": "Minh", "gender": "male", "appearance": "Tóc đen ngắn, áo xanh"}],
        "world": {"zones": [{
            "id": "z_city", "name": "Cầu vượt thành phố", "description": "Đường cầu vượt hiện đại giữa các tòa nhà",
            "palette": ["#93C5FD", "#334155", "#F97316"], "keyProps": ["Ô tô đỏ trên cầu vượt"],
        }]},
        "beats": [
            {
                "id": "b07", "zoneId": "z_city", "durationSec": 2.4,
                "voiceover": {"mode": "narrator", "text": "Chiếc ô tô chết máy giữa cầu vượt giờ cao điểm!"},
                "visual": {"focusObject": "Ô tô chết máy trên cầu vượt", "cutawayVisual": {
                    "theme": "tv_news", "visual": "Ô tô chết máy trên cầu vượt", "tickerText": "Ô TÔ CHẾT MÁY TRÊN CẦU VƯỢT",
                }},
            },
            {
                "id": "b10", "zoneId": "z_city", "durationSec": 2.4,
                "voiceover": {"mode": "narrator", "text": "Hai thanh kim loại tự hàn lạnh trong chân không!"},
                "visual": {"cutaway_visual": {
                    "theme": "polaroid_flash", "visual": "Hai thanh kim loại tự hàn lạnh", "captionText": "HÀN LẠNH KIM LOẠI",
                }},
            },
        ],
    }
    sb, _warnings, _variety, _report = adapt_to_v7(payload, auto_director=True, enable_explainer=True)
    zone = sb["world"]["zones"][0]
    specs = {m["id"]: m for m in zone["modifiers"]}
    beats = {b["beatId"]: b for b in sb["beats"]}

    tv = beats["b07"]["modifierOverrides"][0]
    assert tv["displayMode"] == "tv_news"
    assert tv["tickerText"] == "Ô TÔ CHẾT MÁY TRÊN CẦU VƯỢT"
    assert tv["screenSvg"].startswith("<svg")
    assert "<text" not in tv["screenSvg"].lower()
    assert tv["id"] in beats["b07"]["activeModifiers"]
    assert specs[tv["id"]]["mode"] == "visual_feed"
    assert beats["b07"]["camera"]["shotType"] == "diegetic_screen_push"

    polaroid = beats["b10"]["modifierOverrides"][0]
    assert polaroid["displayMode"] == "polaroid"
    assert polaroid["captionText"] == "HÀN LẠNH KIM LOẠI"
    assert polaroid["screenSvg"].startswith("<svg")
    assert polaroid["id"] in beats["b10"]["activeModifiers"]


def test_v6_cinematic_fields_are_lifted_into_master_v7_contract():
    payload = {
        "version": "2.0",
        "title": "V6 FX bridge",
        "world": {"zones": [{"id": "z_lab", "name": "Phòng thí nghiệm", "description": "Không gian khoa học"}]},
        "cast": [{"id": "minh", "name": "Minh", "gender": "male"}],
        "beats": [{
            "beatId": "b01",
            "zoneId": "z_lab",
            "durationSec": 2.2,
            "speech": {"mode": "narrator", "text": "Mẫu vật phát sáng trong bóng tối."},
            "camera": {"shotStyle": "spotlight_dramatic", "entryTransition": "match_cut"},
            "moodVfx": {"effects": ["pressure_wave"], "microShakeSec": 0.22, "vignette": 0.2},
            "explainerOverlays": [{"type": "definition_card", "headline": "MẪU VẬT", "subtext": "Phát sáng trong bóng tối"}],
            "highlightWords": ["phát sáng"],
            "transitionType": "iris_wipe",
        }],
    }

    sb, _warnings, _variety, _report = adapt_to_v7(payload, auto_director=False, enable_explainer=True)
    beat = sb["beats"][0]
    assert beat["entryTransition"] == "match_cut"
    assert beat["transitionType"] == "iris_wipe"
    assert {"pressure_wave", "spotlight_dramatic"} <= set(beat["vfx"]["effects"])
    assert beat["vfx"]["microShakeSec"] == 0.22
    assert beat["highlightWords"] == ["phát sáng"]
    assert beat["explainerOverlays"][0]["headline"] == "MẪU VẬT"


def test_v6_render_aliases_forward_to_the_master_export_handler(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.routers import director_v7 as master

    forwarded = []

    async def fake_import(*, raw_payload, **_kwargs):
        return {"storyboard": {"version": "7.0", "engine": "v7_3d_hybrid", "storyId": "alias", "beats": []}}

    async def fake_export(req):
        forwarded.append(req)
        return {"job_id": f"v7_alias_{len(forwarded)}", "status": "queued"}

    monkeypatch.setattr(master, "_run_universal_v7_import", fake_import)
    monkeypatch.setattr(master, "api_v7_render_mp4_start", fake_export)

    payload = {"storyboard": {"version": "2.0", "beats": [{"speech": "legacy"}]}, "width": 360, "height": 640, "fps": 15}
    with TestClient(app) as client:
        for path in ("/api/v1/director/v2/render-mp4/start", "/api/v6/render-mp4/start"):
            response = client.post(path, json=payload)
            assert response.status_code == 200, response.text
            assert response.json()["status"] == "queued"

    assert len(forwarded) == 2
    assert all(req.storyboard["engine"] == "v7_3d_hybrid" for req in forwarded)
    assert all(req.width == 360 and req.height == 640 and req.fps == 15 for req in forwarded)


def test_v7_async_export_can_be_cancelled_before_audio_render():
    from fastapi.testclient import TestClient

    payload = {
        "schemaVersion": "UniversalShortsV1",
        "meta": {"title": "Hủy export nhanh", "aspectRatio": "9:16", "fps": 15},
        "cast": [{"id": "minh", "name": "Minh", "gender": "male"}],
        "world": {"zones": [{"id": "z_beach", "name": "Bãi biển", "description": "Bãi biển cát vàng"}]},
        "beats": [{
            "id": f"b{i:02d}", "zoneId": "z_beach", "durationSec": 2.2,
            "voiceover": {"mode": "narrator", "text": f"Câu lời đọc nguyên bản số {i}."},
            "visual": {"characters": [{"id": "minh", "position": "center", "pose": "idle_confident"}]},
            "explainerOverlay": {"enabled": False},
        } for i in range(1, 9)],
    }
    sb, _warnings, _variety, _report = adapt_to_v7(payload, auto_director=True, enable_explainer=True)

    with TestClient(app) as client:
        started = client.post("/api/v1/director/v7/render-mp4/start", json={
            "storyboard": sb, "width": 360, "height": 640, "fps": 15, "skipAudioSynthesis": False,
        })
        assert started.status_code == 200, started.text
        job_id = started.json()["job_id"]
        cancelled = client.post(f"/api/v1/director/v7/render-mp4/cancel/{job_id}")
        assert cancelled.status_code == 200, cancelled.text

        deadline = time.monotonic() + 8
        job = cancelled.json()
        while time.monotonic() < deadline:
            status = client.get(f"/api/v1/director/v7/render-mp4/status/{job_id}")
            assert status.status_code == 200, status.text
            job = status.json()
            if job.get("status") in ("cancelled", "failed", "completed"):
                break
            time.sleep(0.05)
        assert job.get("status") == "cancelled", job


def test_async_universal_import_reports_measured_progress(monkeypatch):
    from fastapi.testclient import TestClient
    import backend.routers.director_v7 as director_v7

    async def fake_import(*, progress_callback=None, **_kwargs):
        if progress_callback:
            progress_callback(38, "Đã chuẩn hóa được một phần...")
            await asyncio.sleep(0.04)
            progress_callback(82, "Đang kiểm định storyboard...")
            await asyncio.sleep(0.04)
        return {
            "storyboard": {"title": "Import progress test", "beats": []},
            "warnings": [],
            "shotVariety": {},
            "normalization": {"normalized": True},
        }

    monkeypatch.setattr(director_v7, "_run_universal_v7_import", fake_import)

    with TestClient(app) as client:
        started = client.post("/api/v1/director/v7/validate/start", json={"raw_json_text": "{}"})
        assert started.status_code == 200, started.text
        job_id = started.json()["job_id"]

        deadline = time.monotonic() + 3
        job = None
        seen_progress = set()
        while time.monotonic() < deadline:
            response = client.get(f"/api/v1/director/v7/validate/status/{job_id}")
            assert response.status_code == 200, response.text
            job = response.json()
            seen_progress.add(job["progress"])
            if job["status"] == "completed":
                break
            time.sleep(0.01)

        assert job is not None and job["status"] == "completed", job
        assert job["progress"] == 100
        assert 38 in seen_progress, seen_progress
        assert 82 in seen_progress, seen_progress
        assert job["result"]["storyboard"]["title"] == "Import progress test"
