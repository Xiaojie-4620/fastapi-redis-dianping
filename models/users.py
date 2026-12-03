"""
用户 ORM 模型（对应数据库 learn_redis.user 表）

字段与线上表结构严格一致：
    id / account / phone / password / nickname / avatar / email /
    gender / birthday / signature / status / last_login_at / last_login_ip /
    created_at / updated_at / deleted_at

注意：
1. 认证方式已改为 JWT：登录成功后只签发 token，不再往数据库/Redis 写 token，
   因此原来的 UserToken 模型（对应并不存在的 user_token 表）已删除。
2. 软删除约定：注销账号只更新 deleted_at，crud/user.py 的查询默认带
   WHERE deleted_at IS NULL。
3. gender：0 未知 / 1 男 / 2 女；status：1 正常 / 0 禁用。
"""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import CHAR, Date, DateTime, Index, Integer, String, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "user"

    __table_args__ = (
        Index("account_UNIQUE", "account"),
        Index("phone_UNIQUE", "phone"),
        Index("email_UNIQUE", "email"),
        {"comment": "用户表"},
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
        comment="UserID"
    )
    account: Mapped[str] = mapped_column(
        String(32),
        unique=True,
        nullable=False,
        comment="登录账号"
    )
    phone: Mapped[Optional[str]] = mapped_column(
        CHAR(11),
        unique=True,
        nullable=True,
        comment="手机号"
    )
    password: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="密码哈希（argon2id）"
    )
    nickname: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="",
        server_default="",
        comment="昵称"
    )
    avatar: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        comment="头像URL"
    )
    email: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        comment="邮箱"
    )
    gender: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
        default=0,
        comment="性别：0 未知 / 1 男 / 2 女"
    )
    birthday: Mapped[Optional[date]] = mapped_column(
        Date,
        nullable=True,
        comment="生日"
    )
    signature: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        comment="个性签名"
    )
    status: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
        comment="状态：1 正常 / 0 禁用"
    )
    last_login_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime,
        nullable=True,
        comment="最后登录时间"
    )
    last_login_ip: Mapped[str] = mapped_column(
        String(45),
        nullable=False,
        default="",
        server_default="",
        comment="最后登录IP"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=func.now(),
        server_default=text("CURRENT_TIMESTAMP"),
        comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=func.now(),
        onupdate=func.now(),
        server_default=text("CURRENT_TIMESTAMP"),
        comment="更新时间"
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime,
        nullable=True,
        comment="软删除时间"
    )

    def __repr__(self) -> str:
        return f"<User(id='{self.id}', account='{self.account}', nickname='{self.nickname}')>"
