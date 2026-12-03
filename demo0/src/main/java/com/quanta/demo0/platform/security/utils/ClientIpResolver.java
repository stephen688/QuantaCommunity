package com.quanta.demo0.platform.security.utils;

import com.quanta.demo0.platform.security.properties.RateLimitProperties;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.net.InetAddress;
import java.net.UnknownHostException;
import java.util.Enumeration;
import java.util.List;
import java.util.Objects;

/**
 * 安全限流客户端地址解析器。
 * 职责：从 HTTP 请求解析稳定的客户端 IP；边界：只服务本轮限流，不改变审计和管理员登录的地址口径。
 */
@Component
@RequiredArgsConstructor
public class ClientIpResolver {

    private final RateLimitProperties properties;

    /**
     * 解析请求的客户端地址。
     * 只有连接对端属于明确配置的可信代理时，才接受单个 {@code X-Real-IP} 覆盖值。
     * 任意转发链、非法头值和重复头值都会回退到连接对端；连接对端缺失或非法时直接失败。
     *
     * @param request 当前 HTTP 请求
     * @return 规范化后的 IPv4 或 IPv6 地址
     * @throws IllegalStateException 连接对端缺失或不是数字 IP 地址时抛出
     */
    public String resolve(HttpServletRequest request) {
        Objects.requireNonNull(request, "request");

        String remoteAddress;
        try {
            remoteAddress = normalizeIpLiteral(request.getRemoteAddr());
        } catch (IllegalArgumentException exception) {
            throw new IllegalStateException("无法确定 HTTP 请求的连接来源地址", exception);
        }

        if (!isTrustedProxy(remoteAddress)) {
            return remoteAddress;
        }

        Enumeration<String> headers = request.getHeaders("X-Real-IP");
        if (headers == null || !headers.hasMoreElements()) {
            return remoteAddress;
        }
        String headerValue = headers.nextElement();
        if (headers.hasMoreElements() || headerValue == null || headerValue.contains(",")) {
            return remoteAddress;
        }
        try {
            return normalizeIpLiteral(headerValue);
        } catch (IllegalArgumentException ignored) {
            return remoteAddress;
        }
    }

    /**
     * 规范化数字 IP 地址，且不触发 DNS 查询。
     * IPv4 映射的 IPv6 地址统一折叠为对应 IPv4，便于可信代理匹配和限流 Key 稳定。
     *
     * @param value 数字 IPv4 或 IPv6 字面量
     * @return 稳定的数字地址表示
     * @throws IllegalArgumentException 输入不是合法数字地址时抛出
     */
    public static String normalizeIpLiteral(String value) {
        if (value == null) {
            throw new IllegalArgumentException("IP 地址不能为空");
        }
        String candidate = value.trim();
        if (candidate.isEmpty()
                || candidate.indexOf(',') >= 0
                || candidate.indexOf('%') >= 0
                || containsWhitespace(candidate)) {
            throw new IllegalArgumentException("IP 地址必须是单个数字字面量");
        }

        if (candidate.indexOf(':') < 0) {
            return normalizeIpv4(candidate);
        }
        if (!candidate.matches("[0-9A-Fa-f:.]+")) {
            throw new IllegalArgumentException("IPv6 地址包含非法字符");
        }

        final byte[] address;
        try {
            // 只有包含冒号且字符集限制为数字地址字符时才调用 JDK 解析，避免主机名 DNS 查询。
            address = InetAddress.getByName(candidate).getAddress();
        } catch (UnknownHostException exception) {
            throw new IllegalArgumentException("IPv6 地址非法", exception);
        }
        if (address.length == 4) {
            return formatIpv4(address, 0);
        }
        if (address.length != 16) {
            throw new IllegalArgumentException("IP 地址长度非法");
        }
        if (isIpv4Mapped(address)) {
            return formatIpv4(address, 12);
        }
        return formatIpv6(address);
    }

    private boolean isTrustedProxy(String remoteAddress) {
        List<String> trustedProxies = properties.getTrustedProxies();
        if (trustedProxies == null) {
            return false;
        }
        for (String trustedProxy : trustedProxies) {
            try {
                if (remoteAddress.equals(normalizeIpLiteral(trustedProxy))) {
                    return true;
                }
            } catch (IllegalArgumentException ignored) {
                // 启动校验会拒绝非法配置；运行时仍按不信任处理，避免信任意外输入。
            }
        }
        return false;
    }

    private static String normalizeIpv4(String value) {
        String[] octets = value.split("\\.", -1);
        if (octets.length != 4) {
            throw new IllegalArgumentException("IPv4 地址必须包含四段");
        }
        byte[] address = new byte[4];
        for (int index = 0; index < octets.length; index++) {
            String octet = octets[index];
            if (octet.isEmpty() || !octet.matches("[0-9]{1,3}")) {
                throw new IllegalArgumentException("IPv4 地址包含非法段");
            }
            int number;
            try {
                number = Integer.parseInt(octet);
            } catch (NumberFormatException exception) {
                throw new IllegalArgumentException("IPv4 地址包含非法段", exception);
            }
            if (number > 255) {
                throw new IllegalArgumentException("IPv4 地址段超出范围");
            }
            address[index] = (byte) number;
        }
        return formatIpv4(address, 0);
    }

    private static boolean containsWhitespace(String value) {
        for (int index = 0; index < value.length(); index++) {
            if (Character.isWhitespace(value.charAt(index))) {
                return true;
            }
        }
        return false;
    }

    private static boolean isIpv4Mapped(byte[] address) {
        for (int index = 0; index < 10; index++) {
            if (address[index] != 0) {
                return false;
            }
        }
        return (address[10] & 0xff) == 0xff && (address[11] & 0xff) == 0xff;
    }

    private static String formatIpv4(byte[] address, int offset) {
        return (address[offset] & 0xff) + "."
                + (address[offset + 1] & 0xff) + "."
                + (address[offset + 2] & 0xff) + "."
                + (address[offset + 3] & 0xff);
    }

    private static String formatIpv6(byte[] address) {
        int[] words = new int[8];
        for (int index = 0; index < words.length; index++) {
            words[index] = ((address[index * 2] & 0xff) << 8)
                    | (address[index * 2 + 1] & 0xff);
        }

        int bestStart = -1;
        int bestLength = 0;
        for (int start = 0; start < words.length;) {
            if (words[start] != 0) {
                start++;
                continue;
            }
            int end = start;
            while (end < words.length && words[end] == 0) {
                end++;
            }
            if (end - start > bestLength && end - start >= 2) {
                bestStart = start;
                bestLength = end - start;
            }
            start = end;
        }

        if (bestStart < 0) {
            return joinWords(words, 0, words.length);
        }
        String before = joinWords(words, 0, bestStart);
        String after = joinWords(words, bestStart + bestLength, words.length);
        if (before.isEmpty() && after.isEmpty()) {
            return "::";
        }
        if (before.isEmpty()) {
            return "::" + after;
        }
        if (after.isEmpty()) {
            return before + "::";
        }
        return before + "::" + after;
    }

    private static String joinWords(int[] words, int from, int to) {
        StringBuilder result = new StringBuilder();
        for (int index = from; index < to; index++) {
            if (result.length() > 0) {
                result.append(':');
            }
            result.append(Integer.toHexString(words[index]));
        }
        return result.toString();
    }
}
