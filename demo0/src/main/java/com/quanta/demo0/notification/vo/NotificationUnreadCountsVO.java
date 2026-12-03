package com.quanta.demo0.notification.vo;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.io.Serializable;

/**
 * 通知域未读分类计数。
 *
 * 五个字段由一次当前用户聚合查询生成，保证消息页分类角标使用同一份数据库事实；
 * other 包含 ANSWER_ACCEPTED 及尚未加入已知分类集合的通知类型。
 */
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class NotificationUnreadCountsVO implements Serializable {

    private static final long serialVersionUID = 1L;

    private Long like;

    private Long follow;

    private Long comment;

    private Long audit;

    private Long other;
}
