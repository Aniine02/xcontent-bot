"""Một lượt quét: đọc mọi nguồn đang bật cùng lúc, lưu tin mới, ghi tình trạng từng nguồn; chọn Top tin."""

import asyncio
import logging
import time
from typing import Optional

from xteam import rank, sources, store

log = logging.getLogger("xteam.scout")
_LOCK = asyncio.Lock()


AUTO_OFF = 6  # lỗi 6 lượt liền (~12 giờ) thì tạm tắt nguồn, báo 1 lần
OFF_NOTES: list[str] = []  # tên nguồn vừa bị tạm tắt, bot đọc rồi báo


X_STATE = {"logged_out": False}  # tài khoản X clone bị đăng xuất: bot đọc rồi báo chủ bot


async def _one(src: dict) -> list[dict]:
    from xteam import xbrowser
    try:
        items = await sources.fetch(src)
        await store.source_status(src["id"], True, len(items))
        if src.get("kind") == "x":
            X_STATE["logged_out"] = False
        return items
    except xbrowser.NotLogged:  # không phải lỗi của nguồn: không tính, không tự tắt
        X_STATE["logged_out"] = True
        return []
    except Exception as e:  # nguồn lỗi không làm hỏng cả lượt quét
        fails = await store.source_status(src["id"], False, 0, f"{type(e).__name__}: {e}")
        log.warning("Nguồn %s lỗi (%d lần liền): %s", src["name"], fails, e)
        if fails >= AUTO_OFF:
            await store.set_source_active(src["id"], False)
            OFF_NOTES.append(src["name"])
        return []


async def scan(with_x: bool = True) -> Optional[dict]:
    """Trả {new, ok, bad} hoặc None nếu đang có lượt quét khác. with_x=False: chỉ đọc báo / Telegram (nhẹ, quét dày được)."""
    if _LOCK.locked():
        return None
    async with _LOCK:
        srcs = await store.sources()
        web = [s for s in srcs if s["kind"] != "x"]
        batches = list(await asyncio.gather(*(_one(s) for s in web)))
        if with_x:
            X_STATE["logged_out"] = False  # mỗi lượt đọc X đều thử lại (Anii có thể đã đăng nhập / xác minh xong)
        for s in (s for s in srcs if s["kind"] == "x" and with_x):  # X: một hồ sơ Chrome, đọc lần lượt
            if X_STATE["logged_out"]:  # nguồn đầu bị chặn thì dừng lượt này, không mở X liên tục
                break
            batches.append(await _one(s))
        items = [dict(it, key=rank.key(it["link"])) for b in batches for it in b]
        new = await store.add_items(items)
        try:
            trend = await sources.trending()
            await store.set_meta("trend", trend)
            await store.set_meta("cg_ok", True)
        except Exception as e:
            await store.set_meta("cg_ok", False)
            log.warning("CoinGecko lỗi: %s", e)
        await store.set_meta("scan_at", time.time())
        if with_x:
            await store.set_meta("x_scan_at", time.time())
        ok = sum(1 for b in batches if b)
        log.info("Quét xong: %d tin mới, %d/%d nguồn có tin", new, ok, len(batches))
        return {"new": new, "ok": ok, "bad": len(batches) - ok}


async def top(chat_id: int, n: int = 5, daily: bool = False) -> list[dict]:
    """Bản tin chung (daily): bỏ tin đã gửi trong bản tin chung trước. Bản riêng: bỏ tin người này đã thấy.
    Tin đã có người nhận thì không đưa vào danh sách mới."""
    skip = await store.shown_keys(0 if daily else chat_id) | set(await store.claims())
    return rank.pick(await ranked(), skip, n=n)


async def ranked() -> list[dict]:
    items = await store.recent_items(rank.WINDOW_H)
    return rank.rank(items, await store.get_meta("trend", []), prefs=await store.get_meta("prefs", {}) or {})
