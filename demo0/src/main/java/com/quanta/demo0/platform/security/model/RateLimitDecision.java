package com.quanta.demo0.platform.security.model;

import com.quanta.demo0.platform.security.enums.RateLimitDimension;
import lombok.Data;

/**
 * 一次限流判断结果。
 */
@Data
public class RateLimitDecision {

    private boolean allowed;
    private long remaining;
    private long retryAfterSeconds;

    /** 首个拒绝维度；允许时为 NONE，基础设施故障时为 INFRASTRUCTURE。 */
    private RateLimitDimension rejectedDimension;

    /**
     * 保留旧调用方使用的三参数构造，默认没有具体拒绝维度。
     */
    public RateLimitDecision(
            boolean allowed,
            long remaining,
            long retryAfterSeconds
    ) {
        this(allowed, remaining, retryAfterSeconds, RateLimitDimension.NONE);
    }

    /**
     * 构造带首个拒绝维度的限流决策。
     */
    public RateLimitDecision(
            boolean allowed,
            long remaining,
            long retryAfterSeconds,
            RateLimitDimension rejectedDimension
    ) {
        this.allowed = allowed;
        this.remaining = remaining;
        this.retryAfterSeconds = retryAfterSeconds;
        this.rejectedDimension = rejectedDimension == null
                ? RateLimitDimension.NONE
                : rejectedDimension;
    }
}
