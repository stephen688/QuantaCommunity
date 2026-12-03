package com.quanta.demo0.content.service.impl;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import com.quanta.demo0.platform.redis.constant.RedisConstants;
import com.quanta.demo0.content.enums.ContentDetailState;
import com.quanta.demo0.platform.redis.properties.ReadPathCacheProperties;
import com.quanta.demo0.content.vo.ContentDetailCacheEntry;
import com.quanta.demo0.content.vo.ContentDetailSnapshot;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.data.redis.RedisConnectionFailureException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import org.springframework.data.redis.core.script.RedisScript;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class ContentDetailCacheServiceImplTest {

    private static final Long CONTENT_ID = 42L;
    private static final String KEY = RedisConstants.CONTENT_DETAIL_KEY + CONTENT_ID;

    private static final String LEASE_KEY = RedisConstants.CONTENT_DETAIL_LEASE_KEY + "{" + KEY + "}";

    private StringRedisTemplate redisTemplate;
    private ValueOperations<String, String> valueOperations;
    private ObjectMapper objectMapper;
    private ReadPathCacheProperties properties;

    @BeforeEach
    @SuppressWarnings("unchecked")
    void setUp() {
        redisTemplate = mock(StringRedisTemplate.class);
        valueOperations = mock(ValueOperations.class);
        when(redisTemplate.opsForValue()).thenReturn(valueOperations);
        when(valueOperations.setIfAbsent(eq(LEASE_KEY), anyString(), any(Duration.class))).thenReturn(true);

        objectMapper = new ObjectMapper().registerModule(new JavaTimeModule());
        properties = new ReadPathCacheProperties();
        properties.getContentDetail().setL1MaximumSize(100L);
        properties.getContentDetail().setL1TtlSeconds(30L);
        properties.getContentDetail().setRedisTtlSeconds(300L);
        properties.getContentDetail().setRedisTtlJitterSeconds(60L);
        properties.getContentDetail().setNegativeTtlSeconds(60L);
        properties.getContentDetail().setTombstoneTtlSeconds(360L);
    }

    @Test
    void usesL1AfterFirstLoad() {
        when(valueOperations.get(KEY)).thenReturn(null);
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any()))
                .thenReturn(1L);
        ContentDetailCacheServiceImpl cache = newCache();
        AtomicInteger loads = new AtomicInteger();
        ContentDetailCacheEntry expected = found("first");

        ContentDetailCacheEntry first = cache.getOrLoad(CONTENT_ID, () -> {
            loads.incrementAndGet();
            return expected;
        });
        ContentDetailCacheEntry second = cache.getOrLoad(CONTENT_ID, () -> {
            loads.incrementAndGet();
            return found("wrong");
        });

        assertThat(first.snapshot()).isEqualTo(expected.snapshot());
        assertThat(second).isSameAs(first);
        assertThat(loads).hasValue(1);
        verify(valueOperations, times(2)).get(KEY);
    }

    @Test
    void readsLegacyL2JsonAndBackfillsL1() throws Exception {
        ContentDetailCacheEntry expected = found("from-redis");
        when(valueOperations.get(KEY)).thenReturn(json(expected));
        ContentDetailCacheServiceImpl cache = newCache();

        ContentDetailCacheEntry first = cache.getOrLoad(CONTENT_ID,
                () -> found("database"));
        ContentDetailCacheEntry second = cache.getOrLoad(CONTENT_ID,
                () -> found("wrong"));

        assertThat(first).isEqualTo(expected);
        assertThat(second).isEqualTo(expected);
        verify(valueOperations).get(KEY);
        verify(redisTemplate, never()).execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any());
    }

    @Test
    void persistedFoundEntryCarriesBothExpirationTimestamps() throws Exception {
        when(valueOperations.get(KEY)).thenReturn(null);
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any()))
                .thenReturn(1L);
        TestClock clock = new TestClock();
        ArgumentCaptor<String> raw = ArgumentCaptor.forClass(String.class);
        ArgumentCaptor<String> ttl = ArgumentCaptor.forClass(String.class);

        ContentDetailCacheEntry expected = found("database");
        newCache(clock).getOrLoad(CONTENT_ID, () -> expected);

        verify(redisTemplate).execute(
                any(RedisScript.class), eq(List.of(KEY, LEASE_KEY)), anyString(), eq("ABSENT"), eq(""),
                raw.capture(), ttl.capture()
        );
        long expiresAt = clock.millis() + TimeUnit.SECONDS.toMillis(Long.parseLong(ttl.getValue()));
        assertThat(objectMapper.readValue(raw.getValue(), ContentDetailCacheEntry.class))
                .isEqualTo(new ContentDetailCacheEntry(expected.state(), expected.snapshot(),
                        expiresAt - 30_000L, expiresAt));
    }

    @Test
    void logicalExpiryChecksRedisAgainWhileL1RemainsWarm() throws Exception {
        TestClock clock = new TestClock();
        ContentDetailCacheEntry old = found("old");
        ContentDetailCacheEntry timed = new ContentDetailCacheEntry(old.state(), old.snapshot(),
                clock.millis() + 1_000, clock.millis() + 5_000);
        when(valueOperations.get(KEY)).thenReturn(json(timed));
        ContentDetailCacheServiceImpl cache = newCache(clock);
        ContentDetailCacheEntry deleted = new ContentDetailCacheEntry(ContentDetailState.DELETED, null);

        assertThat(cache.getOrLoad(CONTENT_ID, () -> deleted)).isEqualTo(timed);
        when(valueOperations.get(KEY)).thenReturn("__INVALIDATED__:deleted");
        assertThat(cache.getOrLoad(CONTENT_ID, () -> deleted)).isEqualTo(timed);
        verify(valueOperations).get(KEY);

        clock.advance(Duration.ofSeconds(1));
        assertThat(cache.getOrLoad(CONTENT_ID, () -> deleted)).isEqualTo(deleted);
        verify(valueOperations, times(3)).get(KEY);
    }

    @Test
    void disabledLogicalRefreshStillHonorsPhysicalExpiry() throws Exception {
        properties.getContentDetail().setRefreshAheadSeconds(0L);
        TestClock clock = new TestClock();
        ContentDetailCacheEntry old = found("old");
        ContentDetailCacheEntry timed = new ContentDetailCacheEntry(old.state(), old.snapshot(),
                clock.millis(), clock.millis() + 1_000);
        when(valueOperations.get(KEY)).thenReturn(json(timed));
        ContentDetailCacheServiceImpl cache = newCache(clock);
        ContentDetailCacheEntry latest = found("latest");
        assertThat(cache.getOrLoad(CONTENT_ID, () -> latest)).isEqualTo(timed);
        assertThat(cache.getOrLoad(CONTENT_ID, () -> latest)).isEqualTo(timed);
        verify(valueOperations).get(KEY);
        verify(valueOperations, never()).setIfAbsent(eq(LEASE_KEY), anyString(), any(Duration.class));

        clock.advance(Duration.ofSeconds(1));
        when(valueOperations.get(KEY)).thenReturn(null);
        assertThat(cache.getOrLoad(CONTENT_ID, () -> latest)).isSameAs(latest);
    }

    @Test
    void loadsFromSourceOnDoubleMissAndWritesJitteredNormalTtl() {
        when(valueOperations.get(KEY)).thenReturn(null);
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any()))
                .thenReturn(1L);
        ContentDetailCacheServiceImpl cache = newCache();
        ContentDetailCacheEntry expected = found("database");

        ContentDetailCacheEntry actual = cache.getOrLoad(CONTENT_ID, () -> expected);

        assertThat(actual.snapshot()).isEqualTo(expected.snapshot());
        verify(redisTemplate).execute(
                any(RedisScript.class),
                eq(List.of(KEY, LEASE_KEY)), anyString(),
                eq("ABSENT"),
                eq(""),
                any(String.class),
                org.mockito.ArgumentMatchers.<String>argThat(ttl -> {
                    long value = Long.parseLong(ttl);
                    return value >= 240 && value <= 360;
                })
        );
    }

    @Test
    void writesNegativeEntryWithShortNegativeTtl() {
        when(valueOperations.get(KEY)).thenReturn(null);
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any()))
                .thenReturn(1L);
        ContentDetailCacheServiceImpl cache = newCache();
        ContentDetailCacheEntry expected = new ContentDetailCacheEntry(ContentDetailState.NOT_FOUND, null);

        ContentDetailCacheEntry actual = cache.getOrLoad(CONTENT_ID, () -> expected);

        assertThat(actual).isSameAs(expected);
        verify(redisTemplate).execute(
                any(RedisScript.class),
                eq(List.of(KEY, LEASE_KEY)), anyString(),
                eq("ABSENT"),
                eq(""),
                eq(jsonUnchecked(expected)),
                eq("60")
        );
    }

    @Test
    void replacesMalformedJsonUsingObservedValueAndConditionalWrite() {
        when(valueOperations.get(KEY)).thenReturn("{bad-json");
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any()))
                .thenReturn(1L);
        ContentDetailCacheServiceImpl cache = newCache();
        ContentDetailCacheEntry expected = found("database");

        ContentDetailCacheEntry actual = cache.getOrLoad(CONTENT_ID, () -> expected);

        assertThat(actual.snapshot()).isEqualTo(expected.snapshot());
        verify(redisTemplate).execute(
                any(RedisScript.class),
                eq(List.of(KEY, LEASE_KEY)), anyString(),
                eq("MATCH"),
                eq("{bad-json"),
                any(String.class),
                any(String.class)
        );
    }

    @Test
    void fallsBackToSourceAndOnlyPopulatesL1WhenRedisReadFails() {
        when(valueOperations.get(KEY))
                .thenThrow(new RedisConnectionFailureException("redis unavailable"));
        ContentDetailCacheServiceImpl cache = newCache();
        AtomicInteger loads = new AtomicInteger();
        ContentDetailCacheEntry expected = found("database");

        ContentDetailCacheEntry actual = cache.getOrLoad(CONTENT_ID, () -> {
            loads.incrementAndGet();
            return expected;
        });
        ContentDetailCacheEntry second = cache.getOrLoad(CONTENT_ID, () -> {
            loads.incrementAndGet();
            return found("wrong");
        });

        assertThat(actual).isSameAs(expected);
        assertThat(second).isSameAs(expected);
        assertThat(loads).hasValue(1);
        verify(redisTemplate, never()).execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any());
    }

    @Test
    void keepsLoadedValueWhenRedisConditionalWriteFails() {
        when(valueOperations.get(KEY)).thenReturn(null);
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any()))
                .thenThrow(new RedisConnectionFailureException("redis unavailable"));
        ContentDetailCacheServiceImpl cache = newCache();
        ContentDetailCacheEntry expected = found("database");

        ContentDetailCacheEntry actual = cache.getOrLoad(CONTENT_ID, () -> expected);

        assertThat(actual).isSameAs(expected);
    }

    @Test
    void failedCommitAfterRemoteInvalidationDoesNotCacheTheOldLoadLocally() {
        AtomicReference<String> redisValue = new AtomicReference<>();
        when(valueOperations.get(KEY)).thenAnswer(invocation -> redisValue.get());
        doAnswer(invocation -> {
            redisValue.set(invocation.getArgument(1));
            return null;
        }).when(valueOperations).set(eq(KEY), anyString(), anyLong(), eq(TimeUnit.SECONDS));
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any()))
                .thenThrow(new RedisConnectionFailureException("commit reply unavailable"))
                .thenReturn(1L);
        ContentDetailCacheServiceImpl cache = newCache();
        ContentDetailCacheEntry old = found("old");
        ContentDetailCacheEntry deleted = new ContentDetailCacheEntry(ContentDetailState.NOT_FOUND, null);
        assertThat(cache.getOrLoad(CONTENT_ID, () -> {
            newCache().evict(CONTENT_ID);
            return old;
        })).isSameAs(old);
        assertThat(redisValue.get()).startsWith("__INVALIDATED__:");

        assertThat(cache.getOrLoad(CONTENT_ID, () -> deleted)).isEqualTo(deleted);
    }

    @Test
    void evictClearsL1AndWritesExpiringTombstone() {
        when(valueOperations.get(KEY)).thenReturn(jsonUnchecked(found("old")));
        ContentDetailCacheServiceImpl cache = newCache();
        cache.getOrLoad(CONTENT_ID, () -> found("unused"));

        cache.evict(CONTENT_ID);

        verify(valueOperations).set(
                eq(KEY),
                org.mockito.ArgumentMatchers.startsWith("__INVALIDATED__:"),
                eq(360L),
                eq(TimeUnit.SECONDS)
        );
        when(valueOperations.get(KEY)).thenReturn(null);
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any()))
                .thenReturn(1L);
        ContentDetailCacheEntry fresh = found("new");
        assertThat(cache.getOrLoad(CONTENT_ID, () -> fresh).snapshot()).isEqualTo(fresh.snapshot());
        verify(valueOperations, times(3)).get(KEY);
    }

    @Test
    void recognizesTombstoneAndUsesCompareAndSetInsteadOfBlindSet() {
        String tombstone = "__INVALIDATED__:before-load";
        when(valueOperations.get(KEY)).thenReturn(tombstone);
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any()))
                .thenReturn(0L);
        ContentDetailCacheServiceImpl cache = newCache();
        ContentDetailCacheEntry expected = found("fresh");

        ContentDetailCacheEntry actual = cache.getOrLoad(CONTENT_ID, () -> expected);

        assertThat(actual).isSameAs(expected);
        verify(redisTemplate).execute(
                any(RedisScript.class),
                eq(List.of(KEY, LEASE_KEY)), anyString(),
                eq("MATCH"),
                eq(tombstone),
                any(String.class),
                any(String.class)
        );
        verify(valueOperations, never()).set(eq(KEY), any(String.class), any(Long.class), eq(TimeUnit.SECONDS));
    }

    @Test
    void allowsFreshValueToReplaceUnchangedTombstone() throws Exception {
        String tombstone = "__INVALIDATED__:same";
        ContentDetailCacheEntry expected = found("fresh");
        when(valueOperations.get(KEY)).thenReturn(tombstone);
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any()))
                .thenReturn(1L);
        ContentDetailCacheServiceImpl cache = newCache();

        ContentDetailCacheEntry actual = cache.getOrLoad(CONTENT_ID, () -> expected);
        ArgumentCaptor<String> raw = ArgumentCaptor.forClass(String.class);

        verify(redisTemplate).execute(
                any(RedisScript.class),
                eq(List.of(KEY, LEASE_KEY)), anyString(),
                eq("MATCH"),
                eq(tombstone),
                raw.capture(),
                any(String.class)
        );
        assertThat(actual.snapshot()).isEqualTo(expected.snapshot());
        assertThat(objectMapper.readValue(raw.getValue(), ContentDetailCacheEntry.class)).isEqualTo(actual);
    }

    @Test
    void refusesFreshValueWhenTombstoneChangesDuringLoad() throws Exception {
        AtomicReference<String> redisValue = new AtomicReference<>();
        CountDownLatch loaderStarted = new CountDownLatch(1);
        CountDownLatch releaseLoader = new CountDownLatch(1);
        when(valueOperations.get(KEY)).thenAnswer(invocation -> redisValue.get());
        doAnswer(invocation -> {
            redisValue.set((String) invocation.getArgument(1));
            return null;
        }).when(valueOperations).set(eq(KEY), anyString(), anyLong(), eq(TimeUnit.SECONDS));
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any()))
                .thenAnswer(invocation -> 0L);
        ContentDetailCacheServiceImpl cache = newCache();
        AtomicReference<ContentDetailCacheEntry> result = new AtomicReference<>();
        Thread loaderThread = new Thread(() -> result.set(cache.getOrLoad(CONTENT_ID, () -> {
            loaderStarted.countDown();
            await(releaseLoader);
            return found("stale");
        })));

        loaderThread.start();
        assertThat(loaderStarted.await(2, TimeUnit.SECONDS)).isTrue();
        newCache().evict(CONTENT_ID);
        String newerTombstone = "__INVALIDATED__:newer";
        redisValue.set(newerTombstone);
        releaseLoader.countDown();
        loaderThread.join(2_000);

        assertThat(result.get().snapshot().title()).isEqualTo("stale");
        assertThat(redisValue.get()).isEqualTo(newerTombstone);
        assertThat(redisValue.get()).doesNotContain("stale");
    }

    @Test
    void oldLoaderCannotOverwriteTombstoneWrittenBeforeItCompletes() throws Exception {
        AtomicReference<String> redisValue = new AtomicReference<>();
        CountDownLatch loaderStarted = new CountDownLatch(1);
        CountDownLatch releaseLoader = new CountDownLatch(1);
        when(valueOperations.get(KEY)).thenAnswer(invocation -> redisValue.get());
        doAnswer(invocation -> {
            redisValue.set((String) invocation.getArgument(1));
            return null;
        }).when(valueOperations).set(eq(KEY), anyString(), anyLong(), eq(TimeUnit.SECONDS));
        when(redisTemplate.execute(any(RedisScript.class), anyList(), any(), any(), any(), any(), any()))
                .thenAnswer(invocation -> 0L);
        ContentDetailCacheServiceImpl cache = newCache();
        Thread loaderThread = new Thread(() -> cache.getOrLoad(CONTENT_ID, () -> {
            loaderStarted.countDown();
            await(releaseLoader);
            return found("old");
        }));

        loaderThread.start();
        assertThat(loaderStarted.await(2, TimeUnit.SECONDS)).isTrue();
        newCache().evict(CONTENT_ID);
        releaseLoader.countDown();
        loaderThread.join(2_000);

        assertThat(redisValue.get()).startsWith("__INVALIDATED__:");
        assertThat(redisValue.get()).doesNotContain("old");
    }

    private ContentDetailCacheServiceImpl newCache() {
        return new ContentDetailCacheServiceImpl(redisTemplate, objectMapper, properties);
    }

    private ContentDetailCacheServiceImpl newCache(Clock clock) {
        return new ContentDetailCacheServiceImpl(redisTemplate, objectMapper, properties, clock);
    }

    private ContentDetailCacheEntry found(String title) {
        return new ContentDetailCacheEntry(
                ContentDetailState.FOUND,
                new ContentDetailSnapshot(
                        CONTENT_ID,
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

    private String json(ContentDetailCacheEntry entry) throws Exception {
        return objectMapper.writeValueAsString(entry);
    }

    private String jsonUnchecked(ContentDetailCacheEntry entry) {
        try {
            return json(entry);
        } catch (Exception exception) {
            throw new AssertionError(exception);
        }
    }

    private static void await(CountDownLatch latch) {
        try {
            if (!latch.await(2, TimeUnit.SECONDS)) {
                throw new AssertionError("loader release timed out");
            }
        } catch (InterruptedException exception) {
            Thread.currentThread().interrupt();
            throw new AssertionError(exception);
        }
    }

    private static final class TestClock extends Clock {
        private Instant instant = Instant.parse("2026-11-15T00:00:00Z");

        void advance(Duration elapsed) {
            instant = instant.plus(elapsed);
        }

        @Override
        public ZoneId getZone() {
            return ZoneOffset.UTC;
        }

        @Override
        public Clock withZone(ZoneId zone) {
            return Clock.fixed(instant, zone);
        }

        @Override
        public Instant instant() {
            return instant;
        }
    }
}
