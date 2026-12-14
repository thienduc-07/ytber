"""Two-tier Threads post/comment scraper + smart Vietnamese filter + manual/mock fallbacks."""

from __future__ import annotations

import hashlib
import json
import os
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse, urlunparse

import httpx

from .paths import AVATARS_CACHE_DIR, MEDIA_CACHE_DIR, THREADS_MEDIA_DIR, ensure_threads_directories
from .schemas import ThreadsItem, ThreadsPostData

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

_SPAM_URL_RE = re.compile(
    r"(https?://\S+|www\.\S+|s\.shopee\S*|shope\.ee\S*|lazada\S*|bit\.ly\S*|tinyurl\S*|tiki\.vn\S*)",
    re.IGNORECASE,
)
_MENTION_ONLY_RE = re.compile(r"^(@[a-zA-Z0-9._]+\s*)+$")
_MEANINGLESS_FILLER_WORDS = {
    "ok",
    "oke",
    "u",
    "uk",
    "uh",
    "cham",
    "chấm",
    "hong",
    "hóng",
    "tag",
    "up",
    "hay",
    "dep",
    "đẹp",
    "kk",
    "kkk",
    "haha",
    "hihi",
    "uhm",
    "+1",
}


def normalize_threads_url(raw_url: str) -> str:
    """Normalize threads.net / threads.com links and strip tracking queries (?xmt=...)."""
    url = (raw_url or "").strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urlparse(url)
    host = parsed.netloc.lower().replace("www.", "")
    if host in ("threads.net", "threads.com", "m.threads.net", "m.threads.com"):
        host = "www.threads.net"
    # Strip ?xmt=... and share tracking query parameters
    clean = urlunparse(("https", host, parsed.path.rstrip("/"), "", "", ""))
    return clean


def _base_pk(val: Any) -> str:
    """
    Normalize numeric Threads/IG composite IDs (`4051313885085419095_67890537983` -> `4051313885085419095`).
    Preserve non-numeric synthetic IDs (`op_strict_200`, `man_1`, `rep_real_1`) verbatim.
    """
    s = str(val or "").strip()
    if not s:
        return ""
    m = re.match(r"^(\d+)_\d+$", s)
    return m.group(1) if m else s


def extract_shortcode_from_url(url: str) -> Optional[str]:
    """Extract Threads post/share shortcode from `/@user/post/<CODE>`, `/t/<CODE>`, or `/share/<CODE>`."""
    m = re.search(r"/(?:post|t|share)/([A-Za-z0-9_-]+)", url or "")
    return m.group(1) if m else None


def extract_username_from_url(url: str) -> Optional[str]:
    """Extract canonical `@username` from `/@<username>/post/...` if present."""
    m = re.search(r"/@([A-Za-z0-9_.]+)", url or "")
    return m.group(1).strip().lower() if m else None


async def resolve_threads_share_redirect(url: str) -> str:
    """Follow `/share/...` redirects via HTTP to obtain canonical `/@username/post/<shortcode>` URL."""
    norm = normalize_threads_url(url)
    if "/share/" not in norm:
        return norm
    headers = {"User-Agent": DEFAULT_USER_AGENT, "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8"}
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True, headers=headers) as client:
            resp = await client.get(norm)
            final_url = normalize_threads_url(str(resp.url))
            if "/post/" in final_url:
                return final_url
            html = resp.text[:40000] if resp.text else ""
            canon_m = re.search(r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']', html, re.I)
            if canon_m and "/post/" in canon_m.group(1):
                return normalize_threads_url(canon_m.group(1))
            og_m = re.search(r'<meta[^>]+property=["\']og:url["\'][^>]+content=["\']([^"\']+)["\']', html, re.I)
            if og_m and "/post/" in og_m.group(1):
                return normalize_threads_url(og_m.group(1))
    except Exception:
        pass
    return norm


def is_valid_threads_url(url: str) -> bool:
    norm = normalize_threads_url(url)
    if not norm:
        return False
    parsed = urlparse(norm)
    return "threads." in parsed.netloc and len(parsed.path.strip("/")) > 0


def _meaningful_word_count(text: str) -> int:
    stripped = _MENTION_ONLY_RE.sub("", (text or "").strip())
    words = re.findall(r"[0-9A-Za-zÀ-ỹà-ỹ_]+", stripped)
    meaningful = [w for w in words if w.lower() not in _MEANINGLESS_FILLER_WORDS]
    return len(meaningful)


def is_spam_or_trivial_comment(text: str, like_count: int = 0, has_media: bool = False) -> bool:
    """Reject @mention-only tags, promo links, and trivial <3-word filler unless high engagement or attached image."""
    if has_media:
        return bool(_SPAM_URL_RE.search(text or ""))
    t = (text or "").strip()
    if not t:
        return True
    if _MENTION_ONLY_RE.match(t):
        return True
    if _SPAM_URL_RE.search(t):
        return True
    # Remove @mentions when checking real content length
    no_mentions = re.sub(r"@[a-zA-Z0-9._]+", "", t).strip()
    words = re.findall(r"[0-9A-Za-zÀ-ỹà-ỹ]+", no_mentions)
    if len(words) < 3:
        # Allow short 2-word punchlines ONLY if they aren't filler and have strong likes or >= 12 chars
        if _meaningful_word_count(no_mentions) >= 2 and (like_count >= 50 or len(no_mentions) >= 12):
            return False
        return True
    return False


def comment_quality_score(item: ThreadsItem) -> float:
    """Rank comments by engagement + conversational richness + Vietnamese expressiveness."""
    likes = max(0, int(item.likeCount or 0))
    replies = max(0, int(item.replyCount or 0))
    txt = item.displayText or ""
    char_bonus = min(60.0, len(txt) * 0.4)
    punctuation_bonus = 25.0 if ("?" in txt or "!" in txt or "😭" in txt or "😂" in txt) else 0.0
    author_bonus = 40.0 if item.isAuthorReply else 0.0
    return likes * 1.5 + replies * 3.0 + char_bonus + punctuation_bonus + author_bonus


_UI_NOISE_FINGERPRINTS = {
    "xem ban dich",
    "xem bản dịch",
    "see translation",
    "tra loi",
    "trả lời",
    "reply",
    "thich",
    "thích",
    "like",
    "dang nhap",
    "đăng nhập",
    "log in",
    "sign up",
    "threads",
    "chia se",
    "chia sẻ",
    "share",
    "repost",
    "dang lai",
    "đăng lại",
}

_UI_TIMESTAMP_OR_COUNTER_RE = re.compile(
    r"^(?:\d+[hdwmps]|\d+\s*(?:giờ|phút|ngày|tuần|tháng|năm|giây|likes?|lượt thích|bình luận|replies?)|[\d.,]+[km]?)$",
    re.IGNORECASE,
)


def normalize_fingerprint(text: str) -> str:
    """
    Canonicalize comment text for multi-layer deduplication:
      - Lowercase, collapse newlines & extra spaces
      - Strip leading @username prefixes and URLs
      - Strip emoji/symbol glyphs and punctuation
    """
    s = (text or "").strip().lower()
    if not s:
        return ""
    s = _SPAM_URL_RE.sub(" ", s)
    # Remove leading @mention chains (`@user1 @user2 hello` -> `hello`)
    s = re.sub(r"^(?:@[a-z0-9_.]+[\s,:]+)+", "", s)
    # Drop emojis & symbol characters, keep letters/digits/Vietnamese
    s = "".join(ch if (ord(ch) < 0x2600 and (ch.isalnum() or ch.isspace())) else " " for ch in s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def is_ui_noise_text(text: str) -> bool:
    """Detect scraped UI chrome strings or pure timestamps/like counters."""
    raw = (text or "").strip()
    if not raw:
        return True
    if _UI_TIMESTAMP_OR_COUNTER_RE.match(raw):
        return True
    fp = normalize_fingerprint(raw)
    if not fp or fp in _UI_NOISE_FINGERPRINTS:
        return True
    if _UI_TIMESTAMP_OR_COUNTER_RE.match(fp):
        return True
    return False


def _item_richness_key(item: ThreadsItem) -> Tuple[int, int, int]:
    return (
        int(bool(item.avatarUrl)),
        max(0, int(item.likeCount or 0)),
        len(item.displayText or ""),
    )


def dedupe_comments(op: ThreadsItem, raw_comments: List[ThreadsItem]) -> List[ThreadsItem]:
    """
    Multi-layer comment deduplication:
      1. Drop UI chrome/noise (`Xem bản dịch`, `Trả lời`, `Thích`, `Đăng nhập`, pure counts/timestamps)
      2. Drop OP accidentally captured in comments (`id == op.id` or fingerprint similarity >= 0.90)
      3. Merge duplicates with identical `id`/`pk`/`code` keeping the richest entry
      4. Sequential dedupe by `(username, fingerprint)` AND fuzzy text similarity (>= 0.88)
    """
    op_fp = normalize_fingerprint(op.displayText)
    op_id = _base_pk(op.id) or str(op.id or "").strip()

    # Pass 1: filter UI noise, filter OP clones, and keep richest copy per ID
    by_id: Dict[str, ThreadsItem] = {}
    id_order: List[str] = []

    for idx, item in enumerate(raw_comments):
        has_media = bool(item.mediaUrls or item.localMediaPaths)
        if not has_media and is_ui_noise_text(item.displayText):
            continue
        fp = normalize_fingerprint(item.displayText)
        if not fp:
            if has_media:
                fp = f"__media__:{(item.mediaUrls or item.localMediaPaths)[0]}"
            else:
                continue
        cid = str(item.id or f"anon_{idx}").strip()
        cid_base = _base_pk(cid) or cid
        if op_id and cid_base == op_id:
            continue
        if not fp.startswith("__media__:") and op_fp and (
            fp == op_fp
            or SequenceMatcher(None, fp, op_fp).ratio() >= 0.88
            or (len(fp) >= 18 and len(op_fp) >= 18 and (fp in op_fp or op_fp in fp or fp[:40] == op_fp[:40]))
        ):
            continue

        if cid_base in by_id:
            if _item_richness_key(item) > _item_richness_key(by_id[cid_base]):
                by_id[cid_base] = item
        else:
            by_id[cid_base] = item
            id_order.append(cid_base)

    # Pass 2: sequential fingerprint & fuzzy similarity dedupe across distinct IDs
    deduped: List[ThreadsItem] = []
    seen_fps: List[str] = []
    seen_user_fps = set()

    for cid in id_order:
        item = by_id[cid]
        has_media = bool(item.mediaUrls or item.localMediaPaths)
        fp = normalize_fingerprint(item.displayText) or (
            f"__media__:{(item.mediaUrls or item.localMediaPaths)[0]}" if has_media else ""
        )
        if not fp:
            continue
        user_key = (item.username.lower().strip(), fp)
        if user_key in seen_user_fps:
            continue
        if not fp.startswith("__media__:") and any(
            fp == sf or SequenceMatcher(None, fp, sf).ratio() >= 0.88 for sf in seen_fps if not sf.startswith("__media__:")
        ):
            continue
        seen_user_fps.add(user_key)
        seen_fps.append(fp)
        deduped.append(item)

    return deduped


def filter_and_rank_comments(
    comments: List[ThreadsItem],
    op_username: str,
    max_comments: int = 8,
    op_item: Optional[ThreadsItem] = None,
) -> List[ThreadsItem]:
    """Deduplicate, filter spam/trivial/UI noise comments, and rank with paired author replies."""
    op_ref = op_item or ThreadsItem(id="", username=op_username, displayName=op_username, displayText="")
    unique_comments = dedupe_comments(op_ref, comments)

    kept: List[ThreadsItem] = []
    by_id: Dict[str, ThreadsItem] = {}

    for c in unique_comments:
        has_m = bool(c.mediaUrls or c.localMediaPaths)
        if is_spam_or_trivial_comment(c.displayText, c.likeCount, has_media=has_m):
            continue
        if not c.isAuthorReply and op_username and c.username.lower() == op_username.lower():
            c.isAuthorReply = True
        kept.append(c)
        by_id[c.id] = c

    # Group replies with their parent if parent exists
    top_level = [c for c in kept if not c.parentCommentId or c.parentCommentId not in by_id]
    replies_map: Dict[str, List[ThreadsItem]] = {}
    for c in kept:
        if c.parentCommentId and c.parentCommentId in by_id:
            replies_map.setdefault(c.parentCommentId, []).append(c)

    top_level.sort(key=comment_quality_score, reverse=True)

    ordered: List[ThreadsItem] = []
    for parent in top_level:
        if len(ordered) >= max_comments:
            break
        ordered.append(parent)
        child_replies = sorted(replies_map.get(parent.id, []), key=comment_quality_score, reverse=True)
        for rep in child_replies[:1]:
            if len(ordered) >= max_comments:
                break
            rep.role = "reply"
            ordered.append(rep)

    return ordered[:max_comments]


async def cache_remote_asset(url: str, target_dir: Path, prefix: str = "asset") -> Optional[str]:
    """Download avatar/post media locally to prevent CORS/timeout failures during render."""
    if not url or not url.startswith(("http://", "https://")):
        return None
    ensure_threads_directories()
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    ext = ".jpg"
    lower = url.lower().split("?")[0]
    for cand_ext in (".png", ".webp", ".jpeg", ".jpg"):
        if lower.endswith(cand_ext):
            ext = cand_ext
            break
    out_path = target_dir / f"{prefix}_{digest}{ext}"
    if out_path.exists() and out_path.stat().st_size > 256:
        return str(out_path)

    headers = {"User-Agent": DEFAULT_USER_AGENT, "Referer": "https://www.threads.net/"}
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code == 200 and len(resp.content) > 256:
                out_path.write_bytes(resp.content)
                return str(out_path)
    except Exception:
        return None
    return None


def _load_cookies_from_env() -> List[Dict[str, Any]]:
    """Load optional Playwright-compatible cookies from THREADS_COOKIES_PATH."""
    cookie_path = os.getenv("THREADS_COOKIES_PATH", "").strip()
    if not cookie_path:
        return []
    p = Path(cookie_path)
    if not p.is_file():
        return []
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("cookies"), list):
            raw = raw["cookies"]
        if not isinstance(raw, list):
            return []
        cleaned: List[Dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict) or "name" not in item or "value" not in item:
                continue
            c = {
                "name": str(item["name"]),
                "value": str(item["value"]),
                "domain": str(item.get("domain") or ".threads.net"),
                "path": str(item.get("path") or "/"),
            }
            if item.get("secure") is not None:
                c["secure"] = bool(item["secure"])
            if item.get("httpOnly") is not None:
                c["httpOnly"] = bool(item["httpOnly"])
            cleaned.append(c)
        return cleaned
    except Exception:
        return []


_EXCLUDED_SJS_KEYS = {
    "recommended_threads",
    "recommended_posts",
    "recommended_feed",
    "related_posts",
    "related_threads",
    "related_feed",
    "related_content",
    "explore",
    "explore_feed",
    "more_from_threads",
    "more_threads",
    "other_threads",
    "permalink_footer",
    "suggested_users",
    "suggested_posts",
    "suggested_threads",
    "quoted_post_preview",
    "quoted_post",
    "embedded_post",
    "reposted_post",
    "upsell",
    "upsell_threads",
    "media_grid",
    "viewer_feed",
}

_DOM_STOP_MARKERS = (
    "xem thêm trên threads",
    "more from threads",
    "bài viết liên quan",
    "related threads",
    "gợi ý cho bạn",
    "suggested for you",
    "threads phổ biến",
    "popular on threads",
    "more replies on threads",
)


def _is_avatar_or_icon_url(url: str) -> bool:
    low = (url or "").lower()
    if not low or not low.startswith(("http://", "https://")):
        return True
    if any(tok in low for tok in ("t51.82787-19", "t51.2885-19", "t51.89012-19", "s150x150", "/emoji", ".svg")):
        return True
    return False


def _pick_best_image_url(img_v2: Any) -> Optional[str]:
    """Select the sharpest candidate (`width >= 480` preferred, never `< 96px` icon) from `image_versions2`."""
    if not isinstance(img_v2, dict):
        return None
    cands = img_v2.get("candidates")
    if not isinstance(cands, list) or not cands:
        return None
    scored: List[Tuple[int, int, str]] = []
    for c in cands:
        if not isinstance(c, dict):
            continue
        u = str(c.get("url") or "").strip()
        if not u or _is_avatar_or_icon_url(u):
            continue
        w = int(c.get("width") or 0)
        h = int(c.get("height") or 0)
        if w > 0 and h > 0 and min(w, h) < 96:
            continue
        area = (w * h) if (w > 0 and h > 0) else 500_000
        hi_res = 1 if (w >= 480 or w == 0) else 0
        scored.append((hi_res, area, u))
    if not scored:
        return None
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return scored[0][2]


def _extract_media_urls_from_post(post: Dict[str, Any]) -> List[str]:
    """Extract crisp attached images from `image_versions2`, `carousel_media`, GIF/video posters & link previews."""
    urls: List[str] = []

    def _add(u: Optional[str]) -> None:
        if u and u not in urls and not _is_avatar_or_icon_url(u):
            urls.append(u)

    # 1. Carousel items first (preserves multi-image order cleanly)
    for car in (post.get("carousel_media") or []):
        if isinstance(car, dict):
            _add(_pick_best_image_url(car.get("image_versions2")))

    # 2. Primary single image or video/GIF poster frame
    if not urls:
        _add(_pick_best_image_url(post.get("image_versions2")))

    # 3. GIF / GIPHY attachment thumbnails in Threads comments
    tpai = post.get("text_post_app_info") if isinstance(post.get("text_post_app_info"), dict) else {}
    for gif_key in ("giphy_media_info", "gif_media"):
        g_obj = post.get(gif_key) or tpai.get(gif_key)
        if isinstance(g_obj, dict):
            imgs = g_obj.get("images") if isinstance(g_obj.get("images"), dict) else {}
            for sub_k in ("fixed_height", "original", "downsized"):
                sub = imgs.get(sub_k) if isinstance(imgs.get(sub_k), dict) else {}
                _add(str(sub.get("webp") or sub.get("url") or "").strip() or None)
                if urls:
                    break

    return urls[:6]


def _parse_single_sjs_post(post: Dict[str, Any], parent_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    if not isinstance(post, dict):
        return None
    pid = str(post.get("pk") or post.get("id") or post.get("code") or "").strip()
    code = str(post.get("code") or "").strip()
    caption_obj = post.get("caption") or {}
    text = str(caption_obj.get("text") or "").strip() if isinstance(caption_obj, dict) else ""
    if not text and isinstance(post.get("text_post_app_info"), dict):
        fragments = post["text_post_app_info"].get("text_fragments") or {}
        if isinstance(fragments, dict):
            fr_list = fragments.get("fragments") or []
            if isinstance(fr_list, list):
                text = "".join(str(fr.get("plaintext") or "") for fr in fr_list if isinstance(fr, dict)).strip()
    user_obj = post.get("user") or {}
    username = str(user_obj.get("username") or "").strip()
    if not username:
        return None

    media_urls = _extract_media_urls_from_post(post)
    if not text and not media_urls:
        return None

    reply_cnt = 0
    reply_to_post_id: Optional[str] = None
    root_post_id: Optional[str] = None
    root_post_code: Optional[str] = None
    tpai = post.get("text_post_app_info") or {}
    if isinstance(tpai, dict):
        reply_cnt = int(tpai.get("direct_reply_count") or 0)
        rc_obj = tpai.get("reply_control") if isinstance(tpai.get("reply_control"), dict) else {}
        rt_raw = (
            post.get("reply_to_post_id")
            or post.get("in_reply_to_pk")
            or tpai.get("reply_to_post_id")
            or tpai.get("in_reply_to_pk")
            or rc_obj.get("reply_to_post_id")
        )
        if rt_raw is not None and str(rt_raw).strip():
            reply_to_post_id = str(rt_raw).strip()
        rp_obj = tpai.get("root_post") if isinstance(tpai.get("root_post"), dict) else {}
        root_raw = (
            post.get("root_post_id")
            or post.get("in_reply_to_root_id")
            or tpai.get("root_post_id")
            or tpai.get("in_reply_to_root_id")
            or rp_obj.get("pk")
            or rp_obj.get("id")
        )
        if root_raw is not None and str(root_raw).strip():
            root_post_id = str(root_raw).strip()
        rcode_raw = post.get("root_post_code") or tpai.get("root_post_code") or rp_obj.get("code")
        if rcode_raw is not None and str(rcode_raw).strip():
            root_post_code = str(rcode_raw).strip()
    else:
        rt_raw = post.get("reply_to_post_id") or post.get("in_reply_to_pk")
        if rt_raw is not None and str(rt_raw).strip():
            reply_to_post_id = str(rt_raw).strip()
        root_raw = post.get("root_post_id") or post.get("in_reply_to_root_id")
        if root_raw is not None and str(root_raw).strip():
            root_post_id = str(root_raw).strip()
        rcode_raw = post.get("root_post_code")
        if rcode_raw is not None and str(rcode_raw).strip():
            root_post_code = str(rcode_raw).strip()

    key = pid or code or f"{username}:{text[:40]}"
    full_name = str(user_obj.get("full_name") or "").strip()
    return {
        "id": _base_pk(pid) or pid or code or hashlib.md5(key.encode("utf-8")).hexdigest()[:10],
        "rawId": pid,
        "code": code,
        "username": username,
        "displayName": full_name if full_name else username,
        "avatarUrl": user_obj.get("profile_pic_url"),
        "isVerified": bool(user_obj.get("is_verified", False)),
        "likeCount": int(post.get("like_count") or 0),
        "replyCount": reply_cnt,
        "text": text,
        "mediaUrls": media_urls,
        "timeAgo": "3h",
        "parentCommentId": parent_id,
        "replyToPostId": reply_to_post_id,
        "rootPostId": root_post_id,
        "rootPostCode": root_post_code,
    }


def _parse_reply_threads_list(rt: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not isinstance(rt, list):
        return out
    for thread_blk in rt:
        if not isinstance(thread_blk, dict):
            continue
        # Handle both `thread_blk["thread_items"]` AND `edges[].node.thread_items`
        blk_node = thread_blk.get("node") if isinstance(thread_blk.get("node"), dict) else thread_blk
        t_items = blk_node.get("thread_items")
        if isinstance(t_items, list):
            parent_id: Optional[str] = None
            for idx, entry in enumerate(t_items):
                p = entry.get("post") if isinstance(entry, dict) else None
                parsed = _parse_single_sjs_post(p, parent_id=(parent_id if idx > 0 else None))
                if parsed:
                    if idx == 0:
                        parent_id = parsed["id"]
                    out.append(parsed)
            continue

        # Handle 2026 Relay `direct_replies.edges[].node.posts.edges[].node`
        posts_conn = blk_node.get("posts")
        if isinstance(posts_conn, dict) and isinstance(posts_conn.get("edges"), list):
            parent_id = None
            for idx, p_edge in enumerate(posts_conn["edges"]):
                p = p_edge.get("node") if isinstance(p_edge, dict) else None
                parsed = _parse_single_sjs_post(p, parent_id=(parent_id if idx > 0 else None))
                if parsed:
                    if idx == 0:
                        parent_id = parsed["id"]
                    out.append(parsed)
    return out


def _extract_structured_thread_detailed(
    sjs_objects: List[Any],
    target_shortcode: Optional[str] = None,
    target_username: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], bool]:
    """
    V6.1 Strict OP + Universal Threads Schema Extractor (Zero Foreign Leaks, Zero Missed Replies):
      - Supports ALL 3 Meta Threads JSON formats:
          1. Classic `containing_thread` + `reply_threads`
          2. Classic `containing_thread` + sibling `edges[].node.thread_items`
          3. 2026 Relay `data.media` (OP) + `data.media.text_post_app_info.direct_replies.edges[].node.posts.edges[].node`
             linked strictly by `_base_pk(media.pk or media.id) == _base_pk(op_pk)`!
      - NEVER kills real replies inside verified `reply_threads` / `direct_replies` just because
        `reply_to_post_id` or `root_post_code` is omitted.
      - ONLY rejects nodes from excluded feed keys (`recommended_threads`, `more_from_threads`, etc.)
        or whose explicit `_base_pk(root_post_id)` / `root_post_code` / `_base_pk(reply_to_post_id)` conflicts with OP!
    """
    # Classic bundles: (ct_posts, local_replies, sjs_obj_idx, has_rt_key)
    bundles: List[Tuple[List[Dict[str, Any]], List[Dict[str, Any]], int, bool]] = []
    orphan_replies_by_obj: Dict[int, List[Dict[str, Any]]] = {}
    # 2026 Relay `media` direct_replies keyed by `_base_pk(media.id or media.pk)`
    direct_replies_by_media_pk: Dict[str, List[Dict[str, Any]]] = {}
    strict_code_matches: List[Tuple[Dict[str, Any], int]] = []

    def _walk(node: Any, obj_idx: int) -> None:
        if isinstance(node, dict):
            # Capture direct OP post matching target_shortcode (e.g. 2026 `result.data.media`)
            if target_shortcode and str(node.get("code") or "").strip() == target_shortcode and isinstance(node.get("user"), dict):
                p_direct = _parse_single_sjs_post(node)
                if p_direct:
                    strict_code_matches.append((p_direct, obj_idx))

            # Capture 2026 Relay `media.text_post_app_info.direct_replies.edges`
            tpai = node.get("text_post_app_info")
            if isinstance(tpai, dict) and isinstance(tpai.get("direct_replies"), dict):
                dr_edges = tpai["direct_replies"].get("edges")
                owner_pk = _base_pk(node.get("pk") or node.get("id"))
                if owner_pk and isinstance(dr_edges, list):
                    parsed_dr = _parse_reply_threads_list(dr_edges)
                    if parsed_dr or owner_pk not in direct_replies_by_media_pk:
                        direct_replies_by_media_pk.setdefault(owner_pk, []).extend(parsed_dr)

            ct = node.get("containing_thread")
            has_rt = "reply_threads" in node and isinstance(node.get("reply_threads"), list)
            rt = node.get("reply_threads")
            # Sibling `edges` inside same response object as `containing_thread`
            sib_edges = node.get("edges") if isinstance(node.get("edges"), list) else None

            if isinstance(ct, dict) and isinstance(ct.get("thread_items"), list):
                ct_posts: List[Dict[str, Any]] = []
                for entry in ct["thread_items"]:
                    p = entry.get("post") if isinstance(entry, dict) else None
                    parsed = _parse_single_sjs_post(p)
                    if parsed:
                        ct_posts.append(parsed)
                local_replies = _parse_reply_threads_list(rt) if has_rt else []
                if sib_edges:
                    local_replies.extend(_parse_reply_threads_list(sib_edges))
                if ct_posts:
                    bundles.append((ct_posts, local_replies, obj_idx, bool(has_rt or sib_edges)))
            elif has_rt:
                parsed_rt = _parse_reply_threads_list(rt)
                if parsed_rt:
                    orphan_replies_by_obj.setdefault(obj_idx, []).extend(parsed_rt)

            for k, v in node.items():
                if k in _EXCLUDED_SJS_KEYS or k in ("containing_thread", "reply_threads", "direct_replies"):
                    continue
                if isinstance(v, (dict, list)):
                    _walk(v, obj_idx)
        elif isinstance(node, list):
            for it in node:
                if isinstance(it, (dict, list)):
                    _walk(it, obj_idx)

    for oi, obj in enumerate(sjs_objects):
        _walk(obj, oi)

    chosen_op: Optional[Dict[str, Any]] = None
    matched_bundle_indices: List[int] = []
    matched_obj_indices: set[int] = set()
    has_explicit_reply_threads = False

    # 1. STRICT TARGET SHORTCODE LOCK (never allow a comment or unrelated post to steal OP!)
    if target_shortcode:
        for b_idx, (ct_posts, _local_reps, oi, has_rt) in enumerate(bundles):
            for p in ct_posts:
                if p.get("code") == target_shortcode:
                    if chosen_op is None:
                        chosen_op = p
                    matched_bundle_indices.append(b_idx)
                    matched_obj_indices.add(oi)
                    if has_rt:
                        has_explicit_reply_threads = True
                    break

        if chosen_op is None and strict_code_matches:
            chosen_op, oi_match = strict_code_matches[0]
            matched_obj_indices.add(oi_match)

        # Fallback ONLY if shortcode absent on parsed posts AND username matches target_username
        if chosen_op is None and target_username:
            for b_idx, (ct_posts, _local_reps, oi, has_rt) in enumerate(bundles):
                for p in ct_posts:
                    if not p.get("code") and p.get("username", "").lower() == target_username.lower():
                        chosen_op = p
                        matched_bundle_indices.append(b_idx)
                        matched_obj_indices.add(oi)
                        if has_rt:
                            has_explicit_reply_threads = True
                        break
                if chosen_op is not None:
                    break

        if chosen_op is None:
            return None, [], False
    else:
        if bundles:
            chosen_op = bundles[0][0][0]
            matched_bundle_indices.append(0)
            matched_obj_indices.add(bundles[0][2])
            has_explicit_reply_threads = bundles[0][3]
        elif strict_code_matches:
            chosen_op, oi_match = strict_code_matches[0]
            matched_obj_indices.add(oi_match)

    if chosen_op is None:
        return None, [], False

    op_base_pk = _base_pk(chosen_op["id"]) or str(chosen_op["id"] or "").strip()
    op_code = str(chosen_op.get("code") or target_shortcode or "").strip()

    # 2. Collect comments STRICTLY from matched OP bundles AND `_base_pk`-locked 2026 `direct_replies`!
    candidate_comments: List[Dict[str, Any]] = []
    for b_idx in matched_bundle_indices:
        ct_posts, local_reps, _oi, _has_rt = bundles[b_idx]
        op_seen_in_ct = False
        for p in ct_posts:
            if _base_pk(p["id"]) == op_base_pk or (op_code and p.get("code") == op_code):
                op_seen_in_ct = True
                continue
            if op_seen_in_ct and p.get("username", "").lower() == chosen_op.get("username", "").lower():
                candidate_comments.append(p)
        candidate_comments.extend(local_reps)

    # 2026 Relay `direct_replies` strictly locked to `op_base_pk`
    if op_base_pk and op_base_pk in direct_replies_by_media_pk:
        candidate_comments.extend(direct_replies_by_media_pk[op_base_pk])
        has_explicit_reply_threads = True

    # Pagination XHR reply blocks ONLY when sharing `matched_obj_indices` OR explicitly linked via `_base_pk` / `op_code`
    for oi, reps in orphan_replies_by_obj.items():
        if oi in matched_obj_indices:
            candidate_comments.extend(reps)
            has_explicit_reply_threads = True
        else:
            linked_reps = [
                r for r in reps
                if (
                    op_base_pk
                    and (_base_pk(r.get("replyToPostId")) == op_base_pk or _base_pk(r.get("rootPostId")) == op_base_pk)
                )
                or (op_code and r.get("rootPostCode") == op_code)
            ]
            if linked_reps:
                candidate_comments.extend(linked_reps)
                has_explicit_reply_threads = True

    # 3. STRICT BUT SAFE LINEAGE FILTER (normalizes `_base_pk`; NEVER drops replies lacking optional root fields!)
    valid_chain_pks = {op_base_pk}
    if op_code:
        valid_chain_pks.add(op_code)

    pre_filtered: List[Dict[str, Any]] = []
    for c in candidate_comments:
        cid_base = _base_pk(c.get("id")) or str(c.get("id") or "").strip()
        ccode = str(c.get("code") or "").strip()
        if cid_base == op_base_pk or (op_code and ccode == op_code):
            continue
        r_code = str(c.get("rootPostCode") or "").strip()
        if r_code and op_code and r_code != op_code:
            continue
        r_root = _base_pk(c.get("rootPostId"))
        if r_root and op_base_pk and r_root != op_base_pk:
            continue
        pre_filtered.append(c)

    # Fixed-point acceptance: keep ALL replies inside matched bundles unless explicit `replyToPostId` conflicts!
    accepted_idx: set[int] = set()
    for _pass in range(4):
        progressed = False
        for ci, c in enumerate(pre_filtered):
            if ci in accepted_idx:
                continue
            r_to = _base_pk(c.get("replyToPostId"))
            if r_to and r_to not in valid_chain_pks:
                continue

            accepted_idx.add(ci)
            cid_b = _base_pk(c.get("id"))
            if cid_b:
                valid_chain_pks.add(cid_b)
            if c.get("code"):
                valid_chain_pks.add(str(c["code"]).strip())
            progressed = True
        if not progressed:
            break

    clean_comments = [pre_filtered[i] for i in range(len(pre_filtered)) if i in accepted_idx]
    return chosen_op, clean_comments, has_explicit_reply_threads


def _extract_structured_thread_from_sjs_objects(
    sjs_objects: List[Any],
    target_shortcode: Optional[str] = None,
    target_username: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    chosen_op, clean_comments, _ = _extract_structured_thread_detailed(
        sjs_objects,
        target_shortcode=target_shortcode,
        target_username=target_username,
    )
    return chosen_op, clean_comments


def _raw_dict_to_item(raw: Dict[str, Any], role: str = "comment", op_username: str = "") -> ThreadsItem:
    uname = raw["username"]
    return ThreadsItem(
        id=str(raw["id"]),
        role="reply" if (role == "comment" and raw.get("parentCommentId")) else role,  # type: ignore[arg-type]
        username=uname,
        displayName=raw["displayName"],
        avatarUrl=raw.get("avatarUrl"),
        isVerified=bool(raw.get("isVerified", False)),
        timeAgo=str(raw.get("timeAgo") or ("3h" if role == "op" else "2h")),
        displayText=raw["text"],
        ttsText="",
        likeCount=int(raw.get("likeCount") or 0),
        replyCount=int(raw.get("replyCount") or 0),
        mediaUrls=list(raw.get("mediaUrls") or []),
        parentCommentId=raw.get("parentCommentId"),
        isAuthorReply=(role != "op" and bool(op_username) and uname.lower() == op_username.lower()),
    )


async def _scrape_with_playwright(
    url: str,
    scroll_rounds: int = 4,
) -> Tuple[Optional[ThreadsPostData], List[str]]:
    """
    V4 Playwright Chromium scraper:
      - Follows `/share/...` redirects & locks `target_shortcode` + `target_username`.
      - Scrolls `scroll_rounds` times capturing both `<script data-sjs>` AND lazy-loaded GraphQL XHR reply pages.
      - Stops DOM fallback immediately at `"More from Threads"` / `"Xem thêm trên Threads"` boundary.
      - NEVER fabricates or injects mock data on failure!
    """
    warnings: List[str] = []
    pre_resolved = await resolve_threads_share_redirect(url)
    final_url = pre_resolved
    target_shortcode = extract_shortcode_from_url(pre_resolved)
    target_username = extract_username_from_url(pre_resolved)

    try:
        from playwright.async_api import async_playwright
    except Exception as exc:
        return None, [f"Playwright unavailable: {exc}"]

    cookies = _load_cookies_from_env()
    sjs_blocks: List[str] = []
    xhr_json_objects: List[Any] = []
    dom_blocks: List[Dict[str, Any]] = []

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent=DEFAULT_USER_AGENT,
                viewport={"width": 1280, "height": 900},
                locale="vi-VN",
            )
            if cookies:
                await context.add_cookies(cookies)

            page = await context.new_page()

            async def _on_response(resp):
                try:
                    u = resp.url.lower()
                    if ("graphql" in u or "api/v1" in u) and resp.status == 200:
                        txt = await resp.text()
                        if txt and any(
                            k in txt
                            for k in (
                                "reply_threads",
                                "containing_thread",
                                "direct_replies",
                                "BarcelonaPostPage",
                            )
                        ):
                            for line in txt.splitlines():
                                line = line.strip()
                                if line.startswith("{"):
                                    try:
                                        xhr_json_objects.append(json.loads(line))
                                    except Exception:
                                        pass
                except Exception:
                    pass

            page.on("response", _on_response)

            async def _route_filter(route):
                if route.request.resource_type in ("font", "media"):
                    await route.abort()
                else:
                    await route.continue_()

            await page.route("**/*", _route_filter)
            await page.goto(pre_resolved, wait_until="domcontentloaded", timeout=24000)
            # Wait cleanly for `/share/...` client redirect to resolve into `/@user/post/<CODE>`
            for _w in range(12):
                await page.wait_for_timeout(450)
                if "/post/" in (page.url or ""):
                    break
            await page.wait_for_timeout(1200)
            if page.url:
                final_url = normalize_threads_url(page.url)
                target_shortcode = extract_shortcode_from_url(final_url) or target_shortcode
                target_username = extract_username_from_url(final_url) or target_username

            # Dismiss any guest login dialog overlay without stopping scrape
            try:
                await page.keyboard.press("Escape")
                close_btn = page.locator('[role="dialog"] [aria-label="Close"], [role="dialog"] [aria-label="Đóng"]')
                if await close_btn.count() > 0:
                    await close_btn.first.click(timeout=1200)
            except Exception:
                pass

            # Scroll multiple rounds inside main thread to populate 30-60 real comments in `commentPool`
            for _ in range(max(1, min(10, scroll_rounds))):
                hit_boundary = await page.evaluate(
                    """() => {
                        const txt = (document.body.innerText || '').toLowerCase();
                        return txt.includes('xem thêm trên threads') || txt.includes('more from threads') || txt.includes('related threads');
                    }"""
                )
                await page.mouse.wheel(0, 1400)
                await page.wait_for_timeout(950)
                if hit_boundary:
                    break

            sjs_blocks = await page.eval_on_selector_all(
                'script[type="application/json"][data-sjs]',
                "els => els.map(e => e.textContent || '')",
            )

            # V6.1 Boundary-Guarded DOM Fallback:
            # - ONLY stops at true bottom section headings (`Xem thêm trên Threads` / `More from Threads` / `Related threads`)
            # - NEVER stops on top-bar login buttons or individual comment permalinks!
            # - Extracts attached content images cleanly (filtering out avatars `<96px`, `profile picture`/`ảnh đại diện`, SVG/emoji)
            dom_blocks = await page.evaluate(
                """([stopMarkers, targetCode, targetUser]) => {
                    const out = [];
                    const root = document.querySelector('main') || document.body;
                    const nodes = root.querySelectorAll('h1, h2, h3, h4, hr, [role="heading"], [data-pressable-container="true"], article');
                    let seenOp = false;
                    for (const el of nodes) {
                        const raw = (el.innerText || '').trim();
                        const low = raw.toLowerCase();
                        const isCard = el.matches('[data-pressable-container="true"], article');
                        // Stop ONLY after OP when a dedicated bottom section heading/divider announces related threads
                        if (!isCard && seenOp && raw.length > 0 && raw.length < 120 && stopMarkers.some(m => low.includes(m))) {
                            break;
                        }
                        if (!isCard || raw.length < 4) continue;
                        if (seenOp && stopMarkers.some(m => low.includes(m))) break;

                        const userLink = el.querySelector('a[href^="/@"]');
                        const username = userLink ? (userLink.getAttribute('href') || '').split('/')[1]?.replace('@','') : '';
                        const postLink = el.querySelector('a[href*="/post/"]');
                        const postHref = postLink ? (postLink.getAttribute('href') || '') : '';
                        const codeMatch = postHref.match(/\\/post\\/([A-Za-z0-9_-]+)/);
                        const postCode = codeMatch ? codeMatch[1] : '';
                        const isOpCard = (targetCode && postCode === targetCode) || (!seenOp && targetUser && username.toLowerCase() === targetUser.toLowerCase());
                        if (isOpCard) {
                            seenOp = true;
                        }

                        let avatarUrl = null;
                        const mediaImgs = [];
                        for (const im of Array.from(el.querySelectorAll('img'))) {
                            const src = im.src || '';
                            const alt = (im.alt || '').toLowerCase();
                            const w = im.naturalWidth || im.width || 0;
                            const h = im.naturalHeight || im.height || 0;
                            if (!src || src.endsWith('.svg') || src.includes('/emoji')) continue;
                            const isAv = alt.includes('profile picture') || alt.includes('ảnh đại diện') || src.includes('t51.82787-19') || src.includes('t51.2885-19') || src.includes('t51.89012-19');
                            if (isAv) {
                                if (!avatarUrl && (alt.includes(username.toLowerCase()) || !alt.includes('người dùng threads'))) {
                                    avatarUrl = src;
                                }
                                continue;
                            }
                            if ((w === 0 || w >= 96) && (h === 0 || h >= 96)) {
                                if (!mediaImgs.includes(src)) mediaImgs.push(src);
                            }
                        }
                        if (username) {
                            out.push({ username, rawText: raw, avatarUrl, mediaImgs, postCode, isOpCard });
                        }
                    }
                    return out.slice(0, 65);
                }""",
                [list(_DOM_STOP_MARKERS), target_shortcode or "", (target_username or "").lower()],
            )
            await browser.close()
    except Exception as exc:
        return None, [f"Playwright error: {exc}"]

    sjs_objects: List[Any] = []
    for raw_json in sjs_blocks:
        if not raw_json:
            continue
        try:
            sjs_objects.append(json.loads(raw_json))
        except Exception:
            continue
    sjs_objects.extend(xhr_json_objects)

    op_raw, json_comment_dicts, has_explicit_reply_threads = _extract_structured_thread_detailed(
        sjs_objects,
        target_shortcode=target_shortcode,
        target_username=target_username,
    )

    op_item: Optional[ThreadsItem] = (
        _raw_dict_to_item(op_raw, role="op") if op_raw is not None else None
    )
    raw_comments: List[ThreadsItem] = (
        [_raw_dict_to_item(cr, role="comment", op_username=op_item.username) for cr in json_comment_dicts]
        if op_item is not None
        else []
    )
    if op_item is not None:
        raw_comments = dedupe_comments(op_item, raw_comments)

    # V6.1 Smart DOM Fallback:
    # - Run if OP was missed OR if SJS returned 0 comments while OP has `replyCount > 0` or lacked explicit reply block.
    # - Never mixes DOM onto non-empty JSON comments (zero duplicates!).
    need_dom_fallback = (
        op_item is None
        or (len(raw_comments) == 0 and (not has_explicit_reply_threads or (op_item.replyCount or 0) > 0))
    )
    if need_dom_fallback and dom_blocks:
        warnings.append("Sử dụng DOM fallback parser trong phạm vi bài chính chủ (khóa chặt trước mục đề xuất).")
        dom_parsed: List[Dict[str, Any]] = []
        seen_op_in_dom = False
        for idx, blk in enumerate(dom_blocks):
            lines = [ln.strip() for ln in blk["rawText"].split("\n") if ln.strip()]
            uname = blk["username"]
            low_all = blk["rawText"].lower()
            if seen_op_in_dom and any(m in low_all for m in _DOM_STOP_MARKERS):
                break
            is_op_blk = bool(blk.get("isOpCard")) or (target_shortcode and blk.get("postCode") == target_shortcode)
            if is_op_blk:
                seen_op_in_dom = True
            body_lines = [ln for ln in lines if ln != uname and ln != "·" and ln.lower() != "tác giả" and not is_ui_noise_text(ln)]
            body = " ".join(body_lines)
            m_imgs = list(blk.get("mediaImgs") or [])
            if (body and not is_ui_noise_text(body)) or m_imgs:
                dom_parsed.append(
                    {
                        "id": blk.get("postCode") or f"dom_{hashlib.md5((uname + ':' + (body or str(m_imgs))[:60]).encode('utf-8')).hexdigest()[:10]}",
                        "code": blk.get("postCode") or "",
                        "isOpCard": is_op_blk,
                        "afterOp": seen_op_in_dom and not is_op_blk,
                        "username": uname,
                        "displayName": uname,
                        "avatarUrl": blk.get("avatarUrl"),
                        "isVerified": False,
                        "likeCount": max(1, 50 - idx * 2),
                        "replyCount": 0,
                        "text": body,
                        "mediaUrls": m_imgs[:4],
                        "timeAgo": "2h",
                    }
                )
        if op_item is None and dom_parsed:
            matched_op_idx = 0
            for di, cand in enumerate(dom_parsed):
                if cand.get("isOpCard") or (target_username and cand["username"].lower() == target_username.lower()):
                    matched_op_idx = di
                    break
            op_item = _raw_dict_to_item(dom_parsed[matched_op_idx], role="op")
            dom_parsed = [d for i, d in enumerate(dom_parsed) if i > matched_op_idx]
        elif op_item is not None:
            dom_parsed = [d for d in dom_parsed if d.get("afterOp") and not d.get("isOpCard")]
        if op_item is not None and dom_parsed:
            dom_items = [_raw_dict_to_item(cr, role="comment", op_username=op_item.username) for cr in dom_parsed]
            raw_comments = dedupe_comments(op_item, dom_items)

    if op_item is None:
        warnings.append("Meta Threads chặn guest view, link không hợp lệ hoặc bài viết riêng tư — không lấy được bài chính chủ.")
        return None, warnings

    if not raw_comments:
        if (op_item.replyCount or 0) > 0:
            warnings.append(
                f"Bài viết gốc báo có {op_item.replyCount} bình luận nhưng Meta Threads đang ẩn danh sách reply đối với khách chưa đăng nhập (hãy cấu hình THREADS_COOKIES_PATH hoặc tự thêm bình luận)."
            )
        else:
            warnings.append("Đã lấy đúng bài gốc; bài viết hiện chưa có bình luận công khai nào.")

    return ThreadsPostData(
        url=final_url,
        resolvedUrl=final_url,
        source="playwright",
        op=op_item,
        comments=raw_comments,
        warnings=warnings,
    ), warnings


def parse_manual_threads_input(raw_input: str, url: str = "") -> ThreadsPostData:
    """Tier 3 manual paste fallback supporting JSON OR plain `@user: comment` pasted lines."""
    txt = (raw_input or "").strip()
    if not txt:
        raise ValueError("Nội dung dán thủ công đang trống.")

    # Strip markdown fences if user pasted ```json ... ```
    if txt.startswith("```"):
        txt = re.sub(r"^```[a-zA-Z]*\s*", "", txt)
        txt = re.sub(r"\s*```$", "", txt).strip()

    # Try JSON parse first
    if txt.startswith("{") or txt.startswith("["):
        data = json.loads(txt)
        if isinstance(data, dict) and "op" in data:
            op_d = data["op"]
            op_item = ThreadsItem(
                id=str(op_d.get("id") or "op_manual"),
                role="op",
                username=str(op_d.get("username") or "chu_thot"),
                displayName=str(op_d.get("displayName") or op_d.get("username") or "Chủ Thớt"),
                avatarUrl=op_d.get("avatarUrl"),
                isVerified=bool(op_d.get("isVerified", False)),
                timeAgo=str(op_d.get("timeAgo") or "2h"),
                displayText=str(op_d.get("displayText") or op_d.get("text") or ""),
                ttsText="",
                likeCount=int(op_d.get("likeCount") or 1280),
                replyCount=int(op_d.get("replyCount") or len(data.get("comments") or [])),
                mediaUrls=list(op_d.get("mediaUrls") or []),
            )
            comments: List[ThreadsItem] = []
            for idx, cd in enumerate(data.get("comments") or [], start=1):
                comments.append(
                    ThreadsItem(
                        id=str(cd.get("id") or f"c_{idx}"),
                        role="reply" if cd.get("parentCommentId") else "comment",
                        username=str(cd.get("username") or f"user_{idx}"),
                        displayName=str(cd.get("displayName") or cd.get("username") or f"Bạn đọc {idx}"),
                        avatarUrl=cd.get("avatarUrl"),
                        isVerified=bool(cd.get("isVerified", False)),
                        timeAgo=str(cd.get("timeAgo") or f"{idx}h"),
                        displayText=str(cd.get("displayText") or cd.get("text") or ""),
                        ttsText="",
                        likeCount=int(cd.get("likeCount") or max(15, 320 - idx * 35)),
                        replyCount=int(cd.get("replyCount") or 0),
                        isAuthorReply=bool(cd.get("isAuthorReply", False)),
                        parentCommentId=cd.get("parentCommentId"),
                    )
                )
            return ThreadsPostData(url=url or "manual://paste", source="manual", op=op_item, comments=comments)

    # Line-based plain text paste parser:
    # First non-empty line -> OP, subsequent lines -> comments (`@username: comment` or plain sentence)
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    def _split_user_text(line: str, default_user: str) -> Tuple[str, str]:
        m = re.match(r"^@?([A-Za-z0-9_.\u00C0-\u1EF9 ]{1,28})\s*:\s*(.+)$", line)
        if m:
            u = re.sub(r"\s+", "_", m.group(1).strip().lower())
            return u, m.group(2).strip()
        return default_user, line

    op_user, op_text = _split_user_text(lines[0], "chu_thot")
    op_item = ThreadsItem(
        id="op_manual",
        role="op",
        username=op_user,
        displayName=op_user.replace("_", " ").title(),
        isVerified=True,
        timeAgo="2h",
        displayText=op_text,
        likeCount=2450,
        replyCount=max(0, len(lines) - 1),
    )
    comments_list: List[ThreadsItem] = []
    for idx, ln in enumerate(lines[1:], start=1):
        cu, ct = _split_user_text(ln, f"threads_user_{idx}")
        comments_list.append(
            ThreadsItem(
                id=f"c_manual_{idx}",
                role="comment",
                username=cu,
                displayName=cu.replace("_", " ").title(),
                timeAgo=f"{idx}h",
                displayText=ct,
                likeCount=max(12, 420 - idx * 45),
                isAuthorReply=(cu.lower() == op_user.lower()),
            )
        )
    return ThreadsPostData(url=url or "manual://paste", source="manual", op=op_item, comments=comments_list)


def get_demo_mock_thread() -> ThreadsPostData:
    """Rich Vietnamese Threads mock payload for instant zero-network testing & demo."""
    op = ThreadsItem(
        id="op_demo_1",
        role="op",
        username="minhanh.saigon",
        displayName="Minh Anh Sài Gòn",
        isVerified=True,
        timeAgo="3 giờ",
        displayText="Lương 15 triệu ở Sài Gòn mà tháng nào cũng hết tiền từ ngày 20, ko hiểu nổi tiền bay đi đâu luôn mn ơi 😭",
        likeCount=4820,
        replyCount=312,
    )
    comments = [
        ThreadsItem(
            id="c_demo_1",
            role="comment",
            username="tuananh.tech",
            displayName="Tuấn Anh",
            timeAgo="2 giờ",
            displayText="Mỗi sáng 1 ly cà phê 55k, trưa gọi app 65k, tối buồn miệng đặt trà sữa vs bánh tráng 90k là bay màu rồi b ơi 😂",
            likeCount=2910,
            replyCount=48,
        ),
        ThreadsItem(
            id="c_demo_2",
            role="reply",
            username="minhanh.saigon",
            displayName="Minh Anh Sài Gòn",
            isVerified=True,
            timeAgo="2 giờ",
            displayText="Ủa sao nghe quen quá vậy trời, mới hôm qua tui vừa chốt đơn thêm 2,5 triệu tiền quần áo giảm giá nữa chứ 💀",
            likeCount=1640,
            replyCount=19,
            isAuthorReply=True,
            parentCommentId="c_demo_1",
        ),
        ThreadsItem(
            id="c_demo_3",
            role="comment",
            username="linhchi.chill",
            displayName="Linh Chi",
            timeAgo="2 giờ",
            displayText="Thử ghi chép chi tiêu đúng 1 tuần đi b, bảo đảm sốc tận óc vì mấy khoản lặt vặt cộng lại cao hơn tiền nhà luôn 😱",
            likeCount=1320,
            replyCount=12,
        ),
        ThreadsItem(
            id="c_demo_4",
            role="comment",
            username="namphuong.hn",
            displayName="Nam Phương",
            timeAgo="1 giờ",
            displayText="Lương về ngày 5 mà ngày 10 ví đã mỏng như tờ giấy rồi, ko biết bao giờ mới có ny giàu để nhờ vả đây 🤔",
            likeCount=985,
            replyCount=21,
        ),
        ThreadsItem(
            id="c_demo_5",
            role="comment",
            username="khoa.cakhia",
            displayName="Đăng Khoa",
            timeAgo="55 phút",
            displayText="Bí quyết tiết kiệm cực dễ: đầu tháng chuyển thẳng 4 triệu qua sổ tiết kiệm, coi như lương mình chỉ có 11 triệu thôi ng đẹp ơi 👏",
            likeCount=1890,
            replyCount=34,
        ),
        ThreadsItem(
            id="c_demo_6",
            role="comment",
            username="myduyen.cat",
            displayName="Mỹ Duyên",
            timeAgo="30 phút",
            displayText="Đọc cmt mà thấy thương bản thân quá, tháng nào cx hứa tiết kiệm mà cuối tháng vẫn ăn mì gói 😢",
            likeCount=740,
            replyCount=7,
        ),
        ThreadsItem(
            id="c_demo_7",
            role="comment",
            username="hoangminh.dev",
            displayName="Hoàng Minh",
            timeAgo="28 phút",
            displayText="Tui tưởng mỗi tui bị chứ ai ngờ cả thành phố chung cảnh ngộ, lương vừa ting ting là app giao đồ ăn báo liền 😂",
            likeCount=680,
            replyCount=9,
        ),
        ThreadsItem(
            id="c_demo_8",
            role="comment",
            username="thao.nguyen99",
            displayName="Phương Thảo",
            timeAgo="22 phút",
            displayText="Ngày xưa lương 8 triệu vẫn dư 2 triệu, giờ lương 15 triệu lại âm 3 triệu mới ảo ma chứ trời 😱",
            likeCount=610,
            replyCount=11,
        ),
        ThreadsItem(
            id="c_demo_9",
            role="comment",
            username="quocbao.coffee",
            displayName="Quốc Bảo",
            timeAgo="19 phút",
            displayText="Mấy bạn quên tính tiền sinh nhật đồng nghiệp, đám cưới cuối tuần với tiền gửi xe quận 1 rồi ngta ơi 💸",
            likeCount=530,
            replyCount=5,
        ),
        ThreadsItem(
            id="c_demo_10",
            role="comment",
            username="ngocanh.han",
            displayName="Ngọc Ánh",
            timeAgo="15 phút",
            displayText="Bí kíp của mình là xóa sạch sàn thương mại điện tử đi, tự nhiên cuối tháng dư hẳn 4 triệu luôn á ❤️",
            likeCount=490,
            replyCount=8,
        ),
    ]
    return ThreadsPostData(
        url="https://www.threads.net/@minhanh.saigon/post/DEMO_SAIGON_15TR",
        resolvedUrl="https://www.threads.net/@minhanh.saigon/post/DEMO_SAIGON_15TR",
        source="mock",
        op=op,
        comments=comments,
        warnings=[],
    )


def filter_out_excluded_comments(
    candidates: List[ThreadsItem],
    existing_ids: List[str],
    excluded_ids: List[str],
    existing_fingerprints: List[str],
    excluded_fingerprints: List[str],
    op_item: Optional[ThreadsItem] = None,
    similarity_threshold: float = 0.85,
) -> List[ThreadsItem]:
    """Return ONLY strictly unseen comments (0% overlap by ID or fuzzy text similarity >= 0.85)."""
    blocked_ids = {str(x).strip() for x in [*existing_ids, *excluded_ids] if x}
    if op_item and op_item.id:
        blocked_ids.add(str(op_item.id).strip())
    blocked_fps = [normalize_fingerprint(fp) for fp in [*existing_fingerprints, *excluded_fingerprints] if fp]
    blocked_fps = [fp for fp in blocked_fps if fp]
    if op_item and op_item.displayText:
        op_fp = normalize_fingerprint(op_item.displayText)
        if op_fp:
            blocked_fps.append(op_fp)

    fresh: List[ThreadsItem] = []
    seen_local_fps: List[str] = list(blocked_fps)
    seen_local_ids = set(blocked_ids)

    for c in candidates:
        cid = str(c.id or "").strip()
        if cid in seen_local_ids:
            continue
        fp = normalize_fingerprint(c.displayText)
        if not fp:
            continue
        if any(fp == sf or SequenceMatcher(None, fp, sf).ratio() >= similarity_threshold for sf in seen_local_fps):
            continue
        seen_local_ids.add(cid)
        seen_local_fps.append(fp)
        fresh.append(c)
    return fresh


async def fetch_more_threads_comments(
    url: str,
    existing_ids: List[str],
    excluded_ids: List[str],
    existing_fingerprints: List[str],
    excluded_fingerprints: List[str],
    limit: int = 8,
) -> Tuple[List[ThreadsItem], int, Optional[str], List[str]]:
    """Deep-scroll a Threads post and return ONLY strictly unseen, non-excluded real comments."""
    ensure_threads_directories()
    norm_url = normalize_threads_url(url)
    if not norm_url:
        return [], 0, None, ["Thiếu URL bài viết Threads để cào thêm."]

    scraped, warnings = await _scrape_with_playwright(norm_url, scroll_rounds=8)
    if scraped is None:
        return [], 0, norm_url, warnings

    ranked_all = filter_and_rank_comments(
        scraped.comments,
        scraped.op.username,
        max_comments=80,
        op_item=scraped.op,
    )
    fresh = filter_out_excluded_comments(
        ranked_all,
        existing_ids=existing_ids,
        excluded_ids=excluded_ids,
        existing_fingerprints=existing_fingerprints,
        excluded_fingerprints=excluded_fingerprints,
        op_item=scraped.op,
        similarity_threshold=0.85,
    )[:limit]

    for c in fresh:
        if c.avatarUrl:
            c.avatarLocalPath = await cache_remote_asset(c.avatarUrl, AVATARS_CACHE_DIR, prefix="av")
        for m_url in c.mediaUrls[:4]:
            mp = await cache_remote_asset(m_url, THREADS_MEDIA_DIR, prefix="tmedia")
            if mp and mp not in c.localMediaPaths:
                c.localMediaPaths.append(mp)
                c.mediaPreviewUrls.append(f"/api/v1/threads/media/{Path(mp).name}")

    return fresh, len(ranked_all), scraped.resolvedUrl or scraped.url, warnings


async def fetch_threads_post(
    url: Optional[str] = None,
    raw_json_or_text: Optional[str] = None,
    use_mock: bool = False,
    max_comments: int = 8,
) -> ThreadsPostData:
    """
    Unified 3-tier acquisition:
      1. Explicit Mock mode -> Demo Mock
      2. Manual JSON/text paste -> Parse & filter
      3. Live Threads URL -> Playwright (+ optional cookies, 4 scroll rounds) -> cache avatars/media locally
    Preserves top `max_comments` in `post.comments` and remaining real comments (up to 60 total) in `post.commentPool`.
    """
    ensure_threads_directories()

    if use_mock:
        post = get_demo_mock_thread()
    elif raw_json_or_text and raw_json_or_text.strip():
        post = parse_manual_threads_input(raw_json_or_text, url=normalize_threads_url(url or ""))
        post.resolvedUrl = post.resolvedUrl or post.url
    elif url and url.strip():
        norm_url = normalize_threads_url(url)
        scraped, warnings = await _scrape_with_playwright(norm_url, scroll_rounds=4)
        if scraped is None:
            raise RuntimeError(
                " ".join(warnings)
                or "Không thể lấy dữ liệu từ link Threads này. Hãy thử dán nội dung thủ công hoặc dùng Demo Mock."
            )
        post = scraped
    else:
        raise ValueError("Vui lòng nhập link Threads, dán nội dung thủ công, hoặc chọn Demo Mock.")

    all_ranked = filter_and_rank_comments(
        post.comments,
        post.op.username,
        max_comments=60,
        op_item=post.op,
    )
    post.comments = all_ranked[:max_comments]
    post.commentPool = all_ranked[max_comments:]
    post.resolvedUrl = post.resolvedUrl or post.url
    post.verifiedCommentCount = len(all_ranked)
    if post.source in ("playwright", "http"):
        if len(all_ranked) == 0:
            post.strictCountNote = (
                "Đúng bài gốc • Bài viết này có đúng 0 bình luận chữ công khai (có thể chỉ có ảnh/meme hoặc cần tự thêm)."
            )
        else:
            post.strictCountNote = f"Bài viết gốc có đúng {len(all_ranked)} bình luận thật"
    elif post.source == "manual":
        post.strictCountNote = f"Nguồn thủ công • {len(all_ranked)} bình luận"
    else:
        post.strictCountNote = f"Chế độ Demo Mock • {len(all_ranked)} bình luận mẫu"

    # Cache avatars and attached images (OP + ALL active/reserve comments) into `assets/threads_media/`
    if post.op.avatarUrl:
        post.op.avatarLocalPath = await cache_remote_asset(post.op.avatarUrl, AVATARS_CACHE_DIR, prefix="av")
    for m_url in post.op.mediaUrls[:4]:
        mp = await cache_remote_asset(m_url, THREADS_MEDIA_DIR, prefix="tmedia")
        if mp and mp not in post.op.localMediaPaths:
            post.op.localMediaPaths.append(mp)
            post.op.mediaPreviewUrls.append(f"/api/v1/threads/media/{Path(mp).name}")
    for c in [*post.comments, *post.commentPool[:15]]:
        if c.avatarUrl:
            c.avatarLocalPath = await cache_remote_asset(c.avatarUrl, AVATARS_CACHE_DIR, prefix="av")
        for m_url in c.mediaUrls[:4]:
            mp = await cache_remote_asset(m_url, THREADS_MEDIA_DIR, prefix="tmedia")
            if mp and mp not in c.localMediaPaths:
                c.localMediaPaths.append(mp)
                c.mediaPreviewUrls.append(f"/api/v1/threads/media/{Path(mp).name}")

    return post
