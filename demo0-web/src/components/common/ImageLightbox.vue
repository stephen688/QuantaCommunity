<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useLightboxStore } from '@/stores/lightbox'

const lb = useLightboxStore()
const dialog = ref<HTMLElement>()
const closeButton = ref<HTMLButtonElement>()
let trigger: HTMLElement | null = null

watch(() => lb.open, async (open) => {
  if (open) {
    trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
    closeButton.value?.focus()
  } else {
    await nextTick()
    if (lb.open) return
    if (trigger?.isConnected) trigger.focus()
    trigger = null
  }
}, { flush: 'post' })

function onKeydown(e: KeyboardEvent) {
  if (!lb.open) return
  if (e.key === 'Tab') {
    const buttons = dialog.value?.querySelectorAll('button')
    const first = buttons?.[0]
    const last = buttons?.[buttons.length - 1]
    if (!dialog.value?.contains(document.activeElement) || (e.shiftKey ? document.activeElement === first : document.activeElement === last)) {
      e.preventDefault()
      const target = e.shiftKey ? last : first
      target?.focus()
    }
  }
  if (e.key === 'Escape') lb.close()
  if (e.key === 'ArrowLeft') lb.step(-1)
  if (e.key === 'ArrowRight') lb.step(1)
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Teleport to="body">
    <div v-if="lb.open" ref="dialog" class="lb-mask" role="dialog" aria-modal="true" aria-label="图片预览" @click.self="lb.close">
      <button ref="closeButton" class="lb-close" type="button" aria-label="关闭预览" @click="lb.close">×</button>
      <button
        v-if="lb.images.length > 1"
        class="lb-nav lb-nav--prev"
        type="button"
        aria-label="上一张"
        @click="lb.step(-1)"
      >
        ‹
      </button>
      <img class="lb-img" :src="lb.images[lb.index]" alt="放大预览" />
      <button
        v-if="lb.images.length > 1"
        class="lb-nav lb-nav--next"
        type="button"
        aria-label="下一张"
        @click="lb.step(1)"
      >
        ›
      </button>
      <div v-if="lb.images.length > 1" class="lb-counter">
        {{ lb.index + 1 }} / {{ lb.images.length }}
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.lb-mask {
  position: fixed;
  inset: 0;
  z-index: 120;
  background: rgba(12, 14, 18, 0.86);
  backdrop-filter: blur(8px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px;
}
.lb-img {
  max-width: min(1080px, 86vw);
  max-height: 82vh;
  border-radius: 10px;
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.55);
  border: 1px solid rgba(255, 255, 255, 0.12);
}
.lb-close {
  position: fixed;
  top: 24px;
  right: 28px;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.12);
  color: #ffffff;
  font-size: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.lb-close:hover {
  background: rgba(255, 255, 255, 0.22);
}
.lb-nav {
  position: fixed;
  top: 50%;
  transform: translateY(-50%);
  width: 44px;
  height: 44px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.12);
  color: #ffffff;
  font-size: 26px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.lb-nav:hover {
  background: rgba(255, 255, 255, 0.24);
}
.lb-nav--prev { left: 28px; }
.lb-nav--next { right: 28px; }
.lb-counter {
  position: fixed;
  bottom: 24px;
  left: 50%;
  transform: translateX(-50%);
  padding: 4px 12px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.14);
  color: #ffffff;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
</style>
