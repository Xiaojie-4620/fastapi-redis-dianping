<script setup lang="ts">
/**
 * 应用根组件
 *
 * - 未登录：整页显示登录界面 LoginView
 * - 已登录：显示优惠券秒杀首页，顶部展示当前用户及其 id
 *   （下单时后端从 JWT 里解出这个 id，不再是写死的 1）
 * - 普通券「立即购买」：POST /api/voucher/order/{id}
 * - 秒杀券「立即抢购」：POST /api/voucher/seckill/{id}
 * - 两者成功后都展示全局 ID 生成器产出的 orderId，并刷新那张券的状态
 *
 * 顶部导航在四个页面间切换（项目没引入 vue-router，用 activePage 手动切）：
 *   优惠券秒杀 / 达人探店（笔记列表 ↔ 详情）/ 附近商铺（定位 + 按距离找店）/ 我的订单
 * 个人中心不在这个导航里 —— 点右上角的头像进（见 openProfile）。
 */
import { onMounted, onUnmounted, ref } from 'vue'
import DiscoverView from './components/DiscoverView.vue'
import LoginView from './components/LoginView.vue'
import NearbyShopsView from './components/NearbyShopsView.vue'
import OrderList from './components/OrderList.vue'
import ProfileView from './components/ProfileView.vue'
import SignCalendar from './components/SignCalendar.vue'
import VoucherList from './components/VoucherList.vue'
import { buyVoucher, fetchVoucherDetail, seckillVoucher } from '@/api/voucher'
import type { AuthUser, LoginData, SignStatus } from '@/api/auth'
import { useAuth } from '@/composables/useAuth'
import { AUTH_EXPIRED_EVENT } from '@/utils/token'
import { VoucherType } from '@/types/voucher'
import type { VoucherRecord } from '@/types/voucher'

const { user, userId, displayName, isLoggedIn, logout, refreshUser, applyUser } = useAuth()

/**
 * 当前页面。
 *
 * ⚠️ 'profile'（个人中心）**不在顶部导航里** —— 它只能点右上角的头像进去。
 * 所以导航栏那四个按钮永远不会有「个人中心是当前项」的状态（点击头像时
 * activePage 会变成 'profile'，此时四个按钮都不高亮，这是对的）。
 */
type Page = 'voucher' | 'discover' | 'nearby' | 'orders' | 'profile'
const activePage = ref<Page>('voucher')

/**
 * 点头像之前在哪一页 —— 个人中心的「返回」要退回来这里，而不是固定回首页。
 * 从「达人探店」点头像进去，返回就该回达人探店。
 */
const pageBeforeProfile = ref<Page>('voucher')

function openProfile() {
  // 已经在个人中心时不要覆盖来源页，否则在个人中心里再点一次头像，
  // 来源页会被写成 'profile'，返回就变成原地打转、出不去。
  if (activePage.value !== 'profile') pageBeforeProfile.value = activePage.value
  activePage.value = 'profile'
}

function closeProfile() {
  activePage.value = pageBeforeProfile.value
}

const activeTab = ref<VoucherType>(VoucherType.NORMAL)
/** 正在抢购中的券 id，loading 状态由页面持有，切 Tab 也不会丢 */
const loadingId = ref(0)
const seckillListRef = ref<InstanceType<typeof VoucherList> | null>(null)

const toast = ref<{ message: string; type: 'success' | 'error' | 'info' } | null>(null)
let toastTimer: number | undefined

function showToast(message: string, type: 'success' | 'error' | 'info' = 'info') {
  toast.value = { message, type }
  if (toastTimer) window.clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => (toast.value = null), 3000)
}

function switchTab(tab: VoucherType) {
  activeTab.value = tab
}

// ---- 登录态相关 ----
function onLoginSuccess(data: LoginData) {
  showToast(`登录成功，当前用户 ID：${data.user.id}`, 'success')
}

function onLogout() {
  logout()
  showToast('已退出登录', 'info')
}

/** token 过期时 request.ts 会广播该事件，这里只需要提示 */
function onAuthExpired() {
  showToast('登录已过期，请重新登录', 'error')
}

/**
 * 签到结果 —— SignCalendar 签到后把最新状态抛上来。
 * 组件内部已经重新拉过一遍状态（日历上色、按钮变色都靠它），这里只负责弹提示。
 * alreadySigned 为真表示这次点之前今天就已经签过了（比如在别的标签页签的），
 * 那就别报「签到成功」，换一句更准确的。
 */
function onSigned(payload: SignStatus & { alreadySigned: boolean }) {
  if (payload.alreadySigned) {
    showToast('今天已经签到过啦', 'info')
    return
  }
  showToast(`签到成功，已连续签到 ${payload.continuousDays} 天`, 'success')
}

// ---- 个人中心 / 探店笔记 ----
/** 资料保存成功：先更新全局登录态（顶栏的头像/昵称会立刻跟着变），再提示 */
function onProfileSaved(updated: AuthUser) {
  applyUser(updated)
  showToast('个人资料已更新', 'success')
}

/**
 * 探店笔记发布成功。
 *
 * 发布请求本身已经由 NotePublishForm 直接调 api/note.ts 完成了，这里只负责提示。
 * 不用手动去刷新列表：切到「达人探店」时 DiscoverView 会重新挂载，列表自然会重新拉。
 */
function onNotePublished(id: number) {
  console.info('[探店笔记] 发布成功，新笔记 id =', id)
  showToast('笔记发布成功', 'success')
}

onMounted(() => {
  window.addEventListener(AUTH_EXPIRED_EVENT, onAuthExpired)
  // 带着本地 token 校验一次，顺便刷新用户信息
  if (isLoggedIn.value) void refreshUser()
})

onUnmounted(() => {
  window.removeEventListener(AUTH_EXPIRED_EVENT, onAuthExpired)
  if (toastTimer) window.clearTimeout(toastTimer)
})

/** 头像兜底：用昵称/账号首字符 */
function avatarText(): string {
  return (displayName.value || 'U').slice(0, 1).toUpperCase()
}

/** 下单成功后把最新的 stock / seckillStatus 回填到列表里，让进度条和按钮状态跟着变 */
async function refreshVoucher(id: number) {
  try {
    const latest = await fetchVoucherDetail(id)
    seckillListRef.value?.patch(latest)
  } catch {
    // 详情接口没实现也不影响主流程，兜底整页刷新
    seckillListRef.value?.load()
  }
}

async function onSeckill(voucher: VoucherRecord) {
  loadingId.value = voucher.id
  try {
    const data = await seckillVoucher(voucher.id)
    showToast(`抢购成功！订单号（全局 ID）：${data.orderId}`, 'success')
    await refreshVoucher(voucher.id)
  } catch (err) {
    const message = err instanceof Error ? err.message : '抢购失败'
    showToast(message, 'error')
    // 库存不足 / 活动结束等情况：刷新列表拿最新状态
    await refreshVoucher(voucher.id)
  } finally {
    loadingId.value = 0
  }
}

/** 普通券下单：不抢库存，后端新增 POST /api/voucher/order/{id} */
async function onBuy(voucher: VoucherRecord) {
  loadingId.value = voucher.id
  try {
    const data = await buyVoucher(voucher.id)
    showToast(`购买成功！订单号（全局 ID）：${data.orderId}`, 'success')
    await refreshVoucher(voucher.id)
  } catch (err) {
    const message = err instanceof Error ? err.message : '购买失败'
    showToast(message, 'error')
    await refreshVoucher(voucher.id)
  } finally {
    loadingId.value = 0
  }
}
</script>

<template>
  <!-- 未登录：整页登录界面 -->
  <LoginView v-if="!isLoggedIn" @success="onLoginSuccess" />

  <!-- 已登录：优惠券秒杀首页 -->
  <div v-else class="page">
    <header class="page__header">
      <div class="brand">
        <h1>黑马点评 · 优惠券秒杀</h1>
        <p>Vue3 + TypeScript + Vite 前端 / FastAPI + JWT + Redis 全局 ID 生成器后端</p>
      </div>

      <div class="account">
        <!-- 头像 + 昵称整块是进「个人中心」的入口。
             用 <button> 而不是给 <span> 挂 @click：键盘能 Tab 聚焦、回车触发，
             读屏也会念成按钮 —— 和详情页作者块、用户主页那些可点区域一个规矩。
             ⚠️ 退出登录是它的兄弟节点，不能塞进这个按钮里（按钮不能嵌套按钮）。 -->
        <button
          type="button"
          class="account__profile"
          title="个人中心"
          aria-label="打开个人中心"
          @click="openProfile"
        >
          <span class="account__avatar">
            <img v-if="user?.avatar" :src="user.avatar" :alt="displayName" />
            <template v-else>{{ avatarText() }}</template>
          </span>
          <span class="account__meta">
            <strong>{{ displayName }}</strong>
            <span class="account__id">用户 ID：{{ userId }}</span>
          </span>
          <!-- 这个箭头是给人看的「这里能点」提示：光有头像，没人知道点头像能进个人中心 -->
          <svg class="account__chevron" viewBox="0 0 24 24" width="12" height="12" aria-hidden="true">
            <path
              d="M9 5l7 7-7 7"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          </svg>
        </button>
        <!-- 签到入口：放在「退出登录」左边，点开是本月日历 + 签到按钮 -->
        <SignCalendar @signed="onSigned" />
        <button class="account__logout" type="button" @click="onLogout">退出登录</button>
      </div>
    </header>

    <!-- 个人中心已经不在这个导航里，它从右上角头像进（见 openProfile） -->
    <nav class="page-nav">
      <button
        type="button"
        :class="{ 'page-nav__item--active': activePage === 'voucher' }"
        class="page-nav__item"
        @click="activePage = 'voucher'"
      >
        优惠券秒杀
      </button>
      <button
        type="button"
        :class="{ 'page-nav__item--active': activePage === 'discover' }"
        class="page-nav__item"
        @click="activePage = 'discover'"
      >
        达人探店
      </button>
      <button
        type="button"
        :class="{ 'page-nav__item--active': activePage === 'nearby' }"
        class="page-nav__item"
        @click="activePage = 'nearby'"
      >
        附近商铺
      </button>
      <button
        type="button"
        :class="{ 'page-nav__item--active': activePage === 'orders' }"
        class="page-nav__item"
        @click="activePage = 'orders'"
      >
        我的订单
      </button>
    </nav>

    <template v-if="activePage === 'voucher'">
      <nav class="tabs">
        <button
          class="tabs__item"
          :class="{ 'tabs__item--active': activeTab === VoucherType.NORMAL }"
          @click="switchTab(VoucherType.NORMAL)"
        >
          普通券
        </button>
        <button
          class="tabs__item"
          :class="{ 'tabs__item--active': activeTab === VoucherType.SECKILL }"
          @click="switchTab(VoucherType.SECKILL)"
        >
          秒杀券
          <span class="tabs__badge">HOT</span>
        </button>
      </nav>

      <main class="page__main">
        <!-- 用 :key 让切 Tab 时重新挂载，从而重新请求并重置倒计时 -->
        <VoucherList
          ref="seckillListRef"
          :key="activeTab"
          :type="activeTab"
          :loading-id="loadingId"
          @seckill="onSeckill"
          @buy="onBuy"
        />
      </main>
    </template>

    <!-- 达人探店：笔记列表 ↔ 详情（含评论区），内部自己切换 -->
    <main v-else-if="activePage === 'discover'" class="page__main">
      <DiscoverView />
    </main>

    <!-- 附近商铺：前端定位拿 x/y，后端用 Redis GEOSEARCH 按距离返回店铺 -->
    <main v-else-if="activePage === 'nearby'" class="page__main">
      <NearbyShopsView />
    </main>

    <!-- 我的订单：后端三表联查（order JOIN voucher JOIN user） -->
    <main v-else-if="activePage === 'orders'" class="page__main">
      <OrderList />
    </main>

    <!-- 个人中心：修改个人信息 + 发布探店笔记。
         只能从右上角头像进来，所以它自带「返回」（回点头像之前那一页）。 -->
    <main v-else class="page__main">
      <ProfileView @saved="onProfileSaved" @published="onNotePublished" @back="closeProfile" />
    </main>
  </div>

  <Transition name="toast">
    <div v-if="toast" class="toast" :class="`toast--${toast.type}`">{{ toast.message }}</div>
  </Transition>
</template>

<style scoped>
.page {
  max-width: 1180px;
  margin: 0 auto;
  padding: 28px 20px 60px;
}

.page__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.brand h1 {
  margin: 0;
  font-size: 24px;
  font-weight: 800;
}

.brand p {
  margin: 6px 0 0;
  color: var(--color-text-3);
  font-size: 13px;
}

.account {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px 8px 8px;
  background: var(--color-card);
  border-radius: 999px;
  box-shadow: var(--shadow-card);
}

/* 头像 + 昵称这块是「进个人中心」的按钮。padding 归零、由外层 .account 出间距，
   这样悬停热区刚好包住头像和名字，不会连退出登录那半截也算进去。 */
.account__profile {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0;
  border-radius: 999px;
  text-align: left;
}

/* 悬停只给一点点反馈：昵称变主色 + 头像描一圈（和详情页作者块同一套语言）。
   不做位移，免得鼠标扫过时整条顶栏跟着抖。 */
.account__profile:hover .account__meta strong {
  color: var(--color-primary);
}

.account__profile:hover .account__avatar {
  box-shadow: 0 0 0 2px rgba(255, 106, 0, 0.28);
}

.account__chevron {
  flex: none;
  color: var(--color-text-3);
  transition: color 0.15s ease;
}

.account__profile:hover .account__chevron {
  color: var(--color-primary);
}

.account__avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  overflow: hidden;
  border-radius: 50%;
  background: linear-gradient(135deg, #ff8a3d, var(--color-primary));
  color: #fff;
  font-size: 15px;
  font-weight: 700;
}

.account__avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.account__meta {
  display: flex;
  flex-direction: column;
  line-height: 1.3;
}

.account__meta strong {
  font-size: 13px;
  font-weight: 700;
}

.account__id {
  color: var(--color-text-3);
  font-size: 12px;
}

.account__logout {
  margin-left: 4px;
  padding: 6px 12px;
  border-radius: 999px;
  background: #f2f3f5;
  color: var(--color-text-2);
  font-size: 12px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.account__logout:hover {
  background: #fff1f0;
  color: var(--color-danger);
}

.tabs {
  display: flex;
  gap: 8px;
  margin: 22px 0 16px;
}

.page-nav {
  display: flex;
  gap: 4px;
  margin-top: 22px;
  padding: 4px;
  background: #eceef1;
  border-radius: 999px;
  width: fit-content;
}

.page-nav__item {
  padding: 8px 22px;
  border-radius: 999px;
  color: var(--color-text-2);
  font-size: 14px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.page-nav__item--active {
  background: #fff;
  color: var(--color-primary);
  box-shadow: 0 2px 8px rgba(31, 35, 41, 0.08);
}

.tabs__item {
  position: relative;
  padding: 8px 18px;
  border-radius: 999px;
  background: #fff;
  color: var(--color-text-2);
  font-size: 14px;
  box-shadow: var(--shadow-card);
  transition: all 0.15s ease;
}

.tabs__item--active {
  background: var(--color-primary);
  color: #fff;
  font-weight: 600;
}

.tabs__badge {
  margin-left: 6px;
  padding: 0 5px;
  border-radius: 4px;
  background: #fff1e8;
  color: var(--color-primary);
  font-size: 10px;
  font-weight: 700;
  vertical-align: 1px;
}

.tabs__item--active .tabs__badge {
  background: rgba(255, 255, 255, 0.25);
  color: #fff;
}

.toast {
  position: fixed;
  left: 50%;
  top: 24px;
  z-index: 200;
  transform: translateX(-50%);
  padding: 10px 18px;
  border-radius: 8px;
  color: #fff;
  font-size: 14px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.16);
}

.toast--success {
  background: #12a150;
}

.toast--error {
  background: var(--color-danger);
}

.toast--info {
  background: #3a6ff7;
}

.toast-enter-active,
.toast-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translate(-50%, -12px);
}
</style>
