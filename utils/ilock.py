import redis.asyncio as redis
import os
from pathlib import Path
import uuid

_RESOURCE_DIR = Path(__file__).resolve().parent.parent / "resource"
_UNLOCK_LUA_PATH = _RESOURCE_DIR / "unlock.lua"
_UNLOCK_LUA_SOURCE = _UNLOCK_LUA_PATH.read_text(encoding="utf-8")

class ILock:
    r: redis.Redis
    name: str
    key_prefix: str = "mutexlock:"

    def __init__(self, r: redis.Redis, name: str):
        """
        初始化类型, 注册lua脚本
        r: redis 连接
        name: 锁的后缀
        """
        self.name = name
        self.r = r
        self._unlock_scripts = r.register_script(_UNLOCK_LUA_SOURCE)

    async def tryLock(self, timeoutSec: int) -> tuple[(bool, str)]:
        """
        parameters:
            - timeoutSec: 锁的过期时间
        return:
            返回一个布尔类型的值，代表是否成功获取锁
        """
        # concat key
        key = self.key_prefix + self.name
        # 获取当前线程id作为 value  这样不安全，使用uuid
        value = uuid.uuid4().hex
        resp = await self.r.set(key, value, ex=timeoutSec, nx=True)
        return resp is True, value

    async def unlock(self, val: str):
        """
        判断锁的值和键是否对应，原子操作（查找+删除）<br>
        paras:

            - val: 键中存储的值
        """
        await self._unlock_scripts([self.key_prefix + self.name], [val])