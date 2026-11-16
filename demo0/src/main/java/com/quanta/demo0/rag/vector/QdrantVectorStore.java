package com.quanta.demo0.rag.vector;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.ai.document.Document;
import org.springframework.ai.embedding.EmbeddingModel;
import org.springframework.ai.vectorstore.SearchRequest;
import org.springframework.ai.vectorstore.VectorStore;
import org.springframework.ai.vectorstore.filter.Filter;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.HttpServerErrorException;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.function.Supplier;

/**
 * RAG 向量存储。复用现有 Document 和 EmbeddingModel，并管理独立 Qdrant 集合。
 */
@Slf4j
public class QdrantVectorStore implements VectorStore {

    private static final String DENSE = "dense";
    private static final String TEXT = "_rag_text";
    private static final String DOCUMENT_ID = "_rag_document_id";
    private static final int WRITE_BATCH_SIZE = 64;

    private final RestClient client;
    private final ObjectMapper objectMapper;
    private final EmbeddingModel embeddingModel;
    private final String collectionPath;
    private final int dimension;

    /** 集合名限制为 URL 安全的标识符，防止写到其他资源。 */
    public QdrantVectorStore(RestClient client, ObjectMapper objectMapper, EmbeddingModel embeddingModel,
                             String collection, int dimension) {
        if (!collection.matches("[a-zA-Z0-9_-]+")) {
            throw new IllegalArgumentException("Invalid Qdrant RAG collection name");
        }
        this.client = client;
        this.objectMapper = objectMapper;
        this.embeddingModel = embeddingModel;
        this.collectionPath = "/collections/" + collection;
        this.dimension = dimension;
    }

    /** 创建专用集合，或校验既有集合的向量配置。 */
    public void initialize() {
        JsonNode details;
        try {
            details = result(client.get().uri(collectionPath).retrieve().body(JsonNode.class));
        } catch (HttpClientErrorException.NotFound missing) {
            var schema = Map.of("vectors", Map.of(DENSE, Map.of("size", dimension, "distance", "Cosine")));
            result(client.put().uri(collectionPath).body(schema).retrieve().body(JsonNode.class));
            return;
        }

        JsonNode params = details.path("config").path("params");
        JsonNode dense = params.path("vectors").path(DENSE);
        if (dense.path("size").asInt(-1) != dimension
                || !"Cosine".equalsIgnoreCase(dense.path("distance").asText())
                || !params.path("sparse_vectors").isEmpty()) {
            throw new IllegalStateException("Incompatible Qdrant RAG collection: " + collectionPath);
        }
    }

    /** 引导导入只允许写入空集合，旧集合继续保留用于对账或回退。 */
    public void requireEmptyForBootstrap() {
        JsonNode count = result(client.post().uri(collectionPath + "/points/count")
                .body(Map.of("exact", true)).retrieve().body(JsonNode.class));
        if (count.path("count").asLong(-1) != 0) {
            throw new IllegalStateException("RAG bootstrap requires an empty Qdrant collection: " + collectionPath);
        }
    }

    @Override
    public synchronized void add(List<Document> documents) {
        for (int start = 0; start < documents.size(); start += WRITE_BATCH_SIZE) {
            var batch = points(documents.subList(start, Math.min(start + WRITE_BATCH_SIZE, documents.size())));
            requireCompleted(write(() -> client.put().uri(collectionPath + "/points?wait=true&ordering=strong")
                    .body(Map.of("points", batch)).retrieve().body(JsonNode.class)));
        }
    }

    /** 同批提交新块和旧尾块清理。点 ID 与过滤器保持稳定，可安全重试同一批次。 */
    public synchronized void replaceDocument(String kind, long id, List<Document> documents) {
        if (documents.isEmpty()) {
            deleteDocument(kind, id);
            return;
        }
        List<UUID> retained = documents.stream().map(doc -> pointId(doc.getId())).toList();
        var deleteFilter = Map.of(
                "must", documentConditions(kind, id),
                "must_not", List.of(Map.of("has_id", retained)));
        var operations = List.of(
                Map.of("upsert", Map.of("points", points(documents))),
                Map.of("delete", Map.of("filter", deleteFilter)));
        JsonNode updates = write(() -> client.post()
                .uri(collectionPath + "/points/batch?wait=true&ordering=strong")
                .body(Map.of("operations", operations)).retrieve().body(JsonNode.class));
        if (!updates.isArray() || updates.size() != operations.size()) {
            throw new IllegalStateException("Invalid Qdrant batch update result");
        }
        updates.forEach(this::requireCompleted);
    }

    /** 按文档身份删除所有块，回答与帖子即使业务 ID 相同也互不影响。 */
    public synchronized void deleteDocument(String kind, long id) {
        deletePoints(Map.of("filter", Map.of("must", documentConditions(kind, id))));
    }

    /** 软删父帖时按父帖 ID 清理帖子及其所有回答块。 */
    public synchronized void deleteParent(long contentId) {
        deletePoints(Map.of("filter", Map.of("must", List.of(match("contentId", contentId)))));
    }

    @Override
    public synchronized void delete(List<String> ids) {
        if (!ids.isEmpty()) {
            deletePoints(Map.of("points", ids.stream().map(QdrantVectorStore::pointId).toList()));
        }
    }

    @Override
    public synchronized void delete(Filter.Expression expression) {
        deletePoints(Map.of("filter", toFilter(expression)));
    }

    @Override
    public List<Document> similaritySearch(SearchRequest request) {
        Map<String, Object> query = new LinkedHashMap<>();
        query.put("query", checkedEmbedding(embeddingModel.embed(request.getQuery())));
        query.put("using", DENSE);
        query.put("limit", request.getTopK());
        if (request.hasFilterExpression()) {
            query.put("filter", toFilter(request.getFilterExpression()));
        }
        // SimpleVectorStore 的阈值比较包含边界值，Qdrant 已按相似度降序截取。
        return queryPoints(query).stream()
                .filter(document -> document.getScore() >= request.getSimilarityThreshold())
                .toList();
    }

    private List<Map<String, Object>> points(List<Document> documents) {
        List<Map<String, Object>> points = new ArrayList<>(documents.size());
        for (Document doc : documents) {
            Map<String, Object> payload = new LinkedHashMap<>(doc.getMetadata());
            payload.put(TEXT, doc.getText());
            payload.put(DOCUMENT_ID, doc.getId());
            points.add(Map.of("id", pointId(doc.getId()), "payload", payload,
                    "vector", Map.of(DENSE, checkedEmbedding(embeddingModel.embed(doc)))));
        }
        return points;
    }

    private List<Document> queryPoints(Map<String, Object> query) {
        query.put("with_payload", true);
        JsonNode points = result(client.post().uri(collectionPath + "/points/query")
                .body(query).retrieve().body(JsonNode.class)).path("points");
        if (!points.isArray()) {
            throw new IllegalStateException("Missing points in Qdrant RAG query response");
        }
        List<Document> documents = new ArrayList<>(points.size());
        for (JsonNode point : points) {
            Map<String, Object> payload = objectMapper.convertValue(point.required("payload"),
                    new TypeReference<Map<String, Object>>() {});
            String id = (String) payload.remove(DOCUMENT_ID);
            String text = (String) payload.remove(TEXT);
            documents.add(Document.builder().id(id).text(text).metadata(payload)
                    .score(point.required("score").asDouble()).build());
        }
        return documents;
    }

    private void deletePoints(Map<String, Object> selector) {
        requireCompleted(write(() -> client.post().uri(collectionPath + "/points/delete?wait=true&ordering=strong")
                .body(selector).retrieve().body(JsonNode.class)));
    }

    // 重试一次可恢复的传输或 Qdrant 服务端错误，不重复生成向量。
    private JsonNode write(Supplier<JsonNode> request) {
        try {
            return result(request.get());
        } catch (HttpServerErrorException | ResourceAccessException transientError) {
            log.warn("[RAG] Qdrant 点写入重试: collection={}, error={}",
                    collectionPath, transientError.getClass().getSimpleName());
            return result(request.get());
        }
    }

    private void requireCompleted(JsonNode update) {
        if (!"completed".equals(update.path("status").asText())) {
            throw new IllegalStateException("Qdrant did not complete the RAG point update");
        }
    }

    private JsonNode result(JsonNode body) {
        if (body == null || !"ok".equals(body.path("status").asText()) || !body.hasNonNull("result")) {
            throw new IllegalStateException("Invalid Qdrant RAG response");
        }
        return body.get("result");
    }

    private float[] checkedEmbedding(float[] vector) {
        if (vector.length != dimension) {
            throw new IllegalStateException("Qdrant RAG embedding dimension mismatch: " + vector.length + " vs " + dimension);
        }
        return vector;
    }

    private static UUID pointId(String documentId) {
        return UUID.nameUUIDFromBytes(documentId.getBytes(StandardCharsets.UTF_8));
    }

    private static List<Map<String, Object>> documentConditions(String kind, long id) {
        return List.of(match("docKind", kind), match("ANSWER".equals(kind) ? "answerId" : "contentId", id));
    }

    private static Map<String, Object> match(String key, Object value) {
        return Map.of("key", key, "match", Map.of("value", value));
    }

    // RAG 使用等值过滤，支持组合条件。其余表达式显式失败，避免扩大查询或删除范围。
    private static Map<String, Object> toFilter(Filter.Operand operand) {
        if (operand instanceof Filter.Group group) {
            return toFilter(group.content());
        }
        if (!(operand instanceof Filter.Expression expression)) {
            throw new IllegalArgumentException("Unsupported Qdrant RAG filter operand");
        }
        return switch (expression.type()) {
            case EQ -> Map.of("must", List.of(match(
                    ((Filter.Key) expression.left()).key(), ((Filter.Value) expression.right()).value())));
            case AND -> Map.of("must", List.of(toFilter(expression.left()), toFilter(expression.right())));
            case OR -> Map.of("should", List.of(toFilter(expression.left()), toFilter(expression.right())));
            default -> throw new IllegalArgumentException("Unsupported Qdrant RAG filter: " + expression.type());
        };
    }
}
