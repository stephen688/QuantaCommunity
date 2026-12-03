package com.quanta.demo0.comment.service.impl;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.quanta.demo0.answer.service.AnswerQueryService;
import com.quanta.demo0.answer.vo.AnswerSnapshotVO;
import com.quanta.demo0.answer.vo.AnswerVO;
import com.quanta.demo0.comment.service.bot.BotMentionDetector;
import com.quanta.demo0.comment.vo.BotCommentChainVO;
import com.quanta.demo0.comment.vo.BotCommentHistoryVO;
import com.quanta.demo0.comment.vo.BotCommentNodeVO;
import com.quanta.demo0.comment.vo.BotCommentTreeVO;
import com.quanta.demo0.comment.vo.BotPostContextVO;
import com.quanta.demo0.content.vo.BotPostVO;
import com.quanta.demo0.comment.entity.CommentImage;
import com.quanta.demo0.comment.entity.ContentComment;
import com.quanta.demo0.comment.exception.CommentFailedException;
import com.quanta.demo0.comment.mapper.CommentMapper;
import com.quanta.demo0.content.service.ContentQueryService;
import com.quanta.demo0.content.vo.ContentDetailSnapshot;
import com.quanta.demo0.comment.service.BotCommentService;
import com.quanta.demo0.platform.security.properties.QuantabotProperties;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import java.util.function.Function;
import java.util.stream.Collectors;

/**
 * bot 只读评论实现：只读取审核通过且未删除的评论，并输出稳定的跨服务契约。
 *
 * ============================================================
 * 【为什么 bot 不复用用户侧的 commentPage？】
 * ============================================================
 * 三处口径差异，强行复用会互相拖累：
 * 1) 可见性与数据面：这里只走"可见口径"SQL（selectVisibleById 等，audit_status = 1
 *    且 is_deleted = 0，见 CommentMapper 的 bot 系列语句），且不查昵称、点赞等展示数据——
 *    BotCommentNodeVO 只吐原始事实（文本/图片/时间/用户 id），**怎么组织语言是 bot 的事，
 *    怎么展示是前端的事**；
 * 2) 分页方式：不用 PageHelper，改为 limit #{offset}, #{limit} 手工分页 + 独立 count 语句，
 *    页大小钳制在 MAX_PAGE_SIZE = 200；
 * 3) 输出形态：链 / 用户历史 / 楼层都是线性时间流，正好作为 LLM 上下文，
 *    不需要楼中楼的交互结构。入口在 BotCommentController（/bot/comment/**，BOT 角色鉴权 + 限流）。
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class BotCommentServiceImpl implements BotCommentService {

    private static final DateTimeFormatter DATE_TIME_FORMATTER =
            DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");
    private static final int MAX_ANCESTORS = 49; // 50 层总上限，给触发评论留一位
    private static final String ANCESTOR_KEY_PREFIX = "quantabot:comment-ancestors:v1:";
    private static final Duration ANCESTOR_TTL = Duration.ofMinutes(15);
    private static final int MAX_PAGE_SIZE = 200;

    private final CommentMapper commentMapper;
    private final ContentQueryService contentQueryService;
    private final AnswerQueryService answerQueryService;
    private final StringRedisTemplate redis;
    private final ObjectMapper objectMapper;
    private final QuantabotProperties quantabotProperties;

    @Override
    public BotCommentChainVO getChain(Long commentId) {
        long startedAt = System.nanoTime();
        ContentComment trigger = commentMapper.selectVisibleById(commentId);
        if (trigger == null) {
            throw new CommentFailedException("评论不存在或不可见");
        }
        ContentDetailSnapshot post = contentQueryService.getVisibleContentDetailSnapshot(trigger.getContentId());
        if (post == null || !Integer.valueOf(1).equals(post.auditStatus())) {
            throw new CommentFailedException("帖子不存在或不可见");
        }
        BotCommentChainVO.Answer answer = loadAnswer(trigger);
        List<ContentComment> orderedChain = new ArrayList<>(loadAncestors(trigger));
        Collections.reverse(orderedChain);
        orderedChain.add(trigger);
        List<BotCommentNodeVO> nodes = toNodes(orderedChain);
        log.debug("bot comment chain commentId={} nodes={} durationMs={}",
                commentId, nodes.size(), TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startedAt));
        return BotCommentChainVO.builder()
                .post(BotPostVO.builder()
                        .postId(post.contentId())
                        .userId(post.publishUserId())
                        .title(post.title())
                        .content(post.content())
                        .images(post.images() == null ? List.of() : post.images())
                        .contentType(post.contentType())
                        .createTime(post.createTime() == null ? "" : DATE_TIME_FORMATTER.format(post.createTime()))
                        .build())
                .answer(answer)
                .chain(nodes)
                .build();
    }

    /** 汇总可见回复和真人点名，并独立检查包含软删的主动回复历史。 */
    @Override
    public BotPostContextVO getPostContext(Long postId) {
        ContentDetailSnapshot post = contentQueryService.getVisibleContentDetailSnapshot(postId);
        if (post == null || !Integer.valueOf(1).equals(post.auditStatus())) {
            throw new CommentFailedException("帖子不存在或不可见");
        }

        Long botUserId = quantabotProperties.getBotUserId();
        List<ContentComment> comments = commentMapper.selectBotVisibleCommentsForPost(postId, post.contentType());
        long botReplies = 0;
        long humanReplies = 0;
        boolean hasMention = false;
        for (ContentComment comment : comments) {
            if (Objects.equals(comment.getUserId(), botUserId)) {
                botReplies++;
            } else {
                humanReplies++;
                hasMention |= BotMentionDetector.isBotMentioned(comment.getContent(),
                        quantabotProperties.getBotNickname(), comment.getReplyUserId(), botUserId);
            }
        }
        if (Integer.valueOf(2).equals(post.contentType())) {
            for (AnswerVO answer : answerQueryService.getAnswersByQuestionId(postId)) {
                if (Objects.equals(answer.getUserId(), botUserId)) {
                    botReplies++;
                } else {
                    humanReplies++;
                }
            }
        }

        boolean botEverReplied = commentMapper.countBotRootCommentsByContentId(postId, botUserId) > 0
                || answerQueryService.countBotAnswersByQuestionId(postId, botUserId) > 0;
        BotPostVO postView = BotPostVO.builder()
                .postId(post.contentId())
                .userId(post.publishUserId())
                .title(post.title())
                .content(post.content())
                .images(post.images())
                .contentType(post.contentType())
                .createTime(post.createTime() == null ? "" : DATE_TIME_FORMATTER.format(post.createTime()))
                .build();
        return new BotPostContextVO(postView, humanReplies, botReplies, hasMention, botEverReplied);
    }

    private BotCommentChainVO.Answer loadAnswer(ContentComment trigger) {
        Long answerId = normalizeParentId(trigger.getAnswerId());
        if (answerId == null) {
            return null;
        }
        AnswerSnapshotVO answer = answerQueryService.getAnswerSnapshot(answerId);
        if (answer == null || !answerId.equals(answer.getAnswerId())
                || !Objects.equals(trigger.getContentId(), answer.getQuestionId())
                || !visible(answer.getAuditStatus(), answer.getIsDeleted())) {
            throw new CommentFailedException("回答不存在或不可见");
        }
        return new BotCommentChainVO.Answer(answerId, answer.getQuestionId(),
                answer.getUserId(), answer.getContent());
    }

    private List<ContentComment> loadAncestors(ContentComment trigger) {
        Long anchorId = replyTarget(trigger);
        if (anchorId == null) {
            return List.of();
        }
        String key = ANCESTOR_KEY_PREFIX + anchorId;
        List<Long> cachedIds = readAncestorCache(key, anchorId, trigger.getCommentId());
        if (!cachedIds.isEmpty()) {
            List<ContentComment> cached = loadCachedPath(trigger, cachedIds);
            if (cached != null) {
                log.debug("bot comment ancestors commentId={} ancestorQueries=1 cache=hit",
                        trigger.getCommentId());
                return cached;
            }
        }

        List<ContentComment> rows = new ArrayList<>();
        Set<Long> visited = new HashSet<>();
        visited.add(trigger.getCommentId());
        Long nextId = anchorId;
        int queries = cachedIds.isEmpty() ? 0 : 1;
        while (nextId != null && rows.size() < MAX_ANCESTORS && visited.add(nextId)) {
            ContentComment row = commentMapper.selectVisibleById(nextId);
            queries++;
            if (!belongsToBranch(trigger, row)) {
                break;
            }
            rows.add(row);
            nextId = replyTarget(row);
        }
        if (nextId == null || (rows.size() == MAX_ANCESTORS && !visited.contains(nextId))) {
            writeAncestorCache(key, rows);
        }
        log.debug("bot comment ancestors commentId={} ancestorQueries={} cache=miss",
                trigger.getCommentId(), queries);
        return rows;
    }

    /** 空列表表示锚点已不可见，null 表示路径变化，需要按照实际回复关系重新读取。 */
    private List<ContentComment> loadCachedPath(ContentComment trigger, List<Long> ids) {
        Map<Long, ContentComment> byId = commentMapper.selectVisibleByIds(ids).stream()
                .collect(Collectors.toMap(ContentComment::getCommentId, Function.identity()));
        List<ContentComment> rows = new ArrayList<>();
        Long expected = replyTarget(trigger);
        for (Long id : ids) {
            if (!id.equals(expected)) {
                return null;
            }
            ContentComment row = byId.get(id);
            if (!belongsToBranch(trigger, row)) {
                return rows;
            }
            rows.add(row);
            expected = replyTarget(row);
        }
        return expected == null || ids.size() == MAX_ANCESTORS ? rows : null;
    }

    private List<Long> readAncestorCache(String key, Long anchorId, Long triggerId) {
        try {
            String raw = redis.opsForValue().get(key);
            if (raw == null || raw.length() > MAX_ANCESTORS * 21 + 2) {
                return List.of();
            }
            JsonNode array = objectMapper.readTree(raw);
            if (array == null || !array.isArray() || array.isEmpty() || array.size() > MAX_ANCESTORS) {
                return List.of();
            }
            List<Long> ids = new ArrayList<>();
            Set<Long> seen = new HashSet<>();
            seen.add(triggerId);
            for (JsonNode item : array) {
                if (!item.isIntegralNumber() || !item.canConvertToLong()
                        || item.longValue() <= 0 || !seen.add(item.longValue())) {
                    return List.of();
                }
                ids.add(item.longValue());
            }
            return anchorId.equals(ids.get(0)) ? ids : List.of();
        } catch (DataAccessException | JsonProcessingException exc) {
            log.debug("bot comment ancestor cache read failed key={} type={}", key,
                    exc.getClass().getSimpleName());
            return List.of();
        }
    }

    private void writeAncestorCache(String key, List<ContentComment> rows) {
        try {
            String ids = objectMapper.writeValueAsString(
                    rows.stream().map(ContentComment::getCommentId).toList());
            redis.opsForValue().set(key, ids, ANCESTOR_TTL);
        } catch (DataAccessException | JsonProcessingException exc) {
            log.debug("bot comment ancestor cache write failed key={} type={}", key,
                    exc.getClass().getSimpleName());
        }
    }

    private Long replyTarget(ContentComment row) {
        Long direct = normalizeParentId(row.getReplyCommentId());
        return direct != null ? direct : normalizeParentId(row.getParentId());
    }

    private boolean belongsToBranch(ContentComment trigger, ContentComment row) {
        return row != null && Objects.equals(trigger.getContentId(), row.getContentId())
                && Objects.equals(normalizeParentId(trigger.getAnswerId()), normalizeParentId(row.getAnswerId()));
    }

    private boolean visible(Integer auditStatus, Integer isDeleted) {
        return Integer.valueOf(1).equals(auditStatus) && Integer.valueOf(0).equals(isDeleted);
    }

    /**
     * 查询某用户在某帖子下的全部可见评论，时间正序分页——即 bot 视角的"这个人在该帖子下说过什么"。
     *
     * <p>【参数钳制】页码最小 1，页大小钳在 [1, 200]；total 用同口径 count 单独查
     * （countBotHistory），列表与总数两条 SQL，不为拿总数多拉数据。</p>
     */
    // 评论历史口，获取评论历史（包含所有回复）
    @Override
    public BotCommentHistoryVO getHistory(Long userId, Long postId, int pageNum, int pageSize) {
        int normalizedPage = Math.max(pageNum, 1);//
        int normalizedSize = Math.min(Math.max(pageSize, 1), MAX_PAGE_SIZE);// 分页大小
        long total = commentMapper.countBotHistory(userId, postId);// 总评论数
        List<ContentComment> rows = commentMapper.selectBotHistory(
                userId, postId, (normalizedPage - 1) * normalizedSize, normalizedSize);
        return BotCommentHistoryVO.builder().list(toNodes(rows)).total(total).build();
    }

    /**
     * 查询帖子下全部可见评论（一楼 + 回复混排的"楼层流"），按时间正/倒序分页。
     *
     * <p>【与用户侧差异】不区分层级、不组装树——bot 只需要按时间线读完整上下文；
     * sortType 字符串为 "desc" 走倒序，其余任何值（含默认 asc）都走正序。</p>
     */
    // 评论树口，获取评论树（包含所有回复）
    @Override
    public BotCommentTreeVO getTree(Long postId, int pageNum, int pageSize, String sortType) {
        int normalizedPage = Math.max(pageNum, 1);
        int normalizedSize = Math.min(Math.max(pageSize, 1), MAX_PAGE_SIZE);
        long total = commentMapper.countBotFloors(postId);
        List<ContentComment> rows = "desc".equals(sortType)
                ? commentMapper.selectBotFloorsDesc(
                        postId, (normalizedPage - 1) * normalizedSize, normalizedSize)
                : commentMapper.selectBotFloorsAsc(
                        postId, (normalizedPage - 1) * normalizedSize, normalizedSize);
        return BotCommentTreeVO.builder().total(total).list(toNodes(rows)).build();
    }

    // 组装 bot 节点：createTime 为空时输出空串，保证 VO 字段形态稳定
    private List<BotCommentNodeVO> toNodes(List<ContentComment> rows) {
        Map<Long, List<String>> imagesByCommentId = loadImages(rows);
        return rows.stream()
                .map(comment -> BotCommentNodeVO.builder()
                        .commentId(comment.getCommentId())
                        .parentId(normalizeParentId(comment.getParentId()))
                        .replyCommentId(comment.getReplyCommentId())
                        .userId(comment.getUserId())
                        .content(comment.getContent())
                        .images(imagesByCommentId.getOrDefault(comment.getCommentId(), List.of()))
                        .createTime(comment.getCreateTime() == null
                                ? ""
                                : DATE_TIME_FORMATTER.format(comment.getCreateTime()))
                        .build())
                .toList();
    }

    // 一次 IN 查询把本页所有评论的图片查回并按 commentId 分组——防每条评论查一次图片表的 N+1
    private Map<Long, List<String>> loadImages(List<ContentComment> rows) {
        if (rows.isEmpty()) {
            return Map.of();
        }
        List<Long> commentIds = rows.stream().map(ContentComment::getCommentId).toList();
        List<CommentImage> images = commentMapper.selectImagesByCommentIds(commentIds);
        return images.stream().collect(Collectors.groupingBy(
                CommentImage::getCommentId,
                Collectors.mapping(CommentImage::getImageUrl, Collectors.toList())));
    }

    // 根评论的 parentId 统一输出 null（0 也视为根），bot 侧只需判断"有没有父节点"
    private Long normalizeParentId(Long parentId) {
        return parentId == null || parentId == 0L ? null : parentId;
    }
}
