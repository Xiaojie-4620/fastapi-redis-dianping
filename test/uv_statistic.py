import asyncio
import redis.asyncio as redis
from config.settings import REDIS_URL
from tqdm.asyncio import tqdm_asyncio
r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
async def test1(r: redis.Redis):
    id = 1
    key = "test"
    total_batch = 10000
    batch_size = 100

    # 创建异步进度条
    pbar = tqdm_asyncio(total = total_batch, desc="写入 HLL", unit="batch")

    for _ in range(total_batch):
        pipe = r.pipeline(transaction=False)
        for _ in range(batch_size):
            pipe.pfadd(key, id)
            id += 1
        await pipe.execute()
        pbar.update(1) # 每完成一个批次，进度条前进一格
        await asyncio.sleep(0.1)
    pbar.close()

    # 计算
    resp = await r.pfcount(key)
    print(f"百万uv统计的结果为：{resp}, 误差为：{(1000000 - resp) / 1000000 * 100}%")

asyncio.run(test1(r))