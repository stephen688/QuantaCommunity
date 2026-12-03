package com.quanta.demo0.notification.enums;

import java.util.Locale;

/**
 * 通知分类参数。
 *
 * 仅用于通知列表的安全分类选择；SQL 仍在 NotificationMapper.xml 中使用固定类型集合，
 * 不把请求参数拼接进 SQL。未传或不支持的分类按历史全量列表处理，保证旧调用方兼容。
 */
public enum NotificationCategory {

    LIKE("like"),
    FOLLOW("follow"),
    COMMENT("comment"),
    AUDIT("audit"),
    OTHER("other");

    private final String code;

    NotificationCategory(String code) {
        this.code = code;
    }

    /**
     * 归一化 HTTP 分类参数。
     *
     * @param value 请求传入的分类，允许为空
     * @return 小写分类编码；为空或不支持时返回 null
     */
    public static String normalize(String value) {
        if (value == null || value.isBlank()) {
            return null;
        }
        String normalized = value.trim().toLowerCase(Locale.ROOT);
        for (NotificationCategory category : values()) {
            if (category.code.equals(normalized)) {
                return category.code;
            }
        }
        return null;
    }
}
