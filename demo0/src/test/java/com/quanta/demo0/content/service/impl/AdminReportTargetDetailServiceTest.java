package com.quanta.demo0.content.service.impl;

import com.quanta.demo0.comment.entity.ContentComment;
import com.quanta.demo0.comment.mapper.CommentMapper;
import com.quanta.demo0.comment.service.impl.AdminCommentServiceImpl;
import com.quanta.demo0.content.entity.Content;
import com.quanta.demo0.content.entity.ContentImage;
import com.quanta.demo0.content.mapper.ContentMapper;
import com.quanta.demo0.comment.vo.AdminCommentDetailVO;
import com.quanta.demo0.content.vo.AdminContentDetailVO;
import com.quanta.demo0.moderation.service.AdminModerationService;
import com.quanta.demo0.moderation.vo.ModerationRecordVO;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.LocalDateTime;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * 管理端举报目标读取服务测试。
 *
 * <p>只覆盖管理读取的事实口径：待审/软删行可读、图片按目标 ID 返回，
 * 不触发用户端详情查询或任何治理副作用。</p>
 */
@ExtendWith(MockitoExtension.class)
class AdminReportTargetDetailServiceTest {

    @Mock
    private ContentMapper contentMapper;
    @Mock
    private CommentMapper commentMapper;
    @Mock
    private AdminModerationService adminModerationService;

    @InjectMocks
    private AdminContentServiceImpl contentService;
    @InjectMocks
    private AdminCommentServiceImpl commentService;

    @Test
    void contentDetailReadsPendingAndDeletedRowsWithoutUsingPublicSelect() {
        Content content = Content.builder()
                .contentId(31L)
                .contentType(2)
                .title("待审帖子")
                .content("原文")
                .publishUserId(24L)
                .auditStatus(0)
                .isDeleted(1)
                .createTime(LocalDateTime.of(2026, 10, 7, 10, 0))
                .updateTime(LocalDateTime.of(2026, 10, 7, 10, 1))
                .build();
        when(contentMapper.selectAdminDetailById(31L)).thenReturn(content);
        when(contentMapper.selectImagesBatchByContentIds(List.of(31L))).thenReturn(List.of(
                ContentImage.builder().contentId(31L).sort(0).imageUrl("https://img/31.jpg").build()));
        when(adminModerationService.getLatest("CONTENT", 31L)).thenReturn(
                ModerationRecordVO.builder().rejectReason("机审驳回原因").build());

        AdminContentDetailVO result = contentService.getAdminDetail(31L);

        assertThat(result.getContentId()).isEqualTo(31L);
        assertThat(result.getContent()).isEqualTo("原文");
        assertThat(result.getAuditStatus()).isEqualTo(0);
        assertThat(result.getIsDeleted()).isEqualTo(1);
        assertThat(result.getRejectReason()).isEqualTo("机审驳回原因");
        assertThat(result.getImageUrls()).containsExactly("https://img/31.jpg");
        verify(contentMapper).selectAdminDetailById(31L);
        verify(contentMapper, never()).selectById(31L);
    }

    @Test
    void commentDetailReadsPendingAndDeletedRowsWithoutUsingPublicSelect() {
        ContentComment comment = ContentComment.builder()
                .commentId(501L)
                .contentId(31L)
                .answerId(9L)
                .content("评论原文")
                .userId(24L)
                .auditStatus(2)
                .rejectReason("违规")
                .isDeleted(1)
                .createTime(LocalDateTime.of(2026, 10, 7, 10, 2))
                .updateTime(LocalDateTime.of(2026, 10, 7, 10, 3))
                .build();
        when(commentMapper.selectAdminDetailById(501L)).thenReturn(comment);
        when(commentMapper.selectAdminImagesByCommentId(501L)).thenReturn(List.of("https://img/501.jpg"));

        AdminCommentDetailVO result = commentService.getAdminDetail(501L);

        assertThat(result.getCommentId()).isEqualTo(501L);
        assertThat(result.getContentId()).isEqualTo(31L);
        assertThat(result.getAnswerId()).isEqualTo(9L);
        assertThat(result.getContent()).isEqualTo("评论原文");
        assertThat(result.getAuditStatus()).isEqualTo(2);
        assertThat(result.getIsDeleted()).isEqualTo(1);
        assertThat(result.getImageUrls()).containsExactly("https://img/501.jpg");
        verify(commentMapper).selectAdminDetailById(501L);
        verify(commentMapper).selectAdminImagesByCommentId(501L);
        verify(commentMapper, never()).selectById(501L);
    }
}
