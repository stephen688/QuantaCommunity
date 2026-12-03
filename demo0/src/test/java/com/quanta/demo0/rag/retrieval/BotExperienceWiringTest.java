package com.quanta.demo0.rag.retrieval;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.quanta.demo0.answer.mapper.QuestionMapper;
import com.quanta.demo0.answer.service.impl.AnswerQueryServiceImpl;
import com.quanta.demo0.comment.controller.bot.BotCommentController;
import com.quanta.demo0.comment.mapper.CommentMapper;
import com.quanta.demo0.comment.service.impl.BotCommentServiceImpl;
import com.quanta.demo0.content.mapper.BotContentSyncMapper;
import com.quanta.demo0.content.service.ContentQueryService;
import com.quanta.demo0.content.service.impl.BotContentSyncServiceImpl;
import com.quanta.demo0.content.vo.ContentDetailSnapshot;
import com.quanta.demo0.platform.security.properties.QuantabotProperties;
import com.quanta.demo0.rag.controller.bot.BotRagController;
import com.quanta.demo0.rag.model.BotExperienceSearchRequest;
import com.quanta.demo0.rag.properties.RagProperties;
import com.quanta.demo0.search.service.AnswerSearchService;
import com.quanta.demo0.search.service.ContentIndexService;
import com.quanta.demo0.user.service.UserQueryService;
import org.junit.jupiter.api.Test;
import org.springframework.ai.vectorstore.SearchRequest;
import org.springframework.ai.vectorstore.VectorStore;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.data.redis.core.StringRedisTemplate;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/** RAG 与评论域使用真实服务装配验证，外部适配器由测试替身提供。 */
class BotExperienceWiringTest {
    @Test
    void bothBotReadControllersUseTheProductionServiceGraphWithCircularReferencesDisabled() {
        try (var context = new AnnotationConfigApplicationContext()) {
            context.getDefaultListableBeanFactory().setAllowCircularReferences(false);
            var contents = mock(ContentQueryService.class);
            when(contents.getVisibleContentDetailSnapshot(7L)).thenReturn(new ContentDetailSnapshot(
                    7L, 1, "生活求助", "想找附近的打印店", 5L, 1, null, 0, 0, 0, List.of()));
            var vector = mock(VectorStore.class);
            when(vector.similaritySearch(any(SearchRequest.class))).thenReturn(List.of());
            context.registerBean(ContentQueryService.class, () -> contents);
            context.registerBean(VectorStore.class, () -> vector);
            context.registerBean(CommentMapper.class, () -> mock(CommentMapper.class));
            context.registerBean(QuestionMapper.class, () -> mock(QuestionMapper.class));
            context.registerBean(BotContentSyncMapper.class, () -> mock(BotContentSyncMapper.class));
            context.registerBean(AnswerSearchService.class, () -> mock(AnswerSearchService.class));
            context.registerBean(ContentIndexService.class, () -> mock(ContentIndexService.class));
            context.registerBean(UserQueryService.class, () -> mock(UserQueryService.class));
            context.registerBean(StringRedisTemplate.class, () -> mock(StringRedisTemplate.class));
            context.registerBean(ObjectMapper.class, () -> new ObjectMapper());
            context.register(QuantabotProperties.class, RagProperties.class, BotContentSyncServiceImpl.class,
                    AnswerQueryServiceImpl.class, BotCommentServiceImpl.class, BotCommentController.class,
                    EsRecallService.class, VectorRecallService.class, RagFusionService.class,
                    BotExperienceSearchService.class, BotRagController.class);
            context.refresh();

            assertThat(context.getBean(BotRagController.class)
                    .search(new BotExperienceSearchRequest("选课", 3, null)).getData()).isEmpty();
            var snapshot = context.getBean(BotCommentController.class).postContext(7L).getData();
            assertThat(snapshot.post().getTitle()).isEqualTo("生活求助");
            assertThat(snapshot.humanReplyCount()).isZero();
            assertThat(snapshot.botEverReplied()).isFalse();
        }
    }
}
