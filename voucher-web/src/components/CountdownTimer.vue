<script setup lang="ts">
/**
 * 倒计时展示组件
 * props.countdown 由父组件通过 useCountdown 创建（ref 经 props 传递会被自动解包成普通对象，
 * 但其内部属性仍是 computed，因此这里通过 props.countdown.xxx 访问即可保持响应式）。
 */
import type { useCountdown } from '@/composables/useCountdown'

defineProps<{
  /** useCountdown() 的返回值 */
  countdown: ReturnType<typeof useCountdown>
  /** 前缀文案，例如「距开始」「距结束」 */
  label?: string
}>()
</script>

<template>
  <span class="countdown">
    <span v-if="label" class="countdown__label">{{ label }}</span>
    <span class="countdown__time">{{ countdown.text.value }}</span>
  </span>
</template>

<style scoped>
.countdown {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-variant-numeric: tabular-nums;
}

.countdown__label {
  color: var(--color-text-2);
  font-size: 12px;
}

.countdown__time {
  color: var(--color-primary);
  font-weight: 700;
  letter-spacing: 0.5px;
}
</style>
