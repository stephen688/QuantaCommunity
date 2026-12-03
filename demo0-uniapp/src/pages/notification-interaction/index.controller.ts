import { definePageController } from '../../runtime/migration';
/** 点赞/关注/评论二级通知页；真实目标查询、分类已读及互动沿用现有服务。 */
import { DEFAULT_PAGE_SIZE } from '../../constants/request';
import { ROUTES } from '../../constants/route';
import { getNotificationList, getNotificationUnreadCounts, mapNotificationPageToItems, markNotificationRead } from '../../services/notification.service';
import { baseNotificationRow, createNotificationContext, notificationPositiveId, notificationTargetUrl, rememberNotificationTarget, type InteractionNotificationRow } from '../../services/notification-interaction.service';
import { setFollowUser } from '../../services/follow.service';
import { likeComment } from '../../services/comment.service';
import { getUserProfile } from '../../services/user.service';
import type { ApiErrorType } from '../../types/api';
import { feedFullScreenError } from '../../utils/feed-error';
import { navigateToUserProfile } from '../../utils/user-profile-nav';
import { getToken } from '../../utils/storage';

type Category = 'like' | 'follow' | 'comment';
const titles: Record<Category, string> = { like: '收到的赞', follow: '新增关注', comment: '收到的评论和@' };
function hasMore(page: { hasMore?: boolean | null; total?: number | null }, pageNum: number, size: number, fetched: number): boolean {
  if (typeof page.hasMore === 'boolean') return page.hasMore;
  if (typeof page.total === 'number') return pageNum * size < page.total;
  return fetched >= size;
}

export default definePageController({
  data: {
    category: 'like' as Category, title: titles.like,
    list: [] as InteractionNotificationRow[], visibleList: [] as InteractionNotificationRow[],
    filter: 'all', filters: [] as { key: string; label: string }[],
    statusBarHeight: 24, navBarHeight: 44, navBarTotal: 68, navTitleWidth: 190, titleFontSize: 18,
    loading: true, refreshing: false, loadingMore: false, finished: false, loadMoreError: false,
    errorType: '' as ApiErrorType | '', stateTitle: '', errorMessage: '', stateActionText: '',
    page: 1, pageSize: DEFAULT_PAGE_SIZE, hasUnread: false, readingAll: false, openingId: 0,
    busyUserIds: [] as number[], busyCommentIds: [] as number[],
  },
  _epoch: 0,
  _destroyed: false,
  _active: true,
  _loaded: false,
  _unreadEpoch: 0,
  _sessionToken: undefined as string | undefined,
  _mutationVersion: 0,
  _contextMutationVersion: 0,
  _followMutations: new Map<number, { version: number; value: boolean; isSelf?: boolean }>(),
  _likeMutations: new Map<number, { version: number; value: boolean }>(),
  _context: createNotificationContext(),
  _reads: new Map<number, Promise<boolean>>(),
  _confirmedReads: new Set<number>(),

  onLoad(query: Record<string, string | undefined>) {
    this._sessionToken = getToken();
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
    if (this.data.errorType === 'invalidData') return;
    const token = getToken();
    if (token !== this._sessionToken) {
      this._sessionToken = token;
      this._loaded = false;
      this._reads = new Map();
      this._confirmedReads = new Set();
      this._followMutations = new Map();
      this._likeMutations = new Map();
      this._mutationVersion = 0;
      this._contextMutationVersion = 0;
      if (this.data.refreshing) wx.stopPullDownRefresh();
      this.setData({
        list: [], visibleList: [], hasUnread: false, readingAll: false, openingId: 0,
        busyUserIds: [], busyCommentIds: [], page: 1, finished: false,
      });
      void this.loadFirstPage();
      return;
    }
    if (this._loaded) void this.loadFirstPage(true);
    void this.refreshUnread();
  },
  onHide() { this._active = false; },
  onUnload() { this._destroyed = true; this._active = false; this._epoch++; },
  isCurrentSession(token: string | undefined) {
    return !this._destroyed && token === getToken();
  },
  initNavigation() {
    try {
      const info = wx.getWindowInfo();
      const capsule = wx.getMenuButtonBoundingClientRect();
      const statusBarHeight = info.statusBarHeight || 24;
      const navBarHeight = Math.max(44, capsule.height + Math.max(0, capsule.top - statusBarHeight) * 2);
      this.setData({ statusBarHeight, navBarHeight, navBarTotal: statusBarHeight + navBarHeight,
        navTitleWidth: Math.max(120, info.windowWidth - 2 * (info.windowWidth - capsule.left + 8)),
        titleFontSize: info.windowWidth < 360 ? 16 : 18 });
    } catch { /* 缺少布局 API 的环境保留默认值。 */ }
  },
  onBack() { wx.navigateBack({ fail: () => wx.switchTab({ url: ROUTES.NOTIFICATION }) }); },
  onStateAction() {
    if (this.data.errorType === 'invalidData') this.onBack();
    else void this.loadFirstPage();
  },
  onPullDownRefresh() { void this.loadFirstPage(true); },
  onReachBottom() { void this.loadMore(); },
  onFooterRetry() { void this.loadMore(); },
  onFilterTap(event: WechatMiniprogram.TouchEvent) {
    const key = event.currentTarget.dataset.filter;
    if (!this.data.filters.some(filter => filter.key === key)) return;
    this.setData({ filter: key });
    this.updateRows(this.data.list);
  },
  updateRows(input: InteractionNotificationRow[], snapshotVersion?: number) {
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
    const token = getToken();
    const result = await getNotificationUnreadCounts();
    if (result.ok && epoch === this._epoch && unreadEpoch === this._unreadEpoch && this.isCurrentSession(token)) this.setData({ hasUnread: result.data[this.data.category] > 0 });
  },
  async loadFirstPage(refresh = false) {
    const epoch = ++this._epoch;
    const token = getToken();
    const isCurrent = () => epoch === this._epoch && this.isCurrentSession(token);
    const context = createNotificationContext(isCurrent);
    this._context = context;
    const mutationVersion = this._mutationVersion;
    this._contextMutationVersion = mutationVersion;
    this.setData({ loading: !refresh || !this.data.list.length, refreshing: refresh, loadingMore: false, loadMoreError: false, errorType: '' });
    try {
      const result = await getNotificationList(1, this.data.pageSize, this.data.category);
      if (!isCurrent()) return;
      if (!result.ok) {
        if (refresh && this.data.list.length) wx.showToast({ title: '刷新失败，请重试', icon: 'none' });
        else this.setData(feedFullScreenError(result));
        return;
      }
      const items = mapNotificationPageToItems(result.data).map(item => this._confirmedReads.has(item.id) ? { ...item, read: true } : item);
      const previous = new Map(this.data.list.map(row => [row.id, row]));
      this.updateRows(items.map(item => previous.has(item.id) ? { ...previous.get(item.id)!, ...item } : baseNotificationRow(item)));
      this.setData({ page: 1, finished: !hasMore(result.data, 1, this.data.pageSize, result.data.list?.length || 0), loading: false });
      const rows = await context.hydrate(items);
      if (!isCurrent()) return;
      this.updateRows(rows.map(row => this._confirmedReads.has(row.id) ? { ...row, read: true } : row), mutationVersion);
      this._loaded = true;
      void this.refreshUnread();
    } catch {
      if (isCurrent()) this.setData(feedFullScreenError({ ok: false, errorType: 'network', message: '请求失败，请重试' }));
    } finally {
      if (isCurrent()) {
        this.setData({ loading: false, refreshing: false });
        if (refresh) wx.stopPullDownRefresh();
      }
    }
  },
  async loadMore() {
    if (this.data.loading || this.data.refreshing || this.data.loadingMore || this.data.finished) return;
    const epoch = this._epoch;
    const token = getToken();
    const isCurrent = () => epoch === this._epoch && this.isCurrentSession(token);
    const context = this._context;
    this.setData({ loadingMore: true, loadMoreError: false });
    try {
      const next = this.data.page + 1;
      const result = await getNotificationList(next, this.data.pageSize, this.data.category);
      if (!isCurrent()) return;
      if (!result.ok) { this.setData({ loadMoreError: true }); return; }
      const rows = await context.hydrate(mapNotificationPageToItems(result.data));
      if (!isCurrent()) return;
      const ids = new Set(this.data.list.map(row => row.id));
      this.updateRows([...this.data.list, ...rows.filter(row => !ids.has(row.id)).map(row => this._confirmedReads.has(row.id) ? { ...row, read: true } : row)], this._contextMutationVersion);
      this.setData({ page: next, finished: !hasMore(result.data, next, this.data.pageSize, result.data.list?.length || 0) });
    } catch {
      if (isCurrent()) this.setData({ loadMoreError: true });
    } finally {
      if (isCurrent()) this.setData({ loadingMore: false });
    }
  },
  rowFromEvent(event: WechatMiniprogram.TouchEvent) {
    return this.data.list.find(row => row.id === Number(event.currentTarget.dataset.id));
  },
  onActorTap(event: WechatMiniprogram.TouchEvent) {
    const row = this.rowFromEvent(event);
    if (row) navigateToUserProfile(row.actorUserId);
  },
  readOne(id: number): Promise<boolean> {
    const reads = this._reads;
    const pending = reads.get(id);
    if (pending) return pending;
    const token = getToken();
    const work = markNotificationRead(id).then(result => {
      if (!result.ok || reads !== this._reads || !this.isCurrentSession(token)) return false;
      this._confirmedReads.add(id);
      this.updateRows(this.data.list.map(row => row.id === id ? { ...row, read: true } : row));
      return true;
    }).catch(() => false).finally(() => reads.delete(id));
    reads.set(id, work);
    return work;
  },
  async onItemTap(event: WechatMiniprogram.TouchEvent, reply = false) {
    const row = this.rowFromEvent(event);
    if (!row || this.data.openingId) return;
    const epoch = this._epoch;
    const token = getToken();
    const isCurrent = () => epoch === this._epoch && this._active && this.isCurrentSession(token);
    this.setData({ openingId: row.id });
    try {
      const target = this.data.category === 'follow' ? null : row.target || await this._context.resolveTarget(row);
      if (!isCurrent()) return;
      if (!row.read && !await this.readOne(row.id)) throw new Error('操作失败，请重试');
      if (!isCurrent()) return;
      void this.refreshUnread();
      if (!target) navigateToUserProfile(row.actorUserId);
      else {
        rememberNotificationTarget(target);
        wx.navigateTo({ url: notificationTargetUrl(target) + (reply ? '&reply=1' : '') });
      }
    } catch (error) {
      if (isCurrent()) wx.showToast({ title: error instanceof Error ? error.message : '内容暂不可用', icon: 'none' });
    } finally {
      if (this.isCurrentSession(token)) this.setData({ openingId: 0 });
    }
  },
  onReplyTap(event: WechatMiniprogram.TouchEvent) { void this.onItemTap(event, true); },
  async onFollowTap(event: WechatMiniprogram.TouchEvent) {
    const row = this.rowFromEvent(event);
    const userId = notificationPositiveId(row?.actorUserId);
    if (!row || !userId || this.data.busyUserIds.includes(userId) || row.isFollowed || row.isSelf) return;
    const token = getToken();
    this.setData({ busyUserIds: [...this.data.busyUserIds, userId] });
    try {
      if (!row.profileReady) {
        const profile = await getUserProfile(userId);
        if (!this.isCurrentSession(token)) return;
        if (!profile.ok) throw new Error('用户信息加载失败，请重试');
        if (profile.data.isFollowed === true || profile.data.isSelf === true) {
          this._followMutations.set(userId, { version: ++this._mutationVersion, value: profile.data.isFollowed === true, isSelf: profile.data.isSelf === true });
          this.updateRows(this.data.list.map(item => item.actorUserId === userId ? { ...item, profileReady: true, isFollowed: profile.data.isFollowed === true, isSelf: profile.data.isSelf === true } : item));
          return;
        }
      }
      const result = await setFollowUser(userId, true);
      if (!this.isCurrentSession(token)) return;
      if (!result.ok) throw new Error(result.message || '关注失败，请重试');
      this._followMutations.set(userId, { version: ++this._mutationVersion, value: result.data.isFollowed === true });
      this.updateRows(this.data.list.map(item => item.actorUserId === userId ? { ...item, profileReady: true, isFollowed: result.data.isFollowed === true } : item));
    } catch (error) {
      if (this.isCurrentSession(token)) wx.showToast({ title: error instanceof Error ? error.message : '关注失败，请重试', icon: 'none' });
    } finally {
      if (this.isCurrentSession(token)) this.setData({ busyUserIds: this.data.busyUserIds.filter(id => id !== userId) });
    }
  },
  async onLikeTap(event: WechatMiniprogram.TouchEvent) {
    const row = this.rowFromEvent(event);
    const commentId = row?.target?.commentId;
    if (!row || !commentId || this.data.busyCommentIds.includes(commentId)) return;
    const token = getToken();
    this.setData({ busyCommentIds: [...this.data.busyCommentIds, commentId] });
    try {
      const result = await likeComment(commentId, !row.liked);
      if (!this.isCurrentSession(token)) return;
      if (!result.ok) throw new Error(result.message || '点赞失败，请重试');
      this._likeMutations.set(commentId, { version: ++this._mutationVersion, value: result.data.isLiked === true });
      this.updateRows(this.data.list.map(item => item.target?.commentId === commentId ? { ...item, liked: result.data.isLiked === true } : item));
    } catch (error) {
      if (this.isCurrentSession(token)) wx.showToast({ title: error instanceof Error ? error.message : '点赞失败，请重试', icon: 'none' });
    } finally {
      if (this.isCurrentSession(token)) this.setData({ busyCommentIds: this.data.busyCommentIds.filter(id => id !== commentId) });
    }
  },
  async onReadAll() {
    if (!this.data.hasUnread || this.data.readingAll || this.data.loading) return;
    const category = this.data.category;
    const token = getToken();
    this.setData({ readingAll: true });
    try {
      const ids = new Set<number>();
      for (let page = 1; ; page++) {
        if (!this.isCurrentSession(token)) return;
        const result = await getNotificationList(page, this.data.pageSize, category);
        if (!this.isCurrentSession(token)) return;
        if (!result.ok) throw new Error('读取未读通知失败，请重试');
        for (const item of mapNotificationPageToItems(result.data)) if (!item.read) ids.add(item.id);
        if (!hasMore(result.data, page, this.data.pageSize, result.data.list?.length || 0) || !result.data.list?.length) break;
      }
      const list = [...ids];
      for (let index = 0; index < list.length; index += 3) {
        if (!this.isCurrentSession(token)) return;
        const results = await Promise.all(list.slice(index, index + 3).map(id => this.readOne(id)));
        if (results.some(ok => !ok)) throw new Error('部分通知未读，请重试');
      }
      if (this.isCurrentSession(token)) this.setData({ hasUnread: false });
    } catch (error) {
      if (this.isCurrentSession(token)) wx.showToast({ title: error instanceof Error ? error.message : '操作失败，请重试', icon: 'none' });
    } finally {
      if (this.isCurrentSession(token)) { this.setData({ readingAll: false }); void this.refreshUnread(); }
    }
  },
});
