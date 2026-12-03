"""
图片上传的共用逻辑 —— 笔记配图（/api/blog/upload）和用户头像（/api/user/avatar）都用它。

为什么抽出来：这两个接口要做的事一模一样 —— 校验扩展名和大小、按 年/月 分目录存盘、
拼出一个能直接放进 <img src> 的相对路径。差别只有「谁在上传、传来干什么」，
所以实现只留一份，规则要改（比如提高大小上限、加格式）只改这里。

存盘位置：<项目根>/static/uploads/年/月/uuid.ext，
返回的是相对路径 /static/uploads/年/月/uuid.ext —— 和 main.py 里
app.mount("/static", StaticFiles(directory=STATIC_DIR)) 对应，
前端 vite.config.ts 也有 /static 的代理，所以能直接当 <img src> 用。

⚠️ 这里的 ALLOWED_EXT / MAX_IMAGE_SIZE 跟前端 types/note.ts 的
NOTE_IMAGE_EXT / NOTE_IMAGE_MAX_BYTES 是同一套规则（两边都改了才算改完）。
"""
from datetime import datetime
from pathlib import Path
import uuid

from fastapi import UploadFile

UPLOAD_ROOT = Path(__file__).resolve().parent.parent / "static" / "uploads"
MAX_IMAGE_SIZE = 5 * 1024 * 1024  # 5MB
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}


class UploadError(Exception):
    """上传校验失败。

    只带一句给人看的中文说明，由路由翻译成 result.fail(400, e.message) ——
    这样「什么算合法上传」留在这一层，HTTP 状态码的事留给路由。
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


async def save_upload_image(file: UploadFile) -> str:
    """校验并保存一张图片，返回可以直接放进 <img src> 的相对路径。

    校验失败抛 UploadError；写盘失败（磁盘满、权限）不捕获，让它自然变成 500 ——
    那是真故障，不该伪装成 400 让用户以为是自己传错了。
    """
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise UploadError(f"不支持的图片格式：{ext or '(without extension)'}")

    content = await file.read()
    if not content:
        raise UploadError("图片文件为空")
    if len(content) > MAX_IMAGE_SIZE:
        raise UploadError(
            f"图片文件过大，最大 {MAX_IMAGE_SIZE / 1024 / 1024:.1f}MB"
        )

    # 按 年/月 分目录：一个目录里堆几万个文件，ls 和备份都会很痛苦
    sub = f"{datetime.now():%Y/%m}"
    dir_path = UPLOAD_ROOT / sub
    dir_path.mkdir(parents=True, exist_ok=True)

    # 文件名用 uuid 而不是原名：原始文件名可能重复、可能带奇奇怪怪的字符、
    # 还可能泄露上传者的信息。扩展名已经单独校验过了，这里拼回去用。
    name = f"{uuid.uuid4().hex}{ext}"
    (dir_path / name).write_bytes(content)

    return f"/static/uploads/{sub}/{name}"
