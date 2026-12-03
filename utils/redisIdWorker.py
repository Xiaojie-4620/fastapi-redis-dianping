import asyncio
from concurrent.futures import ThreadPoolExecutor
import os, sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.settings import REDIS_URL
from datetime import datetime, timezone
import time
import redis.asyncio as redis
from fastapi import Depends
from config.cache import redis_client

BEGIN_TIMESTAMP = 1640966400

async def nextId(
        prefix: str, # 业务前缀 
        r: redis.Redis = Depends(redis_client) # redis 连接
    ):
    # 获取当前时间戳 统一使用 UTC 时间戳
    curr_timpstamp = int(datetime.now(timezone.utc).timestamp()) - BEGIN_TIMESTAMP
    # 生成序列号---以 icr:业务前缀:年:月:日 为 key，利用 Redis 的 increment 命令进行原子自增。
    date = datetime.now().strftime("%Y:%m:%d")
    count  = await r.incr(f"icr:{prefix}:{date}")

    if count is None:
        return RuntimeError("redis INCR operation failed")

    # 拼接返回id---时间戳左移 32 位（腾出低 32 位给序列号），然后与序列号进行按位或运算
    return (curr_timpstamp << 32) | (count & 0xFFFFFFFF)

# --- 压力测试核心逻辑 ---
async def run_benchmark(total_requests: int, concurrency: int, prefix: str):
    """
    total_requests: 总请求数
    concurrency: 并发协程数
    """
    # 1. 建立 Redis 连接池 (生产环境建议用连接池)
    # decode_responses=True 让返回值为字符串，但 incr 返回的是 int，这里其实无所谓
    pool = redis.ConnectionPool.from_url(REDIS_URL, decode_responses=True)
    r = redis.Redis(connection_pool=pool)

    print(f"🚀 开始压测: 总请求={total_requests}, 并发数={concurrency}")
    print(f"🔗 Redis Ping: {await r.ping()}")

    # 用于存储所有生成的 ID，检测重复
    id_set = set()
    duplicates = []
    
    # 信号量控制并发度，防止瞬间打爆 Redis 或本地端口
    semaphore = asyncio.Semaphore(concurrency)

    async def worker(worker_id):
        async with semaphore:
            try:
                # 每个 worker 执行一部分任务
                tasks_per_worker = total_requests // concurrency
                for _ in range(tasks_per_worker):
                    new_id = await nextId(prefix, r)
                    print(bin(new_id))
                    # 检查重复
                    if new_id in id_set:
                        duplicates.append(new_id)
                    else:
                        id_set.add(new_id)
                        
            except Exception as e:
                print(f"Worker {worker_id} error: {e}")

    # 2. 计时开始
    start_time = time.perf_counter()

    # 3. 创建并发任务
    # 使用 TaskGroup (Python 3.11+) 或 gather
    workers = [worker(i) for i in range(concurrency)]
    
    # 处理余数：如果除不尽，让第一个 worker 多跑几次，或者简单点直接忽略余数对压测影响不大
    # 这里为了精确，我们重新分配一下任务逻辑，或者简单地让 gather 跑 concurrency 个任务，每个跑 N 次
    
    await asyncio.gather(*workers)

    # 4. 计时结束
    end_time = time.perf_counter()
    duration = end_time - start_time

    # 5. 输出报告
    actual_count = len(id_set) + len(duplicates) # 实际生成的总数
    qps = actual_count / duration if duration > 0 else 0

    print("-" * 30)
    print(f"✅ 压测完成!")
    print(f"⏱️  耗时: {duration:.4f} 秒")
    print(f"📊 生成 ID 总数: {actual_count}")
    print(f"⚡ QPS (每秒查询率): {qps:.2f}")
    print(f"🔍 唯一 ID 数量: {len(id_set)}")
    print(f"❌ 重复 ID 数量: {len(duplicates)}")
    
    if duplicates:
        print(f"⚠️ 警告: 发现重复 ID! 示例: {duplicates[:5]}")
    else:
        print("🎉 完美: 未发现重复 ID，并发安全!")

    # 清理
    await r.close()
    await pool.disconnect()

    


if __name__ == "__main__":
    # times = datetime(2022, 1, 1, 0, 0, 0)
    # second = times.timestamp()
    # print(datetime.now().strftime("%Y:%m:%d"))
    # print("second = ", second)

    # 并发测试 配置参数
    TOTAL = 10000   # 总共生成 1万个 ID
    CONCURRENCY = 100 # 100 个并发协程
    # DEL icr:test:2023:10:27 (根据当天日期调整)
    # asyncio.run(run_benchmark(TOTAL, CONCURRENCY, "user"))
    