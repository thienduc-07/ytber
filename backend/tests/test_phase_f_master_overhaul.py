"""
Phase F: Master Quality Overhaul ("Ricks Clips 2.0") & Repo Cleanup Tests.

Verifies:
1. Repository cleanliness (obsolete legacy OpenCV benchmark & stale render harnesses deleted).
2. `open_ocean`, `harbor_dock`, `open_sea_horizon`, `ocean_liner`, and `iceberg_mass` schema validation.
3. 50-asset real Foley & Ambience library presence (including maritime Foley assets).
4. Maritime keyword inference maps cleanly to `ocean_night_waves`, `brass_bell_triple`,
   `ship_horn_deep`, `ice_scrape_metal_tear`, `key_clink_metal`, and NEVER triggers `train_chug_real` on ships!
5. Strict narrator vs. dialogue `speechSegments` separation + `locations[]` + rapid `shots[]` import.
"""

from __future__ import annotations

import json
from pathlib import Path

from backend.providers.sfx_library import (
    AMBIENCE_BEDS,
    CinematicSFXLibrary,
    infer_ambience_bed_for_scene,
    infer_vietnamese_foley_cues,
)
from backend.providers.story_art_director import (
    VALID_ACTION_PREFABS,
    VALID_BACKDROPS,
    VALID_TERRAINS,
    StoryArtDirector,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def test_repo_cleanup_deleted_obsolete_harnesses():
    obsolete_files = [
        "backend/benchmarks/test_overhaul_generalized_acceptance.py",
        "scripts/render_phaseA_demo.py",
        "scripts/render_phaseB_proof.py",
        "scripts/render_phaseC_proof.py",
        "scripts/render_phaseD2_con_ma_remaster.py",
        "run_phase2_video_audit.py",
        "verify_studio_videos.py",
    ]
    for rel in obsolete_files:
        assert not (REPO_ROOT / rel).exists(), f"Obsolete file should be deleted: {rel}"
    # Keep @RicksClips3000 reference and unified constitution doc
    assert (REPO_ROOT / "docs" / "ARCHITECTURE_25D.md").exists()
    assert (REPO_ROOT / "artifacts" / "phaseA_ricks_demo" / "LOOK_DEV_REPORT.md").exists()


def test_phase_f_ocean_and_liner_schema_constants():
    assert "open_ocean" in VALID_TERRAINS
    assert "harbor_dock" in VALID_TERRAINS
    assert "open_sea_horizon" in VALID_BACKDROPS
    assert "ocean_liner" in VALID_ACTION_PREFABS
    assert "iceberg_mass" in VALID_ACTION_PREFABS
    assert "ocean_night_waves" in AMBIENCE_BEDS
    assert "harbor_distant" in AMBIENCE_BEDS
    assert "wind_howling" in AMBIENCE_BEDS


def test_phase_f_maritime_foley_library_has_50_assets():
    lib = CinematicSFXLibrary()
    assets = lib.list_assets()
    assert len(assets) >= 50, f"Expected >=50 Foley assets, got {len(assets)}"
    for required in (
        "ocean_night_waves",
        "harbor_distant",
        "wind_howling",
        "brass_bell_triple",
        "ship_horn_deep",
        "ship_hull_creak",
        "ice_scrape_metal_tear",
        "telegraph_lever_clank",
        "padlock_rattle",
        "key_clink_metal",
    ):
        assert required in assets, f"Missing Phase F Foley WAV asset: {required}"
        audio = lib.load_stereo_f32(required)
        assert audio.ndim == 2 and audio.shape[1] == 2 and len(audio) > 8000


def test_maritime_keyword_inference_never_triggers_train_chug():
    text = (
        "Đêm 14 tháng 4 giữa Bắc Đại Tây Dương, con tàu Titanic hú còi tàu vang dội. "
        "Người gác chòi canh đánh ba tiếng chuông cảnh báo khi tảng băng khổng lồ xé toạc mạn tàu!"
    )
    bed = infer_ambience_bed_for_scene(text, domain="historical_modern", terrain="open_ocean", backdrop="open_sea_horizon")
    assert bed == "ocean_night_waves"

    cues = infer_vietnamese_foley_cues(text, domain="historical_modern", pacing_mode="balanced", max_cues=4)
    cue_types = {c["type"] for c in cues}
    assert "train_chug_real" not in cue_types
    assert "brass_bell_triple" in cue_types
    assert "ice_scrape_metal_tear" in cue_types


def test_import_maritime_high_density_locations_and_dialogue_gate():
    raw_payload = {
        "title": "Bí Mật Chiếc Chìa Khóa Titanic",
        "genre": "historical_modern",
        "eraLabel": "Bắc Đại Tây Dương, Đêm 14/4/1912",
        "stylePalette": "mystery_noir",
        "pacingMode": "balanced",
        "cast": [
            {
                "id": "fleet",
                "name": "Thủy thủ Fleet",
                "role": "protagonist",
                "bodyBuild": "average",
                "skinTone": "#EBC09A",
                "hairStyle": "short",
                "hairColor": "#2C2224",
                "facialHair": "stubble",
                "headgear": "cap",
                "outfitStyle": "worker_vest",
                "primaryColor": "#243248",
                "secondaryColor": "#D8CEBC",
                "accentColor": "#D89A42",
                "heldProp": "none",
            },
            {
                "id": "officer",
                "name": "Sĩ quan Lightoller",
                "role": "mentor",
                "bodyBuild": "tall",
                "skinTone": "#E6B994",
                "hairStyle": "short",
                "hairColor": "#3A2C26",
                "facialHair": "mustache",
                "headgear": "cap",
                "outfitStyle": "modern_suit",
                "primaryColor": "#1A253A",
                "secondaryColor": "#EAE4D6",
                "accentColor": "#E2B24E",
                "heldProp": "none",
            },
        ],
        "locations": [
            {
                "id": "loc_atlantic",
                "name": "Bắc Đại Tây Dương đêm lạnh",
                "terrain": "open_ocean",
                "backdrop": "open_sea_horizon",
                "ambienceBed": "ocean_night_waves",
            },
            {
                "id": "loc_bridge",
                "name": "Buồng lái tàu Titanic",
                "terrain": "wooden_hall",
                "backdrop": "corporate_interior",
                "dioramaMode": "enclosed_corridor",
                "ambienceBed": "wind_howling",
            },
        ],
        "shots": [
            {
                "title": "Shot 1: Titanic trên biển đêm",
                "locationId": "loc_atlantic",
                "shotType": "establishing_wide",
                "framingPreset": "wide_establishing",
                "narrationText": "Con tàu Titanic khổng lồ lướt qua mặt biển đêm lạnh giá.",
                "speechSegments": [
                    {"kind": "narrator", "speakerCharacterId": None, "text": "Con tàu Titanic khổng lồ lướt qua mặt biển đêm lạnh giá."}
                ],
                "actionActors": [
                    {"id": "titanic", "prefab": "ocean_liner", "startPos": [-1.2, 0, -4.5], "endPos": [0.6, 0, -1.8], "scale": 0.95},
                    {"id": "berg", "prefab": "iceberg_mass", "startPos": [3.2, 0, -3.2], "endPos": [3.2, 0, -3.2], "scale": 1.05},
                ],
                "sfxCues": [{"type": "ship_horn_deep", "offsetSec": 0.2, "volume": 0.68}],
            },
            {
                "title": "Shot 2: Lời thoại cảnh báo của Fleet",
                "locationId": "loc_bridge",
                "shotType": "character_beat",
                "framingPreset": "medium_chest",
                "featuredCharacterId": "fleet",
                "secondaryCharacterId": "officer",
                "narrationText": 'Fleet hét lên: "Tảng băng ngay phía trước!"',
                "speechSegments": [
                    {"kind": "narrator", "speakerCharacterId": None, "text": "Fleet hét lên:"},
                    {"kind": "dialogue", "speakerCharacterId": "fleet", "text": "Tảng băng ngay phía trước!"},
                ],
                "sfxCues": [{"type": "brass_bell_triple", "offsetSec": 0.1, "volume": 0.72}],
            },
        ],
    }

    manifest, warnings = StoryArtDirector().import_and_repair_director_json(
        json.dumps(raw_payload), pacing_mode_override="balanced"
    )
    assert manifest["locations"][0]["worldSpec"]["terrain"] == "open_ocean"
    assert manifest["locations"][0]["worldSpec"]["backdrop"] == "open_sea_horizon"
    assert manifest["scenes"][0]["actionActors"][0]["prefab"] == "ocean_liner"
    assert manifest["scenes"][0]["actionActors"][1]["prefab"] == "iceberg_mass"
    assert manifest["scenes"][0]["ambienceBed"] == "ocean_night_waves"
    assert manifest["scenes"][1]["speechSegments"][0]["kind"] == "narrator"
    assert manifest["scenes"][1]["speechSegments"][1]["kind"] == "dialogue"
    assert manifest["scenes"][1]["speechSegments"][1]["speakerCharacterId"] == "fleet"
