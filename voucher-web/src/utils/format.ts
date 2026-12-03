/**
 * 通用工具函数
 */

/** 分 → 元，返回两位小数字符串（例如 8000 -> "80.00"） */
export function fenToYuan(fen: number | null | undefined): string {
  if (fen === null || fen === undefined) return '0.00'
  return (fen / 100).toFixed(2)
}

/** 分 → 元的整数部分，用于卡片上的大号价格展示（8000 -> "80"） */
export function fenToYuanInt(fen: number | null | undefined): string {
  if (fen === null || fen === undefined) return '0'
  const yuan = fen / 100
  return Number.isInteger(yuan) ? String(yuan) : yuan.toFixed(2).replace(/\.?0+$/, '')
}

/**
 * 规范化多行文本（使用规则）。
 * 后端可能把换行返回成字面的 `\n` 两个字符（而不是真正的换行符），
 * 这里统一转成真正的换行符，配合 CSS 的 white-space: pre-line 才能正确换行。
 */
export function normalizeMultiline(text: string | null | undefined): string {
  if (!text) return ''
  return text.replace(/\\r\\n|\\n|\\r/g, '\n')
}

/**
 * 把任意时间字符串/时间戳解析为毫秒时间戳。
 * 后端返回的 "2025-01-01T00:00:00" 没有时区后缀，浏览器会按【本地时间】解析，
 * 这与后端 datetime.now() 的本地语义一致。
 */
export function toTimestamp(value: string | number | Date | null | undefined): number {
  if (value === null || value === undefined || value === '') return 0
  if (value instanceof Date) return value.getTime()
  if (typeof value === 'number') return value
  const normalized = value.includes('T') ? value : value.replace(' ', 'T')
  const ts = new Date(normalized).getTime()
  return Number.isNaN(ts) ? 0 : ts
}

/** 剩余毫秒 → "01:02:03" / "2天 03:04:05" */
export function formatDuration(ms: number): string {
  if (ms <= 0) return '00:00:00'
  const totalSeconds = Math.floor(ms / 1000)
  const days = Math.floor(totalSeconds / 86400)
  const hours = Math.floor((totalSeconds % 86400) / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const seconds = totalSeconds % 60
  const hhmmss = [hours, minutes, seconds].map((n) => String(n).padStart(2, '0')).join(':')
  return days > 0 ? `${days}天 ${hhmmss}` : hhmmss
}

/** 友好展示时间：2025-01-01 00:00:00 */
export function formatDateTime(value: string | null | undefined): string {
  const ts = toTimestamp(value)
  if (!ts) return '-'
  const d = new Date(ts)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(
    d.getMinutes()
  )}:${pad(d.getSeconds())}`
}

/**
 * 相对时间：刚刚 / 12 分钟前 / 3 小时前 / 2 天前，超过 30 天退回具体日期。
 *
 * 探店笔记这类 feed 用相对时间更好读。
 * 注意后面那个「未来时间」的分支：服务器时钟比本机快几秒很常见，
 * 不处理的话会显示成「-1 分钟前」这种很突兀的结果。
 */
export function formatRelativeTime(value: string | null | undefined): string {
  const ts = toTimestamp(value)
  if (!ts) return '-'

  const diff = Date.now() - ts
  if (diff < 0) return formatDateTime(value)

  const minute = 60_000
  const hour = 60 * minute
  const day = 24 * hour

  if (diff < minute) return '刚刚'
  if (diff < hour) return `${Math.floor(diff / minute)} 分钟前`
  if (diff < day) return `${Math.floor(diff / hour)} 小时前`
  if (diff < 30 * day) return `${Math.floor(diff / day)} 天前`
  return formatDateTime(value).slice(0, 10)
}
