"""
Ảnh minh hoạ cho bài X: nhờ Antigravity (gói Google, không khóa API) vẽ bằng công cụ tạo ảnh của nó.

Quy tắc ảnh: không chữ (AI hay viết sai), không người thật, không logo công ty / sàn, khổ ngang 16:9, phong cách biên tập hiện đại.
Antigravity lưu ảnh trong thư mục cuộc trò chuyện (~/.gemini/antigravity-cli/brain/<mã>/): bot chờ ảnh xuất hiện rồi chép về
data/xteam_images/. Không dùng ảnh từ bài báo (bản quyền).
"""

import asyncio
import json
import shutil
import time
from pathlib import Path
from typing import Optional

from core.config import DATA_DIR
from xteam import ai

BRAIN = Path.home() / ".gemini" / "antigravity-cli" / "brain"
OUT = DATA_DIR / "xteam_images"
WAIT = 180
MODEL = "gemini-3.8-flash-low"

PROMPT = """Use your image generation tool to create ONE image for a crypto / Web3 news post on X.
Story: {story}
Style: looks like a real news photograph from Reuters / Bloomberg: photorealistic, natural light, real-world setting and objects
(trading desk, city, conference stage, hardware, documents, coins on a table…), shallow depth of field, landscape 16:9.
NOT a glossy 3D render, NOT neon sci-fi, NOT abstract glowing symbols.
Strict rules: NO text, letters, numbers or captions anywhere in the image. NO real people or faces of real people.
NO company, exchange or brand logos (generic coin shapes are fine). Nothing misleading (no fake charts with specific numbers).
Generate it, wait until the image is ready, then reply only: DONE"""


def _images(folder: Path) -> list[Path]:
    return sorted((p for p in folder.glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")),
                  key=lambda p: p.stat().st_mtime)


async def make(story: str, name: str) -> Optional[Path]:
    """Vẽ ảnh cho câu chuyện. Trả đường dẫn ảnh (data/xteam_images/<name>.<đuôi>) hoặc None nếu không được."""
    if not ai.agy_ok():
        return None
    code, out, err = await ai._run(["agy", "-p", PROMPT.format(story=story[:600]), "--model", MODEL, "--output-format", "json",
                                    "--print-timeout", f"{WAIT}s", "--sandbox", "--disable-slash-commands"], timeout=WAIT + 20)
    try:
        cid = json.loads(out.strip().splitlines()[-1]).get("conversation_id") if out.strip() else None
    except ValueError:
        cid = None
    if not cid or not str(cid).replace("-", "").isalnum():
        return None
    folder = BRAIN / str(cid)
    end = time.time() + WAIT
    found: list[Path] = []
    while time.time() < end:
        found = _images(folder) if folder.exists() else []
        if found:
            await asyncio.sleep(3)  # chờ ghi xong file
            found = _images(folder)
            break
        await asyncio.sleep(5)
    if not found:
        return None
    OUT.mkdir(parents=True, exist_ok=True)
    src = found[-1]
    dest = OUT / f"{name}{src.suffix.lower()}"
    shutil.copyfile(src, dest)
    return dest
