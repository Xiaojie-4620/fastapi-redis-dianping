"""
JWT 认证工具。

登录成功后不再往 Redis / 数据库写 token，而是签发一个自包含的 JWT，
前端把它放进 `Authorization: Bearer <token>` 头，后端每次请求解签即可拿到用户身份。

payload 约定（业务字段放在自定义 claim 里，exp 由 create_access_token 自动写入）：
    {
      "sub":    "hxj",     # 账号，JWT 标准主题字段
      "userId": 1,         # 当前用户 id，下单时直接用它
      "account": "hxj"
    }
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette import status

from config.settings import require_setting

SECRET_KEY = require_setting("JWT_SECRET_KEY")
ALGORITHM = "HS256"  # 加密算法
ACCESS_TOKEN_EXPIRE_MINUTES = 30  # 过期时间

# auto_error=False：没带 token 时先返回 None，方便我们自己给出中文错误提示
bearer_scheme = HTTPBearer(auto_error=False)


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()  # 对传入的字典进行浅拷贝; 避免直接修改调用者传入的原始字典对象

    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})  # 将计算好的过期时间戳以 exp 字段写入待加密的字典中。
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def decode_access_token(token: str) -> dict[str, Any]:
    """解签并校验签名 / 过期时间，失败统一抛 401"""
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        # Token 已过期
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token 已过期，请重新登录",
        )
    except jwt.InvalidTokenError:
        # Token 无效（签名被篡改、格式错误等）
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的 Token",
        )


async def get_token_payload(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> dict[str, Any]:
    """从 Authorization 头里取出 JWT 并解签，返回 payload"""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未登录或登录已过期",
        )
    return decode_access_token(credentials.credentials)


async def get_current_user_id(payload: dict[str, Any] = Depends(get_token_payload)) -> int:
    """
    当前登录用户 id（下单等业务直接依赖它，替代原来写死的 user_id = 1）。

    Token 里没有 userId 说明不是本系统签发的 token，同样按未登录处理。
    """
    user_id = payload.get("userId")
    if not isinstance(user_id, int):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token 中缺少用户信息，请重新登录",
        )
    return user_id
