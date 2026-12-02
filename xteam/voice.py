"""
Giọng văn riêng của từng người: đọc các bài người đó đã đăng trên X (tài khoản clone, chỉ đọc), nhờ AI (Antigravity trước)
tóm thành "hồ sơ giọng văn" ngắn + vài câu mẫu, rồi bot viết bài nháp theo giọng đó.

- Chỉ học từ bài của chính chủ: bỏ repost, bài ghim, bài quá ngắn.
- KHÔNG học từ bài đăng nguyên văn bản nháp của bot (bot tự học từ chính nó sẽ trôi dần về giọng AI).
  Học từ bài chủ tự viết + bài chủ đã sửa từ bản nháp (kèm "chủ hay sửa gì": tín hiệu quý nhất).
- Ít hơn MIN_POSTS bài dùng được thì chưa học (giọng trung tính).
- Mỗi tuần chỉ kiểm tra: có ≥NEW_MIN bài tự viết / đã sửa mới thì học lại, không thì giữ hồ sơ cũ (không tốn lượt AI).
- Người dùng xem / bổ sung (voice_note) / tắt (voice_off) trong /settings.
"""

import difflib
import json
import re
import time
from typing import Optional

from xteam import ai, store, track, xbrowser

MIN_POSTS = 8      # bài dùng được (tự viết / đã sửa) tối thiểu để học lần đầu
MAX_POSTS = 40
REFRESH = 7 * 86400  # mỗi tuần KIỂM TRA; chỉ học lại khi có đủ bài mới
NEW_MIN = 3        # bài tự viết / đã sửa mới tối thiểu để học lại
SAME = 0.9         # bài trên X giống bản nháp của bot từ chừng này trở lên = bot viết, không học

STYLE = """Analyze the writing style of this X (Twitter) account from its own posts below. Write a concise style guide
IN VIETNAMESE (at most 170 words) that another writer can follow to sound like this person. Cover:
- language(s) and how they mix them; sentence length and line breaks;
- how posts open (hook style) and how they end;
- how the author refers to themself and the reader (tui / mình / tôi / anh em / I / we…);
- tone (serious, witty, sarcastic, dreamy, hype…), slang and abbreviations, hashtag habits;
- emoji habits IN GENERAL ONLY (how many per post, what kind of feeling, where they go). Do NOT list specific emoji that
  belong to one post's topic (a project mascot, a meme of the day), they must not be reused on other topics;
- typical structure of a post.
Then add a line "Câu mẫu:" followed by 3 short representative lines copied from the posts (max 20 words each).
If EDITS are given, finish with a line "Khi sửa bài nháp của AI, tác giả thường:" and 2-4 short points about what they change
(these edits matter most: they show where the author wants to sound different from the AI).
Describe only; do not judge or give advice. Output only the style guide."""


def own_posts(tweets: list[dict], handle: str) -> list[dict]:
    """Bài của chính chủ có chữ: [{text, at}]. Bỏ repost, bài ghim, bài quá ngắn."""
    out = []
    for t in tweets:
        text = re.sub(r"https?://\S+", "", t.get("text") or "").strip()
        if t["handle"].lower() != handle.lower() or t.get("repost") or t.get("pinned") or len(text) < 30:
            continue
        out.append({"text": text, "at": t.get("at") or 0})
    return out[:MAX_POSTS]


def similarity(a: str, b: str) -> float:
    norm = lambda x: re.sub(r"\s+", " ", (x or "").lower()).strip()
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def classify(posts: list[dict], drafts: list[dict]) -> dict:
    """Chia bài trên X thành: bot (đăng gần nguyên bản nháp của bot → KHÔNG học, tránh bot tự học từ chính nó),
    edited (từ bản nháp nhưng chủ đã sửa → học cả bài lẫn chỗ sửa), own (chủ tự viết → học)."""
    out = {"bot": [], "edited": [], "own": []}
    for p in posts:
        d = track.best_draft(p["text"], p["at"], drafts)
        if not d:
            out["own"].append(p)
        elif similarity(p["text"], d["text"]) >= SAME:
            out["bot"].append(p)
        else:
            out["edited"].append(dict(p, draft=d["text"]))
    return out


async def learn(u: dict, force: bool = False) -> dict:
    """Học (lại) giọng văn từ trang X. Trả {status: new | skip | few | none, profile, n (bài dùng được), bot, edited}.
    - skip: đã có hồ sơ và chưa có ≥NEW_MIN bài tự viết / đã sửa mới → giữ hồ sơ cũ, không tốn lượt AI (force=True: vẫn học).
    - few: chưa đủ MIN_POSTS bài dùng được (giữ hồ sơ cũ nếu có).
    NotLogged nếu tài khoản clone bị đăng xuất; ai.Down nếu các bên AI đều bận."""
    if not u.get("x_handle"):
        return {"status": "none", "profile": None, "n": 0, "bot": 0, "edited": 0}
    now = time.time()
    _, tweets = await xbrowser.read(f"https://x.com/{u['x_handle']}", scrolls=8)  # ~40 bài: đủ để đếm dấu ấn
    groups = classify(own_posts(tweets, u["x_handle"]), await store.my_drafts(u["id"], hours=60 * 24))
    useful = groups["own"] + groups["edited"]
    old = u.get("voice")
    res = {"profile": old, "n": len(useful), "bot": len(groups["bot"]), "edited": len(groups["edited"])}
    fresh = [p for p in useful if p["at"] > (u.get("voice_at") or 0)]
    if old and not force and len(fresh) < NEW_MIN:
        await store.set_user_pref(u["id"], voice_at=now)
        return dict(res, status="skip")
    if len(useful) < MIN_POSTS:
        await store.set_user_pref(u["id"], voice_at=now, **({} if old else {"voice_n": len(useful)}))
        return dict(res, status="few")
    sample = "\n\n---\n\n".join(p["text"][:600] for p in useful)
    edits = ""
    if groups["edited"]:
        edits = "\n\nEDITS THE AUTHOR MADE TO AI DRAFTS BEFORE POSTING (AI draft → what they actually posted):\n\n" + \
                "\n\n".join(f"AI DRAFT: {p['draft'][:400]}\nPOSTED: {p['text'][:400]}" for p in groups["edited"][:6])
    text, _ = await ai.ask(STYLE, f"POSTS WRITTEN BY @{u['x_handle']}:\n\n{sample}{edits}", ai.CHATTERS, agy_model=ai.CHAT_MODEL)
    profile = text.strip()[:2000]
    picks = pick_samples(useful, n=10)
    sig = signature(useful, u.get("name") or "")
    await store.set_user_pref(u["id"], voice=profile, voice_at=now, voice_n=len(useful), voice_sig=sig,
                              voice_samples=json.dumps(picks, ensure_ascii=False), voice_len=typical_len(useful))
    return dict(res, status="new", profile=profile)


PROMO = re.compile(r"(?i)\b(giveaway|fcfs|whitelist|wl spots?|spots? up for grabs|presale|referral|ref code|invite code|"
                   r"đăng ký ngay|kiếm (usdt|tiền)|join now|sign up|link in bio|use my|mã mời|nhận thưởng|claim now|"
                   r"tag \d+ friends|retweet and follow|rt \+ follow)\b")
VI_CHARS = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]")


def lang_of(text: str) -> str:
    return "vi" if len(VI_CHARS.findall(text.lower())) >= 3 else "en"


def pick_samples(posts: list[dict], n: int = 10) -> list[dict]:
    """Bài mẫu cho người viết: bài tự viết / đã sửa, độ dài vừa phải, BỎ bài quảng cáo / giveaway (kéo giọng sang kêu gọi),
    mới trước, ghi ngôn ngữ để khi viết ưu tiên bài cùng ngôn ngữ."""
    ok = [p for p in sorted(posts, key=lambda p: -p["at"]) if 40 <= len(p["text"]) <= 700 and not PROMO.search(p["text"])]
    ok = ok or [p for p in posts if not PROMO.search(p["text"])] or posts
    return [{"text": p["text"][:700], "lang": lang_of(p["text"])} for p in ok[:n]]


# ---------- dấu ấn cá nhân: CODE đếm (không nhờ AI đoán) ----------

ADDRESS = ["anh em", "ae", "mọi người", "các bạn", "bạn", "cả nhà", "fam", "bros", "bro", "guys", "frens", "everyone", "y'all"]
PARTICLES = ["nha", "nhé", "nè", "ạ", "á", "xíu", "luôn", "ha", "hen", "nhỉ", "đó", "thôi", "liền"]
LAUGHS = ["=)))", "=))", ":)))", ":))", "^^", "haha", "hehe", "hihi", "kkk", "lol", "lmao"]
SELF_VI = ["mình", "tui", "tôi", "tớ", "em", "ad"]
SELF_EN = ["i", "we", "me"]
FILLER = set("the a an of to and in on for with is are was be it this that one at by from as or but so not you your "
             "và của là có cho với trong được này những các một thì mà để khi đã".split())


def _count(posts: list[str], word: str) -> int:
    rx = re.compile(r"(?<![\wÀ-ỹ])" + re.escape(word) + r"(?![\wÀ-ỹ])", re.I) if word[0].isalpha() else re.compile(re.escape(word))
    return sum(len(rx.findall(p)) for p in posts)


def _top(posts: list[str], words: list[str], k: int = 4) -> list[tuple[str, int]]:
    got = [(w, _count(posts, w)) for w in words]
    return [x for x in sorted(got, key=lambda x: -x[1]) if x[1] >= 2][:k]


def signature(posts: list[dict], name: str = "") -> str:
    """Dấu ấn cá nhân đếm bằng code trên các bài thật: tự xưng (VI / EN riêng), gọi người đọc, từ đệm, kiểu cười, cụm lặp.
    Người viết PHẢI theo kiểu dùng nhiều nhất (vd tự xưng "em Mint" chứ không phải "Mint")."""
    vi = [p["text"] for p in posts if lang_of(p["text"]) == "vi"]
    en = [p["text"] for p in posts if lang_of(p["text"]) == "en"]
    first = (name or "").split()[0] if name else ""
    first = re.sub(r"[^\wÀ-ỹ]", "", first)
    lines = [f"DẤU ẤN CÁ NHÂN (code đếm trên {len(posts)} bài thật: {len(vi)} tiếng Việt, {len(en)} tiếng Anh). "
             "Khi viết PHẢI dùng kiểu đứng đầu mỗi dòng:"]

    def self_forms(texts: list[str], base: list[str]) -> list[tuple[str, int]]:
        forms = []
        if first and len(first) >= 3:
            for pre in ("em ", "little ", "bé ", "chị ", ""):
                c = _count(texts, pre + first)
                if pre == "":  # "Mint" đứng một mình = tổng trừ các dạng có tiền tố
                    c -= sum(n for f, n in forms if f.endswith(first))
                if c >= 1:
                    forms.append((pre + first, c))
        for w in base:
            c = _count(texts, w)
            if w == "em" and first:
                c -= _count(texts, "em " + first) + _count(texts, "anh em")
            if c >= 2:
                forms.append((w, c))
        return sorted(forms, key=lambda x: -x[1])[:4]

    for label, texts, base in (("Tự xưng khi viết tiếng Việt", vi, SELF_VI), ("Tự xưng khi viết tiếng Anh", en, SELF_EN)):
        f = self_forms(texts, base) if texts else []
        if f:
            lines.append(f"- {label}: " + ", ".join(f"«{w}» ×{n}" for w, n in f) + f" → dùng «{f[0][0]}»")
    for label, words in (("Gọi người đọc", ADDRESS), ("Từ đệm hay dùng (tiếng Việt)", PARTICLES), ("Kiểu cười / biểu cảm bằng chữ", LAUGHS)):
        src = vi if words is PARTICLES else vi + en
        t = _top(src, words)
        if t:
            lines.append(f"- {label}: " + ", ".join(f"«{w}» ×{n}" for w, n in t))
    # tên riêng (dự án, @tag, chữ viết hoa giữa câu) gắn với CHỦ ĐỀ, không phải giọng văn: không đưa vào cụm lặp
    proper = set()
    for p in posts:
        proper |= {w.lower() for w in re.findall(r"@([\w]+)", p["text"])}
        proper |= {w.lower() for w in re.findall(r"(?<=[\w,;:] )([A-ZÀ-Ỹ][\wÀ-ỹ]+)", p["text"])}
        proper |= {w.lower() for w in re.findall(r"\$([A-Za-z]+)", p["text"])}
    proper -= {first.lower()} if first else set()
    grams: dict[str, set] = {}
    for i, p in enumerate(posts):
        ws = re.findall(r"[\wÀ-ỹ']+", p["text"].lower())
        for k in (2, 3):
            for j in range(len(ws) - k + 1):
                part = ws[j:j + k]
                if any(w in proper or w.isdigit() for w in part) or all(w in FILLER for w in part):
                    continue
                grams.setdefault(" ".join(part), set()).add(i)
    rep = sorted(((g, len(ix)) for g, ix in grams.items() if len(ix) >= 3), key=lambda x: (-x[1], -len(x[0])))[:6]
    if rep:
        lines.append("- Cụm hay lặp lại (dùng khi tự nhiên): " + ", ".join(f"«{g}» ×{n} bài" for g, n in rep))
    return "\n".join(lines) if len(lines) > 1 else ""


def typical_len(posts: list[dict]) -> int:
    lens = sorted(ai.x_len(p["text"]) for p in posts)
    return lens[len(lens) // 2] if lens else 0


def samples(u: dict, lang: str = "", n: int = 6) -> tuple[list[str], int]:
    """(bài mẫu, độ dài thường ngày) cho người viết; ưu tiên bài cùng ngôn ngữ đang viết. Rỗng nếu tắt giọng riêng / chưa học."""
    if u.get("voice_off") or not u.get("voice"):
        return [], 0
    try:
        raw = json.loads(u.get("voice_samples") or "[]")
    except ValueError:
        return [], 0
    items = [x if isinstance(x, dict) else {"text": x, "lang": lang_of(x)} for x in raw]
    same = [x["text"] for x in items if x["lang"] == lang] if lang else []
    rest = [x["text"] for x in items if x["text"] not in same]
    return (same + rest)[:n], int(u.get("voice_len") or 0)


def for_writer(u: dict) -> str:
    """Giọng văn đưa cho người viết: hồ sơ học từ X (nếu bật) + lời dặn thêm của người dùng."""
    parts = []
    if u.get("voice") and not u.get("voice_off"):
        if u.get("voice_sig"):
            parts.append(u["voice_sig"])  # dấu ấn đếm bằng code: đặt trước, người viết phải theo
        parts.append(u["voice"])
    if u.get("voice_note"):
        parts.append("Lời dặn thêm của tác giả: " + u["voice_note"])
    return "\n\n".join(parts)


def due(u: dict, now: Optional[float] = None) -> bool:
    """Cần học (lại) giọng văn: có trang X, đang bật, và chưa học / học đã quá một tuần."""
    now = now or time.time()
    return bool(u.get("x_handle")) and not u.get("voice_off") and now - (u.get("voice_at") or 0) >= REFRESH
