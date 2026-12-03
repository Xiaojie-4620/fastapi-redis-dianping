/**
 * 极简 fetch 封装：不引入 axios，保持零额外依赖。
 * 约定：后端永远返回 { msg, data, detail }，msg 承载 HTTP 语义码。
 *
 * 认证：登录成功后 JWT 存在 localStorage，这里自动带上
 *       `Authorization: Bearer <token>`；遇到 401 则清空本地凭证并广播登录失效事件。
 */
import { clearAuthStorage, getToken, notifyAuthExpired } from '@/utils/token'
import type { ApiResponse } from '@/types/voucher'

/** 基础地址：留空则使用相对路径（开发环境走 Vite 代理，避免跨域） */
const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

/** 业务异常：带上后端 msg/detail，方便页面直接展示 */
export class ApiError extends Error {
  readonly code: number

  constructor(code: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.code = code
  }
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  query?: Record<string, string | number | boolean | undefined | null>
  /** 请求体：普通对象会被 JSON 序列化；FormData 原样交给 fetch（文件上传用） */
  body?: unknown
  signal?: AbortSignal
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  const url = `${BASE_URL}${path}`
  if (!query) return url

  const search = new URLSearchParams()
  Object.entries(query).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      search.append(key, String(value))
    }
  })
  const qs = search.toString()
  return qs ? `${url}?${qs}` : url
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', query, body, signal } = options

  // 文件上传时 body 是 FormData。这种情况必须把它原样交给 fetch，
  // 而且**绝不能**自己设 Content-Type —— 浏览器要在里面附上 `boundary=----xxx`
  // 这个分段标记，后端（Starlette）靠它把 body 切成一个个字段。
  // 手写成 'multipart/form-data' 就没有 boundary 了，后端会直接解析失败。
  const isFormData = body instanceof FormData

  const headers: Record<string, string> = { Accept: 'application/json' }
  if (body !== undefined && !isFormData) headers['Content-Type'] = 'application/json'

  // 已登录则带上 JWT，后端 utils.auth 依赖它解析当前用户 id
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`

  let res: Response
  try {
    res = await fetch(buildUrl(path, query), {
      method,
      headers,
      body: body === undefined ? undefined : isFormData ? body : JSON.stringify(body),
      signal
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ApiError(-1, '无法连接服务器，请确认 FastAPI 已启动（默认 8000 端口）')
  }

  let payload: ApiResponse<T> | null = null
  try {
    payload = (await res.json()) as ApiResponse<T>
  } catch {
    payload = null
  }

  if (!payload) {
    throw new ApiError(res.status, `响应解析失败（HTTP ${res.status}）`)
  }

  // 判定成功：HTTP 2xx 且 msg 为 200（兼容后端只返回 msg/data 的写法）
  const ok = res.ok && (payload.msg === 200 || payload.msg === undefined)
  if (!ok) {
    // 401：token 缺失/过期/无效，清掉本地凭证并通知界面切回登录页
    if (res.status === 401 || payload.msg === 401) {
      clearAuthStorage()
      notifyAuthExpired()
    }
    throw new ApiError(payload.msg ?? res.status, payload.detail || '请求失败')
  }

  return payload.data as T
}
