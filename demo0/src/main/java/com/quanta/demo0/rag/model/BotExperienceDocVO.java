package com.quanta.demo0.rag.model;

/** RAG 域的经验检索结果，正文和版本来自同一权威回源快照。 */
public record BotExperienceDocVO(
        long sourceId,
        String docId,
        String docKind,
        Long contentId,
        Long answerId,
        String title,
        String questionContent,
        String content,
        String createTime,
        String updateTime,
        String sourceVersion,
        String source,
        double fusionScore) {
}
