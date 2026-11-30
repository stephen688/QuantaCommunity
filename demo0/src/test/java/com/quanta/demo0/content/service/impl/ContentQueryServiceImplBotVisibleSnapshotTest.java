package com.quanta.demo0.content.service.impl;

import com.quanta.demo0.content.enums.ContentDetailState;
import com.quanta.demo0.content.mapper.ContentMapper;
import com.quanta.demo0.content.service.ContentDetailCacheService;
import com.quanta.demo0.content.vo.ContentDetailCacheEntry;
import com.quanta.demo0.content.vo.ContentDetailSnapshot;
import com.quanta.demo0.interaction.service.BrowseHistoryService;
import com.quanta.demo0.interaction.service.ContentInteractionService;
import com.quanta.demo0.user.service.AuthorProfileCache;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;
import org.junit.jupiter.params.provider.NullSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.util.List;
import java.util.function.Supplier;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/**
 * 内容域 Bot 读模型测试，覆盖缓存回源与可见性边界，以及访问者逻辑隔离。
 */
@ExtendWith(MockitoExtension.class)
class ContentQueryServiceImplBotVisibleSnapshotTest {

    private static final Long CONTENT_ID = 31L;
    private static final List<String> IMAGES = List.of("https://example.test/post.png");

    @Mock
    private ContentDetailCacheService cacheService;
    @Mock
    private ContentDetailDataLoader dataLoader;
    @Mock
    private ContentMapper contentMapper;
    @Mock
    private AuthorProfileCache authorProfileCache;
    @Mock
    private ContentInteractionService contentInteractionService;
    @Mock
    private BrowseHistoryService browseHistoryService;
    @InjectMocks
    private ContentQueryServiceImpl service;

    @Test
    void returnsCachedApprovedSnapshotWithImagesWithoutVisitorLookups() {
        ContentDetailSnapshot snapshot = snapshot(1);
        when(cacheService.getOrLoad(eq(CONTENT_ID), any()))
                .thenReturn(new ContentDetailCacheEntry(ContentDetailState.FOUND, snapshot));

        ContentDetailSnapshot result = service.getVisibleContentDetailSnapshot(CONTENT_ID);

        assertThat(result).isSameAs(snapshot);
        assertThat(result.images()).containsExactlyElementsOf(IMAGES);
        verify(cacheService).getOrLoad(eq(CONTENT_ID), any());
        verifyNoInteractions(dataLoader, contentMapper, authorProfileCache,
                contentInteractionService, browseHistoryService);
    }

    @Test
    void usesCacheLoaderOnMiss() {
        ContentDetailSnapshot snapshot = snapshot(1);
        when(dataLoader.load(CONTENT_ID))
                .thenReturn(new ContentDetailCacheEntry(ContentDetailState.FOUND, snapshot));
        when(cacheService.getOrLoad(eq(CONTENT_ID), any())).thenAnswer(invocation -> {
            Supplier<ContentDetailCacheEntry> loader = invocation.getArgument(1);
            return loader.get();
        });

        assertThat(service.getVisibleContentDetailSnapshot(CONTENT_ID)).isSameAs(snapshot);
        verify(cacheService).getOrLoad(eq(CONTENT_ID), any());
        verify(dataLoader).load(CONTENT_ID);
        verifyNoInteractions(contentMapper, authorProfileCache, contentInteractionService, browseHistoryService);
    }

    @Test
    void returnsNullForNullIdWithoutConsultingCache() {
        assertThat(service.getVisibleContentDetailSnapshot(null)).isNull();

        verifyNoInteractions(cacheService, dataLoader, contentMapper, authorProfileCache,
                contentInteractionService, browseHistoryService);
    }

    @ParameterizedTest
    @EnumSource(value = ContentDetailState.class, names = {"NOT_FOUND", "DELETED", "NOT_APPROVED", "INVALID_AUTHOR"})
    void rejectsNegativeCacheStatesEvenIfSnapshotIsPresent(ContentDetailState state) {
        when(cacheService.getOrLoad(eq(CONTENT_ID), any()))
                .thenReturn(new ContentDetailCacheEntry(state, snapshot(1)));

        assertThat(service.getVisibleContentDetailSnapshot(CONTENT_ID)).isNull();
        verifyNoInteractions(dataLoader, contentMapper, authorProfileCache,
                contentInteractionService, browseHistoryService);
    }

    @Test
    void returnsNullForMissingCacheEntry() {
        when(cacheService.getOrLoad(eq(CONTENT_ID), any())).thenReturn(null);

        assertThat(service.getVisibleContentDetailSnapshot(CONTENT_ID)).isNull();
    }

    @Test
    void returnsNullForFoundEntryWithoutSnapshot() {
        when(cacheService.getOrLoad(eq(CONTENT_ID), any()))
                .thenReturn(new ContentDetailCacheEntry(ContentDetailState.FOUND, null));

        assertThat(service.getVisibleContentDetailSnapshot(CONTENT_ID)).isNull();
    }

    @ParameterizedTest
    @NullSource
    @ValueSource(ints = {0, 2})
    void rejectsFoundSnapshotUnlessExplicitlyApproved(Integer auditStatus) {
        when(cacheService.getOrLoad(eq(CONTENT_ID), any()))
                .thenReturn(new ContentDetailCacheEntry(ContentDetailState.FOUND, snapshot(auditStatus)));

        assertThat(service.getVisibleContentDetailSnapshot(CONTENT_ID)).isNull();
    }

    private static ContentDetailSnapshot snapshot(Integer auditStatus) {
        return new ContentDetailSnapshot(CONTENT_ID, 1, "缓存标题", "缓存正文",
                7L, auditStatus, null, 0, 0, 0, IMAGES);
    }
}
