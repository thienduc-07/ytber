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
        assert v_streams[0]["width"] == 1920
        assert v_streams[0]["height"] == 1080
        assert v_streams[0]["codec_name"] == "h264"
        assert len(a_streams) == 1
        assert a_streams[0]["codec_name"] == "aac"
        assert float(probe["format"]["duration"]) > 4.0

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
