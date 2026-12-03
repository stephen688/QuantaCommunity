"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
const content_1 = require("../../constants/content");
const request_1 = require("../../constants/request");
const route_1 = require("../../constants/route");
const notification_service_1 = require("../../services/notification.service");
const feed_error_1 = require("../../utils/feed-error");
const notification_category_1 = require("../../utils/notification-category");
const format_1 = require("../../utils/format");
const tab_bar_1 = require("../../utils/tab-bar");
function inferNotifHasMore(pageNum, pageSize, fetched, hasMore, total) {
    if (hasMore === true) {
        return true;
    }
    if (hasMore === false) {
        return false;
    }
    if (typeof total === 'number' && total >= 0 && pageSize > 0) {
        if (total === 0) {
            return false;
        }
        const totalPage = Math.ceil(total / pageSize);
        return pageNum < totalPage;
    }
    return fetched >= pageSize;
}
function auditItems(list) {
    return list.filter(item => (0, notification_category_1.notificationCategory)(item.type) === 'audit').map(item => ({
        ...item,
        timeText: (0, format_1.formatRelativeTime)(item.createTime),
        auditIcon: item.type === 'IDENTITY_AUDIT_RESULT' ? 'shield'
            : item.type === 'CONTENT_REPORT_RESULT' || item.type === 'COMMENT_REPORT_RESULT' ? 'report' : 'seal',
    }));
}
function tryOpenPayload(payload) {
    const raw = (payload || '').trim();
    if (!raw) {
        return false;
    }
    try {
        const o = JSON.parse(raw);
        const cid = o.contentId;
        if (cid === undefined || cid === null || !Number.isFinite(Number(cid)) || Number(cid) <= 0) {
            return false;
        }
        const ct = Number(o.contentType);
        if (ct === content_1.CONTENT_TYPE_LIFE) {
            wx.navigateTo({ url: `${route_1.ROUTES.DETAIL_LIFE}?contentId=${cid}` });
            return true;
        }
        if (ct === content_1.CONTENT_TYPE_PROFESSIONAL) {
            wx.navigateTo({ url: `${route_1.ROUTES.DETAIL_PRO}?contentId=${cid}` });
            return true;
        }
    }
    catch {
        /* MVP：payload 非 JSON 时忽略 */
    }
    return false;
}
Page({
    data: {
        list: [],
        statusBarHeight: 24,
        navBarHeight: 44,
        navBarTotal: 68,
        navContentWidth: 250,
        safeBottom: 0,
        tabBarHeight: 54,
        categories: [
            { key: 'like', label: '点赞', badge: '' },
            { key: 'follow', label: '关注', badge: '' },
            { key: 'comment', label: '评论', badge: '' },
        ],
        loading: true,
        refreshing: false,
        loadingMore: false,
        finished: false,
        errorType: '',
        errorMessage: '',
        stateTitle: '',
        stateActionText: '',
        page: 1,
        pageSize: request_1.DEFAULT_PAGE_SIZE,
        loadMoreError: false,
    },
    _loadMoreLock: false,
    _viewActive: true,
    _destroyed: false,
    _loadEpoch: 0,
    _observerEpoch: 0,
    _countsEpoch: 0,
    _observer: null,
    _reading: new Map(),
    _confirmedReads: new Set(),
    onLoad() {
        this._reading = new Map();
        this._confirmedReads = new Set();
        this._destroyed = false;
        this.initNavigation();
        void this.loadFirstPage();
    },
    onShow() {
        this._viewActive = true;
        this.syncTabBarState();
        void (0, tab_bar_1.refreshCustomTabBarUnread)(this);
        void this.refreshCounts();
        this.observeAuditCards();
    },
    onHide() {
        this._viewActive = false;
        this.stopObserving();
    },
    onUnload() {
        this.onHide();
        this._destroyed = true;
        this._loadEpoch += 1;
        this._countsEpoch += 1;
    },
    initNavigation() {
        try {
            const info = wx.getWindowInfo();
            const statusBarHeight = info.statusBarHeight || 24;
            const capsule = wx.getMenuButtonBoundingClientRect();
            const navBarHeight = capsule.height > 0
                ? Math.max(44, capsule.height + Math.max(0, capsule.top - statusBarHeight) * 2) : 44;
            this.setData({
                statusBarHeight, navBarHeight, navBarTotal: statusBarHeight + navBarHeight,
                navContentWidth: Math.max(160, (capsule.left || info.windowWidth - 96) - 28),
                safeBottom: Math.max(0, info.screenHeight - (info.safeArea?.bottom || info.screenHeight)),
                tabBarHeight: info.windowWidth * 108 / 750,
            });
        }
        catch { /* 保留默认尺寸，兼容缺少布局 API 的环境。 */ }
    },
    async refreshCounts() {
        const epoch = ++this._countsEpoch;
        const res = await (0, notification_service_1.getNotificationUnreadCounts)();
        if (!res.ok || epoch !== this._countsEpoch)
            return;
        this.setData({ categories: this.data.categories.map(item => {
                const count = res.data[item.key];
                return { ...item, badge: count > 99 ? '99+' : count > 0 ? String(count) : '' };
            }) });
    },
    onCategoryTap(e) {
        const entry = this.data.categories.find(item => item.key === e.currentTarget.dataset.category);
        if (entry)
            wx.navigateTo({ url: `${route_1.ROUTES.NOTIFICATION_INTERACTION}?category=${entry.key}` });
    },
    stopObserving() {
        this._observerEpoch += 1;
        this._observer?.disconnect();
        this._observer = null;
    },
    observeAuditCards() {
        this.stopObserving();
        if (!this._viewActive || this.data.loading || this.data.refreshing || !this.data.list.length)
            return;
        const epoch = this._observerEpoch;
        this._observer = this.createIntersectionObserver({ observeAll: true, thresholds: [0.5] });
        this._observer.relativeToViewport({
            top: -this.data.navBarTotal,
            bottom: -(this.data.tabBarHeight + this.data.safeBottom),
        }).observe('.nt__observed', result => {
            if (!this._viewActive || epoch !== this._observerEpoch || result.intersectionRatio < 0.5)
                return;
            const id = Number(result.dataset.id);
            const item = this.data.list.find(row => row.id === id);
            if (item && !item.read && (0, notification_category_1.notificationCategory)(item.type) === 'audit')
                void this.readAudit(id);
        });
    },
    readAudit(id) {
        const pending = this._reading.get(id);
        if (pending)
            return pending;
        const work = (async () => {
            try {
                const res = await (0, notification_service_1.markNotificationRead)(id);
                if (!res.ok)
                    return false;
                if (!this._destroyed) {
                    this._confirmedReads.add(id);
                    this.setData({ list: this.data.list.map(item => item.id === id ? { ...item, read: true } : item) });
                }
                return true;
            }
            catch {
                return false;
            }
            finally {
                this._reading.delete(id);
                if (!this._reading.size && this._viewActive) {
                    void this.refreshCounts();
                    void (0, tab_bar_1.refreshCustomTabBarUnread)(this);
                }
            }
        })();
        this._reading.set(id, work);
        return work;
    },
    onPullDownRefresh() {
        this.setData({ refreshing: true });
        void this.loadFirstPage(true);
    },
    onReachBottom() {
        if (this.data.loading ||
            this.data.refreshing ||
            this.data.loadingMore ||
            this.data.finished ||
            !this.data.list.length) {
            return;
        }
        void this.loadMore();
    },
    onStateAction() {
        void this.loadFirstPage();
    },
    onFooterRetry() {
        this.setData({ loadMoreError: false });
        void this.loadMore();
    },
    async onItemTap(e) {
        const id = Number(e.currentTarget.dataset.id);
        if (!Number.isFinite(id) || id <= 0) {
            return;
        }
        const payload = String(e.currentTarget.dataset.payload || '');
        const item = this.data.list.find(row => row.id === id);
        if (!item)
            return;
        if (!item.read && !await this.readAudit(id)) {
            wx.showToast({ title: '操作失败，请重试', icon: 'none' });
            return;
        }
        if (!tryOpenPayload(payload) && this._viewActive) {
            wx.showModal({ title: item.typeDesc || '审核结果', content: item.content || '暂无详细信息',
                showCancel: false, confirmText: '知道了', confirmColor: '#c94f00' });
        }
    },
    async loadFirstPage(fromRefresh = false) {
        const epoch = ++this._loadEpoch;
        this.stopObserving();
        if (!fromRefresh) {
            this.setData({
                loading: true,
                list: [],
                page: 1,
                finished: false,
                errorType: '',
                errorMessage: '',
                stateTitle: '',
                stateActionText: '',
                loadMoreError: false,
            });
        }
        else {
            this.setData({
                errorType: '',
                errorMessage: '',
                stateTitle: '',
                stateActionText: '',
                loadMoreError: false,
            });
        }
        try {
            const res = await (0, notification_service_1.getNotificationList)(1, this.data.pageSize, 'audit');
            if (epoch !== this._loadEpoch)
                return;
            if (!res.ok) {
                if (fromRefresh) {
                    wx.showToast({ title: '刷新失败', icon: 'none' });
                }
                else {
                    const err = (0, feed_error_1.feedFullScreenError)(res);
                    this.setData({
                        loading: false,
                        errorType: err.errorType,
                        stateTitle: err.stateTitle,
                        errorMessage: err.errorMessage,
                        stateActionText: err.stateActionText,
                    });
                }
                return;
            }
            const page = res.data;
            const items = auditItems((0, notification_service_1.mapNotificationPageToItems)(page)).map(item => this._confirmedReads.has(item.id) ? { ...item, read: true } : item);
            const rawLen = (page.list ?? []).length;
            const finished = !inferNotifHasMore(1, this.data.pageSize, rawLen, page.hasMore, page.total ?? undefined);
            this.setData({
                list: items,
                page: 1,
                finished,
                loading: false,
                errorType: '',
                errorMessage: '',
                stateTitle: '',
                stateActionText: '',
            }, () => this.observeAuditCards());
            void (0, tab_bar_1.refreshCustomTabBarUnread)(this);
            void this.refreshCounts();
        }
        catch {
            if (epoch !== this._loadEpoch)
                return;
            if (fromRefresh) {
                wx.showToast({ title: '刷新失败', icon: 'none' });
            }
            else {
                this.setData({
                    loading: false,
                    ...(0, feed_error_1.feedFullScreenError)({
                        ok: false,
                        errorType: 'network',
                        message: '请求异常，请稍后重试',
                    }),
                });
            }
        }
        finally {
            if (fromRefresh && epoch === this._loadEpoch) {
                wx.stopPullDownRefresh();
                this.setData({ refreshing: false }, () => this.observeAuditCards());
            }
        }
    },
    async loadMore() {
        if (this._loadMoreLock) {
            return;
        }
        if (this.data.loading ||
            this.data.refreshing ||
            this.data.loadingMore ||
            this.data.finished ||
            !this.data.list.length) {
            return;
        }
        this._loadMoreLock = true;
        const epoch = this._loadEpoch;
        this.setData({ loadingMore: true, loadMoreError: false });
        try {
            const next = this.data.page + 1;
            const res = await (0, notification_service_1.getNotificationList)(next, this.data.pageSize, 'audit');
            if (epoch !== this._loadEpoch)
                return;
            if (!res.ok) {
                this.setData({ loadMoreError: true });
                return;
            }
            const page = res.data;
            const more = auditItems((0, notification_service_1.mapNotificationPageToItems)(page)).map(item => this._confirmedReads.has(item.id) ? { ...item, read: true } : item);
            const seen = new Set(this.data.list.map((x) => x.id));
            const merged = [...this.data.list];
            for (const it of more) {
                if (!seen.has(it.id)) {
                    seen.add(it.id);
                    merged.push(it);
                }
            }
            const rawLen = (page.list ?? []).length;
            const finished = !inferNotifHasMore(next, this.data.pageSize, rawLen, page.hasMore, page.total ?? undefined);
            this.setData({
                list: merged,
                page: next,
                finished,
            }, () => this.observeAuditCards());
            void (0, tab_bar_1.refreshCustomTabBarUnread)(this);
        }
        catch {
            if (epoch === this._loadEpoch)
                this.setData({ loadMoreError: true });
        }
        finally {
            this._loadMoreLock = false;
            this.setData({ loadingMore: false });
        }
    },
    syncTabBarState() {
        (0, tab_bar_1.syncCustomTabBarSelected)(this, 2);
    },
});
