# """
# Lua 脚本注册 / 调用测试

# 原来的写法为什么一个用例都没被收集（pytest 输出 "no tests collected"）：

# 1. 函数名 ``is_register`` 不以 ``test_`` 开头。
#    pytest 默认只收集 ``test_*`` 函数，与 ``@pytest.mark.asyncio`` 无关。
# 2. 函数签名 ``(r: redis.Redis)`` 里的 ``r`` 没有对应的 fixture。
#    即使改名成 ``test_is_register``，pytest 也会报 fixture 'r' not found。
#    参数名必须和 fixture 名完全一致，所以这里统一用 ``redis_client``。
# 3. 原来的 fixture 里 Redis 主机/密码是占位符（your_redis_server_host），
#    所以 utils/test_mylock.py 那 8 个用例虽然收集得到，但一跑就连接失败。

# 运行：
#     .venv\\Scripts\\python.exe -m pytest test/lua_scripts.py -v
# """
# import hashlib
# import uuid
# import os, sys
# import pytest
# import pytest_asyncio
# import redis.asyncio as redis
# from config.lua_scripts import LUA_SCRIPTS, acquire_lock

# # 与 main.py 的 lifespan 用同一个实例


# def sha1_of(script: str) -> str:
#     """Redis 的脚本 sha1 是「脚本源码」的 sha1，本地就能算出来用于比对"""
#     return hashlib.sha1(script.encode("utf-8")).hexdigest()


# @pytest_asyncio.fixture
# async def redis_client():
#     client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
#     yield client
#     await client.aclose()


# @pytest.mark.asyncio
# async def test_load_scripts_writes_redis_cache(redis_client):
#     """
#     核心断言：load_scripts() 之后，每个脚本的 sha1 都存在于 Redis 脚本缓存。

#     对照实测：只调用 r.register_script(...) 的话这里是 [False]，
#     因为 register_script 不发任何命令；必须 await r.script_load(...)。
#     """
#     scripts = await load_scripts(redis_client)
# # 
#     assert set(scripts) == set(LUA_SCRIPTS)

#     shas = [sha1_of(src) for src in LUA_SCRIPTS.values()]
#     exists = await redis_client.script_exists(*shas)
#     assert all(exists), f"有脚本没进缓存: {dict(zip(LUA_SCRIPTS, exists))}"


# @pytest.mark.asyncio
# async def test_acquire_lock_callable(redis_client):
#     """
#     预加载返回的 AsyncScript 可直接调用。
#     注意 keys / args 是两个独立的列表，不是平铺参数：
#         await script(keys=[...], args=[...], client=r)
#     """
#     scripts = await load_scripts(redis_client)
#     key = f"test:lock:{uuid.uuid4().hex}"

#     try:
#         # 首次获取 → 1
#         assert await scripts["acquire_lock"](keys=[key], args=["tok-A", 10], client=redis_client) == 1
#         # 同 token 重入 → 2
#         assert await scripts["acquire_lock"](keys=[key], args=["tok-A", 10], client=redis_client) == 2
#         # 换 token 抢 → 0
#         assert await scripts["acquire_lock"](keys=[key], args=["tok-B", 10], client=redis_client) == 0
#         # 释放一层 → 剩余重入次数 1
#         assert await scripts["unlock"](keys=[key], args=["tok-A", 10], client=redis_client) == 1
#         # 再释放 → 0，key 被删除
#         assert await scripts["unlock"](keys=[key], args=["tok-A", 10], client=redis_client) == 0
#         assert await redis_client.exists(key) == 0
#     finally:
#         await redis_client.delete(key)


# @pytest.mark.asyncio
# async def test_acquire_lock_without_preload_still_works(redis_client):
#     """
#     证明预加载只是优化：不预加载（不走 SCRIPT LOAD），
#     直接 register_script 出来的对象照样能跑 —— EVALSHA 未命中会回退 EVAL。
#     """
#     key = f"test:lock:{uuid.uuid4().hex}"
#     script = redis_client.register_script(acquire_lock)  # 本地包装，未落缓存

#     try:
#         assert await script(keys=[key], args=["tok-C", 10], client=redis_client) == 1
#         # EVAL 回退执行后，Redis 自动把它缓存起来了
#         assert await redis_client.script_exists(sha1_of(acquire_lock)) == [True]
#     finally:
#         await redis_client.delete(key)


# @pytest.mark.asyncio
# async def test_seckill_script_stock_and_one_per_user(redis_client):
#     """秒杀脚本：0 成功 / 1 库存不足 / 2 重复下单"""
#     scripts = await load_scripts(redis_client)
#     tag = uuid.uuid4().hex
#     stock_key, user_key = f"test:stock:{tag}", f"test:order:{tag}"

#     try:
#         await redis_client.set(stock_key, 1)  # 只放 1 个库存

#         assert await scripts["seckill_voucher"](keys=[stock_key, user_key], args=["1001"], client=redis_client) == 0
#         assert await redis_client.get(stock_key) == "0"  # 库存真被扣了
#         # 同一用户再抢 → 一人一单拦住
#         assert await scripts["seckill_voucher"](keys=[stock_key, user_key], args=["1001"], client=redis_client) == 2
#         # 换个用户 → 库存不足
#         assert await scripts["seckill_voucher"](keys=[stock_key, user_key], args=["1002"], client=redis_client) == 1
#     finally:
#         await redis_client.delete(stock_key, user_key)


# @pytest.mark.asyncio
# async def test_fastapi_lifespan_registers_scripts():
#     """
#     端到端：直接进入任务真正的 lifespan 上下文，验证 main.py 启动后
#     app.state.lua_scripts 已就绪，并顺手调用一次端点函数。

#     这里故意不用 Starlette TestClient —— Starlette 1.6 起它要求 httpx2 包，
#     而「验证 lifespan」根本不需要 HTTP 客户端。
#     """
#     from main import app, hello

#     async with app.router.lifespan_context(app):
#         # lifespan 已跑完，脚本对象应挂在 app.state 上
#         assert set(app.state.lua_scripts) == set(LUA_SCRIPTS)
#         # 端点本身照常可用
#         assert await hello() == {"msg": "hello world"}

#     # 退出后连接池已断开（不抛异常即为通过）

import os, sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import redis.asyncio as redis
from config.settings import REDIS_URL
import asyncio
from schemas.voucher import Order

r = redis.Redis.from_url(REDIS_URL, decode_responses=True)

async def read_pending():
    resp = await r.xreadgroup("g1", "c1", {"stream.order": "0"}, 1)
    msgs = resp[0][1]
    for id, data in msgs:
        print(id, data)

        print(Order.model_validate(data))
if __name__ == "__main__":
    asyncio.run(read_pending())
