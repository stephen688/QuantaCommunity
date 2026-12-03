package com.quanta.demo0.platform.security;

import com.quanta.demo0.platform.security.enums.RateLimitDimension;
import com.quanta.demo0.platform.security.model.RateLimitDecision;
import com.quanta.demo0.platform.security.service.impl.RateLimitServiceImpl;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.connection.RedisStandaloneConfiguration;
import org.springframework.data.redis.connection.lettuce.LettuceClientConfiguration;
import org.springframework.data.redis.connection.lettuce.LettuceConnectionFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.test.util.ReflectionTestUtils;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.utility.DockerImageName;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 模块：安全限流 —— 真实 Redis Lua 多维度限流边界。
 * 职责：验证用户尝试计数、IP/场景共享额度和并发原子性；不覆盖 HTTP/AOP 入口。
 */
@Testcontainers
class RateLimitRedisIntegrationTests {

    private static final DockerImageName REDIS_IMAGE =
            DockerImageName.parse("redis:7.2-alpine");

    @Container
    private static final GenericContainer<?> REDIS = new GenericContainer<>(REDIS_IMAGE)
            .withExposedPorts(6379);

    private LettuceConnectionFactory connectionFactory;
    private StringRedisTemplate redisTemplate;
    private RateLimitServiceImpl service;

    @BeforeEach
    void setUp() {
        connectionFactory = newConnectionFactory(REDIS);
        redisTemplate = new StringRedisTemplate(connectionFactory);
        redisTemplate.afterPropertiesSet();
        service = new RateLimitServiceImpl();
        ReflectionTestUtils.setField(service, "stringRedisTemplate", redisTemplate);
    }

    @AfterEach
    void tearDown() {
        if (redisTemplate != null) {
            redisTemplate.getConnectionFactory().getConnection().serverCommands().flushDb();
        }
        if (connectionFactory != null) {
            connectionFactory.destroy();
        }
    }

    @Test
    void userRejectionDoesNotConsumeSharedQuota() {
        String scene = scene();

        assertThat(service.checkMultiDimension(scene, "1", "192.0.2.1",
                1, 100, 100, 60, true).isAllowed()).isTrue();

        RateLimitDecision rejected = service.checkMultiDimension(scene, "1", "192.0.2.1",
                1, 100, 100, 60, true);
        assertThat(rejected.isAllowed()).isFalse();
        assertThat(rejected.getRejectedDimension()).isEqualTo(RateLimitDimension.USER);

        assertThat(service.checkMultiDimension(scene, "2", "192.0.2.1",
                1, 100, 100, 60, true).isAllowed()).isTrue();
        assertThat(redisTemplate.opsForValue().get(userKey(scene, "1"))).isEqualTo("2");
        assertThat(redisTemplate.opsForValue().get(sceneKey(scene))).isEqualTo("2");
        assertThat(redisTemplate.opsForValue().get(ipKey(scene, "192.0.2.1"))).isEqualTo("2");
    }

    @Test
    void ipRejectionDoesNotConsumeSceneQuota() {
        String scene = scene();

        assertThat(service.checkMultiDimension(scene, "1", "192.0.2.1",
                100, 1, 100, 60, true).isAllowed()).isTrue();

        RateLimitDecision rejected = service.checkMultiDimension(scene, "2", "192.0.2.1",
                100, 1, 100, 60, true);
        assertThat(rejected.isAllowed()).isFalse();
        assertThat(rejected.getRejectedDimension()).isEqualTo(RateLimitDimension.IP);

        assertThat(service.checkMultiDimension(scene, "3", "192.0.2.2",
                100, 1, 100, 60, true).isAllowed()).isTrue();
        assertThat(redisTemplate.opsForValue().get(sceneKey(scene))).isEqualTo("2");
        assertThat(redisTemplate.opsForValue().get(ipKey(scene, "192.0.2.1"))).isEqualTo("1");
    }

    @Test
    void sceneRejectionDoesNotConsumeOtherSharedQuota() {
        String scene = scene();

        assertThat(service.checkMultiDimension(scene, "1", "192.0.2.1",
                100, 100, 1, 60, true).isAllowed()).isTrue();

        RateLimitDecision rejected = service.checkMultiDimension(scene, "2", "192.0.2.2",
                100, 100, 1, 60, true);
        assertThat(rejected.isAllowed()).isFalse();
        assertThat(rejected.getRejectedDimension()).isEqualTo(RateLimitDimension.SCENE);

        assertThat(redisTemplate.opsForValue().get(sceneKey(scene))).isEqualTo("1");
        assertThat(redisTemplate.opsForValue().get(ipKey(scene, "192.0.2.2"))).isNull();
    }

    @Test
    void rejectionReasonUsesUserBeforeIpAndScene() {
        String scene = scene();

        assertThat(service.checkMultiDimension(scene, "1", "192.0.2.1",
                1, 1, 1, 60, true).isAllowed()).isTrue();
        RateLimitDecision rejected = service.checkMultiDimension(scene, "1", "192.0.2.1",
                1, 1, 1, 60, true);

        assertThat(rejected.isAllowed()).isFalse();
        assertThat(rejected.getRejectedDimension()).isEqualTo(RateLimitDimension.USER);
        assertThat(rejected.getRetryAfterSeconds()).isGreaterThanOrEqualTo(1L);
    }

    @Test
    void shortWindowRecoversAfterExpiry() throws InterruptedException {
        String scene = scene();

        assertThat(service.checkMultiDimension(scene, "1", "192.0.2.1",
                1, 1, 1, 1, true).isAllowed()).isTrue();
        assertThat(service.checkMultiDimension(scene, "1", "192.0.2.1",
                1, 1, 1, 1, true).isAllowed()).isFalse();

        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(4);
        RateLimitDecision recovered;
        do {
            Thread.sleep(50L);
            recovered = service.checkMultiDimension(scene, "1", "192.0.2.1",
                    1, 1, 1, 1, true);
        } while (!recovered.isAllowed() && System.nanoTime() < deadline);

        assertThat(recovered.isAllowed()).isTrue();
    }

    @Test
    void disabledSharedDimensionsUseLegacyUserKeyAndAllowMissingIp() {
        String scene = scene();

        assertThat(service.checkMultiDimension(scene, "legacy-user", null,
                1, -1, -1, 60, true).isAllowed()).isTrue();
        RateLimitDecision rejected = service.checkMultiDimension(scene, "legacy-user", null,
                1, -1, -1, 60, true);

        assertThat(rejected.isAllowed()).isFalse();
        assertThat(rejected.getRejectedDimension()).isEqualTo(RateLimitDimension.NONE);
        assertThat(redisTemplate.opsForValue().get(userKey(scene, "legacy-user")))
                .isEqualTo("2");
        assertThat(redisTemplate.opsForValue().get(sceneKey(scene))).isNull();
    }

    @Test
    void retryAfterUsesLongestBlockingDimensionTtl() {
        String scene = scene();
        assertThat(service.checkMultiDimension(scene, "ttl-user", "192.0.2.3",
                1, 1, 1, 60, true).isAllowed()).isTrue();

        redisTemplate.expire(userKey(scene, "ttl-user"), 2, TimeUnit.SECONDS);
        redisTemplate.expire(ipKey(scene, "192.0.2.3"), 8, TimeUnit.SECONDS);
        redisTemplate.expire(sceneKey(scene), 3, TimeUnit.SECONDS);

        RateLimitDecision rejected = service.checkMultiDimension(scene, "ttl-user", "192.0.2.3",
                1, 1, 1, 60, true);

        assertThat(rejected.isAllowed()).isFalse();
        assertThat(rejected.getRejectedDimension()).isEqualTo(RateLimitDimension.USER);
        assertThat(rejected.getRetryAfterSeconds())
                .as("retry-after must follow the longest blocking dimension")
                .isGreaterThanOrEqualTo(6L);
    }

    @Test
    void rejectedUserAttemptDoesNotExtendExistingWindow() {
        String scene = scene();
        assertThat(service.checkMultiDimension(scene, "ttl-user", "192.0.2.4",
                1, 100, 100, 60, true).isAllowed()).isTrue();
        long before = redisTemplate.getExpire(userKey(scene, "ttl-user"), TimeUnit.SECONDS);

        assertThat(service.checkMultiDimension(scene, "ttl-user", "192.0.2.4",
                1, 100, 100, 60, true).isAllowed()).isFalse();
        long after = redisTemplate.getExpire(userKey(scene, "ttl-user"), TimeUnit.SECONDS);

        assertThat(after).isLessThanOrEqualTo(before);
    }

    @Test
    void concurrentIpQuotaAllowsExactlyConfiguredNumber() throws Exception {
        String scene = scene();
        List<RateLimitDecision> decisions = runConcurrent(20, index ->
                service.checkMultiDimension(scene, "user-" + index, "192.0.2.10",
                        100, 5, 100, 60, true));

        assertThat(decisions).extracting(RateLimitDecision::isAllowed)
                .containsExactlyInAnyOrderElementsOf(allowedPattern(5, 20));
        assertThat(redisTemplate.opsForValue().get(ipKey(scene, "192.0.2.10"))).isEqualTo("5");
    }

    @Test
    void concurrentSceneQuotaAllowsExactlyConfiguredNumber() throws Exception {
        String scene = scene();
        List<RateLimitDecision> decisions = runConcurrent(20, index ->
                service.checkMultiDimension(scene, "user-" + index, "192.0.2." + (20 + index),
                        100, 100, 5, 60, true));

        assertThat(decisions).extracting(RateLimitDecision::isAllowed)
                .containsExactlyInAnyOrderElementsOf(allowedPattern(5, 20));
        assertThat(redisTemplate.opsForValue().get(sceneKey(scene))).isEqualTo("5");
    }

    private List<RateLimitDecision> runConcurrent(
            int count,
            java.util.function.Function<Integer, RateLimitDecision> invocation
    ) throws Exception {
        ExecutorService executor = Executors.newFixedThreadPool(count);
        CountDownLatch ready = new CountDownLatch(count);
        CountDownLatch start = new CountDownLatch(1);
        try {
            List<Future<RateLimitDecision>> futures = new ArrayList<>();
            for (int index = 0; index < count; index++) {
                int subjectIndex = index;
                futures.add(executor.submit(() -> {
                    ready.countDown();
                    assertThat(start.await(5, TimeUnit.SECONDS)).isTrue();
                    return invocation.apply(subjectIndex);
                }));
            }
            assertThat(ready.await(5, TimeUnit.SECONDS)).isTrue();
            start.countDown();

            List<RateLimitDecision> decisions = new ArrayList<>();
            for (Future<RateLimitDecision> future : futures) {
                decisions.add(future.get(10, TimeUnit.SECONDS));
            }
            return decisions;
        } finally {
            executor.shutdownNow();
        }
    }

    private static List<Boolean> allowedPattern(int allowed, int total) {
        List<Boolean> expected = new ArrayList<>();
        for (int index = 0; index < allowed; index++) {
            expected.add(true);
        }
        for (int index = allowed; index < total; index++) {
            expected.add(false);
        }
        return expected;
    }

    private static String scene() {
        return "test-multi-" + UUID.randomUUID();
    }

    private static String userKey(String scene, String subject) {
        return "security:rate-limit:" + scene + ":" + subject;
    }

    private static String ipKey(String scene, String ip) {
        return "security:rate-limit:v1:" + scene + ":ip:" + ip;
    }

    private static String sceneKey(String scene) {
        return "security:rate-limit:v1:" + scene + ":total";
    }

    private static LettuceConnectionFactory newConnectionFactory(
            GenericContainer<?> redis
    ) {
        LettuceClientConfiguration clientConfiguration =
                LettuceClientConfiguration.builder()
                        .commandTimeout(Duration.ofSeconds(2))
                        .build();
        LettuceConnectionFactory factory = new LettuceConnectionFactory(
                new RedisStandaloneConfiguration(
                        redis.getHost(),
                        redis.getMappedPort(6379)
                ),
                clientConfiguration
        );
        factory.afterPropertiesSet();
        return factory;
    }
}
