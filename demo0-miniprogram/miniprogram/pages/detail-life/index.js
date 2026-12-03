"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
const content_1 = require("../../constants/content");
const notification_comment_focus_1 = require("../../utils/notification-comment-focus");
const content_service_1 = require("../../services/content.service");
const comment_service_1 = require("../../services/comment.service");
const interaction_service_1 = require("../../services/interaction.service");
const user_service_1 = require("../../services/user.service");
const real_name_service_1 = require("../../services/real-name.service");
const detail_shared_1 = require("../../utils/detail-shared");
const feed_error_1 = require("../../utils/feed-error");
const report_flow_1 = require("../../utils/report-flow");
const content_actions_1 = require("../../utils/content-actions");
const route_1 = require("../../constants/route");
const page_refresh_1 = require("../../utils/page-refresh");
const user_profile_nav_1 = require("../../utils/user-profile-nav");
const submission_service_1 = require("../../services/submission.service");
const submission_1 = require("../../utils/submission");
function detailErrorState(res) {
    if (res.errorType === 'server' && (0, detail_shared_1.isRealNameRequiredMessage)(res.message)) {
        return {
            errorType: 'server',
            stateTitle: '需要完成实名认证',
            errorMessage: res.message || '请先完成实名认证后再查看内容',
            stateActionText: '重新加载',
        };
    }
    const f = (0, feed_error_1.feedFullScreenError)(res);
    return {
        errorType: f.errorType,
        stateTitle: f.stateTitle,
        errorMessage: f.errorMessage,
        stateActionText: f.stateActionText,
    };
}
Page({
    data: {
        contentIdNum: null,
        detail: null,
        typeMismatch: false,
        loading: true,
        refreshing: false,
        errorType: '',
        errorMessage: '',
        stateTitle: '',
        stateActionText: '',
        invalidId: false,
        likeLoading: false,
        collectLoading: false,
        comments: [],
        commentLoading: false,
        commentLoadingMore: false,
        commentLoadMoreError: false,
        commentInitialError: false,
        commentFinished: true,
        commentPageNum: 1,
        focusedCommentId: 0,
        composerValue: '',
        composerSubmitting: false,
        replyPlaceholder: '友善评论，文明发言',
        composerVisible: false,
        composerAutoFocus: false,
        replyTargetNick: '',
        contentDeleted: false,
        currentUserId: null,
        pendingSubmissionMessage: '',
    },
    _commentLock: false,
    _replyTarget: null,
    _refreshSnapshot: (0, page_refresh_1.createPageRefreshSnapshot)(),
    _pendingSubmission: null,
    _submissionRestoreChecked: false,
    _notificationFocus: null,
    _commentResetEpoch: 0,
    onUnload() { this._notificationFocus = null; this._commentResetEpoch++; },
    onLoad(query) {
        const id = (0, detail_shared_1.parseDetailContentId)(query.contentId);
        if (id === null) {
            this.setData({
                invalidId: true,
                loading: false,
                contentIdNum: null,
                errorType: '',
            });
            return;
        }
        this.setData({ contentIdNum: id, invalidId: false, contentDeleted: false });
        const commentId = (0, detail_shared_1.parseDetailContentId)(query.commentId);
        this._notificationFocus = commentId ? { commentId, reply: query.reply === '1' } : null;
        this._submissionRestoreChecked = false;
        void this.syncCurrentUser();
        void this.loadDetail(false);
        void this.restorePendingSubmission();
    },
    onShow() {
        (0, page_refresh_1.handleDetailProfileRefreshOnShow)(this, () => this.applyProfileRefresh());
        if (!this._submissionRestoreChecked && this.data.contentIdNum) {
            void this.restorePendingSubmission();
        }
    },
    async applyProfileRefresh() {
        await this.syncCurrentUser();
        const uid = this.data.currentUserId;
        const authorId = this.data.detail?.authorId;
        if (this.data.detail &&
            !this.data.typeMismatch &&
            uid !== null &&
            authorId !== undefined &&
            authorId === uid) {
            void this.loadDetail(false);
        }
        if (this.data.detail && !this.data.typeMismatch && !this.data.invalidId) {
            void this.loadComments(true);
        }
    },
    async syncCurrentUser() {
        const res = await (0, user_service_1.getUserInfo)();
        if (!res.ok) {
            return;
        }
        const uidRaw = res.data.userId;
        const uid = uidRaw === undefined || uidRaw === null ? NaN : Number(uidRaw);
        const currentUserId = Number.isFinite(uid) && uid > 0 ? uid : null;
        this.setData({ currentUserId });
    },
    onPullDownRefresh() {
        if (this.data.invalidId || !this.data.contentIdNum) {
            wx.stopPullDownRefresh();
            return;
        }
        void this.refreshAll();
    },
    onReachBottom() {
        if (this.data.typeMismatch ||
            !this.data.detail ||
            this.data.detail.contentType !== content_1.CONTENT_TYPE_LIFE ||
            this.data.commentLoading ||
            this.data.commentLoadingMore ||
            this.data.commentFinished ||
            this.data.commentLoadMoreError) {
            return;
        }
        void this.loadComments(false);
    },
    onDetailStateAction() {
        if (this.data.invalidId) {
            wx.navigateBack({ fail: () => { } });
            return;
        }
        void this.loadDetail(false);
    },
    onTypeMismatchAction() {
        wx.navigateBack({ fail: () => { } });
    },
    onPreviewImage(e) {
        const url = e.currentTarget?.dataset?.url;
        const urls = this.data.detail?.images;
        if (typeof url !== 'string' || !Array.isArray(urls) || urls.length === 0) {
            return;
        }
        wx.previewImage({ current: url, urls });
    },
    onAuthorTap(e) {
        (0, user_profile_nav_1.navigateToUserProfileFromEvent)(e);
    },
    onContentMore() {
        const cid = this.data.contentIdNum;
        if (!cid || !this.data.detail || this.data.typeMismatch) {
            return;
        }
        const itemList = (0, content_actions_1.buildContentActionSheetItems)(this.data.detail.authorId);
        wx.showActionSheet({
            itemList,
            success: (sheet) => {
                if (itemList[sheet.tapIndex] === '举报帖子') {
                    void this.runContentReport(cid);
                }
                else if (itemList[sheet.tapIndex] === '删除帖子') {
                    this.confirmDeleteContent(cid);
                }
            },
        });
    },
    async runContentReport(contentId) {
        const rt = await (0, report_flow_1.pickReportType)();
        if (rt === null) {
            return;
        }
        const res = await (0, content_service_1.reportContent)({ contentId, reportType: rt });
        if (!res.ok) {
            wx.showToast({ title: res.message.slice(0, 18) || '提交失败', icon: 'none' });
            return;
        }
        wx.showToast({ title: '已提交', icon: 'success' });
    },
    confirmDeleteContent(contentId) {
        if (this.data.typeMismatch || this.data.contentIdNum !== contentId ||
            !(0, content_actions_1.canDeleteContent)(this.data.detail?.authorId))
            return;
        wx.showModal({
            title: '删除内容',
            content: '删除后不可恢复，确定删除该内容吗？',
            confirmText: '删除',
            confirmColor: '#e54d42',
            success: (modal) => {
                if (!modal.confirm || this.data.typeMismatch || this.data.contentIdNum !== contentId ||
                    !(0, content_actions_1.canDeleteContent)(this.data.detail?.authorId)) {
                    return;
                }
                void (async () => {
                    const res = await (0, content_service_1.deleteContent)(contentId);
                    if (!res.ok) {
                        wx.showToast({ title: res.message.slice(0, 18) || '删除失败', icon: 'none' });
                        return;
                    }
                    wx.showToast({ title: '已删除', icon: 'success' });
                    this.setData({
                        detail: null,
                        comments: [],
                        commentFinished: true,
                        commentLoading: false,
                    });
                    wx.navigateBack({
                        fail: () => {
                            this.setData({ contentDeleted: true });
                        },
                    });
                })();
            },
        });
    },
    onContentDeletedBack() {
        wx.switchTab({ url: route_1.ROUTES.HOME });
    },
    onCommentMore(e) {
        const id = e.detail?.commentId;
        const userId = Number(e.detail?.userId);
        if (!Number.isFinite(id) || !id) {
            return;
        }
        const itemList = (0, detail_shared_1.buildCommentActionSheetItems)(this.data.currentUserId, userId);
        wx.showActionSheet({
            itemList,
            success: (sheet) => {
                const picked = itemList[sheet.tapIndex];
                if (picked === '举报') {
                    void this.runCommentReport(id);
                }
                else if (picked === '删除') {
                    this.confirmDeleteComment(id);
                }
            },
        });
    },
    async runCommentReport(commentId) {
        const rt = await (0, report_flow_1.pickReportType)();
        if (rt === null) {
            return;
        }
        const res = await (0, comment_service_1.reportComment)({ commentId, reportType: rt });
        if (!res.ok) {
            wx.showToast({ title: res.message.slice(0, 18) || '提交失败', icon: 'none' });
            return;
        }
        wx.showToast({ title: '已提交', icon: 'success' });
    },
    confirmDeleteComment(commentId) {
        wx.showModal({
            title: '删除评论',
            content: '删除后不可恢复，确定删除该评论吗？',
            confirmText: '删除',
            confirmColor: detail_shared_1.COMMENT_DELETE_CONFIRM_COLOR,
            success: (modal) => {
                if (!modal.confirm) {
                    return;
                }
                void (async () => {
                    const res = await (0, comment_service_1.deleteComment)(commentId);
                    if (!res.ok) {
                        wx.showToast({ title: res.message.slice(0, 18) || '删除失败', icon: 'none' });
                        return;
                    }
                    wx.showToast({ title: '已删除', icon: 'success' });
                    const { list, depth } = (0, detail_shared_1.removeCommentFromTree)(this.data.comments, commentId);
                    if (depth === null) {
                        return;
                    }
                    const d = this.data.detail;
                    const patch = { comments: list };
                    if (depth === 0 && d) {
                        patch.detail = { ...d, commentCount: Math.max(0, d.commentCount - 1) };
                    }
                    this.setData(patch);
                })();
            },
        });
    },
    async refreshAll() {
        this.setData({ refreshing: true });
        try {
            await this.loadDetail(true);
            if (this.data.detail && this.data.detail.contentType === content_1.CONTENT_TYPE_LIFE && !this.data.typeMismatch) {
                await this.runCommentsReset(true);
            }
        }
        catch {
            wx.showToast({ title: '刷新失败', icon: 'none' });
        }
        finally {
            this.setData({ refreshing: false });
            wx.stopPullDownRefresh();
        }
    },
    runCommentsReset(silent) {
        const epoch = ++this._commentResetEpoch;
        const cid = this.data.contentIdNum;
        if (!cid || this.data.typeMismatch) {
            return Promise.resolve();
        }
        this.setData({ commentInitialError: false });
        if (!silent) {
            this.setData({
                commentPageNum: 1,
                comments: [],
                commentFinished: false,
                commentLoadMoreError: false,
                commentLoading: true,
            });
        }
        else {
            this.setData({
                commentPageNum: 1,
                commentLoading: true,
                commentLoadMoreError: false,
            });
        }
        return (0, comment_service_1.getCommentList)({
            contentId: cid,
            pageNum: 1,
            pageSize: detail_shared_1.DETAIL_COMMENT_PAGE_SIZE,
        }).then(async (res) => {
            if (epoch !== this._commentResetEpoch)
                return;
            if (!res.ok) {
                if (!silent) {
                    wx.showToast({ title: res.message.slice(0, 14) || '评论加载失败', icon: 'none' });
                    this.setData({ commentLoading: false, comments: [], commentFinished: true, commentInitialError: true });
                }
                else {
                    this.setData({ commentLoading: false, commentInitialError: this.data.comments.length === 0 });
                }
                return;
            }
            const items = (0, comment_service_1.mapCommentPageToItems)(res.data);
            const finished = (0, detail_shared_1.commentListFinished)(res.data, items.length);
            this.setData({
                comments: items,
                commentLoading: false,
                commentFinished: finished,
                commentPageNum: 1,
            });
            await (0, notification_comment_focus_1.focusNotificationComment)(this, cid, content_1.CONTENT_TYPE_LIFE);
        });
    },
    async loadDetail(isRefresh) {
        const cid = this.data.contentIdNum;
        if (!cid) {
            return;
        }
        if (!isRefresh) {
            this.setData({
                loading: true,
                errorType: '',
                errorMessage: '',
                stateTitle: '',
                stateActionText: '',
                typeMismatch: false,
            });
        }
        const res = await (0, content_service_1.getContentDetail)(cid);
        if (!res.ok) {
            if (isRefresh && this.data.detail) {
                wx.showToast({ title: res.message.slice(0, 14) || '加载失败', icon: 'none' });
                this.setData({ loading: false });
                return;
            }
            const err = detailErrorState(res);
            this.setData({
                loading: false,
                detail: null,
                typeMismatch: false,
                errorType: err.errorType,
                errorMessage: err.errorMessage,
                stateTitle: err.stateTitle,
                stateActionText: err.stateActionText,
            });
            return;
        }
        const mapped = (0, content_service_1.mapContentVOToDetail)(res.data);
        if (!mapped) {
            const fake = { ok: false, errorType: 'invalidData', message: '内容数据异常' };
            const err = detailErrorState(fake);
            this.setData({
                loading: false,
                detail: null,
                errorType: err.errorType,
                stateTitle: err.stateTitle,
                errorMessage: err.errorMessage,
                stateActionText: err.stateActionText,
            });
            return;
        }
        if (mapped.contentType !== content_1.CONTENT_TYPE_LIFE) {
            this.setData({
                loading: false,
                detail: mapped,
                typeMismatch: true,
                errorType: '',
            });
            return;
        }
        this.setData({
            loading: false,
            detail: mapped,
            typeMismatch: false,
            errorType: '',
        });
        if (!isRefresh) {
            await this.runCommentsReset(false);
        }
    },
    async loadComments(reset) {
        const cid = this.data.contentIdNum;
        if (!cid || this.data.typeMismatch || this._commentLock) {
            return;
        }
        if (reset) {
            await this.runCommentsReset(false);
            return;
        }
        if (this.data.commentFinished || this.data.commentLoadingMore) {
            return;
        }
        this._commentLock = true;
        const nextPage = this.data.commentPageNum + 1;
        this.setData({ commentLoadingMore: true, commentLoadMoreError: false });
        const res = await (0, comment_service_1.getCommentList)({
            contentId: cid,
            pageNum: nextPage,
            pageSize: detail_shared_1.DETAIL_COMMENT_PAGE_SIZE,
        });
        this._commentLock = false;
        if (!res.ok) {
            this.setData({ commentLoadingMore: false, commentLoadMoreError: true });
            return;
        }
        const batch = (0, comment_service_1.mapCommentPageToItems)(res.data);
        const merged = this.data.comments.concat(batch);
        const finished = (0, detail_shared_1.commentListFinished)(res.data, batch.length);
        this.setData({
            comments: merged,
            commentPageNum: nextPage,
            commentLoadingMore: false,
            commentFinished: finished || batch.length === 0,
            commentLoadMoreError: false,
        });
    },
    onComposerInput(e) {
        this.setData({ composerValue: e.detail?.value ?? '' });
    },
    async onComposerSubmit(e) {
        const cid = this.data.contentIdNum;
        const text = (e.detail?.content ?? this.data.composerValue).trim();
        if (!cid || this.data.composerSubmitting) {
            return;
        }
        if (!text && !this._pendingSubmission) {
            return;
        }
        this.setData({ composerSubmitting: true, pendingSubmissionMessage: '' });
        const verified = await (0, real_name_service_1.ensureRealNameVerified)({
            reason: '发表评论',
            description: '发表评论需先完成校友实名认证，审核通过后即可互动。',
        });
        if (!verified) {
            this.setData({ composerSubmitting: false });
            return;
        }
        const nextPayload = {
            contentId: cid,
            content: text,
            mentionBot: e.detail?.mentionBot === true,
        };
        if (this._replyTarget) {
            nextPayload.parentId = this._replyTarget.parentId;
            nextPayload.replyCommentId = this._replyTarget.replyCommentId;
            nextPayload.replyUserId = this._replyTarget.replyUserId;
        }
        try {
            const contextKey = this.commentSubmissionContextKey(cid, nextPayload);
            let prepared = this._pendingSubmission;
            if (prepared && !(0, submission_1.isPendingSubmissionOwner)(prepared)) {
                this._pendingSubmission = null;
                wx.showToast({ title: '登录状态已变化，请重新提交', icon: 'none' });
                return;
            }
            if (prepared && prepared.contextKey !== contextKey) {
                prepared = null;
            }
            if (!prepared && !text) {
                return;
            }
            if (!prepared) {
                const result = await (0, submission_1.prepareSubmission)('comment-send', contextKey, nextPayload);
                if (!result.ok) {
                    wx.showToast({ title: result.message.slice(0, 14), icon: 'none' });
                    return;
                }
                prepared = result.data;
                this._pendingSubmission = prepared;
            }
            const sendCheck = (0, submission_1.validatePendingSubmissionForSend)(prepared);
            if (!sendCheck.ok) {
                if (sendCheck.errorType === 'expired') {
                    (0, submission_1.clearPendingSubmission)(prepared);
                }
                this._pendingSubmission = null;
                this.setData({ pendingSubmissionMessage: sendCheck.message });
                wx.showToast({ title: sendCheck.message.slice(0, 14), icon: 'none' });
                return;
            }
            if (String(prepared.payload.content || '').trim() !== text) {
                const frozenContent = String(prepared.payload.content || '');
                this.setData({
                    composerValue: frozenContent,
                    pendingSubmissionMessage: '存在未确认评论，请点击发送重试',
                });
                wx.showToast({ title: '存在未确认评论，请点击发送重试', icon: 'none' });
                return;
            }
            const res = await (0, comment_service_1.sendComment)(prepared.payload, prepared.token);
            if (!(0, submission_1.isPendingSubmissionOwner)(prepared)) {
                this._pendingSubmission = null;
                return;
            }
            if (!res.ok) {
                this.showSubmissionError(res.message || '发送失败，请稍后重试', res.errorType, res.businessCode);
                return;
            }
            (0, submission_1.clearPendingSubmission)(prepared);
            this._pendingSubmission = null;
            this._replyTarget = null;
            this.setData({
                composerValue: '',
                replyPlaceholder: '友善评论，文明发言',
                replyTargetNick: '',
                composerVisible: false,
                composerAutoFocus: false,
                pendingSubmissionMessage: '',
            });
            wx.showToast({ title: '评论已提交审核', icon: 'success' });
        }
        finally {
            this.setData({ composerSubmitting: false });
        }
    },
    commentSubmissionContextKey(contentId, payload) {
        return [
            `comment:${contentId}`,
            `answer:${payload.answerId ?? 0}`,
            `parent:${payload.parentId ?? 0}`,
            `reply:${payload.replyCommentId ?? 0}`,
        ].join(':');
    },
    async restorePendingSubmission() {
        const cid = this.data.contentIdNum;
        if (!cid || this._pendingSubmission) {
            return;
        }
        const prefix = `comment:${cid}:answer:0:`;
        const records = (0, submission_1.listPendingSubmissions)('comment-send', prefix);
        this._submissionRestoreChecked = true;
        if (records.length === 0) {
            return;
        }
        const record = records[0];
        if ((0, submission_1.isSubmissionExpired)(record)) {
            (0, submission_1.clearPendingSubmission)(record);
            wx.showToast({ title: '提交凭证已过期，请先核对发布记录', icon: 'none' });
            return;
        }
        this._pendingSubmission = record;
        const status = await (0, submission_service_1.querySubmissionStatus)('comment-send', record.token);
        if (!(0, submission_1.isPendingSubmissionCurrent)(this._pendingSubmission, record)) {
            if (this._pendingSubmission?.token === record.token) {
                this._pendingSubmission = null;
            }
            return;
        }
        if (!status.ok) {
            this.showPendingPrompt(record);
            return;
        }
        if (status.data.status === 'SUCCEEDED' && status.data.data !== undefined) {
            (0, submission_1.clearPendingSubmission)(record);
            this._pendingSubmission = null;
            wx.showToast({ title: '评论已提交审核', icon: 'success' });
            void this.loadComments(true);
            return;
        }
        if (status.data.status === 'EXPIRED') {
            (0, submission_1.clearPendingSubmission)(record);
            this._pendingSubmission = null;
            wx.showToast({ title: '提交凭证已过期，请先核对发布记录', icon: 'none' });
            return;
        }
        this.showPendingPrompt(record);
    },
    showPendingPrompt(record) {
        this.restorePendingReplyTarget(record);
        this.setData({
            composerValue: record.payload.content || '',
            composerVisible: true,
            composerAutoFocus: false,
            pendingSubmissionMessage: '存在未确认评论，请点击发送重试',
        });
        wx.showToast({ title: '存在未确认评论，请点击发送重试', icon: 'none' });
    },
    restorePendingReplyTarget(record) {
        const parentId = Number(record.payload.parentId);
        const replyCommentId = Number(record.payload.replyCommentId);
        const replyUserId = Number(record.payload.replyUserId);
        if (!Number.isFinite(parentId) ||
            parentId <= 0 ||
            !Number.isFinite(replyCommentId) ||
            replyCommentId <= 0 ||
            !Number.isFinite(replyUserId) ||
            replyUserId <= 0) {
            this._replyTarget = null;
            this.setData({ replyPlaceholder: '友善评论，文明发言', replyTargetNick: '' });
            return;
        }
        this._replyTarget = { parentId, replyCommentId, replyUserId };
        const target = (0, detail_shared_1.findCommentInTree)(this.data.comments, replyCommentId);
        const nick = target?.nickName?.trim() || '原评论';
        this.setData({ replyPlaceholder: `回复 ${nick}：`, replyTargetNick: nick });
    },
    showSubmissionError(message, errorType, businessCode) {
        if (errorType === 'submissionExpired' || businessCode === 400) {
            const record = this._pendingSubmission;
            if (record) {
                (0, submission_1.clearPendingSubmission)(record);
            }
            this._pendingSubmission = null;
        }
        this.setData({ pendingSubmissionMessage: message });
        wx.showToast({ title: message.slice(0, 14) || '发送失败', icon: 'none' });
    },
    async onDetailLike() {
        const cid = this.data.contentIdNum;
        const d = this.data.detail;
        if (!cid || !d || this.data.likeLoading || this.data.collectLoading) {
            return;
        }
        this.setData({ likeLoading: true });
        const res = await (0, interaction_service_1.setContentLike)(cid, d.liked !== true);
        this.setData({ likeLoading: false });
        if (!res.ok) {
            wx.showToast({ title: res.message.slice(0, 14) || '操作失败', icon: 'none' });
            return;
        }
        const patch = (0, detail_shared_1.applyLikeResult)(d, res.data);
        this.setData({ detail: { ...d, ...patch } });
    },
    async onDetailCollect() {
        const cid = this.data.contentIdNum;
        const d = this.data.detail;
        if (!cid || !d || this.data.likeLoading || this.data.collectLoading) {
            return;
        }
        this.setData({ collectLoading: true });
        const res = await (0, interaction_service_1.setContentCollect)(cid, d.collected !== true);
        this.setData({ collectLoading: false });
        if (!res.ok) {
            wx.showToast({ title: res.message.slice(0, 14) || '操作失败', icon: 'none' });
            return;
        }
        const patch = (0, detail_shared_1.applyCollectResult)(d, res.data);
        this.setData({ detail: { ...d, ...patch } });
    },
    openComposer() {
        this.setData({ composerVisible: true, composerAutoFocus: false }, () => {
            this.setData({ composerAutoFocus: true });
        });
    },
    onScrollToComments() {
        wx.pageScrollTo({ selector: '#life-comments', duration: 240 });
    },
    closeComposer() {
        this.setData({ composerVisible: false, composerAutoFocus: false });
    },
    onComposerSheetPanelTap() { },
    onCancelReply() {
        this._replyTarget = null;
        this.setData({
            replyPlaceholder: '友善评论，文明发言',
            replyTargetNick: '',
        });
    },
    onCommentRetry() {
        void this.loadComments(this.data.commentInitialError);
    },
    onCommentReply(e) {
        const commentId = e.detail?.commentId;
        const userId = e.detail?.userId;
        const nickName = e.detail?.nickName || '';
        if (!Number.isFinite(commentId) || !commentId || !Number.isFinite(userId) || !userId) {
            return;
        }
        const topLevel = this.findTopLevelParent(commentId);
        const parentId = topLevel?.commentId ?? commentId;
        this._replyTarget = {
            parentId,
            replyCommentId: commentId,
            replyUserId: userId,
        };
        const nick = nickName || '用户';
        this.setData({
            replyPlaceholder: `回复 ${nick}：`,
            replyTargetNick: nick,
        });
        this.openComposer();
    },
    async onCommentLoadReplies(e) {
        const parentId = e.detail?.commentId;
        const cid = this.data.contentIdNum;
        if (!Number.isFinite(parentId) || !parentId || !cid) {
            return;
        }
        const top = this.data.comments.find((row) => row.commentId === parentId);
        if (top?.replyLoading) {
            return;
        }
        if (!(0, detail_shared_1.commentNeedsReplyFetch)(top)) {
            return;
        }
        let comments = (0, detail_shared_1.setCommentReplyLoading)(this.data.comments, parentId, true);
        this.setData({ comments });
        const res = await (0, comment_service_1.getReplyList)({
            parentCommentId: parentId,
            contentId: cid,
            pageNum: 1,
            pageSize: (0, detail_shared_1.replyListPageSize)(top),
        });
        if (!res.ok) {
            comments = (0, detail_shared_1.setCommentReplyError)(comments, parentId, true);
            this.setData({ comments });
            return;
        }
        const list = (0, comment_service_1.mapCommentPageToItems)(res.data);
        comments = (0, detail_shared_1.mergeCommentReplies)(comments, parentId, list);
        this.setData({ comments });
    },
    async onCommentLike(e) {
        const id = e.detail?.commentId;
        if (!Number.isFinite(id) || !id) {
            return;
        }
        const current = (0, detail_shared_1.findCommentInTree)(this.data.comments, id);
        if (!current) {
            return;
        }
        const res = await (0, comment_service_1.likeComment)(id, current.liked !== true);
        if (!res.ok) {
            wx.showToast({ title: res.message.slice(0, 14) || '操作失败', icon: 'none' });
            return;
        }
        const liked = res.data.isLiked === true;
        const likeCount = res.data.likedCount === undefined || res.data.likedCount === null
            ? undefined
            : Math.max(0, Number(res.data.likedCount) || 0);
        this.setData({
            comments: (0, detail_shared_1.patchCommentInTree)(this.data.comments, id, (c) => ({
                ...c,
                liked,
                likeCount: likeCount === undefined ? c.likeCount : likeCount,
            })),
        });
    },
    findTopLevelParent(commentId) {
        for (const row of this.data.comments) {
            if (row.commentId === commentId) {
                return row;
            }
            const replies = row.replies || [];
            if (replies.some((it) => it.commentId === commentId)) {
                return row;
            }
        }
        return null;
    },
});
