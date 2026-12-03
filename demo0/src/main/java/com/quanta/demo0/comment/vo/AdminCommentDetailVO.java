package com.quanta.demo0.comment.vo;

import com.fasterxml.jackson.annotation.JsonFormat;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDateTime;
import java.util.List;

/**
 * 管理端评论详情响应。
 *
 * <p>该 VO 只用于 CONTENT_READ_ADMIN 的按 ID 事实读取，保留评论归属、
 * 审核和软删除字段，避免举报页面通过 C 端可见性接口或分页扫描寻找目标。</p>
 */
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class AdminCommentDetailVO {

    /** 评论主键。 */
    private Long commentId;

    /** 所属帖子 ID。 */
    private Long contentId;

    /** 所属回答 ID，可为空。 */
    private Long answerId;

    /** 一级评论楼层 ID，可为空。 */
    private Long parentId;

    /** 被回复评论 ID，可为空。 */
    private Long replyCommentId;

    /** 被回复用户 ID，可为空。 */
    private Long replyUserId;

    /** 评论用户 ID。 */
    private Long userId;

    /** 评论正文。 */
    private String content;

    /** 当前审核状态：0 待审、1 通过、2 驳回。 */
    private Integer auditStatus;

    /** 审核驳回原因。 */
    private String rejectReason;

    /** 审核时间。 */
    @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss", timezone = "GMT+8")
    private LocalDateTime auditTime;

    /** 审核用户 ID。 */
    private Long auditUserId;

    /** 软删除状态：0 未删除、1 已删除。 */
    private Integer isDeleted;

    /** 创建时间。 */
    @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss", timezone = "GMT+8")
    private LocalDateTime createTime;

    /** 最近更新时间。 */
    @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss", timezone = "GMT+8")
    private LocalDateTime updateTime;

    /** 评论图片 URL，按图片 sort 顺序返回。 */
    private List<String> imageUrls;
}
