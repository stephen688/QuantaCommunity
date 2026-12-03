package com.quanta.demo0.platform.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.quanta.demo0.answer.controller.user.AnswerController;
import com.quanta.demo0.answer.dto.AnswerDTO;
import com.quanta.demo0.answer.entity.QuestionAnswer;
import com.quanta.demo0.answer.mapper.QuestionMapper;
import com.quanta.demo0.answer.mq.producer.AnswerEventProducer;
import com.quanta.demo0.answer.service.AnswerAuditService;
import com.quanta.demo0.answer.service.AnswerQueryService;
import com.quanta.demo0.answer.service.impl.AnswerCommandServiceImpl;
import com.quanta.demo0.answer.vo.AnswerVO;
import com.quanta.demo0.content.service.ContentQueryService;
import com.quanta.demo0.content.vo.ContentSnapshotVO;
import com.quanta.demo0.interaction.service.AnswerInteractionService;
import com.quanta.demo0.moderation.properties.AliyunModerationProperties;
import com.quanta.demo0.moderation.utils.SensitiveWordChecker;
import com.quanta.demo0.notification.mq.producer.NotificationEventProducer;
import com.quanta.demo0.platform.security.annotation.RateLimit;
import com.quanta.demo0.platform.security.config.SecurityConfiguration;
import com.quanta.demo0.platform.security.filter.OptionalJwtAuthenticationFilter;
import com.quanta.demo0.platform.security.handler.SecurityAccessDeniedHandler;
import com.quanta.demo0.platform.security.handler.SecurityAuthenticationEntryPoint;
import com.quanta.demo0.platform.security.model.AuthenticatedUser;
import com.quanta.demo0.platform.security.properties.JwtProperties;
import com.quanta.demo0.platform.security.properties.QuantabotProperties;
import com.quanta.demo0.platform.security.properties.SecurityProperties;
import com.quanta.demo0.platform.security.service.TokenAuthenticationService;
import com.quanta.demo0.platform.web.handler.GlobalExceptionHandler;
import com.quanta.demo0.platform.web.idempotency.service.SubmissionService;
import com.quanta.demo0.rag.vector.AnswerVectorSyncService;
import com.quanta.demo0.search.mq.producer.SearchEventProducer;
import com.quanta.demo0.user.service.UserQueryService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.context.junit.jupiter.SpringJUnitConfig;
import org.springframework.test.context.web.WebAppConfiguration;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.web.context.WebApplicationContext;
import org.springframework.web.servlet.config.annotation.EnableWebMvc;

import java.util.Set;
import java.util.function.Supplier;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.nullable;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.setup.SecurityMockMvcConfigurers.springSecurity;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;
import static org.springframework.test.web.servlet.setup.MockMvcBuilders.webAppContextSetup;

/** 回答域发布入口的真实过滤链、方法授权和命令服务身份保护测试。 */
@SpringJUnitConfig(BotAnswerAuthorizationTests.AnswerConfiguration.class)
@WebAppConfiguration
public class BotAnswerAuthorizationTests {
    @Autowired private WebApplicationContext context;
    @MockitoBean private TokenAuthenticationService tokens;
    @MockitoBean private SubmissionService submission;
    @MockitoBean private QuestionMapper questions;
    @MockitoBean private ContentQueryService contents;
    @MockitoBean private SensitiveWordChecker sensitiveWordChecker;
    @MockitoBean private UserQueryService userQueryService;
    @MockitoBean private AnswerAuditService answerAuditService;
    @MockitoBean private AnswerInteractionService answerInteractionService;
    @MockitoBean private AnswerQueryService answerQueryService;
    @MockitoBean private AnswerEventProducer answerEventProducer;
    @MockitoBean private NotificationEventProducer notificationEventProducer;
    @MockitoBean private SearchEventProducer searchEventProducer;
    @MockitoBean private AnswerVectorSyncService answerVectorSyncService;
    @MockitoBean private StringRedisTemplate redis;

    private MockMvc mvc;

    @BeforeEach
    void setUp() {
        mvc = webAppContextSetup(context).apply(springSecurity()).build();
        var question = ContentSnapshotVO.builder().contentId(41L).contentType(2).auditStatus(1).build();
        when(contents.getContentSnapshot(41L)).thenReturn(question);
        when(contents.lockContentSnapshot(41L)).thenReturn(question);
        when(submission.execute(eq("answer-publish"), nullable(String.class), any(AnswerDTO.class),
                eq(AnswerVO.class), any())).thenAnswer(call -> call.<Supplier<AnswerVO>>getArgument(4).get());
        doAnswer(call -> {
            QuestionAnswer answer = call.getArgument(0);
            answer.setAnswerId(91L);
            return null;
        }).when(questions).insertAnswer(any(QuestionAnswer.class));
    }

    @Test
    void verifiedUserCanPublish() throws Exception {
        publish(17L, "USER", "VERIFIED_USER").andExpect(status().isOk())
                .andExpect(jsonPath("$.data.answerId").value(91))
                .andExpect(jsonPath("$.data.userId").value(17));
    }

    @Test
    void configuredBotCanPublish() throws Exception {
        publish(10000L, "BOT").andExpect(status().isOk())
                .andExpect(jsonPath("$.data.answerId").value(91))
                .andExpect(jsonPath("$.data.userId").value(10000));
    }

    @Test
    void unverifiedHumanIsDeniedBeforeSubmission() throws Exception {
        publish(17L, "USER").andExpect(status().isForbidden()).andExpect(jsonPath("$.code").value(403));
        verifyNoInteractions(submission, questions);
    }

    @Test
    void botRoleOnTheWrongAccountIsDeniedBeforeAnyWrite() throws Exception {
        publish(17L, "BOT").andExpect(status().isForbidden()).andExpect(jsonPath("$.code").value(403));
        verifyNoInteractions(questions, contents);
    }

    @Test
    void botUsesDedicatedPublishQuota() throws Exception {
        var rateLimit = AnswerController.class.getMethod("publishAnswer", AnswerDTO.class, String.class)
                .getAnnotation(RateLimit.class);
        assertThat(rateLimit.scene()).isEqualTo("answer-publish");
        assertThat(rateLimit.botLimit()).isEqualTo(6);
    }

    private ResultActions publish(long userId, String... roles) throws Exception {
        when(tokens.authenticate(anyString())).thenReturn(testUser(userId, roles));
        return mvc.perform(post("/answer/publish").header("Authorization", "Bearer test-token")
                .contentType("application/json").content("""
                        {"questionId":41,"content":"可以从教务系统提交申请。"}
                        """));
    }

    public static AuthenticatedUser testUser(long userId, String... roles) {
        return AuthenticatedUser.builder().userId(userId).roles(Set.of(roles)).authorities(Set.of())
                .verified(Set.of(roles).contains("VERIFIED_USER")).admin(false).accountStatus(0).build();
    }

    /** 最小真实 HTTP 安全配置，两组测试共享生产过滤器和授权规则。 */
    @Configuration(proxyBeanMethods = false)
    @EnableWebMvc
    @EnableWebSecurity
    @Import({SecurityConfiguration.class, OptionalJwtAuthenticationFilter.class,
            SecurityAuthenticationEntryPoint.class, SecurityAccessDeniedHandler.class})
    public static class HttpSecurityFixture {
        @Bean JwtProperties jwtProperties() {
            JwtProperties properties = new JwtProperties();
            properties.setUserTokenName("Authorization");
            return properties;
        }

        @Bean SecurityProperties securityProperties() {
            return new SecurityProperties();
        }

        @Bean QuantabotProperties quantabotProperties() {
            return new QuantabotProperties();
        }

        @Bean ObjectMapper objectMapper() {
            return new ObjectMapper().findAndRegisterModules();
        }
    }

    @Configuration(proxyBeanMethods = false)
    @Import({HttpSecurityFixture.class, AnswerController.class, AnswerCommandServiceImpl.class,
            GlobalExceptionHandler.class})
    static class AnswerConfiguration {
        @Bean AliyunModerationProperties moderationProperties() {
            return new AliyunModerationProperties();
        }
    }
}
