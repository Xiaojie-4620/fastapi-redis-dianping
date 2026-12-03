from typing import Annotated
from pydantic import Field
from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as redis
from config import (
    cache,
    db,
)
from crud import voucher
from models.voucher import VoucherOrder
from schemas.voucher import (
    PageResult,
    VoucherItem,
    VoucherOrderCreate,
    VoucherOrderDetail,
    VoucherOrderStatus,
    VoucherStatus,
    SeckillVoucherCreate,
)
from utils import result
from utils.auth import get_current_user_id
from utils.redisIdWorker import nextId

router = APIRouter(
    prefix='/api/voucher',
    tags=['vouchers']
)

# ---------------------------------------------------------------------------
# 后台操作/商户 添加新的优惠券
# ---------------------------------------------------------------------------
@router.post("/add")
async def add_voucher(
    voucher_info: SeckillVoucherCreate,
    db: AsyncSession = Depends(db.asyncSession),
    r: redis.Redis = Depends(cache.redis_client)
):
    """
    创建一个新的秒杀优惠券。
    此操作是原子的，会同时创建主券和秒杀详情。
    """
    try:
        new_voucher = await voucher.create_seckill_voucher(r, voucher_info, db)
        
        return {
            "msg": 200,
            "data": VoucherItem.model_validate(new_voucher),
            "detail": "创建成功"
            }
    except Exception as e:
        # 处理异常，返回错误信息
        # 这里的 e 就是从 CRUD 层抛出的异常
        raise HTTPException(status_code=500, detail="创建秒杀券失败")

@router.get("/list")
async def get_voucher_list(
    types: int, # 优惠券的类型 0：普通， 1：秒杀
    current: int, # 第几页优惠券
    size: int,  # 当前页展示几个优惠券
    db: AsyncSession = Depends(db.asyncSession)
):
    result, total = await voucher.get_voucher_list(types, db)
    return {
    "msg": 200,
    "data": {
        "total": total,
        "current": current,
        "size": size,
        "records": [VoucherItem.model_validate(item) for item in result]
        },
        "detail": f"找到共{total}个优惠券记录"
    }


# ---------------------------------------------------------------------------
# 我的订单：GET /api/voucher/orders?current=&size=
#   - 需要登录：只查当前 JWT 对应用户的订单
#   - 后端做三表联查（order JOIN voucher JOIN user），一次取回订单 + 券信息 + 下单用户
# ---------------------------------------------------------------------------
@router.get("/orders")
async def get_my_orders(
    current: int = 1,
    size: int = 10,
    user_id: int = Depends(get_current_user_id),
    db: AsyncSession = Depends(db.asyncSession),
):
    rows, total = await voucher.get_orders_by_user(db, user_id, current, size)
    return result.ok(
        PageResult[VoucherOrderDetail](
            total=total,
            current=current,
            size=size,
            records=[VoucherOrderDetail.from_join(order, voucher_row, user) for order, voucher_row, user in rows],
        )
    )


# ---------------------------------------------------------------------------
# 普通券下单：POST /api/voucher/order/{voucher_id}
#   - 不抢库存、不限时间窗，只要券处于上架状态就能下单
#   - 订单号由 Redis 全局 ID 生成器（utils/redisIdWorker.nextId）产出，不是数据库自增
#   - 请求体可以不传：{"userId": 1, "payType": 1}；不传时用 DEFAULT_USER_ID
# ---------------------------------------------------------------------------
@router.post("/order/{voucher_id}")
async def create_voucher_order(
    voucher_id: int,
    order_info: VoucherOrderCreate | None = None,
    db: AsyncSession = Depends(db.asyncSession),
    r: redis.Redis = Depends(cache.redis_client)
):
    pass


# ---------------------------------------------------------------------------
# 订单查询：GET /api/voucher/order/{order_id}
#   返回 {"orderId": 123, "status": 1, "voucherId": 7}
#   status: 1 未支付 / 2 已支付 / 3 已核销 / 4 已取消 / 5 退款中 / 6 已退款
# ---------------------------------------------------------------------------
@router.get("/order/{order_id}")
async def get_voucher_order(
    order_id: int,
    db: AsyncSession = Depends(db.asyncSession)
):
    pass

# ---------------------------------------------------------------------------
# 秒杀下单：POST /api/voucher/seckill/{voucher_id}
#   - 需要登录：user_id 从 Authorization: Bearer <JWT> 里解出来（不再固定为 1）
#   - 订单号由 Redis 全局 ID 生成器（utils/redisIdWorker.nextId）产出
# ---------------------------------------------------------------------------
@router.post("/seckill/{orderId}")
async def create_seckill_voucher_order(
    order_id: Annotated[int, Path(alias="orderId")],
    user_id: int = Depends(get_current_user_id),
    r: redis.Redis = Depends(cache.redis_client),
    db: AsyncSession = Depends(db.asyncSession)
):
    return await voucher.seckill_voucher(db, r, order_id, user_id)