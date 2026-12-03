import type { NotificationCategory } from '../types/notification';

const categories: Record<string, NotificationCategory> = {
  LIKE_CONTENT: 'like', LIKE_COMMENT: 'like', LIKE_ANSWER: 'like',
  USER_FOLLOW: 'follow',
  COMMENT_ON_CONTENT: 'comment', COMMENT_ON_ANSWER: 'comment', COMMENT_REPLY: 'comment',
  CONTENT_AUDIT_RESULT: 'audit', ANSWER_AUDIT_RESULT: 'audit', IDENTITY_AUDIT_RESULT: 'audit',
  CONTENT_REPORT_RESULT: 'audit', COMMENT_REPORT_RESULT: 'audit',
};

export function notificationCategory(type: string): NotificationCategory {
  return categories[type] || 'other';
}
