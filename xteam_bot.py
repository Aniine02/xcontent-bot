"""
X Content (xteam): bot tìm tin nóng crypto / Web3 và viết nháp bài X, dùng chung cho một nhóm người. Token riêng (XTEAM_BOT_TOKEN).

Cách ly:
- KHÔNG import bot.py, termii.py, guest.py. Chỉ dùng data/xteam.db (+ ảnh ở data/xteam_images/).
- Chỉ đọc nguồn công khai. Đọc X (chặng 3) bằng tài khoản clone riêng, không phải tài khoản của Anii.
- Không bao giờ đăng gì lên X: mọi người tự đăng.

Ai dùng được: chỉ người trong danh sách (nhắn riêng với bot, không dùng trong nhóm Telegram).
- Người mới /start → mọi người đang dùng nhận thẻ Cho phép / Từ chối. Ai đã được duyệt cũng thêm / gỡ người và nguồn được.
- Chủ bot (XTEAM_ADMIN_IDS, mặc định ALLOWED_TELEGRAM_USER_IDS) luôn được dùng, không ai gỡ được, và nhận góp ý.

Luồng: 08:00 mọi người nhận cùng Top 5 → bấm số xem tin → Nhận → Viết bài (AI viết + AI khác soát + ảnh minh hoạ)
→ Viết lại / Ngắn hơn / Đổi ngôn ngữ / Ảnh khác → tự đăng lên X → bấm Đã đăng.
Mỗi tin một người nhận; ai nhận thì mọi bản tin có tin đó tự sửa thành "✓ <tên> nhận" (sửa tin nhắn, không báo).
"""

import asyncio
import html
import logging
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from telegram import BotCommand, ChatMember, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb, InputMediaPhoto, Update
from telegram.constants import ChatType, ParseMode
from telegram.error import BadRequest, Forbidden
from telegram.ext import (ApplicationBuilder, CallbackQueryHandler, ChatMemberHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

from core import net
from core.config import ALLOWED_USER_IDS
from xteam import ai, images, learn, photos, rank, scout, selffix, sources, store, track, voice, xbrowser

logging.basicConfig(format="%(asctime)s [%(levelname)s] %(name)s: %(message)s", level=logging.INFO, datefmt="%d/%m %H:%M:%S")
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("xteam")

VN = timezone(timedelta(hours=7))
TOKEN = os.getenv("XTEAM_BOT_TOKEN", "").strip()
OWNERS = {int(x) for x in os.getenv("XTEAM_ADMIN_IDS", "").split(",") if x.strip().isdigit()} or set(ALLOWED_USER_IDS)
BRIEF_AT = os.getenv("XTEAM_BRIEF_AT", "08:00").strip()
SCAN_EVERY = 30 * 60      # báo / Telegram: 30 phút (nhẹ), để bắt kịp tin cực gấp
X_EVERY = 4 * 3600        # X: 4 giờ (01/12: đọc 2 giờ/lần + ~12 nguồn X thì X bắt xác minh robot)
STALE = 3 * 3600          # /news: tin cũ hơn thế thì quét lại trước
SCAN_GAP = 10 * 60        # /scan: cách nhau tối thiểu
WRITE_CAP = 15            # mỗi người mỗi ngày: lượt viết / viết lại
IMAGE_CAP = 6             # mỗi người mỗi ngày: ảnh
CHAT_CAP = 40             # mỗi người mỗi ngày: tin chat với AI
CHAT_MAX = 2000           # độ dài tối đa một tin chat
CHAT_KEEP = 10            # nhớ chừng này lượt gần nhất (mất khi bot khởi động lại)
# Tin cực nóng (luôn bật cho mọi người): chỉ chuyện BẤT NGỜ, LAN RẤT NHANH. Tin thường không nhắn.
URGENT_AGE = 2 * 3600     # chuyện mới xuất hiện chưa tới 2 giờ…
URGENT_OUTLETS = 6        # … mà đã có từ chừng này nguồn đưa
URGENT_VIEWS = 200_000    # … hoặc bài X vượt chừng này lượt xem VÀ gấp URGENT_VIEWS_X lần mức thường của tài khoản đó
URGENT_VIEWS_X = 5
URGENT_HACK = 3           # … hoặc vụ hack đã có từ chừng này nguồn
URGENT_SAFETY = 5         # chặn an toàn: tối đa 5 tin/ngày (ngày thị trường loạn)
QUIET = (23, 7)           # đêm: vẫn gửi nhưng im lặng (không chuông)
GROUPS = (ChatType.GROUP, ChatType.SUPERGROUP, ChatType.CHANNEL)
LANGS = {"en": "English", "vi": "Tiếng Việt"}

HELP = ("X Content: tìm tin nóng crypto / Web3 và viết nháp bài X.\n\n"
        f"Mỗi sáng {BRIEF_AT} mọi người nhận cùng Top 5 tin. Bấm số để xem → Nhận → Viết bài. "
        "Mỗi tin chỉ một người nhận, người khác thấy ✓ nên không đăng trùng.\n\n"
        "/news: 5 tin nóng chưa xem\n/mine: tin đã nhận, bài nháp\n/settings: ngôn ngữ, Premium, nguồn, người dùng\n"
        "/add <link>: thêm nguồn (trang KOL trên X, kênh Telegram, RSS)\n/feedback: góp ý cải thiện bot\n/scan: quét lại ngay\n\n"
        "Nhắn gì cũng được để hỏi AI. Trả lời (reply) vào bài nháp để bảo bot sửa, vào tin để hỏi về tin đó.\n"
        "Muốn bot viết khác đi thì cứ nhắn (vd \"bài tin tức đừng gọi bros\"): bot tự chỉnh cho riêng bạn. "
        "Cần thêm chức năng: /fix <mô tả>, AI sửa code, bạn bấm Áp dụng.\n\n"
        "Tin cực nóng (chuyện bất ngờ lan rất nhanh) bot gửi ngay, tin thường thì chờ bản tin sáng.")


def esc(t) -> str:
    return html.escape(str(t or ""), quote=False)


def short(t: str, n: int = 110) -> str:
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def who(u: dict) -> str:
    return (u.get("name") or "").strip() or (f"@{u['username']}" if u.get("username") else str(u["id"]))


async def me(update: Update) -> Optional[dict]:
    """Người đang nhắn, nếu đã được duyệt (chỉ chat riêng)."""
    chat, user = update.effective_chat, update.effective_user
    if not chat or not user or chat.type != ChatType.PRIVATE:
        return None
    u = await store.get_user(user.id)
    if not u or u["status"] != "active":
        return None
    if u["name"] != user.first_name or u["username"] != user.username:
        await store.touch_user(user.id, user.first_name, user.username)
        u.update(name=user.first_name, username=user.username)
    return u


async def edit(bot, chat_id: int, message_id: int, text: str, kb: Optional[Kb]) -> None:
    try:
        await bot.edit_message_text(text, chat_id=chat_id, message_id=message_id, parse_mode=ParseMode.HTML,
                                    reply_markup=kb, disable_web_page_preview=True)
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            logger.info("Không sửa được tin %s/%s: %s", chat_id, message_id, e)
    except Forbidden:
        pass


def spawn(context: ContextTypes.DEFAULT_TYPE, coro) -> None:
    """Việc lâu (viết bài, vẽ ảnh) chạy nền để bot vẫn trả lời người khác."""
    context.application.create_task(coro)


# ---------- cài đặt ban đầu ----------

def needs_setup(u: dict) -> bool:
    return not u.get("lang") or u.get("premium") is None


async def ask_setup(bot, u: dict) -> None:
    if not u.get("lang"):
        await bot.send_message(u["id"], "Bạn đăng bài X bằng tiếng gì là chính? (đổi lại được trong /settings)",
                               reply_markup=Kb([[Btn("English", callback_data="sl:en"), Btn("Tiếng Việt", callback_data="sl:vi")]]))
    elif u.get("premium") is None:
        await bot.send_message(u["id"], "Tài khoản X của bạn có X Premium không?\n"
                               "Không Premium: bài tối đa 280 ký tự. Có Premium: viết dài, sâu hơn.",
                               reply_markup=Kb([[Btn("Có Premium", callback_data="sp:1"), Btn("Không", callback_data="sp:0")]]))


def voice_state(u: dict) -> str:
    if u.get("voice_off"):
        return "trung tính (đã tắt giọng riêng)"
    if u.get("voice"):
        when = datetime.fromtimestamp(u["voice_at"], VN).strftime("%d/%m") if u.get("voice_at") else "?"
        return f"theo trang X của bạn (học từ {u.get('voice_n') or 0} bài, {when})"
    if u.get("x_handle") and u.get("voice_at"):
        return f"trung tính (trang X mới có {u.get('voice_n') or 0} bài, cần ≥{voice.MIN_POSTS} để học)"
    return "trung tính (đặt trang X để bot học giọng của bạn)"


def settings_view(u: dict) -> tuple[str, Kb]:
    x = f"@{u['x_handle']}" if u.get("x_handle") else "chưa đặt"
    text = ("<b>Cài đặt</b>\n\n"
            f"Ngôn ngữ viết bài: {LANGS.get(u.get('lang'), 'chưa chọn')}\n"
            f"X Premium: {'có' if u.get('premium') else 'không'}\n"
            f"Trang X của bạn: {esc(x)} (bot học giọng văn + tự nhận bài đã đăng)\n"
            f"Giọng văn: {esc(voice_state(u))}" + (" + lời dặn riêng" if u.get("voice_note") else "") + "\n"
            "Tin cực nóng: luôn bật, chỉ gửi chuyện bất ngờ lan rất nhanh (đêm gửi im lặng)")
    kb = Kb([[Btn("Đổi ngôn ngữ", callback_data="sl:" + ("vi" if u.get("lang") == "en" else "en")),
              Btn("Premium: " + ("bỏ" if u.get("premium") else "có"), callback_data=f"sp:{0 if u.get('premium') else 1}")],
             [Btn("Đặt trang X", callback_data="sx")],
             [Btn("Xem giọng văn", callback_data="vv"), Btn("Sửa giọng văn", callback_data="ve")],
             [Btn("Giọng: " + ("theo X của tôi" if u.get("voice_off") else "trung tính"), callback_data=f"vo:{0 if u.get('voice_off') else 1}")],
             [Btn("Nguồn tin", callback_data="sv"), Btn("Người dùng", callback_data="uv")],
             [Btn("Góp ý cho bot", callback_data="fbn")]])
    return text, kb


# ---------- bản tin ----------

def holder(card: dict, cl: dict) -> Optional[dict]:
    return cl.get(card["sid"]) or next((cl[k] for k in card["keys"] if k in cl), None)


def brief_text(b: dict, cl: dict, viewer: int, now: float) -> str:
    lines = [f"<b>{esc(b['title'])}</b>", ""]
    for i, c in enumerate(b["cards"], 1):
        h = holder(c, cl)
        lines.append(f"{i}. <a href=\"{esc(c['links'][0][1])}\">{esc(short(c['title']))}</a>")
        if h:
            lines.append("    ✓ <b>" + ("Bạn nhận" if h["user_id"] == viewer else f"{esc(h['name'])} nhận") + "</b>")
        else:
            lines.append(f"    <i>{esc(rank.why(c, now))}</i>")
    return "\n".join(lines)


def brief_kb(b: dict, cl: dict) -> Kb:
    nums = [Btn(f"{i} ✓" if holder(c, cl) else str(i), callback_data=f"xd:{b['id']}:{i - 1}") for i, c in enumerate(b["cards"], 1)]
    return Kb([nums, [Btn("Thêm 5 tin", callback_data="xm")]])


def detail(b: dict, i: int, cl: dict, viewer: int, now: float) -> tuple[str, Optional[Kb]]:
    c = b["cards"][i]
    h = holder(c, cl)
    lines = [f"<b>{esc(c['title'])}</b>"]
    if c.get("vi_title"):
        lines.append(f"🇻🇳 {esc(c['vi_title'])}")
    lines += ["", f"<i>{esc(rank.why(c, now))}</i>"]
    if c.get("summary"):
        lines += ["", esc(c["summary"])]
    lines += ["", "Nguồn:"] + [f"• <a href=\"{esc(link)}\">{esc(src)}</a>" for src, link in c["links"]]
    if h and h["user_id"] == viewer:
        lines += ["", "✓ <b>Bạn đã nhận tin này</b>"]
        kb = Kb([[Btn("✍️ Viết bài", callback_data=f"xw:{b['id']}:{i}"), Btn("Trả lại", callback_data=f"xr:{b['id']}:{i}")]])
    elif h:
        lines += ["", f"✓ <b>{esc(h['name'])} đã nhận tin này</b>"]
        kb = None
    else:
        kb = Kb([[Btn("Nhận tin này", callback_data=f"xc:{b['id']}:{i}")]])
    return "\n".join(lines), kb


async def send_brief(bot, kind: str, title: str, cards: list[dict], uids: list[int], silent: bool = False) -> int:
    bid = await store.save_brief(kind, title, cards, uids)
    b = await store.get_brief(bid)
    cl, now = await store.claims(), time.time()
    sent = 0
    for uid in uids:
        try:
            m = await bot.send_message(uid, brief_text(b, cl, uid, now), parse_mode=ParseMode.HTML, reply_markup=brief_kb(b, cl),
                                       disable_web_page_preview=True, disable_notification=silent)
            await store.add_brief_msg(bid, uid, m.message_id)
            sent += 1
        except Exception as e:
            logger.warning("Không gửi được bản tin cho %s: %s", uid, e)
    return sent


async def sync(bot, keys: set[str]) -> None:
    """Có người nhận / trả tin: sửa lại mọi bản tin đang có tin đó, ở mọi người (không thông báo)."""
    cl, now = await store.claims(), time.time()
    for b in await store.briefs_with(keys):
        for m in await store.brief_msgs(b["id"]):
            await edit(bot, m["chat_id"], m["message_id"], brief_text(b, cl, m["chat_id"], now), brief_kb(b, cl))


async def personal(bot, uid: int, title: str) -> None:
    cards = await scout.top(uid)
    if not cards:
        await bot.send_message(uid, "Chưa có tin mới mà bạn chưa xem. Gõ /scan để quét lại.")
        return
    await send_brief(bot, "personal", title, cards, [uid])


async def fresh_enough() -> None:
    if time.time() - (await store.get_meta("scan_at", 0) or 0) > STALE:
        await scout.scan()


# ---------- viết bài ----------

def draft_text(d: dict, card: dict, premium: bool) -> str:
    n, cap = ai.x_len(d["text"]), ai.limit(premium)
    lines = [f"<b>Bài nháp</b> · {LANGS.get(d['lang'], d['lang'])} · {n}/{cap} ký tự X", "",
             f"<pre>{esc(d['text'])}</pre>"]
    flags = d["flags"] if isinstance(d["flags"], list) else []
    if flags:
        lines += [""] + [f"⚠️ {esc(f)}" for f in flags]
    src, link = card["links"][0]
    lines += ["", f"Nguồn: <a href=\"{esc(link)}\">{esc(src)}</a>"]
    if d["status"] == "posted":
        lines += ["", "✓ <b>Đã đăng</b>"]
    else:
        lines += ["", "<i>Chạm vào khung để chép. Tự đăng lên X, xong bấm Đã đăng.</i>"]
    return "\n".join(lines)


def draft_kb(d: dict) -> Optional[Kb]:
    if d["status"] == "posted":
        return None
    other = "en" if d["lang"] == "vi" else "vi"
    return Kb([[Btn("Viết lại", callback_data=f"dw:{d['id']}:again"), Btn("Ngắn hơn", callback_data=f"dw:{d['id']}:shorter"),
                Btn("→ " + ("EN" if other == "en" else "VI"), callback_data=f"dw:{d['id']}:translate")],
               [Btn("🖼 Ảnh gốc", callback_data=f"di:{d['id']}"), Btn("🎨 Ảnh AI", callback_data=f"da:{d['id']}"),
                Btn("✓ Đã đăng", callback_data=f"dp:{d['id']}")]])


async def card_of(bid: int, idx: int) -> Optional[dict]:
    b = await store.get_brief(bid)
    return b["cards"][idx] if b and 0 <= idx < len(b["cards"]) else None


async def do_write(bot, u: dict, bid: int, idx: int, mode: str = "new", prev: Optional[dict] = None, image: bool = True,
                   instr: str = "", jid: str = "", msg_id: int = 0) -> None:
    """Viết bài. Việc được ghi vào database trong lúc chạy: bot khởi động lại giữa chừng thì resume_jobs() viết tiếp."""
    card = await card_of(bid, idx)
    if not card:
        await bot.send_message(u["id"], "Tin này cũ quá rồi, không viết được nữa.")
        await store.unuse(u["id"], "write")
        if jid:
            await store.job_done(jid)
        return
    lang = u["lang"] or "en"
    if mode == "translate" and prev:
        lang = "en" if prev["lang"] == "vi" else "vi"
    elif prev:
        lang = prev["lang"]
    if not msg_id:
        msg_id = (await bot.send_message(u["id"], "✍️ Đang viết và soát lại bài (khoảng 1–2 phút)…")).message_id
    if not jid:
        jid = await store.job_start({"uid": u["id"], "bid": bid, "idx": idx, "mode": mode, "prev": prev["id"] if prev else None,
                                     "image": image, "instr": instr, "msg_id": msg_id})
    try:
        u = await store.get_user(u["id"]) or u  # giọng văn mới nhất
        ex, typical = voice.samples(u, lang)
        r = await ai.write(card, lang, bool(u["premium"]), mode, prev["text"] if prev else "", instr=instr, voice=voice.for_writer(u),
                           samples=ex, typical=typical, who=("@" + u["x_handle"]) if u.get("x_handle") else "")
    except ai.Down as e:
        logger.warning("Viết bài lỗi: %s", e)
        await store.unuse(u["id"], "write")  # hỏng không phải do người dùng: trả lại lượt
        await store.job_done(jid)
        await edit(bot, u["id"], msg_id, "Các bên AI đang bận hoặc hết lượt, thử lại sau ít phút nhé (không tính lượt).", None)
        return
    did = await store.add_draft(u["id"], card["sid"], bid, idx, lang, r["text"], r["flags"], r["engine"])
    await store.job_done(jid)
    d = await store.get_draft(did)
    await edit(bot, u["id"], msg_id, draft_text(d, card, bool(u["premium"])), draft_kb(d))
    if image:
        await do_photos(bot, u, d, card)


JOB_MAX_AGE = 3 * 3600


async def resume_jobs(bot) -> int:
    """Sau khi khởi động lại: viết tiếp các bài đang dở (cũ quá 3 giờ thì bỏ, trả lượt, báo người đó)."""
    n = 0
    for jid, j in (await store.jobs_pending()).items():
        u = await store.get_user(j["uid"])
        if not u or u["status"] != "active":
            await store.job_done(jid)
            continue
        if time.time() - j.get("at", 0) > JOB_MAX_AGE:
            await store.job_done(jid)
            await store.unuse(u["id"], "write")
            await edit(bot, u["id"], j["msg_id"], "Bài này bị gián đoạn lâu quá nên bot bỏ (không tính lượt). Bấm Viết bài lại nhé.", None)
            continue
        prev = await store.get_draft(j["prev"]) if j.get("prev") else None
        await edit(bot, u["id"], j["msg_id"], "✍️ Bot vừa khởi động lại, đang viết tiếp bài của bạn…", None)
        asyncio.create_task(do_write(bot, u, j["bid"], j["idx"], j["mode"], prev, j.get("image", True), j.get("instr", ""),
                                     jid=jid, msg_id=j["msg_id"]))
        n += 1
    return n


async def do_photos(bot, u: dict, d: dict, card: dict) -> None:
    """Ảnh gốc của tin (báo, bài X, Telegram): gửi album tối đa 4 ảnh để chọn 1. Không tính hạn mức ảnh AI."""
    try:
        got = await photos.candidates(card, f"d{d['id']}_{int(time.time())}")
    except Exception as e:
        logger.warning("Lấy ảnh gốc lỗi: %s", e)
        got = []
    if not got:
        await bot.send_message(u["id"], "Không tìm được ảnh gốc phù hợp cho tin này. Cần ảnh thì bấm 🎨 Ảnh AI ở bài nháp.")
        return
    await store.set_draft(d["id"], image=str(got[0][1]))
    caption = "Ảnh gốc (chọn 1, tải về đăng kèm): " + " · ".join(f"{i} {src}" for i, (src, _) in enumerate(got, 1))
    files = [open(p, "rb") for _, p in got]
    try:
        if len(files) == 1:
            await bot.send_photo(u["id"], files[0], caption=caption)
        else:
            await bot.send_media_group(u["id"], [InputMediaPhoto(f, caption=caption if i == 0 else None) for i, f in enumerate(files)])
    finally:
        for f in files:
            f.close()


async def do_image(bot, u: dict, d: dict, card: dict) -> None:
    if not await store.use(u["id"], "image", IMAGE_CAP):
        await bot.send_message(u["id"], f"Hôm nay bạn đã dùng đủ {IMAGE_CAP} ảnh.")
        return
    note = await bot.send_message(u["id"], "🎨 Đang vẽ ảnh minh hoạ (khoảng 1 phút)…")
    try:
        path = await images.make(card["title"] + (" — " + card["summary"][:200] if card.get("summary") else ""), f"d{d['id']}_{int(time.time())}")
    except Exception as e:
        logger.warning("Vẽ ảnh lỗi: %s", e)
        path = None
    if not path:
        await edit(bot, u["id"], note.message_id, "Chưa vẽ được ảnh lúc này. Bấm 🎨 Ảnh AI để thử lại.", None)
        return
    await store.set_draft(d["id"], image=str(path))
    try:
        await bot.delete_message(u["id"], note.message_id)
    except Exception:
        pass
    with open(path, "rb") as f:
        await bot.send_photo(u["id"], f, caption="Ảnh AI minh hoạ: tải về đăng kèm bài nếu hợp.")


async def mine_view(u: dict) -> tuple[str, Optional[Kb]]:
    claims = await store.my_claims(u["id"])
    drafts = await store.my_drafts(u["id"])
    by_sid: dict[str, list] = {}
    for d in drafts:
        by_sid.setdefault(d["sid"], []).append(d)
    views = {p["draft_id"]: p for p in await store.posts(u["id"], days=7) if p.get("draft_id")}
    lines, rows = [f"<b>Tin của bạn ({len(claims)})</b>", ""], []
    for n, c in enumerate(claims[:10], 1):
        card = await card_of(c["brief_id"], c["idx"]) if c.get("brief_id") is not None else None
        ds = by_sid.get(c["sid"], [])
        seen = [views[d["id"]] for d in ds if d["id"] in views]
        if seen:
            p = seen[0]
            state = f"✓ đã đăng · {p['views']:,} xem · {p['likes']} thích".replace(",", ".")
        else:
            state = "✓ đã đăng" if any(d["status"] == "posted" for d in ds) else (f"{len(ds)} bản nháp" if ds else "chưa viết")
        lines.append(f"{n}. {esc(short(card['title'], 80)) if card else 'Tin cũ'} · <i>{state}</i>")
        if card:
            rows.append(Btn(str(n), callback_data=f"xd:{c['brief_id']}:{c['idx']}"))
    if not claims:
        lines.append("Chưa nhận tin nào. Gõ /news để xem tin.")
    left = WRITE_CAP - await store.used(u["id"], "write")
    chat_left = CHAT_CAP - await store.used(u["id"], "chat")
    lines += ["", f"Hôm nay còn {max(left, 0)}/{WRITE_CAP} lượt viết · {max(chat_left, 0)}/{CHAT_CAP} tin chat AI."]
    return "\n".join(lines), Kb([rows[i:i + 5] for i in range(0, len(rows), 5)]) if rows else None


# ---------- người dùng ----------

def person(u: dict) -> str:
    return f"<b>{esc(who(u))}</b>" + (f" (@{esc(u['username'])})" if u.get("username") else "")


def req_text(u: dict) -> str:
    return person(u) + " xin dùng bot."


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_chat.type != ChatType.PRIVATE:
        return
    u = await me(update)
    if u:
        await update.message.reply_text(HELP)
        if needs_setup(u):
            await ask_setup(context.bot, u)
        return
    user = update.effective_user
    pre = await store.get_meta("preapproved", []) or []  # tên @ Anii duyệt sẵn (dùng 1 lần)
    if user.username and user.username.lower() in pre:
        await store.set_meta("preapproved", [x for x in pre if x != user.username.lower()])
        await store.request_user(user.id, user.first_name, user.username)
        await store.set_user(user.id, "active", 0)
        u = await store.get_user(user.id)
        await update.message.reply_text(HELP)
        await ask_setup(context.bot, u)
        for oid in OWNERS:
            try:
                await context.bot.send_message(oid, f"{who(u)} (@{user.username}) đã vào bot (duyệt sẵn).")
            except Exception:
                pass
        return
    state = await store.request_user(user.id, user.first_name, user.username)
    if state == "pending":
        await update.message.reply_text("Yêu cầu của bạn đang chờ duyệt.")
        return
    if state == "denied":
        return
    await update.message.reply_text("Đã gửi yêu cầu dùng bot. Chờ người trong nhóm duyệt nhé.")
    u = await store.get_user(user.id)
    kb = Kb([[Btn("Cho phép", callback_data=f"ua:{user.id}"), Btn("Từ chối", callback_data=f"ud:{user.id}")]])
    cards = []
    for a in await store.users("active"):
        try:
            m = await context.bot.send_message(a["id"], req_text(u), parse_mode=ParseMode.HTML, reply_markup=kb)
            cards.append([a["id"], m.message_id])
        except Exception as e:
            logger.info("Không báo được %s: %s", a["id"], e)
    await store.set_meta(f"req:{user.id}", cards)


async def decide(context: ContextTypes.DEFAULT_TYPE, actor: dict, uid: int, allow: bool) -> str:
    u = await store.get_user(uid)
    if not u or u["status"] != "pending":
        return "Yêu cầu này đã được xử lý."
    await store.set_user(uid, "active" if allow else "denied", actor["id"])
    note = f"{'✓' if allow else '✗'} {person(u)}: {esc(who(actor))} đã {'cho phép' if allow else 'từ chối'}."
    for chat_id, msg_id in await store.get_meta(f"req:{uid}", []):
        await edit(context.bot, chat_id, msg_id, note, None)
    if allow:
        try:
            await context.bot.send_message(uid, "Bạn đã được duyệt.\n\n" + HELP)
            await ask_setup(context.bot, await store.get_user(uid))
        except Exception:
            pass
    return "Xong."


def users_view(active: list[dict], pending: list[dict], viewer: int) -> tuple[str, Optional[Kb]]:
    lines = [f"<b>Người dùng ({len(active)})</b>", ""]
    rows = []
    for u in active:
        tag = " · chủ bot" if u["id"] in OWNERS else (" · bạn" if u["id"] == viewer else "")
        lines.append(f"· {esc(who(u))}{tag}")
        if u["id"] not in OWNERS:
            rows.append([Btn(f"Gỡ {who(u)}", callback_data=f"ur:{u['id']}")])
    if pending:
        lines += ["", "<b>Chờ duyệt</b>"] + [f"· {esc(who(u))}" for u in pending]
        rows += [[Btn(f"Cho phép {who(u)}", callback_data=f"ua:{u['id']}"), Btn("Từ chối", callback_data=f"ud:{u['id']}")]
                 for u in pending]
    lines += ["", "Người mới: nhắn /start cho bot, ở đây sẽ hiện nút duyệt."]
    return "\n".join(lines), Kb(rows) if rows else None


async def users_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = await me(update)
    if not u:
        return
    text, kb = users_view(await store.users("active"), await store.users("pending"), u["id"])
    await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)


# ---------- nguồn ----------

def kind_name(s: dict) -> str:
    return "Telegram" if s["kind"] == "tg" else "RSS"


async def sources_view(mode: str = "") -> tuple[str, Kb]:
    on, off = await store.sources(True), await store.sources(False)
    names = {u["id"]: who(u) for u in await store.users("active") + await store.users("removed")}
    bad = [s for s in on if s["ok"] == 0]
    lines = [f"<b>Nguồn đang đọc ({len(on)})</b>" + (f" · {len(bad)} lỗi" if bad else ""), ""]
    for s in on:
        state = "chưa quét" if s["ok"] is None else (f"{s['n']} tin" if s["ok"] else "<i>lỗi</i>")
        by = f" · {esc(names.get(s['added_by'], ''))} thêm" if s["added_by"] else ""
        lines.append(f"· {esc(s['name'])} ({kind_name(s)}): {state}{by}")
    cg = await store.get_meta("cg_ok")
    lines.append(f"· CoinGecko coin nóng: {'ok' if cg else ('lỗi' if cg is False else 'chưa quét')}")
    last = await store.get_meta("scan_at", 0)
    if last:
        lines += ["", f"Quét lần cuối {datetime.fromtimestamp(last, VN):%H:%M %d/%m}"]
    if mode == "off":
        lines += ["", "Bấm nguồn muốn tắt:"]
        rows = [[Btn(f"Tắt {s['name']}", callback_data=f"so:{s['id']}")] for s in on]
        rows.append([Btn("Xong", callback_data="sv")])
    elif mode == "on":
        lines += ["", "Bấm nguồn muốn bật lại:" if off else "Không có nguồn nào đang tắt."]
        rows = [[Btn(f"Bật {s['name']}", callback_data=f"sa:{s['id']}")] for s in off]
        rows.append([Btn("Xong", callback_data="sv")])
    else:
        rows = [[Btn("Thêm nguồn", callback_data="sn"), Btn("Tắt bớt", callback_data="sf")]]
        if off:
            rows.append([Btn(f"Bật lại ({len(off)})", callback_data="sb")])
    return "\n".join(lines), Kb(rows)


async def sources_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await me(update):
        return
    text, kb = await sources_view()
    await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True)


ADD_HINT = "Dán link trang KOL trên X (vd x.com/WuBlockchain), kênh Telegram công khai (vd t.me/coin68) hoặc link RSS."


async def add_source(update: Update, context: ContextTypes.DEFAULT_TYPE, u: dict, link: str) -> None:
    msg = await update.message.reply_text("Đang thử đọc…")
    src, why = await sources.probe(link)
    if not src:
        await msg.edit_text(why)
        return
    sid, existed = await store.add_source(src, u["id"])
    if existed:
        await msg.edit_text(f"{src['name']} đã có trong danh sách rồi.")
        return
    await msg.edit_text(f"Đã thêm {src['name']} ({kind_name(src)}, {'tiếng Việt' if src['lang'] == 'vi' else 'tiếng Anh'}). "
                        "Lượt quét sau sẽ đọc nguồn này.")


async def addsource_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = await me(update)
    if not u:
        return
    if context.args:
        await add_source(update, context, u, context.args[0])
    else:
        context.user_data["await"] = "source"
        await update.message.reply_text(ADD_HINT)


# ---------- góp ý ----------

FB_STATUS = {"todo": "sẽ làm", "later": "để sau", "no": "chưa làm"}


async def save_feedback(bot, u: dict, text: str) -> str:
    if u["id"] in OWNERS:
        await store.add_feedback(u["id"], who(u), text, "todo")
        return "Đã ghi vào danh sách việc cần làm của bot."
    fid = await store.add_feedback(u["id"], who(u), text)
    kb = Kb([[Btn("Làm", callback_data=f"fb:todo:{fid}"), Btn("Để sau", callback_data=f"fb:later:{fid}"),
              Btn("Không", callback_data=f"fb:no:{fid}")]])
    for oid in OWNERS:
        try:
            await bot.send_message(oid, f"💬 <b>Góp ý từ {esc(who(u))}</b>\n\n{esc(text)}", parse_mode=ParseMode.HTML, reply_markup=kb)
        except Exception as e:
            logger.info("Không gửi được góp ý cho %s: %s", oid, e)
    return "Đã gửi góp ý. Có kết quả bot sẽ báo bạn."


async def feedback_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = await me(update)
    if not u:
        return
    if context.args:
        await update.message.reply_text(await save_feedback(context.bot, u, " ".join(context.args)))
        return
    context.user_data["await"] = "feedback"
    await update.message.reply_text("Bạn muốn bot sửa gì hoặc thêm chức năng gì? Nhắn 1 tin, càng cụ thể càng tốt.")


# ---------- tin nhắn chữ ----------

X_HANDLE = re.compile(r"^(?:https?://)?(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/?(?:\?.*)?$|^@?([A-Za-z0-9_]{1,15})$")


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = await me(update)
    if not u:
        return
    text = update.message.text.strip()
    waiting = context.user_data.pop("await", None)
    if waiting == "source":
        await add_source(update, context, u, text)
    elif waiting == "feedback":
        await update.message.reply_text(await save_feedback(context.bot, u, text))
    elif waiting == "x_handle":
        m = X_HANDLE.match(text)
        if not m:
            context.user_data["await"] = "x_handle"
            await update.message.reply_text("Chưa đúng. Dán link trang X (vd https://x.com/tentaikhoan) hoặc @tentaikhoan.")
            return
        await store.set_user_pref(u["id"], x_handle=m.group(1) or m.group(2), voice=None, voice_at=0, voice_n=0)
        u = await store.get_user(u["id"])
        t, kb = settings_view(u)
        await update.message.reply_text(t, parse_mode=ParseMode.HTML, reply_markup=kb)
        spawn(context, learn_voice(context.bot, u, tell=True))
    elif waiting == "fix":
        await confirm_fix(context.bot, u, text)
    elif waiting == "voice_note":
        note = "" if text.lower() in ("xoá", "xóa", "xoa", "bỏ", "-") else text[:500]
        await store.set_user_pref(u["id"], voice_note=note or None)
        await update.message.reply_text("Đã xoá lời dặn." if not note else "Đã lưu. Từ bài sau bot viết theo lời dặn này.")
    elif (sources.tg_channel(text) or sources.x_url(text) or text.startswith("http")) and " " not in text \
            and not update.message.reply_to_message:
        context.user_data["await"] = "source"
        await update.message.reply_text("Muốn thêm link này làm nguồn tin thì gửi lại lần nữa (hoặc /add <link>). "
                                        "Muốn hỏi AI về link này thì nhắn kèm câu hỏi.")
    else:
        await talk(update, context, u, text)


VOICE_RETRY = 6 * 3600   # học giọng lỗi (AI bận, X đăng xuất) thì cách chừng này mới thử lại


async def learn_voice(bot, u: dict, tell: bool = False, force: bool = False) -> None:
    """Đọc trang X của người dùng → hồ sơ giọng văn. tell: báo kết quả cho người đó (lúc vừa đặt trang X / bấm Học lại).
    Vòng nền hằng tuần gọi không tell, không force: chỉ học lại khi có bài tự viết / đã sửa mới."""
    await store.set_meta(f"voice_try:{u['id']}", time.time())
    note = await bot.send_message(u["id"], "📖 Đang đọc các bài trên X của bạn để học giọng văn (1–2 phút)…") if tell else None
    try:
        r = await voice.learn(u, force=force)
        skipped = f" Bỏ qua {r['bot']} bài đăng nguyên văn bản nháp của bot." if r["bot"] else ""
        edited = f" Có {r['edited']} bài bạn đã sửa: bot học cả chỗ bạn hay sửa." if r["edited"] else ""
        if r["status"] == "new":
            msg = f"✓ Đã học giọng văn từ {r['n']} bài của bạn.{edited}{skipped} Xem trong /settings → Xem giọng văn."
        elif r["status"] == "skip":
            msg = "Chưa có bài tự viết / đã sửa mới nên giữ nguyên giọng văn cũ."
        elif r["profile"]:
            msg = f"Chưa đủ bài mới để học lại (có {r['n']} bài dùng được).{skipped} Giữ nguyên giọng văn cũ."
        else:
            msg = (f"Trang X mới có {r['n']} bài bạn tự viết, cần ít nhất {voice.MIN_POSTS} bài để học.{skipped} "
                   "Bot tạm dùng giọng trung tính, tuần sau tự thử lại.")
    except xbrowser.NotLogged:
        msg = "Tài khoản X của bot đang bị đăng xuất nên chưa đọc được. Bot sẽ thử lại sau."
        await x_logout_note(bot, True)
    except ai.Down:
        msg = "Các bên AI đang bận, bot sẽ tự học lại sau vài giờ."
    except Exception as e:
        logger.warning("Học giọng văn lỗi: %s", e)
        msg = "Chưa đọc được trang X này (sai tên hoặc tài khoản khoá?). Kiểm tra lại link trong /settings."
    if note:
        await edit(bot, u["id"], note.message_id, esc(msg), None)


# ---------- tầng 1: nhắn tự nhiên để chỉnh bot cho chính mình ----------

def find_source(name: str, srcs: list[dict]) -> Optional[dict]:
    f = rank.fold(name).replace("@", "").strip()
    return next((s for s in srcs if f and (f in rank.fold(s["name"]).replace("@", "") or f in s["url"].lower())), None)


async def tune_bot(update: Update, context: ContextTypes.DEFAULT_TYPE, u: dict, text: str) -> bool:
    """Hiểu và áp dụng ngay yêu cầu chỉnh bot (giọng văn, ngôn ngữ, nguồn) cho người nhắn, kèm nút Hoàn tác.
    Yêu cầu cần sửa code thì đề nghị cử AI sửa (/fix). Trả False nếu chỉ là chat."""
    if not await store.use(u["id"], "chat", CHAT_CAP):
        return False
    all_src = await store.sources(None)
    try:
        d = await ai.tune(text, u.get("lang") or "", u.get("voice_note") or "", [s["name"] for s in all_src])
    except ai.Down:
        await store.unuse(u["id"], "chat")
        return False
    kind = d["kind"]
    if kind == "none":
        await store.unuse(u["id"], "chat")  # để lượt chat thường tính sau
        return False
    token = f"{u['id']}{int(time.time() * 1000) % 10**9}"
    say = (d.get("say") or "").strip()
    if kind == "code":
        await store.set_meta(f"fixreq:{token}", {"uid": u["id"], "text": text})
        left = selffix.PER_DAY - (await fix_count())
        await update.message.reply_text(
            "Việc này cần sửa code của bot. Cử AI (Claude Code) sửa trong bản nháp riêng, chạy test, xong bạn bấm Áp dụng?"
            f"\n(Hôm nay còn {max(left, 0)}/{selffix.PER_DAY} lượt sửa code cho cả nhóm.)",
            reply_markup=Kb([[Btn("🛠 Cử AI sửa", callback_data=f"fx:go:{token}"), Btn("Thôi", callback_data="fx:no:0")]]))
        return True
    undo: dict = {"uid": u["id"], "kind": kind}
    if kind == "style" and d.get("note"):
        undo["before"] = u.get("voice_note")
        await store.set_user_pref(u["id"], voice_note=d["note"][:500])
        say = (say or "Đã chỉnh cách viết.") + f"\nLời dặn giọng văn giờ là: {d['note'][:500]}"
    elif kind == "lang" and d.get("lang") in LANGS:
        undo["before"] = u.get("lang")
        await store.set_user_pref(u["id"], lang=d["lang"])
        say = say or f"Từ giờ bài viết bằng {LANGS[d['lang']]}."
    elif kind in ("source_off", "source_on"):
        s = find_source(d.get("source") or "", all_src)
        if not s:
            await update.message.reply_text(f"Không thấy nguồn \"{d.get('source')}\" trong danh sách. Gõ /sources để xem tên nguồn.")
            return True
        undo.update(source=s["id"], before=s["active"])
        await store.set_source_active(s["id"], kind == "source_on")
        say = f"Đã {'bật' if kind == 'source_on' else 'tắt'} nguồn {s['name']}."
    elif kind == "source_add" and d.get("source"):
        await add_source(update, context, u, d["source"])
        return True
    else:
        return False
    await store.set_meta(f"undo:{token}", undo)
    await update.message.reply_text("✓ " + say, reply_markup=Kb([[Btn("Hoàn tác", callback_data=f"uz:{token}")]]))
    return True


async def undo_tune(u: dict, token: str) -> str:
    x = await store.get_meta(f"undo:{token}")
    if not x or x["uid"] != u["id"]:
        return "Không hoàn tác được (cũ quá hoặc không phải của bạn)."
    if x["kind"] == "style":
        await store.set_user_pref(u["id"], voice_note=x.get("before"))
    elif x["kind"] == "lang":
        await store.set_user_pref(u["id"], lang=x.get("before"))
    elif x["kind"] in ("source_off", "source_on"):
        await store.set_source_active(x["source"], bool(x.get("before")))
    await store.set_meta(f"undo:{token}", None)
    return "↩️ Đã hoàn tác."


# ---------- tầng 2: /fix nhờ AI sửa code X Content ----------

FIX_STALE = 40 * 60


async def fix_count() -> int:
    st = await store.get_meta("fix_day", {}) or {}
    return st.get("n", 0) if st.get("day") == datetime.now(VN).strftime("%Y-%m-%d") else 0


async def fix_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = await me(update)
    if not u:
        return
    if context.args:
        await confirm_fix(context.bot, u, " ".join(context.args))
        return
    pending = [(j, x) for j, x in (await fix_jobs()).items() if x["status"] in ("running", "ready", "interrupted")]
    if pending:
        await update.message.reply_text("<b>Việc sửa code đang dở</b>\n\n" + "\n".join(
            f"· {esc(x['request'][:80])} — <i>{FIX_STATUS[x['status']]}</i> ({esc(x['who'])})" for j, x in pending),
            parse_mode=ParseMode.HTML, reply_markup=Kb([fix_row(j, x) for j, x in pending if fix_row(j, x)]))
    context.user_data["await"] = "fix"
    await update.message.reply_text("Bạn muốn bot đổi gì / thêm chức năng gì? Mô tả 1 tin, càng cụ thể càng tốt "
                                    "(vd: \"thêm nút Viết bằng tiếng Anh ngay trong tin chi tiết\").")


FIX_STATUS = {"running": "AI đang sửa", "ready": "chờ áp dụng", "interrupted": "bị gián đoạn", "failed": "chưa sửa được",
              "applied": "đã áp dụng", "dropped": "đã bỏ", "undone": "đã hoàn tác"}
FIX_REMIND = 6 * 3600     # bản sửa chờ áp dụng quá chừng này: nhắc 1 lần
FIX_EXPIRE = 48 * 3600    # quá chừng này: tự bỏ, báo người yêu cầu


async def fix_jobs() -> dict:
    return await store.get_meta("fixjobs", {}) or {}


async def fix_set(job: str, **fields) -> None:
    jobs = await fix_jobs()
    jobs[job] = dict(jobs.get(job, {}), **fields)
    for j in [j for j, x in jobs.items() if time.time() - x.get("at", 0) > 7 * 86400]:  # giữ 7 ngày
        jobs.pop(j)
    await store.set_meta("fixjobs", jobs)


def fix_row(job: str, x: dict) -> list:
    if x["status"] == "ready":
        return [Btn("✅ Áp dụng", callback_data=f"fx:apply:{job}"), Btn("Xem", callback_data=f"fx:diff:{job}"),
                Btn("Bỏ", callback_data=f"fx:drop:{job}")]
    if x["status"] == "interrupted":
        return [Btn("🔁 Làm lại", callback_data=f"fx:redo:{job}"), Btn("Bỏ", callback_data=f"fx:forget:{job}")]
    return []


async def confirm_fix(bot, u: dict, request: str) -> None:
    """Nhắc lại yêu cầu, hỏi xác nhận 1 lần trước khi cử AI sửa code (không chạy thẳng)."""
    token = f"{u['id']}{int(time.time() * 1000) % 10**9}"
    await store.set_meta(f"fixreq:{token}", {"uid": u["id"], "text": request[:1500]})
    left = selffix.PER_DAY - (await fix_count())
    await bot.send_message(u["id"], f"Yêu cầu sửa bot:\n«{request[:600]}»\n\nCử AI (Claude Code) sửa trong bản nháp riêng, chạy test, "
                           f"xong bạn bấm Áp dụng? (Hôm nay còn {max(left, 0)}/{selffix.PER_DAY} lượt sửa code cho cả nhóm.)",
                           reply_markup=Kb([[Btn("🛠 Cử AI sửa", callback_data=f"fx:go:{token}"), Btn("Thôi", callback_data="fx:no:0")]]))


async def start_fix(context: ContextTypes.DEFAULT_TYPE, u: dict, request: str) -> None:
    bot = context.bot
    running = await store.get_meta("fix_running")
    if running and time.time() - running.get("at", 0) < FIX_STALE:
        await bot.send_message(u["id"], "Đang có một lần sửa code chạy rồi, chờ xong rồi gửi tiếp nhé.")
        return
    if await fix_count() >= selffix.PER_DAY:
        await bot.send_message(u["id"], f"Hôm nay nhóm đã dùng đủ {selffix.PER_DAY} lượt sửa code, mai tiếp nhé "
                               "(hoặc gõ /feedback để ghi lại).")
        return
    day = datetime.now(VN).strftime("%Y-%m-%d")
    await store.set_meta("fix_day", {"day": day, "n": await fix_count() + 1})
    job = selffix.new_job()
    await store.set_meta("fix_running", {"job": job, "at": time.time()})
    note = await bot.send_message(u["id"], "🛠 Đã cử AI sửa code trong bản nháp riêng, kèm chạy test (khoảng 5–15 phút). "
                                  "Xong bot báo ngay, bạn cứ dùng bot bình thường.")
    await fix_set(job, uid=u["id"], who=who(u), request=request[:1500], status="running", at=time.time(), msg_id=note.message_id)
    spawn(context, run_fix(bot, u, job, request[:1500], note.message_id))


async def run_fix(bot, u: dict, job: str, request: str, msg_id: int) -> None:
    try:
        r = await selffix.prepare(job, request, who(u))
    except Exception as e:
        logger.exception("Sửa code lỗi")
        r = {"ok": False, "why": f"Lỗi khi chạy ({type(e).__name__})."}
    await store.set_meta("fix_running", None)
    if not r.get("ok"):
        await fix_set(job, status="failed", why=r.get("why", ""))
        await store.set_meta("fix_day", {"day": datetime.now(VN).strftime("%Y-%m-%d"), "n": max(await fix_count() - 1, 0)})
        await edit(bot, u["id"], msg_id, "Chưa sửa được (không tính lượt): " + esc(r.get("why", "")), None)
        return
    await fix_set(job, status="ready" if r["tests_ok"] else "failed", ready_at=time.time())
    await store.set_meta(f"fix:{job}", {"uid": u["id"], "request": request, "said": r.get("said", ""), "files": r["files"],
                                        "tests_ok": r["tests_ok"], "at": time.time()})
    head = "✅ Bản sửa sẵn sàng" if r["tests_ok"] else "⚠️ Bản sửa xong nhưng test hỏng, chưa áp dụng được"
    text = (f"<b>{head}</b>\n\n{esc(r.get('said', ''))[:1500]}\n\nFile đổi: {esc(', '.join(r['files']))}\n{esc(r['stat'])}\n"
            f"{esc(r['tests'])}")
    rows = [[Btn("Xem thay đổi", callback_data=f"fx:diff:{job}"), Btn("Bỏ", callback_data=f"fx:drop:{job}")]]
    if r["tests_ok"]:
        rows.insert(0, [Btn("✅ Áp dụng", callback_data=f"fx:apply:{job}")])
    await edit(bot, u["id"], msg_id, text, Kb(rows))


def restart_soon() -> None:
    """Khởi động lại X Content sau vài giây (tiến trình riêng, để kịp trả lời người bấm trước khi bot tắt)."""
    import subprocess
    subprocess.Popen(["/bin/sh", "-c", f"sleep 4; launchctl kickstart -k gui/{os.getuid()}/com.anii.xai.xteam"],
                     start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


async def fix_button(update: Update, context: ContextTypes.DEFAULT_TYPE, u: dict, rest: str) -> None:
    q, bot = update.callback_query, context.bot
    chat, mid = q.message.chat.id, q.message.message_id
    action, _, ref = rest.partition(":")
    if action == "no":
        await q.answer()
        await edit(bot, chat, mid, "Ok, không sửa.", None)
        return
    if action in ("redo", "forget"):
        x = (await fix_jobs()).get(ref)
        await q.answer()
        if not x or not (x["uid"] == u["id"] or u["id"] in OWNERS):
            return
        await fix_set(ref, status="dropped")
        await edit(bot, chat, mid, "Đã bỏ việc này." if action == "forget" else "🔁 Làm lại…", None)
        if action == "redo":
            await start_fix(context, u, x["request"])
        return
    if action == "go":
        req = await store.get_meta(f"fixreq:{ref}")
        await q.answer()
        if not req or req["uid"] != u["id"]:
            await edit(bot, chat, mid, "Yêu cầu này cũ rồi, gõ /fix để gửi lại.", None)
            return
        await edit(bot, chat, mid, "🛠 Đã nhận yêu cầu sửa code.", None)
        await start_fix(context, u, req["text"])
        return
    info = await store.get_meta(f"fix:{ref}")
    allowed = info and (info["uid"] == u["id"] or u["id"] in OWNERS)
    if action == "diff":
        await q.answer()
        if not allowed:
            return
        diff = await selffix.diff_text(ref)
        await q.message.reply_text(f"<pre>{esc(diff[:3500])}</pre>" + ("\n…(còn nữa)" if len(diff) > 3500 else ""),
                                   parse_mode=ParseMode.HTML)
    elif action == "drop":
        await q.answer("Đã bỏ.")
        if allowed:
            await selffix.discard(ref)
            await store.set_meta(f"fix:{ref}", None)
            await fix_set(ref, status="dropped")
            await edit(bot, chat, mid, "Đã bỏ bản sửa này.", None)
    elif action == "apply":
        if not allowed or not info.get("tests_ok"):
            await q.answer("Không áp dụng được bản này.")
            return
        await q.answer("Đang áp dụng…")
        await edit(bot, chat, mid, "⏳ Đang gộp vào bot và chạy test lần nữa (vài phút)…", None)
        r = await selffix.apply(ref)
        if not r["ok"]:
            await edit(bot, chat, mid, "Chưa áp dụng được: " + esc(r["why"]), None)
            return
        await store.set_meta(f"fixdone:{ref}", {"prev": r["prev"], "head": r["head"], "uid": u["id"], "request": info["request"]})
        await fix_set(ref, status="applied", applied_at=time.time())
        await edit(bot, chat, mid, f"✅ Đã áp dụng ({esc(r['tests'])}). X Content khởi động lại trong vài giây.", None)
        for oid in OWNERS:  # chủ bot luôn biết, có nút Hoàn tác (im lặng, không chuông)
            if oid == u["id"]:
                continue
            try:
                await bot.send_message(oid, f"🛠 <b>{esc(who(u))}</b> vừa áp dụng sửa code X Content:\n{esc(info['request'][:400])}\n\n"
                                       f"{esc(info.get('said', ''))[:600]}\nFile: {esc(', '.join(info['files']))}",
                                       parse_mode=ParseMode.HTML, disable_notification=True,
                                       reply_markup=Kb([[Btn("↩️ Hoàn tác", callback_data=f"fx:undo:{ref}")]]))
            except Exception:
                pass
        restart_soon()
    elif action == "undo":
        done = await store.get_meta(f"fixdone:{ref}")
        if not done or not (u["id"] in OWNERS or done["uid"] == u["id"]):
            await q.answer("Không hoàn tác được.")
            return
        await q.answer("Đang hoàn tác…")
        r = await selffix.rollback(done["prev"], done["head"])
        if not r["ok"]:
            await edit(bot, chat, mid, "Chưa hoàn tác được: " + esc(r["why"]), None)
            return
        await store.set_meta(f"fixdone:{ref}", None)
        await fix_set(ref, status="undone")
        await edit(bot, chat, mid, f"↩️ Đã hoàn tác lần sửa code này ({esc(r['tests'])}). X Content khởi động lại.", None)
        restart_soon()



async def fix_resume(bot) -> None:
    """Sau khi khởi động lại: việc sửa code đang chạy dở = bị gián đoạn → báo người yêu cầu (Làm lại / Bỏ), không im lặng."""
    await store.set_meta("fix_running", None)
    for job, x in (await fix_jobs()).items():
        if x.get("status") != "running":
            continue
        await fix_set(job, status="interrupted")
        try:
            await selffix.discard(job)
        except Exception:
            pass
        try:
            await bot.send_message(x["uid"], f"Bot vừa khởi động lại nên việc sửa code «{x['request'][:120]}» bị gián đoạn.",
                                   reply_markup=Kb([fix_row(job, dict(x, status="interrupted"))]))
        except Exception:
            pass


async def fix_tick(bot, now: Optional[float] = None) -> None:
    """Bản sửa chờ áp dụng: quá 6 giờ nhắc 1 lần, quá 2 ngày tự bỏ và báo. Không để việc treo im lặng."""
    now = now or time.time()
    for job, x in (await fix_jobs()).items():
        if x.get("status") != "ready":
            continue
        age = now - x.get("ready_at", x.get("at", now))
        if age > FIX_EXPIRE:
            await selffix.discard(job)
            await fix_set(job, status="dropped")
            await bot.send_message(x["uid"], f"Bản sửa «{x['request'][:120]}» chờ 2 ngày chưa áp dụng nên bot tự bỏ.")
        elif age > FIX_REMIND and not x.get("reminded"):
            await fix_set(job, reminded=True)
            await bot.send_message(x["uid"], f"Bản sửa «{x['request'][:120]}» vẫn đang chờ bạn áp dụng hoặc bỏ.",
                                   reply_markup=Kb([fix_row(job, x)]))

HOW_TO_CHANGE = """HOW THE USER CAN CHANGE THINGS (tell them exactly this, never claim you changed anything yourself):
- Writing style / pronouns / emoji / length / tone, or draft language: just send the wish as a plain message
  (e.g. "bài tin tức đừng gọi bros", "viết bằng tiếng Anh") → the bot applies it IMMEDIATELY (no question) for this user
  only and shows a "Hoàn tác" button to undo.
  Or /settings → "Sửa giọng văn". /settings → "Xem giọng văn" shows the full profile; "Học lại ngay" re-reads their X page.
- News sources: "tắt nguồn …" / "bật nguồn …" or /add <link> (shared by the whole team).
- New features or behaviour (buttons, commands, how news is picked, schedules): /fix <mô tả> → AI edits the code, they tap Áp dụng."""


async def about_user(u: dict) -> str:
    """Hồ sơ của CHÍNH người đang chat, để AI trả lời được "giọng văn mình đang sao", "mình đang cài gì" và chỉ cách chỉnh."""
    u = await store.get_user(u["id"]) or u
    lines = [f"ABOUT THE USER YOU ARE TALKING TO ({who(u)}):",
             f"- Draft language: {LANGS.get(u.get('lang'), 'not chosen')}; X Premium: {'yes' if u.get('premium') else 'no'}; "
             f"X page: {'@' + u['x_handle'] if u.get('x_handle') else 'not set'}",
             f"- Writing voice: {voice_state(u)}"]
    if u.get("voice") and not u.get("voice_off"):
        if u.get("voice_sig"):
            lines.append(u["voice_sig"])
        lines.append("Voice profile learned from their X posts:\n" + u["voice"][:1500])
    if u.get("voice_note"):
        lines.append(f"- Their own extra instructions: {u['voice_note']}")
    lines.append(f"- Today used: {await store.used(u['id'], 'write')}/{WRITE_CAP} drafts, "
                 f"{await store.used(u['id'], 'chat')}/{CHAT_CAP} chat messages")
    return "\n".join(lines) + "\n\n" + HOW_TO_CHANGE


def replied_refs(msg) -> tuple[Optional[int], Optional[tuple[int, int]]]:
    """Tin nhắn của bot mà người dùng trả lời vào: (mã bài nháp, (bản tin, số tin)) đọc từ nút bấm của tin đó."""
    if not msg or not msg.reply_markup:
        return None, None
    data = [b.callback_data or "" for row in msg.reply_markup.inline_keyboard for b in row]
    did = next((int(d.split(":")[1]) for d in data if d.split(":")[0] in ("dw", "di", "dp")), None)
    ref = next((tuple(int(x) for x in d.split(":")[1:3]) for d in data if d.split(":")[0] in ("xc", "xw", "xr")), None)
    return did, ref


async def talk(update: Update, context: ContextTypes.DEFAULT_TYPE, u: dict, text: str) -> None:
    """Chat với AI (Antigravity trước). Trả lời vào bài nháp = sửa bài; trả lời vào tin = hỏi về tin đó."""
    bot, uid = context.bot, u["id"]
    reply = update.message.reply_to_message
    mine = reply if reply and reply.from_user and reply.from_user.id == bot.id else None
    did, ref = replied_refs(mine)
    if did:
        d = await store.get_draft(did)
        if d and d["user_id"] == uid and d["status"] != "posted":
            if not await store.use(uid, "write", WRITE_CAP):
                await update.message.reply_text(f"Hôm nay bạn đã dùng đủ {WRITE_CAP} lượt viết.")
                return
            spawn(context, do_write(bot, u, d["brief_id"], d["idx"], "edit", prev=d, image=False, instr=text[:CHAT_MAX]))
            return
    if not did and ai.TUNE_HINT.search(text) and len(text) <= 600:  # muốn chỉnh bot? (giọng, ngôn ngữ, nguồn, sửa code)
        if await tune_bot(update, context, u, text):
            return
    if len(text) > CHAT_MAX:
        await update.message.reply_text(f"Tin dài quá ({len(text)} ký tự), gửi ngắn hơn {CHAT_MAX} ký tự nhé.")
        return
    if not await store.use(uid, "chat", CHAT_CAP):
        await update.message.reply_text(f"Hôm nay bạn đã chat đủ {CHAT_CAP} tin với AI, mai tiếp nhé.")
        return
    try:
        await bot.send_chat_action(uid, "typing")
    except Exception:
        pass
    ctx = ""
    if ref:
        card = await card_of(*ref)
        if card:
            ctx = "The user is asking about this news story (use only these facts):\n" + await ai.source_text(card)
    elif mine and mine.text:
        ctx = "The user is replying to this message from the bot:\n" + mine.text[:3000]
    if not ctx:
        top = (await scout.ranked())[:8]
        if top:
            ctx = "Today's hot stories from the bot's scan (may help if the user asks about news):\n" + \
                  "\n".join(f"- {c['title']} ({', '.join(c['outlets'][:3])})" for c in top)
    ctx = (await about_user(u)) + ("\n\n" + ctx if ctx else "")
    hist = context.user_data.setdefault("chat", [])
    try:
        answer, _ = await ai.chat(hist, text, ctx)
    except ai.Down as e:
        logger.warning("Chat AI lỗi: %s", e)
        await update.message.reply_text("Các bên AI đang bận hoặc hết lượt, thử lại sau ít phút nhé.")
        return
    hist += [("user", text), ("bot", answer)]
    del hist[:-2 * CHAT_KEEP]
    for i in range(0, len(answer), 3900):  # Telegram tối đa 4096 ký tự mỗi tin
        await update.message.reply_text(answer[i:i + 3900], disable_web_page_preview=True)


# ---------- lệnh ----------

async def news_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = await me(update)
    if not u:
        return
    await fresh_enough()
    await personal(context.bot, u["id"], "5 tin nóng lúc " + datetime.now(VN).strftime("%H:%M"))


async def scan_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await me(update):
        return
    last = await store.get_meta("scan_at", 0) or 0
    if time.time() - last < SCAN_GAP:
        await update.message.reply_text(f"Vừa quét lúc {datetime.fromtimestamp(last, VN):%H:%M}. Gõ /news để xem.")
        return
    msg = await update.message.reply_text("Đang quét…")
    r = await scout.scan()
    if r is None:
        await msg.edit_text("Đang có lượt quét khác, chờ chút rồi gõ /news.")
        return
    bad = f", {r['bad']} nguồn không có tin (xem /sources)" if r["bad"] else ""
    await msg.edit_text(f"Xong: {r['new']} tin mới{bad}. Gõ /news để xem.")


async def mine_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = await me(update)
    if not u:
        return
    text, kb = await mine_view(u)
    await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True)


async def settings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = await me(update)
    if not u:
        return
    text, kb = settings_view(u)
    await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)


# ---------- nút ----------

async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    u = await me(update)
    if not u:
        await q.answer()
        return
    kind, _, rest = q.data.partition(":")
    bot = context.bot
    chat, mid = q.message.chat.id, q.message.message_id

    if kind in ("xd", "xc", "xr", "xw"):
        bid, i = (int(x) for x in rest.split(":"))
        b = await store.get_brief(bid)
        if not b or i >= len(b["cards"]):
            await q.answer("Bản tin này cũ rồi.")
            return
        card = b["cards"][i]
        if kind in ("xc", "xw"):
            h = await store.claim(card["sid"], card["keys"], u["id"], who(u), bid, i)
            if h and h["user_id"] != u["id"]:
                await q.answer(f"{h['name']} đã nhận tin này rồi.", show_alert=True)
            elif kind == "xw":
                if needs_setup(u):
                    await q.answer()
                    await ask_setup(bot, u)
                    return
                if not await store.use(u["id"], "write", WRITE_CAP):
                    await q.answer(f"Hôm nay bạn đã dùng đủ {WRITE_CAP} lượt viết.", show_alert=True)
                    return
                await q.answer("Đang viết…")
                spawn(context, do_write(bot, u, bid, i))
                if not h:
                    await sync(bot, set(card["keys"]) | {card["sid"]})
                return
            else:
                await q.answer("Đã nhận.")
                await sync(bot, set(card["keys"]) | {card["sid"]})
        elif kind == "xr":
            if await store.unclaim(card["sid"], u["id"]):
                await q.answer("Đã trả lại.")
                await sync(bot, set(card["keys"]) | {card["sid"]})
            else:
                await q.answer()
        else:
            await q.answer()
        text, kb = detail(b, i, await store.claims(), u["id"], time.time())
        if kind == "xd":
            await q.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True)
        else:
            await edit(bot, chat, mid, text, kb)
    elif kind == "xm":
        await q.answer()
        await fresh_enough()
        await personal(bot, u["id"], "Thêm 5 tin")

    elif kind in ("dw", "di", "da", "dp"):
        did, _, mode = rest.partition(":")
        d = await store.get_draft(int(did))
        if not d or d["user_id"] != u["id"]:
            await q.answer()
            return
        card = await card_of(d["brief_id"], d["idx"])
        if kind == "dp":
            await store.set_draft(d["id"], status="posted", posted_at=time.time())
            d = await store.get_draft(d["id"])
            await q.answer("Đã ghi là đã đăng.")
            if card:
                await edit(bot, chat, mid, draft_text(d, card, bool(u["premium"])), None)
        elif not card:
            await q.answer("Tin này cũ quá rồi.")
        elif kind == "di":
            await q.answer("Đang lấy ảnh gốc…")
            spawn(context, do_photos(bot, u, d, card))
        elif kind == "da":
            await q.answer()
            spawn(context, do_image(bot, u, d, card))
        else:
            if not await store.use(u["id"], "write", WRITE_CAP):
                await q.answer(f"Hôm nay bạn đã dùng đủ {WRITE_CAP} lượt viết.", show_alert=True)
                return
            await q.answer("Đang viết…")
            spawn(context, do_write(bot, u, d["brief_id"], d["idx"], mode, prev=d, image=False))

    elif kind == "al":
        await store.set_user_pref(u["id"], alerts=int(rest))
        await q.answer("Đã bật tin cực nóng." if rest == "1" else "Đã tắt tin cực nóng.")
        t, kb = settings_view(await store.get_user(u["id"]))
        await edit(bot, chat, mid, t, kb)
    elif kind in ("sl", "sp"):
        if kind == "sl":
            await store.set_user_pref(u["id"], lang=rest)
        else:
            await store.set_user_pref(u["id"], premium=int(rest))
        u = await store.get_user(u["id"])
        await q.answer("Đã lưu.")
        if q.message.text and q.message.text.startswith("Cài đặt"):
            t, kb = settings_view(u)
            await edit(bot, chat, mid, t, kb)
        else:
            chosen = f"Viết bài bằng {LANGS[rest]}" if kind == "sl" else f"X Premium: {'có' if rest == '1' else 'không'}"
            await edit(bot, chat, mid, f"✓ {chosen}", None)
            if needs_setup(u):
                await ask_setup(bot, u)
            else:
                await bot.send_message(u["id"], "Xong. Gõ /news để xem tin, hoặc chờ bản tin sáng.")
    elif kind == "vv":
        await q.answer()
        v = u.get("voice")
        body = (f"<b>Giọng văn của bạn</b> ({esc(voice_state(u))})\n\n" + (esc(v) if v else "Chưa có hồ sơ giọng văn.")
                + (f"\n\n<b>Lời dặn riêng:</b> {esc(u['voice_note'])}" if u.get("voice_note") else ""))
        kb = Kb([[Btn("Học lại ngay", callback_data="vr")]]) if u.get("x_handle") else None
        await q.message.reply_text(body, parse_mode=ParseMode.HTML, reply_markup=kb)
    elif kind == "vr":
        last = await store.get_meta(f"voice_try:{u['id']}", 0) or 0
        if time.time() - last < 600:
            await q.answer("Vừa học xong, chờ ít phút rồi thử lại.")
            return
        await q.answer()
        spawn(context, learn_voice(bot, u, tell=True, force=True))
    elif kind == "ve":
        await q.answer()
        context.user_data["await"] = "voice_note"
        await q.message.reply_text("Dặn thêm về giọng văn (vd: \"bớt emoji, xưng tui, câu ngắn, hay kết bằng câu hỏi\"). "
                                   "Nhắn \"xoá\" để bỏ lời dặn cũ.")
    elif kind == "vo":
        await store.set_user_pref(u["id"], voice_off=int(rest))
        await q.answer("Đã chuyển sang giọng trung tính." if rest == "1" else "Đã bật giọng theo trang X của bạn.")
        t, kb = settings_view(await store.get_user(u["id"]))
        await edit(bot, chat, mid, t, kb)
    elif kind == "sx":
        await q.answer()
        context.user_data["await"] = "x_handle"
        await q.message.reply_text("Dán link trang X của bạn (vd https://x.com/tentaikhoan).")
    elif kind == "uv":
        await q.answer()
        t, kb = users_view(await store.users("active"), await store.users("pending"), u["id"])
        await q.message.reply_text(t, parse_mode=ParseMode.HTML, reply_markup=kb)
    elif kind == "fbn":
        await q.answer()
        context.user_data["await"] = "feedback"
        await q.message.reply_text("Bạn muốn bot sửa gì hoặc thêm chức năng gì? Nhắn 1 tin, càng cụ thể càng tốt.")
    elif kind == "fb":
        status, _, fid = rest.partition(":")
        f = await store.get_feedback(int(fid))
        if not f or u["id"] not in OWNERS:
            await q.answer()
            return
        await store.set_feedback(f["id"], status, u["id"])
        await q.answer("Đã lưu.")
        await edit(bot, chat, mid, f"💬 Góp ý từ {esc(f['name'])}: {esc(f['text'])}\n\n→ <b>{FB_STATUS[status]}</b>", None)
        if f["user_id"] != u["id"]:
            try:
                await bot.send_message(f["user_id"], f"Góp ý của bạn ({short(f['text'], 60)}): {who(u)} {FB_STATUS[status]}.")
            except Exception:
                pass

    elif kind in ("ua", "ud"):
        await q.answer(await decide(context, u, int(rest), kind == "ua"))
        if q.message.text and q.message.text.startswith("Người dùng"):
            text, kb = users_view(await store.users("active"), await store.users("pending"), u["id"])
            await edit(bot, chat, mid, text, kb)
    elif kind == "ur":
        uid = int(rest)
        target = await store.get_user(uid)
        if uid in OWNERS or not target or target["status"] != "active":
            await q.answer("Không gỡ được người này.")
            return
        await store.set_user(uid, "removed", u["id"])
        await q.answer(f"Đã gỡ {who(target)}.")
        text, kb = users_view(await store.users("active"), await store.users("pending"), u["id"])
        await edit(bot, chat, mid, text, kb)
        for a in await store.users("active"):
            if a["id"] != u["id"]:
                try:
                    await bot.send_message(a["id"], f"{who(u)} đã gỡ {who(target)} khỏi bot.")
                except Exception:
                    pass

    elif kind in ("sv", "sf", "sb", "so", "sa"):
        mode = {"sf": "off", "sb": "on", "so": "off", "sa": "on"}.get(kind, "")
        if kind in ("so", "sa"):
            s = await store.get_source(int(rest))
            if s:
                await store.set_source_active(s["id"], kind == "sa")
                await q.answer(f"Đã {'bật' if kind == 'sa' else 'tắt'} {s['name']}.")
        else:
            await q.answer()
        text, kb = await sources_view(mode)
        if kind == "sv" and q.message.text and q.message.text.startswith("Cài đặt"):
            await q.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True)
        else:
            await edit(bot, chat, mid, text, kb)
    elif kind == "uz":
        await q.answer()
        await edit(bot, chat, mid, esc(q.message.text or "") + "\n\n" + esc(await undo_tune(u, rest)), None)
    elif kind == "fx":
        await fix_button(update, context, u, rest)
    elif kind == "sn":
        await q.answer()
        context.user_data["await"] = "source"
        await q.message.reply_text(ADD_HINT)
    else:
        await q.answer()


async def on_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Bot không dùng trong nhóm / kênh: ai thêm vào thì tự rời."""
    cm = update.my_chat_member
    if cm and cm.chat.type in GROUPS and cm.new_chat_member.status not in (ChatMember.LEFT, ChatMember.BANNED):
        try:
            await context.bot.leave_chat(cm.chat.id)
        except Exception:
            pass


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    err = context.error
    if err and net.is_net_error(err):
        net.note(False)
        return
    logger.exception("Lỗi", exc_info=err)


# ---------- vòng nền: quét định kỳ + bản tin sáng ----------

def brief_due(now: datetime, sent_day: str) -> bool:
    hh, mm = (int(x) for x in BRIEF_AT.split(":"))
    return now.strftime("%Y-%m-%d") != sent_day and (now.hour, now.minute) >= (hh, mm) and now.hour < 12


def quiet(now: datetime) -> bool:
    return now.hour >= QUIET[0] or now.hour < QUIET[1]


def urgent(c: dict, now: float) -> bool:
    """Chuyện bất ngờ lan rất nhanh: mới xuất hiện < 2 giờ mà đã ≥6 nguồn, hoặc bài X ≥200k xem, hoặc vụ hack ≥3 nguồn."""
    if c["kind"] != "news" or now - c.get("first_at", c["at"]) > URGENT_AGE:
        return False
    n = len(c["outlets"])
    burst = (c.get("views") or 0) >= URGENT_VIEWS and c.get("views_x", 1) >= URGENT_VIEWS_X
    return n >= URGENT_OUTLETS or burst or ("vụ hack" in c["labels"] and n >= URGENT_HACK)


async def alerts(bot, now: Optional[float] = None) -> int:
    """Gửi ngay tin cực nóng cho mọi người (chưa gửi, chưa ai nhận). Đêm gửi im lặng. Trả số tin đã gửi."""
    now = now or time.time()
    day = datetime.fromtimestamp(now, VN).strftime("%Y-%m-%d")
    st = await store.get_meta("alerts", {}) or {}
    if st.get("day") != day:
        st = {"day": day, "n": 0, "sids": st.get("sids", [])[-100:]}
    uids = [u["id"] for u in await store.users("active")]
    if not uids:
        return 0
    skip = await store.shown_keys(0) | set(await store.claims()) | set(st["sids"])
    sent = 0
    for c in await scout.ranked():
        if st["n"] >= URGENT_SAFETY:
            break
        if not urgent(c, now) or c["sid"] in skip or any(k in skip for k in c["keys"]):
            continue
        st["n"] += 1
        st["sids"].append(c["sid"])
        await store.set_meta("alerts", st)
        await send_brief(bot, "alert", "⚡ Tin cực nóng", [c], uids, silent=quiet(datetime.fromtimestamp(now, VN)))
        sent += 1
    return sent


async def x_logout_note(bot, logged_out: bool) -> None:
    """Tài khoản X clone bị đăng xuất: báo chủ bot 1 lần; đăng nhập lại thì lần sau báo được nữa."""
    told = await store.get_meta("x_logout_told", False)
    if logged_out and not told:
        await store.set_meta("x_logout_told", True)
        for oid in OWNERS:
            try:
                await bot.send_message(oid, "Tài khoản X clone của bot bị đăng xuất hoặc X đang bắt xác minh \"không phải robot\", "
                                       "nên tạm chưa đọc được X. Ở Mac, nhắn Termii: \"đăng nhập x content\" rồi tự đăng nhập / "
                                       "qua bước xác minh trong cửa sổ đó.")
            except Exception:
                pass
    elif not logged_out and told:
        await store.set_meta("x_logout_told", False)


async def tick(app) -> None:
    if not await net.online():
        return
    now = time.time()
    if now - (await store.get_meta("scan_at", 0) or 0) >= SCAN_EVERY:
        await scout.scan(with_x=now - (await store.get_meta("x_scan_at", 0) or 0) >= X_EVERY)
        await alerts(app.bot)
        if any(s["kind"] == "x" for s in await store.sources()):
            await x_logout_note(app.bot, scout.X_STATE["logged_out"])
    if now - (await store.get_meta("track_at", 0) or 0) >= track.EVERY:
        await store.set_meta("track_at", now)
        try:
            await track.track_all()
        except xbrowser.NotLogged:
            await x_logout_note(app.bot, True)
    for u in await store.users("active"):  # giọng văn: học lại mỗi tuần, mỗi lượt tối đa 1 người
        if voice.due(u, now) and now - (await store.get_meta(f"voice_try:{u['id']}", 0) or 0) >= VOICE_RETRY:
            await learn_voice(app.bot, u)
            break
    await fix_tick(app.bot, now)
    learn_day = datetime.fromtimestamp(now, VN).strftime("%Y-%m-%d")
    if await store.get_meta("learn_day", "") != learn_day:
        await store.set_meta("learn_day", learn_day)
        await learn.run()
    while scout.OFF_NOTES:  # nguồn hỏng lâu bị tạm tắt: báo chủ bot 1 dòng
        name = scout.OFF_NOTES.pop(0)
        for oid in OWNERS:
            try:
                await app.bot.send_message(oid, f"Nguồn {name} lỗi khoảng 12 giờ liền nên bot tạm tắt. Bật lại trong /sources.")
            except Exception:
                pass
    today = datetime.now(VN)
    if brief_due(today, await store.get_meta("brief_day", "")):
        await store.set_meta("brief_day", today.strftime("%Y-%m-%d"))
        if now - (await store.get_meta("scan_at", 0) or 0) > 1800:
            await scout.scan()
        cards = await scout.top(0, daily=True)
        uids = [u["id"] for u in await store.users("active")]
        if cards and uids:
            await send_brief(app.bot, "daily", f"Top 5 tin sáng {today:%d/%m}", cards, uids)


async def loop(app) -> None:
    while True:
        try:
            await tick(app)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            if net.is_net_error(e):
                net.note(False)
            else:
                logger.exception("Vòng nền lỗi")
        await asyncio.sleep(60)


COMMANDS = [("news", "5 tin nóng chưa xem"), ("mine", "Tin đã nhận, bài nháp"), ("settings", "Ngôn ngữ, Premium, nguồn, người dùng"),
            ("add", "Thêm nguồn: KOL trên X, Telegram, RSS"), ("fix", "Nhờ AI sửa / thêm chức năng cho bot"),
            ("feedback", "Góp ý cải thiện bot"), ("scan", "Quét lại ngay"),
            ("help", "Bot làm được gì")]


async def post_init(app) -> None:
    await store.init(sources.BUILTIN, {uid: "" for uid in OWNERS})
    await app.bot.set_my_commands([BotCommand(c, d) for c, d in COMMANDS])
    app.bot_data["loop"] = asyncio.create_task(loop(app))
    await fix_resume(app.bot)
    resumed = await resume_jobs(app.bot)
    if resumed:
        logger.info("Viết tiếp %d bài bị gián đoạn khi khởi động lại", resumed)


async def post_shutdown(app) -> None:
    task = app.bot_data.pop("loop", None)
    if task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    await sources.close()


HANDLERS = {"start": start_cmd, "help": start_cmd, "news": news_cmd, "scan": scan_cmd, "mine": mine_cmd, "settings": settings_cmd,
            "feedback": feedback_cmd, "fix": fix_cmd, "sources": sources_cmd, "add": addsource_cmd, "addsource": addsource_cmd, "users": users_cmd,
            # tên cũ tiếng Việt vẫn dùng được (không hiện trong menu)
            "tin": news_cmd, "quet": scan_cmd, "nguon": sources_cmd, "themnguon": addsource_cmd, "nguoidung": users_cmd}


def main() -> None:
    if not TOKEN:
        print("Thiếu XTEAM_BOT_TOKEN trong .env (tạo bot mới bằng @BotFather).", file=sys.stderr)
        sys.exit(1)
    if not OWNERS:
        print("Thiếu XTEAM_ADMIN_IDS (hoặc ALLOWED_TELEGRAM_USER_IDS) trong .env.", file=sys.stderr)
        sys.exit(1)
    app = (ApplicationBuilder().token(TOKEN).concurrent_updates(True)
           .post_init(post_init).post_shutdown(post_shutdown).build())
    private = filters.ChatType.PRIVATE
    for name, h in HANDLERS.items():
        app.add_handler(CommandHandler(name, h, filters=private))
    app.add_handler(MessageHandler(private & filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(ChatMemberHandler(on_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_error_handler(on_error)
    print("X Content đang chạy...")
    # drop_pending_updates=False: tin nhắn gửi đến lúc bot đang khởi động lại không bị mất, chạy lại thì trả lời tiếp
    app.run_polling(drop_pending_updates=False, bootstrap_retries=-1,
                    allowed_updates=["message", "callback_query", "my_chat_member"])


if __name__ == "__main__":
    main()
