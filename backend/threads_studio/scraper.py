"""Two-tier Threads post/comment scraper + smart Vietnamese filter + manual/mock fallbacks."""

from __future__ import annotations

import hashlib
import json
import os
import re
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


def filter_and_rank_comments(
    comments: List[ThreadsItem],
    op_username: str,
    max_comments: int = 8,
) -> List[ThreadsItem]:
    """Filter spam/trivial comments and keep top ranked + paired author replies."""
    seen_texts = set()
    kept: List[ThreadsItem] = []
    by_id: Dict[str, ThreadsItem] = {}

    for c in comments:
        norm_text = re.sub(r"\s+", " ", (c.displayText or "").strip().lower())
        if not norm_text or norm_text in seen_texts:
            continue
        if is_spam_or_trivial_comment(c.displayText, c.likeCount):
            continue
        if not c.isAuthorReply and op_username and c.username.lower() == op_username.lower():
            c.isAuthorReply = True
        seen_texts.add(norm_text)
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


def _extract_threads_posts_from_sjs_json(data: Any) -> List[Dict[str, Any]]:
    """Recursively walk Threads <script data-sjs> JSON payload to extract thread_items posts."""
    extracted: List[Dict[str, Any]] = []
    seen_ids = set()

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            if "thread_items" in node and isinstance(node["thread_items"], list):
                for entry in node["thread_items"]:
                    post = entry.get("post") if isinstance(entry, dict) else None
                    if isinstance(post, dict):
                        pid = str(post.get("pk") or post.get("id") or "")
                        caption_obj = post.get("caption") or {}
                        text = str(caption_obj.get("text") or "").strip() if isinstance(caption_obj, dict) else ""
                        if not text:
                            tpai = post.get("text_post_app_info") or {}
                            if isinstance(tpai, dict):
                                text = str(tpai.get("direct_reply_count") and "" or "")
                        user_obj = post.get("user") or {}
                        username = str(user_obj.get("username") or "").strip()
                        if username and (text or post.get("image_versions2") or post.get("carousel_media")):
                            key = pid or f"{username}:{text[:40]}"
                            if key not in seen_ids:
                                seen_ids.add(key)
                                media_urls: List[str] = []
                                img_v2 = post.get("image_versions2") or {}
                                cands = img_v2.get("candidates") if isinstance(img_v2, dict) else None
                                if isinstance(cands, list) and cands:
                                    u = cands[0].get("url")
                                    if u:
                                        media_urls.append(str(u))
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
                                extracted.append(
                                    {
                                        "id": pid or hashlib.md5(key.encode("utf-8")).hexdigest()[:10],
                                        "username": username,
                                        "displayName": str(user_obj.get("full_name") or username),
                                        "avatarUrl": user_obj.get("profile_pic_url"),
                                        "isVerified": bool(user_obj.get("is_verified", False)),
                                        "likeCount": int(post.get("like_count") or 0),
                                        "replyCount": reply_cnt,
                                        "text": text,
                                        "mediaUrls": media_urls,
                                        "timeAgo": "3h",
                                    }
                                )
            for v in node.values():
                if isinstance(v, (dict, list)):
                    _walk(v)
        elif isinstance(node, list):
            for it in node:
                if isinstance(it, (dict, list)):
                    _walk(it)

    _walk(data)
    return extracted


async def _scrape_with_playwright(url: str) -> Tuple[Optional[ThreadsPostData], List[str]]:
    """Tier 1/2 Playwright Chromium scraper supporting data-sjs JSON + DOM fallback."""
    warnings: List[str] = []
    norm_url = normalize_threads_url(url)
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
            await page.goto(norm_url, wait_until="domcontentloaded", timeout=22000)
            await page.wait_for_timeout(2400)
            # Scroll slightly to hydrate visible replies
            await page.mouse.wheel(0, 1200)
            await page.wait_for_timeout(1200)

            sjs_blocks = await page.eval_on_selector_all(
                'script[type="application/json"][data-sjs]',
                "els => els.map(e => e.textContent || '')",
            )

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

    parsed_posts: List[Dict[str, Any]] = []
    for raw_json in sjs_blocks:
        if not raw_json:
            continue
        try:
            obj = json.loads(raw_json)
            parsed_posts.extend(_extract_threads_posts_from_sjs_json(obj))
        except Exception:
            continue

    # Deduplicate parsed_posts preserving order
    dedup: List[Dict[str, Any]] = []
    seen = set()
    for pp in parsed_posts:
        k = (pp["username"], pp["text"])
        if k not in seen:
            seen.add(k)
            dedup.append(pp)

    if not dedup and dom_blocks:
        warnings.append("Sử dụng DOM fallback parser từ trang Threads.")
        for idx, blk in enumerate(dom_blocks):
            lines = [ln.strip() for ln in blk["rawText"].split("\n") if ln.strip()]
            uname = blk["username"]
            body_lines = [ln for ln in lines if ln != uname and not re.match(r"^\d+[hdwm]$", ln)]
            body = " ".join(body_lines[1:4] if len(body_lines) > 1 else body_lines)
            if body:
                dedup.append(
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

    if not dedup:
        warnings.append("Meta Threads chặn guest view hoặc bài viết riêng tư — không lấy được nội dung.")
        return None, warnings

    op_raw = dedup[0]
    op_item = ThreadsItem(
        id=str(op_raw["id"]),
        role="op",
        username=op_raw["username"],
        displayName=op_raw["displayName"],
        avatarUrl=op_raw.get("avatarUrl"),
        isVerified=bool(op_raw.get("isVerified", False)),
        timeAgo=str(op_raw.get("timeAgo") or "3h"),
        displayText=op_raw["text"],
        ttsText=op_raw["text"],
        likeCount=int(op_raw.get("likeCount") or 0),
        replyCount=int(op_raw.get("replyCount") or len(dedup) - 1),
        mediaUrls=list(op_raw.get("mediaUrls") or []),
    )
    comments: List[ThreadsItem] = []
    for idx, cr in enumerate(dedup[1:], start=1):
        comments.append(
            ThreadsItem(
                id=str(cr.get("id") or f"c_{idx}"),
                role="comment",
                username=cr["username"],
                displayName=cr["displayName"],
                avatarUrl=cr.get("avatarUrl"),
                isVerified=bool(cr.get("isVerified", False)),
                timeAgo=str(cr.get("timeAgo") or f"{idx+1}h"),
                displayText=cr["text"],
                ttsText=cr["text"],
                likeCount=int(cr.get("likeCount") or 0),
                replyCount=int(cr.get("replyCount") or 0),
                mediaUrls=list(cr.get("mediaUrls") or []),
                isAuthorReply=(cr["username"].lower() == op_item.username.lower()),
            )
        )

    return ThreadsPostData(url=norm_url, source="playwright", op=op_item, comments=comments, warnings=warnings), warnings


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

    post.comments = filter_and_rank_comments(post.comments, post.op.username, max_comments=max_comments)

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
