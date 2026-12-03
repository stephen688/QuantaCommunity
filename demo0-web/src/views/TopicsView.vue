<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import PostCard from '@/components/feed/PostCard.vue'
import FeedSkeleton from '@/components/common/FeedSkeleton.vue'
import FeedLoadMore from '@/components/common/FeedLoadMore.vue'
import { contentApi } from '@/api'
import { OFFICIAL_TOPICS } from '@/constants/topics'
import { usePagedList } from '@/composables/usePagedList'
import { useTopicsStore } from '@/stores/topics'
import { useThemeStore } from '@/stores/theme'
import { useAuthStore } from '@/stores/auth'
import type { ContentVO } from '@/types/models'

const route = useRoute()
const theme = useThemeStore()
const auth = useAuthStore()
const topicsStore = useTopicsStore()
const groups = [
  { id: 'all', label: '全部话题' },
  { id: 'tech', label: '技术与科研' },
  { id: 'career', label: '实习与求职' },
  { id: 'study', label: '升学深造' },
  { id: 'life', label: '校园生活' },
]
const activeGroup = ref('all')
const visibleTopics = computed(() => OFFICIAL_TOPICS.filter(t => activeGroup.value === 'all' || t.group === activeGroup.value))
const selectedTopic = computed(() => OFFICIAL_TOPICS.find(t => t.id === route.query.topic))
const { items, loading, error, hasMore, reset, loadMore } = usePagedList<ContentVO, number>(async (current = 1) => {
  if (!selectedTopic.value) return { list: [] }
  const page = await contentApi.browse({ topicId: selectedTopic.value.id, current })
  return { list: page.list ?? [], next: page.hasMore ? current + 1 : undefined }
}, item => item.contentId)

function iconSrc(iconKey: string) {
  const mode = theme.mode === 'dark' ? 'dark' : 'light'
  const [prefix, num] = iconKey.split('-')
  return '/assets/v4/' + prefix + '-' + mode + '-' + num + '.png'
}

watch([selectedTopic, () => auth.storageScope], reset, { immediate: true })
</script>

<template>
  <AppShell>
    <template #main>
      <section v-if="topicsStore.followedTopics.length" class="card sub-strip">
        <span class="sub-strip__label">本机关注</span>
        <div class="sub-strip__tags">
          <RouterLink v-for="topic in topicsStore.followedTopics" :key="topic.id" :to="{ query: { topic: topic.id } }">
            {{ topic.label }}
          </RouterLink>
        </div>
      </section>

      <section v-if="selectedTopic" class="card">
        <div class="stream-hd">
          <h1>{{ selectedTopic.label }}</h1>
          <RouterLink to="/topics">全部话题 ›</RouterLink>
        </div>
        <FeedSkeleton v-if="loading && !items.length" :count="3" />
        <PostCard v-for="item in items" :key="item.contentId" :item="item" mode="home" />
        <div v-if="!loading && !error && !items.length" class="empty-state">该话题暂无帖子</div>
        <FeedLoadMore :has-more="hasMore" :loading="loading" :error="error" @load-more="loadMore" />
      </section>

      <section v-else class="card">
        <div class="tabs-row">
          <button v-for="group in groups" :key="group.id" type="button" :class="{ on: activeGroup === group.id }"
            @click="activeGroup = group.id">{{ group.label }}</button>
        </div>
        <div class="topic-grid">
          <div v-for="topic in visibleTopics" :key="topic.id" class="t-cell">
            <div class="t-cell__top">
              <span class="t-cell__ico"><img :src="iconSrc(topic.iconKey)" alt="" /></span>
              <div class="t-cell__info">
                <RouterLink class="t-cell__name" :to="{ query: { topic: topic.id } }">{{ topic.label }}</RouterLink>
              </div>
              <button class="btn-ghost" :class="{ 'btn-ghost--done': topicsStore.isFollowed(topic.id) }"
                type="button" @click="topicsStore.toggleFollow(topic.id)">
                {{ topicsStore.isFollowed(topic.id) ? '已关注' : '+ 关注' }}
              </button>
            </div>
            <p class="t-cell__desc">{{ topic.desc }}</p>
          </div>
        </div>
      </section>
    </template>
  </AppShell>
</template>

<style scoped>
.sub-strip, .stream-hd, .t-cell { padding: 14px 24px; }
.sub-strip, .sub-strip__tags, .stream-hd, .t-cell__top { display: flex; align-items: center; gap: 12px; }
.sub-strip__tags { flex-wrap: wrap; }
.stream-hd { justify-content: space-between; border-bottom: 1px solid var(--line); }
.stream-hd h1 { font-size: 18px; }
.sub-strip a, .stream-hd a { color: var(--brand-text); }
.topic-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
.t-cell { border-right: 1px solid var(--line); border-bottom: 1px solid var(--line); }
.t-cell:nth-child(2n) { border-right: 0; }
.t-cell__ico img { display: block; width: 32px; height: 32px; object-fit: contain; }
.t-cell__info { flex: 1; }
.t-cell__name { font-weight: 650; }
.t-cell__desc { color: var(--ink-3); margin: 8px 0 0; }
</style>
