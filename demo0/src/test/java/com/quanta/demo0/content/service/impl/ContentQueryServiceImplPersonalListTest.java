package com.quanta.demo0.content.service.impl;

import com.github.pagehelper.Page;
import com.quanta.demo0.content.entity.Content;
import com.quanta.demo0.content.entity.ContentImage;
import com.quanta.demo0.content.mapper.ContentMapper;
import com.quanta.demo0.content.vo.ContentVO;
import com.quanta.demo0.interaction.service.BrowseHistoryService;
import com.quanta.demo0.interaction.service.ContentInteractionService;
import com.quanta.demo0.platform.common.enums.AuditStatus;
import com.quanta.demo0.platform.common.result.PageVO;
import com.quanta.demo0.platform.security.context.BaseContext;
import com.quanta.demo0.user.service.UserQueryService;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

/** 个人列表与用户主页图片投影：只补展示字段，保留分页、审核和访问者状态。 */
class ContentQueryServiceImplPersonalListTest {
    private ContentMapper mapper;
    private BrowseHistoryService history;
    private ContentInteractionService interaction;
    private ContentQueryServiceImpl service;

    @BeforeEach
    void setUp() {
        mapper = mock(ContentMapper.class);
        history = mock(BrowseHistoryService.class);
        interaction = mock(ContentInteractionService.class);
        service = new ContentQueryServiceImpl();
        ReflectionTestUtils.setField(service, "contentMapper", mapper);
        ReflectionTestUtils.setField(service, "browseHistoryService", history);
        ReflectionTestUtils.setField(service, "contentInteractionService", interaction);
        ReflectionTestUtils.setField(service, "userQueryService", mock(UserQueryService.class));
        BaseContext.setCurrentId(23L);
    }

    @AfterEach
    void cleanUp() {
        BaseContext.removeCurrentId();
        com.github.pagehelper.PageHelper.clearPage();
    }

    @ParameterizedTest
    @ValueSource(strings = {"my", "liked", "collect"})
    void personalListsAttachOrderedImagesInOneBatchWithoutChangingMetadata(String kind) {
        Page<Content> page = page(content(1L, 1), content(2L, 1));
        when(mapper.getMyContentsList(23L, null)).thenReturn(page);
        when(mapper.getMyLikedContentList(23L)).thenReturn(page);
        when(mapper.getMyCollectContentList(23L)).thenReturn(page);
        when(mapper.selectImagesBatchByContentIds(List.of(1L, 2L))).thenReturn(List.of(
                image(1L, "https://example.test/first.jpg"),
                image(1L, "https://example.test/second.jpg"),
                image(2L, " ")));
        when(interaction.isContentLiked(1L, 23L)).thenReturn(true);
        when(interaction.isContentCollected(2L, 23L)).thenReturn(true);

        PageVO<ContentVO> result = switch (kind) {
            case "my" -> service.getMyContentList(23L, 2, 10, null);
            case "liked" -> service.getMyLikedContentList(23L, 2, 10);
            default -> service.getMyCollectContentList(23L, 2, 10);
        };

        assertThat(result.getList()).extracting(ContentVO::getContentId).containsExactly(1L, 2L);
        assertThat(result.getList().get(0).getImages()).containsExactly(
                "https://example.test/first.jpg", "https://example.test/second.jpg");
        assertThat(result.getList().get(1).getImages()).isEmpty();
        assertThat(result.getList().get(0).getIsLiked()).isTrue();
        assertThat(result.getList().get(1).getIsCollected()).isTrue();
        assertThat(result.getTotal()).isEqualTo(23L);
        assertThat(result.getPageNum()).isEqualTo(2);
        assertThat(result.getHasMore()).isTrue();
        verify(mapper).selectImagesBatchByContentIds(List.of(1L, 2L));
        verify(mapper, never()).selectImagesByContentIds(anyLong());
    }

    @Test
    void historyOnlyLoadsImagesForRowsPassingExistingVisibilityFilter() {
        Page<Long> ids = new Page<>(1, 10);
        ids.addAll(List.of(1L, 2L));
        ids.setTotal(2L);
        when(history.pageContentIds(23L, 1, 10)).thenReturn(ids);
        when(mapper.selectBatchIds(List.of(1L, 2L))).thenReturn(List.of(content(1L, 1), content(2L, 0)));
        when(mapper.selectImagesBatchByContentIds(List.of(1L))).thenReturn(List.of(image(1L, "https://example.test/visible.jpg")));

        PageVO<ContentVO> result = service.getMyBrowseHistoryContentList(23L, 1, 10);

        assertThat(result.getList()).extracting(ContentVO::getContentId).containsExactly(1L);
        assertThat(result.getList().get(0).getImages()).containsExactly("https://example.test/visible.jpg");
        assertThat(result.getTotal()).isEqualTo(2L);
        verify(mapper).selectImagesBatchByContentIds(List.of(1L));
    }

    @Test
    void historyCanContinueWhenAllRowsOnCurrentPageAreHidden() {
        Page<Long> ids = new Page<>(1, 1);
        ids.add(2L);
        ids.setTotal(2L);
        when(history.pageContentIds(23L, 1, 1)).thenReturn(ids);
        when(mapper.selectBatchIds(List.of(2L))).thenReturn(List.of(content(2L, 0)));

        PageVO<ContentVO> result = service.getMyBrowseHistoryContentList(23L, 1, 1);

        assertThat(result.getList()).isEmpty();
        assertThat(result.getPageNum()).isEqualTo(1);
        assertThat(result.getTotalPage()).isEqualTo(2);
        assertThat(result.getHasMore()).isTrue();
    }

    @Test
    void ownPendingPostsKeepAuditFilterAndCanDisplayTheirImages() {
        when(mapper.getMyContentsList(23L, 0)).thenReturn(page(content(3L, 0)));
        when(mapper.selectImagesBatchByContentIds(List.of(3L))).thenReturn(List.of(image(3L, "https://example.test/pending.jpg")));

        ContentVO result = service.getMyContentList(23L, 1, 10, AuditStatus.PENDING).getList().get(0);

        assertThat(result.getAuditStatus()).isZero();
        assertThat(result.getImages()).containsExactly("https://example.test/pending.jpg");
        verify(mapper).getMyContentsList(23L, 0);
    }

    @Test
    void emptyPersonalAndPublicListsSkipImageQueries() {
        when(mapper.getMyContentsList(23L, null)).thenReturn(new Page<>());
        assertThat(service.getMyContentList(23L, 1, 10, null).getList()).isEmpty();
        when(mapper.pageUserPublicContents(23L)).thenReturn(new Page<>());
        assertThat(service.pageUserPublicContents(23L, 1, 10).getList()).isEmpty();
        verify(mapper, never()).selectImagesBatchByContentIds(anyList());
    }

    @Test
    void publicProfileAttachesImagesInOneBatchAndUsesTheCurrentViewerForInteractions() {
        BaseContext.setCurrentId(27L);
        when(mapper.pageUserPublicContents(23L)).thenReturn(page(content(1L, 1), content(2L, 1)));
        when(mapper.selectImagesBatchByContentIds(List.of(1L, 2L))).thenReturn(List.of(
                image(1L, "https://example.test/public-first.jpg"),
                image(1L, "https://example.test/public-second.jpg")));
        when(interaction.isContentLiked(1L, 27L)).thenReturn(true);

        PageVO<ContentVO> result = service.pageUserPublicContents(23L, 2, 10);

        assertThat(result.getList().get(0).getImages()).containsExactly(
                "https://example.test/public-first.jpg", "https://example.test/public-second.jpg");
        assertThat(result.getList().get(1).getImages()).isEmpty();
        assertThat(result.getList().get(0).getIsLiked()).isTrue();
        assertThat(result.getTotal()).isEqualTo(23L);
        assertThat(result.getPageNum()).isEqualTo(2);
        assertThat(result.getHasMore()).isTrue();
        verify(mapper).pageUserPublicContents(23L);
        verify(mapper).selectImagesBatchByContentIds(List.of(1L, 2L));
        verify(mapper, never()).selectImagesByContentIds(anyLong());
    }

    private Page<Content> page(Content... rows) {
        Page<Content> page = new Page<>();
        page.addAll(List.of(rows));
        page.setTotal(23L);
        return page;
    }

    private Content content(Long id, int auditStatus) {
        return Content.builder().contentId(id).contentType(1).publishUserId(23L)
                .auditStatus(auditStatus).isDeleted(0).liked(4).build();
    }

    private ContentImage image(Long id, String url) {
        return ContentImage.builder().contentId(id).imageUrl(url).build();
    }
}
