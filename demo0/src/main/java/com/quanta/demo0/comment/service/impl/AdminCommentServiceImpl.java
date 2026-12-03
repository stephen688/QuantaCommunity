package com.quanta.demo0.comment.service.impl;

import com.github.pagehelper.Page;
import com.github.pagehelper.PageHelper;
import com.quanta.demo0.moderation.enums.ModerationTargetType;
import com.quanta.demo0.platform.audit.constant.AdminAuditActionConstants;
import com.quanta.demo0.comment.dto.CommentAdminQueryDTO;
import com.quanta.demo0.comment.dto.CommentAuditDTO;
import com.quanta.demo0.platform.security.context.BaseContext;
import com.quanta.demo0.comment.entity.ContentComment;
import com.quanta.demo0.platform.common.enums.AuditStatus;
import com.quanta.demo0.notification.enums.NotificationType;
import com.quanta.demo0.content.exception.ContentFailedException;
import com.quanta.demo0.comment.mapper.CommentMapper;
import com.quanta.demo0.answer.service.AnswerCounterService;
import com.quanta.demo0.content.service.ContentCounterService;
import com.quanta.demo0.interaction.service.CommentInteractionService;
import com.quanta.demo0.notification.mq.message.NotificationEventMessage;
import com.quanta.demo0.notification.mq.producer.NotificationEventProducer;
import com.quanta.demo0.feed.mq.producer.FeedEventProducer;
import com.quanta.demo0.search.mq.producer.SearchEventProducer;
import com.quanta.demo0.platform.common.result.PageResult;
import com.quanta.demo0.platform.audit.service.AdminAuditRecorder;
import com.quanta.demo0.comment.service.AdminCommentService;
import com.quanta.demo0.comment.vo.AdminCommentDetailVO;
import com.quanta.demo0.comment.service.CommentAuditService;
import com.quanta.demo0.content.service.ContentDetailCacheInvalidator;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

/**
 * 管理端评论服务实现类。
 *
 * 核心职责：
 * 1. 提供评论分页查询、人工审核、删除、举报处理等后台能力；
 * 2. 协调评论审核副作用（计数、热度、索引、通知）与状态回滚；
 * 3. 维护举报单处理状态，形成可追踪的内容治理闭环。
 *
 * 设计说明：
 * - 审核与删除采用事务控制，确保评论状态与关联数据一致；
 * - 复用 CommentAuditService，保证 AI 审核与人工审核行为一致。
 *
 * ============================================================
 * 【人工审核为什么复用 CommentAuditService 而不是自己写状态迁移？】
 * ============================================================
 * 机审和管理员操作最终都落在同一个评论状态机上，副作用清单（计数、缓存、
 * Outbox）也必须完全一致。本类只做"参数校验 + 状态路由"，四个迁移动作
 * 全部委托 CommentAuditService 的 CAS 实现——**两个入口、一份状态机逻辑**，
 * 不会出现人工过审漏了计数、机审过审多了通知这类分叉。
 *
 * ============================================================
 * 【并发冲突的处理姿态：显式交还，不静默覆盖】
 * ============================================================
 * auditComment 先读旧状态选分支，真正落库靠 CAS 兜底：读取之后若 AI
 * （或另一个管理员）抢先完成迁移，CAS 返回 0 行 → 委托方法返回 false →
 * 这里抛"请刷新后重试"，把冲突显式交还给操作者；前面的"目标状态与当前
 * 相同直接 return"则是对重复提交的幂等短路。
 *
 * ============================================================
 * 【计数口径与用户侧删除的差异（维护时必看）】
 * ============================================================
 * deleteComment 只减一侧计数：有 answerId 走回答计数，否则走帖子计数；
 * 而用户侧 CommentCommandServiceImpl.deleteComment 是内容计数必减、
 * 回答计数按需再减。两套口径并存，改动删除级联时必须两边对照检查。
 */
@Service
@Slf4j
public class AdminCommentServiceImpl implements AdminCommentService {
    @Autowired
    private CommentMapper commentMapper;
    @Autowired
    private CommentInteractionService commentInteractionService;
    @Autowired
    private AnswerCounterService answerCounterService;
    @Autowired
    private ContentCounterService contentCounterService;

    @Autowired
    private FeedEventProducer feedEventProducer;
    @Autowired
    private SearchEventProducer searchEventProducer;
    @Autowired
    private NotificationEventProducer notificationEventProducer;
    @Autowired
    private CommentAuditService commentAuditService;
    @Autowired
    private ContentDetailCacheInvalidator contentDetailCacheInvalidator;

    @Autowired
    private AdminAuditRecorder adminAuditRecorder;

    /**
     * 读取管理端评论事实详情。
     *
     * <p>按 ID 直查评论表并单独读取图片，保留待审、驳回和软删除行。
     * 该方法不调用用户端可见性查询，也不触发浏览历史或治理副作用。</p>
     *
     * @param commentId 评论 ID
     * @return 管理端详情；评论不存在时返回 null
     */
    @Override
    public AdminCommentDetailVO getAdminDetail(Long commentId) {
        ContentComment comment = commentMapper.selectAdminDetailById(commentId);
        if (comment == null) {
            return null;
        }
        return AdminCommentDetailVO.builder()
                .commentId(comment.getCommentId())
                .contentId(comment.getContentId())
                .answerId(comment.getAnswerId())
                .parentId(comment.getParentId())
                .replyCommentId(comment.getReplyCommentId())
                .replyUserId(comment.getReplyUserId())
                .userId(comment.getUserId())
                .content(comment.getContent())
                .auditStatus(comment.getAuditStatus())
                .rejectReason(comment.getRejectReason())
                .auditTime(comment.getAuditTime())
                .auditUserId(comment.getAuditUserId())
                .isDeleted(comment.getIsDeleted())
                .createTime(comment.getCreateTime())
                .updateTime(comment.getUpdateTime())
                .imageUrls(commentMapper.selectAdminImagesByCommentId(commentId))
                .build();
    }

    /**
     * 分页查询评论列表
     * 执行流程：
     * 1. PageHelper.startPage() 开启分页
     * 2. 调用 Mapper 执行 SQL 查询
     * 3. 封装为 PageResult 返回
     *
     * @param query 查询条件
     * @return 分页结果
     *
     * PageHelper.startPage 把分页参数放进 ThreadLocal，只对紧随其后的第一条
     * SQL 生效；pageAdmin 不过滤 audit_status——管理端必须能看到待审/驳回
     * 评论，这一点与 C 端查询（audit_status = 1 硬过滤）正好相反。
     */
    @Override
    public PageResult pageQuery(CommentAdminQueryDTO query) {
        PageHelper.startPage(query.getPageNum(), query.getPageSize());
        Page<ContentComment> page = commentMapper.pageAdmin(query);
        return new PageResult(page.getTotal(), page.getResult());
    }

    /**
     * 管理端人工审核评论
     * - 待审 → 通过：执行 CommentAuditService 可见性副作用
     * - 待审 → 驳回：更新状态并记录审核人
     * - 通过 ↔ 驳回：回滚或补执行计数与索引
     *
     * 【auditResult 与 AuditStatus 码对齐】1=APPROVED、2=REJECTED，
     * 前端传的就是目标状态码，路由时直接与 AuditStatus.getCode() 比较。
     * 【四种迁移】待审→通过 / 待审→驳回 / 通过→驳回（撤回）/ 驳回→通过
     * （翻案）分别委托 CommentAuditService 对应方法并传入 adminId 落
     * audit_user_id 留痕；走到这里目标状态与当前必不相同（相同已被前面
     * 幂等短路），剩余组合属于非法请求，直接抛"不支持"。
     * 【审计留痕】成功后 AdminAuditRecorder.recordSuccess 写 CONTENT_AUDIT
     * 审计记录，before/after 摘要携带旧/新状态码，治理动作可回溯。
     */
    @Override
    @Transactional
    public void auditComment(CommentAuditDTO auditDTO) {
        if (auditDTO.getCommentId() == null) {
            throw new ContentFailedException("评论 ID 不能为空");
        }
        if (auditDTO.getAuditResult() == null
                || (auditDTO.getAuditResult() != 1 && auditDTO.getAuditResult() != 2)) {
            throw new ContentFailedException("审核结果不合法（1-通过 2-驳回）");
        }

        ContentComment comment = commentMapper.selectById(auditDTO.getCommentId());
        if (comment == null) {
            throw new ContentFailedException("评论不存在");
        }

        Integer oldAuditStatus = comment.getAuditStatus();
        if (oldAuditStatus != null && oldAuditStatus.equals(auditDTO.getAuditResult())) {
            return;
        }

        Long adminId = BaseContext.getCurrentId();

        boolean updated;
        if (AuditStatus.PENDING.getCode().equals(oldAuditStatus) && auditDTO.getAuditResult() == 1) {
            updated = commentAuditService.approveComment(auditDTO.getCommentId(), adminId);
        } else if (AuditStatus.PENDING.getCode().equals(oldAuditStatus) && auditDTO.getAuditResult() == 2) {
            updated = commentAuditService.rejectComment(auditDTO.getCommentId(), auditDTO.getRejectReason(), adminId);
        } else if (AuditStatus.APPROVED.getCode().equals(oldAuditStatus) && auditDTO.getAuditResult() == 2) {
            updated = commentAuditService.revertApprovedComment(auditDTO.getCommentId(), auditDTO.getRejectReason(), adminId);
        } else if (AuditStatus.REJECTED.getCode().equals(oldAuditStatus) && auditDTO.getAuditResult() == 1) {
            updated = commentAuditService.approveRejectedComment(auditDTO.getCommentId(), adminId);
        } else {
            throw new ContentFailedException("不支持的审核状态变更");
        }

        // 查询后如果 AI 抢先改变了状态，条件更新会返回 0，提示管理员刷新。
        if (!updated) {
            throw new ContentFailedException("评论状态已被其他审核操作修改，请刷新后重试");
        }

        log.info("管理端审核评论成功，commentId={}, oldStatus={}, newStatus={}",
                auditDTO.getCommentId(), oldAuditStatus, auditDTO.getAuditResult());

        // 审计：评论审核成功
        adminAuditRecorder.recordSuccess(
                AdminAuditActionConstants.CONTENT_AUDIT,
                "COMMENT",
                String.valueOf(auditDTO.getCommentId()),
                "auditStatus=" + oldAuditStatus,
                "auditStatus=" + auditDTO.getAuditResult()
        );
    }

    /**
     * 管理端删除评论
     * 执行流程：
     * 1. 参数校验
     * 2. 查询评论是否存在
     * 3. 物理删除评论图片
     * 4. 物理删除评论点赞记录
     * 5. 软删除回复评论（子评论）
     * 6. 物理删除回复评论图片
     * 7. 物理删除回复评论点赞记录
     * 8. 软删除评论本身
     * 9. 更新帖子评论数（-1）
     * 10. 事务提交后：更新 ES 索引（评论数变化）
     *
     * @param commentId 评论 ID
     *
     * 【软硬搭配】评论行软删（可追溯），图片与点赞明细物理删——这两类表
     * 没有软删位可复用；级联范围与用户侧删除一致（回复连带清理，计数
     * 一次减 1+回复数）。
     * 【注意】本方法不清理评论点赞缓存（对照用户侧删除的
     * clearCommentLikeCacheAfterCommit）；计数口径差异见类注释。
     */
    @Override
    @Transactional
    public void deleteComment(Long commentId) {
        // 1. 参数校验
        if (commentId == null) {
            throw new ContentFailedException("评论 ID 不能为空");
        }

        // 2. 查询评论是否存在
        ContentComment comment = commentMapper.selectById(commentId);
        if (comment == null) {
            throw new ContentFailedException("评论不存在");
        }

        // 3. 物理删除评论图片
        commentMapper.deleteCommentImages(commentId);

        // 4. 物理删除评论点赞记录
        commentInteractionService.deleteByCommentId(commentId);

        // 5. 软删除回复评论（子评论）
        List<Long> replyIds = commentMapper.selectReplyIdsByParentId(commentId);
        if (replyIds != null && !replyIds.isEmpty()) {
            commentMapper.softDeleteRepliesByCommentIds(replyIds);
            // 6. 物理删除回复评论图片
            commentMapper.deleteCommentImagesByCommentIds(replyIds);
            // 7. 物理删除回复评论点赞记录
            commentInteractionService.deleteByCommentIds(replyIds);
        }

        // 8. 软删除评论本身
        commentMapper.softDeleteById(commentId);

        // 9. 更新帖子评论数
        if (comment.getAnswerId() != null) {
            // 回答下的评论：更新回答评论数
            int replyCount = replyIds != null ? replyIds.size() : 0;
            answerCounterService.updateCommentCount(comment.getAnswerId(), -(1 + replyCount));
        } else {
            // 帖子下的一级评论：更新帖子评论数
            int replyCount = replyIds != null ? replyIds.size() : 0;
            contentCounterService.changeCommentCount(comment.getContentId(), -(1 + replyCount));
        }
        contentDetailCacheInvalidator.evictAfterCommit(comment.getContentId(), "admin-comment-delete");

        // 管理员删除评论和热度 Outbox 在同一个事务中提交。
        feedEventProducer.createHotScoreRecalculateEvent(comment.getContentId(), "COMMENT_DELETE");
        // 评论数变化后按 MySQL 最新值重建帖子索引；回答下的评论还要重建回答索引。
        searchEventProducer.createSearchReconcileEvent(ModerationTargetType.CONTENT.name(), comment.getContentId(), "COMMENT_DELETE");
        if (comment.getAnswerId() != null) {
            searchEventProducer.createSearchReconcileEvent(ModerationTargetType.ANSWER.name(), comment.getAnswerId(), "COMMENT_DELETE");
        }
        log.info("管理端删除评论成功，commentId={}, contentId={}", commentId, comment.getContentId());

        // 审计：评论删除成功
        adminAuditRecorder.recordSuccess(
                AdminAuditActionConstants.CONTENT_DELETE,
                "COMMENT",
                String.valueOf(commentId),
                "deleted=0",
                "deleted=1"
        );
    }

}
