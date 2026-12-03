package com.quanta.demo0.content.vo;

import java.util.List;

/** 内容域的政策变更分页，下一游标指向本页最后一条已交付的记录。 */
public record BotPolicyChangePageVO(
        List<BotPolicyChangeVO> items, boolean hasMore, String nextUpdateTime, Long nextId) {
}
