"""
Tự theo dõi trang X của mỗi người (đặt trong /settings): đọc bằng tài khoản clone, nhận ra bài vừa đăng, ghép với bản nháp
đã viết (so nội dung), ghi lượt xem / thích / repost / reply. Không cần ai bấm "Đã đăng" hay dán link bài.

Chỉ đọc. Không like / follow / reply. Bài đăng tay (không từ bản nháp) vẫn ghi lại để bot học thêm.
"""

import logging
import time
from typing import Optional

from xteam import rank, store, xbrowser

log = logging.getLogger("xteam.track")
EVERY = 6 * 3600
WINDOW = 72 * 3600     # chỉ xét bài 3 ngày gần đây (lượt xem cập nhật trong thời gian này)
MATCH = 0.5            # tỉ lệ chữ trùng tối thiểu giữa bài X và bản nháp
MIN_SHARED = 3         # … và ít nhất chừng này từ có nghĩa trùng nhau


def overlap(a: str, b: str) -> float:
    ta, tb = rank.tokens(a), rank.tokens(b)
    return len(ta & tb) / min(len(ta), len(tb)) if ta and tb else 0.0


def best_draft(text: str, at: float, drafts: list[dict]) -> Optional[dict]:
    """Bản nháp giống bài X nhất (viết trước lúc đăng, trùng ≥ MATCH và ≥ MIN_SHARED từ). Hoà thì lấy bản trùng nhiều từ hơn."""
    t = rank.tokens(text)
    cands = []
    for d in drafts:
        if d["at"] > at + 600:
            continue
        shared = len(t & rank.tokens(d["text"]))
        if shared >= MIN_SHARED and overlap(text, d["text"]) >= MATCH:
            cands.append((overlap(text, d["text"]), shared, d["at"], d))
    return max(cands, key=lambda c: c[:3])[3] if cands else None


async def track_user(u: dict, now: Optional[float] = None) -> int:
    """Đọc trang X của một người. Trả số bài mới ghép được với bản nháp. NotLogged nếu tài khoản clone bị đăng xuất."""
    now = now or time.time()
    _, tweets = await xbrowser.read(f"https://x.com/{u['x_handle']}", scrolls=1)
    mine = [t for t in tweets if t["handle"].lower() == u["x_handle"].lower() and not t["repost"] and now - t["at"] <= WINDOW]
    drafts = await store.my_drafts(u["id"], hours=WINDOW / 3600 + 24)
    used = {p["draft_id"] for p in await store.posts(u["id"], days=5) if p.get("draft_id")}
    linked = 0
    for t in mine:
        row = await store.upsert_post(u["id"], t)
        if row.get("draft_id"):
            continue
        d = best_draft(t["text"], t["at"], [d for d in drafts if d["id"] not in used])
        if d:
            used.add(d["id"])
            await store.link_post(t["id"], d["id"], d["sid"])
            if d["status"] != "posted":
                await store.set_draft(d["id"], status="posted", posted_at=t["at"])
            linked += 1
    return linked


async def track_all() -> int:
    n = 0
    for u in await store.users("active"):
        if u.get("x_handle"):
            try:
                n += await track_user(u)
            except xbrowser.NotLogged:
                raise
            except Exception as e:
                log.warning("Không đọc được trang X của %s: %s", u["id"], e)
    return n
