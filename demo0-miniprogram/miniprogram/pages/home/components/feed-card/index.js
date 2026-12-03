"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
const content_1 = require("../../../../constants/content");
const auth_service_1 = require("../../../../services/auth.service");
const interaction_service_1 = require("../../../../services/interaction.service");
const content_service_1 = require("../../../../services/content.service");
const content_actions_1 = require("../../../../utils/content-actions");
const format_1 = require("../../../../utils/format");
const image_1 = require("../../../../utils/image");
const report_flow_1 = require("../../../../utils/report-flow");
/** 首页私有卡片：新的视觉层，沿用真实互动服务与父页的数据回写契约。 */
Component({
    properties: { item: { type: Object, value: {} } },
    data: {
        isLife: false, isPro: false, typeLabel: '', summary: '', timeText: '',
        avatarText: '', avatarFailed: false, imageList: [], extraImageCount: 0,
        answerText: '', likeText: '0', commentText: '0', actionLoading: false,
    },
    observers: { item() { this.applyItem(); } },
    lifetimes: { attached() { this.applyItem(); } },
    methods: {
        applyItem() {
            const item = this.data.item;
            const images = (0, image_1.normalizeImages)(item?.images);
            const isLife = item?.contentType === content_1.CONTENT_TYPE_LIFE;
            const isPro = item?.contentType === content_1.CONTENT_TYPE_PROFESSIONAL;
            const count = item?.answerCount;
            this.setData({
                isLife, isPro, typeLabel: isLife ? '生活分享' : isPro ? '专业问答' : '内容',
                summary: (0, format_1.formatSummary)(item?.content, 100),
                timeText: relativeTime(item?.createTime),
                avatarText: (item?.authorName || '校友').slice(0, 1),
                avatarFailed: false,
                imageList: images.slice(0, 2), extraImageCount: Math.max(0, images.length - 2),
                answerText: isPro ? (typeof count === 'number' && Number.isFinite(count)
                    ? `查看 ${(0, format_1.formatCompactNumber)(Math.max(0, count))} 个回答` : '查看回答') : '',
                likeText: (0, format_1.formatCompactNumber)(item?.likeCount),
                commentText: (0, format_1.formatCompactNumber)(item?.commentCount),
            });
        },
        onAvatarError() { this.setData({ avatarFailed: true }); },
        onCardTap() { this.triggerEvent('cardtap', { item: this.data.item }); },
        onAuthorTap() { this.triggerEvent('tapauthor', { userId: this.data.item?.authorId }); },
        onMoreTap() {
            const item = this.data.item;
            if (!item?.contentId || this.data.actionLoading)
                return;
            const itemList = (0, content_actions_1.buildContentActionSheetItems)(item.authorId);
            wx.showActionSheet({
                itemList,
                success: result => {
                    if (itemList[result.tapIndex] === '举报帖子')
                        void this.runContentReport(item.contentId);
                    else if (itemList[result.tapIndex] === '删除帖子')
                        this.confirmDeleteContent(item.contentId);
                },
            });
        },
        async runContentReport(contentId) {
            if (!await (0, auth_service_1.ensureLoggedIn)())
                return;
            const reportType = await (0, report_flow_1.pickReportType)();
            if (reportType === null || this.data.actionLoading)
                return;
            this.setData({ actionLoading: true });
            try {
                const result = await (0, content_service_1.reportContent)({ contentId, reportType });
                wx.showToast({ title: result.ok ? '已提交' : result.message.slice(0, 18) || '提交失败',
                    icon: result.ok ? 'success' : 'none' });
            }
            catch {
                wx.showToast({ title: '提交失败，请重试', icon: 'none' });
            }
            finally {
                this.setData({ actionLoading: false });
            }
        },
        confirmDeleteContent(contentId) {
            if (this.data.actionLoading || this.data.item?.contentId !== contentId ||
                !(0, content_actions_1.canDeleteContent)(this.data.item?.authorId))
                return;
            wx.showModal({
                title: '删除帖子', content: '删除后不可恢复，确定删除该帖子吗？',
                confirmText: '删除', confirmColor: '#c43d3d',
                success: modal => {
                    // 确认期间可能退出、切换账号或卡片被刷新，提交前再次检查。
                    if (!modal.confirm || this.data.actionLoading || this.data.item?.contentId !== contentId ||
                        !(0, content_actions_1.canDeleteContent)(this.data.item?.authorId))
                        return;
                    this.setData({ actionLoading: true });
                    void (async () => {
                        try {
                            const result = await (0, content_service_1.deleteContent)(contentId);
                            if (!result.ok) {
                                wx.showToast({ title: result.message.slice(0, 18) || '删除失败', icon: 'none' });
                                return;
                            }
                            wx.showToast({ title: '已删除', icon: 'success' });
                            this.triggerEvent('contentdeleted', { contentId });
                        }
                        catch {
                            wx.showToast({ title: '删除失败，请重试', icon: 'none' });
                        }
                        finally {
                            this.setData({ actionLoading: false });
                        }
                    })();
                },
            });
        },
        async onLikeTap() { await this.changeInteraction('like'); },
        async onCollectTap() { await this.changeInteraction('collect'); },
        async changeInteraction(kind) {
            const original = this.data.item;
            if (!original?.contentId || this.data.actionLoading)
                return;
            // 锁在登录检查之前设置，连续点击不能发出重复请求。
            this.setData({ actionLoading: true });
            try {
                if (!await (0, auth_service_1.ensureLoggedIn)())
                    return;
                let patch;
                if (kind === 'like') {
                    const result = await (0, interaction_service_1.setContentLike)(original.contentId, original.liked !== true);
                    if (!result.ok) {
                        wx.showToast({ title: result.message.slice(0, 14), icon: 'none' });
                        return;
                    }
                    patch = { liked: result.data.isLiked === true,
                        likeCount: confirmedCount(result.data.likedCount, original.likeCount) };
                }
                else {
                    const result = await (0, interaction_service_1.setContentCollect)(original.contentId, original.collected !== true);
                    if (!result.ok) {
                        wx.showToast({ title: result.message.slice(0, 14), icon: 'none' });
                        return;
                    }
                    patch = { collected: result.data.isCollect === true,
                        collectCount: confirmedCount(result.data.collectCount, original.collectCount) };
                }
                if (this.data.item?.contentId !== original.contentId)
                    return;
                const next = { ...this.data.item, ...patch };
                this.setData({ item: next, likeText: (0, format_1.formatCompactNumber)(next.likeCount) });
                this.triggerEvent('interactionchange', { item: next });
            }
            catch {
                wx.showToast({ title: '操作失败，请重试', icon: 'none' });
            }
            finally {
                this.setData({ actionLoading: false });
            }
        },
    },
});
function confirmedCount(value, fallback) {
    return value !== undefined && value !== null && Number.isFinite(Number(value))
        ? Math.max(0, Math.floor(Number(value))) : fallback;
}
function relativeTime(value) {
    if (!value)
        return '';
    const elapsed = Date.now() - new Date(value.includes('T') ? value : value.replace(' ', 'T')).getTime();
    if (Number.isFinite(elapsed) && elapsed >= 0 && elapsed < 86400000) {
        if (elapsed < 60000)
            return '刚刚';
        if (elapsed < 3600000)
            return `${Math.floor(elapsed / 60000)} 分钟前`;
        return `${Math.floor(elapsed / 3600000)} 小时前`;
    }
    return (0, format_1.formatRelativeTime)(value);
}
