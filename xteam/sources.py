"""
Trinh sát: đọc tin mới từ các nguồn CÔNG KHAI (RSS báo crypto quốc tế + Việt Nam, Google News, CoinGecko coin đang nóng).

Không đăng nhập tài khoản nào, không dùng Chrome của Anii. Mỗi tin giữ nguyên link gốc và tên nguồn.
Muốn thêm / bớt nguồn: sửa danh sách FEEDS bên dưới.
"""

import email.utils
import html
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Optional

import httpx

# Nguồn có sẵn. kind: rss (RSS / Atom) hoặc tg (kênh Telegram công khai, đọc trang t.me/s/<kênh>).
# Nguồn Google News: tên báo lấy theo từng tin (thẻ <source>). Người dùng thêm / tắt nguồn bằng /themnguon, /nguon (lưu ở database).
GN = "https://news.google.com/rss/search?q={q}%20when:1d&hl={hl}&gl={gl}&ceid={gl}:{hl}"
_FEEDS = [
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/", "en"),
    ("The Block", "https://www.theblock.co/rss.xml", "en"),
    ("Decrypt", "https://decrypt.co/feed", "en"),
    ("Cointelegraph", "https://cointelegraph.com/rss", "en"),
    ("Blockworks", "https://blockworks.co/feed", "en"),
    ("The Defiant", "https://thedefiant.io/api/feed", "en"),
    ("Bitcoin Magazine", "https://bitcoinmagazine.com/feed", "en"),
    ("Google News", GN.format(q="crypto%20OR%20bitcoin%20OR%20ethereum", hl="en-US", gl="US"), "en"),
    ("Blogtienao", "https://blogtienao.com/feed/", "vi"),
    ("Google News VN", GN.format(q="bitcoin%20OR%20crypto%20OR%20%22ti%E1%BB%81n%20%C4%91i%E1%BB%87n%20t%E1%BB%AD%22"
                                    "%20OR%20%22ti%E1%BB%81n%20m%C3%A3%20h%C3%B3a%22%20OR%20blockchain", hl="vi", gl="VN"), "vi"),
]
_TG = [("Coin68", "coin68", "vi"), ("Upside (Coin98)", "Coin98Insights", "vi"), ("Wu Blockchain", "wublockchainenglish", "en")]
BUILTIN = [{"name": n, "url": u, "lang": l, "kind": "rss"} for n, u, l in _FEEDS] + \
          [{"name": n, "url": f"https://t.me/s/{c}", "lang": l, "kind": "tg"} for n, c, l in _TG]
TRENDING_URL = "https://api.coingecko.com/api/v3/search/trending"
MAX_BYTES = 3_000_000
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) xteam-news-reader"

_client: Optional[httpx.AsyncClient] = None


def http() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=8.0), headers={"User-Agent": UA},
                                    follow_redirects=True)
    return _client


async def close() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


def clean(text: str, limit: int = 0) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit].rsplit(" ", 1)[0] + "…" if limit and len(text) > limit else text


def when(raw: str) -> Optional[float]:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return email.utils.parsedate_to_datetime(raw).timestamp()
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


ATOM = "{http://www.w3.org/2005/Atom}"
MEDIA = "{http://search.yahoo.com/mrss/}"


def item_image(it) -> str:
    """Ảnh của tin trong RSS: media:content / media:thumbnail / enclosure ảnh."""
    for tag in (MEDIA + "content", MEDIA + "thumbnail"):
        for m in it.iter(tag):
            url = m.get("url", "")
            if url.startswith("http") and (m.get("medium") in (None, "image") or "image" in (m.get("type") or "image")):
                return url
    for e in it.iter("enclosure"):
        if (e.get("type") or "").startswith("image") and (e.get("url") or "").startswith("http"):
            return e.get("url")
    return ""


def parse_feed(xml: bytes, feed: str, lang: str, now: Optional[float] = None) -> list[dict]:
    """RSS hoặc Atom → danh sách tin {title, link, source, lang, at, summary, feed}."""
    now = now or time.time()
    root = ET.fromstring(xml)
    out = []
    for it in root.iter():
        if it.tag not in ("item", ATOM + "entry"):
            continue
        title = clean(it.findtext("title") or it.findtext(ATOM + "title") or "")
        link = (it.findtext("link") or "").strip()
        if not link:
            a = it.find(ATOM + "link")
            link = a.get("href", "") if a is not None else ""
        src = it.find("source")
        source = (src.text or "").strip() if src is not None and src.text else feed
        if src is not None and title.endswith(" - " + source):  # Google News gắn " - Tên báo" vào cuối tiêu đề
            title = title[: -len(" - " + source)].strip()
        at = when(it.findtext("pubDate") or it.findtext(ATOM + "published") or it.findtext(ATOM + "updated") or "")
        summary = "" if src is not None else clean(it.findtext("description") or it.findtext(ATOM + "summary") or "", 400)
        if title and link.startswith("http"):
            out.append({"title": title, "link": link, "source": source, "lang": lang, "at": min(at or now, now),
                        "summary": summary, "feed": feed, "image": item_image(it)})
    return out


TG_CHANNEL = re.compile(r"^(?:https?://)?(?:t\.me|telegram\.me)/(?:s/)?([A-Za-z][A-Za-z0-9_]{3,31})/?$|^@([A-Za-z][A-Za-z0-9_]{3,31})$")


def tg_channel(text: str) -> Optional[str]:
    """'t.me/coin68', 'https://t.me/s/coin68', '@coin68' → 'coin68'."""
    m = TG_CHANNEL.match((text or "").strip())
    return (m.group(1) or m.group(2)) if m else None


def _lines(fragment: str) -> list[str]:
    import unicodedata
    fragment = unicodedata.normalize("NFKC", fragment)  # chữ in đậm kiểu 𝗕𝗶𝘁𝗰𝗼𝗶𝗻 → Bitcoin
    text = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", "\n", fragment)))
    out = []
    for line in text.split("\n"):
        line = re.sub(r"#\w+", "", line)
        line = re.sub(r"(?i)\b(chi tiết|xem thêm|đọc thêm|nguồn|read more|source|details?|link)\s*:?\s*https?://\S+", "", line)
        line = re.sub(r"https?://\S+", "", line)
        line = re.sub(r"^[^\w\"“'(\[$]+", "", line).strip()  # bỏ emoji / ký hiệu đầu dòng
        line = re.sub(r"\s+", " ", line)
        if line:
            out.append(line)
    return out


def parse_tg(page: str, name: str, lang: str, now: Optional[float] = None) -> list[dict]:
    """Trang xem công khai t.me/s/<kênh> → tin {title (dòng đầu), link (bài gốc nếu có, không thì link bài Telegram), …}."""
    now = now or time.time()
    out = []
    for block in re.split(r'(?=<div class="tgme_widget_message_wrap)', page):
        pid = re.search(r'data-post="([^"]+)"', block)
        body = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', block, re.S)
        if not pid or not body:
            continue
        lines = _lines(body.group(1))
        lines = [l for l in lines if len(l) >= 15] or lines
        if not lines:
            continue
        title = lines[0] if len(lines[0]) <= 160 else lines[0][:160].rsplit(" ", 1)[0] + "…"
        ext = [html.unescape(h) for h in re.findall(r'<a[^>]+href="(https?://[^"]+)"', body.group(1))
               if not re.match(r"https?://(t\.me|telegram\.(org|me))/", h)]
        t = re.search(r'<time[^>]+datetime="([^"]+)"', block)
        at = when(t.group(1)) if t else None
        pic = re.search(r"tgme_widget_message_photo_wrap[^>]*background-image:url\('([^']+)'\)", block)
        out.append({"title": title, "link": ext[0] if ext else f"https://t.me/{pid.group(1)}", "source": name, "lang": lang,
                    "at": min(at or now, now), "summary": clean(" ".join(lines[1:]), 400), "feed": name,
                    "image": pic.group(1) if pic else ""})
    return out


async def _get(url: str) -> bytes:
    r = await http().get(url)
    r.raise_for_status()
    if len(r.content) > MAX_BYTES:
        raise ValueError("trang quá lớn")
    return r.content


X_URL = re.compile(r"^(?:https?://)?(?:www\.)?(?:x|twitter)\.com/(i/lists/\d+|[A-Za-z0-9_]{1,15})/?(?:\?.*)?$")
X_RESERVED = {"home", "explore", "search", "i", "notifications", "messages", "settings", "login"}


def x_url(text: str) -> Optional[str]:
    """Link X List hoặc trang KOL → link chuẩn (None nếu không phải)."""
    m = X_URL.match((text or "").strip())
    if not m or m.group(1).lower() in X_RESERVED:
        return None
    part = m.group(1)
    return f"https://x.com/{part if part.startswith('i/lists/') else part.lower()}"  # tên X không phân biệt hoa thường


def tweets_to_items(tweets: list[dict], feed: str, now: Optional[float] = None) -> list[dict]:
    """Bài X → tin. Bỏ bài ghim, bài quá ngắn, bài chỉ ghi nguồn ("Source: link")."""
    now = now or time.time()
    out = []
    for t in tweets:
        lines = [l for l in _lines(t["text"].replace("\n", "<br>")) if len(l) >= 3]
        body = " ".join(lines)
        if t.get("pinned") or len(body) < 40 or re.match(r"(?i)^(source|nguồn|link)\b", body):
            continue
        first = lines[0] if len(lines[0]) >= 25 or len(lines) == 1 else lines[0] + " " + lines[1]
        title = first if len(first) <= 160 else first[:160].rsplit(" ", 1)[0] + "…"
        out.append({"title": title, "link": t["url"], "source": "@" + t["handle"], "lang": guess_lang([{"title": body}]),
                    "at": min(t["at"], now), "summary": clean(body[len(first):], 400), "feed": feed, "views": t.get("views", 0),
                    "image": t.get("image", "")})
    return out


async def fetch(src: dict) -> list[dict]:
    if src.get("kind") == "x":
        from xteam import xbrowser
        _, tweets = await xbrowser.read(src["url"])
        return tweets_to_items(tweets, src["name"])
    raw = await _get(src["url"])
    if src.get("kind") == "tg":
        return parse_tg(raw.decode("utf-8", "replace"), src["name"], src["lang"])
    return parse_feed(raw, src["name"], src["lang"])


def guess_lang(items: list[dict]) -> str:
    text = " ".join(it["title"] for it in items[:10])
    need = 5 if len(items) > 1 else 3
    return "vi" if len(re.findall(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", text.lower())) >= need else "en"


async def probe(text: str) -> tuple[Optional[dict], str]:
    """Người dùng dán link nguồn mới: thử đọc ngay. Trả (nguồn, '') nếu đọc được tin, không thì (None, lý do)."""
    text = text.strip()
    ch = tg_channel(text)
    xu = x_url(text)
    try:
        if xu:
            from xteam import xbrowser
            try:
                title, tweets = await xbrowser.read(xu, scrolls=1)
            except xbrowser.NotLogged:
                return None, "Tài khoản X của bot đang bị đăng xuất, chưa đọc được X. Nhờ Anii đăng nhập lại."
            name = title if "/i/lists/" in xu and title else "@" + xu.rsplit("/", 1)[1]
            items = tweets_to_items(tweets, name)
            src = {"name": name, "url": xu, "kind": "x"}
        elif ch:
            page = (await _get(f"https://t.me/s/{ch}")).decode("utf-8", "replace")
            m = re.search(r'<meta property="og:title" content="([^"]+)"', page)
            name = html.unescape(m.group(1)) if m else ch
            items = parse_tg(page, name, "en")
            src = {"name": name, "url": f"https://t.me/s/{ch}", "kind": "tg"}
        elif re.match(r"https?://", text):
            raw = await _get(text)
            root = ET.fromstring(raw)
            name = clean(root.findtext("channel/title") or root.findtext("{http://www.w3.org/2005/Atom}title") or "") \
                or re.sub(r"^https?://(www\.)?", "", text).split("/")[0]
            items = parse_feed(raw, name, "en")
            src = {"name": name, "url": text, "kind": "rss"}
        else:
            return None, "Dán link X List / trang X, kênh Telegram công khai (t.me/…) hoặc link RSS."
    except ET.ParseError:
        return None, "Link này không phải RSS. Dán link RSS hoặc kênh Telegram công khai."
    except Exception as e:
        return None, f"Không đọc được ({type(e).__name__})."
    if not items:
        return None, "Đọc được nhưng chưa thấy bài nào (kênh riêng tư hoặc không có chữ)."
    src["lang"] = guess_lang(items)
    return src, ""


async def trending() -> list[dict]:
    """Coin đang được tìm nhiều trên CoinGecko: [{symbol, name, id, change (% 24h), rank}]."""
    r = await http().get(TRENDING_URL)
    r.raise_for_status()
    out = []
    for c in r.json().get("coins", []):
        it = c.get("item", {})
        ch = (it.get("data") or {}).get("price_change_percentage_24h") or {}
        out.append({"symbol": (it.get("symbol") or "").upper(), "name": it.get("name") or "", "id": it.get("id") or "",
                    "change": ch.get("usd"), "rank": it.get("market_cap_rank")})
    return out
