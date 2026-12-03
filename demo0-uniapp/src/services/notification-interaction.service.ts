/** 互动通知展示与目标定位：只读已有公开接口，不改变通知/审核契约。 */
import { CONTENT_TYPE_LIFE, CONTENT_TYPE_PROFESSIONAL } from '../constants/content';
import { ROUTES } from '../constants/route';
import type { CommentItemModel } from '../types/comment';
import type { NotificationItemModel } from '../types/notification';
import type { UserProfileVO } from '../types/user';
import { commentListFinished } from '../utils/detail-shared';
import { formatRelativeTime } from '../utils/format';
import { normalizeImages, withDefaultAvatar } from '../utils/image';
import type { RequestResult } from '../utils/request';
import { getToken } from '../utils/storage';
import { getAnswerDetail, getAnswerList } from './answer.service';
import { getCommentList, getReplyList, mapCommentPageToItems } from './comment.service';
import { getContentDetail } from './content.service';
import { getUserProfile } from './user.service';

const PAGE_SIZE = 10;

export interface NotificationTarget {
  contentId: number;
  contentType: number;
  answerId?: number;
  commentId?: number;
  comment?: CommentItemModel;
  root?: CommentItemModel;
  /** 定位时已加载的一级评论页，详情页可直接采用并继续分页。 */
  comments?: CommentItemModel[];
  pageNum?: number;
  finished?: boolean;
  quote?: string;
}

/** 页面间短期传递已查到的楼层，避免进入详情再次扫描；直接链接仍走真实查询。 */
const pendingTargets = new Map<string, { target: NotificationTarget; expiresAt: number; token?: string }>();
function targetKey(contentId: number, commentId: number, answerId?: number) {
  return `${contentId}:${answerId || 0}:${commentId}`;
}
export function rememberNotificationTarget(target: NotificationTarget): void {
  const now = Date.now();
  const token = getToken();
  for (const [key, value] of pendingTargets) {
    if (value.expiresAt < now || value.token !== token) pendingTargets.delete(key);
  }
  if (target.commentId && target.comments) {
    pendingTargets.set(targetKey(target.contentId, target.commentId, target.answerId), { target, expiresAt: now + 90000, token });
  }
}
export function takeNotificationTarget(contentId: number, commentId: number, answerId?: number): NotificationTarget | undefined {
  const key = targetKey(contentId, commentId, answerId);
  const stored = pendingTargets.get(key);
  pendingTargets.delete(key);
  return stored && stored.token === getToken() && stored.expiresAt >= Date.now() ? stored.target : undefined;
}

export interface InteractionNotificationRow extends NotificationItemModel {
  actorName: string;
  actorAvatar: string;
  actorLetter: string;
  actorIsAuthor: boolean;
  isFollowed: boolean;
  profileReady: boolean;
  isSelf: boolean;
  timeText: string;
  eventText: string;
  cover: string;
  commentText: string;
  quote: string;
  liked: boolean;
  target?: NotificationTarget;
  targetError: string;
}

export function notificationPositiveId(value: unknown): number | undefined {
  if (typeof value !== 'number' && typeof value !== 'string') return undefined;
  const number = Number(value);
  return Number.isSafeInteger(number) && number > 0 ? number : undefined;
}

function payloadOf(item: NotificationItemModel): Record<string, unknown> {
  try {
    const value = JSON.parse(item.payload || '{}');
    return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  } catch { return {}; }
}

/** 只生成已注册的内部详情地址；评论不会降级成不相关的帖子跳转。 */
export function notificationTargetUrl(target: NotificationTarget): string {
  const route = target.answerId
    ? `${ROUTES.ANSWER_DETAIL}?questionId=${target.contentId}&answerId=${target.answerId}`
    : `${target.contentType === CONTENT_TYPE_LIFE ? ROUTES.DETAIL_LIFE : ROUTES.DETAIL_PRO}?contentId=${target.contentId}`;
  return route + (target.commentId ? `&commentId=${target.commentId}` : '');
}

export function baseNotificationRow(item: NotificationItemModel): InteractionNotificationRow {
  const events: Record<string, string> = {
    LIKE_CONTENT: '赞了你的帖子', LIKE_ANSWER: '赞了你的回答', LIKE_COMMENT: '赞了你的评论',
    USER_FOLLOW: '开始关注你了', COMMENT_ON_CONTENT: '评论了你的帖子',
    COMMENT_ON_ANSWER: '评论了你的回答', COMMENT_REPLY: '回复了你的评论',
    COMMENT_MENTION: '在评论中提到了你',
  };
  return {
    ...item, actorName: '用户', actorAvatar: '', actorLetter: '用', actorIsAuthor: false, isFollowed: false,
    profileReady: false, isSelf: false, timeText: formatRelativeTime(item.createTime),
    eventText: events[item.type] || item.typeDesc || '互动消息', cover: '', commentText: '', quote: '',
    liked: false, targetError: '',
  };
}

/** 每次刷新使用独立上下文；相同用户、帖子、评论页并发查询去重，失败可重试。 */
export function createNotificationContext(active: () => boolean = () => true) {
  const cache = new Map<string, Promise<unknown>>();
  function read<T>(key: string, work: () => Promise<RequestResult<T>>): Promise<T> {
    const existing = cache.get(key);
    if (existing) return existing as Promise<T>;
    const result = work().then(response => {
      if (!response.ok) throw new Error(response.message || '查询失败，请重试');
      return response.data;
    }).catch(error => { cache.delete(key); throw error; });
    cache.set(key, result);
    return result;
  }
  function checkActive() {
    if (!active()) throw new Error('页面已更新');
  }

  async function findInThread(contentId: number, commentId: number, answerId?: number): Promise<NotificationTarget | null> {
    const comments: CommentItemModel[] = [];
    const seen = new Set<number>();
    for (let pageNum = 1; ; pageNum++) {
      checkActive();
      const data = await read(`comments:${contentId}:${answerId || 0}:${pageNum}`, () => getCommentList({
        contentId, answerId, pageNum, pageSize: PAGE_SIZE,
      }));
      const batch = mapCommentPageToItems(data);
      const fresh = batch.filter(root => !seen.has(root.commentId));
      fresh.forEach(root => seen.add(root.commentId));
      comments.push(...fresh);
      const finished = commentListFinished(data, batch.length) || !fresh.length;
      for (const root of fresh) {
        checkActive();
        let comment = root.commentId === commentId ? root : root.replies?.find(reply => reply.commentId === commentId);
        if (!comment && (root.replyCount || 0) > (root.replies?.length || 0)) {
          const replies = [...(root.replies || [])];
          const replyIds = new Set(replies.map(reply => reply.commentId));
          for (let replyPage = 1; ; replyPage++) {
            checkActive();
            const replyData = await read(`replies:${root.commentId}:${replyPage}`, () => getReplyList({
              contentId, answerId, parentCommentId: root.commentId, pageNum: replyPage, pageSize: PAGE_SIZE,
            }));
            const rows = mapCommentPageToItems(replyData).map(reply => ({ ...reply, parentId: root.commentId }));
            const newRows = rows.filter(reply => !replyIds.has(reply.commentId));
            newRows.forEach(reply => replyIds.add(reply.commentId));
            replies.push(...newRows);
            comment = replies.find(reply => reply.commentId === commentId);
            if (comment || commentListFinished(replyData, rows.length) || !rows.length) break;
          }
          root.replies = replies;
        }
        if (comment) return { contentId, contentType: answerId ? CONTENT_TYPE_PROFESSIONAL : CONTENT_TYPE_LIFE,
          answerId, commentId, comment, root, comments, pageNum, finished };
      }
      if (finished) return null;
    }
  }

  async function findComment(contentId: number, contentType: number, commentId: number, answerId?: number): Promise<NotificationTarget> {
    const answerIds: (number | undefined)[] = contentType === CONTENT_TYPE_LIFE ? [undefined] : answerId ? [answerId]
      : (await read(`answers:${contentId}`, () => getAnswerList(contentId)))
        .map(answer => notificationPositiveId(answer.answerId)).filter((id): id is number => !!id);
    for (const id of answerIds) {
      const found = await findInThread(contentId, commentId, id);
      if (found) return { ...found, contentType };
    }
    throw new Error('该评论已删除或暂不可见');
  }

  async function resolveTarget(item: NotificationItemModel): Promise<NotificationTarget> {
    const payload = payloadOf(item);
    const contentId = notificationPositiveId(payload.contentId);
    if (!contentId) throw new Error('通知内容暂不可用');
    const content = await read(`content:${contentId}`, () => getContentDetail(contentId));
    const contentType = Number(content.contentType);
    if (contentType !== CONTENT_TYPE_LIFE && contentType !== CONTENT_TYPE_PROFESSIONAL) throw new Error('内容类型暂不可用');
    const answerId = notificationPositiveId(payload.answerId);
    const commentId = notificationPositiveId(payload.commentId);
    if (item.type === 'LIKE_COMMENT' || item.type.startsWith('COMMENT_')) {
      if (!commentId) throw new Error('通知评论暂不可用');
      const found = await findComment(contentId, contentType, commentId, answerId);
      const repliedId = notificationPositiveId(payload.replyCommentId);
      const quoted = repliedId === found.root?.commentId ? found.root : found.root?.replies?.find(reply => reply.commentId === repliedId);
      return { ...found, quote: quoted?.content || content.title || '' };
    }
    if (item.type === 'LIKE_ANSWER') {
      if (!answerId || contentType !== CONTENT_TYPE_PROFESSIONAL) throw new Error('通知回答暂不可用');
      const answer = await read(`answer:${answerId}`, () => getAnswerDetail(answerId));
      if (Number(answer.questionId) !== contentId) throw new Error('回答归属已失效');
      return { contentId, contentType, answerId, quote: answer.content || '' };
    }
    return { contentId, contentType, quote: content.title || '' };
  }

  async function hydrateOne(item: NotificationItemModel): Promise<InteractionNotificationRow> {
    const row = baseNotificationRow(item);
    const actorId = notificationPositiveId(item.actorUserId);
    const profileWork = actorId ? read(`user:${actorId}`, () => getUserProfile(actorId)) : Promise.resolve(null);
    const targetWork = item.type === 'USER_FOLLOW' ? Promise.resolve(null) : resolveTarget(item);
    const [profileResult, targetResult] = await Promise.allSettled([profileWork, targetWork]);
    if (profileResult.status === 'fulfilled' && profileResult.value) {
      const profile: UserProfileVO = profileResult.value;
      row.actorName = profile.nickName || profile.nickname || '用户';
      row.actorLetter = row.actorName.slice(0, 1);
      row.actorAvatar = withDefaultAvatar(profile.avatarUrl);
      row.isFollowed = profile.isFollowed === true;
      row.profileReady = typeof profile.isFollowed === 'boolean';
      row.isSelf = profile.isSelf === true;
    }
    if (targetResult.status === 'fulfilled' && targetResult.value) {
      row.target = targetResult.value;
      const content = await read(`content:${row.target.contentId}`, () => getContentDetail(row.target!.contentId));
      row.cover = normalizeImages(content.images)[0] || '';
      row.actorIsAuthor = actorId === Number(content.publishUserId);
      row.commentText = row.target.comment?.content || '';
      row.quote = item.type === 'LIKE_COMMENT' ? row.commentText : row.target.quote || '';
      row.liked = row.target.comment?.liked === true;
    } else if (targetResult.status === 'rejected') row.targetError = targetResult.reason instanceof Error ? targetResult.reason.message : '内容暂不可用';
    return row;
  }

  async function hydrate(items: NotificationItemModel[]): Promise<InteractionNotificationRow[]> {
    const result = new Array<InteractionNotificationRow>(items.length);
    let next = 0;
    await Promise.all(Array.from({ length: Math.min(3, items.length) }, async () => {
      while (next < items.length && active()) {
        const index = next++;
        result[index] = await hydrateOne(items[index]);
      }
    }));
    return result;
  }
  return { hydrate, resolveTarget, findComment };
}
