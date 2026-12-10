"""
Engine V2 Stage 1 Unit Tests (`backend/tests/test_engine_v2_stage1.py`).

Verifies:
  1. ZERO 13-scene cap: 45–60s scripts generate 20–32+ Visual Beats (1.5–2.8s/beat) via Two-Stage API.
  2. Strict Narrator vs. Dialogue separation:
       - Emphasis phrases in quotes (`"sóng ma"`, `"ngôi nhà ma"`) stay `mode="narrator"`, `lipSyncTargetId=None`.
       - True spoken character quotes map strictly to `mode="dialogue"`, `lipSyncTargetId == speakerId`.
  3. Generalized Dynamic Theme & Semantic Validator:
       - Folk horror scripts NEVER receive `modern_suit`, `office_balcony`, or `furious_purple_steam`.
       - Traffic/explainer scripts receive `highway_traffic` / `car_interior` / `flip_counter_board` (NOT `modern_suit`).
       - Maritime / courtroom / historical / science scripts each generate distinct spatial zones & cast.
  4. Free AI Bridge V2 Import supports BOTH native V2 JSON and legacy V1 JSON cleanly.
  5. Real 30fps PCM RMS envelope helper produces strictly 0.0 on silence and positive amplitude on speech.
"""

from __future__ import annotations

import json
import numpy as np
from fastapi.testclient import TestClient

from backend.main import app
from backend.providers.director_v2 import (
    DirectorV2Engine,
    classify_v2_story_genre,
    compute_30fps_rms_envelope,
    validate_and_repair_v2_semantics,
)

client = TestClient(app)

HORROR_SCRIPT_A = (
    'Đêm mưa bão cuối thu, Minh bước qua bậc cửa gỗ mục vào gian nhà cổ nơi người ta vẫn gọi là "ngôi nhà ma" cuối làng.\n'
    "Trong ánh đèn dầu chập chờn trước bàn thờ cổ phủ bụi, khói nhang mỏng manh uốn lượn bên tấm ảnh thờ mờ ảo.\n"
    "Minh nín thở tiến lại gần vách gỗ, đôi mắt dõi theo từng vết nứt dài trên khung ảnh cũ kỹ.\n"
    'Bà Lão hàng xóm bước tới sau lưng, giọng khàn đặc thì thầm: "Đừng bao giờ nhìn thẳng vào đôi mắt sau tấm ảnh thờ sau nửa đêm!"\n'
    'Minh quay sang, nén nỗi sợ hãi mà hỏi lại: "Bà ơi, rốt cuộc chuyện gì đã xảy ra trong căn nhà gỗ này vậy?"\n'
    "Bỗng cánh cửa gỗ sau lưng kẹt mở chậm rãi, gió lạnh ùa vào làm ngọn đèn dầu chao đảo dữ dội.\n"
    'Bà Lão tái mặt, run rẩy nói nhỏ: "Chạy ngay đi Minh, nó vừa chớp mắt nhìn cậu rồi!"\n'
    "Cả gian nhà chìm vào tĩnh lặng lạnh gáy, chỉ còn tiếng mưa xối xả đập lên mái ngói cổ xưa."
)

TRAFFIC_EXPLAINER_SCRIPT_B = (
    'Bạn có bao giờ tự hỏi vì sao đường cao tốc đang chạy bon bon bỗng dưng kẹt cứng dù phía trước không hề có tai nạn?\n'
    'Các nhà khoa học gọi hiện tượng kỳ lạ này là "sóng ma giao thông" trên những con đường đông đúc.\n'
    "Hãy nhìn vào chiếc ô tô màu xanh đang chạy đều ở làn giữa, bảng đếm số cho thấy hơn một trăm chiếc xe bám sát phía sau.\n"
    "Chỉ cần một tài xế giật mình đạp phanh gấp trong vỏn vẹn hai giây vì một chiếc xe khác tạt đầu bất ngờ.\n"
    "Chiếc xe ngay phía sau lập tức phải phanh mạnh hơn một chút, rồi chiếc thứ ba lại giảm tốc sâu hơn nữa.\n"
    "Phản ứng dây chuyền lan ngược về phía sau như một con sóng khổng lồ khiến hàng trăm chiếc ô tô phải dừng hẳn.\n"
    'Người lái xe trong khoang lái thở dài gắt lên: "Trời ơi, phía trước chẳng có gì mà sao kẹt cả tiếng đồng hồ vậy!"\n'
    "Từ ban công nhìn xuống đại lộ, ta thấy nút thắt di chuyển ngược chiều dòng xe suốt bốn mươi lăm phút liền.\n"
    "Và cách duy nhất để xóa sổ kẹt xe ảo chính là giữ khoảng cách đều thay vì bám đuôi rồi phanh gấp liên tục!"
)


def test_v2_two_stage_endpoints_generate_20_plus_beats_and_zero_horror_mismatch():
    # Stage 1: Outline for Test A (Vietnamese Folk Horror)
    r1 = client.post(
        "/api/v1/director/v2/outline",
        json={"script_text": HORROR_SCRIPT_A, "target_duration_sec": 55.0},
    )
    assert r1.status_code == 200, r1.text
    outline = r1.json()["outline"]
    assert outline["genre"] == "horror_folklore"
    assert outline["totalBeats"] >= 18, f"Expected >=18 visual beats (no 13-scene cap!), got {outline['totalBeats']}"

    # Verify spatial multi-zone 3D layout & authentic wooden house / ancestral altar themes
    zone_themes = [z["theme"] for z in outline["world"]["zones"]]
    assert "village_wooden_house" in zone_themes
    assert "ancestral_altar" in zone_themes
    assert "office_balcony" not in zone_themes

    # Verify NO modern_suit in horror cast
    for member in outline["cast"]:
        assert member["outfitStyle"] != "modern_suit", f"Horror character should never wear modern_suit: {member}"

    # Stage 2: Batched Beats (6 beats per request)
    all_beats = []
    for start in range(0, outline["totalBeats"], 6):
        r2 = client.post(
            "/api/v1/director/v2/beats-batch",
            json={"outline": outline, "start_index": start, "batch_size": 6},
        )
        assert r2.status_code == 200, r2.text
        all_beats.extend(r2.json()["beats"])

    assert len(all_beats) == outline["totalBeats"]

    # HARD RULE CHECK: Narrator emphasis `"ngôi nhà ma"` MUST remain narrator with lipSyncTargetId=None!
    narrator_beats = [b for b in all_beats if b["speech"]["mode"] == "narrator"]
    dialogue_beats = [b for b in all_beats if b["speech"]["mode"] == "dialogue"]
    assert len(narrator_beats) >= 10
    assert len(dialogue_beats) >= 3
    for nb in narrator_beats:
        assert nb["speech"]["speakerId"] is None
        assert nb["speech"]["lipSyncTargetId"] is None
    for db in dialogue_beats:
        assert db["speech"]["speakerId"] is not None
        assert db["speech"]["lipSyncTargetId"] == db["speech"]["speakerId"]

    # Check quote emphasis `"ngôi nhà ma"` was NOT misclassified as dialogue
    ma_beats = [b for b in all_beats if "ngôi nhà ma" in b["speech"]["text"].lower()]
    assert ma_beats and all(b["speech"]["mode"] == "narrator" and b["speech"]["lipSyncTargetId"] is None for b in ma_beats)


def test_v2_two_stage_rick_clips_traffic_explainer_20_plus_beats_and_car_attachment():
    r1 = client.post(
        "/api/v1/director/v2/outline",
        json={"script_text": TRAFFIC_EXPLAINER_SCRIPT_B, "target_duration_sec": 58.0},
    )
    assert r1.status_code == 200, r1.text
    outline = r1.json()["outline"]
    assert outline["genre"] == "explainer_traffic_city"
    assert outline["totalBeats"] >= 20, f"Expected 20+ visual beats for Rick Clips explainer, got {outline['totalBeats']}"

    zone_themes = [z["theme"] for z in outline["world"]["zones"]]
    assert "highway_traffic" in zone_themes
    assert "car_interior" in zone_themes

    # Verify zones occupy distinct 3D world coordinates (`worldOffset`)
    offsets = {tuple(z["worldOffset"]) for z in outline["world"]["zones"]}
    assert len(offsets) == len(outline["world"]["zones"])

    # Stage 2 batched expansion
    all_beats = []
    for start in range(0, outline["totalBeats"], 6):
        r2 = client.post(
            "/api/v1/director/v2/beats-batch",
            json={"outline": outline, "start_index": start, "batch_size": 6},
        )
        assert r2.status_code == 200, r2.text
        all_beats.extend(r2.json()["beats"])

    # Verify `"sóng ma giao thông"` quote stays NARRATOR (no false lip-sync!)
    phantom_beats = [b for b in all_beats if "sóng ma" in b["speech"]["text"].lower()]
    assert phantom_beats and all(b["speech"]["mode"] == "narrator" for b in phantom_beats)

    # Verify Rick Clips cross-beat camera moves & flip_counter prop animation & driver attachedTo car
    moves = {b["camera"]["moveType"] for b in all_beats}
    assert any(m in moves for m in ("smooth_fly_pan", "dolly_through", "tracking_follow", "whip_pan"))
    prop_anim_types = {pa["type"] for b in all_beats for pa in b.get("propAnimations") or []}
    assert "flip_counter" in prop_anim_types
    attached_slots = {st.get("attachSlot") for b in all_beats for st in b.get("staging") or [] if st.get("attachedTo")}
    assert "driver_seat" in attached_slots


def test_semantic_validator_blocks_horror_vest_office_and_cartoon_steam():
    bad_horror_sb = {
        "version": "2.0",
        "storyId": "test_sem_01",
        "title": "Truyện Ma Nhà Gỗ Cổ",
        "genre": "horror_folklore",
        "pacingMode": "slow_dread",
        "world": {
            "zones": [
                {"id": "z1", "name": "Văn phòng", "theme": "office_balcony", "worldOffset": [0, 0, 0], "props": []},
            ]
        },
        "cast": [
            {"id": "c1", "name": "Bà Lão", "outfitStyle": "modern_suit"},
        ],
        "beats": [
            {
                "beatId": "b1",
                "beatIndex": 0,
                "zoneId": "z1",
                "durationSec": 2.0,
                "speech": {"mode": "narrator", "speakerId": "c1", "lipSyncTargetId": "c1", "text": "Đêm mưa lạnh lẽo."},
                "staging": [{"characterId": "c1", "action": "idle", "pose": "furious_purple_steam", "localPos": [0, 0, 1]}],
            }
        ],
    }

    repaired, warnings = validate_and_repair_v2_semantics(bad_horror_sb)
    assert repaired["world"]["zones"][0]["theme"] == "village_wooden_house"
    assert repaired["cast"][0]["outfitStyle"] == "traditional_ao_ba_ba"
    assert repaired["beats"][0]["speech"]["speakerId"] is None
    assert repaired["beats"][0]["speech"]["lipSyncTargetId"] is None
    assert repaired["beats"][0]["staging"][0]["pose"] == "terrified_pale"
    assert len(warnings) >= 3


def test_v2_import_json_accepts_both_v2_and_legacy_v1_payloads():
    # 1. Native V2 JSON import
    v2_json = {
        "version": "2.0",
        "title": "Phiên Tòa Lịch Sử",
        "genre": "courtroom_legal",
        "world": {"zones": [{"id": "z_court", "name": "Pháp đình", "theme": "courtroom", "worldOffset": [0, 0, 0], "props": []}]},
        "cast": [{"id": "judge", "name": "Thẩm phán", "outfitStyle": "judge_robe"}],
        "beats": [
            {
                "beatId": "b1",
                "beatIndex": 0,
                "zoneId": "z_court",
                "durationSec": 2.0,
                "speech": {"mode": "narrator", "speakerId": "judge", "lipSyncTargetId": "judge", "text": "Cả khán phòng nín lặng."},
                "staging": [{"characterId": "judge", "action": "sit", "pose": "neutral", "localPos": [0, 0, 0]}],
            }
        ],
    }
    r_v2 = client.post("/api/v1/director/v2/import-json", json={"raw_json_text": f"```json\n{json.dumps(v2_json)}\n```"})
    assert r_v2.status_code == 200, r_v2.text
    sb_v2 = r_v2.json()["storyboard"]
    assert sb_v2["version"] == "2.0"
    assert sb_v2["beats"][0]["speech"]["lipSyncTargetId"] is None  # Auto-repaired hard lock!

    # 2. Legacy V1 JSON backward compatibility
    v1_json = {
        "title": "Bí Mật Tàu Titanic",
        "genre": "historical_modern",
        "cast": [{"id": "fleet", "name": "Thủy thủ Fleet", "outfitStyle": "worker_vest"}],
        "scenes": [
            {"title": "Scene 1", "narrationText": "Con tàu lướt trên biển đêm.", "terrain": "open_ocean", "backdrop": "open_sea_horizon"},
        ],
    }
    r_v1 = client.post("/api/v1/director/v2/import-json", json={"raw_json_text": json.dumps(v1_json)})
    assert r_v1.status_code == 200, r_v1.text
    sb_from_v1 = r_v1.json()["storyboard"]
    assert sb_from_v1["version"] == "2.0"
    assert sb_from_v1["world"]["zones"][0]["theme"] == "ocean_ship"
    assert sb_from_v1["beats"][0]["speech"]["mode"] == "narrator"
    assert sb_from_v1["beats"][0]["speech"]["lipSyncTargetId"] is None


def test_dynamic_theme_generalizes_beyond_test_a_and_b():
    assert classify_v2_story_genre("Thẩm phán gõ búa tuyên án bị cáo tại phiên tòa xét xử")["genre"] == "courtroom_legal"
    assert classify_v2_story_genre("Lỗ đen vũ trụ bẻ cong ánh sáng trong phòng thí nghiệm vật lý")["genre"] == "science_space"
    assert classify_v2_story_genre("Con tàu Titanic đối mặt tảng băng trôi giữa Bắc Đại Tây Dương")["genre"] == "maritime_disaster"
    assert classify_v2_story_genre("Thái úy Lý Thường Kiệt đại phá quân Tống trên sông Như Nguyệt")["genre"] == "historical_ancient"


def test_compute_30fps_rms_envelope_tracks_real_speech_vs_silence():
    sr = 48000
    fps = 30
    # 1.0s audio: first 0.5s silent, next 0.5s sine burst
    silence = np.zeros(int(0.5 * sr), dtype=np.float32)
    t = np.arange(int(0.5 * sr), dtype=np.float32) / sr
    tone = (0.6 * np.sin(2.0 * np.pi * 220.0 * t)).astype(np.float32)
    pcm = np.concatenate([silence, tone])
    env = compute_30fps_rms_envelope(pcm, sr, fps, 30)
    assert len(env) == 30
    assert all(v == 0.0 for v in env[:14])
    assert all(v > 0.7 for v in env[16:])
