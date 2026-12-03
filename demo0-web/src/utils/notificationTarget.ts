import type { NotificationVO } from '../types/models'

export function positiveId(value: unknown): number | undefined {
  const id = typeof value === 'string' && /^[1-9][0-9]*$/.test(value) ? Number(value) : value
  return typeof id === 'number' && Number.isSafeInteger(id) && id > 0 ? id : undefined
}

export function notificationTarget(notification: Pick<NotificationVO, 'targetContentId' | 'payload' | 'type'>) {
  let payload: Record<string, unknown> | undefined
  try {
    payload = notification.payload ? JSON.parse(notification.payload) : undefined
  } catch {
    // 旧消息仍可以通过顶层的帖子 ID 打开。
  }
  const contentId = positiveId(notification.targetContentId) ?? positiveId(payload?.contentId) ?? positiveId(payload?.questionId)
  if (!contentId) return
  const query: Record<string, string> = {}
  for (const key of ['answerId', 'commentId', 'parentId']) {
    const id = positiveId(payload?.[key])
    if (id) query[key] = String(id)
  }
  const replyToId = notification.type === 'COMMENT_REPLY' && !query.parentId ? positiveId(payload?.replyCommentId) : undefined
  if (replyToId) query.replyToId = String(replyToId)
  return { path: '/post/' + contentId, query }
}
