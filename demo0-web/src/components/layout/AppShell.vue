<script setup lang="ts">
import AppTopbar from './AppTopbar.vue'
import { useToastStore } from '@/stores/toast'

defineProps<{
  searchPlaceholder?: string
}>()

const toast = useToastStore()

function scrollTop() {
  window.scrollTo({ top: 0, behavior: 'smooth' })
}
</script>

<template>
  <AppTopbar />

  <div class="wrap">
    <main class="main">
      <slot name="main">
        <slot />
      </slot>
    </main>
    <aside class="aside">
      <slot name="aside" />
    </aside>
  </div>

  <footer class="foot">
    <div>
      <RouterLink to="/login">关于 Quanta</RouterLink>
      <a href="#" @click.prevent="toast.push('社区规范文档将于正式上线前补充')">社区规范</a>
      <RouterLink to="/verify">校友认证</RouterLink>
      <a href="#" @click.prevent="toast.push('意见反馈请发帖并标记 #社区建议')">意见反馈</a>
    </div>
    <div class="foot__icp">© 2026 Quanta 校友社区</div>
  </footer>

  <div class="float-bar">
    <button type="button" title="小程序 / App" @click="toast.push('微信搜索「Quanta 校友社区」即可进入小程序端')">
      <svg class="i" viewBox="0 0 24 24">
        <rect x="7" y="2" width="10" height="20" rx="2" />
        <path d="M12 18h.01" />
      </svg>
    </button>
    <button type="button" title="意见反馈" @click="toast.push('感谢反馈，可在发布页提交社区建议')">
      <svg class="i" viewBox="0 0 24 24">
        <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
      </svg>
    </button>
    <button type="button" title="回到顶部" @click="scrollTop">
      <svg class="i" viewBox="0 0 24 24"><path d="m18 15-6-6-6 6" /></svg>
    </button>
  </div>
</template>
