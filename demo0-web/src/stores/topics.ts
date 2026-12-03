import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { OFFICIAL_TOPICS } from '@/constants/topics'

const KEY = 'quanta_web_followed_topics'
export const useTopicsStore = defineStore('topics', () => {
  function load(): string[] {
    try {
      const raw = localStorage.getItem(KEY)
      if (!raw) return []
      const parsed = JSON.parse(raw)
      return Array.isArray(parsed) ? parsed : []
    } catch {
      return []
    }
  }

  const followedIds = ref<string[]>(load())

  const followedTopics = computed(() =>
    OFFICIAL_TOPICS.filter((t) => followedIds.value.includes(t.id))
  )

  const recommendedTopics = computed(() =>
    OFFICIAL_TOPICS.filter((t) => !followedIds.value.includes(t.id)).slice(0, 3)
  )

  function isFollowed(id: string) {
    return followedIds.value.includes(id)
  }

  function toggleFollow(id: string) {
    if (followedIds.value.includes(id)) {
      followedIds.value = followedIds.value.filter((x) => x !== id)
    } else {
      followedIds.value = [...followedIds.value, id]
    }
    localStorage.setItem(KEY, JSON.stringify(followedIds.value))
  }

  return { followedIds, followedTopics, recommendedTopics, isFollowed, toggleFollow }
})
