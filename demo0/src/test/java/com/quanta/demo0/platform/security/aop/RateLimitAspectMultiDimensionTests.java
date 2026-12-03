package com.quanta.demo0.platform.security.aop;

import com.quanta.demo0.platform.security.annotation.RateLimit;
import com.quanta.demo0.platform.security.enums.RateLimitDimension;
import com.quanta.demo0.platform.security.exception.RateLimitExceededException;
import com.quanta.demo0.platform.security.model.AuthenticatedUser;
import com.quanta.demo0.platform.security.model.RateLimitDecision;
import com.quanta.demo0.platform.security.properties.RateLimitProperties;
import com.quanta.demo0.platform.security.service.RateLimitService;
import com.quanta.demo0.platform.security.utils.ClientIpResolver;
import org.aspectj.lang.ProceedingJoinPoint;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.web.context.request.RequestContextHolder;
import org.springframework.web.context.request.ServletRequestAttributes;

import java.util.List;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

/**
 * 安全限流入口测试：验证新维度拒绝不会进入业务，以及旧入口与 Bot 分档兼容。
 * Redis 在独立真栈测试验证；这里仅替换外部限流服务响应。
 */
class RateLimitAspectMultiDimensionTests {
    private final RateLimitService service = mock(RateLimitService.class);
    private final ProceedingJoinPoint business = mock(ProceedingJoinPoint.class);
    private final RateLimitProperties properties = new RateLimitProperties();
    private final RateLimitAspect aspect = new RateLimitAspect();

    @BeforeEach
    void setUp() throws Throwable {
        properties.setEnabled(true);
        RateLimitProperties.SceneLimits limits = new RateLimitProperties.SceneLimits();
        limits.setIpLimit(100);
        limits.setSceneLimit(300);
        properties.getScenes().put("comment-send", limits);
        ReflectionTestUtils.setField(aspect, "rateLimitService", service);
        ReflectionTestUtils.setField(aspect, "rateLimitProperties", properties);
        ReflectionTestUtils.setField(aspect, "clientIpResolver", new ClientIpResolver(properties));
        when(business.proceed()).thenReturn("entered-business");
        when(service.check(anyString(), anyString(), anyInt(), anyInt(), anyBoolean()))
                .thenReturn(new RateLimitDecision(true, 9, 0));
        authenticate("VERIFIED_USER");
        MockHttpServletRequest request = new MockHttpServletRequest();
        request.setRemoteAddr("192.0.2.10");
        request.addHeader("X-Real-IP", "198.51.100.99");
        RequestContextHolder.setRequestAttributes(new ServletRequestAttributes(request));
    }

    @AfterEach
    void cleanContext() {
        SecurityContextHolder.clearContext();
        RequestContextHolder.resetRequestAttributes();
    }

    @Test
    void enabledIpRejectionStopsBusinessAndUsesConnectionPeer() throws Throwable {
        when(service.check(anyString(), anyString(), anyInt(), anyInt(), anyBoolean()))
                .thenReturn(new RateLimitDecision(true, 9, 0));
        when(service.checkMultiDimension("comment-send", "7", "192.0.2.10",
                10, 100, 300, 60, true))
                .thenReturn(new RateLimitDecision(false, 0, 23, RateLimitDimension.IP));

        assertThatThrownBy(() -> aspect.checkRateLimit(business, annotation("enabled")))
                .isInstanceOfSatisfying(RateLimitExceededException.class,
                        rejected -> assertThat(rejected.getRetryAfterSeconds()).isEqualTo(23));
        verify(business, never()).proceed();
        verify(service, never()).check(anyString(), anyString(), anyInt(), anyInt(), anyBoolean());
    }

    @ParameterizedTest
    @ValueSource(strings = {"disabled", "unmarked", "no-shared-quota", "bot"})
    void legacyBranchesUseExistingQuota(String branch) throws Throwable {
        if (branch.equals("disabled")) properties.setEnabled(false);
        if (branch.equals("no-shared-quota")) {
            properties.getScenes().get("comment-send").setIpLimit(-1);
            properties.getScenes().get("comment-send").setSceneLimit(-1);
        }
        if (branch.equals("bot")) authenticate("BOT");
        String scene = branch.equals("bot") ? "comment-send-bot" : "comment-send";
        int limit = branch.equals("bot") ? 6 : 10;
        when(service.check(scene, "7", limit, 60, true)).thenReturn(new RateLimitDecision(true, 1, 0));

        assertThat(aspect.checkRateLimit(business, annotation(branch.equals("unmarked") ? "unmarked" : "enabled")))
                .isEqualTo("entered-business");
        verify(service).check(scene, "7", limit, 60, true);
        verify(service, never()).checkMultiDimension(anyString(), anyString(), any(), anyInt(), anyInt(), anyInt(), anyInt(), anyBoolean());
    }

    @Test
    void sceneOnlyQuotaDoesNotRequireHttpContext() throws Throwable {
        properties.getScenes().get("comment-send").setIpLimit(-1);
        RequestContextHolder.resetRequestAttributes();
        when(service.checkMultiDimension("comment-send", "7", null, 10, -1, 300, 60, true))
                .thenReturn(new RateLimitDecision(true, 5, 0));

        assertThat(aspect.checkRateLimit(business, annotation("enabled"))).isEqualTo("entered-business");
        verify(service).checkMultiDimension("comment-send", "7", null, 10, -1, 300, 60, true);
    }

    @Test
    void missingIpContextFailsClosedBeforeBusiness() throws Throwable {
        RequestContextHolder.resetRequestAttributes();
        assertThatThrownBy(() -> aspect.checkRateLimit(business, annotation("enabled")))
                .isInstanceOf(RateLimitExceededException.class);
        verify(business, never()).proceed();
        verifyNoInteractions(service);
    }

    private void authenticate(String role) {
        AuthenticatedUser user = AuthenticatedUser.builder().userId(7L).roles(Set.of(role)).build();
        SecurityContextHolder.getContext().setAuthentication(
                new UsernamePasswordAuthenticationToken(user, null, List.of()));
    }

    private RateLimit annotation(String name) throws NoSuchMethodException {
        return Entries.class.getDeclaredMethod(name).getAnnotation(RateLimit.class);
    }

    private static class Entries {
        @RateLimit(scene = "comment-send", limit = 10, windowSeconds = 60, botLimit = 6, multiDimension = true)
        void enabled() { }
        @RateLimit(scene = "comment-send", limit = 10, windowSeconds = 60, botLimit = 6)
        void unmarked() { }
    }
}
