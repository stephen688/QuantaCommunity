package com.quanta.demo0.platform.mq.service.impl;

import com.quanta.demo0.user.mq.message.UserAccessSyncMessage;

import com.quanta.demo0.platform.mq.entity.InboxEvent;
import com.quanta.demo0.platform.mq.entity.OutboxEvent;
import com.quanta.demo0.platform.mq.enums.InboxAcquireResult;
import com.quanta.demo0.platform.mq.enums.InboxEventStatus;
import com.quanta.demo0.platform.mq.mapper.InboxEventMapper;
import com.quanta.demo0.platform.mq.mapper.OutboxEventMapper;
import com.quanta.demo0.comment.mq.message.BotMentionMessage;
import com.quanta.demo0.content.mq.message.ContentTopicTagMessage;
import com.quanta.demo0.feed.mq.message.FeedDeleteMessage;
import com.quanta.demo0.feed.mq.message.FeedPushMessage;
import com.quanta.demo0.feed.mq.message.HotScoreMessage;
import com.quanta.demo0.feed.mq.message.ProfileReconcileMessage;
import com.quanta.demo0.feed.mq.message.UserBehaviorMessage;
import com.quanta.demo0.moderation.mq.message.ModerationTaskMessage;
import com.quanta.demo0.notification.mq.message.NotificationEventMessage;
import com.quanta.demo0.platform.mq.message.OutboxRoute;
import com.quanta.demo0.search.mq.message.SearchReconcileMessage;
import com.quanta.demo0.platform.mq.service.InboxEventService;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;

@Service
@RequiredArgsConstructor
public class InboxEventServiceImpl implements InboxEventService {

    /**
     * 一个消费者拿到消息后，拥有 60 秒处理权。
     */
    private static final long LEASE_SECONDS = 60L;

    private final InboxEventMapper inboxEventMapper;

    private final OutboxEventMapper outboxEventMapper;

    /**
     * 尝试登记并抢占审核任务。
     * 如果任务已被其他实例抢占，返回 BUSY。
     * 如果任务已被处理成功，返回 ALREADY_SUCCESS。
     * 如果任务已被进入 DEAD，返回 DEAD。
     * 如果任务未被抢占，返回 ACQUIRED。
     */
    @Override
    @Transactional
    public InboxAcquireResult acquire(String consumerName, String instanceId, ModerationTaskMessage task) {
        Integer retryCount = task.getRetryCount() == null ? 0 : task.getRetryCount();
        return acquireEvent(consumerName, instanceId, task.getEventId(), task.getEventType(), task.getTargetType().name(), task.getTargetId(), retryCount);
    }

    /**
     * 尝试登记并抢占通知消息。
     */
    @Override
    @Transactional
    public InboxAcquireResult acquire(String consumerName, String instanceId, NotificationEventMessage message) {
        Integer retryCount = message.getRetryCount() == null ? 0 : message.getRetryCount();
        return acquireEvent(consumerName, instanceId, message.getEventId(), message.getEventType(), "NOTIFICATION", message.getRecipientUserId(), retryCount);
    }

    @Override
    @Transactional
    public InboxAcquireResult acquire(String consumerName, String instanceId, FeedPushMessage message) {
        Integer retryCount = message.getRetryCount() == null ? 0 : message.getRetryCount();
        return acquireEvent(consumerName, instanceId, message.getEventId(), message.getEventType(), "CONTENT", message.getContentId(), retryCount);
    }

    @Override
    @Transactional
    public InboxAcquireResult acquire(String consumerName, String instanceId, FeedDeleteMessage message) {
        Integer retryCount = message.getRetryCount() == null ? 0 : message.getRetryCount();
        return acquireEvent(consumerName, instanceId, message.getEventId(), message.getEventType(), "CONTENT", message.getContentId(), retryCount);
    }

    @Override
    @Transactional
    public InboxAcquireResult acquire(String consumerName, String instanceId, HotScoreMessage message) {
        Integer retryCount = message.getRetryCount() == null ? 0 : message.getRetryCount();
        return acquireEvent(consumerName, instanceId, message.getEventId(), message.getEventType(), "CONTENT", message.getContentId(), retryCount);
    }
    /**
     * 使用 consumerName + eventId 登记 ES 校准事件。
     */
    @Override
    @Transactional
    public InboxAcquireResult acquire(String consumerName, String instanceId, SearchReconcileMessage message) {
        Integer retryCount = message.getRetryCount() == null ? 0 : message.getRetryCount();

        return acquireEvent(
                consumerName,
                instanceId,
                message.getEventId(),
                message.getEventType(),
                message.getTargetType(),
                message.getTargetId(),
                retryCount
        );
    }

    /**
     * 尝试登记并抢占用户行为（画像更新）消息；
     * aggregate 兜底值与 Outbox 侧 createUserBehaviorEvent 保持一致（USER / userId）。
     */
    @Override
    @Transactional
    public InboxAcquireResult acquire(String consumerName, String instanceId, UserBehaviorMessage message) {
        Integer retryCount = message.getRetryCount() == null ? 0 : message.getRetryCount();
        return acquireEvent(
                consumerName,
                instanceId,
                message.getEventId(),
                message.getEventType(),
                "USER",
                message.getUserId(),
                retryCount
        );
    }

    /**
     * 尝试登记并抢占事件。
     * 如果事件已被其他实例抢占，返回 BUSY。
     * 如果事件已被处理成功，返回 ALREADY_SUCCESS。
     * 如果事件已被进入 DEAD，返回 DEAD。
     * 如果事件未被抢占，返回 ACQUIRED。
     */
    private InboxAcquireResult acquireEvent(String consumerName, String instanceId, String eventId, String eventType, String aggregateType, Long aggregateId, Integer retryCount) {
        LocalDateTime now = LocalDateTime.now();
        LocalDateTime lockedUntil = now.plusSeconds(LEASE_SECONDS);// 租约过期时间

        // 查询 Outbox 事件, 如果不存在，直接返回 ACQUIRED
        OutboxEvent outboxEvent = outboxEventMapper.selectByEventId(eventId);

        InboxEvent newInboxEvent = InboxEvent.builder()
                .eventId(eventId)
                .consumerName(consumerName)
                .outboxEventId(outboxEvent == null ? null : outboxEvent.getId())// 对应的 Outbox 数据库主键
                .eventType(eventType)// 事件类型: 与 Outbox 侧保持一致
                .aggregateType(outboxEvent == null ? aggregateType : outboxEvent.getAggregateType())
                .aggregateId(outboxEvent == null ? aggregateId : outboxEvent.getAggregateId())
                .status(InboxEventStatus.PROCESSING.getCode())
                .retryCount(retryCount)
                .lockedBy(instanceId)
                .lockedUntil(lockedUntil)// 租约过期时间
                .replayCount(0)
                .build();

        try {
            // 尝试登记事件:cas插入, 如果失败，说明已被其他实例抢占

            int insertedRows = inboxEventMapper.insertIfAbsent(newInboxEvent);

            // 登记失败，说明已被其他实例抢占
            if (insertedRows != 1) {
                throw new IllegalStateException("Inbox 事件登记失败");
            }


            return InboxAcquireResult.ACQUIRED;
        } catch (DuplicateKeyException ignored) {
            // consumer_name + event_id 已经存在，继续检查原来的处理状态。
        }


        // 查询事件处理状态
        InboxEvent existingEvent = inboxEventMapper.selectByConsumerAndEvent(consumerName, eventId);

        // 事件不存在，直接返回 ACQUIRED
        if (existingEvent == null) {
            throw new IllegalStateException("Inbox 事件查询失败");
        }

        // 事件已被处理成功，返回 ALREADY_SUCCESS
        if (InboxEventStatus.SUCCESS.getCode().equals(existingEvent.getStatus())) {
            return InboxAcquireResult.ALREADY_SUCCESS;
        }
        // 事件已被进入 DEAD，返回 DEAD
        if (InboxEventStatus.DEAD.getCode().equals(existingEvent.getStatus())) {
            return InboxAcquireResult.DEAD;
        }

        // 事件已被其他实例抢占，返回 BUSY
        if (existingEvent.getLockedUntil() != null && existingEvent.getLockedUntil().isAfter(now)) {
            return InboxAcquireResult.BUSY;
        }

        // 事件未被抢占，返回 ACQUIRED
        int updatedRows = inboxEventMapper.claimExpired(consumerName, eventId, instanceId, lockedUntil, now);

        return updatedRows == 1 ? InboxAcquireResult.ACQUIRED : InboxAcquireResult.BUSY;
    }

    /** 账号同步沿用现有 Inbox 幂等与租约。 */
    @Override
    @Transactional
    public InboxAcquireResult acquire(String consumerName, String instanceId, UserAccessSyncMessage message) {
        return acquireEvent(consumerName, instanceId, message.getEventId(), message.getEventType(),
                UserAccessSyncMessage.AGGREGATE_TYPE, message.getUserId(),
                message.getRetryCount() == null ? 0 : message.getRetryCount());
    }

    /** {@inheritDoc} */
    @Override
    public InboxEvent find(String consumerName, String eventId) {
        return inboxEventMapper.selectByConsumerAndEvent(consumerName, eventId);
    }

    /**
     * 尝试登记并抢占内容主题标签消息；
     * aggregate 兜底值与 Outbox 侧 createContentTopicTagEvent 保持一致（CONTENT / contentId）。
     */
    @Override
    @Transactional
    public InboxAcquireResult acquire(String consumerName, String instanceId, ContentTopicTagMessage message) {
        return acquireEvent(consumerName, instanceId, message.getEventId(), message.getEventType(),
                "CONTENT", message.getContentId(), message.getRetryCount() == null ? 0 : message.getRetryCount());
    }


    /**
     * 尝试登记并抢占用户行为消息；
     * aggregate 兜底值与 Outbox 侧 createUserBehaviorEvent 保持一致（USER / userId）。
     * @param consumerName
     * @param instanceId
     * @param message
     * @return
     */
    @Override
    @Transactional
    public InboxAcquireResult acquire(String consumerName, String instanceId, ProfileReconcileMessage message) {
        return acquireEvent(consumerName, instanceId, message.getEventId(), message.getEventType(),
                "USER", message.getUserId(), message.getRetryCount() == null ? 0 : message.getRetryCount());
    }






    @Override
    @Transactional
    public boolean markSuccess(
            String consumerName,
            String eventId,
            String instanceId
    ) {
        int updatedRows =
                inboxEventMapper.markSuccessByOwner(
                        consumerName,
                        eventId,
                        instanceId,
                        LocalDateTime.now()
                );

        return updatedRows == 1;
    }

    @Override
    @Transactional
    public boolean markRetry(
            String consumerName,
            String eventId,
            String instanceId,
            Integer retryCount,
            LocalDateTime nextRetryTime,
            String lastError
    ) {
        int updatedRows =
                inboxEventMapper.markRetryByOwner(
                        consumerName,
                        eventId,
                        instanceId,
                        retryCount,
                        nextRetryTime,
                        truncateError(lastError)
                );

        return updatedRows == 1;
    }

    @Override
    @Transactional
    public boolean markDead(
            String consumerName,
            String eventId,
            String instanceId,
            String lastError
    ) {
        int updatedRows =
                inboxEventMapper.markDeadByOwner(
                        consumerName,
                        eventId,
                        instanceId,
                        truncateError(lastError),
                        LocalDateTime.now()
                );

        return updatedRows == 1;
    }

    /**
     * 数据库 last_error 最多保存 2000 个字符。
     */
    private String truncateError(String lastError) {
        if (lastError == null) {
            return "未知错误";
        }

        if (lastError.length() <= 2000) {
            return lastError;
        }

        return lastError.substring(0, 2000);
    }
}
