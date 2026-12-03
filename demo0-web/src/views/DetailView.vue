<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import VerifiedTick from '@/components/common/VerifiedTick.vue'
import BotAvatar from '@/components/common/BotAvatar.vue'
import HotRankCard, { type RankRowItem } from '@/components/feed/HotRankCard.vue'
import QuantaBotCard from '@/components/feed/QuantaBotCard.vue'
import FeedSkeleton from '@/components/common/FeedSkeleton.vue'
import { answerApi, authApi, commentApi, contentApi, followApi, getSubmissionStatus } from '@/api'
import { isBackendError } from '@/api/http'
import { DEMO_ANSWERS, findDemoContentById } from '@/seeds/demoSeed'
import { listPendingContexts, readPending, recoverSubmission, submitTracked } from '@/utils/submission'
import { enqueueLatest } from '@/utils/serialQueue'
import { positiveId } from '@/utils/notificationTarget'
import {
  QUANTABOT_USER_ID,
  type AnswerVO,
  type CommentItem,
  type ContentVO,
  type UserProfileVO,
} from '@/types/models'
import { formatAuthorIdentity, formatRelativeTime, isAuthorVerified } from '@/utils/format'
import { markBrokenMedia, resolveAvatarUrl } from '@/utils/media'
import { useAuthStore } from '@/stores/auth'
import { useLightboxStore } from '@/stores/lightbox'
import { useToastStore } from '@/stores/toast'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const lightbox = useLightboxStore()
const toast = useToastStore()

const contentId = computed(() => positiveId(route.params.id) || 0)
const loading = ref(true)
const pageState = ref<'ready' | 'unauth' | 'unavailable'>('ready')
const pageStateMessage = ref('')
const isDemoMode = ref(false)
const brokenUrls = ref<Record<string, boolean>>({})
const post = ref<ContentVO>(findDemoContentById(9001))
const validPostImages = computed(() =>
  (post.value.images || []).filter((u) => Boolean(u) && !brokenUrls.value[u])
)
function markBroken(url: string) {
  if (!url) return
  brokenUrls.value = { ...brokenUrls.value, [url]: true }
}
const answers = ref<AnswerVO[]>([])
const commentsMap = ref<Record<number, CommentItem[]>>({})
type CommentPaging = { next: number; more: boolean; busy: boolean; error: boolean }
const commentPages = ref<Record<number, CommentPaging>>({})
const replyPages = ref<Record<number, CommentPaging>>({})
const initialPage = (): CommentPaging => ({ next: 1, more: true, busy: false, error: false })
const activeCommentTarget = ref<number | null>(null)
const authorProfile = ref<UserProfileVO | null>(null)
const relatedHot = ref<RankRowItem[]>([])

const answerSort = ref<'default' | 'time'>('default')
const composerExpanded = ref(false)
const composerText = ref('')
const submittingComposer = ref(false)

const commentDraft = ref('')
const replyingTo = ref<{ parentId: number; replyCommentId?: number; replyUserId?: number; nickName: string } | null>(null)
const submittingComment = ref(false)
let loadSeq = 0

const submissionNotice = ref('')
const locationNotice = ref('')
const highlight = ref('')
let locationRequest = 0
type CommentPayload = Parameters<typeof commentApi.send>[0]
type AnswerPayload = Parameters<typeof answerApi.publish>[0]
const readCommentStatus = (key: string) => getSubmissionStatus<number>('comment-send', key)
const readAnswerStatus = (key: string) => getSubmissionStatus<AnswerVO>('answer-publish', key)
const answerContext = (postId: number) => 'answer-publish:post:' + postId
const commentPrefix = (postId: number) => 'comment-send:post:' + postId + ':'
const commentContext = (payload: CommentPayload) =>
  commentPrefix(payload.contentId) + (payload.answerId || 0) + ':' + (payload.parentId || 0) + ':' + (payload.replyCommentId || 0)
const mentionsBot = (text: string) => text.includes('@QuantaBot') || text.includes('@框框')

function stillHere(scope: string, id: number) {
  return auth.storageScope === scope && contentId.value === id
}

async function checkDetailSubmissions() {
  if (!auth.isLoggedIn) return
  const scope = auth.storageScope
  const id = contentId.value
  const contexts = [answerContext(id), ...listPendingContexts(localStorage, scope, commentPrefix(id))]
  for (const context of contexts) {
    if (!stillHere(scope, id)) return
    const pending = readPending<AnswerPayload | CommentPayload>(localStorage, scope, context)
    if (!pending) continue
    try {
      const status = context === answerContext(id)
        ? await recoverSubmission(localStorage, scope, context, readAnswerStatus)
        : await recoverSubmission(localStorage, scope, context, readCommentStatus)
      if (!stillHere(scope, id)) return
      if (status != null) {
        const payload = pending.payload
        if ('questionId' in payload || (!payload.answerId && !payload.parentId)) {
          if (composerText.value.trim() === payload.content) {
            composerText.value = ''
            composerExpanded.value = false
          }
        } else if (commentDraft.value.trim() === payload.content
          && activeCommentTarget.value === (payload.answerId || 0)
          && (replyingTo.value?.parentId || 0) === (payload.parentId || 0)
          && (replyingTo.value?.replyCommentId || 0) === (payload.replyCommentId || 0)) {
          commentDraft.value = ''
          replyingTo.value = null
        }
        submissionNotice.value = typeof status === 'number' ? '已找回上一次评论提交' : '已找回上一次回答提交'
        continue
      }
      const payload = pending.payload
      submissionNotice.value = '上一次提交待确认，原内容已保留供重试'
      if ('questionId' in payload || (!payload.answerId && !payload.parentId)) {
        if (!composerText.value) composerText.value = payload.content
        composerExpanded.value = true
      } else if (!commentDraft.value) {
        activeCommentTarget.value = payload.answerId || 0
        commentDraft.value = payload.content
        if (payload.parentId) {
          replyingTo.value = {
            parentId: payload.parentId,
            replyCommentId: payload.replyCommentId ?? undefined,
            replyUserId: payload.replyUserId ?? undefined,
            nickName: '原评论',
          }
        }
        if (!commentsMap.value[activeCommentTarget.value]) await loadComments(payload.answerId ?? undefined)
      }
    } catch (error) {
      if (stillHere(scope, id)) submissionNotice.value = error instanceof Error ? error.message : '暂时无法查询提交状态'
    }
  }
}

const reportModalOpen = ref(false)
const reportType = ref(1)
const reporting = ref(false)

const REPORT_TYPES = [
  { value: 1, label: '垃圾广告 / 营销推广' },
  { value: 2, label: '人身攻击 / 恶意引战' },
  { value: 3, label: '违规内容 / 敏感信息' },
  { value: 4, label: '虚假信息 / 不实造谣' },
  { value: 5, label: '其他问题' },
]

const isQa = computed(() => post.value.contentType === 2)
const isPostOwner = computed(
  () => auth.isLoggedIn && auth.user?.userId === post.value.publishUserId
)
const hasAcceptedAnswer = computed(() =>
  answers.value.some((a) => a.isAccepted === 1 && !isBotAnswer(a))
)

const sortedAnswers = computed(() => {
  const list = [...answers.value]
  if (answerSort.value === 'time') {
    return list.sort((a, b) => (b.answerId || 0) - (a.answerId || 0))
  }
  return list.sort((a, b) => {
    if ((b.isAccepted || 0) !== (a.isAccepted || 0)) return (b.isAccepted || 0) - (a.isAccepted || 0)
    return (b.likeCount || 0) - (a.likeCount || 0)
  })
})

const authorIdentity = computed(() => formatAuthorIdentity(post.value))
const authorVerified = computed(() => isAuthorVerified(post.value))

function isBotAnswer(a: AnswerVO) {
  return Boolean(a.isBot || a.userId === QUANTABOT_USER_ID)
}

function canAccept(a: AnswerVO) {
  if (!isPostOwner.value) return false
  if (isBotAnswer(a)) return false
  if (a.isAccepted === 1 || hasAcceptedAnswer.value) return false
  return true
}

function paragraphs(text: string): string[] {
  return (text || '')
    .split(/\n+/)
    .map((s) => s.trim())
    .filter(Boolean)
}

function appendComments(previous: CommentItem[], additions: CommentItem[]) {
  const seen = new Set(previous.map((comment) => comment.commentId))
  return [...previous, ...additions.filter((comment) => !seen.has(comment.commentId))]
}

async function loadComments(targetAnswerId?: number, reset = false) {
  const key = targetAnswerId ?? 0
  if (reset || !commentPages.value[key]) commentPages.value[key] = initialPage()
  const page = commentPages.value[key]
  if (page.busy || !page.more) return
  page.busy = true
  page.error = false
  try {
    const res = await commentApi.list({
      contentId: contentId.value, answerId: targetAnswerId, pageNum: page.next, pageSize: 20, sortType: 1,
    })
    if (commentPages.value[key] !== page) return
    commentsMap.value[key] = appendComments(page.next === 1 ? [] : commentsMap.value[key] || [], res.list || [])
    page.next = res.pageNum + 1
    page.more = res.hasMore
  } catch {
    page.error = true
  } finally {
    page.busy = false
  }
}

async function loadMoreReplies(comment: CommentItem, answerId?: number) {
  if (!replyPages.value[comment.commentId]) replyPages.value[comment.commentId] = initialPage()
  const page = replyPages.value[comment.commentId]
  if (page.busy || !page.more) return
  page.busy = true
  page.error = false
  try {
    const res = await commentApi.replyList({
      parentCommentId: comment.commentId, contentId: contentId.value, answerId,
      pageNum: page.next, pageSize: 20, sortType: 1,
    })
    if (replyPages.value[comment.commentId] !== page) return
    comment.replyList = appendComments(page.next === 1 ? [] : comment.replyList || [], res.list || [])
    page.next = res.pageNum + 1
    page.more = res.hasMore
  } catch {
    page.error = true
  } finally {
    page.busy = false
  }
}

function hasRepliesToLoad(comment: CommentItem) {
  return replyPages.value[comment.commentId]?.more ?? (comment.replyCount || 0) > (comment.replyList?.length || 0)
}

async function locateNotification() {
  const request = ++locationRequest
  const sequence = loadSeq
  const isCurrent = () => request === locationRequest && sequence === loadSeq
  locationNotice.value = ''
  highlight.value = ''
  const answerId = positiveId(route.query.answerId)
  const commentId = positiveId(route.query.commentId)
  const parentId = positiveId(route.query.parentId)
  const replyToId = positiveId(route.query.replyToId)
  if (loading.value || pageState.value !== 'ready' || (!answerId && !commentId)) return
  let answer = answers.value.find((item) => item.answerId === answerId)?.answerId
  let found = false
  if (commentId) {
    const targets = !isQa.value ? [0]
      : answerId ? (answer ? [answer] : [])
      : answers.value.slice(0, 6).map((item) => item.answerId)
    for (const key of targets) {
      const id = key || undefined
      for (let i = 0; i < 3 && isCurrent(); i++) {
        if (i > 0 || !commentsMap.value[key]) await loadComments(id)
        if (!isCurrent()) return
        const roots = commentsMap.value[key] || []
        const root = roots.find((comment) => comment.commentId === (parentId || replyToId)
          || comment.replyList?.some((reply) => reply.commentId === replyToId))
        found = roots.some((comment) => comment.commentId === commentId
          || comment.replyList?.some((reply) => reply.commentId === commentId))
        if (!found && root) {
          for (let j = 0; j < 4 && hasRepliesToLoad(root) && isCurrent(); j++) {
            await loadMoreReplies(root, id)
            found = Boolean(root.replyList?.some((reply) => reply.commentId === commentId))
            if (found || replyPages.value[root.commentId]?.error) break
          }
        }
        if (found || !commentPages.value[key]?.more || commentPages.value[key]?.error) break
      }
      if (found) {
        answer = id
        break
      }
    }
  }
  if (!isCurrent()) return
  if ((commentId && !found) || (answerId && !answer)) {
    locationNotice.value = '暂时无法定位这条消息，可在当前帖子继续查看'
  }
  if (answer) activeCommentTarget.value = answer
  highlight.value = found ? 'comment-' + commentId : answer ? 'answer-' + answer : ''
  await nextTick()
  if (!isCurrent() || !highlight.value) return
  const element = document.getElementById(highlight.value)
  element?.scrollIntoView({ block: 'center' })
  element?.focus({ preventScroll: true })
}

async function deleteCommentItem(c: CommentItem, key: number, parent?: CommentItem) {
  if (!window.confirm('确认删除这条评论吗？')) return
  if (isDemoMode.value) {
    toast.push('演示内容不支持真实删除')
    return
  }
  const scope = auth.storageScope
  const id = contentId.value
  try {
    await commentApi.delete(c.commentId)
    if (!stillHere(scope, id)) return
    if (parent) delete replyPages.value[parent.commentId]
    await loadComments(key || undefined, true)
    toast.push('评论已删除', 'success')
  } catch (err) {
    toast.push(err instanceof Error ? err.message : '删除评论失败', 'error')
  }
}

async function loadPage() {
  const seq = ++loadSeq
  const targetId = contentId.value
  loading.value = true
  pageState.value = 'ready'
  pageStateMessage.value = ''
  isDemoMode.value = false
  brokenUrls.value = {}
  commentsMap.value = {}
  commentPages.value = {}
  replyPages.value = {}
  authorProfile.value = null
  composerText.value = ''
  composerExpanded.value = false
  commentDraft.value = ''
  replyingTo.value = null
  submissionNotice.value = ''
  activeCommentTarget.value = null

  try {
    if (!targetId) {
      pageState.value = 'unavailable'
      pageStateMessage.value = '帖子地址无效'
      loading.value = false
      return
    }
    const detail = await contentApi.detail(targetId)
    if (seq !== loadSeq) return
    post.value = detail
  } catch (err) {
    if (seq !== loadSeq) return
    if (isBackendError(err)) {
      if (err.code === 401) {
        pageState.value = 'unauth'
        pageStateMessage.value = '请先登录 Quanta 校友账号后查看帖子详情与互动记录。'
      } else {
        pageState.value = 'unavailable'
        pageStateMessage.value = err.message || '该内容正在审核中或已不可见，请稍后再试。'
      }
      answers.value = []
      await loadRelatedHot()
      if (seq === loadSeq) loading.value = false
      return
    }
    if (!import.meta.env.DEV || import.meta.env.VITE_ENABLE_DEMO !== '1') {
      pageState.value = 'unavailable'
      pageStateMessage.value = '暂时无法加载帖子，请稍后重试'
      answers.value = []
      loading.value = false
      return
    }
    isDemoMode.value = true
    post.value = { ...findDemoContentById(targetId) }
  }

  if (post.value.contentType === 2) {
    try {
      const list = await answerApi.list(targetId)
      if (seq !== loadSeq) return
      answers.value = Array.isArray(list) ? list : []
    } catch (err) {
      if (seq !== loadSeq) return
      answers.value = isBackendError(err) || !isDemoMode.value ? [] : DEMO_ANSWERS.map((a) => ({ ...a }))
    }
    const firstId = answers.value[0]?.answerId
    if (firstId) {
      activeCommentTarget.value = firstId
      await loadComments(firstId)
      if (seq !== loadSeq) return
    }
  } else {
    answers.value = []
    activeCommentTarget.value = 0
    await loadComments(undefined)
    if (seq !== loadSeq) return
  }

  try {
    const prof = await authApi.getProfile(post.value.publishUserId)
    if (seq !== loadSeq) return
    authorProfile.value = prof
  } catch {
    if (seq !== loadSeq) return
    authorProfile.value = {
      userId: post.value.publishUserId,
      nickName: post.value.nickName,
      avatarUrl: post.value.avatarUrl || '/assets/v4/avatar-2.jpg',
      authStatus: isAuthorVerified(post.value) ? 2 : 0,
      quantaDepartment: post.value.quantaDepartment || '',
      quantaBatch: post.value.quantaBatch || '',
      contentCount: 0,
      followingCount: 0,
      followerCount: 0,
      isFollowed: false,
      isSelf: isPostOwner.value,
    }
  }

  await loadRelatedHot()
  if (seq === loadSeq) loading.value = false
}

async function loadRelatedHot() {
  try {
    const hot = await contentApi.recommend({ contentType: 2, scene: 'hot', pageSize: 5 })
    const list = hot.list || []
    relatedHot.value = list.slice(0, 5).map((q) => ({
      id: q.contentId,
      title: q.title,
      sub: `${q.liked} 赞同`,
      to: `/post/${q.contentId}`,
    }))
  } catch {
    relatedHot.value = []
  }
}

function toggleLikePost() {
  const next = !Boolean(post.value.isLiked)
  post.value.isLiked = next
  post.value.liked = Math.max(0, (post.value.liked || 0) + (next ? 1 : -1))
  if (isDemoMode.value || !auth.isLoggedIn || auth.user?.isDemoSession) {
    toast.push(next ? '已赞同' : '已取消赞同')
    return
  }
  const id = post.value.contentId
  void enqueueLatest(`content:like:${id}`, next, async (target) => {
    try {
      const res = await contentApi.like(id, target)
      if (post.value.contentId !== id) return
      const count = res?.likedCount ?? res?.likeCount
      if (typeof count === 'number') post.value.liked = count
      if (typeof res?.isLiked === 'boolean') post.value.isLiked = res.isLiked
      toast.push(target ? '已赞同' : '已取消赞同')
    } catch {
      if (post.value.contentId !== id) return
      post.value.isLiked = !target
      post.value.liked = Math.max(0, (post.value.liked || 0) + (target ? -1 : 1))
      toast.push('点赞失败，请稍后重试', 'error')
    }
  })
}

function toggleCollectPost() {
  const next = !Boolean(post.value.isCollected)
  post.value.isCollected = next
  post.value.collectCount = Math.max(0, (post.value.collectCount || 0) + (next ? 1 : -1))
  if (isDemoMode.value || !auth.isLoggedIn || auth.user?.isDemoSession) {
    toast.push(next ? '已加入收藏' : '已取消收藏')
    return
  }
  const id = post.value.contentId
  void enqueueLatest(`content:collect:${id}`, next, async (target) => {
    try {
      const res = await contentApi.collect(id, target)
      if (post.value.contentId !== id) return
      if (typeof res?.collectCount === 'number') post.value.collectCount = res.collectCount
      if (typeof res?.isCollect === 'boolean') post.value.isCollected = res.isCollect
      toast.push(target ? '已加入收藏' : '已取消收藏')
    } catch {
      if (post.value.contentId !== id) return
      post.value.isCollected = !target
      post.value.collectCount = Math.max(0, (post.value.collectCount || 0) + (target ? -1 : 1))
      toast.push('收藏失败，请稍后重试', 'error')
    }
  })
}

async function sharePost() {
  try {
    await navigator.clipboard.writeText(window.location.href)
    toast.push('详情链接已复制', 'success')
  } catch {
    toast.push('链接已准备好分享')
  }
}

async function submitReport() {
  if (reporting.value) return
  if (isDemoMode.value) {
    toast.push('当前为离线演示内容，无法向后端提交举报', 'error')
    reportModalOpen.value = false
    return
  }
  if (!auth.isLoggedIn) {
    toast.push('请先登录后再提交举报', 'error')
    router.push({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  reporting.value = true
  try {
    await contentApi.report(post.value.contentId, reportType.value)
    toast.push('举报已提交，管理员将尽快核实', 'success')
    reportModalOpen.value = false
  } catch (err) {
    toast.push(err instanceof Error ? err.message : '举报提交失败，请稍后重试', 'error')
  } finally {
    reporting.value = false
  }
}

async function deleteCurrentPost() {
  if (isDemoMode.value) {
    toast.push('离线演示内容不支持删除', 'error')
    return
  }
  if (!window.confirm('确认删除这篇帖子吗？删除后不可恢复。')) return
  try {
    await contentApi.delete(post.value.contentId)
    toast.push('已删除内容', 'success')
    router.push('/profile')
  } catch (err) {
    toast.push(err instanceof Error ? err.message : '删除失败，请稍后重试', 'error')
  }
}

function expandComposer() {
  composerExpanded.value = true
}

function insertAtBot(target: 'composer' | 'comment') {
  if (target === 'composer') {
    composerExpanded.value = true
    if (!composerText.value.includes('@QuantaBot')) {
      composerText.value = `${composerText.value}${composerText.value ? ' ' : ''}@QuantaBot `
    }
  } else if (!commentDraft.value.includes('@QuantaBot')) {
    commentDraft.value = `${commentDraft.value}${commentDraft.value ? ' ' : ''}@QuantaBot `
  }
}

async function submitComposer() {
  if (submittingComposer.value) return
  if (isDemoMode.value) {
    toast.push('当前为离线演示内容，恢复后端连接后再提交', 'error')
    return
  }
  const text = composerText.value.trim()
  if (!text) {
    toast.push(isQa.value ? '请先输入回答内容' : '请先输入评论内容', 'error')
    return
  }
  if (!auth.isLoggedIn) {
    toast.push('请先登录后再参与互动', 'error')
    router.push({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  const scope = auth.storageScope
  const id = post.value.contentId
  const answering = isQa.value
  const payload = { contentId: id, answerId: null, parentId: null, replyCommentId: null, replyUserId: null, content: text, mentionBot: mentionsBot(text) }
  const context = answering ? answerContext(id) : commentContext(payload)
  submittingComposer.value = true
  try {
    if (answering) {
      await submitTracked(localStorage, scope, context, { questionId: id, content: text }, (data, key) => {
        if (!stillHere(scope, id)) throw new Error('页面已切换')
        return answerApi.publish(data, key)
      }, readAnswerStatus)
    } else {
      await sendTrackedComment(scope, context, payload)
    }
    if (!stillHere(scope, id)) return
    if (composerText.value.trim() === text) {
      composerText.value = ''
      composerExpanded.value = false
    }
    submissionNotice.value = ''
    toast.push(answering ? '回答已提交，审核通过后公开可见' : '评论已提交，审核通过后公开可见', 'success')
  } catch (error) {
    if (stillHere(scope, id)) {
      toast.push(error instanceof Error ? error.message : '提交失败', 'error')
      await checkDetailSubmissions()
    }
  } finally {
    submittingComposer.value = false
  }
}

function toggleLikeAnswer(a: AnswerVO) {
  const next = !Boolean(a.isLiked)
  a.isLiked = next
  a.likeCount = Math.max(0, (a.likeCount || 0) + (next ? 1 : -1))
  if (isDemoMode.value || !auth.isLoggedIn || auth.user?.isDemoSession) {
    toast.push(next ? '已赞同该回答' : '已取消赞同')
    return
  }
  const id = a.answerId
  void enqueueLatest(`answer:like:${id}`, next, async (target) => {
    try {
      const res = await answerApi.like(id, target)
      const count = res?.likedCount ?? res?.likeCount
      if (typeof count === 'number') a.likeCount = count
      if (typeof res?.isLiked === 'boolean') a.isLiked = res.isLiked
      toast.push(target ? '已赞同该回答' : '已取消赞同')
    } catch {
      a.isLiked = !target
      a.likeCount = Math.max(0, (a.likeCount || 0) + (target ? -1 : 1))
      toast.push('赞同操作失败', 'error')
    }
  })
}

async function acceptAnswer(a: AnswerVO) {
  if (!canAccept(a)) return
  if (isDemoMode.value) {
    toast.push('离线演示内容不支持真实采纳', 'error')
    return
  }
  try {
    await answerApi.accept(a.answerId)
    a.isAccepted = 1
    post.value.accepted = true
    toast.push('已采纳该回答为最佳答案', 'success')
  } catch (err) {
    toast.push(err instanceof Error ? err.message : '采纳失败', 'error')
  }
}

async function toggleCommentsForAnswer(answerId: number) {
  if (activeCommentTarget.value === answerId) {
    activeCommentTarget.value = null
    return
  }
  activeCommentTarget.value = answerId
  commentDraft.value = ''
  replyingTo.value = null
  if (!commentsMap.value[answerId]) {
    await loadComments(answerId)
  }
}

function toggleLikeComment(c: CommentItem) {
  const next = !Boolean(c.isLiked)
  c.isLiked = next
  c.likeCount = Math.max(0, (c.likeCount || 0) + (next ? 1 : -1))
  if (isDemoMode.value || !auth.isLoggedIn || auth.user?.isDemoSession) return
  const id = c.commentId
  void enqueueLatest(`comment:like:${id}`, next, async (target) => {
    try {
      const res = await commentApi.like(id, target)
      const count = res?.likedCount ?? res?.likeCount
      if (typeof count === 'number') c.likeCount = count
      if (typeof res?.isLiked === 'boolean') c.isLiked = res.isLiked
    } catch {
      c.isLiked = !target
      c.likeCount = Math.max(0, (c.likeCount || 0) + (target ? -1 : 1))
      toast.push('评论点赞失败', 'error')
    }
  })
}

function sendTrackedComment(scope: string, context: string, payload: CommentPayload) {
  return submitTracked(localStorage, scope, context, payload, (data, key) => {
    if (!stillHere(scope, payload.contentId)) throw new Error('页面已切换')
    return commentApi.send(data, key)
  }, readCommentStatus)
}

async function submitComment(answerId?: number) {
  if (submittingComment.value || isDemoMode.value) return
  const text = commentDraft.value.trim()
  if (!text) return
  if (!auth.isLoggedIn) {
    toast.push('请先登录后再发表评论', 'error')
    router.push({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  const scope = auth.storageScope
  const id = post.value.contentId
  const target = replyingTo.value
  const payload = {
    contentId: id, answerId: answerId ?? null, parentId: target?.parentId ?? null,
    replyCommentId: target?.replyCommentId ?? null, replyUserId: target?.replyUserId ?? null,
    content: text, mentionBot: mentionsBot(text),
  }
  submittingComment.value = true
  try {
    await sendTrackedComment(scope, commentContext(payload), payload)
    if (!stillHere(scope, id)) return
    if (commentDraft.value.trim() === text && replyingTo.value === target) {
      commentDraft.value = ''
      replyingTo.value = null
    }
    submissionNotice.value = ''
    toast.push(payload.mentionBot ? '评论已提交，审核通过后将触发 QuantaBot 补充回复' : '评论已提交，审核通过后公开可见', 'success')
  } catch (error) {
    if (stillHere(scope, id)) {
      toast.push(error instanceof Error ? error.message : '评论提交失败', 'error')
      await checkDetailSubmissions()
    }
  } finally {
    submittingComment.value = false
  }
}

function toggleFollowAuthor() {
  if (!authorProfile.value) return
  const prof = authorProfile.value
  const next = !prof.isFollowed
  prof.isFollowed = next
  prof.followerCount = Math.max(0, prof.followerCount + (next ? 1 : -1))
  if (isDemoMode.value || !auth.isLoggedIn || auth.user?.isDemoSession) {
    toast.push(next ? `已关注 ${prof.nickName}` : '已取消关注')
    return
  }
  const uid = prof.userId
  void enqueueLatest(`user:follow:${uid}`, next, async (target) => {
    try {
      await followApi.setFollow(uid, target)
      toast.push(target ? `已关注 ${prof.nickName}` : '已取消关注', 'success')
    } catch {
      prof.isFollowed = !target
      prof.followerCount = Math.max(0, prof.followerCount + (target ? -1 : 1))
      toast.push('关注操作失败', 'error')
    }
  })
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && reportModalOpen.value) {
    reportModalOpen.value = false
  }
}

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  void loadCurrentPost()
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
})
async function loadCurrentPost() {
  const seq = loadSeq + 1
  await loadPage()
  if (loadSeq === seq && pageState.value === 'ready' && !isDemoMode.value) {
    await locateNotification()
    if (loadSeq === seq) await checkDetailSubmissions()
  }
}
watch([contentId, () => auth.storageScope], loadCurrentPost)
watch(() => [route.query.answerId, route.query.commentId, route.query.parentId, route.query.replyToId], locateNotification)
</script>

<template>
  <AppShell>
    <template #default>
      <p v-if="locationNotice" class="state-note" role="status">{{ locationNotice }}</p>
      <p v-if="submissionNotice" class="state-note" role="status">{{ submissionNotice }}</p>
      <nav class="crumb" aria-label="面包屑">
        <RouterLink to="/">首页</RouterLink><span>›</span>
        <RouterLink :to="isQa ? '/qa' : '/life'">{{ isQa ? '专业问答' : '校园生活' }}</RouterLink><span>›</span>
        <RouterLink v-if="post.tags?.[0]" :to="{ path: '/search', query: { q: post.tags[0] } }">
          {{ post.tags[0] }}
        </RouterLink>
        <span v-if="post.tags?.[0]">›</span>
        <span>{{ isQa ? '问题详情' : '动态详情' }}</span>
      </nav>

      <FeedSkeleton v-if="loading" :rows="2" />

      <section v-else-if="pageState !== 'ready'" class="card state-gate">
        <h2>{{ pageState === 'unauth' ? '登录后查看帖子详情' : '内容暂不可访问' }}</h2>
        <p>{{ pageStateMessage }}</p>
        <div class="state-gate__actions">
          <RouterLink v-if="pageState === 'unauth'" class="btn-cta" :to="{ path: '/login', query: { redirect: route.fullPath } }">前往登录</RouterLink>
          <RouterLink v-else class="btn-cta" :to="{ path: '/profile', query: { tab: 'posts', audit: 'PENDING' } }">
            查看审核进度
          </RouterLink>
          <RouterLink class="btn-ghost" to="/">返回首页</RouterLink>
        </div>
      </section>

      <template v-else>
        <!-- 1. 问题 / 动态主体卡 -->
        <section class="card q-card">
          <div class="author-hd">
            <RouterLink :to="`/user/${post.publishUserId}`">
              <img
                class="av av36"
                :src="resolveAvatarUrl(post.avatarUrl, '/assets/v4/avatar-2.jpg')"
                :alt="post.nickName"
                @error="markBrokenMedia(post.avatarUrl)"
              />
            </RouterLink>
            <div class="author-hd__who">
              <div class="author-hd__top">
                <RouterLink class="author-hd__name" :to="`/user/${post.publishUserId}`">
                  {{ post.nickName }}
                </RouterLink>
                <VerifiedTick v-if="authorVerified" />
              </div>
              <div class="author-hd__meta">
                {{ authorIdentity }} · {{ formatRelativeTime(post.createTime) }}
                <template v-if="post.location"> · {{ post.location }}</template>
              </div>
            </div>
            <div class="author-hd__right">
              <span v-if="post.accepted || hasAcceptedAnswer" class="badge-ok">已采纳</span>
              <span v-else class="badge-neutral">{{ isQa ? '专业问答' : '校园生活' }}</span>
            </div>
          </div>

          <h1 class="q-title">{{ post.title }}</h1>

          <div class="q-body">
            <p v-for="(p, idx) in paragraphs(post.content)" :key="idx">{{ p }}</p>
          </div>

          <div v-if="validPostImages.length" class="q-media" :class="{ 'q-media--multi': validPostImages.length > 1 }">
            <button type="button" aria-label="预览配图"
              v-for="(img, idx) in validPostImages"
              :key="img + idx"
              class="photo"
              @click="lightbox.show(validPostImages, idx)"
            >
              <img :src="img" alt="配图" @error="markBroken(img)" />
            </button>
          </div>

          <div v-if="post.tags?.length" class="tags q-tags">
            <RouterLink v-for="t in post.tags" :key="t" :to="{ path: '/search', query: { q: t } }">
              {{ t }}
            </RouterLink>
          </div>

          <div class="q-actions">
            <button
              class="meta-row__item"
              :class="{ 'meta-row__item--liked': post.isLiked }"
              type="button"
              @click="toggleLikePost"
            >
              <svg class="i" viewBox="0 0 24 24">
                <path d="M7 10v12M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z" />
              </svg>
              {{ post.liked }} 赞同
            </button>
            <button
              class="meta-row__item"
              :class="{ 'meta-row__item--faved': post.isCollected }"
              type="button"
              @click="toggleCollectPost"
            >
              <svg class="i" viewBox="0 0 24 24">
                <path d="m12 2 3.1 6.3 6.9 1-5 4.9 1.2 6.8L12 17.8 5.8 21l1.2-6.8-5-4.9 6.9-1z" />
              </svg>
              {{ post.collectCount }} 收藏
            </button>
            <button class="meta-row__item" type="button" @click="sharePost">
              <svg class="i" viewBox="0 0 24 24">
                <path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8M16 6l-4-4-4 4M12 2v13" />
              </svg>
              分享
            </button>
            <div class="q-actions__right">
              <button v-if="isPostOwner" class="meta-row__item" type="button" @click="deleteCurrentPost">
                删除
              </button>
              <button class="meta-row__item" type="button" @click="reportModalOpen = true">举报</button>
              <button class="btn-ghost" type="button" @click="expandComposer">
                {{ isQa ? '写回答' : '写评论' }}
              </button>
            </div>
          </div>
        </section>

        <!-- 2. 单行收起态回答 / 评论入口（首屏直接露出最佳回答，点击平滑展开） -->
        <section class="card" id="answer-editor">
          <div v-if="!composerExpanded" class="composer-mini">
            <img class="av av28" :src="auth.displayUser.avatarUrl" :alt="auth.displayUser.nickName" />
            <button class="composer-mini__input" type="button" @click="expandComposer">
              <span>
                {{
                  isQa
                    ? '写下你的专业回答，支持详细拆解思路或补充经验…'
                    : '写下你的评论，支持 @QuantaBot 获取站内资料补充…'
                }}
              </span>
              <span class="composer-mini__hint">点击展开编辑器</span>
            </button>
            <button class="btn-cta" type="button" @click="expandComposer">
              {{ isQa ? '写回答' : '写评论' }}
            </button>
          </div>

          <div v-else class="composer-full">
            <div class="composer-full__hd">
              <span class="composer-full__title">{{ isQa ? '撰写专业回答' : '发表评论' }}</span>
              <button
                v-if="!isQa"
                class="composer-at"
                type="button"
                @click="insertAtBot('composer')"
              >
                @QuantaBot
              </button>
              <span class="composer-full__cnt">{{ composerText.length }} / {{ isQa ? 2000 : 500 }}</span>
            </div>
            <textarea
              v-model="composerText"
              class="composer-full__ta"
              rows="5"
              :maxlength="isQa ? 2000 : 500"
              :placeholder="
                isQa
                  ? '分享你的实践经验、排查思路或参考资料，帮助同校校友少走弯路…'
                  : '说点什么吧，输入 @QuantaBot 可召唤站内助手补充参考…'
              "
            />
            <div class="composer-full__foot">
              <span class="composer-full__tip">提交后进入自动安全审核，已认证成员即时生效</span>
              <div class="composer-full__btns">
                <button class="btn-ghost" type="button" @click="composerExpanded = false">收起</button>
                <button class="btn-cta" type="button" :disabled="submittingComposer" @click="submitComposer">
                  {{ submittingComposer ? '提交中…' : isQa ? '发布回答' : '发送评论' }}
                </button>
              </div>
            </div>
          </div>
        </section>

        <!-- 3A. 专业问答区：回答与两级评论列表 -->
        <section v-if="isQa" class="card">
          <div class="ans-hd">
            <h4>{{ sortedAnswers.length }} 条回答</h4>
            <div class="sort-links">
              <button
                type="button"
                :class="{ on: answerSort === 'default' }"
                @click="answerSort = 'default'"
              >
                默认排序
              </button>
              <button
                type="button"
                :class="{ on: answerSort === 'time' }"
                @click="answerSort = 'time'"
              >
                按时间
              </button>
            </div>
          </div>

          <div v-if="!sortedAnswers.length" class="empty-ans">
            暂无校友回答，点击上方「写回答」分享你的经验或思路吧。
          </div>

          <article
            v-for="a in sortedAnswers"
            :id="`answer-${a.answerId}`" tabindex="-1"
            :data-highlight="highlight === `answer-${a.answerId}` ? 'true' : undefined"
            :key="a.answerId"
            class="ans-item"
            :class="{ 'bot-ans': isBotAnswer(a) }"
          >
            <div class="author-hd">
              <BotAvatar v-if="isBotAnswer(a)" size="md" />
              <RouterLink v-else :to="`/user/${a.userId}`">
                <img class="av av36" :src="a.avatarUrl || '/assets/v4/avatar-3.jpg'" :alt="a.nickName" />
              </RouterLink>
              <div class="author-hd__who">
                <div class="author-hd__top">
                  <span v-if="isBotAnswer(a)" class="author-hd__name">QuantaBot</span>
                  <RouterLink v-else class="author-hd__name" :to="`/user/${a.userId}`">
                    {{ a.nickName }}
                  </RouterLink>
                  <span v-if="isBotAnswer(a)" class="ai-badge">AI</span>
                  <VerifiedTick v-else-if="a.quantaBatch || a.quantaDepartment" />
                </div>
                <div class="author-hd__meta">
                  <template v-if="isBotAnswer(a)">AI 补充，仅供参考 · {{ formatRelativeTime(a.createTime) }}</template>
                  <template v-else>
                    {{ formatAuthorIdentity(a) }} · {{ formatRelativeTime(a.createTime) }}
                  </template>
                </div>
              </div>
              <div class="author-hd__right">
                <span v-if="isBotAnswer(a)" class="bot-ans__note">不参与采纳</span>
                <span v-else-if="a.isAccepted === 1" class="badge-ok">题主已采纳</span>
                <button
                  v-else-if="canAccept(a)"
                  class="btn-ghost"
                  type="button"
                  @click="acceptAnswer(a)"
                >
                  采纳回答
                </button>
              </div>
            </div>

            <div class="ans-body">
              <p v-for="(p, idx) in paragraphs(a.content)" :key="idx">{{ p }}</p>
            </div>

            <div class="meta-row">
              <button
                class="meta-row__item"
                :class="{ 'meta-row__item--liked': a.isLiked }"
                type="button"
                @click="toggleLikeAnswer(a)"
              >
                <svg class="i" viewBox="0 0 24 24">
                  <path d="M7 10v12M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z" />
                </svg>
                {{ a.likeCount }} 赞同
              </button>
              <button
                class="meta-row__item"
                type="button"
                @click="toggleCommentsForAnswer(a.answerId)"
              >
                <svg class="i" viewBox="0 0 24 24">
                  <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                </svg>
                {{ a.commentCount || (commentsMap[a.answerId]?.length ?? 0) }} 条评论
              </button>
              <button class="meta-row__item" type="button" @click="sharePost">
                <svg class="i" viewBox="0 0 24 24">
                  <path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8M16 6l-4-4-4 4M12 2v13" />
                </svg>
                分享
              </button>
            </div>

            <!-- 两级评论嵌套块 -->
            <div v-if="activeCommentTarget === a.answerId" class="cmt-box">
              <div v-if="!(commentsMap[a.answerId]?.length)" class="cmt-empty">
                暂无评论，欢迎发起第一条追问或 @QuantaBot
              </div>
              <template v-for="c in commentsMap[a.answerId] || []" :key="c.commentId">
                <div class="cmt-row" :id="`comment-${c.commentId}`" tabindex="-1"
                  :data-highlight="highlight === `comment-${c.commentId}` ? 'true' : undefined">
                  <BotAvatar v-if="c.isBot || c.userId === QUANTABOT_USER_ID" size="xs" />
                  <img v-else class="av av20" :src="c.avatarUrl || '/assets/v4/avatar-2.jpg'" :alt="c.nickName" />
                  <div class="cmt-row__main">
                    <span class="cmt-row__who">
                      {{ c.isBot ? 'QuantaBot' : c.nickName }}
                      <span v-if="c.isBot" class="ai-badge">AI</span>
                      <span v-else-if="c.isContentAuthor" class="badge-neutral cmt-role">题主</span>
                      <span v-else-if="c.isAnswerAuthor" class="badge-neutral cmt-role">答主</span>
                    </span>
                    <span>{{ c.content }}</span>
                    <div class="cmt-row__meta">
                      <span>{{ formatRelativeTime(c.createTime) }}</span>
                      <button
                        type="button"
                        @click="
                          replyingTo = {
                            parentId: c.commentId,
                            replyCommentId: c.commentId,
                            replyUserId: c.userId,
                            nickName: c.nickName,
                          }
                        "
                      >
                        回复
                      </button>
                      <button
                        type="button"
                        :class="{ 'is-liked': c.isLiked }"
                        @click="toggleLikeComment(c)"
                      >
                        赞 {{ c.likeCount }}
                      </button>
                    </div>
                  </div>
                </div>

                <!-- 二级回复 -->
                <div v-for="r in c.replyList || []" :key="r.commentId" class="cmt-row cmt-row--sub"
                  :id="`comment-${r.commentId}`" tabindex="-1"
                  :data-highlight="highlight === `comment-${r.commentId}` ? 'true' : undefined">
                  <BotAvatar v-if="r.isBot || r.userId === QUANTABOT_USER_ID" size="xs" />
                  <img v-else class="av av20" :src="r.avatarUrl || '/assets/v4/avatar-3.jpg'" :alt="r.nickName" />
                  <div class="cmt-row__main">
                    <span class="cmt-row__who">
                      {{ r.isBot ? 'QuantaBot' : r.nickName }}
                      <span v-if="r.isBot" class="ai-badge">AI</span>
                    </span>
                    <span v-if="r.replyNickName" class="cmt-reply-to">回复 {{ r.replyNickName }}：</span>
                    <span>{{ r.content }}</span>
                    <div class="cmt-row__meta">
                      <span>{{ formatRelativeTime(r.createTime) }}</span>
                      <button
                        type="button"
                        @click="
                          replyingTo = {
                            parentId: c.commentId,
                            replyCommentId: r.commentId,
                            replyUserId: r.userId,
                            nickName: r.nickName,
                          }
                        "
                      >
                        回复
                      </button>
                      <button
                        type="button"
                        :class="{ 'is-liked': r.isLiked }"
                        @click="toggleLikeComment(r)"
                      >
                        赞 {{ r.likeCount }}
                      </button>
                      <button
                        v-if="auth.isLoggedIn && (r.userId === auth.user?.userId || isPostOwner)"
                        type="button"
                        @click="deleteCommentItem(r, a.answerId, c)"
                      >
                        删除
                      </button>
                    </div>
                  </div>
                </div>

                <button
                  v-if="hasRepliesToLoad(c)"
                  class="cmt-more"
                  type="button"
                  :disabled="replyPages[c.commentId]?.busy"
                  @click="loadMoreReplies(c, a.answerId)"
                >
                  {{ replyPages[c.commentId]?.error ? '重试加载回复' : '加载更多回复' }}
                </button>
              </template>

              <button v-if="!isDemoMode && commentPages[a.answerId]?.more" class="cmt-more" type="button"
                :disabled="commentPages[a.answerId].busy" @click="loadComments(a.answerId)">
                {{ commentPages[a.answerId].error ? '重试加载评论' : '加载更多评论' }}
              </button>
              <div class="cmt-input-row">
                <input
                  v-model="commentDraft"
                  type="text"
                  :disabled="submittingComment"
                  :placeholder="replyingTo ? `回复 @${replyingTo.nickName}…` : '写下评论，支持 @QuantaBot…'"
                  @keyup.enter="submitComment(a.answerId)"
                />
                <button class="composer-at" type="button" @click="insertAtBot('comment')">@Bot</button>
                <button v-if="replyingTo" class="btn-ghost" type="button" @click="replyingTo = null">取消</button>
                <button
                  class="btn-cta"
                  type="button"
                  :disabled="submittingComment"
                  @click="submitComment(a.answerId)"
                >
                  发送
                </button>
              </div>
            </div>
          </article>
        </section>

        <!-- 3B. 校园生活区：直接两级评论列表 -->
        <section v-else class="card">
          <div class="ans-hd">
            <h4>{{ commentsMap[0]?.length || 0 }} 条评论</h4>
          </div>
          <div class="life-cmt-wrap">
            <div v-if="!(commentsMap[0]?.length)" class="cmt-empty">暂无评论，来抢个沙发吧</div>
            <div v-for="c in commentsMap[0] || []" :key="c.commentId" class="life-cmt-group">
              <div class="cmt-row" :id="`comment-${c.commentId}`" tabindex="-1"
                  :data-highlight="highlight === `comment-${c.commentId}` ? 'true' : undefined">
                <BotAvatar v-if="c.isBot || c.userId === QUANTABOT_USER_ID" size="md" />
                <img v-else class="av av28" :src="c.avatarUrl || '/assets/v4/avatar-2.jpg'" :alt="c.nickName" />
                <div class="cmt-row__main">
                  <span class="cmt-row__who">
                    {{ c.isBot ? 'QuantaBot' : c.nickName }}
                    <span v-if="c.isBot" class="ai-badge">AI</span>
                  </span>
                  <span>{{ c.content }}</span>
                  <div class="cmt-row__meta">
                    <span>{{ formatRelativeTime(c.createTime) }}</span>
                    <button
                      type="button"
                      @click="
                        replyingTo = {
                          parentId: c.commentId,
                          replyCommentId: c.commentId,
                          replyUserId: c.userId,
                          nickName: c.nickName,
                        }
                      "
                    >
                      回复
                    </button>
                    <button type="button" :class="{ 'is-liked': c.isLiked }" @click="toggleLikeComment(c)">
                      赞 {{ c.likeCount }}
                    </button>
                  </div>
                </div>
              </div>
              <div v-for="r in c.replyList || []" :key="r.commentId" class="cmt-row cmt-row--sub"
                  :id="`comment-${r.commentId}`" tabindex="-1"
                  :data-highlight="highlight === `comment-${r.commentId}` ? 'true' : undefined">
                <BotAvatar v-if="r.isBot || r.userId === QUANTABOT_USER_ID" size="xs" />
                <img v-else class="av av20" :src="r.avatarUrl || '/assets/v4/avatar-3.jpg'" :alt="r.nickName" />
                <div class="cmt-row__main">
                  <span class="cmt-row__who">{{ r.isBot ? 'QuantaBot' : r.nickName }}</span>
                  <span v-if="r.replyNickName" class="cmt-reply-to">回复 {{ r.replyNickName }}：</span>
                  <span>{{ r.content }}</span>
                  <div class="cmt-row__meta">
                    <span>{{ formatRelativeTime(r.createTime) }}</span>
                    <button type="button" :class="{ 'is-liked': r.isLiked }" @click="toggleLikeComment(r)">
                      赞 {{ r.likeCount }}
                    </button>
                    <button
                      v-if="auth.isLoggedIn && (r.userId === auth.user?.userId || isPostOwner)"
                      type="button"
                      @click="deleteCommentItem(r, 0, c)"
                    >
                      删除
                    </button>
                  </div>
                </div>
              </div>
              <button
                v-if="hasRepliesToLoad(c)"
                class="cmt-more"
                type="button"
                :disabled="replyPages[c.commentId]?.busy"
                  @click="loadMoreReplies(c, undefined)"
              >
                {{ replyPages[c.commentId]?.error ? '重试加载回复' : '加载更多回复' }}
              </button>
            </div>
            <button v-if="!isDemoMode && commentPages[0]?.more" class="cmt-more" type="button"
                :disabled="commentPages[0].busy" @click="loadComments()">
                {{ commentPages[0].error ? '重试加载评论' : '加载更多评论' }}
              </button>
              <div v-if="replyingTo" class="cmt-input-row">
              <input
                v-model="commentDraft"
                type="text"
                :disabled="submittingComment"
                :placeholder="`回复 @${replyingTo.nickName}…`"
                @keyup.enter="submitComment(undefined)"
              />
              <button class="btn-ghost" type="button" @click="replyingTo = null">取消</button>
              <button class="btn-cta" type="button" :disabled="submittingComment" @click="submitComment(undefined)">
                发送
              </button>
            </div>
          </div>
        </section>
      </template>

      <!-- 举报弹窗 -->
      <div v-if="reportModalOpen" class="modal-mask" @click.self="reportModalOpen = false">
        <div class="modal-card card">
          <div class="modal-card__hd">
            <h3>举报该内容</h3>
            <button type="button" @click="reportModalOpen = false">×</button>
          </div>
          <div class="report-opts">
            <label v-for="opt in REPORT_TYPES" :key="opt.value" class="report-opt">
              <input v-model="reportType" type="radio" :value="opt.value" />
              <span>{{ opt.label }}</span>
            </label>
          </div>
          <div class="modal-card__foot">
            <button class="btn-ghost" type="button" @click="reportModalOpen = false">取消</button>
            <button class="btn-cta" type="button" :disabled="reporting" @click="submitReport">
              {{ reporting ? '提交中…' : '提交举报' }}
            </button>
          </div>
        </div>
      </div>
    </template>

    <template #aside>
      <!-- 右栏作者卡 -->
      <div v-if="authorProfile" class="card author-card">
        <div class="author-card__top">
          <RouterLink :to="`/user/${authorProfile.userId}`">
            <img class="av av44" :src="authorProfile.avatarUrl" :alt="authorProfile.nickName" />
          </RouterLink>
          <div class="author-card__info">
            <div class="author-card__name">
              <RouterLink :to="`/user/${authorProfile.userId}`">{{ authorProfile.nickName }}</RouterLink>
              <VerifiedTick v-if="authorProfile.authStatus === 2" />
            </div>
            <div class="author-card__sub">
              {{
                authorProfile.authStatus === 2
                  ? [authorProfile.quantaDepartment, authorProfile.quantaBatch].filter(Boolean).join(' · ') || '已认证成员'
                  : '未认证成员'
              }}
            </div>
          </div>
        </div>
        <div class="author-card__nums">
          <div><b>{{ authorProfile.contentCount }}</b><span>发布</span></div>
          <div><b>{{ authorProfile.followingCount }}</b><span>关注</span></div>
          <div><b>{{ authorProfile.followerCount }}</b><span>粉丝</span></div>
        </div>
        <div class="author-card__btns">
          <button
            v-if="!authorProfile.isSelf"
            class="btn-ghost"
            :class="{ 'btn-ghost--done': authorProfile.isFollowed }"
            type="button"
            @click="toggleFollowAuthor"
          >
            {{ authorProfile.isFollowed ? '已关注' : '+ 关注作者' }}
          </button>
          <RouterLink class="btn-ghost" :to="`/user/${authorProfile.userId}`">TA 的主页</RouterLink>
        </div>
      </div>

      <HotRankCard title="相关热门讨论" more-text="热榜 ›" more-to="/hot" :items="relatedHot" />
      <QuantaBotCard variant="full" />
    </template>
  </AppShell>
</template>

<style scoped>
.state-note {
  padding: 10px 14px;
  margin: 0 0 12px;
  border-radius: 6px;
  background: var(--surface-soft);
  color: var(--ink);
}
[data-highlight="true"] {
  outline: 2px solid var(--accent, #e65012);
  outline-offset: 3px;
}

.crumb {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--ink-3);
  padding: 2px 2px 0;
}
.crumb a:hover {
  color: var(--brand-text);
}
.crumb span {
  color: var(--muted);
}

.q-card {
  padding: 22px 24px 20px;
}
.q-title {
  font-size: 20px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.45;
  margin-top: 14px;
}
.q-body {
  margin-top: 14px;
  font-size: 14px;
  color: var(--ink-2);
  line-height: 1.75;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.q-media {
  margin-top: 14px;
  max-width: 360px;
}
.q-media .photo {
  width: 360px;
  height: 225px;
  cursor: zoom-in;
}
.q-media--multi {
  max-width: 100%;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}
.q-media--multi .photo {
  width: 100%;
  height: 168px;
}
.q-tags {
  margin-top: 16px;
}
.q-actions {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px solid var(--line);
  display: flex;
  align-items: center;
  gap: 18px;
  font-size: 13px;
  color: var(--ink-3);
}
.q-actions__right {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 14px;
}

.composer-mini {
  padding: 12px 20px;
  display: flex;
  align-items: center;
  gap: 12px;
}
.composer-mini__input {
  flex: 1;
  height: 36px;
  padding: 0 14px;
  border-radius: 8px;
  background: var(--surface-soft);
  border: 1px solid var(--line-input);
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  color: var(--ink-3);
  text-align: left;
  transition: border-color 0.15s ease;
}
.composer-mini__input:hover {
  border-color: var(--brand);
}
.composer-mini__hint {
  font-size: 12px;
  color: var(--muted);
}

.composer-full {
  padding: 16px 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.composer-full__hd {
  display: flex;
  align-items: center;
  gap: 10px;
}
.composer-full__title {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
}
.composer-full__cnt {
  margin-left: auto;
  font-size: 12px;
  color: var(--ink-3);
  font-variant-numeric: tabular-nums;
}
.composer-at {
  padding: 2px 8px;
  border-radius: 5px;
  background: var(--brand-soft);
  color: var(--brand-text);
  font-size: 12px;
  font-weight: 500;
}
.composer-full__ta {
  width: 100%;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px solid var(--line-input);
  background: var(--surface-soft);
  color: var(--ink);
  font-size: 14px;
  line-height: 1.7;
  resize: vertical;
  outline: none;
}
.composer-full__ta:focus {
  border-color: var(--brand);
  background: var(--surface);
}
.composer-full__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.composer-full__tip {
  font-size: 12px;
  color: var(--ink-3);
}
.composer-full__btns {
  display: flex;
  gap: 8px;
}

.ans-hd {
  padding: 14px 24px;
  border-bottom: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.ans-hd h4 {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
}
.ans-item {
  padding: 20px 24px;
  border-bottom: 1px solid var(--line);
}
.ans-item:last-child {
  border-bottom: 0;
}
.ans-body {
  margin-top: 12px;
  font-size: 14px;
  color: var(--ink-2);
  line-height: 1.75;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.bot-ans {
  background: var(--surface-soft);
}
.bot-ans__note {
  font-size: 12px;
  color: var(--ink-3);
}

.cmt-box {
  margin-top: 14px;
  padding: 14px 16px;
  border-radius: 8px;
  background: var(--surface-soft);
  border: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.life-cmt-wrap {
  padding: 16px 24px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.life-cmt-group {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line);
}
.life-cmt-group:last-of-type {
  border-bottom: 0;
  padding-bottom: 0;
}
.cmt-empty {
  font-size: 13px;
  color: var(--ink-3);
  padding: 4px 0;
}
.cmt-row {
  display: flex;
  gap: 9px;
  align-items: flex-start;
}
.cmt-row--sub {
  padding-left: 29px;
}
.cmt-row__main {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  color: var(--ink-2);
  line-height: 1.6;
}
.cmt-row__who {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--ink);
  font-weight: 600;
  margin-right: 6px;
}
.cmt-role {
  padding: 0 5px;
  line-height: 16px;
  font-size: 11px;
}
.cmt-reply-to {
  color: var(--ink-3);
}
.cmt-row__meta {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-top: 4px;
  font-size: 12px;
  color: var(--ink-3);
}
.cmt-row__meta button {
  font-size: 12px;
  color: var(--ink-3);
}
.cmt-row__meta button:hover,
.cmt-row__meta button.is-liked {
  color: var(--brand-text);
}
.cmt-more {
  align-self: flex-start;
  font-size: 12px;
  color: var(--ink-3);
  padding-left: 29px;
}
.cmt-more:hover {
  color: var(--brand-text);
}
.cmt-input-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
}
.cmt-input-row input {
  flex: 1;
  min-width: 0;
  height: 32px;
  padding: 0 12px;
  border-radius: 6px;
  border: 1px solid var(--line-input);
  background: var(--surface);
  color: var(--ink);
  font-size: 13px;
  outline: none;
}
.cmt-input-row input:focus {
  border-color: var(--brand);
}
.cmt-input-row .btn-cta,
.cmt-input-row .btn-ghost {
  height: 32px;
  padding: 0 12px;
  font-size: 12px;
}

.author-card {
  padding: 16px;
}
.author-card__top {
  display: flex;
  align-items: center;
  gap: 10px;
}
.author-card__info {
  flex: 1;
  min-width: 0;
}
.author-card__name {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
  display: flex;
  align-items: center;
  gap: 5px;
}
.author-card__sub {
  font-size: 12px;
  color: var(--ink-3);
  margin-top: 2px;
}
.author-card__nums {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  margin: 12px 0;
  padding: 10px 0;
  border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  text-align: center;
}
.author-card__nums div + div {
  border-left: 1px solid var(--line);
}
.author-card__nums b {
  display: block;
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
  line-height: 1.3;
}
.author-card__nums span {
  font-size: 12px;
  color: var(--ink-3);
}
.author-card__btns {
  display: flex;
  gap: 8px;
}
.author-card__btns .btn-ghost {
  flex: 1;
  height: 32px;
  justify-content: center;
}

.modal-mask {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(15, 17, 21, 0.55);
  display: flex;
  align-items: center;
  justify-content: center;
}
.modal-card {
  width: 400px;
  padding: 20px 22px;
}
.modal-card__hd {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 14px;
}
.modal-card__hd h3 {
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
}
.modal-card__hd button {
  font-size: 20px;
  color: var(--ink-3);
}
.report-opts {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 18px;
}
.report-opt {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--ink-2);
  cursor: pointer;
}
.modal-card__foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
.state-gate {
  padding: 44px 32px;
  text-align: center;
}
.state-gate h2 {
  font-size: 18px;
  font-weight: 600;
  color: var(--ink);
}
.state-gate p {
  margin-top: 10px;
  font-size: 14px;
  color: var(--ink-2);
  line-height: 1.7;
}
.state-gate__actions {
  margin-top: 20px;
  display: flex;
  justify-content: center;
  gap: 10px;
}
.empty-ans {
  padding: 36px 24px;
  text-align: center;
  font-size: 13px;
  color: var(--ink-3);
}
</style>
