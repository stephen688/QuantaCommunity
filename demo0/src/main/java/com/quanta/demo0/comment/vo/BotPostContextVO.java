package com.quanta.demo0.comment.vo;

import com.quanta.demo0.content.vo.BotPostVO;

/**
 * 评论域的新帖现场快照。可见回复用于判断冷场，历史标记包含软删后的主动回复。
 */
public record BotPostContextVO(
        BotPostVO post, long humanReplyCount, long botReplyCount, boolean hasMentionComment, boolean botEverReplied) {
}
