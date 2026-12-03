/** 通知进入详情时恢复目标楼层；普通进入详情不查询、不改变评论列表。 */
import { createNotificationContext, takeNotificationTarget } from '../services/notification-interaction.service';

export interface PendingNotificationFocus { commentId: number; reply: boolean }
interface FocusPage {
  _notificationFocus: PendingNotificationFocus | null;
  _commentResetEpoch?: number;
  setData(patch: Record<string, unknown>): void;
  onCommentReply(event: WechatMiniprogram.CustomEvent<{ commentId?: number; userId?: number; nickName?: string }>): void;
}

/** 已查到的分页结果与详情分页状态一起应用，不截断较后面的一级/二级评论。 */
export async function focusNotificationComment(page: FocusPage, contentId: number, contentType: number, answerId?: number): Promise<void> {
  const pending = page._notificationFocus;
  if (!pending) return;
  const epoch = page._commentResetEpoch;
  const active = () => page._notificationFocus === pending && epoch === page._commentResetEpoch;
  try {
    const target = takeNotificationTarget(contentId, pending.commentId, answerId)
      || await createNotificationContext(active).findComment(contentId, contentType, pending.commentId, answerId);
    if (!active()) return;
    page._notificationFocus = null;
    page.setData({ comments: target.comments || [], commentPageNum: target.pageNum || 1,
      commentFinished: target.finished === true, commentLoading: false, focusedCommentId: pending.commentId });
    if (pending.reply && target.comment) page.onCommentReply({
      detail: { commentId: target.comment.commentId, userId: target.comment.userId, nickName: target.comment.nickName },
    } as WechatMiniprogram.CustomEvent<{ commentId?: number; userId?: number; nickName?: string }>);
  } catch (error) {
    if (!active()) return;
    page._notificationFocus = null;
    wx.showToast({ title: error instanceof Error ? error.message : '该评论暂不可见', icon: 'none' });
  }
}
