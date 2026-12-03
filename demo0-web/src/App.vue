<script setup lang="ts">
import { onMounted, watch } from 'vue'
import { Client } from '@stomp/stompjs'
import { notificationApi } from '@/api'
import { isBackendError } from '@/api/http'
import { RouterView } from 'vue-router'
import ImageLightbox from '@/components/common/ImageLightbox.vue'
import ToastHost from '@/components/common/ToastHost.vue'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'

const auth = useAuthStore()
useThemeStore()

watch(() => auth.isLoggedIn ? auth.token : '', (token, _previous, onCleanup) => {
  auth.unreadCount = 0
  if (!token) return
  let active = true
  let latestRequest = 0
  const endpoint = new URL('/ws', window.location.href)
  endpoint.protocol = endpoint.protocol === 'https:' ? 'wss:' : 'ws:'

  async function refreshUnread() {
    if (!active || auth.token !== token) return
    const sequence = ++latestRequest
    try {
      const counts = await notificationApi.unreadCounts()
      if (active && auth.token === token && sequence === latestRequest) {
        auth.unreadCount = counts.comment + counts.like + counts.follow + counts.audit + counts.other
      }
    } catch (error) {
      if (active && auth.token === token && sequence === latestRequest && isBackendError(error) && error.code === 401) {
        auth.unreadCount = 0
        void client.deactivate()
      }
    }
  }

  const client = new Client({
    brokerURL: endpoint.toString(),
    connectHeaders: { authorization: token },
    reconnectDelay: 5000,
    connectionTimeout: 10000,
    heartbeatIncoming: 0,
    heartbeatOutgoing: 0,
    onConnect: () => {
      if (!active || auth.token !== token) return
      client.subscribe('/user/queue/notifications', () => { void refreshUnread() })
      void refreshUnread()
    },
  })
  const timer = window.setInterval(() => {
    if (document.visibilityState === 'visible') void refreshUnread()
  }, 60000)
  window.addEventListener('focus', refreshUnread)
  client.activate()
  void refreshUnread()
  onCleanup(() => {
    active = false
    window.clearInterval(timer)
    window.removeEventListener('focus', refreshUnread)
    void client.deactivate()
  })
}, { immediate: true })

onMounted(() => {
  auth.hydrateFromServer()
})
</script>

<template>
  <RouterView />
  <ImageLightbox />
  <ToastHost />
</template>
