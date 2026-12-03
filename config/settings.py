import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")


def require_setting(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"请在环境变量或项目根目录的 .env 中填写 {name}")
    return value
