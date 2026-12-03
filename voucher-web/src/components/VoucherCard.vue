<script setup lang="ts">
/** 普通优惠券卡片：展示 tb_voucher 基础信息 + 「立即购买」按钮 */
import { computed } from 'vue'
import { VoucherStatus, VoucherType } from '@/types/voucher'
import type { VoucherRecord } from '@/types/voucher'
import { fenToYuan, fenToYuanInt, formatDateTime, normalizeMultiline } from '@/utils/format'

const props = defineProps<{
  voucher: VoucherRecord
  /** 下单请求进行中 */
  loading?: boolean
}>()

const emit = defineEmits<{
  (e: 'buy', voucher: VoucherRecord): void
}>()

const rulesText = computed(() => normalizeMultiline(props.voucher.rules))

const discount = computed(() => {
  const pay = props.voucher.payValue
  const actual = props.voucher.actualValue
  if (!pay || !actual) return null
  // 折扣 = 支付价 / 抵扣价，例如 80/100 = 8 折
  const zhe = (pay / actual) * 10
  return `${zhe.toFixed(1).replace(/\.0$/, '')}折`
})

const typeText = computed(() =>
  props.voucher.type === VoucherType.SECKILL ? '秒杀券' : '代金券'
)

const statusText = computed(() => {
  switch (props.voucher.status) {
    case VoucherStatus.ONLINE:
      return '上架中'
    case VoucherStatus.OFFLINE:
      return '已下架'
    case VoucherStatus.EXPIRED:
      return '已过期'
    default:
      return '未知状态'
  }
})

const expired = computed(() => props.voucher.status === VoucherStatus.EXPIRED)

/** 只有上架中的券才能购买 */
const canBuy = computed(() => props.voucher.status === VoucherStatus.ONLINE && !props.loading)

const buttonText = computed(() => {
  if (props.loading) return '下单中...'
  if (props.voucher.status === VoucherStatus.OFFLINE) return '已下架'
  if (expired.value) return '已过期'
  return '立即购买'
})

function onBuy() {
  if (!canBuy.value) return
  emit('buy', props.voucher)
}
</script>

<template>
  <article class="voucher-card" :class="{ 'voucher-card--disabled': expired }">
    <div class="voucher-card__left">
      <div class="price">
        <span class="price__symbol">¥</span>
        <span class="price__value">{{ fenToYuanInt(voucher.payValue) }}</span>
      </div>
      <div class="price__origin">原价 ¥{{ fenToYuan(voucher.actualValue) }}</div>
      <div v-if="discount" class="price__discount">{{ discount }}</div>
    </div>

    <div class="voucher-card__body">
      <header class="voucher-card__header">
        <h3 class="voucher-card__title">{{ voucher.title }}</h3>
        <span class="tag tag--plain">{{ typeText }}</span>
      </header>
      <p v-if="voucher.subTitle" class="voucher-card__subtitle">{{ voucher.subTitle }}</p>
      <p v-if="rulesText" class="voucher-card__rules">使用规则：{{ rulesText }}</p>
      <footer class="voucher-card__footer">
        <span class="muted">{{ statusText }}</span>
        <span v-if="voucher.type === VoucherType.SECKILL && voucher.beginTime" class="muted">
          活动期：{{ formatDateTime(voucher.beginTime) }} ~ {{ formatDateTime(voucher.endTime) }}
        </span>
      </footer>

      <div class="voucher-card__action">
        <button class="btn btn--buy" :disabled="!canBuy" @click="onBuy">
          {{ buttonText }}
        </button>
      </div>
    </div>
  </article>
</template>

<style scoped>
.voucher-card {
  display: flex;
  gap: 16px;
  padding: 16px;
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}

.voucher-card:hover {
  transform: translateY(-2px);
  box-shadow: 0 6px 20px rgba(31, 35, 41, 0.1);
}

.voucher-card--disabled {
  opacity: 0.6;
}

.voucher-card__left {
  flex: 0 0 108px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border-right: 1px dashed var(--color-border);
  padding-right: 12px;
}

.price {
  color: var(--color-primary);
  font-weight: 800;
  line-height: 1;
}

.price__symbol {
  font-size: 16px;
}

.price__value {
  font-size: 34px;
}

.price__origin {
  margin-top: 8px;
  color: var(--color-text-3);
  font-size: 12px;
  text-decoration: line-through;
}

.price__discount {
  margin-top: 4px;
  padding: 1px 6px;
  border-radius: 4px;
  background: #fff1e8;
  color: var(--color-primary);
  font-size: 12px;
}

.voucher-card__body {
  flex: 1;
  min-width: 0;
}

.voucher-card__header {
  display: flex;
  align-items: center;
  gap: 8px;
}

.voucher-card__title {
  margin: 0;
  font-size: 17px;
  font-weight: 700;
}

.voucher-card__subtitle {
  margin: 4px 0 0;
  color: var(--color-text-2);
  font-size: 13px;
}

.voucher-card__rules {
  margin: 6px 0 0;
  color: var(--color-text-3);
  font-size: 12px;
  white-space: pre-line;
}

.voucher-card__footer {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 10px;
}

.voucher-card__action {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}

.btn {
  padding: 8px 22px;
  border-radius: 999px;
  font-size: 14px;
  font-weight: 600;
  color: #fff;
  background: var(--color-primary);
  transition: background 0.15s ease;
}

.btn:hover:not(:disabled) {
  background: var(--color-primary-dark);
}

.btn:disabled {
  background: #d9dbe0;
  color: #fff;
}

.muted {
  color: var(--color-text-3);
  font-size: 12px;
}

.tag {
  flex: none;
  padding: 1px 8px;
  border-radius: 4px;
  font-size: 12px;
}

.tag--plain {
  background: #eef3ff;
  color: #3a6ff7;
}
</style>
