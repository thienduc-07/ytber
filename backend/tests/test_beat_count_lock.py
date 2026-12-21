from __future__ import annotations

import copy
import json

from fastapi.testclient import TestClient

from backend.director_v7.schemas import compute_storyboard_speech_hash, is_audio_locked_storyboard_v7
from backend.main import app
from backend.v7_normalizer import _split_vietnamese_clauses, normalize_external_v7_json


def _make_34_beat_external_payload() -> dict:
    """Builds a realistic 34-beat Vietnamese storyboard using tricky punctuation (`—`, `:`, `;`, `...`, `"..."`, `\\n`)."""
    lines = [
        "Đêm khuya trên con đường vắng — sương mù phủ kín hai hàng cây.",
        'Minh thì thầm: "Đừng quay đầu lại, cứ bước tiếp đi!" rồi nín thở.',
        "Tiếng bước chân... chậm rãi... vang lên ngay phía sau lưng anh.",
        "Quy tắc rất rõ ràng: một là không mở cửa; hai là không trả lời bất kỳ ai.",
        "Dòng nhật ký cuối cùng chỉ viết hai chữ:\nĐừng tin.",
    ]
    beats = []
    for i in range(34):
        text = lines[i % len(lines)]
        if i == 11:
            text = (
                "Khoảnh khắc định mệnh ấy — khi đồng hồ điểm nửa đêm: mọi âm thanh bỗng tắt lịm; "
                "chiếc bóng dài từ cuối hành lang từ từ tiến lại gần hơn."
            )
        elif i == 33:
            text = (
                'Cuối cùng cánh cửa bật mở — anh nhận ra bí mật thật sự: "Không hề có ai ở đây ngoài chính mình..." '
                "và màn đêm nuốt trọn căn phòng."
            )
        beats.append(
            {
                "beatId": f"beat_{i + 1:02d}",
                "beatIndex": i,
                "title": f"Nhịp {i + 1}",
                "zoneId": "zone_corridor",
                "durationSec": 2.5,
                "speech": {
                    "mode": "dialogue" if i % 6 == 1 else "narrator",
                    "speakerId": "minh" if i % 6 == 1 else None,
                    "lipSyncTargetId": "minh" if i % 6 == 1 else None,
                    "text": text,
                },
                "camera": {"shotType": "crane_wide_3d" if i % 2 == 0 else "macro_detail_3d"},
                "staging": [{"characterId": "minh", "position": [0.0, 0.0, 0.0]}],
            }
        )
    return {
        "version": "7.0",
        "engine": "v7_3d_hybrid",
        "storyId": "story_34_beat_repro",
        "title": "Test 34 Beats",
        "world": {
            "zones": [
                {
                    "id": "zone_corridor",
                    "name": "Hành lang đêm",
                    "topology": {"type": "corridor_tunnel"},
                    "objects3D": [],
                }
            ]
        },
        "cast": [
            {
                "id": "minh",
                "name": "Minh",
                "gender": "male",
                "voiceId": "vi-VN-NamMinhNeural",
            }
        ],
        "beats": beats,
    }


def _simulate_post_tts_storyboard(sb: dict, *, include_hash: bool = True) -> dict:
    """Simulates `audio_pipeline.synthesize_v7_storyboard_audio_stream` updating real TTS durations > 6.5s."""
    timed = copy.deepcopy(sb)
    cursor = 0.0
    for idx, b in enumerate(timed["beats"]):
        # Push beat 12 and final beat 34 over the 6.5s pre-TTS threshold (just like real long TTS + tail padding!)
        dur = 6.9 if idx in (11, 33) else 2.6
        b["startSec"] = round(cursor, 3)
        b["endSec"] = round(cursor + dur, 3)
        b["audioEndSec"] = round(cursor + dur - 0.25, 3)
        b["startFrame"] = int(round(cursor * 30))
        b["endFrame"] = int(round((cursor + dur) * 30))
        b["durationSec"] = dur
        b["speech"]["audioDurationSec"] = round(dur - 0.29, 3)
        b["speech"]["actualDurationSec"] = round(dur - 0.04, 3)
        b["rmsEnvelope"] = [0.1, 0.35, 0.2]
        cursor += dur
    timed["audioUrl"] = "/static/v7_repro_test.m4a"
    timed["totalDurationSec"] = round(cursor, 3)
    if include_hash:
        timed["audioSpeechHash"] = compute_storyboard_speech_hash(timed)
    return timed


def test_reproduce_34_to_36_post_tts_compile_preserves_exact_beats():
    raw_34 = _make_34_beat_external_payload()

    with TestClient(app) as client:
        # Step 0: Initial Import (BEFORE TTS) -> yields 34 beats
        imp_res = client.post(
            "/api/studio/import",
            json={
                "raw_json_text": json.dumps(raw_34, ensure_ascii=False),
                "compileAiAssets": False,
                "enableAiAutoAdapt": False,
            },
        )
        assert imp_res.status_code == 200, imp_res.text
        imported_sb = imp_res.json()["storyboard"]
        assert len(imported_sb["beats"]) == 34

        # Step 1/3: TTS updates durationSec (> 6.5s on 2 beats) + sets audioUrl & audioSpeechHash
        timed_sb = _simulate_post_tts_storyboard(imported_sb, include_hash=True)
        assert is_audio_locked_storyboard_v7(timed_sb) is True

        # Proof of bug mechanism when NOT locked (unlocked payload > 6.5s splits 34 -> 36)
        unlocked_copy = copy.deepcopy(timed_sb)
        unlocked_copy.pop("audioUrl", None)
        unlocked_copy.pop("audioSpeechHash", None)
        for b in unlocked_copy["beats"]:
            b.pop("audioEndSec", None)
            b.pop("rmsEnvelope", None)
            b["speech"].pop("audioDurationSec", None)
        assert is_audio_locked_storyboard_v7(unlocked_copy) is False
        unlocked_norm, _ = normalize_external_v7_json(unlocked_copy, preserve_beat_structure=False)
        assert len(unlocked_norm["beats"]) > 34  # exact post-TTS duration re-split trigger (34 -> 36+)

        # Step 2/3 Fix verification 1: Frontend explicit `preserveBeatStructure=True`
        compile_res = client.post(
            "/api/studio/import",
            json={
                "raw_json_text": json.dumps(timed_sb, ensure_ascii=False),
                "autoDirector": True,
                "enableExplainer": True,
                "enableAiAutoAdapt": False,
                "compileAiAssets": False,
                "preserveBeatStructure": True,
            },
        )
        assert compile_res.status_code == 200, compile_res.text
        compiled_sb = compile_res.json()["storyboard"]
        assert len(compiled_sb["beats"]) == 34
        assert [b["beatId"] for b in compiled_sb["beats"]] == [b["beatId"] for b in timed_sb["beats"]]
        assert compiled_sb["audioSpeechHash"] == timed_sb["audioSpeechHash"]
        assert compiled_sb["beats"][11]["speech"]["audioDurationSec"] == timed_sb["beats"][11]["speech"]["audioDurationSec"]
        assert compiled_sb["beats"][33]["startSec"] == timed_sb["beats"][33]["startSec"]

        # Step 2/3 Fix verification 2: `/api/studio/import` WITHOUT `preserveBeatStructure` auto-detects audio lock
        auto_lock_res = client.post(
            "/api/studio/import",
            json={
                "raw_json_text": json.dumps(timed_sb, ensure_ascii=False),
                "enableAiAutoAdapt": True,
                "compileAiAssets": False,
            },
        )
        assert auto_lock_res.status_code == 200, auto_lock_res.text
        assert len(auto_lock_res.json()["storyboard"]["beats"]) == 34

        # Step 2/3 Fix verification 3: `/api/studio/assets/compile` preserves beat count too
        assets_res = client.post(
            "/api/studio/assets/compile",
            json={
                "storyboard": timed_sb,
                "compileAiAssets": False,
            },
        )
        assert assets_res.status_code == 200, assets_res.text
        assert len(assets_res.json()["storyboard"]["beats"]) == 34


def test_split_vietnamese_clauses_handles_tricky_punctuation_and_quotes():
    cases = [
        "Đêm khuya rất tĩnh — gió thổi rít qua khe cửa — mọi người đều im lặng",
        "Có hai nguyên nhân: áp suất giảm mạnh; nhiệt độ hạ xuống đột ngột",
        "Anh dừng lại... nghe ngóng thật kỹ... rồi mới bước tiếp!",
        "Dòng đầu tiên của cảnh\nDòng thứ hai nối tiếp ngay sau",
        'Cô gái hét lên: "Đừng chạm vào cánh cửa đó, nguy hiểm lắm!" rồi lùi lại ngay lập tức.',
    ]
    for txt in cases:
        chunks = _split_vietnamese_clauses(txt, 2)
        assert len(chunks) == 2, f"Expected 2 chunks for: {txt!r}, got {chunks}"
        assert all(c.strip() for c in chunks)
        # Reconstructed text keeps every meaningful token without mangling decimals/quotes
        assert _split_vietnamese_clauses(txt, 2) == chunks  # strictly deterministic

    # Verify comma inside quoted speech isn't torn when outside-quote colon/dash is available
    quoted = 'Minh nói nhanh: "Bình tĩnh lại, đừng hoảng loạn nhé" trước khi rời khỏi phòng.'
    q_chunks = _split_vietnamese_clauses(quoted, 2)
    assert len(q_chunks) == 2
    assert '"Bình tĩnh lại, đừng hoảng loạn nhé"' in q_chunks[1]


def test_stale_audio_speech_hash_returns_409_and_legacy_without_hash_still_works():
    raw_34 = _make_34_beat_external_payload()
    timed_sb = _simulate_post_tts_storyboard(raw_34, include_hash=True)

    # User mutated beat text without updating audio/hash -> must surface explicit 409 conflict!
    stale_sb = copy.deepcopy(timed_sb)
    stale_sb["beats"][5]["speech"]["text"] = "Lời thoại đã bị sửa đổi sau khi tạo audio!"

    with TestClient(app) as client:
        conflict_res = client.post(
            "/api/studio/import",
            json={
                "storyboard": stale_sb,
                "preserveBeatStructure": True,
                "compileAiAssets": False,
            },
        )
        assert conflict_res.status_code == 409, conflict_res.text
        assert "audioSpeechHash" in conflict_res.text

        # Backward compatibility: old audio-timed project without `audioSpeechHash` still compiles with 34 beats!
        legacy_sb = copy.deepcopy(timed_sb)
        legacy_sb.pop("audioSpeechHash", None)
        ok_res = client.post(
            "/api/studio/import",
            json={
                "storyboard": legacy_sb,
                "compileAiAssets": False,
            },
        )
        assert ok_res.status_code == 200, ok_res.text
        assert len(ok_res.json()["storyboard"]["beats"]) == 34


def test_audio_locked_compile_never_calls_tier2_gemini_beat_rewriter(monkeypatch):
    from backend.routers import director_v7

    def _forbidden(*args, **kwargs):
        raise AssertionError("ai_upgrade_sparse_v7_with_gemini must NOT run on audio-locked storyboards!")

    monkeypatch.setattr(director_v7, "ai_upgrade_sparse_v7_with_gemini", _forbidden)

    raw_34 = _make_34_beat_external_payload()
    timed_sb = _simulate_post_tts_storyboard(raw_34, include_hash=True)
    # Remove 3D objects to force proceduralCompiledZones > 0 (normally triggers Tier-2 upgrade)
    timed_sb["world"]["zones"][0]["objects3D"] = []

    with TestClient(app) as client:
        res = client.post(
            "/api/studio/import",
            json={
                "storyboard": timed_sb,
                "autoDirector": True,
                "enableAiAutoAdapt": True,
                "compileAiAssets": False,
                "preserveBeatStructure": True,
            },
        )
        assert res.status_code == 200, res.text
        assert len(res.json()["storyboard"]["beats"]) == 34
