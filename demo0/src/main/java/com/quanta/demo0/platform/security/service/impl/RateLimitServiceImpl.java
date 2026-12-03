package com.quanta.demo0.platform.security.service.impl;

import com.quanta.demo0.platform.security.enums.RateLimitDimension;
import com.quanta.demo0.platform.security.model.RateLimitDecision;
import com.quanta.demo0.platform.security.service.RateLimitService;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.ClassPathResource;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.List;

/**
 * Redis Lua限流服务实现类。
 */
@Service
@Slf4j
public class RateLimitServiceImpl
        implements RateLimitService {

    private static final DefaultRedisScript<List>
            RATE_LIMIT_SCRIPT;

    static {
        RATE_LIMIT_SCRIPT = new DefaultRedisScript<>();
        // 静态脚本跨应用上下文复用，资源由应用类加载器读取。
        RATE_LIMIT_SCRIPT.setLocation(
                new ClassPathResource("lua/rate_limit.lua", RateLimitServiceImpl.class.getClassLoader())
        );
        RATE_LIMIT_SCRIPT.setResultType(List.class);
    }

    private static final DefaultRedisScript<List>
            RATE_LIMIT_MULTI_SCRIPT;

    static {
        RATE_LIMIT_MULTI_SCRIPT = new DefaultRedisScript<>();
        RATE_LIMIT_MULTI_SCRIPT.setLocation(
                new ClassPathResource("lua/rate_limit_multi.lua", RateLimitServiceImpl.class.getClassLoader())
        );
        RATE_LIMIT_MULTI_SCRIPT.setResultType(List.class);
    }

    @Autowired
    private StringRedisTemplate stringRedisTemplate;


    /**
     * 检查限流。
     *
     */
    @Override
    public RateLimitDecision check(
            String scene,
            String subject,
            int limit,
            int windowSeconds,
            boolean failClosed
    ) {
        // ① 构建Redis键名
        String key = "security:rate-limit:"
                + scene + ":" + subject;

        try {
            // ② 执行Lua限流脚本
            // 限流结果：[是否允许，剩余请求数，重试时间（秒）]
            List<Long> result = stringRedisTemplate.execute(
                    RATE_LIMIT_SCRIPT,
                    List.of(key),
                    String.valueOf(windowSeconds),
                    String.valueOf(limit)
            );

            // ③ 解析限流结果
            if (result == null || result.size() < 3) {
                throw new IllegalStateException("Redis限流结果格式错误");
            }

            // ④ 返回限流决策
            return new RateLimitDecision(
                    result.get(0) == 1L,
                    result.get(1),
                    Math.max(result.get(2), 1L)
            );
        } catch (Exception exception) {
            log.error("Redis限流检查失败，scene={}", scene, exception);

            if (failClosed) {
                return new RateLimitDecision(false, 0, 1);
            }

            return new RateLimitDecision(true, limit, 0);
        }
    }

    /**
     * 在一个 Lua 脚本中检查用户、IP 和场景共享额度。
     * 用户 key 沿用旧格式并统计所有尝试；共享 key 只在所有维度通过时递增。
     * Redis 故障遵循 failClosed，故障拒绝会标记为基础设施原因。
     */
    @Override
    public RateLimitDecision checkMultiDimension(
            String scene,
            String subject,
            String clientIp,
            int userLimit,
            int ipLimit,
            int sceneLimit,
            int windowSeconds,
            boolean failClosed
    ) {
        // 两个新增维度均关闭时必须沿用旧脚本和旧 key，保证存量调用行为不漂移。
        if (ipLimit == -1 && sceneLimit == -1) {
            return check(scene, subject, userLimit, windowSeconds, failClosed);
        }

        validateMultiDimensionArguments(
                userLimit,
                ipLimit,
                sceneLimit,
                windowSeconds
        );

        boolean ipEnabled = ipLimit >= 0;
        boolean sceneEnabled = sceneLimit >= 0;
        if (ipEnabled && isBlank(clientIp)) {
            return infrastructureDecision(
                    userLimit,
                    ipLimit,
                    sceneLimit,
                    failClosed
            );
        }

        String userKey = "security:rate-limit:"
                + scene + ":" + subject;
        List<String> keys = new ArrayList<>(3);
        keys.add(userKey);
        if (ipEnabled) {
            keys.add("security:rate-limit:v1:"
                    + scene + ":ip:" + clientIp);
        }
        if (sceneEnabled) {
            keys.add("security:rate-limit:v1:"
                    + scene + ":total");
        }

        try {
            List<?> result = stringRedisTemplate.execute(
                    RATE_LIMIT_MULTI_SCRIPT,
                    keys,
                    String.valueOf(windowSeconds),
                    String.valueOf(userLimit),
                    String.valueOf(ipLimit),
                    String.valueOf(sceneLimit),
                    ipEnabled ? "1" : "0",
                    sceneEnabled ? "1" : "0"
            );

            if (result == null || result.size() < 4) {
                throw new IllegalStateException("Redis多维度限流结果格式错误");
            }

            boolean allowed = longValue(result.get(0)) == 1L;
            long remaining = Math.max(longValue(result.get(1)), 0L);
            long retryAfter = longValue(result.get(2));
            RateLimitDimension rejectedDimension =
                    dimensionFromCode(longValue(result.get(3)));

            if (!allowed) {
                retryAfter = Math.max(retryAfter, 1L);
            } else {
                retryAfter = 0L;
                rejectedDimension = RateLimitDimension.NONE;
            }

            return new RateLimitDecision(
                    allowed,
                    remaining,
                    retryAfter,
                    rejectedDimension
            );
        } catch (Exception exception) {
            log.error("Redis多维度限流检查失败，scene={}", scene, exception);
            return infrastructureDecision(
                    userLimit,
                    ipLimit,
                    sceneLimit,
                    failClosed
            );
        }
    }

    /**
     * 校验多维度脚本参数；-1 是关闭标记，0 或更小的正向额度均属于配置错误。
     */
    private void validateMultiDimensionArguments(
            int userLimit,
            int ipLimit,
            int sceneLimit,
            int windowSeconds
    ) {
        if (userLimit <= 0 || windowSeconds <= 0
                || ipLimit < -1 || sceneLimit < -1
                || (ipLimit == 0) || (sceneLimit == 0)) {
            throw new IllegalArgumentException("非法多维度限流参数");
        }
    }

    /**
     * Redis 故障或缺少可信 IP 时生成统一决策。
     */
    private RateLimitDecision infrastructureDecision(
            int userLimit,
            int ipLimit,
            int sceneLimit,
            boolean failClosed
    ) {
        if (failClosed) {
            return new RateLimitDecision(
                    false,
                    0,
                    1,
                    RateLimitDimension.INFRASTRUCTURE
            );
        }

        long remaining = userLimit;
        if (ipLimit >= 0) {
            remaining = Math.min(remaining, ipLimit);
        }
        if (sceneLimit >= 0) {
            remaining = Math.min(remaining, sceneLimit);
        }
        return new RateLimitDecision(
                true,
                remaining,
                0,
                RateLimitDimension.NONE
        );
    }

    private static boolean isBlank(String value) {
        return value == null || value.isBlank();
    }

    private static long longValue(Object value) {
        if (!(value instanceof Number number)) {
            throw new IllegalStateException("Redis多维度限流结果不是数字");
        }
        return number.longValue();
    }

    private static RateLimitDimension dimensionFromCode(long code) {
        return switch ((int) code) {
            case 0 -> RateLimitDimension.NONE;
            case 1 -> RateLimitDimension.USER;
            case 2 -> RateLimitDimension.IP;
            case 3 -> RateLimitDimension.SCENE;
            case 4 -> RateLimitDimension.INFRASTRUCTURE;
            default -> throw new IllegalStateException("未知限流拒绝维度");
        };
    }
}
