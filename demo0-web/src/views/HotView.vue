<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import AppShell from '@/components/layout/AppShell.vue'
import VerifiedTick from '@/components/common/VerifiedTick.vue'
import HotRankCard, { type RankRowItem } from '@/components/feed/HotRankCard.vue'
import { contentApi, followApi, searchApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { useLightboxStore } from '@/stores/lightbox'
import { useToastStore } from '@/stores/toast'
import type { ContentVO, HotAlumniVO } from '@/types/models'

const auth = useAuthStore()
const lightbox = useLightboxStore()
const toast = useToastStore()

const activeTab = ref<'all' | 'qa' | 'life'>('all')
const displayList = ref<ContentVO[]>([])
const alumni = ref<HotAlumniVO[]>([])
const keywords = ref<RankRowItem[]>([])
const loading = ref(false)
const error = ref('')
let request = 0

async function loadHot() {
  const current = ++request
  const tab = activeTab.value
  const contentType = tab === 'qa' ? 2 : tab === 'life' ? 1 : undefined
  displayList.value = []
  error.value = ''
  loading.value = true
  try {
    const page = await contentApi.recommend({ scene: 'hot', contentType, pageSize: 10 })
    if (current === request) displayList.value = page.list || []
  } catch (reason) {
    if (current === request) error.value = reason instanceof Error ? reason.message : '热榜加载失败'
  } finally {
    if (current === request) loading.value = false
  }
}

async function loadTrending() {
  try {
    const trend = await searchApi.trending()
    keywords.value = (trend.hotKeywords || []).slice(0, 5).map((word, idx) => ({
      id: idx + 1, title: word, to: `/search?q=${encodeURIComponent(word)}`,
    }))
    alumni.value = (trend.hotAlumni || []).slice(0, 4)
  } catch {
    keywords.value = []
    alumni.value = []
  }
}

async function onToggleFollow(person: HotAlumniVO) {
  const prev = Boolean(person.isFollowed)
  person.isFollowed = !prev
  try {
    await followApi.setFollow(person.userId, !prev)
  } catch (error) {
    person.isFollowed = prev
    toast.push(error instanceof Error ? error.message : '关注操作失败', 'error')
    return
  }
  toast.push(person.isFollowed ? `已关注 ${person.nickName}` : `已取消关注 ${person.nickName}`, 'success')
}

watch([activeTab, () => auth.storageScope], loadHot, { immediate: true })
onMounted(loadTrending)
</script>

<template>
  <AppShell>
    <template #main>
      <section class="card">
        <div class="tabs-row">
          <button type="button" :class="{ on: activeTab === 'all' }" @click="activeTab = 'all'">综合热榜</button>
          <button type="button" :class="{ on: activeTab === 'qa' }" @click="activeTab = 'qa'">专业问答榜</button>
          <button type="button" :class="{ on: activeTab === 'life' }" @click="activeTab = 'life'">校园生活榜</button>
        </div>
        <p v-if="loading" class="empty-box" role="status">热榜加载中…</p>
        <div v-else-if="error" class="empty-box" role="alert">
          {{ error }} <button type="button" class="btn-ghost" @click="loadHot">重试</button>
        </div>
        <p v-else-if="!displayList.length" class="empty-box">暂无上榜帖子</p>

        <article
          v-for="(item, idx) in displayList"
          :key="item.contentId"
          class="hot-item"
          :class="{ 'hot-item--top': idx < 3 }"
        >
          <div class="hot-item__rk">{{ idx + 1 }}</div>
          <div class="hot-item__main">
            <div>
              <RouterLink class="hot-item__title" :to="`/post/${item.contentId}`">
                {{ item.title }}
              </RouterLink>
              <span v-if="idx === 0" class="hot-item__tag hot-item__tag--hot">热</span>
            </div>
            <p class="hot-item__desc">{{ item.content }}</p>
            <div class="hot-item__meta">
              <span>{{ item.commentCount }} {{ item.contentType === 2 ? '回答' : '评论' }}</span>
              <span>{{ item.liked }} 赞同</span>
              <span v-if="item.tags?.[0]">{{ item.tags[0] }}</span>
            </div>
          </div>
          <div
            v-if="idx < 3 && item.images?.[0]"
            class="photo photo--zoom hot-item__thumb"
            @click="lightbox.show([item.images[0]], 0)"
          >
            <img :src="item.images[0]" alt="" />
          </div>
        </article>
      </section>
    </template>

    <template #aside>
      <HotRankCard v-if="keywords.length" title="热搜" :items="keywords" />

      <div v-if="alumni.length" class="card side">
        <div class="side__hd">
          <h4>本周活跃校友</h4>
        </div>
        <div class="alumni-list">
          <div v-for="person in alumni" :key="person.userId" class="alumni-row">
            <RouterLink :to="`/user/${person.userId}`">
              <img class="av av36" :src="person.avatarUrl || '/assets/v4/avatar-2.jpg'" :alt="person.nickName" />
            </RouterLink>
            <div class="alumni-info">
              <div class="alumni-name">
                <RouterLink :to="`/user/${person.userId}`">{{ person.nickName }}</RouterLink>
                <VerifiedTick />
              </div>
              <div class="alumni-sub">
                {{ person.quantaDepartment }}{{ person.quantaBatch ? ` · ${person.quantaBatch}` : '' }}
              </div>
            </div>
            <button
              class="btn-ghost"
              :class="{ 'btn-ghost--done': person.isFollowed }"
              type="button"
              @click="onToggleFollow(person)"
            >
              {{ person.isFollowed ? '已关注' : '+ 关注' }}
            </button>
          </div>
        </div>
      </div>
    </template>
  </AppShell>
</template>

<style scoped>
.hot-item {
  padding: 18px 24px;
  border-bottom: 1px solid var(--line);
  display: flex;
  gap: 16px;
  align-items: flex-start;
  transition: background-color 0.15s ease;
}
.hot-item:last-child {
  border-bottom: 0;
}
.hot-item:hover {
  background: var(--surface-hover);
}
.hot-item__rk {
  width: 24px;
  flex-shrink: 0;
  text-align: center;
  padding-top: 2px;
  font-size: 16px;
  font-weight: 700;
  color: var(--ink-3);
  font-variant-numeric: tabular-nums;
}
.hot-item--top .hot-item__rk {
  color: var(--brand-rank-fg);
}
.hot-item__main {
  flex: 1;
  min-width: 0;
}
.hot-item__title {
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.5;
  display: inline;
  transition: color 0.15s ease;
}
.hot-item:hover .hot-item__title {
  color: var(--brand-text);
}
.hot-item__tag {
  display: inline-block;
  margin-left: 7px;
  font-size: 11px;
  font-weight: 500;
  color: var(--ink-3);
  background: var(--tag-bg);
  padding: 0 5px;
  border-radius: 4px;
  line-height: 18px;
  vertical-align: 1px;
}
.hot-item__tag--hot {
  background: var(--brand-rank-bg);
  color: var(--brand-rank-fg);
}
.hot-item__desc {
  font-size: 14px;
  color: var(--ink-2);
  margin-top: 5px;
  line-height: 1.62;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.hot-item__meta {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 9px;
  font-size: 12px;
  color: var(--ink-3);
  font-variant-numeric: tabular-nums;
}
.hot-item__thumb {
  width: 120px;
  height: 80px;
}

.alumni-list {
  display: flex;
  flex-direction: column;
  gap: 13px;
  padding: 2px;
}
.alumni-row {
  display: flex;
  align-items: center;
  gap: 10px;
}
.alumni-info {
  flex: 1;
  min-width: 0;
}
.alumni-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  display: flex;
  align-items: center;
  gap: 5px;
}
.alumni-sub {
  font-size: 12px;
  color: var(--ink-3);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  margin-top: 1px;
}
</style>
