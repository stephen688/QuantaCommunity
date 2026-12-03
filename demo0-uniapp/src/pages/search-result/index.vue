<template>
<view class="sqr">
  <view class="sqr__ambient" aria-hidden="true">
    <view class="sqr__orbit" />
  </view>

  <QuantaNavbar title="搜索结果" @back="onBackToSearch" @metrics="onNavMetrics" />

  <view class="sqr__body">
    <view class="sqr__search-bar">
      <SearchInputBar :value="(keyword)" theme="quanta" :readonly="(true)" action-label="修改" placeholder="搜索帖子、问题" @edit="onBackToSearch" />
    </view>

    <view class="sqr__tabs">
      <ContentTypeTabs theme="quanta" :value="(filter)" @change="onFilterChange" />
    </view>
    <FeedSwitchBar v-if="switching" />

    <view v-if="!invalidKeyword" class="sqr__ai">
      <AiSummaryCard theme="quanta" :summary="aiSummary.summary" :source-count="aiSummary.sourceCount"
        :loading="aiSummary.loading" :error-type="aiSummary.errorType" :error-message="aiSummary.errorMessage"
        @opendetail="onAiSummaryTap" />
    </view>

    <FeedSkeleton v-if="loading && !refreshing && list.length === 0 && !switching" variant="assets" />

    <view v-else-if="errorType && list.length === 0 && !switching" class="sqr__state">
      <StateBlock :type="(errorType)" :title="(stateTitle)" :description="(errorMessage)" :actionText="(stateActionText)" @action="onStateAction" />
    </view>

    <view v-else-if="!loading && !errorType && list.length === 0" :class="'sqr__state feed-panel ' + (switching ? 'feed-panel--switching' : '')">
      <StateBlock type="empty" variant="search" title="未找到相关帖子" description="换个关键词或切换分区试试" actionText="返回搜索" @action="onBackToSearch" />
    </view>

    <view v-else :class="'sqr__feed feed-panel content-reveal ' + (switching ? 'feed-panel--switching' : '')">
      <view class="sqr__section-head">
        <text class="sqr__section-title">相关帖子</text>
        <text class="sqr__section-filter">{{filterLabel}}</text>
      </view>
      <view class="sqr__cards feed-panel__body">
        <ContentCard v-for="(item, index) in list" :key="(item.contentId ?? index)" :item="(item)" theme="quanta" layout="search" :highlight-keyword="(keyword)" :showAuthor="(true)" :data-content-id="(item.contentId)" :data-content-type="(item.contentType)" @cardtap="onCardTap" @tapauthor="onCardAuthorTap" @interactionchange="onCardInteractionChange" />
      </view>
      <PageListFooter :visible="(list.length > 0 && !switching)" :loading-more="(loadingMore)" :load-error="(loadMoreError)" :finished="(finished)" @retry="onFooterRetry" />
      <view class="sqr__safe-bottom" />
    </view>
  </view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import QuantaNavbar from '../../components/quanta-navbar/index.vue';
import SearchInputBar from '../../components/search-input-bar/index.vue';
import ContentTypeTabs from '../../components/content-type-tabs/index.vue';
import FeedSkeleton from '../../components/feed-skeleton/index.vue';
import FeedSwitchBar from '../../components/feed-switch-bar/index.vue';
import StateBlock from '../../components/state-block/index.vue';
import ContentCard from '../../components/content-card/index.vue';
import PageListFooter from '../../components/page-list-footer/index.vue';
import AiSummaryCard from '../../components/ai-summary-card/index.vue';

const { state, methods } = useMigrationPage(definition);
const { invalidKeyword, keyword, filter, filterLabel, list, switching, aiSummary, loading, refreshing, loadingMore, finished, errorType, errorMessage, stateTitle, stateActionText, navBarTotal, current, pageSize, loadMoreError } = toRefs(state);
const { onBackToSearch, onNavMetrics, onFilterChange, onStateAction, onCardTap, onCardAuthorTap, onCardInteractionChange, onFooterRetry, onAiSummaryTap } = methods;
</script>

<style>
page {
  background: #f6f7f9;
}

.sqr {
  --color-brand: #c94f00;
  --color-brand-light: #fff1e6;
  --color-brand-muted: rgba(255, 103, 0, 0.08);
  --color-cta: #ff6700;
  --color-bg: #f6f7f9;
  --color-link: #c94f00;
  --color-text-primary: #20243a;
  --color-text-secondary: #747b8a;
  --color-text-tertiary: #858c99;
  --color-divider: #f0f2f5;
  position: relative;
  min-height: 100vh;
  overflow-x: hidden;
  box-sizing: border-box;
  color: #20243a;
  background: #f6f7f9;
}

.sqr__ambient {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 520rpx;
  overflow: hidden;
  pointer-events: none;
  background:
    radial-gradient(ellipse at 64% 8%, rgba(255, 216, 181, 0.48), transparent 64%),
    radial-gradient(ellipse at 99% 25%, rgba(255, 227, 221, 0.55), transparent 66%),
    linear-gradient(180deg, #fffaf7 0%, rgba(255, 250, 247, 0.75) 48%, #f6f7f9 100%);
}

.sqr__orbit {
  position: absolute;
  right: -84rpx;
  top: -100rpx;
  width: 460rpx;
  height: 400rpx;
  border: 2rpx solid rgba(255, 255, 255, 0.7);
  border-radius: 50%;
  transform: rotate(-20deg);
}

.sqr__body {
  position: relative;
  z-index: 1;
  min-height: calc(100vh - 68px);
  padding-bottom: env(safe-area-inset-bottom);
  box-sizing: border-box;
}

.sqr__search-bar {
  padding-top: 0;
}

.sqr__tabs {
  padding: 0 34rpx;
}

.sqr__ai {
  margin: 10rpx 20rpx 0;
}

.sqr__feed {
  padding: 0 20rpx;
  box-sizing: border-box;
}

.sqr__section-head {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  margin: 34rpx 12rpx 21rpx;
}

.sqr__section-title {
  font-size: 27rpx;
  line-height: 1.45;
  font-weight: 600;
  color: #20243a;
}

.sqr__section-filter {
  flex-shrink: 0;
  font-size: 19rpx;
  line-height: 1.4;
  color: #858c99;
}

.sqr__cards {
  display: flex;
  flex-direction: column;
  gap: 23rpx;
}

.sqr__state {
  padding: 40rpx 24rpx;
  box-sizing: border-box;
}

.sqr__safe-bottom {
  height: calc(32rpx + env(safe-area-inset-bottom));
}
</style>
