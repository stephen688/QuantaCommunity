import { definePageController } from '../../runtime/migration';
import {
  CONTENT_TYPE_ALL,
  CONTENT_TYPE_LIFE,
  CONTENT_TYPE_PROFESSIONAL,
  type ContentTypeFilter,
} from '../../constants/content';
import {
  buildRagSearchRequest,
  mapRagResponseToAiSummary,
  mapRagResponseToCards,
  ragSearchContent,
} from '../../services/rag.service';
import type { ApiErrorType } from '../../types/api';
import type { ContentCardModel } from '../../types/content';
import { feedFullScreenError } from '../../utils/feed-error';
import { parseAiSummary } from '../../utils/ai-summary-text';
import { navigateToUserProfileFromEvent } from '../../utils/user-profile-nav';
import { patchContentCardInList } from '../../utils/content-card-list';
import { navigateFromContentCardEvent } from '../../utils/content-card-navigate';

function safeDecodeKeyword(raw: string): string {
  const s = (raw || '').trim();
  if (!s) {
    return '';
  }
  try {
    return decodeURIComponent(s);
  } catch {
    return s;
  }
}

function parseFilterFromQuery(q: Record<string, string | undefined>): ContentTypeFilter {
  const raw = q.contentType;
  if (raw === '1' || raw === `${CONTENT_TYPE_LIFE}`) {
    return CONTENT_TYPE_LIFE;
  }
  if (raw === '2' || raw === `${CONTENT_TYPE_PROFESSIONAL}`) {
    return CONTENT_TYPE_PROFESSIONAL;
  }
  return CONTENT_TYPE_ALL;
}

function filterLabel(filter: ContentTypeFilter): string {
  if (filter === CONTENT_TYPE_LIFE) {
    return '生活分区';
  }
  if (filter === CONTENT_TYPE_PROFESSIONAL) {
    return '专业分区';
  }
  return '全部分区';
}

function buildSearchUrl(keyword: string, filter: ContentTypeFilter): string {
  let url = `/pages/search/index?keyword=${encodeURIComponent(keyword)}`;
  if (filter === CONTENT_TYPE_LIFE) {
    url += '&contentType=1';
  } else if (filter === CONTENT_TYPE_PROFESSIONAL) {
    url += '&contentType=2';
  }
  return url;
}

export default definePageController({
  data: {
    keyword: '',
    filter: CONTENT_TYPE_ALL as ContentTypeFilter,
    filterLabel: '全部分区',
    summary: '',
    summaryBlocks: [] as ReturnType<typeof parseAiSummary>,
    sourceCount: 0,
    emptyHint: '',
    sourceList: [] as ContentCardModel[],
    loading: true,
    errorType: '' as ApiErrorType | '',
    errorMessage: '',
    stateTitle: '',
    stateActionText: '',
    navBarTotal: 68,
    scrollHeight: 599,
  },

  _detailPageToken: 0,

  onUnload() {
    this._detailPageToken += 1;
  },

  onLoad(query: Record<string, string | undefined>) {
    const keyword = safeDecodeKeyword(query.keyword ?? '');
    const filter = parseFilterFromQuery(query);
    if (!keyword) {
      this.setData({
        loading: false,
        summaryBlocks: [],
        sourceCount: 0,
        ...feedFullScreenError({
          ok: false,
          errorType: 'invalidData',
          message: '搜索关键词无效',
        }),
      });
      return;
    }
    this.setData({
      keyword,
      filter,
      filterLabel: filterLabel(filter),
    });
    void this.load();
  },

  onNavMetrics(e: WechatMiniprogram.CustomEvent<{ totalHeight?: number }>) {
    const totalHeight = Number(e.detail?.totalHeight);
    if (!Number.isFinite(totalHeight) || totalHeight <= 0) {
      return;
    }
    let windowHeight = 667;
    try {
      const info = wx.getWindowInfo?.();
      windowHeight = Number(info?.windowHeight) || Number(wx.getSystemInfoSync?.().windowHeight) || windowHeight;
    } catch {
      // Keep the small-screen fallback when the navigation APIs are unavailable.
    }
    this.setData({
      navBarTotal: totalHeight,
      scrollHeight: Math.max(1, windowHeight - totalHeight),
    });
  },

  onBackToSearch() {
    const pages = getCurrentPages();
    if (pages.length > 1) {
      wx.navigateBack();
      return;
    }
    wx.navigateTo({ url: buildSearchUrl(this.data.keyword, this.data.filter) });
  },

  onStateAction() {
    void this.load();
  },

  onCardTap(e: WechatMiniprogram.CustomEvent<{ item: ContentCardModel }>) {
    navigateFromContentCardEvent(e);
  },

  onCardAuthorTap(e: WechatMiniprogram.CustomEvent<{ userId?: number }>) {
    navigateToUserProfileFromEvent(e);
  },

  onCardInteractionChange(e: WechatMiniprogram.CustomEvent<{ item: ContentCardModel }>) {
    const next = e.detail?.item;
    if (!next?.contentId) {
      return;
    }
    this.setData({
      sourceList: patchContentCardInList(this.data.sourceList, next),
    });
  },

  async load() {
    const token = ++this._detailPageToken;
    const { keyword, filter } = this.data;
    this.setData({
      loading: true,
      errorType: '',
      errorMessage: '',
      stateTitle: '',
      stateActionText: '',
      summary: '',
      summaryBlocks: [],
      sourceCount: 0,
      emptyHint: '',
      sourceList: [],
    });
    try {
      const res = await ragSearchContent(buildRagSearchRequest(keyword, filter, true));
      if (token !== this._detailPageToken) {
        return;
      }
      if (!res.ok) {
        this.setData({
          loading: false,
          ...feedFullScreenError(res),
        });
        return;
      }
      const ai = mapRagResponseToAiSummary(res.data, keyword, filter);
      const sourceList = mapRagResponseToCards(res.data);
      const summary = (ai.summary || '').trim();
      this.setData({
        loading: false,
        summary,
        summaryBlocks: parseAiSummary(summary),
        sourceCount: ai.sourceCount,
        sourceList,
        emptyHint: ai.errorMessage || '',
        errorType: '',
        errorMessage: '',
        stateTitle: '',
        stateActionText: '',
      });
    } catch {
      if (token !== this._detailPageToken) {
        return;
      }
      this.setData({
        loading: false,
        ...feedFullScreenError({
          ok: false,
          errorType: 'network',
          message: '请求异常，请稍后重试',
        }),
      });
    }
  },
});
