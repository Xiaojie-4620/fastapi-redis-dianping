import redis.asyncio as redis
import sys, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.settings import REDIS_URL
from config import redis_constant
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from config.db import AsyncSessionLocal
from models.blog import Shop
import asyncio
from collections import defaultdict

async def load_shop_data(r: redis.Redis):
    async with AsyncSessionLocal() as session:
        stmt = select(Shop.type_id, Shop.x, Shop.y, Shop.id)
        rows = (await session.execute(stmt)).all()
        grouped = defaultdict(list)

        for row in rows:
            grouped[row.type_id].append(row)
        # 3. 按分类批量写入 Redis GEO
        for tp, shops in grouped.items():
            key = f"{redis_constant.SHOP_GEO_PREFIX}{tp}"
            values = []

            for shop in shops:
                # shopes [type_id, 经度， 纬度, 店铺id]
                values.extend(list(shop[1:]))

            print(key, values)
            await r.geoadd(key, values)

async def main():
    async with redis.Redis.from_url(REDIS_URL, decode_responses=True) as client:
        await load_shop_data(client)


if __name__ == "__main__":
    asyncio.run(main())
    