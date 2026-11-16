package com.quanta.demo0.rag.generation;

import com.quanta.demo0.rag.model.RagCandidate;
import com.quanta.demo0.rag.properties.RagProperties;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

/** 总结缓存不能复用已从参考材料移除的片段。 */
class RagSummaryCacheKeyBuilderTests {

    @Test
    void removingAnAnswerPassageChangesTheKeyEvenWhenTheParentAndBestHitAreUnchanged() {
        var keys = new RagSummaryCacheKeyBuilder();
        var properties = new RagProperties();
        var before = RagCandidate.builder().contentId(7L).docKind("POST")
                .title("操作系统").contentSnippet("已通过的帖子\n---\n刚被驳回的回答").build();
        var after = RagCandidate.builder().contentId(7L).docKind("POST")
                .title("操作系统").contentSnippet("已通过的帖子").build();

        assertThat(keys.buildCacheKey("课程", 2, List.of(before), properties))
                .isNotEqualTo(keys.buildCacheKey("课程", 2, List.of(after), properties));
    }
}
