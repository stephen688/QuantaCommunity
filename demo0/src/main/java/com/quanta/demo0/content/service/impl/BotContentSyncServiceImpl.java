package com.quanta.demo0.content.service.impl;

import com.quanta.demo0.content.dto.BotKnowledgeResolveRequest.SourceKey;
import com.quanta.demo0.content.vo.BotKnowledgeDocVO;
import com.quanta.demo0.content.vo.BotKnowledgePageVO;
import com.quanta.demo0.content.vo.BotPolicyChangePageVO;
import com.quanta.demo0.content.vo.BotPolicyChangeVO;
import com.quanta.demo0.content.vo.BotSyncDocVO;
import com.quanta.demo0.platform.security.properties.QuantabotProperties;
import com.quanta.demo0.content.vo.BotSyncPageVO;
import com.quanta.demo0.content.dto.BotPolicyDocDTO;
import com.quanta.demo0.content.entity.BotPolicyDoc;
import com.quanta.demo0.content.exception.ContentFailedException;
import com.quanta.demo0.content.mapper.BotContentSyncMapper;
import com.quanta.demo0.content.service.BotContentSyncService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;

/** 三源内容同步实现，使用 update_time 大于等于水位线保证宁重不漏。 */

/**
 * 教学补充（三源的 SQL 口径见 BotContentSyncMapper 的类注释，HTTP 契约见
 * BotContentController.sync 的说明，这里讲服务层自己扛的设计决策）：
 *
 * ============================================================
 * 【同步协议的容错根基：服务端"宁重不漏" × 消费端"幂等 upsert"】
 * ============================================================
 * 这两个设计互为前提，拆开看哪一半都站不住：
 *   - 服务端敢用 >= 水位线 + offset 分页（两处都会重复下发），是因为约定
 *     QuantaBot 按 docId 幂等 upsert —— **重一条只是白覆盖一次，
 *     漏一条却是 Bot 知识库静默缺失，没有任何机制能发现它**；
 *   - Bot 敢无脑覆盖，是因为服务端每次下发的都是该文档的完整最新快照
 *     （title/content/status 全量字段），而不是难以对账的"变更指令"。
 * 想做"精确一次"就得让服务端记住每个消费方的同步进度 —— 游标状态的持久化、
 * 消费方掉线/重置的处理，复杂度远超本场景收益。
 * **跨系统同步：简单可重复 > 精确但脆弱。**
 */
@Service
@Slf4j
@RequiredArgsConstructor
public class BotContentSyncServiceImpl implements BotContentSyncService {

    private static final DateTimeFormatter DATE_TIME =
            DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");
    private static final DateTimeFormatter DATE_ONLY = DateTimeFormatter.ofPattern("yyyy-MM-dd");
    private static final int MAX_PAGE_SIZE = 200;

    private static final int MAX_RESOLVE_SOURCES = 50;
    private static final Pattern ANSWER_KEY = Pattern.compile("answer:[1-9][0-9]{0,18}");
    private static final Pattern POLICY_METADATA = Pattern.compile(
            "(?m)^\\h*(原文链接|生效日期|有效期至|适用范围|主题|别名)[：:]\\h*([^\\r\\n]*)");
    private static final Pattern POLICY_LABEL_SEPARATOR = Pattern.compile("[,，、;；]");

    private final BotContentSyncMapper botContentSyncMapper;
    private final QuantabotProperties quantabotProperties;

    @Override
    public BotKnowledgePageVO getKnowledge(String kind, long afterId, int pageSize) {
        if (afterId < 0) {
            throw new ContentFailedException("afterId 必须为非负数");
        }
        int size = Math.min(Math.max(pageSize, 1), MAX_PAGE_SIZE);
        List<BotKnowledgeDocVO> rows = switch (kind) {
            case "ANSWER" -> botContentSyncMapper.selectKnowledgeAnswers(
                    quantabotProperties.getBotUserId(), afterId, size + 1, null);
            case "POLICY" -> botContentSyncMapper.selectKnowledgePolicies(afterId, size + 1, null);
            default -> throw new ContentFailedException("kind 只支持 ANSWER 或 POLICY");
        };
        List<BotKnowledgeDocVO> items = rows.stream().limit(size).map(this::withVersion).toList();
        long nextAfterId = items.isEmpty() ? afterId : items.get(items.size() - 1).getSourceId();
        return new BotKnowledgePageVO(items, nextAfterId, rows.size() > size);
    }

    @Override
    public List<BotKnowledgeDocVO> resolveKnowledge(List<SourceKey> sources) {
        if (sources == null || sources.size() > MAX_RESOLVE_SOURCES) {
            throw new ContentFailedException("sources 必须为数组且最多包含 50 个文档键");
        }
        Set<Long> answerIds = new LinkedHashSet<>();
        Set<String> policyIds = new LinkedHashSet<>();
        for (SourceKey source : sources) {
            if (source == null || source.docId() == null || source.docId().isBlank()
                    || source.docId().length() > 64) {
                throw new ContentFailedException("文档键非法");
            }
            if ("POLICY".equals(source.docKind())) {
                policyIds.add(source.docId());
            } else if ("ANSWER".equals(source.docKind()) && ANSWER_KEY.matcher(source.docId()).matches()) {
                try {
                    answerIds.add(Long.valueOf(source.docId().substring("answer:".length())));
                } catch (NumberFormatException exc) {
                    throw new ContentFailedException("回答文档键超出 ID 范围");
                }
            } else {
                throw new ContentFailedException("文档键只支持 POLICY 或 ANSWER");
            }
        }
        List<BotKnowledgeDocVO> rows = new ArrayList<>();
        if (!answerIds.isEmpty()) {
            rows.addAll(botContentSyncMapper.selectKnowledgeAnswers(
                    quantabotProperties.getBotUserId(), 0, 0, List.copyOf(answerIds)));
        }
        if (!policyIds.isEmpty()) {
            rows.addAll(botContentSyncMapper.selectKnowledgePolicies(0, 0, List.copyOf(policyIds)));
        }
        return rows.stream().map(this::withVersion).toList();
    }

    /** 用额外一行判断是否有下一页，游标推进到已交付的最后一条。 */
    @Override
    public BotPolicyChangePageVO listPolicyChanges(LocalDateTime afterUpdateTime, long afterId, int limit) {
        if (afterId < 0) {
            throw new ContentFailedException("afterId 必须为非负数");
        }
        int size = Math.min(Math.max(limit, 1), MAX_PAGE_SIZE);
        List<BotPolicyDoc> rows = botContentSyncMapper.selectPolicyChanges(afterUpdateTime, afterId, size + 1);
        List<BotPolicyChangeVO> items = rows.stream().limit(size).map(this::toPolicyChange).toList();
        if (items.isEmpty()) {
            return new BotPolicyChangePageVO(items, false,
                    afterUpdateTime == null ? null : afterUpdateTime.format(DATE_TIME), afterId);
        }
        BotPolicyChangeVO last = items.get(items.size() - 1);
        return new BotPolicyChangePageVO(items, rows.size() > size, last.updateTime(), last.sourceId());
    }

    /** 外层行键用于处理墓碑，内层快照保留可回源的政策业务键和版本。 */
    private BotPolicyChangeVO toPolicyChange(BotPolicyDoc row) {
        String updateTime = row.getUpdateTime().format(DATE_TIME);
        boolean deleted = !Integer.valueOf(0).equals(row.getIsDeleted());
        BotKnowledgeDocVO doc = null;
        if (!deleted) {
            doc = new BotKnowledgeDocVO();
            doc.setSourceId(row.getId());
            doc.setDocId(row.getDocId());
            doc.setDocKind("POLICY");
            doc.setTitle(row.getTitle());
            doc.setContent(row.getContent());
            doc.setCreateTime(row.getCreateTime().format(DATE_TIME));
            doc.setUpdateTime(updateTime);
            withVersion(doc);
        }
        return new BotPolicyChangeVO(row.getId(), row.getDocId(), deleted, updateTime, doc);
    }

    /** 将政策元数据补进快照，SHA-256 输入沿用库存和回源契约。 */
    private BotKnowledgeDocVO withVersion(BotKnowledgeDocVO doc) {
        doc.setTopics(List.of());
        doc.setAliases(List.of());
        if ("POLICY".equals(doc.getDocKind())) {
            applyPolicyMetadata(doc);
        }
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            for (Object field : new Object[]{doc.getDocKind(), doc.getDocId(), doc.getContentId(),
                    doc.getAnswerId(), doc.getTitle(), doc.getQuestionContent(), doc.getContent(),
                    doc.getCreateTime(), doc.getUpdateTime()}) {
                String value = String.valueOf(field);
                digest.update((value.length() + ":" + value).getBytes(StandardCharsets.UTF_8));
            }
            doc.setSourceVersion(HexFormat.of().formatHex(digest.digest()));
            return doc;
        } catch (NoSuchAlgorithmException exc) {
            throw new IllegalStateException("SHA-256 unavailable", exc);
        }
    }

    /** 空日期代表未指定，任何显式非法日期都使整份政策不可引用。 */
    private void applyPolicyMetadata(BotKnowledgeDocVO doc) {
        Set<String> topics = new LinkedHashSet<>();
        Set<String> aliases = new LinkedHashSet<>();
        var metadata = POLICY_METADATA.matcher(doc.getContent());
        while (metadata.find()) {
            String value = metadata.group(2).strip();
            switch (metadata.group(1)) {
                case "原文链接" -> doc.setSourceUrl(httpUrl(value));
                case "生效日期", "有效期至" -> {
                    LocalDate date = explicitDate(value);
                    if (!value.isEmpty() && date == null) {
                        doc.setValidityInvalid(true);
                    }
                    if ("生效日期".equals(metadata.group(1))) {
                        doc.setValidFrom(date);
                    } else {
                        doc.setValidUntil(date);
                    }
                }
                case "适用范围" -> doc.setScope(value);
                case "主题", "别名" -> {
                    Set<String> labels = "主题".equals(metadata.group(1)) ? topics : aliases;
                    POLICY_LABEL_SEPARATOR.splitAsStream(value).map(String::strip)
                            .filter(label -> !label.isEmpty()).forEach(labels::add);
                }
                default -> throw new IllegalStateException("未知资料元数据");
            }
        }
        doc.setTopics(List.copyOf(topics));
        doc.setAliases(List.copyOf(aliases));
    }

    private LocalDate explicitDate(String value) {
        if (value.isEmpty()) {
            return null;
        }
        try {
            return LocalDate.parse(value);
        } catch (DateTimeParseException exc) {
            return null;
        }
    }

    private String httpUrl(String value) {
        try {
            URI uri = URI.create(value);
            return uri.getHost() != null && uri.getUserInfo() == null
                    && ("https".equalsIgnoreCase(uri.getScheme()) || "http".equalsIgnoreCase(uri.getScheme()))
                    ? value : null;
        } catch (IllegalArgumentException exc) {
            return null;
        }
    }

    /**
     * 增量同步入口：归一化入参 → count 算总数 → 按页捞三源文档流。
     *
     * 【入参先夹紧再进 SQL】pageNum 拉回 ≥1，pageSize 夹在 1~MAX_PAGE_SIZE：
     * 上限是服务端自我保护 —— 契约上不能让调用方一个 pageSize=100000
     * 把三张表一口气捞走；Bot 正常翻页（默认 50）完全不受影响。
     * 【防线思想】对外接口的数值入参都要按"它会被传成 0、负数、10^9"来设计。
     *
     * 【hasMore = 页码 × 页大小 < total】total 来自 countSync，与 selectSyncBatch
     * 是两条独立 SQL，并发写入下可能轻微不一致 —— 宁重不漏的语义对这种误差
     * 不敏感（多拉到一页空的就停），不值得为它上锁或追求快照一致性。
     */
    @Override
    public BotSyncPageVO getSync(String since, int pageNum, int pageSize) {
        LocalDateTime sinceAt = parseSince(since);
        int normalizedPage = Math.max(pageNum, 1);
        int normalizedSize = Math.min(Math.max(pageSize, 1), MAX_PAGE_SIZE);
        long total = botContentSyncMapper.countSync(sinceAt);
        List<BotSyncDocVO> items = botContentSyncMapper.selectSyncBatch(
                sinceAt, (normalizedPage - 1) * normalizedSize, normalizedSize);
        return BotSyncPageVO.builder()
                .items(items)
                .hasMore((long) normalizedPage * normalizedSize < total)
                .build();
    }

    /**
     * 政策文档 upsert：先按 docId 查，没有就 INSERT，有就 UPDATE
     * （UPDATE 顺带 is_deleted=0 —— 已软删的 docId 重新登记即"复活"）。
     *
     * 【为什么先查再改，而不是 INSERT ... ON DUPLICATE KEY】
     * doc_id 上没有唯一索引（selectByDocId 用 limit 1 兜底异常重复行），
     * ON DUPLICATE KEY 无从生效；先查后改还能区分"新增 / 更新复活"打进日志，运营可观测。
     *
     * 【坑：并发窗口】两个请求同时 upsert 同一 docId 可能都查不到、双双 INSERT。
     * 这是运营手动维护的低频接口，读取侧又有 limit 1 兜底，项目接受该窗口；
     * 要收紧的正确姿势是"加唯一索引 + 捕获重复键改走更新"，而不是上分布式锁。
     */
    @Override
    public void upsertPolicyDoc(BotPolicyDocDTO dto) {
        validatePolicyDoc(dto);
        BotPolicyDoc existing = botContentSyncMapper.selectByDocId(dto.getDocId());
        BotPolicyDoc document = BotPolicyDoc.builder()
                .docId(dto.getDocId())
                .title(dto.getTitle())
                .content(dto.getContent())
                .build();
        if (existing == null) {
            botContentSyncMapper.insertPolicyDoc(document);
        } else {
            botContentSyncMapper.updatePolicyDocByDocId(document);
        }
        log.info("政策文档 upsert：docId={}（{}）", dto.getDocId(),
                existing == null ? "新增" : "更新/复活");
    }

    /**
     * 软删政策文档（墓碑）：置 is_deleted=1 并刷新 update_time —— 后者是关键，
     * 删除要靠 update_time 的变化被下一轮水位线同步**作为事件传播**给 Bot
     * （删除也是数据，见 BotContentSyncMapper 类注释；物理删就传不出事件了）。
     * SQL 的 WHERE is_deleted=0 让重复调用影响 0 行（幂等）。
     */
    @Override
    public void softDeletePolicyDoc(String docId) {
        if (docId == null || docId.isBlank()) {
            throw new ContentFailedException("docId 不能为空");
        }
        botContentSyncMapper.softDeletePolicyDocByDocId(docId);
        log.info("政策文档软删（墓碑）：docId={}", docId);
    }

    /**
     * 解析水位线：先按完整时间戳解析，失败退回纯日期（取当天 00:00:00 起）。
     * 【为什么支持两种格式】完整时间戳给 Bot 程序记录水位线用；
     * 纯日期给人工运维用 —— "把某天以来的变更重推一遍"直接传日期即可，不必拼 00:00:00。
     * 两种都失败时，报错文案直接写明支持的格式，让调用方一眼知道怎么改。
     */
    private LocalDateTime parseSince(String since) {
        if (since == null || since.isBlank()) {
            throw new ContentFailedException("since 不能为空");
        }
        try {
            return LocalDateTime.parse(since, DATE_TIME);
        } catch (DateTimeParseException dateTimeError) {
            try {
                return LocalDate.parse(since, DATE_ONLY).atStartOfDay();
            } catch (DateTimeParseException dateError) {
                throw new ContentFailedException(
                        "since 格式非法（支持 yyyy-MM-dd 或 yyyy-MM-dd HH:mm:ss）");
            }
        }
    }

    /** 入参防御：非空 + 长度上限（docId≤64、title≤200）一次校验完，报错文案直接写明边界，省一次来回试探。 */
    private void validatePolicyDoc(BotPolicyDocDTO dto) {
        if (dto == null
                || dto.getDocId() == null || dto.getDocId().isBlank() || dto.getDocId().length() > 64
                || dto.getTitle() == null || dto.getTitle().isBlank() || dto.getTitle().length() > 200
                || dto.getContent() == null || dto.getContent().isBlank()) {
            throw new ContentFailedException(
                    "政策文档参数非法（docId≤64 字符、title≤200 字符、content 必填）");
        }
    }
}
