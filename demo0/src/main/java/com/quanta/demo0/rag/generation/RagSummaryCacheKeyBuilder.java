package com.quanta.demo0.rag.generation;

import com.quanta.demo0.platform.redis.constant.RedisConstants;
import com.quanta.demo0.rag.model.RagCandidate;
import com.quanta.demo0.rag.properties.RagProperties;
import org.springframework.stereotype.Component;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.List;
import java.util.Locale;

/** 按用于生成的有序参考资料区分总结缓存。 */
@Component
public class RagSummaryCacheKeyBuilder {

    /** 指纹包含片段文本，审核状态变化移除片段时不会命中旧总结。 */
    public String buildCacheKey(String query, Integer contentType, List<RagCandidate> candidates, RagProperties properties) {
        String normalizedQuery = query.trim();
        if (properties.isSummaryCacheNormalizeCase()) {
            normalizedQuery = normalizedQuery.toLowerCase(Locale.ROOT);
        }

        StringBuilder fingerprint = new StringBuilder("v2");
        append(fingerprint, normalizedQuery);
        append(fingerprint, contentType);
        append(fingerprint, properties.getVectorStore());
        List<RagCandidate> references = candidates == null ? List.of() : candidates;
        for (RagCandidate candidate : references) {
            append(fingerprint, candidate.getDocKind());
            append(fingerprint, candidate.getContentId());
            append(fingerprint, candidate.getAnswerId());
            append(fingerprint, candidate.getTitle());
            append(fingerprint, candidate.getContentSnippet());
        }
        try {
            byte[] hash = MessageDigest.getInstance("SHA-256")
                    .digest(fingerprint.toString().getBytes(StandardCharsets.UTF_8));
            return RedisConstants.RAG_AI_SUMMARY_KEY + HexFormat.of().formatHex(hash, 0, 16);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }

    private void append(StringBuilder fingerprint, Object value) {
        if (value == null) {
            fingerprint.append("-1:");
        } else {
            String text = value.toString();
            fingerprint.append(text.length()).append(':').append(text);
        }
    }
}
