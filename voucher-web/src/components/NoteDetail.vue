<script setup lang="ts">
/**
 * 探店笔记详情：正文 + 图片 + 点赞 + 评论区（两级）
 *
 * 对应接口：
 *   GET /api/blog/{id}              详情（带 isLiked / isFollowed）
 *   PUT /api/blog/like/{id}         点赞 / 取消（toggle）
 *   PUT /api/follow/{userId}        关注 / 取关作者（toggle）
 *   GET /api/blog/likes/{id}        点赞的人（最多 10 个，最早点赞的在前）
 *   GET /api/blog/{id}/comments     评论列表
 *   POST /api/blog/{id}/comment     发评论 / 回复
 *
 * 三个刻意的处理：
 * 1. **点赞不自己算 +1/-1**，直接用后端返回的 { isLiked, liked }。并发下前端猜数字必错。
 * 2. **发完评论重新拉列表**，不往前端自己拼 DOM 树。评论是树形结构，
 *    前端插节点很容易插错层级；多一个请求换来结构永远和后端一致，划算。
 * 3. **回复的 parentId 取「所属一级评论」**：如果回复的是一条回复，
 *    它的 parentId 指向的才是那一级评论，直接用它的 parentId；
 *    如果回复的本身就是一级评论（parentId = 0），那 parentId 就是它自己的 id。
 *
 * 关注按钮（这一版只在详情页有）：
 *   状态来自详情接口下发的 isFollowed，点击后同样以后端返回的状态为准（不自己取反）；
 *   自己的笔记不显示这个按钮（不能关注自己）。
 *
 * 作者那一块（头像 + 昵称 + 时间）整块是个按钮 —— 点了进 TA 的主页（emit openUser）。
 * 只把 id 抛给父组件，不自己切页：以后引入 vue-router 时改动只在父组件那一处。
 */
import { computed, onMounted, ref, watch } from 'vue'
import {
  fetchNoteComments,
  fetchNoteDetail,
  fetchNoteLikers,
  publishComment,
  toggleFollow,
  toggleNoteLike
} from '@/api/note'
import { useAuth } from '@/composables/useAuth'
import type { CommentItem, LikeUserItem, NoteRecord } from '@/types/note'
import { formatDateTime, formatRelativeTime, normalizeMultiline } from '@/utils/format'

const props = defineProps<{ noteId: number }>()
const emit = defineEmits<{ back: []; openUser: [number] }>()

// userId 用来判断「这条笔记是不是我自己发的」—— 是的话不显示关注按钮
const { isLoggedIn, userId } = useAuth()

// ---- 笔记 ----
const note = ref<NoteRecord | null>(null)
const loading = ref(false)
const error = ref('')
const liking = ref(false)
const likeError = ref('')
const following = ref(false)
const followError = ref('')
/** 自己的笔记：后端不会给「关注自己」的画面，前端也别把这个按钮画出来 */
const isOwnNote = computed(
  () => note.value !== null && userId.value !== null && note.value.userId === userId.value
)

// ---- 点赞的人（底部头像行）----
/** 最多 10 个，最早点赞的在前；和 note.liked（总数）不是一回事 */
const likers = ref<LikeUserItem[]>([])

// ---- 评论 ----
const comments = ref<CommentItem[]>([])
const commentsLoading = ref(false)
const commentsError = ref('')

const draft = ref('')
const posting = ref(false)
const postError = ref('')
/** 正在回复哪条评论；null 表示没有打开任何回复框 */
const replyTarget = ref<CommentItem | null>(null)
const replyDraft = ref('')

const contentText = computed(() => normalizeMultiline(note.value?.content))
const noteImages = computed(() => (note.value?.images ?? []).filter(Boolean))
/** 加载不出来的图直接不渲染，避免一屏碎图 */
const broken = ref<Record<string, boolean>>({})
const shownImages = computed(() => noteImages.value.filter((url) => !broken.value[url]))

function letterOf(name?: string | null): string {
  return (name || 'U').slice(0, 1).toUpperCase()
}

async function loadNote() {
  loading.value = true
  error.value = ''
  try {
    note.value = await fetchNoteDetail(props.noteId)
    broken.value = {}
  } catch (err) {
    error.value = err instanceof Error && err.message ? err.message : '加载失败'
    note.value = null
  } finally {
    loading.value = false
  }
}

async function loadComments() {
  commentsLoading.value = true
  commentsError.value = ''
  try {
    comments.value = await fetchNoteComments(props.noteId)
  } catch (err) {
    commentsError.value = err instanceof Error && err.message ? err.message : '评论加载失败'
    comments.value = []
  } finally {
    commentsLoading.value = false
  }
}

/**
 * 点赞的人（最多 10 个）。
 *
 * 拉失败就清空、静默不显示这一行 —— 它只是锦上添花，不该把整篇笔记变成错误页，
 * 所以这里故意不给它一个 error 状态（和评论、正文的待遇不一样）。
 */
async function loadLikers() {
  try {
    likers.value = await fetchNoteLikers(props.noteId)
  } catch {
    likers.value = []
  }
}

/**
 * 头像行右边那句文案。
 *
 * 为什么不能写死「N 人觉得很赞」用 likers.length：后端只回最早点赞的 10 个，
 * 而 note.liked 里还含着种子数据的赞（那些人在 Redis 里根本不存在）。
 * 所以只展示了一部分时要说「等 N 人」，N 取总数。
 */
const likersNote = computed(() => {
  const total = note.value?.liked ?? 0
  const shown = likers.value.length
  return total > shown ? `等 ${total} 人觉得很赞` : '觉得很赞'
})

async function onLike() {
  if (!note.value || liking.value) return
  if (!isLoggedIn.value) {
    likeError.value = '登录后才能点赞'
    return
  }
  liking.value = true
  likeError.value = ''
  try {
    const res = await toggleNoteLike(note.value.id)
    note.value = { ...note.value, isLiked: res.isLiked, liked: res.liked }
    // 头像行跟着刷一下：自己取关时可能从列表里掉出去。
    // 不 await —— 它只是装饰，不值得让点赞按钮多转一个来回。
    void loadLikers()
  } catch (err) {
    likeError.value = err instanceof Error && err.message ? err.message : '操作失败，请稍后重试'
  } finally {
    liking.value = false
  }
}

async function onFollow() {
  if (!note.value || following.value) return
  if (!isLoggedIn.value) {
    followError.value = '登录后才能关注'
    return
  }
  following.value = true
  followError.value = ''
  try {
    const res = await toggleFollow(note.value.userId)
    // 和点赞同理：状态用后端返回的，不自己取反。
    // 连点两下 / 换设备同时点，前端本地取反必然和后端不一致。
    note.value = { ...note.value, isFollowed: res.isFollowed }
  } catch (err) {
    followError.value = err instanceof Error && err.message ? err.message : '操作失败，请稍后重试'
  } finally {
    following.value = false
  }
}

/** 打开某条评论的回复框；再点一次同一条则收起 */
function toggleReply(comment: CommentItem) {
  if (replyTarget.value?.id === comment.id) {
    replyTarget.value = null
    replyDraft.value = ''
    return
  }
  replyTarget.value = comment
  replyDraft.value = ''
  postError.value = ''
}

async function submitComment() {
  if (!note.value) return
  const text = draft.value.trim()
  if (!text) {
    postError.value = '评论内容不能为空'
    return
  }
  await post(text, { parentId: 0, answerId: 0 }, () => {
    draft.value = ''
  })
}

async function submitReply(target: CommentItem) {
  if (!note.value) return
  const text = replyDraft.value.trim()
  if (!text) {
    postError.value = '回复内容不能为空'
    return
  }
  await post(
    text,
    {
      // 回复一条「回复」时，parentId 要指向它所属的一级评论
      parentId: target.parentId || target.id,
      answerId: target.id
    },
    () => {
      replyTarget.value = null
      replyDraft.value = ''
    }
  )
}

async function post(
  text: string,
  ids: { parentId: number; answerId: number },
  onSuccess: () => void
) {
  if (!note.value) return
  posting.value = true
  postError.value = ''
  try {
    await publishComment(note.value.id, { content: text, ...ids })
    onSuccess()
    // 重新拉评论 + 笔记：评论数是 tb_blog.comments，由后端维护，前端不猜
    await Promise.all([loadComments(), loadNote()])
  } catch (err) {
    postError.value = err instanceof Error && err.message ? err.message : '评论失败，请稍后重试'
  } finally {
    posting.value = false
  }
}

onMounted(() => {
  void loadNote()
  void loadLikers()
  void loadComments()
})

// 详情页里再点别的笔记（父组件换 noteId）时重新加载
watch(
  () => props.noteId,
  () => {
    replyTarget.value = null
    draft.value = ''
    postError.value = ''
    // 先清空，免得在新的头像行回来之前，短暂显示上一条笔记的点赞人
    likers.value = []
    void loadNote()
    void loadLikers()
    void loadComments()
  }
)
</script>

<template>
  <section class="detail">
    <button type="button" class="back" @click="emit('back')">
      <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
        <path
          d="M15 5l-7 7 7 7"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
      </svg>
      返回列表
    </button>

    <div v-if="loading" class="state">正在加载笔记…</div>

    <div v-else-if="error" class="state state--error">
      <p>{{ error }}</p>
      <p class="state__hint">
        需要后端 <code>GET /api/blog/{id}</code>（表：tb_blog，join tb_shop + user）
      </p>
      <button class="btn btn--ghost" @click="loadNote">重新加载</button>
    </div>

    <template v-else-if="note">
      <article class="note">
        <header class="note__head">
          <!-- 作者整块（头像 + 昵称 + 时间）是进入 TA 主页的入口。
               用 <button> 而不是给 <span> 挂 @click：键盘能 Tab 聚焦、回车触发，
               读屏也会念成按钮；这个项目里其它可点区域也都是这个做法。 -->
          <button
            type="button"
            class="note__by"
            :title="`查看 ${note.nickname || note.account} 的主页`"
            @click="emit('openUser', note.userId)"
          >
            <span class="avatar">
              <img v-if="note.avatar" :src="note.avatar" :alt="note.nickname" />
              <template v-else>{{ letterOf(note.nickname || note.account) }}</template>
            </span>
            <span class="note__author">
              <strong>{{ note.nickname || note.account }}</strong>
              <span class="muted">{{ formatDateTime(note.createTime) }}</span>
            </span>
          </button>
          <button
            v-if="!isOwnNote"
            type="button"
            class="follow"
            :class="{ 'follow--on': note.isFollowed }"
            :disabled="following"
            :aria-pressed="Boolean(note.isFollowed)"
            @click="onFollow"
          >
            <template v-if="note.isFollowed">
              <!-- 已关注：平时显示「已关注」，悬停时提示「取消关注」，避免误点 -->
              <span class="follow__resting">已关注</span>
              <span class="follow__hover">取消关注</span>
            </template>
            <template v-else>＋ 关注</template>
          </button>
          <button
            type="button"
            class="like"
            :class="{ 'like--on': note.isLiked }"
            :disabled="liking"
            :aria-pressed="Boolean(note.isLiked)"
            @click="onLike"
          >
            <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
              <path
                d="M12 20.7 4.6 13.3a4.8 4.8 0 0 1 6.8-6.8l.6.6.6-.6a4.8 4.8 0 0 1 6.8 6.8Z"
                :fill="note.isLiked ? 'currentColor' : 'none'"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linejoin="round"
              />
            </svg>
            {{ note.liked }}
          </button>
        </header>

        <h1 class="note__title">{{ note.title }}</h1>
        <p class="note__content">{{ contentText }}</p>

        <ul v-if="shownImages.length" class="gallery">
          <li v-for="url in shownImages" :key="url" class="gallery__item">
            <img :src="url" alt="探店配图" loading="lazy" @error="broken[url] = true" />
          </li>
        </ul>

        <footer class="note__foot">
          <span class="chip">{{ note.shopName }}</span>
          <span class="muted">{{ note.comments }} 条评论</span>
        </footer>

        <!-- 谁觉得很赞：最多 10 个小头像，最早点赞的在前。
             拿不到就整行不显示（loadLikers 会静默失败），不让它把笔记变成错误页。 -->
        <div v-if="likers.length" class="likers">
          <svg class="likers__icon" viewBox="0 0 24 24" width="13" height="13" aria-hidden="true">
            <path
              d="M12 20.7 4.6 13.3a4.8 4.8 0 0 1 6.8-6.8l.6.6.6-.6a4.8 4.8 0 0 1 6.8 6.8Z"
              fill="currentColor"
            />
          </svg>
          <ul class="likers__list">
            <li v-for="user in likers" :key="user.userId" class="likers__item">
              <img v-if="user.avatar" :src="user.avatar" :alt="user.nickname" />
              <template v-else>{{ letterOf(user.nickname) }}</template>
            </li>
          </ul>
          <span class="likers__text">{{ likersNote }}</span>
        </div>

        <p v-if="likeError" class="alert alert--error">{{ likeError }}</p>
        <p v-if="followError" class="alert alert--error">{{ followError }}</p>
      </article>

      <section class="comments">
        <h2 class="comments__title">评论</h2>

        <!-- 发一级评论 -->
        <div class="composer">
          <textarea
            v-model="draft"
            rows="3"
            maxlength="255"
            placeholder="说点什么…"
            :disabled="posting"
          ></textarea>
          <div class="composer__foot">
            <span class="muted">{{ draft.length }}/255</span>
            <button
              type="button"
              class="btn btn--primary"
              :disabled="posting || !draft.trim()"
              @click="submitComment"
            >
              {{ posting ? '提交中…' : '发表评论' }}
            </button>
          </div>
        </div>

        <p v-if="postError" class="alert alert--error">{{ postError }}</p>

        <div v-if="commentsLoading" class="state">正在加载评论…</div>

        <div v-else-if="commentsError" class="state state--error">
          <p>{{ commentsError }}</p>
          <button class="btn btn--ghost" @click="loadComments">重新加载</button>
        </div>

        <p v-else-if="comments.length === 0" class="state state--empty">
          还没有评论，来做第一个
        </p>

        <ul v-else class="comment-list">
          <li v-for="comment in comments" :key="comment.id" class="comment">
            <span class="avatar avatar--sm">
              <img v-if="comment.avatar" :src="comment.avatar" :alt="comment.nickname" />
              <template v-else>{{ letterOf(comment.nickname) }}</template>
            </span>

            <div class="comment__main">
              <div class="comment__head">
                <strong class="comment__name">{{ comment.nickname }}</strong>
                <span class="muted">{{ formatRelativeTime(comment.createTime) }}</span>
              </div>
              <p class="comment__text">{{ comment.content }}</p>
              <button type="button" class="comment__reply" @click="toggleReply(comment)">
                {{ replyTarget?.id === comment.id ? '收起' : '回复' }}
              </button>

              <!-- 回复一级评论 -->
              <div v-if="replyTarget?.id === comment.id" class="composer composer--inline">
                <textarea
                  v-model="replyDraft"
                  rows="2"
                  maxlength="255"
                  :placeholder="`回复 ${comment.nickname}…`"
                  :disabled="posting"
                ></textarea>
                <div class="composer__foot">
                  <span class="muted">{{ replyDraft.length }}/255</span>
                  <button
                    type="button"
                    class="btn btn--primary btn--sm"
                    :disabled="posting || !replyDraft.trim()"
                    @click="submitReply(comment)"
                  >
                    {{ posting ? '提交中…' : '回复' }}
                  </button>
                </div>
              </div>

              <!-- 二级：这条一级评论下的回复 -->
              <ul v-if="comment.replies?.length" class="comment__replies">
                <li v-for="reply in comment.replies" :key="reply.id" class="comment comment--reply">
                  <span class="avatar avatar--sm">
                    <img v-if="reply.avatar" :src="reply.avatar" :alt="reply.nickname" />
                    <template v-else>{{ letterOf(reply.nickname) }}</template>
                  </span>

                  <div class="comment__main">
                    <div class="comment__head">
                      <strong class="comment__name">{{ reply.nickname }}</strong>
                      <span v-if="reply.answerNickname" class="comment__to">
                        回复 {{ reply.answerNickname }}
                      </span>
                      <span class="muted">{{ formatRelativeTime(reply.createTime) }}</span>
                    </div>
                    <p class="comment__text">{{ reply.content }}</p>
                    <button type="button" class="comment__reply" @click="toggleReply(reply)">
                      {{ replyTarget?.id === reply.id ? '收起' : '回复' }}
                    </button>

                    <!-- 回复一条回复 -->
                    <div v-if="replyTarget?.id === reply.id" class="composer composer--inline">
                      <textarea
                        v-model="replyDraft"
                        rows="2"
                        maxlength="255"
                        :placeholder="`回复 ${reply.nickname}…`"
                        :disabled="posting"
                      ></textarea>
                      <div class="composer__foot">
                        <span class="muted">{{ replyDraft.length }}/255</span>
                        <button
                          type="button"
                          class="btn btn--primary btn--sm"
                          :disabled="posting || !replyDraft.trim()"
                          @click="submitReply(reply)"
                        >
                          {{ posting ? '提交中…' : '回复' }}
                        </button>
                      </div>
                    </div>
                  </div>
                </li>
              </ul>
            </div>
          </li>
        </ul>
      </section>
    </template>
  </section>
</template>

<style scoped>
.detail {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.back {
  display: inline-flex;
  align-self: flex-start;
  align-items: center;
  gap: 4px;
  padding: 6px 14px;
  border-radius: 999px;
  background: var(--color-card);
  color: var(--color-text-2);
  font-size: 13px;
  font-weight: 600;
  box-shadow: var(--shadow-card);
  transition: all 0.15s ease;
}

.back:hover {
  color: var(--color-primary);
}

.note {
  padding: 22px 24px 20px;
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
}

.note__head {
  display: flex;
  align-items: center;
  gap: 10px;
}

/* 作者块（头像 + 昵称 + 时间）：整块是「进入 TA 的主页」的入口。
   撑开宽度的 flex:1 放在按钮上；按钮里是块级内容，所以要 display:flex。 */
.note__by {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  min-width: 0;
  padding: 0;
  text-align: left;
}

/* 悬停只给一点点反馈：变主色 + 头像描一圈。
   不做位移/缩放，免得鼠标扫过时整行跟着抖。 */
.note__by:hover .note__author strong {
  color: var(--color-primary);
}

.note__by:hover .avatar {
  box-shadow: 0 0 0 2px rgba(255, 106, 0, 0.28);
}

.avatar {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  overflow: hidden;
  border-radius: 50%;
  background: linear-gradient(135deg, #ff8a3d, var(--color-primary));
  color: #fff;
  font-size: 14px;
  font-weight: 700;
}

.avatar--sm {
  width: 30px;
  height: 30px;
  font-size: 12px;
}

.avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.note__author {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.note__author strong {
  font-size: 14px;
}

.like {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 5px;
  padding: 7px 15px;
  border: 1px solid var(--color-border);
  border-radius: 999px;
  background: #fff;
  color: var(--color-text-2);
  font-size: 13px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.like:not(:disabled):hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
}

.like--on {
  border-color: var(--color-primary);
  background: #fff1e8;
  color: var(--color-primary);
}

.like:disabled {
  opacity: 0.6;
}

/* 关注按钮：未关注是实心（主操作），已关注降级成描边，不抢注意力 */
.follow {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 5px;
  padding: 7px 15px;
  border: 1px solid var(--color-primary);
  border-radius: 999px;
  background: var(--color-primary);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.follow:not(:disabled):hover {
  border-color: var(--color-primary-dark);
  background: var(--color-primary-dark);
}

.follow--on {
  border-color: var(--color-border);
  background: #fff;
  color: var(--color-text-2);
}

/* 悬停时变红，配合下面把文案换成「取消关注」，提示这一点的后果。
   ⚠️ background 必须在这里再写一次：上面 `.follow:not(:disabled):hover`
   （特异性 0,3,0）也声明了 background，而下面 `.follow--on`（0,1,0）比不过它，
   不覆盖的话悬停时底色会被刷回主色，红字就糊在橙底上了。 */
.follow--on:not(:disabled):hover {
  border-color: var(--color-danger);
  background: #fff;
  color: var(--color-danger);
}

/* 「已关注 / 取消关注」两段文案的切换纯靠 CSS，不用为悬停再存一个 ref */
.follow__hover {
  display: none;
}

.follow--on:not(:disabled):hover .follow__resting {
  display: none;
}

.follow--on:not(:disabled):hover .follow__hover {
  display: inline;
}

.follow:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.note__title {
  margin: 16px 0 0;
  font-size: 20px;
  font-weight: 800;
  line-height: 1.4;
}

.note__content {
  margin: 10px 0 0;
  color: var(--color-text);
  font-size: 14px;
  line-height: 1.8;
  /* 后端存的是真换行，这里保留；normalizeMultiline 已经把字面的 \n 转过来了 */
  white-space: pre-line;
  word-break: break-word;
}

.gallery {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 8px;
  margin-top: 14px;
}

.gallery__item {
  overflow: hidden;
  border-radius: var(--radius-md);
  background: #f2f3f5;
}

.gallery__item img {
  display: block;
  width: 100%;
  aspect-ratio: 1;
  object-fit: cover;
}

.note__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--color-border);
}

.chip {
  padding: 3px 11px;
  border-radius: 999px;
  background: #fff1e8;
  color: var(--color-primary);
  font-size: 12px;
  font-weight: 600;
}

/* ---------------- 谁觉得很赞 ---------------- */
.likers {
  display: flex;
  align-items: center;
  /* 最多 10 个头像 + 文案，窄屏放不下就换行，不要横向溢出 */
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
  padding: 9px 12px;
  border-radius: var(--radius-md);
  background: #fbfbfc;
  color: var(--color-text-2);
  font-size: 12px;
}

.likers__icon {
  flex: none;
  color: var(--color-primary);
}

.likers__list {
  display: flex;
  flex: none;
  gap: 4px;
}

.likers__item {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  overflow: hidden;
  border-radius: 50%;
  background: linear-gradient(135deg, #ff8a3d, var(--color-primary));
  color: #fff;
  font-size: 11px;
  font-weight: 700;
}

.likers__item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.likers__text {
  min-width: 0;
}

/* ---------------- 评论区 ---------------- */
.comments {
  padding: 20px 24px 24px;
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
}

.comments__title {
  margin: 0 0 14px;
  font-size: 16px;
  font-weight: 700;
}

.composer {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.composer--inline {
  margin-top: 8px;
}

.composer textarea {
  display: block;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: #fbfbfc;
  color: var(--color-text);
  font-family: inherit;
  font-size: 14px;
  line-height: 1.6;
  outline: none;
  resize: vertical;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.composer textarea:focus {
  border-color: var(--color-primary);
  background: #fff;
}

.composer__foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
}

.comment-list {
  margin-top: 20px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.comment {
  display: flex;
  gap: 10px;
}

.comment__main {
  flex: 1;
  min-width: 0;
}

.comment__head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
}

.comment__name {
  font-size: 13px;
  font-weight: 600;
}

.comment__to {
  color: var(--color-text-3);
  font-size: 12px;
}

.comment__text {
  margin: 4px 0 0;
  color: var(--color-text);
  font-size: 14px;
  line-height: 1.7;
  word-break: break-word;
}

.comment__reply {
  margin-top: 4px;
  padding: 2px 10px;
  border-radius: 999px;
  background: #f2f3f5;
  color: var(--color-text-2);
  font-size: 12px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.comment__reply:hover {
  background: #fff1e8;
  color: var(--color-primary);
}

.comment__replies {
  margin-top: 12px;
  padding-left: 12px;
  border-left: 2px solid var(--color-border);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

/* ---------------- 提示 / 状态 ---------------- */
.alert {
  margin: 12px 0 0;
  padding: 9px 12px;
  border-radius: var(--radius-md);
  font-size: 13px;
  line-height: 1.6;
}

.alert--error {
  background: #fff1f0;
  color: var(--color-danger);
}

.state {
  padding: 40px 16px;
  color: var(--color-text-2);
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
  text-align: center;
}

.state p {
  margin: 0;
}

.state--empty {
  padding: 28px 16px;
  box-shadow: none;
  background: transparent;
  color: var(--color-text-3);
  font-size: 13px;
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
  height: 42px;
  padding: 0 22px;
  border-radius: 999px;
  font-size: 14px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.btn--sm {
  height: 34px;
  padding: 0 18px;
  font-size: 13px;
}

.btn--primary {
  background: var(--color-primary);
  color: #fff;
}

.btn--primary:not(:disabled):hover {
  background: var(--color-primary-dark);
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
  cursor: not-allowed;
  opacity: 0.5;
}

.muted {
  color: var(--color-text-3);
  font-size: 12px;
}

@media (max-width: 720px) {
  .note,
  .comments {
    padding: 18px;
  }

  .gallery {
    grid-template-columns: repeat(auto-fill, minmax(110px, 1fr));
  }

  /* 窄屏上 10 个头像太占宽，缩一圈 */
  .likers__item {
    width: 22px;
    height: 22px;
  }
}
</style>
