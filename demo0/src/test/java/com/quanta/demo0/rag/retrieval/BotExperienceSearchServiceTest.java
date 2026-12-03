package com.quanta.demo0.rag.retrieval;

import com.quanta.demo0.content.dto.BotKnowledgeResolveRequest.SourceKey;
import com.quanta.demo0.content.service.BotContentSyncService;
import com.quanta.demo0.content.vo.BotKnowledgeDocVO;
import com.quanta.demo0.rag.model.BotExperienceDocVO;
import com.quanta.demo0.rag.model.BotExperienceSearchRequest;
import com.quanta.demo0.rag.model.RagCandidate;
import com.quanta.demo0.search.es.query.ElasticsearchQueryFactory;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.ai.vectorstore.SearchRequest;
import org.springframework.ai.vectorstore.VectorStore;
import org.springframework.ai.vectorstore.filter.Filter;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;
import java.util.stream.IntStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.within;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/** RAG 域经验专线的召回、权威过滤、降级和排序回归测试。 */
class BotExperienceSearchServiceTest {
    private static final String QUERY = "转专业";
    private final EsRecallService es = mock(EsRecallService.class);
    private final VectorRecallService vector = mock(VectorRecallService.class);
    private final BotContentSyncService resolver = mock(BotContentSyncService.class);
    private final RagFusionService fusion = new RagFusionService();
    private final BotExperienceSearchService service = new BotExperienceSearchService(es, vector, fusion, resolver);

    @Test
    void oldAnswerAndLeadingStaleHitsCannotTakeTheNewAcceptedAnswersSlot() {
        when(es.recallAcceptedAnswers(QUERY, 25)).thenReturn(List.of(hit(11), hit(4), hit(9)));
        when(vector.recallAcceptedAnswers(QUERY, 1)).thenReturn(List.of(hit(5), hit(12), hit(9)));
        List<SourceKey> keys = List.of(key(11), key(4), key(9), key(5), key(12));
        when(resolver.resolveKnowledge(keys)).thenReturn(List.of(doc(9, 3, "version-9"), doc(12, 42, "version-12")));

        var result = service.search(new BotExperienceSearchRequest(QUERY, 1, 3L));

        assertThat(result).singleElement().satisfies(answer -> {
            assertThat(answer.answerId()).isEqualTo(12L);
            assertThat(answer.contentId()).isEqualTo(42L);
            assertThat(answer.source()).isEqualTo("VECTOR");
            assertThat(answer.content()).isEqualTo("权威原文 12");
            assertThat(answer.sourceVersion()).isEqualTo("version-12");
            assertThat(answer.fusionScore()).isCloseTo(1.0 / 61, within(1e-12));
        });
        verify(resolver).resolveKnowledge(keys);
    }

    @Test
    void resolvesAtMostFiftyKeysFromTheTwoBoundedSources() {
        when(es.recallAcceptedAnswers(QUERY, 25)).thenReturn(hits(1, 28));
        when(vector.recallAcceptedAnswers(QUERY, 25)).thenReturn(hits(100, 128));
        when(resolver.resolveKnowledge(anyList())).thenReturn(List.of(doc(124, 22, "v")));

        assertThat(service.search(new BotExperienceSearchRequest(QUERY, 200, null)))
                .extracting(BotExperienceDocVO::answerId).containsExactly(124L);
        List<SourceKey> keys = IntStream.concat(IntStream.range(1, 26), IntStream.range(100, 125))
                .mapToObj(this::key).toList();
        verify(resolver).resolveKnowledge(keys);
    }

    @Test
    void degradesToVectorWhenEsFails() {
        when(es.recallAcceptedAnswers(QUERY, 25)).thenThrow(new IllegalStateException("ES unavailable"));
        when(vector.recallAcceptedAnswers(QUERY, 2)).thenReturn(List.of(hit(12)));
        when(resolver.resolveKnowledge(List.of(key(12)))).thenReturn(List.of(doc(12, 42, "v")));

        assertThat(service.search(new BotExperienceSearchRequest(QUERY, 2, null)))
                .extracting(BotExperienceDocVO::source).containsExactly("VECTOR");
    }

    @Test
    void degradesToEsWhenVectorFailsAndSurfacesACompleteFailure() {
        var vectorFailure = new IllegalStateException("vector unavailable");
        when(vector.recallAcceptedAnswers(QUERY, 2)).thenThrow(vectorFailure);
        when(es.recallAcceptedAnswers(QUERY, 25)).thenReturn(List.of(hit(12)));
        when(resolver.resolveKnowledge(List.of(key(12)))).thenReturn(List.of(doc(12, 42, "v")));

        assertThat(service.search(new BotExperienceSearchRequest(QUERY, 2, null)))
                .extracting(BotExperienceDocVO::source).containsExactly("ES");

        var esFailure = new IllegalStateException("ES unavailable");
        when(es.recallAcceptedAnswers(QUERY, 25)).thenThrow(esFailure);
        assertThatThrownBy(() -> service.search(new BotExperienceSearchRequest(QUERY, 2, null)))
                .isSameAs(vectorFailure).hasSuppressedException(esFailure);
    }

    @Test
    void emptyRecallDoesNotCallResolve() {
        assertThat(service.search(new BotExperienceSearchRequest(QUERY, null, null))).isEmpty();
        verifyNoInteractions(resolver);
    }

    @Test
    void reciprocalRankUsesBothSourcesDeduplicatesAndBreaksTiesByAnswerId() {
        var ranked = fusion.fuseAcceptedAnswers(
                List.of(hit(23), hit(8), hit(23), hit(13)), List.of(hit(8), hit(23), hit(11)), 3);

        assertThat(ranked).extracting(RagCandidate::getAnswerId).containsExactly(8L, 23L, 11L);
        assertThat(ranked).extracting(RagCandidate::getSource).containsExactly("BOTH", "BOTH", "VECTOR");
        assertThat(ranked.get(0).getFusionScore()).isCloseTo(1.0 / 61 + 1.0 / 62, within(1e-12));
        assertThat(ranked.get(1).getFusionScore()).isEqualTo(ranked.get(0).getFusionScore());
    }

    @Test
    void esQueryFiltersVisibilityAndAcceptedStatus() {
        var request = new ElasticsearchQueryFactory().acceptedAnswerSearch(QUERY, 25);
        assertThat(request.size()).isEqualTo(25);
        assertThat(request.query().bool().filter())
                .extracting(filter -> filter.term().field() + "=" + filter.term().value().longValue())
                .containsExactlyInAnyOrder("isDeleted=0", "auditStatus=1", "isAccepted=1");
    }

    @Test
    void vectorQueryFiltersProfessionalAnswersAndOverfetchesWithinItsBound() {
        var vectorStore = mock(VectorStore.class);
        when(vectorStore.similaritySearch(any(SearchRequest.class))).thenReturn(List.of());
        var realVector = new VectorRecallService();
        ReflectionTestUtils.setField(realVector, "vectorStore", vectorStore);

        realVector.recallAcceptedAnswers(QUERY, 1);
        realVector.recallAcceptedAnswers(QUERY, 25);

        var requests = ArgumentCaptor.forClass(SearchRequest.class);
        verify(vectorStore, org.mockito.Mockito.times(2)).similaritySearch(requests.capture());
        assertThat(requests.getAllValues()).extracting(SearchRequest::getTopK).containsExactly(20, 25);
        Filter.Expression filter = requests.getAllValues().get(0).getFilterExpression();
        assertThat(filter.type()).isEqualTo(Filter.ExpressionType.AND);
        assertThat(filter.left()).isEqualTo(new Filter.Expression(Filter.ExpressionType.EQ,
                new Filter.Key("docKind"), new Filter.Value("ANSWER")));
        assertThat(filter.right()).isEqualTo(new Filter.Expression(Filter.ExpressionType.EQ,
                new Filter.Key("contentType"), new Filter.Value(2)));
    }

    private RagCandidate hit(int answerId) {
        return RagCandidate.builder().docKind("ANSWER").answerId((long) answerId).contentId(42L).build();
    }

    private List<RagCandidate> hits(int first, int end) {
        return IntStream.range(first, end).mapToObj(this::hit).toList();
    }

    private SourceKey key(int answerId) {
        return new SourceKey("ANSWER", "answer:" + answerId);
    }

    private BotKnowledgeDocVO doc(long answerId, long postId, String version) {
        var doc = new BotKnowledgeDocVO();
        doc.setSourceId(answerId);
        doc.setAnswerId(answerId);
        doc.setDocId("answer:" + answerId);
        doc.setDocKind("ANSWER");
        doc.setContentId(postId);
        doc.setContent("权威原文 " + answerId);
        doc.setSourceVersion(version);
        return doc;
    }
}
