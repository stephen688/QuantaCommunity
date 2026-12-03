package com.quanta.demo0.content.vo;

/**
 * 内容域的政策同步变更。外层按数据库 ID 标识，doc 为空表示软删墓碑；
 * 活跃快照保留政策业务键，供库存对账和实时回源复用。
 */
public record BotPolicyChangeVO(
        long sourceId, String docId, boolean deleted, String updateTime, BotKnowledgeDocVO doc) {
}
