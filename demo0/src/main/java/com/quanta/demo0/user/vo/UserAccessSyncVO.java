package com.quanta.demo0.user.vo;

/** 管理端账号同步结果。顺序号按字符串传输，避免浏览器丢失 BIGINT 精度。 */
public record UserAccessSyncVO(String eventId, String sequence, Integer accountStatus, Status status) {
    public enum Status {
        NONE, SYNCING, APPLIED, FAILED
    }
}
