"""
统一响应体工具（沿用项目现有风格：{"msg": ..., "data": ..., "detail": ...}）

msg 直接承载 HTTP 语义码：200 成功 / 400 业务失败 / 401 未登录 / 404 不存在 / 500 异常。
前一版 user.py、news.py 是手写字典，这里抽个函数，秒杀相关的接口统一用它。
"""
from typing import Any, Optional


def ok(data: Any = None, msg: int = 200) -> dict:
    return {"msg": msg, "data": data, "detail": None}


def fail(msg: int = 400, detail: Optional[str] = None) -> dict:
    return {"msg": msg, "data": None, "detail": detail}
