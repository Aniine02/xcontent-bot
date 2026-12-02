"""
X Content tự sửa code theo yêu cầu của người dùng (/fix). Dùng lại khung tự cập nhật của Termii (core/selfupdate.py):
bản nháp riêng (git worktree, không có data/ và .env) → AI sửa → kiểm file → commit trong nhánh nháp → chạy toàn bộ test →
người yêu cầu bấm Áp dụng (gộp, test lại, hỏng thì tự trả về) → X Content tự khởi động lại. Không bao giờ đẩy lên GitHub.

Khác Termii:
- Người sửa: Claude Code (gói Claude trên Mac, không khóa API), bận thì Codex (gói ChatGPT).
- Phạm vi CHỈ phần X Content: xteam/, xteam_bot.py, tests/test_xteam.py. Đụng file khác (Termii, bot khách, core/, data/…) → bỏ bản nháp.
- Ai đã được duyệt cũng yêu cầu và áp dụng được (Anii cho phép 01/12/2026); chủ bot luôn được báo + có nút Hoàn tác.
"""

import json
import re
from pathlib import Path

from core import selfupdate as su

ALLOWED = re.compile(r"^(xteam/[\w./-]+\.(py|md)|xteam_bot\.py|tests/test_xteam\.py)$")
FIX_TIMEOUT = 15 * 60
PER_DAY = 10  # cả nhóm mỗi ngày (mỗi lần tốn vài phút Claude trong gói của Anii)

INSTRUCTIONS = """You are changing the code of "X Content", a shared Telegram bot (xteam_bot.py + the xteam/ package) that scans
crypto / Web3 news and writes draft X posts for a small team. Read CLAUDE.md and xteam/README.md first and follow them strictly.
Hard rules:
- You may ONLY edit xteam/*.py, xteam/README.md, xteam_bot.py and tests/test_xteam.py. Do not touch any other file
  (Termii, the guest bot, core/, deploy/, data/, .env, CLAUDE.md, .gitignore, git hooks).
- Only change what the request needs. Keep the existing style (Vietnamese comments and bot messages, short lines).
- Never add paid APIs or API keys. AI only runs through the local subscription CLIs already used in xteam/ai.py.
- The bot must never post, like, follow or reply on X.
- Add or update tests in tests/test_xteam.py (tests must never call real AI, X or the network). Run
  `.venv/bin/python tests/test_xteam.py` and make sure every line is PASS.
- Do not run git commands. Do not restart any service.
When done, reply with 2-5 short lines in Vietnamese: what you changed and in which files.

The request (from {who}):
"""


async def ask_claude(folder: Path, request: str) -> tuple[bool, str]:
    """Claude Code sửa code trong bản nháp: chỉ đọc / sửa file và chạy test, không mạng, không MCP, không khóa API."""
    code, out = await su.run(
        ["claude", "-p", request, "--model", "sonnet", "--permission-mode", "acceptEdits", "--strict-mcp-config",
         "--setting-sources", "", "--no-session-persistence", "--output-format", "stream-json", "--verbose",
         "--allowedTools", "Read,Edit,Write,Glob,Grep,Bash(.venv/bin/python tests/test_xteam.py),Bash(.venv/bin/python -c:*)",
         "--disallowedTools", "WebFetch,WebSearch"],
        folder, FIX_TIMEOUT)
    source, result, bad = None, "", True
    for line in out.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "system" and d.get("subtype") == "init":
            source = d.get("apiKeySource")
        elif d.get("type") == "result":
            result, bad = (d.get("result") or "").strip(), bool(d.get("is_error"))
    if source not in (None, "none"):
        return False, "Claude đang dùng khóa API chứ không phải gói đăng ký, bỏ."
    if code != 0 or bad:
        return False, "Claude quá 15 phút." if code == -9 else "Claude báo lỗi: " + (result or out[-300:]).strip()
    return True, result


async def ask_codex(folder: Path, request: str) -> tuple[bool, str]:
    outfile = folder.parent / f"{folder.name}_codex.txt"
    outfile.unlink(missing_ok=True)
    code, out = await su.run(["codex", "exec", "--ignore-user-config", "--skip-git-repo-check", "--ephemeral",
                              "--sandbox", "workspace-write", "-C", str(folder), "--color", "never", "-o", str(outfile),
                              request], folder, FIX_TIMEOUT)
    said = outfile.read_text(errors="replace").strip() if outfile.exists() else ""
    outfile.unlink(missing_ok=True)
    if code != 0:
        return False, "Codex quá 15 phút." if code == -9 else "Codex báo lỗi: " + (said or out[-300:]).strip()
    return True, said


async def agent(folder: Path, request: str) -> tuple[bool, str]:
    ok, said = await ask_claude(folder, request)
    if ok:
        return True, said
    ok2, said2 = await ask_codex(folder, request)
    return (True, said2) if ok2 else (False, f"{said} / {said2}")


async def prepare(job: str, request: str, who: str, runner=agent) -> dict:
    """Bản nháp + AI sửa + kiểm phạm vi + test. Trả {ok, why | said, files, stat, tests_ok, tests}."""
    prompt = INSTRUCTIONS.format(who=who) + request
    r = await su.prepare(job, prompt, codex=runner)
    if not r.get("ok"):
        return r
    outside = [f for f in r["files"] if not ALLOWED.match(f)]
    if outside:
        await su.discard(job)
        return {"ok": False, "why": "AI sửa ra ngoài phần X Content (" + ", ".join(outside) + "), bot bỏ bản này cho an toàn."}
    return r


apply = su.apply
discard = su.discard
rollback = su.rollback
diff_text = su.diff_text
new_job = su.new_job
