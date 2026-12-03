package com.quanta.demo0.platform.security.service;

import com.quanta.demo0.platform.security.model.RateLimitDecision;

/**
 * Redis原子限流服务。
 */
public interface RateLimitService {

    RateLimitDecision check(
            String scene,//限流场景：评论、点赞、收藏、关注、取消关注、发送消息、接收消息
            String subject,//限流主体：用户ID
            int limit,//最大请求数：次/窗口时间
            int windowSeconds,//窗口时间（秒），指的是每个窗口的时间间隔
            boolean failClosed//是否拒绝失败请求
    );

    /**
     * 以用户、可选 IP 和可选场景共享额度执行一次原子限流判断。
     *
     * @param scene 场景名
     * @param subject 用户主体
     * @param clientIp 客户端 IP；IP 额度关闭时允许为空
     * @param userLimit 用户额度
     * @param ipLimit IP 共享额度，-1 表示关闭
     * @param sceneLimit 场景共享额度，-1 表示关闭
     * @param windowSeconds 固定窗口秒数
     * @param failClosed Redis 故障时是否拒绝
     * @return 多维度限流决策
     */
    RateLimitDecision checkMultiDimension(
            String scene,
            String subject,
            String clientIp,
            int userLimit,
            int ipLimit,
            int sceneLimit,
            int windowSeconds,
            boolean failClosed
    );
}
