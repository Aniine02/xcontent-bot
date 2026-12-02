"""
Cấu hình hệ thống cho x_ai_agent_team.
Mọi key/token CHỈ đọc từ file .env (không viết cứng trong code).
"""

import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# Nội quy & vai trò
CLAUDE_MD_PATH = BASE_DIR / "CLAUDE.md"
RESEARCH_ROLE_PATH = BASE_DIR / "agents" / "nghien-cuu" / "VAI_TRO.md"
CONTENT_ROLE_PATH = BASE_DIR / "agents" / "content" / "VAI_TRO.md"

# Thư mục xuất file
RESEARCH_INBOX = BASE_DIR / "agents" / "nghien-cuu" / "inbox"
CONTENT_INBOX = BASE_DIR / "agents" / "content" / "inbox"
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "agent.db"

for _d in (RESEARCH_INBOX, CONTENT_INBOX, DATA_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


# Telegram
TELEGRAM_BOT_TOKEN = _env("TELEGRAM_BOT_TOKEN")
# Bot riêng của Termii (lịch nhắc, lịch mint, note, todo). Để trống thì bot chính lo phần nhắc lịch.
TERMII_BOT_TOKEN = _env("TERMII_BOT_TOKEN")
# Bot thư ký công khai cho khách (guest.py): token riêng, database riêng data/guests.db
GUEST_BOT_TOKEN = _env("GUEST_BOT_TOKEN")
# Danh sách Telegram user ID được phép dùng bot, cách nhau bởi dấu phẩy
ALLOWED_USER_IDS = {
    int(x) for x in _env("ALLOWED_TELEGRAM_USER_IDS").split(",") if x.strip().isdigit()
}

# Claude (SDK tự đọc ANTHROPIC_API_KEY từ môi trường)
ANTHROPIC_API_KEY = _env("ANTHROPIC_API_KEY")
CLAUDE_MODEL = _env("CLAUDE_MODEL", "claude-sonnet-5-5")              # nghiên cứu, sửa báo cáo, hỏi thêm
CLAUDE_MODEL_WRITER = _env("CLAUDE_MODEL_WRITER") or CLAUDE_MODEL       # viết tweet
# Mức độ suy nghĩ: low | medium | high | xhigh | max (càng cao càng kỹ nhưng chậm và tốn hơn)
RESEARCH_EFFORT = _env("RESEARCH_EFFORT", "medium")
WRITER_EFFORT = _env("WRITER_EFFORT", "low")
WEB_SEARCH_MAX_USES = int(_env("WEB_SEARCH_MAX_USES", "8"))
WEB_FETCH_MAX_USES = int(_env("WEB_FETCH_MAX_USES", "5"))

# Nguồn dữ liệu (tùy chọn)
COINGECKO_API_KEY = _env("COINGECKO_API_KEY")  # key Demo miễn phí

# X (Twitter) API - đọc dữ liệu (Bearer) và đăng bài (OAuth 1.0a)
X_BEARER_TOKEN = _env("X_BEARER_TOKEN")
X_API_KEY = _env("X_API_KEY")
X_API_SECRET = _env("X_API_SECRET")
X_ACCESS_TOKEN = _env("X_ACCESS_TOKEN")
X_ACCESS_TOKEN_SECRET = _env("X_ACCESS_TOKEN_SECRET")

# Bài đăng
TWEET_MAX_CHARS = int(_env("TWEET_MAX_CHARS", "280"))  # 280 nếu không có X Premium
DEFAULT_TWEET_LANGUAGE = _env("DEFAULT_TWEET_LANGUAGE", "en")  # en | vi

# Chi phí: giá niêm yết USD / 1 triệu token (input, output, cache read, cache write 5 phút)
PRICES = {
    "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0),
    "claude-sonnet-5-5": (2.0, 10.0, 0.20, 2.5),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
}
WEB_SEARCH_PRICE = 10.0 / 1000
# Trần cứng tiền Claude trong 30 ngày gần nhất: chạm mức này thì bot dừng mọi việc dùng API
MONTHLY_BUDGET_USD = float(_env("MONTHLY_BUDGET_USD", "2"))

# Giờ gửi bản tin mint mỗi sáng (giờ VN, HH:MM). Để trống thì tắt.
MINT_DIGEST_AT = _env("MINT_DIGEST_AT", "08:00")
# Tin buổi tối của Termii "Mai Anii có..." (giờ VN, HH:MM). Để trống thì tắt. Không có gì thì không gửi.
TERMII_EVENING_AT = _env("TERMII_EVENING_AT", "21:00")


def slugify(text: str) -> str:
    """Chuyển chuỗi tiếng Việt thành slug không dấu nối bằng dấu gạch ngang (-)."""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("utf-8")
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return text[:60] or "chu-de"


def get_timestamp() -> str:
    """Trả về timestamp định dạng YYMMDD_HHMM."""
    return datetime.now().strftime("%y%m%d_%H%M")


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")
