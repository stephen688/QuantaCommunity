<template>
<view class="follow-page">
  <view class="follow__ambient" aria-hidden="true"><view class="follow__orbit"><view class="follow__light" /></view></view>
  <view class="follow__navbar" :style="'padding-top: ' + (statusBarHeight) + 'px; height: ' + (navBarTotal) + 'px;'">
    <view class="follow__brand" :style="'height: ' + (navBarHeight) + 'px; max-width: ' + (navContentWidth) + 'px;'">
      <image class="follow__logo" src="/static/images/quanta-mark-ref.png" mode="aspectFill" aria-hidden="true" />
      <text class="follow__brand-name">关注动态</text>
    </view>
  </view>
  <view class="follow" :style="'padding-top: ' + (navBarTotal) + 'px;'">
    <view class="follow__header">
      <view class="follow__intro">
        <text class="follow__subtitle">看看你关注的校友最近在聊什么</text>
      </view>
      <view class="follow__categories" role="tablist" aria-label="关注内容分类">
        <view v-for="(item, index) in categoryTabs" :key="(item.key ?? index)" :class="'follow__category ' + (filter === item.key ? 'follow__category--selected' : '')" :data-key="(item.key)" @tap="onFollowCategoryTap" hover-class="follow__pressed" role="tab" :aria-selected="(filter === item.key)">
          <text>{{item.label}}</text>
        </view>
      </view>
      <view class="follow__switch-slot"><FeedSwitchBar v-if="switching" /></view>
    </view>
    <view v-if="loading && !refreshing && list.length === 0 && !switching" class="follow__loading" aria-label="关注动态加载中">
      <view v-for="(item, index) in [1,2]" :key="(item ?? index)" class="follow__placeholder">
        <view class="follow__placeholder-author"><view class="follow__placeholder-avatar" /><view class="follow__placeholder-name" /></view>
        <view class="follow__placeholder-title" /><view class="follow__placeholder-line" /><view class="follow__placeholder-line follow__placeholder-line--short" />
      </view>
    </view>
    <view v-else-if="errorType && list.length === 0 && !switching" class="follow__state">
      <StateBlock :type="(errorType)" variant="network" :title="(stateTitle)" :description="(errorMessage)" :actionText="(stateActionText)" @action="onStateAction" />
    </view>
    <view v-else-if="!loading && !errorType && list.length === 0" :class="'follow__state feed-panel ' + (switching ? 'feed-panel--switching' : '')">
      <view class="follow__empty">
        <view class="follow__empty-art" aria-hidden="true">
          <view class="follow__empty-person follow__empty-person--front"><view class="follow__empty-head" /><view class="follow__empty-body" /></view>
          <view class="follow__empty-person follow__empty-person--back"><view class="follow__empty-head" /><view class="follow__empty-body" /></view>
          <view class="follow__empty-spark" />
        </view>
        <text class="follow__empty-title">{{emptyTitle}}</text>
        <text class="follow__empty-desc">{{emptyDesc}}</text>
        <button class="follow__empty-action" hover-class="follow__pressed" @tap="onEmptyAction">{{emptyActionText}}</button>
      </view>
    </view>
    <view v-else :class="'follow__feed feed-panel ' + (switching ? 'feed-panel--switching' : '')">
      <view class="follow__cards feed-panel__body">
        <QuantaFeedCard v-for="(item, index) in list" :key="(item.contentId ?? index)" :item="(item)" :data-content-id="(item.contentId)" :data-content-type="(item.contentType)" @cardtap="onCardTap" @tapauthor="onCardAuthorTap" @interactionchange="onCardInteractionChange" />
      </view>
      <PageListFooter :visible="(list.length > 0 && !switching)" :loading-more="(loadingMore)" :load-error="(loadMoreError)" :finished="(finished)" @retry="onRetryLoadMore" />
    </view>
    <view class="follow__safe-bottom" />
  </view>
  <AuthInterceptModal />
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import FeedSwitchBar from '../../components/feed-switch-bar/index.vue';
import QuantaFeedCard from '../home/components/feed-card/index.vue';
import StateBlock from '../../components/state-block/index.vue';
import PageListFooter from '../../components/page-list-footer/index.vue';
import AuthInterceptModal from '../../components/auth-intercept-modal/index.vue';

const { state, methods } = useMigrationPage(definition);
const { filter, categoryTabs, statusBarHeight, navBarHeight, navBarTotal, navContentWidth, list, switching, loading, refreshing, loadingMore, finished, errorType, errorMessage, stateTitle, stateActionText, emptyTitle, emptyDesc, emptyActionText, emptyReason, lastId, offset, pageSize, loadMoreError } = toRefs(state);
const { onFollowCategoryTap, onStateAction, onEmptyAction, onCardTap, onCardAuthorTap, onCardInteractionChange, onRetryLoadMore } = methods;
</script>

<style>
/* 关注页局部主题，与首页保持一致。 */
page { background: #f6f7f9; }
.follow-page {
  --color-brand: #c94f00;
  --color-brand-light: #fff1e6;
  --color-brand-muted: rgba(255,103,0,.08);
  --color-cta: #ff6700;
  --color-bg: #f6f7f9;
  --color-link: #c94f00;
  --color-text-primary: #20243a;
  --color-text-secondary: #747b8a;
  position: relative; min-height: 100vh; color: #20243a; background: #f6f7f9;
}
.follow__ambient {
  position: absolute; top: 0; left: 0; right: 0; height: 470rpx; overflow: hidden; pointer-events: none;
  background: radial-gradient(ellipse at 64% 8%, rgba(255,216,181,.48), transparent 64%),
    radial-gradient(ellipse at 99% 25%, rgba(255,227,221,.55), transparent 66%),
    linear-gradient(180deg, #fffaf7 0%, rgba(255,250,247,.75) 48%, #f6f7f9 100%);
}
.follow__orbit { position: absolute; right: -84rpx; top: -100rpx; width: 460rpx; height: 400rpx; border: 2rpx solid rgba(255,255,255,.7); border-radius: 50%; transform: rotate(-20deg); }
.follow__light { position: absolute; left: 52rpx; bottom: 38rpx; width: 10rpx; height: 10rpx; border-radius: 50%; background: rgba(255,255,255,.88); box-shadow: 0 0 20rpx rgba(255,255,255,.85); }
.follow__navbar { position: fixed; z-index: 100; top: 0; left: 0; right: 0; box-sizing: border-box; padding-left: 32rpx; background: rgba(255,248,243,.5); backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px); }
.follow__brand { display: flex; align-items: center; gap: 14rpx; }
.follow__logo { width: 58rpx; height: 58rpx; border-radius: 16rpx; flex-shrink: 0; background: #171717; }
.follow__brand-name { font-size: 36rpx; line-height: 1.2; font-weight: 600; white-space: nowrap; }
.follow { position: relative; z-index: 1; box-sizing: border-box; min-height: 100vh; }
.follow__header { position: relative; padding: 0 32rpx; background: rgba(248,248,249,.25); backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px); }
.follow__intro { padding-top: 24rpx; padding-bottom: 8rpx; }
.follow__subtitle { display: block; font-size: 24rpx; line-height: 1.6; color: #7b8190; }
.follow__categories { display: flex; align-items: center; gap: 44rpx; min-height: 116rpx; }
.follow__category { position: relative; display: flex; align-items: center; justify-content: center; min-height: 108rpx; padding: 0 6rpx; font-size: 30rpx; font-weight: 500; color: #575f70; }
.follow__category--selected { color: #c94f00; font-weight: 600; }
.follow__category--selected::after { content: ''; position: absolute; bottom: 12rpx; left: 50%; width: 44rpx; height: 5rpx; margin-left: -22rpx; border-radius: 3rpx; background: #ff6700; }
.follow__switch-slot { height: 4rpx; overflow: hidden; }
.follow__feed, .follow__loading { padding: 4rpx 20rpx 0; }
.follow__cards { display: flex; flex-direction: column; gap: 20rpx; }
.follow__state { padding: 36rpx 28rpx 0; }
.follow__empty { display: flex; flex-direction: column; align-items: center; padding: 100rpx 28rpx 88rpx; text-align: center; }
.follow__empty-art { position: relative; width: 214rpx; height: 188rpx; margin-bottom: 48rpx; border-radius: 50%; background: radial-gradient(circle, #ffe9d9 0%, rgba(255,240,230,.5) 55%, rgba(255,240,230,0) 72%); }
.follow__empty-person { position: absolute; width: 78rpx; height: 110rpx; }
.follow__empty-person--front { left: 32rpx; top: 48rpx; transform: rotate(-7deg); z-index: 2; }
.follow__empty-person--back { right: 24rpx; top: 38rpx; transform: rotate(7deg); }
.follow__empty-head { position: absolute; top: 0; left: 22rpx; width: 42rpx; height: 42rpx; border: 2rpx solid #efcdb4; border-radius: 50%; background: #fffaf5; }
.follow__empty-body { position: absolute; bottom: 0; width: 84rpx; height: 56rpx; border: 2rpx solid #efcdb4; border-radius: 42rpx 42rpx 18rpx 18rpx; background: #fffaf5; }
.follow__empty-person--back .follow__empty-head, .follow__empty-person--back .follow__empty-body { background: #ffe4d0; border-color: #eabf9d; }
.follow__empty-spark { position: absolute; right: 18rpx; top: 12rpx; width: 28rpx; height: 28rpx; color: #df9d6a; }
.follow__empty-spark::before, .follow__empty-spark::after { content: ''; position: absolute; background: currentColor; border-radius: 2rpx; }
.follow__empty-spark::before { left: 0; top: 12rpx; width: 28rpx; height: 4rpx; }
.follow__empty-spark::after { left: 12rpx; top: 0; width: 4rpx; height: 28rpx; }
.follow__empty-title { font-size: 32rpx; font-weight: 600; line-height: 1.5; color: #33394b; }
.follow__empty-desc { max-width: 540rpx; margin-top: 20rpx; font-size: 26rpx; line-height: 1.85; color: #7b8190; }
.follow__empty-action { display: flex; align-items: center; justify-content: center; min-width: 188rpx; min-height: 76rpx; margin: 40rpx 0 0; padding: 0 36rpx; border-radius: 40rpx; background: #fff0e4; color: #b95319; font-size: 27rpx; font-weight: 500; line-height: 1.5; border: 1rpx solid #f5d8c2; }
.follow__empty-action::after { border: 0; }
.follow__safe-bottom { height: calc(132rpx + env(safe-area-inset-bottom)); }
.follow__pressed { opacity: .65; }
.follow__placeholder { padding: 28rpx; margin-bottom: 20rpx; border-radius: 24rpx; background: #fff; }
.follow__placeholder-author { display: flex; align-items: center; gap: 18rpx; margin-bottom: 30rpx; }
.follow__placeholder-avatar { width: 88rpx; height: 88rpx; border-radius: 50%; background: #f0f2f5; }
.follow__placeholder-name { width: 140rpx; height: 28rpx; border-radius: 8rpx; background: #f0f2f5; }
.follow__placeholder-title, .follow__placeholder-line { height: 28rpx; border-radius: 8rpx; background: #f0f2f5; margin: 18rpx 0; }
.follow__placeholder-line { height: 22rpx; }
.follow__placeholder-line--short { width: 65%; }
</style>
