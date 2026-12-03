<script setup lang="ts">
import { useToastStore } from '@/stores/toast'

const toast = useToastStore()
</script>

<template>
  <Teleport to="body">
    <div class="toast-host" aria-live="polite">
      <div
        v-for="item in toast.items"
        :key="item.id"
        class="toast-item"
        :class="`toast-item--${item.kind}`"
      >
        <span class="toast-dot"></span>
        <span>{{ item.text }}</span>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.toast-host {
  position: fixed;
  top: 72px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 150;
  display: flex;
  flex-direction: column;
  gap: 8px;
  pointer-events: none;
}
.toast-item {
  padding: 9px 16px;
  border-radius: 8px;
  background: var(--surface);
  color: var(--ink);
  border: 1px solid var(--line);
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.14);
  font-size: 13px;
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.toast-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--brand);
}
.toast-item--success .toast-dot {
  background: var(--success);
}
.toast-item--error .toast-dot {
  background: var(--danger);
}
</style>
