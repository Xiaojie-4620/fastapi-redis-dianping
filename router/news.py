import asyncio
from time import time
from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
import config.cache as cache
import json
import config.db as db
from crud import news
import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession
from models.news import News
from utils import redis_tool, redis_ops
from schemas.news import CategoryItems, NewsItems
from schemas.cache import RedisNewsData
from dotenv import load_dotenv
import os

load_dotenv()  # 加载 .env 文件中的环境变量

new_router = APIRouter(
    prefix="/api/news",
    tags=["news_op"]
)

@new_router.get("/detail")
async def get_news_by_id(
    id: int, 
    db: AsyncSession = Depends(db.asyncSession), 
    r: redis.Redis = Depends(cache.redis_client)
):
    KEY = f"News:{id}"
    LOCK_KEY = f"LOCK:Mews:{id}"
    resp = await redis_ops.get_json(
        r,
        KEY,
        LOCK_KEY,
        lambda: news.get_news_by_id(id, db), # 使用 lambda 将其包装成一个无参函数，让 get_json 在需要的时候再去执行它。
        NewsItems
    )
    if not resp:
        return {"msg": 400, "data": None, "detail": "不存在，或者服务繁忙"}
    else:
        return {"msg": 200, "data": resp}


@new_router.get("/category")
async def get_category(
    db: AsyncSession = Depends(db.asyncSession),
    r: redis.Redis = Depends(cache.redis_client)
):
    LOCK_KEY = "LOCK:News:Category:List"
    # 热点数据，首页的新闻分类
    KEY = "News:Category:List" 
    resp = await redis_ops.get_json_logic(
        r,
        lambda: news.get_category(db),
        KEY,
        LOCK_KEY,
        RedisNewsData,
        CategoryItems,
        10
    )
    if resp:
        return {"msg": 200, "data": resp}
    return {"msg": 400, "data": None}


    """
    防止缓存穿透的写法
    KEY = f"News:{id}"
        # 查询缓存
        res = await r.get(KEY)
        # 缓存命中
        if res is not None:
            if res == "null":
                # 命中了约定的空值标记，直接返回，防止穿透
                return {"msg": 400, "data": None}
            else:
                 # 命中正常数据，注意这里要反序列化缓存中的字符串
                data = json.loads(res)
                return {"msg": 200, "data": data}
        # 缓存未命中，需要查找数据库
        result = await crud.get_good_by_id(id, db)
        # 数据库中也没有，缓存空值（必须设置较短的过期时间）
        if result is None:
            await r.setex(KEY, 60, "null")
            return {"msg": 400, "data": None}
    
        # 数据库有数据，缓存正常数据
        await r.setex(KEY, GOOD_TTL, json.dumps(result))
        return {"msg": 200, "data": result}
    """
    
# @new_router.post("/update")
# async def update_news(
#     news_info: NewsRequest,
#     db: AsyncSession = Depends(db.asyncSession), 
#     r: redis.Redis = Depends(cache.redis_client)
# ):
#     news_id = news_info.id
#     if not news_id:
#         return {"msg": "id not exist", "data": None}
#     KEY = f"News:{news_id}"
#     news = News.model_validate(news_info, from_attributes = True)
#     await db.add(news)
#     db.refresh(news)

#     await r.delete(KEY)

#     return {"msg": "successfully update", "data": news}