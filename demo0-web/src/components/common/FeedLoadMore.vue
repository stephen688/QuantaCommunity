<script setup lang="ts">
import { ref, watch } from 'vue'

const props = defineProps<{
  hasMore: boolean
  loading: boolean
  error: string
}>()
const emit = defineEmits<{ loadMore: [] }>()
const footer = ref<HTMLElement | null>(null)

watch(
  [footer, () => props.hasMore && !props.loading && !props.error],
  ([element, ready], _previous, onCleanup) => {
    if (!element || !ready || typeof IntersectionObserver === 'undefined') return
    let observing = true
    const observer = new IntersectionObserver(entries => {
      if (!observing || !entries.some(entry => entry.isIntersecting)) return
      observing = false
      observer.disconnect()
      emit('loadMore')
    }, { rootMargin: '0px 0px 160px 0px' })
    observer.observe(element)
    onCleanup(() => {
      observing = false
      observer.disconnect()
    })
  },
  { flush: 'post' },
)
</script>

<template>
  <div v-if="hasMore || error" ref="footer" class="pager">
    <span v-if="loading" role="status">加载中…</span>
    <button v-else type="button" @click="emit('loadMore')">
      {{ error ? '加载失败，重试' : '加载更多' }}
    </button>
  </div>
</template>
