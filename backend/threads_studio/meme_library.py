"""
Online Meme Library (Tenor / GIPHY Transparent Stickers / YouTube Green-Screen Clips via yt-dlp-bin)
and 6 Classic Viral Meme Pair Presets (`VIRAL_MEME_PAIRS`) for Threads Reader Studio V6.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from .paths import REACTIONS_DIR, THREADS_JOBS_DIR, ensure_threads_directories
from .reactions_manager import (
    list_reaction_assets,
    resolve_real_reaction_for_emotion,
    save_uploaded_reaction,
)
from .schemas import (
    MemeCatalogItem,
    MemeImportOnlineRequest,
    MemePairPresetInfo,
    MemePairSpec,
    ReactionAssetInfo,
    ReactionEmotionType,
)
from .youtube_bg import _find_ytdlp_binary

# ---------------------------------------------------------------------------
# 6 Classic Viral Meme Pair Presets (Setup -> Payoff & Dual-Corner)
# ---------------------------------------------------------------------------

VIRAL_MEME_PAIRS: List[MemePairPresetInfo] = [
    MemePairPresetInfo(
        id="stare_to_laugh",
        name="👀 Nhìn trừng → 🤣 Cười ré chỉ tay",
        mode="setup_payoff",
        emotions=["laugh", "sarcastic"],
        description="Nửa đầu câu nhìn trừng trừng nghiêm túc -> bung câu chốt bật cười ré chỉ tay kèm SFX cười nổ.",
        primaryHint="Nhìn trừng trừng (Setup)",
        secondaryHint="Cười ré chỉ tay (Payoff)",
        primaryEmotion="disgust",
        secondaryEmotion="laugh",
        primaryZone="bottom_free",
        secondaryZone="bottom_free",
        defaultSfxId="laugh_burst.wav",
    ),
    MemePairPresetInfo(
        id="double_dance_hype",
        name="🕺 Nhảy đôi Hype (Góc trên + Dưới thẻ)",
        mode="dual_corner",
        emotions=["sarcastic", "laugh", "love"],
        description="Hiển thị đồng thời 2 meme nhảy nhún ở vùng trống dưới thẻ và góc trên-phải, đồng bộ nhịp vui.",
        primaryHint="Pepe / Mèo nhảy (Dưới thẻ)",
        secondaryHint="Nhảy mini (Góc trên-phải)",
        primaryEmotion="laugh",
        secondaryEmotion="laugh",
        primaryZone="bottom_free",
        secondaryZone="top_right_free",
        defaultSfxId="pop_bright.wav",
    ),
    MemePairPresetInfo(
        id="huh_to_getout",
        name="🐱 Mèo 'Huh?' → 👋 Đuổi thẳng / Tát",
        mode="setup_payoff",
        emotions=["shock", "angry"],
        description="Nửa đầu câu ngơ ngác 'Huh?' -> cuối câu bật cú tát / đuổi thẳng kèm SFX gắt.",
        primaryHint="Mèo Huh? (Setup)",
        secondaryHint="Tát / Get Out (Payoff)",
        primaryEmotion="shock",
        secondaryEmotion="slap",
        primaryZone="bottom_free",
        secondaryZone="bottom_free",
        defaultSfxId="slap_cartoon.wav",
    ),
    MemePairPresetInfo(
        id="happy_to_sad_hamster",
        name="😊 Vui vẻ → 🐹 Hamster rưng rưng",
        mode="setup_payoff",
        emotions=["sad", "plot_twist"],
        description="Đang cười tươi bỗng tụt mood sang Hamster mắt rưng rưng kèm tiếng nhạc buồn / Vine Boom.",
        primaryHint="Vui vẻ (Setup)",
        secondaryHint="Hamster rưng rưng (Payoff)",
        primaryEmotion="laugh",
        secondaryEmotion="cry",
        primaryZone="bottom_free",
        secondaryZone="bottom_free",
        defaultSfxId="vine_boom.wav",
    ),
    MemePairPresetInfo(
        id="popcorn_to_sideeye",
        name="🍿 Hóng Drama → 😒 Liếc mắt + Boom",
        mode="setup_payoff",
        emotions=["thinking", "shock", "sarcastic"],
        description="Nửa đầu ăn bỏng ngô hóng biến -> chốt câu liếc mắt đầy ẩn ý kèm Vine Boom.",
        primaryHint="Ăn bỏng ngô hóng biến (Setup)",
        secondaryHint="Liếc mắt Side-Eye (Payoff)",
        primaryEmotion="plot_twist",
        secondaryEmotion="disgust",
        primaryZone="bottom_free",
        secondaryZone="bottom_free",
        defaultSfxId="vine_boom.wav",
    ),
    MemePairPresetInfo(
        id="cry_thumbs_up_combo",
        name="😿 Mèo khóc giơ ngón cái (Dual-Corner)",
        mode="dual_corner",
        emotions=["sad", "neutral"],
        description="Mèo khóc nhưng vẫn giơ ngón cái 'ổn mà' ở dưới thẻ kết hợp biểu cảm nhỏ góc trên-phải.",
        primaryHint="Mèo khóc giơ ngón cái (Dưới thẻ)",
        secondaryHint="Thở dài / Khóc nhỏ (Góc trên-phải)",
        primaryEmotion="cry",
        secondaryEmotion="cry",
        primaryZone="bottom_free",
        secondaryZone="top_right_free",
        defaultSfxId="bruh_drop.wav",
    ),
]

VIRAL_MEME_PAIRS_BY_ID: Dict[str, MemePairPresetInfo] = {p.id: p for p in VIRAL_MEME_PAIRS}

# ---------------------------------------------------------------------------
# Curated Viral Green-Screen / Transparent Meme Catalog (6 emotions)
# ---------------------------------------------------------------------------

CURATED_ONLINE_MEME_CATALOG: List[MemeCatalogItem] = [
    # SHOCK
    MemeCatalogItem(
        id="cat_huh_gs",
        title="🐱 Mèo 'Huh?' (Green Screen 2.5s)",
        emotion="shock",
        source="youtube_greenscreen",
        youtubeQuery="huh cat meme green screen",
        chromaKeyGreen=True,
        kind="video",
        tags=["shock", "huh", "cat", "confused"],
    ),
    MemeCatalogItem(
        id="shocked_guy_gs",
        title="😱 Mắt chữ A mồm chữ O (Green Screen)",
        emotion="shock",
        source="youtube_greenscreen",
        youtubeQuery="shocked black guy meme green screen",
        chromaKeyGreen=True,
        kind="video",
        tags=["shock", "surprised", "plot_twist"],
    ),
    MemeCatalogItem(
        id="vine_boom_eyebrow_gs",
        title="🤨 Nhướn mày The Rock (Green Screen)",
        emotion="shock",
        source="youtube_greenscreen",
        youtubeQuery="the rock eyebrow raise green screen meme",
        chromaKeyGreen=True,
        kind="video",
        tags=["shock", "eyebrow", "sus"],
    ),
    # LAUGH
    MemeCatalogItem(
        id="cat_pointing_laugh_gs",
        title="🤣 Mèo cười chỉ tay (Green Screen)",
        emotion="laugh",
        source="youtube_greenscreen",
        youtubeQuery="laughing cat pointing meme green screen",
        chromaKeyGreen=True,
        kind="video",
        tags=["laugh", "pointing", "cat"],
    ),
    MemeCatalogItem(
        id="happy_cat_jump_gs",
        title="😺 Mèo Happy Happy nhảy múa (Green Screen)",
        emotion="laugh",
        source="youtube_greenscreen",
        youtubeQuery="happy happy happy cat green screen meme",
        chromaKeyGreen=True,
        kind="video",
        tags=["laugh", "dance", "happy"],
    ),
    MemeCatalogItem(
        id="pepe_dance_gs",
        title="🐸 Ếch Pepe nhảy hype (Green Screen)",
        emotion="laugh",
        source="youtube_greenscreen",
        youtubeQuery="pepe frog dancing green screen meme",
        chromaKeyGreen=True,
        kind="video",
        tags=["laugh", "dance", "pepe"],
    ),
    # SARCASTIC / DISGUST
    MemeCatalogItem(
        id="side_eye_dog_gs",
        title="😒 Chó liếc mắt Side-Eye (Green Screen)",
        emotion="disgust",
        source="youtube_greenscreen",
        youtubeQuery="bombastic side eye dog green screen meme",
        chromaKeyGreen=True,
        kind="video",
        tags=["sarcastic", "sideeye", "disgust"],
    ),
    MemeCatalogItem(
        id="blank_stare_cat_gs",
        title="👀 Mèo nhìn trừng trừng bất lực (Green Screen)",
        emotion="disgust",
        source="youtube_greenscreen",
        youtubeQuery="staring cat meme green screen",
        chromaKeyGreen=True,
        kind="video",
        tags=["sarcastic", "stare", "bruh"],
    ),
    MemeCatalogItem(
        id="clapping_sarcastic_gs",
        title="👏 Vỗ tay cà khịa (Green Screen)",
        emotion="disgust",
        source="youtube_greenscreen",
        youtubeQuery="sarcastic slow clap green screen meme",
        chromaKeyGreen=True,
        kind="video",
        tags=["sarcastic", "clap"],
    ),
    # SAD / CRY
    MemeCatalogItem(
        id="sad_hamster_violin_gs",
        title="🐹 Hamster mắt rưng rưng Violin (Green Screen)",
        emotion="cry",
        source="youtube_greenscreen",
        youtubeQuery="sad hamster violin meme green screen",
        chromaKeyGreen=True,
        kind="video",
        tags=["sad", "cry", "hamster"],
    ),
    MemeCatalogItem(
        id="crying_cat_thumbsup_gs",
        title="😿 Mèo khóc giơ ngón cái (Green Screen)",
        emotion="cry",
        source="youtube_greenscreen",
        youtubeQuery="crying cat thumbs up green screen meme",
        chromaKeyGreen=True,
        kind="video",
        tags=["sad", "cry", "thumbsup"],
    ),
    MemeCatalogItem(
        id="pedro_sad_rain_gs",
        title="🌧️ Cười trong nước mắt (Green Screen)",
        emotion="cry",
        source="youtube_greenscreen",
        youtubeQuery="crying laughing meme green screen",
        chromaKeyGreen=True,
        kind="video",
        tags=["sad", "cry"],
    ),
    # ANGRY / SLAP
    MemeCatalogItem(
        id="get_out_meme_gs",
        title="👋 Chỉ cửa 'Get Out!' (Green Screen)",
        emotion="slap",
        source="youtube_greenscreen",
        youtubeQuery="get out meme green screen",
        chromaKeyGreen=True,
        kind="video",
        tags=["angry", "slap", "getout"],
    ),
    MemeCatalogItem(
        id="angry_cat_punch_gs",
        title="😡 Mèo tức đấm liên hoàn (Green Screen)",
        emotion="angry",
        source="youtube_greenscreen",
        youtubeQuery="angry cat punching green screen meme",
        chromaKeyGreen=True,
        kind="video",
        tags=["angry", "slap", "punch"],
    ),
    MemeCatalogItem(
        id="table_slam_angry_gs",
        title="💥 Đập bàn tức điên (Green Screen)",
        emotion="angry",
        source="youtube_greenscreen",
        youtubeQuery="desk slam angry meme green screen",
        chromaKeyGreen=True,
        kind="video",
        tags=["angry", "slam"],
    ),
    # THINKING / PLOT TWIST
    MemeCatalogItem(
        id="eating_popcorn_gs",
        title="🍿 Ăn bỏng ngô hóng drama (Green Screen)",
        emotion="plot_twist",
        source="youtube_greenscreen",
        youtubeQuery="eating popcorn meme green screen",
        chromaKeyGreen=True,
        kind="video",
        tags=["thinking", "popcorn", "drama"],
    ),
    MemeCatalogItem(
        id="math_confused_gs",
        title="🤔 Tính toán lú não (Green Screen)",
        emotion="plot_twist",
        source="youtube_greenscreen",
        youtubeQuery="confused math lady green screen meme",
        chromaKeyGreen=True,
        kind="video",
        tags=["thinking", "confused"],
    ),
    MemeCatalogItem(
        id="skeleton_running_gs",
        title="💀 Quay xe chạy gấp (Green Screen)",
        emotion="plot_twist",
        source="youtube_greenscreen",
        youtubeQuery="running away meme green screen",
        chromaKeyGreen=True,
        kind="video",
        tags=["thinking", "plot_twist", "run"],
    ),
]


def list_meme_pair_presets() -> List[MemePairPresetInfo]:
    return list(VIRAL_MEME_PAIRS)


def build_meme_pair_from_preset(
    preset_id: str,
    seed_index: int = 0,
) -> MemePairSpec:
    """Resolve a Viral Meme Pair Preset against available REAL custom memes (NEVER clunky text banners)."""
    preset = VIRAL_MEME_PAIRS_BY_ID.get(preset_id) or VIRAL_MEME_PAIRS[0]
    p_asset = resolve_real_reaction_for_emotion(preset.primaryEmotion, index=seed_index)
    s_asset = resolve_real_reaction_for_emotion(preset.secondaryEmotion, index=seed_index + 1)
    # Prefer distinct primary/secondary assets when user has 2+ custom memes uploaded
    if p_asset and s_asset and p_asset.id == s_asset.id:
        all_real = [r for r in list_reaction_assets() if r.isCustom and r.id != p_asset.id]
        if all_real:
            s_asset = all_real[seed_index % len(all_real)]

    chroma = bool((p_asset and p_asset.chromaKeyGreen) or (s_asset and s_asset.chromaKeyGreen))
    return MemePairSpec(
        mode=preset.mode,
        presetId=preset.id,
        primaryReactionId=p_asset.id if p_asset else None,
        secondaryReactionId=s_asset.id if s_asset else None,
        primaryZone=preset.primaryZone,
        secondaryZone=preset.secondaryZone,
        sfxId=preset.defaultSfxId,
        chromaKeyGreen=chroma,
        primaryAssetPath=p_asset.filePath if p_asset else None,
        secondaryAssetPath=s_asset.filePath if s_asset else None,
        primaryAssetUrl=p_asset.url if p_asset else None,
        secondaryAssetUrl=s_asset.url if s_asset else None,
    )


def pick_meme_pair_preset_for_emotion(emotion: str, seed_index: int = 0) -> MemePairPresetInfo:
    emo_norm = (emotion or "laugh").lower()
    matches = [p for p in VIRAL_MEME_PAIRS if emo_norm in p.emotions]
    pool = matches or VIRAL_MEME_PAIRS
    return pool[seed_index % len(pool)]


def _map_ui_emotion_to_reaction_emotion(emotion: Optional[str]) -> Optional[ReactionEmotionType]:
    if not emotion or emotion == "all":
        return None
    mapping: Dict[str, ReactionEmotionType] = {
        "laugh": "laugh",
        "shock": "shock",
        "sarcastic": "disgust",
        "disgust": "disgust",
        "sad": "cry",
        "cry": "cry",
        "angry": "angry",
        "slap": "slap",
        "thinking": "plot_twist",
        "plot_twist": "plot_twist",
    }
    return mapping.get(emotion.lower(), "laugh")


async def search_online_memes(
    query: str = "",
    emotion: Optional[str] = None,
    source: str = "all",
    tenor_api_key: Optional[str] = None,
    giphy_api_key: Optional[str] = None,
    limit: int = 12,
) -> Dict[str, Any]:
    """
    Search transparent/green-screen memes across:
      1. Tenor Stickers API (`searchfilter=sticker` when TENOR_API_KEY provided)
      2. GIPHY Stickers API (`/v1/stickers/search` when GIPHY_API_KEY provided)
      3. Curated 6-Emotion Viral Green-Screen Catalog (always instant & zero-key)
      4. YouTube Green-Screen Meme Search via `yt-dlp` when explicitly requested
    """
    r_emo = _map_ui_emotion_to_reaction_emotion(emotion)
    q_clean = (query or "").strip()
    results: List[MemeCatalogItem] = []
    sources_checked: List[str] = []

    # 1. Tenor transparent stickers
    t_key = (tenor_api_key or os.getenv("TENOR_API_KEY") or "").strip()
    if t_key and source in ("all", "tenor"):
        sources_checked.append("tenor")
        tq = q_clean or (f"{emotion or 'funny'} reaction meme")
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    "https://tenor.googleapis.com/v2/search",
                    params={
                        "q": tq,
                        "key": t_key,
                        "limit": min(limit, 12),
                        "searchfilter": "sticker",
                        "media_filter": "gif,webp,tinygif",
                    },
                )
                if resp.status_code == 200:
                    for item in (resp.json().get("results") or [])[:limit]:
                        mf = item.get("media_formats") or {}
                        gif_u = (mf.get("gif") or mf.get("webp") or mf.get("tinygif") or {}).get("url")
                        prev_u = (mf.get("tinygif") or mf.get("gif") or {}).get("url")
                        if not gif_u:
                            continue
                        results.append(
                            MemeCatalogItem(
                                id=f"tenor_{item.get('id', hashlib.md5(gif_u.encode()).hexdigest()[:8])}",
                                title=str(item.get("content_description") or tq)[:60],
                                emotion=r_emo or "laugh",
                                source="tenor",
                                previewUrl=prev_u or gif_u,
                                downloadUrl=gif_u,
                                chromaKeyGreen=False,
                                kind="gif",
                                tags=list(item.get("tags") or [])[:5],
                            )
                        )
        except Exception:
            pass

    # 2. GIPHY transparent stickers
    g_key = (giphy_api_key or os.getenv("GIPHY_API_KEY") or "").strip()
    if g_key and source in ("all", "giphy"):
        sources_checked.append("giphy")
        gq = q_clean or (f"{emotion or 'funny'} reaction")
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    "https://api.giphy.com/v1/stickers/search",
                    params={"api_key": g_key, "q": gq, "limit": min(limit, 12), "rating": "pg-13"},
                )
                if resp.status_code == 200:
                    for item in (resp.json().get("data") or [])[:limit]:
                        imgs = item.get("images") or {}
                        dl = (imgs.get("original") or imgs.get("downsized") or {}).get("url")
                        pv = (imgs.get("fixed_height_small") or imgs.get("original") or {}).get("url")
                        if not dl:
                            continue
                        results.append(
                            MemeCatalogItem(
                                id=f"giphy_{item.get('id', hashlib.md5(dl.encode()).hexdigest()[:8])}",
                                title=str(item.get("title") or gq)[:60],
                                emotion=r_emo or "laugh",
                                source="giphy",
                                previewUrl=pv or dl,
                                downloadUrl=dl,
                                chromaKeyGreen=False,
                                kind="gif",
                                tags=[emotion or "meme"],
                            )
                        )
        except Exception:
            pass

    # 3. YouTube Green Screen Meme Search (when explicitly requested or custom query typed)
    if source == "youtube_greenscreen" and q_clean:
        sources_checked.append("youtube_greenscreen")
        try:
            import yt_dlp

            yt_q = q_clean if "green screen" in q_clean.lower() else f"{q_clean} green screen meme"
            opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True, "ignoreerrors": True}
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(f"ytsearch{min(limit, 8)}:{yt_q}", download=False)
            for ent in (info or {}).get("entries") or []:
                if not isinstance(ent, dict) or ent.get("is_live"):
                    continue
                vid = str(ent.get("id") or "").strip()
                if not vid:
                    continue
                dur = float(ent.get("duration") or 0.0)
                if dur > 45.0:
                    continue
                results.append(
                    MemeCatalogItem(
                        id=f"ytgs_{vid}",
                        title=str(ent.get("title") or f"Green Screen Meme {vid}")[:64],
                        emotion=r_emo or "laugh",
                        source="youtube_greenscreen",
                        previewUrl=f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        downloadUrl=f"https://www.youtube.com/watch?v={vid}",
                        youtubeQuery=yt_q,
                        chromaKeyGreen=True,
                        kind="video",
                        tags=["green_screen", emotion or "meme"],
                    )
                )
        except Exception:
            pass

    # 4. Curated 6-Emotion Viral Meme Catalog (always available at $0 without API keys!)
    if source in ("all", "curated", "youtube_greenscreen"):
        sources_checked.append("curated")
        ql = q_clean.lower()
        for c in CURATED_ONLINE_MEME_CATALOG:
            if r_emo and c.emotion != r_emo:
                continue
            if ql and ql not in c.title.lower() and not any(ql in t.lower() for t in c.tags) and ql not in (c.youtubeQuery or "").lower():
                continue
            results.append(c)

    return {
        "items": results[: max(limit, 18)],
        "sourcesChecked": sources_checked,
        "hasTenorKey": bool(t_key),
        "hasGiphyKey": bool(g_key),
        "pairPresets": [p.model_dump() for p in VIRAL_MEME_PAIRS],
    }


def _download_youtube_greenscreen_meme_sync(
    url_or_query: str,
    emotion: ReactionEmotionType,
    name: Optional[str],
    clip_dur_sec: float = 2.6,
) -> ReactionAssetInfo:
    """Download a 2–3s YouTube green-screen meme clip using `yt-dlp-bin` (or yt_dlp) and save with `chromaKeyGreen=True`."""
    ensure_threads_directories()
    is_url = url_or_query.startswith(("http://", "https://"))
    target_spec = url_or_query if is_url else f"ytsearch1:{url_or_query}"
    uid = hashlib.md5(f"{target_spec}|{emotion}".encode("utf-8")).hexdigest()[:8]
    tmp_dir = THREADS_JOBS_DIR / f"meme_gs_{uid}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    raw_tpl = str(tmp_dir / f"raw_{uid}.%(ext)s")

    ytdlp_bin = _find_ytdlp_binary()
    fmt = "best[height<=720][ext=mp4]/best[height<=720]/best"
    clip_t = max(1.2, min(4.0, float(clip_dur_sec or 2.6)))
    title_str = name or ""

    def _ready_files() -> List[Path]:
        return [
            f for f in tmp_dir.iterdir()
            if f.is_file() and not f.name.endswith((".part", ".ytdl", ".temp")) and f.stat().st_size > 4096
        ]

    try:
        if ytdlp_bin is not None:
            cmd = [
                str(ytdlp_bin),
                "--no-color",
                "--no-warnings",
                "--no-playlist",
                "--retries", "2",
                "--socket-timeout", "20",
                "-f", fmt,
                "-o", raw_tpl,
                "--no-simulate",
                "--print", "title",
                target_spec,
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if not title_str and proc.stdout and proc.stdout.strip():
                title_str = proc.stdout.strip().splitlines()[-1].strip()
        else:
            import yt_dlp

            opts = {
                "quiet": True,
                "no_warnings": True,
                "format": fmt,
                "outtmpl": raw_tpl,
                "noplaylist": True,
                "retries": 2,
                "socket_timeout": 20,
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(target_spec, download=True)
                if isinstance(info, dict):
                    ent = (info.get("entries") or [info])[0] if "entries" in info else info
                    if isinstance(ent, dict) and not title_str:
                        title_str = str(ent.get("title") or "").strip()

        files = _ready_files()
        if not files:
            raise RuntimeError("Không tải được clip green-screen meme từ YouTube.")
        raw_file = files[0]

        # Trim strictly to 2-3s clean MP4 before saving into reaction library
        trimmed_file = tmp_dir / f"clip_{uid}.mp4"
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            res = subprocess.run(
                [
                    ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(raw_file),
                    "-t", f"{clip_t:.2f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart",
                    str(trimmed_file),
                ],
                capture_output=True,
                timeout=45,
            )
            src_bytes = trimmed_file.read_bytes() if (res.returncode == 0 and trimmed_file.is_file()) else raw_file.read_bytes()
        else:
            src_bytes = raw_file.read_bytes()

        clean_name = (title_str or "Green Screen Meme")[:52]
        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", clean_name).strip("_") or "gs_meme"
        return save_uploaded_reaction(
            file_bytes=src_bytes,
            original_filename=f"{slug}.mp4",
            emotion=emotion,
            name=clean_name,
            chroma_key_green=True,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


async def import_online_meme(req: MemeImportOnlineRequest) -> ReactionAssetInfo:
    """Import a transparent sticker (GIF/PNG/WebP) OR YouTube Green Screen Meme directly into `assets/reactions/`."""
    import asyncio

    ensure_threads_directories()
    url = (req.url or "").strip()
    yt_query = (req.youtubeQuery or "").strip()
    label = (req.name or "").strip() or None
    emotion = req.emotion
    chroma = bool(req.chromaKeyGreen)

    if req.catalogId:
        cat = next((c for c in CURATED_ONLINE_MEME_CATALOG if c.id == req.catalogId), None)
        if cat:
            emotion = cat.emotion
            label = label or cat.title
            chroma = cat.chromaKeyGreen or chroma
            if cat.downloadUrl and not url:
                url = cat.downloadUrl
            if cat.youtubeQuery and not yt_query:
                yt_query = cat.youtubeQuery

    # Route 1: YouTube Green-Screen clip (URL or search query)
    if (url and ("youtube.com" in url or "youtu.be" in url)) or (not url and yt_query):
        return await asyncio.to_thread(
            _download_youtube_greenscreen_meme_sync,
            url or yt_query,
            emotion,
            label,
            req.clipDurationSec,
        )

    # Route 2: Direct GIF / WebP / PNG / MP4 URL (Tenor / GIPHY / custom link)
    if not url or not url.startswith(("http://", "https://")):
        raise ValueError("Cần cung cấp URL meme hợp lệ hoặc từ khóa YouTube Green Screen.")

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        resp = await client.get(url)
        if resp.status_code != 200 or len(resp.content) < 256:
            raise RuntimeError(f"Không tải được tệp meme (HTTP {resp.status_code}).")
        ct = (resp.headers.get("content-type") or "").lower()
        ext = ".gif"
        if "png" in ct or url.lower().split("?")[0].endswith(".png"):
            ext = ".png"
        elif "webp" in ct or url.lower().split("?")[0].endswith(".webp"):
            ext = ".webp"
        elif "mp4" in ct or url.lower().split("?")[0].endswith(".mp4"):
            ext = ".mp4"
        elif "webm" in ct or url.lower().split("?")[0].endswith(".webm"):
            ext = ".webm"

        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", (label or "online_meme")).strip("_") or "online_meme"
        return await asyncio.to_thread(
            save_uploaded_reaction,
            resp.content,
            f"{slug}{ext}",
            emotion,
            label or "Online Meme",
            chroma,
        )
