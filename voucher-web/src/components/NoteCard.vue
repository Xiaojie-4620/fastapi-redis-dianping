<script setup lang="ts">
/**
 * 探店笔记卡片：首图 + 标题 + 正文摘要 + 店铺 / 作者 / 点赞 / 评论数。
 *
 * 点赞数旁边那个心形跟 isLiked 联动：已点赞就填成主色。
 * isLiked 现在列表接口也会下发（后端用 blog:liked:{id} 这个 Set 判断）。
 * 注意列表页的正确性依赖 DiscoverView 的「从详情返回时重新挂载 NoteFeed」——
 * 否则在详情页点完赞退回来，卡片上的心形还是灰的。
 *
 * 整张卡片可点击进详情。这里不自己跳转，只把 id 抛给父组件 ——
 * 以后你要是引入 vue-router，改动只发生在父组件那一处。
 *
 * 用 <article role="button" tabindex="0"> 而不是 <button>：
 * 卡片里要放 <img> / <h3> 这类块级内容，而 <button> 的内容模型只允许短语内容，
 * 塞进去是非法 HTML（浏览器能渲染，但无障碍和校验都会出问题）。
 */
import { computed, ref } from 'vue'
import type { NoteRecord } from '@/types/note'
import { formatRelativeTime, normalizeMultiline } from '@/utils/format'

const props = defineProps<{ note: NoteRecord }>()
const emit = defineEmits<{ open: [number] }>()

/**
 * 图片列表。
 * 契约上 images 是必给数组，但这里再兜一层 ——
 * 后端漏下发 images 时 `note.images.length` 会直接抛错、整页白屏，
 * 而这种「一个人写前后端」的场景最容易漏字段。
 */
const imageList = computed(() => props.note.images ?? [])
const cover = computed(() => imageList.value[0] ?? '')
/** 首图挂了就别再显示碎图，退回占位块 */
const coverBroken = ref(false)

/** 摘要：先把字面的 \n 转成真换行，再把所有空白压成单个空格，最后截断 */
const summary = computed(() =>
  normalizeMultiline(props.note.content).replace(/\s+/g, ' ').trim().slice(0, 72)
)

const avatarLetter = computed(() =>
  (props.note.nickname || props.note.account || 'U').slice(0, 1).toUpperCase()
)

function open() {
  emit('open', props.note.id)
}
</script>

<template>
  <article
    class="note-card"
    role="button"
    tabindex="0"
    @click="open"
    @keydown.enter="open"
    @keydown.space.prevent="open"
  >
    <div class="note-card__cover">
      <img
        v-if="cover && !coverBroken"
        :src="cover"
        :alt="note.title"
        loading="lazy"
        @error="coverBroken = true"
      />
      <span v-else class="note-card__cover-fallback">暂无图片</span>
      <span v-if="imageList.length > 1" class="note-card__count">{{ imageList.length }} 图</span>
    </div>

    <div class="note-card__body">
      <h3 class="note-card__title">{{ note.title }}</h3>
      <p v-if="summary" class="note-card__summary">{{ summary }}</p>

      <footer class="note-card__foot">
        <span class="author">
          <span class="author__avatar">
            <img v-if="note.avatar" :src="note.avatar" :alt="note.nickname" />
            <template v-else>{{ avatarLetter }}</template>
          </span>
          <span class="author__name">{{ note.nickname || note.account }}</span>
        </span>
        <span class="muted">{{ formatRelativeTime(note.createTime) }}</span>
      </footer>

      <div class="note-card__meta">
        <span class="chip">{{ note.shopName }}</span>
        <span class="stats">
          <span class="stat" :class="{ 'stat--liked': note.isLiked }">
            <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
              <path
                d="M12 20.7 4.6 13.3a4.8 4.8 0 0 1 6.8-6.8l.6.6.6-.6a4.8 4.8 0 0 1 6.8 6.8Z"
                :fill="note.isLiked ? 'currentColor' : 'none'"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linejoin="round"
              />
            </svg>
            {{ note.liked }}
          </span>
          <span class="stat">
            <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
              <path
                d="M20 12a7 7 0 0 1-7 7H8l-4 3v-4.2A7 7 0 0 1 8 5h5a7 7 0 0 1 7 7Z"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linejoin="round"
              />
            </svg>
            {{ note.comments }}
          </span>
        </span>
      </div>
    </div>
  </article>
</template>

<style scoped>
.note-card {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
  cursor: pointer;
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}

.note-card:hover,
.note-card:focus-visible {
  transform: translateY(-2px);
  box-shadow: 0 6px 20px rgba(31, 35, 41, 0.1);
}

.note-card:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}

.note-card__cover {
  position: relative;
  aspect-ratio: 16 / 10;
  background: #f2f3f5;
}

.note-card__cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.note-card__cover-fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  color: var(--color-text-3);
  font-size: 13px;
}

.note-card__count {
  position: absolute;
  right: 8px;
  bottom: 8px;
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.55);
  color: #fff;
  font-size: 11px;
}

.note-card__body {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 6px;
  padding: 14px 16px 16px;
}

.note-card__title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  /* 标题最多两行，超出省略，保证卡片高度一致 */
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
}

.note-card__summary {
  margin: 0;
  color: var(--color-text-2);
  font-size: 13px;
  line-height: 1.6;
}

.note-card__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: auto;
  padding-top: 10px;
}

.author {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.author__avatar {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  overflow: hidden;
  border-radius: 50%;
  background: linear-gradient(135deg, #ff8a3d, var(--color-primary));
  color: #fff;
  font-size: 11px;
  font-weight: 700;
}

.author__avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.author__name {
  overflow: hidden;
  color: var(--color-text-2);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.note-card__meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.chip {
  max-width: 55%;
  overflow: hidden;
  padding: 2px 9px;
  border-radius: 999px;
  background: #fff1e8;
  color: var(--color-primary);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stats {
  display: flex;
  flex: none;
  gap: 12px;
  color: var(--color-text-3);
}

.stat {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
}

/* 已点赞：心形填充 + 主色，和详情页 .like--on 一致 */
.stat--liked {
  color: var(--color-primary);
}

.muted {
  color: var(--color-text-3);
  font-size: 12px;
}
</style>
