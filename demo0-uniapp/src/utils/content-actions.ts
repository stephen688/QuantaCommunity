import { getLoginUserId, getToken } from './storage';

/** 帖子操作的前端权限提示；实际删除授权仍由后端校验。 */
export function canDeleteContent(authorId: number | undefined): boolean {
  return Boolean(getToken()) && typeof authorId === 'number' &&
    Number.isInteger(authorId) && authorId > 0 && authorId === getLoginUserId();
}

/** 每次打开菜单都重新读取登录身份，退出或切换账号后不沿用旧权限。 */
export function buildContentActionSheetItems(authorId: number | undefined): string[] {
  return canDeleteContent(authorId) ? ['举报帖子', '删除帖子'] : ['举报帖子'];
}
