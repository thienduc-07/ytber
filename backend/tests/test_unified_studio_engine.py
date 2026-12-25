import asyncio
import json
import time

import pytest

from backend.core import asset_scene_compiler as compiler
from backend.core.universal_adapter import adapt_to_v7, detect_and_build_explainer_overlays
from backend.main import app


def test_universal_overlay_autodirector_never_invents_genre_stamps_or_definitions():
    beat = {"speech": {"mode": "narrator", "text": "Tiếng bước chân vang lên trong hành lang tối."}}
    overlays = detect_and_build_explainer_overlays(
        beat,
        beat_index=0,
        total_beats=8,
        mood_preset="horror_ambient",
        story_title="",
        story_genre="mystery",
    )
    assert overlays == []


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

    async def fake_export(req, request):
        forwarded.append((req, request))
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
    assert all(req.storyboard["engine"] == "v7_3d_hybrid" for req, _request in forwarded)
    assert all(req.width == 360 and req.height == 640 and req.fps == 15 for req, _request in forwarded)
    assert all(str(request.base_url).startswith("http://testserver") for _req, request in forwarded)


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
        initial = client.get(f"/api/v1/director/v7/render-mp4/status/{job_id}")
        assert initial.status_code == 200, initial.text
        initial_job = initial.json()
        assert initial_job.get("totalFrames") and initial_job["totalFrames"] > 0, initial_job
        assert initial_job.get("phase") in {"queued", "preparing_audio"}, initial_job
        assert initial_job.get("heartbeatAt") and initial_job.get("updatedAt"), initial_job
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


# ---------------------------------------------------------------------------
# Audit A2: Gemini HTTP diagnostics, prop background gate/backup, backdropLayers lock
# ---------------------------------------------------------------------------


def _detailed_prop_svg(extra: str = "") -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        f'{extra}'
        '<path d="M20 120 C30 30 220 30 236 120 L210 140 L185 120 L155 142 L128 120 L95 145 L65 120 Z" fill="#38bdf8"/>'
        '<circle cx="90" cy="110" r="12" fill="#facc15"/>'
        '<rect x="40" y="160" width="170" height="18" rx="8" fill="#1e293b"/>'
        '</svg>'
    )


def test_audit_a2_prop_gate_rejects_opaque_background_and_quarantines_cache(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    backup_dir = tmp_path / "bad_prop_cache"
    monkeypatch.setattr(compiler, "VISUAL_CACHE_DIR", cache_dir)
    monkeypatch.setattr(compiler, "LEGACY_VISUAL_CACHE_DIR", tmp_path / "legacy")
    monkeypatch.setattr(compiler, "BAD_PROP_CACHE_BACKUP_DIR", backup_dir)

    bad_solid = _detailed_prop_svg('<rect width="256" height="256" fill="#090d16"/>')
    bad_short = _detailed_prop_svg('<rect width="256" height="256" fill="#090d16"/>')
    assert not compiler._is_quality_svg(bad_solid, "prop")
    assert not compiler._is_quality_svg(bad_short, "prop")
    # A full-canvas opaque fill of ANY color is invalid on a transparent prop.
    assert not compiler._is_quality_svg(_detailed_prop_svg('<rect x="0" y="0" width="256" height="256" fill="#ffffff"/>'), "prop")
    # clipPath full-canvas rects are non-rendered and must NOT be falsely rejected.
    clipped = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
        '<defs><clipPath id="clip"><rect width="256" height="256"/></clipPath></defs>'
        '<g clip-path="url(#clip)">'
        '<path d="M20 120 C30 30 220 30 236 120 L210 140 L185 120 L155 142 L128 120 L95 145 L65 120 Z" fill="#38bdf8"/>'
        '<circle cx="90" cy="110" r="12" fill="#facc15"/>'
        '<rect x="40" y="160" width="170" height="18" rx="8" fill="#1e293b"/>'
        '</g></svg>'
    )
    assert compiler._is_quality_svg(clipped, "prop")
    # zone_bg plates ARE allowed to have full canvas backgrounds.
    zone_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 640">'
        '<rect width="360" height="640" fill="#38bdf8"/>'
        + "".join(
            f'<path d="M{i} {40+i} L{i+8} {48+i} C{i+10} 30 {i+50} 50 {i+60} {90+i} Q{i+40} {100+i} {i+20} {120+i} Z" fill="#112233"/>'
            f'<polygon points="{i},200 {i+15},180 {i+30},200" fill="#334455"/>'
            for i in range(14)
        )
        + "".join(f'<circle cx="{i*20+10}" cy="{300+i*5}" r="6" fill="#facc15"/>' for i in range(15))
        + '</svg>'
    )
    assert compiler._is_quality_svg(zone_svg, "zone_bg")

    # `_write_svg_cache` refuses to persist a prop with an opaque background.
    palette = {"accent": "#f59e0b"}
    with pytest.raises(ValueError):
        compiler._write_svg_cache("prop", "bad prop", palette, bad_solid)
    assert not list(cache_dir.glob("*.json"))

    # Existing bad prop cache file gets quarantined on read to /tmp backup dir.
    path = compiler._asset_cache_path("prop", "legacy bad prop", palette)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"kind": "prop", "description": "legacy bad prop", "svg": bad_solid}), encoding="utf-8")
    loaded = compiler.load_cached_visual_svgs("story", ["legacy bad prop"], palette, "prop")
    assert loaded == {}
    assert not path.exists()
    assert (backup_dir / path.name).is_file()
    assert "#090d16" in (backup_dir / path.name).read_text(encoding="utf-8")


def test_audit_a2_gemini_compiler_logs_real_http_status_and_surfaces_diagnostics(tmp_path, monkeypatch, caplog):
    import httpx

    monkeypatch.setattr(compiler, "VISUAL_CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(compiler, "LEGACY_VISUAL_CACHE_DIR", tmp_path / "legacy")
    req = httpx.Request("POST", compiler.GEMINI_GENERATE_CONTENT_URL)
    resp = httpx.Response(429, request=req, text='{"error":{"message":"Resource exhausted quota"}}')
    err = httpx.HTTPStatusError("429 Too Many Requests", request=req, response=resp)

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *_args, **_kwargs):
            raise err

    monkeypatch.setattr(compiler.httpx, "AsyncClient", lambda **_kwargs: FakeClient())
    diagnostics = []
    with caplog.at_level("WARNING"):
        out = asyncio.run(compiler.compile_visual_svgs_with_gemini_cached(
            topic="Bẫy trả góp",
            prop_names=["Máy đo lãi suất"],
            gemini_api_key="test-key",
            palette={"accent": "#f59e0b"},
            diagnostics=diagnostics,
        ))
    assert out == {}
    assert diagnostics and diagnostics[0]["httpStatus"] == 429
    assert diagnostics[0]["assetKind"] == "prop"
    assert "HTTP 429" in caplog.text
    assert "Resource exhausted quota" in caplog.text


def test_audit_a2_backdrop_layers_preserved_by_compiler_and_gemini_upgrade(monkeypatch, caplog):
    import backend.v7_normalizer as v7n

    pal = {"wall": "#1e3a5f", "floor": "#2563eb", "accent": "#facc15"}
    explicit_layers = [{
        "id": "authored_backplate",
        "depth": "far_bg",
        "z": -15.0,
        "svgMarkup": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 640"><rect width="360" height="640" fill="#1e3a5f"/></svg>',
    }]
    zone = {
        "id": "zone_vault",
        "name": "Phòng phân tích",
        "topology": {"type": "enclosed_box"},
        "palette": pal,
        "objects3D": [
            {"id": "existing_obj", "label": "Két sắt", "position": [0, 0, 0], "parts": [{"id": "p1", "shape": "box", "position": [0, 0, 0], "scale": [1, 1, 1]}]}
        ],
        "backdropLayers": explicit_layers,
    }
    compiled_zone, _ = v7n._compile_procedural_3d_zone(zone, 0, [], "Bẫy trả góp")
    assert [b["id"] for b in compiled_zone["backdropLayers"]] == ["authored_backplate"]

    base_sb = {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "title": "Bẫy trả góp",
        "world": {"zones": [compiled_zone]},
        "beats": [{
            "beatId": "beat_01",
            "zoneId": "zone_vault",
            "durationSec": 2.0,
            "speech": {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": "Lời thoại gốc phải giữ nguyên."},
        }],
    }
    monkeypatch.setattr(v7n, "_resolve_gemini_api_key", lambda: "test-key")

    class FakeResp:
        status_code = 403
        text = '{"error":{"message":"API key not valid"}}'

    class FakeClient403:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *_args, **_kwargs):
            return FakeResp()

    monkeypatch.setattr(v7n.httpx, "AsyncClient", lambda **_kwargs: FakeClient403())
    diag_403 = {}
    with caplog.at_level("WARNING"):
        res = asyncio.run(v7n.ai_upgrade_sparse_v7_with_gemini(base_sb, {}, diagnostics=diag_403))
    assert res is None
    assert "HTTP 403" in str(diag_403.get("error"))
    assert "HTTP 403" in caplog.text and "API key not valid" in caplog.text

    gemini_zone = {
        "id": "zone_vault",
        "objects3D": compiled_zone["objects3D"],
        "backdropLayers": [{
            "id": "gemini_new_backplate",
            "depth": "far_bg",
            "z": -16.0,
            "svgMarkup": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 640"><rect width="360" height="640" fill="#000000"/></svg>',
        }],
    }

    class FakeResp200:
        status_code = 200
        text = ""

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": json.dumps({"zones": [gemini_zone]})}]}}]}

    class FakeClient200:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *_args, **_kwargs):
            return FakeResp200()

    monkeypatch.setattr(v7n.httpx, "AsyncClient", lambda **_kwargs: FakeClient200())
    diag_ok = {}
    upgraded = asyncio.run(v7n.ai_upgrade_sparse_v7_with_gemini(base_sb, {}, diagnostics=diag_ok))
    assert isinstance(upgraded, dict) and diag_ok.get("used") is True
    out_zone = upgraded["world"]["zones"][0]
    assert [b["id"] for b in out_zone["backdropLayers"]] == ["authored_backplate"], "Gemini must NEVER overwrite authored backdropLayers"
    assert upgraded["beats"][0]["speech"]["text"] == "Lời thoại gốc phải giữ nguyên."
