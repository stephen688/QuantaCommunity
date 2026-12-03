import { definePageController } from '../../runtime/migration';
import { CONTENT_TYPE_LIFE, CONTENT_TYPE_PROFESSIONAL } from '../../constants/content';
import { DEFAULT_PAGE_SIZE } from '../../constants/request';
import { ROUTES } from '../../constants/route';
import { getAnswerDetail } from '../../services/answer.service';
import { notificationPositiveId, notificationTargetUrl } from '../../services/notification-interaction.service';
import {
  getNotificationList,
  mapNotificationPageToItems,
  getNotificationUnreadCounts,
  markNotificationRead,
} from '../../services/notification.service';
import type { ApiErrorType } from '../../types/api';
import type { NotificationItemModel } from '../../types/notification';
import { feedFullScreenError } from '../../utils/feed-error';
import { notificationCategory } from '../../utils/notification-category';
import { formatRelativeTime } from '../../utils/format';
import { getToken } from '../../utils/storage';
import {
  getCustomTabBar,
  refreshCustomTabBarUnread,
  syncCustomTabBarSelected,
} from '../../utils/tab-bar';

function inferNotifHasMore(
  pageNum: number,
  pageSize: number,
  fetched: number,
  hasMore?: boolean | null,
  total?: number | null,
): boolean {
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

type AuditItem = NotificationItemModel & { timeText: string; auditIcon: string };
function auditItems(list: NotificationItemModel[]): AuditItem[] {
  return list.filter(item => notificationCategory(item.type) === 'audit').map(item => ({
    ...item,
    timeText: formatRelativeTime(item.createTime),
    auditIcon: item.type === 'IDENTITY_AUDIT_RESULT' ? 'shield'
      : item.type === 'CONTENT_REPORT_RESULT' || item.type === 'COMMENT_REPORT_RESULT' ? 'report' : 'seal',
  }));
}

async function tryOpenPayload(item: NotificationItemModel, active: () => boolean): Promise<boolean> {
  const raw = (item.payload || '').trim();
  if (!raw) {
    return false;
  }
  try {
    const data = JSON.parse(raw) as { contentId?: number; contentType?: number; answerId?: number };
    const answerId = notificationPositiveId(data.answerId);
    if (item.type === 'ANSWER_AUDIT_RESULT' && answerId) {
      const answer = await getAnswerDetail(answerId);
      if (!active() || !answer.ok) return false;
      const questionId = notificationPositiveId(answer.data.questionId);
      if (!questionId) return false;
      wx.navigateTo({ url: notificationTargetUrl({ contentId: questionId, contentType: CONTENT_TYPE_PROFESSIONAL, answerId }) });
      return true;
    }
    const contentId = notificationPositiveId(data.contentId);
    const contentType = Number(data.contentType);
    if (active() && contentId && (contentType === CONTENT_TYPE_LIFE || contentType === CONTENT_TYPE_PROFESSIONAL)) {
      wx.navigateTo({ url: notificationTargetUrl({ contentId, contentType }) });
      return true;
    }
  } catch {
    // 老通知可能没有可访问的目标，保留审核内容弹窗。
  }
  return false;
}

export default definePageController({
  data: {
    list: [] as AuditItem[],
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
    errorType: '' as ApiErrorType | '',
    errorMessage: '',
    stateTitle: '',
    stateActionText: '',
    page: 1,
    pageSize: DEFAULT_PAGE_SIZE,
    loadMoreError: false,
  },

  _loadMoreLock: false,
  _viewActive: true,
  _destroyed: false,
  _loadEpoch: 0,
  _observerEpoch: 0,
  _tapEpoch: 0,
  _countsEpoch: 0,
  _sessionToken: undefined as string | undefined,
  _observer: null as WechatMiniprogram.IntersectionObserver | null,
  _reading: new Map<number, Promise<boolean>>(),
  _confirmedReads: new Set<number>(),

  onLoad() {
    this._sessionToken = getToken();
    this._reading = new Map();
    this._confirmedReads = new Set();
    this._destroyed = false;
    this.initNavigation();
    void this.loadFirstPage();
  },

  onShow() {
    this._viewActive = true;
    this.syncTabBarState();
    const token = getToken();
    if (token !== this._sessionToken) {
      this._sessionToken = token;
      this._tapEpoch += 1;
      this._countsEpoch += 1;
      this.stopObserving();
      this._reading = new Map();
      this._confirmedReads = new Set();
      if (this.data.refreshing) wx.stopPullDownRefresh();
      this.setData({
        refreshing: false,
        categories: this.data.categories.map(item => ({ ...item, badge: '' })),
      });
      getCustomTabBar(this)?.setUnread?.(0);
      void this.loadFirstPage();
      return;
    }
    void refreshCustomTabBarUnread(this);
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
    } catch { /* 保留默认尺寸，兼容缺少布局 API 的环境。 */ }
  },

  async refreshCounts() {
    const epoch = ++this._countsEpoch;
    const token = getToken();
    const res = await getNotificationUnreadCounts();
    if (!res.ok || epoch !== this._countsEpoch || token !== getToken()) return;
    this.setData({ categories: this.data.categories.map(item => {
      const count = res.data[item.key as 'like' | 'follow' | 'comment'];
      return { ...item, badge: count > 99 ? '99+' : count > 0 ? String(count) : '' };
    }) });
  },

  onCategoryTap(e: WechatMiniprogram.TouchEvent) {
    const entry = this.data.categories.find(item => item.key === e.currentTarget.dataset.category);
    if (entry) wx.navigateTo({ url: `${ROUTES.NOTIFICATION_INTERACTION}?category=${entry.key}` });
  },

  stopObserving() {
    this._observerEpoch += 1;
    this._observer?.disconnect();
    this._observer = null;
  },

  observeAuditCards() {
    this.stopObserving();
    if (!this._viewActive || this.data.loading || this.data.refreshing || !this.data.list.length) return;
    const epoch = this._observerEpoch;
    this._observer = this.createIntersectionObserver({ observeAll: true, thresholds: [0.5] });
    this._observer.relativeToViewport({
      top: -this.data.navBarTotal,
      bottom: -(this.data.tabBarHeight + this.data.safeBottom),
    }).observe('.nt__observed', result => {
      if (!this._viewActive || epoch !== this._observerEpoch || result.intersectionRatio < 0.5) return;
      const id = Number(result.dataset.id);
      const item = this.data.list.find(row => row.id === id);
      if (item && !item.read && notificationCategory(item.type) === 'audit') void this.readAudit(id);
    });
  },

  readAudit(id: number): Promise<boolean> {
    const reading = this._reading;
    const pending = reading.get(id);
    if (pending) return pending;
    const token = getToken();
    const isCurrent = () => reading === this._reading && token === getToken() && !this._destroyed;
    const work = (async () => {
      try {
        const res = await markNotificationRead(id);
        if (!res.ok || !isCurrent()) return false;
        this._confirmedReads.add(id);
        this.setData({ list: this.data.list.map(item => item.id === id ? { ...item, read: true } : item) });
        return true;
      } catch {
        return false;
      } finally {
        reading.delete(id);
        if (!reading.size && this._viewActive && isCurrent()) {
          void this.refreshCounts();
          void refreshCustomTabBarUnread(this);
        }
      }
    })();
    reading.set(id, work);
    return work;
  },

  onPullDownRefresh() {
    this.setData({ refreshing: true });
    void this.loadFirstPage(true);
  },

  onReachBottom() {
    if (
      this.data.loading ||
      this.data.refreshing ||
      this.data.loadingMore ||
      this.data.finished ||
      !this.data.list.length
    ) {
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

  async onItemTap(e: WechatMiniprogram.TouchEvent) {
    const id = Number(e.currentTarget.dataset.id);
    if (!Number.isFinite(id) || id <= 0) {
      return;
    }
    const item = this.data.list.find(row => row.id === id);
    if (!item) return;
    const epoch = ++this._tapEpoch;
    const token = getToken();
    const active = () => this._viewActive && !this._destroyed && epoch === this._tapEpoch && token === getToken();
    if (!item.read && !await this.readAudit(id)) {
      if (active()) wx.showToast({ title: '操作失败，请重试', icon: 'none' });
      return;
    }
    if (active() && !await tryOpenPayload(item, active) && active()) {
      wx.showModal({ title: item.typeDesc || '审核结果', content: item.content || '暂无详细信息',
        showCancel: false, confirmText: '知道了', confirmColor: '#c94f00' });
    }
  },

  async loadFirstPage(fromRefresh: boolean = false) {
    const epoch = ++this._loadEpoch;
    const token = getToken();
    const isCurrent = () => epoch === this._loadEpoch && token === getToken();
    this._loadMoreLock = false;
    this.setData({ loadingMore: false });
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
    } else {
      this.setData({
        errorType: '',
        errorMessage: '',
        stateTitle: '',
        stateActionText: '',
        loadMoreError: false,
      });
    }

    try {
      const res = await getNotificationList(1, this.data.pageSize, 'audit');
      if (!isCurrent()) return;
      if (!res.ok) {
        if (fromRefresh) {
          wx.showToast({ title: '刷新失败', icon: 'none' });
        } else {
          const err = feedFullScreenError(res);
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
      const items = auditItems(mapNotificationPageToItems(page)).map(item =>
        this._confirmedReads.has(item.id) ? { ...item, read: true } : item);
      const rawLen = (page.list ?? []).length;
      const finished = !inferNotifHasMore(
        1,
        this.data.pageSize,
        rawLen,
        page.hasMore,
        page.total ?? undefined,
      );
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
      void refreshCustomTabBarUnread(this);
      void this.refreshCounts();
    } catch {
      if (!isCurrent()) return;
      if (fromRefresh) {
        wx.showToast({ title: '刷新失败', icon: 'none' });
      } else {
        this.setData({
          loading: false,
          ...feedFullScreenError({
            ok: false,
            errorType: 'network',
            message: '请求异常，请稍后重试',
          }),
        });
      }
    } finally {
      if (fromRefresh && isCurrent()) {
        wx.stopPullDownRefresh();
        this.setData({ refreshing: false }, () => this.observeAuditCards());
      }
    }
  },

  async loadMore() {
    if (this._loadMoreLock) {
      return;
    }
    if (
      this.data.loading ||
      this.data.refreshing ||
      this.data.loadingMore ||
      this.data.finished ||
      !this.data.list.length
    ) {
      return;
    }
    this._loadMoreLock = true;
    const epoch = this._loadEpoch;
    const token = getToken();
    const isCurrent = () => epoch === this._loadEpoch && token === getToken();
    this.setData({ loadingMore: true, loadMoreError: false });
    try {
      const next = this.data.page + 1;
      const res = await getNotificationList(next, this.data.pageSize, 'audit');
      if (!isCurrent()) return;
      if (!res.ok) {
        this.setData({ loadMoreError: true });
        return;
      }
      const page = res.data;
      const more = auditItems(mapNotificationPageToItems(page)).map(item =>
        this._confirmedReads.has(item.id) ? { ...item, read: true } : item);
      const seen = new Set(this.data.list.map((x) => x.id));
      const merged = [...this.data.list];
      for (const it of more) {
        if (!seen.has(it.id)) {
          seen.add(it.id);
          merged.push(it);
        }
      }
      const rawLen = (page.list ?? []).length;
      const finished = !inferNotifHasMore(
        next,
        this.data.pageSize,
        rawLen,
        page.hasMore,
        page.total ?? undefined,
      );
      this.setData({
        list: merged,
        page: next,
        finished,
      }, () => this.observeAuditCards());
      void refreshCustomTabBarUnread(this);
    } catch {
      if (isCurrent()) this.setData({ loadMoreError: true });
    } finally {
      if (isCurrent()) {
        this._loadMoreLock = false;
        this.setData({ loadingMore: false });
      }
    }
  },

  syncTabBarState() {
    syncCustomTabBarSelected(this, 2);
  },
});
