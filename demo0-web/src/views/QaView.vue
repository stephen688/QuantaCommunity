<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import PostCard from '@/components/feed/PostCard.vue'
import HotRankCard, { type RankRowItem } from '@/components/feed/HotRankCard.vue'
import QuantaBotCard from '@/components/feed/QuantaBotCard.vue'
import FeedSkeleton from '@/components/common/FeedSkeleton.vue'
import FeedLoadMore from '@/components/common/FeedLoadMore.vue'
import { contentApi } from '@/api'
import { OFFICIAL_TOPICS } from '@/constants/topics'
import { usePagedList } from '@/composables/usePagedList'
import { useAuthStore } from '@/stores/auth'
import type { ContentVO } from '@/types/models'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const categories = [{ id: '', label: '全部' }, ...OFFICIAL_TOPICS.filter(topic => topic.group !== 'life')]
const activeCat = computed(() => categories.find(topic => topic.id === route.query.topic)?.id ?? '')
const activeTab = ref<'latest' | 'hot' | 'unanswered' | 'accepted'>('latest')
const { items: filteredList, loading, error, hasMore, reset, loadMore } = usePagedList<ContentVO, number>(async (current = 1) => {
  const answerStatus = activeTab.value === 'unanswered' ? 'UNANSWERED' : activeTab.value === 'accepted' ? 'ACCEPTED' : 'ALL'
  const page = await contentApi.browse({
    contentType: 2, topicId: activeCat.value || undefined, answerStatus,
    sort: activeTab.value === 'hot' ? 'HOT' : 'NEW', current,
  })
  return { list: page.list ?? [], next: page.hasMore ? current + 1 : undefined }
}, item => item.contentId)
const hotRankItems = ref<RankRowItem[]>([])
const unansweredItems = ref<RankRowItem[]>([])

function selectTopic(topic: string) {
  void router.replace({ query: { ...route.query, topic: topic || undefined } })
}

async function loadAside() {
  await Promise.allSettled([
    contentApi.recommend({ contentType: 2, scene: 'hot', pageSize: 5 }).then(page => {
      hotRankItems.value = (page.list ?? []).map(item => ({
        id: item.contentId, title: item.title, sub: item.liked + ' 赞同', to: '/post/' + item.contentId,
      }))
    }),
    contentApi.browse({ contentType: 2, answerStatus: 'UNANSWERED', size: 5 }).then(page => {
      unansweredItems.value = (page.list ?? []).map(item => ({
        id: item.contentId, title: item.title, to: '/post/' + item.contentId,
      }))
    }),
  ])
}

onMounted(loadAside)
watch([activeCat, activeTab, () => auth.storageScope], reset, { immediate: true })
</script>

<template>
  <AppShell>
    <template #main>
      <section class="card">
        <div class="cat-bar">
          <span class="cat-bar__label">分类搜索</span>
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
          <button type="button" :class="{ on: activeTab === 'latest' }" @click="activeTab = 'latest'">最新</button>
          <button type="button" :class="{ on: activeTab === 'hot' }" @click="activeTab = 'hot'">最热</button>
          <button type="button" :class="{ on: activeTab === 'unanswered' }" @click="activeTab = 'unanswered'">待首答</button>
          <button type="button" :class="{ on: activeTab === 'accepted' }" @click="activeTab = 'accepted'">已采纳</button>
          <div class="tabs-row__right">
            <RouterLink class="btn-ghost" to="/publish?type=2">
              <svg class="i" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14" /></svg>
              提问题
            </RouterLink>
          </div>
        </div>

        <FeedSkeleton v-if="loading && !filteredList.length" :count="3" />
        <template v-else-if="filteredList.length">
          <PostCard v-for="item in filteredList" :key="item.contentId" :item="item" mode="qa" />
        </template>
        <div v-else-if="!error" class="empty-state">
          <b>当前筛选条件下暂无问题</b>
          可以切换「最新」查看全部专业问答，或直接发起提问
        </div>

        <FeedLoadMore :has-more="hasMore" :loading="loading" :error="error" @load-more="loadMore" />
      </section>
    </template>

    <template #aside>
      <HotRankCard v-if="hotRankItems.length" title="热门问答" more-text="更多 ›" more-to="/hot" :items="hotRankItems" />
      <HotRankCard v-if="unansweredItems.length" title="待首答" :items="unansweredItems" />
      <!-- 全站唯一完整版 QuantaBot 说明卡 -->
      <QuantaBotCard variant="full" />
    </template>
  </AppShell>
</template>
