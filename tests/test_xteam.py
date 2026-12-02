"""xteam: đọc RSS / Atom, gom tin trùng, chấm điểm, chọn Top 5, lưu bản tin, cách ly khỏi dữ liệu của Anii. Không cần mạng."""
import asyncio
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("XTEAM_ADMIN_IDS", "111")
from xteam import rank, sources, store  # noqa: E402


def check(name, cond, info=""): print("PASS" if cond else "FAIL", name, "" if cond else info)


NOW = 1_800_000_000.0
RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Hackers drain $40M from Foo bridge</title><link>https://a.com/1</link>
<pubDate>Mon, 30 Nov 2026 10:00:00 +0000</pubDate><description>&lt;p&gt;Foo bridge lost &lt;b&gt;$40M&lt;/b&gt;.&lt;/p&gt;</description></item>
<item><title>Bitcoin giá hôm nay - VnExpress</title><link>https://news.google.com/x</link><source url="https://vnexpress.net">VnExpress</source>
<pubDate>Mon, 30 Nov 2026 09:00:00 GMT</pubDate></item>
<item><title></title><link>https://a.com/empty</link></item>
</channel></rss>""".encode()
ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom post</title>
<link href="https://b.com/p"/><updated>2026-11-30T08:00:00Z</updated><summary>Short</summary></entry></feed>"""

r = sources.parse_feed(RSS, "Feed A", "en", now=NOW)
check("RSS: bỏ tin không tiêu đề", len(r) == 2, r)
check("RSS: tóm tắt bỏ HTML", r[0]["summary"] == "Foo bridge lost $40M .", r[0]["summary"])
check("Google News: bỏ đuôi ' - Tên báo', lấy tên báo làm nguồn", r[1]["title"] == "Bitcoin giá hôm nay" and r[1]["source"] == "VnExpress", r[1])
check("RSS: giờ đăng đọc được", abs(r[0]["at"] - datetime(2026, 11, 30, 10, tzinfo=timezone.utc).timestamp()) < 1, r[0]["at"])
a = sources.parse_feed(ATOM, "B", "en", now=NOW)
check("Atom: đọc link + giờ", a and a[0]["link"] == "https://b.com/p" and a[0]["at"] < NOW, a)
check("tin giờ tương lai bị kéo về hiện tại", sources.parse_feed(RSS.replace(b"2026", b"2099"), "A", "en", now=NOW)[0]["at"] == NOW)


def item(title, src, at_h=1, lang="en", feed=None, link=None):
    link = link or f"https://{src.replace(' ', '').lower()}.com/{abs(hash(title)) % 10**8}"
    return {"title": title, "link": link, "source": src, "lang": lang, "at": NOW - at_h * 3600, "summary": "",
            "feed": feed or src, "key": rank.key(link)}


# gom tin trùng
same = [item("Hackers drain $40M from Foo bridge in latest DeFi exploit", "CoinDesk"),
        item("Foo bridge exploit: hackers drain $40 million", "The Block", 2),
        item("Foo Bridge drained for $40M by hackers", "Decrypt", 3)]
other = [item("Bitcoin falls below $60,000 as ETF outflows grow", "Cointelegraph"),
         item("Bitcoin price drops below $60,000 amid weak demand", "Blockworks", 2)]
groups = rank.cluster(same + other)
check("3 bài cùng vụ hack gom thành 1", any(len(g) == 3 for g in groups), [[i["title"] for i in g] for g in groups])
check("2 bài giá BTC khác góc không bị gom vào vụ hack", all(len(g) <= 3 for g in groups) and len(groups) >= 2)
check("bài giá BTC chung chung không tự gom vì chỉ trùng chữ phổ biến",
      not rank.similar(rank.tokens("Bitcoin sellers have the edge below $60,000"), rank.tokens("Bitcoin worst month since 2022 below $60,000")))

# lọc
check("Google News không nhắc crypto bị bỏ", not rank.relevant(item("Black Friday giảm giá mạnh", "Kenh14", feed="Google News VN", lang="vi")))
check("Google News nhắc tiền mã hóa được giữ", rank.relevant(item("Nhà đầu tư tiền mã hóa bán tháo", "VnEconomy", feed="Google News VN", lang="vi")))
check("báo chữ Hàn bị bỏ", not rank.relevant(item("비트코인 하락", "디지털투데이", feed="Google News")))
check("báo crypto chuyên không cần từ khoá", rank.relevant(item("Foo raises $10M", "The Block")))

# coin nóng
trend = [{"symbol": "WLFI", "name": "World Liberty Financial", "id": "wlfi", "change": -30.0},
         {"symbol": "XTEN", "name": "Extended", "id": "x", "change": 50.0},
         {"symbol": "BTC", "name": "Bitcoin", "id": "bitcoin", "change": -2.0},
         {"symbol": "FIGHT", "name": "FIGHT", "id": "fight", "change": 345.7}]
check("bắt mã coin đúng chữ hoa", rank.coin_hits([item("WLFI token plunges", "X")], trend) == ["WLFI"])
check("bắt tên coin nhiều từ", rank.coin_hits([item("World Liberty Financial sees outflows", "X")], trend) == ["WLFI"])
check("không bắt nhầm chữ thường 'Extended' / 'fight'",
      rank.coin_hits([item("Bitcoin Enters Week on Extended Pullback", "X"), item("SEC fight continues", "Y")], trend) == [])
check("không tính BTC là coin nóng", rank.coin_hits([item("BTC drops", "X")], trend) == [])
mv = rank.movers_card(trend, NOW)
check("thẻ coin nóng: chỉ coin chạy >=25%, số lấy nguyên", mv and "FIGHT +345.7%" in mv["title"] and "BTC" not in mv["title"]
      and "WLFI -30.0%" in mv["title"], mv and mv["title"])

# điểm
hack = rank.score(same, trend, NOW)
lone = rank.score([item("Some exchange adds a feature", "Decrypt")], trend, NOW)
check("vụ hack 3 nguồn điểm cao hơn tin 1 nguồn", hack["score"] > lone["score"] * 2, (hack["score"], lone["score"]))
check("vì sao nóng: đếm nguồn + loại tin + giờ", rank.why(hack, NOW).startswith("3 nguồn · vụ hack") and "1 giờ trước" in rank.why(hack, NOW),
      rank.why(hack, NOW))
old = rank.score([dict(i, at=i["at"] - 20 * 3600) for i in same], trend, NOW)
check("tin cũ 20 giờ bị giảm điểm", old["score"] < hack["score"] / 2, (old["score"], hack["score"]))
pred = rank.score([item("Bitcoin price prediction: could BTC hit $100K?", "Some")], trend, NOW)
check("tin dự đoán giá bị trừ điểm", pred["score"] < lone["score"], (pred["score"], lone["score"]))
check("tin giá có nhãn 'price'", rank.score(other[:1], trend, NOW)["price"] and not hack["price"])
check("link ưu tiên báo gốc trước Google News",
      rank.score([item("Foo bridge exploit drains $40M from hackers attack", "Yahoo", feed="Google News"), same[0]], trend, NOW)["links"][0][0] == "CoinDesk")

# chọn Top 5
cards = [{"kind": "news", "price": p, "score": 10 - i, "lang": lang, "keys": [f"k{i}"], "title": f"t{i}", "coins": [], "labels": [],
          "outlets": ["A"], "at": NOW, "links": [("A", "https://a")]}
         for i, (p, lang) in enumerate([(True, "en"), (True, "en"), (False, "en"), (True, "en"), (False, "en"), (False, "en"),
                                        (False, "en"), (False, "vi")])]
top = rank.pick(cards, set())
check("Top 5 chỉ 1 tin kiểu giá", sum(c["price"] for c in top) == 1, [c["title"] for c in top])
check("Top 5 luôn có tin tiếng Việt nếu có", any(c["lang"] == "vi" for c in top) and len(top) == 5, [c["title"] for c in top])
top2 = rank.pick(cards, {k for c in top for k in c["keys"]})
check("lần sau không lặp tin đã gửi", not {c["title"] for c in top} & {c["title"] for c in top2}, [c["title"] for c in top2])

# kênh Telegram
TG = ('<div class="tgme_widget_message_wrap js"><div class="tgme_widget_message" data-post="coin68/27029">'
      '<div class="tgme_widget_message_text js-message_text" dir="auto">🔥 <b>WLFI giảm hơn 50%</b> xuống mức thấp nhất lịch sử<br/>'
      'Dự án bán khối lượng lớn. #WLFI<br/>Chi tiết: <a href="https://coin68.com/wlfi">https://coin68.com/wlfi</a></div>'
      '<time datetime="2026-11-30T11:12:10+00:00"></time></div></div>'
      '<div class="tgme_widget_message_wrap js"><div class="tgme_widget_message" data-post="coin68/27030">'
      '<div class="tgme_widget_message_photo_wrap"></div></div></div>')
tg = sources.parse_tg(TG, "Coin68", "vi", now=NOW)
check("Telegram: dòng đầu làm tiêu đề, bỏ emoji", tg and tg[0]["title"] == "WLFI giảm hơn 50% xuống mức thấp nhất lịch sử", tg)
check("Telegram: link là bài gốc, tóm tắt bỏ hashtag + 'Chi tiết: link'", tg[0]["link"] == "https://coin68.com/wlfi"
      and tg[0]["summary"] == "Dự án bán khối lượng lớn.", tg[0])
check("Telegram: bỏ bài chỉ có ảnh", len(tg) == 1)
for t, want in {"t.me/coin68": "coin68", "https://t.me/s/Coin98Insights": "Coin98Insights", "@wublockchainenglish": "wublockchainenglish",
                "https://t.me/+abcdef": None, "coin68": None, "https://example.com": None}.items():
    check(f"nhận link kênh {t!r}", sources.tg_channel(t) == want, sources.tg_channel(t))
check("có sẵn kênh Coin68 / Upside / Wu Blockchain", {"Coin68", "Upside (Coin98)", "Wu Blockchain"} <= {s["name"] for s in sources.BUILTIN})

# lưu trữ: database tạm, đúng file riêng
tmp = Path(tempfile.mkdtemp()) / "xteam.db"
check("database riêng data/xteam.db, không phải agent.db / guests.db", store.DB.name == "xteam.db")
store.DB = tmp
ANII, MINT, LA = 111, 222, 333


async def db_tests():
    await store.init(sources.BUILTIN, {ANII: ""})
    await store.init(sources.BUILTIN, {ANII: ""})
    check("nguồn có sẵn nạp 1 lần", len(await store.sources()) == len(sources.BUILTIN))
    first = (await store.sources())[0]
    await store.set_source_active(first["id"], False)
    await store.init(sources.BUILTIN, {ANII: ""})
    check("nguồn bị tắt thì khởi động lại vẫn tắt", first["id"] not in {s["id"] for s in await store.sources()})
    sid, existed = await store.add_source({"name": first["name"], "url": first["url"], "lang": "en", "kind": "rss"}, MINT)
    check("thêm lại nguồn đã tắt = bật lại", sid == first["id"] and not existed and (await store.get_source(sid))["active"] == 1)
    check("thêm nguồn đang bật → báo đã có", (await store.add_source({"name": "x", "url": first["url"], "lang": "en", "kind": "rss"}, MINT))[1])
    n1 = await store.add_items(same + other)
    n2 = await store.add_items(same)
    check("lưu tin, không lưu trùng", n1 == 5 and n2 == 0, (n1, n2))
    await store.add_items([dict(item("Very old", "A"), key="old1", at=time.time() - 9 * 86400)])
    check("tin quá 7 ngày bị dọn", all(i["key"] != "old1" for i in await store.recent_items(24 * 30)))
    check("chủ bot luôn được dùng", (await store.get_user(ANII))["status"] == "active")
    check("người lạ /start → chờ duyệt", await store.request_user(MINT, "Mint", "mint") == "new" and
          await store.request_user(MINT, "Mint", "mint") == "pending")
    await store.set_user(MINT, "active", ANII)
    check("duyệt xong là dùng được", [u["id"] for u in await store.users()] == [ANII, MINT])
    await store.set_meta("x", {"a": 1})
    check("meta", await store.get_meta("x") == {"a": 1} and await store.get_meta("nope", 5) == 5)

asyncio.run(db_tests())

# bot: luồng thật với bot Telegram giả
import xteam_bot  # noqa: E402
from types import SimpleNamespace as NS  # noqa: E402

xteam_bot.OWNERS = {ANII}


class FakeBot:
    id = 999

    async def send_chat_action(self, chat_id, action):
        pass

    def __init__(self):
        self.sent, self.edits, self.photos, self.n = [], [], [], 100

    async def send_message(self, chat_id, text, **kw):
        self.n += 1
        self.sent.append((chat_id, text, kw.get("reply_markup")))
        return NS(message_id=self.n)

    async def edit_message_text(self, text, chat_id=None, message_id=None, **kw):
        self.edits.append((chat_id, message_id, text, kw.get("reply_markup")))

    async def delete_message(self, chat_id, message_id):
        pass

    async def send_photo(self, chat_id, photo, caption="", **kw):
        self.photos.append((chat_id, caption))
        return NS(message_id=0)

    async def send_media_group(self, chat_id, media, **kw):
        self.photos.append((chat_id, media[0].caption, len(media)))
        return [NS(message_id=0)]


BOT = FakeBot()


def upd(uid, name, data=None, msg_id=1):
    async def answer(*a, **k): ANS.append(a[0] if a else "")
    async def reply_text(text, **kw): return await BOT.send_message(uid, text, **kw)
    message = NS(text="", chat=NS(id=uid), message_id=msg_id, reply_text=reply_text, reply_to_message=None)
    q = NS(data=data, answer=answer, message=message) if data else None
    return NS(effective_chat=NS(id=uid, type="private"), effective_user=NS(id=uid, first_name=name, username=name.lower()),
              callback_query=q, message=message)


ANS = []
TASKS = []
CTX = NS(bot=BOT, user_data={}, args=[], application=NS(create_task=lambda c: TASKS.append(c)))


async def run_tasks():
    while TASKS:
        await TASKS.pop(0)


def btns(kb):
    return [b.callback_data for row in (kb.inline_keyboard if kb else []) for b in row]


async def bot_tests():
    # người lạ xin dùng → mọi người đang dùng nhận thẻ duyệt
    BOT.sent.clear()
    await xteam_bot.start_cmd(upd(LA, "La"), CTX)
    to = {c for c, t, _ in BOT.sent if "xin dùng bot" in t}
    check("người lạ /start → Anii và Mint đều nhận thẻ duyệt", to == {ANII, MINT}, BOT.sent)
    BOT.sent.clear()
    await xteam_bot.news_cmd(upd(LA, "La"), CTX)
    check("người chưa duyệt gõ lệnh → im lặng", BOT.sent == [])
    await xteam_bot.on_button(upd(MINT, "Mint", f"ua:{LA}"), CTX)
    check("Mint (không phải chủ) cũng duyệt được", (await store.get_user(LA))["status"] == "active")
    check("thẻ duyệt ở cả 2 người được sửa thành đã cho phép", {e[0] for e in BOT.edits if "đã cho phép" in e[2]} == {ANII, MINT}, BOT.edits)
    check("người được duyệt nhận lời chào", any(c == LA and "được duyệt" in t for c, t, _ in BOT.sent))

    # gỡ người: không gỡ được chủ bot
    await xteam_bot.on_button(upd(MINT, "Mint", f"ur:{ANII}"), CTX)
    check("không ai gỡ được chủ bot", (await store.get_user(ANII))["status"] == "active")
    text, kb = xteam_bot.users_view(await store.users(), [], MINT)
    check("danh sách người dùng: chủ bot không có nút gỡ", f"ur:{ANII}" not in btns(kb) and f"ur:{LA}" in btns(kb))
    BOT.sent.clear()
    await xteam_bot.on_button(upd(MINT, "Mint", f"ur:{LA}"), CTX)
    check("Mint gỡ La, Anii được báo 1 dòng", (await store.get_user(LA))["status"] == "removed"
          and [c for c, t, _ in BOT.sent if "đã gỡ" in t] == [ANII])

    # bản tin chung → mọi người cùng nội dung
    BOT.sent.clear(); BOT.edits.clear()
    cards = [hack, rank.score(other[:1], trend, NOW)]
    await xteam_bot.send_brief(BOT, "daily", "Top 5 tin sáng", cards, [ANII, MINT])
    briefs = [(c, t, kb) for c, t, kb in BOT.sent]
    check("bản tin chung gửi Anii + Mint, cùng nội dung", [c for c, _, _ in briefs] == [ANII, MINT] and briefs[0][1] == briefs[1][1])
    bid = int(btns(briefs[0][2])[0].split(":")[1])

    # Mint nhận tin 1 → bản tin của Anii tự sửa, không gửi tin mới cho Anii
    BOT.sent.clear(); ANS.clear()
    await xteam_bot.on_button(upd(MINT, "Mint", f"xc:{bid}:0", msg_id=555), CTX)
    anii_edit = [e for e in BOT.edits if e[0] == ANII]
    check("Mint nhận → bản tin của Anii sửa thành '✓ Mint nhận'", anii_edit and "✓ <b>Mint nhận</b>" in anii_edit[-1][2], BOT.edits)
    check("nút số của tin đã nhận có ✓", "1 ✓" in [b.text for row in anii_edit[-1][3].inline_keyboard for b in row])
    check("bản tin của Mint ghi 'Bạn nhận'", any(e[0] == MINT and "Bạn nhận" in e[2] for e in BOT.edits))
    check("không gửi thông báo mới cho ai khi có người nhận", not [s for s in BOT.sent if s[0] == ANII], BOT.sent)
    check("chi tiết của Mint đổi sang nút Trả lại", any(e[1] == 555 and f"xr:{bid}:0" in btns(e[3]) for e in BOT.edits))

    # Anii bấm nhận tin Mint đã nhận → bị chặn
    ANS.clear()
    await xteam_bot.on_button(upd(ANII, "Anii", f"xc:{bid}:0", msg_id=556), CTX)
    check("tin đã có người nhận: người khác không nhận được", ANS and "Mint đã nhận" in ANS[0] and
          (await store.claims())[hack["sid"]]["user_id"] == MINT, ANS)
    check("tin đã nhận không vào danh sách mới", hack["sid"] not in {c["sid"] for c in await xteam_bot.scout.top(ANII)})

    # Mint trả lại → mở cho người khác
    BOT.edits.clear()
    await xteam_bot.on_button(upd(MINT, "Mint", f"xr:{bid}:0", msg_id=555), CTX)
    check("Mint trả lại → bản tin Anii hết ✓", any(e[0] == ANII and "✓" not in e[2] for e in BOT.edits))
    await xteam_bot.on_button(upd(ANII, "Anii", f"xc:{bid}:0", msg_id=556), CTX)
    check("sau khi trả, Anii nhận được", (await store.claims())[hack["sid"]]["user_id"] == ANII)

    # nguồn: ai được duyệt cũng tắt / bật được
    s0 = (await store.sources())[0]
    await xteam_bot.on_button(upd(MINT, "Mint", f"so:{s0['id']}"), CTX)
    check("Mint tắt được nguồn", not (await store.get_source(s0["id"]))["active"])
    await xteam_bot.on_button(upd(MINT, "Mint", f"sa:{s0['id']}"), CTX)
    check("Mint bật lại được nguồn", (await store.get_source(s0["id"]))["active"])
    text, kb = await xteam_bot.sources_view()
    check("danh sách nguồn gọn: có nút Thêm / Tắt bớt", {"sn", "sf"} <= set(btns(kb)) and "Coin68 (Telegram)" in text, text)

asyncio.run(bot_tests())

VN = timezone(timedelta(hours=7))
xteam_bot.BRIEF_AT = "08:00"
check("08:05 chưa gửi hôm nay → gửi", xteam_bot.brief_due(datetime(2026, 12, 1, 8, 5, tzinfo=VN), "2026-11-30"))
check("07:59 → chưa", not xteam_bot.brief_due(datetime(2026, 12, 1, 7, 59, tzinfo=VN), "2026-11-30"))
check("đã gửi hôm nay → không gửi lại", not xteam_bot.brief_due(datetime(2026, 12, 1, 9, 0, tzinfo=VN), "2026-12-01"))
check("máy tắt tới chiều → bỏ bản tin sáng (không gửi tin cũ)", not xteam_bot.brief_due(datetime(2026, 12, 1, 14, 0, tzinfo=VN), "2026-11-30"))
evil = dict(hack, title="<b>x</b> & y", links=[("A<>", "https://a.com/?q=1&r=<2>")])
t = xteam_bot.brief_text({"id": 1, "title": "Top", "cards": [evil]}, {}, ANII, NOW)
check("tiêu đề / link được escape HTML", "<b>x</b>" not in t and "&lt;b&gt;x&lt;/b&gt; &amp; y" in t, t)
check("chi tiết escape nguồn", "A&lt;&gt;" in xteam_bot.detail({"id": 1, "cards": [evil]}, 0, {}, ANII, NOW)[0])
import re  # noqa: E402
src = Path(xteam_bot.__file__).read_text() + "".join(p.read_text() for p in Path(rank.__file__).parent.glob("*.py"))
check("không import termii / bot chính / bot khách / database của Anii",
      not re.search(r"^\s*(from|import) (termii|bot|guest|core\.db|core\.guestdb)\b|from core import .*\b(db|guestdb)\b|DB_PATH", src, re.M))
check("không có code đăng lên X", not any(s in src for s in ("x_poster", "tweepy", "create_tweet")))

# ---------- chặng 2: đếm ký tự kiểu X, kiểm bài ----------
from xteam import ai  # noqa: E402
check("X đếm chữ Latin = 1", ai.x_len("Bitcoin hits record") == 19)
check("X đếm chữ có dấu tiếng Việt (ạ, ế, ữ) = 2, chữ ă/â/đ/ô/ơ/ư = 1", ai.x_len("ạ") == 2 and ai.x_len("ă") == 1 and ai.x_len("đ") == 1)
check("X đếm emoji = 2, link = 23", ai.x_len("🔥") == 2 and ai.x_len("https://coin68.com/abc-def") == 23)
src_txt = "Strategy bought 1,195 BTC for $71.5M. ETF outflows hit $5.8B in November 2026."
check("con số có trong nguồn → không cảnh báo", ai.check("Strategy mua 1.195 BTC giá 71,5 triệu USD, ETF rút 5,8 tỷ", src_txt, False) == [])
fl = ai.check("Strategy mua 2.000 BTC", src_txt, False)
check("con số không có trong nguồn → cảnh báo", fl and "2000" in fl[0], fl)
check("từ lùa gà → cảnh báo", any("lùa gà" in f for f in ai.check("Kèo thơm, chắc chắn thắng 100x", "", False)))
check("quá 280 ký tự (không Premium) → cảnh báo", any("Dài" in f for f in ai.check("ạ" * 200, "", False)))
check("Premium cho bài dài", not any("Dài" in f for f in ai.check("ạ" * 200, "", True)))
check("luật viết: tiếng Việt không Premium nhắc chữ có dấu tính 2", "count as 2" in ai.length_rule("vi", False))


async def stage2_tests():
    WROTE = []

    async def fake_write(card, lang, premium, mode="new", prev="", src="", instr="", voice="", samples=None, typical=0, who=""):
        WROTE.append((lang, premium, mode, prev))
        return {"text": f"Bài {mode} {lang}", "flags": ["Số không thấy trong nguồn: 99"] if mode == "new" else [], "engine": "fake", "source": ""}

    async def fake_image(story, name):
        p = Path(tempfile.mkdtemp()) / f"{name}.jpg"
        p.write_bytes(b"jpg")
        return p

    async def fake_photos(card, name, limit=4):
        out = []
        for i, src in enumerate(["The Block", "@AshCrypto"]):
            p = Path(tempfile.mkdtemp()) / f"{name}_{i}.jpg"
            p.write_bytes(b"jpg")
            out.append((src, p))
        return out

    real_write, real_img, real_photos = ai.write, xteam_bot.images.make, xteam_bot.photos.candidates
    ai.write, xteam_bot.images.make, xteam_bot.photos.candidates = fake_write, fake_image, fake_photos

    # cài đặt ban đầu: Mint chưa chọn ngôn ngữ → bấm Viết bài thì hỏi trước
    BOT.sent.clear(); TASKS.clear()
    b = await store.get_brief((await store.briefs_with(set(hack["keys"])))[0]["id"])
    bid = b["id"]
    await xteam_bot.on_button(upd(MINT, "Mint", f"xw:{bid}:1"), CTX)
    check("chưa cài ngôn ngữ → hỏi English / Tiếng Việt trước", any(c == MINT and "tiếng gì" in t for c, t, _ in BOT.sent) and not TASKS)
    await xteam_bot.on_button(upd(MINT, "Mint", "sl:vi"), CTX)
    check("chọn ngôn ngữ xong → hỏi Premium", any(c == MINT and "Premium" in t for c, t, _ in BOT.sent))
    await xteam_bot.on_button(upd(MINT, "Mint", "sp:0"), CTX)
    m = await store.get_user(MINT)
    check("lưu ngôn ngữ + Premium", m["lang"] == "vi" and m["premium"] == 0)

    # viết bài: tin 2 (chưa ai nhận) → bấm Viết bài = nhận + viết + ảnh
    BOT.sent.clear(); BOT.edits.clear(); BOT.photos.clear()
    await xteam_bot.on_button(upd(MINT, "Mint", f"xw:{bid}:1"), CTX)
    await run_tasks()
    check("Viết bài: tự nhận tin luôn", (await store.claims())[b["cards"][1]["sid"]]["user_id"] == MINT)
    check("viết theo ngôn ngữ + Premium của người viết", WROTE[-1][:3] == ("vi", False, "new"), WROTE)
    dmsg = [e for e in BOT.edits if e[0] == MINT and "Bài nháp" in e[2]]
    check("bản nháp: khung chép được + số ký tự X + cảnh báo + nguồn", dmsg and "<pre>Bài new vi</pre>" in dmsg[-1][2]
          and "/270 ký tự X" in dmsg[-1][2] and "⚠️ Số không thấy" in dmsg[-1][2] and "Nguồn:" in dmsg[-1][2], dmsg)
    did = int(next(x for x in btns(dmsg[-1][3]) if x.startswith("dp:")).split(":")[1])
    check("có nút Viết lại / Ngắn hơn / → EN / Ảnh gốc / Ảnh AI / Đã đăng",
          {f"dw:{did}:again", f"dw:{did}:shorter", f"dw:{did}:translate", f"di:{did}", f"da:{did}", f"dp:{did}"} == set(btns(dmsg[-1][3])))
    check("viết xong gửi album ảnh gốc để chọn, ghi nguồn từng ảnh", BOT.photos and BOT.photos[0][0] == MINT
          and BOT.photos[0][2] == 2 and "1 The Block · 2 @AshCrypto" in BOT.photos[0][1], BOT.photos)
    BOT.photos.clear(); TASKS.clear()
    await xteam_bot.on_button(upd(MINT, "Mint", f"da:{did}"), CTX)
    await run_tasks()
    check("nút Ảnh AI: vẽ ảnh AI riêng khi cần", BOT.photos and "Ảnh AI" in BOT.photos[-1][1], BOT.photos)
    BOT.photos.clear()

    # viết lại / đổi ngôn ngữ dùng bài trước
    await xteam_bot.on_button(upd(MINT, "Mint", f"dw:{did}:translate"), CTX)
    await run_tasks()
    check("→ EN: viết lại bằng tiếng Anh từ bài trước, không gửi ảnh lại", WROTE[-1] == ("en", False, "translate", "Bài new vi")
          and not BOT.photos, (WROTE[-1], BOT.photos))

    # người khác không bấm được nút bài của Mint
    await xteam_bot.on_button(upd(ANII, "Anii", f"dp:{did}"), CTX)
    check("người khác không đánh dấu bài của Mint", (await store.get_draft(did))["status"] == "draft")
    await xteam_bot.on_button(upd(MINT, "Mint", f"dp:{did}"), CTX)
    check("Đã đăng: ghi lại, bỏ nút", (await store.get_draft(did))["status"] == "posted" and BOT.edits[-1][3] is None)

    # /mine
    text, kb = await xteam_bot.mine_view(await store.get_user(MINT))
    check("/mine: tin đã nhận + trạng thái + lượt viết còn lại", "đã đăng" in text and f"/{xteam_bot.WRITE_CAP} lượt viết" in text, text)

    # hạn mức
    xteam_bot.WRITE_CAP = 2
    ANS.clear(); TASKS.clear()
    await xteam_bot.on_button(upd(MINT, "Mint", f"dw:{did}:again"), CTX)
    check("hết lượt viết trong ngày → báo, không viết", ANS and "đủ 2 lượt" in ANS[-1] and not TASKS, ANS)
    xteam_bot.WRITE_CAP = 15

    # AI các bên đều bận
    async def down(*a, **k): raise ai.Down("bận")
    ai.write = down
    BOT.edits.clear()
    await xteam_bot.do_write(BOT, await store.get_user(MINT), bid, 1)
    check("AI bận → báo dễ hiểu, không lỗi", any("AI đang bận" in e[2] for e in BOT.edits))

    # góp ý: Mint → Anii nhận thẻ Làm / Để sau / Không → Mint được báo
    BOT.sent.clear()
    CTX.user_data.clear()
    await xteam_bot.feedback_cmd(upd(MINT, "Mint"), CTX)
    u2 = upd(MINT, "Mint"); u2.message.text = "Thêm nút dịch tiêu đề sang tiếng Việt"
    await xteam_bot.on_text(u2, CTX)
    card = [(c, t, kb) for c, t, kb in BOT.sent if "Góp ý từ Mint" in t]
    check("góp ý của Mint gửi tới chủ bot (Anii) kèm nút", card and card[0][0] == ANII and len(btns(card[0][2])) == 3, BOT.sent)
    fid = int(btns(card[0][2])[0].split(":")[2])
    BOT.sent.clear()
    await xteam_bot.on_button(upd(MINT, "Mint", f"fb:todo:{fid}"), CTX)
    check("chỉ chủ bot duyệt góp ý", (await store.get_feedback(fid))["status"] == "new")
    await xteam_bot.on_button(upd(ANII, "Anii", f"fb:todo:{fid}"), CTX)
    check("Anii bấm Làm → vào việc cần làm, Mint được báo", (await store.get_feedback(fid))["status"] == "todo"
          and any(c == MINT and "sẽ làm" in t for c, t, _ in BOT.sent), BOT.sent)
    check("Anii tự góp ý → vào thẳng việc cần làm", "việc cần làm" in await xteam_bot.save_feedback(BOT, await store.get_user(ANII), "x")
          and len(await store.feedback_list("todo")) == 2)

    # trang X
    CTX.user_data["await"] = "x_handle"
    u3 = upd(MINT, "Mint"); u3.message.text = "https://x.com/mint_web3?s=21"
    await xteam_bot.on_text(u3, CTX)
    check("đặt trang X từ link", (await store.get_user(MINT))["x_handle"] == "mint_web3")
    TASKS.clear()  # bỏ lượt học giọng thật (test riêng ở dưới)

    # nguồn hỏng lâu → tự tắt + báo chủ bot
    s0 = (await store.sources())[0]

    async def boom(src): raise RuntimeError("down")
    real_fetch = xteam_bot.scout.sources.fetch
    xteam_bot.scout.sources.fetch = boom
    for _ in range(xteam_bot.scout.AUTO_OFF):
        await xteam_bot.scout._one(s0)
    xteam_bot.scout.sources.fetch = real_fetch
    check("lỗi 6 lần liền → tự tạm tắt nguồn", not (await store.get_source(s0["id"]))["active"] and s0["name"] in xteam_bot.scout.OFF_NOTES)
    await store.set_source_active(s0["id"], True)
    xteam_bot.scout.OFF_NOTES.clear()

    ai.write, xteam_bot.images.make, xteam_bot.photos.candidates = real_write, real_img, real_photos

asyncio.run(stage2_tests())
check("lệnh trong menu đều tiếng Anh, có /add", all(re.fullmatch(r"[a-z]+", c) for c, _ in xteam_bot.COMMANDS)
      and {"news", "mine", "settings", "feedback", "add"} <= {c for c, _ in xteam_bot.COMMANDS} and "add" in xteam_bot.HANDLERS)

# Termii đọc tình trạng X Content (chỉ đọc)
from xteam import status  # noqa: E402
snap = status.snapshot(db=store.DB)
check("Termii đọc được: người dùng, nguồn, góp ý", snap["active"] >= 2 and snap["sources_on"] > 0 and snap["fb_todo"] == 2, snap)
try:
    c = __import__("sqlite3").connect(f"file:{store.DB}?mode=ro", uri=True)
    c.execute("DELETE FROM users")
    wrote = True
except Exception:
    wrote = False
check("Termii mở database X Content ở chế độ chỉ đọc", not wrote)
check("snapshot khi chưa có database", status.snapshot(db=Path(tempfile.mkdtemp()) / "none.db") == {})

# ---------- chặng 3: đọc X, tự theo dõi, tự học, tin cực nóng ----------
from xteam import xbrowser, track, learn  # noqa: E402
check("đọc số liệu bài X", xbrowser.stats("14 replies, 30 reposts, 1,200 likes, 5 bookmarks, 10234 views")
      == {"views": 10234, "likes": 1200, "reposts": 30, "replies": 14})
tw = xbrowser.tweet({"href": "/WuBlockchain/status/99", "at": "2026-11-30T16:58:19.000Z", "text": "x", "stats": "704 views", "social": "Pinned"})
check("đọc bài X: link, giờ, ghim", tw["url"] == "https://x.com/WuBlockchain/status/99" and tw["pinned"] and tw["views"] == 704)
check("link X List / trang KOL", sources.x_url("https://x.com/i/lists/123") == "https://x.com/i/lists/123"
      and sources.x_url("twitter.com/coindesk?s=20") == "https://x.com/coindesk" and sources.x_url("https://x.com/home") is None
      and sources.x_url("https://x.com/a/status/1") is None)
TW = [dict(tw, pinned=False, id="1", url="https://x.com/WuBlockchain/status/1", text="Hyperliquid to add Bitfinex as spot oracle source\n\nThe next upgrade adds Bitfinex with weight 1.",
           views=60000),
      dict(tw, pinned=True, id="2", url="https://x.com/WuBlockchain/status/2", text="Pinned: follow us for the latest crypto news every single day"),
      dict(tw, pinned=False, id="3", url="https://x.com/WuBlockchain/status/3", text="Source: https://example.com/abc"),
      dict(tw, pinned=False, id="4", url="https://x.com/WuBlockchain/status/4", text="Bitcoin giảm mạnh, nhà đầu tư Việt Nam bán tháo trên các sàn giao dịch lớn")]
xi = sources.tweets_to_items(TW, "KOL list", now=NOW)
check("bài X thành tin: bỏ bài ghim / bài chỉ ghi nguồn", [i["link"].rsplit("/", 1)[1] for i in xi] == ["1", "4"], xi)
check("tin từ X: tiêu đề dòng đầu, nguồn @tên, lượt xem, đoán tiếng Việt",
      xi[0]["title"].startswith("Hyperliquid to add Bitfinex") and xi[0]["source"] == "@WuBlockchain" and xi[0]["views"] == 60000
      and xi[1]["lang"] == "vi", xi)
viral = rank.score([dict(xi[0], key="v1", at=NOW - 3600)], [], NOW, norms={"@WuBlockchain": 10_000})
plain = rank.score([dict(xi[0], key="v2", views=100, at=NOW - 3600)], [], NOW, norms={"@WuBlockchain": 10_000})
check("bài X lan truyền (≥50k xem, gấp ≥3 lần mức thường) có nhãn + điểm cao hơn",
      "lan truyền trên X" in viral["labels"] and viral["score"] > plain["score"])
guru = rank.score([dict(xi[0], key="v3", source="@WatcherGuru", views=210_000, at=NOW - 3600)], [], NOW, norms={"@WatcherGuru": 200_000})
check("tài khoản bài nào cũng ~200k xem (WatcherGuru): bài thường KHÔNG tính lan truyền", "lan truyền trên X" not in guru["labels"])
check("mức xem thường ngày tính từ các bài gần đây", rank.view_norms([{"source": "@a", "views": v} for v in (10, 20, 30, 1000)]) == {"@a": 25})
check("bài X không nhắc crypto (cổ phiếu, vĩ mô) bị bỏ", not rank.relevant({"title": "Nvidia announces AI expansion in Israel",
      "source": "@WatcherGuru", "feed": "@WatcherGuru", "summary": ""}) and rank.relevant({"title": "JUST IN: Ripple RLUSD stablecoin top 3",
      "source": "@WatcherGuru", "feed": "@WatcherGuru", "summary": ""}))
check("bài X không nhắc crypto nhưng đang lan rất mạnh (tin nóng thế giới) vẫn giữ",
      rank.relevant({"title": "BREAKING: Warren Buffett has died at 96", "source": "@WatcherGuru", "feed": "@WatcherGuru",
                     "summary": "", "views": 2_000_000}, {"@WatcherGuru": 380_000}))

# 02/12/2026: tin Buffett qua đời bị tách lẻ + bài X bị bỏ → không vào bản tin, không báo nóng
NOW_B = NOW
def bx(title, src, h, views=0, feed=None):
    return dict(item(title, src, h, feed=feed), views=views)
buff = [bx("Vì sao Warren Buffett không bao giờ mua Bitcoin?", "Znews", 0.2, feed="Google News VN"),
        bx("Warren Buffett Dies at 96; Once Called Bitcoin a Gambling Token", "Wu Blockchain", 1),
        bx("Warren Buffett đã qua đời ở tuổi 96", "Coin68", 1.1),
        bx("Warren Buffett, billionaire investor and Berkshire icon, dies at 96", "Cointelegraph", 1.5),
        bx("BREAKING: Warren Buffett has passed away at the age of 96.", "@cryptorover", 1.7),
        bx("Warren Buffett, Who Built Berkshire Hathaway, Dies at 96", "The Defiant", 1.8),
        bx("BREAKING: Berkshire Hathaway announces Billionaire Warren Buffett has died at 96.", "@WatcherGuru", 1.9, 2_200_000)]
guru_hist = [bx(f"JUST IN: crypto update {i}", "@WatcherGuru", 5 + i, 380_000) for i in range(4)]
etf = [bx("Bitcoin ETFs see record $6.2B outflows in November", s, 1) for s in ("CoinDesk", "The Block", "Decrypt", "Blockworks")]
cards_b = rank.rank(buff + guru_hist + etf, [], NOW)
top_b = cards_b[0]
check("tin Buffett gom thành 1 nhóm, có bài X, đứng đầu hơn tin dòng tiền ETF",
      "Buffett" in top_b["title"] and len(top_b["outlets"]) >= 6 and "@WatcherGuru" in top_b["outlets"], [(c["title"], c["outlets"]) for c in cards_b[:3]])
check("tiêu đề thẻ là bài tiêu biểu (tin qua đời), không phải bài bình luận mới nhất / dòng đầu bài X",
      "Vì sao" not in top_b["title"] and not top_b["title"].startswith("BREAKING"), top_b["title"])
check("nhãn người đọc quan tâm: lan truyền + tên tuổi lớn", {"lan truyền trên X", "tên tuổi lớn"} <= set(top_b["labels"]), top_b["labels"])
check("tin Buffett đủ điều kiện báo cực nóng", xteam_bot.urgent(top_b, NOW), (top_b["outlets"], top_b["views_x"]))
check("tin số liệu dòng tiền khô bị trừ điểm",
      rank.score(etf, [], NOW)["score"] < rank.score([dict(i, title="Bitcoin ETFs set record listing day") for i in etf], [], NOW)["score"])
check("bài X hô hào câu view (INSANE, 🚀) bị trừ điểm",
      rank.score([bx("INSANE $350B added to US stocks in 5 minutes 🚀", "@x", 1)], [], NOW)["score"]
      < rank.score([bx("$350B added to US stocks in 5 minutes", "@x", 1)], [], NOW)["score"])
check("chữ 'ai' tiếng Việt không bị tính là AI", not any(l == "AI / an ninh" for l, _ in rank.interest([item("Ai sẽ mua Bitcoin tiếp", "A")])))

check("chữ in đậm kiểu 𝗕𝗶𝘁𝗰𝗼𝗶𝗻 đọc thành Bitcoin", rank.fold("𝗕𝗶𝘁𝗰𝗼𝗶𝗻 𝗘𝗧𝗙") == "bitcoin etf")
liked = rank.score(same, trend, NOW, prefs={"label:vụ hack": 0.6})
check("bot tự học: loại tin hay được nhận được cộng điểm", liked["score"] > hack["score"], (liked["score"], hack["score"]))
check("cộng điểm tự học có trần", rank.score(same, trend, NOW, prefs={"label:vụ hack": 9})["score"] - hack["score"] <= rank.PREF_CAP + 0.01)

cards_l = [{"sid": f"s{i}", "kind": "news", "lang": "en", "labels": ["airdrop/testnet"] if i < 5 else ["ETF"],
            "outlets": ["CoinDesk"]} for i in range(10)]
prefs = learn.compute([{"cards": cards_l}], {"s0", "s1", "s2", "s3"}, [])
check("tự học: airdrop hay được nhận → cộng, ETF không ai nhận → trừ", prefs.get("label:airdrop/testnet", 0) > 0 > prefs.get("label:ETF", 0), prefs)
check("tự học: ít dữ liệu thì chưa học", learn.compute([{"cards": cards_l[:2]}], {"s0"}, []) == {} or
      "label:airdrop/testnet" not in learn.compute([{"cards": cards_l[:2]}], {"s0"}, []))
posts_l = [{"user_id": 1, "sid": f"s{i}", "views": v} for i, v in zip(range(4), [100, 100, 900, 950])] + \
          [{"user_id": 1, "sid": "s5", "views": 50}, {"user_id": 1, "sid": "s6", "views": 40}]
pv = learn.compute([{"cards": cards_l}], set(), posts_l)
check("tự học: bài loại nào nhiều lượt xem hơn trung vị → cộng", pv.get("label:airdrop/testnet", 0) > pv.get("label:ETF", 0), pv)

check("ghép bài X với bản nháp theo nội dung", track.best_draft("Strategy mua 1.195 BTC, chi gấp 3 lần để mua lại STRC", NOW,
      [{"id": 1, "text": "Strategy mua 1.195 BTC nhưng chi gấp 3 lần số đó mua lại cổ phiếu STRC", "at": NOW - 3600},
       {"id": 2, "text": "ETF rút ròng kỷ lục tháng 11", "at": NOW - 3600}])["id"] == 1)
check("không ghép bản nháp viết SAU khi đăng", track.best_draft("Strategy mua 1.195 BTC STRC", NOW - 7200,
      [{"id": 1, "text": "Strategy mua 1.195 BTC STRC", "at": NOW}]) is None)


async def stage3_tests():
    # tự theo dõi trang X của Mint: bài giống bản nháp → tự ghép + ghi lượt xem
    mint = await store.get_user(MINT)
    real = "Strategy mua thêm 1.195 BTC nhưng chi gấp ba lần số tiền đó để mua lại cổ phiếu ưu đãi STRC"
    bid = (await store.my_drafts(MINT))[-1]["brief_id"]
    msid = (await store.my_claims(MINT))[0]["sid"]  # tin Mint đã nhận
    did0 = await store.add_draft(MINT, msid, bid, 1, "vi", real, [], "fake")
    await store.add_draft(MINT, msid, bid, 1, "vi", "ETF Bitcoin bị rút ròng kỷ lục trong tháng mười một", [], "fake")
    d0 = await store.get_draft(did0)
    now = time.time() + 5  # bài X đăng sau khi viết nháp
    fake_tweets = [{"id": "t1", "handle": "mint_web3", "url": "https://x.com/mint_web3/status/t1",
                    "text": "Strategy mua thêm 1.195 BTC, nhưng số tiền mua lại cổ phiếu ưu đãi STRC còn gấp ba.",
                    "at": now, "pinned": False, "repost": False, "views": 5400, "likes": 77, "reposts": 3, "replies": 2},
                   {"id": "t2", "handle": "someone", "url": "https://x.com/someone/status/t2", "text": d0["text"],
                    "at": now - 600, "pinned": False, "repost": True, "views": 1, "likes": 0, "reposts": 0, "replies": 0}]

    async def fake_read(url, scrolls=3, wait=60):
        return "Mint", fake_tweets
    real_read = xbrowser.read
    xbrowser.read = fake_read
    n = await track.track_user(mint, now=now)
    p = (await store.posts(MINT))
    check("tự theo dõi: bài của Mint ghép đúng bản nháp, bỏ repost / người khác", n == 1 and len(p) == 1 and p[0]["draft_id"] == d0["id"]
          and p[0]["views"] == 5400, p)
    fake_tweets[0]["views"] = 9000
    n2 = await track.track_user(mint, now=now)
    check("lần sau: không ghép lại, cập nhật lượt xem", n2 == 0 and (await store.posts(MINT))[0]["views"] == 9000)
    text, _ = await xteam_bot.mine_view(mint)
    check("/mine hiện lượt xem bài đã đăng", "9.000 xem · 77 thích" in text, text)

    # nguồn X khi tài khoản clone bị đăng xuất: không tính lỗi, báo chủ bot 1 lần
    async def logged_out(url, scrolls=3, wait=60):
        raise xbrowser.NotLogged()
    xbrowser.read = logged_out
    sid, _ = await store.add_source({"name": "KOL list", "url": "https://x.com/i/lists/1", "lang": "en", "kind": "x"}, ANII)
    await xteam_bot.scout._one(await store.get_source(sid))
    check("bị đăng xuất X: không tính là nguồn lỗi", (await store.get_source(sid))["fails"] == 0 and xteam_bot.scout.X_STATE["logged_out"])
    BOT.sent.clear()
    await xteam_bot.x_logout_note(BOT, True)
    await xteam_bot.x_logout_note(BOT, True)
    check("báo đăng xuất X đúng 1 lần cho chủ bot, chỉ cách đăng nhập lại", [c for c, t, _ in BOT.sent if "đăng xuất" in t] == [ANII]
          and "đăng nhập x content" in BOT.sent[0][1])
    await xteam_bot.x_logout_note(BOT, False)
    check("đăng nhập lại → lần sau báo được nữa", await store.get_meta("x_logout_told") is False)
    xbrowser.read = real_read
    await store.set_source_active(sid, False)
    xteam_bot.scout.X_STATE["logged_out"] = False

    # tin cực nóng: luôn bật cho mọi người, chỉ chuyện lan rất nhanh, đêm gửi im lặng
    t0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone(timedelta(hours=7))).timestamp()
    def mk(n, outlets, first_age, views=0, labels=()):
        return {"kind": "news", "sid": f"u{n}", "keys": [f"uk{n}"], "outlets": [f"o{i}" for i in range(outlets)], "views": views,
                "labels": list(labels), "at": t0 - 60, "first_at": t0 - first_age, "score": 6, "title": f"Tin {n}", "lang": "en",
                "links": [("A", "https://a")], "coins": [], "summary": ""}
    check("6 nguồn trong 1 giờ đầu → cực nóng", xteam_bot.urgent(mk(1, 6, 3600), t0))
    check("6 nguồn nhưng chuyện đã 5 giờ → không (lan chậm)", not xteam_bot.urgent(mk(2, 6, 5 * 3600), t0))
    check("3 nguồn bình thường → không", not xteam_bot.urgent(mk(3, 3, 1800), t0))
    check("bài X 250k xem, gấp 8 lần mức thường, trong 1 giờ → cực nóng", xteam_bot.urgent(dict(mk(4, 1, 3600, views=250_000), views_x=8), t0))
    check("bài X 250k xem nhưng là mức thường của tài khoản → không", not xteam_bot.urgent(dict(mk(6, 1, 3600, views=250_000), views_x=1.2), t0))
    check("vụ hack 3 nguồn trong 1 giờ → cực nóng", xteam_bot.urgent(mk(5, 3, 3600, labels=["vụ hack"]), t0))
    hot = [mk(10 + n, 7, 1800) for n in range(7)] + [mk(99, 2, 600)]
    real_ranked = xteam_bot.scout.ranked

    async def fake_ranked():
        return hot
    xteam_bot.scout.ranked = fake_ranked
    await store.set_meta("alerts", {})
    BOT.sent.clear()
    n = await xteam_bot.alerts(BOT, now=t0)
    to = {c for c, t, _ in BOT.sent if "Tin cực nóng" in t}
    check("gửi mọi người đang dùng (không cần bật), chặn an toàn tối đa 5/ngày", n == 5 and {ANII, MINT} <= to, (n, to))
    check("không gửi lại tin đã gửi", await xteam_bot.alerts(BOT, now=t0 + 60) == 0)
    await store.set_meta("alerts", {})
    calls = []
    real_send = BOT.send_message

    async def spy(chat_id, text, **kw):
        calls.append(kw.get("disable_notification"))
        return await real_send(chat_id, text, **kw)
    BOT.send_message = spy
    night = datetime(2026, 12, 2, 2, 0, tzinfo=timezone(timedelta(hours=7))).timestamp()
    for h in hot:
        h["first_at"], h["at"] = night - 1800, night - 60
    await xteam_bot.alerts(BOT, now=night)
    check("ban đêm vẫn gửi nhưng im lặng (không chuông)", calls and all(calls), calls)
    BOT.send_message = real_send
    xteam_bot.scout.ranked = real_ranked

asyncio.run(stage3_tests())


async def preapprove_tests():
    await store.set_meta("preapproved", ["member_one"])
    BOT.sent.clear()
    await xteam_bot.start_cmd(upd(444, "Member_One"), CTX)
    check("tên @ duyệt sẵn → vào thẳng, chủ bot được báo", (await store.get_user(444))["status"] == "active"
          and any(c == ANII and "duyệt sẵn" in t for c, t, _ in BOT.sent), BOT.sent)
    check("duyệt sẵn chỉ dùng 1 lần", await store.get_meta("preapproved") == [])
    BOT.sent.clear()
    await xteam_bot.start_cmd(upd(555, "Lạ"), CTX)
    check("người khác vẫn phải chờ duyệt", (await store.get_user(555))["status"] == "pending")

asyncio.run(preapprove_tests())


# ---------- chat với AI ----------
from telegram import InlineKeyboardButton as TBtn, InlineKeyboardMarkup as TKb  # noqa: E402


async def chat_tests():
    CHATS, WROTE = [], []

    async def fake_chat(history, message, context=""):
        CHATS.append((list(history), message, context))
        return f"Trả lời: {message}", "agy"

    async def fake_write(card, lang, premium, mode="new", prev="", src="", instr="", voice="", samples=None, typical=0, who=""):
        WROTE.append((mode, prev, instr))
        return {"text": "Bài đã sửa", "flags": [], "engine": "fake", "source": ""}

    async def fake_src(card):
        return "Headline: " + card["title"]

    real = (ai.chat, ai.write, ai.source_text)
    ai.chat, ai.write, ai.source_text = fake_chat, fake_write, fake_src
    CTX.user_data.clear()
    BOT.sent.clear()

    def say(uid, name, text, reply=None):
        u = upd(uid, name)
        u.message.text = text
        u.message.reply_to_message = reply
        return xteam_bot.on_text(u, CTX)

    await say(MINT, "Mint", "testnet là gì vậy?")
    check("nhắn tự do → AI trả lời", BOT.sent and BOT.sent[-1][1] == "Trả lời: testnet là gì vậy?", BOT.sent[-1:])
    check("chat kèm tin nóng hôm nay làm ngữ cảnh", "hot stories" in CHATS[-1][2] or CHATS[-1][2] == "")
    await say(MINT, "Mint", "còn mainnet?")
    check("nhớ câu trước trong cuộc chat", CHATS[-1][0][:1] == [("user", "testnet là gì vậy?")], CHATS[-1][0])
    check("chat ưu tiên Antigravity", ai.CHATTERS[0] == "agy")

    # trả lời vào tin chi tiết → hỏi về tin đó, kèm nguồn
    b = (await store.briefs_with(set(hack["keys"])))[0]
    detail_msg = NS(from_user=NS(id=BOT.id), text="Tin chi tiết", reply_markup=TKb([[TBtn("Nhận", callback_data=f"xc:{b['id']}:0")]]))
    await say(MINT, "Mint", "tin này ảnh hưởng gì?", reply=detail_msg)
    check("trả lời vào tin → AI đọc nguồn của đúng tin đó", "The user is asking about this news story" in CHATS[-1][2]
          and b["cards"][0]["title"] in CHATS[-1][2], CHATS[-1][2][:120])

    # trả lời vào bài nháp → sửa bài theo lời dặn
    did = await store.add_draft(MINT, b["cards"][1]["sid"], b["id"], 1, "vi", "Bài gốc", [], "fake")
    draft_msg = NS(from_user=NS(id=BOT.id), text="Bài nháp", reply_markup=TKb([[TBtn("Viết lại", callback_data=f"dw:{did}:again")]]))
    TASKS.clear()
    await say(MINT, "Mint", "giọng mạnh hơn, bỏ câu cuối", reply=draft_msg)
    await run_tasks()
    check("trả lời vào bài nháp → viết lại theo lời dặn", WROTE and WROTE[-1] == ("edit", "Bài gốc", "giọng mạnh hơn, bỏ câu cuối"), WROTE)
    TASKS.clear()
    await say(ANII, "Anii", "sửa bài này", reply=draft_msg)
    check("không sửa được bài nháp của người khác (thành chat thường)", not TASKS and CHATS[-1][1] == "sửa bài này")

    BOT.sent.clear()
    await say(MINT, "Mint", "x" * 2500)
    check("tin quá dài → nhắc gửi ngắn hơn", "dài quá" in BOT.sent[-1][1])
    await say(MINT, "Mint", "https://x.com/lookonchain")
    check("chỉ dán link → gợi ý thêm nguồn, không tốn lượt AI", "nguồn tin" in BOT.sent[-1][1])
    CTX.user_data.clear()

    xteam_bot.CHAT_CAP = await store.used(MINT, "chat")
    await say(MINT, "Mint", "hỏi nữa")
    check("hết lượt chat trong ngày → báo, không gọi AI", "chat đủ" in BOT.sent[-1][1] and CHATS[-1][1] != "hỏi nữa")
    xteam_bot.CHAT_CAP = 40

    async def down(*a, **k): raise ai.Down("bận")
    ai.chat = down
    await say(ANII, "Anii", "alo")
    check("AI bận → báo dễ hiểu", "AI đang bận" in BOT.sent[-1][1])
    ai.chat, ai.write, ai.source_text = real

asyncio.run(chat_tests())


# ---------- giọng văn riêng học từ trang X ----------
from xteam import voice  # noqa: E402


async def voice_tests():
    posts = [{"handle": "mint_web3", "text": f"Tui thấy kèo testnet số {i} này khá vui nha anh em, ngồi cày thử coi sao 🪐",
              "repost": False, "pinned": False} for i in range(10)]
    posts += [{"handle": "someone", "text": "repost không phải của Mint, dài đủ ba mươi ký tự nha", "repost": True, "pinned": False},
              {"handle": "mint_web3", "text": "ngắn", "repost": False, "pinned": False}]
    check("chỉ học bài của chính chủ, bỏ repost / bài quá ngắn", len(voice.own_posts(posts, "Mint_Web3")) == 10)

    # phân loại: đăng nguyên bản nháp của bot / đã sửa / tự viết
    T0 = time.time()
    drafts = [{"id": 1, "at": T0 - 3600, "text": "Strategy mua thêm 1.195 BTC nhưng chi gấp ba lần số tiền đó để mua lại cổ phiếu ưu đãi STRC."},
              {"id": 2, "at": T0 - 3600, "text": "ETF Bitcoin bị rút ròng kỷ lục 5,8 tỷ USD trong tháng mười một, dòng tiền tổ chức đang chững lại?"}]
    xs = [{"at": T0, "text": "Strategy mua thêm 1.195 BTC nhưng chi gấp ba lần số tiền đó để mua lại cổ phiếu ưu đãi STRC."},
          {"at": T0, "text": "Tui thấy ETF Bitcoin bị rút ròng kỷ lục 5,8 tỷ USD tháng mười một. Tổ chức chững lại thật rồi anh em 🪐"},
          {"at": T0, "text": "Hôm nay ngồi cày testnet mới, giao diện mượt mà phí gas rẻ bất ngờ luôn"}]
    g = voice.classify(xs, drafts)
    check("đăng nguyên bản nháp của bot → không học (tránh tự học từ chính nó)", len(g["bot"]) == 1, g)
    check("bản nháp đã bị chủ sửa → học cả chỗ sửa", len(g["edited"]) == 1 and g["edited"][0]["draft"].startswith("ETF"), g)
    check("bài chủ tự viết → học", len(g["own"]) == 1 and "testnet" in g["own"][0]["text"])

    ASKED = []

    async def fake_read(url, scrolls=3, wait=60):
        return "Mint", [dict(p, id=str(i), url="u", at=time.time(), views=0, likes=0, reposts=0, replies=0) for i, p in enumerate(posts)]

    async def fake_ask(system, prompt, order, avoid="", agy_model=""):
        ASKED.append((system, prompt, order))
        return "Xưng tui, gọi anh em. Câu ngắn, hay kết bằng 🪐.\nCâu mẫu: \"Tui thấy kèo testnet này khá vui\"", "agy"

    real = (xbrowser.read, ai.ask)
    xbrowser.read, ai.ask = fake_read, fake_ask
    mint = dict(await store.get_user(MINT), voice=None, voice_at=0)
    await store.set_user_pref(MINT, voice=None, voice_at=0)
    r = await voice.learn(mint)
    m2 = await store.get_user(MINT)
    check("học giọng văn từ trang X → lưu hồ sơ + bài mẫu thật + độ dài thường ngày", r["status"] == "new" and r["n"] == 10
          and m2["voice"].startswith("Xưng tui") and m2["voice_n"] == 10 and len(voice.samples(m2)[0]) == 6
          and voice.samples(m2)[0][0].startswith("Tui thấy kèo testnet") and voice.samples(m2)[1] > 0, r)
    check("học giọng bằng Antigravity trước", ASKED and ASKED[-1][2][0] == "agy" and "style guide" in ASKED[-1][0])

    few = [dict(p, handle="anii_test") for p in posts[:3]]

    async def few_read(url, scrolls=3, wait=60):
        return "X", [dict(p, id=str(i), url="u", at=time.time(), views=0, likes=0, reposts=0, replies=0) for i, p in enumerate(few)]
    xbrowser.read = few_read
    anii = dict(await store.get_user(ANII), x_handle="anii_test")
    r2 = await voice.learn(anii)
    check("ít hơn 8 bài → chưa học, giọng trung tính", r2["status"] == "few" and r2["n"] == 3 and not (await store.get_user(ANII)).get("voice"))
    xbrowser.read, ai.ask = real

    # viết bài dùng giọng riêng + lời dặn
    await store.set_user_pref(MINT, voice_note="bớt emoji")
    m3 = await store.get_user(MINT)
    w = voice.for_writer(m3)
    check("giọng cho người viết = hồ sơ + lời dặn", "Xưng tui" in w and "bớt emoji" in w)
    await store.set_user_pref(MINT, voice_off=1)
    check("tắt giọng riêng → chỉ còn lời dặn", "Xưng tui" not in voice.for_writer(await store.get_user(MINT)))
    await store.set_user_pref(MINT, voice_off=0)

    SYS = []

    async def spy_ask(system, prompt, order, avoid="", agy_model=""):
        SYS.append(system)
        return ('{"verdict":"ok","text":"bài"}' if "final editor" in system else "bài"), "claude"
    ai.ask = spy_ask
    card0 = (await store.get_brief((await store.my_drafts(MINT))[-1]["brief_id"]))["cards"][0]
    await ai.write(card0, "vi", False, src="Headline: x", voice=w)
    check("khung bình luận chuẩn đứng đầu, giọng riêng chỉ pha nhẹ, luật cứng vẫn giữ",
          SYS[0].startswith("Nhiệm vụ của bạn không phải") and "Light personal touch" in SYS[0] and "Xưng tui" in SYS[0]
          and "Hard rules" in SYS[0] and SYS[0].index("Nhiệm vụ") < SYS[0].index("Light personal touch"))
    check("không bắt chước câu đùa / tiếng lóng từ bài tán gẫu", "Do NOT copy jokes" in SYS[0])
    check("tin không phải crypto: không cố gắn crypto", "do NOT force a crypto angle" in SYS[0])
    check("giọng riêng: emoji ≤2 và phải hợp nghĩa bài, không bê emoji từ bài cũ (🥔 trên tin Trump), giữ câu nhận định",
          "at most 1-2" in SYS[0] and "MEANING of this post" in SYS[0] and "🥔" in SYS[0] and "Opinions, reactions" in SYS[0]
          and "theo nguồn" in SYS[0] and "at most 4" not in SYS[0])
    check("tin tức: giọng chuyên nghiệp, không cợt nhả / chế giễu người lỗ", "NEWS post" in SYS[0] and "clowning" in SYS[0] and "mocking people" in SYS[0])
    check("khâu soát: xoá emoji không hợp nghĩa, hạ giọng cợt nhả", "REMOVE any emoji whose meaning does not" in SYS[1]
          and "jokey or mocking" in SYS[1])
    SYS.clear()
    await ai.write(card0, "vi", True, src="Headline: x", voice=w, samples=["Vừa bú gần 100 củ anh em ạ 👀", "Something is coming 🎁"],
                   typical=180)
    check("bài thật chỉ làm mẫu xưng hô / nhịp câu; Premium viết đủ dài, không bám độ dài bài tán gẫu",
          "only for pronouns and rhythm" in SYS[0] and "Vừa bú gần 100 củ" in SYS[0] and "120-220 words" in SYS[0]
          and "about 180 characters" not in SYS[0])
    check("khâu soát: giữ xưng hô tác giả nhưng bỏ câu đùa", "serious commentary" in SYS[1] and "Remove any crypto link" in SYS[1])
    SYS.clear()
    await ai.write(card0, "vi", False, src="Headline: x")
    check("chưa có giọng riêng → chỉ khung chuẩn", "không phải là viết một bài tổng hợp" in SYS[0] and "Light personal touch" not in SYS[0])
    ai.ask = real[1]

    # cài đặt: xem / sửa / tắt
    text, kb = xteam_bot.settings_view(await store.get_user(MINT))
    check("cài đặt hiện giọng văn + nút Xem / Sửa / trung tính", "học từ 10 bài" in text and {"vv", "ve", "vo:1"} <= set(btns(kb)), text)
    CTX.user_data["await"] = "voice_note"
    u4 = upd(MINT, "Mint"); u4.message.text = "xưng mình, không emoji"
    await xteam_bot.on_text(u4, CTX)
    check("sửa giọng văn bằng lời dặn", (await store.get_user(MINT))["voice_note"] == "xưng mình, không emoji")
    await xteam_bot.on_button(upd(MINT, "Mint", "vo:1"), CTX)
    check("bấm giọng trung tính → tắt giọng riêng", (await store.get_user(MINT))["voice_off"] == 1)
    await xteam_bot.on_button(upd(MINT, "Mint", "vo:0"), CTX)

    now = time.time()
    check("học lại mỗi tuần", voice.due({"x_handle": "a", "voice_at": now - 8 * 86400}, now)
          and not voice.due({"x_handle": "a", "voice_at": now - 86400}, now) and not voice.due({"x_handle": None}, now))

asyncio.run(voice_tests())


async def voice_refresh_tests():
    """Học lại: bỏ bài bot viết, học chỗ chủ sửa, không có gì mới thì giữ hồ sơ cũ."""
    now = time.time()
    await store.set_user_pref(MINT, voice="HỒ SƠ CŨ", voice_at=now - 8 * 86400, voice_off=0)
    d = await store.add_draft(MINT, "sidV", (await store.my_drafts(MINT))[-1]["brief_id"], 0, "vi",
                              "Lookonchain thấy cá voi vừa bán 1.500 BTC sau khi đóng lệnh short, thị trường đang run tay chăng?", [], "fake")
    ASK = []

    async def fake_ask(system, prompt, order, avoid="", agy_model=""):
        ASK.append(prompt)
        return "HỒ SƠ MỚI\nKhi sửa bài nháp của AI, tác giả thường: bỏ câu hỏi cuối", "agy"
    tweets = [{"id": "b1", "handle": "mint_web3", "url": "u", "at": now, "repost": False, "pinned": False, "views": 0, "likes": 0,
               "reposts": 0, "replies": 0,
               "text": "Lookonchain thấy cá voi vừa bán 1.500 BTC sau khi đóng lệnh short, thị trường đang run tay chăng?"}]

    async def read_bot_only(url, scrolls=3, wait=60):
        return "Mint", tweets
    real = (xbrowser.read, ai.ask)
    xbrowser.read, ai.ask = read_bot_only, fake_ask
    r = await voice.learn(await store.get_user(MINT))
    check("tuần này chỉ đăng bài bot viết → không học lại, không tốn lượt AI", r["status"] == "skip" and r["bot"] == 1 and not ASK
          and (await store.get_user(MINT))["voice"] == "HỒ SƠ CŨ", r)
    tweets[0]["text"] = "Lookonchain thấy cá voi vừa bán 1.500 BTC sau khi đóng lệnh short. Tui đọc là chốt lời thôi, không phải hoảng."
    tweets += [dict(tweets[0], id=f"o{i}", text=f"Bài tui tự viết số {i} về testnet mới, phí rẻ mà mượt ghê anh em") for i in range(8)]
    await store.set_user_pref(MINT, voice_at=now - 8 * 86400)
    r = await voice.learn(await store.get_user(MINT), force=True)
    check("có bài tự viết + bài đã sửa → học lại, đưa cả chỗ sửa cho AI", r["status"] == "new" and r["edited"] == 1
          and "EDITS THE AUTHOR MADE" in ASK[-1] and (await store.get_user(MINT))["voice"].startswith("HỒ SƠ MỚI"), r)
    xbrowser.read, ai.ask = real
    await store.set_user_pref(MINT, voice_at=time.time())

asyncio.run(voice_refresh_tests())


async def resume_tests():
    """Bot khởi động lại giữa lúc đang viết: viết tiếp; AI bận: trả lượt."""
    WROTE = []

    async def fake_write(card, lang, premium, mode="new", prev="", src="", instr="", voice="", samples=None, typical=0, who=""):
        WROTE.append(mode)
        return {"text": "Bài viết tiếp", "flags": [], "engine": "fake", "source": ""}
    real = ai.write
    ai.write = fake_write
    b = await store.get_brief((await store.my_drafts(MINT))[-1]["brief_id"])
    used0 = await store.used(MINT, "write")
    await store.use(MINT, "write", 99)
    jid = await store.job_start({"uid": MINT, "bid": b["id"], "idx": 0, "mode": "new", "prev": None, "image": False, "instr": "",
                                 "msg_id": 4242})
    BOT.edits.clear()
    n = await xteam_bot.resume_jobs(BOT)
    await asyncio.sleep(0.05)
    for t in [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]:
        await t
    check("khởi động lại: viết tiếp bài đang dở, sửa đúng tin nhắn cũ", n == 1 and WROTE == ["new"]
          and any(e[1] == 4242 and "Bài viết tiếp" in e[2] for e in BOT.edits), BOT.edits[-2:])
    check("viết xong thì xoá khỏi danh sách đang dở", await store.jobs_pending() == {})
    old = await store.job_start({"uid": MINT, "bid": b["id"], "idx": 0, "mode": "new", "prev": None, "image": False, "instr": "", "msg_id": 7})
    jobs = await store.jobs_pending(); jobs[old]["at"] -= 4 * 3600; await store.set_meta("jobs", jobs)
    before = await store.used(MINT, "write")
    await xteam_bot.resume_jobs(BOT)
    check("việc dở quá 3 giờ → bỏ, trả lượt, báo", await store.jobs_pending() == {} and await store.used(MINT, "write") == before - 1
          and any(e[1] == 7 and "không tính lượt" in e[2] for e in BOT.edits))

    async def down(*a, **k): raise ai.Down("bận")
    ai.write = down
    before = await store.used(MINT, "write")
    await xteam_bot.do_write(BOT, await store.get_user(MINT), b["id"], 0)
    check("AI bận → trả lại lượt viết", await store.used(MINT, "write") == before - 1 and await store.jobs_pending() == {})
    ai.write = real
    check("bot không bỏ tin nhắn đến lúc khởi động lại", "drop_pending_updates=False" in Path(xteam_bot.__file__).read_text())

asyncio.run(resume_tests())

# ảnh gốc
from xteam import photos  # noqa: E402
RSS_IMG = b'''<?xml version="1.0"?><rss xmlns:media="http://search.yahoo.com/mrss/"><channel>
<item><title>Saylor buys more BTC</title><link>https://b.com/1</link><media:content url="https://img.b.com/saylor.jpg" medium="image"/></item>
<item><title>Other</title><link>https://b.com/2</link><enclosure url="https://img.b.com/2.png" type="image/png"/></item>
</channel></rss>'''
ri = sources.parse_feed(RSS_IMG, "B", "en", now=NOW)
check("lấy ảnh trong RSS (media:content / enclosure)", [i["image"] for i in ri] == ["https://img.b.com/saylor.jpg", "https://img.b.com/2.png"])
TGI = TG.replace('<div class="tgme_widget_message_text', '<a class="tgme_widget_message_photo_wrap" style="width:100%;background-image:url(\'https://cdn.tg/p.jpg\')"></a><div class="tgme_widget_message_text', 1)
check("lấy ảnh trong bài Telegram", sources.parse_tg(TGI, "Coin68", "vi", now=NOW)[0]["image"] == "https://cdn.tg/p.jpg")
check("lấy ảnh bài X (bản lớn)", xbrowser.tweet({"href": "/a/status/1", "at": "2026-11-30T16:58:19.000Z",
      "image": "https://pbs.twimg.com/media/x?format=jpg&name=small"})["image"].endswith("name=large"))
check("ảnh trong tin gom từ các nguồn", rank.score([dict(same[0], image="https://i/1.jpg"), dict(same[1], image="")], [], NOW)["images"]
      == [("CoinDesk", "https://i/1.jpg")])
from PIL import Image  # noqa: E402
import io as _io  # noqa: E402
def jpg(w, h):
    b = _io.BytesIO(); Image.new("RGB", (w, h), "gray").save(b, "JPEG"); return b.getvalue()
check("ảnh đủ lớn ngang → dùng được", photos.usable(jpg(1200, 675)) == (1200, 675))
check("ảnh quá nhỏ / quá dọc → bỏ", photos.usable(jpg(300, 200)) is None and photos.usable(jpg(600, 1400)) is None)
check("bỏ logo / ảnh mặc định của trang", photos.LOGO.search("https://wublockchain.xyz/images/about_logo.png"))
check("đọc og:image", photos.OG.search('<meta property="og:image" content="https://cdn.decrypt.co/saylor.png"/>').group(1)
      == "https://cdn.decrypt.co/saylor.png")
check("quá 2 emoji → cảnh báo (nội quy CLAUDE.md)", any("emoji" in f for f in ai.check("😭 a 🥔 b 🔥", "", False))
      and not any("emoji" in f for f in ai.check("tin 🔥", "", False)))
check("học giọng: chỉ ghi thói quen emoji chung, không ghi emoji riêng của 1 chủ đề", "IN GENERAL ONLY" in voice.STYLE
      and "mascot" in voice.STYLE)
check("X bắt xác minh robot (account/access, Just a moment) = bị chặn → báo chủ bot", xbrowser.blocked("https://x.com/account/access", "")
      and xbrowser.blocked("https://x.com/a", "Just a moment...") and not xbrowser.blocked("https://x.com/a", "Anii (@a) / X"))

# dấu ấn cá nhân đếm bằng code (01/12: bot viết "Mint" trong khi Mint xưng "em Mint")
P = lambda t, at=0: {"text": t, "at": at}
mint_posts = [P("Updates lại xíu nha anh em, em Mint vừa thử testnet mới =)))"), P("Hôm nay em Mint ngồi cày airdrop nha anh em"),
              P("Mint đây, anh em ơi tối nay có AMA nha"), P("Just pulled 100 packs, guys… Mint is so lucky"),
              P("Mint is back bros, on chain season"), P("Mint is watching @eldoraglobal closely bros")]
sig = voice.signature(mint_posts, "Mint")
check("dấu ấn: tự xưng tiếng Việt kiểu dùng nhiều nhất = «em Mint»", "Tự xưng khi viết tiếng Việt: «em Mint» ×2" in sig
      and "→ dùng «em Mint»" in sig, sig)
check("dấu ấn: tự xưng tiếng Anh tách riêng («Mint»)", "Tự xưng khi viết tiếng Anh: «Mint»" in sig, sig)
check("dấu ấn: gọi người đọc + từ đệm + kiểu cười", "«anh em»" in sig and "«nha»" in sig, sig)
check("cụm lặp không lấy tên dự án / @tag", "eldoraglobal" not in sig, sig)
picks = voice.pick_samples([P("🚨 THE UNBOUND NFT GIVEAWAY — 5 FCFS SPOTS up for grabs, RT + follow", 5),
                            P("Máy tính đang để không? Kiếm USDT 24/7, đăng ký ngay", 4),
                            P("Updates lại xíu nha anh em đêm đầu tiên là 8h tối thứ 5", 3),
                            P("Always FUD, always hate. But amid all that noise there are loyal ones", 2)])
check("bài mẫu bỏ bài giveaway / quảng cáo kiếm tiền", [p["text"][:7] for p in picks] == ["Updates", "Always "], picks)
u_s = {"voice": "x", "voice_samples": __import__("json").dumps(picks), "voice_len": 100}
check("viết tiếng Việt → bài mẫu tiếng Việt đứng đầu", voice.samples(u_s, "vi")[0][0].startswith("Updates")
      and voice.samples(u_s, "en")[0][0].startswith("Always"))
check("dấu ấn đưa cho người viết, đứng trước hồ sơ", voice.for_writer({"voice": "HỒ SƠ", "voice_sig": "DẤU ẤN"}).startswith("DẤU ẤN"))
check("🔹 / 1️⃣ / ✅ đầu dòng không tính emoji", ai.emoji_count("Tin.\n\n🔹 a\n🔹 b\n1️⃣ c\n✅ d\n\nem Mint theo dõi 👀") == 1
      and ai.emoji_count("😭 đầu dòng\n🔥 nữa") == 2)


# ---------- Mint tự chỉnh bot: tầng 1 (nhắn tự nhiên) + tầng 2 (/fix sửa code) ----------
from xteam import selffix  # noqa: E402


async def selftune_tests():
    TUNED = []

    async def fake_tune(text, lang, note, names):
        TUNED.append(text)
        if "bros" in text:
            return {"kind": "style", "note": "Tin tức: xưng em Mint, gọi anh em, không gọi bros", "say": "Đã chỉnh cách gọi người đọc."}
        if "tắt nguồn" in text:
            return {"kind": "source_off", "source": "Blogtienao", "say": ""}
        if "thêm nút" in text:
            return {"kind": "code", "say": ""}
        return {"kind": "none"}
    real_tune = ai.tune
    ai.tune = fake_tune
    CTX.user_data.clear()
    BOT.sent.clear()

    def say(uid, name, text):
        u = upd(uid, name); u.message.text = text
        return xteam_bot.on_text(u, CTX)

    await store.set_user_pref(MINT, voice_note="bớt emoji")
    await say(MINT, "Mint", "từ giờ bài tin tức đừng gọi bros nha")
    m = await store.get_user(MINT)
    card = BOT.sent[-1]
    check("nhắn 'đừng gọi bros' → tự chỉnh lời dặn giọng văn của chính Mint + nút Hoàn tác",
          m["voice_note"].startswith("Tin tức: xưng em Mint") and "Đã chỉnh" in card[1] and btns(card[2])[0].startswith("uz:"), card)
    await xteam_bot.on_button(upd(MINT, "Mint", btns(card[2])[0]), CTX)
    check("Hoàn tác → trả lời dặn cũ", (await store.get_user(MINT))["voice_note"] == "bớt emoji")

    blog = next(s for s in await store.sources(None) if s["name"] == "Blogtienao")
    await store.set_source_active(blog["id"], True)
    await say(MINT, "Mint", "tắt nguồn blogtienao đi")
    check("nhắn 'tắt nguồn …' → tắt đúng nguồn", not (await store.get_source(blog["id"]))["active"])
    await store.set_source_active(blog["id"], True)

    n0 = len(TUNED)
    await say(MINT, "Mint", "testnet là gì")
    check("câu hỏi thường không gọi bước chỉnh bot (không tốn thêm lượt AI)", len(TUNED) == n0)

    await say(MINT, "Mint", "bot nên thêm nút viết tiếng Anh trong tin chi tiết")
    card = BOT.sent[-1]
    check("yêu cầu cần sửa code → đề nghị cử AI sửa", "cần sửa code" in card[1] and btns(card[2])[0].startswith("fx:go:"), card)
    go = btns(card[2])[0]
    ai.tune = real_tune

    # tầng 2
    PREP, APPLIED, RESTART = [], [], []

    async def fake_prepare(job, request, who, runner=None):
        PREP.append((job, request, who))
        return {"ok": True, "job": job, "said": "Thêm nút EN trong tin chi tiết (xteam_bot.py)", "files": ["xteam_bot.py"],
                "stat": "1 file changed", "tests_ok": True, "tests": "210 test qua"}

    async def fake_apply(job):
        APPLIED.append(job)
        return {"ok": True, "prev": "aaa", "head": "bbb", "tests": "210 test qua"}

    async def fake_rollback(prev, head):
        return {"ok": True, "tests": "ok", "tests_ok": True}
    real = (selffix.prepare, selffix.apply, selffix.rollback, xteam_bot.restart_soon)
    selffix.prepare, selffix.apply, selffix.rollback = fake_prepare, fake_apply, fake_rollback
    xteam_bot.restart_soon = lambda: RESTART.append(1)
    await store.set_meta("fix_day", {}); await store.set_meta("fix_running", None)
    BOT.sent.clear(); BOT.edits.clear(); TASKS.clear()
    await xteam_bot.on_button(upd(MINT, "Mint", go), CTX)
    await run_tasks()
    check("bấm Cử AI sửa → AI sửa trong bản nháp với đúng yêu cầu của Mint", PREP and "thêm nút viết tiếng Anh" in PREP[-1][1]
          and PREP[-1][2] == "Mint")
    ready = [e for e in BOT.edits if "Bản sửa sẵn sàng" in e[2]]
    check("báo bản sửa + test + nút Áp dụng / Xem / Bỏ", ready and {"fx:apply", "fx:diff", "fx:drop"} <=
          {b.rsplit(":", 1)[0] for b in btns(ready[-1][3])}, BOT.edits[-1:])
    job = PREP[-1][0]
    await xteam_bot.on_button(upd(LA, "La", f"fx:apply:{job}"), CTX)
    check("người khác (không phải người yêu cầu / chủ bot) không áp dụng được", not APPLIED)
    BOT.sent.clear()
    await xteam_bot.on_button(upd(MINT, "Mint", f"fx:apply:{job}"), CTX)
    check("Mint tự bấm Áp dụng → gộp + khởi động lại X Content", APPLIED == [job] and RESTART == [1])
    note = [x for x in BOT.sent if x[0] == ANII and "vừa áp dụng sửa code" in x[1]]
    check("Anii được báo (kèm nút Hoàn tác)", note and btns(note[0][2]) == [f"fx:undo:{job}"], BOT.sent)
    await xteam_bot.on_button(upd(ANII, "Anii", f"fx:undo:{job}"), CTX)
    check("Anii bấm Hoàn tác → quay lại + khởi động lại", RESTART == [1, 1] and await store.get_meta(f"fixdone:{job}") is None)

    await store.set_meta("fix_day", {"day": datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d"), "n": selffix.PER_DAY})
    BOT.sent.clear()
    await xteam_bot.start_fix(CTX, await store.get_user(MINT), "thêm gì đó")
    check("hết lượt sửa code trong ngày (cả nhóm) → báo, không chạy", f"đủ {selffix.PER_DAY} lượt" in BOT.sent[-1][1])
    await store.set_meta("fix_day", {})
    await store.set_meta("fix_running", {"job": "x", "at": time.time()})
    await xteam_bot.start_fix(CTX, await store.get_user(MINT), "thêm gì đó")
    check("mỗi lúc chỉ 1 lần sửa code", "Đang có một lần sửa code" in BOT.sent[-1][1])
    await store.set_meta("fix_running", None)
    selffix.prepare, selffix.apply, selffix.rollback, xteam_bot.restart_soon = real

asyncio.run(selftune_tests())


async def selffix_scope_tests():
    import core.selfupdate as su
    real = (su.prepare, su.discard)
    DISC = []

    async def outside(job, prompt, codex=None):
        return {"ok": True, "job": job, "files": ["xteam/ai.py", "termii.py"], "said": "", "stat": "", "tests_ok": True, "tests": ""}

    async def disc(job):
        DISC.append(job)
    su.prepare, su.discard = outside, disc
    r = await selffix.prepare("j1", "x", "Mint")
    check("AI sửa ra ngoài phần X Content (termii.py) → bỏ bản nháp", not r["ok"] and "termii.py" in r["why"] and DISC == ["j1"])
    su.prepare, su.discard = real
    check("phạm vi được sửa: chỉ xteam/, xteam_bot.py, tests/test_xteam.py", selffix.ALLOWED.match("xteam/ai.py")
          and selffix.ALLOWED.match("xteam_bot.py") and selffix.ALLOWED.match("tests/test_xteam.py")
          and not selffix.ALLOWED.match("termii.py") and not selffix.ALLOWED.match("core/db.py") and not selffix.ALLOWED.match("data/x.db"))
    check("lời dặn AI sửa code: không đụng Termii / data / .env, không đăng X, phải có test", all(k in selffix.INSTRUCTIONS for k in
          ("ONLY edit", "data/", ".env", "never post", "tests/test_xteam.py")))

asyncio.run(selffix_scope_tests())
check("prompt chỉnh bot điền được thông tin (không vỡ vì dấu ngoặc JSON)",
      '"kind"' in ai.TUNE.format(lang="vi", note="x", sources="A, B") and "OLD NOTE=x" in ai.TUNE.format(lang="vi", note="x", sources="A"))


async def fix_lifecycle_tests():
    """/fix: xác nhận trước, mỗi việc có trạng thái, gián đoạn thì báo, treo lâu thì nhắc / tự bỏ, AI chat không hứa suông."""
    real_prepare, real_discard = selffix.prepare, selffix.discard

    async def fake_prepare(job, request, who, runner=None):
        return {"ok": True, "job": job, "said": "ok", "files": ["xteam_bot.py"], "stat": "", "tests_ok": True, "tests": "ok"}

    async def fake_discard(job):
        pass
    selffix.prepare, selffix.discard = fake_prepare, fake_discard
    await store.set_meta("fixjobs", {}); await store.set_meta("fix_day", {}); await store.set_meta("fix_running", None)
    CTX.user_data.clear(); BOT.sent.clear(); TASKS.clear()
    u = upd(MINT, "Mint"); CTX.args = ["thêm", "nút", "EN"]
    await xteam_bot.fix_cmd(u, CTX)
    CTX.args = []
    check("/fix <mô tả> → nhắc lại yêu cầu + hỏi xác nhận, CHƯA chạy", "«thêm nút EN»" in BOT.sent[-1][1] and not TASKS
          and btns(BOT.sent[-1][2])[0].startswith("fx:go:"))
    await xteam_bot.on_button(upd(MINT, "Mint", btns(BOT.sent[-1][2])[0]), CTX)
    jobs = await xteam_bot.fix_jobs()
    job = next(iter(jobs))
    check("bấm Cử AI sửa → việc vào sổ với trạng thái 'đang sửa'", jobs[job]["status"] == "running" and jobs[job]["who"] == "Mint")
    TASKS.clear()  # giả như bot khởi động lại trước khi AI sửa xong
    BOT.sent.clear()
    await xteam_bot.fix_resume(BOT)
    check("khởi động lại giữa chừng → báo 'bị gián đoạn' + nút Làm lại / Bỏ (không im lặng)",
          (await xteam_bot.fix_jobs())[job]["status"] == "interrupted" and "gián đoạn" in BOT.sent[-1][1]
          and btns(BOT.sent[-1][2])[0] == f"fx:redo:{job}")
    BOT.sent.clear(); TASKS.clear()
    await xteam_bot.on_button(upd(MINT, "Mint", f"fx:redo:{job}"), CTX)
    await run_tasks()
    ready = [j for j, x in (await xteam_bot.fix_jobs()).items() if x["status"] == "ready"]
    check("Làm lại → AI sửa lại, xong thành 'chờ áp dụng'", len(ready) == 1)
    await xteam_bot.fix_cmd(upd(MINT, "Mint"), CTX)
    check("/fix không kèm gì → hiện việc đang dở kèm nút", "Việc sửa code đang dở" in BOT.sent[-2][1] and "chờ áp dụng" in BOT.sent[-2][1])
    CTX.user_data.clear()
    BOT.sent.clear()
    now = time.time()
    await xteam_bot.fix_tick(BOT, now + 7 * 3600)
    await xteam_bot.fix_tick(BOT, now + 8 * 3600)
    check("chờ áp dụng quá 6 giờ → nhắc đúng 1 lần", len([s for s in BOT.sent if "vẫn đang chờ" in s[1]]) == 1)
    await xteam_bot.fix_tick(BOT, now + 49 * 3600)
    check("quá 2 ngày → tự bỏ + báo", (await xteam_bot.fix_jobs())[ready[0]]["status"] == "dropped" and "tự bỏ" in BOT.sent[-1][1])
    check("giới hạn sửa code nâng lên 10 / ngày", selffix.PER_DAY == 10)
    check("AI chat không được hứa 'em sẽ làm'", "Never say" in ai.CHAT and "em sẽ làm" in ai.CHAT)
    snap = status.snapshot(db=store.DB)
    check("Termii 'X Content sao rồi' thấy các lần sửa code hôm nay", any("Mint: thêm nút EN" in f for f in snap["fixes"]), snap["fixes"])
    selffix.prepare, selffix.discard = real_prepare, real_discard

asyncio.run(fix_lifecycle_tests())


async def about_user_tests():
    """Hỏi 'giọng văn mình đang sao' → AI chat có hồ sơ của chính người hỏi + cách chỉnh."""
    await store.set_user_pref(MINT, voice="Xưng em Mint, gọi anh em", voice_sig="DẤU ẤN: «em Mint»", voice_note="bớt emoji",
                              voice_off=0, lang="vi")
    txt = await xteam_bot.about_user(await store.get_user(MINT))
    check("chat biết hồ sơ giọng văn + dấu ấn + lời dặn + ngôn ngữ của chính người hỏi", "Xưng em Mint" in txt and "«em Mint»" in txt
          and "bớt emoji" in txt and "Tiếng Việt" in txt, txt[:300])
    check("chat biết chỉ đúng cách chỉnh (nhắn tự nhiên / settings / fix)", "/settings" in txt and "/fix" in txt and "never claim" in txt)
    other = await xteam_bot.about_user(await store.get_user(ANII))
    check("không lộ hồ sơ của người khác", "Xưng em Mint" not in other and "bớt emoji" not in other)
    CHATS = []

    async def fake_chat(history, message, context=""):
        CHATS.append(context)
        return "ok", "agy"
    real = ai.chat
    ai.chat = fake_chat
    CTX.user_data.clear()
    u = upd(MINT, "Mint"); u.message.text = "giọng văn mình đang thế nào"
    await xteam_bot.on_text(u, CTX)
    ai.chat = real
    check("tin chat thật được kèm hồ sơ người hỏi", CHATS and "ABOUT THE USER" in CHATS[-1] and "Xưng em Mint" in CHATS[-1])

asyncio.run(about_user_tests())


async def x_retry_tests():
    """Bị X chặn rồi xác minh xong: lượt quét X sau phải thử lại, không 'nhớ bị chặn' mãi tới khi khởi động lại."""
    from xteam import scout as sc
    real_fetch, real_sources = sc.sources.fetch, sc.store.sources
    calls, blocked = [], [True]

    async def fake_fetch(src):
        calls.append(src["name"])
        if src["kind"] == "x" and blocked[0]:
            blocked[0] = False  # chỉ bị chặn lượt đầu (sau đó Anii đã xác minh)
            raise xbrowser.NotLogged()
        return []

    async def fake_sources(active=True):
        return [{"id": 1, "name": "X1", "kind": "x", "url": "u"}, {"id": 2, "name": "X2", "kind": "x", "url": "u2"}]
    sc.sources.fetch, sc.store.sources = fake_fetch, fake_sources
    sc.X_STATE["logged_out"] = False
    await sc.scan(with_x=True)
    first = list(calls)
    calls.clear()
    await sc.scan(with_x=True)
    sc.sources.fetch, sc.store.sources = real_fetch, real_sources
    check("bị chặn → dừng lượt đó (không mở X liên tục)", first == ["X1"], first)
    check("lượt sau thử lại X (không nhớ bị chặn mãi)", calls == ["X1", "X2"] and not sc.X_STATE["logged_out"], calls)

asyncio.run(x_retry_tests())
check("link X chữ hoa / thường là cùng một nguồn", sources.x_url("x.com/WatcherGuru") == sources.x_url("https://x.com/watcherguru")
      and sources.x_url("x.com/i/lists/123") == "https://x.com/i/lists/123")


async def dup_source_test():
    sid1, _ = await store.add_source({"name": "@WatcherGuru", "url": "https://x.com/WatcherGuru", "lang": "en", "kind": "x"}, ANII)
    sid2, existed = await store.add_source({"name": "@watcherguru", "url": "https://x.com/watcherguru", "lang": "en", "kind": "x"}, MINT)
    check("thêm lại cùng tài khoản X khác hoa thường → báo đã có, không tạo bản trùng", sid1 == sid2 and existed)

asyncio.run(dup_source_test())
