package com.quanta.demo0.user.service.impl;

import com.quanta.demo0.search.service.TrendingCacheInvalidator;
import com.github.pagehelper.Page;
import com.github.pagehelper.PageHelper;
import com.quanta.demo0.platform.audit.constant.AdminAuditActionConstants;
import com.quanta.demo0.platform.mq.service.OutboxEventService;
import com.quanta.demo0.platform.mq.service.InboxEventService;
import com.quanta.demo0.platform.mq.enums.InboxEventStatus;
import com.quanta.demo0.platform.mq.enums.OutboxEventStatus;
import com.quanta.demo0.user.mq.consumer.UserAccessSyncConsumer;
import com.quanta.demo0.user.mq.producer.UserAccessSyncProducer;
import com.quanta.demo0.user.vo.UserAccessSyncVO;
import com.quanta.demo0.user.dto.UserAdminQueryDTO;
import com.quanta.demo0.user.entity.User;
import com.quanta.demo0.platform.common.exception.NoFoundException;
import com.quanta.demo0.user.mapper.UserMapper;
import com.quanta.demo0.platform.common.result.PageResult;
import com.quanta.demo0.platform.audit.service.AdminAuditRecorder;
import com.quanta.demo0.user.service.AdminUserService;
import com.quanta.demo0.user.service.UserReadCacheInvalidator;
import com.quanta.demo0.user.vo.AdminUserDetailVO;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;


/**
 * 管理端用户服务实现类。
 *
 * 核心职责：
 * 1. 提供用户分页查询与详情查询能力，支撑后台用户管理页面；
 * 2. 处理封禁/解封等账号状态变更，并同步清理登录态；
 * 3. 统一校验用户存在性，避免对无效用户执行管理操作。
 *
 * 设计说明：
 * - 读操作以 Mapper 直查数据库为主，保证管理端数据实时性；
 * - 账号状态、成功审计与 Redis 同步任务同事务提交。
 */
@Slf4j
@Service
public class AdminUserServiceImpl implements AdminUserService {

    @Autowired
    private UserMapper userMapper;
    @Autowired
    private UserAccessSyncProducer userAccessSyncProducer;

    @Autowired
    private OutboxEventService outboxEvents;

    @Autowired
    private InboxEventService inboxEvents;


    @Autowired
    private AdminAuditRecorder adminAuditRecorder;

    @Autowired
    private UserReadCacheInvalidator userReadCacheInvalidator;
    @Autowired
    private TrendingCacheInvalidator trendingCacheInvalidator;

    /**
     * 分页查询用户列表
     * 执行流程：
     * 1. PageHelper.startPage() 开启分页（拦截下一次查询）
     * 2. 调用 Mapper 执行 SQL 查询
     * 3. PageHelper 自动拦截并包装结果为 Page 对象
     * 4. 从 Page 对象提取 total 和 records，封装成 PageResult 返回
     * @param query 查询条件
     * @return 分页结果
     */
    @Override
    public PageResult pageQuery(UserAdminQueryDTO query) {
        // 开启分页，拦截下一次 SQL 查询
        PageHelper.startPage(query.getPageNum(), query.getPageSize());

        // 执行查询，PageHelper 会自动包装为 Page 对象
        Page<User> page = (Page<User>) userMapper.pageAdmin(query);

        // 封装分页结果
        return new PageResult(page.getTotal(), page.getResult());
    }



    /**
     * 查询用户详情
     * 执行流程：
     * 1. 根据 userId 查询 User 实体
     * 2. 判断用户是否存在，不存在抛异常
     * 3. 将 User 转换为 AdminUserDetailVO 返回
     * @param userId 用户 ID
     * @return 用户详情
     */
    @Override
    public AdminUserDetailVO getDetailById(Long userId) {
        User user = userMapper.getById(userId);
        if (user == null) {
            throw new NoFoundException("用户不存在");
        }
        return AdminUserDetailVO.builder()
                .id(user.getId())
                .openid(user.getOpenid())
                .nickName(user.getNickName())
                .avatarUrl(user.getAvatarUrl())
                .authStatus(user.getAuthStatus())
                .isAdmin(user.getIsAdmin())
                .accountStatus(user.getAccountStatus())
                .createTime(user.getCreateTime())
                .updateTime(user.getUpdateTime())
                .build();
    }

    /** 事务内登记封禁，Redis 同步由消费者在提交后执行。 */
    @Transactional
    @Override
    public UserAccessSyncVO banUser(Long userId) {
        return changeAccountStatus(userId, 1, AdminAuditActionConstants.USER_BAN, "account-ban");
    }

    /** 事务内登记解封，Redis 同步由消费者在提交后执行。 */
    @Transactional
    @Override
    public UserAccessSyncVO unbanUser(Long userId) {
        return changeAccountStatus(userId, 0, AdminAuditActionConstants.USER_UNBAN, "account-unban");
    }

    /** 按同一个 MySQL 快照读取用户、最新 Outbox 和消费结果。 */
    @Override
    @Transactional(readOnly = true)
    public UserAccessSyncVO getAccessSync(Long userId) {
        User user = userMapper.getById(userId);
        if (user == null) throw new NoFoundException("用户不存在");
        var event = outboxEvents.findLatestUserAccessSync(userId);
        if (event == null) return new UserAccessSyncVO(null, null, user.getAccountStatus(), UserAccessSyncVO.Status.NONE);
        var inbox = inboxEvents.find(UserAccessSyncConsumer.CONSUMER_NAME, event.getEventId());
        String consumed = inbox == null ? null : inbox.getStatus();
        UserAccessSyncVO.Status status = UserAccessSyncVO.Status.SYNCING;
        if (InboxEventStatus.SUCCESS.getCode().equals(consumed)) {
            status = UserAccessSyncVO.Status.APPLIED;
        } else if (InboxEventStatus.DEAD.getCode().equals(consumed)
                || OutboxEventStatus.DEAD.getCode().equals(event.getStatus())) {
            status = UserAccessSyncVO.Status.FAILED;
        }
        return new UserAccessSyncVO(event.getEventId(), event.getId().toString(), user.getAccountStatus(), status);
    }

    /** 持账号行锁写状态、审计和 Outbox，让事件主键顺序与同用户的操作顺序一致。 */
    private UserAccessSyncVO changeAccountStatus(Long userId, int status, String action, String reason) {
        User user = userMapper.getByIdForUpdate(userId);
        if (user == null) {
            throw new NoFoundException("用户不存在");
        }

        User updateUser = User.builder().id(userId).accountStatus(status).updateTime(LocalDateTime.now()).build();
        if (userMapper.updateById(updateUser) != 1) {
            throw new IllegalStateException("账号状态更新失败");
        }
        adminAuditRecorder.recordSuccess(action, "USER", String.valueOf(userId),
                "accountStatus=" + user.getAccountStatus(), "accountStatus=" + status);
        String eventId = userAccessSyncProducer.enqueue(userId, user.getAccountStatus(), status);
        var event = outboxEvents.findByEventId(eventId);
        if (event == null) throw new IllegalStateException("账号同步事件未登记");
        userReadCacheInvalidator.evictAllAfterCommit(userId);
        trendingCacheInvalidator.evictAfterCommit(reason);
        return new UserAccessSyncVO(eventId, event.getId().toString(), status, UserAccessSyncVO.Status.SYNCING);
    }
}
