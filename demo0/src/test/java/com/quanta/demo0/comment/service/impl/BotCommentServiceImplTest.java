package com.quanta.demo0.comment.service.impl;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.quanta.demo0.answer.service.AnswerQueryService;
import com.quanta.demo0.answer.vo.AnswerSnapshotVO;
import com.quanta.demo0.comment.vo.BotCommentChainVO;
import org.springframework.data.redis.RedisConnectionFailureException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import com.quanta.demo0.comment.vo.BotCommentHistoryVO;
import com.quanta.demo0.comment.vo.BotCommentTreeVO;
import com.quanta.demo0.comment.entity.CommentImage;
import com.quanta.demo0.content.vo.ContentDetailSnapshot;
import com.quanta.demo0.comment.entity.ContentComment;
import com.quanta.demo0.comment.exception.CommentFailedException;
import com.quanta.demo0.comment.mapper.CommentMapper;
import com.quanta.demo0.content.service.ContentQueryService;
import com.quanta.demo0.comment.service.impl.BotCommentServiceImpl;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.Spy;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.LocalDateTime;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.when;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.verifyNoMoreInteractions;

/**
 * bot 只读三接口单元测试（C-2）：回复链遍历、parentId 归一、图片空数组与分页。
 */
@ExtendWith(MockitoExtension.class)
class BotCommentServiceImplTest {

    @Mock
    private CommentMapper commentMapper;

    @Mock
    private ContentQueryService contentQueryService;

    @Mock
    private AnswerQueryService answerQueryService;

    @Mock
    private StringRedisTemplate redis;

    @Mock
    private ValueOperations<String, String> cache;

    @Spy
    private ObjectMapper mapper = new ObjectMapper();

    @InjectMocks
    private BotCommentServiceImpl botCommentService;

    private static ContentComment comment(Long id, Long parentId, Long userId, String content) {
        return ContentComment.builder()
                .commentId(id)
                .contentId(9001L)
                .parentId(parentId)
                .replyCommentId(null)
                .replyUserId(null)
                .userId(userId)
                .content(content)
                .auditStatus(1)
                .isDeleted(0)
                .createTime(LocalDateTime.of(2026, 9, 18, 10, 0).plusMinutes(id))
                .build();
    }

    @Test
    void chainFollowsDirectReplyThenFallsBackToFloorInTimeOrder() {
        when(redis.opsForValue()).thenReturn(cache);
        ContentComment trigger = comment(9103L, 9101L, 42L, "@框框 选课求指点");
        trigger.setReplyCommentId(9102L);
        ContentComment middle = comment(9102L, 9101L, 7L, "同问");
        ContentComment top = comment(9101L, 0L, 7L, "求助选课");
        when(commentMapper.selectVisibleById(9103L)).thenReturn(trigger);
        when(commentMapper.selectVisibleById(9102L)).thenReturn(middle);
        when(commentMapper.selectVisibleById(9101L)).thenReturn(top);
        when(contentQueryService.getVisibleContentDetailSnapshot(9001L)).thenReturn(new ContentDetailSnapshot(
                9001L,
                1,
                "选课帖",
                "主楼内容",
                7L,
                1,
                null,
                0,
                0,
                0,
                List.of()));
        when(commentMapper.selectImagesByCommentIds(anyList())).thenReturn(List.of(
                CommentImage.builder().commentId(9103L).imageUrl("https://img/1.png").build()));

        BotCommentChainVO result = botCommentService.getChain(9103L);

        assertThat(result.getPost().getPostId()).isEqualTo(9001L);
        assertThat(result.getPost().getUserId()).isEqualTo(7L);
        assertThat(result.getPost().getTitle()).isEqualTo("选课帖");
        assertThat(result.getChain()).extracting("commentId")
                .containsExactly(9101L, 9102L, 9103L);
        assertThat(result.getChain().get(0).getParentId()).isNull();
        assertThat(result.getChain().get(2).getImages()).containsExactly("https://img/1.png");
        assertThat(result.getChain().get(0).getImages()).isNotNull().isEmpty();
    }

    @Test
    void rootCommentIncludesOnlyTheVisibleAnswerItBelongsTo() {
        ContentComment trigger = comment(9200L, null, 42L, "@框框 第二步具体怎么做");
        trigger.setAnswerId(21L);
        when(commentMapper.selectVisibleById(9200L)).thenReturn(trigger);
        when(contentQueryService.getVisibleContentDetailSnapshot(9001L)).thenReturn(visiblePost());
        AnswerSnapshotVO answer = AnswerSnapshotVO.builder()
                .answerId(21L).questionId(9001L).userId(8L).content("A 的第二步")
                .isAccepted(0).auditStatus(1).isDeleted(0).build();
        when(answerQueryService.getAnswerSnapshot(21L)).thenReturn(answer);

        var response = new ObjectMapper().valueToTree(botCommentService.getChain(9200L));
        assertThat(response.path("answer").path("content").asText()).isEqualTo("A 的第二步");
        verify(answerQueryService).getAnswerSnapshot(21L);
        verifyNoMoreInteractions(answerQueryService);
        verifyNoInteractions(redis);

        answer.setAuditStatus(2);
        assertThatThrownBy(() -> botCommentService.getChain(9200L))
                .isInstanceOf(CommentFailedException.class);
        answer.setAuditStatus(1);
        answer.setIsDeleted(1);
        assertThatThrownBy(() -> botCommentService.getChain(9200L))
                .isInstanceOf(CommentFailedException.class);
        answer.setIsDeleted(0);
        answer.setQuestionId(9002L);
        assertThatThrownBy(() -> botCommentService.getChain(9200L))
                .isInstanceOf(CommentFailedException.class);
    }

    @Test
    void fillsReusablePathFromAnchorToRoot() {
        when(contentQueryService.getVisibleContentDetailSnapshot(9001L)).thenReturn(visiblePost());
        when(commentMapper.selectVisibleById(9L)).thenReturn(comment(9L, 8L, 42L, "trigger"));
        for (long id = 1; id <= 8; id++) {
            when(commentMapper.selectVisibleById(id)).thenReturn(comment(id, id - 1, 8L, "C" + id));
        }
        when(redis.opsForValue()).thenReturn(cache);

        assertThat(botCommentService.getChain(9L).getChain()).extracting("commentId")
                .containsExactly(1L, 2L, 3L, 4L, 5L, 6L, 7L, 8L, 9L);
        verify(cache).set("quantabot:comment-ancestors:v1:8", "[8,7,6,5,4,3,2,1]",
                java.time.Duration.ofMinutes(15));
        List<Long> ids = List.of(8L, 7L, 6L, 5L, 4L, 3L, 2L, 1L);
        when(cache.get("quantabot:comment-ancestors:v1:8")).thenReturn("[8,7,6,5,4,3,2,1]");
        when(commentMapper.selectVisibleById(10L)).thenReturn(comment(10L, 8L, 43L, "second"));
        when(commentMapper.selectVisibleByIds(ids)).thenReturn(ids.stream()
                .map(id -> comment(id, id - 1, 8L, "最新 C" + id)).toList());

        assertThat(botCommentService.getChain(10L).getChain()).extracting("commentId")
                .containsExactly(1L, 2L, 3L, 4L, 5L, 6L, 7L, 8L, 10L);
        for (long id = 1; id <= 8; id++) {
            verify(commentMapper).selectVisibleById(id);
        }
        verify(commentMapper).selectVisibleByIds(ids);

        when(commentMapper.selectVisibleByIds(ids)).thenReturn(ids.stream()
                .filter(id -> id != 5L)
                .map(id -> comment(id, id - 1, 8L, "最新 C" + id)).toList());
        assertThat(botCommentService.getChain(10L).getChain()).extracting("commentId")
                .containsExactly(6L, 7L, 8L, 10L);
    }

    @Test
    void redisReadAndWriteFailureStillReturnsCurrentVisibleRows() {
        String key = "quantabot:comment-ancestors:v1:8";
        stubTwoLevelChain();
        when(cache.get(key)).thenThrow(new RedisConnectionFailureException("read unavailable"));
        doThrow(new RedisConnectionFailureException("write unavailable"))
                .when(cache).set(key, "[8,7]", java.time.Duration.ofMinutes(15));

        assertThat(botCommentService.getChain(9L).getChain()).extracting("commentId")
                .containsExactly(7L, 8L, 9L);
        verify(commentMapper, never()).selectVisibleByIds(any());
    }

    @Test
    void malformedCacheFallsBackToCurrentParents() {
        stubTwoLevelChain();
        when(cache.get("quantabot:comment-ancestors:v1:8")).thenReturn("[8,8,7]");

        assertThat(botCommentService.getChain(9L).getChain()).extracting("commentId")
                .containsExactly(7L, 8L, 9L);
        verify(commentMapper, never()).selectVisibleByIds(any());
    }

    @Test
    void cachedPathThatNoLongerMatchesFreshReplyIsWalkedAgain() {
        stubTwoLevelChain();
        when(cache.get("quantabot:comment-ancestors:v1:8")).thenReturn("[8,6]");
        when(commentMapper.selectVisibleByIds(List.of(8L, 6L)))
                .thenReturn(List.of(comment(8L, 7L, 8L, "current parent"), comment(6L, 0L, 8L, "old")));

        assertThat(botCommentService.getChain(9L).getChain()).extracting("commentId")
                .containsExactly(7L, 8L, 9L);
        verify(cache).set("quantabot:comment-ancestors:v1:8", "[8,7]", java.time.Duration.ofMinutes(15));
    }

    private void stubTwoLevelChain() {
        when(contentQueryService.getVisibleContentDetailSnapshot(9001L)).thenReturn(visiblePost());
        when(commentMapper.selectVisibleById(9L)).thenReturn(comment(9L, 8L, 42L, "trigger"));
        when(commentMapper.selectVisibleById(8L)).thenReturn(comment(8L, 7L, 8L, "reply"));
        when(commentMapper.selectVisibleById(7L)).thenReturn(comment(7L, 0L, 8L, "root"));
        when(redis.opsForValue()).thenReturn(cache);
    }

    private ContentDetailSnapshot visiblePost() {
        return new ContentDetailSnapshot(9001L, 1, "主帖标题", "主帖正文", 7L, 1, null, 0, 0, 0, List.of());
    }

    @Test
    void chainRejectsInvisibleTriggerComment() {
        when(commentMapper.selectVisibleById(999L)).thenReturn(null);

        assertThatThrownBy(() -> botCommentService.getChain(999L))
                .isInstanceOf(CommentFailedException.class)
                .hasMessageContaining("评论不存在");
    }

    @Test
    void historyReturnsPageWithTotalAndNonNullImages() {
        when(commentMapper.countBotHistory(10000L, 9001L)).thenReturn(3L);
        when(commentMapper.selectBotHistory(anyLong(), anyLong(), anyInt(), anyInt()))
                .thenReturn(List.of(comment(9101L, null, 10000L, "bot 上一条")));
        when(commentMapper.selectImagesByCommentIds(anyList())).thenReturn(List.of());

        BotCommentHistoryVO result = botCommentService.getHistory(10000L, 9001L, 1, 50);

        assertThat(result.getTotal()).isEqualTo(3L);
        assertThat(result.getList()).hasSize(1);
        assertThat(result.getList().get(0).getUserId()).isEqualTo(10000L);
        assertThat(result.getList().get(0).getImages()).isNotNull().isEmpty();
    }

    @Test
    void treeReturnsTopLevelAndNestedCommentsInAscendingOrder() {
        when(commentMapper.countBotFloors(9001L)).thenReturn(2L);
        when(commentMapper.selectBotFloorsAsc(anyLong(), anyInt(), anyInt()))
                .thenReturn(List.of(
                        comment(9101L, null, 7L, "一级"),
                        comment(9102L, 9101L, 8L, "楼中楼")));
        when(commentMapper.selectImagesByCommentIds(anyList())).thenReturn(List.of());

        BotCommentTreeVO result = botCommentService.getTree(9001L, 1, 50, "asc");

        assertThat(result.getTotal()).isEqualTo(2L);
        assertThat(result.getList()).extracting("commentId").containsExactly(9101L, 9102L);
        assertThat(result.getList().get(1).getParentId()).isEqualTo(9101L);
    }

    @Test
    void treeUsesDescendingQueryAndNormalizesUnknownSortToAscending() {
        when(commentMapper.countBotFloors(9001L)).thenReturn(0L);
        when(commentMapper.selectBotFloorsDesc(anyLong(), anyInt(), anyInt()))
                .thenReturn(List.of());

        assertThat(botCommentService.getTree(9001L, 1, 50, "desc").getList()).isEmpty();

        when(commentMapper.selectBotFloorsAsc(anyLong(), anyInt(), anyInt()))
                .thenReturn(List.of());
        assertThat(botCommentService.getTree(9001L, 1, 50, "weird").getList()).isEmpty();
    }
}
