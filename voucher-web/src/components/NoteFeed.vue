<script setup lang="ts">
/**
 * 达人探店 · 笔记列表（分页）
 *
 * 一个组件干两种活，靠 `userId` 区分：
 *   不传 userId  -> 全部笔记     GET /api/blog/list
 *   传了 userId  -> 某人的笔记   GET /api/blog/user/{userId}（用户主页的「笔记」Tab）
 * 两种情况下分页、加载更多、三态（加载/错误/空）的代码完全一样，
 * 差别只有「调哪个接口」和几句文案 —— 所以用 prop 复用，不另写一个组件。
 *
 * 负责取数 + 加载/错误/空三态 + 「加载更多」，点卡片只把 id 抛给父组件。
 *
 * 关于分页方式：这里用的是**页码分页**，和你项目里 /api/voucher/list 保持一致。
 * 等你做「关注的人的笔记」那一版时，会换成 ZSet 的**滚动分页**
 * （ZREVRANGEBYSCORE + 上次的 score 当游标），那种场景下页码分页会漏读/重复，
 * 所以到时候建议新开一个接口，不要在这一个上面硬改。
 */
import { computed, onMounted, ref } from 'vue'
import NoteCard from './NoteCard.vue'
import { fetchNoteList, fetchUserNotes } from '@/api/note'
import type { NoteRecord } from '@/types/note'

const props = defineProps<{
  /** 传了就是「某个人的主页」，不传就是全站列表 */
  userId?: number
}>()

const emit = defineEmits<{ open: [number] }>()

const SIZE = 12

const notes = ref<NoteRecord[]>([])
const loading = ref(false)
const loadingMore = ref(false)
const error = ref('')
const current = ref(1)
const total = ref(0)

/** 两种模式下只有接口和文案不同，统一在这里分叉 */
function fetchPage(page: number) {
  return props.userId ? fetchUserNotes(props.userId, page, SIZE) : fetchNoteList(page, SIZE)
}

/** 出错时给的那句「后端该补什么」：两种模式要的接口不一样 */
const endpointHint = computed(() =>
  props.userId ? `GET /api/blog/user/{userId}` : 'GET /api/blog/list'
)

/**
 * 还有没有下一页。
 * 优先用后端给的 total 判断；total 拿不到（后端没返回）时退回「本页取满了就还能再翻」。
 */
const hasMore = computed(() =>
  total.value > 0 ? notes.value.length < total.value : notes.value.length >= SIZE
)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await fetchPage(1)
    notes.value = data.records ?? []
    total.value = data.total ?? 0
    current.value = 1
  } catch (err) {
    error.value = err instanceof Error && err.message ? err.message : '加载失败'
    notes.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

async function loadMore() {
  if (loadingMore.value || !hasMore.value) return
  loadingMore.value = true
  error.value = ''
  try {
    const data = await fetchPage(current.value + 1)
    // 追加：同样的 id 只保留一条，避免后端分页边界导致重复渲染
    const seen = new Set(notes.value.map((note) => note.id))
    notes.value = [...notes.value, ...(data.records ?? []).filter((note) => !seen.has(note.id))]
    total.value = data.total ?? total.value
    current.value += 1
  } catch (err) {
    error.value = err instanceof Error && err.message ? err.message : '加载更多失败'
  } finally {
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
    <div v-if="loading" class="state">正在加载探店笔记…</div>

    <div v-else-if="error && notes.length === 0" class="state state--error">
      <p>{{ error }}</p>
      <p class="state__hint">
        需要后端 <code>{{ endpointHint }}</code>
        <template v-if="!userId">（表：tb_blog，join tb_shop + user）</template>
      </p>
      <button class="btn btn--ghost" @click="load">重新加载</button>
    </div>

    <div v-else-if="notes.length === 0" class="state">
      <p>{{ userId ? 'TA 还没有发过探店笔记' : '还没有人发布探店笔记' }}</p>
      <p v-if="!userId" class="state__hint">去「个人中心 → 发布探店笔记」写下第一条吧</p>
    </div>

    <template v-else>
      <div class="feed__grid">
        <NoteCard v-for="note in notes" :key="note.id" :note="note" @open="open" />
      </div>

      <div class="feed__more">
        <button v-if="hasMore" class="btn btn--ghost" :disabled="loadingMore" @click="loadMore">
          {{ loadingMore ? '加载中…' : '加载更多' }}
        </button>
        <p v-else class="feed__end">已经到底了，共 {{ notes.length }} 条笔记</p>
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
