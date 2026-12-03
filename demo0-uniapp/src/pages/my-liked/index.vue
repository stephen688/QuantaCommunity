<template>
<view class="assets-page">
  <view class="assets__navbar">
    <QuantaNavbar title="我的点赞" @metrics="onNavMetrics" @back="onBack" />
  </view>
  <view :style="'height: ' + (navBarTotal) + 'px;'" />
<view class="assets__body ml">
  <FeedSkeleton v-if="loading && !refreshing && list.length === 0" variant="assets" />

  <view v-else-if="errorType && list.length === 0" class="ml__state assets__state">
    <StateBlock
      :type="(errorType)"
      :title="(stateTitle)"
      :description="(errorMessage)"
      :actionText="(stateActionText)"
      @action="onStateAction"
    />
  </view>

  <view v-else-if="!loading && !errorType && list.length === 0" class="ml__state assets__state">
    <StateBlock type="empty" variant="collect" title="还没有点赞内容" description="在首页或搜索里给喜欢的帖子点个赞吧" />
  </view>

  <view v-else class="ml__feed content-reveal">
    <view class="ml__cards assets__cards">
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
    <view class="ml__safe-bottom assets__safe-bottom" />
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
const { navBarTotal, loading, refreshing, list, errorType, stateTitle, errorMessage, stateActionText, loadingMore, loadMoreError, finished } = toRefs(state);
const { onNavMetrics, onBack, onStateAction, onCardTap, onCardAuthorTap, onCardInteractionChange, onFooterRetry } = methods;
</script>

<style>
@import '../../styles/my-assets-shared.css';
</style>
