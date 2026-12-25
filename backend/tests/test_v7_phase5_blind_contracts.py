from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

import pytest

from backend.director_v7.validator import (
    validate_and_repair_v7_storyboard,
    validate_v7_with_normalization,
)
from backend.director_v7.asset_provider import AssetRequest
from backend.director_v7.asset_serving import storyboard_with_local_bg_plate_results
from backend.director_v7.pipeline import _extract_asset_request_dicts
from backend.scripts.run_phase5_blind_test import (
    _local_bg_plate_routes,
    _serve_local_bg_plate_request,
    _storyboard_with_local_asset_results,
)
from backend.shared.phase4b_audio import DramaticPauseController

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "phase5_blind_tests"
FIXTURE_FILES = (
    "01_finance.json",
    "02_history.json",
    "03_science.json",
    "04_horror.json",
)
OLD_DEMO_TOKENS = ("hẻm", "rick's clips", "ricks_clips", "xe ôm", "mái tôn")
POSITIVE_POSE_TOKENS = (
    "smile", "laugh", "grin", "cheer", "wave", "joyful", "dance", "clap", "jump",
    "cười", "vui vẻ", "vẫy tay", "vung tay",
)
EXPECTED_TOKENS = {
    "01_finance.json": (
        "18.500.000", "30%", "5.550.000", "4.200.000", "23%", "2.750.000", "2,2%",
        "không phải lời khuyên đầu tư",
    ),
    "02_history.json": ("Hatshepsut", "Karnak", "Punt", "Ai Cập", "Biển Đỏ"),
    "03_science.json": ("phế quản", "tiểu phế quản", "phế nang", "khuếch tán ôxy", "cacbon điôxít"),
    "04_horror.json": ("bộ đàm", "Phòng chiếu", "màn hình"),
}


def _speech_texts(storyboard: Mapping[str, Any]) -> list[str]:
    texts = []
    for beat in storyboard.get("beats", []):
        speech = beat.get("speech") if isinstance(beat, Mapping) else None
        if isinstance(speech, Mapping):
            texts.append(str(speech.get("text") or ""))
    return texts


def _nested_pose_text(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, Mapping):
        for key in ("staging", "pose", "expression", "face", "gesture"):
            if key in value:
                found.extend(_nested_pose_text(value[key]))
        for key, child in value.items():
            if key not in {"staging", "pose", "expression", "face", "gesture"} and isinstance(child, (Mapping, list)):
                found.extend(_nested_pose_text(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(_nested_pose_text(child))
    elif isinstance(value, str):
        found.append(value.casefold())
    return found


@pytest.mark.parametrize("fixture_name", FIXTURE_FILES)
def test_phase5_fixtures_validate_normalize_and_keep_verbatim_tokens(fixture_name: str) -> None:
    path = FIXTURE_DIR / fixture_name
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(raw, dict)
    assert len(raw["beats"]) == 6
    assert raw["totalDurationSec"] == pytest.approx(12.0)

    validated, _warnings, _variety = validate_and_repair_v7_storyboard(raw)
    normalized, _norm_warnings, _norm_variety, _report = validate_v7_with_normalization(
        raw, channel_brand="YTBER", preserve_beat_structure=True
    )
    original_texts = _speech_texts(raw)
    assert original_texts and _speech_texts(validated) == original_texts
    assert _speech_texts(normalized) == original_texts
    combined = "\n".join(original_texts)
    for token in EXPECTED_TOKENS[fixture_name]:
        assert token in combined, f"{fixture_name} lost required token: {token}"
    lowered = json.dumps(raw, ensure_ascii=False).casefold()
    for token in OLD_DEMO_TOKENS:
        assert token not in lowered, f"{fixture_name} contains previous-demo token: {token}"


def test_negative_mood_fixtures_do_not_declare_happy_pose_or_gesture() -> None:
    for fixture_name in ("01_finance.json", "04_horror.json"):
        storyboard = json.loads((FIXTURE_DIR / fixture_name).read_text(encoding="utf-8"))
        for beat in storyboard["beats"]:
            mood = str(beat.get("mood") or "").casefold()
            tags = {str(tag).casefold() for tag in beat.get("tags", [])}
            should_guard = (
                fixture_name == "04_horror.json" and mood in {"tense", "fear"}
            ) or (
                fixture_name == "01_finance.json" and (mood in {"concerned", "cautious"} or "caution" in tags)
            )
            if should_guard:
                assert beat.get("staging"), f"{fixture_name}:{beat['beatId']} must exercise explicit pose data"
                pose_text = _nested_pose_text({key: beat[key] for key in ("staging", "pose", "expression", "face", "gesture") if key in beat})
                assert not any(token in text for text in pose_text for token in POSITIVE_POSE_TOKENS), beat["beatId"]
                normalized = validate_and_repair_v7_storyboard(storyboard)[0]
                normalized_beat = next(item for item in normalized["beats"] if item.get("beatId") == beat["beatId"])
                normalized_pose = _nested_pose_text({key: normalized_beat[key] for key in ("staging", "pose", "expression", "face", "gesture") if key in normalized_beat})
                assert not any(token in text for text in normalized_pose for token in POSITIVE_POSE_TOKENS), beat["beatId"]


def test_horror_has_explicit_fear_tense_mood_and_long_pause() -> None:
    storyboard = json.loads((FIXTURE_DIR / "04_horror.json").read_text(encoding="utf-8"))
    beats = storyboard["beats"]
    assert any(beat.get("mood") in {"tense", "fear"} for beat in beats)
    final = beats[-1]
    assert float(final.get("pause_after") or 0) >= 1.0
    audio_config = storyboard.get("styleBible", {}).get("audio", {}).get("dramaticPause", {})
    timeline = DramaticPauseController(audio_config).build_timeline([
        {**beat, "id": beat["beatId"], "text": beat["speech"]["text"], "speech_duration_sec": 1.0}
        for beat in beats
    ])
    assert timeline[-1]["pause_after"] >= 1.4


def test_fixture_finance_has_numeric_currency_and_percent_markers() -> None:
    raw = json.loads((FIXTURE_DIR / "01_finance.json").read_text(encoding="utf-8"))
    combined = " ".join(_speech_texts(raw))
    assert re.search(r"\d[\d.,]*\s*đồng", combined)
    assert re.search(r"\d+(?:,\d+)?%", combined)
    assert "không phải lời khuyên đầu tư" in combined


def test_finance_and_horror_stage2_asset_requests_keep_prompts_and_distinct_cache_keys() -> None:
    requests_by_case: dict[str, AssetRequest] = {}
    for fixture_name in ("01_finance.json", "04_horror.json"):
        storyboard = json.loads((FIXTURE_DIR / fixture_name).read_text(encoding="utf-8"))
        extracted = _extract_asset_request_dicts(storyboard)
        assert len(extracted) == 1
        request = AssetRequest.from_dict(extracted[0])
        requests_by_case[fixture_name] = request
        assert request.prompt.strip()
        assert request.width == 768
        assert request.height == 1344
        assert request.with_depth is True

    finance = requests_by_case["01_finance.json"]
    horror = requests_by_case["04_horror.json"]
    assert finance.asset_id == "finance_budget_visual"
    assert "budget" in finance.prompt.casefold()
    assert horror.asset_id == "horror_planetarium_dome"
    assert "planetarium" in horror.prompt.casefold()
    assert finance.prompt != horror.prompt
    assert finance.cache_key != horror.cache_key


def test_production_asset_serving_helper_injects_ready_asset_and_maps_urls_to_local_files(tmp_path: Path) -> None:
    storyboard = json.loads((FIXTURE_DIR / "01_finance.json").read_text(encoding="utf-8"))
    image_path = tmp_path / "finance_budget_visual.png"
    depth_path = tmp_path / "finance_budget_visual_depth.png"
    image_path.write_bytes(b"local png fixture")
    depth_path.write_bytes(b"local depth fixture")
    asset_payload_path = tmp_path / "02_assets.json"
    asset_payload_path.write_text(json.dumps({
        "results": [{
            "asset_id": "finance_budget_visual",
            "asset_type": "bg_plate",
            "status": "ready",
            "artifact_path": str(image_path),
            "depth_map_path": str(depth_path),
        }],
    }), encoding="utf-8")

    run_id = "export_assets_test"
    base_url = "http://api.example.test"
    render_storyboard, routes = storyboard_with_local_bg_plate_results(
        storyboard,
        asset_payload_path,
        lambda _asset_id, filename: f"{base_url}/api/v1/director/v7/pipeline/runs/{run_id}/assets/{filename}",
        asset_zone_ids={"finance_budget_visual": "budget_table"},
    )

    runtime_asset = render_storyboard["assets"][0]
    image_url = f"{base_url}/api/v1/director/v7/pipeline/runs/{run_id}/assets/{image_path.name}"
    depth_url = f"{base_url}/api/v1/director/v7/pipeline/runs/{run_id}/assets/{depth_path.name}"
    assert runtime_asset["assetType"] == "bg_plate"
    assert runtime_asset["status"] == "ready"
    assert runtime_asset["zoneId"] == "budget_table"
    assert runtime_asset["url"] == image_url
    assert runtime_asset["depthMapUrl"] == depth_url
    assert routes == {image_url: image_path.resolve(), depth_url: depth_path.resolve()}


def test_local_bg_plate_route_serves_stage_asset_png(tmp_path: Path) -> None:
    fixture = json.loads((FIXTURE_DIR / "01_finance.json").read_text(encoding="utf-8"))
    image_path = tmp_path / "finance_budget_visual.png"
    image_path.write_bytes(b"local png fixture")
    asset_payload_path = tmp_path / "02_assets.json"
    asset_payload_path.write_text(json.dumps({
        "results": [{
            "asset_id": "finance_budget_visual",
            "asset_type": "bg_plate",
            "status": "ready",
            "artifact_path": str(image_path),
        }],
    }), encoding="utf-8")

    render_storyboard = _storyboard_with_local_asset_results(fixture, asset_payload_path)
    runtime_asset = render_storyboard["assets"][0]
    assert runtime_asset["url"].endswith("/finance_budget_visual.png")
    routes = _local_bg_plate_routes(render_storyboard, asset_payload_path)

    class RequestStub:
        url = f"http://127.0.0.1:4173{runtime_asset['url']}"

    class RouteStub:
        request = RequestStub()
        fulfilled: dict[str, Any] | None = None
        continued = False

        def fulfill(self, **kwargs: Any) -> None:
            self.fulfilled = kwargs

        def continue_(self) -> None:
            self.continued = True

    route = RouteStub()
    served: set[str] = set()
    assert _serve_local_bg_plate_request(route, routes, served) is True
    assert route.fulfilled is not None
    assert route.fulfilled["path"] == str(image_path.resolve())
    assert route.fulfilled["content_type"] == "image/png"
    assert served == {str(image_path.resolve())}
    assert not route.continued
