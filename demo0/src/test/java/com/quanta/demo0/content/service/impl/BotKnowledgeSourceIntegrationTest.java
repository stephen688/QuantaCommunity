package com.quanta.demo0.content.service.impl;

import com.quanta.demo0.comment.entity.ContentComment;
import com.quanta.demo0.comment.mapper.CommentMapper;
import com.quanta.demo0.content.dto.BotKnowledgeResolveRequest.SourceKey;
import com.quanta.demo0.content.exception.ContentFailedException;
import com.quanta.demo0.content.vo.BotKnowledgeDocVO;
import com.quanta.demo0.platform.security.properties.QuantabotProperties;
import org.junit.jupiter.api.Test;
import org.mybatis.spring.boot.test.autoconfigure.MybatisTest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.jdbc.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.testcontainers.containers.MySQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@MybatisTest
@Testcontainers
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@Import({BotContentSyncServiceImpl.class, QuantabotProperties.class})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class BotKnowledgeSourceIntegrationTest {

    @Container
    static final MySQLContainer<?> MYSQL = new MySQLContainer<>("mysql:8.0.43")
            .withDatabaseName("demo")
            .withUsername("demo")
            .withPassword("demo")
            .withInitScript("db/bot-knowledge-source-schema.sql");

    @DynamicPropertySource
    static void dataSource(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", MYSQL::getJdbcUrl);
        registry.add("spring.datasource.username", MYSQL::getUsername);
        registry.add("spring.datasource.password", MYSQL::getPassword);
        registry.add("mybatis.mapper-locations", () -> "classpath*:/mapper/**/*.xml");
    }

    @Autowired
    private JdbcTemplate sql;

    @Autowired
    private BotContentSyncServiceImpl service;

    @Autowired
    private CommentMapper commentMapper;

    @Test
    void inventoryAndResolveShareCurrentEligibilityAndVersion() {
        sql.update("""
                INSERT INTO tb_content (content_id, content_type, title, content, audit_status, is_deleted)
                VALUES (1, 2, '选课', '问题正文', 1, 0), (2, 2, '撤下的问题', '', 2, 0),
                       (3, 1, '普通帖子', '', 1, 0), (4, 2, '另一个问题', '', 1, 0)
                """);
        sql.update("""
                INSERT INTO tb_question_answer
                    (answer_id, question_id, user_id, content, is_accepted, audit_status, is_deleted)
                VALUES (11, 1, 7, '原解释', 1, 1, 0), (12, 1, 8, '未采纳', 0, 1, 0),
                       (13, 1, 10000, 'Bot 回答', 1, 1, 0), (14, 2, 7, '问题已撤', 1, 1, 0),
                       (15, 3, 7, '普通帖回答', 1, 1, 0), (16, 4, 8, '第二条合格回答', 1, 1, 0),
                       (17, 4, 8, '回答自身已删', 1, 1, 1), (18, 4, 8, '回答未过审', 1, 0, 0)
                """);
        sql.update("""
                INSERT INTO tb_bot_policy_doc (id, doc_id, title, content, is_deleted)
                VALUES (20, 'policy:rules', '版规', '版规正文\n原文链接：https://example.edu/rules\n有效期至：2026-12-01', 0),
                       (21, 'policy:old', '撤下规则', '历史正文', 1)
                """);

        var first = service.getKnowledge("ANSWER", 0, 1);
        assertThat(first.items()).extracting(BotKnowledgeDocVO::getDocId).containsExactly("answer:11");
        assertThat(first.nextAfterId()).isEqualTo(11);
        assertThat(first.hasMore()).isTrue();
        assertThat(service.getKnowledge("ANSWER", 11, 1).items())
                .extracting(BotKnowledgeDocVO::getDocId).containsExactly("answer:16");
        assertThat(service.getKnowledge("POLICY", 0, 200).items())
                .extracting(BotKnowledgeDocVO::getDocId).containsExactly("policy:rules");

        var answer = new SourceKey("ANSWER", "answer:11");
        var policy = new SourceKey("POLICY", "policy:rules");
        assertThat(service.resolveKnowledge(List.of(answer, policy, new SourceKey("ANSWER", "answer:13"))))
                .extracting(BotKnowledgeDocVO::getDocId).containsExactlyInAnyOrder("answer:11", "policy:rules");
        var rule = service.resolveKnowledge(List.of(policy)).get(0);
        assertThat(rule.getSourceUrl()).isEqualTo("https://example.edu/rules");
        assertThat(rule.getValidUntil()).isEqualTo(java.time.LocalDate.of(2026, 12, 1));

        String initialVersion = first.items().get(0).getSourceVersion();
        assertThat(service.resolveKnowledge(List.of(answer)).get(0).getSourceVersion())
                .isEqualTo(initialVersion);
        sql.update("UPDATE tb_content SET title='新版选课' WHERE content_id=1");
        assertThat(service.resolveKnowledge(List.of(answer)).get(0).getSourceVersion())
                .isNotEqualTo(initialVersion);

        sql.update("UPDATE tb_question_answer SET is_accepted=(answer_id=12) WHERE answer_id IN (11,12)");
        assertThat(service.resolveKnowledge(List.of(answer))).isEmpty();
        assertThat(service.getKnowledge("ANSWER", 0, 200).items())
                .extracting(BotKnowledgeDocVO::getDocId).containsExactly("answer:12", "answer:16");
        sql.update("UPDATE tb_content SET is_deleted=1 WHERE content_id=1");
        assertThat(service.resolveKnowledge(List.of(new SourceKey("ANSWER", "answer:12")))).isEmpty();

        assertThat(service.getSync("1970-01-01", 1, 200).getItems()).isNotEmpty();
        assertThatThrownBy(() -> service.resolveKnowledge(List.of(new SourceKey("POST", "content:3"))))
                .isInstanceOf(ContentFailedException.class);
    }

    @Test
    void botFloorsAndBatchAncestorsHonorVisibility() {
        sql.update("""
                INSERT INTO tb_content (content_id, content_type, audit_status, is_deleted)
                VALUES (61, 2, 1, 0), (62, 2, 2, 0)
                """);
        sql.update("""
                INSERT INTO tb_question_answer (answer_id, question_id, audit_status, is_deleted)
                VALUES (71, 61, 1, 0), (72, 61, 2, 0), (73, 62, 1, 0)
                """);
        sql.update("""
                INSERT INTO tb_content_comment (comment_id, content_id, answer_id, audit_status, is_deleted)
                VALUES (81,61,71,1,0), (82,61,72,1,0), (83,61,71,0,0),
                    (84,61,71,1,1), (85,61,73,1,0), (86,62,73,1,0)
                """);
        assertThat(commentMapper.selectVisibleByIds(List.of(81L, 83L, 84L)))
                .extracting(ContentComment::getCommentId).containsExactly(81L);
        assertThat(commentMapper.countBotFloors(61L)).isEqualTo(1L);
        assertThat(commentMapper.selectBotFloorsAsc(61L, 0, 50))
                .extracting(ContentComment::getCommentId).containsExactly(81L);
        assertThat(commentMapper.selectBotFloorsDesc(61L, 0, 50))
                .extracting(ContentComment::getCommentId).containsExactly(81L);
        assertThat(commentMapper.selectBotFloorsAsc(62L, 0, 50)).isEmpty();
    }
}
