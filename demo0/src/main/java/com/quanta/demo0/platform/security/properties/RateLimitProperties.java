package com.quanta.demo0.platform.security.properties;

import lombok.Data;
import jakarta.annotation.PostConstruct;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

import com.quanta.demo0.platform.security.utils.ClientIpResolver;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 安全限流配置属性。
 * 职责：绑定多维度限流开关、可信代理和场景额度；边界：不执行 Redis 限流或请求处理。
 */
@Data
@Component
@ConfigurationProperties(prefix = "quanta.security.rate-limit")
public class RateLimitProperties {

    // 默认关闭；切换需随应用配置重新加载，不是运行时热更新。
    private boolean enabled = false;

    // 仅精确匹配数字地址，不支持 CIDR 或代理链。
    private List<String> trustedProxies = new ArrayList<>();

    private Map<String, SceneLimits> scenes = new LinkedHashMap<>();

    /**
     * 启动时校验限流配置。
     */
    @PostConstruct
    public void validate() {
        if (trustedProxies == null) {
            throw new IllegalStateException("quanta.security.rate-limit.trusted-proxies 不能为 null");
        }
        for (String trustedProxy : trustedProxies) {
            try {
                ClientIpResolver.normalizeIpLiteral(trustedProxy);
            } catch (IllegalArgumentException exception) {
                throw new IllegalStateException(
                        "quanta.security.rate-limit.trusted-proxies 必须是数字 IP 地址: "
                                + trustedProxy,
                        exception
                );
            }
        }

        if (scenes == null) {
            scenes = new LinkedHashMap<>();
        }
        for (Map.Entry<String, SceneLimits> entry : scenes.entrySet()) {
            String scene = entry.getKey();
            SceneLimits limits = entry.getValue();
            if (scene == null || scene.isBlank() || limits == null) {
                throw new IllegalStateException(
                        "quanta.security.rate-limit.scenes 必须包含有效场景配置"
                );
            }
            validateQuota(scene, "ip-limit", limits.getIpLimit());
            validateQuota(scene, "scene-limit", limits.getSceneLimit());
        }

        if (enabled) {
            for (String requiredScene : REQUIRED_SCENES) {
                requireScene(requiredScene);
            }
        }
    }

    /**
     * 读取指定写入口的显式共享额度配置。
     *
     * @param scene 注解声明的限流场景
     * @return 对应场景配置
     * @throws IllegalArgumentException 场景名称为空时抛出
     * @throws IllegalStateException 场景没有显式配置时抛出
     */
    public SceneLimits requireScene(String scene) {
        if (scene == null || scene.isBlank()) {
            throw new IllegalArgumentException("限流场景不能为空");
        }
        SceneLimits limits = scenes == null ? null : scenes.get(scene);
        if (limits == null) {
            throw new IllegalStateException(
                    "缺少限流场景配置: quanta.security.rate-limit.scenes." + scene
            );
        }
        return limits;
    }

    private static final List<String> REQUIRED_SCENES = List.of(
            "content-publish",
            "answer-publish",
            "comment-send",
            "file-upload"
    );

    private static void validateQuota(String scene, String property, int quota) {
        if (quota == -1 || quota > 0) {
            return;
        }
        throw new IllegalStateException(
                "quanta.security.rate-limit.scenes." + scene + "." + property
                        + " 必须为 -1 或正数"
        );
    }

    /**
     * 单个限流场景的共享额度配置。
     */
    @Data
    public static class SceneLimits {

        // -1 关闭该维度；0 非法，正数为注解窗口内的共享额度。
        private int ipLimit = -1;

        // 场景额度只统计放行请求，不随用户数量增长。
        private int sceneLimit = -1;
    }
}
