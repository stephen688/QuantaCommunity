<template>
<view class="home-page">
  <view class="home__ambient" aria-hidden="true"><view class="home__orbit"><view class="home__light" /></view></view>
  <view class="home__navbar" :style="'padding-top: ' + (statusBarHeight) + 'px; height: ' + (navBarTotal) + 'px;'">
    <view class="home__brand" :style="'height: ' + (navBarHeight) + 'px; max-width: ' + (navContentWidth) + 'px;'">
      <image class="home__logo" src="/static/images/quanta-mark-ref.png" mode="aspectFill" aria-hidden="true" />
      <text class="home__brand-name">Quanta 社区</text>
    </view>
  </view>
  <view class="home" :style="'padding-top: ' + (navBarTotal) + 'px;'">
    <view class="home__header">
      <view class="home__search" @tap="onSearchTap" hover-class="home__pressed" role="button" aria-label="搜索校友与内容">
        <view class="home__magnifier" aria-hidden="true" /><text>搜索校友与内容</text>
      </view>
      <view class="home__filters">
        <view class="home__categories" role="tablist" aria-label="内容分类">
          <view v-for="(item, index) in categoryTabs" :key="(item.key ?? index)" :class="'home__category ' + (filter === item.key ? 'home__category--selected' : '')" :data-key="(item.key)" @tap="onHomeCategoryTap" hover-class="home__pressed" role="tab" :aria-selected="(filter === item.key)">
            <text>{{item.label}}</text>
          </view>
        </view>
        <view class="home__sort" role="tablist" aria-label="推荐排序">
          <view v-for="(item, index) in feedSceneTabs" :key="(item.key ?? index)" :class="'home__sort-item ' + (scene === item.key ? 'home__sort-item--selected' : '')" :data-key="(item.key)" @tap="onHomeSceneTap" hover-class="home__pressed" role="tab" :aria-selected="(scene === item.key)">
            <text>{{item.label}}</text>
          </view>
        </view>
      </view>
      <FeedSwitchBar v-if="switching" />
    </view>
    <view v-if="loading && !refreshing && list.length === 0 && !switching" class="home__loading" aria-label="内容加载中">
      <view v-for="(item, index) in [1,2]" :key="(item ?? index)" class="home__placeholder">
        <view class="home__placeholder-author"><view class="home__placeholder-avatar" /><view class="home__placeholder-name" /></view>
        <view class="home__placeholder-title" /><view class="home__placeholder-line" /><view class="home__placeholder-line home__placeholder-line--short" />
      </view>
    </view>
    <view v-else-if="errorType && list.length === 0" class="home__state">
      <StateBlock :type="(errorType)" variant="network" :title="(stateTitle)" :description="(errorMessage)" :actionText="(stateActionText)" @action="onStateAction" />
    </view>
    <view v-else-if="!loading && !errorType && list.length === 0" :class="'home__state feed-panel ' + (switching ? 'feed-panel--switching' : '')">
      <view class="home__empty">
        <view class="home__empty-art" aria-hidden="true"><view class="home__empty-sheet"><view class="home__empty-line" /><view class="home__empty-line home__empty-line--short" /></view><view class="home__empty-spark" /></view>
        <text class="home__empty-title">{{emptyTitle}}</text>
        <text v-if="emptyDesc" class="home__empty-desc">{{emptyDesc}}</text>
        <button class="home__empty-action" hover-class="home__pressed" @tap="onEmptyAction">{{recommendationState === 'SEARCHING' ? '继续查找' : (recommendationState === 'EXHAUSTED' && canRevisit ? '再看已看内容' : '去发布')}}</button>
      </view>
    </view>
    <view v-else :class="'home__feed feed-panel ' + (switching ? 'feed-panel--switching' : '')">
      <view class="home__cards feed-panel__body">
        <view v-for="(item, index) in list" :key="(item.contentId ?? index)" class="home__observed-card" :data-content-id="(item.contentId)">
          <HomeFeedCard :item="(item)" :data-content-id="(item.contentId)" :data-content-type="(item.contentType)" @cardtap="onCardTap" @tapauthor="onCardAuthorTap" @interactionchange="onCardInteractionChange" @contentdeleted="onCardContentDeleted" />
        </view>
        <view v-if="scene === 'recommend' && recommendationState === 'SEARCHING'" class="home__recommend-state"><text>正在寻找更多内容</text></view>
        <view v-else-if="scene === 'recommend' && recommendationState === 'EXHAUSTED'" class="home__recommend-state">
          <text>暂时没有新内容</text>
          <view v-if="canRevisit" class="home__recommend-revisit" @tap="onStateAction" hover-class="home__pressed" role="button"><text>再看已看内容</text></view>
        </view>
      </view>
      <PageListFooter :visible="(list.length > 0 && !switching)" :loading-more="(loadingMore)" :load-error="(loadMoreError)" :finished="(finished)" @retry="onRetryLoadMore" />
    </view>
    <view class="home__safe-bottom" />
  </view>
  <AuthInterceptModal />
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import FeedSwitchBar from '../../components/feed-switch-bar/index.vue';
import HomeFeedCard from './components/feed-card/index.vue';
import StateBlock from '../../components/state-block/index.vue';
import PageListFooter from '../../components/page-list-footer/index.vue';
import AuthInterceptModal from '../../components/auth-intercept-modal/index.vue';

const { state, methods } = useMigrationPage(definition);
const { filter, scene, feedSceneTabs, categoryTabs, list, switching, loading, refreshing, loadingMore, finished, errorType, errorMessage, stateTitle, stateActionText, emptyTitle, emptyDesc, lastScore, offset, pageSize, loadMoreError, recommendationState, canRevisit, statusBarHeight, navBarHeight, navBarTotal, navContentWidth } = toRefs(state);
const { onSearchTap, onHomeCategoryTap, onHomeSceneTap, onStateAction, onEmptyAction, onCardTap, onCardAuthorTap, onCardInteractionChange, onCardContentDeleted, onRetryLoadMore } = methods;
</script>

<style>
/* 首页独立主题与新布局，不修改其他页面。 */
page { background: #f6f7f9; }
.home-page {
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
.home__ambient {
  position: absolute; top: 0; left: 0; right: 0; height: 440rpx; overflow: hidden; pointer-events: none;
  background: radial-gradient(ellipse at 64% 8%, rgba(255,216,181,.48), transparent 64%),
    radial-gradient(ellipse at 99% 25%, rgba(255,227,221,.55), transparent 66%),
    linear-gradient(180deg, #fffaf7 0%, rgba(255,250,247,.75) 48%, #f6f7f9 100%);
}
.home__orbit { position: absolute; right: -84rpx; top: -100rpx; width: 460rpx; height: 400rpx; border: 2rpx solid rgba(255,255,255,.7); border-radius: 50%; transform: rotate(-20deg); }
.home__light { position: absolute; left: 52rpx; bottom: 38rpx; width: 10rpx; height: 10rpx; border-radius: 50%; background: rgba(255,255,255,.88); box-shadow: 0 0 20rpx rgba(255,255,255,.85); animation: home-light 9s ease-in-out infinite alternate; }
@keyframes home-light { from { transform: translate(0,0); opacity: .45; } to { transform: translate(16rpx,-8rpx); opacity: .9; } }
.home__navbar { position: fixed; z-index: 100; top: 0; left: 0; right: 0; box-sizing: border-box; padding-left: 32rpx; background: rgba(255,248,243,.5); backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px); }
.home__brand { display: flex; align-items: center; gap: 14rpx; }
.home__logo { width: 58rpx; height: 58rpx; border-radius: 16rpx; flex-shrink: 0; background: #171717; }
.home__brand-name { font-size: 36rpx; line-height: 1.2; font-weight: 600; white-space: nowrap; }
.home { position: relative; z-index: 1; box-sizing: border-box; min-height: 100vh; }
.home__header { position: relative; padding: 16rpx 28rpx 0; background: rgba(248,248,249,.25); backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px); }
.home__search { box-sizing: border-box; display: flex; align-items: center; gap: 20rpx; height: 88rpx; padding: 0 28rpx; border-radius: 48rpx; background: rgba(255,255,255,.82); border: 1rpx solid rgba(255,255,255,.9); color: #7b8190; font-size: 28rpx; }
.home__magnifier { position: relative; width: 29rpx; height: 29rpx; border: 3rpx solid #7b8190; border-radius: 50%; margin-right: 4rpx; flex-shrink: 0; box-sizing: border-box; }
.home__magnifier::after { content: ''; position: absolute; width: 12rpx; height: 3rpx; right: -9rpx; bottom: -5rpx; border-radius: 2rpx; background: #7b8190; transform: rotate(45deg); }
.home__filters { display: flex; align-items: center; justify-content: space-between; gap: 20rpx; min-height: 116rpx; }
.home__categories { display: flex; align-items: center; gap: 38rpx; min-width: 0; }
.home__category { position: relative; display: flex; align-items: center; min-height: 100rpx; padding: 0 6rpx; font-size: 30rpx; font-weight: 500; color: #575f70; white-space: nowrap; }
.home__category--selected { color: #c94f00; font-weight: 600; }
.home__category--selected::after { content: ''; position: absolute; bottom: 12rpx; left: 50%; width: 44rpx; height: 5rpx; margin-left: -22rpx; border-radius: 3rpx; background: #ff6700; }
.home__sort { display: flex; flex-shrink: 0; border: 1rpx solid rgba(101,113,137,.1); padding: 3rpx; border-radius: 40rpx; background: rgba(255,255,255,.38); }
.home__sort-item { display: flex; align-items: center; justify-content: center; min-width: 78rpx; min-height: 54rpx; padding: 0 12rpx; border-radius: 32rpx; font-size: 23rpx; color: #79808e; box-sizing: border-box; }
.home__sort-item--selected { color: #b95319; background: #ffead9; }
.home__feed, .home__loading { padding: 4rpx 20rpx 0; }
.home__cards { display: flex; flex-direction: column; gap: 20rpx; }
.home__observed-card { min-width: 0; }
.home__state { padding: 36rpx 28rpx 0; }
.home__empty { display: flex; flex-direction: column; align-items: center; padding: 76rpx 32rpx 88rpx; text-align: center; }
.home__empty-art { position: relative; display: flex; align-items: center; justify-content: center; width: 156rpx; height: 140rpx; margin-bottom: 32rpx; border-radius: 50%; background: radial-gradient(circle, #ffe9d9 0%, rgba(255,239,226,.5) 52%, rgba(255,239,226,0) 72%); }
.home__empty-sheet { display: flex; flex-direction: column; gap: 14rpx; box-sizing: border-box; width: 84rpx; height: 72rpx; padding: 20rpx 16rpx; border: 2rpx solid #efcdb4; border-radius: 14rpx; background: rgba(255,255,255,.9); transform: rotate(-7deg); box-shadow: 0 8rpx 20rpx rgba(167,110,65,.07); }
.home__empty-line { height: 3rpx; border-radius: 3rpx; background: #e3bda0; }
.home__empty-line--short { width: 65%; }
.home__empty-spark { position: absolute; right: 24rpx; top: 26rpx; width: 14rpx; height: 14rpx; border-radius: 50%; background: #f7bc90; border: 5rpx solid #fff6ee; }
.home__empty-title { font-size: 32rpx; font-weight: 600; line-height: 1.5; color: #33394b; }
.home__empty-desc { max-width: 540rpx; margin-top: 16rpx; font-size: 26rpx; line-height: 1.7; color: #7b8190; }
.home__empty-action { display: flex; align-items: center; justify-content: center; min-width: 188rpx; min-height: 76rpx; margin: 32rpx 0 0; padding: 0 36rpx; border-radius: 40rpx; background: #fff0e4; color: #b95319; font-size: 27rpx; font-weight: 500; line-height: 1.5; border: 1rpx solid #f5d8c2; }
.home__empty-action::after { border: 0; }
.home__recommend-state { display: flex; align-items: center; justify-content: center; gap: 18rpx; padding: 22rpx 12rpx 8rpx; color: #7b8190; font-size: 24rpx; }
.home__recommend-revisit { padding: 12rpx; color: #c94f00; }
.home__safe-bottom { height: calc(132rpx + env(safe-area-inset-bottom)); }
.home__pressed { opacity: .65; }
.home__placeholder { padding: 28rpx; margin-bottom: 20rpx; border-radius: 24rpx; background: #fff; }
.home__placeholder-author { display: flex; align-items: center; gap: 18rpx; margin-bottom: 30rpx; }
.home__placeholder-avatar { width: 88rpx; height: 88rpx; border-radius: 50%; background: #f0f2f5; }
.home__placeholder-name { width: 140rpx; height: 28rpx; border-radius: 8rpx; background: #f0f2f5; }
.home__placeholder-title, .home__placeholder-line { height: 28rpx; border-radius: 8rpx; background: #f0f2f5; margin: 18rpx 0; }
.home__placeholder-line { height: 22rpx; }
.home__placeholder-line--short { width: 65%; }
@media (max-width: 350px) { .home__categories { gap: 24rpx; } .home__category { font-size: 28rpx; } .home__sort-item { min-width: 70rpx; padding: 0 8rpx; } }
@media (prefers-reduced-motion: reduce) { .home__light { animation: none; } }
</style>
