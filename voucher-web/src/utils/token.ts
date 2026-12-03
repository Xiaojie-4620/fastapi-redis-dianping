/**
 * JWT 的本地存放工具（请求层 utils 与 useAuth 共用，单独抽出来避免循环依赖）
 *
 * - token 存 localStorage，刷新页面依然保持登录
 * - 后端返回 401 时，请求层会清掉 token 并派发 AUTH_EXPIRED_EVENT，
 *   App.vue 监听到后自动切回登录界面
 */
const TOKEN_KEY = 'voucher_jwt'
const USER_KEY = 'voucher_user'

/** 登录失效事件名（window 自定义事件） */
export const AUTH_EXPIRED_EVENT = 'voucher:auth-expired'

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) ?? ''
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token)
}

export function getStoredUser<T>(): T | null {
  const raw = localStorage.getItem(USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw) as T
  } catch {
    localStorage.removeItem(USER_KEY)
    return null
  }
}

export function setStoredUser(user: unknown): void {
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}

/** 退出登录 / token 失效时清空本地凭证 */
export function clearAuthStorage(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
}

/** 通知全局：登录已失效，需要重新登录 */
export function notifyAuthExpired(): void {
  window.dispatchEvent(new CustomEvent(AUTH_EXPIRED_EVENT))
}
