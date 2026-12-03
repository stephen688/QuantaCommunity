"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.canDeleteContent = canDeleteContent;
exports.buildContentActionSheetItems = buildContentActionSheetItems;
const storage_1 = require("./storage");
/** 帖子操作的前端权限提示；实际删除授权仍由后端校验。 */
function canDeleteContent(authorId) {
    return Boolean((0, storage_1.getToken)()) && typeof authorId === 'number' &&
        Number.isInteger(authorId) && authorId > 0 && authorId === (0, storage_1.getLoginUserId)();
}
/** 每次打开菜单都重新读取登录身份，退出或切换账号后不沿用旧权限。 */
function buildContentActionSheetItems(authorId) {
    return canDeleteContent(authorId) ? ['举报帖子', '删除帖子'] : ['举报帖子'];
}
