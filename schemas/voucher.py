"""
优惠券相关的 Pydantic 模型（前后端契约的唯一定义处）

字段命名约定：Python 侧 snake_case，对外输出 camelCase（Field(alias=...)）。
前端 voucher-web/src/types/voucher.ts 与本文件一一对应。
"""
from datetime import datetime
from enum import IntEnum
from typing import Generic, Optional, TypeVar

from pydantic import AliasPath, BaseModel, ConfigDict, Field, computed_field, model_validator

T = TypeVar("T")


class VoucherType(IntEnum):
    """tb_voucher.type"""

    NORMAL = 0  # 普通券
    SECKILL = 1  # 秒杀券


class VoucherStatus(IntEnum):
    """tb_voucher.status"""

    ONLINE = 1  # 上架
    OFFLINE = 2  # 下架
    EXPIRED = 3  # 过期


class SeckillStatus(IntEnum):
    """秒杀状态：后端根据「服务器时间 + 库存」实时计算，前端只做展示"""

    NOT_STARTED = 0  # 未开始
    RUNNING = 1  # 抢购中
    ENDED = 2  # 已结束
    SOLD_OUT = 3  # 已售罄


class VoucherItem(BaseModel):
    """优惠券列表项 / 详情（普通券与秒杀券统一结构）"""

    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: int
    shop_id: Optional[int] = Field(None, alias="shopId")
    title: str
    sub_title: Optional[str] = Field(None, alias="subTitle")
    rules: Optional[str] = None
    # 单位：分
    pay_value: int = Field(alias="payValue")
    actual_value: int = Field(alias="actualValue")
    type: int
    status: int

    stock: int | None = Field(default=None, validation_alias=AliasPath("seckill", "stock"))
    begin_time: Optional[datetime] = Field(None, alias="beginTime", validation_alias=AliasPath("seckill", "begin_time"))
    end_time: Optional[datetime] = Field(None, alias="endTime", validation_alias=AliasPath("seckill", "end_time"))
    # 秒杀状态：0 未开始 / 1 抢购中 / 2 已结束 / 3 已售罄。
    # 不是数据库字段，由下面 fill_time_and_status 根据「服务器当前时间 + 库存」实时算出来。
    seckill_status: Optional[int] = Field(None, alias="seckillStatus")
    # 服务器当前时间，前端据此校准倒计时（避免本机时钟不准）
    current_time: Optional[datetime] = Field(None, alias="currentTime")

    @model_validator(mode="after")
    def fill_time_and_status(self, info):
        # 1. 服务器当前时间：没有就用 now()，前端拿它校准本机时钟
        if self.current_time is None:
            self.current_time = datetime.now()

        # 2. 秒杀状态：普通券（没有 begin_time）保持 None，由前端走普通券卡片
        if self.begin_time is not None:
            now = self.current_time
            if now < self.begin_time:
                self.seckill_status = SeckillStatus.NOT_STARTED
            elif self.end_time is not None and now > self.end_time:
                self.seckill_status = SeckillStatus.ENDED
            elif (self.stock or 0) <= 0:
                self.seckill_status = SeckillStatus.SOLD_OUT
            else:
                self.seckill_status = SeckillStatus.RUNNING
        return self


class PageResult(BaseModel, Generic[T]):
    """通用分页结构"""

    model_config = ConfigDict(populate_by_name=True)

    total: int
    current: int
    size: int
    records: list[T]


class SeckillOrder(BaseModel):
    """秒杀下单成功返回：orderId 由全局 ID 生成器（Redis 自增）产出"""

    model_config = ConfigDict(populate_by_name=True)

    order_id: int = Field(alias="orderId")


class SeckillResultInfo(BaseModel):
    """秒杀结果查询（异步下单时轮询用）"""

    model_config = ConfigDict(populate_by_name=True)

    order_id: int = Field(alias="orderId")
    status: int = Field(description="0 处理中，1 成功，2 失败")
    voucher_id: Optional[int] = Field(None, alias="voucherId")
    reason: Optional[str] = Field(None, description="失败原因")


class VoucherOrderStatus(IntEnum):
    """tb_voucher_order.status"""

    UNPAID = 1  # 未支付
    PAID = 2  # 已支付
    USED = 3  # 已核销
    CANCELED = 4  # 已取消
    REFUNDING = 5  # 退款中
    REFUNDED = 6  # 已退款


class VoucherOrderCreate(BaseModel):
    """下单请求体（POST /api/voucher/order/{id}）

    user_id 目前可以为空：项目还没接登录，为空时后端用 DEFAULT_USER_ID 兜底。
    将来接入 JWT 后，改成从 token 里解析 user_id，前端不需要改。
    """

    model_config = ConfigDict(populate_by_name=True)

    user_id: Optional[int] = Field(None, alias="userId", description="下单用户id")
    pay_type: int = Field(1, alias="payType", description="支付方式 1余额 2支付宝 3微信")


class VoucherOrderInfo(BaseModel):
    """订单信息（下单成功后的返回，字段与 tb_voucher_order 对应）"""

    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: int = Field(alias="orderId")
    user_id: int = Field(alias="userId")
    voucher_id: int = Field(alias="voucherId")
    pay_type: int = Field(alias="payType")
    status: int = Field(description="1未支付 2已支付 3已核销 4已取消 5退款中 6已退款")
    create_time: Optional[datetime] = Field(None, alias="createTime")

class Order(BaseModel):
    id: int = Field(description="订单的id")
    user_id: int = Field(alias="userId", description="下单用户的id")
    voucher_id: int = Field(alias="voucherId", description="优惠券的id")

    model_config = ConfigDict(
        from_attributes = True,
        populate_by_name= True
    )

class VoucherOrderDetail(BaseModel):
    """我的订单列表项 —— 三表联查的结果

    对应 crud/voucher.py::get_orders_by_user 的 JOIN：
        tb_voucher_order o
          JOIN tb_voucher v ON o.voucher_id = v.id
          JOIN user         u ON o.user_id    = u.id

    所以除了订单自身的字段，还带上了券的信息（v.*）和下单用户的信息（u.*）。
    """

    model_config = ConfigDict(populate_by_name=True)

    # --- tb_voucher_order ---
    order_id: int = Field(alias="orderId")
    user_id: int = Field(alias="userId")
    voucher_id: int = Field(alias="voucherId")
    pay_type: int = Field(alias="payType")
    status: int = Field(description="1未支付 2已支付 3已核销 4已取消 5退款中 6已退款")
    create_time: Optional[datetime] = Field(None, alias="createTime")
    pay_time: Optional[datetime] = Field(None, alias="payTime")

    # --- user（联表带出）---
    account: str = Field(description="下单账号")
    nickname: str = Field(description="下单用户昵称")

    # --- tb_voucher（联表带出）---
    title: str
    sub_title: Optional[str] = Field(None, alias="subTitle")
    rules: Optional[str] = None
    pay_value: int = Field(alias="payValue")
    actual_value: int = Field(alias="actualValue")
    voucher_type: int = Field(alias="voucherType", description="0 普通券 / 1 秒杀券")

    @classmethod
    def from_join(cls, order, voucher, user) -> "VoucherOrderDetail":
        """把联表查出来的三行对象拼成一个响应对象"""
        return cls(
            orderId=order.id,
            userId=order.user_id,
            voucherId=order.voucher_id,
            payType=order.pay_type,
            status=order.status,
            createTime=order.create_time,
            payTime=order.pay_time,
            account=user.account,
            nickname=user.nickname,
            title=voucher.title,
            subTitle=voucher.sub_title,
            rules=voucher.rules,
            payValue=voucher.pay_value,
            actualValue=voucher.actual_value,
            voucherType=voucher.type,
        )


class SeckillVoucherCreate(BaseModel):
    """创建秒杀券的请求体模型"""
    # 以下是 tb_voucher 表的字段
    shop_id: int = Field(..., alias="shopId", description="商铺ID")
    title: str = Field(..., description="优惠券标题")
    sub_title: str | None = Field(None, alias="subTitle", description="副标题")
    rules: str | None = Field(None, description="使用规则")
    pay_value: int = Field(..., alias="payValue", description="支付金额，单位：分")
    actual_value: int = Field(..., alias="actualValue", description="抵扣金额，单位：分")

    # 以下是 tb_seckill_voucher 表的特有字段
    stock: int = Field(..., description="秒杀库存")
    begin_time: datetime = Field(..., alias="beginTime", description="秒杀开始时间")
    end_time: datetime = Field(..., alias="endTime", description="秒杀结束时间")