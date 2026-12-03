package com.quanta.demo0.user.service.impl;

import com.quanta.demo0.platform.mq.enums.OutboxEventType;
import com.quanta.demo0.platform.mq.service.OutboxEventService;
import com.quanta.demo0.user.mapper.UserMapper;
import com.quanta.demo0.user.mq.message.UserAccessSyncMessage;
import lombok.RequiredArgsConstructor;
import org.springframework.core.io.ClassPathResource;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

import static com.quanta.demo0.platform.redis.constant.RedisConstants.*;

/** 用户域账号同步。MySQL 决定当前状态，Redis Lua 保证重复执行不撤销新会话。 */
@Service
@RequiredArgsConstructor
public class UserAccessSyncService {
    private static final RedisScript<Long> APPLY = RedisScript.of(
            new ClassPathResource("lua/user-access-sync.lua", UserAccessSyncService.class.getClassLoader()), Long.class);

    private final UserMapper users;
    private final OutboxEventService outbox;
    private final StringRedisTemplate redis;

    public enum Result { APPLIED, ALREADY_APPLIED, SUPERSEDED }

    /** 消费前核对持久化事件的身份，错误消息不能占用其他账号的 Inbox 记录。 */
    public boolean matchesOutbox(String eventId, Long userId) {
        var source = outbox.findByEventId(eventId);
        return source != null
                && OutboxEventType.USER_ACCESS_SYNC_REQUESTED.getCode().equals(source.getEventType())
                && UserAccessSyncMessage.AGGREGATE_TYPE.equals(source.getAggregateType())
                && userId.equals(source.getAggregateId());
    }

    /** 只应用持有账号行锁时看到的最新任务。Redis 失败交由 Inbox 重试。 */
    @Transactional
    public Result apply(Long userId, String eventId) {
        var user = users.getByIdForUpdate(userId);
        if (user == null) return Result.SUPERSEDED;
        var event = outbox.findLatestUserAccessSync(userId);
        if (event == null || !event.getEventId().equals(eventId)) {
            return Result.SUPERSEDED;
        }
        int status = Integer.valueOf(1).equals(user.getAccountStatus()) ? 1 : 0;
        Long banId = status == 1 ? event.getId() : outbox.findLatestUserBanId(userId);
        Long applied = redis.execute(APPLY,
                List.of(LOGIN_USER_KEY + userId, USER_BANNED_KEY + userId,
                        USER_ACCESS_SYNC_SEQUENCE_KEY + userId, USER_FOLLOWER_RANK_KEY),
                event.getId().toString(), Integer.toString(status), banId == null ? "0" : banId.toString(),
                userId.toString());
        if (applied == null) throw new IllegalStateException("Redis 未返回账号同步结果");
        return applied == 1L ? Result.APPLIED : Result.ALREADY_APPLIED;
    }
}
