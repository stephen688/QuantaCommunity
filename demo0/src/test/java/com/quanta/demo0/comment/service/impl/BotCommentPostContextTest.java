package com.quanta.demo0.comment.service.impl;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.quanta.demo0.answer.service.AnswerQueryService;
import com.quanta.demo0.answer.vo.AnswerVO;
import com.quanta.demo0.comment.dto.CommentAddDTO;
import com.quanta.demo0.comment.entity.ContentComment;
import com.quanta.demo0.comment.exception.CommentFailedException;
import com.quanta.demo0.comment.mapper.CommentMapper;
import com.quanta.demo0.comment.mq.producer.CommentEventProducer;
import com.quanta.demo0.comment.policy.CommentZonePolicy;
import com.quanta.demo0.content.exception.ContentFailedException;
import com.quanta.demo0.content.service.ContentQueryService;
import com.quanta.demo0.content.vo.ContentDetailSnapshot;
import com.quanta.demo0.content.vo.ContentSnapshotVO;
import com.quanta.demo0.feed.mq.producer.FeedEventProducer;
import com.quanta.demo0.moderation.properties.AliyunModerationProperties;
import com.quanta.demo0.moderation.utils.SensitiveWordChecker;
import com.quanta.demo0.platform.security.context.BaseContext;
import com.quanta.demo0.platform.security.properties.QuantabotProperties;
import org.apache.ibatis.builder.xml.XMLMapperBuilder;
import org.apache.ibatis.session.Configuration;
import org.junit.jupiter.api.Test;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.locks.ReentrantLock;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/** 评论域的新帖现场统计、可见评论和主动评论写入保护测试。 */
class BotCommentPostContextTest {
    private static final long POST_ID = 20L;
    private static final long BOT_ID = 10000L;

    private final CommentMapper comments = mock(CommentMapper.class);
    private final ContentQueryService contents = mock(ContentQueryService.class);
    private final AnswerQueryService answers = mock(AnswerQueryService.class);
    private final QuantabotProperties properties = new QuantabotProperties();
    private final BotCommentServiceImpl service =
            new BotCommentServiceImpl(comments, contents, answers, null, new ObjectMapper(), properties);

    @Test
    void countsProfessionalAnswersAndCommentsButIgnoresMentionsFromBot() {
        when(contents.getVisibleContentDetailSnapshot(POST_ID)).thenReturn(snapshot(2, BOT_ID));
        when(answers.getAnswersByQuestionId(POST_ID)).thenReturn(List.of(
                AnswerVO.builder().userId(7L).build(), AnswerVO.builder().userId(BOT_ID).build()));
        when(comments.selectBotVisibleCommentsForPost(POST_ID, 2)).thenReturn(List.of(
                comment(7L, "真人回复"), comment(BOT_ID, "@框框 Bot 自己回复")));
        when(answers.countBotAnswersByQuestionId(POST_ID, BOT_ID)).thenReturn(1L);

        var context = service.getPostContext(POST_ID);

        assertThat(context.post().getUserId()).isEqualTo(BOT_ID);
        assertThat(context.post().getContentType()).isEqualTo(2);
        assertThat(context.post().getCreateTime()).isEqualTo("2026-11-30 10:00:00");
        assertThat(context.post().getImages()).containsExactly("https://example.test/p.jpg");
        assertThat(context.humanReplyCount()).isEqualTo(2);
        assertThat(context.botReplyCount()).isEqualTo(2);
        assertThat(context.hasMentionComment()).isFalse();
        assertThat(context.botEverReplied()).isTrue();

        when(comments.selectBotVisibleCommentsForPost(POST_ID, 2)).thenReturn(List.of(comment(7L, "@框框 你好")));
        assertThat(service.getPostContext(POST_ID).hasMentionComment()).isTrue();
    }

    @Test
    void deletedBotRootCommentMarksHistoryButIsNotACurrentReply() {
        when(contents.getVisibleContentDetailSnapshot(POST_ID)).thenReturn(snapshot(1, 7L));
        when(comments.countBotRootCommentsByContentId(POST_ID, BOT_ID)).thenReturn(1L);

        var context = service.getPostContext(POST_ID);

        assertThat(context.botReplyCount()).isZero();
        assertThat(context.humanReplyCount()).isZero();
        assertThat(context.botEverReplied()).isTrue();
        verifyNoInteractions(answers);
    }

    @Test
    void invisiblePostStopsBeforeReadingReplies() {
        assertThatThrownBy(() -> service.getPostContext(POST_ID))
                .isInstanceOf(CommentFailedException.class).hasMessageContaining("不可见");
        verifyNoInteractions(comments, answers);
    }

    @Test
    void sqlFiltersHiddenAnswerMentionsAndIncludesSoftDeletedBotHistory() throws Exception {
        var configuration = new Configuration();
        String resource = "mapper/comment/CommentMapper.xml";
        try (var input = getClass().getClassLoader().getResourceAsStream(resource)) {
            new XMLMapperBuilder(input, configuration, resource, configuration.getSqlFragments()).parse();
        }
        String namespace = CommentMapper.class.getName() + ".";
        var visible = configuration.getMappedStatement(namespace + "selectBotVisibleCommentsForPost");
        assertThat(visible.getBoundSql(Map.of("contentType", 2, "postId", POST_ID)).getSql().replaceAll("\\s+", " "))
                .contains("INNER JOIN tb_question_answer a ON a.answer_id = c.answer_id")
                .contains("a.question_id = c.content_id AND a.is_deleted = 0 AND a.audit_status = 1")
                .contains("c.content_id = ? AND c.is_deleted = 0 AND c.audit_status = 1");
        assertThat(visible.getBoundSql(Map.of("contentType", 1, "postId", POST_ID)).getSql())
                .doesNotContain("JOIN tb_question_answer");
        var params = Map.of("contentId", POST_ID, "botUserId", BOT_ID);
        var history = configuration.getMappedStatement(namespace + "countBotRootCommentsByContentId");
        var current = configuration.getMappedStatement(namespace + "countBotRootCommentsByContentIdForUpdate");
        assertThat(history.getBoundSql(params).getSql().replaceAll("\\s+", " "))
                .contains("parent_id IS NULL AND answer_id IS NULL")
                .doesNotContain("is_deleted", "FOR UPDATE");
        assertThat(current.getBoundSql(params).getSql().replaceAll("\\s+", " "))
                .contains("parent_id IS NULL AND answer_id IS NULL", "FOR UPDATE")
                .doesNotContain("is_deleted");
    }

    @Test
    void botRoleOnWrongAccountCannotWriteComment() {
        installBot(8L);
        try {
            assertThatThrownBy(() -> commands().sendComment(reply())).isInstanceOf(AccessDeniedException.class);
            verifyNoInteractions(contents, comments);
        } finally {
            clearIdentity();
        }
    }

    @Test
    void twoConcurrentRootCommentsOnlyInsertOnceUnderThePostLock() throws Exception {
        var writer = commands();
        var postLock = new ReentrantLock();
        var committedRows = new AtomicLong();
        var start = new CyclicBarrier(2);
        assertThat(CommentCommandServiceImpl.class.getMethod("sendComment", CommentAddDTO.class)
                .isAnnotationPresent(Transactional.class)).isTrue();
        when(contents.lockContentSnapshot(POST_ID)).thenAnswer(call -> {
            postLock.lock();
            return ContentSnapshotVO.builder().contentId(POST_ID).contentType(1).auditStatus(1).build();
        });
        when(comments.countBotRootCommentsByContentIdForUpdate(POST_ID, BOT_ID)).thenAnswer(call -> {
            assertThat(postLock.isHeldByCurrentThread()).isTrue();
            return committedRows.get();
        });
        doAnswer(call -> {
            assertThat(postLock.isHeldByCurrentThread()).isTrue();
            ContentComment inserted = call.getArgument(0);
            inserted.setCommentId(91L);
            committedRows.incrementAndGet();
            return null;
        }).when(comments).insert(any(ContentComment.class));

        var pool = Executors.newFixedThreadPool(2);
        try {
            var first = pool.submit(() -> submit(writer, postLock, start));
            var second = pool.submit(() -> submit(writer, postLock, start));
            assertThat(List.of(first.get(5, TimeUnit.SECONDS), second.get(5, TimeUnit.SECONDS)))
                    .containsExactlyInAnyOrder("inserted:91", "该帖子已由 AI 主动回复，禁止重复回复");
            assertThat(committedRows).hasValue(1);
            verify(contents, times(2)).lockContentSnapshot(POST_ID);
            verify(comments).insert(any(ContentComment.class));
        } finally {
            pool.shutdownNow();
        }
    }

    private String submit(CommentCommandServiceImpl writer, ReentrantLock postLock, CyclicBarrier start)
            throws Exception {
        installBot(BOT_ID);
        try {
            start.await(5, TimeUnit.SECONDS);
            return "inserted:" + writer.sendComment(reply());
        } catch (ContentFailedException duplicate) {
            return duplicate.getMessage();
        } finally {
            if (postLock.isHeldByCurrentThread()) {
                postLock.unlock();
            }
            clearIdentity();
        }
    }

    private CommentCommandServiceImpl commands() {
        return new CommentCommandServiceImpl(comments, contents, answers, null,
                mock(SensitiveWordChecker.class), new CommentZonePolicy(), new AliyunModerationProperties(),
                properties, null, mock(FeedEventProducer.class), null, mock(CommentEventProducer.class), null,
                null, null);
    }

    private ContentDetailSnapshot snapshot(int contentType, long author) {
        return new ContentDetailSnapshot(POST_ID, contentType, "新帖", "原文 @框框", author, 1,
                LocalDateTime.of(2026, 11, 30, 10, 0), 0, 0, 0, List.of("https://example.test/p.jpg"));
    }

    private ContentComment comment(long user, String body) {
        return ContentComment.builder().userId(user).content(body).build();
    }

    private CommentAddDTO reply() {
        var reply = new CommentAddDTO();
        reply.setContentId(POST_ID);
        reply.setContent("打开教务系统提交申请。");
        return reply;
    }

    private void installBot(long userId) {
        BaseContext.setCurrentId(userId);
        SecurityContextHolder.getContext().setAuthentication(
                new UsernamePasswordAuthenticationToken(userId, null, List.of(new SimpleGrantedAuthority("ROLE_BOT"))));
    }

    private void clearIdentity() {
        BaseContext.removeCurrentId();
        SecurityContextHolder.clearContext();
    }
}
