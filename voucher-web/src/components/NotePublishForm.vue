<script setup lang="ts">
/**
 * 个人中心 · 发布探店笔记
 *
 * 数据落 tb_blog。校验常量统一从 types/note.ts 取，免得「表单限制」和「列宽」
 * 各写一个数、以后改了一个忘了另一个：
 *   1. **必须选一家店** —— tb_blog.shop_id 是 NOT NULL，且库里没有 shop_name 列，
 *      只能从 tb_shop 里选 id（数据来自 GET /api/shop/list）。
 *   2. **配图最多 9 张、至少 1 张** —— 列注释写死「最多 9 张」，images 又是 NOT NULL。
 *   3. 标题 / 正文的长度上限直接取列宽（255 / 2048）。
 *
 * 图片走「先上传、再提交」两步：
 *     选图 -> POST /api/blog/upload 逐张上传 -> 拿到 URL 收集起来
 *          -> 最后 POST /api/blog，body 里 images 是 URL 数组
 * 这样发布接口的契约完全不用改，而且每张图有自己的上传状态，失败可以单独重试。
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { fetchShopList, fetchShopTypes, publishNote, uploadNoteImage } from '@/api/note'
import {
  NOTE_CONTENT_MAX,
  NOTE_IMAGE_EXT,
  NOTE_IMAGE_MAX,
  NOTE_IMAGE_MAX_BYTES,
  NOTE_TITLE_MAX
} from '@/types/note'
import type { ShopItem, ShopTypeItem } from '@/types/note'

const emit = defineEmits<{ published: [number] }>()

// ------------------------------ 店铺选择 ------------------------------
const shopTypes = ref<ShopTypeItem[]>([])
const shops = ref<ShopItem[]>([])
const shopsLoading = ref(false)
const shopsError = ref('')
/** 0 表示「全部类型」 */
const activeTypeId = ref(0)
const keyword = ref('')
const selectedShopId = ref(0)

const selectedShop = computed(
  () => shops.value.find((shop) => shop.id === selectedShopId.value) ?? null
)

const visibleShops = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return shops.value.filter((shop) => {
    if (activeTypeId.value && shop.typeId !== activeTypeId.value) return false
    if (kw && !shop.name.toLowerCase().includes(kw)) return false
    return true
  })
})

async function loadShops() {
  shopsLoading.value = true
  shopsError.value = ''
  try {
    // 两个接口并发，省一次串行等待
    const [types, list] = await Promise.all([fetchShopTypes(), fetchShopList()])
    shopTypes.value = types ?? []
    shops.value = list ?? []
  } catch (err) {
    shopsError.value = err instanceof Error && err.message ? err.message : '店铺列表加载失败'
  } finally {
    shopsLoading.value = false
  }
}

onMounted(loadShops)

// ------------------------------ 配图（上传）-----------------------------
/**
 * 一张「已选中」的图。注意它和 images 的区别 ——
 * picked 是用户选的所有图（含上传中、上传失败的），images 只放上传成功的。
 * 分开维护才能回答「现在能不能提交」「哪一张失败了」。
 */
interface PickedImage {
  key: string
  file: File
  /** 本地预览地址（blob:）。从选中一直用到这张图被移除 */
  preview: string
  /** 上传成功后的服务端地址；null 表示还没传完 */
  url: string | null
  /** 上传失败的原因 */
  error: string
}

const picked = ref<PickedImage[]>([])
const dragOver = ref(false)

/** 提交用的地址数组：按用户选择的顺序，只取上传成功的 */
const images = computed(() =>
  picked.value.map((item) => item.url).filter((url): url is string => Boolean(url))
)
const uploadingCount = computed(() => picked.value.filter((i) => !i.url && !i.error).length)
const failedCount = computed(() => picked.value.filter((i) => i.error).length)
const full = computed(() => picked.value.length >= NOTE_IMAGE_MAX)

const title = ref('')
const content = ref('')
const error = ref('')
const submitting = ref(false)

/**
 * 释放所有 blob 预览地址。
 *
 * 每个 URL.createObjectURL 都会让浏览器一直持有那份文件数据，
 * 不 revoke 的话「选图 → 删除」反复几次、或者来回切导航，内存就会持续涨上去。
 */
function revokeAll() {
  picked.value.forEach((item) => URL.revokeObjectURL(item.preview))
}

onUnmounted(revokeAll)

function extOf(name: string) {
  const dot = name.lastIndexOf('.')
  return dot === -1 ? '' : name.slice(dot).toLowerCase()
}

function addFiles(files: File[]) {
  error.value = ''

  const room = NOTE_IMAGE_MAX - picked.value.length
  if (room <= 0) {
    error.value = `最多 ${NOTE_IMAGE_MAX} 张图`
    return
  }

  let list = files
  if (list.length > room) {
    error.value = `最多 ${NOTE_IMAGE_MAX} 张，多出来的 ${list.length - room} 张已忽略`
    list = list.slice(0, room)
  }

  for (const file of list) {
    // 前端先挡一道，为的是即时反馈；真正的把关在后端（后端的扩展名/大小校验才算数）
    if (!NOTE_IMAGE_EXT.includes(extOf(file.name))) {
      error.value = `${file.name} 不是支持的图片格式`
      continue
    }
    if (file.size > NOTE_IMAGE_MAX_BYTES) {
      error.value = `${file.name} 超过 ${NOTE_IMAGE_MAX_BYTES / 1024 / 1024}MB`
      continue
    }

    const item: PickedImage = {
      key: `${file.name}-${file.size}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      file,
      // 本地立刻生成预览，不用等网络往返：选完马上看得见，
      // 万一上传失败，用户也还知道自己选的是哪张
      preview: URL.createObjectURL(file),
      url: null,
      error: ''
    }
    picked.value.push(item)
    void uploadOne(item)
  }
}

async function uploadOne(pickedItem: PickedImage) {
  // ⚠️ 必须从 picked.value 里**重新取一次**再改，不能直接改传进来的这个对象。
  //
  // 原因：picked 是 ref([])，往里 push 的原始对象被存了下来；而我们手里的
  // pickedItem 仍然是那个**原始引用**。直接 pickedItem.url = xxx 不会触发 Vue 的
  // 响应式（写入没经过 reactive 代理的 set trap），结果是：缩略图上的「上传中」
  // 永远不会消失，上传失败也显示不出来。
  // 从数组里取出来的那个才是代理对象，改它才会更新界面。
  const item = picked.value.find((i) => i.key === pickedItem.key)
  if (!item) return

  item.error = ''
  try {
    const { url } = await uploadNoteImage(item.file)
    item.url = url
  } catch (err) {
    item.error = err instanceof Error && err.message ? err.message : '上传失败'
  }
}

/** 失败的那张单独重试，不动其它已经传好的图 */
function retryUpload(item: PickedImage) {
  void uploadOne(item)
}

function removeImage(item: PickedImage) {
  URL.revokeObjectURL(item.preview)
  picked.value = picked.value.filter((i) => i !== item)
}

function onFilesChange(e: Event) {
  const input = e.target as HTMLInputElement
  addFiles(Array.from(input.files ?? []))
  // ⚠️ 必须清空，否则「删掉之后再选同一个文件」不会触发 change
  //    （浏览器认为 input 的值没变），用户会觉得点了没反应
  input.value = ''
}

function onDrop(e: DragEvent) {
  dragOver.value = false
  addFiles(Array.from(e.dataTransfer?.files ?? []))
}

function resetForm() {
  revokeAll()
  picked.value = []
  title.value = ''
  content.value = ''
  error.value = ''
  dragOver.value = false
}

async function submit() {
  error.value = ''

  if (!selectedShopId.value) {
    error.value = '先选一家店 —— tb_blog.shop_id 是必填的'
    return
  }
  if (!title.value.trim()) {
    error.value = '先给笔记起个标题'
    return
  }
  if (!content.value.trim()) {
    error.value = '正文还是空的，写点什么吧'
    return
  }
  // 上传是异步的，用户很可能没等传完就点发布 —— 这三道守卫就是为这个
  if (uploadingCount.value > 0) {
    error.value = `还有 ${uploadingCount.value} 张图在上传中，稍等一下`
    return
  }
  if (failedCount.value > 0) {
    error.value = `有 ${failedCount.value} 张图没传上去，重试或删掉它们`
    return
  }
  if (images.value.length === 0) {
    error.value = '至少配 1 张图 —— tb_blog.images 是 NOT NULL'
    return
  }

  submitting.value = true
  try {
    // 契约上返回 { id }，但这里兜一下 data 为空的情况：
    // 直接解构 null 会抛 TypeError，用户看到「发布失败」——可笔记其实已经存进库了
    const result = await publishNote({
      shopId: selectedShopId.value,
      shopName: selectedShop.value?.name ?? '',
      title: title.value.trim(),
      content: content.value.trim(),
      images: images.value
    })
    emit('published', result?.id ?? 0)
    resetForm()
  } catch (err) {
    error.value = err instanceof Error && err.message ? err.message : '发布失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <section class="panel">
    <header class="panel__head">
      <h2>发布探店笔记</h2>
      <p>选一家店，传几张图，写下你的探店记录。</p>
    </header>

    <form class="form" novalidate @submit.prevent="submit">
      <!-- ① 店铺选择器：tb_blog 只存 shop_id，必须先选店 -->
      <div class="field">
        <span class="field__head">
          <span class="field__label">选择店铺</span>
          <span class="field__count">{{ visibleShops.length }} 家可选项</span>
        </span>

        <div class="picker">
          <div class="picker__bar">
            <input v-model="keyword" type="text" placeholder="搜索店铺名称" />
            <select v-model.number="activeTypeId" aria-label="店铺类型">
              <option :value="0">全部类型</option>
              <option v-for="type in shopTypes" :key="type.id" :value="type.id">
                {{ type.name }}
              </option>
            </select>
          </div>

          <p v-if="shopsLoading" class="picker__state">正在加载店铺…</p>

          <div v-else-if="shopsError" class="picker__state picker__state--error">
            <p>{{ shopsError }}</p>
            <p class="picker__hint">
              发布表单依赖 <code>GET /api/shop/list</code> 和 <code>GET /api/shop/types</code>
              两个接口（表：tb_shop / tb_shop_type）。
            </p>
            <button type="button" class="btn btn--ghost btn--sm" @click="loadShops">重新加载</button>
          </div>

          <p v-else-if="visibleShops.length === 0" class="picker__state">没有匹配的店铺</p>

          <ul v-else class="picker__list">
            <li v-for="shop in visibleShops" :key="shop.id">
              <button
                type="button"
                class="shop"
                :class="{ 'shop--active': shop.id === selectedShopId }"
                @click="selectedShopId = shop.id"
              >
                <strong>{{ shop.name }}</strong>
                <span class="shop__meta">
                  <template v-if="shop.area">{{ shop.area }}</template>
                  <template v-if="shop.score"> · {{ (shop.score / 10).toFixed(1) }} 分</template>
                  <template v-if="shop.avgPrice"> · 人均 {{ shop.avgPrice }} 元</template>
                </span>
              </button>
            </li>
          </ul>
        </div>

        <p v-if="selectedShop" class="picker__picked">
          已选择：<strong>{{ selectedShop.name }}</strong>
          <span class="muted">（shopId = {{ selectedShop.id }}）</span>
        </p>
      </div>

      <!-- ② 标题 -->
      <label class="field">
        <span class="field__head">
          <span class="field__label">标题</span>
          <span class="field__count">{{ title.length }}/{{ NOTE_TITLE_MAX }}</span>
        </span>
        <input
          v-model="title"
          type="text"
          :maxlength="NOTE_TITLE_MAX"
          placeholder="一句话总结这家店"
        />
      </label>

      <!-- ③ 正文 -->
      <label class="field">
        <span class="field__head">
          <span class="field__label">正文</span>
          <span class="field__count">{{ content.length }}/{{ NOTE_CONTENT_MAX }}</span>
        </span>
        <textarea
          v-model="content"
          rows="6"
          :maxlength="NOTE_CONTENT_MAX"
          placeholder="环境、口味、人均、推荐菜……"
        ></textarea>
      </label>

      <!-- ④ 配图：选择即上传 -->
      <div class="field">
        <span class="field__head">
          <span class="field__label">配图</span>
          <span class="field__count" :class="{ 'field__count--warn': full }">
            {{ picked.length }}/{{ NOTE_IMAGE_MAX }} 张
            <template v-if="uploadingCount"> · {{ uploadingCount }} 张上传中</template>
            <template v-else-if="failedCount"> · {{ failedCount }} 张失败</template>
          </span>
        </span>

        <!--
          用 <label> 包住 file input：点击是浏览器的原生行为，不需要 JS 去调 input.click()。
          如果自己写 @click="input.click()"，那个程序化 click 会冒泡回容器，
          再次触发容器自己 —— 无限递归。
        -->
        <label
          class="drop"
          :class="{ 'drop--over': dragOver, 'drop--full': full }"
          @dragover.prevent
          @dragenter.prevent="dragOver = !full"
          @dragleave.prevent="dragOver = false"
          @drop.prevent="onDrop"
        >
          <input
            class="drop__input"
            type="file"
            accept="image/*"
            multiple
            :disabled="full"
            @change="onFilesChange"
          />
          <span class="drop__plus" aria-hidden="true">＋</span>
          <span class="drop__title">
            {{ full ? `已经有 ${NOTE_IMAGE_MAX} 张了` : '点击选择图片，或把图片拖到这里' }}
          </span>
          <span class="drop__hint">
            jpg / png / gif / bmp / webp，单张不超过
            {{ NOTE_IMAGE_MAX_BYTES / 1024 / 1024 }}MB，最多 {{ NOTE_IMAGE_MAX }} 张
          </span>
        </label>

        <!-- 缩略图：每张图有自己的上传状态，失败可以单独重试 -->
        <ul v-if="picked.length" class="thumbs">
          <li
            v-for="item in picked"
            :key="item.key"
            class="thumb"
            :class="{ 'thumb--error': item.error, 'thumb--pending': !item.url && !item.error }"
          >
            <img :src="item.preview" :alt="item.file.name" />

            <span v-if="!item.url && !item.error" class="thumb__badge">上传中…</span>
            <span v-else-if="item.error" class="thumb__badge thumb__badge--error" :title="item.error">
              失败
            </span>

            <button
              type="button"
              class="thumb__remove"
              :title="`移除 ${item.file.name}`"
              @click="removeImage(item)"
            >
              ×
            </button>

            <button
              v-if="item.error"
              type="button"
              class="thumb__retry"
              @click="retryUpload(item)"
            >
              重试
            </button>
          </li>
        </ul>
      </div>

      <p v-if="error" class="alert alert--error">{{ error }}</p>

      <footer class="form__actions">
        <button type="button" class="btn btn--ghost" @click="resetForm">清空</button>
        <button type="submit" class="btn btn--primary" :disabled="submitting">
          {{ submitting ? '发布中…' : '发布笔记' }}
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

.form {
  display: flex;
  flex-direction: column;
  gap: 18px;
  margin-top: 22px;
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

.field__count--warn {
  color: var(--color-danger);
  font-weight: 600;
}

.field > input,
.field > textarea {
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

.field > input {
  height: 42px;
  padding: 0 12px;
}

.field > input::placeholder,
.field > textarea::placeholder {
  color: #b8bcc2;
}

.field > input:focus,
.field > textarea:focus {
  border-color: var(--color-primary);
  background: #fff;
}

.field > textarea {
  resize: vertical;
  line-height: 1.6;
}

/* ---------------- 店铺选择器 ---------------- */
.picker {
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: #fbfbfc;
  overflow: hidden;
}

.picker__bar {
  display: flex;
  gap: 8px;
  padding: 10px;
  border-bottom: 1px solid var(--color-border);
}

.picker__bar input,
.picker__bar select {
  height: 38px;
  padding: 0 10px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: #fff;
  color: var(--color-text);
  font-family: inherit;
  font-size: 13px;
  outline: none;
}

.picker__bar input {
  flex: 1;
  min-width: 0;
}

.picker__bar select {
  flex: 0 0 132px;
}

.picker__bar input:focus,
.picker__bar select:focus {
  border-color: var(--color-primary);
}

.picker__list {
  max-height: 208px;
  overflow-y: auto;
  padding: 6px;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 6px;
}

.shop {
  display: block;
  width: 100%;
  padding: 8px 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  background: #fff;
  text-align: left;
  transition: all 0.15s ease;
}

.shop:hover {
  border-color: var(--color-border);
}

.shop--active {
  border-color: var(--color-primary);
  background: #fff7f0;
}

.shop strong {
  display: block;
  overflow: hidden;
  color: var(--color-text);
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.shop--active strong {
  color: var(--color-primary);
}

.shop__meta {
  display: block;
  margin-top: 2px;
  overflow: hidden;
  color: var(--color-text-3);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.picker__state {
  margin: 0;
  padding: 20px 12px;
  color: var(--color-text-2);
  font-size: 13px;
  text-align: center;
}

.picker__state--error {
  color: var(--color-danger);
}

.picker__hint {
  margin: 6px 0 10px;
  color: var(--color-text-3);
  font-size: 12px;
  line-height: 1.6;
}

.picker__hint code {
  padding: 1px 5px;
  border-radius: 4px;
  background: #f2f3f5;
  color: var(--color-text-2);
  font-size: 12px;
}

.picker__picked {
  margin: 8px 0 0;
  color: var(--color-text-2);
  font-size: 13px;
}

.picker__picked strong {
  color: var(--color-primary);
}

/* ---------------- 上传区 ---------------- */
.drop {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 22px 16px;
  border: 1px dashed var(--color-border);
  border-radius: var(--radius-md);
  background: #fbfbfc;
  text-align: center;
  cursor: pointer;
  transition: all 0.15s ease;
}

.drop:hover,
.drop:focus-within {
  border-color: var(--color-primary);
  background: #fffaf6;
}

.drop--over {
  border-color: var(--color-primary);
  background: #fff2e8;
}

.drop--full {
  cursor: not-allowed;
  opacity: 0.6;
}

/* 视觉上隐藏，但保留可点击/可聚焦（label 会激活它）*/
.drop__input {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
  border: 0;
}

.drop__plus {
  color: var(--color-primary);
  font-size: 22px;
  font-weight: 600;
  line-height: 1;
}

.drop__title {
  color: var(--color-text-2);
  font-size: 13px;
  font-weight: 600;
}

.drop__hint {
  color: var(--color-text-3);
  font-size: 12px;
}

.thumbs {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(92px, 1fr));
  gap: 10px;
  margin-top: 12px;
}

.thumb {
  position: relative;
  aspect-ratio: 1;
  overflow: hidden;
  border-radius: var(--radius-md);
  background: #f2f3f5;
}

.thumb img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.thumb--pending img {
  opacity: 0.45;
}

.thumb--error img {
  opacity: 0.35;
  filter: grayscale(1);
}

.thumb__badge {
  position: absolute;
  left: 6px;
  bottom: 6px;
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.6);
  color: #fff;
  font-size: 11px;
}

.thumb__badge--error {
  background: var(--color-danger);
}

.thumb__remove {
  position: absolute;
  top: 4px;
  right: 4px;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.55);
  color: #fff;
  font-size: 14px;
  line-height: 1;
  transition: background 0.15s ease;
}

.thumb__remove:hover {
  background: var(--color-danger);
}

.thumb__retry {
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  padding: 4px 12px;
  border-radius: 999px;
  background: #fff;
  color: var(--color-danger);
  font-size: 12px;
  font-weight: 600;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
}

/* ---------------- 操作 ---------------- */
.form__actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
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

.btn--sm {
  height: 34px;
  padding: 0 16px;
  font-size: 13px;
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

.muted {
  color: var(--color-text-3);
  font-size: 12px;
}

@media (max-width: 720px) {
  .panel {
    padding: 18px;
  }

  .picker__bar {
    flex-wrap: wrap;
  }

  .picker__bar select {
    flex: 1;
  }
}
</style>
