<template>
<view class="assets-page">
  <view class="assets__navbar">
    <QuantaNavbar title="我的收藏" @metrics="onNavMetrics" @back="onBack" />
  </view>
  <view :style="'height: ' + (navBarTotal) + 'px;'" />
<view class="assets__body mc">
  <FeedSkeleton v-if="loading && !refreshing && list.length === 0" variant="assets" />

  <view v-else-if="errorType && list.length === 0" class="mc__state assets__state">
    <StateBlock :type="(errorType)" :title="(stateTitle)" :description="(errorMessage)" :actionText="(stateActionText)" @action="onStateAction" />
  </view>

  <view v-else-if="!loading && !errorType && list.length === 0" class="mc__state assets__state">
    <StateBlock type="empty" variant="collect" title="还没有收藏内容" description="遇到干货记得点收藏，方便以后回看" />
  </view>

  <view v-else class="mc__feed content-reveal">
    <view class="mc__cards assets__cards">
      <ContentCard v-for="(item, index) in list" :key="(item.contentId ?? index)" theme="quanta" layout="assets" :item="(item)" :data-content-id="(item.contentId)" :data-content-type="(item.contentType)" :showAuthor="(true)" @cardtap="onCardTap" @tapauthor="onCardAuthorTap" @interactionchange="onCardInteractionChange" />
    </view>
    <PageListFooter :visible="(list.length > 0)" :loading-more="(loadingMore)" :load-error="(loadMoreError)" :finished="(finished)" @retry="onFooterRetry" />
    <view class="mc__safe-bottom assets__safe-bottom" />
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
const { navBarTotal, list, loading, refreshing, loadingMore, finished, errorType, errorMessage, stateTitle, stateActionText, needAuthVerify, current, pageSize, loadMoreError } = toRefs(state);
const { onNavMetrics, onBack, onStateAction, onCardTap, onCardAuthorTap, onCardInteractionChange, onFooterRetry } = methods;
</script>

<style>
@import '../../styles/my-assets-shared.css';
</style>
