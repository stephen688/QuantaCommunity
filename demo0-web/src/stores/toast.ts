import { defineStore } from 'pinia'
import { ref } from 'vue'

export interface ToastItem {
  id: number
  text: string
  kind: 'info' | 'success' | 'error'
}

export const useToastStore = defineStore('toast', () => {
  const items = ref<ToastItem[]>([])
  let seq = 1

  function push(text: string, kind: ToastItem['kind'] = 'info', duration = 2600) {
    const id = seq++
    items.value.push({ id, text, kind })
    window.setTimeout(() => {
      items.value = items.value.filter((i) => i.id !== id)
    }, duration)
  }

  return { items, push }
})
