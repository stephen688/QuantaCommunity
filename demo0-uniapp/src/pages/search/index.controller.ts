import { definePageController } from '../../runtime/migration';
import {
  CONTENT_TYPE_ALL,
  CONTENT_TYPE_LIFE,
  CONTENT_TYPE_PROFESSIONAL,
  type ContentTypeFilter,
} from '../../constants/content';
import { ROUTES } from '../../constants/route';
import { getContentDetail } from '../../services/content.service';
import {
  clearSearchHistory,
  getSearchHistoryKeywords,
  getSearchTrending,
} from '../../services/search.service';
import type { ApiErrorType } from '../../types/api';
import type { SearchHotAlumni, SearchHotQuestion } from '../../types/search';
import { feedFullScreenError } from '../../utils/feed-error';
import { navigateToUserProfile } from '../../utils/user-profile-nav';

const MAX_HOT_KEYWORDS = 6;
const MAX_HOT_QUESTIONS = 3;
const MAX_HOT_ALUMNI = 4;
const DEFAULT_WINDOW_WIDTH = 375;
const HISTORY_COLLAPSED_ROWS_RPX = 140;

type HistoryTagRect = { height?: number } | null | undefined;

type HistorySelectorQuery = {
  select(selector: string): {
    boundingClientRect(callback: (rect: HistoryTagRect) => void): {
      exec(callback?: (rects: HistoryTagRect[]) => void): unknown;
    };
  };
};

function buildSearchResultUrl(keyword: string, filter: ContentTypeFilter): string {
  const k = encodeURIComponent(keyword);
  const scope = filter === CONTENT_TYPE_ALL ? '' : `&contentType=${filter}`;
  return `${ROUTES.SEARCH_RESULT}?keyword=${k}${scope}`;
}

function buildDetailUrlByType(contentId: number, contentType: number): string {
  if (contentType === CONTENT_TYPE_LIFE) {
    return `${ROUTES.DETAIL_LIFE}?contentId=${contentId}`;
  }
  if (contentType === CONTENT_TYPE_PROFESSIONAL) {
    return `${ROUTES.DETAIL_PRO}?contentId=${contentId}`;
  }
  return '';
}

export default definePageController({
  data: {
    inputValue: '',
    searchFilter: CONTENT_TYPE_ALL as ContentTypeFilter,
    historyKeywords: [] as string[],
    historyLoading: true,
    historyErrorType: '' as ApiErrorType | '',
    historyStateTitle: '',
    historyErrorMessage: '',
    historyStateActionText: '',
    hotKeywords: [] as string[],
    hotQuestions: [] as SearchHotQuestion[],
    lastHotKeyword: '',
    hotAlumni: [] as SearchHotAlumni[],
    showHotRecommend: false,
    hotHint: '',
    hotQuestionNavigating: false,
    historyExpanded: false,
    historyCanExpand: false,
    historyCollapsedHeight: DEFAULT_WINDOW_WIDTH / 750 * HISTORY_COLLAPSED_ROWS_RPX,
    statusBarHeight: 24,
    navBarHeight: 44,
    navBarTotal: 68,
    navContentWidth: 250,
  },

  _historyRequestToken: 0,
  _hasShown: false,

  onLoad(query: Record<string, string | undefined> = {}) {
    let keyword = (query.keyword || '').trim();
    try { keyword = decodeURIComponent(keyword); } catch { /* Keep literal malformed input. */ }
    const filter = query.contentType === '1' ? CONTENT_TYPE_LIFE
      : query.contentType === '2' ? CONTENT_TYPE_PROFESSIONAL : CONTENT_TYPE_ALL;
    this.setData({ inputValue: keyword, searchFilter: filter });
    this.initSearchNavigation();
    void this.loadHistory();
    void this.loadHotRecommend();
  },

  onShow() {
    // onLoad is followed by the first onShow; refresh only on a real return.
    if (this._hasShown) {
      void this.loadHistory(true);
    }
    this._hasShown = true;
  },

  onPullDownRefresh() {
    void Promise.all([this.loadHistory(true), this.loadHotRecommend()]).finally(() => {
      wx.stopPullDownRefresh();
    });
  },

  /** 与首页/关注页一致，给真实状态栏和原生胶囊留出空间。 */
  initSearchNavigation() {
    try {
      const windowInfo = wx.getWindowInfo();
      const statusBarHeight = windowInfo.statusBarHeight || 24;
      const windowWidth = windowInfo.windowWidth || DEFAULT_WINDOW_WIDTH;
      const capsule = wx.getMenuButtonBoundingClientRect();
      const navBarHeight = capsule.height > 0
        ? Math.max(44, capsule.height + Math.max(0, capsule.top - statusBarHeight) * 2)
        : 44;
      this.setData({
        statusBarHeight,
        navBarHeight,
        navBarTotal: statusBarHeight + navBarHeight,
        navContentWidth: Math.max(160, (capsule.left || windowWidth - 96) - 28),
        historyCollapsedHeight: windowWidth / 750 * HISTORY_COLLAPSED_ROWS_RPX,
      });
    } catch {
      // 旧基础库保留默认布局，不阻止搜索内容加载。
    }
  },

  onSearchInput(e: WechatMiniprogram.CustomEvent<{ value?: string }>) {
    this.setData({ inputValue: e.detail?.value ?? '' });
  },

  onSearchConfirm(e: WechatMiniprogram.CustomEvent<{ value?: string }>) {
    const keyword = (e.detail?.value ?? this.data.inputValue).trim();
    if (!keyword) {
      wx.showToast({ title: '请输入搜索关键词', icon: 'none' });
      return;
    }
    wx.navigateTo({ url: buildSearchResultUrl(keyword, this.data.searchFilter) });
  },

  onSearchClear() {
    this.setData({ inputValue: '' });
  },

  onSearchCancel() {
    const pages = getCurrentPages();
    if (pages.length > 1) {
      wx.navigateBack();
    }
  },

  onHistoryTap(e: WechatMiniprogram.TouchEvent) {
    const keyword = String(e.currentTarget.dataset.keyword || '').trim();
    if (!keyword) {
      return;
    }
    this.setData({ inputValue: keyword });
    wx.navigateTo({ url: buildSearchResultUrl(keyword, this.data.searchFilter) });
  },

  onHotKeywordTap(e: WechatMiniprogram.TouchEvent) {
    const keyword = String(e.currentTarget.dataset.keyword || '').trim();
    if (!keyword) {
      return;
    }
    this.setData({ inputValue: keyword, lastHotKeyword: keyword });
    wx.navigateTo({ url: buildSearchResultUrl(keyword, this.data.searchFilter) });
  },

  async onHotQuestionTap(e: WechatMiniprogram.TouchEvent) {
    if (this.data.hotQuestionNavigating) {
      return;
    }
    const contentId = Number(e.currentTarget.dataset.contentId);
    if (!Number.isFinite(contentId) || contentId <= 0) {
      return;
    }
    let contentType = Number(e.currentTarget.dataset.contentType);
    if (
      contentType !== CONTENT_TYPE_LIFE &&
      contentType !== CONTENT_TYPE_PROFESSIONAL
    ) {
      this.setData({ hotQuestionNavigating: true });
      wx.showLoading({ title: '加载中', mask: true });
      const res = await getContentDetail(contentId);
      wx.hideLoading();
      this.setData({ hotQuestionNavigating: false });
      if (!res.ok) {
        wx.showToast({ title: res.message || '无法打开详情', icon: 'none' });
        return;
      }
      contentType = Number(res.data?.contentType);
    }
    const url = buildDetailUrlByType(contentId, contentType);
    if (!url) {
      wx.showToast({ title: '内容类型异常', icon: 'none' });
      return;
    }
    wx.navigateTo({ url });
  },

  onHotAlumniTap(e: WechatMiniprogram.TouchEvent) {
    navigateToUserProfile(e.currentTarget.dataset.userId);
  },

  onHistoryStateAction() {
    void this.loadHistory(false);
  },

  onToggleHistory() {
    if (!this.data.historyCanExpand) {
      return;
    }
    this.setData({ historyExpanded: !this.data.historyExpanded });
  },

  /** 在历史关键词渲染后测量自然高度，决定是否显示展开入口。 */
  measureHistoryTags() {
    if (!this.data.historyKeywords.length) {
      this.setData({ historyCanExpand: false, historyExpanded: false });
      return;
    }

    const pageWithQuery = this as unknown as {
      createSelectorQuery?: () => HistorySelectorQuery;
    };
    let query: HistorySelectorQuery | undefined;
    try {
      query = typeof pageWithQuery.createSelectorQuery === 'function'
        ? pageWithQuery.createSelectorQuery()
        : typeof wx.createSelectorQuery === 'function'
          ? wx.createSelectorQuery() as unknown as HistorySelectorQuery
          : undefined;
    } catch {
      query = undefined;
    }
    if (!query) {
      this.setData({ historyCanExpand: false, historyExpanded: false });
      return;
    }

    try {
      query
        .select('.search-page__history-tags')
        .boundingClientRect((rect) => {
          const naturalHeight = Number(rect?.height ?? 0);
          const canExpand = Number.isFinite(naturalHeight) &&
            naturalHeight > Number(this.data.historyCollapsedHeight || 0) + 1;
          this.setData({
            historyCanExpand: canExpand,
            ...(canExpand ? {} : { historyExpanded: false }),
          });
        })
        .exec();
    } catch {
      this.setData({ historyCanExpand: false, historyExpanded: false });
    }
  },

  async onClearHistory() {
    const keywords = this.data.historyKeywords;
    if (!keywords.length) {
      return;
    }
    const confirmRes = await wx.showModal({
      title: '清空历史',
      content: '确认清空全部搜索历史吗？',
      confirmText: '清空',
    });
    if (!confirmRes.confirm) {
      return;
    }
    const res = await clearSearchHistory();
    if (!res.ok) {
      wx.showToast({ title: res.message || '清空失败', icon: 'none' });
      return;
    }
    this._historyRequestToken += 1;
    this.setData({
      historyKeywords: [],
      historyExpanded: false,
      historyCanExpand: false,
    });
  },

  async loadHotRecommend() {
    try {
      const res = await getSearchTrending();
      if (!res.ok) {
        this.setData({
          showHotRecommend: false,
          hotKeywords: [],
          hotQuestions: [],
          hotAlumni: [],
          hotHint: '',
        });
        return;
      }
      const data = res.data;
      const hotKeywords = Array.isArray(data.keywords)
        ? data.keywords.slice(0, MAX_HOT_KEYWORDS)
        : [];
      const hotQuestions = Array.isArray(data.questions)
        ? data.questions.slice(0, MAX_HOT_QUESTIONS)
        : [];
      const hotAlumni = Array.isArray(data.alumni)
        ? data.alumni.slice(0, MAX_HOT_ALUMNI)
        : [];
      const hasContent =
        hotKeywords.length > 0 || hotQuestions.length > 0 || hotAlumni.length > 0;
      this.setData({
        hotKeywords,
        hotQuestions,
        hotAlumni,
        showHotRecommend: hasContent,
        hotHint: '',
      });
    } catch {
      this.setData({
        showHotRecommend: false,
        hotKeywords: [],
        hotQuestions: [],
        hotAlumni: [],
        hotHint: '',
      });
    }
  },

  async loadHistory(fromPullDown: boolean = false) {
    const requestToken = ++this._historyRequestToken;
    if (!fromPullDown) {
      this.setData({
        historyLoading: true,
        historyErrorType: '',
        historyStateTitle: '',
        historyErrorMessage: '',
        historyStateActionText: '',
      });
    }
    try {
      const res = await getSearchHistoryKeywords();
      if (requestToken !== this._historyRequestToken) {
        return;
      }
      if (!res.ok) {
        const shouldRenderHistoryError = !fromPullDown ||
          (this.data.historyLoading && !this.data.historyKeywords.length);
        if (fromPullDown && !shouldRenderHistoryError) {
          wx.showToast({ title: res.message || '刷新失败', icon: 'none' });
        } else {
          const err = feedFullScreenError(res);
          this.setData({
            historyLoading: false,
            historyKeywords: [],
            historyExpanded: false,
            historyCanExpand: false,
            historyErrorType: err.errorType,
            historyStateTitle: err.stateTitle,
            historyErrorMessage: err.errorMessage,
            historyStateActionText: err.stateActionText,
          });
        }
        return;
      }
      const list = Array.isArray(res.data)
        ? res.data.map((item) => String(item ?? '').trim()).filter(Boolean)
        : [];
      this.setData({
        historyKeywords: list,
        historyExpanded: false,
        historyCanExpand: false,
        historyLoading: false,
        historyErrorType: '',
        historyStateTitle: '',
        historyErrorMessage: '',
        historyStateActionText: '',
      }, () => this.measureHistoryTags());
    } catch {
      if (requestToken !== this._historyRequestToken) {
        return;
      }
      const shouldRenderHistoryError = !fromPullDown ||
        (this.data.historyLoading && !this.data.historyKeywords.length);
      if (fromPullDown && !shouldRenderHistoryError) {
        wx.showToast({ title: '刷新失败', icon: 'none' });
      } else {
        const err = feedFullScreenError({
          ok: false,
          errorType: 'network',
          message: '请求异常，请稍后重试',
        });
        this.setData({
          historyLoading: false,
          historyKeywords: [],
          historyExpanded: false,
          historyCanExpand: false,
          historyErrorType: err.errorType,
          historyStateTitle: err.stateTitle,
          historyErrorMessage: err.errorMessage,
          historyStateActionText: err.stateActionText,
        });
      }
    }
  },
});
