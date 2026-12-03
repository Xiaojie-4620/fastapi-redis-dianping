"""
优惠券与秒杀券 ORM 模型（严格对应 资料/tb_voucher.jpg 与 资料/tb_seckill_voucher.jpg）

- tb_voucher        ：优惠券主表（普通券 + 秒杀券的基础信息）
- tb_seckill_voucher：秒杀券扩展表，主键即 tb_voucher.id，一对一关系

注意：
1. 图片中的 bigint(20) unsigned 在 SQLAlchemy 里用 BigInteger；MySQL 特有属性
   通过 mysql_* 参数声明（仅影响 create_all 生成的 DDL，不影响读写）。
2. create_time / update_time 交由 MySQL 维护：
   server_default=CURRENT_TIMESTAMP，ON UPDATE 用 server_onupdate 表达；
   同时保留 Python 端 default，方便单测里不依赖数据库生成时间。
3. begin_time / end_time 在秒杀表里是 NOT NULL，必须在插入时显式赋值。
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, DeclarativeBase

class Base(DeclarativeBase):
    pass

class Voucher(Base):
    """优惠券（对应 tb_voucher）"""

    __tablename__ = "tb_voucher"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
        comment="主键",
    )
    shop_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, nullable=True, comment="商铺id"
    )
    title: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="代金券标题"
    )
    sub_title: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True, comment="副标题"
    )
    rules: Mapped[Optional[str]] = mapped_column(
        String(1024), nullable=True, comment="使用规则"
    )
    # 单位：分。例如 200 代表 2 元
    pay_value: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="支付金额，单位是分。例如200代表2元"
    )
    actual_value: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="抵扣金额，单位是分。例如200代表2元"
    )
    type: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="0，普通券；1，秒杀券",
    )
    status: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=1,
        server_default=text("1"),
        comment="1，上架；2，下架；3，过期",
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        server_default=text("CURRENT_TIMESTAMP"),
        comment="创建时间",
    )
    update_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        comment="更新时间",
    )

    # 一对一：只有秒杀券才有对应的 SeckillVoucher 记录
    seckill: Mapped[Optional["SeckillVoucher"]] = relationship(
        back_populates="voucher",
        uselist=False,
        lazy="selectin",  # 列表查询时自动 join，避免 N+1
    )

    def __repr__(self) -> str:
        return f"<Voucher(id={self.id}, title='{self.title}', type={self.type})>"


class SeckillVoucher(Base):
    """秒杀优惠券（对应 tb_seckill_voucher，与 tb_voucher 一对一）"""

    __tablename__ = "tb_seckill_voucher"
    __table_args__ = (
        # 原表没有索引。秒杀活动判定高频用到时间区间，建议补一个联合索引
        Index("idx_begin_end", "begin_time", "end_time"),
        {"comment": "秒杀优惠券表，与优惠券是一对一关系"},
    )

    voucher_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("tb_voucher.id"),
        primary_key=True,
        comment="关联的优惠券的id",
    )
    stock: Mapped[int] = mapped_column(Integer, nullable=False, comment="库存")
    create_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        server_default=text("CURRENT_TIMESTAMP"),
        comment="创建时间",
    )
    begin_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="生效时间"
    )
    end_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="失效时间"
    )
    update_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        comment="更新时间",
    )

    voucher: Mapped["Voucher"] = relationship(back_populates="seckill")

    def __repr__(self) -> str:
        return f"<SeckillVoucher(voucher_id={self.voucher_id}, stock={self.stock})>"


class VoucherOrder(Base):
    """优惠券订单（对应 tb_voucher_order）

    id 不是数据库自增，而是由 utils/redisIdWorker.nextId("order") 产出。
    普通券下单走这里；秒杀券下单后续会再建一张 tb_seckill_voucher_order。
    """

    __tablename__ = "tb_voucher_order"
    __table_args__ = (
        Index("fk_voucher_id", "voucher_id"),
        Index("idx_user_voucher", "user_id", "voucher_id"),
        {"comment": "优惠券订单表"},
    )

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=False, comment="主键"
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="下单的用户id"
    )
    voucher_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, comment="购买的代金券id"
    )
    pay_type: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=1,
        server_default=text("1"),
        comment="支付方式 1：余额支付；2：支付宝；3：微信",
    )
    status: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=1,
        server_default=text("1"),
        comment="订单状态 1未支付 2已支付 3已核销 4已取消 5退款中 6已退款",
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        server_default=text("CURRENT_TIMESTAMP"),
        comment="下单时间",
    )
    pay_time: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True, comment="支付时间"
    )
    use_time: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True, comment="核销时间"
    )
    refund_time: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True, comment="退款时间"
    )
    update_time: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        comment="更新时间",
    )

    def __repr__(self) -> str:
        return (
            f"<VoucherOrder(id={self.id}, user_id={self.user_id}, "
            f"voucher_id={self.voucher_id}, status={self.status})>"
        )
