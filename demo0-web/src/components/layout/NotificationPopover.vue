<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { useRoute } from 'vue-router'
import { extractPageList, notificationApi } from '@/api'
import { isBackendError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'
import type { NotificationVO } from '@/types/models'
import { formatRelativeTime } from '@/utils/format'
import { notificationTarget, positiveId } from '@/utils/notificationTarget'

const auth = useAuthStore()
const route = useRoute()
const panelId = useId()
const anchor = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
const panel = ref<HTMLElement | null>(null)
const hovered = ref(false)
const pinned = ref(false)
const open = computed(() => hovered.value || pinned.value)
const sessionToken = computed(() => auth.isLoggedIn ? auth.token : '')
const label = computed(() => auth.unreadCount ? `消息通知，${auth.unreadCount} 条未读` : '消息通知')
const items = ref<NotificationVO[]>([])
const loading = ref(false)
const failed = ref(false)
const expired = ref(false)
let latestRequest = 0

const listUrl = '/notifications'
const loginUrl = { path: '/login', query: { redirect: listUrl } }

function noticeLink(item: NotificationVO) {
  const actorId = positiveId(item.actorUserId)
  if (item.type === 'USER_FOLLOW' && actorId) return `/user/${actorId}`
  return notificationTarget(item) ?? listUrl
}

function close() {
  hovered.value = false
  pinned.value = false
}

function toggle() {
  if (pinned.value) close()
  else pinned.value = true
}

function enter(event: PointerEvent) {
  if (event.pointerType === 'mouse') hovered.value = true
}

function leave(event: PointerEvent) {
  if (event.pointerType !== 'mouse') return
  if (panel.value?.contains(document.activeElement)) pinned.value = true
  hovered.value = false
}

function outsidePointer(event: PointerEvent) {
  if (open.value && event.target instanceof Node && !anchor.value?.contains(event.target)) close()
}

function onKeydown(event: KeyboardEvent) {
  if (!open.value || event.key !== 'Escape' || event.defaultPrevented) return
  const hasFocus = anchor.value?.contains(document.activeElement)
  close()
  if (hasFocus) {
    event.preventDefault()
    trigger.value?.focus()
  }
}

function focusLeft(event: FocusEvent) {
  if (!(event.relatedTarget instanceof Node) || !anchor.value?.contains(event.relatedTarget)) close()
}

async function loadRecent() {
  const token = sessionToken.value
  if (!open.value || !token || expired.value) return
  const request = ++latestRequest
  loading.value = true
  failed.value = false
  const isCurrent = () => request === latestRequest && token === sessionToken.value && open.value
  try {
    const page = await notificationApi.list({ page: 1, pageSize: 4 })
    if (isCurrent()) items.value = extractPageList(page).slice(0, 4)
  } catch (error) {
    if (!isCurrent()) return
    if (isBackendError(error) && error.code === 401) {
      items.value = []
      expired.value = true
    } else {
      failed.value = true
    }
  } finally {
    if (isCurrent()) loading.value = false
  }
}

watch([open, sessionToken, () => auth.unreadCount], ([isOpen, token], [, previousToken]) => {
  if (!isOpen || token !== previousToken) {
    latestRequest += 1
    items.value = []
    loading.value = false
    failed.value = false
    expired.value = false
  }
  if (isOpen) void loadRecent()
})
watch(() => route.fullPath, close)

onMounted(() => {
  document.addEventListener('pointerdown', outsidePointer)
  window.addEventListener('keydown', onKeydown)
})
onBeforeUnmount(() => {
  latestRequest += 1
  document.removeEventListener('pointerdown', outsidePointer)
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <div ref="anchor" class="notification-anchor"
    @pointerenter="enter" @pointerleave="leave" @focusout="focusLeft">
    <button
      ref="trigger" class="icon-btn notification-trigger" type="button"
      :aria-label="label" :aria-expanded="open" :aria-controls="panelId"
      @click="toggle"
    >
      <svg class="i" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
        <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
      </svg>
      <span v-if="auth.unreadCount" class="icon-btn__dot" aria-hidden="true">
        {{ auth.unreadCount > 99 ? '99+' : auth.unreadCount }}
      </span>
    </button>

    <div v-show="open" class="notification-flyout">
      <section :id="panelId" ref="panel" class="notification-panel" :aria-labelledby="panelId + '-title'">
        <h2 :id="panelId + '-title'" class="notification-title">消息通知</h2>
        <p v-if="!sessionToken || expired" class="notification-state">
          {{ expired ? '登录已失效，请重新登录。' : '登录后查看站内消息。' }}
        </p>
        <template v-else>
          <p v-if="loading && !items.length" class="notification-state" role="status">消息加载中…</p>
          <p v-if="failed" class="notification-state" role="status">
            消息加载失败 <button class="notification-retry" type="button" @click="loadRecent">重试</button>
          </p>
          <p v-if="!loading && !failed && !items.length" class="notification-state">暂无消息</p>
          <ul v-if="items.length" class="notification-list">
            <li v-for="item in items" :key="item.id">
              <RouterLink class="notification-row" :to="noticeLink(item)" @click="close">
                <span class="notification-dot" :class="{ unread: item.isRead === 0 }" aria-hidden="true"></span>
                <span class="notification-text">
                  <span v-if="item.isRead === 0" class="notification-sr">未读：</span>
                  <strong v-if="item.actorName">{{ item.actorName }}</strong>
                  {{ item.content || item.typeDesc || '站内消息' }}
                </span>
                <span v-if="item.createTime" class="notification-time">{{ formatRelativeTime(item.createTime) }}</span>
              </RouterLink>
            </li>
          </ul>
        </template>
        <RouterLink class="notification-footer" :to="!sessionToken || expired ? loginUrl : listUrl" @click="close">
          {{ !sessionToken ? '前往登录' : expired ? '重新登录' : '查看全部消息' }}
          <span aria-hidden="true">›</span>
        </RouterLink>
      </section>
    </div>
  </div>
</template>

<style scoped>
.notification-anchor {
  position: relative;
  display: inline-flex;
}
.notification-trigger[aria-expanded='true'] {
  background: var(--surface-hover);
  color: var(--ink);
}
.notification-flyout {
  position: absolute;
  inset-block-start: 100%;
  inset-inline-end: -8px;
  z-index: 1;
  width: min(296px, calc(100vw - 24px));
  padding-block-start: 8px;
}
.notification-panel {
  max-height: calc(100dvh - 68px);
  overflow: auto;
  overscroll-behavior: contain;
  border: 1px solid var(--line-input);
  border-radius: 10px;
  background: var(--surface);
  box-shadow: 0 12px 28px rgba(10, 14, 22, 0.22);
}
.notification-title {
  padding: 9px 13px 8px;
  border-bottom: 1px solid var(--line);
  font-size: 13px;
  font-weight: 650;
}
.notification-state {
  padding: 14px 13px;
  font-size: 12px;
  color: var(--ink-3);
}
.notification-list {
  padding: 3px 0;
  list-style: none;
}
.notification-row {
  display: grid;
  grid-template-columns: 6px minmax(0, 1fr) auto;
  align-items: start;
  gap: 8px;
  padding: 8px 13px;
  font-size: 12px;
  line-height: 1.55;
}
.notification-row:hover,
.notification-footer:hover {
  background: var(--surface-hover);
}
.notification-dot {
  width: 5px;
  height: 5px;
  margin-block-start: 7px;
  border-radius: 50%;
}
.notification-dot.unread {
  background: var(--brand);
}
.notification-text {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  overflow-wrap: anywhere;
}
.notification-text strong {
  margin-inline-end: 3px;
  font-weight: 650;
}
.notification-time {
  color: var(--ink-3);
  font-size: 11px;
  white-space: nowrap;
}
.notification-footer {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  padding: 8px 12px;
  border-top: 1px solid var(--line);
  color: var(--brand-text);
  font-size: 12px;
  font-weight: 550;
}
.notification-retry {
  margin-inline-start: 5px;
  color: var(--brand-text);
  text-decoration: underline;
}
.notification-anchor :focus-visible {
  outline: 2px solid var(--brand-text);
  outline-offset: -2px;
}
.notification-sr {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}
</style>
