import asyncio
import redis.asyncio as redis
from pathlib import Path
import sys, os
from sqlalchemy import select
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.settings import REDIS_URL
from config import db
from models.blog import Follow
from datetime import datetime


async def show_zrange(r: redis.Redis):
    result = await r.zrange("blog:liked:4", 0, 9)
    print(result)


async def test1():
    async with db.AsyncSessionLocal() as session:
        fans_ids = (await session.execute(
                select(Follow.user_id)
                .where(Follow.follow_user_id == 6)
                )).scalars().all()
        for fans_id in fans_ids:
            print(fans_id)

async def test2(r: redis.Redis):
    key = "sign:6:2026:10"
    today = datetime.now().date().day
    print(await r.getbit(key, 11))
    # val = (await r.bitfield(key).get(f"u{today}", 0).execute())[0]
    # u{day}: bit0 = 今天，往高位依次是昨天、前天…
    val = (await r.bitfield_ro(key, f"u{today}", 0))[0] or 0
    print(val, format(val, "b"))
    # 今天没签 → 先跳掉最低位（今天），数的是「截止昨天」的连续天数。
    val_back = val
    count = 0
    if not(val & 1):
        val >>= 1

    while val & 1:
        count += 1
        val >>= 1

    print(f"用户连续签到{count}天, 签到记录为：{bin(val_back)}")

async def test3(r: redis.Redis):
    key = "sign:6:2026:10"
    today = datetime.now().date().day
    print(await r.getbit(key, 11))
    # val = (await r.bitfield(key).get(f"u{today}", 0).execute())[0]
    # u{day}: bit0 = 今天，往高位依次是昨天、前天…
    val = (await r.bitfield_ro(key, f"u{today}", 0))[0] or 0
    print(val, format(val, "b"))

r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
asyncio.run(test3(r))