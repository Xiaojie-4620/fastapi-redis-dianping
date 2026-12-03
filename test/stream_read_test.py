import asyncio
import redis.asyncio as redis
from config.settings import REDIS_URL

STREAM = "stream.order"


def dump(label, obj, indent=0):
    """把任意嵌套的响应逐层打出来，同时标出类型 —— 专治 resp 看不懂"""
    pad = "  " * indent
    if isinstance(obj, list):
        print(f"{pad}{label}: list(len={len(obj)})")
        for i, item in enumerate(obj):
            dump(f"[{i}]", item, indent + 1)
    elif isinstance(obj, tuple):
        print(f"{pad}{label}: tuple(len={len(obj)})")
        for i, item in enumerate(obj):
            dump(f"[{i}]", item, indent + 1)
    elif isinstance(obj, dict):
        print(f"{pad}{label}: dict(len={len(obj)})")
        for k, v in obj.items():
            dump(f"{k!r}", v, indent + 1)
    else:
        print(f"{pad}{label}: {type(obj).__name__} = {obj!r}")


async def peek(
    r: redis.Redis,
    stream: str = STREAM,
    group: str = "g1",
    consumer: str = "c-debug",
):
    print("=" * 64)
    print(f"stream = {stream}")
    print("=" * 64)

    # ---- 0. key 存在吗？是什么类型？ ----
    print("\n--- EXISTS / TYPE ---")
    print("exists :", await r.exists(stream))
    print("type   :", await r.type(stream))

    # ---- 1. 原始消息本体：不需要消费者组，任何 stream 都能读 ----
    print("\n--- XRANGE （原始消息，与消费者组无关）---")
    raw = await r.xrange(stream, min="-", max="+", count=5)
    dump("xrange", raw)

    # ---- 2. 消费者组概况 ----
    print("\n--- XINFO GROUPS ---")
    try:
        groups = await r.xinfo_groups(stream)
        dump("xinfo_groups", groups)
    except Exception as e:
        print("读不到组信息：", e)

    # ---- 3. PEL：已投递但还没 ACK 的消息 ----
    print("\n--- XPENDING （未确认消息概览）---")
    try:
        dump("xpending", await r.xpending(stream, group))
    except Exception as e:
        print("读不到 PEL：", e)

    # ---- 4. 真正「读一次」，看消费循环里 resp 长什么样 ----
    print('\n--- XREADGROUP streams={stream: ">"} （新消息）---')
    resp = await r.xreadgroup(
        groupname=group,
        consumername=consumer,
        streams={stream: ">"},
        count=3,
        block=2000,      # 没消息时最多等 2 秒；超时返回 None
    )
    dump("xreadgroup", resp)

    # ---- 5. 对照：读自己 PEL 里未 ACK 的（用的 ID 是 "0"）----
    print('\n--- XREADGROUP streams={stream: "0"} （重读自己的 PEL）---')
    replay = await r.xreadgroup(
        groupname=group,
        consumername=consumer,
        streams={stream: "0"},
        count=3,
    )
    dump("replay", replay)


async def main():
    r = redis.Redis.from_url(REDIS_URL, decode_responses=True)

    # 如果 stream.order 上还没建组，先建一个（已存在会抛 BUSYGROUP，忽略即可）
    try:
        await r.xgroup_create(name=STREAM, groupname="g1", id="0", mkstream=True)
        print("[init] 组 g1 创建成功")
    except Exception as e:
        print("[init] 组已存在或已跳过：", e)

    try:
        await peek(r)
    finally:
        await r.aclose()


if __name__ == "__main__":
    asyncio.run(main())