"""
Termii tự cập nhật: Claude Code sửa trước, Claude hết lượt / lỗi thì Codex (đều là gói đăng ký trên máy, không dùng API).

Quy trình:
1. Tạo bản nháp riêng (git worktree, nhánh termii-auto/<mã>) từ bản đang chạy. Bản nháp không có data/ và .env
   (hai thứ này không nằm trong git), nên AI không thấy dữ liệu riêng hay khóa.
2. Claude sửa code trong bản nháp (chỉ Read/Grep/Glob/Edit/Write: không lệnh shell, không mạng). Claude hết lượt / lỗi
   thì bỏ phần dở, Codex làm lại từ đầu (sandbox chỉ ghi được trong thư mục đó, không vào mạng).
3. Kiểm tra: không đụng file cấm, commit cục bộ trong nhánh nháp (hook pre-commit vẫn chạy), chạy toàn bộ test.
4. Anii bấm Áp dụng: gộp vào code chính, chạy test lần nữa; hỏng thì trả lại như cũ. Không bao giờ tự đẩy lên GitHub.
"""

import asyncio
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Optional

REPO = Path(__file__).resolve().parent.parent
WORK = Path.home() / ".termii_updates"
BRANCH = "termii-auto/{}"
CODEX_TIMEOUT = 15 * 60
TEST_TIMEOUT = 6 * 60
SAFE_PATH = "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
# Không được sửa: quy tắc riêng tư, chặn git, nội quy
FORBIDDEN = re.compile(r"^(\.gitignore|CLAUDE\.md|AGENTS\.md|GEMINI\.md|data/|\.env|.*\.db$|.*\.jsonl$|.*\.log$|core/selfupdate\.py$)")
# Bot khách và những phần nó dùng chung: đụng tới thì phải hỏi Anii lần hai
GUEST_FILES = re.compile(r"^(guest\.py|core/(guestdb|buddy|charts|linkread|market|prices|voice|reminders|crawl|db|config|helptext)\.py)$")

INSTRUCTIONS = """You are updating the code of Termii, Anii's personal Telegram assistant (Python, python-telegram-bot).
Read AGENTS.md and CLAUDE.md first and follow them strictly.
Hard rules:
- Only change what the request needs. Keep the existing style (Vietnamese comments and messages, short lines).
- Never touch .gitignore, CLAUDE.md, AGENTS.md, GEMINI.md, git hooks, core/selfupdate.py, anything under data/, or .env files.
- Never add paid APIs or API keys. AI only runs through the local subscription CLIs already used in core/buddy.py.
- Never change guest.py or what the guest bot uses unless the request clearly asks for it.
- Add or update tests in tests/ for what you change (tests must never call real AI or the network).
- Do not run git commands. Do not try to restart services.
When done, reply with 2-5 short lines in Vietnamese: what you changed and in which files.

Anii's request:
"""


def env() -> dict:
    return {"PATH": SAFE_PATH, "HOME": os.environ.get("HOME", str(Path.home())), "LANG": "en_US.UTF-8",
            "TMPDIR": os.environ.get("TMPDIR", "/tmp"), "USER": os.environ.get("USER", "")}


async def run(args: list[str], cwd: Path, timeout: int = 120) -> tuple[int, str]:
    p = await asyncio.create_subprocess_exec(*args, cwd=str(cwd), env=env(), stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(p.communicate(), timeout)
    except asyncio.TimeoutError:
        p.kill()
        await p.wait()
        return -9, "quá giờ"
    return p.returncode, out.decode(errors="replace")


async def git(*args: str, cwd: Optional[Path] = None, timeout: int = 120) -> tuple[int, str]:
    return await run(["git", *args], cwd or REPO, timeout)


async def dirty(cwd: Optional[Path] = None) -> list[str]:
    """File đã theo dõi đang có thay đổi chưa lưu (bỏ qua file lạ chưa theo dõi)."""
    _, out = await git("status", "--porcelain", "--untracked-files=no", cwd=cwd)
    return [l[3:] for l in out.splitlines() if l.strip()]


async def ask_codex(folder: Path, request: str) -> tuple[bool, str]:
    """Chạy Codex sửa code trong bản nháp. Trả (chạy xong, lời Codex tóm tắt hoặc lý do lỗi)."""
    outfile = folder.parent / f"{folder.name}_codex.txt"
    outfile.unlink(missing_ok=True)
    code, out = await run(["codex", "exec", "--ignore-user-config", "--skip-git-repo-check", "--ephemeral",
                           "--sandbox", "workspace-write", "-C", str(folder), "--color", "never", "-o", str(outfile),
                           INSTRUCTIONS + request], folder, CODEX_TIMEOUT)
    said = outfile.read_text(errors="replace").strip() if outfile.exists() else ""
    outfile.unlink(missing_ok=True)
    if code != 0:
        return False, ("Codex quá 15 phút, em dừng." if code == -9 else "Codex báo lỗi: " + (said or out[-300:]).strip())
    return True, said


CLAUDE_MODEL = "sonnet"


def claude_env() -> dict:
    e = env()
    e["PATH"] = f"{Path.home()}/.local/bin:" + SAFE_PATH  # lệnh claude cài ở ~/.local/bin
    return e


async def ask_claude(folder: Path, request: str) -> tuple[bool, str]:
    """Chạy Claude Code sửa code trong bản nháp: chỉ Read/Grep/Glob/Edit/Write (không lệnh shell, không mạng), gói đăng ký.
    Trả (chạy xong, lời Claude tóm tắt hoặc lý do lỗi)."""
    args = ["claude", "-p", INSTRUCTIONS + request, "--model", CLAUDE_MODEL, "--tools", "Read,Grep,Glob,Edit,Write",
            "--allowedTools", "Read,Grep,Glob,Edit,Write", "--permission-mode", "acceptEdits", "--setting-sources", "",
            "--strict-mcp-config", "--no-session-persistence", "--output-format", "stream-json", "--verbose"]
    p = await asyncio.create_subprocess_exec(*args, cwd=str(folder), env=claude_env(), stdin=asyncio.subprocess.DEVNULL,
                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(p.communicate(), CODEX_TIMEOUT)
    except asyncio.TimeoutError:
        p.kill()
        await p.wait()
        return False, "Claude quá 15 phút."
    source, said, is_err = None, "", True
    for line in out.decode(errors="replace").splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "system" and d.get("subtype") == "init":
            source = d.get("apiKeySource")
        elif d.get("type") == "result":
            said, is_err = (d.get("result") or "").strip(), bool(d.get("is_error"))
    if source != "none":  # khóa API = có thể tốn tiền thật: không dùng
        return False, "Claude đang chạy bằng khóa API chứ không phải gói đăng ký."
    if p.returncode != 0 or is_err:
        return False, "Claude báo lỗi: " + (said or err.decode(errors="replace")[-300:]).strip()
    return True, said


async def reset_draft(folder: Path) -> None:
    """Bỏ mọi thứ bên sửa trước làm dở trong bản nháp, để bên dự phòng làm lại từ đầu."""
    await git("checkout", "--", ".", cwd=folder)
    await git("clean", "-fdq", "-e", ".venv", cwd=folder)


async def ask_best(folder: Path, request: str) -> tuple[bool, str, str]:
    """Claude sửa trước (chuẩn nhất). Claude hết lượt / lỗi thì Codex làm lại từ đầu. Trả (xong, lời tóm tắt, tên bên sửa)."""
    ok, said = await ask_claude(folder, request)
    if ok:
        return True, said, "Claude"
    await reset_draft(folder)
    ok2, said2 = await ask_codex(folder, request)
    return ok2, (said2 if ok2 else f"Claude: {said[:200]}\nCodex: {said2[:200]}"), "Codex"


async def run_tests(folder: Path) -> tuple[bool, str]:
    code, out = await run(["bash", "tests/run_all.sh"], folder, TEST_TIMEOUT)
    lines = [l for l in out.splitlines() if " pass, " in l]
    passed = sum(int(m.group(1)) for l in lines for m in [re.search(r"(\d+) pass", l)] if m)
    failed = [l for l in lines if not l.endswith(" 0 fail")]
    ok = code == 0 and not failed and bool(lines)
    return ok, (f"{passed} test qua" if ok else "Test hỏng: " + ("; ".join(failed) or out[-300:]))


async def prepare(job: str, request: str, codex=None) -> dict:
    """Bản nháp + AI sửa (Claude trước, Codex dự phòng) + kiểm tra + test. Trả kết quả để Termii báo Anii."""
    codex = codex or ask_best
    folder = WORK / job
    branch = BRANCH.format(job)
    WORK.mkdir(parents=True, exist_ok=True)
    code, out = await git("worktree", "add", "-q", "-b", branch, str(folder), "HEAD")
    if code != 0:
        return {"ok": False, "why": "Không tạo được bản nháp: " + out[-200:]}
    venv = REPO / ".venv"
    if venv.exists():
        (folder / ".venv").symlink_to(venv)  # dùng chung bộ thư viện để chạy test, không chép
    done, said, *who = await codex(folder, request)
    who = who[0] if who else "Codex"
    if not done:
        await discard(job)
        return {"ok": False, "why": said}
    await git("add", "-A", ":!.venv", cwd=folder)
    _, names = await git("diff", "--cached", "--name-only", cwd=folder)
    files = [n for n in names.splitlines() if n.strip()]
    if not files:
        await discard(job)
        return {"ok": False, "why": f"{who} chạy xong nhưng không sửa file nào." + (f"\n{who} nói: {said[:300]}" if said else "")}
    bad = [f for f in files if FORBIDDEN.match(f)]
    if bad:
        await discard(job)
        return {"ok": False, "why": f"{who} đụng vào file không được sửa (" + ", ".join(bad) + "), em bỏ bản này."}
    code, out = await git("commit", "-q", "-m", f"Termii tự cập nhật: {request[:120]}", cwd=folder)
    if code != 0:
        await discard(job)
        return {"ok": False, "why": "Không lưu được bản nháp (hook chặn?): " + out[-300:]}
    tests_ok, tests = await run_tests(folder)
    _, stat = await git("diff", "--stat", "HEAD~1", "HEAD", cwd=folder)
    return {"ok": True, "job": job, "who": who, "said": said, "files": files, "stat": stat.strip().splitlines()[-1] if stat.strip() else "",
            "tests_ok": tests_ok, "tests": tests, "guest": [f for f in files if GUEST_FILES.match(f)]}


async def diff_text(job: str) -> str:
    _, out = await git("diff", "HEAD~1", "HEAD", cwd=WORK / job)
    return out


async def discard(job: str) -> None:
    folder = WORK / job
    await git("worktree", "remove", "--force", str(folder))
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    await git("worktree", "prune")
    await git("branch", "-D", BRANCH.format(job))


async def apply(job: str) -> dict:
    """Gộp bản nháp vào code chính, chạy test; hỏng thì trả lại như cũ. Trả {ok, why, prev, head}."""
    if await dirty():
        return {"ok": False, "why": "Code chính đang có thay đổi chưa lưu (từ phiên làm việc với Claude). Lưu git trước rồi áp dụng lại."}
    _, prev = await git("rev-parse", "HEAD")
    prev = prev.strip()
    code, out = await git("merge", "--no-edit", "-q", BRANCH.format(job))
    if code != 0:
        await git("merge", "--abort")
        return {"ok": False, "why": "Gộp bị xung đột với code hiện tại, em giữ nguyên bản cũ."}
    ok, tests = await run_tests(REPO)
    if not ok:
        await git("reset", "-q", "--hard", prev)  # trước khi gộp code chính sạch (đã kiểm), nên trả lại an toàn
        return {"ok": False, "why": f"Gộp xong thì {tests}. Em trả lại bản cũ rồi."}
    _, head = await git("rev-parse", "HEAD")
    await discard(job)
    return {"ok": True, "prev": prev, "head": head.strip(), "tests": tests}


async def rollback(prev: str, head: str) -> dict:
    """Hủy lần cập nhật gần nhất bằng commit đảo ngược (giữ lịch sử)."""
    if await dirty():
        return {"ok": False, "why": "Code chính đang có thay đổi chưa lưu, em chưa quay lại được."}
    code, out = await git("revert", "--no-edit", f"{prev}..{head}")
    if code != 0:
        await git("revert", "--abort")
        return {"ok": False, "why": "Không quay lại được tự động (đã có thay đổi khác chồng lên)."}
    ok, tests = await run_tests(REPO)
    return {"ok": True, "tests": tests, "tests_ok": ok}


def new_job() -> str:
    return time.strftime("%m%d_%H%M%S")
