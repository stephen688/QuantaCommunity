package com.quanta.demo0.answer.service.impl;

import com.quanta.demo0.answer.dto.AnswerDTO;
import com.quanta.demo0.answer.entity.QuestionAnswer;
import com.quanta.demo0.answer.mapper.QuestionMapper;
import com.quanta.demo0.content.exception.ContentFailedException;
import com.quanta.demo0.content.service.ContentQueryService;
import com.quanta.demo0.content.vo.ContentSnapshotVO;
import com.quanta.demo0.moderation.properties.AliyunModerationProperties;
import com.quanta.demo0.moderation.utils.SensitiveWordChecker;
import com.quanta.demo0.platform.security.context.BaseContext;
import com.quanta.demo0.platform.security.properties.QuantabotProperties;
import com.quanta.demo0.user.service.UserQueryService;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.locks.ReentrantLock;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/** 回答域的 Bot 发答和采纳保护回归测试。 */
@ExtendWith(MockitoExtension.class)
class AnswerCommandServiceImplBotGuardTest {
    private static final long BOT_ID = 10000L;
    private static final long POST_ID = 11L;

    @Mock private QuestionMapper questionMapper;
    @Mock private ContentQueryService contentQueryService;
    @Mock private SensitiveWordChecker sensitiveWordChecker;
    @Mock private AliyunModerationProperties moderationProperties;
    @Mock private UserQueryService userQueryService;
    @InjectMocks private AnswerCommandServiceImpl service;

    @AfterEach
    void clearPrincipal() {
        BaseContext.removeCurrentId();
        SecurityContextHolder.clearContext();
    }

    @Test
    void rejectsAcceptanceWithMissingBotConfigurationBeforeAnIdempotentReturn() {
        BaseContext.setCurrentId(3L);
        QuestionAnswer answer = QuestionAnswer.builder()
                .answerId(7L).userId(8L).questionId(11L).auditStatus(1).isAccepted(1).build();
        when(questionMapper.selectById(7L)).thenReturn(answer);
        when(contentQueryService.lockContentSnapshot(11L)).thenReturn(ContentSnapshotVO.builder()
                .contentId(11L).publishUserId(3L).build());

        assertThatThrownBy(() -> service.acceptAnswer(7L))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("QuantaBot 配置缺失");
        verify(questionMapper, never()).clearAcceptedAnswer(11L);
    }

    @Test
    void botAnswerCannotReplaceAnExistingAcceptedAnswerOrBeAcceptedAgain() {
        useBotConfiguration();
        BaseContext.setCurrentId(3L);
        QuestionAnswer botAnswer = QuestionAnswer.builder()
                .answerId(7L).userId(BOT_ID).questionId(POST_ID).auditStatus(1).isAccepted(0).build();
        when(questionMapper.selectById(7L)).thenReturn(botAnswer);
        when(contentQueryService.lockContentSnapshot(POST_ID)).thenReturn(ContentSnapshotVO.builder()
                .contentId(POST_ID).publishUserId(3L).build());

        for (int alreadyAccepted : List.of(0, 1)) {
            botAnswer.setIsAccepted(alreadyAccepted);
            assertThatThrownBy(() -> service.acceptAnswer(7L))
                    .isInstanceOf(ContentFailedException.class).hasMessage("AI 回答不可被采纳为最佳回答");
        }
        verify(questionMapper, never()).clearAcceptedAnswer(POST_ID);
        verify(questionMapper, never()).acceptAnswer(7L);
        verify(questionMapper, never()).selectAnswerByQuestionId(POST_ID);
    }

    @Test
    void mismatchedBotRoleStopsBeforeLockOrInsert() {
        useBotConfiguration();
        installBot(8L);

        assertThatThrownBy(() -> service.publishAnswer(answer()))
                .isInstanceOf(AccessDeniedException.class);
        verifyNoInteractions(contentQueryService, questionMapper);
    }

    @Test
    void concurrentBotAnswersReadLatestHistoryUnderTheQuestionLockBeforeInserting() throws Exception {
        useBotConfiguration();
        var lock = new ReentrantLock();
        var committedRows = new AtomicLong();
        var start = new CyclicBarrier(2);
        assertThat(AnswerCommandServiceImpl.class.getMethod("publishAnswer", AnswerDTO.class)
                .isAnnotationPresent(Transactional.class)).isTrue();
        when(contentQueryService.lockContentSnapshot(POST_ID)).thenAnswer(call -> {
            lock.lock();
            return ContentSnapshotVO.builder().contentId(POST_ID).contentType(2).auditStatus(1).build();
        });
        when(questionMapper.countBotAnswersByQuestionIdForUpdate(POST_ID, BOT_ID)).thenAnswer(call -> {
            assertThat(lock.isHeldByCurrentThread()).isTrue();
            return committedRows.get();
        });
        doAnswer(call -> {
            assertThat(lock.isHeldByCurrentThread()).isTrue();
            QuestionAnswer inserted = call.getArgument(0);
            inserted.setAnswerId(91L);
            committedRows.incrementAndGet();
            return null;
        }).when(questionMapper).insertAnswer(any(QuestionAnswer.class));

        var pool = Executors.newFixedThreadPool(2);
        try {
            var first = pool.submit(() -> publish(lock, start));
            var second = pool.submit(() -> publish(lock, start));
            assertThat(List.of(first.get(5, TimeUnit.SECONDS), second.get(5, TimeUnit.SECONDS)))
                    .containsExactlyInAnyOrder("inserted:91", "该帖子已由 AI 主动回复，禁止重复回复");
            assertThat(committedRows).hasValue(1);
            verify(contentQueryService, times(2)).lockContentSnapshot(POST_ID);
            verify(questionMapper).insertAnswer(any(QuestionAnswer.class));
        } finally {
            pool.shutdownNow();
        }
    }

    private String publish(ReentrantLock lock, CyclicBarrier start) throws Exception {
        installBot(BOT_ID);
        try {
            start.await(5, TimeUnit.SECONDS);
            return "inserted:" + service.publishAnswer(answer()).getAnswerId();
        } catch (ContentFailedException duplicate) {
            return duplicate.getMessage();
        } finally {
            if (lock.isHeldByCurrentThread()) {
                lock.unlock();
            }
            clearPrincipal();
        }
    }

    private void useBotConfiguration() {
        ReflectionTestUtils.setField(service, "quantabotProperties", new QuantabotProperties());
    }

    private AnswerDTO answer() {
        var body = new AnswerDTO();
        body.setQuestionId(POST_ID);
        body.setContent("请从教务系统提交。");
        return body;
    }

    private void installBot(long userId) {
        BaseContext.setCurrentId(userId);
        SecurityContextHolder.getContext().setAuthentication(
                new UsernamePasswordAuthenticationToken(userId, null, List.of(new SimpleGrantedAuthority("ROLE_BOT"))));
    }
}
