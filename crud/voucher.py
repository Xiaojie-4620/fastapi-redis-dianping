import asyncio
from datetime import datetime
from collections import defaultdict
import os
import time
from config import (
    redis_constant,
    lua_scripts
)
import redis.asyncio as redis
from sqlalchemy import Sequence, func, select, update
from sqlalchemy.orm import contains_eager, joinedload, selectinload
from models.users import User
from models.voucher import Voucher, SeckillVoucher, VoucherOrder
from schemas.voucher import SeckillVoucherCreate
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from utils import (
    redisIdWorker,
    mylock,
    result
)
from redis.exceptions import LockError, LockNotOwnedError

async def get_voucher_list(
        type: int,
        db: AsyncSession
):
    """
    返回优惠券列表和数量
    """
    if type == 0:
        stmt = select(Voucher).where(Voucher.type == type)
    else:
        stmt = (select(Voucher, SeckillVoucher)
                .outerjoin(SeckillVoucher, Voucher.id == SeckillVoucher.voucher_id)
                .options(contains_eager(Voucher.seckill))
                .where(Voucher.type == type))
    result = await db.execute(stmt)
    resp = result.scalars().all()
    return resp, len(resp)


async def get_voucher_by_id(
        voucher_id: int,
        db: AsyncSession
):
    """按 id 查单张优惠券（券详情、下单前校验都用它）"""
    stmt = select(Voucher).where(Voucher.id == voucher_id)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()

async def get_seckillvoucher_by_id(
        voucher_id: int,
        db: AsyncSession
):
    """按 id 查单张优惠券（券详情、下单前校验都用它）"""
    stmt = select(SeckillVoucher).where(SeckillVoucher.voucher_id == voucher_id)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_order_by_id(
        order_id: int,
        db: AsyncSession
):
    """按订单号查订单（用于秒杀结果的异步轮询）"""
    stmt = select(VoucherOrder).where(VoucherOrder.id == order_id)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_orders_by_user(
        db: AsyncSession,
        user_id: int,
        current: int = 1,
        size: int = 10,
):
    """
    「我的订单」列表 —— 三表联查。

    SQL 等价于：
        SELECT o.*, v.*, u.account, u.nickname
        FROM tb_voucher_order o
            JOIN tb_voucher v ON o.voucher_id = v.id
            JOIN user         u ON o.user_id    = u.id
        WHERE o.user_id = :user_id
        ORDER BY o.create_time DESC, o.id DESC
        LIMIT :size OFFSET :offset

    说明：
    1. 用一次 JOIN 就把「订单 + 券信息 + 下单用户」全取回来，
       避免先查订单再逐个去查券（N+1 问题）。
    2. 只返回当前登录用户自己的订单，user_id 由路由从 JWT 里解出来传入。
    3. 返回的是 SQLAlchemy 的 Row 元组，顺序与 select() 的参数一致：
       (VoucherOrder, Voucher, User)，由上层用 VoucherOrderDetail.from_join 拼装。
    """
    stmt = (
        select(VoucherOrder, Voucher, User)
        .join(Voucher, VoucherOrder.voucher_id == Voucher.id)
        .join(User, VoucherOrder.user_id == User.id)
        .where(VoucherOrder.user_id == user_id)
        .order_by(VoucherOrder.create_time.desc(), VoucherOrder.id.desc())
        .limit(size)
        .offset((current - 1) * size)
    )
    result = await db.execute(stmt)
    rows = result.all()

    # 总条数：同样的联表条件，避免分页页码算错
    count_stmt = (
        select(func.count())
        .select_from(VoucherOrder)
        .join(Voucher, VoucherOrder.voucher_id == Voucher.id)
        .join(User, VoucherOrder.user_id == User.id)
        .where(VoucherOrder.user_id == user_id)
    )
    total = (await db.execute(count_stmt)).scalar_one()

    return rows, total


async def create_seckill_voucher(
        r: redis.Redis,
        voucher_info: SeckillVoucherCreate,
        db: AsyncSession
):
    """
    创建秒杀优惠券。
    这是一个原子操作，会同时向 tb_voucher 和 tb_seckill_voucher 插入数据。
    """
    try:
        new_voucher = Voucher(
            shop_id = voucher_info.shop_id,
            title=voucher_info.title,
            sub_title=voucher_info.sub_title,
            rules=voucher_info.rules,
            pay_value=voucher_info.pay_value,
            actual_value=voucher_info.actual_value,
            type=1, # 1 表示秒杀券
            status=1, # 1 表示上架
        )
        db.add(new_voucher)  # 先 INSERT tb_voucher，回填 new_voucher.id

        await db.flush()
        # 创建秒杀详情对象 (tb_seckill_voucher)
        # 使用刚刚生成的 new_voucher.id 作为外键
        new_seckill = SeckillVoucher(
            voucher_id=new_voucher.id,
            stock=voucher_info.stock,
            begin_time=voucher_info.begin_time,
            end_time=voucher_info.end_time,
        )
        
        db.add(new_seckill)  
        await db.commit()   # 两条 INSERT 同一事务，一起成功/一起回滚
        await db.refresh(new_voucher)

        await r.set(
            f"{redis_constant.SECKILL_STOCK_PREFIX}{new_voucher.id}",
            voucher_info.stock
        ) # 在增加新的优惠券时，将其库存信息同步到 redis 中，后续使用redis来优化秒杀业务

        return new_voucher
    
    except SQLAlchemyError as e:
        await db.rollback()
        print(f"创建秒杀优惠券失败{e}")
        raise e


async def create_voucher_order(
        voucher_id: int,
        user_id: int,
        db: AsyncSession,
        r: redis.Redis
):
    """
    写入一条优惠券订单。

    注意：order.id 必须由调用方先用 utils.redisIdWorker.nextId("order") 生成好，
    这里不做自增，也不在这里 commit —— commit 由 config/db.py 的依赖在请求结束时统一执行。
    """
    # 1. 查询优惠券
    seckillV = await get_seckillvoucher_by_id(voucher_id, db)
    if not seckillV:
        return {"code": 400, "detail": "该优惠券不存在"}
    # 2. 判断秒杀是否开始
    start_time = seckillV.begin_time
    now = datetime.now()
    if now < start_time:
        return {"code": 400, "detail": "秒杀还没开始"} # 秒杀还没开始
    # 3. 判断当前秒杀是否已结束
    if now > seckillV.end_time:
        return {"code": 400, "detail": "秒杀活动已结束"} # 秒杀已经结束
    # 4. 判断库存是否充足
    if seckillV.stock < 1:
        return {"code": 400, "detail": "优惠券已抢光"} # 优惠券被抢完了
    # 5. 一人一单
    query = select(VoucherOrder).where(VoucherOrder.voucher_id == voucher_id, VoucherOrder.user_id == user_id)
    result = await db.execute(query)
    result = result.scalar_one_or_none()
    if result:
        return {"code": 400, "detail": "不能重复下单"}

    # 6. 扣减库存
    # 6.1 version 法防止超卖
    # 6.2 CAS机制 防止超卖
    stmt = (update(SeckillVoucher)
            .where(SeckillVoucher.voucher_id == voucher_id, SeckillVoucher.stock > 0)
            .values(stock = SeckillVoucher.stock - 1))
    resp = await db.execute(stmt)
    """
    seckillV.stock -= 1
        db.add(seckillV)
        await db.flush()
    """
    if resp.rowcount == 0: # type:ignore
        return {"code": 400, "detail": "优惠券已抢光"} # 库存扣减失败
    # 7. 创建订单
    # 7.1 order id：nextId 是 async 函数，必须 await，否则拿到的是协程对象
    order_id = await redisIdWorker.nextId("order", r)
    # 7.2 user id：来自当前登录用户的 JWT
    # 7.3 voucher id
    voucher_order = VoucherOrder(id = order_id, user_id = user_id, voucher_id = voucher_id)

    db.add(voucher_order)
    try:
        await db.commit()          # 锁必须覆盖到这里
    except IntegrityError:
        await db.rollback()
        return {"code": 400, "detail": "不能重复下单"}

    return {"code": 200, "data": {"orderId": order_id}}

async def create_voucher_order_v2(
        voucher_id: int,
        user_id: int,
        db: AsyncSession,
        r: redis.Redis
):
    pass

async def seckill_voucher(
    db: AsyncSession,
    r: redis.Redis,
    voucher_id: int,
    user_id: int,
):
    """
    秒杀下单。
    user_id 由路由从 JWT 里解出来传进来
    其中 一人一单 库存判断 通过 lua 脚本进行判断
    判断通过后，认为你下单成功，向消息队列发送订单信息，直接返回订单 id 给用户
    """
    
    # 执行 lua script, 判断执行结果
    order_id = await redisIdWorker.nextId("order", r)
    script = r.register_script(lua_scripts.seckill_voucher)
    resp = await script(
        keys=[
            f"{redis_constant.SECKILL_STOCK_PREFIX}{voucher_id}", 
            f"{redis_constant.SECKILL_ORDER_PREFIX}{voucher_id}", 
            redis_constant.SECKILL_STREAM
        ],
        args=[user_id, order_id, voucher_id], 
        client=r
    )

    if resp == 1:
        return result.fail(400, detail="库存不足")
    if resp == 2:
        return result.fail(400, "一个用户只能购买一单哦 ~ ")
    if resp == 3:
        return result.fail(500, detail="下单繁忙，请稍后重试")
    
    return result.ok(order_id)
    

