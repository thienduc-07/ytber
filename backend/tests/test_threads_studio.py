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
    deadline = time.time() + 95.0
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

    # Verify exact MP4 stream metadata via ffprobe (V4 default: 9:16 1080x1920 YouTube Shorts!)
    mp4_path = Path("static") / Path(video_url).name
    assert mp4_path.is_file()
    try:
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
    finally:
        if mp4_path.exists():
            mp4_path.unlink()


def test_share_sjs_parsing_and_strict_dedupe_comments():
    from backend.threads_studio.scraper import (
        _extract_structured_thread_from_sjs_objects,
        dedupe_comments,
        normalize_fingerprint,
    )

    assert normalize_fingerprint("@ban_nho: Trời ơi, cười xỉu luôn 😂!!") == "trời ơi cười xỉu luôn"

    # Simulated Relay SJS JSON with containing_thread, reply_threads, AND excluded recommended_threads
    sjs_payload = [
        {
            "containing_thread": {
                "thread_items": [
                    {
                        "post": {
                            "pk": "op_999",
                            "code": "BAp8SSW8tt",
                            "user": {"username": "chutho_vn", "full_name": "Chủ Thớt VN", "is_verified": True},
                            "caption": {"text": "Bài viết gốc siêu cuốn hút tại Sài Gòn hôm nay!"},
                            "like_count": 500,
                        }
                    }
                ]
            },
            "reply_threads": [
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "c_101",
                                "user": {"username": "nguoi_doc_1", "full_name": "Lan Anh"},
                                "caption": {"text": "Nghe hợp lý quá trời luôn bạn ơi"},
                                "like_count": 45,
                            }
                        }
                    ]
                }
            ],
            "recommended_threads": [
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "rec_777",
                                "user": {"username": "spam_rec", "full_name": "Quảng Cáo"},
                                "caption": {"text": "Bài đề xuất lạc đề tuyệt đối không được lấy vào"},
                                "like_count": 9999,
                            }
                        }
                    ]
                }
            ],
        }
    ]

    op_raw, reply_raws = _extract_structured_thread_from_sjs_objects(sjs_payload, target_shortcode="BAp8SSW8tt")
    assert op_raw is not None and op_raw["id"] == "op_999"
    assert len(reply_raws) == 1 and reply_raws[0]["id"] == "c_101"

    # Multi-layer dedupe_comments: strips UI noise, OP clones, duplicate IDs, and fuzzy text repeats
    op_item = ThreadsItem(
        id="op_999",
        role="op",
        username="chutho_vn",
        displayName="Chủ Thớt VN",
        displayText="Bài viết gốc siêu cuốn hút tại Sài Gòn hôm nay!",
    )
    noisy_comments = [
        ThreadsItem(id="ui1", username="x", displayName="X", displayText="Xem bản dịch"),
        ThreadsItem(id="ui2", username="x", displayName="X", displayText="Trả lời"),
        ThreadsItem(id="op_clone_id", username="chutho_vn", displayName="OP", displayText="Bài viết gốc siêu cuốn hút tại Sài Gòn hôm nay!"),
        ThreadsItem(id="op_999", username="chutho_vn", displayName="OP", displayText="Khác text chút nhưng trùng ID OP"),
        ThreadsItem(id="c_101", username="lan_anh", displayName="Lan Anh", displayText="Nghe hợp lý quá trời luôn bạn ơi", likeCount=12),
        ThreadsItem(id="c_101", username="lan_anh", displayName="Lan Anh", displayText="Nghe hợp lý quá trời luôn bạn ơi", likeCount=88, avatarUrl="https://example.com/a.jpg"),
        ThreadsItem(id="c_dup_fuzzy", username="nguoi_khac", displayName="Người Khác", displayText="@lan_anh Nghe hợp lý quá trời luôn bạn ơi 😂"),
        ThreadsItem(id="c_unique_2", username="tuan_minh", displayName="Tuấn Minh", displayText="Tui đồng ý hoàn toàn với quan điểm này nha!", likeCount=30),
    ]
    deduped = dedupe_comments(op_item, noisy_comments)
    assert [c.id for c in deduped] == ["c_101", "c_unique_2"]
    assert deduped[0].likeCount == 88  # Kept richer entry on ID collision


def test_background_video_and_sticker_batch_upload_delete():
    from backend.threads_studio.paths import BACKGROUNDS_DIR

    # Generate tiny valid 0.5s MP4 in memory via ffmpeg for upload test
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    tmp_bg = Path("data/threads_studio/pytest_upload_bg.mp4")
    tmp_bg.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=#22c55e:s=360x640:d=0.5:r=15", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(tmp_bg)],
        check=True,
    )
    bg_bytes = tmp_bg.read_bytes()
    tmp_bg.unlink()

    r_up_bg = client.post(
        "/api/v1/threads/backgrounds/upload",
        data={"name": "Pytest Minecraft Clip", "category": "minecraft"},
        files={"file": ("mc_clip.mp4", bg_bytes, "video/mp4")},
    )
    assert r_up_bg.status_code == 200
    bg_info = r_up_bg.json()
    assert bg_info["category"] == "minecraft"
    assert bg_info["isCustom"] is True
    assert (BACKGROUNDS_DIR / bg_info["filename"]).is_file()
    if bg_info.get("thumbnailUrl"):
        assert client.get(bg_info["thumbnailUrl"]).status_code == 200

    # Delete custom background
    r_del_bg = client.delete(f"/api/v1/threads/backgrounds/{bg_info['filename']}")
    assert r_del_bg.status_code == 200
    assert not (BACKGROUNDS_DIR / bg_info["filename"]).exists()

    # Batch sticker upload + delete
    up_img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(up_img).ellipse([8, 8, 56, 56], fill=(56, 189, 248, 255))
    buf = io.BytesIO()
    up_img.save(buf, format="PNG")
    r_batch = client.post(
        "/api/v1/threads/stickers/upload-batch",
        data={"emotion": "shock", "applyOutline": "true"},
        files=[
            ("files", ("batch_a.png", buf.getvalue(), "image/png")),
            ("files", ("batch_b.png", buf.getvalue(), "image/png")),
        ],
    )
    assert r_batch.status_code == 200
    items = r_batch.json()
    assert len(items) == 2
    for st in items:
        r_del_st = client.delete(f"/api/v1/threads/stickers/{st['emotion']}/{st['filename']}")
        assert r_del_st.status_code == 200


def test_sticker_auto_free_space_zero_overlap_and_custom_coords():
    from backend.threads_studio.renderer import (
        HEIGHT,
        SAFE_BOTTOM,
        SAFE_LEFT,
        SAFE_RIGHT,
        SAFE_TOP,
        WIDTH,
        _rect_intersection_area,
        resolve_sticker_center_in_free_space,
    )

    safe_rect = (SAFE_LEFT, SAFE_TOP, SAFE_RIGHT, SAFE_BOTTOM)
    pinned_rect = (60, 206, 940, 420)
    card_rect = (60, 460, 940, 1020)
    subtitle_rect = (90, 1412, 910, 1508)
    obstacles = [card_rect, pinned_rect, subtitle_rect]

    sw, sh = 180, 180
    for beat_idx in range(4):
        cx, cy = resolve_sticker_center_in_free_space(
            zone="auto_free_space",
            sticker_w=sw,
            sticker_h=sh,
            safe_rect=safe_rect,
            card_rect=card_rect,
            obstacle_rects=obstacles,
            beat_idx=beat_idx,
        )
        s_rect = (cx - sw // 2, cy - sh // 2, cx + sw // 2, cy + sh // 2)
        assert s_rect[0] >= SAFE_LEFT and s_rect[2] <= SAFE_RIGHT
        assert s_rect[1] >= SAFE_TOP and s_rect[3] <= SAFE_BOTTOM
        for ob in obstacles:
            assert _rect_intersection_area(s_rect, ob) == 0, f"Sticker {s_rect} overlapped obstacle {ob}"

    # Verify custom (xNorm, yNorm)
    cx_c, cy_c = resolve_sticker_center_in_free_space(
        zone="custom",
        sticker_w=160,
        sticker_h=160,
        safe_rect=safe_rect,
        card_rect=card_rect,
        obstacle_rects=obstacles,
        custom_x_norm=0.25,
        custom_y_norm=0.72,
    )
    assert abs(cx_c - int(round(0.25 * WIDTH))) <= 5
    assert abs(cy_c - int(round(0.72 * HEIGHT))) <= 5


def test_dual_tts_tags_and_capcut_postprocess_timestamp_remap(monkeypatch, tmp_path):
    import numpy as np
    from backend.threads_studio.audio_postprocess import (
        SAMPLE_RATE,
        postprocess_tts_audio,
        write_stereo_wav,
    )
    from backend.threads_studio.schemas import WordTiming
    from backend.threads_studio.tts_sync import parse_edge_tts_tagged_segments, prepare_tts_input_text

    tagged = "[shock] Trờiii ơi sốc quáaa! [whisper] Thật sự luôn đó."
    # Edge-TTS strips [tag] + collapses elongation; ElevenLabs v3 preserves both!
    edge_in = prepare_tts_input_text(tagged, "edge_tts_expressive")
    el_in = prepare_tts_input_text(tagged, "elevenlabs_v3")
    assert "[shock]" not in edge_in and "[whisper]" not in edge_in
    assert "quáaa" not in edge_in and "Trờiii" not in edge_in
    assert "[shock]" in el_in and "[whisper]" in el_in and "quáaa" in el_in

    segs = parse_edge_tts_tagged_segments(tagged)
    assert len(segs) == 2
    assert segs[0]["tag"] == "shock" and segs[1]["tag"] == "whisper"

    # Build synthetic WAV: 150ms lead silence + 400ms tone ("xin") + 700ms pause + 400ms tone ("chào") + 300ms tail silence
    sr = SAMPLE_RATE
    t_tone = np.linspace(0, 0.4, int(0.4 * sr), endpoint=False)
    speech_burst = np.stack([0.25 * np.sin(2 * np.pi * 240 * t_tone)] * 2, axis=-1).astype(np.float32)
    pcm = np.concatenate([
        np.zeros((int(0.15 * sr), 2), dtype=np.float32),
        speech_burst,
        np.zeros((int(0.70 * sr), 2), dtype=np.float32),
        speech_burst,
        np.zeros((int(0.30 * sr), 2), dtype=np.float32),
    ])
    raw_wav = tmp_path / "raw_capcut.wav"
    final_wav = tmp_path / "final_capcut.wav"
    write_stereo_wav(raw_wav, pcm, sr=sr)

    raw_timings = [
        WordTiming(word="xin", startMs=150, endMs=550),
        WordTiming(word="chào", startMs=1250, endMs=1650),
    ]
    final_ms, final_timings, peaks = postprocess_tts_audio(
        raw_wav=raw_wav,
        final_wav=final_wav,
        word_timings=raw_timings,
        smart_trim=True,
        post_speed=1.10,
        work_dir=tmp_path,
    )
    assert len(final_timings) == 2
    assert final_timings[0].word == "xin"
    assert final_timings[1].word == "chào"
    # Verify compression + speed reduced ~1950ms total cleanly (< 1200ms) while preserving all words inside bounds
    assert 650 <= final_ms < 1200
    assert 0 <= final_timings[0].startMs < final_timings[0].endMs < final_timings[1].startMs
    assert final_timings[1].endMs <= final_ms
    assert len(peaks) >= 16

    # Also test /api/v1/threads/preview-tts endpoint
    monkeypatch.setenv("THREADS_DISABLE_MAC_SAY", "1")
    from backend.threads_studio import tts_sync

    async def _offline_stub(text, voice, rate, pitch, out_mp3):
        return False, []

    monkeypatch.setattr(tts_sync, "_edge_tts_synthesize_single", _offline_stub)
    r_pv = client.post(
        "/api/v1/threads/preview-tts",
        json={
            "item": {
                "id": "pv_1",
                "role": "comment",
                "username": "test",
                "displayName": "Tuấn",
                "displayText": "Cười xỉu luôn bạn ơi 😂",
                "ttsText": "[chuckles] Cười xỉu luôn bạn ơi!",
            },
            "ttsConfig": {"provider": "edge_tts_expressive", "postSpeed": 1.12, "smartTrimSilence": True},
        },
    )
    assert r_pv.status_code == 200
    pv = r_pv.json()
    assert "[chuckles]" not in pv["effectiveText"]
    assert pv["durationMs"] > 200
    assert len(pv["waveformPeaks"]) >= 16
    assert client.get(pv["audioUrl"]).status_code == 200


# ===========================================================================
# V4 VIRAL SHORTS EDITION COMPREHENSIVE TESTS
# ===========================================================================


def test_v4_16_9_landscape_render_and_hide_thread_id_no_connector(monkeypatch):
    from backend.threads_studio import tts_sync
    from backend.threads_studio.renderer import render_pinned_op_header, resolve_card_display_name

    # Verify handle-like names are safely anonymized when hide_thread_id=True
    handle_item = ThreadsItem(
        id="h1", role="comment", username="linh_nhi98", displayName="linh_nhi98", displayText="Bình luận test"
    )
    name_hidden, is_anon = resolve_card_display_name(handle_item, hide_thread_id=True)
    assert is_anon is True
    assert "linh_nhi98" not in name_hidden
    assert name_hidden == "Bạn đọc ẩn danh"

    real_name_item = ThreadsItem(
        id="h2", role="op", username="minh.tran02", displayName="Minh Trần", displayText="Chủ đề test"
    )
    op_name_hidden, op_is_anon = resolve_card_display_name(real_name_item, hide_thread_id=True)
    assert op_is_anon is False
    assert op_name_hidden == "Minh Trần"
    assert render_pinned_op_header(real_name_item, theme="dark", width=920, hide_thread_id=True) is not None

    # Verify explicit 16:9 aspectRatio renders 1920x1080 MP4 cleanly
    monkeypatch.setenv("THREADS_DISABLE_MAC_SAY", "1")

    async def _fast_stub(text, voice, rate, pitch, out_mp3):
        return False, []

    monkeypatch.setattr(tts_sync, "_edge_tts_synthesize_single", _fast_stub)

    r_fetch = client.post(
        "/api/v1/threads/fetch",
        json={
            "rawJsonOrText": (
                "@minh_tran02: Trải nghiệm đi làm ngày đầu tiên của mọi người thế nào?\n"
                "@linh_nhi98: Tui bấm nhầm nút gửi mail cho toàn công ty luôn mn ơi 😂"
            ),
            "maxComments": 2,
        },
    )
    assert r_fetch.status_code == 200
    post_data = r_fetch.json()["post"]

    r_job = client.post(
        "/api/v1/threads/render",
        json={
            "post": post_data,
            "settings": {
                "aspectRatio": "16:9",
                "hideThreadId": True,
                "enableTopicHook": True,
                "enableTvStaticOutro": True,
                "enableReactionPunchlines": True,
                "backgroundType": "gradient",
                "bgmId": "warm_lofi",
            },
        },
    )
    assert r_job.status_code == 200
    job_id = r_job.json()["jobId"]
    final_job = None
    deadline = time.time() + 95.0
    while time.time() < deadline:
        res = client.get(f"/api/v1/threads/jobs/{job_id}")
        data = res.json()
        if data["status"] in ("done", "error"):
            final_job = data
            break
        time.sleep(0.35)

    assert final_job is not None and final_job["status"] == "done", f"16:9 render failed: {final_job}"
    mp4_path = Path("static") / Path(final_job["videoUrl"]).name
    try:
        assert mp4_path.is_file()
        ffprobe = shutil.which("ffprobe")
        if ffprobe:
            probe = json.loads(
                subprocess.check_output(
                    [ffprobe, "-v", "quiet", "-print_format", "json", "-show_streams", str(mp4_path)],
                    text=True,
                )
            )
            v_streams = [s for s in probe["streams"] if s["codec_type"] == "video"]
            assert v_streams[0]["width"] == 1920
            assert v_streams[0]["height"] == 1080
    finally:
        if mp4_path.exists():
            mp4_path.unlink()


def test_v4_strict_sjs_op_locking_and_zero_recommended_leak():
    from backend.threads_studio.scraper import _extract_structured_thread_from_sjs_objects

    # Multi-item containing_thread + foreign bundle + recommended_threads/related_posts/explore traps
    sjs_payload = [
        {
            "containing_thread": {
                "thread_items": [
                    {
                        "post": {
                            "pk": "parent_000",
                            "code": "PARENT_BEFORE_OP",
                            "user": {"username": "parent_user", "full_name": "Parent User"},
                            "caption": {"text": "Bài cha phía trước không phải link mục tiêu"},
                        }
                    },
                    {
                        "post": {
                            "pk": "op_target_777",
                            "code": "TARGET_OP_777",
                            "user": {"username": "chu_thot_chinh_chu", "full_name": "Chủ Thớt Chính Chủ"},
                            "caption": {"text": "Đây là bài gốc chính chủ khớp đúng shortcode mục tiêu!"},
                            "like_count": 5200,
                        }
                    },
                ]
            },
            "reply_threads": [
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "rep_real_1",
                                "code": "REP1",
                                "user": {"username": "nguoi_binh_luan_1", "full_name": "Người Thật 1"},
                                "caption": {"text": "Bình luận thật số 1 nằm đúng trong bài chính chủ!"},
                                "like_count": 320,
                            }
                        }
                    ]
                },
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "rep_real_2",
                                "code": "REP2",
                                "user": {"username": "nguoi_binh_luan_2", "full_name": "Người Thật 2"},
                                "caption": {"text": "Bình luận thật số 2 chuẩn không trượt phát nào!"},
                                "like_count": 190,
                            }
                        }
                    ]
                },
            ],
            "recommended_threads": [
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "rec_fake_1",
                                "code": "REC1",
                                "user": {"username": "stranger_rec", "full_name": "Bài Đề Xuất"},
                                "caption": {"text": "Bình luận lạ từ mục recommended_threads cấm lọt!"},
                            }
                        }
                    ]
                }
            ],
            "related_posts": [
                {
                    "post": {
                        "pk": "rel_fake_1",
                        "code": "REL1",
                        "user": {"username": "stranger_rel", "full_name": "Bài Liên Quan"},
                        "caption": {"text": "Bài liên quan từ related_posts cấm lọt!"},
                    }
                }
            ],
        },
        # Unrelated foreign thread object in same HTML script list
        {
            "containing_thread": {
                "thread_items": [
                    {
                        "post": {
                            "pk": "foreign_op_999",
                            "code": "OTHER_POST_999",
                            "user": {"username": "foreign_author", "full_name": "Người Lạ"},
                            "caption": {"text": "Bài viết khác không liên quan gì hết"},
                        }
                    }
                ]
            },
            "reply_threads": [
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "foreign_rep_999",
                                "code": "FREP999",
                                "user": {"username": "foreign_commenter", "full_name": "Comment Lạ"},
                                "caption": {"text": "Comment thuộc bài khác tuyệt đối không được nhảy vào!"},
                            }
                        }
                    ]
                }
            ],
        },
    ]

    op_raw, comments_raw = _extract_structured_thread_from_sjs_objects(
        sjs_payload, target_shortcode="TARGET_OP_777"
    )
    assert op_raw is not None
    assert op_raw["code"] == "TARGET_OP_777"
    assert op_raw["username"] == "chu_thot_chinh_chu"

    comment_ids = {c["id"] for c in comments_raw}
    assert comment_ids == {"rep_real_1", "rep_real_2"}
    assert "rec_fake_1" not in comment_ids
    assert "rel_fake_1" not in comment_ids
    assert "foreign_rep_999" not in comment_ids
    assert "parent_000" not in comment_ids


def test_v4_comment_pool_delete_reroll_and_fetch_more_zero_duplicates(monkeypatch):
    from backend.threads_studio import scraper
    from backend.threads_studio.schemas import ThreadsPostData

    # 1. Mock fetch returns active `comments` AND reserve `commentPool` with zero overlap
    r_demo = client.post("/api/v1/threads/fetch", json={"useMock": True, "maxComments": 5})
    assert r_demo.status_code == 200
    demo_post = r_demo.json()["post"]
    assert demo_post["resolvedUrl"].startswith("https://www.threads.net/")
    assert len(demo_post["comments"]) == 5
    assert len(demo_post["commentPool"]) >= 3
    active_ids = {c["id"] for c in demo_post["comments"]}
    pool_ids = {c["id"] for c in demo_post["commentPool"]}
    assert active_ids.isdisjoint(pool_ids)

    # 2. Test `/api/v1/threads/fetch-more` excludes existingIds, excludedIds, and near-duplicate text (>= 0.85)
    async def _fake_deep_scrape(url: str, scroll_rounds: int = 8):
        op = ThreadsItem(id="op_x", role="op", username="chu_thot", displayName="Chủ Thớt", displayText="Bài gốc")
        scraped_comments = [
            ThreadsItem(id="c_old_1", username="u1", displayName="U1", displayText="Comment cũ đã có rồi nè bạn ơi", likeCount=200),
            ThreadsItem(id="c_del_1", username="u2", displayName="U2", displayText="Comment này đã bị người dùng xóa bỏ", likeCount=180),
            ThreadsItem(id="c_near_dup", username="u3", displayName="U3", displayText="Comment cũ đã có rồi nè bạn ơi!", likeCount=160),
            ThreadsItem(id="c_fresh_1", username="u4", displayName="Tân Binh 1", displayText="Bình luận mới tinh chưa từng xuất hiện trên video!", likeCount=140),
            ThreadsItem(id="c_fresh_2", username="u5", displayName="Tân Binh 2", displayText="Thêm một bình luận hoàn toàn khác biệt nữa nè!", likeCount=120),
        ]
        return ThreadsPostData(url=url, resolvedUrl=url, source="playwright", op=op, comments=scraped_comments), []

    monkeypatch.setattr(scraper, "_scrape_with_playwright", _fake_deep_scrape)

    r_more = client.post(
        "/api/v1/threads/fetch-more",
        json={
            "url": "https://www.threads.net/@chu_thot/post/ABC123",
            "existingIds": ["c_old_1"],
            "excludedIds": ["c_del_1"],
            "existingFingerprints": ["comment cũ đã có rồi nè bạn ơi"],
            "excludedFingerprints": ["comment này đã bị người dùng xóa bỏ"],
            "limit": 5,
        },
    )
    assert r_more.status_code == 200
    more_data = r_more.json()
    new_ids = [c["id"] for c in more_data["newComments"]]
    assert new_ids == ["c_fresh_1", "c_fresh_2"]
    assert all(c["ttsText"] for c in more_data["newComments"])


def test_v4_extended_slang_normalization_and_custom_dictionary():
    txt = "Mn ơi ngta nói ko đc vô wc trg lp vì thg kia cầm d.a.o và ch.ết đứng, t vs m sao z =)))"
    out = normalize_vietnamese_for_tts(txt, extra_dict={"hcmc": "thành phố hồ chí minh"})
    assert "mọi người" in out.lower()
    assert "người ta" in out.lower()
    assert "không" in out.lower()
    assert "được" in out.lower()
    assert "nhà vệ sinh" in out.lower()
    assert "trong" in out.lower()
    assert "lớp" in out.lower()
    assert "thằng" in out.lower()
    assert "dao" in out.lower()
    assert "chết" in out.lower()
    assert "tao" in out.lower()  # Contextual `t` -> `tao` due to `m`/`thg`
    assert "sao vậy" in out.lower()
    assert "[chuckles]" in out.lower()

    # Verify `/api/v1/threads/normalize-text` endpoint honors user customPronunciationDict
    r_norm = client.post(
        "/api/v1/threads/normalize-text",
        json={
            "text": "T đang ở hcmc đi làm ở cty ko kịp ăn trưa",
            "customPronunciationDict": {"hcmc": "thành phố hồ chí minh", "cty": "công ty phần mềm"},
            "autoProsodyTags": False,
        },
    )
    assert r_norm.status_code == 200
    norm_tts = r_norm.json()["ttsText"].lower()
    assert "thành phố hồ chí minh" in norm_tts
    assert "công ty phần mềm" in norm_tts
    assert "tui" in norm_tts  # Non-hostile context -> `tui`


def test_v4_post_speech_kinetic_meme_timing_and_styles():
    from backend.threads_studio.reactions_manager import list_reaction_assets
    from backend.threads_studio.renderer import (
        PreparedReactionCutaway,
        compute_reaction_window,
        get_frame_layout,
        render_kinetic_meme_cutaway_frame,
    )

    # 1. Starter pack has at least 8 rich illustrated memes
    reactions = list_reaction_assets()
    assert len(reactions) >= 8

    # 2. Strict post-speech timing invariant: r_start ALWAYS > speech_end
    speech_end = 4.25
    r_start, r_end = compute_reaction_window(speech_end, 1.8)
    assert r_start > speech_end
    assert 1.2 <= (r_end - r_start) <= 2.8

    # 3. All 4 kinetic meme styles render cleanly across entry / body / exit frames on 9:16
    layout = get_frame_layout("9:16")
    sample_img = Image.new("RGBA", (640, 460), (240, 180, 40, 255))
    for style in ("kinetic_slam", "zoom_shake", "comic_burst", "vhs_glitch"):
        rc = PreparedReactionCutaway(
            start_sec=r_start,
            end_sec=r_end,
            duration_sec=1.6,
            emotion="shock",
            sfx_id="vine_boom.wav",
            asset_path=None,
            asset_type="image",
            use_asset_audio=False,
            frames=[sample_img],
            meme_style=style,
        )
        for t_r in (0.02, 0.12, 0.75, 1.54):
            frame = Image.new("RGBA", (layout.frame_w, layout.frame_h), (20, 24, 34, 255))
            render_kinetic_meme_cutaway_frame(frame, rc, t_react=t_r, video_caps={}, layout=layout)
            assert frame.size == (1080, 1920)


def test_v4_adam_voice_elevenlabs_preset_and_free_mastering_chain(tmp_path):
    import numpy as np
    from backend.threads_studio.audio_postprocess import (
        SAMPLE_RATE,
        apply_post_speed_and_master_eq,
        build_persona_eq_filters,
        write_stereo_wav,
    )
    from backend.threads_studio.planner import ADAM_ELEVEN_PROFILE, ADAM_FREE_PROFILE, ALL_VOICE_PERSONAS
    from backend.threads_studio.schemas import ADAM_ELEVEN_VOICE_ID, TTSEngineConfig, WordTiming
    from backend.threads_studio.tts_sync import build_elevenlabs_payload, parse_edge_tts_tagged_segments

    # 1. Verify Adam presets & 10+ Persona catalog
    assert len(ALL_VOICE_PERSONAS) >= 10
    assert ADAM_ELEVEN_VOICE_ID == "pNInz6obpgDQGcFmaJgB"
    assert ADAM_ELEVEN_PROFILE.voiceId == "pNInz6obpgDQGcFmaJgB"
    assert ADAM_FREE_PROFILE.personaId == "adam_viral_free"
    assert ADAM_FREE_PROFILE.eqPreset == "adam_narrator"

    # 2. Verify ElevenLabs Adam payload settings for both v3 & multilingual_v2
    p_v2 = build_elevenlabs_payload(
        "Cứ tưởng bình thường ai ngờ sốc thật!",
        ADAM_ELEVEN_VOICE_ID,
        TTSEngineConfig(provider="elevenlabs_v3", elevenModelId="eleven_multilingual_v2"),
    )
    assert p_v2["voice_settings"]["stability"] == 0.35
    assert p_v2["voice_settings"]["similarity_boost"] == 0.80
    assert p_v2["voice_settings"]["style"] == 0.68
    assert p_v2["voice_settings"]["use_speaker_boost"] is True

    p_v3 = build_elevenlabs_payload(
        "[shock] Quá ảo luôn!",
        ADAM_ELEVEN_VOICE_ID,
        TTSEngineConfig(provider="elevenlabs_v3", elevenModelId="eleven_v3", stabilityMode="creative"),
    )
    assert p_v3["voice_settings"]["stability"] == 0.0
    assert p_v3["voice_settings"]["use_speaker_boost"] is True

    # 3. Verify Expressive Drama Chunker inserts pivot pause >= 150ms before Vietnamese twist cues
    segs = parse_edge_tts_tagged_segments(
        "Mọi người cứ tưởng hôm đó đi chơi rất vui, ai ngờ về nhà lại gặp cảnh bất ngờ cực mạnh!",
        base_rate="+2%",
        base_pitch="-4Hz",
        dramatic_pacing=True,
        is_adam=True,
    )
    assert len(segs) >= 2
    assert any(int(s.get("pauseBeforeMs") or 0) >= 180 for s in segs[1:])

    # 4. Verify `adam_narrator` studio EQ + compressor chain executes cleanly via FFmpeg
    filters = build_persona_eq_filters(eq_preset="adam_narrator", pitch_factor=0.92, post_speed=1.06)
    f_joined = ",".join(filters)
    assert "highpass=f=70" in f_joined
    assert "equalizer=f=120" in f_joined
    assert "equalizer=f=3200" in f_joined
    assert "acompressor=" in f_joined
    assert "asetrate=" in f_joined

    t = np.linspace(0.0, 0.5, int(0.5 * SAMPLE_RATE), endpoint=False)
    sig = (0.22 * np.sin(2.0 * np.pi * 165.0 * t)).astype(np.float32)
    in_wav = tmp_path / "adam_in.wav"
    out_wav = tmp_path / "adam_out.wav"
    write_stereo_wav(in_wav, np.stack([sig, sig], axis=-1), sr=SAMPLE_RATE)
    ms_out, _ = apply_post_speed_and_master_eq(
        in_wav=in_wav,
        out_wav=out_wav,
        word_timings=[WordTiming(word="test", startMs=0, endMs=450)],
        post_speed=1.06,
        eq_preset="adam_narrator",
        pitch_factor=0.92,
    )
    assert out_wav.is_file() and out_wav.stat().st_size > 4000
    assert 350 <= ms_out <= 550


def test_v4_health_and_youtube_search_mock(monkeypatch):
    from backend.threads_studio.schemas import YouTubeBgSearchResult
    from backend.routers import threads as threads_router

    r_h = client.get("/api/v1/threads/health")
    assert r_h.status_code == 200
    hd = r_h.json()
    assert "playwrightInstalled" in hd
    assert "ffmpegReady" in hd
    assert "installCommand" in hd

    def _fake_yt_search(query: str = "", limit: int = 8):
        return [
            YouTubeBgSearchResult(
                videoId="mc_vid_001",
                title="Minecraft Parkour No Copyright 4K Gameplay",
                channel="ParkourHub",
                durationSec=240.0,
                thumbnailUrl="https://i.ytimg.com/vi/mc_vid_001/hqdefault.jpg",
                url="https://www.youtube.com/watch?v=mc_vid_001",
            )
        ]

    monkeypatch.setattr(threads_router, "search_youtube_parkour", _fake_yt_search)
    r_yt = client.get("/api/v1/threads/backgrounds/youtube-search?q=minecraft+parkour&limit=4")
    assert r_yt.status_code == 200
    arr = r_yt.json()
    assert len(arr) == 1
    assert arr[0]["videoId"] == "mc_vid_001"


# ---------------------------------------------------------------------------
# V5 Catchy Viral Edition + Watermark Dashboard Tests
# ---------------------------------------------------------------------------


def test_v5_global_json_exception_handler_no_plain_text(monkeypatch):
    """Ensure `/api/*` routes NEVER return plain-text 'Internal Server Error' (zero Unexpected token 'I')."""
    from fastapi.testclient import TestClient
    from backend.main import app as main_app
    from backend.routers import threads as threads_router

    def _boom():
        raise RuntimeError("simulated crash inside threads endpoint")

    monkeypatch.setattr(threads_router, "list_reaction_assets", _boom)

    no_raise_client = TestClient(main_app, raise_server_exceptions=False)
    resp = no_raise_client.get("/api/v1/threads/reactions")
    assert resp.status_code == 500
    assert "application/json" in resp.headers.get("content-type", "")
    payload = resp.json()
    assert "detail" in payload
    assert "simulated crash" in payload["detail"]
    assert payload.get("errorType") == "RuntimeError"


def test_v5_defaults_clean_pop_instant_hook_no_subtitles_fast_speed():
    from backend.threads_studio.schemas import ReactionPunchlineSpec, RenderSettings, TTSEngineConfig

    rs = RenderSettings()
    assert rs.aspectRatio == "9:16"
    assert rs.theme == "light"
    assert rs.hideThreadId is True
    assert rs.transitionStyle == "clean_pop"
    assert rs.outroStyle == "punch_out"
    assert rs.showSubtitles is False
    assert rs.showTopicHookIntro is False
    assert rs.enableTopicHook is False
    assert rs.enableTvStaticOutro is False
    assert rs.bgmId == "playful_arcade_bossa"

    tts_cfg = TTSEngineConfig()
    assert tts_cfg.postSpeed == 1.18

    rp = ReactionPunchlineSpec()
    assert rp.enabled is False
    assert rp.placement == "below_card"

    # Verify V5 playful BGM + laugh burst SFX are available in /assets
    r_assets = client.get("/api/v1/threads/assets")
    assert r_assets.status_code == 200
    data = r_assets.json()
    bgm_ids = {b["id"] for b in data["bgmList"]}
    sfx_files = {s["filename"] for s in data["sfxList"]}
    assert "playful_arcade_bossa" in bgm_ids
    assert "happy_lofi_bounce" in bgm_ids
    assert "laugh_burst.wav" in sfx_files


def test_v5_slang_elongation_address_days_and_english_phonetics():
    # 1. Address vs Time distinction
    addr_txt = "Quán Fuji Kitchen ở 10H Nguyễn Trãi và số 20A mở cửa lúc 10h30 từ t2 đến t6, nghỉ cn nha!"
    out_addr = normalize_vietnamese_for_tts(addr_txt).lower()
    assert "phu di" in out_addr and "kít chần" in out_addr
    assert "mười hát" in out_addr
    assert "hai mươi a" in out_addr
    assert "10 giờ 30" in out_addr
    assert "thứ hai" in out_addr and "thứ sáu" in out_addr and "chủ nhật" in out_addr

    # 2. Elongated letters + Gen-Z slang + English phonetics + `||` stripping
    slang_txt = (
        "Trơi ơi hqua mìn đi ăn combo free đẹppp quáaa luônnn ạa, nhma hnay hết hếc rồi zz, "
        "thiệccc nhiềuuuuu người hỏi wtf bcvl || Plot twist cực mạnh nhaaaa!"
    )
    out_slang = normalize_vietnamese_for_tts(slang_txt).lower()
    assert "||" not in out_slang
    assert "hôm qua" in out_slang
    assert "mình" in out_slang
    assert "com bô" in out_slang
    assert "phờ ri" in out_slang
    assert "đẹp" in out_slang and "đẹppp" not in out_slang
    assert "luôn" in out_slang and "luônnn" not in out_slang
    assert "ạa" not in out_slang
    assert "nhưng mà" in out_slang
    assert "hôm nay" in out_slang
    assert "thiệt" in out_slang and "thiệccc" not in out_slang
    assert "nhiều" in out_slang and "nhiềuuuuu" not in out_slang
    assert "cái quái gì vậy" in out_slang
    assert "buồn cười vãi" in out_slang
    assert "pờ lót tuýt" in out_slang
    assert "nhaaaa" not in out_slang


def test_v5_watermark_api_persistence_and_safe_zone_render():
    from backend.threads_studio.paths import WATERMARK_CONFIG_FILE
    from backend.threads_studio.renderer import get_watermark_coords, render_watermark_rgba
    from backend.threads_studio.schemas import WatermarkConfig

    had_existing = WATERMARK_CONFIG_FILE.is_file()
    original_bytes = WATERMARK_CONFIG_FILE.read_bytes() if had_existing else None
    try:
        # 1. PUT & GET persistence round-trip
        payload = {
            "enabled": True,
            "text": "@TestKenhViral",
            "position": "bottom_right",
            "opacity": 0.78,
            "fontSize": 32,
            "style": "glass_pill",
        }
        r_put = client.put("/api/v1/threads/watermark", json=payload)
        assert r_put.status_code == 200
        saved = r_put.json()
        assert saved["enabled"] is True
        assert saved["text"] == "@TestKenhViral"
        assert saved["style"] == "glass_pill"

        r_get = client.get("/api/v1/threads/watermark")
        assert r_get.status_code == 200
        assert r_get.json()["text"] == "@TestKenhViral"

        # 2. Both visual styles render valid RGBA layers
        wm_shadow = render_watermark_rgba(WatermarkConfig(enabled=True, text="@KenhA", style="clean_shadow"))
        wm_pill = render_watermark_rgba(WatermarkConfig(enabled=True, text="@KenhA", style="glass_pill"))
        assert wm_shadow is not None and wm_shadow.width > 40 and wm_shadow.height > 20
        assert wm_pill is not None and wm_pill.width > 40 and wm_pill.height > 20
        assert render_watermark_rgba(WatermarkConfig(enabled=False, text="@KenhA")) is None

        # 3. 9:16 Shorts Safe-Zone anchor checks across all 4 corners
        fw, fh = 1080, 1920
        ww, wh = wm_pill.size
        tl = get_watermark_coords("top_left", ww, wh, fw, fh)
        tr = get_watermark_coords("top_right", ww, wh, fw, fh)
        bl = get_watermark_coords("bottom_left", ww, wh, fw, fh)
        br = get_watermark_coords("bottom_right", ww, wh, fw, fh)

        assert tl == (48, 120)
        assert tr[1] == 120 and (fw - (tr[0] + ww)) >= 48
        assert bl[0] == 48 and (fh - (bl[1] + wh)) >= 240
        # Bottom-right must stay clear of YouTube Shorts/TikTok right-side interaction stack (>= 135px right, >= 240px bottom)
        assert (fw - (br[0] + ww)) >= 135
        assert (fh - (br[1] + wh)) >= 240
    finally:
        if had_existing and original_bytes is not None:
            WATERMARK_CONFIG_FILE.write_bytes(original_bytes)
        elif WATERMARK_CONFIG_FILE.exists():
            WATERMARK_CONFIG_FILE.unlink()


def test_v5_floating_meme_no_card_overlap_punchline_reveal_and_chroma_key(monkeypatch):
    import numpy as np
    from backend.threads_studio import tts_sync
    from backend.threads_studio.renderer import (
        PreparedReactionCutaway,
        get_frame_layout,
        remove_chroma_key_green_rgba,
        render_floating_viral_meme,
        split_punchline_reveal_text,
    )

    # 1. 2-Stage Punchline Reveal delimiter split (`||`)
    parts = split_punchline_reveal_text("Đố biết uống hết chai nước gọi là gì || Chaien =)))")
    assert parts is not None
    setup_txt, punch_txt = parts
    assert "uống hết chai nước" in setup_txt
    assert "Chaien" in punch_txt

    # 2. Chroma-Key green-screen removal turns pure green transparent while preserving foreground red
    gs = Image.new("RGBA", (80, 80), (0, 255, 0, 255))
    for y in range(25, 55):
        for x in range(25, 55):
            gs.putpixel((x, y), (235, 55, 45, 255))
    keyed = remove_chroma_key_green_rgba(gs)
    assert keyed.getpixel((5, 5))[3] == 0  # pure green -> transparent
    assert keyed.getpixel((40, 40))[3] == 255  # foreground red -> solid opaque

    # 3. Floating meme with `placement="below_card"` NEVER overwrites card pixels!
    layout = get_frame_layout("9:16")
    canvas = Image.new("RGBA", (layout.frame_w, layout.frame_h), (20, 25, 35, 255))
    card_rect = (90, 460, 990, 960)
    # Paint card area a known sentinel color (250, 250, 250, 255)
    card_arr = np.asarray(canvas, dtype=np.uint8).copy()
    card_arr[card_rect[1] : card_rect[3], card_rect[0] : card_rect[2]] = (250, 250, 250, 255)
    canvas = Image.fromarray(card_arr)
    before_card = np.asarray(canvas, dtype=np.uint8)[card_rect[1] : card_rect[3], card_rect[0] : card_rect[2]].copy()

    meme_sprite = Image.new("RGBA", (420, 320), (255, 60, 120, 255))
    rc = PreparedReactionCutaway(
        start_sec=2.0,
        end_sec=3.5,
        duration_sec=1.5,
        emotion="laugh",
        sfx_id="laugh_burst.wav",
        asset_path=None,
        asset_type="image",
        use_asset_audio=False,
        frames=[meme_sprite],
        placement="below_card",
        chroma_key_green=False,
        sfx_only=False,
    )
    render_floating_viral_meme(canvas, rc, t_react=0.45, video_caps={}, layout=layout, card_inner_rect=card_rect)

    after_arr = np.asarray(canvas, dtype=np.uint8)
    after_card = after_arr[card_rect[1] : card_rect[3], card_rect[0] : card_rect[2]]
    # Exact zero-pixel modification inside card bounding box!
    assert np.array_equal(before_card, after_card)
    # And meme pixels actually rendered below the card (`y > card_rect[3]`)
    below_band = after_arr[card_rect[3] + 10 : layout.frame_h - 10, :]
    assert int(np.sum((below_band[:, :, 0] > 230) & (below_band[:, :, 2] > 100))) > 5000

    # 4. End-to-end V5 render with clean_pop + punch_out + punchlineReveal + stackedWithPrev + watermark
    monkeypatch.setenv("THREADS_DISABLE_MAC_SAY", "1")

    async def _fast_stub(text, voice, rate, pitch, out_mp3):
        return False, []

    monkeypatch.setattr(tts_sync, "_edge_tts_synthesize_single", _fast_stub)

    r_plan = client.post(
        "/api/v1/threads/fetch",
        json={
            "rawJsonOrText": (
                "@v5_creator: Đố mọi người câu chuyện vui nhất tuần này là gì?\n"
                "@cmt_punch: Đố biết uống hết chai nước gọi là gì || Chaien đó bạn ơi =)))\n"
                "@cmt_stack: Bó tay chấm com luôn nghe xong cười xỉu!"
            ),
            "maxComments": 2,
        },
    )
    assert r_plan.status_code == 200
    post_data = r_plan.json()["post"]
    post_data["comments"][0]["punchlineReveal"] = True
    post_data["comments"][1]["stackedWithPrev"] = True

    r_job = client.post(
        "/api/v1/threads/render",
        json={
            "post": post_data,
            "settings": {
                "aspectRatio": "9:16",
                "theme": "light",
                "transitionStyle": "clean_pop",
                "outroStyle": "punch_out",
                "showSubtitles": False,
                "showTopicHookIntro": False,
                "bgmId": "playful_arcade_bossa",
                "backgroundType": "gradient",
                "watermark": {
                    "enabled": True,
                    "text": "@ThreadsViralVN",
                    "position": "bottom_right",
                    "opacity": 0.72,
                    "fontSize": 30,
                    "style": "clean_shadow",
                },
            },
        },
    )
    assert r_job.status_code == 200
    job_id = r_job.json()["jobId"]
    final_job = None
    deadline = time.time() + 95.0
    while time.time() < deadline:
        res = client.get(f"/api/v1/threads/jobs/{job_id}")
        data = res.json()
        if data["status"] in ("done", "error"):
            final_job = data
            break
        time.sleep(0.3)

    assert final_job is not None and final_job["status"] == "done", f"V5 render failed: {final_job}"
    mp4_path = Path("static") / Path(final_job["videoUrl"]).name
    try:
        assert mp4_path.is_file()
        ffprobe = shutil.which("ffprobe")
        if ffprobe:
            probe = json.loads(
                subprocess.check_output(
                    [ffprobe, "-v", "quiet", "-print_format", "json", "-show_streams", str(mp4_path)],
                    text=True,
                )
            )
            v_streams = [s for s in probe["streams"] if s["codec_type"] == "video"]
            a_streams = [s for s in probe["streams"] if s["codec_type"] == "audio"]
            assert v_streams[0]["width"] == 1080
            assert v_streams[0]["height"] == 1920
            assert len(a_streams) == 1
    finally:
        if mp4_path.exists():
            mp4_path.unlink()


def test_v5_quick_minecraft_endpoint_mocked(monkeypatch):
    from backend.routers import threads as threads_router
    from backend.threads_studio.schemas import BackgroundAssetInfo, YouTubeBgSearchResult

    def _fake_search(query: str = "", limit: int = 5):
        return [
            YouTubeBgSearchResult(
                videoId="mc3d_fast",
                title="Minecraft Parkour Shaders 3D No Copyright 1080p",
                channel="Parkour3D",
                durationSec=185.0,
                thumbnailUrl="https://i.ytimg.com/vi/mc3d_fast/hqdefault.jpg",
                url="https://www.youtube.com/watch?v=mc3d_fast",
            )
        ]

    def _fake_dl(url: str, custom_name=None, max_duration_sec: int = 180):
        return BackgroundAssetInfo(
            id="yt_mc3d_fast.mp4",
            name=custom_name or "Minecraft Parkour 3D",
            filename="yt_mc3d_fast.mp4",
            url="/api/v1/threads/backgrounds/file/yt_mc3d_fast.mp4",
            thumbnailUrl="/api/v1/threads/backgrounds/thumb/yt_mc3d_fast.jpg",
            durationSec=150.0,
            category="minecraft",
            isCustom=True,
        )

    monkeypatch.setattr(threads_router, "search_youtube_parkour", _fake_search)
    monkeypatch.setattr(threads_router, "download_youtube_background", _fake_dl)

    r_quick = client.post("/api/v1/threads/backgrounds/youtube-quick-minecraft")
    assert r_quick.status_code == 200
    body = r_quick.json()
    assert body["id"] == "yt_mc3d_fast.mp4"
    assert body["category"] == "minecraft"


# ---------------------------------------------------------------------------
# V6 STRICT SCRAPER + UNIFIED VOICE + 5-STEP AI DIRECTOR + MEME PAIRS TESTS
# ---------------------------------------------------------------------------


def test_v6_strict_scraper_two_real_comments_zero_foreign_leak(monkeypatch):
    """
    Simulate a Threads post with ONLY 2 real comments surrounded by 5+ foreign comments from
    `recommended_threads`, `more_from_threads`, `permalink_footer`, unrelated orphan `reply_threads`,
    and mismatched `reply_to_post_id` / `root_post_code`. Must return EXACTLY 2 real comments (ZERO fabrication!).
    """
    from backend.threads_studio import scraper
    from backend.threads_studio.scraper import (
        _extract_structured_thread_detailed,
        dedupe_comments,
    )
    from backend.threads_studio.schemas import ThreadsPostData

    sjs_payload = [
        {
            "containing_thread": {
                "thread_items": [
                    {
                        "post": {
                            "pk": "op_strict_200",
                            "code": "Dg42hzznShx",
                            "user": {"username": "dieu_hien_56", "full_name": "Sứa Hisu"},
                            "caption": {"text": "Ai nhiều meme nhất người đó thắng, gửi tặng món quà siêu quý ở Hà Nội!"},
                            "like_count": 320,
                        }
                    }
                ]
            },
            "reply_threads": [
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "real_cmt_1",
                                "code": "R1",
                                "reply_to_post_id": "op_strict_200",
                                "root_post_id": "op_strict_200",
                                "root_post_code": "Dg42hzznShx",
                                "user": {"username": "ban_that_1", "full_name": "Bạn Thật 1"},
                                "caption": {"text": "Tui có nguyên kho meme mèo hài hước đây gửi liền nè!"},
                                "like_count": 45,
                            }
                        }
                    ]
                },
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "real_cmt_2",
                                "code": "R2",
                                "reply_to_post_id": "real_cmt_1",
                                "root_post_id": "op_strict_200",
                                "root_post_code": "Dg42hzznShx",
                                "user": {"username": "ban_that_2", "full_name": "Bạn Thật 2"},
                                "caption": {"text": "Cho xin ké một slot nhận quà với chủ thớt ơi!"},
                                "like_count": 29,
                            }
                        }
                    ]
                },
                # Foreign comment smuggled inside reply_threads with wrong root_post_code / reply_to_post_id
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "foreign_wrong_root",
                                "code": "F_ROOT",
                                "reply_to_post_id": "other_op_999",
                                "root_post_id": "other_op_999",
                                "root_post_code": "OTHER_CODE_999",
                                "user": {"username": "bonghoadayne", "full_name": "Bông Hoa"},
                                "caption": {"text": "mình mún đi ăn đồ ngọt ở quận 7 có ai ship không"},
                            }
                        }
                    ]
                },
            ],
            "recommended_threads": [
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "foreign_rec_1",
                                "code": "FREC1",
                                "user": {"username": "stranger_a", "full_name": "Stranger A"},
                                "caption": {"text": "Bài viết đề xuất đi ăn bánh cá không liên quan"},
                            }
                        }
                    ]
                }
            ],
            "more_from_threads": [
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "foreign_more_1",
                                "code": "FMORE1",
                                "user": {"username": "banhcacuaba", "full_name": "Bánh Cá"},
                                "caption": {"text": "bán vì muốn mọi người được đi ăn ngon mỗi tối"},
                            }
                        }
                    ]
                }
            ],
            "permalink_footer": {
                "reply_threads": [
                    {
                        "thread_items": [
                            {
                                "post": {
                                    "pk": "foreign_footer_1",
                                    "code": "FFOOT1",
                                    "user": {"username": "footer_u", "full_name": "Footer U"},
                                    "caption": {"text": "Gợi ý bài viết dưới chân trang tuyệt đối cấm lọt"},
                                }
                            }
                        ]
                    }
                ]
            },
        },
        # Unrelated orphan reply_threads object (no containing_thread, no link to op_strict_200!)
        {
            "reply_threads": [
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "orphan_foreign_1",
                                "code": "ORPH1",
                                "user": {"username": "orphan_stranger", "full_name": "Người Lạ"},
                                "caption": {"text": "Bình luận lạc từ bài khác không có liên kết với OP"},
                            }
                        }
                    ]
                }
            ]
        },
    ]

    op_raw, comments_raw, has_rt = _extract_structured_thread_detailed(
        sjs_payload, target_shortcode="Dg42hzznShx", target_username="dieu_hien_56"
    )
    assert op_raw is not None and op_raw["id"] == "op_strict_200"
    assert has_rt is True
    ids = [c["id"] for c in comments_raw]
    assert ids == ["real_cmt_1", "real_cmt_2"]

    # Verify truncated OP self-clone is also blocked by dedupe_comments
    op_item = ThreadsItem(
        id="op_strict_200",
        role="op",
        username="dieu_hien_56",
        displayName="Sứa Hisu",
        displayText="Ai nhiều meme nhất người đó thắng, gửi tặng món quà siêu quý ở Hà Nội!",
    )
    truncated_op_clone = ThreadsItem(
        id="dom_clone_op",
        role="comment",
        username="dieu_hien_56",
        displayName="Sứa Hisu",
        displayText="Ai nhiều meme nhất người đó thắng, gửi tặng món quà siêu quý",
    )
    real_c1 = ThreadsItem(
        id="real_cmt_1",
        role="comment",
        username="ban_that_1",
        displayName="Bạn Thật 1",
        displayText="Tui có nguyên kho meme mèo hài hước đây gửi liền nè!",
    )
    real_c2 = ThreadsItem(
        id="real_cmt_2",
        role="comment",
        username="ban_that_2",
        displayName="Bạn Thật 2",
        displayText="Cho xin ké một slot nhận quà với chủ thớt ơi!",
    )
    deduped = dedupe_comments(op_item, [truncated_op_clone, real_c1, real_c2])
    assert [c.id for c in deduped] == ["real_cmt_1", "real_cmt_2"]

    # Verify /api/v1/threads/fetch respects Zero-Fabrication policy & returns strictCountNote
    async def _fake_2_cmt_scrape(url: str, scroll_rounds: int = 4):
        return (
            ThreadsPostData(
                url="https://www.threads.net/@dieu_hien_56/post/Dg42hzznShx",
                resolvedUrl="https://www.threads.net/@dieu_hien_56/post/Dg42hzznShx",
                source="playwright",
                op=op_item,
                comments=[real_c1, real_c2],
            ),
            [],
        )

    monkeypatch.setattr(scraper, "_scrape_with_playwright", _fake_2_cmt_scrape)
    r_fetch = client.post(
        "/api/v1/threads/fetch",
        json={"url": "https://www.threads.com/share/BAgkmFrxUi", "maxComments": 8},
    )
    assert r_fetch.status_code == 200
    post_out = r_fetch.json()["post"]
    assert len(post_out["comments"]) == 2
    assert post_out["verifiedCommentCount"] == 2
    assert "đúng 2 bình luận thật" in (post_out.get("strictCountNote") or "").lower()


def test_v6_audible_voiceover_and_smart_trim_silence_safety_guard(monkeypatch, tmp_path):
    """
    Verify:
      1. `smart_trim_silence` safety guard NEVER produces silent or <0.25s audio when input is audible.
      2. End-to-end rendered MP4 passes `ffprobe` + `ffmpeg volumedetect` (`max_volume > -35dB`, real audio stream)
         and reports `audioQa` in JobStatus!
    """
    import numpy as np
    from backend.threads_studio import tts_sync
    from backend.threads_studio.audio_postprocess import (
        SAMPLE_RATE,
        measure_audio_volume_db,
        smart_trim_silence,
        verify_audio_audible,
        write_stereo_wav,
    )

    # 1. Quiet audible clip (peak ~ -44dB, below 0.012 RMS threshold) -> smart_trim_silence MUST NOT mute/destroy it!
    t = np.linspace(0.0, 0.55, int(0.55 * SAMPLE_RATE), endpoint=False)
    quiet_sig = (0.006 * np.sin(2.0 * np.pi * 240.0 * t)).astype(np.float32)
    in_wav = tmp_path / "quiet_in.wav"
    out_wav = tmp_path / "quiet_out.wav"
    write_stereo_wav(in_wav, np.stack([quiet_sig, quiet_sig], axis=-1), sr=SAMPLE_RATE)
    ms_after, _ = smart_trim_silence(in_wav, out_wav, word_timings=[])
    assert ms_after >= 250
    qa_trim = verify_audio_audible(out_wav, min_max_db=-55.0, min_duration_sec=0.25)
    assert qa_trim["audible"] is True

    # 2. End-to-end MP4 render -> ffprobe + ffmpeg volumedetect verification
    monkeypatch.setenv("THREADS_DISABLE_MAC_SAY", "1")

    async def _fast_stub(text, voice, rate, pitch, out_mp3):
        return False, []

    monkeypatch.setattr(tts_sync, "_edge_tts_synthesize_single", _fast_stub)

    r_fetch = client.post(
        "/api/v1/threads/fetch",
        json={
            "rawJsonOrText": (
                "@audio_check: Kiểm tra âm thanh lồng tiếng rõ nét không bị mất tiếng trên Threads Studio!\n"
                "@cmt_audio_1: Xác nhận âm lượng chuẩn phát sóng và chuyển cảnh siêu mượt."
            ),
            "maxComments": 2,
        },
    )
    assert r_fetch.status_code == 200
    post_data = r_fetch.json()["post"]

    r_job = client.post(
        "/api/v1/threads/render",
        json={
            "post": post_data,
            "settings": {
                "aspectRatio": "9:16",
                "theme": "light",
                "backgroundType": "gradient",
                "bgmId": "none",  # Disable BGM to prove VOICEOVER track itself is loudly audible!
                "sfxEnabled": False,
                "ttsConfig": {"smartTrimSilence": True, "postSpeed": 1.18},
            },
        },
    )
    assert r_job.status_code == 200
    job_id = r_job.json()["jobId"]
    final_job = None
    deadline = time.time() + 95.0
    while time.time() < deadline:
        res = client.get(f"/api/v1/threads/jobs/{job_id}")
        data = res.json()
        if data["status"] in ("done", "error"):
            final_job = data
            break
        time.sleep(0.3)

    assert final_job is not None and final_job["status"] == "done", f"Render failed: {final_job}"
    audio_qa = final_job.get("audioQa") or final_job.get("meta", {}).get("audioQa") or {}
    assert audio_qa.get("hasAudioStream") is True
    assert float(audio_qa.get("audioMaxDb", -91.0)) > -35.0
    assert float(audio_qa.get("voiceMaxDb", -91.0)) > -35.0

    mp4_path = Path("static") / Path(final_job["videoUrl"]).name
    try:
        assert mp4_path.is_file()
        mean_db, max_db = measure_audio_volume_db(mp4_path)
        assert max_db > -35.0, f"Expected audible voiceover max_volume > -35dB, got max={max_db}dB mean={mean_db}dB"
    finally:
        if mp4_path.exists():
            mp4_path.unlink()


def test_v6_unified_voice_engine_sync_between_threads_and_25d(monkeypatch):
    """Verify `/api/v1/voice/config` & `/api/v1/voice/personas` persist and sync across Threads Studio and 2.5D Studio."""
    import asyncio
    from backend.shared.voice_engine import (
        VOICE_SETTINGS_FILE,
        load_unified_voice_config,
        synthesize_unified_speech_pcm,
        to_threads_tts_config,
    )
    from backend.threads_studio import tts_sync

    had_existing = VOICE_SETTINGS_FILE.is_file()
    orig_bytes = VOICE_SETTINGS_FILE.read_bytes() if had_existing else None
    try:
        # 1. GET /api/v1/voice/personas exposes all 12 unified personas & 15 emotion tags
        r_p = client.get("/api/v1/voice/personas")
        assert r_p.status_code == 200
        pdata = r_p.json()
        assert len(pdata["personas"]) == 12
        assert len(pdata["emotionTags"]) >= 15

        # 2. PUT /api/v1/voice/config persists to assets/voice_settings.json
        r_put = client.put(
            "/api/v1/voice/config",
            json={
                "provider": "edge_tts_expressive",
                "defaultPersonaId": "adam_viral_free",
                "defaultVoiceId": "vi-VN-NamMinhNeural",
                "postSpeed": 1.22,
                "smartTrimSilence": True,
                "autoProsodyTags": True,
                "customPronunciationDict": {"ytber": "i ti bê"},
            },
        )
        assert r_put.status_code == 200
        saved = r_put.json()
        assert saved["defaultPersonaId"] == "adam_viral_free"
        assert saved["postSpeed"] == 1.22

        # 3. Threads Studio picks up the exact same synced config
        t_cfg = to_threads_tts_config(load_unified_voice_config())
        assert t_cfg.postSpeed == 1.22
        assert t_cfg.customPronunciationDict.get("ytber") == "i ti bê"

        # 4. 2.5D Studio (`synthesize_unified_speech_pcm`) + `/api/v1/voice/preview` produce real audible PCM
        monkeypatch.setenv("THREADS_DISABLE_MAC_SAY", "1")

        async def _fast_stub(text, voice, rate, pitch, out_mp3):
            return False, []

        monkeypatch.setattr(tts_sync, "_edge_tts_synthesize_single", _fast_stub)

        pcm, dur_ms, eng, vid = asyncio.run(
            synthesize_unified_speech_pcm(
                text="Chào mừng đến với xưởng phim ytber hai chấm năm D!",
                persona_id="adam_viral_free",
                sample_rate=48000,
                pacing_mode="fast_viral",
            )
        )
        assert len(pcm) > 4800 and dur_ms >= 250
        assert float(abs(pcm).max()) > 0.01

        r_pv = client.post(
            "/api/v1/voice/preview",
            json={"text": "Thử giọng đồng bộ giữa Threads và 2.5D!", "personaId": "adam_viral_free"},
        )
        assert r_pv.status_code == 200
        pv_body = r_pv.json()
        assert pv_body["audible"] is True
        assert pv_body["maxDb"] > -45.0
    finally:
        if had_existing and orig_bytes is not None:
            VOICE_SETTINGS_FILE.write_bytes(orig_bytes)
        elif VOICE_SETTINGS_FILE.exists():
            VOICE_SETTINGS_FILE.unlink()


def test_v6_ai_content_director_micro_short_and_viral_escalation():
    """Verify AI Content Director picks `micro_short` for 2 comments and `viral_escalation` with emotional arc for 6 comments."""
    # Case A: 2-comment post -> Micro-Short (ZERO fabricated comments!)
    post_2 = {
        "url": "https://www.threads.net/@u/post/MICRO2",
        "source": "playwright",
        "op": {
            "id": "op_m",
            "role": "op",
            "username": "chu_thot",
            "displayName": "Chủ Thớt",
            "displayText": "Mọi người thấy câu chuyện đi làm hôm nay có ảo không?",
        },
        "comments": [
            {
                "id": "c1",
                "role": "comment",
                "username": "u1",
                "displayName": "Minh Anh",
                "displayText": "Bình thường thôi nhưng cũng hơi mệt đó nha",
                "likeCount": 80,
            },
            {
                "id": "c2",
                "role": "comment",
                "username": "u2",
                "displayName": "Tuấn Kiệt",
                "displayText": "Tưởng được nghỉ sớm ai ngờ sếp giao thêm 5 deadline sốc tận óc 😱!!",
                "likeCount": 920,
            },
        ],
    }
    r_micro = client.post("/api/v1/threads/ai-direct", json={"post": post_2, "angle": "auto"})
    assert r_micro.status_code == 200
    d_micro = r_micro.json()
    assert d_micro["pacingProfile"] == "micro_short"
    assert "Micro-Short" in d_micro["pacingLabel"]
    assert len(d_micro["post"]["comments"]) == 2  # Zero fabrication!
    assert d_micro["memeComboCount"] == 1
    assert d_micro["post"]["comments"][-1]["id"] == "c2"  # Climax placed last!
    assert d_micro["post"]["comments"][-1]["punchlineReveal"] is True

    # Case B: 6-comment post -> Viral Escalation + non-repeating adjacent personas + <= 50% meme combos
    r_demo = client.post("/api/v1/threads/fetch", json={"useMock": True, "maxComments": 8})
    assert r_demo.status_code == 200
    demo_post = r_demo.json()["post"]
    all_six = (demo_post["comments"] + (demo_post.get("commentPool") or []))[:6]
    assert len(all_six) == 6
    demo_post["comments"] = all_six
    r_esc = client.post("/api/v1/threads/ai-direct", json={"post": demo_post, "angle": "comedy", "variationSeed": 0})
    assert r_esc.status_code == 200
    d_esc = r_esc.json()
    assert d_esc["pacingProfile"] == "viral_escalation"
    assert len(d_esc["post"]["comments"]) == 6
    assert 1 <= d_esc["memeComboCount"] <= 3  # Strictly <= 50%
    # Check adjacent comments never share the exact same personaId
    beats = d_esc["beats"]
    for i in range(1, len(beats)):
        assert beats[i]["personaId"] != beats[i - 1]["personaId"]


def test_v6_meme_pairs_setup_payoff_dual_corner_no_card_overlap_and_online_library():
    """Verify 6 Viral Meme Pair Presets, online catalog search, and ZERO card overlap in setup_payoff & dual_corner."""
    import numpy as np
    from backend.threads_studio.renderer import (
        PreparedMemePair,
        PreparedReactionCutaway,
        get_frame_layout,
        render_meme_pair_frame,
    )

    # 1. All 6 classic Viral Meme Pair presets available via API
    r_pairs = client.get("/api/v1/threads/memes/pairs")
    assert r_pairs.status_code == 200
    pair_ids = {p["id"] for p in r_pairs.json()}
    assert {
        "stare_to_laugh",
        "double_dance_hype",
        "huh_to_getout",
        "happy_to_sad_hamster",
        "popcorn_to_sideeye",
        "cry_thumbs_up_combo",
    }.issubset(pair_ids)

    # 2. Online Meme Library curated search by emotion
    r_search = client.get("/api/v1/threads/memes/search-online?emotion=shock&source=curated")
    assert r_search.status_code == 200
    s_data = r_search.json()
    assert len(s_data["items"]) >= 3
    assert all(it["emotion"] == "shock" and it["chromaKeyGreen"] is True for it in s_data["items"])

    # 3. Render BOTH `setup_payoff` and `dual_corner` onto 1080x1920 -> ZERO pixels inside card touched!
    layout = get_frame_layout("9:16")
    card_rect = (90, 560, 990, 1020)

    def _make_sentinel_canvas():
        c = Image.new("RGBA", (layout.frame_w, layout.frame_h), (22, 26, 36, 255))
        arr = np.asarray(c, dtype=np.uint8).copy()
        arr[card_rect[1] : card_rect[3], card_rect[0] : card_rect[2]] = (248, 248, 248, 255)
        return Image.fromarray(arr), arr[card_rect[1] : card_rect[3], card_rect[0] : card_rect[2]].copy()

    sprite_primary = Image.new("RGBA", (380, 300), (255, 70, 110, 255))
    sprite_secondary = Image.new("RGBA", (320, 260), (50, 210, 255, 255))

    # Mode A: setup_payoff (setup at t=0.5s draws primary below card; payoff at t=2.3s draws secondary below card)
    mp_sp = PreparedMemePair(
        mode="setup_payoff",
        preset_id="stare_to_laugh",
        setup_start_sec=0.0,
        payoff_start_sec=2.0,
        payoff_end_sec=3.5,
        primary=PreparedReactionCutaway(
            start_sec=0.0, end_sec=2.0, duration_sec=2.0, emotion="disgust", sfx_id="laugh_burst.wav",
            asset_path=None, asset_type="image", use_asset_audio=False, frames=[sprite_primary], placement="below_card",
        ),
        secondary=PreparedReactionCutaway(
            start_sec=2.0, end_sec=3.5, duration_sec=1.5, emotion="laugh", sfx_id="laugh_burst.wav",
            asset_path=None, asset_type="image", use_asset_audio=False, frames=[sprite_secondary], placement="below_card",
        ),
    )
    for t_probe, color_ch in ((0.6, 0), (2.4, 2)):
        cv, before = _make_sentinel_canvas()
        drew = render_meme_pair_frame(cv, mp_sp, t_sec=t_probe, video_caps={}, layout=layout, card_inner_rect=card_rect)
        assert drew is True
        after = np.asarray(cv, dtype=np.uint8)
        assert np.array_equal(before, after[card_rect[1] : card_rect[3], card_rect[0] : card_rect[2]])
        below = after[card_rect[3] + 10 : layout.frame_h - 10, :]
        assert int(np.sum(below[:, :, color_ch] > 230)) > 4000

    # Mode B: dual_corner (simultaneously renders bottom_free primary AND top_right_free secondary with ZERO card overlap!)
    mp_dc = PreparedMemePair(
        mode="dual_corner",
        preset_id="double_dance_hype",
        setup_start_sec=0.0,
        payoff_start_sec=2.0,
        payoff_end_sec=3.5,
        primary=PreparedReactionCutaway(
            start_sec=2.0, end_sec=3.5, duration_sec=1.5, emotion="laugh", sfx_id="pop_bright.wav",
            asset_path=None, asset_type="image", use_asset_audio=False, frames=[sprite_primary], placement="below_card",
        ),
        secondary=PreparedReactionCutaway(
            start_sec=2.0, end_sec=3.5, duration_sec=1.5, emotion="laugh", sfx_id="pop_bright.wav",
            asset_path=None, asset_type="image", use_asset_audio=False, frames=[sprite_secondary], placement="top_right_corner",
        ),
    )
    cv2, before2 = _make_sentinel_canvas()
    drew2 = render_meme_pair_frame(cv2, mp_dc, t_sec=2.45, video_caps={}, layout=layout, card_inner_rect=card_rect)
    assert drew2 is True
    after2 = np.asarray(cv2, dtype=np.uint8)
    assert np.array_equal(before2, after2[card_rect[1] : card_rect[3], card_rect[0] : card_rect[2]])
    # Both bottom_free (red primary) AND top_right_free (cyan secondary) rendered cleanly!
    below2 = after2[card_rect[3] + 10 : layout.frame_h - 10, :]
    above2 = after2[10 : card_rect[1] - 10, :]
    assert int(np.sum(below2[:, :, 0] > 230)) > 4000
    assert int(np.sum(above2[:, :, 2] > 230)) > 3000


# ---------------------------------------------------------------------------
# V6.1 SCRAPER NON-LOSS + DIRECT_REPLIES + 2-PHASE ATTACHED MEDIA TESTS
# ---------------------------------------------------------------------------


def test_v61_scraper_base_pk_reply_threads_without_root_code_direct_replies_and_media():
    """
    Verify V6.1 scraper handles:
      1. `_base_pk` composite ID normalization (`123456_789` -> `123456`)
      2. Classic `containing_thread` + `reply_threads` WITHOUT `root_post_code` / `reply_to_post_id`
         + `recommended_threads` trap -> 100% real comments preserved, 0 recommended leaked!
      3. 2026 Relay `data.media` + separate `direct_replies.edges[].node.posts.edges[].node` locked by `_base_pk`!
      4. Sharpest `mediaUrls` extraction (`width >= 480`, `carousel_media`, image-only comments, avatar/SVG filtered out).
      5. `/share/...` redirect canonical shortcode extraction.
    """
    from backend.threads_studio.scraper import (
        _base_pk,
        _extract_structured_thread_detailed,
        extract_shortcode_from_url,
    )

    assert _base_pk("123456_789") == "123456"
    assert _base_pk("4051313885085419095_67890537983") == "4051313885085419095"
    assert _base_pk("op_strict_200") == "op_strict_200"
    assert _base_pk("rep_real_1") == "rep_real_1"
    assert extract_shortcode_from_url("https://www.threads.net/@user/post/REALCODE?xmt=abc") == "REALCODE"

    # Part A: Classic payload with composite pk="123456_789" and replies WITHOUT root_post_code
    classic_sjs = [
        {
            "containing_thread": {
                "thread_items": [
                    {
                        "post": {
                            "pk": "123456_789",
                            "code": "REALCODE",
                            "user": {"username": "op_user", "full_name": "Chủ Thớt Real"},
                            "caption": {"text": "Mọi người nhìn tấm ảnh này xem có cười xỉu không nè!"},
                            "image_versions2": {
                                "candidates": [
                                    {"width": 64, "height": 64, "url": "https://cdn.example.com/tiny_icon.png"},
                                    {"width": 1080, "height": 1350, "url": "https://cdn.example.com/op_hd.jpg"},
                                    {"width": 320, "height": 400, "url": "https://cdn.example.com/op_low.jpg"},
                                ]
                            },
                            "like_count": 900,
                        }
                    }
                ]
            },
            "reply_threads": [
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "9001_111",
                                "code": "CMT1",
                                "user": {"username": "u_cmt1", "full_name": "Người 1"},
                                "caption": {"text": "Bình luận thật không cần trường root_post_code vẫn phải giữ 100%!"},
                                "like_count": 120,
                            }
                        }
                    ]
                },
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "9002_222",
                                "code": "CMT2",
                                "user": {"username": "u_cmt2", "full_name": "Người 2"},
                                "caption": {"text": "Kèm luôn 2 ảnh so sánh hài xỉu đây nè!"},
                                "carousel_media": [
                                    {"image_versions2": {"candidates": [{"width": 720, "height": 900, "url": "https://cdn.example.com/car_1.jpg"}]}},
                                    {"image_versions2": {"candidates": [{"width": 720, "height": 900, "url": "https://cdn.example.com/car_2.jpg"}]}},
                                ],
                                "like_count": 88,
                            }
                        }
                    ]
                },
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "9003_333",
                                "code": "CMT3",
                                "user": {"username": "u_imgonly", "full_name": "Thả Ảnh"},
                                "caption": {"text": ""},
                                "image_versions2": {
                                    "candidates": [
                                        {"width": 640, "height": 640, "url": "https://cdn.example.com/meme_reply.jpg"},
                                        {"width": 150, "height": 150, "url": "https://scontent.cdninstagram.com/v/t51.82787-19/avatar_s150x150.jpg"},
                                    ]
                                },
                                "like_count": 55,
                            }
                        }
                    ]
                },
            ],
            "recommended_threads": [
                {
                    "thread_items": [
                        {
                            "post": {
                                "pk": "7777_999",
                                "code": "FAKE_REC",
                                "user": {"username": "fake_rec", "full_name": "Fake Rec"},
                                "caption": {"text": "Bài đề xuất tuyệt đối cấm lọt vào danh sách comment!"},
                            }
                        }
                    ]
                }
            ],
        }
    ]

    op_c, cmts_c, has_rt_c = _extract_structured_thread_detailed(classic_sjs, target_shortcode="REALCODE")
    assert op_c is not None and op_c["id"] == "123456"
    assert op_c["mediaUrls"] == ["https://cdn.example.com/op_hd.jpg"]
    assert has_rt_c is True
    assert [c["code"] for c in cmts_c] == ["CMT1", "CMT2", "CMT3"]
    assert cmts_c[1]["mediaUrls"] == ["https://cdn.example.com/car_1.jpg", "https://cdn.example.com/car_2.jpg"]
    assert cmts_c[2]["mediaUrls"] == ["https://cdn.example.com/meme_reply.jpg"]

    # Part B: 2026 Relay split payload (`data.media` OP in SJS[0] + `direct_replies` in SJS[1] linked via `_base_pk`)
    relay_2026_sjs = [
        {
            "result": {
                "data": {
                    "media": {
                        "pk": "4051313885085419095",
                        "id": "4051313885085419095_67890537983",
                        "code": "Dg5KIOCH8ZX",
                        "user": {"username": "hai_mi.dd", "full_name": "Hải Mi"},
                        "caption": {"text": "Ủa là thiệt hả mọi người ơi?"},
                        "image_versions2": {
                            "candidates": [{"width": 998, "height": 1400, "url": "https://cdn.example.com/op_2026.jpg"}]
                        },
                    }
                }
            }
        },
        {
            "result": {
                "data": {
                    "media": {
                        "id": "4051313885085419095_67890537983",
                        "text_post_app_info": {
                            "direct_replies": {
                                "edges": [
                                    {
                                        "node": {
                                            "posts": {
                                                "edges": [
                                                    {
                                                        "node": {
                                                            "pk": "501",
                                                            "id": "501_99",
                                                            "code": "DR1",
                                                            "user": {"username": "ngchucemhp", "full_name": "Chúc Em"},
                                                            "caption": {"text": "Thiệt không vậy má ơi sốc ngang luôn!"},
                                                            "like_count": 480,
                                                        }
                                                    },
                                                    {
                                                        "node": {
                                                            "pk": "502",
                                                            "id": "502_67890537983",
                                                            "code": "DR2",
                                                            "user": {"username": "hai_mi.dd", "full_name": "Hải Mi"},
                                                            "caption": {"text": "Thiệt luôn đó bà ơi buồn xỉu!"},
                                                            "like_count": 45,
                                                        }
                                                    },
                                                ]
                                            }
                                        }
                                    }
                                ]
                            }
                        },
                    }
                }
            }
        },
    ]

    op_26, cmts_26, has_rt_26 = _extract_structured_thread_detailed(relay_2026_sjs, target_shortcode="Dg5KIOCH8ZX")
    assert op_26 is not None and op_26["id"] == "4051313885085419095"
    assert op_26["mediaUrls"] == ["https://cdn.example.com/op_2026.jpg"]
    assert has_rt_26 is True
    assert [c["code"] for c in cmts_26] == ["DR1", "DR2"]
    assert cmts_26[1]["parentCommentId"] == "501"


def test_v61_two_phase_attached_media_reveal_planner_and_render_mp4(monkeypatch, tmp_path):
    """
    Verify V6.1 2-Phase Attached Media workflow:
      1. Upload real PNG attached images via `/api/v1/threads/media/upload` + serve via `/api/v1/threads/media/<file>`
      2. `plan_threads_items` auto-enables `attachedMedia` (`after_text`) & auto-disables competing comment meme!
      3. `render_attached_media_reveal_frame` renders image below card with ZERO overlap on `card_inner_rect`!
      4. Full `render_threads_video` extends timeline by `displayDurationSec` after `speech_end` and outputs
         a valid `1080x1920` MP4 with audible voiceover (`max_volume > -35 dB`)!
    """
    import asyncio
    import io
    import numpy as np
    from backend.threads_studio import tts_sync
    from backend.threads_studio.audio_postprocess import measure_audio_volume_db
    from backend.threads_studio.planner import plan_threads_items
    from backend.threads_studio.renderer import (
        PreparedAttachedMedia,
        get_frame_layout,
        render_attached_media_card_rgba,
        render_attached_media_reveal_frame,
        render_threads_video,
    )
    from backend.threads_studio.schemas import RenderSettings, ThreadsPostData
    from backend.threads_studio.tts_sync import synthesize_all_items

    uploaded_paths: list[Path] = []
    mp4_path: Path | None = None
    try:
        # 1. Create & upload 2 real crisp PNG images (1 for OP, 1 for Comment)
        def _upload_png(color, fname):
            im = Image.new("RGB", (640, 480), color)
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            resp = client.post(
                "/api/v1/threads/media/upload",
                files={"file": (fname, buf.getvalue(), "image/png")},
            )
            assert resp.status_code == 200
            body = resp.json()
            p = Path(body["localPath"])
            uploaded_paths.append(p)
            assert p.is_file()
            r_srv = client.get(body["previewUrl"])
            assert r_srv.status_code == 200
            return str(p), body["previewUrl"]

        op_img_path, op_img_url = _upload_png((245, 165, 45), "op_meme.png")
        cmt_img_path, cmt_img_url = _upload_png((55, 195, 245), "cmt_meme.png")

        # 2. Planner auto-enables attachedMedia (`after_text`) and disables competing meme on comment!
        post = ThreadsPostData(
            url="https://www.threads.net/@img_test/post/IMG2PHASE",
            source="manual",
            op=ThreadsItem(
                id="op_img",
                role="op",
                username="op_img",
                displayName="Chủ Thớt Ảnh",
                displayText="Mọi người xem tấm hình mình vừa chụp có hài không?",
                localMediaPaths=[op_img_path],
                mediaPreviewUrls=[op_img_url],
            ),
            comments=[
                ThreadsItem(
                    id="c_img",
                    role="comment",
                    username="cmt_img",
                    displayName="Bình Luận Ảnh",
                    displayText="Gửi trả bạn tấm ảnh này mới gọi là đỉnh cao nè 😂",
                    localMediaPaths=[cmt_img_path],
                    mediaPreviewUrls=[cmt_img_url],
                ),
            ],
        )
        planned_post, _ = asyncio.run(plan_threads_items(post))
        assert planned_post.op.attachedMedia.enabled is True
        assert planned_post.op.attachedMedia.revealMode == "after_text"
        assert planned_post.comments[0].attachedMedia.enabled is True
        assert planned_post.comments[0].attachedMedia.revealMode == "after_text"
        # Anti-clutter invariant: competing meme auto-disabled when comment has its own attached image!
        assert planned_post.comments[0].memePair is not None
        assert planned_post.comments[0].memePair.mode == "none"
        assert planned_post.comments[0].reactionPunchline is not None
        assert planned_post.comments[0].reactionPunchline.enabled is False

        # 3. Direct frame test: attached image renders cleanly below card with ZERO pixel overlap on card_rect!
        layout = get_frame_layout("9:16")
        card_rect = (90, 320, 990, 740)
        canvas = Image.new("RGBA", (layout.frame_w, layout.frame_h), (24, 28, 40, 255))
        c_arr = np.asarray(canvas, dtype=np.uint8).copy()
        c_arr[card_rect[1] : card_rect[3], card_rect[0] : card_rect[2]] = (252, 252, 252, 255)
        canvas = Image.fromarray(c_arr)
        before_card = np.asarray(canvas, dtype=np.uint8)[card_rect[1] : card_rect[3], card_rect[0] : card_rect[2]].copy()

        am_card = render_attached_media_card_rgba(Path(cmt_img_path), max_w=920, max_h=720)
        assert am_card is not None
        am_obj = PreparedAttachedMedia(
            reveal_mode="after_text",
            start_sec=2.0,
            end_sec=4.2,
            duration_sec=2.2,
            sfx_id="pop_bright.wav",
            cards=[am_card],
        )
        # Before Phase 2 (`t=1.0s`): must NOT draw image yet!
        assert render_attached_media_reveal_frame(canvas, am_obj, t_sec=1.0, layout=layout, card_inner_rect=card_rect) is False
        # During Phase 2 (`t=2.6s`): draws image cleanly below card with ZERO card overlap!
        assert render_attached_media_reveal_frame(canvas, am_obj, t_sec=2.6, layout=layout, card_inner_rect=card_rect) is True
        after_arr = np.asarray(canvas, dtype=np.uint8)
        assert np.array_equal(before_card, after_arr[card_rect[1] : card_rect[3], card_rect[0] : card_rect[2]])
        below_band = after_arr[card_rect[3] + 10 : layout.frame_h - 10, :]
        assert int(np.sum(below_band[:, :, 2] > 210)) > 15000

        # 4. End-to-end 2-phase MP4 render -> timeline extended by ~2 * 2.2s and voiceover audible (> -35 dB)!
        monkeypatch.setenv("THREADS_DISABLE_MAC_SAY", "1")

        async def _fast_stub(text, voice, rate, pitch, out_mp3):
            return False, []

        monkeypatch.setattr(tts_sync, "_edge_tts_synthesize_single", _fast_stub)

        settings = RenderSettings(
            aspectRatio="9:16",
            theme="light",
            backgroundType="gradient",
            bgmId="none",
            sfxEnabled=True,
        )
        items = [planned_post.op, *planned_post.comments]
        synth_items, _ = asyncio.run(synthesize_all_items(items, work_dir=tmp_path, tts_config=settings.ttsConfig))
        speech_sum_sec = sum(d_ms / 1000.0 for _, _, d_ms in synth_items)

        qa = {}
        mp4_path, total_dur = render_threads_video(
            planned_post, synth_items, settings, "v61_media_test", tmp_path, qa_out=qa
        )
        assert mp4_path.is_file()
        # Both OP and Comment add ~2.2s Phase-2 reveal each (+4.4s beyond pure speech!)
        assert total_dur >= speech_sum_sec + 3.8
        assert qa.get("videoResolution") == "1080x1920"
        assert qa.get("hasAudioStream") is True
        _, max_db = measure_audio_volume_db(mp4_path)
        assert max_db > -35.0
    finally:
        for p in uploaded_paths:
            if p.exists():
                p.unlink()
        if mp4_path is not None and mp4_path.exists():
            mp4_path.unlink()



