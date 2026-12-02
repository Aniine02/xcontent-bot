"""
Biên tập: gom tin trùng (nhiều báo cùng đưa một chuyện), chấm điểm độ nóng, chọn Top tin cho bản tin.

Không dùng AI, chỉ quy tắc, nên chạy nhanh, không tốn lượt AI, và giải thích được "vì sao nóng".
Điểm ưu tiên "người đọc có quan tâm không" (Anii chốt 02/12/2026: kéo follow nhưng vẫn chuyên nghiệp, không câu view rẻ):
- lượt xem THẬT trên X: bài KOL vượt xa mức xem thường của chính họ là tín hiệu mạnh nhất;
- kiểu chuyện người đọc hay quan tâm: tên tuổi lớn, chuyện tiền có kịch tính, chuyện gây lo (hack, AI / lượng tử, tấn công mạng);
- số báo cùng đưa (có trần) + loại tin (hack, niêm yết, airdrop…) + coin đang nóng;
rồi giảm dần theo tuổi tin (nửa đời 12 giờ). Tin dự đoán giá / quảng cáo / hô hào câu view và tin số liệu khô bị trừ điểm.
Tin thế giới không nhắc crypto vẫn được giữ nếu đang lan rất mạnh trên X hoặc báo crypto cũng đưa.
"""

import hashlib
import math
import statistics
import re
import time
import unicodedata
from typing import Optional

HALF_LIFE_H = 12
VIRAL = 50_000   # bài X "lan truyền": từ chừng này lượt xem…
VIRAL_X = 3      # … VÀ gấp chừng này lần lượt xem thường ngày của chính tài khoản đó (WatcherGuru bài nào cũng ~200k)
WINDOW_H = 24


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")  # chữ in đậm kiểu 𝗕𝗶𝘁𝗰𝗼𝗶𝗻 → Bitcoin
    text = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn").lower()


def key(link: str) -> str:
    return hashlib.sha1(link.strip().encode()).hexdigest()[:16]


ALIAS = {"bitcoin": "btc", "ether": "eth", "ethereum": "eth", "solana": "sol", "ripple": "xrp", "dogecoin": "doge",
         "tether": "usdt", "stablecoins": "stablecoin", "etfs": "etf", "hackers": "hack", "hacked": "hack", "hacker": "hack"}
STOP = set("""
the a an of to in on for and or with by at from as is are was were be been its it this that these those after before over
into amid says said say could would will may might can new how why what who whom than more most less up down vs not no but
has have had just about out off per via amid while still now today week weekly day daily year first last next top big
here there their they them his her our your you we us all any some such other another only also back again against
cua va la cho voi tu tren duoi trong ngay hom nay nhung mot cac nhieu khi da dang se duoc bi den len xuong theo sau truoc
nay kia do the nao gi ai co khong chua rat qua lai con them hon nua tai vi neu thi ma nen boi vao ra ve
""".split())
WEAK = {"btc", "eth", "crypto", "bitcoin", "market", "markets", "price", "prices", "gia", "tien", "coin", "token", "tokens",
        "usd", "million", "billion", "trieu", "ty", "dien", "ma", "hoa", "week", "month", "monthly", "tuan", "thang",
        "sell", "sells", "sellers", "selling", "buy", "buys", "buyers", "buying", "drop", "drops", "fall", "falls", "rise",
        "rises", "rally", "surge", "surges", "slump", "plunge", "plunges", "support", "worst", "best", "high", "low", "level",
        "investors", "traders", "below", "above", "under", "duoi", "tren", "nha", "dau", "tang", "giam", "moc", "news", "update", "report", "data", "amid"}
PRICE_TALK = re.compile(r"\b(price|prices|gia|support|resistance|below|above|rally|rallies|drops?|falls?|plunges?|surges?|slump|"
                        r"worst|rebound|recover\w*|pullback|correction|phuc hoi|lao doc|tang manh|giam manh|moc|vuot)\b")
PRICE_OK = {"ETF", "kỷ lục", "thanh lý"}  # nhãn vẫn tính là "tin giá" (dòng tiền ETF, đỉnh giá, thanh lý)
FOREIGN = re.compile(r"[\u0400-\u04FF\u0600-\u06FF\u0E00-\u0E7F\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]")

# (mẫu trên tiêu đề đã bỏ dấu, nhãn hiển thị, điểm cộng)
HOT = [
    (r"\b(hack|exploit|drain(ed)?|stolen|breach|bi hack|tan cong|danh cap)\b", "vụ hack", 1.2),
    (r"\betf\b", "ETF", 0.4),  # tin ETF thường là số liệu sâu, ít người lướt X quan tâm chi tiết
    (r"\b(sec|cftc|doj|lawsuit|sues?|court|charged|arrest(ed)?|fraud|kien|bat giu|khoi to|lua dao)\b", "pháp lý", 0.8),
    (r"\b(delist\w*|listing|to list|lists? (on|its|the)|niem yet)\b", "niêm yết sàn", 0.8),
    (r"\b(airdrops?|testnet|mainnet|tge|points (program|campaign)|claim(ing)? (airdrop|tokens?))\b", "airdrop/testnet", 1.0),
    (r"\b(raises?|raised|funding|seed round|series [a-d]|goi von)\b", "gọi vốn", 0.6),
    (r"\b(acquires?|acquisition|merger|buys out|thau tom|mua lai)\b", "thâu tóm", 0.7),
    (r"\b(unlock(s|ed)?|mo khoa)\b", "unlock token", 0.6),
    (r"\b(liquidat\w*|thanh ly)\b", "thanh lý", 0.6),
    (r"\b(record|all-time high|ath|ky luc|dinh moi)\b", "kỷ lục", 0.7),
    (r"\b(regulat\w*|bill|law|ban(s|ned)?|quy dinh|luat|nghi dinh|thi diem|ngan hang nha nuoc|bo tai chinh)\b", "chính sách", 0.7),
]
# kiểu chuyện người lướt X hay dừng lại đọc: (mẫu trên tiêu đề đã bỏ dấu, nhãn, điểm cộng)
INTEREST = [
    (r"\b(elon|musk|trump|buffett|berkshire|saylor|changpeng|vitalik|powell|nvidia|blackrock|larry fink|jamie dimon|jpmorgan|"
     r"tesla|openai|anthropic|google|apple|microsoft|meta platforms|white house)\b", "tên tuổi lớn", 0.8),
    (r"\b(whales?|ca voi|wiped out|lost \$|loses \$|losses|bankrupt\w*|pha san|collapse[sd]?|sup do|dies|died|"
     r"passed away|qua doi|arrested|bat giu|fled|bo tron)\b", "chuyện gây chú ý", 0.8),
    (r"\b(quantum|luong tu|encryption|cyber ?attacks?|tan cong mang|artificial intelligence|tri tue nhan tao)\b", "AI / an ninh", 0.6),
]
DRY = re.compile(r"\b(inflows?|outflows?|net flows?|dong tien vao|dong tien ra|kiosks?|filings?|s-1|comment period|"
                 r"quarterly report|bao cao quy)\b")  # số liệu / thủ tục khô
SHOUT = re.compile(r"\b(INSANE|BOOM|HUGE|MASSIVE|SHOCKING|CRAZY)\b|🚀")  # hô hào câu view (trên tiêu đề gốc, giữ hoa thường)
AUDIENCE_CAP = 2.5  # điểm cộng tối đa từ lượt xem thật trên X

MEH = re.compile(r"\b(price prediction|predicts?|forecast|could|might|price analysis|opinion|sponsored|press release|"
                 r"prediction market|price range|du doan|co the|nhan dinh|tai tro)\b")
CRYPTO = re.compile(r"\b(crypto\w*|bitcoin|btc|ether(eum)?|eth|blockchain|stablecoins?|defi|nft|web3|token\w*|altcoins?|"
                    r"solana|xrp|binance|coinbase|usdt|usdc|airdrop|memecoin|coin|tien (dien tu|ma hoa|ao|so|ky thuat so)|"
                    r"tai san (so|ma hoa))\b")
MAJORS = {"BTC", "ETH", "USDT", "USDC", "BNB", "SOL", "XRP"}


def tokens(title: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z0-9$][a-z0-9$.,%-]*", fold(title)):
        w = w.strip(".,-%$").replace(",", "")
        w = ALIAS.get(w, w)
        if w and w not in STOP and (len(w) >= 3 or w.isdigit()):
            out.add(w)
    return out


def similar(a: set[str], b: set[str]) -> bool:
    inter = a & b
    if not a or not b or len({w for w in inter - WEAK if not w.isdigit()}) < 2:
        return False
    return len(inter) / min(len(a), len(b)) >= 0.4


def mixed(item: dict) -> bool:
    """Nguồn đăng lẫn chuyện ngoài crypto: Google News (cả báo thường) và X (KOL đăng cổ phiếu, vĩ mô)."""
    return item.get("feed", "").startswith("Google News") or item.get("source", "").startswith("@")


def viral(item: dict, norms: Optional[dict] = None) -> bool:
    """Bài X đang lan mạnh: ≥VIRAL lượt xem VÀ gấp ≥VIRAL_X lần mức thường của chính tài khoản đó."""
    return (item.get("views") or 0) >= VIRAL and view_ratio(item, norms or {}) >= VIRAL_X


def relevant(item: dict, norms: Optional[dict] = None) -> bool:
    """Tin từ nguồn đăng lẫn (Google News, X) phải nhắc crypto, TRỪ bài X đang lan rất mạnh (tin nóng thế giới mọi người
    đang theo dõi: Buffett mất, Nvidia… Anii cho phép 02/12/2026). Báo crypto chuyên thì luôn giữ."""
    if FOREIGN.search(item["title"]):  # báo tiếng Hàn / Nhật / Trung / Ả Rập / Nga lọt vào Google News
        return False
    text = item["title"] + (" " + item.get("summary", "") if item.get("source", "").startswith("@") else "")
    return not mixed(item) or bool(CRYPTO.search(fold(text))) or viral(item, norms)


def view_norms(items: list[dict]) -> dict[str, float]:
    """Lượt xem thường ngày (trung vị) của từng tài khoản X, từ các bài gần đây."""
    by: dict[str, list[int]] = {}
    for it in items:
        if it.get("views"):
            by.setdefault(it["source"], []).append(it["views"])
    return {s: statistics.median(v) for s, v in by.items() if len(v) >= 3}


def view_ratio(it: dict, norms: dict) -> float:
    base = norms.get(it.get("source", ""))
    return (it.get("views") or 0) / base if base else 1.0


def cluster(items: list[dict]) -> list[list[dict]]:
    """Gom các tin nói cùng một chuyện. Tin mới nhất đứng đầu mỗi nhóm."""
    groups: list[tuple[list[dict], list[set]]] = []
    for it in sorted(items, key=lambda x: -x["at"]):
        t = tokens(it["title"])
        for g, toks in groups:
            # giống tin đầu nhóm, HOẶC giống ít nhất 2 tin trong nhóm (tin đầu nhóm là bài mới nhất, có khi lệch góc:
            # "Vì sao Buffett không mua Bitcoin" làm các bài "Buffett qua đời" bị tách lẻ). Không nối chuỗi 1-1.
            if similar(t, toks[0]) or sum(similar(t, o) for o in toks[1:]) >= 2:
                g.append(it)
                toks.append(t)
                break
        else:
            groups.append(([it], [t]))
    return [g for g, _ in groups]


def central(group: list[dict]) -> dict:
    """Bài tiêu biểu nhất của nhóm (giống nhiều bài khác nhất, hoà thì bài sớm nhất) để làm tiêu đề thẻ tin.
    Bài mới nhất hay là bài bình luận lệch góc ("Vì sao Buffett không mua Bitcoin" thay vì "Buffett qua đời")."""
    if len(group) < 2:
        return group[0]
    toks = [tokens(it["title"]) for it in group]
    full = [i for i in range(len(group)) if len(toks[i]) >= 4] or list(range(len(group)))  # bỏ tiêu đề cụt ("Buffett, then vs now:")
    full = [i for i in full if not group[i]["source"].startswith("@")] or full  # tiêu đề báo rõ hơn dòng đầu bài X ("BREAKING: 🇺🇸 Trump Media $DJT")
    best = max(full, key=lambda i: (sum(similar(toks[i], o) for j, o in enumerate(toks) if j != i), -group[i]["at"]))
    return group[best]


def outlets(group: list[dict]) -> list[str]:
    seen, out = set(), []
    for it in sorted(group, key=lambda x: x["at"]):
        k = fold(it["source"]).replace(" ", "")
        if k not in seen:
            seen.add(k)
            out.append(it["source"])
    return out


def coin_hits(group: list[dict], trend: list[dict]) -> list[str]:
    """Coin đang nóng trên CoinGecko được nhắc trong tiêu đề (mã viết hoa đúng, hoặc tên coin từ 2 từ trở lên)."""
    hits = []
    titles = " | ".join(it["title"] for it in group)
    for c in trend:
        sym, name = c.get("symbol", ""), c.get("name", "")
        if sym in MAJORS or sym in hits:
            continue
        if (len(sym) >= 3 and re.search(rf"(?<![A-Za-z0-9$]){re.escape(sym)}(?![A-Za-z0-9])", titles)) or \
           (len(name.split()) >= 2 and re.search(rf"\b{re.escape(fold(name))}\b", fold(titles))):  # tên 1 từ dễ trùng chữ thường ("Extended", "Sky")
            hits.append(sym)
    return hits


def labels(group: list[dict]) -> list[tuple[str, float]]:
    text = " | ".join(fold(it["title"]) for it in group)
    return [(lab, w) for rx, lab, w in HOT if re.search(rx, text)]


def interest(group: list[dict]) -> list[tuple[str, float]]:
    """Kiểu chuyện người đọc hay quan tâm (tên tuổi lớn, chuyện gây chú ý, AI / an ninh)."""
    text = " | ".join(fold(it["title"]) for it in group)
    out = [(lab, w) for rx, lab, w in INTEREST if re.search(rx, text)]
    if not any(l == "AI / an ninh" for l, _ in out) and any(re.search(r"\bAI\b", it["title"]) for it in group):
        out.append(("AI / an ninh", 0.6))  # chữ "AI" viết hoa (chữ thường "ai" là tiếng Việt)
    return out


def features(card: dict) -> list[str]:
    """Đặc điểm của một tin để bot tự học: loại tin, nguồn, ngôn ngữ."""
    return [f"label:{l}" for l in card.get("labels", [])] + [f"src:{o}" for o in card.get("outlets", [])[:6]] + \
           [f"lang:{card.get('lang')}", f"kind:{card.get('kind')}"]


PREF_CAP = 0.8


def score(group: list[dict], trend: list[dict], now: Optional[float] = None, prefs: Optional[dict] = None,
          norms: Optional[dict] = None) -> dict:
    now = now or time.time()
    newest = group[0]
    lead = central(group)
    outs = outlets(group)
    labs = labels(group)[:2]
    coins = coin_hits(group, trend)
    norms = norms or {}
    views = max((it.get("views") or 0) for it in group)
    ratio = max(view_ratio(it, norms) for it in group)
    hot = any(viral(it, norms) for it in group)
    audience = 0.0
    if hot:  # người đọc thật đang quan tâm: gấp 3 lần mức thường → +1.9, gấp 4 → +2.4, trần AUDIENCE_CAP
        best = max(view_ratio(it, norms) for it in group if viral(it, norms))
        audience = min(AUDIENCE_CAP, 1.2 * math.log2(best))
        labs = labs + [("lan truyền trên X", 0)]
    labs = labs + interest(group)[:2]
    base = 0.8 * min(len(outs), 6) + sum(w for _, w in labs) * (1 if len(outs) > 1 or hot else 0.5) + audience + (1.0 if coins else 0)
    head = fold(lead["title"])
    if MEH.search(head) and len(outs) < 3:
        base -= 0.8
    if DRY.search(" | ".join(fold(it["title"]) for it in group)):
        base -= 0.5
    if SHOUT.search(lead["title"]) and len(outs) < 3:
        base -= 0.6
    age_h = max(0.0, (now - newest["at"]) / 3600)
    s = max(base, 0.1) * math.pow(0.5, age_h / HALF_LIFE_H)
    vi = next((it for it in group if it["lang"] == "vi"), None)
    price = bool(PRICE_TALK.search(fold(lead["title"]))) and not ({l for l, _ in labs} - PRICE_OK)
    sid = min(group, key=lambda x: (x["at"], x["key"]))["key"]  # tin sớm nhất: mã ổn định khi có báo khác đưa thêm
    card = {"labels": [l for l, _ in labs], "outlets": outs, "lang": lead["lang"], "kind": "news"}
    if prefs:  # bot tự học: loại tin / nguồn hay được nhận, bài nhiều lượt xem
        learned = max(-PREF_CAP, min(PREF_CAP, sum(prefs.get(f, 0) for f in features(card))))
        s = max(s + learned * math.pow(0.5, age_h / HALF_LIFE_H), 0.05)
    return {"kind": "news", "sid": sid, "price": price, "score": round(s, 3), "views": views, "views_x": round(ratio, 2), "title": lead["title"], "lang": lead["lang"], "outlets": outs,
            "labels": [l for l, _ in labs], "coins": coins, "at": newest["at"], "keys": [it["key"] for it in group],
            "first_at": min(it["at"] for it in group),
            "images": [(it["source"], it["image"]) for it in sorted(group, key=lambda x: x["feed"].startswith("Google News"))
                       if it.get("image")][:6],
            "links": [(it["source"], it["link"]) for it in sorted(group, key=lambda x: x["feed"].startswith("Google News"))][:5], "summary": next((it["summary"] for it in group if it["summary"]), ""),
            "vi_title": vi["title"] if vi and lead["lang"] != "vi" else ""}


def movers_card(trend: list[dict], now: Optional[float] = None, min_move: float = 25) -> Optional[dict]:
    """Một thẻ 'coin đang nóng': coin trending trên CoinGecko có giá chạy mạnh trong 24h (số liệu lấy nguyên từ CoinGecko)."""
    movers = [c for c in trend if c.get("change") is not None and abs(c["change"]) >= min_move and c.get("id")]
    movers = sorted(movers, key=lambda c: -abs(c["change"]))[:3]
    if not movers:
        return None
    day = time.strftime("%Y%m%d", time.gmtime(now or time.time()))
    parts = [f"{c['symbol']} {c['change']:+.1f}%" for c in movers]
    return {"kind": "coins", "sid": f"cg:{day}", "score": round(1.5 + 0.5 * len(movers), 3), "title": "Coin đang được tìm nhiều, giá chạy mạnh 24h: " + ", ".join(parts),
            "lang": "vi", "outlets": ["CoinGecko"], "labels": ["coin nóng"], "coins": [c["symbol"] for c in movers],
            "at": now or time.time(), "keys": [f"cg:{day}:{c['id']}" for c in movers],
            "links": [(f"CoinGecko · {c['symbol']}", f"https://www.coingecko.com/en/coins/{c['id']}") for c in movers],
            "summary": "", "vi_title": ""}


def rank(items: list[dict], trend: list[dict], now: Optional[float] = None, prefs: Optional[dict] = None) -> list[dict]:
    now = now or time.time()
    norms = view_norms(items)
    fresh = [it for it in items if now - it["at"] <= WINDOW_H * 3600 and not FOREIGN.search(it["title"])]
    # xét liên quan theo CẢ NHÓM: bài X "Buffett qua đời" không có chữ crypto vẫn được giữ khi báo crypto cũng đưa chuyện đó
    groups = [g for g in cluster(fresh) if any(relevant(it, norms) for it in g)]
    cards = [score(g, trend, now, prefs, norms) for g in groups]
    mv = movers_card(trend, now)
    if mv:
        cards.append(mv)
    return sorted(cards, key=lambda c: -c["score"])


def pick(cards: list[dict], shown: set[str], n: int = 5, need_vi: int = 1) -> list[dict]:
    """Top n thẻ chưa gửi (thẻ có quá nửa tin đã gửi thì bỏ). Bảo đảm có ít nhất need_vi tin tiếng Việt nếu có."""
    fresh = [c for c in cards if sum(k in shown for k in c["keys"]) * 2 < len(c["keys"])]
    top, price = [], 0
    for c in fresh:  # tối đa 1 tin kiểu "giá lên / xuống" mỗi bản tin, còn lại nhường chỗ tin có chuyện
        if c.get("price"):
            if price:
                continue
            price += 1
        top.append(c)
        if len(top) == n:
            break
    fresh = [c for c in fresh if c not in top and not c.get("price")]
    if need_vi and not any(c["lang"] == "vi" and c["kind"] == "news" for c in top):
        vi = next((c for c in fresh if c["lang"] == "vi" and c["kind"] == "news"), None)
        if vi and len(top) == n:
            top[-1] = vi
        elif vi:
            top.append(vi)
    return top


def why(card: dict, now: Optional[float] = None) -> str:
    """Một dòng 'vì sao nóng', chỉ từ dữ kiện đếm được."""
    now = now or time.time()
    parts = []
    if card["kind"] == "news":
        n = len(card["outlets"])
        parts.append(f"{n} nguồn" if n > 1 else card["outlets"][0])
    parts += card["labels"]
    if card["kind"] == "news" and card["coins"]:
        parts.append("coin nóng " + ", ".join(card["coins"]))
    if card["kind"] == "news":
        h = int((now - card["at"]) // 3600)
        parts.append("vừa xong" if h < 1 else f"{h} giờ trước")
    return " · ".join(parts)
