<script setup lang="ts">
/**
 * 用户主页（点笔记详情的作者头像进来）
 *
 * 对应接口：
 *   GET /api/user/{userId}            资料（含 isFollowed / isFollowedBy）
 *   GET /api/blog/user/{userId}       TA 发过的笔记 —— 由 NoteFeed 自己拉（传 userId 进去）
 *   PUT /api/follow/{userId}          关注 / 取关（toggle）
 *   GET /api/follow/mutual/{userId}   共同关注 —— ⚠️ 后端还没写（由你来实现）
 *
 * 两个 Tab：
 *   笔记     —— 直接用 NoteFeed，只是多传一个 userId，分页 / 加载更多完全复用
 *   共同关注 —— 「我」和 TA 都关注了的人（后端待补，拉失败就在页内给提示，不让整页崩）
 *
 * 和笔记详情页一致的两条老规矩：
 *   1. 关注状态以后端返回的为准，不自己取反（连点 / 多端并发下本地取反必错）；
 *   2. 看自己的主页时不画关注按钮 —— 关注自己在业务上不存在。
 *
 * ⚠️ 别把「共同关注」（上面那个 Tab，我和 TA 关注了同一个人）和「互相关注」
 * （关注按钮的第三态，我和 TA 互相关注对方）搞混 —— 是两个功能，只是名字像。
 * 关注按钮的三态：未关注（＋ 关注）/ 已关注 / 互相关注，后两者共用一套描边样式。
 *
 * 这个组件不处理「翻页/返回」：它只把 openNote / openUser 抛给 DiscoverView，
 * 由那边的历史栈决定去哪、以及返回时回哪。
 */
import { computed, onMounted, ref } from 'vue'
import NoteFeed from './NoteFeed.vue'
import { fetchMutualFollows, fetchUserProfile, toggleFollow } from '@/api/note'
import { useAuth } from '@/composables/useAuth'
import type { FollowUserItem, UserProfile } from '@/types/note'

const props = defineProps<{ userId: number }>()
const emit = defineEmits<{
  back: []
  /** 点 TA 的某篇笔记（交给 DiscoverView 去开详情） */
  openNote: [number]
  /** 点共同关注里的某个人（可能是 TA 不是当前主页的主人） */
  openUser: [number]
}>()

// 自己的主页不显示关注按钮，所以需要当前登录用户的 id
const { isLoggedIn, userId: myId } = useAuth()

const profile = ref<UserProfile | null>(null)
const loading = ref(false)
const error = ref('')

const following = ref(false)
const followError = ref('')

type TabKey = 'notes' | 'mutual'
const activeTab = ref<TabKey>('notes')

const mutual = ref<FollowUserItem[]>([])
const mutualLoading = ref(false)
const mutualError = ref('')
/** 共同关注只在第一次切过去时拉一次；失败时不置 true，切回来会自动重试 */
const mutualLoaded = ref(false)

const isOwnProfile = computed(() => myId.value !== null && props.userId === myId.value)
/**
 * 互相关注：我关注了 TA，且 TA 也关注了我。
 *
 * 用推导而不是读后端下发的一个 isMutual：onFollow 里本地改的只有 isFollowed，
 * 如果「互相关注」是个独立字段，取关之后它还停在页面加载时的 true，
 * 按钮就会一直写着「互相关注」。推导出来的值跟着 isFollowed 一起变，不会有这个状态残留。
 */
const isMutual = computed(
  () => Boolean(profile.value?.isFollowed && profile.value?.isFollowedBy)
)
const displayName = computed(() => profile.value?.nickname || profile.value?.account || '')
/** 没写签名时给一句兜底文案，别让那块空着（截图里也是这么处理的） */
const signature = computed(
  () => profile.value?.signature?.trim() || '这个人很懒，什么都没有留下'
)

function letterOf(name?: string | null): string {
  return (name || 'U').slice(0, 1).toUpperCase()
}

async function loadProfile() {
  loading.value = true
  error.value = ''
  try {
    profile.value = await fetchUserProfile(props.userId)
  } catch (err) {
    error.value = err instanceof Error && err.message ? err.message : '加载失败'
    profile.value = null
  } finally {
    loading.value = false
  }
}

async function loadMutual() {
  if (mutualLoading.value || mutualLoaded.value) return
  mutualLoading.value = true
  mutualError.value = ''
  try {
    mutual.value = await fetchMutualFollows(props.userId)
    mutualLoaded.value = true
  } catch (err) {
    mutualError.value = err instanceof Error && err.message ? err.message : '加载失败'
    mutual.value = []
  } finally {
    mutualLoading.value = false
  }
}

function switchTab(tab: TabKey) {
  activeTab.value = tab
  if (tab === 'mutual') void loadMutual()
}

async function onFollow() {
  if (!profile.value || following.value) return
  if (!isLoggedIn.value) {
    followError.value = '登录后才能关注'
    return
  }
  following.value = true
  followError.value = ''
  try {
    const res = await toggleFollow(profile.value.id)
    profile.value = { ...profile.value, isFollowed: res.isFollowed }
  } catch (err) {
    followError.value = err instanceof Error && err.message ? err.message : '操作失败，请稍后重试'
  } finally {
    following.value = false
  }
}

onMounted(loadProfile)
</script>

<template>
  <section class="user">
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
      返回
    </button>

    <div v-if="loading" class="state">正在加载主页…</div>

    <div v-else-if="error" class="state state--error">
      <p>{{ error }}</p>
      <p class="state__hint">
        需要后端 <code>GET /api/user/{userId}</code>（表：user，记得带 deleted_at IS NULL）
      </p>
      <button class="btn btn--ghost" @click="loadProfile">重新加载</button>
    </div>

    <template v-else-if="profile">
      <header class="hero">
        <span class="hero__avatar">
          <img v-if="profile.avatar" :src="profile.avatar" :alt="displayName" />
          <template v-else>{{ letterOf(displayName) }}</template>
        </span>

        <div class="hero__main">
          <div class="hero__name-row">
            <strong class="hero__name">{{ displayName }}</strong>
            <span class="hero__id">ID：{{ profile.id }}</span>
          </div>
          <p class="hero__sign">{{ signature }}</p>
        </div>

        <!-- 自己的主页：不画关注按钮，换成一句说明（详情页对「自己的笔记」也是这么处理的） -->
        <span v-if="isOwnProfile" class="hero__own">这是你自己的主页</span>
        <button
          v-else
          type="button"
          class="follow"
          :class="{ 'follow--on': profile.isFollowed }"
          :disabled="following"
          :aria-pressed="Boolean(profile.isFollowed)"
          @click="onFollow"
        >
          <template v-if="profile.isFollowed">
            <!-- 已关注：平时显示状态，悬停提示「取消关注」，避免误点（纯 CSS 切文案）。
                 第三态「互相关注」只换这一行文案，样式和「已关注」完全一致 ——
                 它表达的是「关系更近」，但按钮能做的事（取关）没有任何变化。 -->
            <span class="follow__resting">{{ isMutual ? '互相关注' : '已关注' }}</span>
            <span class="follow__hover">取消关注</span>
          </template>
          <template v-else>＋ 关注</template>
        </button>
      </header>

      <p v-if="followError" class="alert alert--error">{{ followError }}</p>

      <nav class="tabs" aria-label="主页内容">
        <button
          type="button"
          class="tabs__item"
          :class="{ 'tabs__item--active': activeTab === 'notes' }"
          :aria-current="activeTab === 'notes'"
          @click="switchTab('notes')"
        >
          笔记
        </button>
        <button
          type="button"
          class="tabs__item"
          :class="{ 'tabs__item--active': activeTab === 'mutual' }"
          :aria-current="activeTab === 'mutual'"
          @click="switchTab('mutual')"
        >
          共同关注
        </button>
      </nav>

      <!-- 笔记：分页/加载更多/三态都在 NoteFeed 里，这里只多给一个 userId -->
      <NoteFeed
        v-if="activeTab === 'notes'"
        :user-id="profile.id"
        @open="emit('openNote', $event)"
      />

      <section v-else class="mutual">
        <div v-if="mutualLoading" class="state">正在加载共同关注…</div>

        <div v-else-if="mutualError" class="state state--error">
          <p>{{ mutualError }}</p>
          <p class="state__hint">
            需要后端 <code>GET /api/follow/mutual/{userId}</code>（表：tb_follow 自连接，这功能不用 Redis）
          </p>
          <button class="btn btn--ghost" @click="loadMutual">重新加载</button>
        </div>

        <p v-else-if="mutual.length === 0" class="state state--empty">你们还没有共同关注的人</p>

        <ul v-else class="user-list">
          <li v-for="item in mutual" :key="item.userId">
            <button type="button" class="user-list__item" @click="emit('openUser', item.userId)">
              <span class="avatar avatar--sm">
                <img v-if="item.avatar" :src="item.avatar" :alt="item.nickname" />
                <template v-else>{{ letterOf(item.nickname) }}</template>
              </span>
              <span class="user-list__name">{{ item.nickname }}</span>
              <span class="user-list__go">查看主页 ›</span>
            </button>
          </li>
        </ul>
      </section>
    </template>
  </section>
</template>

<style scoped>
.user {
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

/* ---------------- 头部：头像 + 昵称 + 签名 + 关注 ---------------- */
.hero {
  display: flex;
  align-items: flex-start;
  gap: 16px;
  padding: 20px 24px;
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
}

.hero__avatar {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 72px;
  height: 72px;
  overflow: hidden;
  border-radius: 50%;
  background: linear-gradient(135deg, #ff8a3d, var(--color-primary));
  color: #fff;
  font-size: 26px;
  font-weight: 700;
}

.hero__avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.hero__main {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  /* 和 72px 的头像顶对齐：名字的第一行大致落在头像上缘 */
  padding-top: 4px;
}

.hero__name-row {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 10px;
}

.hero__name {
  font-size: 19px;
  font-weight: 800;
  word-break: break-all;
}

.hero__id {
  color: var(--color-text-3);
  font-size: 12px;
}

.hero__sign {
  margin: 0;
  color: var(--color-text-2);
  font-size: 13px;
  line-height: 1.7;
  word-break: break-word;
}

.hero__own {
  flex: none;
  padding: 7px 15px;
  border-radius: 999px;
  background: #f2f3f5;
  color: var(--color-text-3);
  font-size: 12px;
  font-weight: 600;
}

/* 关注按钮：三段状态（未关注实心 / 已关注描边 / 悬停变红提示取消）。
   ⚠️ 这一段和 NoteDetail.vue 里的 .follow 是同一套样式，故意复制的 ——
   两个组件的 <style scoped> 互相看不见，抽公共组件/公共 CSS 反而要动已经验过的详情页。
   哪天第三个地方也要用，再抽成一个 FollowButton 组件。 */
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
   ⚠️ background 必须在这里再写一次：上面 `.follow:not(:disabled):hover`（特异性 0,3,0）
   也声明了 background，而 `.follow--on`（0,1,0）比不过它，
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

/* ---------------- 笔记 / 共同关注 ---------------- */
.tabs {
  display: flex;
  gap: 24px;
  padding: 0 6px;
  border-bottom: 1px solid var(--color-border);
}

.tabs__item {
  position: relative;
  padding: 10px 2px 12px;
  color: var(--color-text-2);
  font-size: 14px;
  font-weight: 600;
  transition: color 0.15s ease;
}

.tabs__item:hover,
.tabs__item--active {
  color: var(--color-primary);
}

/* 选中态那条橙色横线：bottom: -1px 把它压在容器的 border-bottom 上，
   看起来像把底线顶开了一截（截图里也是这个效果） */
.tabs__item--active::after {
  content: '';
  position: absolute;
  right: 0;
  bottom: -1px;
  left: 0;
  height: 2px;
  border-radius: 2px;
  background: var(--color-primary);
}

.mutual {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.user-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.user-list__item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 12px 16px;
  border-radius: var(--radius-md);
  background: var(--color-card);
  box-shadow: var(--shadow-card);
  text-align: left;
  transition: box-shadow 0.15s ease, transform 0.15s ease;
}

.user-list__item:hover {
  transform: translateY(-1px);
  box-shadow: 0 4px 14px rgba(31, 35, 41, 0.09);
}

.user-list__name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--color-text);
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user-list__go {
  flex: none;
  color: var(--color-text-3);
  font-size: 12px;
  transition: color 0.15s ease;
}

.user-list__item:hover .user-list__name,
.user-list__item:hover .user-list__go {
  color: var(--color-primary);
}

/* ---------------- 头像（和详情页同一套尺寸语言） ---------------- */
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

/* ---------------- 提示 / 状态 ---------------- */
.alert {
  margin: 0;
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
  background: transparent;
  color: var(--color-text-3);
  box-shadow: none;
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

@media (max-width: 720px) {
  .hero {
    padding: 18px;
  }

  .hero__avatar {
    width: 56px;
    height: 56px;
    font-size: 20px;
  }
}
</style>
