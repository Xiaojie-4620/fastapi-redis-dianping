"""
用户 / 认证相关的 Pydantic 模型（前后端契约）

字段与数据库 user 表一致：account / email / nickname / avatar /
gender / birthday / signature / status / last_login_* 等。
命名约定：单字段为主，输出时不做 alias 转换（前端 types 里同名使用）。
"""
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

# 验证码使用场景：登录 / 注册 / 重置密码（决定 Redis key 的 scene 段）
Scene = Literal["login", "register", "reset"]


# --------------------------------------------------------------------------
# 请求体
# --------------------------------------------------------------------------
class VerifyCodeRequest(BaseModel):
    """发送邮箱验证码"""

    email: str = Field(..., description="接收验证码的邮箱")
    scene: Scene = Field("login", description="场景：login / register / reset")


class UserLoginRequest(BaseModel):
    """账号密码登录（account 允许填登录账号或邮箱）"""

    account: str = Field(..., min_length=1, description="登录账号或邮箱")
    password: str = Field(..., min_length=1, description="密码")


class UserCodeLoginRequest(BaseModel):
    """邮箱验证码登录"""

    email: str = Field(..., description="邮箱")
    code: str = Field(..., min_length=4, max_length=6, description="邮箱收到的验证码")
    scene: Scene = Field("login", description="场景，固定为 login")


class UserRegisterRequest(BaseModel):
    """注册：先发 scene=register 的验证码，再带上验证码注册"""

    account: str = Field(..., min_length=3, max_length=32, description="登录账号")
    email: str = Field(..., description="邮箱")
    code: str = Field(..., min_length=4, max_length=6, description="邮箱验证码")
    password: str = Field(..., min_length=6, max_length=64, description="密码")
    scene: Scene = Field("register", description="场景，固定为 register")


# --------------------------------------------------------------------------
# 响应体
# --------------------------------------------------------------------------
class UserInfoResponse(BaseModel):
    """用户基本信息（登录成功随 token 一起返回，不含密码）"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    account: str
    email: str
    nickname: str = ""
    avatar: Optional[str] = None
    gender: Optional[int] = None
    birthday: Optional[date] = None
    signature: Optional[str] = None
    status: int = 1


class UserProfileResponse(BaseModel):
    """别人的主页资料 —— GET /api/user/{userId}

    和 UserInfoResponse 是两个东西，别合并：
      UserInfoResponse  = 「我自己」的资料，登录后随 token 一起下发；
      UserProfileResponse = 「别人」的公开主页，点笔记详情的头像进来时用。

    **刻意不下发 email / phone / birthday**：看别人的主页不该拿到对方的邮箱和手机号。
    少一个字段就少一种泄露面，将来真要在主页展示生日，再显式加，不要图省事整个 UserInfoResponse 复用。

    is_followed 由路由层查 tb_follow 填进来（crud/blog.py::is_following），
    不是 user 表的列 —— 所以它不是 from_attributes 能带出来的，必须在路由里赋值。
    """

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: int
    account: str
    nickname: str = ""
    avatar: Optional[str] = None
    gender: Optional[int] = None
    signature: Optional[str] = None
    is_followed: bool = Field(
        False, alias="isFollowed", description="当前登录用户是否已关注 TA"
    )
    is_followed_by: bool = Field(
        False,
        alias="isFollowedBy",
        description="TA 是否关注了当前登录用户；「互相关注」= isFollowed 和它都为 true",
    )


class UserLoginResponse(BaseModel):
    """登录成功：JWT + 当前用户（前端从 user.id 拿到当前用户 id）"""

    token: str = Field(..., description="JWT，前端放进 Authorization: Bearer <token>")
    user: UserInfoResponse


# --------------------------------------------------------------------------
# 资料更新（沿用原有类名）
# --------------------------------------------------------------------------
class UserUpdateRequest(BaseModel):
    nickname: Optional[str] = Field(None, max_length=32, description="昵称")
    avatar: Optional[str] = Field(None, max_length=255, description="头像")
    gender: Optional[int] = Field(None, ge=0, le=2, description="性别：0未知 1男 2女")
    birthday: Optional[date] = Field(None, description="生日")
    signature: Optional[str] = Field(None, max_length=255, description="个性签名")
    phone: Optional[str] = Field(None, max_length=11, description="手机号码")


class UserRequestPwd(BaseModel):
    old_pwd: str = Field(..., alias="oldPassword", description="旧密码")
    new_pwd: str = Field(..., alias="newPassword", description="新密码")

    model_config = ConfigDict(populate_by_name=True)


class SignStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    year: int
    month: int
    signed_today: bool = Field(..., alias="signedToday", description="今天是否签到")
    signed_count: int = Field(..., alias="signedCount", description="本月签到天数")
    continuous_days: int = Field(..., alias="continuousDays", description="连续签到天数（今天没签也算到昨天）")
    signed_days: list[int] = Field(..., alias="signedDays", description="本月已签到的「日」列表，日历用它上色")