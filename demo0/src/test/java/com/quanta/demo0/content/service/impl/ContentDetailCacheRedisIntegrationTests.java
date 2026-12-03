package com.quanta.demo0.content.service.impl;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import com.quanta.demo0.platform.redis.constant.RedisConstants;
import com.quanta.demo0.content.enums.ContentDetailState;
import com.quanta.demo0.platform.redis.properties.ReadPathCacheProperties;
import com.quanta.demo0.content.vo.ContentDetailCacheEntry;
import com.quanta.demo0.content.vo.ContentDetailSnapshot;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import org.springframework.data.redis.connection.RedisStandaloneConfiguration;
import org.springframework.data.redis.connection.lettuce.LettuceClientConfiguration;
import org.springframework.data.redis.connection.lettuce.LettuceConnectionFactory;
import org.springframework.data.redis.core.RedisCallback;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.testcontainers.DockerClientFactory;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.utility.DockerImageName;

import java.time.Clock;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Supplier;
import java.util.stream.Stream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * 详情缓存 Redis 真栈验收：验证 Caffeine/L2 分层、负结果、墓碑和条件回填边界。
 * 测试只使用临时 Redis，不触碰业务数据库；Redis 故障场景使用独立容器，避免污染共享容器。
 */
@Testcontainers
class ContentDetailCacheRedisIntegrationTests {

    private static final DockerImageName REDIS_IMAGE = DockerImageName.parse("redis:7.2-alpine");
    private static final long CONTENT_ID = 91001L;
    private static final String TOMBSTONE_PREFIX = "__INVALIDATED__:";

    @Container
    private static final GenericContainer<?> REDIS = new GenericContainer<>(REDIS_IMAGE)
            .withExposedPorts(6379);

    private LettuceConnectionFactory connectionFactory;
    private StringRedisTemplate redisTemplate;
    private ObjectMapper objectMapper;
    private ReadPathCacheProperties properties;
    private final List<ContentDetailCacheServiceImpl> caches = new ArrayList<>();

    @BeforeEach
    void setUp() {
        connectionFactory = newConnectionFactory(REDIS);
        redisTemplate = new StringRedisTemplate(connectionFactory);
        redisTemplate.afterPropertiesSet();
        deleteDetailKeys(redisTemplate);

        objectMapper = new ObjectMapper().registerModule(new JavaTimeModule());
        properties = new ReadPathCacheProperties();
        properties.getContentDetail().setL1MaximumSize(100L);
        properties.getContentDetail().setL1TtlSeconds(30L);
        properties.getContentDetail().setRedisTtlSeconds(300L);
        properties.getContentDetail().setRedisTtlJitterSeconds(60L);
        properties.getContentDetail().setNegativeTtlSeconds(60L);
        properties.getContentDetail().setTombstoneTtlSeconds(360L);
    }

    @AfterEach
    void tearDown() {
        caches.forEach(ContentDetailCacheServiceImpl::stopRefresh);
        if (redisTemplate != null) {
            deleteDetailKeys(redisTemplate);
        }
        if (connectionFactory != null) {
            connectionFactory.destroy();
        }
    }

    @Test
    void twoInstancesRecoverAnExpiredKeyWithOneSourceLoad() throws Exception {
        ContentDetailCacheServiceImpl first = newCache();
        ContentDetailCacheServiceImpl second = newCache();
        redisTemplate.opsForValue().set(key(CONTENT_ID), objectMapper.writeValueAsString(found("old")),
                Duration.ofMillis(25));
        awaitKeyMissing(key(CONTENT_ID));

        CountDownLatch loaderStarted = new CountDownLatch(1);
        CountDownLatch releaseLoader = new CountDownLatch(1);
        AtomicInteger loads = new AtomicInteger();
        var requests = Executors.newFixedThreadPool(2);
        try {
            var leader = requests.submit(() -> timedRead(first, () -> {
                loads.incrementAndGet();
                loaderStarted.countDown();
                await(releaseLoader, "winning loader was not released");
                return found("rebuilt");
            }));
            assertThat(loaderStarted.await(2, TimeUnit.SECONDS)).isTrue();
            CountDownLatch requestStarted = new CountDownLatch(1);
            var follower = requests.submit(() -> {
                requestStarted.countDown();
                return timedRead(second, () -> {
                    loads.incrementAndGet();
                    return found("duplicate");
                });
            });
            assertThat(requestStarted.await(2, TimeUnit.SECONDS)).isTrue();
            TimeUnit.MILLISECONDS.sleep(35);
            releaseLoader.countDown();

            assertRequests("physical-expiry", leader.get(2, TimeUnit.SECONDS), follower.get(2, TimeUnit.SECONDS),
                    "rebuilt", loads);
            assertThat(loads).hasValue(1);
        } finally {
            releaseLoader.countDown();
            requests.shutdownNow();
        }
    }

    @Test
    void twoInstancesServeTheOldSnapshotWhileOneBackgroundLoaderIsBlocked() throws Exception {
        AtomicLong now = new AtomicLong(System.currentTimeMillis());
        Clock clock = mock(Clock.class);
        when(clock.millis()).thenAnswer(invocation -> now.get());
        ContentDetailCacheEntry old = seedSnapshot(now.get() + 1_000);
        var first = newCache(clock);
        var second = newCache(clock);
        Supplier<ContentDetailCacheEntry> unexpectedLoad = () -> {
            throw new AssertionError("fresh Redis entry must warm L1 without loading");
        };
        assertThat(first.getOrLoad(CONTENT_ID, unexpectedLoad)).isEqualTo(old);
        assertThat(second.getOrLoad(CONTENT_ID, unexpectedLoad)).isEqualTo(old);
        now.set(old.refreshAtEpochMillis());

        CountDownLatch loaderStarted = new CountDownLatch(1);
        CountDownLatch releaseLoader = new CountDownLatch(1);
        AtomicInteger loads = new AtomicInteger();
        Supplier<ContentDetailCacheEntry> loader = () -> {
            loads.incrementAndGet();
            loaderStarted.countDown();
            await(releaseLoader, "background rebuild was not released");
            return found("rebuilt");
        };
        var requests = Executors.newFixedThreadPool(2);
        try {
            var leader = requests.submit(() -> timedRead(first, loader));
            assertThat(loaderStarted.await(2, TimeUnit.SECONDS)).isTrue();
            var follower = requests.submit(() -> timedRead(second, loader));
            assertRequests("logical-expiry", leader.get(2, TimeUnit.SECONDS), follower.get(2, TimeUnit.SECONDS),
                    old.snapshot().title(), loads);
            assertThat(redisTemplate.opsForValue().get(key(CONTENT_ID))).isEqualTo(objectMapper.writeValueAsString(old));
        } finally {
            releaseLoader.countDown();
            requests.shutdownNow();
        }
        awaitKeyMissing(leaseKey());
        assertThat(first.getOrLoad(CONTENT_ID, () -> found("unexpected")).snapshot().title()).isEqualTo("rebuilt");
        assertThat(loads).hasValue(1);
    }

    @Test
    void invalidationDuringBackgroundRefreshPreservesTheTombstone() throws Exception {
        ContentDetailCacheEntry old = seedStaleSnapshot();
        var cache = newCache();
        CountDownLatch loaderStarted = new CountDownLatch(1);
        CountDownLatch releaseLoader = new CountDownLatch(1);
        String tombstone;
        try {
            assertThat(cache.getOrLoad(CONTENT_ID, () -> {
                loaderStarted.countDown();
                await(releaseLoader, "background loader was not released");
                return found("late-old-value");
            })).isEqualTo(old);
            assertThat(loaderStarted.await(2, TimeUnit.SECONDS)).isTrue();
            newCache().evict(CONTENT_ID);
            tombstone = redisTemplate.opsForValue().get(key(CONTENT_ID));
        } finally {
            releaseLoader.countDown();
        }
        awaitKeyMissing(leaseKey());
        assertThat(tombstone).startsWith(TOMBSTONE_PREFIX);
        assertThat(redisTemplate.opsForValue().get(key(CONTENT_ID))).isEqualTo(tombstone);
        ContentDetailCacheEntry deleted = new ContentDetailCacheEntry(ContentDetailState.DELETED, null);
        assertThat(cache.getOrLoad(CONTENT_ID, () -> deleted)).isEqualTo(deleted);
    }

    @Test
    void expiredLeaseOwnerCannotCommitOrReleaseTheReplacementLease() throws Exception {
        var oldCache = newCache();
        var newCache = newCache();
        CountDownLatch oldLoaderStarted = new CountDownLatch(1);
        CountDownLatch newLoaderStarted = new CountDownLatch(1);
        CountDownLatch releaseOldLoader = new CountDownLatch(1);
        CountDownLatch releaseNewLoader = new CountDownLatch(1);
        var requests = Executors.newFixedThreadPool(2);
        try {
            var oldOwner = requests.submit(() -> oldCache.getOrLoad(CONTENT_ID, () -> {
                oldLoaderStarted.countDown();
                await(releaseOldLoader, "old lease holder was not released");
                return found("late-old-value");
            }));
            assertThat(oldLoaderStarted.await(2, TimeUnit.SECONDS)).isTrue();
            String oldToken = redisTemplate.opsForValue().get(leaseKey());
            assertThat(redisTemplate.expire(leaseKey(), Duration.ofMillis(1))).isTrue();
            awaitKeyMissing(leaseKey());
            var newOwner = requests.submit(() -> newCache.getOrLoad(CONTENT_ID, () -> {
                newLoaderStarted.countDown();
                await(releaseNewLoader, "new lease holder was not released");
                return found("new-value");
            }));
            assertThat(newLoaderStarted.await(2, TimeUnit.SECONDS)).isTrue();
            String newToken = redisTemplate.opsForValue().get(leaseKey());
            assertThat(newToken).isNotNull().isNotEqualTo(oldToken);

            releaseOldLoader.countDown();
            assertThat(oldOwner.get(2, TimeUnit.SECONDS).snapshot().title()).isEqualTo("late-old-value");
            assertThat(redisTemplate.opsForValue().get(leaseKey())).isEqualTo(newToken);
            assertThat(redisTemplate.hasKey(key(CONTENT_ID))).isFalse();
            releaseNewLoader.countDown();
            assertThat(newOwner.get(2, TimeUnit.SECONDS).snapshot().title()).isEqualTo("new-value");
            assertThat(oldCache.getOrLoad(CONTENT_ID, () -> found("unexpected")).snapshot().title()).isEqualTo("new-value");
        } finally {
            releaseOldLoader.countDown();
            releaseNewLoader.countDown();
            requests.shutdownNow();
        }
    }

    @Test
    void timedOutInstanceKeepsItsOwnResultInL1Only() {
        properties.getContentDetail().setRebuildWaitMillis(35L);
        redisTemplate.opsForValue().set(leaseKey(), "other-holder", Duration.ofSeconds(5));
        var cache = newCache();
        AtomicInteger loads = new AtomicInteger();
        ContentDetailCacheEntry fallback = found("local-only");

        assertThat(cache.getOrLoad(CONTENT_ID, () -> {
            loads.incrementAndGet();
            return fallback;
        })).isEqualTo(fallback);
        assertThat(cache.getOrLoad(CONTENT_ID, () -> found("unexpected"))).isEqualTo(fallback);
        assertThat(loads).hasValue(1);
        assertThat(redisTemplate.hasKey(key(CONTENT_ID))).isFalse();
        assertThat(redisTemplate.opsForValue().get(leaseKey())).isEqualTo("other-holder");
    }

    @Test
    void saturatedRefreshExecutorReleasesRejectedLeaseAndPreservesOriginalTtl() throws Exception {
        ContentDetailCacheEntry old = seedStaleSnapshot();
        long beforeTtl = redisTemplate.getExpire(key(CONTENT_ID), TimeUnit.MILLISECONDS);
        long firstBusyId = CONTENT_ID + 1;
        long secondBusyId = CONTENT_ID + 2;
        long past = System.currentTimeMillis() - 1;
        ContentDetailCacheEntry firstBusy = seedSnapshot(firstBusyId, past);
        ContentDetailCacheEntry secondBusy = seedSnapshot(secondBusyId, past);
        var cache = newCache();
        CountDownLatch bothWorkersStarted = new CountDownLatch(2);
        CountDownLatch releaseWorkers = new CountDownLatch(1);
        try {
            assertThat(cache.getOrLoad(firstBusyId, () -> {
                bothWorkersStarted.countDown();
                await(releaseWorkers, "first worker was not released");
                return found(firstBusyId, "rebuilt");
            })).isEqualTo(firstBusy);
            assertThat(cache.getOrLoad(secondBusyId, () -> {
                bothWorkersStarted.countDown();
                await(releaseWorkers, "second worker was not released");
                return found(secondBusyId, "rebuilt");
            })).isEqualTo(secondBusy);
            assertThat(bothWorkersStarted.await(2, TimeUnit.SECONDS)).isTrue();
            AtomicInteger rejectedLoads = new AtomicInteger();
            assertThat(cache.getOrLoad(CONTENT_ID, () -> {
                rejectedLoads.incrementAndGet();
                return found("unexpected");
            })).isEqualTo(old);
            assertThat(redisTemplate.hasKey(leaseKey())).isFalse();
            assertThat(redisTemplate.opsForValue().get(key(CONTENT_ID))).isEqualTo(objectMapper.writeValueAsString(old));
            assertThat(redisTemplate.getExpire(key(CONTENT_ID), TimeUnit.MILLISECONDS))
                    .isPositive().isLessThanOrEqualTo(beforeTtl);
            assertThat(rejectedLoads).hasValue(0);
        } finally {
            releaseWorkers.countDown();
        }
        awaitKeyMissing(leaseKey(firstBusyId));
        awaitKeyMissing(leaseKey(secondBusyId));
    }

    @Test
    void failedRefreshReleasesLeaseAndPreservesOriginalTtl() throws Exception {
        ContentDetailCacheEntry old = seedStaleSnapshot();
        long beforeTtl = redisTemplate.getExpire(key(CONTENT_ID), TimeUnit.MILLISECONDS);
        CountDownLatch loaderStarted = new CountDownLatch(1);
        assertThat(newCache().getOrLoad(CONTENT_ID, () -> {
            loaderStarted.countDown();
            throw new IllegalStateException("controlled source failure");
        })).isEqualTo(old);
        assertThat(loaderStarted.await(2, TimeUnit.SECONDS)).isTrue();
        awaitKeyMissing(leaseKey());
        assertThat(redisTemplate.opsForValue().get(key(CONTENT_ID))).isEqualTo(objectMapper.writeValueAsString(old));
        assertThat(redisTemplate.getExpire(key(CONTENT_ID), TimeUnit.MILLISECONDS)).isPositive().isLessThanOrEqualTo(beforeTtl);
    }

    @Test
    void foundEntryRoundTripsThroughRedisAndUsesNormalTtl() throws Exception {
        ContentDetailCacheEntry expected = found("redis-roundtrip");

        ContentDetailCacheEntry actual = newCache().getOrLoad(CONTENT_ID, () -> expected);
        String raw = redisTemplate.opsForValue().get(key(CONTENT_ID));

        assertThat(actual.snapshot()).isEqualTo(expected.snapshot());
        assertThat(raw).isNotNull().doesNotStartWith(TOMBSTONE_PREFIX);
        assertThat(objectMapper.readValue(raw, ContentDetailCacheEntry.class))
                .isEqualTo(actual);
        assertThat(redisTemplate.getExpire(key(CONTENT_ID), TimeUnit.MILLISECONDS))
                .as("FOUND entries must use the configured normal TTL plus or minus jitter")
                .isBetween(239_000L, 360_000L);
    }

    @ParameterizedTest(name = "{0} entry round-trips with the negative TTL")
    @MethodSource("negativeEntries")
    void negativeEntriesRoundTripThroughRedisWithShortTtl(
            ContentDetailState state,
            ContentDetailCacheEntry expected
    ) throws Exception {
        ContentDetailCacheEntry actual = newCache().getOrLoad(CONTENT_ID, () -> expected);
        String raw = redisTemplate.opsForValue().get(key(CONTENT_ID));

        assertThat(actual).isEqualTo(expected);
        assertThat(objectMapper.readValue(raw, ContentDetailCacheEntry.class))
                .isEqualTo(expected);
        assertThat(actual.state()).isEqualTo(state);
        assertThat(redisTemplate.getExpire(key(CONTENT_ID), TimeUnit.MILLISECONDS))
                .as("negative entries must not use the long FOUND TTL")
                .isBetween(55_000L, 60_000L);
    }

    @Test
    void newCacheInstanceReadsL2AndThenServesL1() throws Exception {
        ContentDetailCacheEntry expected = found("l2-hit");
        newCache().getOrLoad(CONTENT_ID, () -> expected);

        AtomicInteger sourceLoads = new AtomicInteger();
        ContentDetailCacheServiceImpl secondInstance = newCache();
        ContentDetailCacheEntry actual = secondInstance.getOrLoad(CONTENT_ID, () -> {
            sourceLoads.incrementAndGet();
            return found("source-must-not-run");
        });
        ContentDetailCacheEntry changedL2Value = found("l2-changed-after-first-hit");
        redisTemplate.opsForValue().set(
                key(CONTENT_ID),
                objectMapper.writeValueAsString(changedL2Value),
                300,
                TimeUnit.SECONDS
        );
        ContentDetailCacheEntry l1Hit = secondInstance.getOrLoad(CONTENT_ID, () -> {
            sourceLoads.incrementAndGet();
            return found("second-source-must-not-run");
        });

        assertThat(actual.snapshot()).isEqualTo(expected.snapshot());
        assertThat(l1Hit).isEqualTo(actual);
        assertThat(sourceLoads).hasValue(0);
    }

    @Test
    void evictionWritesTombstoneAndUnchangedTombstoneAcceptsFreshSnapshot() throws Exception {
        ContentDetailCacheServiceImpl cache = newCache();
        cache.getOrLoad(CONTENT_ID, () -> found("old"));

        cache.evict(CONTENT_ID);
        String tombstone = redisTemplate.opsForValue().get(key(CONTENT_ID));

        assertThat(tombstone).startsWith(TOMBSTONE_PREFIX);
        assertThat(redisTemplate.getExpire(key(CONTENT_ID), TimeUnit.MILLISECONDS))
                .as("tombstones must retain the configured invalidation TTL")
                .isBetween(359_000L, 360_000L);

        ContentDetailCacheEntry fresh = found("fresh-after-eviction");
        ContentDetailCacheEntry actual = newCache().getOrLoad(CONTENT_ID, () -> fresh);

        assertThat(actual.snapshot()).isEqualTo(fresh.snapshot());
        assertThat(objectMapper.readValue(
                redisTemplate.opsForValue().get(key(CONTENT_ID)),
                ContentDetailCacheEntry.class
        )).isEqualTo(actual);
    }

    @Test
    void anotherInstanceRetainsItsL1UntilConfiguredExpiryThenReadsFreshL2() throws Exception {
        // 共享墓碑不广播到远端 L1；缩短配置验证接受的陈旧窗口，不等待生产 30 秒。
        properties.getContentDetail().setL1TtlSeconds(1L);
        ContentDetailCacheServiceImpl firstInstance = newCache();
        ContentDetailCacheServiceImpl secondInstance = newCache();
        ContentDetailCacheEntry old = found("old-on-both-instances");
        ContentDetailCacheEntry fresh = found("fresh-after-commit");
        ContentDetailCacheEntry oldCached = firstInstance.getOrLoad(CONTENT_ID, () -> old);
        assertThat(secondInstance.getOrLoad(CONTENT_ID, () -> old)).isEqualTo(oldCached);

        firstInstance.evict(CONTENT_ID);
        ContentDetailCacheEntry freshCached = firstInstance.getOrLoad(CONTENT_ID, () -> fresh);
        assertThat(freshCached.snapshot()).isEqualTo(fresh.snapshot());
        assertThat(secondInstance.getOrLoad(CONTENT_ID, () -> fresh)).isEqualTo(oldCached);

        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(5);
        ContentDetailCacheEntry refreshed;
        do {
            Thread.sleep(20);
            refreshed = secondInstance.getOrLoad(CONTENT_ID, () -> {
                throw new AssertionError("after L1 expiry the fresh real L2 must satisfy the read");
            });
        } while (refreshed.equals(oldCached) && System.nanoTime() < deadline);
        assertThat(refreshed).isEqualTo(freshCached);
    }

    @Test
    void corruptedJsonIsReplacedByLoaderValueForNewCacheInstance() throws Exception {
        redisTemplate.opsForValue().set(
                key(CONTENT_ID),
                "{broken-json",
                360,
                TimeUnit.SECONDS
        );
        ContentDetailCacheEntry expected = found("repaired-json");

        ContentDetailCacheEntry actual = newCache().getOrLoad(CONTENT_ID, () -> expected);
        String repairedRaw = redisTemplate.opsForValue().get(key(CONTENT_ID));

        assertThat(actual.snapshot()).isEqualTo(expected.snapshot());
        assertThat(objectMapper.readValue(repairedRaw, ContentDetailCacheEntry.class))
                .isEqualTo(actual);
    }

    @Test
    void staleLoaderObservedAbsentCannotOverwriteLaterTombstone() throws Exception {
        ContentDetailCacheServiceImpl staleCache = newCache();
        ContentDetailCacheEntry staleSnapshot = found("stale-absent-read");
        CountDownLatch loaderStarted = new CountDownLatch(1);
        CountDownLatch releaseLoader = new CountDownLatch(1);
        AtomicReference<ContentDetailCacheEntry> result = new AtomicReference<>();
        AtomicReference<Throwable> failure = new AtomicReference<>();

        Thread staleLoader = new Thread(() -> {
            try {
                result.set(staleCache.getOrLoad(CONTENT_ID, () -> {
                    loaderStarted.countDown();
                    await(releaseLoader, "stale loader was not released");
                    return staleSnapshot;
                }));
            } catch (Throwable throwable) {
                failure.set(throwable);
            }
        }, "content-detail-stale-absent-loader");
        staleLoader.start();

        String tombstone;
        try {
            assertThat(loaderStarted.await(10, TimeUnit.SECONDS))
                    .as("loader must pause after observing an absent L2 key")
                    .isTrue();
            newCache().evict(CONTENT_ID);
            tombstone = redisTemplate.opsForValue().get(key(CONTENT_ID));
        } finally {
            releaseLoader.countDown();
            staleLoader.join(TimeUnit.SECONDS.toMillis(10));
        }

        assertThat(staleLoader.isAlive()).isFalse();
        assertThat(failure.get()).isNull();
        assertThat(result).hasValue(staleSnapshot);
        assertThat(redisTemplate.opsForValue().get(key(CONTENT_ID)))
                .as("ABSENT compare-and-set must not replace a later tombstone")
                .isEqualTo(tombstone);
    }

    @Test
    void staleLoaderObservedTombstoneCannotOverwriteNewerTombstone() throws Exception {
        newCache().evict(CONTENT_ID);
        String firstTombstone = redisTemplate.opsForValue().get(key(CONTENT_ID));
        ContentDetailCacheServiceImpl staleCache = newCache();
        ContentDetailCacheEntry staleSnapshot = found("stale-tombstone-read");
        CountDownLatch loaderStarted = new CountDownLatch(1);
        CountDownLatch releaseLoader = new CountDownLatch(1);
        AtomicReference<ContentDetailCacheEntry> result = new AtomicReference<>();
        AtomicReference<Throwable> failure = new AtomicReference<>();

        Thread staleLoader = new Thread(() -> {
            try {
                result.set(staleCache.getOrLoad(CONTENT_ID, () -> {
                    loaderStarted.countDown();
                    await(releaseLoader, "stale tombstone loader was not released");
                    return staleSnapshot;
                }));
            } catch (Throwable throwable) {
                failure.set(throwable);
            }
        }, "content-detail-stale-tombstone-loader");
        staleLoader.start();

        String newerTombstone;
        try {
            assertThat(loaderStarted.await(10, TimeUnit.SECONDS))
                    .as("loader must pause after observing the first tombstone")
                    .isTrue();
            newCache().evict(CONTENT_ID);
            newerTombstone = redisTemplate.opsForValue().get(key(CONTENT_ID));
        } finally {
            releaseLoader.countDown();
            staleLoader.join(TimeUnit.SECONDS.toMillis(10));
        }

        assertThat(staleLoader.isAlive()).isFalse();
        assertThat(failure.get()).isNull();
        assertThat(result).hasValue(staleSnapshot);
        assertThat(firstTombstone).startsWith(TOMBSTONE_PREFIX);
        assertThat(newerTombstone).startsWith(TOMBSTONE_PREFIX);
        assertThat(newerTombstone).isNotEqualTo(firstTombstone);
        assertThat(redisTemplate.opsForValue().get(key(CONTENT_ID)))
                .as("MATCH compare-and-set must reject a changed tombstone")
                .isEqualTo(newerTombstone);
    }

    @Test
    void redisPauseFallsBackKeepsL1AndSameInstanceRecoversL2() throws Exception {
        GenericContainer<?> isolatedRedis = newRedisContainer();
        LettuceConnectionFactory unavailableFactory = null;
        boolean paused = false;

        try {
            isolatedRedis.start();
            unavailableFactory = newConnectionFactory(isolatedRedis);
            StringRedisTemplate unavailableTemplate = newTemplate(unavailableFactory);
            ContentDetailCacheServiceImpl cache = new ContentDetailCacheServiceImpl(
                    unavailableTemplate,
                    objectMapper,
                    properties
            );
            DockerClientFactory.instance().client()
                    .pauseContainerCmd(isolatedRedis.getContainerId())
                    .exec();
            paused = true;

            Long outageContentId = CONTENT_ID + 1;
            ContentDetailCacheEntry fallback = found(outageContentId, "redis-down-source");
            AtomicInteger fallbackLoads = new AtomicInteger();
            ContentDetailCacheEntry actual = cache.getOrLoad(outageContentId, () -> {
                fallbackLoads.incrementAndGet();
                return fallback;
            });
            ContentDetailCacheEntry l1HitDuringOutage = cache.getOrLoad(
                    outageContentId,
                    () -> {
                        fallbackLoads.incrementAndGet();
                        return found(outageContentId, "l1-source-must-not-run");
                    }
            );

            assertThat(actual).isEqualTo(fallback);
            assertThat(l1HitDuringOutage).isEqualTo(fallback);
            assertThat(fallbackLoads).hasValue(1);

            cache.evict(outageContentId);
            ContentDetailCacheEntry afterEviction = found(outageContentId, "source-after-outage-eviction");
            ContentDetailCacheEntry refreshed = cache.getOrLoad(outageContentId, () -> {
                fallbackLoads.incrementAndGet();
                return afterEviction;
            });
            assertThat(refreshed).isEqualTo(afterEviction);
            assertThat(fallbackLoads).hasValue(2);

            DockerClientFactory.instance().client()
                    .unpauseContainerCmd(isolatedRedis.getContainerId())
                    .exec();
            paused = false;
            awaitRedis(unavailableTemplate);
            Long recoveredContentId = CONTENT_ID + 2;
            ContentDetailCacheEntry recovered = found(recoveredContentId, "redis-recovered");
            ContentDetailCacheEntry recoveredResult = cache.getOrLoad(recoveredContentId, () -> recovered);

            assertThat(recoveredResult.snapshot()).isEqualTo(recovered.snapshot());
            assertThat(objectMapper.readValue(
                    unavailableTemplate.opsForValue().get(key(recoveredContentId)),
                    ContentDetailCacheEntry.class
            )).isEqualTo(recoveredResult);
        } finally {
            if (paused && isolatedRedis.getContainerId() != null) {
                DockerClientFactory.instance().client()
                        .unpauseContainerCmd(isolatedRedis.getContainerId())
                        .exec();
            }
            if (unavailableFactory != null) {
                unavailableFactory.destroy();
            }
            stopIfRunning(isolatedRedis);
        }
    }

    private static Stream<Arguments> negativeEntries() {
        return Stream.of(
                Arguments.of(ContentDetailState.NOT_FOUND,
                        new ContentDetailCacheEntry(ContentDetailState.NOT_FOUND, null)),
                Arguments.of(ContentDetailState.DELETED,
                        new ContentDetailCacheEntry(ContentDetailState.DELETED, null)),
                Arguments.of(ContentDetailState.NOT_APPROVED,
                        new ContentDetailCacheEntry(ContentDetailState.NOT_APPROVED, null)),
                Arguments.of(ContentDetailState.INVALID_AUTHOR,
                        new ContentDetailCacheEntry(ContentDetailState.INVALID_AUTHOR, null))
        );
    }

    private ContentDetailCacheServiceImpl newCache() {
        return newCache(Clock.systemUTC());
    }

    private ContentDetailCacheServiceImpl newCache(Clock clock) {
        var cache = new ContentDetailCacheServiceImpl(redisTemplate, objectMapper, properties, clock);
        caches.add(cache);
        return cache;
    }

    private ContentDetailCacheEntry seedStaleSnapshot() throws Exception {
        return seedSnapshot(System.currentTimeMillis() - 1);
    }

    private ContentDetailCacheEntry seedSnapshot(long refreshAt) throws Exception {
        return seedSnapshot(CONTENT_ID, refreshAt);
    }

    private ContentDetailCacheEntry seedSnapshot(long contentId, long refreshAt) throws Exception {
        ContentDetailCacheEntry old = found(contentId, "old");
        long expiresAt = System.currentTimeMillis() + 30_000;
        ContentDetailCacheEntry timed = new ContentDetailCacheEntry(old.state(), old.snapshot(), refreshAt, expiresAt);
        redisTemplate.opsForValue().set(key(contentId), objectMapper.writeValueAsString(timed), Duration.ofSeconds(30));
        return timed;
    }

    private TimedRead timedRead(ContentDetailCacheServiceImpl cache, Supplier<ContentDetailCacheEntry> loader) {
        long start = System.nanoTime();
        ContentDetailCacheEntry entry = cache.getOrLoad(CONTENT_ID, loader);
        return new TimedRead(entry, TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start));
    }

    private void assertRequests(String phase, TimedRead leader, TimedRead follower, String title, AtomicInteger loads) {
        assertThat(leader.entry().snapshot().title()).isEqualTo(title);
        assertThat(follower.entry().snapshot().title()).isEqualTo(title);
        assertThat(loads).hasValue(1);
        System.out.printf("detail-cache phase=%s sourceLoads=%d firstMs=%d secondMs=%d errors=0%n",
                phase, loads.get(), leader.millis(), follower.millis());
    }

    private record TimedRead(ContentDetailCacheEntry entry, long millis) {
    }

    private ContentDetailCacheEntry found(String title) {
        return found(CONTENT_ID, title);
    }

    private ContentDetailCacheEntry found(Long contentId, String title) {
        return new ContentDetailCacheEntry(
                ContentDetailState.FOUND,
                new ContentDetailSnapshot(
                        contentId,
                        2,
                        title,
                        "body",
                        7L,
                        1,
                        LocalDateTime.of(2026, 9, 20, 10, 15),
                        3,
                        4,
                        5,
                        List.of("https://cdn/1.png")
                )
        );
    }

    private static GenericContainer<?> newRedisContainer() {
        return new GenericContainer<>(REDIS_IMAGE).withExposedPorts(6379);
    }

    private static LettuceConnectionFactory newConnectionFactory(GenericContainer<?> redis) {
        LettuceClientConfiguration clientConfiguration = LettuceClientConfiguration.builder()
                .commandTimeout(Duration.ofSeconds(2))
                .build();
        LettuceConnectionFactory factory = new LettuceConnectionFactory(
                new RedisStandaloneConfiguration(redis.getHost(), redis.getMappedPort(6379)),
                clientConfiguration
        );
        factory.afterPropertiesSet();
        return factory;
    }

    private static StringRedisTemplate newTemplate(LettuceConnectionFactory factory) {
        StringRedisTemplate template = new StringRedisTemplate(factory);
        template.afterPropertiesSet();
        return template;
    }

    private static void deleteDetailKeys(StringRedisTemplate template) {
        Set<String> keys = template.keys(RedisConstants.CONTENT_DETAIL_KEY + "*");
        if (keys != null && !keys.isEmpty()) {
            template.delete(keys);
        }
    }

    private static void stopIfRunning(GenericContainer<?> container) {
        if (container != null && container.isRunning()) {
            container.stop();
        }
    }

    private static void awaitRedis(StringRedisTemplate template) throws InterruptedException {
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(10);
        while (System.nanoTime() < deadline) {
            try {
                template.execute((RedisCallback<String>) connection -> connection.ping());
                return;
            } catch (Exception exception) {
                TimeUnit.MILLISECONDS.sleep(100);
            }
        }
        throw new AssertionError("Redis did not recover after unpause");
    }

    private static String key(Long contentId) {
        return RedisConstants.CONTENT_DETAIL_KEY + contentId;
    }

    private static String leaseKey() {
        return leaseKey(CONTENT_ID);
    }

    private static String leaseKey(long contentId) {
        return RedisConstants.CONTENT_DETAIL_LEASE_KEY + "{" + key(contentId) + "}";
    }

    private static void await(CountDownLatch latch, String failureMessage) {
        try {
            if (!latch.await(10, TimeUnit.SECONDS)) {
                throw new AssertionError(failureMessage);
            }
        } catch (InterruptedException exception) {
            Thread.currentThread().interrupt();
            throw new AssertionError(failureMessage, exception);
        }
    }

    private void awaitKeyMissing(String redisKey) throws InterruptedException {
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(2);
        while (Boolean.TRUE.equals(redisTemplate.hasKey(redisKey)) && System.nanoTime() < deadline) {
            TimeUnit.MILLISECONDS.sleep(10);
        }
        assertThat(redisTemplate.hasKey(redisKey)).isFalse();
    }
}
