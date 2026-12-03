<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import NotificationPopover from './NotificationPopover.vue'
import { useThemeStore } from '@/stores/theme'
import { useAuthStore } from '@/stores/auth'
import { markBrokenMedia, resolveAvatarUrl } from '@/utils/media'

const route = useRoute()
const router = useRouter()
const theme = useThemeStore()
const auth = useAuthStore()

const keyword = ref<string>(typeof route.query.q === 'string' ? route.query.q : '')
const inputRef = ref<HTMLInputElement | null>(null)

watch(
  () => route.query.q,
  (val) => {
    if (typeof val === 'string') keyword.value = val
  }
)

const placeholder = computed(() => {
  const map: Record<string, string> = {
    home: '搜索帖子、问答或校友',
    qa: '搜索问题、回答或话题',
    life: '搜索母校近况、约局或动态',
    topics: '搜索话题或标签',
    hot: '搜索热榜帖子或校友',
  }
  return map[String(route.name || 'home')] || '搜索帖子、问答或校友'
})

const navItems = [
  { name: 'home', label: '首页', to: '/' },
  { name: 'qa', label: '问答', to: '/qa' },
  { name: 'life', label: '生活', to: '/life' },
  { name: 'topics', label: '话题', to: '/topics' },
  { name: 'hot', label: '热榜', to: '/hot' },
]

function isNavActive(name: string) {
  if (route.name === 'detail' && name === 'qa') return true
  return route.name === name
}

function submitSearch(enableAi = false) {
  const q = keyword.value.trim()
  router.push({
    path: '/search',
    query: {
      ...(q ? { q } : {}),
      ...(enableAi ? { ai: '1' } : {}),
    },
  })
}

function onGlobalKeydown(e: KeyboardEvent) {
  if (e.key === '/' && document.activeElement?.tagName !== 'INPUT' && document.activeElement?.tagName !== 'TEXTAREA') {
    e.preventDefault()
    inputRef.value?.focus()
  }
}

onMounted(() => window.addEventListener('keydown', onGlobalKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onGlobalKeydown))
</script>

<template>
  <header class="topbar">
    <div class="topbar__in">
      <RouterLink class="brand" to="/">
        <span class="brand__logo"><img src="/assets/quanta-mark-ref.png" alt="Quanta" /></span>
        <span class="brand__name">Quanta</span>
        <span class="brand__sep"></span>
        <span class="brand__sub">校友社区</span>
      </RouterLink>

      <nav class="nav" aria-label="主导航">
        <RouterLink
          v-for="item in navItems"
          :key="item.name"
          :to="item.to"
          :class="{ on: isNavActive(item.name) }"
        >
          {{ item.label }}
        </RouterLink>
      </nav>

      <div class="top-right">
        <form class="search" @submit.prevent="submitSearch(false)">
          <svg class="i" viewBox="0 0 24 24">
            <circle cx="11" cy="11" r="7" />
            <path d="m20 20-3.5-3.5" />
          </svg>
          <input
            ref="inputRef"
            v-model="keyword"
            class="search__input"
            type="text"
            :placeholder="placeholder"
            aria-label="站内搜索"
          />
          <button
            class="search__ai"
            type="button"
            title="Quanta AI 社区检索"
            @click="submitSearch(true)"
          >
            AI
          </button>
        </form>

        <RouterLink class="btn-cta" to="/publish">
          <svg class="i" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14" /></svg>
          发布
        </RouterLink>

        <button
          class="icon-btn"
          type="button"
          :title="theme.mode === 'dark' ? '切换浅色' : '切换深色'"
          @click="theme.toggle"
        >
          <svg v-if="theme.mode === 'light'" class="i" viewBox="0 0 24 24">
            <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
          </svg>
          <svg v-else class="i" viewBox="0 0 24 24">
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
          </svg>
        </button>

        <NotificationPopover />

        <RouterLink
          v-if="auth.isLoggedIn"
          to="/profile"
          :title="`${auth.displayUser.nickName} · 个人主页`"
        >
          <img
            class="av av28"
            :src="resolveAvatarUrl(auth.displayUser.avatarUrl)"
            :alt="auth.displayUser.nickName"
            @error="markBrokenMedia(auth.displayUser.avatarUrl)"
          />
        </RouterLink>
        <RouterLink v-else class="btn-ghost" to="/login">登录</RouterLink>
      </div>
    </div>
  </header>
</template>
