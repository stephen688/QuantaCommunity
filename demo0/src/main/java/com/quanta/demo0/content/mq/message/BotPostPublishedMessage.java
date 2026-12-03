package com.quanta.demo0.content.mq.message;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.io.Serializable;
import java.util.List;

/** 内容域的 Bot 新帖过审事件。事件内记录登记现场，消费端写前应重新读取主帖。 */
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class BotPostPublishedMessage implements Serializable {
    private String eventId;
    private String eventType;
    /** 含时区偏移的 ISO-8601 字符串（如 2026-11-30T15:15:00+08:00），避免 Jackson 将日期序列化为数组。 */
    private String occurredAt;
    private int retryCount;
    private Long postId;
    private Long authorUserId;
    private Integer contentType;
    private String title;
    private String content;
    private List<String> images;
}
