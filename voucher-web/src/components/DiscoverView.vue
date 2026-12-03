<script setup lang="ts">
/**
 * 达人探店（一级导航页）
 *
 * 内部有三个视图，每个只认一个 id：
 *   列表             —— 入口，里面还有「发现 / 关注」两个 Tab
 *                      发现 = NoteFeed（全站笔记，页码分页）
 *                      关注 = FeedView（我关注的人发的，Redis 收件箱，滚动分页）
 *   详情 NoteDetail      —— 列表点卡片进来；主页里点 TA 的笔记也进来
 *   主页 UserProfileView —— 详情的头像点进来；主页里「共同关注」的人也进得来
 *
 * 为什么用一个**历史栈**，而不是「当前页 + 一个返回目标」：
 * 「详情 → 主页 → 另一篇笔记 → 再点头像」这条链是真实会发生的。
 * 只存一个返回目标的话，回退两次就开始在两页之间来回弹（列表永远回不去）。
 * 栈的长度有限（用户点到哪算哪），不用做上限。
 *
 * ⚠️ 给详情/主页都加了 :key。原因：同一种视图之间切换（user/6 → user/7）时
 * v-if 分支没变，Vue 会**复用组件实例**只更新 prop，onMounted 不会再跑一遍，
 * 页面就会停在旧用户的数据上。带上 key 之后每次换 id 都是新实例 ——
 * 这样各子组件就只需要在 onMounted 里拉一次数据，不必各自写 watch。
 *
 * 为什么不引入 vue-router：项目现在就是在 App.vue 里用一个 activePage 手动切页，
 * 这里沿用同一套思路，不多加依赖。等你需要「URL 能分享、浏览器能前进后退」时再上 router，
 * 那时候要改的也只有这一个文件加上 App.vue。
 */
import { computed, ref } from 'vue'
import FeedView from './FeedView.vue'
import NoteDetail from './NoteDetail.vue'
import NoteFeed from './NoteFeed.vue'
import UserProfileView from './UserProfileView.vue'

type View =
  | { name: 'list' }
  | { name: 'note'; noteId: number }
  | { name: 'user'; userId: number }

/**
 * 「发现 / 关注」两个 Tab。
 *
 * ⚠️ 这个状态必须放在 DiscoverView 里，**不能**放进下面那层 section 或子组件：
 * 进笔记详情再返回时，包着 Tab 的 `<section>` 会被卸载重建（v-if 切分支），
 * tab 就弹回「发现」了 —— 从关注流点进去看一篇再退回来直接串台。
 * DiscoverView 本身在「达人探店」这个一级页里不会卸载，所以它记得住。
 */
const tab = ref<'discover' | 'follow'>('discover')

/** 走过的路径，最后一个就是当前页。初始只有列表页，所以返回永远不会越界。 */
const stack = ref<View[]>([{ name: 'list' }])

const current = computed(() => stack.value[stack.value.length - 1]!)
/**
 * 把 noteId / userId 单独拎成 computed，是为了在模板里做类型收窄。
 * 直接在模板里写 current.noteId 过不了 vue-tsc：current 是个联合类型，
 * 而 { name: 'list' } 上根本没有 noteId 这个属性。
 */
const currentNoteId = computed(() => (current.value.name === 'note' ? current.value.noteId : null))
const currentUserId = computed(() => (current.value.name === 'user' ? current.value.userId : null))

/** 两个视图是不是同一个页面 —— 用来拦住「连点同一个头像」造成的重复入栈 */
function sameView(a: View, b: View): boolean {
  if (a.name !== b.name) return false
  if (a.name === 'note' && b.name === 'note') return a.noteId === b.noteId
  if (a.name === 'user' && b.name === 'user') return a.userId === b.userId
  return true
}

function push(view: View) {
  // 连点同一个头像不重复入栈，否则要按好几次返回才出得去
  if (sameView(current.value, view)) return

  stack.value = [...stack.value, view]
}

function openNote(noteId: number) {
  push({ name: 'note', noteId })
}

function openUser(userId: number) {
  push({ name: 'user', userId })
}

/**
 * 返回上一页。
 * 退回列表时**不用手动让 NoteFeed 重新加载**：v-if 切换会卸载再重新挂载它，
 * onMounted 里本来就会拉一次 —— 顺便就拿到了最新挂在的点赞/评论数。
 */
function back() {
  if (stack.value.length > 1) {
    stack.value = stack.value.slice(0, -1)
  }
}
</script>

<template>
  <!-- 列表页（发现 ↔ 关注）。两个 Tab 共用一个视图栈位置：从任一 Tab 点进笔记，
       返回时都会回到这里，而且 tab 选择还在（状态在 DiscoverView 上，见上面的注释）。 -->
  <section v-if="current.name === 'list'" class="home">
    <nav class="tabs" aria-label="探店内容">
      <button
        type="button"
        class="tabs__item"
        :class="{ 'tabs__item--active': tab === 'discover' }"
        :aria-current="tab === 'discover'"
        @click="tab = 'discover'"
      >
        发现
      </button>
      <button
        type="button"
        class="tabs__item"
        :class="{ 'tabs__item--active': tab === 'follow' }"
        :aria-current="tab === 'follow'"
        @click="tab = 'follow'"
      >
        关注
      </button>
    </nav>

    <NoteFeed v-if="tab === 'discover'" @open="openNote" />
    <!-- 关注流是滚动分页（游标是 Redis 收件箱的 score），和「发现」的页码分页不是一套 -->
    <FeedView v-else @open="openNote" />
  </section>

  <NoteDetail
    v-else-if="currentNoteId !== null"
    :key="`note-${currentNoteId}`"
    :note-id="currentNoteId"
    @back="back"
    @open-user="openUser"
  />

  <UserProfileView
    v-else-if="currentUserId !== null"
    :key="`user-${currentUserId}`"
    :user-id="currentUserId"
    @back="back"
    @open-note="openNote"
    @open-user="openUser"
  />
</template>

<style scoped>
.home {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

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
   看起来像把底线顶开了一截（和个人主页的 Tab 同一套样子） */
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
</style>
