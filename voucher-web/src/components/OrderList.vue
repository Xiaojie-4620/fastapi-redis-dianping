<script setup lang="ts">
/**
 * 我的订单页面
 *
 * 取数：GET /api/voucher/orders?current=&size=（需要登录）
 * 后端一条 SQL 做了三表联查：
 *   tb_voucher_order o JOIN tb_voucher v ON o.voucher_id = v.id
 *                      JOIN user         u ON o.user_id    = u.id
 * 所以每行既有订单信息（订单号 / 状态 / 下单时间），
 * 也有券信息（标题 / 面额）和下单用户信息（账号 / 昵称）。
 */
import { computed, onMounted, ref } from 'vue'
import { fetchMyOrders } from '@/api/voucher'
import { OrderStatus } from '@/types/voucher'
import type { OrderRecord } from '@/types/voucher'
import { fenToYuan, formatDateTime } from '@/utils/format'

const props = withDefaults(defineProps<{ size?: number }>(), { size: 5 })

const orders = ref<OrderRecord[]>([])
const loading = ref(false)
const error = ref('')
const current = ref(1)
const total = ref(0)

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / props.size)))
const hasPrev = computed(() => current.value > 1)
const hasNext = computed(() => current.value < totalPages.value)

/** 订单状态 -> 中文文案与配色 */
const STATUS_MAP: Record<number, { text: string; tone: string }> = {
  [OrderStatus.UNPAID]: { text: '未支付', tone: 'warn' },
  [OrderStatus.PAID]: { text: '已支付', tone: 'ok' },
  [OrderStatus.USED]: { text: '已核销', tone: 'muted' },
  [OrderStatus.CANCELED]: { text: '已取消', tone: 'muted' },
  [OrderStatus.REFUNDING]: { text: '退款中', tone: 'warn' },
  [OrderStatus.REFUNDED]: { text: '已退款', tone: 'muted' }
}

function statusText(status: number): string {
  return STATUS_MAP[status]?.text ?? `未知(${status})`
}

function statusTone(status: number): string {
  return STATUS_MAP[status]?.tone ?? 'muted'
}

const PAY_TYPE_MAP: Record<number, string> = {
  1: '余额支付',
  2: '支付宝',
  3: '微信'
}

function payTypeText(payType: number): string {
  return PAY_TYPE_MAP[payType] ?? '其他'
}

function voucherTypeText(type: number): string {
  return type === 1 ? '秒杀券' : '代金券'
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await fetchMyOrders(current.value, props.size)
    orders.value = data.records ?? []
    total.value = data.total ?? orders.value.length
    // 删掉最后一页的最后一条后，页码可能越界，回退一页重查
    if (orders.value.length === 0 && current.value > 1) {
      current.value = Math.max(1, totalPages.value)
      await load()
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载失败'
    orders.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function go(delta: number) {
  const next = current.value + delta
  if (next < 1 || next > totalPages.value) return
  current.value = next
  void load()
}

defineExpose({ load })

onMounted(load)
</script>

<template>
  <section class="orders">
    <header class="orders__head">
      <div>
        <h2>我的订单</h2>
        <p>数据来自后端三表联查：<code>tb_voucher_order JOIN tb_voucher JOIN user</code></p>
      </div>
      <button class="orders__refresh" type="button" :disabled="loading" @click="load">
        {{ loading ? '刷新中…' : '刷新' }}
      </button>
    </header>

    <div v-if="loading && orders.length === 0" class="state">正在加载订单…</div>

    <div v-else-if="error" class="state state--error">
      <p>{{ error }}</p>
      <button class="btn btn--ghost" @click="load">重新加载</button>
    </div>

    <div v-else-if="orders.length === 0" class="state">
      你还没有订单，去「优惠券秒杀」里抢一张试试吧
    </div>

    <template v-else>
      <ul class="orders__list">
        <li v-for="order in orders" :key="order.orderId" class="order">
          <div class="order__main">
            <div class="order__title-row">
              <span class="order__title">{{ order.title }}</span>
              <span class="tag tag--type">{{ voucherTypeText(order.voucherType) }}</span>
              <span class="tag" :class="`tag--${statusTone(order.status)}`">
                {{ statusText(order.status) }}
              </span>
            </div>
            <p v-if="order.subTitle" class="order__sub">{{ order.subTitle }}</p>
            <div class="order__meta">
              <span>订单号：{{ order.orderId }}</span>
              <!-- <span>券 ID：{{ order.voucherId }}</span> -->
              <span>{{ payTypeText(order.payType) }}</span>
            </div>
            <div class="order__meta">
              <!-- 这两个字段来自联表的 user 表 -->
              <span>下单账号：{{ order.account }}</span>
              <span>昵称：{{ order.nickname || '-' }}</span>
              <!-- <span>用户 ID：{{ order.userId }}</span> -->
            </div>
          </div>

          <div class="order__side">
            <div class="order__amount">
              <span class="order__amount-label">实付</span>
              <span class="order__amount-value">¥{{ fenToYuan(order.payValue) }}</span>
            </div>
            <div class="order__origin">原价 ¥{{ fenToYuan(order.actualValue) }}</div>
            <div class="order__time">{{ formatDateTime(order.createTime) }}</div>
          </div>
        </li>
      </ul>

      <div class="orders__foot">
        <span>共 {{ total }} 笔订单 · 第 {{ current }} / {{ totalPages }} 页</span>
        <div class="pager">
          <button type="button" :disabled="!hasPrev || loading" @click="go(-1)">上一页</button>
          <button type="button" :disabled="!hasNext || loading" @click="go(1)">下一页</button>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.orders__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.orders__head h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 800;
}

.orders__head p {
  margin: 6px 0 0;
  color: var(--color-text-3);
  font-size: 12px;
}

.orders__head code {
  padding: 1px 5px;
  border-radius: 4px;
  background: #f2f3f5;
  font-size: 11px;
}

.orders__refresh {
  flex: none;
  padding: 7px 16px;
  border-radius: 999px;
  background: #fff;
  color: var(--color-text-2);
  font-size: 13px;
  font-weight: 600;
  box-shadow: var(--shadow-card);
}

.orders__refresh:hover:not(:disabled) {
  color: var(--color-primary);
}

.orders__list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.order {
  display: flex;
  align-items: stretch;
  justify-content: space-between;
  gap: 18px;
  padding: 16px 18px;
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
}

.order__main {
  min-width: 0;
  flex: 1;
}

.order__title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.order__title {
  font-size: 15px;
  font-weight: 700;
}

.order__sub {
  margin: 6px 0 0;
  color: var(--color-text-2);
  font-size: 13px;
}

.order__meta {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
  margin-top: 8px;
  color: var(--color-text-3);
  font-size: 12px;
}

.order__side {
  flex: none;
  width: 170px;
  text-align: right;
  border-left: 1px dashed var(--color-border);
  padding-left: 16px;
}

.order__amount {
  display: flex;
  align-items: baseline;
  justify-content: flex-end;
  gap: 6px;
}

.order__amount-label {
  color: var(--color-text-3);
  font-size: 12px;
}

.order__amount-value {
  color: var(--color-primary);
  font-size: 20px;
  font-weight: 800;
}

.order__origin {
  margin-top: 2px;
  color: var(--color-text-3);
  font-size: 12px;
  text-decoration: line-through;
}

.order__time {
  margin-top: 8px;
  color: var(--color-text-2);
  font-size: 12px;
}

.tag {
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}

.tag--type {
  background: #fff1e8;
  color: var(--color-primary);
}

.tag--ok {
  background: #e8fff1;
  color: #12a150;
}

.tag--warn {
  background: #fff7e8;
  color: #ad6800;
}

.tag--muted {
  background: #f2f3f5;
  color: var(--color-text-3);
}

.orders__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 16px;
  color: var(--color-text-3);
  font-size: 12px;
}

.pager {
  display: flex;
  gap: 8px;
}

.pager button {
  padding: 6px 14px;
  border-radius: 999px;
  background: #fff;
  color: var(--color-text-2);
  font-size: 12px;
  font-weight: 600;
  box-shadow: var(--shadow-card);
}

.pager button:hover:not(:disabled) {
  color: var(--color-primary);
}

.pager button:disabled {
  opacity: 0.45;
}

.state {
  padding: 48px 16px;
  text-align: center;
  color: var(--color-text-2);
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
}

.state--error {
  color: var(--color-danger);
}

.btn--ghost {
  margin-top: 10px;
  padding: 6px 18px;
  border: 1px solid var(--color-border);
  border-radius: 999px;
  color: var(--color-text-2);
  background: #fff;
}

.btn--ghost:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
}

@media (max-width: 640px) {
  .order {
    flex-direction: column;
  }

  .order__side {
    width: 100%;
    border-left: none;
    border-top: 1px dashed var(--color-border);
    padding: 12px 0 0;
    text-align: left;
  }

  .order__amount {
    justify-content: flex-start;
  }
}
</style>
