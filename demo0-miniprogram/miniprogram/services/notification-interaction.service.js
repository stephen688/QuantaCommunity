"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.rememberNotificationTarget = rememberNotificationTarget;
exports.takeNotificationTarget = takeNotificationTarget;
exports.notificationPositiveId = notificationPositiveId;
exports.notificationTargetUrl = notificationTargetUrl;
exports.baseNotificationRow = baseNotificationRow;
exports.createNotificationContext = createNotificationContext;
/** 互动通知展示与目标定位：只读已有公开接口，不改变通知/审核契约。 */
const content_1 = require("../constants/content");
const route_1 = require("../constants/route");
const detail_shared_1 = require("../utils/detail-shared");
const format_1 = require("../utils/format");
const image_1 = require("../utils/image");
const answer_service_1 = require("./answer.service");
const comment_service_1 = require("./comment.service");
const content_service_1 = require("./content.service");
const user_service_1 = require("./user.service");
const PAGE_SIZE = 10;
/** 页面间短期传递已查到的楼层，避免进入详情再次扫描；直接链接仍走真实查询。 */
const pendingTargets = new Map();
function targetKey(contentId, commentId, answerId) {
    return `${contentId}:${answerId || 0}:${commentId}`;
}
function rememberNotificationTarget(target) {
    const now = Date.now();
    for (const [key, value] of pendingTargets)
        if (value.expiresAt < now)
            pendingTargets.delete(key);
    if (target.commentId && target.comments)
        pendingTargets.set(targetKey(target.contentId, target.commentId, target.answerId), { target, expiresAt: now + 90000 });
}
function takeNotificationTarget(contentId, commentId, answerId) {
    const key = targetKey(contentId, commentId, answerId);
    const stored = pendingTargets.get(key);
    pendingTargets.delete(key);
    return stored && stored.expiresAt >= Date.now() ? stored.target : undefined;
}
function notificationPositiveId(value) {
    if (typeof value !== 'number' && typeof value !== 'string')
        return undefined;
    const number = Number(value);
    return Number.isSafeInteger(number) && number > 0 ? number : undefined;
}
function payloadOf(item) {
    try {
        const value = JSON.parse(item.payload || '{}');
        return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
    }
    catch {
        return {};
    }
}
/** 只生成已注册的内部详情地址；评论不会降级成不相关的帖子跳转。 */
function notificationTargetUrl(target) {
    const route = target.answerId
        ? `${route_1.ROUTES.ANSWER_DETAIL}?questionId=${target.contentId}&answerId=${target.answerId}`
        : `${target.contentType === content_1.CONTENT_TYPE_LIFE ? route_1.ROUTES.DETAIL_LIFE : route_1.ROUTES.DETAIL_PRO}?contentId=${target.contentId}`;
    return route + (target.commentId ? `&commentId=${target.commentId}` : '');
}
function baseNotificationRow(item) {
    const events = {
        LIKE_CONTENT: '赞了你的帖子', LIKE_ANSWER: '赞了你的回答', LIKE_COMMENT: '赞了你的评论',
        USER_FOLLOW: '开始关注你了', COMMENT_ON_CONTENT: '评论了你的帖子',
        COMMENT_ON_ANSWER: '评论了你的回答', COMMENT_REPLY: '回复了你的评论',
        COMMENT_MENTION: '在评论中提到了你',
    };
    return {
        ...item, actorName: '用户', actorAvatar: '', actorLetter: '用', actorIsAuthor: false, isFollowed: false,
        profileReady: false, isSelf: false, timeText: (0, format_1.formatRelativeTime)(item.createTime),
        eventText: events[item.type] || item.typeDesc || '互动消息', cover: '', commentText: '', quote: '',
        liked: false, targetError: '',
    };
}
/** 每次刷新使用独立上下文；相同用户、帖子、评论页并发查询去重，失败可重试。 */
function createNotificationContext(active = () => true) {
    const cache = new Map();
    function read(key, work) {
        const existing = cache.get(key);
        if (existing)
            return existing;
        const result = work().then(response => {
            if (!response.ok)
                throw new Error(response.message || '查询失败，请重试');
            return response.data;
        }).catch(error => { cache.delete(key); throw error; });
        cache.set(key, result);
        return result;
    }
    function checkActive() {
        if (!active())
            throw new Error('页面已更新');
    }
    async function findInThread(contentId, commentId, answerId) {
        const comments = [];
        const seen = new Set();
        for (let pageNum = 1;; pageNum++) {
            checkActive();
            const data = await read(`comments:${contentId}:${answerId || 0}:${pageNum}`, () => (0, comment_service_1.getCommentList)({
                contentId, answerId, pageNum, pageSize: PAGE_SIZE,
            }));
            const batch = (0, comment_service_1.mapCommentPageToItems)(data);
            const fresh = batch.filter(root => !seen.has(root.commentId));
            fresh.forEach(root => seen.add(root.commentId));
            comments.push(...fresh);
            const finished = (0, detail_shared_1.commentListFinished)(data, batch.length) || !fresh.length;
            for (const root of fresh) {
                checkActive();
                let comment = root.commentId === commentId ? root : root.replies?.find(reply => reply.commentId === commentId);
                if (!comment && (root.replyCount || 0) > (root.replies?.length || 0)) {
                    const replies = [...(root.replies || [])];
                    const replyIds = new Set(replies.map(reply => reply.commentId));
                    for (let replyPage = 1;; replyPage++) {
                        checkActive();
                        const replyData = await read(`replies:${root.commentId}:${replyPage}`, () => (0, comment_service_1.getReplyList)({
                            contentId, answerId, parentCommentId: root.commentId, pageNum: replyPage, pageSize: PAGE_SIZE,
                        }));
                        const rows = (0, comment_service_1.mapCommentPageToItems)(replyData).map(reply => ({ ...reply, parentId: root.commentId }));
                        const newRows = rows.filter(reply => !replyIds.has(reply.commentId));
                        newRows.forEach(reply => replyIds.add(reply.commentId));
                        replies.push(...newRows);
                        comment = replies.find(reply => reply.commentId === commentId);
                        if (comment || (0, detail_shared_1.commentListFinished)(replyData, rows.length) || !rows.length)
                            break;
                    }
                    root.replies = replies;
                }
                if (comment)
                    return { contentId, contentType: answerId ? content_1.CONTENT_TYPE_PROFESSIONAL : content_1.CONTENT_TYPE_LIFE,
                        answerId, commentId, comment, root, comments, pageNum, finished };
            }
            if (finished)
                return null;
        }
    }
    async function findComment(contentId, contentType, commentId, answerId) {
        const answerIds = contentType === content_1.CONTENT_TYPE_LIFE ? [undefined] : answerId ? [answerId]
            : (await read(`answers:${contentId}`, () => (0, answer_service_1.getAnswerList)(contentId)))
                .map(answer => notificationPositiveId(answer.answerId)).filter((id) => !!id);
        for (const id of answerIds) {
            const found = await findInThread(contentId, commentId, id);
            if (found)
                return { ...found, contentType };
        }
        throw new Error('该评论已删除或暂不可见');
    }
    async function resolveTarget(item) {
        const payload = payloadOf(item);
        const contentId = notificationPositiveId(payload.contentId);
        if (!contentId)
            throw new Error('通知内容暂不可用');
        const content = await read(`content:${contentId}`, () => (0, content_service_1.getContentDetail)(contentId));
        const contentType = Number(content.contentType);
        if (contentType !== content_1.CONTENT_TYPE_LIFE && contentType !== content_1.CONTENT_TYPE_PROFESSIONAL)
            throw new Error('内容类型暂不可用');
        const answerId = notificationPositiveId(payload.answerId);
        const commentId = notificationPositiveId(payload.commentId);
        if (item.type === 'LIKE_COMMENT' || item.type.startsWith('COMMENT_')) {
            if (!commentId)
                throw new Error('通知评论暂不可用');
            const found = await findComment(contentId, contentType, commentId, answerId);
            const repliedId = notificationPositiveId(payload.replyCommentId);
            const quoted = repliedId === found.root?.commentId ? found.root : found.root?.replies?.find(reply => reply.commentId === repliedId);
            return { ...found, quote: quoted?.content || content.title || '' };
        }
        if (item.type === 'LIKE_ANSWER') {
            if (!answerId || contentType !== content_1.CONTENT_TYPE_PROFESSIONAL)
                throw new Error('通知回答暂不可用');
            const answer = await read(`answer:${answerId}`, () => (0, answer_service_1.getAnswerDetail)(answerId));
            if (Number(answer.questionId) !== contentId)
                throw new Error('回答归属已失效');
            return { contentId, contentType, answerId, quote: answer.content || '' };
        }
        return { contentId, contentType, quote: content.title || '' };
    }
    async function hydrateOne(item) {
        const row = baseNotificationRow(item);
        const actorId = notificationPositiveId(item.actorUserId);
        const profileWork = actorId ? read(`user:${actorId}`, () => (0, user_service_1.getUserProfile)(actorId)) : Promise.resolve(null);
        const targetWork = item.type === 'USER_FOLLOW' ? Promise.resolve(null) : resolveTarget(item);
        const [profileResult, targetResult] = await Promise.allSettled([profileWork, targetWork]);
        if (profileResult.status === 'fulfilled' && profileResult.value) {
            const profile = profileResult.value;
            row.actorName = profile.nickName || profile.nickname || '用户';
            row.actorLetter = row.actorName.slice(0, 1);
            row.actorAvatar = (0, image_1.withDefaultAvatar)(profile.avatarUrl);
            row.isFollowed = profile.isFollowed === true;
            row.profileReady = typeof profile.isFollowed === 'boolean';
            row.isSelf = profile.isSelf === true;
        }
        if (targetResult.status === 'fulfilled' && targetResult.value) {
            row.target = targetResult.value;
            const content = await read(`content:${row.target.contentId}`, () => (0, content_service_1.getContentDetail)(row.target.contentId));
            row.cover = (0, image_1.normalizeImages)(content.images)[0] || '';
            row.actorIsAuthor = actorId === Number(content.publishUserId);
            row.commentText = row.target.comment?.content || '';
            row.quote = item.type === 'LIKE_COMMENT' ? row.commentText : row.target.quote || '';
            row.liked = row.target.comment?.liked === true;
        }
        else if (targetResult.status === 'rejected')
            row.targetError = targetResult.reason instanceof Error ? targetResult.reason.message : '内容暂不可用';
        return row;
    }
    async function hydrate(items) {
        const result = new Array(items.length);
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
