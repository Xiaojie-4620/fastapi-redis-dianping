import asyncio
from contextlib import asynccontextmanager
from fastapi import Request
import redis.asyncio as redis
from config.settings import REDIS_URL


async def redis_client(request: Request):
    async with redis.Redis(connection_pool=request.app.state.redis_pool) as client:
        yield client


if __name__ == "__main__":
    async def test():
        r = redis.Redis.from_url(REDIS_URL, decode_responses=True)

        resp1 = await r.get("test")
        resp2 = await r.get("hhh")
        print(resp1, resp2)

    asyncio.run(test())
