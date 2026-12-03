import { defineStore } from 'pinia'
import { ref } from 'vue'

export const useLightboxStore = defineStore('lightbox', () => {
  const images = ref<string[]>([])
  const index = ref(0)
  const open = ref(false)

  function show(list: string[], startIndex = 0) {
    if (!list.length) return
    images.value = list
    index.value = Math.max(0, Math.min(startIndex, list.length - 1))
    open.value = true
  }

  function close() {
    open.value = false
  }

  function step(delta: number) {
    if (!images.value.length) return
    index.value = (index.value + delta + images.value.length) % images.value.length
  }

  return { images, index, open, show, close, step }
})
