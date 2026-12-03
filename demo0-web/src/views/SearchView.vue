<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import BotAvatar from '@/components/common/BotAvatar.vue'
import VerifiedTick from '@/components/common/VerifiedTick.vue'
import HotRankCard, { type RankRowItem } from '@/components/feed/HotRankCard.vue'
import FeedSkeleton from '@/components/common/FeedSkeleton.vue'
import { extractPageList, followApi, ragApi, searchApi } from '@/api'


import { positiveId } from '@/utils/notificationTarget'
import { OFFICIAL_TOPICS } from '@/constants/topics'

import type { ContentVO, HotAlumniVO, RagAnswer } from '@/types/models'
import { formatAuthorIdentity, formatRelativeTime, isAuthorVerified } from '@/utils/format'
import { useAuthStore } from '@/stores/auth'
import { useTopicsStore } from '@/stores/topics'
import { useToastStore } from '@/stores/toast'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const topicsStore = useTopicsStore()
const toast = useToastStore()

const histStorageKey = computed(() => `quanta_web_search_hist_${auth.storageScope}`)
const currentPage = computed(() => positiveId(route.query.page) || 1)
const hasMore = ref(false)

type SearchTab = 'all' | 'qa' | 'life' | 'topic' | 'alumni'
type SortKey = 'rel' | 'new' | 'hot'

const tabs: SearchTab[] = ['all', 'qa', 'life', 'topic', 'alumni']
const sorts: Record<SortKey, 'relevance' | 'latest' | 'hot'> = { rel: 'relevance', new: 'latest', hot: 'hot' }
const activeTab = computed(() => tabs.find((tab) => tab === route.query.type) || 'all')
const activeSort = computed<SortKey>(() => route.query.orderBy === 'latest' ? 'new' : route.query.orderBy === 'hot' ? 'hot' : 'rel')

function selectTab(tab: SearchTab) {
  void router.push({ query: { ...route.query, type: tab === 'all' ? undefined : tab, page: undefined } })
}

function selectSort(sort: SortKey) {
  void router.push({ query: { ...route.query, orderBy: sort === 'rel' ? undefined : sorts[sort], page: undefined } })
}

function selectPage(page: number) {
  void router.push({ query: { ...route.query, page: page === 1 ? undefined : String(page) } })
}

const aiEnabled = computed(() => route.query.ai !== '0')
const aiCollapsed = ref(false)
const loading = ref(false)
const searchError = ref('')

const keyword = computed(() => typeof route.query.q === 'string' ? route.query.q.trim() : '')
const results = ref<ContentVO[]>([])
const totalCount = ref(0)
const ragAnswer = ref<RagAnswer | null>(null)
const historyWords = ref<string[]>([])
const hotKeywords = ref<RankRowItem[]>([])
const hotAlumni = ref<HotAlumniVO[]>([])

const matchedTopics = computed(() => {
  const q = keyword.value.toLowerCase()
  const list = OFFICIAL_TOPICS.filter(
    (t) => (!q && activeTab.value === 'topic') || Boolean(q && [t.label, ...t.aliases].some((name) => name.toLowerCase().includes(q)))
  )
  return list
})

const matchedAlumni = computed(() => {
  const q = keyword.value.toLowerCase()
  const list = hotAlumni.value.filter(
    (a) =>
      !q ||
      a.nickName.toLowerCase().includes(q) ||
      (a.quantaDepartment || '').toLowerCase().includes(q) ||
      (a.quantaBatch || '').toLowerCase().includes(q)
  )
  return list
})

const ragReferences = ref<ContentVO[]>([])
const contentType = computed(() => activeTab.value === 'qa' ? 2 : activeTab.value === 'life' ? 1 : undefined)
const showPosts = computed(() => activeTab.value !== 'topic' && activeTab.value !== 'alumni')
let searchSequence = 0
let summarySequence = 0

function splitHighlight(text: string): { text: string; hit: boolean }[] {
  const raw = (text || '').replace(/<\/?em>/gi, '')
  const terms = keyword.value
    .split(/\s+/)
    .map((s) => s.trim())
    .filter((s) => s.length >= 2)
  if (!terms.length) return [{ text: raw, hit: false }]
  const escaped = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')
  const re = new RegExp(`(${escaped})`, 'gi')
  const parts = raw.split(re).filter((p) => p.length > 0)
  return parts.map((p) => ({
    text: p,
    hit: terms.some((t) => t.toLowerCase() === p.toLowerCase()),
  }))
}

function recordLocalHistory(word: string) {
  if (!word) return
  const next = [word, ...historyWords.value.filter((w) => w !== word)].slice(0, 8)
  historyWords.value = next
  try {
    localStorage.setItem(histStorageKey.value, JSON.stringify(next))
  } catch {
    /* ignore */
  }
}

function goSearch(word: string) {
  router.push({ path: '/search', query: { q: word, ai: aiEnabled.value ? '1' : '0' } })
}

async function clearHistory() {
  historyWords.value = []
  try {
    localStorage.removeItem(histStorageKey.value)
    if (auth.isLoggedIn && !auth.user?.isDemoSession) {
      await searchApi.clearHistory()
    }
  } catch {
    /* ignore */
  }
  toast.push('搜索历史已清空')
}

async function runSearch() {
  const sequence = ++searchSequence
  const q = keyword.value
  results.value = []
  totalCount.value = 0
  hasMore.value = false
  loading.value = Boolean(q && showPosts.value)
  searchError.value = ''
  if (!q || !showPosts.value) return
  recordLocalHistory(q)

  try {
    const orderBy = activeSort.value === 'rel' ? 'relevance' : activeSort.value === 'new' ? 'latest' : 'hot'
    const page = await searchApi.searchContent({
      keyword: q, contentType: contentType.value, orderBy, current: currentPage.value, pageSize: 15,
    })
    if (sequence !== searchSequence) return
    results.value = extractPageList(page)
    totalCount.value = page.total ?? results.value.length
    hasMore.value = Boolean(page.hasMore)
  } catch {
    if (sequence === searchSequence) searchError.value = '搜索暂不可用，请稍后重试'
  } finally {
    if (sequence === searchSequence) loading.value = false
  }
}

async function loadSummary() {
  const sequence = ++summarySequence
  ragAnswer.value = null
  ragReferences.value = []
  if (!keyword.value || !showPosts.value || !aiEnabled.value) return
  if (!auth.isLoggedIn || auth.user?.isDemoSession) {
    ragAnswer.value = { enabled: false, reason: '登录后可查看 AI 检索摘要' }
    return
  }
  ragAnswer.value = { enabled: false, reason: '正在生成摘要…' }
  try {
    const response = await ragApi.search({ query: keyword.value, contentType: contentType.value, enableAi: true })
    if (sequence !== summarySequence) return
    ragAnswer.value = response.aiAnswer ?? { enabled: false, reason: '当前无可用摘要' }
    ragReferences.value = response.list ?? []
  } catch {
    if (sequence === summarySequence) ragAnswer.value = { enabled: false, reason: '摘要暂不可用' }
  }
}

async function loadAsideData() {
  historyWords.value = []
  try {
    const cached = localStorage.getItem(histStorageKey.value)
    if (cached) {
      const parsed = JSON.parse(cached)
      if (Array.isArray(parsed) && parsed.length) historyWords.value = parsed
    }
  } catch {
    /* ignore */
  }
  if (auth.isLoggedIn && !auth.user?.isDemoSession) {
    try {
      const serverHist = await searchApi.historyKeywords()
      if (serverHist?.length) historyWords.value = serverHist.slice(0, 8)
    } catch {
      /* ignore */
    }
  }
  try {
    const trending = await searchApi.trending()
    hotKeywords.value = (trending.hotKeywords ?? []).slice(0, 5).map((word, index) => ({
      id: index + 1, title: word, to: '/search?q=' + encodeURIComponent(word),
    }))
    hotAlumni.value = trending.hotAlumni ?? []
  } catch {
    hotKeywords.value = []
    hotAlumni.value = []
  }
}

async function toggleFollowAlumni(a: HotAlumniVO) {
  const next = !a.isFollowed
  a.isFollowed = next
  try {
    await followApi.setFollow(a.userId, next)
  } catch (error) {
    a.isFollowed = !next
    toast.push(error instanceof Error ? error.message : '关注操作失败', 'error')
    return
  }
  toast.push(next ? `已关注 ${a.nickName}` : `已取消关注 ${a.nickName}`)
}

function toggleAi() {
  void router.replace({ query: { ...route.query, ai: aiEnabled.value ? '0' : '1' } })
}

onMounted(loadAsideData)
watch(histStorageKey, loadAsideData)
watch([keyword, activeTab, activeSort, currentPage, histStorageKey], runSearch, { immediate: true })
watch([keyword, activeTab, aiEnabled, histStorageKey], loadSummary, { immediate: true })
</script>

<template>
  <AppShell :search-placeholder="keyword || '搜索帖子、问答或校友'">
    <template #default>
      <!-- 1. 搜索维度筛选（复用顶栏唯一搜索框，AI 开关置右侧） -->
      <section class="card">
        <div class="tabs-row search-tabs">
          <button type="button" :class="{ on: activeTab === 'all' }" @click="selectTab('all')">综合</button>
          <button type="button" :class="{ on: activeTab === 'qa' }" @click="selectTab('qa')">专业问答</button>
          <button type="button" :class="{ on: activeTab === 'life' }" @click="selectTab('life')">校园生活</button>
          <button type="button" :class="{ on: activeTab === 'topic' }" @click="selectTab('topic')">话题</button>
          <button type="button" :class="{ on: activeTab === 'alumni' }" @click="selectTab('alumni')">校友</button>
          <div class="tabs-row__right">
            <div v-if="activeTab !== 'topic' && activeTab !== 'alumni'" class="sort-links">
              <button type="button" :class="{ on: activeSort === 'rel' }" @click="selectSort('rel')">相关度</button>
              <button type="button" :class="{ on: activeSort === 'new' }" @click="selectSort('new')">最新</button>
              <button type="button" :class="{ on: activeSort === 'hot' }" @click="selectSort('hot')">最热</button>
            </div>
            <button class="ai-switch" type="button" @click="toggleAi">
              <span class="ai-switch__dot" :class="{ 'ai-switch__dot--off': !aiEnabled }"></span>
              AI 总结：{{ aiEnabled ? '开' : '关' }}
            </button>
          </div>
        </div>
      </section>

      <!-- 2. QuantaBot RAG 摘要卡（支持优雅降级与折叠） -->
      <section
        v-if="aiEnabled && activeTab !== 'topic' && activeTab !== 'alumni' && ragAnswer"
        class="card rag-card"
      >
        <div class="rag-hd">
          <BotAvatar size="md" />
          <div>
            <div class="rag-hd__title">QuantaBot 检索摘要 <span class="ai-badge">AI</span></div>
            <div class="rag-hd__sub">
              {{
                ragAnswer.enabled
                  ? `基于站内 ${ragReferences.length} 篇校友讨论整理 · AI 总结仅供参考，请结合原帖判断`
                  : ragAnswer.reason || 'AI 总结当前暂不可用，已为你保留站内原始检索结果'
              }}
            </div>
          </div>
          <button class="rag-hd__toggle" type="button" @click="aiCollapsed = !aiCollapsed">
            {{ aiCollapsed ? '展开 ⌄' : '收起 ⌃' }}
          </button>
        </div>

        <template v-if="!aiCollapsed && ragAnswer.enabled && ragAnswer.content">
          <div class="rag-body">
            <div v-for="(line, idx) in ragAnswer.content.split(/\n+/).filter(Boolean)" :key="idx">
              {{ line }}
            </div>
          </div>
          <div v-if="ragReferences.length" class="rag-refs">
            <div class="rag-refs__links">
              <span>引用原帖：</span>
              <RouterLink v-for="(r, idx) in ragReferences.slice(0, 3)" :key="r.contentId" :to="`/post/${r.contentId}`">
                [{{ idx + 1 }}] {{ r.title.slice(0, 18) }}{{ r.title.length > 18 ? '…' : '' }}
              </RouterLink>
            </div>
            <button type="button" class="rag-fb" @click="toast.push('感谢反馈，将持续优化检索排序')">
              有帮助 · 反馈
            </button>
          </div>
        </template>
      </section>

      <!-- 3A. 话题搜索结果 -->
      <section v-if="activeTab === 'topic'" class="card">
        <div class="res-hd">
          <span>找到 {{ matchedTopics.length }} 个与「{{ keyword }}」相关的官方话题</span>
        </div>
        <div v-for="t in matchedTopics" :key="t.id" class="feed-row topic-res-row">
          <div class="topic-res-main">
            <RouterLink class="feed-title" :to="{ path: '/topics', query: { topic: t.id } }">
              #{{ t.label }}
            </RouterLink>
            <p class="feed-desc">{{ t.desc }}</p>
          </div>
          <button
            class="btn-ghost"
            :class="{ 'btn-ghost--done': topicsStore.isFollowed(t.id) }"
            type="button"
            @click="topicsStore.toggleFollow(t.id)"
          >
            {{ topicsStore.isFollowed(t.id) ? '已关注' : '+ 关注' }}
          </button>
        </div>
      </section>

      <!-- 3B. 校友搜索结果 -->
      <section v-else-if="activeTab === 'alumni'" class="card">
        <div class="res-hd">
          <span>活跃校友中有 {{ matchedAlumni.length }} 位符合搜索条件</span>
        </div>
        <div v-for="a in matchedAlumni" :key="a.userId" class="feed-row alumni-res-row">
          <RouterLink :to="`/user/${a.userId}`">
            <img class="av av44" :src="a.avatarUrl || '/assets/v4/avatar-2.jpg'" :alt="a.nickName" />
          </RouterLink>
          <div class="topic-res-main">
            <div class="author-hd__top">
              <RouterLink class="author-hd__name" :to="`/user/${a.userId}`">{{ a.nickName }}</RouterLink>
              <VerifiedTick v-if="a.quantaBatch || a.quantaDepartment" />
            </div>
            <div class="author-hd__meta">{{ formatAuthorIdentity(a) }}</div>
          </div>
          <button
            class="btn-ghost"
            :class="{ 'btn-ghost--done': a.isFollowed }"
            type="button"
            @click="toggleFollowAlumni(a)"
          >
            {{ a.isFollowed ? '已关注' : '+ 关注' }}
          </button>
        </div>
      </section>

      <!-- 3C. 帖子搜索结果 -->
      <section v-else class="card">
        <div v-if="keyword && !loading && !searchError" class="res-hd">
          <span>找到 {{ totalCount }} 条与「{{ keyword }}」相关的站内内容</span>
          <span>已过滤未通过审核内容</span>
        </div>

        <FeedSkeleton v-if="loading" :rows="3" />

        <div v-else-if="searchError" class="empty-box" role="status">
          <div>{{ searchError }}</div>
          <button type="button" class="btn-ghost" @click="runSearch">重试</button>
        </div>

        <div v-else-if="!keyword" class="empty-box">输入关键词开始搜索</div>
        <div v-else-if="!results.length" class="empty-box">
          暂无匹配「{{ keyword }}」的站内讨论，换个关键词试试？
        </div>

        <template v-else>
          <article v-for="item in results" :key="item.contentId" class="feed-row">
            <div class="author-hd">
              <RouterLink :to="`/user/${item.publishUserId}`">
                <img class="av av36" :src="item.avatarUrl || '/assets/v4/avatar-2.jpg'" :alt="item.nickName" />
              </RouterLink>
              <div class="author-hd__who">
                <div class="author-hd__top">
                  <RouterLink class="author-hd__name" :to="`/user/${item.publishUserId}`">
                    {{ item.nickName }}
                  </RouterLink>
                  <VerifiedTick v-if="isAuthorVerified(item)" />
                </div>
                <div class="author-hd__meta">
                  {{ formatAuthorIdentity(item) }} · {{ formatRelativeTime(item.createTime) }}
                </div>
              </div>
              <div class="author-hd__right">
                <span v-if="item.accepted" class="badge-ok">已采纳</span>
                <span v-else class="badge-neutral">
                  {{ item.contentType === 2 ? '专业问答' : '校园生活' }}
                </span>
              </div>
            </div>

            <h3 class="feed-title">
              <RouterLink :to="`/post/${item.contentId}`">
                <span v-if="item.contentType === 2 && item.commentCount === 0" class="badge-ask">求首答</span>
                <template v-for="(seg, idx) in splitHighlight(item.title)" :key="idx">
                  <mark v-if="seg.hit" class="hl">{{ seg.text }}</mark>
                  <template v-else>{{ seg.text }}</template>
                </template>
              </RouterLink>
            </h3>

            <p class="feed-desc">
              <template v-for="(seg, idx) in splitHighlight(item.content)" :key="idx">
                <mark v-if="seg.hit" class="hl">{{ seg.text }}</mark>
                <template v-else>{{ seg.text }}</template>
              </template>
            </p>

            <div v-if="item.tags?.length" class="tags" style="margin-top: 10px">
              <RouterLink v-for="t in item.tags" :key="t" :to="{ path: '/search', query: { q: t } }">
                {{ t }}
              </RouterLink>
            </div>

            <div class="meta-row">
              <span class="meta-row__item meta-row__item--strong">
                {{ item.commentCount }} {{ item.contentType === 2 ? '回答' : '评论' }}
              </span>
              <span class="meta-row__item">{{ item.liked }} 赞同</span>
              <span class="meta-row__item">{{ item.collectCount }} 收藏</span>
            </div>
          </article>
          <div v-if="currentPage > 1 || hasMore" class="pager">
            <button type="button" :disabled="currentPage <= 1" @click="selectPage(currentPage - 1)">上一页</button>
            <span>第 {{ currentPage }} 页</span>
            <button type="button" :disabled="!hasMore" @click="selectPage(currentPage + 1)">下一页</button>
          </div>
        </template>
      </section>
    </template>

    <template #aside>
      <div class="card side">
        <div class="side__hd">
          <h4>搜索历史</h4>
          <button v-if="historyWords.length" type="button" @click="clearHistory">清空</button>
        </div>
        <div v-if="historyWords.length" class="hist-tags">
          <button v-for="w in historyWords" :key="w" type="button" @click="goSearch(w)">
            {{ w }}
          </button>
        </div>
        <div v-else class="hist-empty">暂无最近搜索记录</div>
      </div>

      <HotRankCard title="大家都在搜" right-label="实时" :items="hotKeywords" />

      <div class="card side">
        <div class="side__hd">
          <h4>相关话题</h4>
          <RouterLink to="/topics">全部 ›</RouterLink>
        </div>
        <div class="rel-topics">
          <div v-for="t in matchedTopics.slice(0, 3)" :key="t.id" class="rel-topic">
            <div class="rel-topic__info">
              <RouterLink class="rel-topic__name" :to="{ path: '/topics', query: { topic: t.id } }">
                {{ t.label }}
              </RouterLink>
            </div>
            <button
              class="btn-ghost"
              :class="{ 'btn-ghost--done': topicsStore.isFollowed(t.id) }"
              type="button"
              @click="topicsStore.toggleFollow(t.id)"
            >
              {{ topicsStore.isFollowed(t.id) ? '已关注' : '+ 关注' }}
            </button>
          </div>
        </div>
      </div>
    </template>
  </AppShell>
</template>

<style scoped>
.ai-switch {
  height: 28px;
  padding: 0 10px;
  border-radius: 6px;
  background: var(--cta-sec-bg);
  color: var(--ink-2);
  font-size: 12px;
  font-weight: 500;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.ai-switch:hover {
  background: var(--cta-sec-hover);
  color: var(--ink);
}
.ai-switch__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--brand);
}
.ai-switch__dot--off {
  background: var(--muted);
}
.search-tabs {
  border-bottom: 0;
}

.rag-card {
  padding: 18px 24px;
}
.rag-hd {
  display: flex;
  align-items: center;
  gap: 10px;
}
.rag-hd__title {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
  display: flex;
  align-items: center;
  gap: 6px;
}
.rag-hd__sub {
  font-size: 12px;
  color: var(--ink-3);
}
.rag-hd__toggle {
  margin-left: auto;
  font-size: 12px;
  color: var(--ink-3);
}
.rag-hd__toggle:hover {
  color: var(--brand-text);
}
.rag-body {
  margin-top: 12px;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--quote-bg);
  border-left: 2px solid var(--quote-bar);
  font-size: 13px;
  color: var(--ink-2);
  line-height: 1.7;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.rag-refs {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--ink-3);
}
.rag-refs__links {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.rag-refs__links a {
  color: var(--ink-2);
}
.rag-refs__links a:hover,
.rag-fb:hover {
  color: var(--brand-text);
}
.rag-fb {
  font-size: 12px;
  color: var(--ink-3);
}

.res-hd {
  padding: 12px 24px;
  border-bottom: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: var(--ink-3);
}
.hl {
  background: transparent;
  color: var(--brand-text);
  font-weight: 600;
}
.feed-desc .hl {
  font-weight: 400;
}
.empty-box {
  padding: 40px 24px;
  text-align: center;
  font-size: 13px;
  color: var(--ink-3);
}
.topic-res-row,
.alumni-res-row {
  display: flex;
  align-items: center;
  gap: 14px;
}
.topic-res-main {
  flex: 1;
  min-width: 0;
}

.hist-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 2px;
}
.hist-tags button {
  font-size: 12px;
  color: var(--ink-2);
  background: var(--tag-bg);
  padding: 4px 10px;
  border-radius: 6px;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.hist-tags button:hover {
  background: var(--brand-soft);
  color: var(--brand-text);
}
.hist-empty {
  font-size: 12px;
  color: var(--ink-3);
  padding: 4px 2px;
}
.rel-topics {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 2px;
}
.rel-topic {
  display: flex;
  align-items: center;
  gap: 10px;
}
.rel-topic__info {
  flex: 1;
  min-width: 0;
}
.rel-topic__name {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  display: block;
}
.rel-topic__name:hover {
  color: var(--brand-text);
}
.rel-topic__stat {
  font-size: 12px;
  color: var(--ink-3);
}
</style>
