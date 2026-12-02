"""
Tình trạng X Content cho Termii (Anii hỏi "X Content sao rồi"). CHỈ ĐỌC data/xteam.db (mở chế độ read-only) và log.

Chiều một chiều: Termii đọc X Content; X Content không bao giờ đọc dữ liệu của Termii.
"""

import asyncio
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from core.config import DATA_DIR

VN = timezone(timedelta(hours=7))
DB = DATA_DIR / "xteam.db"
LOG = DATA_DIR / "logs" / "xteam.log"
LABEL = "com.anii.xai.xteam"


def _q(c, sql: str, params: tuple = ()) -> list:
    try:
        return c.execute(sql, params).fetchall()
    except sqlite3.Error:
        return []


async def running() -> Optional[bool]:
    p = await asyncio.create_subprocess_exec("launchctl", "print", f"gui/{os.getuid()}/{LABEL}",
                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    out, _ = await p.communicate()
    if p.returncode != 0:
        return None  # chưa cài dịch vụ
    return "state = running" in out.decode(errors="replace")


async def restart() -> bool:
    p = await asyncio.create_subprocess_exec("launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{LABEL}",
                                             stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    return await p.wait() == 0


def log_errors(day: str) -> int:
    """Số dòng lỗi thật hôm nay trong log (dòng log có dạng "01/12 08:00:01 [ERROR] …")."""
    if not LOG.exists():
        return 0
    n = 0
    with open(LOG, errors="replace") as f:
        for line in f:
            if line.startswith(day) and "[ERROR]" in line:
                n += 1
    return n


def people(c, start: float) -> list[dict]:
    """Hoạt động hôm nay của từng người: nhận tin, bài nháp, đã đăng, tin chat với AI (không có nội dung chat)."""
    day = datetime.fromtimestamp(start, VN).strftime("%Y-%m-%d")
    out = []
    for uid, name in _q(c, "SELECT id, name FROM users WHERE status = 'active' ORDER BY at"):
        n = lambda sql: (_q(c, sql, (uid, start)) or [[0]])[0][0]
        chat = (_q(c, "SELECT n FROM usage WHERE user_id = ? AND day = ? AND kind = 'chat'", (uid, day)) or [[0]])[0][0]
        out.append({"name": name or str(uid), "claims": n("SELECT COUNT(*) FROM claims WHERE user_id = ? AND at >= ?"),
                    "drafts": n("SELECT COUNT(*) FROM drafts WHERE user_id = ? AND at >= ?"),
                    "posted": n("SELECT COUNT(*) FROM drafts WHERE user_id = ? AND posted_at >= ?"), "chat": chat})
    return out


FIX_LABEL = {"running": "AI đang sửa", "ready": "chờ áp dụng", "interrupted": "bị gián đoạn", "failed": "chưa sửa được",
             "applied": "đã áp dụng", "dropped": "đã bỏ", "undone": "đã hoàn tác"}


def fixes(c, start: float) -> list[str]:
    """Các lần sửa code X Content hôm nay (/fix): ai yêu cầu, việc gì, đang ở đâu."""
    import json
    row = _q(c, "SELECT value FROM meta WHERE key = 'fixjobs'")
    try:
        jobs = json.loads(row[0][0]) if row else {}
    except (ValueError, TypeError):
        jobs = {}
    return [f"{x.get('who', '?')}: {x.get('request', '')[:70]} ({FIX_LABEL.get(x.get('status'), x.get('status'))})"
            for x in (jobs or {}).values() if x.get("at", 0) >= start]


def snapshot(db: Path = DB, now: Optional[float] = None) -> dict:
    now = now or time.time()
    if not db.exists():
        return {}
    start = datetime.fromtimestamp(now, VN).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        users = dict(_q(c, "SELECT status, COUNT(*) FROM users GROUP BY status"))
        srcs = _q(c, "SELECT name, active, ok FROM sources")
        scan = _q(c, "SELECT value FROM meta WHERE key = 'scan_at'")
        return {
            "active": users.get("active", 0), "pending": users.get("pending", 0),
            "sources_on": sum(1 for _, a, _ in srcs if a), "sources_bad": [n for n, a, ok in srcs if a and ok == 0],
            "sources_off": [n for n, a, _ in srcs if not a],
            "scan_at": float(scan[0][0]) if scan else None,
            "claims": (_q(c, "SELECT COUNT(*) FROM claims WHERE at >= ?", (start,)) or [[0]])[0][0],
            "drafts": (_q(c, "SELECT COUNT(*) FROM drafts WHERE at >= ?", (start,)) or [[0]])[0][0],
            "posted": (_q(c, "SELECT COUNT(*) FROM drafts WHERE posted_at >= ?", (start,)) or [[0]])[0][0],
            "fb_new": (_q(c, "SELECT COUNT(*) FROM feedback WHERE status = 'new'") or [[0]])[0][0],
            "fb_todo": (_q(c, "SELECT COUNT(*) FROM feedback WHERE status = 'todo'") or [[0]])[0][0],
            "people": people(c, start),
            "fixes": fixes(c, start),
        }
    finally:
        c.close()


async def report(now: Optional[float] = None) -> str:
    now = now or time.time()
    run = await running()
    s = snapshot(now=now)
    head = {True: "X Content đang chạy ✓", False: "X Content KHÔNG chạy", None: "X Content chưa được cài chạy nền"}[run]
    if not s:
        return head + ". Chưa có dữ liệu."
    lines = [head]
    lines.append(f"Người dùng: {s['active']}" + (f" (+{s['pending']} chờ duyệt)" if s["pending"] else ""))
    scan = f"quét lần cuối {datetime.fromtimestamp(s['scan_at'], VN):%H:%M}" if s["scan_at"] else "chưa quét"
    bad = f", lỗi: {', '.join(s['sources_bad'])}" if s["sources_bad"] else ""
    off = f", đang tắt: {', '.join(s['sources_off'])}" if s["sources_off"] else ""
    lines.append(f"Nguồn: {s['sources_on']} đang đọc · {scan}{bad}{off}")
    lines.append(f"Hôm nay: {s['claims']} tin được nhận · {s['drafts']} bài nháp · {s['posted']} đã đăng")
    for p in s.get("people", []):
        if p["claims"] or p["drafts"] or p["chat"]:
            lines.append(f"· {p['name']}: nhận {p['claims']} tin, {p['drafts']} bài nháp, {p['posted']} đã đăng, {p['chat']} tin chat AI")
        else:
            lines.append(f"· {p['name']}: hôm nay chưa dùng")
    if s.get("fixes"):
        lines.append("Sửa code hôm nay:")
        lines += [f"· {f}" for f in s["fixes"]]
    if s["fb_new"] or s["fb_todo"]:
        lines.append(f"Góp ý: {s['fb_new']} mới chờ duyệt (trong X Content) · {s['fb_todo']} việc cần làm")
    errs = log_errors(datetime.fromtimestamp(now, VN).strftime("%d/%m"))
    if errs:
        lines.append(f"Log hôm nay có {errs} dòng lỗi")
    return "\n".join(lines)
