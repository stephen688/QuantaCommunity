package com.quanta.demo0.user.utils;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.quanta.demo0.platform.security.exception.AuthFailedException;
import com.quanta.demo0.user.properties.WeChatProperties;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.Map;

/** 调用微信服务生成小程序码。小程序密钥和接口凭证只在服务端使用。 */
@Component
@RequiredArgsConstructor
public class WeChatMiniProgramCodeClient {
    private final WeChatProperties properties;
    private final ObjectMapper json;
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
    private String accessToken;
    private Instant validUntil = Instant.EPOCH;

    /** 为指定的登录挑战生成可扫码图片。 */
    public String generate(String challengeId) {
        var response = post("https://api.weixin.qq.com/wxa/getwxacodeunlimit?access_token=" + token(),
                Map.of("scene", challengeId, "page", "pages/web-login-confirm/index",
                        "env_version", properties.getWebLoginEnvVersion()));
        String type = response.headers().firstValue("Content-Type").orElse("").split(";")[0];
        if (!"image/jpeg".equals(type) && !"image/png".equals(type)) {
            throw codeError(response.body());
        }
        return "data:" + type + ";base64," + Base64.getEncoder().encodeToString(response.body());
    }

    private AuthFailedException codeError(byte[] body) {
        try {
            var error = json.readTree(body);
            int code = error == null ? -1 : error.path("errcode").asInt(-1);
            if (code == 85412) {
                return new AuthFailedException("微信小程序主体未认证，暂不能生成登录码");
            }
            if (code == 41030) {
                return new AuthFailedException("当前小程序版本缺少扫码确认页");
            }
        } catch (IOException ignored) {
            // 统一返回安全提示，微信响应正文可能含有内部信息。
        }
        return new AuthFailedException("微信暂时无法生成登录码");
    }

    private synchronized String token() {
        if (Instant.now().isBefore(validUntil)) return accessToken;
        if (properties.getAppid() == null || properties.getAppid().isBlank()
                || properties.getSecret() == null || properties.getSecret().isBlank()) {
            throw new AuthFailedException("未配置微信扫码登录");
        }
        var response = post("https://api.weixin.qq.com/cgi-bin/stable_token",
                Map.of("grant_type", "client_credential", "appid", properties.getAppid(),
                        "secret", properties.getSecret(), "force_refresh", false));
        try {
            var result = json.readTree(response.body());
            String fresh = result.path("access_token").asText();
            int ttl = result.path("expires_in").asInt();
            if (fresh.isBlank() || ttl <= 0) throw new AuthFailedException("微信授权暂不可用");
            accessToken = fresh;
            validUntil = Instant.now().plusSeconds(Math.max(0, ttl - 60));
            return fresh;
        } catch (java.io.IOException e) {
            throw new AuthFailedException("微信授权暂不可用");
        }
    }

    private HttpResponse<byte[]> post(String url, Map<String, Object> data) {
        try {
            var request = HttpRequest.newBuilder(URI.create(url)).timeout(Duration.ofSeconds(8))
                    .header("Content-Type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofByteArray(json.writeValueAsBytes(data))).build();
            var response = http.send(request, HttpResponse.BodyHandlers.ofByteArray());
            if (response.statusCode() != 200) throw new AuthFailedException("微信服务暂不可用");
            return response;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new AuthFailedException("微信请求已中断");
        } catch (java.io.IOException e) {
            // HTTP 客户端错误可能带有请求地址，不能对外透出或记录凭证。
            throw new AuthFailedException("微信服务连接失败");
        }
    }
}
