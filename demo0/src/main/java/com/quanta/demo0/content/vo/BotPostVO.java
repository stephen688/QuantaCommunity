package com.quanta.demo0.content.vo;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.io.Serializable;
import java.util.List;

/**
 * Bot 视角的帖子主楼摘要（C-2①）。
 *
 * QuantaBot 在评论链路中只需要 postId、userId、title、content 和 images，
 * 用于读取主帖原文并提示附图。对外响应仅开放这些必要字段。
 * 它作为 BotCommentChainVO.post 嵌在评论链路响应里，由 comment 域经
 * BotCommentServiceImpl 装配 —— 字段只出不进，客户端传值无意义。
 */
@Data
@Builder
@AllArgsConstructor
@NoArgsConstructor
public class BotPostVO implements Serializable {

    private static final long serialVersionUID = 1L;

    /** 帖子 ID（即 contentId，Bot 侧用它回链/去重） */
    private Long postId;

    /** 发布者用户 ID（Bot 用于区分"回答谁的问题"，不承担权限含义） */
    private Long userId;

    /** 帖子标题 */
    private String title;

    /** 帖子正文（主楼内容，不含评论与回答） */
    private String content;

    /** 主帖图片 URL 列表，无图时返回空列表，与 Bot 评论节点口径一致。 */
    private List<String> images;

    /** 帖子分区类型：1=生活区，2=专业问答区（可选，旧调用方可忽略）。 */
    private Integer contentType;

    /** 帖子创建时间（ISO 字符串，可选，旧调用方可忽略）。 */
    private String createTime;
}
