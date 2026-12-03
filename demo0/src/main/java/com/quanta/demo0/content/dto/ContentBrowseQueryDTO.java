package com.quanta.demo0.content.dto;

import lombok.Data;

/** Web 帖子列表查询，筛选条件在分页前应用。 */
@Data
public class ContentBrowseQueryDTO {
    private String topicId;
    private Integer contentType;
    private String answerStatus = "ALL";
    private String sort = "NEW";
    private Integer current = 1;
    private Integer size = 12;
}
