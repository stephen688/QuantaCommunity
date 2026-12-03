package com.quanta.demo0.content.vo;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.quanta.demo0.content.enums.ContentDetailState;

/**
 * 详情公共快照或负缓存结论。时间字段仅用于已回填的 FOUND 条目，兼容不带时间的旧 JSON。
 */
public record ContentDetailCacheEntry(
        ContentDetailState state,
        ContentDetailSnapshot snapshot,
        @JsonInclude(JsonInclude.Include.NON_NULL) Long refreshAtEpochMillis,
        @JsonInclude(JsonInclude.Include.NON_NULL) Long expiresAtEpochMillis
) {
    public ContentDetailCacheEntry(ContentDetailState state, ContentDetailSnapshot snapshot) {
        this(state, snapshot, null, null);
    }
}
