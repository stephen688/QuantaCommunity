package com.quanta.demo0.rag.vector;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.quanta.demo0.content.service.ContentCounterService;
import com.quanta.demo0.content.vo.ContentSnapshotVO;
import com.quanta.demo0.rag.config.VectorStoreConfig;
import com.quanta.demo0.rag.properties.RagProperties;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.ai.document.Document;
import org.springframework.ai.vectorstore.SearchRequest;
import org.springframework.web.client.RestClient;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;

import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.ai.embedding.EmbeddingModel;
import org.springframework.ai.vectorstore.SimpleVectorStore;
import org.springframework.ai.vectorstore.VectorStore;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.context.annotation.Configuration;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.jsonPath;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

/** Verifies the actual Spring configuration selects exactly one RAG store. */
class QdrantVectorStoreTests {

    private final ApplicationContextRunner context = new ApplicationContextRunner()
            .withUserConfiguration(VectorStoreConfig.class, PropertiesConfig.class)
            .withBean(ObjectMapper.class, ObjectMapper::new)
            .withBean(EmbeddingModel.class, () -> mock(EmbeddingModel.class));

    @Test
    void qdrantModeSelectsQdrantInsteadOfTheLocalStore() {
        context.withPropertyValues("rag.vector-store=qdrant").run(app -> {
            assertThat(app).hasSingleBean(VectorStore.class);
            assertThat(app.getBean(VectorStore.class)).isInstanceOf(QdrantVectorStore.class);
        });
    }

    @Test
    void defaultModeStillUsesTheLocalStore() {
        context.run(app -> {
            assertThat(app).hasSingleBean(VectorStore.class);
            assertThat(app.getBean(VectorStore.class)).isInstanceOf(SimpleVectorStore.class);
        });
    }

    @Test
    void retriesTheSameCombinedReplacementAfterATransientQdrantFailure() {
        var client = RestClient.builder().baseUrl("http://qdrant.test");
        var server = MockRestServiceServer.bindTo(client).build();
        var embedding = mock(EmbeddingModel.class);
        when(embedding.embed(any(Document.class))).thenReturn(new float[]{1, 0});
        var store = new QdrantVectorStore(client.build(), new ObjectMapper(), embedding, "rag_retry", 2);
        String path = "http://qdrant.test/collections/rag_retry/points/batch?wait=true&ordering=strong";
        server.expect(requestTo(path)).andExpect(method(HttpMethod.POST))
                .andExpect(jsonPath("$.operations[0].upsert.points[0].payload._rag_document_id").value("c:4:chunk:0"))
                .andExpect(jsonPath("$.operations[1].delete.filter.must[1].match.value").value(4))
                .andRespond(withStatus(HttpStatus.SERVICE_UNAVAILABLE));
        server.expect(requestTo(path)).andExpect(method(HttpMethod.POST))
                .andExpect(jsonPath("$.operations[0].upsert.points[0].payload._rag_document_id").value("c:4:chunk:0"))
                .andExpect(jsonPath("$.operations[1].delete.filter.must[1].match.value").value(4))
                .andRespond(withSuccess("""
                        {"status":"ok","result":[{"status":"completed"},{"status":"completed"}]}
                        """, MediaType.APPLICATION_JSON));

        store.replaceDocument("POST", 4, List.of(post("c:4:chunk:0", "replacement", 4, 2)));

        server.verify();
    }

    @Test
    @EnabledIfEnvironmentVariable(named = "RAG_TEST_QDRANT_URL", matches = ".+")
    void realQdrantKeepsOnlyDensePointsAndMatchesLegacyScoreBoundary() {
        var collection = "quanta_rag_test_" + UUID.randomUUID();
        var client = RestClient.builder().baseUrl(System.getenv("RAG_TEST_QDRANT_URL")).build();
        var embedding = mock(EmbeddingModel.class);
        when(embedding.embed(anyString())).thenReturn(new float[]{1, 0});
        when(embedding.embed(any(Document.class))).thenAnswer(call -> {
            Document document = call.getArgument(0);
            return switch (document.getId()) {
                case "c:4:chunk:0" -> new float[]{1, 0};
                case "c:10:chunk:0" -> new float[]{-1, 0};
                default -> new float[]{0, 1};
            };
        });
        var store = new QdrantVectorStore(client, new ObjectMapper(), embedding, collection, 2);
        store.initialize();
        try {
            store.initialize();
            store.requireEmptyForBootstrap();
            var details = client.get().uri("/collections/" + collection).retrieve()
                    .body(JsonNode.class);
            var params = details.path("result").path("config").path("params");
            assertThat(params.path("sparse_vectors").size()).isZero();
            assertThatThrownBy(() -> new QdrantVectorStore(client, new ObjectMapper(), embedding, collection, 3).initialize())
                    .isInstanceOf(IllegalStateException.class).hasMessageContaining("Incompatible");

            var answer = new Document("a:4:chunk:0", "独立答案 布隆过滤器",
                    Map.of("docKind", "ANSWER", "contentId", 9, "answerId", 4, "contentType", 2));
            var dense = post("c:4:chunk:0", "数据库事务", 4, 2);
            var trailing = post("c:4:chunk:1", "过时尾块", 4, 2);
            var otherCategory = post("c:9:chunk:0", "布隆过滤器 library", 9, 1);
            var opposite = post("c:10:chunk:0", "反向向量样本", 10, 2);
            store.add(List.of(answer, dense, trailing, otherCategory, opposite));
            store.add(List.of(answer, dense, trailing, otherCategory, opposite));

            var category = SearchRequest.builder().query("database transaction").topK(10)
                    .filterExpression("contentType == 2").build();
            assertThat(store.similaritySearch(category)).extracting(Document::getId)
                    .containsExactlyInAnyOrder(dense.getId(), trailing.getId(), answer.getId());
            var compound = SearchRequest.builder().query("database").topK(10)
                    .filterExpression("(contentType == 2 AND docKind == 'POST') OR contentType == 1").build();
            assertThat(store.similaritySearch(compound)).extracting(Document::getId)
                    .containsExactlyInAnyOrder(dense.getId(), trailing.getId(), otherCategory.getId());
            assertThat(store.similaritySearch(SearchRequest.builder().query("database").topK(10)
                    .similarityThreshold(0.5).build())).extracting(Document::getId).containsExactly(dense.getId());

            var shorter = post("c:4:chunk:0", "重写后的正文", 4, 2);
            store.replaceDocument("POST", 4, List.of(shorter));
            assertThat(store.similaritySearch(category)).extracting(Document::getText)
                    .containsExactlyInAnyOrder(shorter.getText(), answer.getText());
            store.deleteDocument("ANSWER", 4);
            assertThat(store.similaritySearch(category)).extracting(Document::getId).containsExactly(shorter.getId());
            store.deleteDocument("POST", 4);
            assertThat(store.similaritySearch(category)).isEmpty();
            assertThat(store.similaritySearch("library")).extracting(Document::getId).containsExactly(otherCategory.getId());

            store.add(List.of(answer, dense));
            var sync = new ContentVectorSyncService();
            var facts = mock(ContentCounterService.class);
            when(facts.getContentSnapshot(9L)).thenReturn(ContentSnapshotVO.builder().contentId(9L).isDeleted(1).build());
            ReflectionTestUtils.setField(sync, "vectorStore", store);
            ReflectionTestUtils.setField(sync, "contentCounterService", facts);
            var persistence = new VectorStorePersistenceService();
            ReflectionTestUtils.setField(persistence, "vectorStore", store);
            ReflectionTestUtils.setField(sync, "persistenceService", persistence);
            sync.deleteByContentId(9L);
            assertThat(store.similaritySearch("library")).extracting(Document::getId).containsExactly(dense.getId());
        } finally {
            client.delete().uri("/collections/" + collection).retrieve().toBodilessEntity();
        }
    }

    private Document post(String id, String text, int contentId, int category) {
        return new Document(id, text, Map.of("docKind", "POST", "contentId", contentId, "contentType", category));
    }

    @Configuration(proxyBeanMethods = false)
    @EnableConfigurationProperties(RagProperties.class)
    static class PropertiesConfig {
    }
}
