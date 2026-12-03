package com.quanta.demo0.user.controller.user;

import com.quanta.demo0.platform.common.result.Result;
import com.quanta.demo0.platform.security.annotation.RateLimit;
import com.quanta.demo0.platform.security.context.BaseContext;
import com.quanta.demo0.platform.security.exception.RateLimitExceededException;
import com.quanta.demo0.platform.security.service.RateLimitService;
import com.quanta.demo0.platform.security.utils.ClientIpResolver;
import com.quanta.demo0.user.properties.WeChatProperties;
import com.quanta.demo0.user.service.WebLoginService;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

/** Web 微信扫码登录门面。确认走已认证手机会话，创建和领取走短时挑战。 */
@RestController
@RequestMapping("/user/web-login/challenges")
@RequiredArgsConstructor
public class WebLoginController {
    private final WebLoginService service;
    private final RateLimitService rateLimits;
    private final ClientIpResolver clientIpResolver;
    private final WeChatProperties weChat;

    public record Proof(String browserProof) {}

    @PostMapping
    public ResponseEntity<Result<WebLoginService.Challenge>> create(HttpServletRequest request) {
        if (!weChat.isWebLoginEnabled()) return unavailable();
        checkBrowserQuota(request, "web-login-create", 10);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(Result.success(service.create()));
    }

    @PostMapping("/{id}/confirm")
    @PreAuthorize("hasRole('USER')")
    @RateLimit(scene = "web-login-confirm", limit = 10, windowSeconds = 60)
    public ResponseEntity<Result<String>> confirm(@PathVariable String id) {
        if (!weChat.isWebLoginEnabled()) return unavailable();
        service.confirm(id, BaseContext.getCurrentId());
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(Result.success("CONFIRMED"));
    }

    @PostMapping("/{id}/exchange")
    public ResponseEntity<Result<WebLoginService.Exchange>> exchange(@PathVariable String id,
                                                                      @RequestBody Proof proof,
                                                                      HttpServletRequest request) {
        if (!weChat.isWebLoginEnabled()) return unavailable();
        checkBrowserQuota(request, "web-login-exchange", 240);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(Result.success(service.exchange(id, proof.browserProof())));
    }

    private <T> ResponseEntity<Result<T>> unavailable() {
        return ResponseEntity.status(HttpStatus.NOT_IMPLEMENTED).cacheControl(CacheControl.noStore())
                .body(Result.error(501, "当前环境未开启微信扫码登录"));
    }

    private void checkBrowserQuota(HttpServletRequest request, String scene, int limit) {
        var decision = rateLimits.check(scene, clientIpResolver.resolve(request), limit, 60, true);
        if (!decision.isAllowed()) {
            throw new RateLimitExceededException("操作过于频繁，请稍后再试", decision.getRetryAfterSeconds());
        }
    }
}
