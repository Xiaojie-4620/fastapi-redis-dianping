from typing import Any, Callable, TypeVar, Type
import os, sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
import redis.asyncio as redis
from config.settings import REDIS_URL
import json
from random import randint
from time import time
from config.db import AsyncSessionLocal
from crud import news
from utils import redis_tool
import asyncio
from dotenv import load_dotenv
import os

load_dotenv()

# 定义一个类型变量 T，它必须是 BaseModel 或其子类
T = TypeVar('T', bound=BaseModel)  # 用于类型提示，表示任意类型


async def set_json(r: redis.Redis, key: str, value, expire_time: int = 10):
    """
    将 Python 对象序列化为 JSON 字符串并存入 Redis
    :param r: Redis 客户端实例
    :param key: Redis 键
    :param value: Python 对象
    :param expire_time: 过期时间（秒），如果为 None 则不设置过期时间
    """
    to_json = jsonable_encoder(value)  # 将 Pydantic 模型或其他 Python 对象转换为可序列化的字典
    cache_data = json.dumps(to_json, ensure_ascii=False)  # 序列化为 JSON 字符串
    ttl = expire_time + randint(1, 5)
    await r.set(key, cache_data, ex=ttl)  # 存入 Redis 并设置过期时间, 加入一个随机数，防止缓存雪崩


async def set_json_logic(r: redis.Redis, key: str, value, expire_time: int = 30):
    """
    将 Python 对象序列化为 JSON 字符串并存入 Redis，并增加一个逻辑过期时间的字段
    """
    raw_data = jsonable_encoder(value)  # 序列化为 JSON 字符串
    cache_data = json.dumps({
        "data": raw_data,
        "expire_time": int(time()) + expire_time  # 逻辑过期时间戳
    })

    await r.set(key, cache_data, ex=3600)

#  通过让 model 参数变为可选，你的缓存工具就同时具备了两种能力：
async def get_json(
        r: redis.Redis, 
        key: str, 
        lock_key: str,
        db_fallback: Callable, 
        model: Type[T] | None = None
    ) -> Any:
    """
    将 Redis 中的 JSON 字符串反序列化为 Python 对象
    """
    def _parse_cache(data: str) -> T | dict | None:
        """
        通用缓存查询工具（内置双重检查防击穿 + 空值防穿透）
        """
        if data == 'null':
            return None
        json_data = json.loads(data)
        if model:
            return model.model_validate(json_data, from_attributes=True)
        return json_data

    # 1. 查缓存
    data = await r.get(key)

    # 1.1 缓存命中
    if data:
        return _parse_cache(data) # type:ignore
    
    # 2 缓存未命中, 实现缓存重建（预防缓存击穿）
    mutex = await redis_tool.acquire_lock(lock_key, r, 10) # 尝试获取互斥锁
    if mutex is None:
        await asyncio.sleep(0.1)  # 没抢到锁：短暂休眠后重试读取缓存（给抢到锁的线程一点时间重建）
        cached = await r.get(key)
        if cached:
            return _parse_cache(cached) # type:ignore
        
        return None  # 如果重试后依然没有，说明系统繁忙或重建失败
    
    # 3 抢到锁，开启后台任务重建缓存
    try:
        double_check = await r.get(key)  # 双重检查：防止在等锁期间，其他请求已经重建了缓存
        if double_check:
            return _parse_cache(double_check) # type:ignore
        
        # 缓存未命中，需要查找数据库
        result = await db_fallback()
        if result is None:
            await r.set(key, "null", ex = 60)  # 数据库中也没有，缓存空值（必须设置较短的过期时间）
            return None
        # 数据库有数据，缓存正常数据
        data2cache = model.model_validate(result, from_attributes=True) if model else result
        await r.set(key, json.dumps(jsonable_encoder(data2cache), ensure_ascii=False), ex=600)
        return data2cache
    finally:
        # 无论是否发生异常，都要释放锁
        await redis_tool.release_lock(lock_key, mutex, r)


async def get_json_logic(
        r: redis.Redis, 
        db_fallback: Callable,
        key: str,
        lock_key: str,
        cache_model: Type[T], # 缓存对象类型
        data_model: Type[T] | None = None, # 数据对象类型
        expire_time: int = 30 # 首次访问要直接建立缓存
    ):
    """
    将 Redis 中的 JSON 字符串反序列化为 Python 对象，并检查逻辑过期时间
    如果过期，则进行重建
    """
    
    def _parse_data(data_dict) -> T | list[T] | dict | None:
        """
        内部辅助函数：统一处理反序列化（只处理字典，不再做 json.loads）
        """
        if data_dict is None:
            return None
        if data_model:
            # 兼容列表和单个对象
            if isinstance(data_dict, list):
                return [data_model.model_validate(item, from_attributes=True) for item in data_dict]
            return data_model.model_validate(data_dict, from_attributes=True)
        return data_dict
    
    # 1. 先查缓存
    data = await r.get(key)
    if not data:
        # 2. 缓存未命中（首次访问，或者物理 key 被删除）
        mutex = await redis_tool.acquire_lock(lock_key, r, 10) # 尝试获取互斥锁
        if mutex is None:
            # 没抢到锁：短暂休眠后重试读取缓存（给抢到锁的线程一点时间重建）
            await asyncio.sleep(0.1)
            cached = await r.get(key)
            if cached:
                cache_obj = json.loads(cached)
                return _parse_data(cache_obj.get("data"))
                # 如果重试后依然没有，说明系统繁忙或重建失败
            return None
        else:
            try:
                # 获取互斥锁成功，则执行缓存重建的相关操作
                json_data = await r.get(key) # 双重检查：防止在等锁期间，其他请求已经重建了缓存
                if not json_data:
                    # 首次访问，查询数据库
                    result = await db_fallback()
                    # 数据库也没有
                    if not result:
                        await r.set(key, "null", ex=60)
                        return None
                    # 重构缓存对象
                    new_cache_obj = {
                        "data": jsonable_encoder(result),
                        "expire_time": int(time()) + int(os.getenv("LONG_LOGICAL_TTL")) # 逻辑过期时间戳 #type:ignore
                    }
                    # 写入 redis
                    json_data = json.dumps(jsonable_encoder(new_cache_obj), ensure_ascii=False)
                    await r.set(key, json_data, ex = int(os.getenv("LONG_PHYSICAL_TTL")))  # 设置物理过期时间 #type:ignore
                    return _parse_data(result)
                    
            except Exception as e:
                print(f"重建缓存失败：{e}")
                return None
            finally:
                await redis_tool.release_lock(lock_key, mutex, r) # 无论是否发生异常，都要释放锁
    # 如果结果是空，则返回 None
    if data == 'null':
        return None
    
    # 3. 缓存命中，反序列化
    try:
        cache_obj = json.loads(data) # type:ignore
        category_data = cache_obj.get("data")
        logic_expire_time = cache_obj.get("expire_time", 0)
    except Exception as e:
        print(f"Error deserializing cache data: {e}")
        return None
    
    # 使用预定义的函数处理数据
    parsed_data = _parse_data(category_data)

    current_time = int(time()) # 当前时间的时间戳
    if current_time < logic_expire_time:
        # 4. 缓存未过期，直接返回缓存数据
        return parsed_data

    # 5. 缓存过期，尝试异步重建
    mutex = await redis_tool.acquire_lock(lock_key, r, 10)
    if mutex:
        # 获取异步锁成功 --> 开启独立线程/协程去重建缓存
        # 这里可以使用 asyncio.create_task 来创建一个后台任务
        asyncio.create_task(redis_tool.rebuilt_cache(key, lock_key, r, mutex, db_fallback, cache_model, int(os.getenv("LONG_LOGICAL_TTL")))) # type: ignore

        # 立即返回旧数据 (牺牲一致性，保证可用性)
        return parsed_data
    else:
        # 获取锁失败，说明其他线程正在重建缓存，直接返回旧数据
        return parsed_data
    

# if __name__ == "__main__":
#     from schemas.test import UserTest
#     async def test():
#         data = UserTest(username="test", hobby="tableTennis" ,gender="male")
#         r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
#         await set_json(r, "test", data, 10)

#         await asyncio.sleep(0.3)
#         async with AsyncSessionLocal() as session:
#             data = await get_json(r, "test", lambda: news.get_news_by_id(1, session), UserTest)
#         print(data, type(data))

#     asyncio.run(test())