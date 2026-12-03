import { defineStore } from 'pinia'
import { ref } from 'vue'

export type ThemeMode = 'light' | 'dark'
const STORAGE_KEY = 'quanta_web_theme'

export const useThemeStore = defineStore('theme', () => {
  const initial = (document.documentElement.getAttribute('data-theme') as ThemeMode) || 'light'
  const mode = ref<ThemeMode>(initial === 'dark' ? 'dark' : 'light')

  function apply(next: ThemeMode) {
    mode.value = next
    document.documentElement.setAttribute('data-theme', next)
    localStorage.setItem(STORAGE_KEY, next)
  }

  function toggle() {
    apply(mode.value === 'dark' ? 'light' : 'dark')
  }

  return { mode, apply, toggle }
})
