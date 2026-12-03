<script setup lang="ts">
/**
 * 关注流 —— 我关注的人发过的笔记（Redis 收件箱）
 *
 * 接口：GET /api/blog/feed?lastTime=&offset=&size=
 *   data: { records: NoteRecord[], minTime: number|null, offset: number }
 *
 * 和 NoteFeed（发现）最大的差别是**滚动分页**：游标是 Redis ZSet 的 score（推送时间），
 * 不是页码。所以：
 *   1. 这里没有 total 可看 —— 收件箱没有「总数」这个概念，判断到底只能靠
 *      「这一页取满了没有」；
 *   2. 两个游标（lastTime / offset）都要原样拿后端返回的，前端不自己算。
 *
 * 为什么这个场景必须滚动分页：页码分页（LIMIT/OFFSET）在「新内容不断插入」时
 * 会重复和漏读 —— 第 2 页的 OFFSET 会被新插到前面的笔记整体推后，于是上一页的
 * 最后几条又出现一次。而收件箱正是最典型的这种场景：你翻页的时候，随时可能
 * 有人刚发了新笔记。这也是当初 NoteFeed.vue 注释里预告过的那件事。
 *
 * 页面只负责「拉数据 + 渲染」，点卡片只把 id 抛给父组件（DiscoverView 的视图栈）。
 */
import { onMounted, ref } from 'vue'
import NoteCard from './NoteCard.vue'
import { fetchFollowFeed } from '@/api/note'
import type { NoteRecord } from '@/types/note'

const emit = defineEmits<{ open: [number] }>()

/**
 * 每页条数。
 *
 * ⚠️ 想改页大小就改这里，**不要**去改 api/note.ts 里 `fetchFollowFeed` 的默认参数 ——
 * 下面 load() 调用时显式传了 SIZE，默认参数只在「调用方省略该参数」时才生效，
 * 改了它一点用都没有（会得到「明明改成 3 了怎么还是一页全出来」）。
 */
const SIZE = 3

const notes = ref<NoteRecord[]>([])
const loading = ref(false)
const loadingMore = ref(false)
const error = ref('')
/** 到底了：后端 minTime 给 null，或者这一页没取满 */
const finished = ref(false)

/** 游标：上一页最后一条的 score（推送时间，秒）。null = 还没拉过，从最新开始 */
const lastTime = ref<number | null>(null)
/** 游标：上一页里 score 正好等于 lastTime 的条数 —— 同一秒推的笔记会撞在同一个 score 上 */
const offset = ref(0)

async function load() {
  const first = notes.value.length === 0
  if (first) loading.value = true
  else loadingMore.value = true
  error.value = ''

  try {
    const data = await fetchFollowFeed(lastTime.value, offset.value, SIZE)

    // 追加：同样 id 只留一条。游标分页理论上不会重复，但后端游标算错时这里能兜住，
    // 免得整页出现两份一样的卡片（key 重复 Vue 还会报警告）。
    const seen = new Set(notes.value.map((note) => note.id))
    notes.value = [...notes.value, ...data.records.filter((note) => !seen.has(note.id))]

    lastTime.value = data.minTime
    offset.value = data.offset

    // 到底的两种信号：后端说没有下一页了（minTime 为 null），或者这一页没取满。
    // 只判「没取满」是不够的：正好整页取完时，还得再请求一次才知道后面没有了。
    if (data.minTime === null || data.records.length < SIZE) finished.value = true
  } catch (err) {
    error.value = err instanceof Error && err.message ? err.message : '加载失败'
  } finally {
    loading.value = false
    loadingMore.value = false
  }
}

function open(id: number) {
  emit('open', id)
}

defineExpose({ load })
onMounted(load)
</script>

<template>
  <section class="feed">
    <div v-if="loading" class="state">正在加载关注流…</div>

    <div v-else-if="error && notes.length === 0" class="state state--error">
      <p>{{ error }}</p>
      <p class="state__hint">
        需要后端 <code>GET /api/blog/feed</code>（Redis 收件箱 ZSet：<code>blog:inbox:{me}</code>）
      </p>
      <button class="btn btn--ghost" @click="load">重新加载</button>
    </div>

    <div v-else-if="notes.length === 0" class="state">
      <p>你关注的人还没有发过新笔记</p>
      <!-- 这句提示是推模式的固有行为，不是 bug：收件箱里只有「关注之后」推送过来的内容，
           关注一个已经发过很多笔记的人，TA 的历史不会自动出现。
           ⚠️ 模板里别写 markdown 的星号语法，它不会被渲染成粗体，只会原样显示出来。 -->
      <p class="state__hint">
        关注流里只有关注之后发布的笔记，所以刚关注的人不会立刻出现 —— 先去「发现」逛逛吧
      </p>
    </div>

    <template v-else>
      <div class="feed__grid">
        <NoteCard v-for="note in notes" :key="note.id" :note="note" @open="open" />
      </div>

      <div class="feed__more">
        <button v-if="!finished" class="btn btn--ghost" :disabled="loadingMore" @click="load">
          {{ loadingMore ? '加载中…' : '加载更多' }}
        </button>
        <p v-else class="feed__end">已经到底了，共 {{ notes.length }} 条</p>
        <p v-if="error && notes.length > 0" class="feed__err">{{ error }}</p>
      </div>
    </template>
  </section>
</template>

<style scoped>
.feed__grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 14px;
  align-items: stretch;
}

.feed__more {
  margin-top: 20px;
  text-align: center;
}

.feed__end {
  margin: 0;
  color: var(--color-text-3);
  font-size: 12px;
}

.feed__err {
  margin: 10px 0 0;
  color: var(--color-danger);
  font-size: 12px;
}

.state {
  padding: 48px 16px;
  color: var(--color-text-2);
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
  text-align: center;
}

.state p {
  margin: 0;
}

.state--error {
  color: var(--color-danger);
}

.state__hint {
  margin-top: 6px !important;
  color: var(--color-text-3);
  font-size: 12px;
  line-height: 1.7;
}

.state__hint code {
  padding: 1px 5px;
  border-radius: 4px;
  background: #f2f3f5;
  color: var(--color-text-2);
  font-size: 12px;
}

.btn {
  padding: 8px 22px;
  border-radius: 999px;
  font-size: 14px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.btn--ghost {
  margin-top: 12px;
  border: 1px solid var(--color-border);
  background: #fff;
  color: var(--color-text-2);
}

.btn--ghost:not(:disabled):hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
}

.btn:disabled {
  opacity: 0.6;
}
</style>
