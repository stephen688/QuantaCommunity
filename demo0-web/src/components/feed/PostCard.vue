<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import VerifiedTick from '@/components/common/VerifiedTick.vue'
import QuoteBox from './QuoteBox.vue'
import { useLightboxStore } from '@/stores/lightbox'
import { useToastStore } from '@/stores/toast'
import { useAuthStore } from '@/stores/auth'
import { contentApi } from '@/api'
import { formatAuthorIdentity, formatRelativeTime, isAuthorVerified } from '@/utils/format'
import { isBrokenMedia, markBrokenMedia, resolveAvatarUrl } from '@/utils/media'
import { enqueueLatest } from '@/utils/serialQueue'
import type { ContentVO } from '@/types/models'

const props = defineProps<{
  item: ContentVO
  mode: 'home' | 'qa' | 'life'
}>()

const router = useRouter()
const lightbox = useLightboxStore()
const toast = useToastStore()
const auth = useAuthStore()

function markBroken(url: string) {
  markBrokenMedia(url)
}

const safeAvatar = computed(() => resolveAvatarUrl(props.item.avatarUrl, '/assets/v4/avatar-1.jpg'))

const validImages = computed(() =>
  (props.item.images || []).filter((url) => Boolean(url) && !isBrokenMedia(url))
)

const isQa = computed(() => props.item.contentType === 2)
const verified = computed(() => isAuthorVerified(props.item))
const identity = computed(() => formatAuthorIdentity(props.item))
const timeLabel = computed(() => formatRelativeTime(props.item.createTime))

const topRightBadge = computed(() => {
  if (props.mode === 'life') {
    if (props.item.location) return null
    return { text: '闲置互助', cls: 'badge-neutral' }
  }
  if (props.item.accepted) return { text: '已采纳', cls: 'badge-ok' }
  if (props.mode === 'home') {
    if (isQa.value) return { text: '专业问答', cls: 'badge-neutral' }
    if (!props.item.title) return { text: '经验分享', cls: 'badge-neutral' }
    return { text: '校园生活', cls: 'badge-neutral' }
  }
  return null
})

const showNeedFirstAnswer = computed(() => props.mode === 'qa' && props.item.commentCount === 0)

const singleThumb = computed(() => (validImages.value.length === 1 ? validImages.value[0] : ''))
const multiPhotos = computed(() => (validImages.value.length >= 2 ? validImages.value.slice(0, 3) : []))

const eventPct = computed(() => {
  if (!props.item.event || !props.item.event.limit) return 0
  return Math.min(100, Math.round((props.item.event.joined / props.item.event.limit) * 100))
})

function onToggleLike() {
  const prev = Boolean(props.item.isLiked)
  const next = !prev
  props.item.isLiked = next
  props.item.liked = Math.max(0, (props.item.liked || 0) + (next ? 1 : -1))
  if (auth.token && !auth.token.startsWith('demo_')) {
    const id = props.item.contentId
    void enqueueLatest(`content:like:${id}`, next, async (target) => {
      try {
        const res = await contentApi.like(id, target)
        const count = res?.likedCount ?? res?.likeCount
        if (typeof count === 'number') props.item.liked = count
        if (typeof res?.isLiked === 'boolean') props.item.isLiked = res.isLiked
      } catch {
        props.item.isLiked = !target
        props.item.liked = Math.max(0, (props.item.liked || 0) + (target ? -1 : 1))
        toast.push('操作失败，请先登录后重试', 'error')
      }
    })
  }
}

function onToggleCollect() {
  const prev = Boolean(props.item.isCollected)
  const next = !prev
  props.item.isCollected = next
  props.item.collectCount = Math.max(0, (props.item.collectCount || 0) + (next ? 1 : -1))
  if (auth.token && !auth.token.startsWith('demo_')) {
    const id = props.item.contentId
    void enqueueLatest(`content:collect:${id}`, next, async (target) => {
      try {
        const res = await contentApi.collect(id, target)
        if (typeof res?.collectCount === 'number') props.item.collectCount = res.collectCount
        if (typeof res?.isCollect === 'boolean') props.item.isCollected = res.isCollect
      } catch {
        props.item.isCollected = !target
        props.item.collectCount = Math.max(0, (props.item.collectCount || 0) + (target ? -1 : 1))
        toast.push('操作失败，请先登录后重试', 'error')
      }
    })
  } else {
    toast.push(next ? '已加入收藏' : '已取消收藏', 'success')
  }
}

function onShare() {
  const url = `${window.location.origin}/post/${props.item.contentId}`
  navigator.clipboard?.writeText(url).catch(() => {})
  toast.push('已复制帖子链接', 'success')
}

function onToggleJoinEvent() {
  if (!props.item.event) return
  if (props.item.event.userJoined) {
    props.item.event.userJoined = false
    props.item.event.joined = Math.max(0, props.item.event.joined - 1)
    toast.push('已取消约局报名')
  } else if (props.item.event.joined < props.item.event.limit) {
    props.item.event.userJoined = true
    props.item.event.joined += 1
    toast.push('报名成功，记得准时到场', 'success')
  } else {
    toast.push('该约局名额已满')
  }
}

function goDetail() {
  router.push(`/post/${props.item.contentId}`)
}
</script>

<template>
  <article class="feed-row">
    <div class="author-hd">
      <RouterLink :to="`/user/${item.publishUserId}`">
        <img
          class="av av36"
          :src="safeAvatar"
          :alt="item.nickName"
          @error="markBrokenMedia(item.avatarUrl)"
        />
      </RouterLink>
      <div class="author-hd__who">
        <div class="author-hd__top">
          <RouterLink class="author-hd__name" :to="`/user/${item.publishUserId}`">
            {{ item.nickName }}
          </RouterLink>
          <VerifiedTick v-if="verified" />
        </div>
        <div class="author-hd__meta">{{ identity }} · {{ timeLabel }}</div>
      </div>
      <div class="author-hd__right">
        <span v-if="mode === 'life' && item.location" class="loc-pin">
          <svg class="i" viewBox="0 0 24 24">
            <path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z" />
            <circle cx="12" cy="10" r="3" />
          </svg>
          {{ item.location }}
        </span>
        <span v-else-if="topRightBadge" :class="topRightBadge.cls">{{ topRightBadge.text }}</span>
      </div>
    </div>

    <!-- 带单图排布（首页 / 生活页） -->
    <div v-if="singleThumb && mode !== 'qa'" :class="mode === 'life' ? 'life-split' : 'home-split'">
      <div class="split-txt">
        <h3 v-if="item.title" class="feed-title">
          <RouterLink :to="`/post/${item.contentId}`">{{ item.title }}</RouterLink>
        </h3>
        <p class="feed-desc">{{ item.content }}</p>
        <RouterLink v-if="mode === 'home'" class="read-more" :to="`/post/${item.contentId}`">
          查看全文
        </RouterLink>
        <div v-if="mode === 'life' && item.tags?.length" class="tags" style="margin-top: 10px">
          <span v-for="tag in item.tags" :key="tag">{{ tag }}</span>
        </div>
      </div>
      <button type="button" aria-label="预览配图"
        class="photo photo--zoom"
        :class="mode === 'life' ? 'life-thumb' : 'home-thumb'"
        @click="lightbox.show([singleThumb], 0)"
      >
        <img :src="singleThumb" :alt="item.title || '帖子配图'" @error="markBroken(singleThumb)" />
      </button>
    </div>

    <!-- 纯短动态（无标题） -->
    <p v-else-if="!item.title" class="post-short" @click="goDetail">{{ item.content }}</p>

    <!-- 标准标题 + 摘要 -->
    <template v-else>
      <h3 class="feed-title">
        <RouterLink :to="`/post/${item.contentId}`">
          <span v-if="showNeedFirstAnswer" class="badge-ask">求首答</span>{{ item.title }}
        </RouterLink>
      </h3>
      <p class="feed-desc">{{ item.content }}</p>
      <RouterLink
        v-if="mode === 'qa' || (mode === 'home' && isQa)"
        class="read-more"
        :to="`/post/${item.contentId}`"
      >
        查看全文
      </RouterLink>
    </template>

    <!-- 多图拼贴：生活页 4:3 一大两小；首页 3 图横排 -->
    <div v-if="multiPhotos.length && mode === 'life'" class="gallery-collage">
      <button type="button" aria-label="预览配图"
        v-for="(src, idx) in multiPhotos"
        :key="src"
        class="photo photo--zoom"
        @click="lightbox.show(multiPhotos, idx)"
      >
        <img :src="src" alt="校园随拍" @error="markBroken(src)" />
      </button>
    </div>
    <div v-else-if="multiPhotos.length" class="home-photos">
      <button type="button" aria-label="预览配图"
        v-for="(src, idx) in multiPhotos"
        :key="src"
        class="photo photo--zoom"
        @click="lightbox.show(multiPhotos, idx)"
      >
        <img :src="src" alt="校园随拍" @error="markBroken(src)" />
      </button>
    </div>

    <!-- 生活页约局专属组件 -->
    <div v-if="mode === 'life' && item.event" class="event-card">
      <div class="event-card__grid">
        <div><small>活动时间</small><b>{{ item.event.time }}</b></div>
        <div><small>活动地点</small><b>{{ item.event.place }}</b></div>
        <div>
          <small>报名进度</small>
          <b>{{ item.event.joined }} / {{ item.event.limit }} 位校友</b>
          <div class="event-prog">
            <div class="event-prog__fill" :style="{ width: `${eventPct}%` }"></div>
          </div>
        </div>
      </div>
      <button
        class="btn-ghost"
        :class="{ 'btn-ghost--done': item.event.userJoined }"
        type="button"
        @click="onToggleJoinEvent"
      >
        {{ item.event.userJoined ? '已报名' : '我要加入' }}
      </button>
    </div>

    <!-- 人类采纳 / QuantaBot AI 补充摘录 -->
    <QuoteBox v-if="item.quote && !(mode === 'home' && item.contentType === 1)" :quote="item.quote" />

    <!-- 问答 / 生活（非单图分支）标签行 -->
    <div
      v-if="item.tags?.length && (mode === 'qa' || (mode === 'life' && !singleThumb))"
      class="tags"
      :style="{ marginTop: item.quote ? '0px' : '12px' }"
    >
      <span v-for="tag in item.tags" :key="tag">{{ tag }}</span>
    </div>

    <!-- 统计底栏：问答页回答数首位加粗 -->
    <div class="meta-row">
      <template v-if="mode === 'qa'">
        <RouterLink class="meta-row__item meta-row__item--strong" :to="`/post/${item.contentId}`">
          <svg class="i" viewBox="0 0 24 24">
            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
          </svg>
          {{ item.commentCount }} 回答
        </RouterLink>
        <button
          class="meta-row__item"
          :class="{ 'meta-row__item--liked': item.isLiked }"
          type="button"
          @click="onToggleLike"
        >
          <svg class="i" viewBox="0 0 24 24">
            <path d="M7 10v12M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z" />
          </svg>
          {{ item.liked }}
        </button>
      </template>
      <template v-else>
        <button
          class="meta-row__item"
          :class="{ 'meta-row__item--liked': item.isLiked }"
          type="button"
          @click="onToggleLike"
        >
          <svg class="i" viewBox="0 0 24 24">
            <path d="M7 10v12M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z" />
          </svg>
          {{ item.liked }}
        </button>
        <RouterLink class="meta-row__item" :to="`/post/${item.contentId}`">
          <svg class="i" viewBox="0 0 24 24">
            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
          </svg>
          {{ item.commentCount }}{{ isQa ? ' 回答' : '' }}
        </RouterLink>
      </template>

      <button
        class="meta-row__item"
        :class="{ 'meta-row__item--faved': item.isCollected }"
        type="button"
        @click="onToggleCollect"
      >
        <svg class="i" viewBox="0 0 24 24">
          <path d="m12 2 3.1 6.3 6.9 1-5 4.9 1.2 6.8L12 17.8 5.8 21l1.2-6.8-5-4.9 6.9-1z" />
        </svg>
        {{ item.collectCount }}
      </button>

      <button class="meta-row__item" type="button" @click="onShare">
        <svg class="i" viewBox="0 0 24 24">
          <path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8M16 6l-4-4-4 4M12 2v13" />
        </svg>
        分享
      </button>

      <div v-if="mode === 'home' && item.tags?.length" class="meta-row__tags">
        <div class="tags">
          <span v-for="tag in item.tags" :key="tag">{{ tag }}</span>
        </div>
        <span class="meta-row__more" style="margin-left: 6px">···</span>
      </div>
      <span v-else class="meta-row__more">···</span>
    </div>
  </article>
</template>

<style scoped>
.loc-pin {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--ink-3);
  white-space: nowrap;
}
.loc-pin svg.i {
  width: 13px;
  height: 13px;
  color: var(--muted);
}

.home-split,
.life-split {
  display: flex;
  gap: 20px;
  margin-top: 10px;
  align-items: flex-start;
}
.split-txt {
  flex: 1;
  min-width: 0;
}
.split-txt .feed-title {
  margin-top: 0;
}
.home-thumb {
  width: 176px;
  height: 112px;
}
.life-thumb {
  width: 168px;
  height: 126px;
}

.post-short {
  font-size: 14px;
  color: var(--ink);
  margin-top: 10px;
  line-height: 1.7;
  cursor: pointer;
}

.home-photos {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
  margin-top: 12px;
  max-width: 600px;
}
.home-photos .photo {
  height: 132px;
}

.gallery-collage {
  display: grid;
  grid-template-columns: 400px 1fr;
  grid-template-rows: 1fr 1fr;
  gap: 8px;
  height: 300px;
  margin-top: 12px;
}
.gallery-collage .photo:first-child {
  grid-row: 1 / 3;
}

.event-card {
  margin-top: 12px;
  padding: 14px 16px;
  border-radius: 8px;
  background: var(--surface-soft);
  border: 1px solid var(--line);
  display: flex;
  align-items: center;
  gap: 18px;
}
.event-card__grid {
  flex: 1;
  min-width: 0;
  display: grid;
  grid-template-columns: 1.15fr 1.15fr 1fr;
  gap: 14px;
}
.event-card small {
  display: block;
  font-size: 12px;
  color: var(--ink-3);
}
.event-card b {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  margin-top: 2px;
  font-variant-numeric: tabular-nums;
}
.event-prog {
  margin-top: 6px;
  height: 5px;
  border-radius: 3px;
  background: var(--line);
  overflow: hidden;
}
.event-prog__fill {
  height: 100%;
  background: var(--brand);
  border-radius: 3px;
  transition: width 0.25s ease;
}
.event-card .btn-ghost {
  height: 32px;
  padding: 0 14px;
  flex-shrink: 0;
}
</style>
