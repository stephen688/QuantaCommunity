<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import PostCard from '@/components/feed/PostCard.vue'
import HotRankCard, { type RankRowItem } from '@/components/feed/HotRankCard.vue'
import FeedSkeleton from '@/components/common/FeedSkeleton.vue'
import FeedLoadMore from '@/components/common/FeedLoadMore.vue'
import { contentApi } from '@/api'
import { OFFICIAL_TOPICS } from '@/constants/topics'
import { useContentFeed } from '@/composables/useContentFeed'
import { usePagedList } from '@/composables/usePagedList'
import { useAuthStore } from '@/stores/auth'
import type { ContentVO } from '@/types/models'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const categories = [{ id: '', label: '全部' }, ...OFFICIAL_TOPICS.filter(topic => topic.group === 'life')]
const activeCat = computed(() => categories.find(topic => topic.id === route.query.topic)?.id ?? '')
const activeTab = ref<'recommend' | 'latest' | 'hot' | 'follow'>('recommend')
const feed = useContentFeed(() => ({
  contentType: 1, scene: activeTab.value === 'follow' ? 'follow' : 'recommend', pageSize: 12,
}))
const browse = usePagedList<ContentVO, number>(async (current = 1) => {
  const page = await contentApi.browse({
    contentType: 1, topicId: activeCat.value || undefined, current,
    sort: activeTab.value === 'hot' ? 'HOT' : 'NEW',
  })
  return { list: page.list ?? [], next: page.hasMore ? current + 1 : undefined }
}, item => item.contentId)
const pager = computed(() => activeTab.value !== 'follow' && (activeCat.value || activeTab.value !== 'recommend') ? browse : feed)
const needsLogin = computed(() => activeTab.value === 'follow' && !auth.isLoggedIn)
const filteredList = computed(() => needsLogin.value ? [] : pager.value.items.value)
const loading = computed(() => !needsLogin.value && pager.value.loading.value)
const error = computed(() => needsLogin.value ? '' : pager.value.error.value)
const hasMore = computed(() => !needsLogin.value && pager.value.hasMore.value)
const campusHotItems = ref<RankRowItem[]>([])

function selectTopic(topic: string) {
  void router.replace({ query: { ...route.query, topic: topic || undefined } })
}

function loadMore() {
  void pager.value.loadMore()
}

onMounted(async () => {
  try {
    const page = await contentApi.recommend({ contentType: 1, scene: 'hot', pageSize: 5 })
    campusHotItems.value = (page.list ?? []).map(item => ({
      id: item.contentId, title: item.title, sub: item.liked + ' 赞同', to: '/post/' + item.contentId,
    }))
  } catch {
    campusHotItems.value = []
  }
})
watch([activeCat, activeTab, () => auth.storageScope], () => {
  if (!needsLogin.value) void pager.value.reset()
}, { immediate: true })
</script>

<template>
  <AppShell>
    <template #main>
      <section class="card">
        <div v-if="activeTab !== 'follow'" class="cat-bar">
          <span class="cat-bar__label">生活分区</span>
          <div class="cat-bar__list">
            <button
              v-for="cat in categories"
              :key="cat.id"
              type="button"
              :class="{ on: activeCat === cat.id }"
              @click="selectTopic(cat.id)"
            >
              {{ cat.label }}
            </button>
          </div>
        </div>

        <div class="tabs-row">
          <button type="button" :class="{ on: activeTab === 'recommend' }" @click="activeTab = 'recommend'">推荐</button>
          <button type="button" :class="{ on: activeTab === 'latest' }" @click="activeTab = 'latest'">最新</button>
          <button type="button" :class="{ on: activeTab === 'hot' }" @click="activeTab = 'hot'">最热</button>
          <button type="button" :class="{ on: activeTab === 'follow' }" @click="activeTab = 'follow'">关注</button>
          <div class="tabs-row__right">
            <RouterLink class="btn-ghost" to="/publish?type=1">
              <svg class="i" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14" /></svg>
              发动态
            </RouterLink>
          </div>
        </div>

        <div v-if="needsLogin" class="empty-state"><RouterLink to="/login">登录后查看关注动态</RouterLink></div>
        <FeedSkeleton v-else-if="loading && !filteredList.length" :count="3" />
        <template v-else-if="filteredList.length">
          <PostCard v-for="item in filteredList" :key="item.contentId" :item="item" mode="life" />
        </template>
        <div v-else-if="!error" class="empty-state">
          <b>该分区暂无生活动态</b>
          欢迎分享母校随拍或发起同城校友约局
        </div>

        <FeedLoadMore :has-more="hasMore" :loading="loading" :error="error" @load-more="loadMore" />
      </section>
    </template>

    <template #aside v-if="campusHotItems.length">
      <HotRankCard title="本周校园热帖" more-text="更多 ›" more-to="/hot" :items="campusHotItems" />
    </template>
  </AppShell>
</template>
