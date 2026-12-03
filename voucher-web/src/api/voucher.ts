/**
 * 优惠券相关接口（与后端契约一一对应）
 *
 *  GET  /api/voucher/list?types=&current=&size=   秒杀/普通券分页列表（query 形式）
 *  GET  /api/voucher/{id}                  券详情
 *  POST /api/voucher/order/{id}            普通券下单，返回全局 ID 生成器产出的 orderId
 *  POST /api/voucher/seckill/{id}          秒杀下单，返回全局 ID 生成器产出的 orderId
 *  GET  /api/voucher/seckill/result/{orderId}  异步下单结果轮询
 *  GET  /api/voucher/orders                我的订单（后端三表联查，需要登录）
 *
 * 说明：下单接口需要登录，api/request.ts 会自动带上 Authorization: Bearer <JWT>，
 *       后端从中解出 userId 写入订单（不再固定为 1）。
 */
import { request } from './request'
import type {
  OrderListData,
  SeckillOrderData,
  SeckillResultData,
  VoucherDetailData,
  VoucherListData,
  VoucherOrderData,
  VoucherType
} from '@/types/voucher'

/**
 * 分页查询优惠券（query 形式）
 * 实际请求：GET /api/voucher/list?types=1&current=1&size=10
 * @param type 0 普通券 / 1 秒杀券（后端参数名为 types）
 * @param current 页码，从 1 开始
 * @param size 每页条数
 */
export function fetchVoucherList(type: VoucherType | number, current = 1, size = 10) {
  return request<VoucherListData>('/api/voucher/list', {
    query: { types: type, current, size }
  })
}

/** 查询优惠券详情（抢购成功后用它回填最新库存） */
export function fetchVoucherDetail(id: number) {
  return request<VoucherDetailData>(`/api/voucher/${id}`)
}

/** 秒杀下单，成功返回全局 ID 生成器产出的 orderId */
export function seckillVoucher(id: number, signal?: AbortSignal) {
  return request<SeckillOrderData>(`/api/voucher/seckill/${id}`, {
    method: 'POST',
    signal
  })
}

/**
 * 普通券下单（不抢库存，随时可买）
 * 后端需要新增 POST /api/voucher/order/{id}，返回同样是全局 ID 生成器产出的 orderId。
 */
export function buyVoucher(id: number, signal?: AbortSignal) {
  return request<VoucherOrderData>(`/api/voucher/order/${id}`, {
    method: 'POST',
    signal
  })
}

/** 异步下单结果查询（后端做成异步下单时使用） */
export function fetchSeckillResult(orderId: number) {
  return request<SeckillResultData>(`/api/voucher/seckill/result/${orderId}`)
}

/**
 * 我的订单（分页）
 * 需要登录：request.ts 会自动带上 Authorization: Bearer <token>，
 * 后端只返回当前 token 对应用户的订单，并做 order JOIN voucher JOIN user 的联表查询。
 */
export function fetchMyOrders(current = 1, size = 10) {
  return request<OrderListData>('/api/voucher/orders', {
    query: { current, size }
  })
}
