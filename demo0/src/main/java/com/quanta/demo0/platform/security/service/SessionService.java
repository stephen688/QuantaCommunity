package com.quanta.demo0.platform.security.service;

import com.quanta.demo0.user.vo.UserAccountVO;

/**
 * 会话服务，负责 JWT 会话签发、Redis 会话保存和退出登录。
 *
 * 用户账号由 user 域解析；本服务只接收已解析的 UserAccountVO，不访问 UserMapper，
 * 从而保持 platform/security 对 user 域的最小依赖。
 */
public interface SessionService {

    /**
     * 为账号签发登录令牌并写入 Redis。
     *
     * @param user 已登录的用户账号快照
     * @return JWT 令牌
     */
    String login(UserAccountVO user);

    /** 撤销当前用户请求携带的会话，保留普通退出接口的容错行为。 */
    void logout(Long userId, String token);

    /** 仅撤销与请求令牌一致的会话；保留并发新会话与封禁标记，Redis 故障向调用方传播。 */
    void revokeSession(Long userId, String token);
}
