import asyncio
import numpy as np
from fastapi.testclient import TestClient

from backend.main import app
from backend.providers.story_art_director import StoryArtDirector
from backend.providers.audio_mastering import trim_silence_pcm_max_pause

HISTORICAL_SCRIPT = """
Năm 1077, ba mươi vạn quân Tống ào ạt áp sát bờ bắc sông Như Nguyệt với tham vọng nuốt trọn Đại Việt.
Thái úy Lý Thường Kiệt bình tĩnh đứng trên lầu son, trải rộng tấm bản đồ phòng tuyến dài trăm dặm.
Sứ giả triều Tống nổi điên gào thét, đe dọa san phẳng kinh thành Thăng Long nếu không đầu hàng ngay.
Quân sư Đại Việt lo lắng nhìn dòng nước xiết bên bến sông.
Lý Thường Kiệt chỉ mỉm cười, chỉ tay vào hàng nghìn cọc tre vót nhọn giấu kín sau lau sậy.
Giữa đêm sương mù mịt, từ trong ngôi đền cổ vang lên bài thơ thần Nam Quốc Sơn Hà hào hùng!
Quân Tống kinh hoàng rúng động, tưởng trời đất đang giáng cơn thịnh nộ xuống đại doanh.
Thái úy Lý Thường Kiệt vung kiếm phát lệnh tổng phản công vượt sông trong đêm!
Ngọn lửa chiến thắng bùng cháy rực trời, đánh tan mộng xâm lược.
"""

SCIFI_SCRIPT = """
Điều gì xảy ra nếu phi hành gia trôi qua chân trời sự kiện của một lỗ đen siêu khối lượng?
Tiến sĩ Thiên văn Minh bước vào phòng thí nghiệm không gian, bật màn hình mô phỏng trường hấp dẫn.
Phi hành gia trưởng Lan kiểm tra mũ kính không gian, nhìn thấy hành tinh khí khổng lồ bị xé toạc!
Giám đốc trạm vũ trụ nổi điên gào thét qua bộ đàm, yêu cầu tắt ngay lò phản ứng trước khi tàu bị hút vào.
Tại ranh giới tử thần này, trọng lực mạnh đến mức ngay cả tia sáng cũng không thể thoát ra.
Theo thuyết tương đối rộng, thời gian của người rơi vào lỗ đen chậm lại một cách kinh hoàng!
Chỉ một giờ gần hố đen có thể tương đương hàng chục năm trên Trái Đất.
Tiến sĩ Minh chỉ tay vào lõi tinh thể năng lượng lượng tử giúp tàu đổi hướng kịp thời!
Động cơ đẩy bùng sáng giữa tinh vân xanh tím, đưa phi hành đoàn thoát hiểm ngoạn mục.
"""


def test_contrasting_scripts_generate_unique_cast_worlds_and_palettes():
    director = StoryArtDirector()
    m1 = asyncio.run(director.generate_story_25d_manifest(HISTORICAL_SCRIPT, target_duration_sec=60.0))
    m2 = asyncio.run(director.generate_story_25d_manifest(SCIFI_SCRIPT, target_duration_sec=60.0))

    # Distinct genres, palettes, and 3D world modules
    assert m1["genre"] == "historical_ancient"
    assert m2["genre"] == "science_space"
    assert m1["stylePalette"] == "historical_warm"
    assert m2["stylePalette"] == "science_vibrant"
    assert m1["worldSpec"]["terrain"] != m2["worldSpec"]["terrain"]
    assert m1["worldSpec"]["backdrop"] != m2["worldSpec"]["backdrop"]

    # Distinct parametric character casts (different outfits, headgears, props, names)
    assert len(m1["cast"]) >= 2 and len(m2["cast"]) >= 2
    assert m1["cast"][0]["name"] != m2["cast"][0]["name"]
    assert m1["cast"][0]["outfitStyle"] != m2["cast"][0]["outfitStyle"]
    assert m1["cast"][0]["headgear"] != m2["cast"][0]["headgear"]
    assert m1["cast"][0]["heldProp"] != m2["cast"][0]["heldProp"]

    # 8–15 scenes with 2-frame lead acting cues & dynamic Vietnamese prop headlines
    assert 8 <= len(m1["scenes"]) <= 15
    assert 8 <= len(m2["scenes"]) <= 15
    for sc in m1["scenes"]:
        assert sc["propSpec"] and len(sc["propSpec"]["headline"]) >= 2
        assert sc["actingCues"]
        assert all(c.get("leadFrames", 0) == 2 for c in sc["actingCues"])


def test_trim_silence_caps_internal_pause_to_018s():
    sr = 48000
    t = np.arange(int(0.4 * sr), dtype=np.float32) / sr
    tone = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    # 0.4s speech + 0.9s silence gap + 0.4s speech = 1.7s total
    pcm = np.concatenate([tone, np.zeros(int(0.9 * sr), dtype=np.float32), tone])
    trimmed = trim_silence_pcm_max_pause(pcm, sample_rate=sr, max_pause_sec=0.18)
    # After capping 0.9s pause to <=0.18s (+ ~0.06s padding), duration must shrink dramatically
    assert len(trimmed) / sr < 1.15
    assert len(trimmed) / sr > 0.75


def test_director_story_25d_router_plan_and_regenerate():
    client = TestClient(app)
    resp = client.post(
        "/api/v1/director/story-25d/plan",
        json={
            "script_text": SCIFI_SCRIPT,
            "target_duration_sec": 60.0,
            "synthesize_audio": False,
        },
    )
    assert resp.status_code == 200
    manifest = resp.json()["manifest"]
    assert manifest["stylePalette"] == "science_vibrant"
    assert len(manifest["scenes"]) >= 8

    orig_move = manifest["scenes"][1]["cameraMove"]
    orig_seed = manifest["scenes"][1]["cameraSeed"]

    reg = client.post(
        "/api/v1/director/story-25d/regenerate-scene",
        json={"manifest": manifest, "scene_index": 1},
    )
    assert reg.status_code == 200
    updated = reg.json()["manifest"]
    assert updated["scenes"][1]["cameraSeed"] == orig_seed + 1
    assert updated["scenes"][1]["cameraMove"] != orig_move
