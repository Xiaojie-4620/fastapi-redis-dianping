import { computed, onUnmounted, ref, toValue, watch, type MaybeRefOrGetter } from 'vue'
import { formatDuration, toTimestamp } from '@/utils/format'

export interface CountdownOptions {
  /**
   * 服务器时间与本机时间的差值（毫秒）= serverNow - localNow。
   * 由一个「服务器时间」ref 计算得到，用于校准本机时钟。
   * 因为倒计时每秒都会重新计算（target - serverNow），所以即使这个偏移量
   * 在列表加载后才被更新，倒计时也会自动修正。
   */
  offsetRef?: MaybeRefOrGetter<number>
  /** 倒计时归零时的回调（例如自动刷新列表） */
  onFinish?: () => void
}

/**
 * 倒计时 composable
 * @param target 目标时间（ISO8601 字符串 / 毫秒时间戳）
 */
export function useCountdown(target: MaybeRefOrGetter<string | number | undefined>, options: CountdownOptions = {}) {
  const now = ref(Date.now())
  let timer: number | undefined

  const stop = () => {
    if (timer !== undefined) {
      window.clearInterval(timer)
      timer = undefined
    }
  }

  const start = () => {
    stop()
    timer = window.setInterval(() => {
      now.value = Date.now()
    }, 1000)
  }

  const targetTs = computed(() => toTimestamp(toValue(target)))
  const serverNow = computed(() => now.value + toValue(options.offsetRef ?? 0))
  const remaining = computed(() => Math.max(0, targetTs.value - serverNow.value))
  const expired = computed(() => targetTs.value > 0 && remaining.value <= 0)
  const text = computed(() => formatDuration(remaining.value))

  // 目标时间存在才开始计时，避免空数据时空转
  watch(
    targetTs,
    (ts) => {
      if (ts > 0) start()
      else stop()
    },
    { immediate: true }
  )

  // 归零时通知一次（用于开始/结束瞬间刷新列表）
  watch(expired, (isExpired, wasExpired) => {
    if (isExpired && !wasExpired) options.onFinish?.()
  })

  onUnmounted(stop)

  return { remaining, expired, text, stop }
}
