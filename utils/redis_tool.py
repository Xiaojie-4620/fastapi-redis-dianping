import json
from typing import Callable, TypeVar
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
import redis.asyncio as redis
from config.settings import REDIS_URL
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
import asyncio
import time
from dotenv import load_dotenv
import os
from config.db import AsyncSessionLocal
from crud import news
from schemas.news import CategoryItems

load_dotenv()  # 加载 .env 文件中的环境变量

T = TypeVar('T', bound=BaseModel)  # 用于类型提示，表示任意类型

async def acquire_lock(
    lock_key: str, 
    r: redis.Redis,
    expire_time: int = 10,
) -> str | None:
    """
    尝试获取分布式锁
    :param lock_key: 锁的 Redis Key（如 lock:shop:shop_1）
    :param expire_time: 锁过期时间（秒），防止死锁
    :return: 锁的唯一标识（解锁时需匹配），获取失败返回 None
    """
    lock_value = str(uuid.uuid4()) #  生成唯一标识，确保只有持有者能解锁
    # SET key value NX PX：NX=不存在时设置，PX=过期时间（毫秒）
    result = await r.set(lock_key, lock_value, nx=True, ex=expire_time)
    return lock_value if result else None

async def release_lock(
    lock_key: str, 
    lock_value: str,
    r: redis.Redis
):
    """
    释放分布式锁（Lua 脚本保证原子性）
    :param lock_key: 锁的 Redis Key
    :param lock_value: 加锁时的唯一标识
    """
    lua_script = """
    if redis.call('get', KEYS[1]) == ARGV[1] then
        return redis.call('del', KEYS[1])
    else
        return 0
    end
    """
    await r.eval(lua_script, 1, lock_key, lock_value)


async def rebuilt_cache(
    key: str,
    lock_key: str,
    r: redis.Redis,
    lock_value: str,
    db_fallback: Callable,
    model: type[T],
    expire_time: int = 10 * 60  # 默认逻辑过期时间为10分钟
):
    """
    后台异步任务，进行数据库查询并更新缓存
    """
    try:
        print(f"===后台任务：正在重建缓存 {key}===")

        # 查询数据库
        result = await db_fallback()
        # 构建新的缓存对象
        new_cache_obj = {
            "data": [model.model_validate(item, from_attributes = True) for item in result],
            "expire_time": int(time.time()) + expire_time # 逻辑过期时间戳
        }

        await r.setex(key, int(os.getenv("LONG_PHYSICAL_TTL")), json.dumps(jsonable_encoder(new_cache_obj), ensure_ascii=False))  # 设置物理过期时间 #type:ignore

        print(f"===后台任务：缓存 {key} 重建完成===")
    except Exception as e:
        print(f"===后台任务：缓存 {key} 重建失败，错误: {e}===")
    finally:
        # 释放锁
        await release_lock(lock_key, lock_value, r)
        print(f"===后台任务：锁 {lock_key} 已释放===")


if __name__ == "__main__":
    async def worker(worker_id, r):
        """模拟一个工作线程/请求"""
        print(f"[Worker {worker_id}] 🚀 开始尝试获取锁...")
        # 1. 尝试获取锁
        val = await acquire_lock("haha", r, 10)
        if val is None:
            print(f"[Worker {worker_id}] ❌ 获取锁失败 (被其他人占用)，任务结束。")
            return False
        # 2. 获取成功
        print(f"[Worker {worker_id}] ✅ 获取锁成功! ID: {val[:8]}...")
        # 3. 模拟业务耗时（查数据库、写缓存等）
        print(f"[Worker {worker_id}] ⏳ 正在执行业务逻辑 (休眠3秒)...")
        await asyncio.sleep(3) 
        # 4. 释放锁
        await release_lock("haha", val, r)
        print(f"[Worker {worker_id}] 🔓 锁已释放。")
        return True

    async def test():
        # r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
        # val = await acquire_lock("haha", r, 10) # 69d91189-027a-4487-8b59-4a95cd1a33db
        # if val is None:
        #     exit(0)
        # print(val)
        # time.sleep(10)
        # await release_lock("haha", val, r)
        # 连接 Redis
        r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
        print("="*40)
        print("🔥 开始并发测试：启动 20 个并发任务")
        print("="*40)
        start_time = time.time()
        # 创建 20 个并发任务
        tasks = [worker(i, r) for i in range(5)]
        # 并发执行所有任务
        results = await asyncio.gather(*tasks)
        end_time = time.time()
        print("="*40)
        success_count = sum(results)
        fail_count = len(results) - success_count
        print(f"🏁 测试结束！总耗时: {end_time - start_time:.2f}秒")
        print(f"🏆 成功执行者: {success_count} 人 (应该是1人)")
        print(f"💀 失败(被拦截)者: {fail_count} 人 (应该是19人)")
        print("="*40)
    
    asyncio.run(test())
    