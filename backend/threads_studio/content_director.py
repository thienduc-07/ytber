"""
AI Content & Pacing Director (`content_director.py`) for Threads Reader Studio V6.

Reads OP + strictly verified real comments (ZERO fabrication!) and builds a complete catchy plan:
  - Auto-selects Pacing Profile:
      * 1–3 comments -> `micro_short` ("Micro-Short Kịch Tính (15–25s)")
      * 4+ comments  -> `viral_escalation` ("Viral Escalation (30–55s)") with emotional arc ordering
  - Distills optional concise `hookHeadline` if OP is long
  - Auto-detects 2-clause twist comments for `||` Punchline Reveal
  - Assigns non-repeating contrasting personas from the Unified Voice Engine
  - Assigns smart Meme Pairs (`VIRAL_MEME_PAIRS`) capped at <= 50% of comments (never spamming!)
"""

from __future__ import annotations

import os
import re
from typing import Dict, List, Optional, Tuple

from backend.shared.voice_engine import get_unified_personas, load_unified_voice_config
from .meme_library import build_meme_pair_from_preset, pick_meme_pair_preset_for_emotion
from .planner import (
    classify_emotion_local,
    estimate_speech_seconds,
    format_tts_prosody,
    infer_vietnamese_gender,
    normalize_vietnamese_for_tts,
)
from .schemas import (
    AiDirectPlanBeat,
    AiDirectPlanResponse,
    EmotionType,
    MemePairSpec,
    ReactionPunchlineSpec,
    ThreadsItem,
    ThreadsPostData,
    VoiceProfile,
)

_EMOTION_WIGGLE_MAP = {
    "laugh": "bounce_hop",
    "shock": "shake_intense",
    "angry": "shake_intense",
    "sad": "float_wobble",
    "love": "float_wobble",
    "thinking": "wiggle_pendulum",
    "sarcastic": "wiggle_pendulum",
    "neutral": "wiggle_pendulum",
}

# Emotional intensity weight for Viral Escalation ordering (setup -> witty build -> shock/laugh climax)
_CLIMAX_SCORE: Dict[EmotionType, float] = {
    "neutral": 1.0,
    "thinking": 1.6,
    "love": 2.0,
    "sad": 2.6,
    "sarcastic": 3.4,
    "laugh": 4.0,
    "angry": 4.3,
    "shock": 4.8,
}

_TWIST_CUE_RE = re.compile(
    r"(?i)\b(ai ngờ|nhưng mà|nhma|nma|hóa ra|tưởng|ai dè|cuối cùng|xong cuối|rốt cuộc|chốt lại)\b"
)


def _distill_hook_headline(op_text: str, angle: str = "auto") -> Tuple[str, bool]:
    """Generate a concise curiosity hook from OP; recommend enabling only if OP is long (>95 chars)."""
    clean = re.sub(r"\s+", " ", (op_text or "").strip())
    if not clean:
        return "Câu chuyện đang gây bão trên Threads...", False

    # Take first sentence or first 64 chars cleanly at word boundary
    first_sent = re.split(r"(?<=[.!?])\s+|\n", clean)[0].strip()
    base = first_sent if 14 <= len(first_sent) <= 68 else clean
    if len(base) > 64:
        base = base[:62].rsplit(" ", 1)[0].rstrip(" ,;:-") + "..."

    prefix = ""
    if angle == "dramatic" and not base.endswith("?"):
        prefix = "Căng cực: "
    elif angle == "comedy" and not base.endswith("?"):
        prefix = "Cười xỉu: "

    headline = (prefix + base).strip()
    recommend_show = len(clean) > 105
    return headline, recommend_show


def _should_enable_punchline_reveal(text: str) -> bool:
    s = (text or "").strip()
    if not s or len(s) < 18:
        return False
    if "||" in s:
        return True
    lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
    if len(lines) >= 2 and len(lines[-1]) >= 4:
        return True
    if "?" in s:
        q = s.find("?")
        tail = s[q + 1 :].strip(" \n-–—:")
        if len(tail) >= 4:
            return True
    if _TWIST_CUE_RE.search(s) and len(s) >= 34:
        return True
    return False


def _order_comments_for_viral_arc(
    comments: List[ThreadsItem],
    angle: str = "auto",
    variation_seed: int = 0,
) -> List[ThreadsItem]:
    """
    Order 4+ comments along a Viral Escalation arc:
      - First: clearest relatable/setup comment (readable length, solid engagement)
      - Middle: rising witty/funny escalation
      - Last (Climax): highest-intensity shock/laugh/sarcastic punchline!
    """
    if len(comments) <= 3:
        # For Micro-Short (1–3 comments), put the punchiest comment LAST for maximum payoff!
        if len(comments) >= 2:
            scored = sorted(
                enumerate(comments),
                key=lambda pair: (
                    _CLIMAX_SCORE.get(pair[1].emotion, 1.5)
                    + (0.9 if _should_enable_punchline_reveal(pair[1].displayText) else 0.0)
                    + min(1.5, (pair[1].likeCount or 0) / 1500.0)
                ),
            )
            climax_idx = scored[-1][0]
            others = [c for i, c in enumerate(comments) if i != climax_idx]
            return [*others, comments[climax_idx]]
        return list(comments)

    def _punch_score(c: ThreadsItem) -> float:
        base = _CLIMAX_SCORE.get(c.emotion, 1.5)
        if angle == "comedy" and c.emotion in ("laugh", "sarcastic"):
            base += 1.4
        elif angle == "dramatic" and c.emotion in ("shock", "angry", "sad"):
            base += 1.4
        if _should_enable_punchline_reveal(c.displayText):
            base += 0.95
        if any(k in (c.displayText or "") for k in ("!", "?", "💀", "😂", "😱", "😭")):
            base += 0.35
        base += min(1.5, (c.likeCount or 0) / 1800.0)
        return base

    def _opener_score(c: ThreadsItem) -> float:
        n = len((c.displayText or "").strip())
        len_fit = 1.8 if 28 <= n <= 125 else 0.8
        relatable = 1.2 if c.emotion in ("neutral", "thinking", "sarcastic", "laugh") else 0.5
        return len_fit + relatable + min(1.2, (c.likeCount or 0) / 1500.0)

    pool = list(comments)
    # 1. Pick strongest climax closer (rotate among top-2 on variation_seed > 0)
    by_climax = sorted(pool, key=_punch_score, reverse=True)
    climax_pick = by_climax[min(variation_seed % 2, len(by_climax) - 1)]
    remaining = [c for c in pool if c.id != climax_pick.id]

    # 2. Pick clearest opener
    by_open = sorted(remaining, key=_opener_score, reverse=True)
    opener_pick = by_open[min((variation_seed // 2) % 2, len(by_open) - 1)]
    middle = [c for c in remaining if c.id != opener_pick.id]

    # 3. Escalate middle comments from lower intensity -> higher intensity
    middle.sort(key=_punch_score)
    return [opener_pick, *middle, climax_pick]


def _pick_contrasting_persona(
    item: ThreadsItem,
    prev_persona_id: Optional[str],
    personas: List[VoiceProfile],
    idx: int,
    variation_seed: int = 0,
) -> VoiceProfile:
    gender = item.gender if item.gender in ("male", "female") else infer_vietnamese_gender(item.displayName, item.username)
    # Exclude Adam ElevenLabs unless ElevenLabs provider is active with API key
    cfg = load_unified_voice_config()
    allow_eleven = bool(cfg.provider == "elevenlabs_v3" and (cfg.elevenApiKey or os.getenv("ELEVENLABS_API_KEY")))
    candidates = [
        p for p in personas
        if (allow_eleven or p.personaId != "adam_eleven_viral")
        and p.personaId != prev_persona_id
    ]
    if not candidates:
        candidates = list(personas)

    gender_cands = [
        p for p in candidates
        if (gender == "female" and ("HoaiMy" in p.voiceId or str(p.personaId or "").startswith("female")))
        or (gender == "male" and ("NamMinh" in p.voiceId or str(p.personaId or "").startswith(("male", "adam"))))
    ]
    pool = gender_cands or candidates
    return pool[(idx + variation_seed) % len(pool)].model_copy(deep=True)


def direct_threads_story(
    post: ThreadsPostData,
    angle: str = "auto",
    variation_seed: int = 0,
    enable_llm: bool = False,
) -> AiDirectPlanResponse:
    """
    Build a complete catchy directing plan STRICTLY from OP + real comments (ZERO fabricated comments).
    """
    updated_post = post.model_copy(deep=True)
    unified_cfg = load_unified_voice_config()
    personas = get_unified_personas()

    # 1. Refresh emotion + clean Vietnamese TTS normalization on OP and all real comments
    op = updated_post.op
    op.emotion = classify_emotion_local(op.displayText)
    op.wiggleStyle = _EMOTION_WIGGLE_MAP.get(op.emotion, "wiggle_pendulum")  # type: ignore[assignment]
    op.gender = infer_vietnamese_gender(op.displayName, op.username)  # type: ignore[assignment]
    op_norm = normalize_vietnamese_for_tts(op.displayText, extra_dict=unified_cfg.customPronunciationDict)
    op.ttsText = format_tts_prosody(op_norm, op.emotion, auto_prosody_tags=unified_cfg.autoProsodyTags)

    # OP gets user's default synced persona (e.g. Adam Biểu Cảm or Female Storyteller)
    op_vp = next(
        (p for p in personas if p.personaId == unified_cfg.defaultPersonaId),
        personas[0],
    ).model_copy(deep=True)
    if op_vp.personaId == "adam_eleven_viral" and not (unified_cfg.elevenApiKey or os.getenv("ELEVENLABS_API_KEY")):
        op_vp = next((p for p in personas if p.personaId == "adam_viral_free"), personas[0]).model_copy(deep=True)
    op.voiceProfile = op_vp

    real_comments = [c for c in updated_post.comments if c.enabled]
    for ci, c in enumerate(real_comments):
        c.emotion = classify_emotion_local(c.displayText)
        c.wiggleStyle = _EMOTION_WIGGLE_MAP.get(c.emotion, "wiggle_pendulum")  # type: ignore[assignment]
        c.gender = infer_vietnamese_gender(c.displayName, c.username)  # type: ignore[assignment]
        c_norm = normalize_vietnamese_for_tts(c.displayText, extra_dict=unified_cfg.customPronunciationDict)
        c.ttsText = format_tts_prosody(c_norm, c.emotion, auto_prosody_tags=unified_cfg.autoProsodyTags)

    n_comments = len(real_comments)
    is_micro = n_comments <= 3
    pacing_profile = "micro_short" if is_micro else "viral_escalation"

    # 2. Order comments by dramatic arc (NEVER adding or fabricating comments!)
    ordered_comments = _order_comments_for_viral_arc(real_comments, angle=angle, variation_seed=variation_seed)
    disabled_comments = [c for c in updated_post.comments if not c.enabled]

    # 3. Choose contrasting personas (no identical adjacent persona) + punchline reveal + stacked replies
    prev_persona_id = op.voiceProfile.personaId
    for idx, c in enumerate(ordered_comments):
        c.voiceProfile = _pick_contrasting_persona(
            c, prev_persona_id=prev_persona_id, personas=personas, idx=idx, variation_seed=variation_seed
        )
        prev_persona_id = c.voiceProfile.personaId
        c.punchlineReveal = _should_enable_punchline_reveal(c.displayText)
        # Auto-stack short direct replies under parent comment
        c.stackedWithPrev = bool(
            idx > 0
            and (c.role == "reply" or c.parentCommentId == ordered_comments[idx - 1].id)
            and len(c.displayText or "") <= 115
        )

    # 4. Assign Meme Pairs smartly (NEVER > 50% of comments, and NEVER clash with a comment's own attached image!)
    def _has_active_attached_media(it: ThreadsItem) -> bool:
        return bool(
            (it.localMediaPaths or it.mediaUrls)
            and getattr(it, "attachedMedia", None) is not None
            and it.attachedMedia.enabled
            and it.attachedMedia.revealMode != "off"
        )

    eligible_for_meme = [i for i, c in enumerate(ordered_comments) if not _has_active_attached_media(c)]
    max_combos = 1 if len(eligible_for_meme) in (1, 2) else max(1, min(3, len(eligible_for_meme) // 2)) if eligible_for_meme else 0
    combo_indices: List[int] = []
    if eligible_for_meme and max_combos > 0:
        ranked_for_meme = sorted(
            eligible_for_meme,
            key=lambda i: (
                (2.5 if i == n_comments - 1 else 0.0)
                + _CLIMAX_SCORE.get(ordered_comments[i].emotion, 1.5)
                + (1.0 if ordered_comments[i].punchlineReveal else 0.0)
            ),
            reverse=True,
        )
        for cand_i in ranked_for_meme:
            if len(combo_indices) >= max_combos:
                break
            if n_comments >= 4 and any(abs(cand_i - existing) == 1 for existing in combo_indices):
                continue
            combo_indices.append(cand_i)
        if not combo_indices and eligible_for_meme:
            combo_indices.append(eligible_for_meme[-1])

    for idx, c in enumerate(ordered_comments):
        if idx in combo_indices:
            preset = pick_meme_pair_preset_for_emotion(c.emotion, seed_index=idx + variation_seed)
            pair = build_meme_pair_from_preset(preset.id, seed_index=idx + variation_seed)
            c.memePair = pair
            # Sync legacy `reactionPunchline` cleanly so backward-compatible UI & SFX cues stay aligned
            c.reactionPunchline = ReactionPunchlineSpec(
                enabled=True,
                reactionId=pair.secondaryReactionId or pair.primaryReactionId or "smart_sfx_only",
                sfxId=pair.sfxId,
                placement="below_card",
                chromaKeyGreen=pair.chromaKeyGreen,
                durationSec=1.45,
                emotion=preset.secondaryEmotion,
                assetPath=pair.secondaryAssetPath or pair.primaryAssetPath,
                assetUrl=pair.secondaryAssetUrl or pair.primaryAssetUrl,
                useAssetAudio=True,
            )
        else:
            c.memePair = MemePairSpec(mode="none")
            c.reactionPunchline = ReactionPunchlineSpec(
                enabled=False,
                reactionId="smart_sfx_only",
                sfxId="laugh_burst.wav",
                placement="below_card",
                durationSec=1.35,
            )

    updated_post.comments = [*ordered_comments, *disabled_comments]

    hook_headline, use_hook = _distill_hook_headline(op.displayText, angle=angle)
    updated_post.topicTitle = hook_headline

    est_dur = round(
        sum(
            estimate_speech_seconds(it.ttsText or it.displayText)
            + (
                float(it.attachedMedia.displayDurationSec)
                if (_has_active_attached_media(it) and it.attachedMedia.revealMode == "after_text")
                else 0.0
            )
            + (1.35 if (it.memePair and it.memePair.mode != "none") else 0.0)
            for it in [op, *ordered_comments]
        )
        / max(0.85, unified_cfg.postSpeed)
        + 0.4,
        1,
    )
    if is_micro:
        pacing_label = "Micro-Short Kịch Tính (15–25s)"
        rec_speed = 1.18 if angle != "dramatic" else 1.14
        summary = (
            f"Bài có đúng {n_comments} bình luận thật -> Chọn nhịp Micro-Short vào thẳng Hook 00:00, "
            f"nhấn mạnh tương phản OP vs bình luận và đặt {len(combo_indices)} cú chốt Meme Combo đắt giá nhất ở cao trào."
        )
    else:
        pacing_label = "Viral Escalation (30–55s)"
        rec_speed = 1.20 if angle == "fast_punch" else 1.18
        summary = (
            f"Sắp xếp {n_comments} bình luận thật theo đường cong cảm xúc: Mở màn dễ hiểu -> Tăng nhiệt -> "
            f"Chốt hạ bằng bình luận gắt nhất kèm {len(combo_indices)} Cặp Meme chọn lọc (không spam)."
        )

    rec_bgm = "happy_lofi_bounce" if angle == "comedy" else "playful_arcade_bossa"
    rec_outro = "tv_static" if angle == "dramatic" else "punch_out"

    beats: List[AiDirectPlanBeat] = [
        AiDirectPlanBeat(
            itemId=op.id,
            role="op",
            displayName=op.displayName,
            emotion=op.emotion,
            personaId=str(op.voiceProfile.personaId or "adam_viral_free"),
            punchlineReveal=False,
            stackedWithPrev=False,
            memePairMode="none",
            note="Mở màn Instant Hook 00:00 — Dẫn vấn đề chính",
        )
    ]
    for idx, c in enumerate(ordered_comments):
        role_note = (
            "Cú chốt hạ cuối video (Climax)"
            if idx == len(ordered_comments) - 1
            else ("Mở đầu tương phản" if idx == 0 else f"Leo thang cảm xúc #{idx + 1}")
        )
        if c.punchlineReveal:
            role_note += " · Bung dòng chốt ||"
        if c.stackedWithPrev:
            role_note += " · Nối dưới cmt trước"
        beats.append(
            AiDirectPlanBeat(
                itemId=c.id,
                role=c.role,
                displayName=c.displayName,
                emotion=c.emotion,
                personaId=str(c.voiceProfile.personaId or "male_chill"),
                punchlineReveal=c.punchlineReveal,
                stackedWithPrev=c.stackedWithPrev,
                memePairMode=c.memePair.mode if c.memePair else "none",
                memePairPresetId=c.memePair.presetId if c.memePair else None,
                note=role_note,
            )
        )

    return AiDirectPlanResponse(
        post=updated_post,
        pacingProfile=pacing_profile,  # type: ignore[arg-type]
        pacingLabel=pacing_label,
        summary=summary,
        estimatedDurationSec=est_dur,
        hookHeadline=hook_headline,
        useHookHeadline=use_hook,
        recommendedTransition="clean_pop",
        recommendedOutro=rec_outro,  # type: ignore[arg-type]
        recommendedBgmId=rec_bgm,
        recommendedPostSpeed=rec_speed,
        memeComboCount=len(combo_indices),
        beats=beats,
    )
