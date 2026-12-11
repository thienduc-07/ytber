"""Unit tests for Engine V2 Chặng 3: Universal 2.5D Diorama, Dual-Mode Tagged Parser, and Strict Choreography."""

import asyncio

from backend.providers.diorama_builder import (
    build_universal_diorama_zones,
    parse_structured_tagged_script,
)
from backend.providers.director_v2 import DirectorV2Engine, classify_v2_story_genre


TAGGED_ER_SCRIPT = """[BỐI CẢNH]: Phòng cấp cứu bệnh viện lúc 3 giờ sáng, ánh đèn huỳnh quang xanh lạnh, máy đo nhịp tim phát sáng.
[NHÂN VẬT]: Bác sĩ Hải (áo blouse trắng, đeo kính, ống nghe) | Y tá Linh (đồng phục xanh ngọc, cầm máy tính bảng)
[KỂ]: Đúng 3 giờ sáng tại phòng cấp cứu bệnh viện, hành lang tưởng như im ắng nhưng thực chất là khung giờ căng thẳng nhất. (Hình: toàn cảnh phòng cấp cứu | SFX: máy đo nhịp tim)
[KỂ]: Trên màn hình máy đo nhịp tim, nhịp sinh học tụt xuống đáy khiến hàng loạt ca nguy kịch ập đến. (Hình: macro máy đo nhịp tim | SFX: nhịp tim nhanh)
[THOẠI - Bác sĩ Hải]: "Chuẩn bị máy sốc điện ngay, nhịp tim bệnh nhân vừa vọt lên 142 rồi!" (Hình: cận mặt bác sĩ Hải | SFX: báo động)
[THOẠI - Y tá Linh]: "Em đã nạp sẵn máy rồi bác sĩ, huyết áp đang tụt rất nhanh!" (Hình: cận mặt y tá Linh | SFX: bước chân gấp)
[KỂ]: Bước ra hành lang hồi sức khi kim đồng hồ nhích qua 3 giờ 30, ánh đèn lạnh hắt dài bóng người gác đêm. (Hình: hành lang hồi sức | SFX: đồng hồ tích tắc)
"""


def test_dual_mode_tagged_script_parser_enforces_hard_locks():
    parsed = parse_structured_tagged_script(TAGGED_ER_SCRIPT)
    assert parsed["is_tagged"] is True
    assert "Phòng cấp cứu" in parsed["setting_hint"]
    assert len(parsed["character_hints"]) == 1
    assert len(parsed["entries"]) == 5

    assert parsed["entries"][0]["mode"] == "narrator"
    assert parsed["entries"][0]["speakerName"] is None
    assert "toàn cảnh" in parsed["entries"][0]["directives"].get("visual", "").lower()

    assert parsed["entries"][2]["mode"] == "dialogue"
    assert parsed["entries"][2]["speakerName"] == "Bác sĩ Hải"
    assert parsed["entries"][3]["mode"] == "dialogue"
    assert parsed["entries"][3]["speakerName"] == "Y tá Linh"


def test_universal_diorama_er_and_egypt_never_fallback_to_office():
    er_cls = classify_v2_story_genre(TAGGED_ER_SCRIPT)
    assert er_cls["genre"] == "universal_diorama"

    er_zones = build_universal_diorama_zones(TAGGED_ER_SCRIPT, setting_hint="Phòng cấp cứu lúc 3 giờ sáng")
    assert len(er_zones) >= 2
    z0 = er_zones[0]
    assert z0["theme"] == "universal_diorama"
    assert z0["universalStage"]["shell"] == "indoor_room"
    assert len(z0["dioramaLayers"]) == 4
    depths = [l["depthBand"] for l in z0["dioramaLayers"]]
    assert depths == ["far_backdrop", "mid_architecture", "set_props", "foreground_frame"]
    assert all("<svg" in l["svg"] and "<script" not in l["svg"].lower() for l in z0["dioramaLayers"])

    egypt_text = "Bí mật xây dựng Kim Tự Tháp Ai Cập cổ đại giữa sa mạc cát vàng hàng nghìn năm trước."
    assert classify_v2_story_genre(egypt_text)["genre"] == "universal_diorama"
    eg_zones = build_universal_diorama_zones(egypt_text, setting_hint="Kim Tự Tháp Ai Cập")
    assert eg_zones[0]["universalStage"]["shell"] == "open_nature"
    assert len(eg_zones[0]["dioramaLayers"]) == 4


def test_tagged_er_outline_and_beats_end_to_end():
    director = DirectorV2Engine()

    async def _run():
        outline = await director.generate_outline(TAGGED_ER_SCRIPT, target_duration_sec=36.0)
        assert outline["genre"] == "universal_diorama"
        assert outline["sourceEngine"] == "director_v2_tagged_parser"
        cast_names = [c["name"] for c in outline["cast"]]
        assert "Bác sĩ Hải" in cast_names
        assert "Y tá Linh" in cast_names

        # Doctor gets stethoscope customPropSvg; Nurse gets tablet (NO prop copying!)
        doc = next(c for c in outline["cast"] if "Hải" in c["name"])
        nurse = next(c for c in outline["cast"] if "Linh" in c["name"])
        assert doc["heldProp"] == "stethoscope"
        assert doc.get("customPropSvg") and "<svg" in doc["customPropSvg"]
        assert nurse["heldProp"] == "tablet"

        batch = await director.generate_beats_batch(outline, start_index=0, batch_size=12)
        beats = batch["beats"]
        assert len(beats) >= 8

        # Every narrator beat MUST lock lipSyncTargetId = None; every dialogue beat MUST frame its speaker!
        for b in beats:
            sp = b["speech"]
            if sp["mode"] == "narrator":
                assert sp["speakerId"] is None
                assert sp["lipSyncTargetId"] is None
            else:
                assert sp["lipSyncTargetId"] is not None
                assert any(st["characterId"] == sp["lipSyncTargetId"] for st in b["staging"])
                assert b["camera"]["framing"] in ("closeup_face", "medium_chest", "over_shoulder")

    asyncio.run(_run())


def test_strict_character_presence_and_no_highway_pedestrians():
    director = DirectorV2Engine()
    horror_script = (
        "Đêm mưa gió cuối làng, Minh bước vào gian nhà gỗ cổ tối om.\n"
        "Trước bàn thờ cổ, ngọn đèn dầu cháy lập lòe trên tấm ảnh thờ phủ bụi.\n"
        'Bà Lão hàng xóm xuất hiện sau lưng thì thầm: "Đừng nhìn vào tấm ảnh thờ!"\n'
    )
    traffic_script = (
        "Cao tốc thành phố bỗng kẹt cứng hàng cây số dù không có tai nạn.\n"
        "Trong khoang lái, anh Tài Xế giật mình đạp phanh gấp nửa giây.\n"
        'Anh Tài Xế lẩm bẩm: "Mới nhấp thắng chút xíu mà sao kẹt cứng vậy?"\n'
        'Chuyên gia trên ban công giải thích: "Giữ đều ga là hết sóng ma!"\n'
    )

    async def _run():
        # Horror: Bà Lão MUST NOT appear in Beat 0 before she enters, and Minh MUST NOT hold Bà Lão's lantern!
        h_out = await director.generate_outline(horror_script, target_duration_sec=28.0)
        ba_lao = next(c for c in h_out["cast"] if "bà lão" in c["name"].lower())
        minh = next(c for c in h_out["cast"] if "minh" in c["name"].lower())
        assert ba_lao["heldProp"] == "lantern"
        assert minh["heldProp"] != "lantern"
        h_batch = await director.generate_beats_batch(h_out, start_index=0, batch_size=12)
        beat0_chars = [s["characterId"] for s in h_batch["beats"][0]["staging"]]
        assert ba_lao["id"] not in beat0_chars

        # Traffic: highway_traffic & car_interior MUST keep driver seated in sedan_car (0 standing pedestrians!)
        t_out = await director.generate_outline(traffic_script, target_duration_sec=32.0)
        zones_by_id = {z["id"]: z for z in t_out["world"]["zones"]}
        hw_zone = next(z for z in t_out["world"]["zones"] if z["theme"] == "highway_traffic")
        prop_kinds = [p["kind"] for p in hw_zone["props"]]
        assert "highway_sign" in prop_kinds
        assert "speedometer" in prop_kinds

        t_batch = await director.generate_beats_batch(t_out, start_index=0, batch_size=12)
        for b in t_batch["beats"]:
            th = zones_by_id[b["zoneId"]]["theme"]
            if th in ("highway_traffic", "car_interior"):
                for st in b["staging"]:
                    assert st["attachSlot"] == "driver_seat"
                    assert st["action"] == "drive"

    asyncio.run(_run())
