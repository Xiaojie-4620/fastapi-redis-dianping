<script setup lang="ts">
/** 秒杀券卡片：库存进度 + 倒计时 + 抢购按钮 */
import { computed } from 'vue'
import CountdownTimer from './CountdownTimer.vue'
import { SeckillStatus, VoucherType } from '@/types/voucher'
import type { VoucherRecord } from '@/types/voucher'
import type { useCountdown } from '@/composables/useCountdown'
import { fenToYuan, fenToYuanInt, formatDateTime, normalizeMultiline } from '@/utils/format'

const props = defineProps<{
  voucher: VoucherRecord
  /** 距开始 / 距结束的倒计时 */
  countdown: ReturnType<typeof useCountdown>
  /** 请求进行中 */
  loading?: boolean
}>()

const emit = defineEmits<{
  (e: 'seckill', voucher: VoucherRecord): void
}>()

const status = computed(() => props.voucher.seckillStatus ?? SeckillStatus.NOT_STARTED)

/** 后端可能把换行返回成字面 `\n`，统一规范化，配合 pre-line 才能换行 */
const rulesText = computed(() => normalizeMultiline(props.voucher.rules))

const isRunning = computed(() => status.value === SeckillStatus.RUNNING)
const isNotStarted = computed(() => status.value === SeckillStatus.NOT_STARTED)
const isEnded = computed(() => status.value === SeckillStatus.ENDED)
const isSoldOut = computed(() => status.value === SeckillStatus.SOLD_OUT)

const stock = computed(() => props.voucher.stock ?? 0)

/** 只展示剩余库存，进度条用「本次加载中见过的最大库存」近似总量 */
const maxStock = computed(() => Math.max(props.voucher.stock ?? 0, 1))
const stockPercent = computed(() => {
  const ratio = stock.value / maxStock.value
  return Math.max(0, Math.min(100, ratio * 100))
})

const countdownLabel = computed(() => (isNotStarted.value ? '距开始' : isEnded.value ? '' : '距结束'))

const buttonText = computed(() => {
  if (isSoldOut.value) return '已售罄'
  if (isEnded.value) return '已结束'
  if (isNotStarted.value) return '未开始'
  return '立即抢购'
})

const canSeckill = computed(() => isRunning.value && !props.loading)

function onSeckill() {
  if (!canSeckill.value) return
  emit('seckill', props.voucher)
}

const statusText = computed(() => {
  switch (status.value) {
    case SeckillStatus.RUNNING:
      return '抢购中'
    case SeckillStatus.NOT_STARTED:
      return '未开始'
    case SeckillStatus.ENDED:
      return '已结束'
    case SeckillStatus.SOLD_OUT:
      return '已售罄'
    default:
      return '未知'
  }
})
</script>

<template>
  <article class="seckill-card">
    <div class="seckill-card__left">
      <div class="price">
        <span class="price__symbol">¥</span>
        <span class="price__value">{{ fenToYuanInt(voucher.payValue) }}</span>
      </div>
      <div class="price__origin">原价 ¥{{ fenToYuan(voucher.actualValue) }}</div>
      <span class="tag" :class="`tag--status-${status}`">{{ statusText }}</span>
    </div>

    <div class="seckill-card__body">
      <header class="seckill-card__header">
        <h3 class="seckill-card__title">{{ voucher.title }}</h3>
        <span v-if="voucher.type === VoucherType.SECKILL" class="tag tag--hot">秒杀</span>
      </header>
      <p v-if="voucher.subTitle" class="seckill-card__subtitle">{{ voucher.subTitle }}</p>
      <p v-if="rulesText" class="seckill-card__rules">使用规则：{{ rulesText }}</p>

      <div class="seckill-card__meta">
        <span class="muted">活动期：{{ formatDateTime(voucher.beginTime) }} ~ {{ formatDateTime(voucher.endTime) }}</span>
      </div>

      <div class="stock">
        <div class="stock__bar">
          <div class="stock__fill" :style="{ width: `${stockPercent}%` }"></div>
        </div>
        <span class="stock__text">剩余 <strong>{{ stock }}</strong> 张</span>
      </div>

      <div class="seckill-card__action">
        <CountdownTimer
          v-if="!isEnded && !isSoldOut"
          :countdown="countdown"
          :label="countdownLabel"
        />
        <span v-else class="muted">{{ statusText === '已售罄' ? '手慢了，下次早点来' : '活动已结束' }}</span>

        <button
          class="btn btn--seckill"
          :disabled="!canSeckill"
          @click="onSeckill"
        >
          {{ loading ? '抢购中...' : buttonText }}
        </button>
      </div>
    </div>
  </article>
</template>

<style scoped>
.seckill-card {
  display: flex;
  gap: 16px;
  padding: 16px;
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
  border: 1px solid #ffe2cc;
}

.seckill-card__left {
  flex: 0 0 118px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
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
  color: var(--color-text-3);
  font-size: 12px;
  text-decoration: line-through;
}

.seckill-card__body {
  flex: 1;
  min-width: 0;
}

.seckill-card__header {
  display: flex;
  align-items: center;
  gap: 8px;
}

.seckill-card__title {
  margin: 0;
  font-size: 17px;
  font-weight: 700;
}

.seckill-card__subtitle {
  margin: 4px 0 0;
  color: var(--color-text-2);
  font-size: 13px;
}

.seckill-card__rules {
  margin: 6px 0 0;
  color: var(--color-text-3);
  font-size: 12px;
  white-space: pre-line;
}

.seckill-card__meta {
  margin-top: 8px;
}

.muted {
  color: var(--color-text-3);
  font-size: 12px;
}

.tag {
  padding: 1px 8px;
  border-radius: 4px;
  font-size: 12px;
  flex: none;
}

.tag--hot {
  background: #fff1e8;
  color: var(--color-primary);
}

.tag--status-0 {
  background: #eef3ff;
  color: #3a6ff7;
}

.tag--status-1 {
  background: #e8fff1;
  color: #12a150;
}

.tag--status-2,
.tag--status-3 {
  background: #f2f3f5;
  color: var(--color-text-3);
}

.stock {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
}

.stock__bar {
  flex: 1;
  height: 8px;
  border-radius: 4px;
  background: #f2f3f5;
  overflow: hidden;
}

.stock__fill {
  height: 100%;
  background: linear-gradient(90deg, #ff9a3c, #ff6a00);
  transition: width 0.3s ease;
}

.stock__text {
  flex: none;
  color: var(--color-text-2);
  font-size: 12px;
}

.stock__text strong {
  color: var(--color-primary);
}

.seckill-card__action {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 14px;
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
</style>
