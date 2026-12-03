"""
用户相关的数据库操作（登录、注册、查询当前用户）

注意：user 表使用软删除（deleted_at），所有查询默认过滤 `deleted_at IS NULL`。
"""
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.users import User
from utils import result, security
import redis.asyncio as redis
from config import redis_constant
from schemas.users import (
    SignStatusResponse
)


async def get_user_by_account(db: AsyncSession, account: str) -> User | None:
    """按登录账号查用户（账号唯一）"""
    stmt = select(User).where(User.account == account, User.deleted_at.is_(None))
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    """按邮箱查用户（邮箱唯一，验证码注册/登录用）"""
    stmt = select(User).where(User.email == email, User.deleted_at.is_(None))
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_user_by_id(db: AsyncSession, user_id: int) -> User | None:
    """按主键查用户（JWT 解出 userId 后回查用户详情）"""
    stmt = select(User).where(User.id == user_id, User.deleted_at.is_(None))
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_user_by_account_or_email(db: AsyncSession, account: str) -> User | None:
    """账号密码登录：account 允许填「登录账号」或「邮箱」"""
    return await get_user_by_account(db, account) or await get_user_by_email(db, account)


async def create_user(
    db: AsyncSession,
    account: str,
    email: str,
    password: str,
    nickname: str = "",
) -> User:
    """注册新用户：密码用 argon2id 哈希后入库"""
    new_user = User(
        account=account,
        email=email,
        password=security.get_password_hash(password),
        nickname=nickname or account,  # 没填昵称就用账号兜底
    )
    db.add(new_user)
    await db.flush()
    await db.refresh(new_user)
    return new_user


async def update_last_login(db: AsyncSession, user: User, ip: str = "") -> None:
    """记录最后登录时间 / IP（失败不影响登录主流程）"""
    user.last_login_at = datetime.now()
    user.last_login_ip = (ip or "")[:45]
    db.add(user)
    await db.flush()


async def update_user_profile(db: AsyncSession, user: User, data: dict) -> User:
    """
    更新用户基础资料，返回刷新后的 ORM 对象。

    data 由路由层用 `model_dump(exclude_unset=True)` 产出 —— 里面**只有请求体里
    真正带了的字段**，所以这里可以放心地逐字段 setattr：
        - 表单没动的字段不会出现在 data 里，也就不会被 None 覆盖掉；
        - 想「清空」某个字段要显式传 null，而不是「忘了传」。

    只 flush 不 commit：事务边界交给 config/db.py::asyncSession，
    它在请求正常返回后统一 commit，失败则 rollback（与本文件其它写操作一致）。
    """
    for field, value in data.items():
        setattr(user, field, value)
    db.add(user)
    await db.flush()
    await db.refresh(user)  # 拿回 updated_at 等由数据库生成的值
    return user

# async def sign_day_counts(
#     r: redis.Redis,
#     user_id: int
# ) -> int:
#     """
#     统计连续签到的天数，从今天往前推
#     """
#     now = datetime.now().date()
#     year, month, day = now.year, now.month, now.day

#     key = f"{redis_constant.SIGN_PREFIX}{user_id}:{year}:{month}"
#     # val = (await r.bitfield(key).get(f"u{today}", 0).execute())[0]
#     # u{day}: bit0 = 今天，往高位依次是昨天、前天…
#     val = (await r.bitfield_ro(key, f"u{day}", 0))[0] or 0
#     # 今天没签 → 先跳掉最低位（今天），数的是「截止昨天」的连续天数。
#     count = 0
#     if not(val & 1):
#         val >>= 1

#     while val & 1:
#         count += 1
#         val >>= 1

#     return count

async def get_sign_days_else(
    r: redis.Redis,
    user_id: int
):
    now = datetime.now().date()
    year, month, day = now.year, now.month, now.day
    key = f"{redis_constant.SIGN_PREFIX}{user_id}:{now.year}:{now.month}"

    singed_today = (await r.getbit(key, day - 1)) == 1
    signed_count = await r.bitcount(key)

    val = (await r.bitfield_ro(key, f"u{day}", 0))[0] or 0
    # 今天没签 → 先跳掉最低位（今天），数的是「截止昨天」的连续天数。
    count = 0
    val_back = val
    if not(val & 1):
        val >>= 1

    while val & 1:
        count += 1
        val >>= 1

    continuous_days = count
    # 由于签到的天数统计，只要统计今天之前的天数就行了，因为你不知道后面有没有签到，那一天还没来呢...
    signed_days = [d for d in range(1, day + 1) if (val_back >> (day - d)) & 1]

    return SignStatusResponse(
            year = year,
            month = month,
            signedToday = singed_today,
            signedCount = signed_count,
            continuousDays = continuous_days,
            signedDays = signed_days
        )

