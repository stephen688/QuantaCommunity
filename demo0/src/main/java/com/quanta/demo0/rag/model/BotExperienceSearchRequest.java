package com.quanta.demo0.rag.model;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

/** RAG 域的 Bot 经验检索请求，支持排除当前所在帖子。 */
public record BotExperienceSearchRequest(
        @NotBlank @Size(max = 2000) String query,
        @Positive Integer limit,
        @Positive Long excludeContentId) {
}
