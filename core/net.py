"""
Mạng có hay không. Mac ngủ / rớt wifi thì mọi việc cần mạng đều lỗi: thay vì ghi hàng trăm traceback vào log,
ghi đúng một dòng "mất mạng từ …" và một dòng "có mạng lại sau … phút"; các việc chờ có mạng rồi làm bù.
Dùng chung cho Termii, bot chính và bot khách (chỉ đọc/ghi log, không gửi gì đi đâu).
"""

import asyncio
import logging
import socket
import time
from datetime import datetime, timedelta, timezone

VN = timezone(timedelta(hours=7))
PROBE = ("api.telegram.org", 443)
_STATE = {"ok": True, "checked": 0.0, "down_since": None}
log = logging.getLogger("net")


async def online(ttl: float = 30) -> bool:
    """Kết nối được tới Telegram không (nhớ kết quả ttl giây cho đỡ thử liên tục)."""
    if time.time() - _STATE["checked"] < ttl:
        return _STATE["ok"]
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(*PROBE), 6)
        w.close()
        ok = True
    except (OSError, asyncio.TimeoutError):
        ok = False
    _STATE["checked"] = time.time()
    note(ok)
    return ok


def note(ok: bool) -> None:
    """Ghi log đúng lúc đổi trạng thái: một dòng khi mất mạng, một dòng khi có lại."""
    if not ok and _STATE["down_since"] is None:
        _STATE["down_since"] = time.time()
        log.warning("Mất mạng từ %s (Mac ngủ hoặc rớt wifi). Tạm dừng việc cần mạng, có mạng lại sẽ làm bù.",
                    datetime.now(VN).strftime("%d/%m %H:%M"))
    elif ok and _STATE["down_since"] is not None:
        mins = int((time.time() - _STATE["down_since"]) // 60)
        _STATE["down_since"] = None
        log.warning("Có mạng lại sau %d phút.", mins)
    _STATE["ok"] = ok


def is_net_error(err: BaseException) -> bool:
    """Lỗi do mất mạng (không phải lỗi code): xét cả lỗi gốc bị bọc bên trong."""
    seen = 0
    while err is not None and seen < 6:
        name = type(err).__name__
        mod = type(err).__module__ or ""
        if isinstance(err, (socket.gaierror, ConnectionError, TimeoutError, asyncio.TimeoutError)):
            return True
        if mod.startswith(("httpx", "httpcore")) and name in (
                "ConnectError", "ConnectTimeout", "ReadTimeout", "ReadError", "WriteError", "RemoteProtocolError",
                "PoolTimeout", "NetworkError", "TimeoutException", "TransportError"):
            return True
        if mod.startswith("telegram") and name in ("NetworkError", "TimedOut"):
            return True
        err = err.__cause__ or err.__context__
        seen += 1
    return False
