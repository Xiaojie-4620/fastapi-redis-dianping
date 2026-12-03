<script setup lang="ts">
/**
 * 个人中心（顶部导航「个人中心」对应的整页内容）
 *
 * 页内两件事，用 Tab 切换：
 *   修改个人信息   —— 表单组件 ProfileEditForm，对接 PUT /api/user/me
 *   发布探店笔记   —— 表单组件 NotePublishForm，目前只有前端 UI
 *
 * 这个组件自己不处理业务，只负责「切 Tab + 把子组件的事件往上抛」，
 * 真正的状态更新和提示统一放在 App.vue —— 和 LoginView 的处理方式一致。
 */
import { ref } from 'vue'
import ProfileEditForm from './ProfileEditForm.vue'
import NotePublishForm from './NotePublishForm.vue'
import type { AuthUser } from '@/api/auth'

const emit = defineEmits<{
  /** 资料保存成功，带上后端返回的最新用户 */
  saved: [AuthUser]
  /** 探店笔记发布成功，带上新笔记 id */
  published: [number]
  /** 点「返回」：退出个人中心，回到点头像之前那一页（由 App.vue 决定回哪） */
  back: []
}>()

type TabKey = 'profile' | 'note'

const TABS: { key: TabKey; label: string; desc: string }[] = [
  { key: 'profile', label: '修改个人信息', desc: '昵称、头像、性别、生日、签名' },
  { key: 'note', label: '发布探店笔记', desc: '选店铺、配图，写探店记录' }
]

const activeTab = ref<TabKey>('profile')

function handleSaved(user: AuthUser) {
  emit('saved', user)
}

function handlePublished(id: number) {
  emit('published', id)
}
</script>

<template>
  <section class="profile">
    <!-- 个人中心不在顶部导航里了（只能点头像进来），所以这里要有个明确的出口。
         返回哪一页由 App.vue 管：它记着「点头像之前在哪」—— 从达人探店进来就退回达人探店。 -->
    <button type="button" class="back" @click="emit('back')">
      <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
        <path
          d="M15 5l-7 7 7 7"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
      </svg>
      返回
    </button>

    <nav class="profile-tabs" aria-label="个人中心功能">
      <button
        v-for="tab in TABS"
        :key="tab.key"
        type="button"
        class="profile-tabs__item"
        :class="{ 'profile-tabs__item--active': activeTab === tab.key }"
        :aria-current="activeTab === tab.key"
        @click="activeTab = tab.key"
      >
        <strong>{{ tab.label }}</strong>
        <span>{{ tab.desc }}</span>
      </button>
    </nav>

    <ProfileEditForm v-if="activeTab === 'profile'" @saved="handleSaved" />
    <NotePublishForm v-else @published="handlePublished" />
  </section>
</template>

<style scoped>
.back {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-bottom: 14px;
  padding: 6px 14px;
  border-radius: 999px;
  background: var(--color-card);
  color: var(--color-text-2);
  font-size: 13px;
  font-weight: 600;
  box-shadow: var(--shadow-card);
  transition: all 0.15s ease;
}

.back:hover {
  color: var(--color-primary);
}

.profile-tabs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 18px;
}

.profile-tabs__item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 14px 18px;
  border: 1px solid transparent;
  border-radius: var(--radius-lg);
  background: var(--color-card);
  text-align: left;
  box-shadow: var(--shadow-card);
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.profile-tabs__item strong {
  color: var(--color-text);
  font-size: 14px;
  font-weight: 700;
}

.profile-tabs__item span {
  color: var(--color-text-3);
  font-size: 12px;
}

.profile-tabs__item:hover {
  border-color: var(--color-border);
}

.profile-tabs__item--active {
  border-color: var(--color-primary);
  box-shadow: 0 4px 14px rgba(255, 106, 0, 0.14);
}

.profile-tabs__item--active strong {
  color: var(--color-primary);
}

@media (max-width: 720px) {
  .profile-tabs {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
