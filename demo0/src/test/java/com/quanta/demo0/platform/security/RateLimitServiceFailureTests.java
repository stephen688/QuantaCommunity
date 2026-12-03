package com.quanta.demo0.platform.security;

import com.quanta.demo0.platform.security.enums.RateLimitDimension;
import com.quanta.demo0.platform.security.model.RateLimitDecision;
import com.quanta.demo0.platform.security.service.impl.RateLimitServiceImpl;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.RedisConnectionFailureException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * 模块：安全限流 —— Redis 故障与输入边界。
 * 职责：验证多维度限流的 fail-closed/fail-open 策略；不启动真实 Redis。
 */
class RateLimitServiceFailureTests {

    private StringRedisTemplate redisTemplate;
    private RateLimitServiceImpl service;

    @BeforeEach
    void setUp() {
        redisTemplate = mock(StringRedisTemplate.class);
        service = new RateLimitServiceImpl();
        ReflectionTestUtils.setField(service, "stringRedisTemplate", redisTemplate);
    }

    @Test
    void redisFailureFailClosedRejectsAsInfrastructure() {
        stubRedisFailure();

        RateLimitDecision decision = service.checkMultiDimension(
                "failure", "1", "192.0.2.1", 5, 10, 20, 60, true
        );

        assertThat(decision.isAllowed()).isFalse();
        assertThat(decision.getRejectedDimension())
                .isEqualTo(RateLimitDimension.INFRASTRUCTURE);
        assertThat(decision.getRetryAfterSeconds()).isEqualTo(1L);
    }

    @Test
    void redisFailureFailOpenAllowsWithConfiguredMinimumRemaining() {
        stubRedisFailure();

        RateLimitDecision decision = service.checkMultiDimension(
                "failure", "1", "192.0.2.1", 5, 10, 20, 60, false
        );

        assertThat(decision.isAllowed()).isTrue();
        assertThat(decision.getRemaining()).isEqualTo(5L);
        assertThat(decision.getRetryAfterSeconds()).isZero();
        assertThat(decision.getRejectedDimension()).isEqualTo(RateLimitDimension.NONE);
    }

    @Test
    void malformedRedisResultUsesSameFailurePolicy() {
        when(redisTemplate.execute(
                any(DefaultRedisScript.class),
                anyList(),
                anyString(), anyString(), anyString(), anyString(), anyString(), anyString()
        )).thenReturn(List.of(1L, 0L));

        RateLimitDecision decision = service.checkMultiDimension(
                "malformed", "1", "192.0.2.1", 5, 10, 20, 60, true
        );

        assertThat(decision.isAllowed()).isFalse();
        assertThat(decision.getRejectedDimension())
                .isEqualTo(RateLimitDimension.INFRASTRUCTURE);
        assertThat(decision.getRetryAfterSeconds()).isEqualTo(1L);
    }

    @Test
    void enabledIpWithoutResolvedAddressFailsClosedBeforeRedisCall() {
        RateLimitDecision decision = service.checkMultiDimension(
                "missing-ip", "1", null, 5, 10, -1, 60, true
        );

        assertThat(decision.isAllowed()).isFalse();
        assertThat(decision.getRejectedDimension())
                .isEqualTo(RateLimitDimension.INFRASTRUCTURE);
        verify(redisTemplate, never()).execute(
                any(DefaultRedisScript.class), anyList(),
                anyString(), anyString(), anyString(), anyString(), anyString(), anyString()
        );
    }

    private void stubRedisFailure() {
        when(redisTemplate.execute(
                any(DefaultRedisScript.class),
                anyList(),
                anyString(), anyString(), anyString(), anyString(), anyString(), anyString()
        )).thenThrow(new RedisConnectionFailureException("redis unavailable"));
    }
}
