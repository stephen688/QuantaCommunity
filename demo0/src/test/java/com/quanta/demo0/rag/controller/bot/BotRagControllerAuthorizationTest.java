package com.quanta.demo0.rag.controller.bot;

import com.quanta.demo0.comment.controller.bot.BotCommentController;
import com.quanta.demo0.platform.security.BotAnswerAuthorizationTests;
import com.quanta.demo0.platform.security.annotation.RateLimit;
import com.quanta.demo0.platform.security.enums.TokenAuthenticationFailureReason;
import com.quanta.demo0.platform.security.exception.TokenAuthenticationException;
import com.quanta.demo0.platform.security.service.TokenAuthenticationService;
import com.quanta.demo0.rag.model.BotExperienceDocVO;
import com.quanta.demo0.rag.model.BotExperienceSearchRequest;
import com.quanta.demo0.rag.retrieval.BotExperienceSearchService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.context.junit.jupiter.SpringJUnitConfig;
import org.springframework.test.context.web.WebAppConfiguration;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.web.context.WebApplicationContext;

import java.util.List;

import static com.quanta.demo0.platform.security.BotAnswerAuthorizationTests.testUser;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.setup.SecurityMockMvcConfigurers.springSecurity;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;
import static org.springframework.test.web.servlet.setup.MockMvcBuilders.webAppContextSetup;

/** RAG 域经验检索的生产安全链和 Bot 只读方法限流声明测试。 */
@SpringJUnitConfig(BotRagControllerAuthorizationTest.HttpConfiguration.class)
@WebAppConfiguration
class BotRagControllerAuthorizationTest {
    private static final String PATH = "/bot/rag/experience/search";
    private static final String BODY = "{\"query\":\"选课\",\"limit\":3}";

    @Autowired private WebApplicationContext context;
    @MockitoBean private TokenAuthenticationService tokens;
    @MockitoBean private BotExperienceSearchService search;
    private MockMvc mvc;

    @BeforeEach
    void setUp() {
        mvc = webAppContextSetup(context).apply(springSecurity()).build();
    }

    @Test
    void normalUserAndRoleAssignedToTheWrongAccountAreForbidden() throws Exception {
        when(tokens.authenticate("normal")).thenReturn(testUser(3L, "USER"));
        when(tokens.authenticate("mismatch")).thenReturn(testUser(3L, "BOT"));
        when(tokens.authenticate("no-role")).thenReturn(testUser(10000L, "USER"));
        for (String token : List.of("normal", "mismatch", "no-role")) {
            mvc.perform(post(PATH).header("Authorization", "Bearer " + token)
                            .contentType("application/json").content(BODY))
                    .andExpect(status().isForbidden()).andExpect(jsonPath("$.code").value(403));
        }
        verifyNoInteractions(search);
    }

    @Test
    void invalidOrMissingTokenIsUnauthorized() throws Exception {
        when(tokens.authenticate("expired")).thenThrow(
                new TokenAuthenticationException(TokenAuthenticationFailureReason.TOKEN_EXPIRED, "expired"));
        mvc.perform(post(PATH).contentType("application/json").content(BODY))
                .andExpect(status().isUnauthorized()).andExpect(jsonPath("$.code").value(401));
        mvc.perform(post(PATH).header("Authorization", "Bearer expired")
                        .contentType("application/json").content(BODY))
                .andExpect(status().isUnauthorized()).andExpect(jsonPath("$.code").value(401));
        verifyNoInteractions(search);
    }

    @Test
    void configuredBotCanReadExperienceResults() throws Exception {
        when(tokens.authenticate("configured")).thenReturn(testUser(10000L, "BOT"));
        when(search.search(new BotExperienceSearchRequest("选课", 3, null))).thenReturn(List.of(
                new BotExperienceDocVO(4L, "answer:4", "ANSWER", 7L, 4L, "选课", "如何选课？",
                        "历史经验", null, null, "version", "ES", 0.01)));

        mvc.perform(post(PATH).header("Authorization", "Bearer configured")
                        .contentType("application/json").content(BODY))
                .andExpect(status().isOk()).andExpect(jsonPath("$.code").value(200))
                .andExpect(jsonPath("$.data[0].docId").value("answer:4"))
                .andExpect(jsonPath("$.data[0].sourceVersion").value("version"));
    }

    @Test
    void readQuotasAreMethodScopedAndPostContextUsesItsOwnScene() throws Exception {
        var rag = BotRagController.class.getMethod("search", BotExperienceSearchRequest.class)
                .getDeclaredAnnotation(RateLimit.class);
        var post = BotCommentController.class.getMethod("postContext", Long.class)
                .getDeclaredAnnotation(RateLimit.class);
        assertThat(rag.scene()).isEqualTo("bot-read");
        assertThat(rag.limit()).isEqualTo(120);
        assertThat(rag.windowSeconds()).isEqualTo(60);
        assertThat(rag.failClosed()).isFalse();
        assertThat(post.scene()).isEqualTo("bot-post-read");
        assertThat(post.limit()).isEqualTo(60);
        assertThat(post.windowSeconds()).isEqualTo(60);
        assertThat(post.failClosed()).isFalse();
    }

    @Configuration(proxyBeanMethods = false)
    @Import({BotAnswerAuthorizationTests.HttpSecurityFixture.class, BotRagController.class})
    static class HttpConfiguration {
    }
}
