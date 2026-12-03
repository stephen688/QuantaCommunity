<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import BotAvatar from '@/components/common/BotAvatar.vue'
import VerifiedTick from '@/components/common/VerifiedTick.vue'
import FeedSkeleton from '@/components/common/FeedSkeleton.vue'
import { extractPageList, followApi, notificationApi } from '@/api'
import { isBackendError } from '@/api/http'
import { notificationTarget } from '@/utils/notificationTarget'
import {
  QUANTABOT_USER_ID,
  type NotificationUnreadCountsVO,
  type NotificationVO,
} from '@/types/models'
import { formatRelativeTime } from '@/utils/format'
import { markBrokenMedia, resolveAvatarUrl } from '@/utils/media'
import { useAuthStore } from '@/stores/auth'
import { useToastStore } from '@/stores/toast'

const PREF_KEY = 'quanta_web_noti_prefs'

const LIKE_TYPES = new Set(['LIKE_CONTENT', 'LIKE_COMMENT', 'LIKE_ANSWER'])
const FOLLOW_TYPES = new Set(['USER_FOLLOW'])
const COMMENT_TYPES = new Set(['COMMENT_ON_CONTENT', 'COMMENT_ON_ANSWER', 'COMMENT_REPLY', 'ANSWER_ACCEPTED'])
const AUDIT_TYPES = new Set([
  'CONTENT_AUDIT_RESULT',
  'ANSWER_AUDIT_RESULT',
  'CONTENT_REPORT_RESULT',
  'COMMENT_REPORT_RESULT',
  'IDENTITY_AUDIT_RESULT',
])

const auth = useAuthStore()
const route = useRoute()
const toast = useToastStore()

type CategoryKey = '' | 'comment' | 'like' | 'follow' | 'audit' | 'other'
const activeCategory = ref<CategoryKey>('')
const currentPage = ref(1)
const hasMore = ref(false)
const loading = ref(false)
const listError = ref('')
const sessionExpired = ref(false)
const requiresLogin = computed(() => !auth.isLoggedIn || sessionExpired.value)
let listRequest = 0
const items = ref<NotificationVO[]>([])
const counts = ref<NotificationUnreadCountsVO>({
  comment: 0,
  like: 0,
  follow: 0,
  audit: 0,
  other: 0,
})

const prefs = ref({
  reply: true,
  like: true,
  audit: true,
})

const totalUnread = computed(
  () => counts.value.comment + counts.value.like + counts.value.follow + counts.value.audit + counts.value.other
)

/** 与后端 NotificationMapper.xml 严格对齐的分类推导 */
function inferCategory(n: NotificationVO): CategoryKey {
  const t = (n.type || '').toUpperCase()
  if (LIKE_TYPES.has(t)) return 'like'
  if (FOLLOW_TYPES.has(t)) return 'follow'
  if (COMMENT_TYPES.has(t)) return 'comment'
  if (AUDIT_TYPES.has(t)) return 'audit'
  return 'other'
}

function isBotNoti(n: NotificationVO) {
  return Boolean(n.isBot || n.actorUserId === QUANTABOT_USER_ID)
}

function isAuditNoti(n: NotificationVO) {
  return inferCategory(n) === 'audit'
}

function isAuditApproved(n: NotificationVO): boolean {
  const t = (n.type || '').toUpperCase()
  if (t.includes('PASS')) return true
  if (n.payload) {
    try {
      const obj = JSON.parse(n.payload)
      if (obj.auditStatus === 2 || obj.approved === false || obj.passed === false || obj.result === 'REJECTED') {
        return false
      }
      if (obj.auditStatus === 1 || obj.approved === true || obj.passed === true || obj.result === 'APPROVED') {
        return true
      }
    } catch {
      /* ignore */
    }
  }
  const text = `${n.typeDesc || ''} ${n.content || ''}`
  if (/驳回|未通过|拒绝|违规|删除|下架/.test(text)) return false
  return /通过/.test(text)
}

function isFollowNoti(n: NotificationVO) {
  return inferCategory(n) === 'follow'
}

async function loadNotifications() {
  const request = ++listRequest
  const token = auth.token
  if (requiresLogin.value) {
    loading.value = false
    items.value = []
    hasMore.value = false
    return
  }
  loading.value = true
  listError.value = ''
  try {
    const [page, unread] = await Promise.all([
      notificationApi.list({ page: currentPage.value, pageSize: 20, category: activeCategory.value || undefined }),
      notificationApi.unreadCounts(),
    ])
    if (request !== listRequest || auth.token !== token) return
    items.value = extractPageList(page)
    hasMore.value = Boolean(page.hasMore)
    counts.value = unread
    auth.unreadCount =
      unread.comment + unread.like + unread.follow + unread.audit + unread.other
  } catch (error) {
    if (request === listRequest && token === auth.token) {
      items.value = []
      hasMore.value = false
      if (isBackendError(error) && error.code === 401) sessionExpired.value = true
      else listError.value = error instanceof Error ? error.message : '消息加载失败'
    }
  } finally {
    if (request === listRequest) loading.value = false
  }
}

async function markRead(n: NotificationVO) {
  if (n.isRead === 1) return
  const prevCounts = { ...counts.value }
  const prevTotal = auth.unreadCount
  n.isRead = 1
  const cat = inferCategory(n)
  if (cat && cat in counts.value) {
    const k = cat as keyof NotificationUnreadCountsVO
    counts.value[k] = Math.max(0, counts.value[k] - 1)
  }
  auth.unreadCount = Math.max(0, totalUnread.value)
  try {
    await notificationApi.markAsRead(n.id)
    const fresh = await notificationApi.unreadCounts()
    counts.value = fresh
    auth.unreadCount = fresh.comment + fresh.like + fresh.follow + fresh.audit + fresh.other
    toast.push('已标记为已读')
  } catch (err) {
    n.isRead = 0
    counts.value = prevCounts
    auth.unreadCount = prevTotal
    toast.push(err instanceof Error ? err.message : '标记已读失败，请稍后重试', 'error')
  }
}

async function markAllRead() {
  if (totalUnread.value === 0) return
  const prevUnreadIds = items.value.filter((n) => n.isRead === 0).map((n) => n.id)
  const prevCounts = { ...counts.value }
  const prevTotal = auth.unreadCount
  items.value.forEach((n) => {
    n.isRead = 1
  })
  counts.value = { comment: 0, like: 0, follow: 0, audit: 0, other: 0 }
  auth.unreadCount = 0
  try {
    await notificationApi.markAllAsRead()
    toast.push('全部通知已标为已读', 'success')
  } catch (err) {
    items.value.forEach((n) => {
      if (prevUnreadIds.includes(n.id)) n.isRead = 0
    })
    counts.value = prevCounts
    auth.unreadCount = prevTotal
    toast.push(err instanceof Error ? err.message : '操作失败，请稍后重试', 'error')
  }
}

async function toggleFollowBack(n: NotificationVO) {
  if (!n.actorUserId) return
  const prev = Boolean(n.followedBack)
  const next = !prev
  n.followedBack = next
  try {
    await followApi.setFollow(n.actorUserId, next)
    toast.push(next ? `已回关 ${n.actorName || '校友'}` : '已取消关注', 'success')
  } catch (err) {
    n.followedBack = prev
    toast.push(err instanceof Error ? err.message : '关注操作失败', 'error')
  }
}

function togglePref(key: 'reply' | 'like' | 'audit') {
  prefs.value[key] = !prefs.value[key]
  try {
    localStorage.setItem(PREF_KEY, JSON.stringify(prefs.value))
  } catch {
    /* ignore */
  }
  toast.push('提醒偏好已更新')
}

function goPage(next: number) {
  if (next < 1) return
  currentPage.value = next
  loadNotifications()
}

onMounted(() => {
  try {
    const raw = localStorage.getItem(PREF_KEY)
    if (raw) Object.assign(prefs.value, JSON.parse(raw))
  } catch {
    /* ignore */
  }
  loadNotifications()
})
watch([activeCategory, () => auth.token, () => auth.isLoggedIn], ([_category, token], [, previousToken]) => {
  if (token !== previousToken) sessionExpired.value = false
  currentPage.value = 1
  loadNotifications()
})
</script>

<template>
  <AppShell>
    <template #default>
      <section v-if="requiresLogin" class="card empty-box">
        <h1>消息通知</h1>
        <p>{{ sessionExpired ? '登录已失效，请重新登录查看消息。' : '登录后可查看评论、关注和系统消息。' }}</p>
        <RouterLink class="btn-cta" :to="{ path: '/login', query: { redirect: route.fullPath } }">前往登录</RouterLink>
      </section>
      <section v-else class="card">
        <div class="tabs-row">
          <button type="button" :class="{ on: activeCategory === '' }" @click="activeCategory = ''">
            全部<span v-if="totalUnread" class="tab-cnt">{{ totalUnread }}</span>
          </button>
          <button type="button" :class="{ on: activeCategory === 'comment' }" @click="activeCategory = 'comment'">
            评论与回答<span v-if="counts.comment" class="tab-cnt">{{ counts.comment }}</span>
          </button>
          <button type="button" :class="{ on: activeCategory === 'like' }" @click="activeCategory = 'like'">
            赞同<span v-if="counts.like" class="tab-cnt">{{ counts.like }}</span>
          </button>
          <button type="button" :class="{ on: activeCategory === 'follow' }" @click="activeCategory = 'follow'">
            关注<span v-if="counts.follow" class="tab-cnt">{{ counts.follow }}</span>
          </button>
          <button type="button" :class="{ on: activeCategory === 'audit' }" @click="activeCategory = 'audit'">
            审核<span v-if="counts.audit" class="tab-cnt">{{ counts.audit }}</span>
          </button>
          <button type="button" :class="{ on: activeCategory === 'other' }" @click="activeCategory = 'other'">
            系统<span v-if="counts.other" class="tab-cnt">{{ counts.other }}</span>
          </button>
          <div class="tabs-row__right">
            <button
              class="btn-ghost"
              type="button"
              :disabled="totalUnread === 0"
              @click="markAllRead"
            >
              全部标为已读
            </button>
          </div>
        </div>

        <div v-if="listError" role="alert" class="empty-box">{{ listError }} <button type="button" @click="loadNotifications">重试</button></div>
        <FeedSkeleton v-else-if="loading" :rows="4" />

        <div v-else-if="!items.length" class="empty-box">
          当前分类暂无消息通知
        </div>

        <template v-else>
          <article
            v-for="n in items"
            :key="n.id"
            class="noti-row"
            :class="{ 'noti-row--unread': n.isRead === 0 }"
          >
            <span class="noti-dot" :class="{ 'noti-dot--read': n.isRead === 1 }"></span>

            <BotAvatar v-if="isBotNoti(n)" size="md" />
            <span v-else-if="isAuditNoti(n) && isAuditApproved(n)" class="noti-ico noti-ico--ok">
              <svg class="i" viewBox="0 0 24 24"><path d="M20 6 9 17l-5-5" /></svg>
            </span>
            <span v-else-if="isAuditNoti(n)" class="noti-ico">
              <svg class="i" viewBox="0 0 24 24">
                <circle cx="12" cy="12" r="9" />
                <path d="M12 8v5M12 16h.01" />
              </svg>
            </span>
            <RouterLink v-else-if="n.actorAvatar && n.actorUserId" :to="`/user/${n.actorUserId}`">
              <img
                class="av av36"
                :src="resolveAvatarUrl(n.actorAvatar)"
                :alt="n.actorName || '校友'"
                @error="markBrokenMedia(n.actorAvatar)"
              />
            </RouterLink>
            <span v-else class="noti-ico">
              <svg class="i" viewBox="0 0 24 24">
                <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
              </svg>
            </span>

            <div class="noti-main">
              <div class="noti-top">
                <template v-if="isBotNoti(n)">
                  <b>QuantaBot</b>
                  <span class="ai-badge">AI</span>
                  <span>{{ n.typeDesc }}</span>
                </template>
                <template v-else-if="isAuditNoti(n)">
                  <b>{{ n.typeDesc || (isAuditApproved(n) ? '内容审核通过' : '审核结果通知') }}</b>
                  <span class="badge-neutral">审核通知</span>
                </template>
                <template v-else>
                  <RouterLink v-if="n.actorUserId" :to="`/user/${n.actorUserId}`">
                    {{ n.actorName || 'Quanta 校友' }}
                  </RouterLink>
                  <b v-else>系统消息</b>
                  <VerifiedTick v-if="n.actorMeta" />
                  <span>{{ n.typeDesc }}</span>
                </template>
                <RouterLink
                  v-if="notificationTarget(n) && !isAuditNoti(n)"
                  :to="notificationTarget(n)!"
                >
                  {{ n.content }}
                </RouterLink>
              </div>

              <div v-if="n.quoteText || isAuditNoti(n) || (!notificationTarget(n) && n.content)" class="noti-quote">
                {{ n.quoteText || n.content }}
              </div>

              <div class="noti-foot">
                <span>
                  <template v-if="n.actorMeta && isFollowNoti(n)">{{ n.actorMeta }} · </template>
                  {{ formatRelativeTime(n.createTime) }}
                  <template v-if="n.isRead === 1"> · 已读</template>
                </span>
                <RouterLink v-if="notificationTarget(n)" :to="notificationTarget(n)!">
                  前往查看 ›
                </RouterLink>
                <button v-if="n.isRead === 0" type="button" @click="markRead(n)">标为已读</button>
              </div>
            </div>

            <div v-if="isFollowNoti(n) && n.actorUserId" class="noti-side-act">
              <button
                class="btn-ghost"
                :class="{ 'btn-ghost--done': n.followedBack }"
                type="button"
                @click="toggleFollowBack(n)"
              >
                {{ n.followedBack ? '已关注' : '+ 回关' }}
              </button>
            </div>
          </article>

        </template>
        <div v-if="!loading && !listError && (currentPage > 1 || hasMore)" class="pager">
            <button type="button" :disabled="currentPage <= 1" @click="goPage(currentPage - 1)">上一页</button>
            <span class="on">{{ currentPage }}</span>
            <button type="button" :disabled="!hasMore" @click="goPage(currentPage + 1)">下一页</button>
        </div>
      </section>
    </template>

    <template #aside>
      <template v-if="!requiresLogin">
      <div class="card side">
        <div class="side__hd">
          <h4>未读分类统计</h4>
          <span>共 {{ totalUnread }} 条</span>
        </div>
        <ul class="stat-list">
          <li>
            <span>评论与回答</span>
            <span class="stat-list__n" :class="{ 'stat-list__n--hi': counts.comment > 0 }">{{ counts.comment }}</span>
          </li>
          <li>
            <span>赞同与收藏</span>
            <span class="stat-list__n" :class="{ 'stat-list__n--hi': counts.like > 0 }">{{ counts.like }}</span>
          </li>
          <li>
            <span>新增关注</span>
            <span class="stat-list__n" :class="{ 'stat-list__n--hi': counts.follow > 0 }">{{ counts.follow }}</span>
          </li>
          <li>
            <span>审核通知</span>
            <span class="stat-list__n" :class="{ 'stat-list__n--hi': counts.audit > 0 }">{{ counts.audit }}</span>
          </li>
          <li>
            <span>系统消息</span>
            <span class="stat-list__n" :class="{ 'stat-list__n--hi': counts.other > 0 }">{{ counts.other }}</span>
          </li>
        </ul>
      </div>

      <div class="card side">
        <div class="side__hd"><h4>提醒偏好</h4></div>
        <ul class="pref-list">
          <li class="pref-item">
            <div>
              <div class="pref-item__t">回答与评论提醒</div>
              <div class="pref-item__s">有人回复我的帖子或 @ 我时</div>
            </div>
            <button
              class="sw"
              :class="{ 'sw--on': prefs.reply }"
              type="button"
              role="switch"
              :aria-checked="prefs.reply"
              @click="togglePref('reply')"
            />
          </li>
          <li class="pref-item">
            <div>
              <div class="pref-item__t">赞同与收藏聚合</div>
              <div class="pref-item__s">帖子或回答收到新赞同时</div>
            </div>
            <button
              class="sw"
              :class="{ 'sw--on': prefs.like }"
              type="button"
              role="switch"
              :aria-checked="prefs.like"
              @click="togglePref('like')"
            />
          </li>
          <li class="pref-item">
            <div>
              <div class="pref-item__t">审核与认证进度</div>
              <div class="pref-item__s">内容审核或身份认证结果更新</div>
            </div>
            <button
              class="sw"
              :class="{ 'sw--on': prefs.audit }"
              type="button"
              role="switch"
              :aria-checked="prefs.audit"
              @click="togglePref('audit')"
            />
          </li>
        </ul>
      </div>
      </template>
    </template>
  </AppShell>
</template>

<style scoped>
.tab-cnt {
  display: inline-block;
  margin-left: 4px;
  font-size: 11px;
  font-weight: 600;
  color: var(--brand-text);
  background: var(--brand-soft);
  padding: 0 5px;
  border-radius: 8px;
  line-height: 16px;
  vertical-align: 1px;
  font-variant-numeric: tabular-nums;
}

.noti-row {
  padding: 18px 24px;
  border-bottom: 1px solid var(--line);
  display: flex;
  align-items: flex-start;
  gap: 12px;
  transition: background-color 0.15s ease;
}
.noti-row:last-child {
  border-bottom: 0;
}
.noti-row:hover {
  background: var(--surface-hover);
}
.noti-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
  background: var(--brand);
  margin-top: 15px;
}
.noti-dot--read {
  background: transparent;
}
.noti-ico {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  flex-shrink: 0;
  background: var(--surface-soft);
  border: 1px solid var(--line);
  color: var(--ink-2);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.noti-ico--ok {
  background: var(--success-soft);
  border-color: transparent;
  color: var(--success);
}
.noti-main {
  flex: 1;
  min-width: 0;
}
.noti-top {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 14px;
  color: var(--ink-2);
  line-height: 1.5;
}
.noti-top b,
.noti-top a {
  color: var(--ink);
  font-weight: 600;
}
.noti-top a:hover {
  color: var(--brand-text);
}
.noti-quote {
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: 6px;
  background: var(--quote-bg);
  border-left: 2px solid var(--quote-bar);
  font-size: 13px;
  color: var(--ink-2);
  line-height: 1.6;
}
.noti-foot {
  margin-top: 8px;
  display: flex;
  align-items: center;
  gap: 16px;
  font-size: 12px;
  color: var(--ink-3);
}
.noti-foot a,
.noti-foot button {
  font-size: 12px;
  color: var(--ink-3);
}
.noti-foot a:hover,
.noti-foot button:hover {
  color: var(--brand-text);
}
.noti-side-act {
  margin-left: auto;
  flex-shrink: 0;
  align-self: center;
}
.empty-box {
  padding: 40px 24px;
  text-align: center;
  font-size: 13px;
  color: var(--ink-3);
}

.stat-list {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 2px;
}
.stat-list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  color: var(--ink-2);
}
.stat-list__n {
  font-size: 12px;
  font-weight: 600;
  color: var(--ink-3);
  font-variant-numeric: tabular-nums;
}
.stat-list__n--hi {
  color: var(--brand-text);
  background: var(--brand-soft);
  padding: 1px 7px;
  border-radius: 8px;
}

.pref-list {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 2px;
}
.pref-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.pref-item__t {
  font-size: 13px;
  color: var(--ink);
}
.pref-item__s {
  font-size: 12px;
  color: var(--ink-3);
}
.sw {
  width: 34px;
  height: 20px;
  border-radius: 10px;
  flex-shrink: 0;
  background: var(--line-input);
  position: relative;
  transition: background-color 0.15s ease;
}
.sw::after {
  content: "";
  position: absolute;
  top: 2px;
  left: 2px;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: var(--surface);
  transition: left 0.15s ease;
}
.sw--on {
  background: var(--brand);
}
.sw--on::after {
  left: 16px;
}
</style>
