package com.quanta.demo0.content.service.impl;

import com.quanta.demo0.content.mapper.BotContentSyncMapper;
import com.quanta.demo0.content.dto.BotKnowledgeResolveRequest.SourceKey;
import com.quanta.demo0.content.entity.BotPolicyDoc;
import com.quanta.demo0.content.vo.BotPolicyChangeVO;
import org.apache.ibatis.builder.xml.XMLMapperBuilder;
import org.apache.ibatis.session.Configuration;
import java.time.LocalDateTime;
import java.util.Map;
import com.quanta.demo0.content.vo.BotKnowledgeDocVO;
import com.quanta.demo0.platform.security.properties.QuantabotProperties;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/** 内容域政策元数据和增量同步回归测试。 */
class BotContentSyncPolicyMetadataTest {
    private final BotContentSyncMapper mapper = mock(BotContentSyncMapper.class);
    private final BotContentSyncServiceImpl service =
            new BotContentSyncServiceImpl(mapper, new QuantabotProperties());

    @Test
    void parsesTopicsAliasesAndFlagsExplicitInvalidDate() {
        String body = "主题：门禁,宿舍、门禁；安全\n别名: 归寝，晚归;归寝\n生效日期：2026-02-30\n有效期至: 2026-12-31";
        when(mapper.selectKnowledgePolicies(0, 2, null)).thenReturn(List.of(snapshot(body)));

        BotKnowledgeDocVO result = service.getKnowledge("POLICY", 0, 1).items().get(0);

        assertThat(result.getTopics()).containsExactly("门禁", "宿舍", "安全");
        assertThat(result.getAliases()).containsExactly("归寝", "晚归");
        assertThat(result.isValidityInvalid()).isTrue();
        assertThat(result.getValidFrom()).isNull();
        assertThat(result.getValidUntil()).hasToString("2026-12-31");
    }

    @Test
    void missingDatesAreValidAndVersionRetainsLegacyHash() {
        when(mapper.selectKnowledgePolicies(0, 2, null)).thenReturn(List.of(snapshot("正文")));

        BotKnowledgeDocVO result = service.getKnowledge("POLICY", 0, 1).items().get(0);

        assertThat(result.getTopics()).isEmpty();
        assertThat(result.getAliases()).isEmpty();
        assertThat(result.isValidityInvalid()).isFalse();
        assertThat(result.getSourceVersion()).isEqualTo(
                "705013199d0e4ee718c467293a49471c8b598705713da5667688f267b5e7389b");
    }

    @Test
    void returnsSameSecondIdsAndDeletionAcrossPagesWithoutAdvancingPastDeliveredRows() {
        LocalDateTime updated = LocalDateTime.of(2026, 11, 30, 10, 0);
        BotPolicyDoc active = BotPolicyDoc.builder().id(1L).docId("policy-campus")
                .title("校规").content("正文").isDeleted(0)
                .createTime(LocalDateTime.of(2026, 11, 29, 9, 0)).updateTime(updated).build();
        BotPolicyDoc deleted = BotPolicyDoc.builder().id(2L).docId("policy-old")
                .isDeleted(1).updateTime(updated).build();
        when(mapper.selectPolicyChanges(null, 0L, 2)).thenReturn(List.of(active, deleted));
        when(mapper.selectPolicyChanges(updated, 1L, 2)).thenReturn(List.of(deleted));
        when(mapper.selectPolicyChanges(updated, 2L, 2)).thenReturn(List.of());
        when(mapper.selectKnowledgePolicies(0, 0, List.of("policy-campus")))
                .thenReturn(List.of(snapshot("正文")));

        var first = service.listPolicyChanges(null, 0, 1);
        var second = service.listPolicyChanges(updated, first.nextId(), 1);
        var empty = service.listPolicyChanges(updated, second.nextId(), 1);

        assertThat(first.hasMore()).isTrue();
        assertThat(first.nextUpdateTime()).isEqualTo("2026-11-30 10:00:00");
        assertThat(first.items()).extracting(BotPolicyChangeVO::docId).containsExactly("policy-campus");
        BotKnowledgeDocVO resolved = service.resolveKnowledge(List.of(new SourceKey("POLICY", "policy-campus"))).get(0);
        assertThat(first.items().get(0).doc()).isEqualTo(resolved);
        assertThat(second.hasMore()).isFalse();
        assertThat(second.items()).containsExactly(
                new BotPolicyChangeVO(2L, "policy-old", true, "2026-11-30 10:00:00", null));
        assertThat(empty.items()).isEmpty();
        assertThat(empty.nextId()).isEqualTo(2L);
        assertThat(empty.nextUpdateTime()).isEqualTo(first.nextUpdateTime());
    }

    @Test
    void mapperPaginatesWithStrictCompositeCursorAndNoDeletionFilter() throws Exception {
        Configuration configuration = new Configuration();
        String resource = "mapper/content/BotContentSyncMapper.xml";
        try (var input = getClass().getClassLoader().getResourceAsStream(resource)) {
            new XMLMapperBuilder(input, configuration, resource, configuration.getSqlFragments()).parse();
        }
        var statement = configuration.getMappedStatement(BotContentSyncMapper.class.getName() + ".selectPolicyChanges");
        var bound = statement.getBoundSql(Map.of("afterUpdateTime", LocalDateTime.of(2026, 11, 30, 10, 0),
                "afterId", 1L, "limit", 2));
        assertThat(bound.getSql().replaceAll("\\s+", " "))
                .contains("WHERE (? IS NULL OR update_time > ? OR (update_time = ? AND id > ?))")
                .contains("ORDER BY update_time ASC, id ASC LIMIT ?")
                .doesNotContain("WHERE is_deleted", "AND is_deleted", "OR is_deleted");
        assertThat(bound.getParameterMappings()).extracting(mapping -> mapping.getProperty())
                .containsExactly("afterUpdateTime", "afterUpdateTime", "afterUpdateTime", "afterId", "limit");
    }

    private BotKnowledgeDocVO snapshot(String body) {
        BotKnowledgeDocVO doc = new BotKnowledgeDocVO();
        doc.setSourceId(1L);
        doc.setDocKind("POLICY");
        doc.setDocId("policy-campus");
        doc.setTitle("校规");
        doc.setContent(body);
        doc.setCreateTime("2026-11-29 09:00:00");
        doc.setUpdateTime("2026-11-30 10:00:00");
        return doc;
    }
}
