package com.quanta.demo0.search.es.query;

import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class ElasticsearchQueryFactoryTest {
    private final ElasticsearchQueryFactory factory = new ElasticsearchQueryFactory();

    @Test
    void sortsTheFullResultSetBeforePaginationAndKeepsLegacyOrdering() {
        assertThat(factory.contentSearch("Spring", null, 0, 10).sort().get(0).field().field())
                .isEqualTo("_score");
        assertThat(factory.contentSearch("Spring", 2, 10, 10, "latest").sort())
                .extracting(sort -> sort.field().field()).containsExactly("createTime", "contentId");
        assertThat(factory.contentSearch("Spring", 2, 10, 10, "hot").sort())
                .extracting(sort -> sort.field().field()).containsExactly("liked", "createTime", "contentId");
    }
}
