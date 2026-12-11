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

from .paths import AVATARS_CACHE_DIR, MEDIA_CACHE_DIR, ensure_threads_directories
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


def extract_shortcode_from_url(url: str) -> Optional[str]:
    """Extract Threads post/share shortcode from `/@user/post/<CODE>` or `/share/<CODE>`."""
    m = re.search(r"/(?:post|share)/([A-Za-z0-9_-]+)", url or "")
    return m.group(1) if m else None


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


def is_spam_or_trivial_comment(text: str, like_count: int = 0) -> bool:
    """Reject @mention-only tags, promo links, and trivial <3-word filler unless high engagement."""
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
    op_id = str(op.id or "").strip()

    # Pass 1: filter UI noise, filter OP clones, and keep richest copy per ID
    by_id: Dict[str, ThreadsItem] = {}
    id_order: List[str] = []

    for idx, item in enumerate(raw_comments):
        if is_ui_noise_text(item.displayText):
            continue
        fp = normalize_fingerprint(item.displayText)
        if not fp:
            continue
        cid = str(item.id or f"anon_{idx}").strip()
        if op_id and cid == op_id:
            continue
        if op_fp and (fp == op_fp or SequenceMatcher(None, fp, op_fp).ratio() >= 0.90):
            continue

        if cid in by_id:
            if _item_richness_key(item) > _item_richness_key(by_id[cid]):
                by_id[cid] = item
        else:
            by_id[cid] = item
            id_order.append(cid)

    # Pass 2: sequential fingerprint & fuzzy similarity dedupe across distinct IDs
    deduped: List[ThreadsItem] = []
    seen_fps: List[str] = []
    seen_user_fps = set()

    for cid in id_order:
        item = by_id[cid]
        fp = normalize_fingerprint(item.displayText)
        user_key = (item.username.lower().strip(), fp)
        if user_key in seen_user_fps:
            continue
        if any(fp == sf or SequenceMatcher(None, fp, sf).ratio() >= 0.88 for sf in seen_fps):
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
        if is_spam_or_trivial_comment(c.displayText, c.likeCount):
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
    "related_posts",
    "quoted_post_preview",
    "quoted_post",
    "embedded_post",
    "reposted_post",
    "upsell",
}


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
    if not text and not post.get("image_versions2") and not post.get("carousel_media"):
        return None

    media_urls: List[str] = []
    img_v2 = post.get("image_versions2") or {}
    cands = img_v2.get("candidates") if isinstance(img_v2, dict) else None
    if isinstance(cands, list) and cands and cands[0].get("url"):
        media_urls.append(str(cands[0]["url"]))
    for car in (post.get("carousel_media") or []):
        if isinstance(car, dict):
            iv = car.get("image_versions2") or {}
            cc = iv.get("candidates") if isinstance(iv, dict) else None
            if isinstance(cc, list) and cc and cc[0].get("url"):
                media_urls.append(str(cc[0]["url"]))

    reply_cnt = 0
    tpai = post.get("text_post_app_info") or {}
    if isinstance(tpai, dict):
        reply_cnt = int(tpai.get("direct_reply_count") or 0)

    key = pid or code or f"{username}:{text[:40]}"
    full_name = str(user_obj.get("full_name") or "").strip()
    return {
        "id": pid or code or hashlib.md5(key.encode("utf-8")).hexdigest()[:10],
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
    }


def _extract_structured_thread_from_sjs_objects(
    sjs_objects: List[Any],
    target_shortcode: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Strictly extract OP from `containing_thread` and comments from `reply_threads`,
    ignoring `recommended_threads`, `related_posts`, and `quoted_post_preview`.
    Falls back to bounded `thread_items` only if structured containers are absent.
    """
    op_candidates: List[Dict[str, Any]] = []
    reply_candidates: List[Dict[str, Any]] = []
    generic_candidates: List[Dict[str, Any]] = []

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            # Prioritize explicit Threads thread containers
            ct = node.get("containing_thread")
            if isinstance(ct, dict) and isinstance(ct.get("thread_items"), list):
                for entry in ct["thread_items"]:
                    p = entry.get("post") if isinstance(entry, dict) else None
                    parsed = _parse_single_sjs_post(p)
                    if parsed:
                        op_candidates.append(parsed)

            rt = node.get("reply_threads")
            if isinstance(rt, list):
                for thread_blk in rt:
                    if not isinstance(thread_blk, dict):
                        continue
                    t_items = thread_blk.get("thread_items")
                    if not isinstance(t_items, list):
                        continue
                    parent_id: Optional[str] = None
                    for idx, entry in enumerate(t_items):
                        p = entry.get("post") if isinstance(entry, dict) else None
                        parsed = _parse_single_sjs_post(p, parent_id=(parent_id if idx > 0 else None))
                        if parsed:
                            if idx == 0:
                                parent_id = parsed["id"]
                            reply_candidates.append(parsed)

            if "thread_items" in node and isinstance(node["thread_items"], list):
                for idx, entry in enumerate(node["thread_items"]):
                    p = entry.get("post") if isinstance(entry, dict) else None
                    parsed = _parse_single_sjs_post(p)
                    if parsed:
                        generic_candidates.append(parsed)

            for k, v in node.items():
                if k in _EXCLUDED_SJS_KEYS:
                    continue
                if isinstance(v, (dict, list)):
                    _walk(v)
        elif isinstance(node, list):
            for it in node:
                if isinstance(it, (dict, list)):
                    _walk(it)

    for obj in sjs_objects:
        _walk(obj)

    chosen_op: Optional[Dict[str, Any]] = None
    if target_shortcode:
        for cand in op_candidates + generic_candidates:
            if cand.get("code") == target_shortcode:
                chosen_op = cand
                break
    if chosen_op is None and op_candidates:
        chosen_op = op_candidates[0]

    if chosen_op is not None:
        comments = reply_candidates if reply_candidates else [
            g for g in generic_candidates if g["id"] != chosen_op["id"]
        ]
        return chosen_op, comments

    if generic_candidates:
        return generic_candidates[0], generic_candidates[1:]

    return None, []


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


async def _scrape_with_playwright(url: str) -> Tuple[Optional[ThreadsPostData], List[str]]:
    """Tier 1/2 Playwright Chromium scraper with `/share` redirect resolution & non-overlapping DOM fallback."""
    warnings: List[str] = []
    pre_resolved = await resolve_threads_share_redirect(url)
    final_url = pre_resolved
    target_shortcode = extract_shortcode_from_url(pre_resolved)

    try:
        from playwright.async_api import async_playwright
    except Exception as exc:
        return None, [f"Playwright unavailable: {exc}"]

    cookies = _load_cookies_from_env()
    sjs_blocks: List[str] = []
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

            async def _route_filter(route):
                if route.request.resource_type in ("font", "media"):
                    await route.abort()
                else:
                    await route.continue_()

            await page.route("**/*", _route_filter)
            await page.goto(pre_resolved, wait_until="domcontentloaded", timeout=22000)
            await page.wait_for_timeout(2400)
            # Follow client-side redirect on /share/... links
            if page.url:
                final_url = normalize_threads_url(page.url)
                target_shortcode = extract_shortcode_from_url(final_url) or target_shortcode

            await page.mouse.wheel(0, 1200)
            await page.wait_for_timeout(1200)

            sjs_blocks = await page.eval_on_selector_all(
                'script[type="application/json"][data-sjs]',
                "els => els.map(e => e.textContent || '')",
            )

            # Collect DOM blocks strictly as fallback (only parsed if JSON comments < 1)
            dom_blocks = await page.evaluate(
                """() => {
                    const out = [];
                    const containers = document.querySelectorAll('[data-pressable-container="true"], article');
                    for (const el of containers) {
                        const text = (el.innerText || '').trim();
                        if (!text || text.length < 6) continue;
                        const userLink = el.querySelector('a[href^="/@"]');
                        const username = userLink ? (userLink.getAttribute('href') || '').split('/')[1]?.replace('@','') : '';
                        const imgs = Array.from(el.querySelectorAll('img')).map(i => i.src).filter(Boolean);
                        if (username) {
                            out.push({ username, rawText: text, imgs });
                        }
                    }
                    return out.slice(0, 30);
                }"""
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

    op_raw, json_comment_dicts = _extract_structured_thread_from_sjs_objects(
        sjs_objects, target_shortcode=target_shortcode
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

    # STRICT RULE: Only fall back to DOM if JSON yielded < 1 comment (NEVER merge DOM on top of JSON!)
    if len(raw_comments) < 1 and dom_blocks:
        warnings.append("Sử dụng DOM fallback parser từ trang Threads.")
        dom_parsed: List[Dict[str, Any]] = []
        for idx, blk in enumerate(dom_blocks):
            lines = [ln.strip() for ln in blk["rawText"].split("\n") if ln.strip()]
            uname = blk["username"]
            body_lines = [
                ln
                for ln in lines
                if ln != uname
                and not is_ui_noise_text(ln)
            ]
            body = " ".join(body_lines[1:4] if len(body_lines) > 1 else body_lines)
            if body and not is_ui_noise_text(body):
                dom_parsed.append(
                    {
                        "id": f"dom_{idx}",
                        "username": uname,
                        "displayName": uname,
                        "avatarUrl": blk["imgs"][0] if blk.get("imgs") else None,
                        "isVerified": False,
                        "likeCount": max(1, 40 - idx * 4),
                        "replyCount": 0,
                        "text": body,
                        "mediaUrls": blk["imgs"][1:2] if len(blk.get("imgs") or []) > 1 else [],
                        "timeAgo": "2h",
                    }
                )
        if op_item is None and dom_parsed:
            op_item = _raw_dict_to_item(dom_parsed[0], role="op")
            dom_parsed = dom_parsed[1:]
        if op_item is not None and dom_parsed:
            dom_items = [_raw_dict_to_item(cr, role="comment", op_username=op_item.username) for cr in dom_parsed]
            raw_comments = dedupe_comments(op_item, dom_items)

    if op_item is None:
        warnings.append("Meta Threads chặn guest view hoặc bài viết riêng tư — không lấy được nội dung.")
        return None, warnings

    return ThreadsPostData(url=final_url, source="playwright", op=op_item, comments=raw_comments, warnings=warnings), warnings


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
    ]
    return ThreadsPostData(
        url="https://www.threads.net/@minhanh.saigon/post/DEMO_SAIGON_15TR",
        source="mock",
        op=op,
        comments=comments,
        warnings=[],
    )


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
      3. Live Threads URL -> Playwright (+ optional cookies) -> cache avatars/media locally
    """
    ensure_threads_directories()

    if use_mock:
        post = get_demo_mock_thread()
    elif raw_json_or_text and raw_json_or_text.strip():
        post = parse_manual_threads_input(raw_json_or_text, url=normalize_threads_url(url or ""))
    elif url and url.strip():
        norm_url = normalize_threads_url(url)
        scraped, warnings = await _scrape_with_playwright(norm_url)
        if scraped is None:
            raise RuntimeError(
                " ".join(warnings)
                or "Không thể lấy dữ liệu từ link Threads này. Hãy thử dán nội dung thủ công hoặc dùng Demo Mock."
            )
        post = scraped
    else:
        raise ValueError("Vui lòng nhập link Threads, dán nội dung thủ công, hoặc chọn Demo Mock.")

    post.comments = filter_and_rank_comments(
        post.comments,
        post.op.username,
        max_comments=max_comments,
        op_item=post.op,
    )

    # Cache avatars and OP media locally for crisp offline Pillow rendering
    if post.op.avatarUrl:
        post.op.avatarLocalPath = await cache_remote_asset(post.op.avatarUrl, AVATARS_CACHE_DIR, prefix="av")
    for m_url in post.op.mediaUrls[:2]:
        mp = await cache_remote_asset(m_url, MEDIA_CACHE_DIR, prefix="media")
        if mp:
            post.op.localMediaPaths.append(mp)
    for c in post.comments:
        if c.avatarUrl:
            c.avatarLocalPath = await cache_remote_asset(c.avatarUrl, AVATARS_CACHE_DIR, prefix="av")

    return post
