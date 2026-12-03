/**
 * 与后端约定的类型定义。
 *
 * 对应 FastAPI 侧：
 *   - schemas/voucher.py 中的 VoucherItem / PageResult / SeckillResult
 *   - 统一响应体： { "msg": 200, "data": ..., "detail": null }
 *
 * 命名约定：后端 Pydantic 用 snake_case 字段名 + alias 输出 camelCase，
 *          前端统一使用 camelCase，两边字段一一对应。
 */

/** 统一响应体，msg 承载 HTTP 语义码（200/400/401/404/500） */
export interface ApiResponse<T> {
  msg: number
  data: T | null
  detail?: string | null
}

/** 分页数据结构 */
export interface PageResult<T> {
  total: number
  current: number
  size: number
  records: T[]
}

/** 券类型：0 普通券，1 秒杀券（对应 tb_voucher.type） */
export enum VoucherType {
  NORMAL = 0,
  SECKILL = 1
}

/** 券状态：1 上架，2 下架，3 过期（对应 tb_voucher.status） */
export enum VoucherStatus {
  ONLINE = 1,
  OFFLINE = 2,
  EXPIRED = 3
}

/**
 * 秒杀状态：由后端根据「服务器当前时间 + 库存」实时计算后下发，
 * 前端只做展示，不自行判断业务状态。
 */
export enum SeckillStatus {
  /** 未开始（now < beginTime） */
  NOT_STARTED = 0,
  /** 抢购中（beginTime <= now <= endTime 且 stock > 0） */
  RUNNING = 1,
  /** 已结束（now > endTime） */
  ENDED = 2,
  /** 已售罄（stock <= 0） */
  SOLD_OUT = 3
}

/**
 * 优惠券列表项 / 详情。
 * 数值字段说明：
 *   - payValue / actualValue 单位为「分」，前端展示时除以 100
 *   - stock / seckillStatus / beginTime / endTime 仅秒杀券存在，普通券为 undefined
 */
export interface VoucherRecord {
  id: number
  shopId?: number
  title: string
  subTitle?: string
  rules?: string
  payValue: number
  actualValue: number
  type: VoucherType | number
  status: VoucherStatus | number
  stock?: number
  beginTime?: string
  endTime?: string
  seckillStatus?: SeckillStatus | number
  /** 服务器当前时间（ISO8601），前端用它校准倒计时，避免本地时钟不准 */
  currentTime?: string
}

/** GET /api/voucher/list/{type} 的 data */
export type VoucherListData = PageResult<VoucherRecord>

/** GET /api/voucher/{id} 的 data */
export type VoucherDetailData = VoucherRecord

/** POST /api/voucher/seckill/{id} 的 data */
export interface SeckillOrderData {
  /** 全局 ID 生成器（Redis 自增）产出的订单号 */
  orderId: number
}

/** POST /api/voucher/order/{id} 的 data（普通券下单，不抢库存） */
export interface VoucherOrderData {
  /** 订单号，同样由全局 ID 生成器产出 */
  orderId: number
}

/** GET /api/voucher/seckill/result/{orderId} 的 data（异步下单时轮询用） */
export interface SeckillResultData {
  orderId: number
  /** 0 处理中，1 成功，2 失败 */
  status: number
  voucherId?: number
  reason?: string
}

/** 订单状态：对应 tb_voucher_order.status */
export enum OrderStatus {
  UNPAID = 1,
  PAID = 2,
  USED = 3,
  CANCELED = 4,
  REFUNDING = 5,
  REFUNDED = 6
}

/**
 * 我的订单（GET /api/voucher/orders）
 *
 * 后端做了三表联查：tb_voucher_order JOIN tb_voucher JOIN user，
 * 所以一条记录里同时有订单字段、券字段（title / payValue / ...）
 * 和下单用户字段（account / nickname）。
 */
export interface OrderRecord {
  orderId: number
  userId: number
  voucherId: number
  payType: number
  status: OrderStatus | number
  createTime?: string | null
  payTime?: string | null
  /** 下面两个来自联表的 user 表 */
  account: string
  nickname: string
  /** 下面这些来自联表的 tb_voucher 表 */
  title: string
  subTitle?: string | null
  rules?: string | null
  payValue: number
  actualValue: number
  voucherType: VoucherType | number
}

/** GET /api/voucher/orders 的 data */
export type OrderListData = PageResult<OrderRecord>

