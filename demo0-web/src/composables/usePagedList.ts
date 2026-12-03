import { computed, ref, shallowRef, type Ref } from 'vue'

interface ListPage<Item, Cursor> {
  list: Item[]
  next?: Cursor
}

export function usePagedList<Item, Cursor>(
  fetchPage: (cursor?: Cursor) => Promise<ListPage<Item, Cursor>>,
  idOf: (item: Item) => number | string,
) {
  const items = ref<Item[]>([]) as Ref<Item[]>
  const loading = ref(false)
  const error = ref('')
  const next = shallowRef<Cursor>()
  const hasMore = computed(() => next.value !== undefined)
  let generation = 0

  async function loadMore() {
    if (loading.value || (!hasMore.value && !error.value)) return
    return loadPage()
  }

  async function loadPage() {
    const requestGeneration = generation
    loading.value = true
    error.value = ''
    try {
      const page = await fetchPage(next.value)
      if (requestGeneration !== generation) return
      const seen = new Set(items.value.map(idOf))
      const additions = page.list.filter(item => {
        const id = idOf(item)
        if (seen.has(id)) return false
        seen.add(id)
        return true
      })
      items.value = [...items.value, ...additions]
      next.value = page.next
    } catch (reason) {
      if (requestGeneration === generation) {
        error.value = reason instanceof Error ? reason.message : '加载失败'
      }
    } finally {
      if (requestGeneration === generation) loading.value = false
    }
  }

  function reset() {
    generation += 1
    items.value = []
    next.value = undefined
    return loadPage()
  }

  return { items, loading, error, hasMore, reset, loadMore }
}
