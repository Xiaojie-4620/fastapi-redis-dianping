"""
店铺接口

    GET /api/shop/types                    店铺类型列表
    GET /api/shop/list?typeId=             店铺列表（可按类型过滤，不传 = 全部）
    GET /api/shop/of/type?typeId=&x=&y=&radius=   附近店铺（按距离升序，走 Redis GEO）

前两个是纯 MySQL 查询，**不涉及 Redis** —— 发布笔记时的店铺选择器靠它们。
注意 tb_blog 里没有 shop_name 这一列，只存 shop_id，所以发布笔记前必须先在这里拿到 id。

第三个（/of/type）不一样：它先用 Redis 的 GEOSEARCH 按「距离」筛出 shop_id，再回 MySQL 补字段。
x/y 是当前定位（经度/纬度），radius 是搜索半径（公里）——都由前端传，不落库。
"""
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from config import cache
import redis.asyncio as redis
import config.db as db
from crud import blog
from utils import result

shop_router = APIRouter(
    prefix="/api/shop",
    tags=["shop_ops"],
)


@shop_router.get("/types")
async def get_shop_types(
    session: AsyncSession = Depends(db.asyncSession),
):
    """店铺类型列表（美食 / KTV / 丽人·美发 …），前端拿它给店铺分组"""
    types = await blog.get_shop_types(session)
    return result.ok(types)


@shop_router.get("/list")
async def get_shop_list(
    type_id: Optional[int] = Query(
        None, alias="typeId", description="按店铺类型过滤；不传表示全部"
    ),
    session: AsyncSession = Depends(db.asyncSession),
):
    """店铺列表。发布笔记时在这里选一家店，拿到 id 再提交"""
    shops = await blog.get_shop_list(session, type_id)
    return result.ok(shops)

@shop_router.get("/of/type")
async def get_shops_of_type(
    type_id: Annotated[int, Query(..., alias="typeId", description="店铺类型")],
    x: Annotated[float, Query(..., description="经度")],
    y: Annotated[float, Query(..., description="纬度")],
    r: Annotated[redis.Redis, Depends(cache.redis_client)],
    session: Annotated[AsyncSession, Depends(db.asyncSession)],
    radius: Annotated[float, Query(ge=0.1, le=50, description="搜索半径，单位公里")] = 5,
    current: Annotated[int, Query(ge=1)] = 1,
):
    """附近店铺（按距离升序）。x/y 由前端定位拿到后传进来，不落库。

    radius 是搜索半径（公里）：默认 5，前端用一排 1/5/10/20 的档位传上来。
    它直接喂给 crud 里的 GEOSEARCH —— 半径越大命中的店越多，距离也越远。
    """
    shops = await blog.get_shops_by_distance(session, r, type_id, x, y, radius_km=radius)
    return result.ok(shops)