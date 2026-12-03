package com.quanta.demo0.content.service.impl;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import com.github.benmanes.caffeine.cache.Expiry;
import com.quanta.demo0.content.enums.ContentDetailState;
import com.quanta.demo0.content.service.ContentDetailCacheService;
import com.quanta.demo0.content.vo.ContentDetailCacheEntry;
import com.quanta.demo0.platform.redis.constant.RedisConstants;
import com.quanta.demo0.platform.redis.properties.ReadPathCacheProperties;
import jakarta.annotation.PreDestroy;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.ClassPathResource;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.scheduling.concurrent.CustomizableThreadFactory;
import org.springframework.stereotype.Service;

import java.time.Clock;
import java.time.Duration;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.SynchronousQueue;
import java.util.concurrent.ThreadLocalRandom;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;

/**
 * 帖子详情两级缓存。公共快照在 Redis 自然过期前可异步刷新，回源由同键租约协调。
 * 主动失效写入随机墓碑，旧任务的回填必须同时通过租约和 Redis 原值校验。
 * 其他实例的 Caffeine 沿用本地 TTL 可见性边界，逻辑过期的本地快照须重新确认 Redis。
 */
@Service
@Slf4j
public class ContentDetailCacheServiceImpl implements ContentDetailCacheService {

    private static final String TOMBSTONE_PREFIX = "__INVALIDATED__:";
    private static final Duration LEASE_TTL = Duration.ofSeconds(5);
    private static final long RETRY_INTERVAL_NANOS = TimeUnit.MILLISECONDS.toNanos(15);
    private static final int REFRESH_THREADS = 2;
    private static final RedisScript<Long> COMMIT_SCRIPT = RedisScript.of(
            new ClassPathResource("lua/content-detail-cache-commit.lua"), Long.class);

    private final StringRedisTemplate stringRedisTemplate;
    private final ObjectMapper objectMapper;
    private final ReadPathCacheProperties.ContentDetailCache settings;
    private final Clock clock;
    private final Cache<Long, LocalRead> localCache;
    private final ExecutorService refreshExecutor;
    private final Set<String> pendingRefreshes = ConcurrentHashMap.newKeySet();

    @Autowired
    public ContentDetailCacheServiceImpl(
            StringRedisTemplate stringRedisTemplate,
            ObjectMapper objectMapper,
            ReadPathCacheProperties properties
    ) {
        this(stringRedisTemplate, objectMapper, properties, Clock.systemUTC());
    }

    // 构造时绑定 L1 上限及有效期策略。时钟可替换以验证逻辑和物理过期边界。
    ContentDetailCacheServiceImpl(
            StringRedisTemplate stringRedisTemplate,
            ObjectMapper objectMapper,
            ReadPathCacheProperties properties,
            Clock clock
    ) {
        this.stringRedisTemplate = stringRedisTemplate;
        this.objectMapper = objectMapper;
        this.settings = properties.getContentDetail();
        this.clock = clock;
        this.localCache = Caffeine.newBuilder()
                .maximumSize(settings.getL1MaximumSize())
                .expireAfter(Expiry.writing((Long ignored, LocalRead read) -> localTtl(read)))
                .build();

        CustomizableThreadFactory threadFactory = new CustomizableThreadFactory("content-detail-refresh-");
        threadFactory.setDaemon(true);
        // 越过刷新并发上限时立即放弃本轮，避免排队耗尽已取得的租约。
        this.refreshExecutor = new ThreadPoolExecutor(REFRESH_THREADS, REFRESH_THREADS, 0,
                TimeUnit.MILLISECONDS, new SynchronousQueue<>(), threadFactory);
    }

    /**
     * 未到逻辑过期的 L1 命中直接返回。其余读操作通过 Caffeine 按键合并，
     * 包括 Redis 故障或跨实例等待耗尽时的本地回源。
     */
    @Override
    public ContentDetailCacheEntry getOrLoad(Long contentId, Supplier<ContentDetailCacheEntry> loader) {
        LocalRead cached = localCache.getIfPresent(contentId);
        if (isFresh(cached)) {
            return cached.entry();
        }
        return localCache.asMap().compute(contentId, (id, current) ->
                isFresh(current) ? current : loadFromL2OrSource(key(id), loader)).entry();
    }

    /** 事务提交后的失效入口。墓碑冲突会阻止正在执行的旧任务回填。 */
    @Override
    public void evict(Long contentId) {
        String key = key(contentId);
        try {
            stringRedisTemplate.opsForValue().set(key, TOMBSTONE_PREFIX + UUID.randomUUID(),
                    settings.getTombstoneTtlSeconds(), TimeUnit.SECONDS);
            log.info("详情缓存已失效，key={}", key);
        } catch (RuntimeException exception) {
            log.warn("详情 L2 失效失败，等待 TTL 自愈，key={}, stage=tombstone-write", key, exception);
        } finally {
            localCache.invalidate(contentId);
        }
    }

    @PreDestroy
    void stopRefresh() {
        refreshExecutor.shutdown();
    }

    private boolean isFresh(LocalRead read) {
        return read != null && read.cacheable() && read.entry() != null
                && !isPhysicallyExpired(read.entry()) && !shouldRefresh(read.entry());
    }

    private boolean isPhysicallyExpired(ContentDetailCacheEntry entry) {
        return entry.state() == ContentDetailState.FOUND && entry.expiresAtEpochMillis() != null
                && clock.millis() >= entry.expiresAtEpochMillis();
    }

    private boolean shouldRefresh(ContentDetailCacheEntry entry) {
        return settings.getRefreshAheadSeconds() > 0
                && entry.state() == ContentDetailState.FOUND && entry.refreshAtEpochMillis() != null
                && clock.millis() >= entry.refreshAtEpochMillis();
    }

    private Duration localTtl(LocalRead read) {
        if (read.entry() == null || !read.cacheable()) {
            return Duration.ZERO;
        }
        long ttlMillis = TimeUnit.SECONDS.toMillis(settings.getL1TtlSeconds());
        Long expiresAt = read.entry().expiresAtEpochMillis();
        if (read.entry().state() == ContentDetailState.FOUND && expiresAt != null) {
            ttlMillis = Math.min(ttlMillis, Math.max(0, expiresAt - clock.millis()));
        } else if (read.entry().state() != ContentDetailState.FOUND) {
            ttlMillis = Math.min(ttlMillis, TimeUnit.SECONDS.toMillis(settings.getNegativeTtlSeconds()));
        }
        return Duration.ofMillis(ttlMillis);
    }

    /**
     * 租约竞争失败时短等后重读。若持有者失败并提前释放，等待方可再次尝试回源。
     * 等待预算用单调时钟，Redis 命令超时仍由 Redis 客户端配置。
     */
    private LocalRead loadFromL2OrSource(String key, Supplier<ContentDetailCacheEntry> loader) {
        long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(settings.getRebuildWaitMillis());
        boolean waited = false;
        while (true) {
            RedisRead observed = readRedis(key);
            if (!observed.available()) {
                return localFallback(key, loader, "redis-read");
            }
            if (observed.entry() != null) {
                if (shouldRefresh(observed.entry())) {
                    scheduleRefresh(key, loader);
                }
                return new LocalRead(observed.entry(), true);
            }
            if (waited && System.nanoTime() >= deadline) {
                return localFallback(key, loader, "lease-wait-timeout");
            }
            String token = UUID.randomUUID().toString();
            Lease lease = acquireLease(key, token);
            if (lease == Lease.ACQUIRED) {
                return loadWithLease(key, token, loader);
            }
            if (lease == Lease.UNAVAILABLE) {
                return localFallback(key, loader, "redis-lease");
            }
            long remaining = deadline - System.nanoTime();
            try {
                if (remaining > 0) {
                    TimeUnit.NANOSECONDS.sleep(Math.min(RETRY_INTERVAL_NANOS, remaining));
                }
            } catch (InterruptedException exception) {
                Thread.currentThread().interrupt();
                return localFallback(key, loader, "lease-wait-interrupted");
            }
            waited = true;
        }
    }

    /** 获租约后重读 L2，防止上一持有者刚完成回填就再次查库。 */
    private LocalRead loadWithLease(String key, String token, Supplier<ContentDetailCacheEntry> loader) {
        try {
            RedisRead current = readRedis(key);
            if (!current.available()) {
                return localFallback(key, loader, "redis-read-under-lease");
            }
            if (current.entry() != null) {
                // 竞争期间可能有其他请求已回填。命中逻辑过期值时可交给下一次访问刷新。
                return new LocalRead(current.entry(), true);
            }
            return commit(key, token, current.raw(), loader.get());
        } finally {
            releaseLease(key, token);
        }
    }

    /** 当前请求立即用 Redis 中的旧快照，后台只重新构造与访问者无关的详情。 */
    private void scheduleRefresh(String key, Supplier<ContentDetailCacheEntry> loader) {
        if (!pendingRefreshes.add(key)) {
            return;
        }
        String token = UUID.randomUUID().toString();
        if (acquireLease(key, token) != Lease.ACQUIRED) {
            pendingRefreshes.remove(key);
            return;
        }
        try {
            refreshExecutor.execute(() -> {
                try {
                    RedisRead current = readRedis(key);
                    if (current.entry() != null && shouldRefresh(current.entry())) {
                        commit(key, token, current.raw(), loader.get());
                    }
                } catch (RuntimeException exception) {
                    log.warn("详情缓存后台刷新失败，key={}", key, exception);
                } finally {
                    finishRefresh(key, token);
                }
            });
        } catch (RejectedExecutionException exception) {
            finishRefresh(key, token);
            log.debug("详情后台刷新任务被拒绝，key={}", key);
        }
    }

    private void finishRefresh(String key, String token) {
        releaseLease(key, token);
        pendingRefreshes.remove(key);
    }

    private RedisRead readRedis(String key) {
        String raw;
        try {
            raw = stringRedisTemplate.opsForValue().get(key);
        } catch (RuntimeException exception) {
            log.warn("详情 L2 读取失败，key={}", key, exception);
            return new RedisRead(null, null, false);
        }
        if (raw == null || raw.startsWith(TOMBSTONE_PREFIX)) {
            return new RedisRead(raw, null, true);
        }
        try {
            ContentDetailCacheEntry entry = objectMapper.readValue(raw, ContentDetailCacheEntry.class);
            if (entry != null && entry.state() != null) {
                return new RedisRead(raw, isPhysicallyExpired(entry) ? null : entry, true);
            }
            log.warn("详情 L2 JSON 为空，key={}", key);
        } catch (Exception exception) {
            log.warn("详情 L2 JSON 损坏，key={}", key, exception);
        }
        return new RedisRead(raw, null, true);
    }

    private Lease acquireLease(String key, String token) {
        try {
            boolean acquired = Boolean.TRUE.equals(
                    stringRedisTemplate.opsForValue().setIfAbsent(leaseKey(key), token, LEASE_TTL));
            return acquired ? Lease.ACQUIRED : Lease.HELD;
        } catch (RuntimeException exception) {
            log.warn("详情缓存获取租约失败，key={}", key, exception);
            return Lease.UNAVAILABLE;
        }
    }

    private void releaseLease(String key, String token) {
        try {
            stringRedisTemplate.execute(COMMIT_SCRIPT, List.of(key, leaseKey(key)), token, "RELEASE");
        } catch (RuntimeException exception) {
            log.warn("详情缓存释放租约失败，等待租约到期，key={}", key, exception);
        }
    }

    /**
     * 用同一份带抖动的 TTL 生成 Redis 有效期和快照的时间字段。
     * 发现租约丢失或 Redis 值变化时，拒绝把这次查询结果留在 L1/L2。
     */
    private LocalRead commit(String key, String token, String observedRaw, ContentDetailCacheEntry loaded) {
        if (loaded == null) {
            return new LocalRead(null, false);
        }
        long ttlSeconds = ttlSeconds(loaded);
        ContentDetailCacheEntry stored = loaded;
        if (loaded.state() == ContentDetailState.FOUND) {
            long expiresAt = clock.millis() + TimeUnit.SECONDS.toMillis(ttlSeconds);
            long refreshAt = expiresAt - TimeUnit.SECONDS.toMillis(settings.getRefreshAheadSeconds());
            stored = new ContentDetailCacheEntry(loaded.state(), loaded.snapshot(), refreshAt, expiresAt);
        }
        try {
            Long written = stringRedisTemplate.execute(COMMIT_SCRIPT, List.of(key, leaseKey(key)), token,
                    observedRaw == null ? "ABSENT" : "MATCH", observedRaw == null ? "" : observedRaw,
                    objectMapper.writeValueAsString(stored), Long.toString(ttlSeconds));
            if (!Long.valueOf(1L).equals(written)) {
                log.debug("详情缓存回填被拒绝，租约或缓存状态已变化，key={}", key);
                return new LocalRead(loaded, false);
            }
            return new LocalRead(stored, true);
        } catch (Exception exception) {
            log.warn("详情缓存回填失败，key={}", key, exception);
            // 失败时无法确认 Redis 是否已写入墓碑，后续请求需重读 L2。
            return new LocalRead(loaded, false);
        }
    }

    private LocalRead localFallback(String key, Supplier<ContentDetailCacheEntry> loader, String reason) {
        log.info("详情缓存降级为本地合并回源，跳过 L2 回填，key={}, reason={}", key, reason);
        return new LocalRead(loader.get(), true);
    }

    private long ttlSeconds(ContentDetailCacheEntry value) {
        if (value.state() != ContentDetailState.FOUND) {
            return settings.getNegativeTtlSeconds();
        }
        long jitter = settings.getRedisTtlJitterSeconds();
        return settings.getRedisTtlSeconds() + ThreadLocalRandom.current().nextLong(-jitter, jitter + 1);
    }

    private String key(Long contentId) {
        return RedisConstants.CONTENT_DETAIL_KEY + contentId;
    }

    private String leaseKey(String key) {
        // 数据 key 按完整字符串算槽，租约按花括号内的同一字符串算槽。
        return RedisConstants.CONTENT_DETAIL_LEASE_KEY + "{" + key + "}";
    }

    private record LocalRead(ContentDetailCacheEntry entry, boolean cacheable) {
    }

    private record RedisRead(String raw, ContentDetailCacheEntry entry, boolean available) {
    }

    private enum Lease {
        ACQUIRED, HELD, UNAVAILABLE
    }
}
