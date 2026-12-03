package com.quanta.demo0.rag.retrieval;

import com.quanta.demo0.content.dto.BotKnowledgeResolveRequest.SourceKey;
import com.quanta.demo0.content.service.BotContentSyncService;
import com.quanta.demo0.content.vo.BotKnowledgeDocVO;
import com.quanta.demo0.rag.model.BotExperienceDocVO;
import com.quanta.demo0.rag.model.BotExperienceSearchRequest;
import com.quanta.demo0.rag.model.RagCandidate;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.stream.Stream;

/** RAG 域的 Bot 经验检索编排，以内容域回源结果为最终证据。 */
@Service
@Slf4j
@RequiredArgsConstructor
public class BotExperienceSearchService {

    private static final int MAX_RECALL_PER_SOURCE = 25;
    private static final int DEFAULT_LIMIT = 5;

    private final EsRecallService esRecallService;
    private final VectorRecallService vectorRecallService;
    private final RagFusionService ragFusionService;
    private final BotContentSyncService botContentSyncService;

    /** 有界双路召回，批量回源过滤后融合，输出与回源版本一致的正文。 */
    public List<BotExperienceDocVO> search(BotExperienceSearchRequest request) {
        int limit = request.limit() == null ? DEFAULT_LIMIT
                : Math.min(MAX_RECALL_PER_SOURCE, Math.max(1, request.limit()));
        List<RagCandidate> esCandidates;
        List<RagCandidate> vectorCandidates;
        RuntimeException esFailure = null;
        try {
            esCandidates = bounded(esRecallService.recallAcceptedAnswers(request.query(), MAX_RECALL_PER_SOURCE));
        } catch (RuntimeException failure) {
            log.warn("Bot 经验 ES 召回失败，尝试向量召回", failure);
            esFailure = failure;
            esCandidates = List.of();
        }
        try {
            vectorCandidates = bounded(vectorRecallService.recallAcceptedAnswers(request.query(), limit));
        } catch (RuntimeException failure) {
            if (esFailure != null) {
                if (esFailure != failure) {
                    failure.addSuppressed(esFailure);
                }
                throw failure;
            }
            log.warn("Bot 经验向量召回失败，使用 ES 候选", failure);
            vectorCandidates = List.of();
        }

        List<SourceKey> keys = Stream.concat(esCandidates.stream(), vectorCandidates.stream())
                .map(RagCandidate::getAnswerId).distinct()
                .map(answerId -> new SourceKey("ANSWER", "answer:" + answerId))
                .toList();
        if (keys.isEmpty()) {
            return List.of();
        }

        // 用回源的父帖 ID 排除当前帖子，避免用召回索引中的过期字段做判断。
        Map<Long, BotKnowledgeDocVO> documents = new HashMap<>();
        for (BotKnowledgeDocVO doc : botContentSyncService.resolveKnowledge(keys)) {
            if ("ANSWER".equals(doc.getDocKind()) && doc.getAnswerId() != null
                    && !Objects.equals(doc.getContentId(), request.excludeContentId())) {
                documents.put(doc.getAnswerId(), doc);
            }
        }
        return ragFusionService.fuseAcceptedAnswers(
                        retainResolved(esCandidates, documents), retainResolved(vectorCandidates, documents), limit)
                .stream()
                .map(candidate -> toExperienceDoc(documents.get(candidate.getAnswerId()), candidate))
                .toList();
    }

    private List<RagCandidate> bounded(List<RagCandidate> candidates) {
        return candidates.stream().limit(MAX_RECALL_PER_SOURCE)
                .filter(candidate -> "ANSWER".equals(candidate.getDocKind()) && candidate.getAnswerId() != null
                        && candidate.getAnswerId() > 0)
                .toList();
    }

    private List<RagCandidate> retainResolved(List<RagCandidate> candidates, Map<Long, BotKnowledgeDocVO> documents) {
        return candidates.stream().filter(candidate -> documents.containsKey(candidate.getAnswerId())).toList();
    }

    private BotExperienceDocVO toExperienceDoc(BotKnowledgeDocVO doc, RagCandidate candidate) {
        return new BotExperienceDocVO(doc.getSourceId(), doc.getDocId(), doc.getDocKind(), doc.getContentId(),
                doc.getAnswerId(), doc.getTitle(), doc.getQuestionContent(), doc.getContent(), doc.getCreateTime(),
                doc.getUpdateTime(), doc.getSourceVersion(), candidate.getSource(), candidate.getFusionScore());
    }
}
