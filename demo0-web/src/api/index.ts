import { createIdempotencyKey, request } from './http'
import type { SubmissionScene, SubmissionStatus } from '@/utils/submission'
import type {
  AnswerVO,
  CommentPageVO,
  ContentVO,
  NotificationUnreadCountsVO,
  NotificationVO,
  PageVO,
  RagSearchResponse,
  RecommendPageVO,
  SearchTrendingVO,
  SecurityContextVO,
  UserAuthDTO,
  UserAuthStatusVO,
  UserAuthVO,
  UserInfoDTO,
  UserInfoVO,
  UserLoginVO,
  UserProfileVO,
} from '@/types/models'

export function extractPageList<T>(page?: PageVO<T> | null): T[] {
  if (!page) return []
  return page.list ?? page.records ?? []
}

export function getSubmissionStatus<T>(scene: SubmissionScene, key: string) {
  return request<SubmissionStatus<T>>({
    url: '/submission/status', method: 'GET', params: { scene }, headers: { 'Idempotency-Key': key },
  })
}

export const authApi = {
  createWebLogin() {
    return request<{ id: string; browserProof: string; expiresAt: string; qrImage: string }>({
      url: '/user/web-login/challenges',
      method: 'POST',
    })
  },
  exchangeWebLogin(id: string, browserProof: string) {
    return request<{ status: 'PENDING' | 'EXPIRED' | 'SUCCEEDED'; user?: UserLoginVO }>({
      url: '/user/web-login/challenges/' + encodeURIComponent(id) + '/exchange',
      method: 'POST',
      data: { browserProof },
    })
  },
  devLogin(code: string, nickName?: string, avatarUrl?: string) {
    return request<UserLoginVO>({
      url: '/user/login',
      method: 'POST',
      data: { code, nickName, avatarUrl },
    })
  },
  logout() {
    return request<void>({ url: '/user/logout', method: 'POST' })
  },
  getUserInfo() {
    return request<UserInfoVO>({ url: '/user/info', method: 'GET' })
  },
  updateUserInfo(dto: UserInfoDTO) {
    return request<void>({ url: '/user/info/update', method: 'PUT', data: dto })
  },
  getSecurityContext() {
    return request<SecurityContextVO>({ url: '/user/security-context', method: 'GET' })
  },
  getProfile(userId: number) {
    return request<UserProfileVO>({ url: `/user/${userId}/profile`, method: 'GET' })
  },
  getAuthStatus() {
    return request<UserAuthStatusVO>({ url: '/user/auth/status', method: 'GET' })
  },
  getAuthDetail() {
    return request<UserAuthVO>({ url: '/user/auth/detail', method: 'GET' })
  },
  submitAuth(dto: UserAuthDTO) {
    return request<UserAuthVO>({ url: '/user/auth/add', method: 'POST', data: dto })
  },
}

export const userApi = {
  myContents(params: { current?: number; size?: number; auditStatus?: string }) {
    return request<PageVO<ContentVO>>({ url: '/user/content/my/list', method: 'GET', params })
  },
  myLiked(params: { current?: number; size?: number }) {
    return request<PageVO<ContentVO>>({ url: '/user/content/my/liked', method: 'GET', params })
  },
  myCollect(params: { current?: number; size?: number }) {
    return request<PageVO<ContentVO>>({ url: '/user/content/my/collect', method: 'GET', params })
  },
  myBrowseHistory(params: { current?: number; size?: number }) {
    return request<PageVO<ContentVO>>({ url: '/user/content/my/browseHistory', method: 'GET', params })
  },
  clearBrowseHistory() {
    return request<void>({ url: '/user/browse/history/clear', method: 'DELETE' })
  },
  userContents(userId: number, params: { current?: number; size?: number }) {
    return request<PageVO<ContentVO>>({ url: `/user/${userId}/contents`, method: 'GET', params })
  },
}

export const contentApi = {
  browse(params: {
    topicId?: string
    contentType?: 1 | 2
    answerStatus?: 'ALL' | 'UNANSWERED' | 'ACCEPTED'
    sort?: 'NEW' | 'HOT'
    current?: number
    size?: number
  }) {
    return request<PageVO<ContentVO>>({ url: '/content/browse', method: 'GET', params })
  },
  recommend(params: {
    scene?: string
    contentType?: number
    pageSize?: number
    lastScore?: number
    offset?: number
    feedSessionId?: string
    pageCursor?: string
  }) {
    return request<RecommendPageVO>({
      url: '/content/recommend',
      method: 'GET',
      params,
    })
  },
  followFeed(params: { lastId?: number; offset?: number; pageSize?: number; contentType?: number }) {
    return request<RecommendPageVO>({
      url: '/follow/feed',
      method: 'GET',
      params,
    })
  },
  detail(contentId: number) {
    return request<ContentVO>({ url: `/content/detail/${contentId}`, method: 'GET' })
  },
  delete(contentId: number) {
    return request<void>({ url: `/content/delete/${contentId}`, method: 'DELETE' })
  },
  like(contentId: number, liked: boolean) {
    return request<{ isLiked?: boolean; likedCount?: number; liked?: boolean; likeCount?: number }>({
      url: `/content/like/${contentId}`,
      method: 'POST',
      data: { liked },
    })
  },
  collect(contentId: number, collected: boolean) {
    return request<{ isCollect?: boolean; collectCount?: number; collected?: boolean }>({
      url: `/content/collect/${contentId}`,
      method: 'POST',
      data: { collected },
    })
  },
  report(contentId: number, reportType: number) {
    return request<void>({
      url: '/content/report',
      method: 'POST',
      data: { contentId, reportType },
    })
  },
  publish(
    data: { contentType: number; title: string; content: string; images?: string[] },
    idempotencyKey = createIdempotencyKey()
  ) {
    return request<ContentVO>({
      url: '/content/publish',
      method: 'POST',
      data,
      headers: { 'Idempotency-Key': idempotencyKey },
    })
  },
}

export const answerApi = {
  list(questionId: number) {
    return request<AnswerVO[]>({ url: `/answer/list/${questionId}`, method: 'GET' })
  },
  publish(data: { questionId: number; content: string }, idempotencyKey = createIdempotencyKey()) {
    return request<AnswerVO>({
      url: '/answer/publish',
      method: 'POST',
      data,
      headers: { 'Idempotency-Key': idempotencyKey },
    })
  },
  accept(answerId: number) {
    return request<void>({ url: `/answer/accept/${answerId}`, method: 'POST' })
  },
  like(answerId: number, liked: boolean) {
    return request<{ isLiked?: boolean; likedCount?: number; liked?: boolean; likeCount?: number }>({
      url: `/answer/like/${answerId}`,
      method: 'POST',
      data: { liked },
    })
  },
  delete(answerId: number) {
    return request<void>({ url: `/answer/${answerId}`, method: 'DELETE' })
  },
}

export const commentApi = {
  list(params: { contentId: number; answerId?: number; pageNum?: number; pageSize?: number; sortType?: 1 | 2 }) {
    return request<CommentPageVO>({ url: '/comment/list', method: 'GET', params })
  },
  replyList(params: {
    parentCommentId: number
    contentId: number
    answerId?: number
    pageNum?: number
    pageSize?: number
    sortType?: 1 | 2
  }) {
    return request<CommentPageVO>({ url: '/comment/replyList', method: 'GET', params })
  },
  send(
    data: {
      contentId: number
      answerId?: number | null
      parentId?: number | null
      replyCommentId?: number | null
      replyUserId?: number | null
      content: string
      imageUrls?: string[]
      mentionBot?: boolean
    },
    idempotencyKey = createIdempotencyKey()
  ) {
    return request<number>({
      url: '/comment/send',
      method: 'POST',
      data,
      headers: { 'Idempotency-Key': idempotencyKey },
    })
  },
  like(commentId: number, liked: boolean) {
    return request<{ isLiked?: boolean; likedCount?: number; liked?: boolean; likeCount?: number }>({
      url: `/comment/like/${commentId}`,
      method: 'POST',
      data: { liked },
    })
  },
  delete(commentId: number) {
    return request<void>({ url: `/comment/delete/${commentId}`, method: 'DELETE' })
  },
}

export const uploadApi = {
  uploadImage(file: File) {
    const form = new FormData()
    form.append('file', file)
    return request<string>({
      url: '/common/upload',
      method: 'POST',
      data: form,
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
}

export const followApi = {
  setFollow(userId: number, followed: boolean) {
    return request<{ followed: boolean }>({
      url: `/follow/${userId}`,
      method: 'POST',
      data: { followed },
    })
  },
}

export const searchApi = {
  trending() {
    return request<SearchTrendingVO>({ url: '/search/trending', method: 'GET' })
  },
  searchContent(params: {
    orderBy?: 'relevance' | 'latest' | 'hot'
    keyword: string
    contentType?: number
    sortType?: string
    current?: number
    pageSize?: number
  }) {
    return request<PageVO<ContentVO>>({
      url: '/search/content',
      method: 'GET',
      params,
    })
  },
  historyKeywords() {
    return request<string[]>({ url: '/search/history/keywords', method: 'GET' })
  },
  clearHistory() {
    return request<void>({ url: '/search/history/clear', method: 'DELETE' })
  },
  deleteOneHistory(id: number) {
    return request<void>({ url: `/search/history/deleteOne/${id}`, method: 'DELETE' })
  },
}

export const ragApi = {
  search(data: { query: string; contentType?: number | null; enableAi?: boolean }) {
    return request<RagSearchResponse>({
      url: '/rag/search',
      method: 'POST',
      data,
    })
  },
}

export const notificationApi = {
  list(params: { page?: number; pageSize?: number; category?: string }) {
    return request<PageVO<NotificationVO>>({ url: '/notification/list', method: 'GET', params })
  },
  unreadCount() {
    return request<number>({ url: '/notification/unreadCount', method: 'GET' })
  },
  unreadCounts() {
    return request<NotificationUnreadCountsVO>({ url: '/notification/unreadCounts', method: 'GET' })
  },
  markAsRead(id: number) {
    return request<void>({ url: `/notification/read/${id}`, method: 'PUT' })
  },
  markAllAsRead() {
    return request<void>({ url: '/notification/readAll', method: 'PUT' })
  },
}
