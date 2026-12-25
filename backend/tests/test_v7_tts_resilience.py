"""
Lỗi A regression tests: Edge-TTS per-beat diagnostics, retry/fallback, disk cache
and never silently replacing good Neural beats with `macos_Linh`.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import re
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock

import numpy as np
import pytest

from backend.director_v7 import audio_pipeline as ap
from backend.director_v7.demos import build_demo_saigon_alley_v7
from backend.providers import audio_mastering as am

SR = 48000


def _tone_pcm(duration_sec: float = 0.6, freq: float = 175.0) -> np.ndarray:
    n = int(round(duration_sec * SR))
    t = np.arange(n, dtype=np.float32) / float(SR)
    return (0.09 * np.sin(2.0 * np.pi * freq * t)).astype(np.float32)


def _mp3_bytes(duration_sec: float = 0.7) -> bytes:
    return am._encode_pcm_to_mp3_bytes(_tone_pcm(duration_sec), sample_rate=SR)


class _FakeConnectionClosed(Exception):
    close_code = 1006


def _four_beat_storyboard() -> Dict[str, Any]:
    sb = copy.deepcopy(build_demo_saigon_alley_v7("YTBER"))
    base_beats = sb["beats"]
    texts = [
        "Nhịp một giữ nguyên giọng Neural tốt.",
        "Nhịp hai gặp lỗi kết nối máy chủ.",
        "Nhịp ba giữ nguyên giọng Neural tốt.",
        "Nhịp bốn giữ nguyên giọng Neural tốt.",
    ]
    beats: List[Dict[str, Any]] = []
    for i in range(4):
        beat = copy.deepcopy(base_beats[i % len(base_beats)])
        beat["beatId"] = f"beat_{i + 1:02d}"
        beat["beatIndex"] = i
        beat["title"] = f"Nhịp {i + 1}"
        beat["speech"] = {"mode": "narrator", "speakerId": None, "lipSyncTargetId": None, "text": texts[i]}
        beat["durationSec"] = 1.5
        beat["sfx"] = []
        beat["staging"] = []
        beats.append(beat)
    sb["beats"] = beats
    sb["fps"] = 30
    return sb


def test_sanitize_punctuation_only_text_never_returns_dot():
    for raw in ("…", "...", "!!!", '""', "—", "   ", "'"):
        out = am._sanitize_vietnamese_tts_text(raw, 0)
        assert re.search(r"[^\W_]", out, flags=re.UNICODE), f"{raw!r} -> {out!r} has no speakable char"
        assert out[-1] in ".!?", f"{raw!r} -> {out!r} missing terminal punctuation"
        assert out.strip(".!? ") != "", f"{raw!r} -> {out!r} is still punctuation-only"
    ellipsis_out = am._sanitize_vietnamese_tts_text(
        "Nghĩa quân thắng lợi... quân giặc thua tan tác.", 0
    )
    assert "Quân giặc" in ellipsis_out, ellipsis_out


def test_cache_lookup_honors_alternate_per_beat_rate(tmp_path, monkeypatch):
    monkeypatch.setenv("YTBSHORTS_TTS_CACHE_DIR", str(tmp_path / "cache"))
    text = "Một beat đã tổng hợp ở tốc độ năng lượng riêng."
    voice = "vi-VN-NamMinhNeural"
    pcm = _tone_pcm(0.6)
    am._write_tts_beat_cache_pcm(text, voice, "+6%", pcm, sample_rate=SR, source="unit-test")
    # Story-level rate +4% misses unless the per-beat alternate rate (+6%) is supplied.
    assert am._read_tts_beat_cache(text, voice, "+4%", sample_rate=SR) is None
    hit = am._read_tts_beat_cache(text, voice, "+4%", sample_rate=SR, candidate_rates=["+6%"])
    assert hit is not None and len(hit) >= int(0.5 * SR)


def test_detailed_tts_logs_failures_retries_fallback_and_cache(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("YTBSHORTS_TTS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(am.asyncio, "sleep", AsyncMock())
    mp3 = _mp3_bytes(0.7)
    calls: List[Dict[str, Any]] = []
    state = {"n": 0}

    async def fake_stream(text, voice, rate=None, timeout_sec=25.0, boundary=None):
        calls.append({"text": text, "voice": voice, "rate": rate, "boundary": boundary, "timeout": timeout_sec})
        state["n"] += 1
        if state["n"] <= 2:
            raise _FakeConnectionClosed("close code 1006 received: turn.start, response")
        return mp3, []

    monkeypatch.setattr(am, "_edge_tts_stream_with_boundaries", fake_stream)
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    text = "Thế kỷ XV, giặc Minh đô hộ nước ta."
    voice = "vi-VN-NamMinhNeural"

    with caplog.at_level(logging.WARNING, logger="backend.providers.audio_mastering"):
        pcm, diag = asyncio.run(
            am._synthesize_sentence_edge_tts_detailed(
                norm_text=text,
                locked_voice=voice,
                rate="+4%",
                tmp_dir=str(work_dir),
                scene_idx=0,
                sample_rate=SR,
                timeout_sec=35.0,
                max_attempts=4,
                beat_label="#7(beat_07)",
            )
        )

    assert pcm is not None and len(pcm) > int(0.3 * SR)
    assert diag["ok"] is True and diag["cached"] is False
    assert len(diag["attempts"]) == 3
    assert diag["attempts"][0]["ok"] is False
    assert diag["attempts"][0]["errorType"] == "_FakeConnectionClosed"
    assert diag["attempts"][0]["closeCode"] == 1006
    assert diag["attempts"][0]["rate"] == "+4%"
    assert diag["attempts"][1]["ok"] is False and diag["attempts"][1]["boundary"] is None
    assert diag["attempts"][2]["ok"] is True
    assert diag["attempts"][2]["rate"] is None
    # Attempt schedule: requested rate -> rate=None with default boundary -> boundary=None explicitly.
    assert calls[0]["rate"] == "+4%"
    assert calls[1]["rate"] == "+4%" and calls[1]["boundary"] is None
    assert calls[2]["rate"] is None and calls[2]["boundary"] == "SentenceBoundary"
    assert "beat=#7(beat_07)" in caplog.text
    assert "close=1006" in caplog.text
    assert "thử 3 lần" in am.describe_tts_diag(diag)

    cache_files = list((tmp_path / "cache").glob("*.mp3"))
    assert len(cache_files) == 1, "successful fallback attempt must persist per-beat disk cache"
    # Cache written under the actual rate used (default +0%) is reused for a +4% request.
    calls.clear()
    pcm2, diag2 = asyncio.run(
        am._synthesize_sentence_edge_tts_detailed(
            norm_text=text,
            locked_voice=voice,
            rate="+4%",
            tmp_dir=str(work_dir),
            scene_idx=0,
            sample_rate=SR,
            timeout_sec=35.0,
            max_attempts=4,
            beat_label="#7(beat_07)",
        )
    )
    assert pcm2 is not None and diag2["cached"] is True
    assert calls == [], "cached beat must not hit Edge-TTS network again"


def test_batch_tts_caches_every_good_beat_and_only_retries_failed_beat(tmp_path, monkeypatch):
    monkeypatch.setenv("YTBSHORTS_TTS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(am.asyncio, "sleep", AsyncMock())
    mp3 = _mp3_bytes(3.2)
    calls: List[Dict[str, Any]] = []

    async def fake_stream(text, voice, rate=None, timeout_sec=25.0, boundary=None):
        calls.append({"text": text, "rate": rate, "boundary": boundary})
        if "lỗi" in str(text).lower():
            raise _FakeConnectionClosed("close code 1006 received: turn.start, response")
        return mp3, []

    monkeypatch.setattr(am, "_edge_tts_stream_with_boundaries", fake_stream)
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    texts = [
        "Nhịp một đọc tốt.",
        "Nhịp hai bị lỗi mạng.",
        "Nhịp ba đọc tốt.",
        "Nhịp bốn đọc tốt.",
    ]
    voice = "vi-VN-NamMinhNeural"

    result = asyncio.run(
        am._synthesize_batch_chunks_locked(
            scene_texts=texts,
            locked_voice=voice,
            rate="+4%",
            tmp_dir=str(work_dir),
            sample_rate=SR,
            num_chunks=2,
            timeout_sec=5.0,
            max_attempts=4,
        )
    )
    assert result is None, "batch must report incomplete when one beat persistently fails"

    for idx in (0, 2, 3):
        cached = am._read_tts_beat_cache(texts[idx], voice, "+4%", sample_rate=SR)
        assert cached is not None and len(cached) > int(0.2 * SR), f"good beat #{idx} was not cached"
    assert am._read_tts_beat_cache(texts[1], voice, "+4%", sample_rate=SR) is None
    # Failed text was retried alone, never causing successful beats to be dropped from cache.
    assert any("lỗi" in c["text"].lower() for c in calls)
    assert all("Nhịp một" not in c["text"] or "lỗi" in c["text"].lower() for c in calls if c["rate"] is None)


def test_audio_pipeline_raises_exact_failed_beat_without_macos_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("YTBSHORTS_TTS_CACHE_DIR", str(tmp_path / "cache"))
    sb = _four_beat_storyboard()
    good_pcm = _tone_pcm(0.6)
    read_calls: List[str] = []
    detailed_calls: List[Dict[str, Any]] = []
    fallback_calls: List[List[str]] = []

    async def fake_batch(**kwargs):
        return None

    def fake_read_cache(text, voice, rate, sample_rate=48000, **kwargs):
        read_calls.append(text)
        if "lỗi" in text.lower():
            return None
        return good_pcm.copy()

    async def fake_detailed(**kwargs):
        detailed_calls.append(kwargs)
        if "lỗi" not in kwargs["norm_text"].lower():
            raise AssertionError(f"good beat should have been served from cache: {kwargs['norm_text']!r}")
        return None, {
            "ok": False,
            "attempts": [
                {
                    "attempt": 1,
                    "ok": False,
                    "errorType": "ConnectionClosedBeforeAudio",
                    "closeCode": 1006,
                    "errorMessage": "close code 1006 received: turn.start, response",
                    "rate": "+4%",
                    "boundary": "SentenceBoundary",
                }
            ],
        }

    def fake_fallback(texts, **kwargs):
        fallback_calls.append(list(texts))
        return [good_pcm.copy() for _ in texts], "macos_Linh"

    monkeypatch.setattr(ap, "_synthesize_batch_chunks_locked", fake_batch)
    monkeypatch.setattr(am, "_read_tts_beat_cache", fake_read_cache)
    monkeypatch.setattr(ap, "_synthesize_sentence_edge_tts_detailed", fake_detailed)
    monkeypatch.setattr(ap, "_synthesize_uniform_macos_fallback", fake_fallback)

    async def _consume(**kwargs):
        events = []
        async for evt in ap.synthesize_v7_storyboard_audio_stream(
            storyboard=sb,
            output_m4a_path=str(tmp_path / "out.m4a"),
            **kwargs,
        ):
            events.append(evt)
        return events

    with pytest.raises(RuntimeError) as exc_info:
        asyncio.run(_consume())
    msg = str(exc_info.value)
    assert "không tổng hợp được 1/4 beat" in msg
    assert "beat #2" in msg
    assert "ConnectionClosedBeforeAudio" in msg and "close=1006" in msg
    assert fallback_calls == [], "default policy must NEVER silently call macOS fallback"
    assert len(detailed_calls) == 1 and "lỗi" in detailed_calls[0]["norm_text"].lower()
    assert len(read_calls) == 4, "all beats must first check the per-beat cache; only failed beat hits network"


def test_audio_pipeline_locked_narrator_failure_preserves_success_disk_cache_and_reports_beat(tmp_path, monkeypatch):
    monkeypatch.setenv("YTBSHORTS_TTS_CACHE_DIR", str(tmp_path / "cache"))
    sb = _four_beat_storyboard()
    good_pcm = _tone_pcm(0.6)
    profile: Dict[str, Any] = {}
    detailed_calls: List[Dict[str, Any]] = []
    fallback_calls: List[List[str]] = []

    async def fake_batch(**kwargs):
        profile.update({
            "voice": kwargs["locked_voice"],
            "rate": kwargs["rate"],
            "texts": list(kwargs["scene_texts"]),
        })
        for text in profile["texts"]:
            if "lỗi" not in text.lower():
                am._write_tts_beat_cache_pcm(
                    text, profile["voice"], profile["rate"], good_pcm,
                    sample_rate=SR, source="offline-lock-test",
                )
        return None

    async def fake_detailed(**kwargs):
        detailed_calls.append(kwargs)
        assert "lỗi" in kwargs["norm_text"].lower()
        assert kwargs["locked_voice"] == "vi-VN-NamMinhNeural"
        assert kwargs["max_attempts"] == 5
        attempts = [
            {
                "attempt": index + 1,
                "ok": False,
                "errorType": "ConnectionClosedBeforeAudio",
                "closeCode": 1006,
                "errorMessage": "close code 1006 received: turn.start, response",
            }
            for index in range(kwargs["max_attempts"])
        ]
        return None, {"ok": False, "attempts": attempts}

    def fake_fallback(texts, **kwargs):
        fallback_calls.append(list(texts))
        return [good_pcm.copy() for _ in texts], "macos_Linh"

    monkeypatch.setattr(ap, "_synthesize_batch_chunks_locked", fake_batch)
    monkeypatch.setattr(ap, "_synthesize_sentence_edge_tts_detailed", fake_detailed)
    monkeypatch.setattr(ap, "_synthesize_uniform_macos_fallback", fake_fallback)

    async def _consume():
        async for _evt in ap.synthesize_v7_storyboard_audio_stream(
            storyboard=sb,
            output_m4a_path=str(tmp_path / "must_not_mix.m4a"),
            beat_fallback_policy="fill_failed",
        ):
            pass

    with pytest.raises(ap.V7TTSBeatSynthesisError) as exc_info:
        asyncio.run(_consume())

    failure = exc_info.value
    assert len(failure.failed_beats) == 1
    failed = failure.failed_beats[0]
    assert failed["beat_id"] == "beat_02"
    assert failed["voice"] == "vi-VN-NamMinhNeural"
    assert failed["close_code"] == 1006
    assert "close=1006" in failed["reason"]
    assert "failed_beats=" in str(failure)
    assert len(detailed_calls) == 1
    assert detailed_calls[0]["locked_voice"] == profile["voice"] == "vi-VN-NamMinhNeural"
    assert fallback_calls == [], "even explicit partial-fill policy must not mix a different narrator voice"

    successful_texts = [text for text in profile["texts"] if "lỗi" not in text.lower()]
    assert len(list((tmp_path / "cache").glob("*.mp3"))) == 3
    for text in successful_texts:
        assert am._read_tts_beat_cache(
            text, profile["voice"], profile["rate"], sample_rate=SR, allow_default_rate_fallback=False
        ) is not None
    failed_text = next(text for text in profile["texts"] if "lỗi" in text.lower())
    assert am._read_tts_beat_cache(
        failed_text, profile["voice"], profile["rate"], sample_rate=SR, allow_default_rate_fallback=False
    ) is None
    assert not (tmp_path / "must_not_mix.m4a").exists()


# ---------------------------------------------------------------------------
# Audit A1: retry "simplified text" must NEVER drop/truncate spoken words
# ---------------------------------------------------------------------------

_AUDIT_A1_27_BEAT_TEXTS = [
    "Đừng bao giờ tin dòng chữ trả góp 0%.",
    "Cửa hàng không hề cho bạn mượn tiền miễn phí đâu.",
    "Minh ghé cửa hàng mua điện thoại 30 triệu.",
    "Anh lấy gói 0% nhé, mỗi tháng trả nhẹ lắm.",
    "Nghe hời quá, khỏi tốn lãi mà vẫn có máy xài ngay.",
    "Nhưng khoan ký vội, hãy xem tiền chảy về túi ai.",
    "Bí mật đầu tiên nằm ngay trong phí chuyển đổi hồ sơ.",
    "Khoản phí vài phần trăm thường cộng thẳng vào kỳ đầu.",
    "Thậm chí, bạn mất luôn gói giảm giá khi trả thẳng.",
    "Cửa hàng còn chịu phần lãi thay bạn với ngân hàng.",
    "Tại sao họ vẫn vui vẻ trả thay khoản lãi đó?",
    "Vì chi phí đó đã nằm sẵn trong giá niêm yết rồi.",
    "Nếu không trả góp, giá thật có thể thấp hơn vài triệu.",
    "Chữ 0% làm não bạn tắt chế độ cảnh giác.",
    "30 triệu bỗng trông rẻ như vài triệu mỗi tháng.",
    "Đây chính là lúc bẫy tâm lý thứ hai sập xuống.",
    "Bạn tưởng mình còn dư tiền, nên lại quẹt thêm món khác.",
    "Chỉ sau nửa năm, ba khoản góp nhỏ gộp thành gánh nặng.",
    "Và chỉ cần trễ hẹn một ngày, lãi phạt sẽ kích hoạt.",
    "Khi đó, phí phạt còn cao hơn cả lãi vay thường.",
    "Thế mua trả góp luôn là dại dột sao?",
    "Không hẳn, nếu bạn biết ba câu hỏi sinh tồn này.",
    "Một là so tổng số tiền góp với giá trả thẳng.",
    "Hai là hỏi kỹ phí hồ sơ và phí phạt trả trễ.",
    "Ba là chỉ góp khi đã có sẵn tiền mặt trong ví.",
    "Hãy kiểm tra đủ ba điều đó trước khi đặt bút ký.",
    "Lưu video này lại để tỉnh táo trước mọi ưu đãi.",
]


def test_audit_a1_retry_simplify_never_drops_any_spoken_word_across_27_beats():
    from backend.providers.tts_engine import VietnameseTextNormalizer

    norm = VietnameseTextNormalizer()
    for idx, raw in enumerate(_AUDIT_A1_27_BEAT_TEXTS):
        sanitized = am._sanitize_vietnamese_tts_text(raw, idx)
        normalized = norm.normalize(raw)
        for source in (sanitized, normalized):
            simplified = am._simplify_tts_text_for_retry(source)
            src_tokens = am._tts_spoken_tokens(source)
            out_tokens = am._tts_spoken_tokens(simplified)
            assert out_tokens == src_tokens, (
                f"beat #{idx + 1} spoken words changed in retry simplification: "
                f"{src_tokens!r} != {out_tokens!r}\nsource={source!r}\nsimplified={simplified!r}"
            )
            assert simplified and simplified[-1] in ".!?"


def test_audit_a1_retry_simplify_preserves_nfd_unicode_symbols_and_quotes():
    import unicodedata

    cases = [
        'Tiếng Việt có dấu: "Trả góp 0% lãi suất" — đừng ký vội!',
        "Giá 30.000.000đ, phí 7,5% và $99 (khoảng €90) — hãy kiểm tra!",
        "Xin chào… thế giới!!! (Đừng bỏ sót chữ nào) [kể cả trong ngoặc]",
        "Cửa hàng hứa “miễn phí” nhưng thực ra không hề miễn phí.",
    ]
    for raw in cases:
        nfd = unicodedata.normalize("NFD", raw)
        sanitized = am._sanitize_vietnamese_tts_text(nfd, 0)
        simplified = am._simplify_tts_text_for_retry(sanitized)
        expanded_src = am._expand_tts_spoken_symbols(sanitized)
        assert am._tts_spoken_tokens(simplified) == am._tts_spoken_tokens(expanded_src)
        # NFD combining marks must not be stripped: every word token is intact.
        assert len(am._tts_spoken_tokens(simplified)) >= len(am._tts_spoken_tokens(raw)) - 1
        # Quotes/brackets/markup are removed, never words.
        for forbidden in ('"', "[", "]", "(", ")", "*"):
            assert forbidden not in simplified
        # Spoken symbol expansion preserves meaning instead of dropping `$` / `€` / `&`.
        if "$" in raw:
            assert "đô la" in simplified.lower()
        if "%" in raw:
            assert "phần trăm" in simplified.lower()


def test_audit_a1_retry_attempt_success_caches_original_norm_text_key(tmp_path, monkeypatch):
    import json

    monkeypatch.setenv("YTBSHORTS_TTS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(am.asyncio, "sleep", AsyncMock())
    mp3 = _mp3_bytes(2.2)
    attempts: List[Dict[str, Any]] = []

    async def fake_stream(text, voice, rate=None, timeout_sec=25.0, boundary=None):
        attempts.append({"text": text, "boundary": boundary})
        # First 4 attempts fail (simulating transient 1006); attempt 5 uses simplified text.
        if len(attempts) < 5:
            raise _FakeConnectionClosed("close code 1006 received")
        return mp3, []

    monkeypatch.setattr(am, "_edge_tts_stream_with_boundaries", fake_stream)
    norm_text = 'Cửa hàng hứa "miễn phí" — nhưng phí ẩn 7,5%!'
    pcm, diag = asyncio.run(
        am._synthesize_sentence_edge_tts_detailed(
            norm_text=norm_text,
            locked_voice="vi-VN-NamMinhNeural",
            rate=None,
            tmp_dir=str(tmp_path),
            scene_idx=0,
            sample_rate=SR,
            timeout_sec=10.0,
            max_attempts=5,
            beat_label="#1",
        )
    )
    assert pcm is not None and diag["ok"] is True and diag["cached"] is False
    assert len(attempts) == 5
    assert am._tts_spoken_tokens(attempts[-1]["text"]) == am._tts_spoken_tokens(
        am._expand_tts_spoken_symbols(norm_text)
    )
    # Cache must be keyed under the ORIGINAL norm_text so future renders get a HIT.
    key, mp3_path, meta_path = am._tts_cache_paths(norm_text, "vi-VN-NamMinhNeural", None)
    assert (tmp_path / "cache" / f"{key}.mp3").is_file()
    meta = json.loads((tmp_path / "cache" / f"{key}.json").read_text(encoding="utf-8"))
    assert meta["text"] == norm_text
    cached = am._read_tts_beat_cache(norm_text, "vi-VN-NamMinhNeural", None, sample_rate=SR)
    assert cached is not None
