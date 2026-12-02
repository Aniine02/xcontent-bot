"""
Ảnh gốc cho bài X: lấy từ chính các nguồn của tin (ảnh trong RSS, kênh Telegram, bài X, ảnh đại diện og:image của bài báo),
tải về, bỏ ảnh quá nhỏ / logo / trùng, trả vài lựa chọn để người viết chọn 1. Anii chấp nhận dùng ảnh báo (01/12/2026).
"""

import asyncio
import hashlib
import io
import re
from pathlib import Path
from typing import Optional

from core.config import DATA_DIR
from xteam import sources

OUT = DATA_DIR / "xteam_images"
MAX_BYTES = 6_000_000
MIN_W = 500
MAX_OPTIONS = 4
LOGO = re.compile(r"(?i)(logo|favicon|default|placeholder|avatar|icon|sprite|blank)")
OG = re.compile(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)(?::src)?["\'][^>]+content=["\']([^"\']+)["\']'
                r'|<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\']', re.I)


async def og_image(link: str) -> Optional[str]:
    """Ảnh đại diện của bài báo (og:image / twitter:image)."""
    if any(h in link for h in ("news.google.com", "t.me/", "coingecko.com", "x.com/")):
        return None
    try:
        r = await sources.http().get(link)
        if r.status_code != 200:
            return None
        m = OG.search(r.text[:300_000])
        return (m.group(1) or m.group(2)).replace("&amp;", "&") if m else None
    except Exception:
        return None


async def _download(url: str) -> Optional[bytes]:
    try:
        r = await sources.http().get(url)
        if r.status_code != 200 or not r.headers.get("content-type", "image").startswith("image") or len(r.content) > MAX_BYTES:
            return None
        return r.content
    except Exception:
        return None


def usable(data: bytes) -> Optional[tuple[int, int]]:
    """Kích thước ảnh nếu dùng được (đủ lớn, không quá dọc / quá dẹt)."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        w, h = im.size
    except Exception:
        return None
    if w < MIN_W or not (0.6 <= w / max(h, 1) <= 2.6):
        return None
    return w, h


async def candidates(card: dict, name: str, limit: int = MAX_OPTIONS) -> list[tuple[str, Path]]:
    """[(nguồn, đường dẫn ảnh)] tối đa `limit` ảnh gốc khác nhau cho tin này."""
    urls: list[tuple[str, str]] = list(card.get("images") or [])
    links = card.get("links", [])[:5]
    og = await asyncio.gather(*(og_image(link) for _, link in links))
    urls += [(src, u) for (src, _), u in zip(links, og) if u]
    seen_url, seen_hash, out = set(), set(), []
    OUT.mkdir(parents=True, exist_ok=True)
    for src, url in urls:
        if url in seen_url or LOGO.search(url.split("?")[0]):
            continue
        seen_url.add(url)
        data = await _download(url)
        if not data or not usable(data):
            continue
        h = hashlib.sha1(data).hexdigest()
        if h in seen_hash:
            continue
        seen_hash.add(h)
        p = OUT / f"{name}_{len(out) + 1}_{h[:8]}.jpg"
        p.write_bytes(data)
        out.append((src, p))
        if len(out) >= limit:
            break
    return out
