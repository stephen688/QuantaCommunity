package com.quanta.demo0.user.mq.message;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDateTime;

/** 用户域账号同步事件。记录状态转换，消费者以锁内读取的 MySQL 结果为准。 */
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class UserAccessSyncMessage {
    public static final String AGGREGATE_TYPE = "USER_ACCESS";

    private String eventId;
    private String eventType;
    private Long userId;
    private Integer previousStatus;
    private Integer accountStatus;
    private LocalDateTime occurredAt;
    private Integer retryCount;
}
