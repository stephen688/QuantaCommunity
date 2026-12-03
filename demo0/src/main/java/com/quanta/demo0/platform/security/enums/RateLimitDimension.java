package com.quanta.demo0.platform.security.enums;

/**
 * 模块：安全限流 —— 多维度限流结果。
 * 职责：标识一次限流决策的首个拒绝维度；不参与 Redis Key 构建。
 */
public enum RateLimitDimension {
    NONE,
    USER,
    IP,
    SCENE,
    INFRASTRUCTURE
}
