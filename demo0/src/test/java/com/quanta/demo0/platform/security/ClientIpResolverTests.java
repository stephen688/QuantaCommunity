package com.quanta.demo0.platform.security;

import com.quanta.demo0.platform.security.properties.RateLimitProperties;
import com.quanta.demo0.platform.security.utils.ClientIpResolver;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.mock.web.MockHttpServletRequest;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * 可信客户端地址解析及其启动配置校验测试。
 * 解析器只信任明确配置的单层代理，并将数字地址规范化为稳定的限流主体。
 */
class ClientIpResolverTests {

    @Test
    void usesRemoteAddressWhenPeerIsNotTrusted() {
        RateLimitProperties properties = new RateLimitProperties();
        ClientIpResolver resolver = new ClientIpResolver(properties);
        MockHttpServletRequest request = request("192.0.2.10");
        request.addHeader("X-Real-IP", "198.51.100.8");

        assertThat(resolver.resolve(request)).isEqualTo("192.0.2.10");
    }

    @Test
    void usesSingleRealIpWhenPeerIsAnExactTrustedProxy() {
        RateLimitProperties properties = new RateLimitProperties();
        properties.setTrustedProxies(List.of("192.0.2.10"));
        ClientIpResolver resolver = new ClientIpResolver(properties);
        MockHttpServletRequest request = request("192.0.2.10");
        request.addHeader("X-Real-IP", "198.51.100.8");

        assertThat(resolver.resolve(request)).isEqualTo("198.51.100.8");
    }

    @Test
    void ignoresForwardedHeadersWhenTrustedPeerHasNoSingleRealIp() {
        RateLimitProperties properties = new RateLimitProperties();
        properties.setTrustedProxies(List.of("192.0.2.10"));
        ClientIpResolver resolver = new ClientIpResolver(properties);
        MockHttpServletRequest request = request("192.0.2.10");
        request.addHeader("X-Forwarded-For", "198.51.100.8");
        request.addHeader("Forwarded", "for=198.51.100.8");
        request.addHeader("X-Real-IP", "198.51.100.8, 203.0.113.9");

        assertThat(resolver.resolve(request)).isEqualTo("192.0.2.10");
    }

    @Test
    void fallsBackToRemoteAddressWhenRealIpHeaderIsRepeated() {
        RateLimitProperties properties = new RateLimitProperties();
        properties.setTrustedProxies(List.of("192.0.2.10"));
        ClientIpResolver resolver = new ClientIpResolver(properties);
        MockHttpServletRequest request = request("192.0.2.10");
        request.addHeader("X-Real-IP", "198.51.100.8");
        request.addHeader("X-Real-IP", "198.51.100.9");

        assertThat(resolver.resolve(request)).isEqualTo("192.0.2.10");
    }

    @Test
    void canonicalizesIpv6AndMappedIpv4Addresses() {
        RateLimitProperties properties = new RateLimitProperties();
        properties.setTrustedProxies(List.of("192.0.2.10"));
        ClientIpResolver resolver = new ClientIpResolver(properties);
        MockHttpServletRequest request = request("::ffff:192.0.2.10");
        request.addHeader("X-Real-IP", "2001:0db8:0:0:0:0:0:1");

        assertThat(resolver.resolve(request)).isEqualTo("2001:db8::1");
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "not-an-ip", "localhost", "192.0.2.1, 192.0.2.2"})
    void fallsBackWhenRealIpHeaderIsNotOneNumericAddress(String header) {
        RateLimitProperties properties = new RateLimitProperties();
        properties.setTrustedProxies(List.of("192.0.2.10"));
        ClientIpResolver resolver = new ClientIpResolver(properties);
        MockHttpServletRequest request = request("192.0.2.10");
        request.addHeader("X-Real-IP", header);

        assertThat(resolver.resolve(request)).isEqualTo("192.0.2.10");
    }

    @Test
    void rejectsMissingRemotePeerInsteadOfUsingUserIdentityAsIp() {
        RateLimitProperties properties = new RateLimitProperties();
        ClientIpResolver resolver = new ClientIpResolver(properties);
        MockHttpServletRequest request = request(null);

        assertThatThrownBy(() -> resolver.resolve(request))
                .isInstanceOf(IllegalStateException.class);
    }

    @Test
    void acceptsAllRequiredSceneLimitsWhenEnabled() {
        RateLimitProperties properties = enabledProperties();

        properties.validate();

        assertThat(properties.isEnabled()).isTrue();
        assertThat(properties.getScenes().get("content-publish").getIpLimit()).isEqualTo(50);
        assertThat(properties.getScenes().get("comment-send").getSceneLimit()).isEqualTo(300);
    }

    @Test
    void enabledPropertiesRequireEachWriteScene() {
        RateLimitProperties properties = enabledProperties();
        properties.getScenes().remove("comment-send");

        assertThatThrownBy(properties::validate)
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("comment-send");
    }

    @ParameterizedTest
    @ValueSource(ints = {0, -2})
    void rejectsInvalidSceneQuota(int quota) {
        RateLimitProperties properties = enabledProperties();
        properties.getScenes().get("content-publish").setIpLimit(quota);

        assertThatThrownBy(properties::validate)
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("content-publish");
    }

    @ParameterizedTest
    @ValueSource(strings = {"localhost", "192.0.2.1/32", "2001:db8::1%eth0"})
    void rejectsNonLiteralTrustedProxyAddress(String proxy) {
        RateLimitProperties properties = new RateLimitProperties();
        properties.setTrustedProxies(List.of(proxy));

        assertThatThrownBy(properties::validate)
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("trusted-proxies");
    }

    @Test
    void disabledPropertiesAllowMissingScenesForCompatibility() {
        RateLimitProperties properties = new RateLimitProperties();

        properties.validate();

        assertThat(properties.isEnabled()).isFalse();
        assertThat(properties.getScenes()).isEmpty();
        assertThat(properties.getTrustedProxies()).isEmpty();
    }

    private static MockHttpServletRequest request(String remoteAddress) {
        MockHttpServletRequest request = new MockHttpServletRequest();
        request.setRemoteAddr(remoteAddress);
        return request;
    }

    private static RateLimitProperties enabledProperties() {
        RateLimitProperties properties = new RateLimitProperties();
        properties.setEnabled(true);
        properties.getScenes().put("content-publish", limits(50, 100));
        properties.getScenes().put("answer-publish", limits(100, 200));
        properties.getScenes().put("comment-send", limits(100, 300));
        properties.getScenes().put("file-upload", limits(50, 100));
        return properties;
    }

    private static RateLimitProperties.SceneLimits limits(int ipLimit, int sceneLimit) {
        RateLimitProperties.SceneLimits limits = new RateLimitProperties.SceneLimits();
        limits.setIpLimit(ipLimit);
        limits.setSceneLimit(sceneLimit);
        return limits;
    }
}
