package com.quanta.demo0.rag.controller.bot;

import com.quanta.demo0.platform.common.result.Result;
import com.quanta.demo0.platform.security.annotation.RateLimit;
import com.quanta.demo0.rag.model.BotExperienceDocVO;
import com.quanta.demo0.rag.model.BotExperienceSearchRequest;
import com.quanta.demo0.rag.retrieval.BotExperienceSearchService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/** RAG 域的 Bot 专用只读入口，发布当前可引用的社区经验资料。 */
@RestController
@RequestMapping("/bot/rag/experience")
@RequiredArgsConstructor
public class BotRagController {

    private final BotExperienceSearchService experienceSearchService;

    /** 搜索已采纳且通过实时回源验证的社区回答。 */
    @PostMapping("/search")
    @PreAuthorize("hasRole('BOT')")
    @RateLimit(scene = "bot-read", limit = 120, windowSeconds = 60, failClosed = false)
    public Result<List<BotExperienceDocVO>> search(@Valid @RequestBody BotExperienceSearchRequest request) {
        return Result.success(experienceSearchService.search(request));
    }
}
