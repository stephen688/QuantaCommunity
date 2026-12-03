package com.quanta.demo0.content.vo;

import com.fasterxml.jackson.annotation.JsonFormat;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDateTime;
import java.util.List;

/**
 * 管理端帖子详情响应。
 *
 * <p>该 VO 只用于 CONTENT_READ_ADMIN 的按 ID 事实读取，允许返回待审、
 * 驳回和软删除记录；不复用用户端可见性详情，也不携带访问者互动状态。</p>
 */
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class AdminContentDetailVO {

    /** 帖子主键。 */
    private Long contentId;

    /** 帖子类型。 */
    private Integer contentType;

    /** 帖子标题。 */
    private String title;

    /** 帖子正文。 */
    private String content;

    /** 发布用户 ID。 */
    private Long publishUserId;

    /** 当前审核状态：0 待审、1 通过、2 驳回。 */
    private Integer auditStatus;

    /** 最近一次机审记录中的驳回原因，没有记录时为空。 */
    private String rejectReason;

    /** 软删除状态：0 未删除、1 已删除。 */
    private Integer isDeleted;

    /** 发布时间。 */
    @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss", timezone = "GMT+8")
    private LocalDateTime createTime;

    /** 最近更新时间。 */
    @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss", timezone = "GMT+8")
    private LocalDateTime updateTime;

    /** 帖子图片 URL，按图片 sort 顺序返回。 */
    private List<String> imageUrls;
}
