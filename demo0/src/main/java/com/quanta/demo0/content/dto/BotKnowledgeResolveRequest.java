package com.quanta.demo0.content.dto;

import java.util.List;

/** 按来源业务键批量读取当前可引用资料。 */
public record BotKnowledgeResolveRequest(List<SourceKey> sources) {
    public record SourceKey(String docKind, String docId) {
    }
}
