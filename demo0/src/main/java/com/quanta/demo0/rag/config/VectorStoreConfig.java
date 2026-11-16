package com.quanta.demo0.rag.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.quanta.demo0.rag.properties.RagProperties;
import com.quanta.demo0.rag.vector.QdrantVectorStore;
import lombok.RequiredArgsConstructor;
import org.springframework.ai.embedding.EmbeddingModel;
import org.springframework.ai.vectorstore.SimpleVectorStore;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.util.StringUtils;
import org.springframework.web.client.RestClient;

import java.net.http.HttpClient;
import java.time.Duration;

/** 按部署配置选择 RAG 稠密向量库。 */
@Configuration
@RequiredArgsConstructor
public class VectorStoreConfig {

    private final RagProperties ragProperties;

    @Bean
    @ConditionalOnProperty(prefix = "rag", name = "vector-store", havingValue = "simple", matchIfMissing = true)
    public SimpleVectorStore simpleVectorStore(EmbeddingModel qwenEmbeddingModel) {
        return SimpleVectorStore.builder(qwenEmbeddingModel).build();
    }

    @Bean
    @ConditionalOnProperty(prefix = "rag", name = "vector-store", havingValue = "qdrant")
    public QdrantVectorStore qdrantVectorStore(EmbeddingModel qwenEmbeddingModel, ObjectMapper objectMapper) {
        var qdrant = ragProperties.getQdrant();
        var httpClient = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();
        var factory = new JdkClientHttpRequestFactory(httpClient);
        factory.setReadTimeout(Duration.ofSeconds(15));
        var client = RestClient.builder().baseUrl(qdrant.getUrl()).requestFactory(factory);
        if (StringUtils.hasText(qdrant.getApiKey())) {
            client.defaultHeader("api-key", qdrant.getApiKey());
        }
        return new QdrantVectorStore(client.build(), objectMapper, qwenEmbeddingModel,
                qdrant.getCollection(), ragProperties.getDimension());
    }
}
