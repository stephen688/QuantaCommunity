package com.quanta.demo0.user.service;

import com.quanta.demo0.platform.security.exception.AuthFailedException;
import com.quanta.demo0.platform.security.service.SessionService;
import com.quanta.demo0.user.utils.WeChatMiniProgramCodeClient;
import com.quanta.demo0.user.vo.UserAccountVO;
import com.quanta.demo0.user.vo.UserLoginVO;
import lombok.RequiredArgsConstructor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.HexFormat;
import java.util.List;

/** 微信网页登录挑战。Redis 挑战仅保存身份和摘要，JWT 由现有单会话服务签发。 */
@Service
@RequiredArgsConstructor
public class WebLoginService {
    private static final Duration TTL = Duration.ofMinutes(5);
    private static final SecureRandom RANDOM = new SecureRandom();
    private static final Base64.Encoder ID_ENCODER = Base64.getUrlEncoder().withoutPadding();
    private static final DefaultRedisScript<Long> CREATE = new DefaultRedisScript<>("""
            if redis.call('EXISTS', KEYS[1]) ~= 0 then return 0 end
            redis.call('HSET', KEYS[1], 'proof', ARGV[1], 'state', 'PENDING')
            redis.call('EXPIRE', KEYS[1], ARGV[2])
            return 1
            """, Long.class);
    private static final DefaultRedisScript<Long> CONFIRM = new DefaultRedisScript<>("""
            local state = redis.call('HGET', KEYS[1], 'state')
            if state == 'PENDING' then
                redis.call('HSET', KEYS[1], 'state', 'CONFIRMED', 'user', ARGV[1])
                return 1
            end
            if state == 'CONFIRMED' and redis.call('HGET', KEYS[1], 'user') == ARGV[1] then return 1 end
            return 0
            """, Long.class);
    private static final DefaultRedisScript<String> EXCHANGE = new DefaultRedisScript<>("""
            if redis.call('HGET', KEYS[1], 'proof') ~= ARGV[1] then return 'EXPIRED' end
            local state = redis.call('HGET', KEYS[1], 'state')
            if state == 'PENDING' then return state end
            if state ~= 'CONFIRMED' then return 'EXPIRED' end
            redis.call('HSET', KEYS[1], 'state', 'CONSUMED')
            return redis.call('HGET', KEYS[1], 'user')
            """, String.class);

    private final StringRedisTemplate redis;
    private final WeChatMiniProgramCodeClient qrCode;
    private final UserAccountService accounts;
    private final SessionService sessions;

    public record Challenge(String id, String browserProof, Instant expiresAt, String qrImage) {}
    public record Exchange(String status, UserLoginVO user) {}

    /** 创建只供发起浏览器领取的五分钟挑战。 */
    public Challenge create() {
        String id = randomToken(16);
        String proof = randomToken(32);
        String image = qrCode.generate(id);
        Instant expiresAt = Instant.now().plus(TTL);
        Long created = redis.execute(CREATE, List.of(key(id)), digest(proof), Long.toString(TTL.toSeconds()));
        if (!Long.valueOf(1).equals(created)) throw new AuthFailedException("请刷新登录码");
        return new Challenge(id, proof, expiresAt, image);
    }

    /** 由当前已认证手机账号主动确认挑战。 */
    public void confirm(String id, long userId) {
        activeAccount(userId);
        Long confirmed = redis.execute(CONFIRM, List.of(key(id)), Long.toString(userId));
        if (!Long.valueOf(1).equals(confirmed)) throw new AuthFailedException("登录码已过期或已被使用");
    }

    /** 浏览器等待或原子领取。凭证一旦领取须重新扫码方可再次签发。 */
    public Exchange exchange(String id, String proof) {
        if (proof == null || proof.length() != 43 || !proof.matches("[A-Za-z0-9_-]+")) {
            return new Exchange("EXPIRED", null);
        }
        String result = redis.execute(EXCHANGE, List.of(key(id)), digest(proof));
        if ("PENDING".equals(result)) return new Exchange("PENDING", null);
        if ("EXPIRED".equals(result) || result == null) return new Exchange("EXPIRED", null);
        long userId = Long.parseLong(result);
        int accountStatus = activeAccount(userId);
        String token = sessions.login(UserAccountVO.builder().id(userId).accountStatus(accountStatus).build());
        return new Exchange("SUCCEEDED", UserLoginVO.builder().id(userId).token(token).build());
    }

    private int activeAccount(long userId) {
        Integer status = accounts.getAccountStatus(userId);
        if (!Integer.valueOf(0).equals(status)) throw new AuthFailedException("当前账号无法登录");
        return status;
    }

    private static String key(String id) {
        if (id == null || !id.matches("[A-Za-z0-9_-]{22}")) throw new AuthFailedException("无效的登录码");
        return "web:login:" + id;
    }

    private static String randomToken(int bytes) {
        byte[] value = new byte[bytes];
        RANDOM.nextBytes(value);
        return ID_ENCODER.encodeToString(value);
    }

    private static String digest(String value) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
