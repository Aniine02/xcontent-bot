"""
Dữ liệu riêng của bot xteam: data/xteam.db. Không bao giờ mở data/agent.db (Termii) hay data/guests.db (bot khách).

Chứa: tin đã quét (công khai), nguồn (có sẵn + người dùng thêm), người dùng được duyệt, bản tin đã gửi
(kèm mã tin nhắn để sửa lại khi có người nhận tin), ai đã nhận tin nào.
"""

import json
import time
from typing import Any, Optional

import aiosqlite

from core.config import DATA_DIR

DB = DATA_DIR / "xteam.db"
KEEP_DAYS = 7

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (key TEXT PRIMARY KEY, title TEXT, link TEXT, source TEXT, lang TEXT, at REAL,
    summary TEXT, feed TEXT, seen_at REAL);
CREATE INDEX IF NOT EXISTS items_at ON items(at);
CREATE TABLE IF NOT EXISTS sources (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, url TEXT UNIQUE, lang TEXT, kind TEXT,
    added_by INTEGER, at REAL, active INTEGER NOT NULL DEFAULT 1, ok INTEGER, n INTEGER, error TEXT, checked_at REAL);
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, username TEXT, status TEXT NOT NULL DEFAULT 'pending',
    by INTEGER, at REAL);
CREATE TABLE IF NOT EXISTS briefs (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, title TEXT, at REAL, data TEXT);
CREATE TABLE IF NOT EXISTS brief_msgs (brief_id INTEGER, chat_id INTEGER, message_id INTEGER, PRIMARY KEY (brief_id, chat_id));
CREATE TABLE IF NOT EXISTS shown (key TEXT, chat_id INTEGER, at REAL, PRIMARY KEY (key, chat_id));
CREATE TABLE IF NOT EXISTS claims (sid TEXT PRIMARY KEY, keys TEXT, user_id INTEGER, name TEXT, at REAL);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS drafts (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, sid TEXT, brief_id INTEGER, idx INTEGER,
    lang TEXT, text TEXT, flags TEXT, engine TEXT, status TEXT NOT NULL DEFAULT 'draft', image TEXT, at REAL, posted_at REAL);
CREATE TABLE IF NOT EXISTS usage (user_id INTEGER, day TEXT, kind TEXT, n INTEGER, PRIMARY KEY (user_id, day, kind));
CREATE TABLE IF NOT EXISTS posts (tweet_id TEXT PRIMARY KEY, user_id INTEGER, draft_id INTEGER, sid TEXT, url TEXT, text TEXT,
    at REAL, views INTEGER, likes INTEGER, reposts INTEGER, replies INTEGER, checked_at REAL);
CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, text TEXT,
    status TEXT NOT NULL DEFAULT 'new', by INTEGER, at REAL, done_at REAL);
"""
MIGRATE = ["ALTER TABLE users ADD COLUMN lang TEXT", "ALTER TABLE users ADD COLUMN premium INTEGER",
           "ALTER TABLE users ADD COLUMN x_handle TEXT", "ALTER TABLE sources ADD COLUMN fails INTEGER NOT NULL DEFAULT 0",
           "ALTER TABLE claims ADD COLUMN brief_id INTEGER", "ALTER TABLE claims ADD COLUMN idx INTEGER",
           "ALTER TABLE items ADD COLUMN views INTEGER", "ALTER TABLE users ADD COLUMN alerts INTEGER NOT NULL DEFAULT 0",
           "ALTER TABLE users ADD COLUMN voice TEXT", "ALTER TABLE users ADD COLUMN voice_at REAL",
           "ALTER TABLE users ADD COLUMN voice_n INTEGER", "ALTER TABLE users ADD COLUMN voice_note TEXT",
           "ALTER TABLE users ADD COLUMN voice_off INTEGER NOT NULL DEFAULT 0",
           "ALTER TABLE users ADD COLUMN voice_samples TEXT", "ALTER TABLE users ADD COLUMN voice_len INTEGER",
           "ALTER TABLE items ADD COLUMN image TEXT", "ALTER TABLE users ADD COLUMN voice_sig TEXT"]


async def init(builtin: list[dict] = (), owners: dict = None) -> None:
    """Tạo bảng, nạp nguồn có sẵn (nguồn đã bị tắt thì giữ tắt), bảo đảm chủ bot luôn được dùng."""
    DB.parent.mkdir(parents=True, exist_ok=True)
    now = time.time()
    async with aiosqlite.connect(DB) as c:
        await c.executescript(SCHEMA)
        for sql in MIGRATE:  # cột thêm sau, database cũ chưa có
            try:
                await c.execute(sql)
            except aiosqlite.OperationalError:
                pass
        await c.executemany("INSERT OR IGNORE INTO sources (name, url, lang, kind, added_by, at) VALUES (?,?,?,?,0,?)",
                            [(s["name"], s["url"], s["lang"], s["kind"], now) for s in builtin])
        for uid, name in (owners or {}).items():
            await c.execute("INSERT INTO users (id, name, status, by, at) VALUES (?,?,'active',0,?) "
                            "ON CONFLICT(id) DO UPDATE SET status='active'", (uid, name, now))
        await c.commit()


async def _exec(sql: str, params: tuple = ()) -> int:
    async with aiosqlite.connect(DB) as c:
        cur = await c.execute(sql, params)
        await c.commit()
        return cur.lastrowid if sql.lstrip().upper().startswith("INSERT") else cur.rowcount


async def _all(sql: str, params: tuple = ()) -> list[dict]:
    async with aiosqlite.connect(DB) as c:
        c.row_factory = aiosqlite.Row
        async with c.execute(sql, params) as cur:
            return [dict(r) for r in await cur.fetchall()]


async def _one(sql: str, params: tuple = ()) -> Optional[dict]:
    rows = await _all(sql, params)
    return rows[0] if rows else None


# ---------- tin ----------

async def add_items(items: list[dict]) -> int:
    """Lưu tin mới (bỏ qua tin đã có), dọn dữ liệu quá 7 ngày. Trả số tin mới."""
    now = time.time()
    old = now - KEEP_DAYS * 86400
    async with aiosqlite.connect(DB) as c:
        before = c.total_changes
        await c.executemany(
            "INSERT OR IGNORE INTO items (key, title, link, source, lang, at, summary, feed, seen_at, views, image) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [(it["key"], it["title"], it["link"], it["source"], it["lang"], it["at"], it.get("summary", ""), it["feed"], now,
              it.get("views") or 0, it.get("image") or "") for it in items])
        await c.executemany("UPDATE items SET image = ? WHERE key = ? AND IFNULL(image, '') = ''",  # tin cũ lưu trước khi có ảnh
                            [(it["image"], it["key"]) for it in items if it.get("image")])
        await c.executemany("UPDATE items SET views = ? WHERE key = ? AND ? > IFNULL(views, 0)",  # bài X: lượt xem tăng dần
                            [(it["views"], it["key"], it["views"]) for it in items if it.get("views")])
        added = c.total_changes - before
        for sql in ("DELETE FROM items WHERE at < ?", "DELETE FROM shown WHERE at < ?", "DELETE FROM claims WHERE at < ?",
                    "DELETE FROM brief_msgs WHERE brief_id IN (SELECT id FROM briefs WHERE at < ?)", "DELETE FROM briefs WHERE at < ?"):
            await c.execute(sql, (old,))
        await c.commit()
    return added


async def recent_items(hours: float = 24) -> list[dict]:
    return await _all("SELECT * FROM items WHERE at >= ? ORDER BY at DESC", (time.time() - hours * 3600,))


# ---------- nguồn ----------

async def sources(active: Optional[bool] = True) -> list[dict]:
    if active is None:
        return await _all("SELECT * FROM sources ORDER BY id")
    return await _all("SELECT * FROM sources WHERE active = ? ORDER BY id", (int(active),))


async def get_source(sid: int) -> Optional[dict]:
    return await _one("SELECT * FROM sources WHERE id = ?", (sid,))


async def add_source(src: dict, by: int) -> tuple[int, bool]:
    """Thêm nguồn (hoặc bật lại nếu từng bị tắt). Trả (id, đã có sẵn và đang bật)."""
    old = await _one("SELECT * FROM sources WHERE lower(url) = lower(?)", (src["url"],))  # @WatcherGuru = @watcherguru
    if old:
        if old["active"]:
            return old["id"], True
        await _exec("UPDATE sources SET active = 1, added_by = ?, at = ? WHERE id = ?", (by, time.time(), old["id"]))
        return old["id"], False
    sid = await _exec("INSERT INTO sources (name, url, lang, kind, added_by, at) VALUES (?,?,?,?,?,?)",
                      (src["name"], src["url"], src["lang"], src["kind"], by, time.time()))
    return sid, False


async def set_source_active(sid: int, active: bool) -> None:
    await _exec("UPDATE sources SET active = ? WHERE id = ?", (int(active), sid))


async def source_status(sid: int, ok: bool, n: int, error: str = "") -> int:
    """Ghi tình trạng sau mỗi lượt quét. Trả số lần lỗi liên tiếp."""
    await _exec("UPDATE sources SET ok = ?, n = ?, error = ?, checked_at = ?, fails = CASE WHEN ? THEN 0 ELSE fails + 1 END "
                "WHERE id = ?", (int(ok), n, error[:200], time.time(), int(ok), sid))
    r = await _one("SELECT fails FROM sources WHERE id = ?", (sid,))
    return r["fails"] if r else 0


# ---------- người dùng ----------

async def get_user(uid: int) -> Optional[dict]:
    return await _one("SELECT * FROM users WHERE id = ?", (uid,))


async def users(status: str = "active") -> list[dict]:
    return await _all("SELECT * FROM users WHERE status = ? ORDER BY at", (status,))


async def request_user(uid: int, name: str, username: str) -> str:
    """Người lạ /start: ghi là chờ duyệt. Trả trạng thái hiện tại (active / pending / new / removed)."""
    u = await get_user(uid)
    if u and u["status"] in ("active", "pending"):
        return u["status"]
    if u and u["status"] == "denied" and time.time() - (u["at"] or 0) < 86400:
        return "denied"  # bị từ chối: 1 ngày sau mới xin lại được (không làm phiền)
    await _exec("INSERT INTO users (id, name, username, status, by, at) VALUES (?,?,?,'pending',0,?) "
                "ON CONFLICT(id) DO UPDATE SET name=excluded.name, username=excluded.username, status='pending', at=excluded.at",
                (uid, name, username, time.time()))
    return "new"


async def set_user(uid: int, status: str, by: int) -> bool:
    """Đổi trạng thái (active / denied / removed). Trả False nếu không có người này."""
    return bool(await _exec("UPDATE users SET status = ?, by = ?, at = ? WHERE id = ?", (status, by, time.time(), uid)))


# ---------- bản tin ----------

async def save_brief(kind: str, title: str, cards: list[dict], chat_ids: list[int]) -> int:
    """Lưu bản tin + đánh dấu tin đã gửi (bản tin chung: chat 0 + từng người; bản riêng: người đó)."""
    now = time.time()
    bid = await _exec("INSERT INTO briefs (kind, title, at, data) VALUES (?,?,?,?)", (kind, title, now, json.dumps(cards, ensure_ascii=False)))
    marks = chat_ids + ([0] if kind == "daily" else [])
    async with aiosqlite.connect(DB) as c:
        await c.executemany("INSERT OR REPLACE INTO shown (key, chat_id, at) VALUES (?,?,?)",
                            [(k, cid, now) for card in cards for k in card["keys"] for cid in marks])
        await c.commit()
    return bid


async def add_brief_msg(bid: int, chat_id: int, message_id: int) -> None:
    await _exec("INSERT OR REPLACE INTO brief_msgs (brief_id, chat_id, message_id) VALUES (?,?,?)", (bid, chat_id, message_id))


async def brief_msgs(bid: int) -> list[dict]:
    return await _all("SELECT * FROM brief_msgs WHERE brief_id = ?", (bid,))


def _brief(r: dict) -> dict:
    r["cards"] = json.loads(r.pop("data"))
    return r


async def get_brief(bid: int) -> Optional[dict]:
    r = await _one("SELECT * FROM briefs WHERE id = ?", (bid,))
    return _brief(r) if r else None


async def briefs_with(keys: set[str], hours: float = 72) -> list[dict]:
    """Các bản tin gần đây có chứa tin này (để sửa lại khi có người nhận / trả)."""
    rows = await _all("SELECT * FROM briefs WHERE at >= ?", (time.time() - hours * 3600,))
    return [b for b in map(_brief, rows) if any(set(c["keys"]) & keys for c in b["cards"])]


async def shown_keys(chat_id: int, hours: float = 36) -> set[str]:
    rows = await _all("SELECT key FROM shown WHERE chat_id = ? AND at >= ?", (chat_id, time.time() - hours * 3600))
    return {r["key"] for r in rows}


# ---------- nhận tin ----------

async def claim(sid: str, keys: list[str], uid: int, name: str, bid: int = None, idx: int = None) -> Optional[dict]:
    """Nhận tin. Trả None nếu nhận được, hoặc dòng của người đã nhận trước."""
    async with aiosqlite.connect(DB) as c:
        c.row_factory = aiosqlite.Row
        try:
            await c.execute("INSERT INTO claims (sid, keys, user_id, name, at, brief_id, idx) VALUES (?,?,?,?,?,?,?)",
                            (sid, json.dumps(keys), uid, name, time.time(), bid, idx))
            await c.commit()
            return None
        except aiosqlite.IntegrityError:
            async with c.execute("SELECT * FROM claims WHERE sid = ?", (sid,)) as cur:
                return dict(await cur.fetchone())


async def unclaim(sid: str, uid: int) -> bool:
    return bool(await _exec("DELETE FROM claims WHERE sid = ? AND user_id = ?", (sid, uid)))


async def claims() -> dict[str, dict]:
    """key của từng tin đã nhận → {sid, user_id, name}."""
    out = {}
    for r in await _all("SELECT * FROM claims"):
        for k in json.loads(r["keys"]) + [r["sid"]]:
            out[k] = {"sid": r["sid"], "user_id": r["user_id"], "name": r["name"]}
    return out


# ---------- khác ----------

async def get_meta(k: str, default: Any = None) -> Any:
    r = await _one("SELECT value FROM meta WHERE key = ?", (k,))
    return json.loads(r["value"]) if r else default


async def set_meta(k: str, v: Any) -> None:
    await _exec("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (k, json.dumps(v)))


async def touch_user(uid: int, name: str, username: str) -> None:
    """Cập nhật tên hiển thị (người dùng đổi tên Telegram)."""
    await _exec("UPDATE users SET name = ?, username = ? WHERE id = ? AND (name IS NOT ? OR username IS NOT ?)",
                (name, username, uid, name, username))


async def set_user_pref(uid: int, **fields: Any) -> None:
    for k in fields:
        assert k in ("lang", "premium", "x_handle", "alerts", "voice", "voice_at", "voice_n", "voice_note", "voice_off",
                     "voice_samples", "voice_len", "voice_sig")
    await _exec(f"UPDATE users SET {', '.join(k + ' = ?' for k in fields)} WHERE id = ?", (*fields.values(), uid))


# ---------- hạn mức mỗi người mỗi ngày ----------

def _today() -> str:
    return time.strftime("%Y-%m-%d", time.localtime())


async def use(uid: int, kind: str, cap: int) -> bool:
    """Tính 1 lượt (viết / ảnh). False nếu đã đủ cap hôm nay (không tính lượt đó)."""
    day = _today()
    r = await _one("SELECT n FROM usage WHERE user_id = ? AND day = ? AND kind = ?", (uid, day, kind))
    if r and r["n"] >= cap:
        return False
    await _exec("INSERT INTO usage (user_id, day, kind, n) VALUES (?,?,?,1) "
                "ON CONFLICT(user_id, day, kind) DO UPDATE SET n = n + 1", (uid, day, kind))
    return True


async def used(uid: int, kind: str) -> int:
    r = await _one("SELECT n FROM usage WHERE user_id = ? AND day = ? AND kind = ?", (uid, _today(), kind))
    return r["n"] if r else 0


# ---------- bài nháp ----------

async def add_draft(uid: int, sid: str, bid: int, idx: int, lang: str, text: str, flags: list, engine: str) -> int:
    return await _exec("INSERT INTO drafts (user_id, sid, brief_id, idx, lang, text, flags, engine, at) VALUES (?,?,?,?,?,?,?,?,?)",
                       (uid, sid, bid, idx, lang, text, json.dumps(flags, ensure_ascii=False), engine, time.time()))


async def get_draft(did: int) -> Optional[dict]:
    r = await _one("SELECT * FROM drafts WHERE id = ?", (did,))
    if r:
        r["flags"] = json.loads(r["flags"] or "[]")
    return r


async def set_draft(did: int, **fields: Any) -> None:
    for k in fields:
        assert k in ("status", "image", "posted_at", "text", "flags")
    await _exec(f"UPDATE drafts SET {', '.join(k + ' = ?' for k in fields)} WHERE id = ?", (*fields.values(), did))


async def my_claims(uid: int) -> list[dict]:
    return await _all("SELECT * FROM claims WHERE user_id = ? ORDER BY at DESC", (uid,))


async def my_drafts(uid: int, hours: float = 72) -> list[dict]:
    return await _all("SELECT * FROM drafts WHERE user_id = ? AND at >= ? ORDER BY at DESC", (uid, time.time() - hours * 3600))


# ---------- góp ý ----------

async def add_feedback(uid: int, name: str, text: str, status: str = "new") -> int:
    return await _exec("INSERT INTO feedback (user_id, name, text, status, at) VALUES (?,?,?,?,?)", (uid, name, text, status, time.time()))


async def get_feedback(fid: int) -> Optional[dict]:
    return await _one("SELECT * FROM feedback WHERE id = ?", (fid,))


async def set_feedback(fid: int, status: str, by: int) -> None:
    await _exec("UPDATE feedback SET status = ?, by = ?, done_at = CASE WHEN ? = 'done' THEN ? ELSE done_at END WHERE id = ?",
                (status, by, status, time.time(), fid))


async def feedback_list(status: str) -> list[dict]:
    return await _all("SELECT * FROM feedback WHERE status = ? ORDER BY at", (status,))



# ---------- bài đã đăng trên X (bot tự theo dõi trang X của mỗi người) ----------

async def upsert_post(uid: int, t: dict) -> dict:
    """Lưu / cập nhật bài X của người dùng (lượt xem chỉ tăng). Trả dòng hiện tại."""
    await _exec("INSERT INTO posts (tweet_id, user_id, url, text, at, views, likes, reposts, replies, checked_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(tweet_id) DO UPDATE SET views = MAX(views, excluded.views), "
                "likes = MAX(likes, excluded.likes), reposts = MAX(reposts, excluded.reposts), "
                "replies = MAX(replies, excluded.replies), checked_at = excluded.checked_at",
                (t["id"], uid, t["url"], t["text"], t["at"], t["views"], t["likes"], t["reposts"], t["replies"], time.time()))
    return await _one("SELECT * FROM posts WHERE tweet_id = ?", (t["id"],))


async def link_post(tweet_id: str, draft_id: int, sid: str) -> None:
    await _exec("UPDATE posts SET draft_id = ?, sid = ? WHERE tweet_id = ?", (draft_id, sid, tweet_id))


async def posts(uid: Optional[int] = None, days: float = 30) -> list[dict]:
    since = time.time() - days * 86400
    if uid is None:
        return await _all("SELECT * FROM posts WHERE at >= ? ORDER BY at DESC", (since,))
    return await _all("SELECT * FROM posts WHERE user_id = ? AND at >= ? ORDER BY at DESC", (uid, since))


async def recent_briefs(days: float = 7) -> list[dict]:
    rows = await _all("SELECT * FROM briefs WHERE at >= ?", (time.time() - days * 86400,))
    return [_brief(r) for r in rows]


async def all_claims() -> list[dict]:
    return await _all("SELECT * FROM claims")


async def unuse(uid: int, kind: str) -> None:
    """Trả lại 1 lượt (việc hỏng không phải do người dùng)."""
    await _exec("UPDATE usage SET n = n - 1 WHERE user_id = ? AND day = ? AND kind = ? AND n > 0", (uid, _today(), kind))


# ---------- việc đang chạy dở (viết bài): khởi động lại thì làm tiếp ----------

async def job_start(job: dict) -> str:
    jid = f"{job['uid']}-{time.time_ns()}"
    jobs = await get_meta("jobs", {}) or {}
    jobs[jid] = dict(job, at=time.time())
    await set_meta("jobs", jobs)
    return jid


async def job_update(jid: str, **fields: Any) -> None:
    jobs = await get_meta("jobs", {}) or {}
    if jid in jobs:
        jobs[jid].update(fields)
        await set_meta("jobs", jobs)


async def job_done(jid: str) -> None:
    jobs = await get_meta("jobs", {}) or {}
    if jobs.pop(jid, None) is not None:
        await set_meta("jobs", jobs)


async def jobs_pending() -> dict:
    return await get_meta("jobs", {}) or {}
