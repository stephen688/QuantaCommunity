<template>
<view class="assets-page">
  <view class="assets__navbar">
    <QuantaNavbar title="我的发布" @metrics="onNavMetrics" @back="onBack" />
  </view>
  <view :style="'height: ' + (navBarTotal) + 'px;'" />
<view class="assets__body mc">
  <view class="mc__tabs">
    <view :class="'mc__chip ' + (auditTab==='all' ? 'mc__chip--on' : '')" hover-class="mc__chip--hover" data-tab="all" @tap="onAuditTap">全部</view>
    <view :class="'mc__chip ' + (auditTab==='pending' ? 'mc__chip--on' : '')" hover-class="mc__chip--hover" data-tab="pending" @tap="onAuditTap">审核中</view>
    <view :class="'mc__chip mc__chip--approved ' + (auditTab==='approved' ? 'mc__chip--on' : '')" hover-class="mc__chip--hover" data-tab="approved" @tap="onAuditTap">已通过</view>
    <view :class="'mc__chip mc__chip--rejected ' + (auditTab==='rejected' ? 'mc__chip--on' : '')" hover-class="mc__chip--hover" data-tab="rejected" @tap="onAuditTap">已驳回</view>
  </view>

  <FeedSwitchBar v-if="switching" />

  <FeedSkeleton v-if="loading && !refreshing && list.length === 0 && !switching" variant="assets" />

  <view v-else-if="errorType && list.length === 0 && !switching" class="mc__state assets__state">
    <StateBlock :type="(errorType)" :title="(stateTitle)" :description="(errorMessage)" :actionText="(stateActionText)" @action="onStateAction" />
  </view>

  <view v-else-if="!loading && !errorType && list.length === 0" :class="'mc__state assets__state feed-panel ' + (switching ? 'feed-panel--switching' : '')">
    <StateBlock type="empty" title="还没有发布内容" description="发布一条内容，与大家一起交流" actionText="去发布" @action="onEmptyPublish" />
  </view>

  <view v-else :class="'mc__feed feed-panel content-reveal ' + (switching ? 'feed-panel--switching' : '')">
    <view class="mc__cards assets__cards feed-panel__body">
      <ContentCard v-for="(item, index) in list" :key="(item.contentId ?? index)" theme="quanta" layout="assets" :item="(item)" :data-content-id="(item.contentId)" :data-content-type="(item.contentType)" :show-author="(true)" :show-audit-badge="(true)" @cardtap="onCardTap" @tapauthor="onCardAuthorTap" @interactionchange="onCardInteractionChange" />
    </view>
    <PageListFooter :visible="(list.length > 0 && !switching)" :loading-more="(loadingMore)" :load-error="(loadMoreError)" :finished="(finished)" @retry="onFooterRetry" />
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
import FeedSwitchBar from '../../components/feed-switch-bar/index.vue';
import StateBlock from '../../components/state-block/index.vue';
import ContentCard from '../../components/content-card/index.vue';
import PageListFooter from '../../components/page-list-footer/index.vue';
import QuantaNavbar from '../../components/quanta-navbar/index.vue';

const { state, methods } = useMigrationPage(definition);
const { navBarTotal, auditTab, list, switching, loading, refreshing, loadingMore, finished, errorType, errorMessage, stateTitle, stateActionText, needAuthVerify, current, pageSize, loadMoreError } = toRefs(state);
const { onNavMetrics, onBack, onAuditTap, onStateAction, onEmptyPublish, onCardTap, onCardAuthorTap, onCardInteractionChange, onFooterRetry } = methods;
</script>

<style>
@import '../../styles/my-assets-shared.css';

.mc__tabs { display: flex; justify-content: space-between; gap: 12rpx; padding: 0 4rpx; margin-bottom: 22rpx; }
.mc__chip { position: relative; padding: 14rpx 14rpx 22rpx; font-size: 26rpx; line-height: 1.5; color: #747b8a; white-space: nowrap; }
.mc__chip--on { color: #c94f00; font-weight: 600; }
.mc__chip--on::after { content: ''; position: absolute; bottom: 2rpx; left: 50%; width: 42rpx; height: 6rpx; border-radius: 6rpx; background: #ff6700; transform: translateX(-50%); }
.mc__chip--hover { opacity: .75; }
</style>
