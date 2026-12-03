<script setup lang="ts">
/**
 * 优惠券列表：负责取数（GET /api/voucher/list?types=&current=&size=）、
 * 加载 / 错误 / 空状态、倒计时校准与单条数据回填。
 * 抢购动作由父组件处理，本组件只把点击事件抛上去。
 */
import { computed, onMounted, ref, shallowRef } from 'vue'
import VoucherCard from './VoucherCard.vue'
import SeckillVoucherCard from './SeckillVoucherCard.vue'
import { fetchVoucherList } from '@/api/voucher'
import { useCountdown } from '@/composables/useCountdown'
import { VoucherType } from '@/types/voucher'
import type { VoucherRecord } from '@/types/voucher'
import { toTimestamp } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    /** 券类型：0 普通券，1 秒杀券 */
    type: VoucherType | number
    current?: number
    size?: number
    /** 正在抢购中的券 id，由父组件持有（切 Tab 也不会丢状态） */
    loadingId?: number
  }>(),
  { current: 1, size: 10, loadingId: 0 }
)

const emit = defineEmits<{
  (e: 'seckill', voucher: VoucherRecord): void
  (e: 'buy', voucher: VoucherRecord): void
}>()

const vouchers = shallowRef<VoucherRecord[]>([])
const loading = ref(false)
const error = ref('')
const total = ref(0)

/** 服务器时间与本机时间的偏移量（毫秒） */
const serverOffset = ref(0)
/** 每个券 id 对应的倒计时实例 */
const countdowns = new Map<number, ReturnType<typeof useCountdown>>()

const isSeckillTab = computed(() => props.type === VoucherType.SECKILL)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await fetchVoucherList(props.type, props.current, props.size)
    vouchers.value = data.records ?? []
    total.value = data.total ?? vouchers.value.length

    // 用返回的服务器时间校准倒计时，避免本机时钟不准
    const serverNow = data.records?.[0]?.currentTime
    if (serverNow) {
      serverOffset.value = toTimestamp(serverNow) - Date.now()
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载失败'
    vouchers.value = []
  } finally {
    loading.value = false
  }
}

/** 抢购成功后用最新的券数据替换列表中那一条（库存、状态即时更新） */
function patch(voucher: VoucherRecord) {
  const index = vouchers.value.findIndex((item) => item.id === voucher.id)
  if (index === -1) return
  const next = [...vouchers.value]
  next[index] = { ...next[index], ...voucher }
  vouchers.value = next
}

/** 懒创建倒计时：同一张券只创建一次，目标时间随数据更新 */
function countdownFor(voucher: VoucherRecord) {
  let instance = countdowns.get(voucher.id)
  if (!instance) {
    // 注意：不能在 v-if 里动态创建 composable，这里用工厂函数手动持有实例
    instance = useCountdown(() => {
      const current = vouchers.value.find((item) => item.id === voucher.id)
      if (!current) return undefined
      const running = (current.seckillStatus ?? 0) === 1
      return running ? current.endTime : current.beginTime
    }, { offsetRef: serverOffset, onFinish: load })
    countdowns.set(voucher.id, instance)
  }
  return instance
}

function onSeckill(voucher: VoucherRecord) {
  emit('seckill', voucher)
}

function onBuy(voucher: VoucherRecord) {
  emit('buy', voucher)
}

defineExpose({ load, patch })

onMounted(load)
</script>

<template>
  <section class="voucher-list">
    <div v-if="loading" class="state">正在加载优惠券…</div>

    <div v-else-if="error" class="state state--error">
      <p>{{ error }}</p>
      <button class="btn btn--ghost" @click="load">重新加载</button>
    </div>

    <div v-else-if="vouchers.length === 0" class="state">
      暂无优惠券数据（请确认后端 /api/voucher/list?types={{ type }} 已实现，且库里有数据）
    </div>

    <template v-else>
      <div class="voucher-list__grid">
        <template v-for="voucher in vouchers" :key="voucher.id">
          <SeckillVoucherCard
            v-if="isSeckillTab"
            :voucher="voucher"
            :countdown="countdownFor(voucher)"
            :loading="props.loadingId === voucher.id"
            @seckill="onSeckill"
          />
          <VoucherCard
            v-else
            :voucher="voucher"
            :loading="props.loadingId === voucher.id"
            @buy="onBuy"
          />
        </template>
      </div>
      <p class="voucher-list__total">共 {{ total }} 张优惠券</p>
    </template>
  </section>
</template>

<style scoped>
.voucher-list__grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
  gap: 14px;
}

.voucher-list__total {
  margin: 16px 0 0;
  color: var(--color-text-3);
  font-size: 12px;
  text-align: center;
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
</style>
