"""
Chrome riêng của X Content để đọc X bằng TÀI KHOẢN CLONE (không phải tài khoản thật của Anii, không phải hồ sơ Facebook của Termii).

- Hồ sơ: ~/Library/Application Support/xteam_x_profile (ngoài dự án, không lên git). Khoá giữa các tiến trình: hai Chrome
  mở cùng hồ sơ sẽ ghi đè cookie của nhau (mất đăng nhập).
- Anii tự đăng nhập trong Chrome thật: `.venv/bin/python -m xteam.xbrowser login`, xong thoát Chrome (Cmd+Q).
  Claude / bot không bao giờ nhập mật khẩu.
- Chỉ đọc. Không có code like / follow / reply / đăng.
"""

import asyncio
import fcntl
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

PROFILE = Path.home() / "Library" / "Application Support" / "xteam_x_profile"
LOCK_FILE = PROFILE.parent / "xteam_x_profile.lock"
TIMEOUT_MS = 30_000


class Busy(Exception):
    pass


class ProfileLock:
    def __init__(self, wait: float):
        self.wait, self.f = wait, None

    async def __aenter__(self):
        PROFILE.mkdir(parents=True, exist_ok=True)
        self.f = open(LOCK_FILE, "w")
        end = asyncio.get_running_loop().time() + self.wait
        while True:
            try:
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if asyncio.get_running_loop().time() > end:
                    self.f.close()
                    raise Busy("Hồ sơ X đang mở ở chỗ khác")
                await asyncio.sleep(1)

    async def __aexit__(self, *exc):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


async def _context(p, headless: bool = True):
    args = dict(user_data_dir=str(PROFILE), headless=headless, locale="en-US", timezone_id="Asia/Ho_Chi_Minh",
                viewport={"width": 1280, "height": 900}, args=["--password-store=basic"])
    try:
        return await p.chromium.launch_persistent_context(channel="chrome", **args)
    except Exception:
        return await p.chromium.launch_persistent_context(**args)


async def logged_in(ctx) -> bool:
    return any(c["name"] == "auth_token" for c in await ctx.cookies("https://x.com"))


def profile_ready() -> bool:
    return PROFILE.exists() and any(PROFILE.iterdir())


CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


async def login_window() -> bool:
    """Mở Chrome THẬT (không phải Chrome điều khiển tự động: X chặn đăng nhập ở đó) với hồ sơ riêng, ở trang đăng nhập X.
    Anii đăng nhập xong thì thoát Chrome (Cmd+Q). --use-mock-keychain: cookie mã hoá giống lúc bot đọc ngầm.
    Trả đã đăng nhập chưa."""
    async with ProfileLock(5):
        p = await asyncio.create_subprocess_exec(
            str(CHROME), f"--user-data-dir={PROFILE}", "--use-mock-keychain", "--password-store=basic", "--no-first-run",
            "--no-default-browser-check", "--new-window", "https://x.com/i/flow/login",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        try:
            await asyncio.wait_for(p.wait(), 20 * 60)
        except asyncio.TimeoutError:
            p.terminate()
            await p.wait()
    return bool(await status())


async def status() -> Optional[bool]:
    """Đã đăng nhập X clone chưa (None: chưa có hồ sơ)."""
    if not profile_ready():
        return None
    from playwright.async_api import async_playwright
    async with ProfileLock(30):
        async with async_playwright() as p:
            ctx = await _context(p)
            try:
                return await logged_in(ctx)
            finally:
                await ctx.close()


# ---------- đọc bài (chỉ đọc) ----------

class NotLogged(Exception):
    """Tài khoản clone bị đăng xuất (hết hạn / X bắt xác minh): cần Anii đăng nhập lại."""


def blocked(url: str, title: str) -> bool:
    """Trang X đang chặn: đăng nhập lại, xác minh "không phải robot", tài khoản bị khoá tạm."""
    return any(p in url for p in ("/login", "/i/flow", "/account/access", "/account/suspended")) or \
        "just a moment" in (title or "").lower()


TWEETS_JS = """() => Array.from(document.querySelectorAll('article[data-testid="tweet"]')).map(a => {
  const t = a.querySelector('[data-testid="tweetText"]'); const tm = a.querySelector('time');
  const ln = tm ? tm.closest('a') : null; const g = a.querySelector('[role="group"][aria-label]');
  const sc = a.querySelector('[data-testid="socialContext"]');
  const ph = a.querySelector('[data-testid="tweetPhoto"] img');
  return {text: t ? t.innerText : '', at: tm ? tm.getAttribute('datetime') : null, href: ln ? ln.getAttribute('href') : null,
          stats: g ? g.getAttribute('aria-label') : '', social: sc ? sc.innerText : '', image: ph ? ph.getAttribute('src') : ''};
})"""
STAT = {"views": r"([\d,.]+)\s*views?", "likes": r"([\d,.]+)\s*likes?", "reposts": r"([\d,.]+)\s*reposts?",
        "replies": r"([\d,.]+)\s*repl(?:y|ies)"}
HREF = re.compile(r"^/([A-Za-z0-9_]{1,15})/status/(\d+)")


def stats(label: str) -> dict:
    """'14 replies, 30 reposts, 200 likes, 5 bookmarks, 10234 views' → {replies: 14, reposts: 30, likes: 200, views: 10234}."""
    out = {}
    for k, rx in STAT.items():
        m = re.search(rx, label or "", re.I)
        out[k] = int(re.sub(r"\D", "", m.group(1))) if m else 0
    return out


def tweet(raw: dict) -> Optional[dict]:
    """Bài thô trên trang → {id, handle, url, text, at, views, likes, reposts, replies, pinned, repost} (None nếu không đọc được)."""
    m = HREF.match(raw.get("href") or "")
    if not m or not raw.get("at"):
        return None
    try:
        at = datetime.fromisoformat(raw["at"].replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
    social = (raw.get("social") or "").lower()
    return {"id": m.group(2), "handle": m.group(1), "url": f"https://x.com/{m.group(1)}/status/{m.group(2)}",
            "text": (raw.get("text") or "").strip(), "at": at, "pinned": "pinned" in social,
            "repost": "reposted" in social, "image": re.sub(r"name=\w+", "name=large", raw.get("image") or ""),
            **stats(raw.get("stats", ""))}


async def read(url: str, scrolls: int = 3, wait: float = 60) -> tuple[str, list[dict]]:
    """Đọc một trang X (List, trang cá nhân) bằng tài khoản clone. Trả (tiêu đề trang, các bài). NotLogged nếu bị đăng xuất."""
    from playwright.async_api import async_playwright
    async with ProfileLock(wait):
        async with async_playwright() as p:
            ctx = await _context(p)
            try:
                if not await logged_in(ctx):
                    raise NotLogged()
                page = ctx.pages[0] if ctx.pages else await ctx.new_page()
                await page.goto(url, timeout=TIMEOUT_MS)
                try:
                    await page.wait_for_selector('article[data-testid="tweet"]', timeout=20_000)
                except Exception:
                    title = await page.title()
                    if blocked(page.url, title):  # bị đăng xuất / X bắt xác minh (Cloudflare, khoá tạm): cần Anii tự qua
                        raise NotLogged()
                    return title, []
                seen: dict[str, dict] = {}
                for i in range(scrolls + 1):
                    for raw in await page.evaluate(TWEETS_JS):
                        t = tweet(raw)
                        if t:
                            seen.setdefault(t["id"], t)
                    if i < scrolls:
                        await page.mouse.wheel(0, 2500)
                        await page.wait_for_timeout(1500)
                return re.sub(r"\s*/\s*X$", "", await page.title()).strip(), list(seen.values())
            finally:
                await ctx.close()


if __name__ == "__main__":
    if sys.argv[1:] == ["login"]:
        ok = asyncio.run(login_window())
        print("Đã đăng nhập X." if ok else "Chưa thấy đăng nhập X. Chạy lại lệnh để thử lần nữa.")
    elif sys.argv[1:] == ["status"]:
        print({None: "Chưa có hồ sơ X", True: "Đã đăng nhập X", False: "Chưa đăng nhập X"}[asyncio.run(status())])
    else:
        print("Cách dùng: python -m xteam.xbrowser login | status")
