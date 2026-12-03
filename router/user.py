"""
用户 / 认证路由

登录成功后**不再往 Redis 写 session**，而是签发 JWT：
前端把 token 存起来，后续请求带 `Authorization: Bearer <token>`，
需要用户身份的路由依赖 utils.auth.get_current_user_id 就能拿到当前用户 id。

接口一览：
    POST /api/user/code         发送邮箱验证码
    POST /api/user/login        账号密码登录 -> {token, user}
    POST /api/user/login/email  邮箱验证码登录 -> {token, user}
    POST /api/user/register     注册（需先发 scene=register 的验证码）
    GET  /api/user/me           查询当前登录用户（需要 token）
    PUT  /api/user/me           修改当前登录用户的基础资料（需要 token）
    POST /api/user/avatar       上传头像 -> {url}（需要 token）
    GET  /api/user/{userId}     查看某个用户的公开主页资料（点笔记详情的头像进来）
"""
from typing import Annotated

import redis.asyncio as redis
from fastapi import APIRouter, Depends, File, Path, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime
from config import redis_constant
import config.cache as cache
import config.db as db
import utils.auth as auth
import utils.code as code
import utils.security as security
from crud import blog, user
from schemas.users import (
    UserCodeLoginRequest,
    UserInfoResponse,
    UserLoginRequest,
    UserLoginResponse,
    UserProfileResponse,
    UserRegisterRequest,
    UserUpdateRequest,
    VerifyCodeRequest,
)
from utils import result
from utils.auth import get_current_user_id
# 上传的校验 + 存盘逻辑和笔记配图共用一份实现（utils/upload.py）
from utils.upload import UploadError, save_upload_image

user_router = APIRouter(
    prefix="/api/user",
    tags=["user_ops"]
)


def _issue_token(user_data) -> UserLoginResponse:
    """
    签发 JWT 并组装登录响应。

    userId 写进 payload，后面下单接口直接从 token 里取，不用再查库。
    """
    token = auth.create_access_token(
        {
            "sub": user_data.account,
            "userId": user_data.id,
            "account": user_data.account,
        }
    )
    return UserLoginResponse(
        token=token,
        user=UserInfoResponse.model_validate(user_data, from_attributes=True),
    )


@user_router.post("/code")
async def send_verify_code(
    para: VerifyCodeRequest,
    r: redis.Redis = Depends(cache.redis_client),
):
    """发送邮箱验证码（同一邮箱 + 场景 60 秒限流，验证码 5 分钟有效）"""
    try:
        sent = await code.send_verify_code(para.email, para.scene, r)
    except RuntimeError as e:
        return result.fail(500, str(e))

    if not sent:
        return result.fail(400, "验证码发送过于频繁，请 60 秒后再试")
    return result.ok(True)


@user_router.post("/login")
async def login(
    user_info: UserLoginRequest,
    request: Request,
    db: AsyncSession = Depends(db.asyncSession),
):
    """账号密码登录：account 允许填登录账号或邮箱"""
    user_data = await user.get_user_by_account_or_email(db, user_info.account)
    if not user_data:
        return result.fail(400, "用户不存在")
    if not user_data.password:
        # 历史数据可能是用验证码注册的，没有设置过密码
        return result.fail(400, "该账号未设置密码，请使用邮箱验证码登录")
    if not security.verify_password(user_info.password, user_data.password):
        return result.fail(400, "账号或密码错误")
    if user_data.status != 1:
        return result.fail(400, "账号已被禁用")

    client_ip = request.client.host if request.client else ""
    await user.update_last_login(db, user_data, client_ip)

    return result.ok(_issue_token(user_data), 200)


@user_router.post("/login/email")
async def login_by_email(
    para: UserCodeLoginRequest,
    request: Request,
    session: AsyncSession = Depends(db.asyncSession),
    r: redis.Redis = Depends(cache.redis_client),
):
    """邮箱验证码登录（scene 固定为 login）"""
    if not await code.verify_code(para.email, para.scene, para.code, r):
        return result.fail(400, "验证码错误或已过期")

    user_data = await user.get_user_by_email(session, para.email)
    if not user_data:
        return result.fail(400, "该邮箱未注册")
    if user_data.status != 1:
        return result.fail(400, "账号已被禁用")

    # 验证码一次性使用：登录成功后立刻删除
    await code.delete_code(para.email, para.scene, r)

    client_ip = request.client.host if request.client else ""
    await user.update_last_login(session, user_data, client_ip)

    return result.ok(_issue_token(user_data), 200)


@user_router.post("/register")
async def register(
    paras: UserRegisterRequest,
    session: AsyncSession = Depends(db.asyncSession),
    r: redis.Redis = Depends(cache.redis_client),
):
    """注册新用户：账号/邮箱唯一，需先通过 scene=register 的邮箱验证码"""
    if await user.get_user_by_account(session, paras.account):
        return result.fail(400, "该用户名已存在")
    if await user.get_user_by_email(session, paras.email):
        return result.fail(400, "该邮箱已被注册")

    if not await code.verify_code(paras.email, paras.scene, paras.code, r):
        return result.fail(400, "验证码错误或已过期")

    new_user = await user.create_user(
        session,
        account=paras.account,
        email=paras.email,
        password=paras.password,
    )
    await code.delete_code(paras.email, paras.scene, r)

    # 注册成功直接签发 token，前端不用再跳一次登录
    return result.ok(_issue_token(new_user), 200)


@user_router.get("/me")
async def get_user_info(
    user_id: int = Depends(get_current_user_id),
    session: AsyncSession = Depends(db.asyncSession),
):
    """当前登录用户信息（token 里的 userId -> 回库查最新资料）"""
    user_data = await user.get_user_by_id(session, user_id)
    if not user_data:
        return result.fail(401, "用户不存在或已注销")
    return result.ok(UserInfoResponse.model_validate(user_data, from_attributes=True))


@user_router.put("/me")
async def update_user_info(
    para: UserUpdateRequest,
    user_id: int = Depends(get_current_user_id),
    session: AsyncSession = Depends(db.asyncSession),
):
    """
    修改当前登录用户的基础资料：昵称 / 头像 / 性别 / 生日 / 个性签名。

    两个关键设计：
    1. **身份只认 token**：要改的用户 id 来自 get_current_user_id，请求体里根本没有
       user_id 可填，所以没法改到别人的资料（挡住纵向越权）。
    2. **exclude_unset=True**：只更新请求体里真正出现过的字段。UserUpdateRequest 的
       字段全是 Optional、默认 None，若直接 model_dump() 后全量 setattr，
       客户端少传一个字段就会把它清成 NULL —— 这是 PUT 语义里最容易踩的坑。
       想清空某个字段必须显式传 null（例如 "avatar": null）。

    注意：UserUpdateRequest 里还留着 phone 字段，但 UserInfoResponse 不下发 phone、
    前端表单也没有这一项，所以目前走不到；将来要开放改手机号，记得 phone 有唯一索引，
    重复会抛 IntegrityError，得额外捕获成 400，否则就是 500。
    """
    user_data = await user.get_user_by_id(session, user_id)
    if not user_data:
        return result.fail(401, "用户不存在或已注销")

    payload = para.model_dump(exclude_unset=True)
    if not payload:
        return result.fail(400, "没有需要更新的内容")

    updated = await user.update_user_profile(session, user_data, payload)
    return result.ok(UserInfoResponse.model_validate(updated, from_attributes=True))


@user_router.post("/avatar")
async def upload_avatar(
    file: UploadFile = File(..., description="头像图片"),
    user_id: int = Depends(get_current_user_id),
):
    """
    上传头像，返回可以直接放进 <img src> 的地址。

    **只负责存图并给回地址，不顺手写进 user.avatar** —— 落库仍然走 PUT /api/user/me。
    这样「上传」和「保存资料」是两件独立的事：传完不满意可以不点保存，
    也不会有「传了就等于改了头像」这种意外；而且换头像只要重传一次、不用回表看旧值。

    身份同样只认 token（谁都能上传，但上传的图和别人没关系，所以也不需要额外限制）。
    校验规则（格式 / 5MB 上限）和笔记配图完全一致，都来自 utils/upload.py。
    """
    try:
        url = await save_upload_image(file)
    except UploadError as e:
        return result.fail(400, e.message)
    return result.ok({"url": url})

@user_router.get("/sign")
async def get_sign_days(
    user_id: Annotated[int, Depends(auth.get_current_user_id)],
    r: Annotated[redis.Redis, Depends(cache.redis_client)]
):
    resp = await user.get_sign_days_else(r, user_id)
    return result.ok(resp)


@user_router.get("/{user_id}")
async def get_user_profile(
    user_id: Annotated[int, Path(description="要查看的用户 id")],
    current_user_id: int = Depends(get_current_user_id),
    session: AsyncSession = Depends(db.asyncSession),
):
    """
    某个用户的公开主页资料（用户主页的头部）—— 点笔记详情的头像进来。

    ⚠️ 这个函数必须写在 GET /me 的**后面**。FastAPI 按注册顺序匹配，而
    "/me" 和 "/{user_id}" 的形状完全一样（都是一段路径），谁先注册谁赢：
    反过来的话 /api/user/me 会先撞上这里，user_id 是 int，解析 "me" 直接 422。
    （同理，将来要加 /api/user/search 这种字面量路径，也都要放在它前面。）

    三个设计点：
    1. 用 get_user_by_id —— 它自带 `deleted_at IS NULL`，软删掉的用户查不到，返回 404；
    2. **不下发 email**，见 schemas/users.py::UserProfileResponse；
    3. 查自己的主页时 is_followed 直接给 False，不去查 tb_follow：
       关注自己在业务上不存在（前端也不会画那个按钮），但万一库里有脏数据，
       自己的主页上也不该显示成「已关注」。
    """
    user_data = await user.get_user_by_id(session, user_id)
    if not user_data:
        return result.fail(404, "用户不存在或已注销")

    is_followed = False
    is_followed_by = False
    if user_id != current_user_id:
        is_followed = await blog.is_following(session, current_user_id, user_id)
        is_followed_by = await blog.is_following(session, user_id, current_user_id)

    return result.ok(
        UserProfileResponse(
            id=user_data.id,
            account=user_data.account,
            # 和 BlogItem.from_join 一个规矩：没设昵称就退回账号，别让页面上出现空白
            nickname=user_data.nickname or user_data.account,
            avatar=user_data.avatar,
            gender=user_data.gender,
            signature=user_data.signature,
            is_followed=is_followed,
            is_followed_by=is_followed_by
        ) # type:ignore
    )


@user_router.post("/sign")
async def sign(
    user_id: Annotated[int, Depends(auth.get_current_user_id)],
    r: Annotated[redis.Redis, Depends(cache.redis_client)]
):
    now = datetime.now().date()
    key = f"{redis_constant.SIGN_PREFIX}{user_id}:{now.year}:{now.month}"
    old = await r.setbit(key, now.day - 1, 1) # 签到
    return result.ok({
        "alreadySigned": old == 1,
        "signedCount": await r.bitcount(key) # 本月签到天数
    })