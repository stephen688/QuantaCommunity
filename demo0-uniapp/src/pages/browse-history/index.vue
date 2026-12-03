<template>
<view class="assets-page">
  <view class="assets__navbar">
    <QuantaNavbar title="浏览历史" @metrics="onNavMetrics" @back="onBack" />
  </view>
  <view :style="'height: ' + (navBarTotal) + 'px;'" />
<view class="assets__body bh">
  <view v-if="list.length > 0" class="bh__bar">
    <text class="bh__bar-text">浏览记录</text>
    <view
      :class="'bh__clear ' + (clearing ? 'bh__clear--disabled' : '')"
      :hover-class="(clearing ? '' : 'bh__clear--hover')"
      @tap="onClearTap"
    >{{clearing ? '清空中' : '清空全部'}}</view>
  </view>

  <FeedSkeleton v-if="loading && !refreshing && list.length === 0" variant="assets" />

  <view v-else-if="errorType && list.length === 0" class="bh__state assets__state">
    <StateBlock
      :type="(errorType)"
      :title="(stateTitle)"
      :description="(errorMessage)"
      :actionText="(stateActionText)"
      @action="onStateAction"
    />
  </view>

  <view v-else-if="!loading && !errorType && list.length === 0" class="bh__state assets__state">
    <StateBlock type="empty" variant="bulletin" title="暂无浏览历史" description="浏览帖子后会自动记录在这里" />
  </view>

  <view v-else class="bh__feed content-reveal">
    <view class="bh__cards assets__cards">
      <ContentCard
        theme="quanta"
        layout="assets"
        v-for="(item, index) in list" :key="item.contentId"
        :item="(item)"
        :data-content-id="(item.contentId)"
        :data-content-type="(item.contentType)"
        :showAuthor="(true)"
        @cardtap="onCardTap"
        @tapauthor="onCardAuthorTap"
        @interactionchange="onCardInteractionChange"
      />
    </view>
    <PageListFooter
      :visible="(list.length > 0)"
      :loading-more="(loadingMore)"
      :load-error="(loadMoreError)"
      :finished="(finished)"
      @retry="onFooterRetry"
    />
    <view class="bh__safe-bottom assets__safe-bottom" />
  </view>
</view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import FeedSkeleton from '../../components/feed-skeleton/index.vue';
import StateBlock from '../../components/state-block/index.vue';
import ContentCard from '../../components/content-card/index.vue';
import PageListFooter from '../../components/page-list-footer/index.vue';
import QuantaNavbar from '../../components/quanta-navbar/index.vue';

const { state, methods } = useMigrationPage(definition);
const { navBarTotal, loading, refreshing, list, errorType, stateTitle, errorMessage, stateActionText, loadingMore, loadMoreError, finished, clearing } = toRefs(state);
const { onNavMetrics, onBack, onClearTap, onStateAction, onCardTap, onCardAuthorTap, onCardInteractionChange, onFooterRetry } = methods;
</script>

<style>
@import '../../styles/my-assets-shared.css';

.bh__bar { display: flex; align-items: center; justify-content: space-between; gap: 20rpx; margin-bottom: 16rpx; min-height: 62rpx; padding: 0 6rpx; }
.bh__bar-text { font-size: 28rpx; line-height: 1.5; font-weight: 600; color: #20243a; }
.bh__clear { padding: 14rpx 0 14rpx 20rpx; font-size: 24rpx; line-height: 1.5; color: #747b8a; }
.bh__clear--hover { opacity: .75; }
.bh__clear--disabled { opacity: .45; }
</style>
