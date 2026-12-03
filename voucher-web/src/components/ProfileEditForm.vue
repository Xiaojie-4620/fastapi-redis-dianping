<script setup lang="ts">
/**
 * 个人中心 · 修改个人信息
 *
 * 对接后端 PUT /api/user/me（router/user.py），字段与 schemas/users.py::UserUpdateRequest 对应：
 *   nickname / avatar / gender / birthday / signature
 *
 * 提交策略：每次都把 5 个字段全带上，空值显式传 null ——
 * 也就是「表单里长什么样，库里就存什么样」，最符合用户的直觉。
 * 后端那个 exclude_unset=True 是给「只传部分字段」的客户端兜底的，这里不依赖它。
 *
 * 保存成功后只 emit('saved', 最新用户)，由 App.vue 统一调 useAuth().applyUser()
 * 更新全局登录态。表单组件不自己去动全局状态，谁拥有状态谁负责改。
 */
import { computed, reactive, ref, watch } from 'vue'
import { updateProfile, uploadAvatar, type AuthUser } from '@/api/auth'
import { useAuth } from '@/composables/useAuth'
// 上传规则和后端 utils/upload.py 是同一套（笔记配图也用这个白名单和上限），
// 所以直接复用 types/note.ts 里的常量，别再抄一份数字
import { NOTE_IMAGE_EXT, NOTE_IMAGE_MAX_BYTES } from '@/types/note'

const emit = defineEmits<{ saved: [AuthUser] }>()
const { user } = useAuth()

/** 与后端 schemas/users.py 的注释保持一致：0 未知 / 1 男 / 2 女 */
const GENDERS = [
  { value: 0, label: '不透露' },
  { value: 1, label: '男' },
  { value: 2, label: '女' }
]

const NICKNAME_MAX = 32
const SIGNATURE_MAX = 255
/** 头像只收 http(s) 链接或站内绝对路径，挡住「随手填一段文字」 */
const URL_PATTERN = /^(https?:\/\/|\/)\S+$/

const form = reactive({
  nickname: '',
  avatar: '',
  gender: 0,
  birthday: '',
  signature: ''
})

const saving = ref(false)
const error = ref('')

// ---- 头像上传 ----
/** 选完文件立刻上传，成功就把 url 回填进 form.avatar（左侧预览会跟着更新） */
const uploading = ref(false)
const uploadError = ref('')
/** 后端白名单 → <input accept>；和后端 utils/upload.py::ALLOWED_EXT 同源 */
const AVATAR_ACCEPT = NOTE_IMAGE_EXT.join(',')
/**
 * 「或粘贴图片链接」那个折叠入口。
 *
 * 上传是主路径，但手贴链接的能力得留着 —— 自己想给多个测试账号共用一张外链图时，
 * 贴同一条 URL 比一个个传文件快。默认收起，免得普通用户看到输入框
 * 以为「必须先去哪儿找个图片链接」。
 */
const showLinkInput = ref(false)

/** 用一份用户数据回填表单 */
function fill(u: AuthUser | null) {
  form.nickname = u?.nickname ?? ''
  form.avatar = u?.avatar ?? ''
  form.gender = u?.gender ?? 0
  // 后端下发的就是 YYYY-MM-DD，正好能直接喂给 <input type="date">
  form.birthday = u?.birthday ?? ''
  form.signature = u?.signature ?? ''
}

fill(user.value)
// 登录态变化时再同步一次：刚进这一页时，App.vue 的 refreshUser() 可能才刚回来
watch(user, fill)

/** 表单内容和当前用户是否一致（用来决定「还原 / 保存」能不能点） */
const dirty = computed(() => {
  const u = user.value
  return (
    form.nickname !== (u?.nickname ?? '') ||
    form.avatar !== (u?.avatar ?? '') ||
    form.gender !== (u?.gender ?? 0) ||
    form.birthday !== (u?.birthday ?? '') ||
    form.signature !== (u?.signature ?? '')
  )
})

/** 合法链接才拿去当 <img src>，否则回退成「首字母」头像，避免满屏碎图 */
const avatarUrl = computed(() => (URL_PATTERN.test(form.avatar.trim()) ? form.avatar.trim() : ''))
const avatarLetter = computed(() =>
  (form.nickname.trim() || user.value?.account || 'U').slice(0, 1).toUpperCase()
)

/**
 * 选好图片后立刻上传（没有「先选再点上传」这一步，少一次点击）。
 *
 * 上传成功后**只回填链接、不自动保存** —— 和后端「只存图不落库」的分工一致，
 * 用户看到预览不满意可以直接不点保存。
 */
async function onAvatarPicked(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  // 拿完引用立刻清空 value：否则连着选同一个文件，change 事件不会再触发
  input.value = ''
  if (!file) return

  uploadError.value = ''
  if (file.size > NOTE_IMAGE_MAX_BYTES) {
    uploadError.value = `图片不能超过 ${NOTE_IMAGE_MAX_BYTES / 1024 / 1024}MB`
    return
  }

  uploading.value = true
  try {
    const res = await uploadAvatar(file)
    form.avatar = res.url
  } catch (err) {
    uploadError.value = err instanceof Error && err.message ? err.message : '上传失败，请稍后重试'
  } finally {
    uploading.value = false
  }
}

async function submit() {
  error.value = ''

  const payload = {
    nickname: form.nickname.trim(),
    avatar: form.avatar.trim() || null,
    gender: form.gender,
    birthday: form.birthday || null,
    signature: form.signature.trim() || null
  }

  if (payload.avatar && !URL_PATTERN.test(payload.avatar)) {
    error.value = '头像要填以 http(s):// 开头的图片链接'
    return
  }

  saving.value = true
  try {
    const updated = await updateProfile(payload)
    emit('saved', updated)
  } catch (err) {
    error.value = err instanceof Error && err.message ? err.message : '保存失败，请稍后重试'
  } finally {
    saving.value = false
  }
}

/** 放弃改动，退回当前服务端的资料 */
function revert() {
  fill(user.value)
  error.value = ''
}
</script>

<template>
  <section class="panel">
    <header class="panel__head">
      <h2>修改个人信息</h2>
      <p>这些资料会显示在订单、探店笔记和评论里。</p>
    </header>

    <form class="form" novalidate @submit.prevent="submit">
      <div class="form__body">
        <!-- 左栏：头像预览 + 只读的登录凭据 -->
        <aside class="side">
          <span class="avatar">
            <img v-if="avatarUrl" :src="avatarUrl" :alt="form.nickname || '头像'" />
            <template v-else>{{ avatarLetter }}</template>
          </span>
          <p class="side__hint">点「上传头像」选一张图，这里会立即预览。</p>

          <dl class="facts">
            <div class="facts__row">
              <dt>账号</dt>
              <dd>{{ user?.account ?? '-' }}</dd>
            </div>
            <div class="facts__row">
              <dt>邮箱</dt>
              <dd>{{ user?.email ?? '-' }}</dd>
            </div>
          </dl>
          <p class="side__note">账号和邮箱是登录凭据，暂不支持在本页修改。</p>
        </aside>

        <!-- 右栏：可编辑字段 -->
        <div class="fields">
          <label class="field">
            <span class="field__head">
              <span class="field__label">昵称</span>
              <span class="field__count">{{ form.nickname.length }}/{{ NICKNAME_MAX }}</span>
            </span>
            <input
              v-model="form.nickname"
              type="text"
              :maxlength="NICKNAME_MAX"
              placeholder="别人看到你的名字"
            />
          </label>

          <!-- 主入口是「上传」，URL 输入收在「或粘贴图片链接」后面 ——
               默认状态下只有一个按钮，不会被输入框带偏。
               这里必须用 <div> 而不是 <label>：里面有两个 input 加一个按钮，
               用 <label> 包住会让「点空白处」也触发第一个输入框，语义也不对。 -->
          <div class="field">
            <span class="field__head">
              <span class="field__label">头像</span>
            </span>

            <div class="pick">
              <label class="pick__btn" :class="{ 'pick__btn--busy': uploading }">
                {{ uploading ? '上传中…' : avatarUrl ? '更换头像' : '上传头像' }}
                <input
                  type="file"
                  :accept="AVATAR_ACCEPT"
                  :disabled="uploading"
                  @change="onAvatarPicked"
                />
              </label>
              <button type="button" class="pick__link" @click="showLinkInput = !showLinkInput">
                {{ showLinkInput ? '收起' : '或粘贴图片链接' }}
              </button>
            </div>

            <!-- 展开时带出当前值、**不要清空**：清了之后「展开→收起」就会悄悄
                 把头像变成空串，一保存就丢了。宁可让用户看见那个 /static/... 的路径。 -->
            <input
              v-if="showLinkInput"
              v-model="form.avatar"
              class="pick__url"
              type="url"
              maxlength="255"
              placeholder="https://example.com/avatar.png"
            />

            <p v-if="uploadError" class="pick__error">{{ uploadError }}</p>
            <p class="pick__hint">
              支持 {{ NOTE_IMAGE_EXT.join(' / ') }}，单张不超过
              {{ NOTE_IMAGE_MAX_BYTES / 1024 / 1024 }}MB
            </p>
          </div>

          <div class="field">
            <span class="field__head">
              <span class="field__label">性别</span>
            </span>
            <div class="segment" role="radiogroup" aria-label="性别">
              <button
                v-for="g in GENDERS"
                :key="g.value"
                type="button"
                role="radio"
                class="segment__item"
                :class="{ 'segment__item--active': form.gender === g.value }"
                :aria-checked="form.gender === g.value"
                @click="form.gender = g.value"
              >
                {{ g.label }}
              </button>
            </div>
          </div>

          <label class="field">
            <span class="field__head">
              <span class="field__label">生日</span>
            </span>
            <input v-model="form.birthday" type="date" />
          </label>

          <label class="field">
            <span class="field__head">
              <span class="field__label">个性签名</span>
              <span class="field__count">{{ form.signature.length }}/{{ SIGNATURE_MAX }}</span>
            </span>
            <textarea
              v-model="form.signature"
              rows="3"
              :maxlength="SIGNATURE_MAX"
              placeholder="一句话介绍自己"
            ></textarea>
          </label>
        </div>
      </div>

      <p v-if="error" class="alert alert--error">{{ error }}</p>

      <footer class="form__actions">
        <button type="button" class="btn btn--ghost" :disabled="!dirty || saving" @click="revert">
          还原
        </button>
        <button type="submit" class="btn btn--primary" :disabled="saving || uploading || !dirty">
          {{ saving ? '保存中…' : '保存修改' }}
        </button>
      </footer>
    </form>
  </section>
</template>

<style scoped>
.panel {
  padding: 24px;
  background: var(--color-card);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
}

.panel__head h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
}

.panel__head p {
  margin: 6px 0 0;
  color: var(--color-text-3);
  font-size: 13px;
}

.form {
  margin-top: 22px;
}

.form__body {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  gap: 32px;
}

/* ---------------- 左栏 ---------------- */
.side {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
}

.avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 96px;
  height: 96px;
  overflow: hidden;
  border-radius: 50%;
  background: linear-gradient(135deg, #ff8a3d, var(--color-primary));
  color: #fff;
  font-size: 34px;
  font-weight: 700;
}

.avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.side__hint {
  margin: 12px 0 0;
  color: var(--color-text-3);
  font-size: 12px;
  line-height: 1.5;
}

.facts {
  width: 100%;
  margin: 20px 0 0;
  padding-top: 16px;
  border-top: 1px solid var(--color-border);
  text-align: left;
}

.facts__row {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  padding: 3px 0;
  font-size: 13px;
}

.facts__row dt {
  flex: none;
  color: var(--color-text-3);
}

.facts__row dd {
  margin: 0;
  overflow: hidden;
  color: var(--color-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.side__note {
  margin: 10px 0 0;
  color: var(--color-text-3);
  font-size: 12px;
  line-height: 1.5;
  text-align: left;
}

/* ---------------- 右栏 ---------------- */
.fields {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.field {
  display: block;
}

.field__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 6px;
}

.field__label {
  color: var(--color-text-2);
  font-size: 13px;
  font-weight: 600;
}

.field__count {
  color: var(--color-text-3);
  font-size: 12px;
}

/* ---------------- 头像：上传为主，手贴链接收在折叠里 ---------------- */
.pick {
  display: flex;
  align-items: center;
  /* 窄容器里让「或粘贴图片链接」整体换到下一行，而不是断在词中间 */
  flex-wrap: wrap;
  gap: 8px 12px;
}

.pick__btn {
  display: inline-flex;
  flex: none;
  align-items: center;
  height: 42px;
  padding: 0 20px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: #fff;
  color: var(--color-text-2);
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
  transition: all 0.15s ease;
}

.pick__btn:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
}

.pick__btn--busy,
.pick__btn--busy:hover {
  border-color: var(--color-border);
  color: var(--color-text-2);
  cursor: progress;
  opacity: 0.6;
}

/* 真正的 file input 藏起来 —— label 包着它，点 label 就等于点它。
   用属性选择器是为了特异性压过上面 `.field input`（那里有 display:block / width:100%） */
.pick__btn input[type='file'] {
  display: none;
}

/* 次要入口：做得像一句话，别和主按钮抢注意力 */
.pick__link {
  padding: 0;
  border: 0;
  background: none;
  color: var(--color-text-3);
  font-size: 13px;
  white-space: nowrap;
  text-decoration: underline;
  text-underline-offset: 3px;
  cursor: pointer;
  transition: color 0.15s ease;
}

.pick__link:hover {
  color: var(--color-primary);
}

.pick__url {
  margin-top: 8px;
}

.pick__error {
  margin: 6px 0 0;
  color: var(--color-danger);
  font-size: 12px;
}

.pick__hint {
  margin: 6px 0 0;
  color: var(--color-text-3);
  font-size: 12px;
}

.field input,
.field textarea {
  display: block;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: #fbfbfc;
  color: var(--color-text);
  font-family: inherit;
  font-size: 14px;
  outline: none;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.field input {
  height: 42px;
  padding: 0 12px;
}

.field input::placeholder,
.field textarea::placeholder {
  color: #b8bcc2;
}

.field input:focus,
.field textarea:focus {
  border-color: var(--color-primary);
  background: #fff;
}

.field textarea {
  resize: vertical;
  line-height: 1.6;
}

/* 性别选择：胶囊分段控件 */
.segment {
  display: inline-flex;
  gap: 3px;
  padding: 3px;
  background: #f2f3f5;
  border-radius: 999px;
}

.segment__item {
  padding: 8px 18px;
  border-radius: 999px;
  color: var(--color-text-2);
  font-size: 13px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.segment__item--active {
  background: #fff;
  color: var(--color-primary);
  box-shadow: 0 1px 4px rgba(31, 35, 41, 0.1);
}

/* ---------------- 提示 / 操作 ---------------- */
.alert {
  margin: 18px 0 0;
  padding: 9px 12px;
  border-radius: var(--radius-md);
  font-size: 13px;
}

.alert--error {
  background: #fff1f0;
  color: var(--color-danger);
}

.form__actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 22px;
  padding-top: 18px;
  border-top: 1px solid var(--color-border);
}

.btn {
  height: 42px;
  padding: 0 24px;
  border-radius: 999px;
  font-size: 14px;
  font-weight: 600;
  transition: all 0.15s ease;
}

.btn--primary {
  background: var(--color-primary);
  color: #fff;
}

.btn--primary:not(:disabled):hover {
  background: var(--color-primary-dark);
}

.btn--ghost {
  background: #f2f3f5;
  color: var(--color-text-2);
}

.btn--ghost:not(:disabled):hover {
  background: #e8eaed;
}

.btn:disabled {
  opacity: 0.5;
}

/* 窄屏：左栏收成一行，头像和说明靠左，不再居中占满 */
@media (max-width: 720px) {
  .panel {
    padding: 18px;
  }

  .form__body {
    grid-template-columns: minmax(0, 1fr);
    gap: 24px;
  }

  .side {
    align-items: flex-start;
    text-align: left;
  }

  .avatar {
    width: 72px;
    height: 72px;
    font-size: 26px;
  }
}
</style>
