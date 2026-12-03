<script setup lang="ts">
/**
 * 登录界面（登录 + 注册）
 *
 * 三种模式：
 *   password  账号密码登录  POST /api/user/login
 *   email     邮箱验证码登录 POST /api/user/login/email
 *   register  注册          POST /api/user/register
 *
 * 登录/注册成功后，后端返回的 JWT 和用户信息交给 useAuth().saveLogin 保存，
 * 之后所有请求都会自动带上 Authorization: Bearer <token>，
 * 下单时后端从 token 里解出 userId，不再固定为 1。
 */
import { computed, onUnmounted, ref } from 'vue'
import {
  loginByEmail,
  loginByPassword,
  register as registerApi,
  sendCode,
  type LoginData,
  type SmsScene
} from '@/api/auth'
import { useAuth } from '@/composables/useAuth'

type Mode = 'password' | 'email' | 'register'

const emit = defineEmits<{ success: [LoginData] }>()
const { saveLogin } = useAuth()

const mode = ref<Mode>('password')
const submitting = ref(false)
const sending = ref(false)
const error = ref('')
const tip = ref('')

// 账号密码登录
const account = ref('')
const password = ref('')
const passwordVisible = ref(false)

// 邮箱验证码登录
const email = ref('')
const code = ref('')

// 注册
const regAccount = ref('')
const regEmail = ref('')
const regCode = ref('')
const regPassword = ref('')

// 获取验证码的 60 秒倒计时
const countdown = ref(0)
let timer: number | undefined

const codeButtonText = computed(() => {
  if (sending.value) return '发送中…'
  if (countdown.value > 0) return `${countdown.value}s 后重发`
  return '获取验证码'
})

const submitText = computed(() => {
  if (submitting.value) return mode.value === 'register' ? '注册中…' : '登录中…'
  return mode.value === 'register' ? '注册并登录' : '登 录'
})

function switchMode(next: Mode) {
  mode.value = next
  error.value = ''
  tip.value = ''
}

function startCountdown() {
  countdown.value = 60
  if (timer !== undefined) window.clearInterval(timer)
  timer = window.setInterval(() => {
    countdown.value -= 1
    if (countdown.value <= 0 && timer !== undefined) {
      window.clearInterval(timer)
      timer = undefined
    }
  }, 1000)
}

onUnmounted(() => {
  if (timer !== undefined) window.clearInterval(timer)
})

function isEmail(value: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)
}

function messageOf(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback
}

/** 发送邮箱验证码：登录场景 scene=login，注册场景 scene=register */
async function handleSendCode() {
  error.value = ''
  tip.value = ''

  const target = mode.value === 'register' ? regEmail.value.trim() : email.value.trim()
  const scene: SmsScene = mode.value === 'register' ? 'register' : 'login'

  if (!isEmail(target)) {
    error.value = '请输入正确的邮箱地址'
    return
  }

  sending.value = true
  try {
    await sendCode(target, scene)
    startCountdown()
    tip.value = `验证码已发送至 ${target}，5 分钟内有效。收不到邮件时，可查看后端 uvicorn 控制台打印的验证码。`
  } catch (err) {
    error.value = messageOf(err, '验证码发送失败，请稍后重试')
  } finally {
    sending.value = false
  }
}

/** 校验通过后统一保存登录态并通知父组件 */
function finish(data: LoginData) {
  saveLogin(data)
  emit('success', data)
}

async function submit() {
  error.value = ''

  if (mode.value === 'password') {
    if (!account.value.trim() || !password.value) {
      error.value = '请输入账号和密码'
      return
    }
  } else if (mode.value === 'email') {
    if (!isEmail(email.value.trim()) || !/^\d{4,6}$/.test(code.value.trim())) {
      error.value = '请输入正确的邮箱和 6 位验证码'
      return
    }
  } else {
    if (regAccount.value.trim().length < 3) {
      error.value = '账号至少 3 个字符'
      return
    }
    if (!isEmail(regEmail.value.trim())) {
      error.value = '请输入正确的邮箱地址'
      return
    }
    if (!/^\d{4,6}$/.test(regCode.value.trim())) {
      error.value = '请输入 6 位邮箱验证码'
      return
    }
    if (regPassword.value.length < 6) {
      error.value = '密码至少 6 位'
      return
    }
  }

  submitting.value = true
  try {
    const data =
      mode.value === 'password'
        ? await loginByPassword(account.value.trim(), password.value)
        : mode.value === 'email'
          ? await loginByEmail(email.value.trim(), code.value.trim())
          : await registerApi(
              regAccount.value.trim(),
              regEmail.value.trim(),
              regCode.value.trim(),
              regPassword.value
            )
    finish(data)
  } catch (err) {
    error.value = messageOf(err, '无法连接服务器，请确认 FastAPI 已启动（默认 8000 端口）')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="login-card">
      <header class="login-card__head">
        <div class="logo">券</div>
        <h1>黑马点评 · 优惠券秒杀</h1>
        <p>登录后即可参与抢购，订单会自动记录你的用户 ID</p>
      </header>

      <nav class="mode-tabs" role="tablist" aria-label="登录方式">
        <button
          type="button"
          :class="{ active: mode === 'password' }"
          @click="switchMode('password')"
        >
          账号密码
        </button>
        <button type="button" :class="{ active: mode === 'email' }" @click="switchMode('email')">
          邮箱验证码
        </button>
        <button
          type="button"
          :class="{ active: mode === 'register' }"
          @click="switchMode('register')"
        >
          注册
        </button>
      </nav>

      <form class="login-form" @submit.prevent="submit">
        <!-- 账号密码登录 -->
        <template v-if="mode === 'password'">
          <label class="field">
            <span class="field__label">账号 / 邮箱</span>
            <input
              v-model="account"
              type="text"
              autocomplete="username"
              placeholder="请输入登录账号或邮箱"
            />
          </label>
          <label class="field">
            <span class="field__label">密码</span>
            <span class="field__input">
              <input
                v-model="password"
                :type="passwordVisible ? 'text' : 'password'"
                autocomplete="current-password"
                placeholder="请输入密码"
              />
              <button
                type="button"
                class="field__action"
                @click="passwordVisible = !passwordVisible"
              >
                {{ passwordVisible ? '隐藏' : '显示' }}
              </button>
            </span>
          </label>
        </template>

        <!-- 邮箱验证码登录 -->
        <template v-else-if="mode === 'email'">
          <label class="field">
            <span class="field__label">邮箱</span>
            <input v-model="email" type="email" autocomplete="email" placeholder="name@example.com" />
          </label>
          <label class="field">
            <span class="field__label">验证码</span>
            <span class="field__input">
              <input
                v-model="code"
                inputmode="numeric"
                maxlength="6"
                autocomplete="one-time-code"
                placeholder="6 位验证码"
              />
              <button
                type="button"
                class="field__action field__action--wide"
                :disabled="sending || countdown > 0"
                @click="handleSendCode"
              >
                {{ codeButtonText }}
              </button>
            </span>
          </label>
        </template>

        <!-- 注册 -->
        <template v-else>
          <label class="field">
            <span class="field__label">账号</span>
            <input v-model="regAccount" type="text" autocomplete="username" placeholder="3-32 位登录账号" />
          </label>
          <label class="field">
            <span class="field__label">邮箱</span>
            <input v-model="regEmail" type="email" autocomplete="email" placeholder="name@example.com" />
          </label>
          <label class="field">
            <span class="field__label">验证码</span>
            <span class="field__input">
              <input
                v-model="regCode"
                inputmode="numeric"
                maxlength="6"
                autocomplete="one-time-code"
                placeholder="6 位验证码"
              />
              <button
                type="button"
                class="field__action field__action--wide"
                :disabled="sending || countdown > 0"
                @click="handleSendCode"
              >
                {{ codeButtonText }}
              </button>
            </span>
          </label>
          <label class="field">
            <span class="field__label">密码</span>
            <input
              v-model="regPassword"
              type="password"
              autocomplete="new-password"
              placeholder="至少 6 位"
            />
          </label>
        </template>

        <p v-if="error" class="alert alert--error" role="alert">{{ error }}</p>
        <p v-else-if="tip" class="alert alert--tip">{{ tip }}</p>

        <button class="submit" type="submit" :disabled="submitting">{{ submitText }}</button>
      </form>

      <p class="login-card__foot">
        登录成功后后端签发 JWT，前端存 localStorage，请求自动带
        <code>Authorization: Bearer &lt;token&gt;</code>
      </p>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  padding: 32px 16px;
  background: linear-gradient(160deg, #fff4ec 0%, var(--color-bg) 55%);
}

.login-card {
  width: 100%;
  max-width: 420px;
  padding: 30px 28px 22px;
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: 0 10px 40px rgba(31, 35, 41, 0.1);
}

.login-card__head {
  text-align: center;
}

.logo {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  margin-bottom: 12px;
  border-radius: 14px;
  background: linear-gradient(135deg, #ff8a3d, var(--color-primary));
  color: #fff;
  font-size: 22px;
  font-weight: 800;
}

.login-card__head h1 {
  margin: 0;
  font-size: 20px;
  font-weight: 800;
}

.login-card__head p {
  margin: 6px 0 0;
  color: var(--color-text-3);
  font-size: 13px;
}

.mode-tabs {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 4px;
  margin: 22px 0 18px;
  padding: 4px;
  background: #f2f3f5;
  border-radius: 12px;
}

.mode-tabs button {
  min-height: 38px;
  border-radius: 9px;
  color: var(--color-text-2);
  font-size: 13px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.mode-tabs button.active {
  background: #fff;
  color: var(--color-primary);
  box-shadow: 0 2px 8px rgba(31, 35, 41, 0.08);
}

.login-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.field {
  display: block;
}

.field__label {
  display: block;
  margin-bottom: 6px;
  color: var(--color-text-2);
  font-size: 13px;
  font-weight: 600;
}

.field__input {
  display: flex;
  gap: 8px;
}

.field input {
  width: 100%;
  height: 42px;
  padding: 0 12px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: #fbfbfc;
  color: var(--color-text);
  font-size: 14px;
  font-family: inherit;
  outline: none;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.field input:focus {
  border-color: var(--color-primary);
  background: #fff;
}

.field__action {
  flex: none;
  height: 42px;
  padding: 0 14px;
  border-radius: var(--radius-md);
  background: #f2f3f5;
  color: var(--color-text-2);
  font-size: 13px;
  font-weight: 600;
}

.field__action--wide {
  min-width: 116px;
}

.field__action:disabled {
  color: var(--color-text-3);
  opacity: 0.7;
}

.alert {
  margin: 0;
  padding: 9px 12px;
  border-radius: var(--radius-md);
  font-size: 13px;
}

.alert--error {
  background: #fff1f0;
  color: var(--color-danger);
}

.alert--tip {
  background: #fff7e8;
  color: #ad6800;
}

.submit {
  height: 44px;
  margin-top: 2px;
  border-radius: var(--radius-md);
  background: var(--color-primary);
  color: #fff;
  font-size: 15px;
  font-weight: 700;
  letter-spacing: 1px;
  transition: background 0.15s ease;
}

.submit:hover:not(:disabled) {
  background: var(--color-primary-dark);
}

.submit:disabled {
  opacity: 0.6;
}

.login-card__foot {
  margin: 18px 0 0;
  color: var(--color-text-3);
  font-size: 12px;
  line-height: 1.7;
}

.login-card__foot code {
  padding: 1px 4px;
  border-radius: 4px;
  background: #f2f3f5;
  font-size: 11px;
}
</style>
