package com.quanta.demo0.user.mq.producer;

import com.quanta.demo0.platform.mq.enums.OutboxEventType;
import com.quanta.demo0.platform.mq.producer.OutboxEventAppender;
import com.quanta.demo0.user.mq.message.UserAccessSyncMessage;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.UUID;

/** 用户域 Outbox 入口。与账号更新和成功审计共用事务，首次投递由 Dispatcher 负责。 */
@Component
@RequiredArgsConstructor
public class UserAccessSyncProducer {
    private final OutboxEventAppender appender;

    /** 为本次管理操作追加唯一事件，后续投递及重放沿用此事件 ID。 */
    @Transactional(propagation = Propagation.MANDATORY)
    public String enqueue(Long userId, Integer previousStatus, int accountStatus) {
        String eventId = UUID.randomUUID().toString();
        String eventType = OutboxEventType.USER_ACCESS_SYNC_REQUESTED.getCode();
        UserAccessSyncMessage event = UserAccessSyncMessage.builder()
                .eventId(eventId)
                .eventType(eventType)
                .userId(userId)
                .previousStatus(previousStatus)
                .accountStatus(accountStatus)
                .occurredAt(LocalDateTime.now())
                .retryCount(0)
                .build();
        return appender.append(eventId, eventType, UserAccessSyncMessage.AGGREGATE_TYPE, userId, event);
    }
}
