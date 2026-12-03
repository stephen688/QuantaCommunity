package com.quanta.demo0.content.mq;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.quanta.demo0.content.config.ContentMQConfig;
import com.quanta.demo0.content.entity.Content;
import com.quanta.demo0.content.entity.ContentImage;
import com.quanta.demo0.content.mq.message.BotPostPublishedMessage;
import com.quanta.demo0.content.mq.producer.ContentEventProducer;
import com.quanta.demo0.feed.mq.producer.FeedEventProducer;
import com.quanta.demo0.platform.mq.config.RabbitMQConfig;
import com.quanta.demo0.platform.mq.producer.OutboxEventAppender;
import com.quanta.demo0.platform.security.properties.QuantabotProperties;
import org.mockito.ArgumentCaptor;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.core.MessageProperties;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.util.List;
import com.quanta.demo0.platform.mq.entity.OutboxEvent;
import com.quanta.demo0.platform.mq.outbox.OutboxRouteRegistry;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

/** 内容域过审事件独立投递和幂等契约测试。 */
class OutboxRouteRegistryBotPostPublishedTest {
    @Test
    void approvalsDoNotEnqueueProactiveBotWorkByDefault() {
        var appender = mock(OutboxEventAppender.class);
        var producer = new ContentEventProducer(appender, mock(FeedEventProducer.class), new QuantabotProperties());
        var post = Content.builder().contentId(42L).publishUserId(7L).contentType(2).build();

        producer.createBotPostPublishedEvent(post, () -> {
            throw new AssertionError("主动回复关闭时无需读取帖子图片");
        });

        verifyNoInteractions(appender);
    }

    @Test
    void publishedPostsUseDedicatedRoutingAndRetry() {
        var routes = new OutboxRouteRegistry(new ObjectMapper().findAndRegisterModules());
        var route = routes.resolve(OutboxEvent.builder()
                .eventType("BOT_POST_PUBLISHED")
                .payload("{\"eventId\":\"post-event\",\"postId\":42,\"images\":[\"https://example.test/img.jpg\"]}")
                .build());

        assertThat(route.getExchange()).isEqualTo("quantabot.exchange");
        assertThat(route.getRoutingKey()).isEqualTo("quantabot.post.published");
        assertThat(route.getMessage()).isInstanceOfSatisfying(BotPostPublishedMessage.class, message -> {
            assertThat(message.getPostId()).isEqualTo(42);
            assertThat(message.getImages()).containsExactly("https://example.test/img.jpg");
        });
        assertThat(new ContentMQConfig().botPostRetryQueue().getArguments())
                .containsEntry("x-message-ttl", 60_000)
                .containsEntry("x-dead-letter-exchange", "quantabot.exchange")
                .containsEntry("x-dead-letter-routing-key", "quantabot.post.published");
    }

    @Test
    void approvalsRegisterTheSameStableEventIdAndCopyThePostSnapshot() throws Exception {
        var appender = mock(OutboxEventAppender.class);
        var properties = new QuantabotProperties();
        properties.setPostPublishedEnabled(true);
        var producer = new ContentEventProducer(appender, mock(FeedEventProducer.class), properties);
        var post = Content.builder().contentId(42L).publishUserId(7L)
                .contentType(2).title("选课").content("如何退课？").build();
        List<String> images = List.of("https://example.test/course.jpg");
        var imageRows = images.stream().map(url -> ContentImage.builder().imageUrl(url).build()).toList();

        producer.createBotPostPublishedEvent(post, () -> imageRows);
        producer.createBotPostPublishedEvent(post, () -> imageRows);

        var messages = ArgumentCaptor.forClass(BotPostPublishedMessage.class);
        String eventId = "6e0414bf-dd55-3400-b6c4-f7a24814034f";
        verify(appender, times(2)).appendIfAbsent(eq(eventId), eq("BOT_POST_PUBLISHED"),
                eq("CONTENT"), eq(42L), messages.capture());
        assertThat(messages.getAllValues()).allSatisfy(message -> {
            assertThat(message.getEventId()).isEqualTo(eventId);
            assertThat(message.getPostId()).isEqualTo(42);
            assertThat(message.getAuthorUserId()).isEqualTo(7);
            assertThat(message.getContentType()).isEqualTo(2);
            assertThat(message.getTitle()).isEqualTo("选课");
            assertThat(message.getContent()).isEqualTo("如何退课？");
            assertThat(message.getRetryCount()).isZero();
            assertThat(message.getImages()).containsExactlyElementsOf(images);
            assertThat(message.getOccurredAt()).endsWith("+08:00");
            assertThat(OffsetDateTime.parse(message.getOccurredAt())).isNotNull();
        });

        // 走生产 RabbitMQConfig 的 Jackson2JsonMessageConverter，确认 occurredAt 序列化为含时区字符串而非日期数组
        var converter = new RabbitMQConfig().messageConverter();
        Message amqpMessage = converter.toMessage(messages.getValue(), new MessageProperties());
        String wireJson = new String(amqpMessage.getBody(), StandardCharsets.UTF_8);
        JsonNode root = new ObjectMapper().readTree(wireJson);
        assertThat(root.get("occurredAt").isTextual()).isTrue();
        assertThat(root.get("occurredAt").asText()).endsWith("+08:00");
    }
}
