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

    # Rapid-cut visual density (Phase E.2: 8–36 high-density shots with 2-frame lead acting cues & dynamic Vietnamese props)
    assert 8 <= len(m1["scenes"]) <= 36
    assert 8 <= len(m2["scenes"]) <= 36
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


def test_svg_sanitizer_strips_scripts_handlers_foreignobject_and_external_links():
    from backend.providers.story_art_director import sanitize_custom_svg

    dirty_svg = """
    <svg viewBox="0 0 512 512" onload="alert(1)">
      <script>window.evil = true;</script>
      <foreignObject><body><img src="https://evil.com/x.png"/></body></foreignObject>
      <image xlink:href="https://evil.com/track.png" width="100" height="100"/>
      <a href="javascript:alert(2)"><rect x="40" y="40" width="200" height="300" fill="#F2C84B" onclick="steal()" /></a>
      <path d="M100 100 L200 200" stroke="#1A1614" stroke-width="8" />
    </svg>
    """
    clean = sanitize_custom_svg(dirty_svg)
    assert clean is not None
    assert "<script" not in clean.lower()
    assert "foreignobject" not in clean.lower()
    assert "onload" not in clean.lower()
    assert "onclick" not in clean.lower()
    assert "javascript:" not in clean.lower()
    assert "https://evil.com" not in clean.lower()
    assert "<image" not in clean.lower()
    assert "<rect" in clean and "<path" in clean

    # Non-SVG rejected cleanly
    assert sanitize_custom_svg("<div>not an svg</div>") is None


def test_horror_slow_dread_pacing_and_import_json_endpoint():
    director = StoryArtDirector()
    horror_script = (
        "Đêm khuya mưa rơi tí tách bên ngôi nhà hoang cuối làng. "
        "Lá bùa vàng rung lên bần bật trong gió lạnh. "
        "Bóng đen mắt đỏ bước ra từ tấm gương nứt khiến Minh tái mặt kinh hãi!"
    )
    m_horror = asyncio.run(director.generate_story_25d_manifest(horror_script))
    assert m_horror["pacingMode"] == "slow_dread"
    assert m_horror["stylePalette"] == "horror_eerie"
    assert any(c.get("entityType") == "shadow_entity" for c in m_horror["cast"])

    # Test Free AI Bridge import endpoint with markdown fences + malicious SVG attribute
    fenced_json = '''Here is your JSON:
```json
{
  "title": "Bí Ẩn Gương Nứt",
  "genre": "horror_folklore",
  "stylePalette": "horror_eerie",
  "pacingMode": "slow_dread",
  "cast": [
    {
      "id": "char_1",
      "name": "Minh",
      "role": "protagonist",
      "entityType": "human",
      "bodyBuild": "slim",
      "outfitStyle": "casual_street",
      "headgear": "hood",
      "heldProp": "lantern"
    },
    {
      "id": "char_2",
      "name": "Bóng Đen",
      "role": "antagonist",
      "entityType": "shadow_entity",
      "bodyBuild": "tall"
    }
  ],
  "scenes": [
    {
      "title": "Lá Bùa Rung",
      "narrationText": "Lá bùa vàng trên cửa bỗng rung lên bần bật.",
      "terrain": "wooden_hall",
      "backdrop": "dark_forest",
      "cameraMove": "dolly_in",
      "featuredCharacterId": "char_1",
      "secondaryCharacterId": "char_2",
      "pose": "terrified_pale",
      "customSvgProp": "<svg viewBox=\\"0 0 512 512\\" onload=\\"evil()\\"><script>x()</script><rect x=\\"140\\" y=\\"60\\" width=\\"232\\" height=\\"392\\" fill=\\"#F5CC54\\" stroke=\\"#1A1614\\" stroke-width=\\"10\\"/></svg>",
      "sfxType": "horror_sting"
    }
  ]
}
```
'''
    client = TestClient(app)
    resp = client.post(
        "/api/v1/director/story-25d/import-json",
        json={"raw_json_text": fenced_json, "synthesize_audio": False},
    )
    assert resp.status_code == 200
    body = resp.json()
    imp = body["manifest"]
    assert imp["pacingMode"] == "slow_dread"
    assert imp["sourceEngine"] == "free_ai_bridge_import"
    assert imp["cast"][1]["entityType"] == "shadow_entity"
    svg_out = imp["scenes"][0]["customSvgProp"]
    assert svg_out is not None
    assert "<script" not in svg_out.lower()
    assert "onload" not in svg_out.lower()
    assert "<rect" in svg_out


def test_phase_c_action_actors_continuity_and_any_topic_scenery_validation():
    """
    Validates Phase C schemas:
    - 4 shotTypes (`establishing_wide`, `macro_insert`, `action_sequence`, `character_beat`)
    - `continuity: "continue_from_prev"`
    - `actionActors` & `particles` (plus `custom_svg_actor` SVG sanitization)
    - `custom3DBlocks` max-30 limit & strict shape/material enum clamping
    - `customSvgSceneryLayers` max-3 limit & strict XSS/script/external-URL sanitization
    """
    director = StoryArtDirector()

    # Build 40 blocks (should clamp strictly to 30) with invalid shape/material to test clamping
    oversized_blocks = [
        {
            "shape": "eval_hack" if i == 0 else "arch",
            "position": [i * 0.5, 1.0, -4.0],
            "scale": [1.5, 2.0, 0.5],
            "color": "#C4784A" if i % 2 == 0 else "not-a-color",
            "material": "javascript_mat" if i == 0 else "organic",
        }
        for i in range(40)
    ]

    raw_payload = {
        "title": "Thảm Họa Đường Ray & Mạch Máu",
        "genre": "historical_modern",
        "stylePalette": "historical_warm",
        "pacingMode": "fast_viral",
        "cast": [{"id": "char_1", "name": "Kỹ sư Nam", "role": "protagonist"}],
        "scenes": [
            {
                "title": "Toàn cảnh hẻm núi",
                "shotType": "establishing_wide",
                "continuity": "fresh",
                "narrationText": "Giữa hẻm núi đỏ rực ánh hoàng hôn, tuyến đường sắt xuyên núi vừa hoàn thành.",
                "terrain": "canyon_earth",
                "backdrop": "canyon_cliffs",
                "featuredCharacterId": None,
            },
            {
                "title": "Cận cảnh khe ray",
                "shotType": "macro_insert",
                "continuity": "fresh",
                "narrationText": "Khe hở đường ray thép giãn nở siết chặt dưới nắng gắt.",
                "terrain": "canyon_earth",
                "backdrop": "canyon_cliffs",
                "featuredCharacterId": None,
                "actionActors": [
                    {
                        "id": "track_1",
                        "prefab": "buckling_rail_track",
                        "startPos": [0, 0, 0],
                        "endPos": [0, 0, 0],
                        "eventType": "buckle_bend",
                        "eventAt": 0.1,
                    }
                ],
                "sfxCue": {"type": "metal_groan", "offsetSec": 0.4},
            },
            {
                "title": "Tàu trật bánh nối tiếp",
                "shotType": "action_sequence",
                "continuity": "continue_from_prev",
                "narrationText": "Đoàn tàu hơi nước lao vào khúc cua uốn cong rồi trật bánh văng tia lửa!",
                "terrain": "canyon_earth",
                "backdrop": "canyon_cliffs",
                "featuredCharacterId": None,
                "actionActors": [
                    {
                        "id": "train_1",
                        "prefab": "steam_train",
                        "startPos": [0, 0, -6],
                        "endPos": [0, 0, 3],
                        "eventType": "derail_tilt",
                        "eventAt": 0.45,
                        "shakeIntensity": 0.25,
                    },
                    {
                        "id": "cell_svg",
                        "prefab": "custom_svg_actor",
                        "startPos": [-2, 1, -2],
                        "endPos": [2, 1, 1],
                        "eventType": "float_glide",
                        "customSvg": '<svg onclick="evil()"><script>alert(1)</script><circle cx="256" cy="256" r="120" fill="#D93232"/></svg>',
                    },
                ],
                "particles": [
                    {"kind": "sparks_burst", "attachToActorId": "train_1", "triggerAt": 0.45, "intensity": 1.6},
                    {"kind": "dust_kickup", "position": [0, 0.2, 0], "triggerAt": 0.48, "intensity": 1.3},
                ],
                "sfxCue": {"type": "derail_crash", "offsetSec": 1.1},
            },
            {
                "title": "Mọi chủ đề: Mạch máu người",
                "shotType": "establishing_wide",
                "narrationText": "Bên trong mạch máu người, dòng hồng cầu cuồn cuộn chảy qua thành mạch.",
                "terrain": "canyon_earth",
                "backdrop": "canyon_cliffs",
                "featuredCharacterId": None,
                "custom3DBlocks": oversized_blocks,
                "customSvgSceneryLayers": [
                    {
                        "depth": "background",
                        "svg": '<svg onload="bad()"><foreignObject>hack</foreignObject><image href="https://evil.test/x.png"/><rect width="512" height="512" fill="#5A1024"/></svg>',
                    },
                    {
                        "depth": "midground",
                        "svg": '<svg><circle cx="200" cy="240" r="80" fill="#D82E3A" stroke="#1A1614" stroke-width="8"/></svg>',
                    },
                    {
                        "depth": "foreground",
                        "svg": '<svg><path d="M0 0 L100 512" stroke="#1A1614" stroke-width="10"/></svg>',
                    },
                    {
                        "depth": "foreground",
                        "svg": '<svg><rect x="10" y="10" width="20" height="20"/></svg>',
                    },
                ],
            },
        ],
    }

    import json as _json

    manifest, warnings = director.import_and_repair_director_json(_json.dumps(raw_payload))
    scenes = manifest["scenes"]
    assert len(scenes) == 4

    assert scenes[0]["shotType"] == "establishing_wide"
    assert scenes[0]["featuredCharacterId"] is None

    assert scenes[1]["shotType"] == "macro_insert"
    assert scenes[1]["actionActors"][0]["prefab"] == "buckling_rail_track"
    assert scenes[1]["sfxCue"]["type"] == "metal_groan"

    assert scenes[2]["shotType"] == "action_sequence"
    assert scenes[2]["continuity"] == "continue_from_prev"
    assert scenes[2]["actionActors"][0]["eventType"] == "derail_tilt"
    assert scenes[2]["particles"][0]["kind"] == "sparks_burst"
    assert scenes[2]["sfxCue"]["type"] == "derail_crash"
    actor_svg = scenes[2]["actionActors"][1]["customSvg"]
    assert "<script" not in actor_svg.lower()
    assert "onclick" not in actor_svg.lower()
    assert "<circle" in actor_svg

    # custom3DBlocks clamped strictly to 30 and invalid enums clamped safely
    blocks_out = scenes[3]["custom3DBlocks"]
    assert len(blocks_out) == 30
    assert blocks_out[0]["shape"] == "box"  # clamped from invalid 'eval_hack'
    assert blocks_out[0]["material"] == "stone"  # clamped from invalid 'javascript_mat'
    assert blocks_out[1]["shape"] == "arch"
    assert blocks_out[1]["material"] == "organic"
    assert any("30" in w for w in warnings)

    # customSvgSceneryLayers capped strictly to 3 and sanitized
    layers_out = scenes[3]["customSvgSceneryLayers"]
    assert len(layers_out) == 3
    bg_svg = layers_out[0]["svg"]
    assert "onload" not in bg_svg.lower()
    assert "foreignobject" not in bg_svg.lower()
    assert "https://evil.test" not in bg_svg.lower()
    assert "<rect" in bg_svg


def test_phase_c_local_director_auto_mixes_shot_types():
    director = StoryArtDirector()
    train_script = (
        "Năm 1898 giữa hẻm núi đỏ rực hoàng hôn, tuyến đường sắt xuyên núi vừa hoàn thành. "
        "Khe hở đường ray thép giãn nở dưới nắng nóng khiến thanh sắt kêu ken két. "
        "Đoàn tàu hơi nước nặng hàng trăm tấn vẫn băng băng lao xuống hẻm núi nhả khói trắng. "
        "Đường ray uốn cong như con rắn khiến đầu máy trật bánh văng tung tóe tia lửa! "
        "Ông chủ công trường nổi điên gào thét, còn chàng kỹ sư trẻ chỉ mỉm cười bình tĩnh."
    )
    m = asyncio.run(director.generate_story_25d_manifest(train_script, target_duration_sec=35.0))
    shot_types = {sc["shotType"] for sc in m["scenes"]}
    assert "establishing_wide" in shot_types
    assert "macro_insert" in shot_types
    assert "action_sequence" in shot_types
    assert "character_beat" in shot_types


def test_phase_c_local_director_auto_generates_any_topic_scenery():
    director = StoryArtDirector()
    blood_script = (
        "Bên trong mạch máu người, dòng huyết tương cuồn cuộn chảy qua thành động mạch mềm mại. "
        "Hàng triệu tế bào hồng cầu hình đĩa lõm hai mặt vận chuyển oxy đến khắp cơ thể."
    )
    m = asyncio.run(director.generate_story_25d_manifest(blood_script, target_duration_sec=30.0))
    assert any(len(sc.get("custom3DBlocks") or []) >= 4 for sc in m["scenes"])
    assert any(len(sc.get("customSvgSceneryLayers") or []) >= 1 for sc in m["scenes"])
    assert any(
        any(a.get("prefab") == "custom_svg_actor" for a in (sc.get("actionActors") or []))
        for sc in m["scenes"]
    )



