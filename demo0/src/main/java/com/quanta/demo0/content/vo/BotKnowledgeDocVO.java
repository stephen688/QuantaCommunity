package com.quanta.demo0.content.vo;

import com.fasterxml.jackson.annotation.JsonFormat;
import lombok.Data;

import java.time.LocalDate;

/** 新版库存与实时回源共用的来源快照。 */
@Data
public class BotKnowledgeDocVO {
    private long sourceId;
    private String docId;
    private String docKind;
    private Long contentId;
    private Long answerId;
    private String title;
    private String questionContent;
    private String content;
    private String createTime;
    private String updateTime;
    private String sourceVersion;
    private String sourceUrl;
    @JsonFormat(shape = JsonFormat.Shape.STRING, pattern = "yyyy-MM-dd")
    private LocalDate validFrom;
    @JsonFormat(shape = JsonFormat.Shape.STRING, pattern = "yyyy-MM-dd")
    private LocalDate validUntil;
    private String scope;
    /** 政策主题标签列表（缺省为空列表）。 */
    private java.util.List<String> topics;
    /** 政策别名/关键词列表（缺省为空列表）。 */
    private java.util.List<String> aliases;
    /** 原文显式填写了生效日期或有效期至但解析失败时置 true，消费端必须按无效政策拒采。 */
    private boolean validityInvalid;
}
