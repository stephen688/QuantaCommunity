package com.quanta.demo0.user.mq.consumer;

import com.quanta.demo0.platform.mq.enums.OutboxEventType;
import com.quanta.demo0.platform.mq.producer.ReliableRabbitPublisher;
import com.quanta.demo0.platform.mq.service.InboxEventService;
import com.quanta.demo0.user.mq.config.UserAccessSyncMQConfig;
import com.quanta.demo0.user.mq.message.UserAccessSyncMessage;
import com.quanta.demo0.user.service.impl.UserAccessSyncService;
import com.rabbitmq.client.Channel;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.util.StringUtils;

import java.io.IOException;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.UUID;

/** 用户域账号同步消费。Redis 落地后才登记 Inbox 成功并确认消息。 */
@Component
@RequiredArgsConstructor
@Slf4j
public class UserAccessSyncConsumer {
    public static final String CONSUMER_NAME = "user-access-sync-consumer";
    private static final int MAX_RETRIES = 3;

    private final UserAccessSyncService sync;
    private final InboxEventService inbox;
    private final ReliableRabbitPublisher publisher;

    @Value(UserAccessSyncMQConfig.RETRY_DELAY)
    private long retryDelayMillis;

    /** 手动 ACK。重复、繁忙租约和死信沿用现有 Inbox 状态。 */
    @RabbitListener(id = UserAccessSyncMQConfig.LISTENER, queues = UserAccessSyncMQConfig.QUEUE)
    public void handle(UserAccessSyncMessage event, Message message, Channel channel) {
        long tag = message.getMessageProperties().getDeliveryTag();
        String owner = UUID.randomUUID().toString();
        try {
            if (event == null || !StringUtils.hasText(event.getEventId()) || event.getUserId() == null
                    || event.getUserId() <= 0
                    || !OutboxEventType.USER_ACCESS_SYNC_REQUESTED.getCode().equals(event.getEventType())
                    || (!Integer.valueOf(0).equals(event.getAccountStatus())
                        && !Integer.valueOf(1).equals(event.getAccountStatus()))
                    || !sync.matchesOutbox(event.getEventId(), event.getUserId())) {
                channel.basicNack(tag, false, false);
                return;
            }
            switch (inbox.acquire(CONSUMER_NAME, owner, event)) {
                case ALREADY_SUCCESS -> channel.basicAck(tag, false);
                case BUSY -> forwardToRetry(event, channel, tag);
                case DEAD -> channel.basicNack(tag, false, false);
                case ACQUIRED -> process(event, owner, channel, tag);
            }
        } catch (Exception exception) {
            log.warn("账号同步消费状态未确认，eventId={}", event == null ? null : event.getEventId(), exception);
            try {
                channel.basicNack(tag, false, true);
            } catch (IOException nackFailure) {
                log.warn("账号同步 NACK 失败，deliveryTag={}", tag, nackFailure);
            }
        }
    }

    /** Redis 失败才推进业务重试次数。Inbox 或 ACK 失败允许原事件重投。 */
    private void process(UserAccessSyncMessage event, String owner, Channel channel, long tag) throws Exception {
        UserAccessSyncService.Result result;
        try {
            result = sync.apply(event.getUserId(), event.getEventId());
        } catch (RuntimeException failure) {
            retryOrDead(event, owner, channel, tag, failure);
            return;
        }
        requireOwnership(inbox.markSuccess(CONSUMER_NAME, event.getEventId(), owner));
        log.info("账号同步完成，userId={}, eventId={}, result={}", event.getUserId(), event.getEventId(), result);
        channel.basicAck(tag, false);
    }

    /** 以 Inbox 中已登记的次数计算预算，原消息因转发失败重投时不会重置计数。 */
    private void retryOrDead(UserAccessSyncMessage event, String owner, Channel channel, long tag,
                             RuntimeException failure) throws Exception {
        String eventId = event.getEventId();
        var current = inbox.find(CONSUMER_NAME, eventId);
        int retries = current.getRetryCount() == null ? 0 : current.getRetryCount();
        String reason = failure.getClass().getSimpleName();
        log.warn("账号同步失败，userId={}, eventId={}, retries={}, reason={}",
                event.getUserId(), eventId, retries, reason);
        if (retries >= MAX_RETRIES) {
            requireOwnership(inbox.markDead(CONSUMER_NAME, eventId, owner, reason));
            channel.basicNack(tag, false, false);
            return;
        }
        LocalDateTime retryAt = LocalDateTime.now().plus(Duration.ofMillis(retryDelayMillis));
        requireOwnership(inbox.markRetry(CONSUMER_NAME, eventId, owner, retries + 1, retryAt, reason));
        event.setRetryCount(retries + 1);
        forwardToRetry(event, channel, tag);
    }

    private void forwardToRetry(UserAccessSyncMessage event, Channel channel, long tag) throws Exception {
        if (publisher.send(UserAccessSyncMQConfig.RETRY_EXCHANGE,
                UserAccessSyncMQConfig.RETRY_ROUTING_KEY, event, event.getEventId())) {
            channel.basicAck(tag, false);
        } else {
            channel.basicNack(tag, false, true);
        }
    }

    private void requireOwnership(boolean updated) {
        if (!updated) throw new IllegalStateException("账号同步 Inbox 已失去租约");
    }
}
