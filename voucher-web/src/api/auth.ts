/**
 * 认证相关接口（与后端 router/user.py 一一对应）
 *
 *  POST /api/user/code          发送邮箱验证码
 *  POST /api/user/login         账号密码登录 -> { token, user }
 *  POST /api/user/login/email   邮箱验证码登录 -> { token, user }
 *  POST /api/user/register      注册（需先发 scene=register 的验证码）
 *  GET  /api/user/me            当前登录用户（依赖 Authorization: Bearer <token>）
 *  PUT  /api/user/me            修改当前登录用户的基础资料（身份同样只看 token）
 *  POST /api/user/avatar        上传头像 -> { url }（依赖 token）
 *  GET  /api/user/sign          本月签到状态（哪些天签了 / 今天签没签 / 连续天数）
 *  POST /api/user/sign          签到（今天）
 *
 * 登录成功后拿到的是 JWT，前端存 localStorage，由 api/request.ts 自动加请求头。
 */
import { request } from './request'

/** 验证码使用场景：与后端 schemas/users.py 的 Scene 保持一致 */
export type SmsScene = 'login' | 'register' | 'reset'

/** 当前登录用户信息（不含密码），id 即下单时要用的 user_id */
export interface AuthUser {
  id: number
  account: string
  email: string
  nickname: string
  avatar?: string | null
  gender?: number | null
  birthday?: string | null
  signature?: string | null
  status: number
}

/** 登录 / 注册成功返回：JWT + 当前用户 */
export interface LoginData {
  token: string
  user: AuthUser
}

/**
 * 发送邮箱验证码。
 * 返回 true 表示已发送；后端对「同一邮箱 + 场景」有 60 秒限流，超频时 msg 为 400。
 */
export function sendCode(email: string, scene: SmsScene) {
  return request<boolean>('/api/user/code', {
    method: 'POST',
    body: { email, scene }
  })
}

/** 账号密码登录（account 可以填登录账号，也可以填邮箱） */
export function loginByPassword(account: string, password: string) {
  return request<LoginData>('/api/user/login', {
    method: 'POST',
    body: { account, password }
  })
}

/** 邮箱验证码登录（scene 固定为 login） */
export function loginByEmail(email: string, code: string) {
  return request<LoginData>('/api/user/login/email', {
    method: 'POST',
    body: { email, code, scene: 'login' }
  })
}

/** 注册（scene 固定为 register），注册成功直接返回 token */
export function register(account: string, email: string, code: string, password: string) {
  return request<LoginData>('/api/user/register', {
    method: 'POST',
    body: { account, email, code, password, scene: 'register' }
  })
}

/** 用当前 token 换取最新的用户信息 */
export function fetchMe() {
  return request<AuthUser>('/api/user/me')
}

/**
 * 可修改的基础资料字段，与后端 schemas/users.py::UserUpdateRequest 一一对应。
 *
 * 语义是「只改我传上来的字段」：后端用 model_dump(exclude_unset=True) 取字段，
 * 没出现在 body 里的键会保持原值。所以想保留原值就别带这个键；
 * 想把某个可空字段（头像 / 生日 / 签名）清空，就显式传 null。
 */
export interface ProfileUpdatePayload {
  nickname?: string
  avatar?: string | null
  gender?: number | null
  /** YYYY-MM-DD。生日在库里是 date，不需要时分秒 */
  birthday?: string | null
  signature?: string | null
}

/**
 * 修改当前登录用户的基础资料，返回更新后的完整用户信息。
 * 要改哪个用户完全由 token 决定，body 里不用（也没法）指定 user_id。
 */
export function updateProfile(payload: ProfileUpdatePayload) {
  return request<AuthUser>('/api/user/me', {
    method: 'PUT',
    body: payload
  })
}

/** POST /api/user/avatar 的 data —— 和笔记配图的 UploadedImage 是同一个形状 */
export interface UploadedAvatar {
  /** 形如 /static/uploads/2026/10/xxxx.jpg：能直接当 <img src>，也能原样填进 avatar */
  url: string
}

/**
 * 上传头像。和发笔记传配图走的是同一套后端逻辑（utils/upload.py），
 * 所以格式白名单和 5MB 上限跟笔记配图完全一致。
 *
 * 它**只把图存下来并返回地址**，不会顺手改 user.avatar ——
 * 要真正换头像，还得把返回的 url 填进 updateProfile 的 avatar 字段。
 * 这样分成两步是故意的：传完不满意可以不保存。
 *
 * 注意 body 是 FormData，request.ts 会识别出来（不设 Content-Type、不做 JSON 序列化），
 * 字段名 file 必须和后端 upload_avatar(file: UploadFile = File(...)) 的参数名一致。
 */
export function uploadAvatar(file: File) {
  const form = new FormData()
  form.append('file', file)
  return request<UploadedAvatar>('/api/user/avatar', { method: 'POST', body: form })
}

// ------------------------------- 签到 -------------------------------

/**
 * GET /api/user/sign 的 data —— 本月签到状态。
 *
 * ⚠️ **只查当前月**：日历只画当月、不翻月，所以这个接口不带 year/month 参数，
 * 后端按「服务器当前时间」算本月。等你哪天真要翻月，再加参数、前端也加箭头。
 *
 * 后端怎么算的（Redis BitMap，一个用户一个月一个 key：`sign:{userId}:{year}:{month}`）：
 *   bit(d-1) = 1 表示第 d 天签过。GEOSEARCH 那套是空话，这里就是 SETBIT/GETBIT。
 *   - signedDays   本月的哪些「日」签了 —— 日历拿它给格子加底色
 *   - continuousDays 连续天数，**今天没签也照样算到昨天**（连续还没断，别归零）
 */
export interface SignStatus {
  /** 今天是否已签到：决定签到按钮是「签到」还是「已签到」，以及要不要显示小红点 */
  signedToday: boolean
  /** 本月已签到天数 */
  signedCount: number
  /** 连续签到天数（今天没签也算到昨天） */
  continuousDays: number
  /** 本月已签到的「日」列表，例如 [10, 11, 12, 13]。日历靠它上色 */
  signedDays: number[]
}

/** 本月签到状态。打开签到面板、以及页面加载时（为了入口的小红点）都会调它 */
export function fetchSignStatus() {
  return request<SignStatus>('/api/user/sign')
}

/** POST /api/user/sign 的 data（这个接口你已经实现好了） */
export interface SignResult {
  /** 这次调用**之前**今天是否已经签过：true = 本来就签过（不是这次签的） */
  alreadySigned: boolean
  /** 操作后本月的累计签到天数 */
  signedCount: number
}

/**
 * 签到（今天）。重复点不会重复记账 —— bitmap 里写同一个 bit 还是 1。
 *
 * 它只回 alreadySigned / signedCount，**不回** signedDays、continuousDays，
 * 所以签到成功后前端会再调一次 fetchSignStatus() 把日历整体刷新一遍，
 * 而不是自己拼状态（省得两边算法不一致）。
 */
export function signToday() {
  return request<SignResult>('/api/user/sign', { method: 'POST' })
}
