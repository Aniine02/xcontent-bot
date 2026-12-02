"""
Bot tự học (chạy mỗi ngày, không cần ai ra lệnh): loại tin / nguồn / ngôn ngữ nào hay được nhận và bài nào nhiều lượt xem
thì được cộng điểm nhẹ ở các bản tin sau; ít ai nhận thì trừ nhẹ. Tối đa ±0.8 điểm mỗi tin, nên tin thật sự nóng vẫn lên đầu.

Cách tính (7 ngày gần nhất):
- Tỉ lệ được nhận của mỗi đặc điểm so với tỉ lệ chung (làm mượt để ít dữ liệu không bị lệch).
- Bài đã đăng: lượt xem so với trung vị của chính người đăng (người nhiều follow không lấn át người ít).
"""

import statistics
from typing import Optional

from xteam import rank, store

MIN_SEEN = 4       # đặc điểm xuất hiện ít hơn thì chưa học
CLAIM_W = 0.5
VIEW_W = 0.4


def compute(briefs: list[dict], claimed: set[str], posts: list[dict], sid_cards: Optional[dict] = None) -> dict:
    cards = {}
    for b in briefs:
        for c in b["cards"]:
            cards.setdefault(c["sid"], c)
    if sid_cards:
        cards.update(sid_cards)
    if not cards:
        return {}
    seen, got = {}, {}
    for sid, c in cards.items():
        for f in rank.features(c):
            seen[f] = seen.get(f, 0) + 1
            got[f] = got.get(f, 0) + (sid in claimed)
    base = (len(claimed & set(cards)) + 1) / (len(cards) + 2)
    prefs = {}
    for f, n in seen.items():
        if n < MIN_SEEN:
            continue
        rate = (got[f] + base * 2) / (n + 2)
        prefs[f] = max(-0.3, min(0.6, (rate / base - 1) * CLAIM_W))
    # lượt xem: so với trung vị của từng người
    by_user: dict[int, list[int]] = {}
    for p in posts:
        by_user.setdefault(p["user_id"], []).append(p["views"] or 0)
    lift: dict[str, list[float]] = {}
    for p in posts:
        c = cards.get(p.get("sid") or "")
        med = statistics.median(by_user[p["user_id"]]) if by_user.get(p["user_id"]) else 0
        if not c or not med or len(by_user[p["user_id"]]) < 3:
            continue
        r = (p["views"] or 0) / med
        for f in rank.features(c):
            lift.setdefault(f, []).append(r)
    for f, rs in lift.items():
        if len(rs) >= 2:
            prefs[f] = round(prefs.get(f, 0) + max(-0.3, min(0.4, (statistics.mean(rs) - 1) * VIEW_W)), 3)
    return {f: round(v, 3) for f, v in prefs.items() if abs(v) >= 0.02}


async def run() -> dict:
    briefs = await store.recent_briefs(7)
    claimed = {c["sid"] for c in await store.all_claims()}
    prefs = compute(briefs, claimed, await store.posts(days=14))
    await store.set_meta("prefs", prefs)
    return prefs
