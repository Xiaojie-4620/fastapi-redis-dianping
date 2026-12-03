<script setup lang="ts">
/**
 * 每日签到（挂在顶部账号栏，「退出登录」左边）
 *
 * 交互：点「签到」入口 → 弹出本月日历 + 一个签到按钮。
 *   · 日历：签过的日子加底色（橙色实心），没签的是空白，今天描一圈，未来日期变灰
 *   · 按钮：今天没签时是橙色「签到」，签完变成绿色「已签到」并禁用（这就是「签到后变色」）
 *
 * 数据只查当月（不翻月），所以组件自己算「本月」的格子布局，向后端要一份状态即可：
 *   GET  /api/user/sign  -> { signedToday, signedCount, continuousDays, signedDays }
 *   POST /api/user/sign  -> 签到；签完再 GET 一次刷新，而不是前端自己拼状态
 *
 * 为什么签到成功后不自己 push 今天进 signedDays：
 *   连续天数、本月天数都会跟着变，自己拼容易和后端算法不一致（尤其连续天数那段
 *   有「今天没签要不要归零」的逻辑）。重拉一次最省心，也就一次请求。
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { fetchSignStatus, signToday } from '@/api/auth'
import type { SignStatus } from '@/api/auth'

const emit = defineEmits<{
  /** 签到成功/重复签到后，把最新状态抛给 App.vue，由它统一弹提示 */
  signed: [SignStatus & { alreadySigned: boolean }]
}>()

/** 日历表头。从周日开始（和 LeetCode 的日历一致） */
const WEEKDAYS = ['日', '一', '二', '三', '四', '五', '六']

// 本月的布局，一次算好即可（组件存活期间不会跨月，跨月刷新页面即可）
const now = new Date()
const year = now.getFullYear()
const month = now.getMonth() // 0 基：10 月 = 9
const today = now.getDate()

/** 1 号是星期几（0=周日）—— 决定日历前面要留几个空格 */
const firstWeekday = new Date(year, month, 1).getDay()
/** 本月有多少天 */
const daysInMonth = new Date(year, month + 1, 0).getDate()

/**
 * 日历格子，长度 = 前导空格 + 天数。
 * null 表示「这个位置不属于本月」（用来把 1 号顶到正确的星期列下）。
 */
const cells: (number | null)[] = [
  ...Array.from({ length: firstWeekday }, () => null),
  ...Array.from({ length: daysInMonth }, (_, i) => i + 1)
]

const open = ref(false)
const loading = ref(false)
const signing = ref(false)
const error = ref('')
const status = ref<SignStatus | null>(null)

/** 已签到的日子，用于 O(1) 判断某个格子要不要上色 */
const signedSet = computed(() => new Set(status.value?.signedDays ?? []))

// ---- 取数 ----
async function load() {
  loading.value = true
  error.value = ''
  try {
    status.value = await fetchSignStatus()
  } catch (err) {
    error.value = err instanceof Error && err.message ? err.message : '签到状态加载失败'
    status.value = null
  } finally {
    loading.value = false
  }
}

async function toggle() {
  open.value = !open.value
  // 每次打开都重拉：别的标签页签过了、或是昨天打开忘了关，重新打开要拿到最新状态
  if (open.value) await load()
}

async function doSign() {
  if (signing.value || status.value?.signedToday) return
  signing.value = true
  error.value = ''
  try {
    const res = await signToday()
    await load() // 拿到新的 signedDays / continuousDays / signedToday
    if (status.value) emit('signed', { ...status.value, alreadySigned: res.alreadySigned })
  } catch (err) {
    error.value = err instanceof Error && err.message ? err.message : '签到失败'
  } finally {
    signing.value = false
  }
}

// ---- 点面板外面就收起 ----
const rootRef = ref<HTMLElement | null>(null)

function onDocClick(e: MouseEvent) {
  if (!open.value) return
  const target = e.target as Node | null
  if (rootRef.value && target && !rootRef.value.contains(target)) open.value = false
}

onMounted(() => {
  document.addEventListener('click', onDocClick)
  // 页面加载就先拉一次：入口按钮上的「今天还没签」小红点靠它
  void load()
})

onUnmounted(() => {
  document.removeEventListener('click', onDocClick)
})
</script>

<template>
  <div ref="rootRef" class="sign">
    <button
      type="button"
      class="sign__entry"
      :class="{ 'sign__entry--open': open }"
      :aria-expanded="open"
      aria-haspopup="dialog"
      @click="toggle"
    >
      签到
      <!-- 今天还没签时点一颗红点，提示「这里有事情做」 -->
      <span v-if="status && !status.signedToday" class="sign__dot" aria-hidden="true" />
    </button>

    <div v-if="open" class="sign__panel" role="dialog" aria-label="本月签到">
      <header class="sign__head">
        <div>
          <strong>{{ year }} 年 {{ month + 1 }} 月</strong>
          <span class="sign__streak">已连续签到 {{ status?.continuousDays ?? 0 }} 天</span>
        </div>
        <span class="sign__count">本月 {{ status?.signedCount ?? 0 }} 天</span>
      </header>

      <div v-if="loading" class="sign__state">加载中…</div>

      <div v-else-if="error && !status" class="sign__state sign__state--error">
        <p>{{ error }}</p>
        <p class="sign__hint">需要后端 <code>GET /api/user/sign</code></p>
        <button type="button" class="sign__retry" @click="load">重试</button>
      </div>

      <template v-else>
        <div class="cal" role="grid">
          <div class="cal__week" role="row">
            <span v-for="w in WEEKDAYS" :key="w" role="columnheader">{{ w }}</span>
          </div>
          <div class="cal__grid">
            <template v-for="(day, i) in cells" :key="i">
              <span v-if="day === null" class="cal__cell cal__cell--pad" aria-hidden="true" />
              <span
                v-else
                class="cal__cell"
                :class="{
                  'cal__cell--signed': signedSet.has(day),
                  'cal__cell--today': day === today,
                  'cal__cell--future': day > today
                }"
              >
                {{ day }}
              </span>
            </template>
          </div>
        </div>

        <button
          type="button"
          class="sign__btn"
          :class="{ 'sign__btn--done': status?.signedToday }"
          :disabled="signing || !!status?.signedToday"
          @click="doSign"
        >
          {{ status?.signedToday ? '已签到' : signing ? '签到中…' : '签到' }}
        </button>

        <p v-if="error" class="sign__err">{{ error }}</p>
      </template>
    </div>
  </div>
</template>

<style scoped>
/* 入口按钮：和「退出登录」同一套胶囊样式，但在账号栏里读起来是一颗独立按钮 */
.sign {
  position: relative;
}

.sign__entry {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 12px;
  border-radius: 999px;
  background: #f2f3f5;
  color: var(--color-text-2);
  font-size: 12px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.sign__entry:hover,
.sign__entry--open {
  background: #fff1e8;
  color: var(--color-primary);
}

.sign__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-danger);
}

/* 弹出面板 */
.sign__panel {
  position: absolute;
  right: 0;
  top: calc(100% + 10px);
  z-index: 60;
  width: 296px;
  padding: 16px;
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: 0 8px 28px rgba(31, 35, 41, 0.16);
}

.sign__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}

.sign__head strong {
  font-size: 15px;
  font-weight: 700;
}

.sign__streak {
  display: block;
  margin-top: 2px;
  color: var(--color-text-3);
  font-size: 12px;
}

.sign__count {
  flex: none;
  color: var(--color-primary);
  font-size: 12px;
  font-weight: 700;
}

/* ---- 日历 ---- */
.cal__week {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  margin-bottom: 6px;
}

.cal__week span {
  color: var(--color-text-3);
  font-size: 11px;
  text-align: center;
}

.cal__grid {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  gap: 4px;
}

.cal__cell {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 32px;
  border-radius: 8px;
  color: var(--color-text-2);
  font-size: 13px;
}

/* 前导空格：占位但不可见 */
.cal__cell--pad {
  visibility: hidden;
}

/* 未来日期：还没到，签不了，压暗 */
.cal__cell--future {
  color: #c9ccd1;
}

/* 已签到：橙色实心 —— 这就是「签到的日期出现底色」 */
.cal__cell--signed {
  background: var(--color-primary);
  color: #fff;
  font-weight: 700;
}

/* 今天：描一圈，提示「你在这儿」。用 inset 阴影而不是 border，避免撑大格子 */
.cal__cell--today {
  box-shadow: inset 0 0 0 2px var(--color-primary);
}

/* 今天且已签到：底是橙的，再加一圈更深的边，别和普通已签混在一起 */
.cal__cell--today.cal__cell--signed {
  box-shadow: inset 0 0 0 2px var(--color-primary-dark);
}

/* ---- 签到按钮：签到后由橙变绿（「签到后变色」）---- */
.sign__btn {
  width: 100%;
  margin-top: 14px;
  padding: 9px 0;
  border-radius: 999px;
  background: var(--color-primary);
  color: #fff;
  font-size: 14px;
  font-weight: 700;
  transition: all 0.15s ease;
}

.sign__btn:not(:disabled):hover {
  background: var(--color-primary-dark);
}

.sign__btn--done {
  background: #e8f7ee;
  color: #12a150;
}

.sign__btn--done:disabled {
  cursor: default;
}

/* ---- 加载 / 错误 ---- */
.sign__state {
  padding: 22px 0;
  color: var(--color-text-2);
  font-size: 13px;
  text-align: center;
}

.sign__state--error {
  color: var(--color-danger);
}

.sign__state p {
  margin: 0;
}

.sign__hint {
  margin-top: 6px !important;
  color: var(--color-text-3);
  font-size: 12px;
}

.sign__hint code {
  padding: 1px 5px;
  border-radius: 4px;
  background: #f2f3f5;
  color: var(--color-text-2);
  font-size: 12px;
}

.sign__retry {
  margin-top: 10px;
  padding: 6px 16px;
  border: 1px solid var(--color-border);
  border-radius: 999px;
  background: #fff;
  color: var(--color-text-2);
  font-size: 12px;
}

.sign__err {
  margin: 8px 0 0;
  color: var(--color-danger);
  font-size: 12px;
  text-align: center;
}
</style>
