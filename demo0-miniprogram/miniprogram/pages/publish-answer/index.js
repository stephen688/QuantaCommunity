"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
const answer_service_1 = require("../../services/answer.service");
const content_service_1 = require("../../services/content.service");
const detail_shared_1 = require("../../utils/detail-shared");
const submission_service_1 = require("../../services/submission.service");
const route_1 = require("../../constants/route");
const submission_1 = require("../../utils/submission");
const MAX_LEN = 2000;
const COUNT_WARN_AT = 1840;
function decodeTitle(raw) {
    if (!raw || typeof raw !== 'string') {
        return '';
    }
    try {
        return decodeURIComponent(raw).trim();
    }
    catch {
        return raw.trim();
    }
}
Page({
    data: {
        navBarTotal: 91,
        keyboardInset: 0,
        invalid: false,
        questionId: null,
        questionTitle: '',
        questionMeta: '',
        body: '',
        submitting: false,
        loadingSummary: false,
        summaryError: '',
        maxLen: MAX_LEN,
        submitDisabled: true,
        countWarning: false,
        pendingSubmissionMessage: '',
    },
    _pendingSubmission: null,
    _submissionCompleted: false,
    onNavMetrics(e) {
        const height = Number(e.detail?.totalHeight);
        if (Number.isFinite(height) && height > 0) {
            this.setData({ navBarTotal: height });
        }
    },
    onBack() {
        if (getCurrentPages().length > 1) {
            wx.navigateBack();
        }
        else {
            wx.switchTab({ url: route_1.ROUTES.HOME });
        }
    },
    onKeyboardHeightChange(e) {
        const height = Number(e.detail?.height);
        this.setData({ keyboardInset: Number.isFinite(height) ? Math.max(0, height) : 0 });
    },
    onInputBlur() {
        this.setData({ keyboardInset: 0 });
    },
    onLoad(query) {
        const qid = (0, detail_shared_1.parseDetailContentId)(query.questionId);
        if (qid === null) {
            this.setData({ invalid: true });
            return;
        }
        const fromQuery = decodeTitle(query.title);
        this.setData({
            invalid: false,
            questionId: qid,
            questionTitle: fromQuery,
            questionMeta: '',
            summaryError: '',
            loadingSummary: !fromQuery,
        });
        if (!fromQuery) {
            void this.loadQuestionTitle(qid);
        }
        else {
            void this.enrichQuestionMeta(qid);
        }
        void this.restorePendingSubmission(qid);
    },
    onInvalidBack() {
        wx.navigateBack({ fail: () => { } });
    },
    onRetrySummary() {
        const qid = this.data.questionId;
        if (!qid) {
            return;
        }
        void this.loadQuestionTitle(qid);
    },
    buildQuestionMeta(mapped) {
        if (!mapped) {
            return '';
        }
        const parts = [mapped.quantaDepartment, mapped.quantaBatch].filter((s) => typeof s === 'string' && !!s.trim());
        return parts.join(' · ');
    },
    async enrichQuestionMeta(questionId) {
        const res = await (0, content_service_1.getContentDetail)(questionId);
        if (!res.ok) {
            return;
        }
        const mapped = (0, content_service_1.mapContentVOToDetail)(res.data);
        this.setData({ questionMeta: this.buildQuestionMeta(mapped) });
    },
    async loadQuestionTitle(questionId) {
        this.setData({ loadingSummary: true, summaryError: '' });
        const res = await (0, content_service_1.getContentDetail)(questionId);
        this.setData({ loadingSummary: false });
        if (!res.ok) {
            this.setData({ summaryError: res.message || '标题加载失败' });
            return;
        }
        const mapped = (0, content_service_1.mapContentVOToDetail)(res.data);
        const title = mapped?.title?.trim() || '';
        this.setData({
            questionTitle: title,
            questionMeta: this.buildQuestionMeta(mapped),
        });
    },
    onBodyInput(e) {
        const v = e.detail?.value ?? '';
        this.setData({
            body: v,
            countWarning: v.length >= COUNT_WARN_AT,
            submitDisabled: !v.trim() || this.data.submitting,
        });
    },
    async onSubmit() {
        const qid = this.data.questionId;
        const text = this.data.body.trim();
        if (!qid || this.data.submitting || this.data.loadingSummary || this._submissionCompleted) {
            if (!text && !this._pendingSubmission) {
                wx.showToast({ title: '请输入回答内容', icon: 'none' });
            }
            return;
        }
        if (!this._pendingSubmission && !text) {
            wx.showToast({ title: '请输入回答内容', icon: 'none' });
            return;
        }
        this.setData({ submitting: true, submitDisabled: true });
        try {
            let prepared = this._pendingSubmission;
            if (prepared && !(0, submission_1.isPendingSubmissionOwner)(prepared)) {
                this._pendingSubmission = null;
                wx.showToast({ title: '登录状态已变化，请重新提交', icon: 'none' });
                return;
            }
            if (!prepared) {
                const payload = { questionId: qid, content: text };
                const result = await (0, submission_1.prepareSubmission)('answer-publish', `question:${qid}`, payload);
                if (!result.ok) {
                    wx.showToast({ title: result.message.slice(0, 18), icon: 'none' });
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
                wx.showToast({ title: sendCheck.message.slice(0, 18), icon: 'none' });
                return;
            }
            if (this.data.body.trim() !== String(prepared.payload.content || '').trim()) {
                const frozenBody = String(prepared.payload.content || '');
                this.setData({
                    body: frozenBody,
                    countWarning: frozenBody.length >= COUNT_WARN_AT,
                    submitDisabled: false,
                    pendingSubmissionMessage: '存在未确认回答，请点击发布重试',
                });
                wx.showToast({ title: '存在未确认回答，请点击发布重试', icon: 'none' });
                return;
            }
            const res = await (0, answer_service_1.publishAnswer)(prepared.payload, prepared.token);
            if (!(0, submission_1.isPendingSubmissionOwner)(prepared)) {
                this._pendingSubmission = null;
                return;
            }
            if (!res.ok) {
                this.showSubmissionError(res.message || '发布失败，请稍后重试', res.errorType, res.businessCode);
                return;
            }
            this.completeSubmission(res.data, prepared);
        }
        finally {
            this.setData({
                submitting: false,
                submitDisabled: !this._pendingSubmission && !this.data.body.trim(),
                countWarning: this.data.body.length >= COUNT_WARN_AT,
            });
        }
    },
    async restorePendingSubmission(questionId) {
        const record = (0, submission_1.getPendingSubmission)('answer-publish', `question:${questionId}`);
        if (!record) {
            return;
        }
        if ((0, submission_1.isSubmissionExpired)(record)) {
            (0, submission_1.clearPendingSubmission)(record);
            wx.showToast({ title: '提交凭证已过期，请先核对发布记录', icon: 'none' });
            return;
        }
        this._pendingSubmission = record;
        // 状态查询期间也允许点击“发布”，由发送前校验决定是否安全发送冻结 payload。
        this.setData({ submitDisabled: false });
        const status = await (0, submission_service_1.querySubmissionStatus)('answer-publish', record.token);
        if (!(0, submission_1.isPendingSubmissionCurrent)(this._pendingSubmission, record)) {
            if (this._pendingSubmission?.token === record.token) {
                this._pendingSubmission = null;
            }
            return;
        }
        if (!status.ok) {
            this.setData({
                body: String(record.payload.content || ''),
                pendingSubmissionMessage: '存在未确认回答，请点击发布重试',
                submitDisabled: false,
            });
            return;
        }
        if (status.data.status === 'SUCCEEDED' && status.data.data) {
            (0, submission_1.clearPendingSubmission)(record);
            this._pendingSubmission = null;
            this.completeSubmission(status.data.data, record);
            return;
        }
        if (status.data.status === 'EXPIRED') {
            (0, submission_1.clearPendingSubmission)(record);
            this._pendingSubmission = null;
            wx.showToast({ title: '提交凭证已过期，请先核对发布记录', icon: 'none' });
            return;
        }
        this.setData({
            body: String(record.payload.content || ''),
            pendingSubmissionMessage: '存在未确认回答，请点击发布重试',
            submitDisabled: false,
        });
    },
    showSubmissionError(message, errorType, businessCode) {
        if (errorType === 'submissionExpired' || businessCode === 400) {
            const record = this._pendingSubmission;
            if (record) {
                (0, submission_1.clearPendingSubmission)(record);
            }
            this._pendingSubmission = null;
        }
        const display = message || '发布失败，请稍后重试';
        this.setData({ pendingSubmissionMessage: display });
        wx.showToast({ title: display.slice(0, 18), icon: 'none' });
    },
    completeSubmission(result, record) {
        this._submissionCompleted = true;
        (0, submission_1.clearPendingSubmission)(record);
        this._pendingSubmission = null;
        this.setData({ pendingSubmissionMessage: '' });
        wx.showToast({ title: '已提交审核，通过后展示', icon: 'success' });
        const self = this;
        const ec = typeof self.getOpenerEventChannel === 'function' ? self.getOpenerEventChannel() : null;
        if (ec && typeof ec.emit === 'function') {
            ec.emit('published', { answerId: result.answerId });
        }
        setTimeout(() => {
            wx.navigateBack({ fail: () => { } });
        }, 400);
    },
});
