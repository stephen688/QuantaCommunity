import request from './request'

/** 举报目标的管理端只读接口：按 ID 读取原文，不产生用户浏览行为。 */
export const publicReadApi = {
  getContentDetail: (contentId) => request.get(`/admin/content/detail/${contentId}`, { skipGlobalError: true }),
  getCommentDetail: (commentId) => request.get(`/admin/comment/detail/${commentId}`, { skipGlobalError: true }),
}

export default publicReadApi
