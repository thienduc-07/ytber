"""Comprehensive tests for Threads Reader Studio (scraper, planner, stickers, renderer, FastAPI routes)."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.main import app
from backend.threads_studio.fonts import pick_card_body_font_size, sanitize_display_text_for_ttf
from backend.threads_studio.paths import ASSETS_DIR, BGM_DIR, EMOTIONS, SFX_DIR, STICKERS_DIR
from backend.threads_studio.planner import (
    classify_emotion_local,
    normalize_vietnamese_for_tts,
    plan_threads_items,
)
from backend.threads_studio.renderer import render_threads_card_rgba
from backend.threads_studio.scraper import (
    filter_and_rank_comments,
    get_demo_mock_thread,
    is_spam_or_trivial_comment,
    normalize_threads_url,
    parse_manual_threads_input,
)
from backend.threads_studio.stickers_manager import (
    auto_sticker_outline,
    ensure_default_starter_assets,
    resolve_sticker_for_emotion,
)
from backend.threads_studio.schemas import ThreadsItem

client = TestClient(app)


def test_normalize_threads_url_and_spam_filter():
    u1 = normalize_threads_url("https://www.threads.com/@user.vn/post/C9Abc123/?xmt=xyz123")
    assert u1 == "https://www.threads.net/@user.vn/post/C9Abc123"

    assert is_spam_or_trivial_comment("@ban_be @anh_em") is True
    assert is_spam_or_trivial_comment("Mua ngay https://s.shopee.vn/deal-hot") is True
    assert is_spam_or_trivial_comment("ok") is True
    assert is_spam_or_trivial_comment("+1") is True
    assert is_spam_or_trivial_comment("Này hợp lý ghê nha mn ơi 😂", like_count=10) is False

    op_name = "chu_thot"
    raw = [
        ThreadsItem(id="1", username="a", displayName="A", displayText="@tag_ai_do", likeCount=999),
        ThreadsItem(id="2", username="b", displayName="B", displayText="Nghe xong mà cười xỉu luôn trời ơi 😂", likeCount=250),
        ThreadsItem(id="3", username="chu_thot", displayName="OP", displayText="Đúng rồi đó bạn ơi tui cũng bất ngờ ghê", likeCount=80, parentCommentId="2"),
    ]
    kept = filter_and_rank_comments(raw, op_username=op_name, max_comments=5)
    assert [c.id for c in kept] == ["2", "3"]
    assert kept[1].isAuthorReply is True
    assert kept[1].role == "reply"


def test_vietnamese_tts_normalization_preserves_display_and_expands_slang():
    original = "Mỗi tháng bay 2,5 triệu ko hiểu sao luôn mn vs ny 😭 55k"
    tts = normalize_vietnamese_for_tts(original)
    assert "hai phẩy năm" in tts
    assert "không" in tts
    assert "mọi người" in tts
    assert "với" in tts
    assert "người yêu" in tts
    assert "55 nghìn" in tts
    assert "😭" not in tts
    # Ensure URL/emojis stripped smoothly from TTF card render string without errors
    card_clean = sanitize_display_text_for_ttf(original)
    assert "2,5 triệu" in card_clean


@pytest.mark.asyncio
async def test_planner_assigns_emotions_voices_and_alternates_non_adjacent_speakers():
    post = get_demo_mock_thread()
    planned, est_sec = await plan_threads_items(
        post,
        max_comments=6,
        target_duration_sec=50,
        sticker_resolver=resolve_sticker_for_emotion,
    )
    assert est_sec > 15.0
    assert planned.op.voiceProfile.voiceId == "vi-VN-HoaiMyNeural"
    assert planned.op.stickerPath and Path(planned.op.stickerPath).is_file()

    non_author_comments = [c for c in planned.comments if not c.isAuthorReply]
    assert len(non_author_comments) >= 3
    for i in range(1, len(non_author_comments)):
        prev_vp = (non_author_comments[i - 1].voiceProfile.voiceId, non_author_comments[i - 1].voiceProfile.pitch)
        curr_vp = (non_author_comments[i].voiceProfile.voiceId, non_author_comments[i].voiceProfile.pitch)
        assert prev_vp != curr_vp


def test_emotion_classifier_handles_all_core_categories():
    assert classify_emotion_local("Cười xỉu luôn haha 😂") == "laugh"
    assert classify_emotion_local("Trời ơi sốc tận óc 😱") == "shock"
    assert classify_emotion_local("Tức điên tiết vô lý cực kỳ 😡") == "angry"
    assert classify_emotion_local("Đọc mà thương bản thân buồn khóc 😭") == "sad"
    assert classify_emotion_local("Đáng yêu quá cảm ơn nhiều ❤️") == "love"
    assert classify_emotion_local("Ủa sao tại sao lại thế nhỉ 🤔?") == "thinking"


def test_starter_assets_and_sticker_white_outline_and_card_modes():
    ensure_default_starter_assets()
    for emo in EMOTIONS:
        emo_files = list((STICKERS_DIR / emo).glob("*.png"))
        assert len(emo_files) >= 1, f"Missing starter stickers for {emo}"

    assert (SFX_DIR / "pop.wav").is_file()
    assert (SFX_DIR / "boing.wav").is_file()
    assert (SFX_DIR / "whoosh.wav").is_file()
    assert (BGM_DIR / "warm_lofi.wav").is_file()

    # Check auto_sticker_outline produces pure white border around opaque sprite
    src = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(src).ellipse([12, 12, 52, 52], fill=(220, 40, 80, 255))
    outlined = auto_sticker_outline(src, stroke_px=8, add_shadow=True)
    assert outlined.width > src.width
    px_center = outlined.getpixel((outlined.width // 2, outlined.height // 2))
    assert px_center[3] > 200
    # Verify white outline ring pixels exist near sprite edge
    has_white = any(
        outlined.getpixel((x, outlined.height // 2))[:3] == (255, 255, 255)
        for x in range(outlined.width)
    )
    assert has_white

    # Verify both Light & Dark Threads cards render cleanly with Vietnamese diacritics
    demo = get_demo_mock_thread()
    dark_card = render_threads_card_rgba(demo.op, theme="dark")
    light_card = render_threads_card_rgba(demo.op, theme="light")
    assert dark_card.width == light_card.width > 800
    assert dark_card.mode == "RGBA"


def test_api_fetch_assets_upload_and_end_to_end_render(monkeypatch):
    # Force deterministic offline audio synthesis during fast CI test so zero external network dependency flakes
    monkeypatch.setenv("THREADS_DISABLE_MAC_SAY", "1")
    from backend.threads_studio import tts_sync

    async def _fast_offline_synth(text, voice, rate, pitch, out_mp3):
        return False, []

    monkeypatch.setattr(tts_sync, "_edge_tts_synthesize_single", _fast_offline_synth)

    # 1. Assets endpoint
    r_assets = client.get("/api/v1/threads/assets")
    assert r_assets.status_code == 200
    assets_data = r_assets.json()
    assert set(assets_data["stickersByEmotion"].keys()) == set(EMOTIONS)
    assert len(assets_data["bgmList"]) >= 3

    # 2. Sticker upload + auto 8px outline
    up_img = Image.new("RGBA", (80, 80), (0, 0, 0, 0))
    ImageDraw.Draw(up_img).rectangle([16, 16, 64, 64], fill=(250, 204, 21, 255))
    buf = io.BytesIO()
    up_img.save(buf, format="PNG")
    r_up = client.post(
        "/api/v1/threads/stickers/upload",
        data={"emotion": "laugh", "applyOutline": "true"},
        files={"file": ("pytest_custom.png", buf.getvalue(), "image/png")},
    )
    assert r_up.status_code == 200
    up_info = r_up.json()
    assert up_info["emotion"] == "laugh"
    assert up_info["url"].startswith("/api/v1/threads/stickers/file/laugh/")
    # Verify uploaded sticker can be fetched back
    r_st_file = client.get(up_info["url"])
    assert r_st_file.status_code == 200
    # Cleanup temporary test upload file so assets folder stays clean
    uploaded_path = STICKERS_DIR / "laugh" / up_info["filename"]
    if uploaded_path.exists():
        uploaded_path.unlink()

    # 3. Fetch Manual input fallback
    r_manual = client.post(
        "/api/v1/threads/fetch",
        json={
            "rawJsonOrText": (
                "@anh_tuan: Hôm nay Sài Gòn kẹt xe kinh khủng luôn mn ơi 😭\n"
                "@be_na: Tui đứng dưới nắng 45 phút mà ko nhích nổi 2,5 mét luôn 😂\n"
                "@anh_tuan: Thôi ghé mua ly trà đá ngồi đợi hết giờ cao điểm vậy."
            ),
            "maxComments": 4,
        },
    )
    assert r_manual.status_code == 200
    manual_post = r_manual.json()["post"]
    assert manual_post["source"] == "manual"
    assert len(manual_post["comments"]) == 2

    # 4. End-to-End 1-Click Render (manual 2-item subset -> fast full MP4 muxing check)
    r_job = client.post(
        "/api/v1/threads/render",
        json={
            "post": manual_post,
            "settings": {
                "theme": "light",
                "backgroundType": "gradient",
                "showSubtitles": True,
                "showSticker": True,
                "defaultWiggleStyle": "bounce_hop",
                "bgmId": "warm_lofi",
                "sfxEnabled": True,
            },
        },
    )
    assert r_job.status_code == 200
    job_id = r_job.json()["jobId"]

    final_job = None
    deadline = time.time() + 45.0
    while time.time() < deadline:
        res = client.get(f"/api/v1/threads/jobs/{job_id}")
        assert res.status_code == 200
        data = res.json()
        if data["status"] in ("done", "error"):
            final_job = data
            break
        time.sleep(0.35)

    assert final_job is not None, "Render job timed out"
    assert final_job["status"] == "done", f"Render failed: {final_job}"
    video_url = final_job["videoUrl"]
    assert video_url.startswith("/static/threads_") and video_url.endswith(".mp4")

    # Verify static serving works cleanly
    r_vid = client.get(video_url)
    assert r_vid.status_code == 200
    assert len(r_vid.content) > 10_000

    # Verify exact MP4 stream metadata via ffprobe
    mp4_path = Path("static") / Path(video_url).name
    assert mp4_path.is_file()
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        probe = json.loads(
            subprocess.check_output(
                [ffprobe, "-v", "quiet", "-print_format", "json", "-show_streams", "-show_format", str(mp4_path)],
                text=True,
            )
        )
        v_streams = [s for s in probe["streams"] if s["codec_type"] == "video"]
        a_streams = [s for s in probe["streams"] if s["codec_type"] == "audio"]
        assert len(v_streams) == 1
        assert v_streams[0]["width"] == 1080
        assert v_streams[0]["height"] == 1920
        assert v_streams[0]["codec_name"] == "h264"
        assert len(a_streams) == 1
        assert a_streams[0]["codec_name"] == "aac"
        assert float(probe["format"]["duration"]) > 4.0
