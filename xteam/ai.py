"""
Người viết + Người soát của X Content. AI chạy bằng GÓI ĐĂNG KÝ trên Mac (Claude Code, Antigravity, Codex), không khóa API.

Chặn phí giống Termii (core/buddy.py):
- Môi trường chạy lệnh chỉ có PATH/HOME/LANG/TMPDIR/USER: không có khóa API nào.
- Claude: chỉ nhận khi apiKeySource = "none" (đăng nhập bằng gói). Antigravity: không chạy nếu settings chọn modelProvider (khóa API).
  Codex: chỉ khi đăng nhập bằng ChatGPT.
- AI chạy trong thư mục trống ngoài dự án: không thấy code, database hay dữ liệu của ai.
- Bên nào báo hết lượt / chưa đăng nhập thì nghỉ bên đó 3 giờ.

Viết: 1 bài X dạng bình luận có góc nhìn (không tóm tắt khô), paraphrase, chỉ dùng dữ kiện có trong nguồn.
Soát: một AI khác đọc lại toàn bài, so với nguồn, sửa chỗ sai; code kiểm thêm con số, từ cấm, độ dài theo cách X đếm.
"""

import asyncio
import json
import re
import time
import unicodedata
from pathlib import Path
from typing import Optional

from core import buddy
from xteam import sources, store

SANDBOX = Path.home() / "Library" / "Caches" / "xteam_ai_sandbox"
TIMEOUT = 150
REST = 3 * 3600
WRITERS = ["claude", "agy", "codex"]
REVIEWERS = ["agy", "codex", "claude"]
CLAUDE_MODEL = "sonnet"
AGY_MODEL = "gemini-3.8-flash-high"
CHAT_MODEL = "gemini-3.8-flash-medium"   # chat: nhanh hơn
CHATTERS = ["agy", "claude", "codex"]    # chat: Antigravity trước (gói Google), giữ Claude cho viết bài
LIMIT_WORDS = buddy.LIMIT_WORDS

SHORT_MAX = 270      # không có X Premium: 280, chừa chút cho chắc
LONG_MAX = 1800      # có Premium: bài bình luận dài vừa phải (X cho tới 25.000)

# Khung chuẩn cho MỌI bài (Anii chốt 02/12/2026): bình luận có chiều sâu, nghiêm túc để build X; giọng riêng chỉ pha nhẹ ở trên.
VOICE = """Nhiệm vụ của bạn không phải là viết một bài tổng hợp thông tin đơn thuần. Bạn phải biến dữ kiện, sự kiện, bằng chứng
và những quan sát thành một bài bình luận có chiều sâu, có góc nhìn riêng, có lập trường và mang giọng kể tự nhiên của một
người thực sự hiểu vấn đề.
(In English: this is NOT a news summary. Turn the facts, events, evidence and observations in the source into an insightful
commentary post with a clear angle, a stance, and the natural voice of someone who truly understands the topic.)
Structure:
1. Hook: one sharp observation or the single most striking fact (no clickbait, no shouting).
2. What happened: the 2-4 facts that matter, in plain words.
3. Why it matters: context, connect the dots, what it changes or reveals, who is affected.
4. Your stance: a clear, reasoned view (not a prediction of price, not advice).
5. Close with a takeaway or an open question that invites serious discussion.
Tone: serious, credible, intelligent; a dry, lightly witty line is fine, never clowning, never a list of headlines.
If the story is not about crypto, do NOT force a crypto angle. Mention a link to crypto / markets only when the source
itself supports it; a world story that matters on its own is fine as it is."""

PERSONAL = """
Light personal touch (the author is {who}): blend in ONLY a few of their habits below, lightly, without changing the
frame or the serious tone above: how they refer to themselves (use exactly the top self-reference counted in the
"DẤU ẤN CÁ NHÂN" block for the language you write in, e.g. «em Mint»), how they address readers, and their rhythm / line breaks.
Do NOT copy jokes, slang, laughs (=))), memes, teasing, topics or emoji from their casual posts: many of the samples are
casual chit-chat, not news. If anything here conflicts with the frame above or the hard rules, the frame and rules win.

AUTHOR HABITS:
{voice}{samples}"""

RULES = """Hard rules:
- Write ONE post for X (Twitter) in {lang}. Output ONLY the post text: no title, no quotes around it, no notes, no hashtags list.
- Length: {length}
- Paraphrase in your own words. Never copy a sentence or a phrase longer than 6 words from the source.
- Use ONLY facts that appear in the SOURCE below: every number, name, date, amount and claim must be in the source.
  If a detail is not in the source, leave it out. Never guess, never invent, never round numbers differently.
- No financial advice, no price predictions, no promises of profit. Never write "100x", "guaranteed", "to the moon",
  "chắc chắn thắng", "kèo thơm", "x10", or similar hype. No ALL-CAPS sentences.
- Emoji: prefer NONE in a news post; at most 1-2, each one deliberate and matching the MEANING of this post (bullet markers like 🔹 or 1️⃣
  at the start of a line are formatting and do not count). Never reuse an emoji just
  because it appears in the author's old posts or style guide (e.g. a 🥔 from a post about a potato-themed project has
  nothing to do with a Trump story). At most 1 hashtag (prefer none). No links (the source link is added separately).
- This is a NEWS post: keep the tone professional and measured. A sharp or lightly witty observation is fine, but no
  clowning, no crying/laughing emoji about the news, no mocking people's losses, lawsuits or misfortune. The author's
  pronouns and rhythm stay; jokey personal habits from their casual posts do not carry over to news.
- Never write meta phrases like "according to the source / headline / article", "theo nguồn", "theo tiêu đề": write as someone
  who simply knows the news.
- Opinions, reactions and jokes in the author's voice are welcome and need no source; only FACTS must come from the source.
- Short lines with line breaks so it reads well on a phone."""

REVIEW = """You are the final editor of an X post written from a news source. Check the DRAFT against the SOURCE:
1. Every number, name, date, amount and claim in the draft must be supported by the source. Remove or correct anything that is not.
2. Any sentence copied (6+ words in a row) from the source must be rephrased.
3. Remove financial advice, price predictions, profit promises, ALL-CAPS shouting, and meta phrases like
   "theo nguồn / theo tiêu đề / according to the source". Keep at most 2 emoji and REMOVE any emoji whose meaning does not
   fit this story (e.g. 🥔 or 😭 on a business / legal / market story). Tone it down if it is jokey or mocking about the news.
4. Keep opinions and reactions (they need no source; only factual claims do). Remove any crypto link the source does not support. Keep the angle, voice, language ({lang})
   and length limit ({length}). Do not make it blander than needed.{voice}
Reply with JSON only: {{"verdict": "ok" or "fixed", "text": "<final post>", "notes": ["<short note per change, in Vietnamese>"]}}"""

BANNED = re.compile(r"\b(100x|x100|x10|10x|guarantee[sd]?|to the moon|chac chan (thang|lai)|keo thom|doc quyen|bao loi nhuan|"
                    r"all in|financial freedom)\b")


class Down(Exception):
    pass


# ---------- đếm ký tự như X ----------

def x_len(text: str) -> int:
    """Độ dài theo cách X đếm (twitter-text v3): chữ Latin cơ bản tính 1; chữ có dấu tiếng Việt (ạ, ế, ữ…: U+1E00–1EFF),
    chữ CJK, emoji tính 2; link tính 23."""
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"https?://\S+", "x" * 23, text)
    n = 0
    for ch in text:
        cp = ord(ch)
        light = cp <= 0x10FF or 0x2000 <= cp <= 0x200D or 0x2010 <= cp <= 0x201F or 0x2032 <= cp <= 0x2037
        n += 1 if light else 2
    return n


def limit(premium: bool) -> int:
    return LONG_MAX if premium else SHORT_MAX


def length_rule(lang: str, premium: bool, typical: int = 0) -> str:
    # không còn bám độ dài bài thường ngày của chính chủ (bài tán gẫu ngắn làm bài tin bị cụt, Anii chốt 02/12/2026)
    if premium:
        return "around 120-220 words (the account has X Premium, long posts are allowed)."
    if lang == "vi":
        return ("at most 270 characters as X counts them. Vietnamese letters with diacritics count as 2, so keep it to about "
                "160 Vietnamese letters: 2-4 short lines.")
    return "at most 270 characters: 2-4 short lines."


# ---------- kiểm bằng code ----------

def _digits(text: str) -> set[str]:
    out = set()
    for m in re.finditer(r"\d[\d.,]*", text):
        d = re.sub(r"\D", "", m.group())
        if len(d) >= 2:
            out.add(d.lstrip("0") or "0")
    return out


def fold(text: str) -> str:
    text = unicodedata.normalize("NFD", (text or "").replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn").lower()


EMOJI = re.compile(r"(?:[\U0001F1E6-\U0001F1FF]{2}|[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2B55\u2190-\u21FF\u2300-\u23FF]"
                   r"(?:\uFE0F|\u200D[\U0001F300-\U0001FAFF\u2600-\u27BF]\uFE0F?|[\U0001F3FB-\U0001F3FF])*)")
EMOJI_MAX = 2  # CLAUDE.md mục 4: 1-2 emoji có chủ ý


# ký hiệu hay dùng làm gạch đầu dòng: 🔹🔸🔷🔶 ▪️▫️◾◽◼️◻️ • ✅☑️✔️ ➡️👉 📌📍 🔺🔻 ⭐ ➖ và số 1️⃣…🔟
BULLET = re.compile(r"^\s*(?:[\U0001F539\U0001F538\U0001F537\U0001F536\u25AA\u25AB\u25FE\u25FD\u25FC\u25FB\u2022\u2705"
                    r"\u2611\u2714\u27A1\U0001F449\U0001F4CC\U0001F4CD\U0001F53A\U0001F53B\u2B50\u2796]\uFE0F?"
                    r"|\d\uFE0F?\u20E3|\U0001F51F)\s", re.M)


def emoji_count(text: str) -> int:
    """Số emoji, KHÔNG tính emoji làm gạch đầu dòng (🔹 / 1️⃣ / ✅ đứng đầu dòng): đó là cách trình bày, không phải cảm xúc."""
    return len(EMOJI.findall(BULLET.sub("", text)))


def check(text: str, source: str, premium: bool) -> list[str]:
    """Những điểm người đăng nên xem lại (rỗng = ổn)."""
    flags = []
    src = _digits(source)
    loose = {d.rstrip("0") for d in src}  # 5.8 tỷ ↔ 5,80 / 5800
    missing = [d for d in sorted(_digits(text)) if d not in src and d.rstrip("0") not in loose]
    if missing:
        flags.append("Số không thấy trong nguồn: " + ", ".join(missing[:5]) + " (kiểm lại trước khi đăng)")
    if BANNED.search(fold(text)):
        flags.append("Có từ ngữ kiểu lùa gà / hô hào")
    if emoji_count(text) > EMOJI_MAX:
        flags.append(f"Có {emoji_count(text)} emoji, nội quy tối đa {EMOJI_MAX}: bớt cho gọn")
    n, cap = x_len(text), limit(premium)
    if n > cap:
        flags.append(f"Dài {n}/{cap} ký tự theo cách X đếm")
    return flags


# ---------- nguồn để viết ----------

async def source_text(card: dict) -> str:
    """Nội dung để viết: bài gốc (đọc trang báo nếu được) + tiêu đề các báo cùng đưa tin + tóm tắt RSS / Telegram."""
    parts = [f"Headline: {card['title']}"]
    if card.get("vi_title"):
        parts.append(f"Vietnamese headline: {card['vi_title']}")
    if card.get("summary"):
        parts.append(f"Summary: {card['summary']}")
    parts.append("Covered by: " + ", ".join(card.get("outlets", [])))
    body = ""
    for _, link in card.get("links", []):
        if "news.google.com" in link or "t.me/" in link or "coingecko.com" in link:
            continue
        try:
            r = await sources.http().get(link)
            if r.status_code == 200 and len(r.content) < sources.MAX_BYTES:
                html = re.sub(r"(?is)<(script|style|nav|footer|header|aside)\b.*?</\1>", " ", r.text)
                paras = [sources.clean(p) for p in re.findall(r"(?is)<p\b[^>]*>(.*?)</p>", html)]
                body = "\n".join(p for p in paras if len(p) > 40)[:6000]
                if len(body) > 300:
                    break
        except Exception:
            continue
    if body:
        parts.append("Article text:\n" + body)
    return "\n".join(parts)


# ---------- gọi AI ----------

def _env() -> dict:
    return buddy.clean_env()


async def _run(args: list[str], stdin: str = "", timeout: float = TIMEOUT) -> tuple[int, str, str]:
    SANDBOX.mkdir(parents=True, exist_ok=True)
    p = await asyncio.create_subprocess_exec(*args, cwd=str(SANDBOX), env=_env(), stdin=asyncio.subprocess.PIPE,
                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(p.communicate(stdin.encode()), timeout)
    except asyncio.TimeoutError:
        p.kill()
        await p.wait()
        return -9, "", "timeout"
    return p.returncode, out.decode(errors="replace"), err.decode(errors="replace")


async def _claude(system: str, prompt: str) -> str:
    code, out, err = await _run(["claude", "-p", "--model", CLAUDE_MODEL, "--tools", "", "--strict-mcp-config",
                                 "--setting-sources", "", "--no-session-persistence", "--system-prompt", system,
                                 "--output-format", "stream-json", "--verbose"], stdin=prompt)
    src, result, bad = None, "", True
    for line in out.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "system" and d.get("subtype") == "init":
            src = d.get("apiKeySource")
        elif d.get("type") == "result":
            result, bad = (d.get("result") or "").strip(), bool(d.get("is_error"))
    if src != "none":
        raise Down("claude dùng khóa API, bỏ qua")
    if bad or not result:
        raise Down("claude: " + ("hết lượt" if LIMIT_WORDS.search(result + out[-300:] + err) else "lỗi"))
    return result


def agy_ok() -> bool:
    try:
        cfg = json.loads(buddy.AGY_SETTINGS.read_text()) if buddy.AGY_SETTINGS.exists() else {}
    except ValueError:
        return False
    return not cfg.get("modelProvider")  # có modelProvider = chạy bằng khóa API: không dùng


async def _agy(system: str, prompt: str, model: str = "") -> str:
    if not agy_ok():
        raise Down("antigravity cài chạy bằng khóa API, bỏ qua")
    code, out, err = await _run(["agy", "-p", system + "\n\n" + prompt, "--model", model or AGY_MODEL, "--output-format", "json",
                                 "--print-timeout", f"{TIMEOUT - 10}s", "--sandbox", "--disable-slash-commands"])
    try:
        d = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
    except ValueError:
        d = {}
    text = (d.get("response") or "").strip()
    if code != 0 or d.get("status") != "SUCCESS" or not text:
        raise Down("antigravity: " + ("hết lượt" if LIMIT_WORDS.search(out[-300:] + err) else "lỗi"))
    return text


async def _codex(system: str, prompt: str) -> str:
    code, out, err = await _run(["codex", "login", "status"])
    if code != 0 or "chatgpt" not in (out + err).lower() or "api key" in (out + err).lower():
        raise Down("codex chưa đăng nhập bằng ChatGPT")
    outfile = SANDBOX / f"codex_{time.time_ns()}.txt"
    code, out, err = await _run(["codex", "exec", "--ignore-user-config", "--skip-git-repo-check", "--ephemeral",
                                 "--sandbox", "read-only", "-C", str(SANDBOX), "--color", "never", "-o", str(outfile),
                                 system + "\n\n" + prompt])
    text = outfile.read_text(errors="replace").strip() if outfile.exists() else ""
    outfile.unlink(missing_ok=True)
    if code != 0 or not text:
        raise Down("codex: " + ("hết lượt" if LIMIT_WORDS.search(out + err) else "lỗi"))
    return text


ENGINES = {"claude": _claude, "agy": _agy, "codex": _codex}


async def ask(system: str, prompt: str, order: list[str], avoid: str = "", agy_model: str = "") -> tuple[str, str]:
    """Thử từng bên (bỏ bên đang nghỉ; bên `avoid` để cuối). Trả (câu trả lời, tên bên)."""
    rest = await store.get_meta("ai_rest", {}) or {}
    names = [n for n in order if n != avoid] + ([avoid] if avoid in order else [])
    why = []
    for n in names:
        if rest.get(n, 0) > time.time():
            continue
        try:
            if n == "agy":
                return await _agy(system, prompt, agy_model), n
            return await ENGINES[n](system, prompt), n
        except Down as e:
            why.append(str(e))
            if "hết lượt" in str(e) or "đăng nhập" in str(e) or "khóa API" in str(e):
                rest[n] = time.time() + REST
                await store.set_meta("ai_rest", rest)
    raise Down("; ".join(why) or "các bên AI đang nghỉ")


def _clean_post(text: str) -> str:
    text = text.strip().strip('"').strip("“”").strip()
    text = re.sub(r"^(here'?s|đây là)[^\n]*:\s*\n", "", text, flags=re.I)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


async def write(card: dict, lang: str, premium: bool, mode: str = "new", prev: str = "", src: str = "", instr: str = "",
                voice: str = "", samples: Optional[list] = None, typical: int = 0, who: str = "") -> dict:
    """Viết (mode: new / again / shorter / translate / edit) rồi soát. edit: sửa bài trước theo lời dặn `instr`.
    Trả {text, flags, engine, source}."""
    language = "Vietnamese" if lang == "vi" else "English"
    src = src or await source_text(card)
    ex = ("\n\nA FEW REAL POSTS (only for pronouns and rhythm):\n" + "\n---\n".join(s[:400] for s in (samples or [])[:3])) \
        if samples else ""
    # khung bình luận chuẩn luôn đứng đầu; giọng riêng học từ X chỉ là vài nét pha thêm
    head = VOICE + (PERSONAL.format(who=who or "the account owner", voice=voice, samples=ex) if voice else "")
    length = length_rule(lang, premium, typical if voice else 0)
    system = head + "\n\n" + RULES.format(lang=language, length=length)
    task = {"new": "Write the post.",
            "again": f"Write a DIFFERENT post with a different angle or hook than this one:\n{prev}",
            "shorter": f"Rewrite this post noticeably shorter, keep the angle:\n{prev}",
            "translate": f"Rewrite this post in {language}, natural for native readers (not a literal translation):\n{prev}",
            "edit": f"Revise this post following the author's instruction (still obey every hard rule, facts only from SOURCE).\n"
                    f"Instruction: {instr}\n\nPOST:\n{prev}"}[mode]
    draft, engine = await ask(system, f"SOURCE:\n{src}\n\nTASK: {task}", WRITERS)
    draft = _clean_post(draft)
    notes, final = [], draft
    try:
        vcheck = ("\n5. Keep the author's self-reference and way of addressing readers from these habits, but the post must stay a "
                  "serious commentary (remove jokes, slang or teasing copied from casual posts):\n" + voice) if voice else ""
        raw, _ = await ask(REVIEW.format(lang=language, length=length, voice=vcheck),
                           f"SOURCE:\n{src}\n\nDRAFT:\n{draft}", REVIEWERS, avoid=engine)
        m = re.search(r"\{.*\}", raw, re.S)
        d = json.loads(m.group()) if m else {}
        if d.get("text"):
            final = _clean_post(d["text"])
            notes = [str(n) for n in d.get("notes", [])][:3] if d.get("verdict") == "fixed" else []
    except (Down, ValueError):
        notes = ["Chưa soát lại được bằng AI thứ hai (các bên đang bận), đọc kỹ trước khi đăng"]
    return {"text": final, "flags": notes + check(final, src, premium), "engine": engine, "source": src}


# ---------- chat tự do ----------

CHAT = """You are the AI assistant inside "X Content", a Telegram bot used by a small Vietnamese team that is building their
X (Twitter) accounts around crypto / Web3 news. Chat naturally like a smart colleague.
- Reply in the language the user writes in (usually Vietnamese). Be concise and easy to read on a phone: short paragraphs,
  plain text, no markdown headings or tables.
- You can help with anything, especially: understanding news and concepts, finding an angle for a post, editing text,
  X growth ideas, Web3 / airdrop / testnet questions.
- Never invent facts, numbers, prices, dates or news. Your knowledge may be outdated and you cannot browse the web:
  for anything recent, rely only on the CONTEXT given; if it is not there, say you are not sure ("chưa rõ").
- No financial advice, no price predictions, no promises of profit, no "100x" hype.
- You never post, like or reply on X yourself; the team posts manually.
- You CANNOT change settings, sources or the bot's code from this chat. Never say "em sẽ làm / để em sửa / em ghi nhận rồi".
  If the user wants the bot to behave differently, tell them: say it plainly as a request (the bot then asks to apply it), or
  use /fix <mô tả> for new features. Only describe what actually exists."""


async def chat(history: list[tuple[str, str]], message: str, context: str = "") -> tuple[str, str]:
    """Một lượt chat. history: [(user|bot, text)] gần nhất. Trả (câu trả lời, tên bên AI)."""
    lines = [f"CONTEXT:\n{context}"] if context else []
    if history:
        lines.append("CONVERSATION SO FAR:\n" + "\n".join(("User: " if r == "user" else "You: ") + t for r, t in history[-10:]))
    lines.append(f"User: {message}\nYou:")
    text, engine = await ask(CHAT, "\n\n".join(lines), CHATTERS, agy_model=CHAT_MODEL)
    return text.strip(), engine


# ---------- người dùng nhắn để chỉnh bot (không cần code) ----------

TUNE_HINT = re.compile(r"(?i)\b(đừng|bớt|thêm|ngắn hơn|dài hơn|gọn hơn|viết (ngắn|dài|gọn)|từ giờ|từ nay|lần sau|sau này|mỗi lần|"
                       r"tắt nguồn|bật nguồn|bỏ nguồn|thêm nguồn|xưng|gọi người đọc|emoji|icon|giọng|tiếng (anh|việt)|sửa bot|"
                       r"bot (nên|phải|cần|đừng)|(thêm|làm|có) (nút|chức năng|lệnh|tính năng)|đổi giờ|chỉnh)\b")

TUNE = """You are the settings brain of "X Content", a Telegram bot that drafts X posts for a small team.
A user sent a message. Decide whether it asks to CHANGE HOW THE BOT WORKS for them, and how.
Reply with JSON only:
{{"kind": "none" | "style" | "lang" | "source_off" | "source_on" | "source_add" | "code",
 "note": "<style only: the user's NEW full style instructions in Vietnamese, merging OLD NOTE with this request, max 400 chars>",
 "lang": "en" | "vi", "source": "<source name or link>", "say": "<one short Vietnamese sentence confirming what will change>"}}
Kinds:
- style: how drafts should be written (pronouns, emoji, length, tone, words to use or avoid, structure).
- lang: the language drafts should be written in.
- source_off / source_on / source_add: turn a news source off / on / add a new one (needs a link).
- code: anything else about the bot's behaviour that needs a code change (new buttons, commands, schedules, how news is picked…).
- none: a normal question or chat, not a change request.
CURRENT: language={lang}; OLD NOTE={note}; SOURCES={sources}"""


async def tune(text: str, lang: str, note: str, source_names: list[str]) -> dict:
    """Hiểu tin nhắn "chỉnh bot". Trả {kind, note, lang, source, say}; kind none nếu chỉ là chat."""
    raw, _ = await ask(TUNE.format(lang=lang or "?", note=note or "(none)", sources=", ".join(source_names[:40])),
                       f"USER MESSAGE: {text}", CHATTERS, agy_model=CHAT_MODEL)
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        d = json.loads(m.group()) if m else {}
    except ValueError:
        d = {}
    if d.get("kind") not in ("style", "lang", "source_off", "source_on", "source_add", "code"):
        return {"kind": "none"}
    return d
