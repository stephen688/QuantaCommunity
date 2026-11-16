package com.quanta.demo0.rag.retrieval;

import com.quanta.demo0.answer.service.AnswerQueryService;
import com.quanta.demo0.answer.vo.AnswerSnapshotVO;
import com.quanta.demo0.rag.model.RagCandidate;
import com.quanta.demo0.rag.properties.RagProperties;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/** Java 端双路融合在组装参考资料前校验回答事实。 */
class RagRetrieveFacadeTests {

    @Test
    void mergesEsAndDenseHitsAfterRemovingRejectedAnswerPassages() {
        RagProperties properties = new RagProperties();
        var facade = new RagRetrieveFacade();
        var fusion = new RagFusionService();
        var es = mock(EsRecallService.class);
        var vector = mock(VectorRecallService.class);
        var answers = mock(AnswerQueryService.class);
        ReflectionTestUtils.setField(fusion, "ragProperties", properties);
        ReflectionTestUtils.setField(facade, "ragProperties", properties);
        ReflectionTestUtils.setField(facade, "ragFusionService", fusion);
        ReflectionTestUtils.setField(facade, "esRecallService", es);
        ReflectionTestUtils.setField(facade, "vectorRecallService", vector);
        ReflectionTestUtils.setField(facade, "answerQueryService", answers);

        var rejected = RagCandidate.builder().docKind("ANSWER").contentId(7L).answerId(100L)
                .source("ES").esScore(10.0).contentSnippet("rejected").build();
        var post = RagCandidate.builder().docKind("POST").contentId(7L)
                .source("ES").esScore(3.0).contentSnippet("post").build();
        var answer = RagCandidate.builder().docKind("ANSWER").contentId(7L).answerId(101L)
                .source("VECTOR").vectorScore(0.8).contentSnippet("approved answer").build();

        when(es.recall("启动模式", 2, 20)).thenReturn(List.of(rejected, post));
        when(vector.recall("启动模式", 2, 20)).thenReturn(List.of(answer));
        when(answers.getAnswerSnapshot(100L)).thenReturn(AnswerSnapshotVO.builder()
                .answerId(100L).questionId(7L).isDeleted(0).auditStatus(2).build());
        when(answers.getAnswerSnapshot(101L)).thenReturn(AnswerSnapshotVO.builder()
                .answerId(101L).questionId(7L).isDeleted(0).auditStatus(1).build());

        var results = facade.retrieveAndFuse("启动模式", 2);

        assertThat(results).singleElement().satisfies(candidate -> {
            assertThat(candidate.getContentId()).isEqualTo(7L);
            assertThat(candidate.getSource()).isEqualTo("BOTH");
            assertThat(candidate.getContentSnippet()).isEqualTo("post\n---\napproved answer");
        });
        verify(answers).getAnswerSnapshot(100L);
        verify(answers).getAnswerSnapshot(101L);
    }
}
