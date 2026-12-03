package com.quanta.demo0.platform.security.aop;

import com.quanta.demo0.platform.security.annotation.RateLimit;
import com.quanta.demo0.platform.security.constant.RoleConstants;
import com.quanta.demo0.platform.security.enums.RateLimitDimension;
import com.quanta.demo0.platform.security.exception.RateLimitExceededException;
import com.quanta.demo0.platform.security.model.AuthenticatedUser;
import com.quanta.demo0.platform.security.model.RateLimitDecision;
import com.quanta.demo0.platform.security.service.RateLimitService;
import com.quanta.demo0.platform.security.properties.RateLimitProperties;
import com.quanta.demo0.platform.security.utils.ClientIpResolver;
import lombok.extern.slf4j.Slf4j;
import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.context.request.RequestContextHolder;
import org.springframework.web.context.request.ServletRequestAttributes;
import org.springframework.security.authentication.AuthenticationCredentialsNotFoundException;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;

/**
 * 注解式接口限流切面。
 * 只用于HTTP用户入口，禁止加到MQ、定时任务和内部Service上。
 */
@Aspect
@Component
@Slf4j
public class RateLimitAspect {

    @Autowired
    private RateLimitService rateLimitService;// 限流服务。

    @Autowired
    // 新维度默认关闭，旧入口继续使用用户额度。
    private RateLimitProperties rateLimitProperties;

    @Autowired
    // 只接受连接来源或明确可信代理覆盖的地址。
    private ClientIpResolver clientIpResolver;

    /** HTTP 认证后检查额度；拒绝发生在 Controller 业务执行之前。 */
    @Around("@annotation(rateLimit)")// 环绕通知，用于检查限流。
    public Object checkRateLimit(
            ProceedingJoinPoint joinPoint,
            RateLimit rateLimit
    ) throws Throwable {
        // ① 从SecurityContext取当前登录用户
        Authentication authentication =
                SecurityContextHolder
                        .getContext()
                        .getAuthentication();

        if (authentication == null
                || !(authentication.getPrincipal()
                instanceof AuthenticatedUser authenticatedUser)) {
            throw new AuthenticationCredentialsNotFoundException(
                    "当前用户未登录"
            );
        }

        // ② BOT 角色且配置独立配额时切换到独立限流场景
        String scene = rateLimit.scene();
        int limit = rateLimit.limit();
        boolean bot = authenticatedUser.getRoles() != null
                && authenticatedUser.getRoles().contains(RoleConstants.BOT);
        if (rateLimit.botLimit() >= 0 && bot) {
            scene = scene + "-bot";
            limit = rateLimit.botLimit();
        }

        // ③ 用户额度始终保留，只有指定普通用户入口加入共享维度。
        String subject = String.valueOf(authenticatedUser.getUserId());
        RateLimitDecision decision = checkQuota(rateLimit, scene, subject, limit, bot);

        // ④ 被限流就抛429异常，否则继续执行业务
        if (!decision.isAllowed()) {
            log.warn("接口限流拒绝，scene={}, dimension={}, retryAfterSeconds={}",
                    scene, decision.getRejectedDimension(), decision.getRetryAfterSeconds());
            throw new RateLimitExceededException(
                    "操作过于频繁，请稍后再试",
                    decision.getRetryAfterSeconds()
            );
        }

        return joinPoint.proceed();
    }

    /**
     * 选择原单用户路径或一次 Lua 多维度判定；BOT 不占普通用户共享池。
     * IP/配置获取失败沿用 failClosed，禁止静默退回只有用户额度的放行路径。
     */
    private RateLimitDecision checkQuota(
            RateLimit annotation, String scene, String subject, int limit, boolean bot
    ) {
        if (bot || !annotation.multiDimension() || !rateLimitProperties.isEnabled()) {
            return checkUserQuota(annotation, scene, subject, limit);
        }

        try {
            RateLimitProperties.SceneLimits quotas = rateLimitProperties.requireScene(scene);
            if (quotas.getIpLimit() == -1 && quotas.getSceneLimit() == -1) {
                return checkUserQuota(annotation, scene, subject, limit);
            }
            String clientIp = null;
            if (quotas.getIpLimit() > 0) {
                if (!(RequestContextHolder.getRequestAttributes()
                        instanceof ServletRequestAttributes requestAttributes)) {
                    throw new IllegalStateException("限流入口缺少 HTTP 请求上下文");
                }
                clientIp = clientIpResolver.resolve(requestAttributes.getRequest());
            }
            return rateLimitService.checkMultiDimension(
                    scene, subject, clientIp, limit, quotas.getIpLimit(), quotas.getSceneLimit(),
                    annotation.windowSeconds(), annotation.failClosed());
        } catch (RuntimeException exception) {
            log.error("限流共享额度检查失败，scene={}", scene, exception);
            return new RateLimitDecision(!annotation.failClosed(), 0, 1,
                    RateLimitDimension.INFRASTRUCTURE);
        }
    }

    /** 保持旧注解与直接调用的用户计数和故障策略。 */
    private RateLimitDecision checkUserQuota(
            RateLimit annotation, String scene, String subject, int limit
    ) {
        return rateLimitService.check(scene, subject, limit,
                annotation.windowSeconds(), annotation.failClosed());
    }
}
