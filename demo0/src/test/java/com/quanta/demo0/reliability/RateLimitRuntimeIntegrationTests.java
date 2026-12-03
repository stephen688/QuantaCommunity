package com.quanta.demo0.reliability;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.quanta.demo0.moderation.enums.ModerationDecision;
import com.quanta.demo0.moderation.mq.message.ModerationTaskMessage;
import com.quanta.demo0.moderation.config.ModerationMQConfig;
import com.quanta.demo0.moderation.result.ModerationResult;
import com.quanta.demo0.moderation.service.ContentModerationService;
import com.quanta.demo0.moderation.service.ModerationWorkflowService;
import com.quanta.demo0.platform.redis.constant.RedisConstants;
import com.quanta.demo0.platform.mq.outbox.OutboxDispatcher;
import com.quanta.demo0.platform.mq.producer.ReliableRabbitPublisher;
import com.quanta.demo0.platform.oss.service.AliOssService;
import com.quanta.demo0.platform.security.constant.JwtClaimsConstant;
import com.quanta.demo0.platform.security.properties.RateLimitProperties;
import com.quanta.demo0.platform.security.service.AuthenticationSnapshotCache;
import com.quanta.demo0.platform.security.utils.JwtUtil;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.dao.EmptyResultDataAccessException;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.client.MultipartBodyBuilder;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.springframework.amqp.rabbit.listener.AbstractMessageListenerContainer;
import org.springframework.amqp.rabbit.listener.MessageListenerContainer;
import org.springframework.amqp.rabbit.listener.RabbitListenerEndpointRegistry;
import org.springframework.amqp.rabbit.connection.ConnectionFactory;
import org.springframework.amqp.rabbit.core.RabbitAdmin;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.containers.MySQLContainer;
import org.testcontainers.containers.RabbitMQContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.utility.DockerImageName;

import java.time.LocalDateTime;
import java.util.Arrays;
import java.util.Base64;
import java.util.List;
import java.util.Map;
import java.util.function.BooleanSupplier;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.Mockito.timeout;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * 多维度限流的最小真实栈验收。
 *
 * <p>HTTP 请求经过真实 JWT、Spring Security、Controller、评论事务、MySQL 和
 * Redis；审核重复投递使用真实 Inbox/审核工作流，仅替换外部机审结论为 PASS。
 * 带图发帖使用 OSS 替身，人工审核和详情读回仍走真实 HTTP 与数据源。</p>
 */
@Testcontainers
@SpringBootTest(
        webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
        properties = {
                "spring.rabbitmq.listener.simple.auto-startup=false",
                "quanta.outbox.dispatch.fixed-delay-ms=3600000",
                "spring.task.scheduling.enabled=false",
                "spring.sql.init.mode=never",
                "spring.data.redis.timeout=750ms",
                "spring.data.redis.connect-timeout=750ms",
                "quanta.recommend.warmup-on-startup=false",
                "quanta.recommend.topic-tags.enabled=false",
                "rag.enabled=false",
                "rag.ai-enabled=false",
                "spring.elasticsearch.host=127.0.0.1",
                "spring.elasticsearch.port=1",
                "spring.elasticsearch.scheme=http",
                "spring.ai.openai.api-key=test-only-no-network",
                "spring.ai.openai.base-url=http://127.0.0.1:1",
                "spring.ai.qwen-openai.api-key=test-only-no-network",
                "quanta.jwt.user-secret-key=rate-limit-runtime-test-secret-0123456789",
                "quanta.jwt.user-ttl=3600000",
                "quanta.jwt.user-token-name=authorization",
                "quanta.wechat.appid=rate-limit-runtime-test",
                "quanta.wechat.secret=rate-limit-runtime-test",
                "quanta.submission-idempotency.require-user-key=false",
                "quanta.moderation.enabled=true",
                "quanta.moderation.text-enabled=false",
                "quanta.moderation.image-enabled=false",
                "quanta.moderation.targets.content.enabled=false",
                "quanta.moderation.targets.answer.enabled=false",
                "quanta.moderation.targets.comment.enabled=true",
                "quanta.moderation.targets.comment.disabled-policy=PENDING",
                "quanta.security.rate-limit.enabled=true",
                "quanta.security.rate-limit.scenes.content-publish.ip-limit=50",
                "quanta.security.rate-limit.scenes.content-publish.scene-limit=100",
                "quanta.security.rate-limit.scenes.answer-publish.ip-limit=50",
                "quanta.security.rate-limit.scenes.answer-publish.scene-limit=100",
                "quanta.security.rate-limit.scenes.comment-send.ip-limit=2",
                "quanta.security.rate-limit.scenes.comment-send.scene-limit=100",
                "quanta.security.rate-limit.scenes.file-upload.ip-limit=50",
                "quanta.security.rate-limit.scenes.file-upload.scene-limit=100"
        }
)
@DirtiesContext(classMode = DirtiesContext.ClassMode.AFTER_CLASS)
class RateLimitRuntimeIntegrationTests {

    private static final String TEST_SECRET =
            "rate-limit-runtime-test-secret-0123456789";
    private static final long AUTHOR_ID = 7100L;
    private static final long FIRST_USER_ID = 7101L;
    private static final long SECOND_USER_ID = 7102L;
    private static final long THIRD_USER_ID = 7103L;
    private static final long UNVERIFIED_USER_ID = 7104L;
    private static final long CONTENT_ID = 97101L;
    private static final long QUESTION_ID = 97102L;

    @Container
    static final MySQLContainer<?> MYSQL = new MySQLContainer<>("mysql:8.0.43")
            .withDatabaseName("demo")
            .withUsername("demo")
            .withPassword("demo")
            .withInitScript("db/submission-runtime-schema.sql");

    @Container
    static final GenericContainer<?> REDIS = new GenericContainer<>(
            DockerImageName.parse("redis:7.2-alpine"))
            .withExposedPorts(6379);

    @Container
    static final RabbitMQContainer RABBIT = new RabbitMQContainer(
            DockerImageName.parse("rabbitmq:3.13-management-alpine"))
            .withAdminUser("runtime")
            .withAdminPassword("runtime");

    @DynamicPropertySource
    static void registerContainerProperties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", MYSQL::getJdbcUrl);
        registry.add("spring.datasource.username", MYSQL::getUsername);
        registry.add("spring.datasource.password", MYSQL::getPassword);
        registry.add("spring.datasource.driver-class-name", MYSQL::getDriverClassName);
        registry.add("spring.data.redis.host", REDIS::getHost);
        registry.add("spring.data.redis.port", REDIS::getFirstMappedPort);
        registry.add("spring.data.redis.database", () -> 0);
        registry.add("spring.rabbitmq.host", RABBIT::getHost);
        registry.add("spring.rabbitmq.port", RABBIT::getAmqpPort);
        registry.add("spring.rabbitmq.username", RABBIT::getAdminUsername);
        registry.add("spring.rabbitmq.password", RABBIT::getAdminPassword);
        registry.add("spring.rabbitmq.virtual-host", () -> "/");
    }

    @Autowired
    private TestRestTemplate restTemplate;

    @Autowired
    private JdbcTemplate jdbcTemplate;

    @Autowired
    private StringRedisTemplate redisTemplate;

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private RateLimitProperties rateLimitProperties;

    @Autowired
    private AuthenticationSnapshotCache authentication;

    @Autowired
    private OutboxDispatcher outboxDispatcher;

    @Autowired
    private ReliableRabbitPublisher reliableRabbitPublisher;

    @Autowired
    private RabbitListenerEndpointRegistry listenerRegistry;

    @Autowired
    private ConnectionFactory rabbitConnectionFactory;

    @MockitoSpyBean
    private ModerationWorkflowService moderationWorkflowServiceSpy;

    @MockitoBean
    private ContentModerationService contentModerationService;

    @MockitoBean
    private AliOssService aliOssService;

    @MockitoBean
    private com.quanta.demo0.feed.config.RecommendFeedInitializer recommendFeedInitializer;

    @MockitoBean
    private com.quanta.demo0.search.es.initializer.ElasticsearchIndexInitializer
            elasticsearchIndexInitializer;

    @MockitoBean
    private com.quanta.demo0.rag.vector.VectorStoreInitializer vectorStoreInitializer;

    @MockitoBean
    private com.quanta.demo0.rag.vector.ContentVectorSyncService contentVectorSyncService;

    @BeforeEach
    void resetIsolatedData() {
        purgeModerationQueue();
        ensureOutboxTraceColumn();
        clearRedis();
        jdbcTemplate.update("DELETE FROM tb_inbox_event");
        jdbcTemplate.update("DELETE FROM tb_outbox_event");
        jdbcTemplate.update("DELETE FROM tb_http_submission");
        jdbcTemplate.update("DELETE FROM tb_comment_like");
        jdbcTemplate.update("DELETE FROM tb_comment_image");
        jdbcTemplate.update("DELETE FROM tb_content_comment");
        jdbcTemplate.update("DELETE FROM tb_notification");
        jdbcTemplate.update("DELETE FROM tb_content_image");
        jdbcTemplate.update("DELETE FROM tb_question_answer");
        jdbcTemplate.update("DELETE FROM tb_content");
        jdbcTemplate.update("DELETE FROM user_role");
        jdbcTemplate.update("DELETE FROM tb_user_auth");
        jdbcTemplate.update("DELETE FROM tb_user");

        LocalDateTime now = LocalDateTime.now();
        jdbcTemplate.update(
                """
                INSERT INTO tb_user
                    (id, openid, nick_name, avatar_url, auth_status,
                     create_time, update_time, is_deleted, is_admin, account_status)
                VALUES
                    (?, ?, ?, ?, 2, ?, ?, 0, 0, 0),
                    (?, ?, ?, ?, 2, ?, ?, 0, 0, 0),
                    (?, ?, ?, ?, 2, ?, ?, 0, 0, 0),
                    (?, ?, ?, ?, 2, ?, ?, 0, 0, 0),
                    (?, ?, ?, ?, 0, ?, ?, 0, 0, 0)
                """,
                AUTHOR_ID, "rate-author", "限流作者", "https://example.test/a.png", now, now,
                FIRST_USER_ID, "rate-first", "限流用户一", "https://example.test/1.png", now, now,
                SECOND_USER_ID, "rate-second", "限流用户二", "https://example.test/2.png", now, now,
                THIRD_USER_ID, "rate-third", "限流用户三", "https://example.test/3.png", now, now,
                UNVERIFIED_USER_ID, "rate-unverified", "未认证用户", "https://example.test/u.png", now, now
        );
        jdbcTemplate.update(
                """
                INSERT INTO tb_user_auth
                    (user_id, identity_type, real_name, school_id, quanta_batch,
                     quanta_department, audit_status, create_time, update_time)
                VALUES
                    (?, 1, ?, ?, '2026', 'runtime', 1, ?, ?),
                    (?, 1, ?, ?, '2026', 'runtime', 1, ?, ?),
                    (?, 1, ?, ?, '2026', 'runtime', 1, ?, ?),
                    (?, 1, ?, ?, '2026', 'runtime', 1, ?, ?),
                    (?, 1, ?, ?, '2026', 'runtime', 0, ?, ?)
                """,
                AUTHOR_ID, "作者", "rate-author", now, now,
                FIRST_USER_ID, "用户一", "rate-first", now, now,
                SECOND_USER_ID, "用户二", "rate-second", now, now,
                THIRD_USER_ID, "用户三", "rate-third", now, now,
                UNVERIFIED_USER_ID, "未认证用户", "rate-unverified", now, now
        );
        jdbcTemplate.update(
                """
                INSERT INTO tb_content
                    (content_id, content_type, title, content, publish_user_id,
                     audit_status, liked, comment_count, collect_count,
                     create_time, update_time, is_deleted)
                VALUES
                    (?, 1, '限流验收帖子', '用于多账号限流真实链路验收', ?, 1, 0, 0, 0, ?, ?, 0),
                    (?, 2, '限流验收问题', '用于回答发布 happy path', ?, 1, 0, 0, 0, ?, ?, 0)
                """,
                CONTENT_ID, AUTHOR_ID, now, now,
                QUESTION_ID, AUTHOR_ID, now, now
        );
    }

    @AfterEach
    void clearRedisAfterTest() {
        listenerRegistry.getListenerContainers().forEach(container -> {
            if (container.isRunning()) {
                container.stop();
            }
        });
        clearRedis();
    }

    @Test
    void sameSourceIpQuotaRejectsThirdVerifiedAccountWithoutBusinessSideEffects() {
        configureLimits(2, 100);
        String firstToken = normalToken(FIRST_USER_ID);
        String secondToken = normalToken(SECOND_USER_ID);
        String thirdToken = normalToken(THIRD_USER_ID);

        ResponseEntity<String> first = postComment(firstToken, "同源 IP 第一条评论");
        assertThat(first.getStatusCode()).isEqualTo(HttpStatus.OK);
        long firstCommentId = json(first).path("data").asLong();
        approveThroughRealInbox(firstCommentId);

        ResponseEntity<String> second = postComment(secondToken, "同源 IP 第二条评论");
        assertThat(second.getStatusCode()).isEqualTo(HttpStatus.OK);

        int commentsBeforeThird = count("tb_content_comment");
        int outboxBeforeThird = count("tb_outbox_event");
        ResponseEntity<String> third = postComment(thirdToken, "同源 IP 第三条评论");

        assertThat(third.getStatusCode()).isEqualTo(HttpStatus.TOO_MANY_REQUESTS);
        assertThat(json(third).path("code").asInt()).isEqualTo(429);
        assertThat(third.getHeaders().getFirst("Retry-After"))
                .isNotBlank()
                .satisfies(value -> assertThat(Long.parseLong(value)).isGreaterThanOrEqualTo(1));
        assertThat(count("tb_content_comment")).isEqualTo(commentsBeforeThird);
        assertThat(count("tb_outbox_event")).isEqualTo(outboxBeforeThird);

        HttpHeaders visibleHeaders = new HttpHeaders();
        visibleHeaders.set("authorization", firstToken);
        ResponseEntity<String> visible = restTemplate.exchange(
                "/comment/list?contentId=" + CONTENT_ID + "&pageNum=1&pageSize=10&sortType=1",
                HttpMethod.GET,
                new HttpEntity<>(visibleHeaders),
                String.class);
        assertThat(visible.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(json(visible).path("data").path("list").toString())
                .contains("同源 IP 第一条评论");
    }

    @Test
    void sceneQuotaRejectsThirdVerifiedAccountWhenIpDimensionIsDisabled() {
        configureLimits(-1, 2);
        String firstToken = normalToken(FIRST_USER_ID);
        String secondToken = normalToken(SECOND_USER_ID);
        String thirdToken = normalToken(THIRD_USER_ID);

        assertThat(postComment(firstToken, "总额度第一条评论").getStatusCode())
                .isEqualTo(HttpStatus.OK);
        assertThat(postComment(secondToken, "总额度第二条评论").getStatusCode())
                .isEqualTo(HttpStatus.OK);

        int commentsBeforeThird = count("tb_content_comment");
        int outboxBeforeThird = count("tb_outbox_event");
        ResponseEntity<String> third = postComment(thirdToken, "总额度第三条评论");

        assertThat(third.getStatusCode()).isEqualTo(HttpStatus.TOO_MANY_REQUESTS);
        assertThat(json(third).path("code").asInt()).isEqualTo(429);
        assertThat(third.getHeaders().getFirst("Retry-After")).isNotBlank();
        assertThat(count("tb_content_comment")).isEqualTo(commentsBeforeThird);
        assertThat(count("tb_outbox_event")).isEqualTo(outboxBeforeThird);
    }

    @Test
    void contentAnswerAndUploadHappyPathsUseTheSameRealAuthenticatedBoundary() {
        configureLimits(50, 100);
        String token = normalToken(FIRST_USER_ID);

        int commentsBeforeAuth = count("tb_content_comment");
        int outboxBeforeAuth = count("tb_outbox_event");
        ResponseEntity<String> anonymous = postJsonWithoutToken(
                "/comment/send",
                Map.of(
                        "contentId", CONTENT_ID,
                        "content", "未登录请求不应进入评论业务",
                        "imageUrls", List.of()));
        assertThat(anonymous.getStatusCode()).isEqualTo(HttpStatus.UNAUTHORIZED);
        assertThat(count("tb_content_comment")).isEqualTo(commentsBeforeAuth);
        assertThat(count("tb_outbox_event")).isEqualTo(outboxBeforeAuth);

        String unverifiedToken = normalToken(UNVERIFIED_USER_ID);
        ResponseEntity<String> unverified = postComment(
                unverifiedToken,
                "未认证请求不应进入评论业务");
        assertThat(unverified.getStatusCode()).isEqualTo(HttpStatus.FORBIDDEN);
        assertThat(count("tb_content_comment")).isEqualTo(commentsBeforeAuth);
        assertThat(count("tb_outbox_event")).isEqualTo(outboxBeforeAuth);

        ResponseEntity<String> answer = postJson(
                "/answer/publish",
                token,
                Map.of(
                        "questionId", QUESTION_ID,
                        "content", "验证回答入口在多维度限流开启时仍可用"));
        assertThat(answer.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(json(answer).path("code").asInt()).isEqualTo(200);

        when(aliOssService.upload(any(byte[].class), any(String.class)))
                .thenReturn("https://example.test/runtime.png");
        MultipartBodyBuilder multipart = new MultipartBodyBuilder();
        byte[] png = Base64.getDecoder().decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aGO8AAAAASUVORK5CYII=");
        multipart.part("file", new ByteArrayResource(png) {
            @Override
            public String getFilename() {
                return "runtime.png";
            }
        }).contentType(MediaType.IMAGE_PNG);
        HttpHeaders uploadHeaders = new HttpHeaders();
        uploadHeaders.setContentType(MediaType.MULTIPART_FORM_DATA);
        uploadHeaders.set("authorization", token);
        ResponseEntity<String> upload = restTemplate.exchange(
                "/common/upload",
                HttpMethod.POST,
                new HttpEntity<>(multipart.build(), uploadHeaders),
                String.class);
        assertThat(upload.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(json(upload).path("code").asInt()).isEqualTo(200);
        String imageUrl = json(upload).path("data").asText();
        assertThat(imageUrl).isEqualTo("https://example.test/runtime.png");

        ResponseEntity<String> content = postJson(
                "/content/publish",
                token,
                Map.of(
                        "contentType", 1,
                        "title", "限流入口帖子 happy path",
                        "content", "验证帖子入口在多维度限流开启时仍可用",
                        "images", List.of(imageUrl)));
        assertThat(content.getStatusCode()).isEqualTo(HttpStatus.OK);
        JsonNode published = json(content);
        assertThat(published.path("code").asInt()).isEqualTo(200);
        long contentId = published.path("data").path("contentId").asLong();
        assertThat(contentId).isPositive();

        String readerToken = normalToken(SECOND_USER_ID);
        HttpHeaders readerHeaders = new HttpHeaders();
        readerHeaders.set("authorization", readerToken);
        HttpEntity<Void> readerRequest = new HttpEntity<>(readerHeaders);
        String detailUrl = "/content/detail/" + contentId;
        JsonNode pending = json(restTemplate.exchange(detailUrl, HttpMethod.GET, readerRequest, String.class));
        assertThat(pending.path("code").asInt()).isEqualTo(400);
        assertThat(pending.path("msg").asText()).isEqualTo("内容未通过审核");

        Map<String, Object> approval = Map.of("contentId", contentId, "auditResult", 1);
        assertThat(postJson("/admin/content/audit", readerToken, approval).getStatusCode())
                .isEqualTo(HttpStatus.FORBIDDEN);
        jdbcTemplate.update("INSERT INTO user_role(user_id, role_code, created_by) VALUES (?, 'CONTENT_AUDITOR', ?)",
                THIRD_USER_ID, THIRD_USER_ID);
        // 测试直接写角色表，像正常授予角色一样使旧认证快照失效。
        authentication.evict(THIRD_USER_ID);
        ResponseEntity<String> audit = postJson("/admin/content/audit", normalToken(THIRD_USER_ID), approval);
        assertThat(audit.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(json(audit).path("code").asInt()).isEqualTo(200);

        JsonNode visible = json(restTemplate.exchange(detailUrl, HttpMethod.GET, readerRequest, String.class));
        assertThat(visible.path("code").asInt()).isEqualTo(200);
        assertThat(visible.path("data").path("images").get(0).asText()).isEqualTo(imageUrl);
        assertThat(jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM tb_outbox_event WHERE aggregate_id=? AND event_type='SEARCH_RECONCILE_REQUESTED'",
                Integer.class, contentId)).isEqualTo(1);
    }

    /**
     * Runs one moderation event through the real Inbox workflow twice.
     * The external moderation decision is the only substituted boundary.
     */
    private void approveThroughRealInbox(long commentId) {
        when(contentModerationService.moderate(any(ModerationTaskMessage.class)))
                .thenReturn(ModerationResult.builder()
                        .decision(ModerationDecision.PASS)
                        .build());

        String payload = jdbcTemplate.queryForObject(
                "SELECT payload FROM tb_outbox_event "
                        + "WHERE event_type='MODERATION_REQUESTED' "
                        + "AND aggregate_type='COMMENT' AND aggregate_id=?",
                String.class,
                commentId);
        try {
            ModerationTaskMessage task = objectMapper.readValue(payload, ModerationTaskMessage.class);
            MessageListenerContainer container = moderationContainer();
            container.start();
            try {
                outboxDispatcher.dispatch();
                awaitUntil(
                        () -> commentAuditStatus(commentId) != null
                                && commentAuditStatus(commentId) == 1
                                && "SENT".equals(outboxStatus(commentId))
                                && "SUCCESS".equals(inboxStatus(task.getEventId())),
                        "first moderation event must be SENT, consumed and marked SUCCESS");
            } finally {
                container.stop();
            }

            assertThat(commentAuditStatus(commentId)).isEqualTo(1);
            assertThat(commentVisible(commentId)).isTrue();
            assertThat(inboxCount(task.getEventId())).isEqualTo(1);
            assertThat(outboxStatus(commentId)).isEqualTo("SENT");

            int outboxAfterFirstDelivery = count("tb_outbox_event");
            int commentCountAfterFirstDelivery = contentCommentCount();
            MessageListenerContainer duplicateContainer = moderationContainer();
            duplicateContainer.start();
            try {
                assertThat(reliableRabbitPublisher.send(
                        ModerationMQConfig.MODERATION_EXCHANGE,
                        ModerationMQConfig.MODERATION_ROUTING_KEY,
                        task,
                        task.getEventId())).isTrue();
                verify(moderationWorkflowServiceSpy,
                        timeout(5_000).times(2))
                        .process(argThat((ModerationTaskMessage candidate) ->
                                candidate != null
                                        && task.getEventId().equals(candidate.getEventId())));
            } finally {
                duplicateContainer.stop();
            }

            assertThat(commentAuditStatus(commentId)).isEqualTo(1);
            assertThat(inboxCount(task.getEventId())).isEqualTo(1);
            assertThat(count("tb_outbox_event")).isEqualTo(outboxAfterFirstDelivery);
            assertThat(contentCommentCount()).isEqualTo(commentCountAfterFirstDelivery);
        } catch (Exception exception) {
            throw new AssertionError("moderation outbox payload was not readable", exception);
        }
    }

    private MessageListenerContainer moderationContainer() {
        return listenerRegistry.getListenerContainers().stream()
                .filter(container -> container instanceof AbstractMessageListenerContainer
                        && Arrays.asList(((AbstractMessageListenerContainer) container).getQueueNames())
                        .contains(ModerationMQConfig.MODERATION_QUEUE))
                .findFirst()
                .orElseThrow(() -> new AssertionError(
                        "moderation Rabbit listener container was not registered"));
    }

    private void purgeModerationQueue() {
        RabbitAdmin rabbitAdmin = new RabbitAdmin(rabbitConnectionFactory);
        rabbitAdmin.initialize();
        rabbitAdmin.purgeQueue(ModerationMQConfig.MODERATION_QUEUE, true);
    }

    private void awaitUntil(BooleanSupplier condition, String description) {
        long deadline = System.nanoTime() + 15_000_000_000L;
        while (System.nanoTime() < deadline) {
            if (condition.getAsBoolean()) {
                return;
            }
            try {
                Thread.sleep(100L);
            } catch (InterruptedException exception) {
                Thread.currentThread().interrupt();
                throw new AssertionError("interrupted while waiting: " + description, exception);
            }
        }
        assertThat(condition.getAsBoolean()).as(description).isTrue();
    }

    private void configureLimits(int ipLimit, int sceneLimit) {
        RateLimitProperties.SceneLimits limits = rateLimitProperties.getScenes()
                .computeIfAbsent("comment-send", ignored -> new RateLimitProperties.SceneLimits());
        limits.setIpLimit(ipLimit);
        limits.setSceneLimit(sceneLimit);
        rateLimitProperties.setEnabled(true);
    }

    private ResponseEntity<String> postComment(String token, String content) {
        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        headers.set("authorization", token);
        Map<String, Object> body = Map.of(
                "contentId", CONTENT_ID,
                "content", content,
                "imageUrls", List.of());
        return restTemplate.exchange(
                "/comment/send",
                HttpMethod.POST,
                new HttpEntity<>(body, headers),
                String.class);
    }

    private ResponseEntity<String> postJson(String path, String token, Object body) {
        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        headers.set("authorization", token);
        return restTemplate.exchange(
                path,
                HttpMethod.POST,
                new HttpEntity<>(body, headers),
                String.class);
    }

    private ResponseEntity<String> postJsonWithoutToken(String path, Object body) {
        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        return restTemplate.exchange(
                path,
                HttpMethod.POST,
                new HttpEntity<>(body, headers),
                String.class);
    }

    private String normalToken(long userId) {
        String token = JwtUtil.createJWT(
                TEST_SECRET,
                3_600_000L,
                Map.of(JwtClaimsConstant.USER_ID, userId));
        redisTemplate.opsForValue().set(
                RedisConstants.LOGIN_USER_KEY + userId,
                token);
        return token;
    }

    private int count(String table) {
        Integer count = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM " + table,
                Integer.class);
        return count == null ? 0 : count;
    }

    private int contentCommentCount() {
        return count("tb_content_comment");
    }

    private Integer commentAuditStatus(long commentId) {
        Integer status = jdbcTemplate.queryForObject(
                "SELECT audit_status FROM tb_content_comment WHERE comment_id=?",
                Integer.class,
                commentId);
        return status;
    }

    private boolean commentVisible(long commentId) {
        Integer count = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM tb_content_comment "
                        + "WHERE comment_id=? AND audit_status=1 AND is_deleted=0",
                Integer.class,
                commentId);
        return count != null && count == 1;
    }

    private int inboxCount(String eventId) {
        Integer count = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM tb_inbox_event WHERE event_id=?",
                Integer.class,
                eventId);
        return count == null ? 0 : count;
    }

    private String outboxStatus(long commentId) {
        return jdbcTemplate.queryForObject(
                "SELECT status FROM tb_outbox_event "
                        + "WHERE event_type='MODERATION_REQUESTED' "
                        + "AND aggregate_type='COMMENT' AND aggregate_id=?",
                String.class,
                commentId);
    }

    private String inboxStatus(String eventId) {
        try {
            return jdbcTemplate.queryForObject(
                    "SELECT status FROM tb_inbox_event WHERE event_id=?",
                    String.class,
                    eventId);
        } catch (EmptyResultDataAccessException ignored) {
            return null;
        }
    }

    private JsonNode json(ResponseEntity<String> response) {
        try {
            return objectMapper.readTree(response.getBody());
        } catch (Exception exception) {
            throw new AssertionError("response was not JSON: " + response.getBody(), exception);
        }
    }

    private void clearRedis() {
        redisTemplate.getConnectionFactory().getConnection().serverCommands().flushDb();
    }

    /**
     * Keeps this test compatible with the checked-in submission schema while the
     * runtime outbox mapper carries its optional trace column.
     */
    private void ensureOutboxTraceColumn() {
        Integer columnCount = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM information_schema.columns "
                        + "WHERE table_schema=DATABASE() AND table_name='tb_outbox_event' "
                        + "AND column_name='trace_id'",
                Integer.class);
        if (columnCount != null && columnCount == 0) {
            jdbcTemplate.execute(
                    "ALTER TABLE tb_outbox_event "
                            + "ADD COLUMN trace_id VARCHAR(64) DEFAULT NULL AFTER event_id");
        }
    }
}
