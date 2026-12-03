"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
/** 点赞/关注/评论二级通知页；真实目标查询、分类已读及互动沿用现有服务。 */
const request_1 = require("../../constants/request");
const route_1 = require("../../constants/route");
const notification_service_1 = require("../../services/notification.service");
const notification_interaction_service_1 = require("../../services/notification-interaction.service");
const follow_service_1 = require("../../services/follow.service");
const comment_service_1 = require("../../services/comment.service");
const user_service_1 = require("../../services/user.service");
const feed_error_1 = require("../../utils/feed-error");
const user_profile_nav_1 = require("../../utils/user-profile-nav");
const titles = { like: '收到的赞', follow: '新增关注', comment: '收到的评论和@' };
function hasMore(page, pageNum, size, fetched) {
    if (typeof page.hasMore === 'boolean')
        return page.hasMore;
    if (typeof page.total === 'number')
        return pageNum * size < page.total;
    return fetched >= size;
}
Page({
    data: {
        category: 'like', title: titles.like,
        list: [], visibleList: [],
        filter: 'all', filters: [],
        statusBarHeight: 24, navBarHeight: 44, navBarTotal: 68, navTitleWidth: 190, titleFontSize: 18,
        loading: true, refreshing: false, loadingMore: false, finished: false, loadMoreError: false,
        errorType: '', stateTitle: '', errorMessage: '', stateActionText: '',
        page: 1, pageSize: request_1.DEFAULT_PAGE_SIZE, hasUnread: false, readingAll: false, openingId: 0,
        busyUserIds: [], busyCommentIds: [],
    },
    _epoch: 0,
    _destroyed: false,
    _active: true,
    _loaded: false,
    _unreadEpoch: 0,
    _mutationVersion: 0,
    _contextMutationVersion: 0,
    _followMutations: new Map(),
    _likeMutations: new Map(),
    _context: (0, notification_interaction_service_1.createNotificationContext)(),
    _reads: new Map(),
    _confirmedReads: new Set(),
    onLoad(query) {
        const category = query.category;
        if (category !== 'like' && category !== 'follow' && category !== 'comment') {
            this.setData({ loading: false, errorType: 'invalidData', stateTitle: '通知分类不存在', stateActionText: '返回消息中心' });
            return;
        }
        this._reads = new Map();
        this._confirmedReads = new Set();
        this._followMutations = new Map();
        this._likeMutations = new Map();
        this.setData({ category, title: titles[category], filters: category === 'comment'
                ? [{ key: 'all', label: '全部' }, { key: 'comment', label: '评论' }, { key: 'mention', label: '@我' }] : [] });
        this.initNavigation();
        void this.loadFirstPage();
    },
    onShow() {
        this._active = true;
        if (this._loaded)
            void this.loadFirstPage(true);
        void this.refreshUnread();
    },
    onHide() { this._active = false; },
    onUnload() { this._destroyed = true; this._active = false; this._epoch++; },
    initNavigation() {
        try {
            const info = wx.getWindowInfo();
            const capsule = wx.getMenuButtonBoundingClientRect();
            const statusBarHeight = info.statusBarHeight || 24;
            const navBarHeight = Math.max(44, capsule.height + Math.max(0, capsule.top - statusBarHeight) * 2);
            this.setData({ statusBarHeight, navBarHeight, navBarTotal: statusBarHeight + navBarHeight,
                navTitleWidth: Math.max(120, info.windowWidth - 2 * (info.windowWidth - capsule.left + 8)),
                titleFontSize: info.windowWidth < 360 ? 16 : 18 });
        }
        catch { /* 缺少布局 API 的环境保留默认值。 */ }
    },
    onBack() { wx.navigateBack({ fail: () => wx.switchTab({ url: route_1.ROUTES.NOTIFICATION }) }); },
    onStateAction() {
        if (this.data.errorType === 'invalidData')
            this.onBack();
        else
            void this.loadFirstPage();
    },
    onPullDownRefresh() { void this.loadFirstPage(true); },
    onReachBottom() { void this.loadMore(); },
    onFooterRetry() { void this.loadMore(); },
    onFilterTap(event) {
        const key = event.currentTarget.dataset.filter;
        if (!this.data.filters.some(filter => filter.key === key))
            return;
        this.setData({ filter: key });
        this.updateRows(this.data.list);
    },
    updateRows(input, snapshotVersion) {
        const version = snapshotVersion ?? this._mutationVersion;
        const list = input.map(row => {
            const follow = this._followMutations.get(row.actorUserId || 0);
            const like = this._likeMutations.get(row.target?.commentId || 0);
            return { ...row, ...(follow && follow.version > version ? { isFollowed: follow.value, isSelf: follow.isSelf ?? row.isSelf, profileReady: true } : {}),
                ...(like && like.version > version ? { liked: like.value } : {}) };
        });
        const visibleList = list.filter(row => this.data.filter === 'all' ||
            (this.data.filter === 'mention' ? row.type === 'COMMENT_MENTION' : row.type !== 'COMMENT_MENTION'));
        this.setData({ list, visibleList });
    },
    async refreshUnread() {
        const epoch = this._epoch;
        const unreadEpoch = ++this._unreadEpoch;
        const result = await (0, notification_service_1.getNotificationUnreadCounts)();
        if (result.ok && epoch === this._epoch && unreadEpoch === this._unreadEpoch && !this._destroyed)
            this.setData({ hasUnread: result.data[this.data.category] > 0 });
    },
    async loadFirstPage(refresh = false) {
        const epoch = ++this._epoch;
        const context = (0, notification_interaction_service_1.createNotificationContext)(() => epoch === this._epoch && !this._destroyed);
        this._context = context;
        const mutationVersion = this._mutationVersion;
        this._contextMutationVersion = mutationVersion;
        this.setData({ loading: !refresh || !this.data.list.length, refreshing: refresh, loadingMore: false, loadMoreError: false, errorType: '' });
        try {
            const result = await (0, notification_service_1.getNotificationList)(1, this.data.pageSize, this.data.category);
            if (epoch !== this._epoch || this._destroyed)
                return;
            if (!result.ok) {
                if (refresh && this.data.list.length)
                    wx.showToast({ title: '刷新失败，请重试', icon: 'none' });
                else
                    this.setData((0, feed_error_1.feedFullScreenError)(result));
                return;
            }
            const items = (0, notification_service_1.mapNotificationPageToItems)(result.data).map(item => this._confirmedReads.has(item.id) ? { ...item, read: true } : item);
            const previous = new Map(this.data.list.map(row => [row.id, row]));
            this.updateRows(items.map(item => previous.has(item.id) ? { ...previous.get(item.id), ...item } : (0, notification_interaction_service_1.baseNotificationRow)(item)));
            this.setData({ page: 1, finished: !hasMore(result.data, 1, this.data.pageSize, result.data.list?.length || 0), loading: false });
            const rows = await context.hydrate(items);
            if (epoch !== this._epoch || this._destroyed)
                return;
            this.updateRows(rows.map(row => this._confirmedReads.has(row.id) ? { ...row, read: true } : row), mutationVersion);
            this._loaded = true;
            void this.refreshUnread();
        }
        catch {
            if (epoch === this._epoch && !this._destroyed)
                this.setData((0, feed_error_1.feedFullScreenError)({ ok: false, errorType: 'network', message: '请求失败，请重试' }));
        }
        finally {
            if (epoch === this._epoch && !this._destroyed) {
                this.setData({ loading: false, refreshing: false });
                if (refresh)
                    wx.stopPullDownRefresh();
            }
        }
    },
    async loadMore() {
        if (this.data.loading || this.data.refreshing || this.data.loadingMore || this.data.finished)
            return;
        const epoch = this._epoch;
        const context = this._context;
        this.setData({ loadingMore: true, loadMoreError: false });
        try {
            const next = this.data.page + 1;
            const result = await (0, notification_service_1.getNotificationList)(next, this.data.pageSize, this.data.category);
            if (epoch !== this._epoch || this._destroyed)
                return;
            if (!result.ok) {
                this.setData({ loadMoreError: true });
                return;
            }
            const rows = await context.hydrate((0, notification_service_1.mapNotificationPageToItems)(result.data));
            if (epoch !== this._epoch || this._destroyed)
                return;
            const ids = new Set(this.data.list.map(row => row.id));
            this.updateRows([...this.data.list, ...rows.filter(row => !ids.has(row.id)).map(row => this._confirmedReads.has(row.id) ? { ...row, read: true } : row)], this._contextMutationVersion);
            this.setData({ page: next, finished: !hasMore(result.data, next, this.data.pageSize, result.data.list?.length || 0) });
        }
        catch {
            if (epoch === this._epoch && !this._destroyed)
                this.setData({ loadMoreError: true });
        }
        finally {
            if (epoch === this._epoch && !this._destroyed)
                this.setData({ loadingMore: false });
        }
    },
    rowFromEvent(event) {
        return this.data.list.find(row => row.id === Number(event.currentTarget.dataset.id));
    },
    onActorTap(event) {
        const row = this.rowFromEvent(event);
        if (row)
            (0, user_profile_nav_1.navigateToUserProfile)(row.actorUserId);
    },
    readOne(id) {
        const pending = this._reads.get(id);
        if (pending)
            return pending;
        const work = (0, notification_service_1.markNotificationRead)(id).then(result => {
            if (!result.ok)
                return false;
            if (!this._destroyed) {
                this._confirmedReads.add(id);
                this.updateRows(this.data.list.map(row => row.id === id ? { ...row, read: true } : row));
            }
            return true;
        }).catch(() => false).finally(() => this._reads.delete(id));
        this._reads.set(id, work);
        return work;
    },
    async onItemTap(event, reply = false) {
        const row = this.rowFromEvent(event);
        if (!row || this.data.openingId)
            return;
        const epoch = this._epoch;
        this.setData({ openingId: row.id });
        try {
            const target = this.data.category === 'follow' ? null : row.target || await this._context.resolveTarget(row);
            if (!row.read && !await this.readOne(row.id))
                throw new Error('操作失败，请重试');
            if (epoch !== this._epoch || !this._active || this._destroyed)
                return;
            void this.refreshUnread();
            if (!target)
                (0, user_profile_nav_1.navigateToUserProfile)(row.actorUserId);
            else {
                (0, notification_interaction_service_1.rememberNotificationTarget)(target);
                wx.navigateTo({ url: (0, notification_interaction_service_1.notificationTargetUrl)(target) + (reply ? '&reply=1' : '') });
            }
        }
        catch (error) {
            if (!this._destroyed && this._active)
                wx.showToast({ title: error instanceof Error ? error.message : '内容暂不可用', icon: 'none' });
        }
        finally {
            if (!this._destroyed)
                this.setData({ openingId: 0 });
        }
    },
    onReplyTap(event) { void this.onItemTap(event, true); },
    async onFollowTap(event) {
        const row = this.rowFromEvent(event);
        const userId = (0, notification_interaction_service_1.notificationPositiveId)(row?.actorUserId);
        if (!row || !userId || this.data.busyUserIds.includes(userId) || row.isFollowed || row.isSelf)
            return;
        this.setData({ busyUserIds: [...this.data.busyUserIds, userId] });
        try {
            if (!row.profileReady) {
                const profile = await (0, user_service_1.getUserProfile)(userId);
                if (!profile.ok)
                    throw new Error('用户信息加载失败，请重试');
                if (profile.data.isFollowed === true || profile.data.isSelf === true) {
                    this._followMutations.set(userId, { version: ++this._mutationVersion, value: profile.data.isFollowed === true, isSelf: profile.data.isSelf === true });
                    this.updateRows(this.data.list.map(item => item.actorUserId === userId ? { ...item, profileReady: true, isFollowed: profile.data.isFollowed === true, isSelf: profile.data.isSelf === true } : item));
                    return;
                }
            }
            const result = await (0, follow_service_1.setFollowUser)(userId, true);
            if (!result.ok)
                throw new Error(result.message || '关注失败，请重试');
            this._followMutations.set(userId, { version: ++this._mutationVersion, value: result.data.isFollowed === true });
            if (!this._destroyed)
                this.updateRows(this.data.list.map(item => item.actorUserId === userId ? { ...item, profileReady: true, isFollowed: result.data.isFollowed === true } : item));
        }
        catch (error) {
            if (!this._destroyed)
                wx.showToast({ title: error instanceof Error ? error.message : '关注失败，请重试', icon: 'none' });
        }
        finally {
            if (!this._destroyed)
                this.setData({ busyUserIds: this.data.busyUserIds.filter(id => id !== userId) });
        }
    },
    async onLikeTap(event) {
        const row = this.rowFromEvent(event);
        const commentId = row?.target?.commentId;
        if (!row || !commentId || this.data.busyCommentIds.includes(commentId))
            return;
        this.setData({ busyCommentIds: [...this.data.busyCommentIds, commentId] });
        try {
            const result = await (0, comment_service_1.likeComment)(commentId, !row.liked);
            if (!result.ok)
                throw new Error(result.message || '点赞失败，请重试');
            this._likeMutations.set(commentId, { version: ++this._mutationVersion, value: result.data.isLiked === true });
            if (!this._destroyed)
                this.updateRows(this.data.list.map(item => item.target?.commentId === commentId ? { ...item, liked: result.data.isLiked === true } : item));
        }
        catch (error) {
            if (!this._destroyed)
                wx.showToast({ title: error instanceof Error ? error.message : '点赞失败，请重试', icon: 'none' });
        }
        finally {
            if (!this._destroyed)
                this.setData({ busyCommentIds: this.data.busyCommentIds.filter(id => id !== commentId) });
        }
    },
    async onReadAll() {
        if (!this.data.hasUnread || this.data.readingAll || this.data.loading)
            return;
        const category = this.data.category;
        this.setData({ readingAll: true });
        try {
            const ids = new Set();
            for (let page = 1;; page++) {
                if (this._destroyed)
                    return;
                const result = await (0, notification_service_1.getNotificationList)(page, this.data.pageSize, category);
                if (!result.ok)
                    throw new Error('读取未读通知失败，请重试');
                for (const item of (0, notification_service_1.mapNotificationPageToItems)(result.data))
                    if (!item.read)
                        ids.add(item.id);
                if (!hasMore(result.data, page, this.data.pageSize, result.data.list?.length || 0) || !result.data.list?.length)
                    break;
            }
            const list = [...ids];
            for (let index = 0; index < list.length; index += 3) {
                if (this._destroyed)
                    return;
                const results = await Promise.all(list.slice(index, index + 3).map(id => this.readOne(id)));
                if (results.some(ok => !ok))
                    throw new Error('部分通知未读，请重试');
            }
            if (!this._destroyed)
                this.setData({ hasUnread: false });
        }
        catch (error) {
            if (!this._destroyed)
                wx.showToast({ title: error instanceof Error ? error.message : '操作失败，请重试', icon: 'none' });
        }
        finally {
            if (!this._destroyed) {
                this.setData({ readingAll: false });
                void this.refreshUnread();
            }
        }
    },
});
