export interface ApiResult<T> {
  code: number
  msg: string
  data: T
}

export interface PageVO<T> {
  list: T[]
  records?: T[]
  total: number
  totalPage?: number
  pageNum?: number
  pageSize?: number
  hasMore?: boolean
}

export interface UserLoginVO {
  id: number
  openid?: string
  token: string
  nickName: string
  avatarUrl: string
}

export interface UserInfoVO {
  avatarUrl: string
  nickName: string
}

export interface UserInfoDTO {
  avatarUrl?: string
  nickName: string
}

export interface SecurityContextVO {
  userId: number
  roles: string[]
  authorities: string[]
  verified: boolean
}

export interface UserProfileVO {
  userId: number
  nickName: string
  avatarUrl: string
  /** 0-未认证 1-审核中 2-已认证 3-审核不通过 */
  authStatus: number
  quantaDepartment?: string
  quantaBatch?: string
  contentCount: number
  followingCount: number
  followerCount: number
  isFollowed: boolean
  isSelf: boolean
}

export interface UserAuthStatusVO {
  /** -1-未认证过 0-待审核 1-审核通过 2-审核驳回 */
  auditStatus: number
  auditRemark?: string
}

export interface UserAuthDTO {
  /** 1-在校成员 2-历届校友 */
  identityType: number
  realName: string
  schoolId: string
  quantaBatch: string
  quantaDepartment: string
}

export interface UserAuthVO {
  authId?: number
  userId?: number
  identityType: number
  realName: string
  schoolId: string
  quantaBatch: string
  quantaDepartment: string
  auditStatus?: number
  auditRemark?: string
  auditTime?: string
  createTime?: string
}

export interface ContentQuote {
  authorName: string
  authorMeta?: string
  text: string
  isBot?: boolean
}

export interface EventMeta {
  time: string
  place: string
  joined: number
  limit: number
  userJoined?: boolean
}

export interface ContentVO {
  contentId: number
  /** 1-校园生活 2-专业问答 */
  contentType: number
  title: string
  content: string
  publishUserId: number
  /** 0-待审核 1-已通过 2-已驳回 */
  auditStatus?: number
  createTime: string
  images?: string[]
  avatarUrl?: string
  nickName: string
  quantaDepartment?: string
  quantaBatch?: string
  liked: number
  isLiked?: boolean
  isCollected?: boolean
  commentCount: number
  collectCount: number
  /* 前端增强展示字段（后端部分缺省时可平滑展示） */
  verified?: boolean
  accepted?: boolean
  location?: string
  tags?: string[]
  quote?: ContentQuote
  event?: EventMeta
  heatLabel?: string
  rankTrend?: string
  isNewHot?: boolean
}

export interface AnswerVO {
  answerId: number
  questionId: number
  userId: number
  nickName: string
  avatarUrl?: string
  quantaDepartment?: string
  quantaBatch?: string
  content: string
  likeCount: number
  commentCount: number
  isAccepted: number
  auditStatus?: number
  createTime: string
  isLiked?: boolean
  isBot?: boolean
}

export interface CommentItem {
  commentId: number
  userId: number
  contentId?: number
  answerId?: number | null
  parentId?: number | null
  replyUserId?: number | null
  content: string
  createTime: string
  likeCount: number
  replyCount?: number
  isLiked?: boolean
  isBot?: boolean
  isContentAuthor?: boolean
  isAnswerAuthor?: boolean
  avatarUrl?: string
  nickName: string
  quantaDepartment?: string
  quantaBatch?: string
  replyNickName?: string
  replyList?: CommentItem[]
}

export interface CommentPageVO {
  pageNum: number
  pageSize: number
  total: number
  hasMore: boolean
  list: CommentItem[]
}

export interface RecommendPageVO {
  list: ContentVO[]
  minScore?: number
  offset?: number
  hasMore?: boolean
  feedSessionId?: string
  nextCursor?: string
  recommendationState?: string
  canRevisit?: boolean
}

export interface HotQuestionVO {
  contentId: number
  title: string
  liked: number
  subText?: string
}

export interface HotAlumniVO {
  userId: number
  nickName: string
  avatarUrl?: string
  quantaDepartment?: string
  quantaBatch?: string
  isFollowed?: boolean
}

export interface SearchTrendingVO {
  hotKeywords: string[]
  hotQuestions: HotQuestionVO[]
  hotAlumni: HotAlumniVO[]
}

export interface RagAnswer {
  enabled: boolean
  content?: string | null
  reason?: string | null
}

export interface RagSearchResponse {
  aiAnswer?: RagAnswer | null
  list: ContentVO[]
  total: number
  hasMore: boolean
}

export interface NotificationUnreadCountsVO {
  like: number
  follow: number
  comment: number
  audit: number
  other: number
}

export interface NotificationVO {
  id: number
  actorUserId?: number | null
  type: string
  typeDesc: string
  content: string
  payload?: string | null
  isRead: number
  createTime: string
  /* 前端解析/回退展示字段 */
  actorName?: string
  actorAvatar?: string
  actorMeta?: string
  isBot?: boolean
  quoteText?: string
  targetContentId?: number
  followedBack?: boolean
}

export const QUANTABOT_USER_ID = 10000
