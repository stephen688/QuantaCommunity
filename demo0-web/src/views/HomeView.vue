<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import AppShell from '@/components/layout/AppShell.vue'
import PostCard from '@/components/feed/PostCard.vue'
import HotRankCard, { type RankRowItem } from '@/components/feed/HotRankCard.vue'
import QuantaBotCard from '@/components/feed/QuantaBotCard.vue'
import VerifiedTick from '@/components/common/VerifiedTick.vue'
import FeedSkeleton from '@/components/common/FeedSkeleton.vue'
import FeedLoadMore from '@/components/common/FeedLoadMore.vue'
import { useThemeStore } from '@/stores/theme'
import { useAuthStore } from '@/stores/auth'
import { markBrokenMedia, resolveAvatarUrl } from '@/utils/media'
import { HOME_ZONES } from '@/constants/topics'
import { contentApi } from '@/api'
import { useContentFeed } from '@/composables/useContentFeed'

const theme = useThemeStore()
const auth = useAuthStore()

const { items: feedList, loading, error, hasMore, reset, loadMore } = useContentFeed(() => ({
  scene: 'recommend', pageSize: 10,
}))
const hotQuestions = ref<RankRowItem[]>([])
const campusHot = ref<RankRowItem[]>([])

const userSub = computed(() => {
  const u = auth.displayUser
  if (u.quantaDepartment && u.quantaBatch) return `${u.quantaDepartment} · ${u.quantaBatch}`
  return u.verified ? 'Quanta 成员' : '未认证成员'
})

async function loadTrending() {
  const [questions, life] = await Promise.allSettled([
    contentApi.recommend({ scene: 'hot', contentType: 2, pageSize: 5 }),
    contentApi.recommend({ scene: 'hot', contentType: 1, pageSize: 5 }),
  ])
  if (questions.status === 'fulfilled') {
    hotQuestions.value = (questions.value.list || []).map((item) => ({
      id: item.contentId, title: item.title, sub: `${item.liked} 赞同`, to: `/post/${item.contentId}`,
    }))
  }
  if (life.status === 'fulfilled') {
    campusHot.value = life.value.list.map((item) => ({
      id: item.contentId, title: item.title, sub: `${item.liked} 赞同`, to: `/post/${item.contentId}`,
    }))
  }
}

watch(() => auth.storageScope, reset)
onMounted(() => {
  reset()
  loadTrending()
})
</script>

<template>
  <AppShell>
    <template #main>
      <!-- 单行紧凑「热门分区」（总高 ≤ 72px，保留定制双色无外框图标） -->
      <section class="card zone-strip" aria-label="热门分区">
        <RouterLink
          v-for="z in HOME_ZONES"
          :key="z.id"
          class="zone-item"
          :to="{ path: z.route, query: z.query }"
        >
          <span class="zone-item__ico">
            <img
              :src="`/assets/v4/sec-${theme.mode === 'dark' ? 'dark' : 'light'}-${z.iconIndex}.png`"
              alt=""
            />
          </span>
          <div class="zone-item__txt">
            <div class="zone-item__name">{{ z.name }}</div>
          </div>
        </RouterLink>
      </section>

      <!-- 主信息流卡 -->
      <section class="card">
        <FeedSkeleton v-if="loading && !feedList.length" :count="3" />
        <template v-else-if="feedList.length">
          <PostCard v-for="item in feedList" :key="item.contentId" :item="item" mode="home" />
        </template>
        <div v-else-if="!error" class="empty-state">
          <b>暂无社区动态</b>
          点击右上角发布第一条内容
        </div>

        <FeedLoadMore :has-more="hasMore" :loading="loading" :error="error" @load-more="loadMore" />
      </section>
    </template>

    <template #aside>
      <!-- 精简个人卡（头像 + 3 数字 + 2 个 ghost 按钮） -->
      <div v-if="auth.isLoggedIn" class="card me-card">
        <div class="me-hd">
          <img
            class="av av40"
            :src="resolveAvatarUrl(auth.displayUser.avatarUrl)"
            :alt="auth.displayUser.nickName"
            @error="markBrokenMedia(auth.displayUser.avatarUrl)"
          />
          <div class="me-hd__info">
            <div class="me-hd__name">
              {{ auth.displayUser.nickName }}
              <VerifiedTick v-if="auth.displayUser.verified" />
            </div>
            <div class="me-hd__sub">{{ userSub }}</div>
          </div>
          <RouterLink class="me-hd__link" :to="auth.isLoggedIn ? '/profile' : '/login'">
            {{ auth.isLoggedIn ? '主页 ›' : '登录 ›' }}
          </RouterLink>
        </div>

        <div class="me-nums">
          <div><b>{{ auth.displayUser.contentCount }}</b><span>发布</span></div>
          <div><b>{{ auth.displayUser.followingCount }}</b><span>关注</span></div>
        </div>

        <div class="me-actions">
          <RouterLink class="btn-ghost" to="/publish?type=2">
            <svg class="i" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14" /></svg>
            发提问
          </RouterLink>
          <RouterLink class="btn-ghost" to="/publish?type=1">
            <svg class="i" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14" /></svg>
            发动态
          </RouterLink>
        </div>
      </div>

      <div v-else class="card me-card">
        <RouterLink class="btn-ghost" to="/login">登录社区</RouterLink>
      </div>

      <HotRankCard v-if="hotQuestions.length" title="热门问答" more-text="更多 ›" more-to="/qa" :items="hotQuestions" />
      <HotRankCard v-if="campusHot.length" title="校园热帖" more-text="更多 ›" more-to="/life" :items="campusHot" />
      <QuantaBotCard variant="strip" />
    </template>
  </AppShell>
</template>

<style scoped>
.zone-strip {
  padding: 10px 14px;
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 6px;
}
.zone-item {
  height: 48px;
  padding: 0 10px;
  border-radius: 6px;
  display: flex;
  align-items: center;
  gap: 9px;
  transition: background-color 0.15s ease;
}
.zone-item:hover {
  background: var(--surface-hover);
}
.zone-item__ico {
  width: 28px;
  height: 28px;
  border-radius: 6px;
  flex-shrink: 0;
  background: var(--surface-soft);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.zone-item__ico img {
  width: 20px;
  height: 20px;
  display: block;
  object-fit: contain;
}
.zone-item__txt {
  min-width: 0;
}
.zone-item__name {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.3;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.zone-item:hover .zone-item__name {
  color: var(--brand-text);
}
.me-card {
  padding: 16px;
}
.me-hd {
  display: flex;
  align-items: center;
  gap: 10px;
}
.me-hd__info {
  flex: 1;
  min-width: 0;
}
.me-hd__name {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
  display: flex;
  align-items: center;
  gap: 5px;
}
.me-hd__sub {
  font-size: 12px;
  color: var(--ink-3);
  margin-top: 1px;
}
.me-hd__link {
  font-size: 12px;
  color: var(--ink-3);
  white-space: nowrap;
}
.me-hd__link:hover {
  color: var(--brand-text);
}

.me-nums {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  margin: 14px 0;
  padding: 10px 0;
  border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  text-align: center;
}
.me-nums div + div {
  border-left: 1px solid var(--line);
}
.me-nums b {
  display: block;
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
  line-height: 1.3;
}
.me-nums span {
  font-size: 12px;
  color: var(--ink-3);
}
.me-actions {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 8px;
}
.me-actions .btn-ghost {
  height: 34px;
  font-size: 13px;
}
</style>
