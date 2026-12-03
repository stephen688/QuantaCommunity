package com.quanta.demo0.content.vo;

import java.util.List;

public record BotKnowledgePageVO(List<BotKnowledgeDocVO> items, long nextAfterId, boolean hasMore) {
}
