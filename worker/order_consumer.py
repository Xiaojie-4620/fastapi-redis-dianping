"""
秒杀订单消费者：把 stream.orders 里的消息变成 tb_voucher_order 里的订单行。

职责划分：
  Lua 侧   —— 抗并发，只做「判资格 + 预扣库存 + 发消息」，毫秒级返回
  本模块   —— 慢慢地把消息落库（这才是真正的"下单"）
"""

import uuid
from aiomysql import IntegrityError
from sqlalchemy import update, select
from sqlalchemy.exc import SQLAlchemyError
from config import (
    redis_constant as keys,
    db
)
import os
import redis.asyncio as redis
from redis.exceptions import ResponseError
from sqlalchemy import update
import logging
import asyncio
import time

from schemas.voucher import (
    Order
)
from models.voucher import (
    SeckillVoucher,
    VoucherOrder
)


log = logging.getLogger(__name__)
GROUP, STREAM = keys.SECKILL_GROUP, keys.SECKILL_STREAM
BATCH = 10 # 一次最多拉几条
BLOCK_MS = 2000 # 没消息时最多阻塞多少毫秒

# 初始化
async def init_stream_group(r: redis.Redis) -> None:
    """ create consumer group"""
    try:
        await r.xgroup_create(name=STREAM, groupname=GROUP, id="0", mkstream=True)
        log.info("[stream] 消费者组 %s 创建成功", GROUP)
    except ResponseError as e:
        # 组已存在时 Redis 返回 "BUSYGROUP Consumer Group name already exists"
        if "BUSYGROUP" not in str(e):
            raise
        log.info("[stream] 消费者组 %s 已存在，跳过", GROUP)


async def process_message(r: redis.Redis, message_id: str, data: dict) -> bool:
    """
    处理 一条消息
    :param r: redis 客户端
    :param message_id: stream 消息 id
    :param data: stream 消息内容

    returns: True 可以 ACK（成功，或者确定不需要重试）
             False 处理失败，不要 ACK，留在 PEL 里等重新认领
    """
    order = Order.model_validate(data)

    async with db.AsyncSessionLocal() as session:
        # 幂等检查 1: 这个订单号是否已经在库里
        if await session.get(VoucherOrder, order.id) is not None:
            log.info("[stream] 订单 %s 已存在，重复投递，跳过", order.id)
            return True 

        # 幂等检查 2: 这个用户是否已经下过这个优惠券的单
        stmt2 = (select(VoucherOrder.id)
                 .where(VoucherOrder.user_id == order.user_id,
                        VoucherOrder.voucher_id == order.voucher_id)
                 .limit(1)
                )
        dup = (await session.execute(stmt2)).first()

        if dup is not None:
            # 人已经买过了，说明 Redis 那边的一人一单没拦住（set 被清过、或消息重复投递）。
            # 这条消息预扣的那 1 个库存必须还回去，否则库存会凭空少一个名额。
            # 补偿放在事务外做，避免"数据库回滚了但 Redis 已经补过库存"这种对不上账的情况。
            await r.incr(f"{keys.SECKILL_STOCK_PREFIX}{order.voucher_id}")
            log.warning("[stream] 用户 %s 已买过券 %s，退回预扣库存", order.user_id, order.voucher_id)
            return True

    try:
        async with db.AsyncSessionLocal() as session:
            # 出块即 commit，抛异常即 rollback
            async with session.begin():
                session.add(
                    VoucherOrder(
                        id=order.id,
                        user_id=order.user_id,
                        voucher_id=order.voucher_id
                    )
                )
    except IntegrityError as e:
        # 主键冲突：另一个消费者已经插进去了。同样是"已经处理过"，确认掉即可
        log.info("[stream] 订单 %s 已被其它消费者写入", order.id)
        return True
    except Exception as e:
        log.exception("[stream] 订单 %s 落库失败，不 ACK，等待重新认领", order.id)
        return False
    
    log.info("[stream] 订单 %s 落库成功 (user=%s, voucher=%s)",order.id, order.user_id, order.voucher_id)
    return True

async def consume_forever(r: redis.Redis) -> None:
    """ 消费主循环： 取Batch请求 -> process -> ACK, continue """
    await init_stream_group(r)

    # 消费者名必须全局唯一：两个进程用同一个名字，Redis 会当成同一个消费者，
    # PEL 会互相串，XAUTOCLAIM 算 idle 时间也会错

    consumer = f"c-{os.getpid()}-{uuid.uuid4().hex[:6]}"
    log.info("[stream] 消费者 %s 开始消费 %s", consumer, STREAM)

    while True:
        try:
            resp = await r.xreadgroup(
                groupname = GROUP,
                consumername = consumer,
                streams = {STREAM: ">"}, # ">" = 只取「从未投递给本组任何消费者」的新消息
                count = BATCH,
                block = BLOCK_MS
            )
        except asyncio.CancelledError:
            log.info("[stream] 消费者 %s 收到取消信号，退出", consumer)
            raise                        # 必须重新抛出，否则协程无法真正结束
        except Exception:
            log.exception("[stream] 读取失败，1 秒后重试")
            await asyncio.sleep(1)       # 别死循环打爆 Redis
            continue

        if not resp:
            continue # BLOCK 到期还没消息，返回空，进入下一轮

        for _stream, messages in resp:
            for message_id, data in messages: # type:ignore
                if await process_message(r, message_id, data):
                    # 处理成功，ACK 掉
                    await r.xack(STREAM, GROUP, message_id)
                    # 返回 False 就不 ACK：消息留在 PEL 里，后面可以用 XAUTOCLAIM 重新认领




                