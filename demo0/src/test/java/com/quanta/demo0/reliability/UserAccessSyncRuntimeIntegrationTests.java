package com.quanta.demo0.reliability;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.quanta.demo0.identity.service.IdentityQueryService;
import com.quanta.demo0.platform.audit.mapper.AdminAuditLogMapper;
import com.quanta.demo0.platform.mq.mapper.InboxEventMapper;
import com.quanta.demo0.platform.mq.mapper.OutboxEventMapper;
import com.quanta.demo0.platform.mq.outbox.OutboxDispatcher;
import com.quanta.demo0.platform.mq.outbox.OutboxRouteRegistry;
import com.quanta.demo0.platform.redis.properties.ReadPathCacheProperties;
import com.quanta.demo0.platform.security.context.BaseContext;
import com.quanta.demo0.platform.security.mapper.UserRoleMapper;
import com.quanta.demo0.platform.security.properties.JwtProperties;
import com.quanta.demo0.platform.security.properties.QuantabotProperties;
import com.quanta.demo0.platform.security.service.AuthenticationSnapshotCache;
import com.quanta.demo0.platform.security.service.SessionService;
import com.quanta.demo0.platform.security.service.impl.AuthenticationSnapshotCacheImpl;
import com.quanta.demo0.platform.security.service.impl.TokenAuthenticationServiceImpl;
import com.quanta.demo0.user.controller.user.UserController;
import com.quanta.demo0.user.mq.config.UserAccessSyncMQConfig;
import com.quanta.demo0.user.mq.message.UserAccessSyncMessage;
import com.quanta.demo0.user.service.AdminUserService;
import com.quanta.demo0.user.service.UserQueryService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.amqp.rabbit.core.RabbitAdmin;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.amqp.rabbit.listener.RabbitListenerEndpointRegistry;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.messaging.simp.stomp.StompHeaders;
import org.springframework.messaging.simp.stomp.StompSession;
import org.springframework.messaging.simp.stomp.StompSessionHandlerAdapter;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.test.web.servlet.result.MockMvcResultMatchers;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.socket.WebSocketHttpHeaders;
import org.springframework.web.socket.client.standard.StandardWebSocketClient;
import org.springframework.web.socket.messaging.WebSocketStompClient;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.containers.MySQLContainer;
import org.testcontainers.containers.RabbitMQContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

import java.net.URI;
import java.time.LocalDateTime;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.function.BooleanSupplier;

import static com.quanta.demo0.platform.redis.constant.RedisConstants.*;
import static com.quanta.demo0.user.mq.consumer.UserAccessSyncConsumer.CONSUMER_NAME;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.Mockito.doThrow;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;

/** 用户域真栈验收。通过真实 HTTP/JWT、MySQL、Redis、RabbitMQ 和 STOMP 测账号同步。 */
@Testcontainers
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT, properties = {
        "spring.rabbitmq.listener.simple.auto-startup=false",
        "spring.data.redis.timeout=750ms", "spring.data.redis.connect-timeout=750ms",
        "spring.sql.init.mode=never",
        "quanta.outbox.dispatch.fixed-delay-ms=3600000",
        "quanta.user-access-sync.retry-delay-ms=2000",
        "quanta.security.dev-login-enabled=true",
        "quanta.recommend.warmup-on-startup=false",
        "quanta.jwt.user-secret-key=isolated-user-access-sync-test-secret-0123456789",
        "quanta.wechat.appid=isolated-test", "quanta.wechat.secret=isolated-test",
        "spring.ai.openai.api-key=isolated-test", "spring.ai.openai.base-url=http://127.0.0.1:1",
        "spring.ai.qwen-openai.api-key=isolated-test", "spring.ai.qwen-openai.base-url=http://127.0.0.1:1",
        "rag.enabled=false", "rag.ai-enabled=false",
        "spring.elasticsearch.host=127.0.0.1", "spring.elasticsearch.port=1", "spring.elasticsearch.scheme=http"
})
@DirtiesContext(classMode = DirtiesContext.ClassMode.AFTER_CLASS)
class UserAccessSyncRuntimeIntegrationTests {
    private static final long ADMIN = 201L;
    private static final long TARGET = 202L;
    private static final String STATUS_PATH = "/admin/user/" + TARGET + "/access-sync";
    private static final String TOKEN_KEY = LOGIN_USER_KEY + TARGET;
    private static final String BANNED_KEY = USER_BANNED_KEY + TARGET;
    private static final String SEQUENCE_KEY = USER_ACCESS_SYNC_SEQUENCE_KEY + TARGET;

    @Container
    static final MySQLContainer<?> MYSQL = new MySQLContainer<>("mysql:8.0.43")
            .withDatabaseName("demo").withUsername("demo").withPassword("demo")
            .withInitScript("db/read-path-cache-runtime-schema.sql");
    @Container
    static final GenericContainer<?> REDIS = new GenericContainer<>("redis:7.2-alpine").withExposedPorts(6379);
    @Container
    static final RabbitMQContainer RABBIT = new RabbitMQContainer("rabbitmq:3.13-management-alpine")
            .withAdminUser("runtime").withAdminPassword("runtime");

    @DynamicPropertySource
    static void containerProperties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", MYSQL::getJdbcUrl);
        registry.add("spring.datasource.username", MYSQL::getUsername);
        registry.add("spring.datasource.password", MYSQL::getPassword);
        registry.add("spring.data.redis.host", REDIS::getHost);
        registry.add("spring.data.redis.port", REDIS::getFirstMappedPort);
        registry.add("spring.rabbitmq.host", RABBIT::getHost);
        registry.add("spring.rabbitmq.port", RABBIT::getAmqpPort);
        registry.add("spring.rabbitmq.username", RABBIT::getAdminUsername);
        registry.add("spring.rabbitmq.password", RABBIT::getAdminPassword);
    }

    @Autowired TestRestTemplate http;
    @Autowired ObjectMapper json;
    @Autowired JdbcTemplate jdbc;
    @Autowired StringRedisTemplate redis;
    @Autowired RabbitTemplate rabbit;
    @Autowired RabbitAdmin rabbitAdmin;
    @Autowired RabbitListenerEndpointRegistry listeners;
    @Autowired OutboxDispatcher dispatcher;
    @Autowired OutboxEventMapper outbox;
    @Autowired InboxEventMapper inbox;
    @Autowired OutboxRouteRegistry routes;
    @Autowired AuthenticationSnapshotCache authentication;
    @Autowired PlatformTransactionManager transactions;
    @Autowired AdminUserService adminUsers;
    @Autowired UserQueryService users;
    @Autowired IdentityQueryService identity;
    @Autowired UserRoleMapper roles;
    @Autowired JwtProperties jwt;
    @Autowired QuantabotProperties bot;
    @Autowired ReadPathCacheProperties cacheProperties;
    @Autowired SessionService sessions;
    @Autowired UserController userController;
    @LocalServerPort int port;

    @MockitoSpyBean AdminAuditLogMapper audits;
    @MockitoBean com.quanta.demo0.rag.vector.VectorStoreInitializer vectorStoreInitializer;
    @MockitoBean com.quanta.demo0.search.es.initializer.ElasticsearchIndexInitializer elasticsearchIndexInitializer;

    @BeforeEach
    void resetIsolatedAccounts() {
        var listener = listeners.getListenerContainer(UserAccessSyncMQConfig.LISTENER);
        listener.stop();
        rabbitAdmin.initialize();
        rabbitAdmin.purgeQueue(UserAccessSyncMQConfig.QUEUE);
        rabbitAdmin.purgeQueue(UserAccessSyncMQConfig.RETRY_QUEUE);
        rabbitAdmin.purgeQueue(UserAccessSyncMQConfig.DEAD_QUEUE);
        redis.delete(java.util.List.of(TOKEN_KEY, BANNED_KEY, SEQUENCE_KEY, LOGIN_USER_KEY + ADMIN, USER_FOLLOWER_RANK_KEY));
        for (String table : java.util.List.of("tb_inbox_event", "tb_outbox_event", "admin_audit_log", "user_role", "tb_user")) {
            jdbc.update("DELETE FROM " + table);
        }
        jdbc.update("""
                INSERT INTO tb_user(id, openid, nick_name, account_status, auth_status, is_deleted, is_admin)
                VALUES (?, 'test_openid_123456', '管理员', 0, 0, 0, 1),
                       (?, 'test_openid_2', '第二测试账号', 0, 0, 0, 0)
                """, ADMIN, TARGET);
        jdbc.update("INSERT INTO user_role(user_id, role_code, created_by) VALUES (?, 'SUPER_ADMIN', ?)", ADMIN, ADMIN);
        authentication.evict(ADMIN);
        authentication.evict(TARGET);
        listener.start();
    }

    @Test
    void failedAuditAndRollbackKeepMySqlOutboxAndRedisConsistent() throws Exception {
        String target = login("test2");
        String admin = login("test");
        redis.opsForZSet().add(USER_FOLLOWER_RANK_KEY, Long.toString(TARGET), 11);
        new TransactionTemplate(transactions).executeWithoutResult(status -> {
            adminUsers.banUser(TARGET);
            assertThat(accountStatus()).isEqualTo(1);
            assertThat(auditCount("SUCCESS")).isEqualTo(1);
            assertThat(outbox.selectLatestUserAccessSync(TARGET)).isNotNull();
            status.setRollbackOnly();
        });
        assertThat(accountStatus()).isZero();
        assertThat(auditCount("SUCCESS")).isZero();
        assertThat(outbox.selectLatestUserAccessSync(TARGET)).isNull();
        assertThat(redis.opsForValue().get(TOKEN_KEY)).isEqualTo(target);
        assertThat(redis.hasKey(BANNED_KEY)).isFalse();
        assertThat(redis.opsForZSet().score(USER_FOLLOWER_RANK_KEY, Long.toString(TARGET))).isEqualTo(11);

        doThrow(new IllegalStateException("controlled success-audit failure")).when(audits)
                .insert(argThat(record -> record != null && "SUCCESS".equals(record.getResultStatus())));
        assertThat(body(exchange(HttpMethod.POST, "/admin/user/ban/" + TARGET, admin, null)).path("code").asInt())
                .isNotEqualTo(200);
        assertThat(accountStatus()).isZero();
        assertThat(auditCount("SUCCESS")).isZero();
        assertThat(auditCount("FAILED")).isEqualTo(1);
        assertThat(outbox.selectLatestUserAccessSync(TARGET)).isNull();
        assertThat(redis.opsForValue().get(TOKEN_KEY)).isEqualTo(target);
        assertThat(redis.hasKey(BANNED_KEY)).isFalse();
        assertThat(redis.opsForZSet().score(USER_FOLLOWER_RANK_KEY, Long.toString(TARGET))).isEqualTo(11);
    }

    @Test
    void banAndUnbanReachHttpStompAndASeparateWarmAuthenticationCache() throws Exception {
        String target = login("test2");
        String admin = login("test");
        assertThat(exchange(HttpMethod.GET, STATUS_PATH, target, null).getStatusCode()).isEqualTo(HttpStatus.FORBIDDEN);
        assertThat(exchange(HttpMethod.GET, STATUS_PATH, null, null).getStatusCode()).isEqualTo(HttpStatus.UNAUTHORIZED);
        redis.opsForZSet().add(USER_FOLLOWER_RANK_KEY, Long.toString(TARGET), 11);
        var existingClient = new WebSocketStompClient(new StandardWebSocketClient());
        try {
            StompSession connectedBeforeBan = connectStomp(existingClient, target).get(8, TimeUnit.SECONDS);
            assertThat(connectedBeforeBan.isConnected()).isTrue();
            var ban = operation("ban", admin);
            assertThat(status(admin).path("status").asText()).isEqualTo("SYNCING");
            assertThat(accountStatus()).isEqualTo(1);
            assertThat(redis.opsForValue().get(TOKEN_KEY)).isEqualTo(target);
            dispatcher.dispatch();
            awaitInbox(ban.path("eventId").asText(), "SUCCESS");
            assertThat(outbox.selectLatestUserAccessSync(TARGET).getStatus()).isEqualTo("SENT");
            assertThat(status(admin).path("status").asText()).isEqualTo("APPLIED");
            assertThat(redis.opsForValue().get(BANNED_KEY)).isEqualTo("1");
            assertThat(redis.hasKey(TOKEN_KEY)).isFalse();
            assertThat(redis.opsForZSet().score(USER_FOLLOWER_RANK_KEY, Long.toString(TARGET))).isNull();
            assertThat(exchange(HttpMethod.GET, "/user/info", target, null).getStatusCode()).isEqualTo(HttpStatus.UNAUTHORIZED);
            assertStomp(target, false);
            assertThat(body(exchange(HttpMethod.POST, "/user/login", null, Map.of("code", "test2")))
                    .path("code").asInt()).isEqualTo(401);
            assertThat(connectedBeforeBan.isConnected()).isTrue();
            connectedBeforeBan.disconnect();
        } finally {
            existingClient.stop();
        }

        // 模拟认证实例收到封禁前通过鉴权、在封禁同步后才执行的退出。
        sessions.logout(TARGET, target);
        assertThat(redis.opsForValue().get(BANNED_KEY)).isEqualTo("1");

        var remoteCache = new AuthenticationSnapshotCacheImpl(users, identity, roles, bot, cacheProperties);
        assertThat(remoteCache.get(TARGET, false).accountStatus()).isEqualTo(1);
        var remoteAuthentication = new TokenAuthenticationServiceImpl();
        ReflectionTestUtils.setField(remoteAuthentication, "jwtProperties", jwt);
        ReflectionTestUtils.setField(remoteAuthentication, "quantabotProperties", bot);
        ReflectionTestUtils.setField(remoteAuthentication, "stringRedisTemplate", redis);
        ReflectionTestUtils.setField(remoteAuthentication, "authenticationSnapshotCache", remoteCache);

        var unban = operation("unban", admin);
        assertThat(redis.hasKey(BANNED_KEY)).isTrue();
        dispatcher.dispatch();
        awaitInbox(unban.path("eventId").asText(), "SUCCESS");
        assertThat(status(admin).path("status").asText()).isEqualTo("APPLIED");
        assertThat(redis.hasKey(BANNED_KEY)).isFalse();
        assertThat(accountStatus()).isZero();
        String renewed = login("test2");
        assertThat(renewed).isNotEqualTo(target);
        assertThat(remoteCache.get(TARGET, false).accountStatus()).isEqualTo(1);
        assertThat(remoteAuthentication.authenticate(renewed).getUserId()).isEqualTo(TARGET);
        assertThat(exchange(HttpMethod.GET, "/user/info", renewed, null).getStatusCode()).isEqualTo(HttpStatus.OK);
        assertStomp(renewed, true);
        assertThat(auditCount("SUCCESS")).isEqualTo(2);
    }

    @Test
    void earlierBanAndDuplicateUnbanCannotRevokeTheNewSession() throws Exception {
        String old = login("test2");
        String admin = login("test");
        String ban = operation("ban", admin).path("eventId").asText();
        JsonNode unban = operation("unban", admin);
        String unbanId = unban.path("eventId").asText();
        assertThat(redis.opsForValue().get(TOKEN_KEY)).isEqualTo(old);

        var route = routes.resolve(outbox.selectByEventId(unbanId));
        var wrongAccount = (UserAccessSyncMessage) route.getMessage();
        wrongAccount.setUserId(ADMIN);
        rabbit.convertAndSend(route.getExchange(), route.getRoutingKey(), wrongAccount);
        await("有误的目标账号消息已处理", () -> rabbitAdmin.getQueueInfo(UserAccessSyncMQConfig.DEAD_QUEUE).getMessageCount() > 0
                || inbox.selectByConsumerAndEvent(CONSUMER_NAME, unbanId) != null);
        assertThat(inbox.selectByConsumerAndEvent(CONSUMER_NAME, unbanId))
                .as("错误目标账号不得占用真实解封事件的 Inbox")
                .isNull();

        publish(unbanId);
        awaitInbox(unbanId, "SUCCESS");
        assertThat(redis.hasKey(TOKEN_KEY)).isFalse();
        assertThat(redis.hasKey(BANNED_KEY)).isFalse();
        String renewed = login("test2");
        assertThat(renewed).isNotEqualTo(old);
        // 旧请求已通过鉴权，在解封并再次登录后才进入退出处理。
        BaseContext.setCurrentId(TARGET);
        try {
            MockMvcBuilders.standaloneSetup(userController).build()
                    .perform(post("/user/logout").header(jwt.getUserTokenName(), "Bearer " + old))
                    .andExpect(MockMvcResultMatchers.status().isOk());
        } finally {
            BaseContext.removeCurrentId();
        }
        assertThat(redis.opsForValue().get(TOKEN_KEY))
                .as("迟到的退出只能撤销该请求携带的旧令牌")
                .isEqualTo(renewed);
        publish(ban);
        awaitInbox(ban, "SUCCESS");

        // 模拟 Redis 落地后、Inbox 成功落库前失去消费进程。
        jdbc.update("DELETE FROM tb_inbox_event WHERE consumer_name=? AND event_id=?", CONSUMER_NAME, unbanId);
        publish(unbanId);
        awaitInbox(unbanId, "SUCCESS");
        publish(unbanId);
        assertThat(redis.opsForValue().get(TOKEN_KEY)).isEqualTo(renewed);
        assertThat(redis.opsForValue().get(SEQUENCE_KEY)).isEqualTo(unban.path("sequence").asText());
        assertThat(redis.hasKey(BANNED_KEY)).isFalse();
        assertThat(exchange(HttpMethod.GET, "/user/info", old, null).getStatusCode()).isEqualTo(HttpStatus.UNAUTHORIZED);
        assertThat(auditCount("SUCCESS")).isEqualTo(2);
        assertThat(body(exchange(HttpMethod.POST, "/user/logout", renewed, null)).path("code").asInt()).isEqualTo(200);
        assertThat(redis.hasKey(TOKEN_KEY)).isFalse();
    }

    @Test
    void redisPauseRetriesThroughTheBrokerWithoutAnotherAudit() throws Exception {
        login("test2");
        String admin = login("test");
        var ban = operation("ban", admin);
        String eventId = ban.path("eventId").asText();
        REDIS.getDockerClient().pauseContainerCmd(REDIS.getContainerId()).exec();
        try {
            dispatcher.dispatch();
            awaitInbox(eventId, "RETRYING");
        } finally {
            REDIS.getDockerClient().unpauseContainerCmd(REDIS.getContainerId()).exec();
        }
        awaitInbox(eventId, "SUCCESS");
        assertThat(inbox.selectByConsumerAndEvent(CONSUMER_NAME, eventId).getRetryCount()).isGreaterThan(0);
        assertThat(status(admin).path("status").asText()).isEqualTo("APPLIED");
        assertThat(redis.opsForValue().get(BANNED_KEY)).isEqualTo("1");
        assertThat(redis.hasKey(TOKEN_KEY)).isFalse();
        assertThat(auditCount("SUCCESS")).isEqualTo(1);
    }

    @Test
    void retryExhaustionIsVisibleAndRetentionKeepsTheLatestResult() throws Exception {
        String target = login("test2");
        String admin = login("test");
        redis.opsForValue().set(USER_FOLLOWER_RANK_KEY, "controlled-wrong-type");
        String eventId = operation("ban", admin).path("eventId").asText();
        dispatcher.dispatch();
        awaitInbox(eventId, "DEAD");
        await("dead letter queue", () -> rabbitAdmin.getQueueInfo(UserAccessSyncMQConfig.DEAD_QUEUE).getMessageCount() > 0);
        assertThat(status(admin).path("status").asText()).isEqualTo("FAILED");
        assertThat(redis.hasKey(BANNED_KEY)).isFalse();
        assertThat(redis.opsForValue().get(TOKEN_KEY)).isEqualTo(target);
        redis.delete(USER_FOLLOWER_RANK_KEY);
        assertThat(body(exchange(HttpMethod.POST,
                "/admin/events/inbox/" + CONSUMER_NAME + "/" + eventId + "/replay", admin,
                Map.of("reason", "isolated repair"))).path("code").asInt()).isEqualTo(200);
        dispatcher.dispatch();
        awaitInbox(eventId, "SUCCESS");
        inbox.deleteSuccessBefore(LocalDateTime.now().plusMinutes(1));
        outbox.deleteCompletedBefore(LocalDateTime.now().plusMinutes(1));
        assertThat(status(admin).path("status").asText()).isEqualTo("APPLIED");
        assertThat(auditCount("SUCCESS")).isEqualTo(1);
    }

    private int accountStatus() {
        return jdbc.queryForObject("SELECT account_status FROM tb_user WHERE id=?", Integer.class, TARGET);
    }

    private int auditCount(String state) {
        return jdbc.queryForObject("SELECT COUNT(*) FROM admin_audit_log WHERE target_type='USER' AND target_id=? AND result_status=?",
                Integer.class, Long.toString(TARGET), state);
    }

    private String login(String code) throws Exception {
        JsonNode response = body(exchange(HttpMethod.POST, "/user/login", null, Map.of("code", code)));
        assertThat(response.path("code").asInt()).isEqualTo(200);
        return response.path("data").path("token").asText();
    }

    private JsonNode operation(String operation, String admin) throws Exception {
        var response = exchange(HttpMethod.POST, "/admin/user/" + operation + "/" + TARGET, admin, null);
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
        var payload = body(response);
        assertThat(payload.path("code").asInt()).isEqualTo(200);
        var data = payload.path("data");
        assertThat(data.path("eventId").asText()).isNotBlank();
        assertThat(data.path("status").asText()).isEqualTo("SYNCING");
        return data;
    }

    private JsonNode status(String admin) throws Exception {
        var payload = body(exchange(HttpMethod.GET, STATUS_PATH, admin, null));
        assertThat(payload.path("code").asInt()).isEqualTo(200);
        return payload.path("data");
    }

    private void publish(String eventId) {
        var route = routes.resolve(outbox.selectByEventId(eventId));
        rabbit.convertAndSend(route.getExchange(), route.getRoutingKey(), route.getMessage());
    }

    private void awaitInbox(String eventId, String state) throws InterruptedException {
        await("Inbox " + state, () -> {
            var event = inbox.selectByConsumerAndEvent(CONSUMER_NAME, eventId);
            return event != null && state.equals(event.getStatus());
        });
    }

    private void await(String description, BooleanSupplier condition) throws InterruptedException {
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(16);
        while (!condition.getAsBoolean() && System.nanoTime() < deadline) Thread.sleep(40);
        assertThat(condition.getAsBoolean()).as(description).isTrue();
    }

    private void assertStomp(String token, boolean accepted) throws Exception {
        var client = new WebSocketStompClient(new StandardWebSocketClient());
        try {
            var handshake = connectStomp(client, token);
            if (accepted) {
                StompSession session = handshake.get(8, TimeUnit.SECONDS);
                assertThat(session.isConnected()).isTrue();
                session.disconnect();
            } else {
                assertThatThrownBy(() -> handshake.get(3, TimeUnit.SECONDS))
                        .isInstanceOfAny(ExecutionException.class, TimeoutException.class);
                handshake.cancel(true);
            }
        } finally {
            client.stop();
        }
    }

    private CompletableFuture<StompSession> connectStomp(WebSocketStompClient client, String token) {
        var headers = new StompHeaders();
        headers.add("authorization", token);
        return client.connectAsync(URI.create("ws://127.0.0.1:" + port + "/ws"),
                new WebSocketHttpHeaders(), headers, new StompSessionHandlerAdapter() {});
    }

    private ResponseEntity<String> exchange(HttpMethod method, String path, String token, Object body) {
        var headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        if (token != null) headers.set("authorization", token);
        return http.exchange(path, method, new HttpEntity<>(body, headers), String.class);
    }

    private JsonNode body(ResponseEntity<String> response) throws Exception {
        return json.readTree(response.getBody());
    }
}
