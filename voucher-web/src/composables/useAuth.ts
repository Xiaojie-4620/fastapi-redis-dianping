/**
 * 登录状态管理（轻量版，不引入 Pinia / vue-router）
 *
 * 模块级单例：token 与 user 是全局共享的 ref，任何组件调用 useAuth()
 * 拿到的都是同一份状态。
 *
 * 使用方式：
 *   const { isLoggedIn, userId, saveLogin, logout } = useAuth()
 */
import { computed, ref } from 'vue'
import { fetchMe, type AuthUser, type LoginData } from '@/api/auth'
import { clearAuthStorage, getStoredUser, getToken, setStoredUser, setToken } from '@/utils/token'

// ---- 模块级单例状态（首次 import 时从 localStorage 恢复） ----
const token = ref<string>(getToken())
const user = ref<AuthUser | null>(getStoredUser<AuthUser>())

const isLoggedIn = computed(() => Boolean(token.value))
/** 当前登录用户 id：下单接口后端会自己从 token 解，这里主要用于界面展示 */
const userId = computed(() => user.value?.id ?? null)
/** 界面上展示的名字：优先昵称，其次账号 */
const displayName = computed(() => user.value?.nickname || user.value?.account || '')

/** 登录 / 注册成功后写入本地：token 给请求层用，user 给界面用 */
function saveLogin(data: LoginData) {
  token.value = data.token
  user.value = data.user
  setToken(data.token)
  setStoredUser(data.user)
}

/** 退出登录（JWT 无状态，客户端清掉凭证即可） */
function logout() {
  token.value = ''
  user.value = null
  clearAuthStorage()
}

/** 拉取最新的当前用户信息（校验 token 是否仍然有效） */
async function refreshUser() {
  if (!token.value) return null
  try {
    const me = await fetchMe()
    user.value = me
    setStoredUser(me)
    return me
  } catch {
    // token 失效时 request.ts 已经清空了本地凭证，这里同步一下内存状态
    logout()
    return null
  }
}

/**
 * 资料更新成功后，用后端返回的最新用户覆盖内存与 localStorage。
 *
 * 为什么不直接再调一次 refreshUser()：PUT /api/user/me 已经把更新后的完整用户
 * 返回了，再发一次 GET /me 是白跑一趟。但内存和 localStorage 两处都得写 ——
 * 只写内存的话，界面当场是对的、刷新页面却变回旧资料，这种 bug 很难查。
 */
function applyUser(next: AuthUser) {
  user.value = next
  setStoredUser(next)
}

export function useAuth() {
  return {
    token,
    user,
    userId,
    displayName,
    isLoggedIn,
    saveLogin,
    logout,
    refreshUser,
    applyUser
  }
}
