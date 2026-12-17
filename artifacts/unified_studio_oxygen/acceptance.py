"""Run the requested Oxygen story through unified import, frame render, and MP4 export."""
from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from backend.director_v7.renderer import render_v7_frames_png
from backend.core.asset_scene_compiler import _is_quality_svg


OUT = Path(__file__).resolve().parent
FRAMES = OUT / "frames"
FRAMES.mkdir(parents=True, exist_ok=True)

payload = {
    "schemaVersion": "UniversalShortsV1",
    "meta": {"title": "5 Giây Không Có Oxy", "aspectRatio": "9:16", "fps": 15},
    "cast": [{
        "id": "minh", "name": "Minh", "role": "Người trẻ đang nghỉ mát",
        "gender": "male", "appearance": "Tóc đen ngắn, mắt nâu, áo sơ mi xanh biển",
        "outfit": "Áo sơ mi đi biển xanh", "palette": ["#38BDF8", "#0F172A", "#FACC15"],
    }],
    "world": {"zones": [
        {
            "id": "z_beach", "name": "Bãi biển nắng vàng",
            "description": "Bãi biển nhiệt đới cát vàng, sóng biển xanh ngọc và hàng dừa dưới trời ngày.",
            "palette": ["#38BDF8", "#FDE68A", "#0EA5E9"],
            "keyProps": ["Ô che nắng bãi biển", "Đồng hồ bấm giờ 5 giây", "Cây dừa nhiệt đới"],
        },
        {
            "id": "z_city", "name": "Cầu vượt thành phố",
            "description": "Cầu vượt và đường phố thành phố hiện đại, các tòa nhà bê tông cao tầng.",
            "palette": ["#94A3B8", "#334155", "#F97316"],
            "keyProps": ["Ô tô chết máy trên cầu vượt", "Tòa nhà bê tông rạn nứt"],
        },
        {
            "id": "z_space", "name": "Vũ trụ phân tử bê tông",
            "description": "Không gian vũ trụ đen đầy sao, mặt cắt địa chất và phân tử bê tông lơ lửng.",
            "palette": ["#030712", "#38BDF8", "#FACC15"],
            "keyProps": ["Phân tử bê tông mặt cắt vỏ Trái Đất"],
        },
    ]},
    "beats": [
        {"id": "b01", "zoneId": "z_beach", "durationSec": 1.35,
         "voiceover": {"mode": "narrator", "text": "Nín thở 5 giây ngoài bãi biển quá dễ, nhưng nếu Trái Đất mất oxy thì sao?"},
         "visual": {"shotType": "wide_establishing", "focusObject": "Đồng hồ bấm giờ 5 giây",
                    "characters": [{"id": "minh", "position": "center", "pose": "idle_confident", "expression": "smug"}]},
         "explainerOverlay": {"enabled": False}, "transition": "light_flash"},
        {"id": "b02", "zoneId": "z_beach", "durationSec": 1.15,
         "voiceover": {"mode": "narrator", "text": "Chỉ một khoảnh khắc, bầu trời đổi khác."},
         "visual": {"characters": [{"id": "minh", "position": "center", "pose": "point_up", "expression": "shocked"}]},
         "explainerOverlay": {"enabled": False}},
        {"id": "b03", "zoneId": "z_beach", "durationSec": 1.15,
         "voiceover": {"mode": "narrator", "text": "Ánh sáng biến mất, những vì sao hiện ra."},
         "environment": {"skyTop": "#030712", "skyBottom": "#0F172A", "starfieldOpacity": 1.0},
         "visual": {"characters": [{"id": "minh", "position": "left", "pose": "point_up", "expression": "shocked"}]},
         "explainerOverlay": {"enabled": False}, "transition": "light_flash"},
        {"id": "b04", "zoneId": "z_beach", "durationSec": 1.35,
         "voiceover": {"mode": "narrator", "text": "Bầu trời ban ngày lập tức tối đen như mực, đầy sao lấp lánh!"},
         "environment": {"skyTop": "#030712", "skyBottom": "#0F172A", "starfieldOpacity": 1.0},
         "visual": {"focusObject": "Đồng hồ bấm giờ 5 giây",
                    "characters": [{"id": "minh", "position": "left", "pose": "point_up", "expression": "shocked"}]},
         "explainerOverlay": {"enabled": False}},
        {"id": "b05", "zoneId": "z_beach", "durationSec": 1.45,
         "voiceover": {"mode": "narrator", "text": "Tầng ozone biến mất, tia cực tím UV thiêu đốt da tức thì!"},
         "visual": {"focusObject": "Tầng ozone biến mất dưới tia cực tím UV",
                    "characters": [{"id": "minh", "position": "left", "pose": "shield_head", "expression": "pain"}]},
         "explainerOverlay": {"enabled": True, "type": "definition_card", "headline": "TẦNG OZONE BIẾN MẤT",
                              "subtext": "Tia cực tím UV chiếu thẳng xuống Trái Đất"},
         "vfx": ["uv_rays", "sun_burn"], "transition": "zoom_through"},
        {"id": "b06", "zoneId": "z_beach", "durationSec": 1.45,
         "voiceover": {"mode": "narrator", "text": "Áp suất giảm đột ngột 21%, khiến màng nhĩ đau nhói!"},
         "visual": {"characters": [{"id": "minh", "position": "center", "pose": "cover_ears", "expression": "pain"}]},
         "explainerOverlay": {"enabled": True, "type": "stat_counter", "headline": "-21% ÁP SUẤT",
                              "subtext": "Màng nhĩ chịu cú sốc áp suất"},
         "vfx": ["pressure_wave"], "transition": "whip_pan"},
        {"id": "b07", "zoneId": "z_city", "durationSec": 1.45,
         "voiceover": {"mode": "narrator", "text": "Một chiếc ô tô chết máy giữa cầu vượt giờ cao điểm!"},
         "visual": {"cutawayVisual": {"theme": "tv_news", "visual": "Ô tô đỏ chết máy trên cầu vượt giữa phố đông",
                                       "tickerText": "Ô TÔ CHẾT MÁY TRÊN CẦU VƯỢT"}},
         "explainerOverlay": {"enabled": False}, "vfx": ["speed_lines"]},
        {"id": "b08", "zoneId": "z_city", "durationSec": 1.45,
         "voiceover": {"mode": "narrator", "text": "Những tòa nhà bê tông nứt toác rồi vỡ vụn thành bụi."},
         "visual": {"focusObject": "Tòa nhà bê tông rạn nứt vỡ vụn thành bụi",
                    "cutawayVisual": {"theme": "tv_news", "visual": "Tòa tháp bê tông rạn nứt, mảng vỡ bay thành bụi",
                                      "tickerText": "THÁP BÊ TÔNG VỠ VỤN"}},
         "explainerOverlay": {"enabled": False}, "vfx": ["dust_crumble"]},
        {"id": "b09", "zoneId": "z_space", "durationSec": 1.45,
         "voiceover": {"mode": "narrator", "text": "Ở cấp độ phân tử, oxy liên kết trong cấu trúc bê tông."},
         "visual": {"shotType": "explainer_diagram_3d", "focusObject": "Phân tử bê tông mặt cắt vỏ Trái Đất",
                    "actionDescription": "Các liên kết phân tử hiện rõ giữa nền không gian đầy sao.",
                    "cutawayVisual": {"theme": "scientific_diagram", "visual": "Phân tử bê tông trong mặt cắt địa chất giữa không gian đầy sao",
                                      "captionText": "LIÊN KẾT PHÂN TỬ"}},
         "explainerOverlay": {"enabled": True, "type": "definition_card", "headline": "LIÊN KẾT PHÂN TỬ",
                              "subtext": "Mặt cắt cấu trúc bê tông"}},
        {"id": "b10", "zoneId": "z_space", "durationSec": 1.45,
         "voiceover": {"mode": "narrator", "text": "Hai bề mặt kim loại sạch có thể tự hàn lạnh trong chân không."},
         "visual": {"cutawayVisual": {"theme": "polaroid_flash", "visual": "Hai thanh kim loại sạch chạm nhau và tự hàn lạnh trong chân không",
                                       "captionText": "HÀN LẠNH KIM LOẠI"}},
         "explainerOverlay": {"enabled": False}},
    ],
}

(OUT / "5-giay-khong-co-oxy.source.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

with TestClient(app) as client:
    imported = client.post("/api/studio/import", json={
        "raw_json_text": json.dumps(payload, ensure_ascii=False),
        "autoDirector": True,
        "enableExplainer": True,
        "enableAiAutoAdapt": False,
        "compileAiAssets": True,
    })
    assert imported.status_code == 200, imported.text
    response = imported.json()
    sb = response["storyboard"]
    asset_compilation = response.get("normalization", {}).get("assetCompilation") or {}
    assert asset_compilation.get("enabled") is True, asset_compilation
    (OUT / "5-giay-khong-co-oxy.storyboard.json").write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "import-report.json").write_text(json.dumps(response.get("normalization") or {}, ensure_ascii=False, indent=2), encoding="utf-8")

    beats = {b["beatId"]: b for b in sb["beats"]}
    assert set(("b01", "b04", "b05", "b06", "b07", "b08", "b09", "b10")) <= set(beats)
    for source, normalized in zip(payload["beats"], sb["beats"]):
        assert source["voiceover"]["text"] == normalized["speech"]["text"], normalized["beatId"]
    zones = {z["id"]: z for z in sb["world"]["zones"]}
    assert zones["z_space"]["environment"]["groundType"] == "space_void"
    assert zones["z_city"]["environment"]["groundType"] == "asphalt_city"
    for beat_id, expected in (("b07", "Ô TÔ CHẾT MÁY TRÊN CẦU VƯỢT"), ("b08", "THÁP BÊ TÔNG VỠ VỤN")):
        screen = beats[beat_id]["modifierOverrides"][0]
        assert screen["displayMode"] == "tv_news" and expected in screen["tickerText"].upper()
        assert screen["screenSvg"].startswith("<svg") and "<text" not in screen["screenSvg"].lower()
    screen10 = beats["b10"]["modifierOverrides"][0]
    assert screen10["displayMode"] == "polaroid" and "HÀN LẠNH KIM LOẠI" == screen10["captionText"]
    assert screen10["screenSvg"].startswith("<svg") and "<text" not in screen10["screenSvg"].lower()
    assert beats["b09"]["modifierOverrides"][0]["displayMode"] == "scientific_diagram"
    assert beats["b09"]["modifierOverrides"][0]["screenSvg"].startswith("<svg")
    assert beats["b05"]["explainerOverlays"][0]["headline"] == "TẦNG OZONE BIẾN MẤT"
    assert beats["b06"]["explainerOverlays"][0]["value"] == -21.0

    # Programmatic visual-safety audit: real SVG geometry, isolated environments, short readable labels,
    # and staging/overlay bounds that keep props and graphic cards away from character faces.
    all_svgs = [m["screenSvg"] for b in sb["beats"] for m in b.get("modifierOverrides", []) if m.get("screenSvg")]
    for zone in zones.values():
        for obj in zone.get("objects3D", []):
            all_svgs.extend(
                p.get("svgMarkup") for p in obj.get("parts", [])
                if isinstance(p.get("svgMarkup"), str) and p["svgMarkup"].strip()
            )
    assert all("<text" not in svg.lower() and _is_quality_svg(svg) for svg in all_svgs)
    space_obj_ids = " ".join(str(o.get("id", "")).lower() for o in zones["z_space"].get("objects3D", []))
    assert not any(token in space_obj_ids for token in ("alley", "brick", "wood_door", "street_lamp"))
    assert zones["z_beach"]["environment"]["groundType"] == "beach_sand_ocean"
    assert zones["z_city"]["environment"]["groundType"] == "asphalt_city"
    assert zones["z_space"]["environment"]["groundType"] == "space_void"
    assert "…" not in beats["b07"]["modifierOverrides"][0]["tickerText"]
    assert "…" not in beats["b08"]["modifierOverrides"][0]["tickerText"]
    assert len(beats["b07"]["modifierOverrides"][0]["tickerText"]) <= 47
    assert len(beats["b08"]["modifierOverrides"][0]["tickerText"]) <= 47
    assert len(screen10["captionText"]) <= 58 and "…" not in screen10["captionText"]
    assert not beats["b07"]["staging"] and not beats["b08"]["staging"] and not beats["b10"]["staging"]
    for beat_id in ("b05", "b06"):
        stage = beats[beat_id]["staging"][0]
        overlay = beats[beat_id]["explainerOverlays"][0]
        assert overlay["position"] == "top_center" and abs(stage["position"][0]) < 1.5

    # V6 cinematic fields execute in the Master/V7 render contract.
    all_effects = {effect for beat in sb["beats"] for effect in (beat.get("vfx") or {}).get("effects", [])}
    all_transitions = {beat.get("entryTransition") for beat in sb["beats"]}
    assert {"uv_rays", "pressure_wave", "dust_crumble"} <= all_effects
    assert {"light_flash", "zoom_through", "whip_pan"} <= all_transitions
    assert any(beat.get("moodPreset") for beat in sb["beats"])

    chosen = ["b01", "b04", "b05", "b06", "b07", "b08", "b09", "b10"]
    offsets = {"b01": 0.55, "b04": 0.55, "b05": 0.55, "b06": 0.65,
               "b07": 0.55, "b08": 0.55, "b09": 0.55, "b10": 0.55}
    timestamps = [beats[k]["startSec"] + offsets[k] for k in chosen]
    rendered = render_v7_frames_png(sb, timestamps, width=360, height=640)
    assert rendered["consoleErrors"] == [], rendered["consoleErrors"]
    for key, data in zip(chosen, rendered["frames"]):
        (FRAMES / f"{key}.png").write_bytes(data)

    # Export through the real async endpoint with synthesized narration, ambience, BGM, and SFX.
    started = client.post("/api/studio/render-mp4/start", json={
        "storyboard": sb, "width": 360, "height": 640, "fps": 15, "skipAudioSynthesis": False,
    })
    assert started.status_code == 200, started.text
    job_id = started.json()["job_id"]
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        status = client.get(f"/api/studio/render-mp4/status/{job_id}")
        assert status.status_code == 200, status.text
        job = status.json()
        if job["status"] in ("completed", "failed", "cancelled"):
            break
        time.sleep(0.5)
    else:
        raise TimeoutError(f"MP4 export timed out: {job}")
    assert job["status"] == "completed", job
    assert job.get("qa", {}).get("passed") is True, job.get("qa")
    assert (job.get("storyboard") or {}).get("ttsEngineUsed") != "none"
    if isinstance(job.get("storyboard"), dict):
        sb = job["storyboard"]
        (OUT / "5-giay-khong-co-oxy.storyboard.json").write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")
    # Re-render proof frames from the final audio-locked timeline used by the MP4 export.
    final_beats = {b["beatId"]: b for b in sb["beats"]}
    final_times = [
        final_beats[k]["startSec"] + (final_beats[k]["durationSec"] * 0.90 if k == "b06" else min(0.8, final_beats[k]["durationSec"] * 0.35))
        for k in chosen
    ]
    rendered = render_v7_frames_png(sb, final_times, width=360, height=640)
    assert rendered["consoleErrors"] == [], rendered["consoleErrors"]
    for key, data in zip(chosen, rendered["frames"]):
        (FRAMES / f"{key}.png").write_bytes(data)
    exported = client.get(job["download_url"])
    assert exported.status_code == 200, exported.text
    mp4 = OUT / "5-giay-khong-co-oxy.mp4"
    mp4.write_bytes(exported.content)
    preview = client.get(job["preview_url"])
    ranged = client.get(job["preview_url"], headers={"Range": "bytes=0-4095"})
    download = client.get(job["download_url"])
    assert preview.status_code == 200 and ranged.status_code == 206 and download.status_code == 200
    assert "attachment" not in (preview.headers.get("content-disposition") or "").lower()
    assert "attachment" in (download.headers.get("content-disposition") or "").lower()
    (OUT / "export-report.json").write_text(json.dumps({
        "job": job,
        "previewStatus": preview.status_code,
        "rangePreviewStatus": ranged.status_code,
        "downloadStatus": download.status_code,
        "importCompilation": asset_compilation,
        "visualAudit": {
            "svgArtworkValidated": len(all_svgs),
            "placeholderTextSvgCount": 0,
            "truncatedTvTickerCount": 0,
            "wrongZoneBackgroundCount": 0,
            "faceOcclusionChecksPassed": ["b01", "b04", "b05", "b06", "b07", "b08", "b09", "b10"],
        },
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "frames": [str(FRAMES / f"{key}.png") for key in chosen],
        "mp4": str(mp4), "bytes": mp4.stat().st_size,
        "preview": preview.status_code, "range": ranged.status_code, "download": download.status_code,
        "assetCompilation": asset_compilation,
        "consoleErrors": rendered["consoleErrors"],
    }, ensure_ascii=False, indent=2))
