<template>
<view class="sad">
  <view class="sad__ambient" aria-hidden="true">
    <view class="sad__orbit" />
  </view>

  <QuantaNavbar title="完整总结" @back="onBackToSearch" @metrics="onNavMetrics" />

  <FeedSkeleton v-if="loading" variant="detail" :count="(1)" />

  <view v-else-if="errorType && !summary" class="sad__state">
    <StateBlock
      :type="(errorType)"
      :title="(stateTitle)"
      :description="(errorMessage)"
      :actionText="(stateActionText)"
      @action="onStateAction"
    />
  </view>

  <scroll-view v-else class="sad__scroll" scroll-y :style="'height: ' + (scrollHeight) + 'px;'">
    <view class="sad__query card">
      <text class="sad__query-caption">搜索关键词</text>
      <view class="sad__query-main">
        <text class="sad__kw" user-select>{{keyword}}</text>
        <text class="sad__tag">{{filterLabel}}</text>
      </view>
      <view v-if="sourceCount > 0" class="sad__source-count">
        <view class="sad__source-link" aria-hidden="true" />
        <text user-select>参考 {{sourceCount}} 条社区内容</text>
      </view>
    </view>

    <view class="sad__reading card">
      <view class="sad__reading-head">
        <image
          class="sad__ai-mark"
          src="/static/images/quanta-search/ai-spark.svg"
          mode="aspectFit"
          aria-hidden="true"
        />
        <text class="sad__reading-title">AI 总结</text>
      </view>
      <view v-if="summaryBlocks.length" class="sad__reading-copy">
        <template v-for="(item, index) in summaryBlocks" :key="index">
          <text
            user-select
            :class="(item.kind === 'heading' ? 'sad__heading' : 'sad__paragraph')"
          >{{item.text}}</text>
        </template>
      </view>
      <view v-else class="sad__empty">
        <text class="sad__empty-text">暂未生成总结</text>
        <text v-if="emptyHint" class="sad__empty-sub">{{emptyHint}}</text>
      </view>
      <text v-if="summaryBlocks.length" class="sad__ai-note" user-select>AI 整理内容，请结合原帖判断</text>
    </view>

    <view v-if="sourceList.length" class="sad__sources">
      <view class="sad__sources-head">
        <text class="sad__sources-title">相关来源</text>
        <text class="sad__sources-link">查看原帖核对</text>
      </view>
      <view class="sad__cards">
        <ContentCard
          v-for="(item, index) in sourceList" :key="item.contentId"
          :item="(item)"
          theme="quanta"
          layout="source"
          :highlight-keyword="(keyword)"
          :showAuthor="(true)"
          :data-content-id="(item.contentId)"
          :data-content-type="(item.contentType)"
          @cardtap="onCardTap"
          @tapauthor="onCardAuthorTap"
          @interactionchange="onCardInteractionChange"
        />
      </view>
    </view>

    <view class="sad__safe-bottom" />
  </scroll-view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import QuantaNavbar from '../../components/quanta-navbar/index.vue';
import FeedSkeleton from '../../components/feed-skeleton/index.vue';
import StateBlock from '../../components/state-block/index.vue';
import ContentCard from '../../components/content-card/index.vue';

const { state, methods } = useMigrationPage(definition);
const { loading, errorType, summary, stateTitle, errorMessage, stateActionText, scrollHeight, keyword, filterLabel, sourceCount, summaryBlocks, emptyHint, sourceList } = toRefs(state);
const { onBackToSearch, onNavMetrics, onStateAction, onCardTap, onCardAuthorTap, onCardInteractionChange } = methods;
</script>

<style>
page {
  background: #f6f7f9;
}

.sad {
  --color-brand: #c94f00;
  --color-bg: #f6f7f9;
  --color-link: #c94f00;
  --color-text-primary: #20243a;
  --color-text-secondary: #747b8a;
  --color-text-tertiary: #858c99;
  position: relative;
  min-height: 100vh;
  overflow: hidden;
  box-sizing: border-box;
  color: #20243a;
  background: #f6f7f9;
}

.sad__ambient {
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

.sad__orbit {
  position: absolute;
  right: -84rpx;
  top: -100rpx;
  width: 460rpx;
  height: 400rpx;
  border: 2rpx solid rgba(255, 255, 255, 0.7);
  border-radius: 50%;
  transform: rotate(-20deg);
}

.sad__scroll {
  position: relative;
  z-index: 1;
  width: 100%;
  box-sizing: border-box;
}

.sad__query {
  margin: 27rpx 20rpx 0;
  padding: 32rpx 30rpx;
  box-sizing: border-box;
  border: 1rpx solid #ffead9;
  border-radius: 26rpx;
  background: rgba(255, 250, 244, 0.94);
  box-shadow: 0 4rpx 18rpx rgba(201, 79, 0, 0.045);
}

.sad__query-caption {
  display: block;
  color: #9298a5;
  font-size: 19rpx;
  line-height: 44rpx;
}

.sad__query-main {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  margin-top: 14rpx;
}

.sad__kw {
  min-width: 0;
  flex: 1;
  color: #20243a;
  font-size: 37rpx;
  line-height: 1.3;
  font-weight: 600;
  word-break: break-all;
}

.sad__tag {
  flex-shrink: 0;
  padding: 8rpx 18rpx;
  border-radius: 999rpx;
  background: #fff0e4;
  color: #a85422;
  font-size: 19rpx;
  line-height: 1.4;
}

.sad__source-count {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 10rpx;
  margin-top: 23rpx;
  color: #858c99;
  font-size: 19rpx;
  line-height: 1.45;
}

.sad__source-link {
  position: relative;
  display: block;
  width: 28rpx;
  height: 20rpx;
  flex-shrink: 0;
  transform: rotate(-25deg);
}

.sad__source-link::before,
.sad__source-link::after {
  content: '';
  position: absolute;
  top: 5rpx;
  width: 15rpx;
  height: 9rpx;
  border: 2rpx solid #858c99;
  border-radius: 999rpx;
  box-sizing: border-box;
}

.sad__source-link::before {
  left: 0;
}

.sad__source-link::after {
  right: 0;
}

.sad__reading {
  margin: 23rpx 20rpx 0;
  padding: 32rpx 32rpx 25rpx;
  box-sizing: border-box;
  border: 1rpx solid rgba(91, 103, 124, 0.06);
  border-radius: 26rpx;
  background: #fff;
  box-shadow: 0 6rpx 24rpx rgba(44, 53, 72, 0.045);
}

.sad__reading-head {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 14rpx;
}

.sad__ai-mark {
  display: block;
  width: 44rpx;
  height: 44rpx;
  padding: 8rpx;
  box-sizing: border-box;
  border-radius: 14rpx;
  background: #fff0e2;
}

.sad__reading-title {
  color: #20243a;
  font-size: 27rpx;
  line-height: 1.4;
  font-weight: 600;
}

.sad__reading-copy {
  margin-top: 25rpx;
}

.sad__paragraph,
.sad__heading {
  display: block;
  white-space: pre-wrap;
  word-break: break-word;
}

.sad__paragraph {
  margin-top: 19rpx;
  color: #626a7c;
  font-size: 25rpx;
  line-height: 1.85;
}

.sad__paragraph:first-child {
  margin-top: 0;
}

.sad__heading {
  margin-top: 32rpx;
  color: #34394f;
  font-size: 25rpx;
  line-height: 1.5;
  font-weight: 600;
}

.sad__heading + .sad__paragraph {
  margin-top: 10rpx;
}

.sad__ai-note {
  display: block;
  margin-top: 32rpx;
  padding-top: 23rpx;
  border-top: 1rpx solid #f0f2f5;
  color: #a0a6b0;
  font-size: 19rpx;
  line-height: 1.45;
}

.sad__empty {
  padding: 16rpx 0 8rpx;
}

.sad__empty-text,
.sad__empty-sub {
  display: block;
  color: #858c99;
  font-size: 26rpx;
  line-height: 1.55;
}

.sad__empty-sub {
  margin-top: 12rpx;
  font-size: 24rpx;
}

.sad__sources {
  margin: 34rpx 20rpx 0;
}

.sad__sources-head {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  margin: 0 12rpx 21rpx;
}

.sad__sources-title {
  color: #20243a;
  font-size: 27rpx;
  line-height: 1.45;
  font-weight: 600;
}

.sad__sources-link {
  flex-shrink: 0;
  color: #858c99;
  font-size: 19rpx;
  line-height: 1.4;
}

.sad__cards {
  display: flex;
  flex-direction: column;
  gap: 23rpx;
}

.sad__state {
  position: relative;
  z-index: 1;
  padding: 40rpx 24rpx;
  box-sizing: border-box;
}

.sad__safe-bottom {
  height: calc(32rpx + env(safe-area-inset-bottom));
}
</style>
