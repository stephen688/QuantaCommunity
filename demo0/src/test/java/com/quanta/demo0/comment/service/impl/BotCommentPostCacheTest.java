package com.quanta.demo0.comment.service.impl;

import com.quanta.demo0.answer.service.AnswerQueryService;
import com.quanta.demo0.comment.entity.ContentComment;
import com.quanta.demo0.comment.exception.CommentFailedException;
import com.quanta.demo0.comment.mapper.CommentMapper;
import com.quanta.demo0.comment.vo.BotCommentNodeVO;
import com.quanta.demo0.content.service.ContentQueryService;
import com.quanta.demo0.content.vo.BotPostVO;
import com.quanta.demo0.content.vo.ContentDetailSnapshot;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.redis.core.StringRedisTemplate;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.verifyNoMoreInteractions;
import static org.mockito.Mockito.when;

/**
 * 评论域 Bot 主帖摘要测试，覆盖公开缓存读模型、图片契约和不可见时的提前返回。
 */
@ExtendWith(MockitoExtension.class)
class BotCommentPostCacheTest {

    private static final Long POST_ID = 9001L;
    private static final Long TRIGGER_ID = 9103L;
    private static final Long POST_AUTHOR_ID = 7L;

    @Mock
    private CommentMapper commentMapper;
    @Mock
    private ContentQueryService contentQueryService;
    @Mock
    private AnswerQueryService answerQueryService;
    @Mock
    private StringRedisTemplate redis;
    @InjectMocks
    private BotCommentServiceImpl service;

    @Test
    void usesVisibleSnapshotAndPreservesPostFieldsAndOrderedImages() {
        List<String> images = List.of("https://example.test/first.png", "https://example.test/second.png");
        stubRootTrigger();
        when(contentQueryService.getVisibleContentDetailSnapshot(POST_ID)).thenReturn(post(1, images));

        var chain = service.getChain(TRIGGER_ID);

        BotPostVO post = chain.getPost();
        assertThat(post.getPostId()).isEqualTo(POST_ID);
        assertThat(post.getUserId()).isEqualTo(POST_AUTHOR_ID);
        assertThat(post.getTitle()).isEqualTo("主帖标题");
        assertThat(post.getContent()).isEqualTo("主帖正文");
        assertThat(post.getImages()).containsExactlyElementsOf(images);
        assertThat(chain.getChain()).extracting(BotCommentNodeVO::getCommentId).containsExactly(TRIGGER_ID);
        verifyCachedPostLookup();
    }

    @Test
    void returnsNonNullEmptyImagesForPostWithoutImages() {
        stubRootTrigger();
        when(contentQueryService.getVisibleContentDetailSnapshot(POST_ID)).thenReturn(post(1, null));

        assertThat(service.getChain(TRIGGER_ID).getPost().getImages()).isEmpty();
        verifyCachedPostLookup();
    }

    @Test
    void rejectsMissingVisiblePostBeforeLoadingAnswerOrAncestors() {
        assertInvisiblePost(null);
    }

    @ParameterizedTest
    @NullSource
    @ValueSource(ints = {0, 2})
    void rejectsPostWithUnapprovedSnapshotBeforeLoadingAnswerOrAncestors(Integer auditStatus) {
        assertInvisiblePost(post(auditStatus, List.of()));
    }

    private void assertInvisiblePost(ContentDetailSnapshot snapshot) {
        when(commentMapper.selectVisibleById(TRIGGER_ID)).thenReturn(ContentComment.builder()
                .commentId(TRIGGER_ID)
                .contentId(POST_ID)
                .replyCommentId(9102L)
                .answerId(21L)
                .build());
        when(contentQueryService.getVisibleContentDetailSnapshot(POST_ID)).thenReturn(snapshot);

        assertThatThrownBy(() -> service.getChain(TRIGGER_ID))
                .isInstanceOf(CommentFailedException.class)
                .hasMessage("帖子不存在或不可见");

        verifyCachedPostLookup();
        verify(commentMapper).selectVisibleById(TRIGGER_ID);
        verifyNoMoreInteractions(commentMapper);
        verifyNoInteractions(answerQueryService, redis);
    }

    private void stubRootTrigger() {
        when(commentMapper.selectVisibleById(TRIGGER_ID)).thenReturn(ContentComment.builder()
                .commentId(TRIGGER_ID)
                .contentId(POST_ID)
                .build());
        when(commentMapper.selectImagesByCommentIds(List.of(TRIGGER_ID))).thenReturn(List.of());
    }

    private void verifyCachedPostLookup() {
        verify(contentQueryService).getVisibleContentDetailSnapshot(POST_ID);
        verify(contentQueryService, never()).getContentSnapshot(any());
    }

    private static ContentDetailSnapshot post(Integer auditStatus, List<String> images) {
        return new ContentDetailSnapshot(POST_ID, 1, "主帖标题", "主帖正文",
                POST_AUTHOR_ID, auditStatus, null, 0, 0, 0, images);
    }
}
