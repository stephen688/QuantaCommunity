<template>
<view class="search-page">
  <view class="search-page__ambient" aria-hidden="true">
    <view class="search-page__orbit"><view class="search-page__light" /></view>
  </view>

  <view class="search-page__navbar" :style="'padding-top: ' + (statusBarHeight) + 'px; height: ' + (navBarTotal) + 'px;'">
    <view class="search-page__nav-content" :style="'height: ' + (navBarHeight) + 'px;'">
      <view class="search-page__back" hover-class="search-page__pressed" @tap="onSearchCancel" role="button" aria-label="返回">
        <view class="search-page__back-icon" aria-hidden="true" />
      </view>
      <text class="search-page__nav-title">搜索</text>
    </view>
  </view>

  <view class="search-page__content" :style="'padding-top: ' + (navBarTotal) + 'px;'">
    <SearchInputBar :value="(inputValue)" theme="quanta" :submitOnAction="(true)" placeholder="搜索帖子、问题" @input="onSearchInput" @confirm="onSearchConfirm" @clear="onSearchClear" @cancel="onSearchCancel" />

    <view class="search-page__body">
      <template v-if="historyLoading">
        <view class="search-page__history-card card">
          <view class="search-page__section-head">
            <view class="search-page__section-head-left">
              <view class="search-page__clock" aria-hidden="true" />
              <text class="search-page__section-title">最近搜索</text>
            </view>
          </view>
          <view class="search-page__history-skel">
            <FeedSkeleton variant="search" :count="(1)" />
          </view>
        </view>
      </template>

      <template v-else-if="historyErrorType">
        <view class="search-page__history-card card search-page__history-card--pad">
          <view class="search-page__history-state">
            <StateBlock :type="(historyErrorType)" :title="(historyStateTitle)" :description="(historyErrorMessage)" :actionText="(historyStateActionText)" @action="onHistoryStateAction" />
          </view>
        </view>
      </template>

      <template v-else>
        <view class="search-page__history-card card">
          <view class="search-page__section-head">
            <view class="search-page__section-head-left">
              <view class="search-page__clock" aria-hidden="true" />
              <text class="search-page__section-title">最近搜索</text>
            </view>
            <view v-if="historyKeywords.length" class="search-page__clear-btn" hover-class="search-page__clear-btn--hover" @tap="onClearHistory" role="button" aria-label="清空搜索历史">
              <view class="search-page__trash-icon" aria-hidden="true" />
              <text>清空</text>
            </view>
          </view>

          <view v-if="historyKeywords.length" :class="'search-page__history-window ' + (historyExpanded ? '' : 'search-page__history-window--collapsed')" :style="(historyExpanded ? '' : 'max-height:' + historyCollapsedHeight + 'px;')">
            <view class="search-page__history-tags">
              <view v-for="(item, index) in historyKeywords" :key="(item ?? index)" class="search-page__history-tag" hover-class="search-page__history-tag--hover" :data-keyword="(item)" @tap="onHistoryTap">
                <text class="search-page__history-tag-text">{{item}}</text>
              </view>
            </view>
          </view>

          <view v-if="historyCanExpand" class="search-page__history-toggle" hover-class="search-page__history-toggle--hover" @tap="onToggleHistory" role="button" :aria-label="(historyExpanded ? '收起搜索历史' : '展开全部搜索历史')">
            <text>{{historyExpanded ? '收起' : '展开全部'}}</text>
            <view :class="'search-page__history-toggle-icon ' + (historyExpanded ? 'search-page__history-toggle-icon--up' : '')" aria-hidden="true" />
          </view>

          <view v-if="!historyKeywords.length" class="search-page__history-empty">还没有搜索记录，试试输入关键词</view>
        </view>
      </template>

      <view v-if="showHotRecommend && (hotKeywords.length || hotQuestions.length)" class="search-page__recommend-card card">
        <view class="search-page__section-head search-page__section-head--no-border">
          <view class="search-page__section-head-left">
            <view class="search-page__trend-icon" aria-hidden="true" />
            <text class="search-page__section-title">大家在搜</text>
          </view>
        </view>

        <view v-if="hotKeywords.length" class="search-page__hot-keywords">
          <view class="search-page__tags search-page__tags--hot">
            <view v-for="(item, index) in hotKeywords" :key="(item ?? index)" :class="'search-page__hot-chip ' + (lastHotKeyword === item ? 'search-page__hot-chip--active' : '')" hover-class="search-page__hot-chip--hover" :data-keyword="(item)" @tap="onHotKeywordTap">
              <text class="search-page__hot-chip-text">{{item}}</text>
            </view>
          </view>
        </view>

        <view v-if="hotQuestions.length" class="search-page__hot-questions-block">
          <view v-if="hotKeywords.length" class="search-page__recommend-divider" aria-hidden="true" />
          <text class="search-page__recommend-label">热门问题</text>
          <view class="search-page__hot-questions">
            <view v-for="(item, index) in hotQuestions" :key="(item.contentId ?? index)" class="search-page__hot-question" hover-class="search-page__hot-question--hover" :data-content-id="(item.contentId)" :data-content-type="(item.contentType)" @tap="onHotQuestionTap" role="button" :aria-label="(item.title)">
              <view class="search-page__hot-question-body">
                <text class="search-page__hot-question-title">{{item.title}}</text>
                <view v-if="item.heatLabel && item.heatLabel !== '0 赞'" class="search-page__hot-question-meta">
                  <view class="search-page__like-icon" aria-hidden="true" />
                  <text>{{item.heatLabel}}</text>
                </view>
              </view>
              <view class="search-page__chevron" aria-hidden="true" />
            </view>
          </view>
        </view>
      </view>

      <view v-if="hotAlumni.length" class="search-page__alumni-card card">
        <view class="search-page__section-head search-page__section-head--no-border">
          <view class="search-page__section-head-left">
            <text class="search-page__section-title">热门校友</text>
          </view>
        </view>
        <scroll-view class="search-page__alumni-scroll" scroll-x enable-flex>
          <view class="search-page__alumni-row">
            <view v-for="(item, index) in hotAlumni" :key="(item.userId ?? index)" class="search-page__alumni-item" hover-class="search-page__alumni-item--hover" :data-user-id="(item.userId)" @tap="onHotAlumniTap" role="button" :aria-label="(item.nickName)">
              <view class="search-page__alumni-avatar">
                <image v-if="item.avatarUrl" class="search-page__alumni-avatar-img" :src="(item.avatarUrl)" mode="aspectFill" />
                <text v-else class="search-page__alumni-avatar-fallback">{{item.avatarInitial || '友'}}</text>
              </view>
              <text class="search-page__alumni-name">{{item.nickName}}</text>
              <text v-if="item.subtitle" class="search-page__alumni-sub">{{item.subtitle}}</text>
            </view>
          </view>
        </scroll-view>
      </view>

      <view class="search-page__safe-bottom" />
    </view>
  </view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import SearchInputBar from '../../components/search-input-bar/index.vue';
import FeedSkeleton from '../../components/feed-skeleton/index.vue';
import StateBlock from '../../components/state-block/index.vue';

const { state, methods } = useMigrationPage(definition);
const { inputValue, searchFilter, historyKeywords, historyLoading, historyErrorType, historyStateTitle, historyErrorMessage, historyStateActionText, hotKeywords, hotQuestions, lastHotKeyword, hotAlumni, showHotRecommend, hotHint, hotQuestionNavigating, historyExpanded, historyCanExpand, historyCollapsedHeight, statusBarHeight, navBarHeight, navBarTotal, navContentWidth } = toRefs(state);
const { onSearchCancel, onSearchInput, onSearchConfirm, onSearchClear, onHistoryStateAction, onClearHistory, onHistoryTap, onToggleHistory, onHotKeywordTap, onHotQuestionTap, onHotAlumniTap } = methods;
</script>

<style>
/* 搜索页沿用首页 / 关注页的浅杏光晕与橙色主题。 */
page {
  background: #f6f7f9;
}

.search-page {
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

.search-page__ambient {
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

.search-page__orbit {
  position: absolute;
  right: -84rpx;
  top: -100rpx;
  width: 460rpx;
  height: 400rpx;
  border: 2rpx solid rgba(255, 255, 255, 0.7);
  border-radius: 50%;
  transform: rotate(-20deg);
}

.search-page__light {
  position: absolute;
  left: 52rpx;
  bottom: 38rpx;
  width: 10rpx;
  height: 10rpx;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.88);
  box-shadow: 0 0 20rpx rgba(255, 255, 255, 0.85);
}

.search-page__navbar {
  position: fixed;
  z-index: 100;
  top: 0;
  left: 0;
  right: 0;
  box-sizing: border-box;
  padding: 0 24rpx;
  background: rgba(255, 248, 243, 0.56);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
}

.search-page__nav-content {
  position: relative;
  display: flex;
  align-items: center;
}

.search-page__back {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  width: 72rpx;
  height: 100%;
}

.search-page__back-icon {
  width: 20rpx;
  height: 20rpx;
  border-left: 4rpx solid #20243a;
  border-bottom: 4rpx solid #20243a;
  box-sizing: border-box;
  transform: rotate(45deg);
}

.search-page__nav-title {
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  font-size: 34rpx;
  line-height: 1.3;
  font-weight: 600;
  color: #20243a;
  white-space: nowrap;
}

.search-page__content {
  position: relative;
  z-index: 1;
  min-height: 100vh;
  box-sizing: border-box;
}

.search-page__body {
  display: flex;
  flex-direction: column;
  gap: 20rpx;
  padding: 4rpx 24rpx 32rpx;
  box-sizing: border-box;
}

.search-page__history-card,
.search-page__recommend-card,
.search-page__alumni-card {
  width: 100%;
  padding: 28rpx 24rpx 22rpx;
  border: 1rpx solid rgba(91, 103, 124, 0.06);
  border-radius: 26rpx;
  background: #fff;
  box-shadow: 0 6rpx 24rpx rgba(44, 53, 72, 0.045);
  box-sizing: border-box;
}

.search-page__history-card--pad {
  padding-top: 36rpx;
  padding-bottom: 36rpx;
}

.search-page__section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 42rpx;
  margin-bottom: 20rpx;
}

.search-page__section-head--no-border {
  margin-bottom: 18rpx;
}

.search-page__section-head-left {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 12rpx;
  min-width: 0;
}

.search-page__section-title {
  min-width: 0;
  font-size: 30rpx;
  line-height: 1.5;
  font-weight: 600;
  color: #20243a;
}

.search-page__clock {
  position: relative;
  flex-shrink: 0;
  width: 28rpx;
  height: 28rpx;
  border: 3rpx solid #9298a5;
  border-radius: 50%;
  box-sizing: border-box;
}

.search-page__clock::before {
  content: '';
  position: absolute;
  left: 50%;
  top: 50%;
  width: 3rpx;
  height: 8rpx;
  border-radius: 2rpx;
  background: #9298a5;
  transform: translate(-50%, -100%);
}

.search-page__clock::after {
  content: '';
  position: absolute;
  left: 50%;
  top: 50%;
  width: 7rpx;
  height: 3rpx;
  border-radius: 2rpx;
  background: #9298a5;
  transform-origin: left center;
  transform: rotate(28deg);
}

.search-page__clear-btn {
  display: flex;
  align-items: center;
  gap: 8rpx;
  flex-shrink: 0;
  min-height: 44rpx;
  padding: 8rpx 4rpx;
  box-sizing: border-box;
  color: #858c99;
  font-size: 26rpx;
  line-height: 1.35;
}

.search-page__clear-btn--hover,
.search-page__history-toggle--hover,
.search-page__history-tag--hover,
.search-page__hot-chip--hover,
.search-page__hot-question--hover,
.search-page__alumni-item--hover,
.search-page__pressed {
  opacity: 0.72;
}

.search-page__trash-icon {
  position: relative;
  width: 24rpx;
  height: 26rpx;
  border: 2rpx solid #9298a5;
  border-top: 0;
  border-radius: 0 0 4rpx 4rpx;
  box-sizing: border-box;
}

.search-page__trash-icon::before,
.search-page__trash-icon::after {
  content: '';
  position: absolute;
  left: 50%;
  transform: translateX(-50%);
  background: #9298a5;
}

.search-page__trash-icon::before {
  top: -5rpx;
  width: 30rpx;
  height: 2rpx;
  border-radius: 2rpx;
}

.search-page__trash-icon::after {
  top: -9rpx;
  width: 10rpx;
  height: 4rpx;
  border-radius: 2rpx 2rpx 0 0;
}

.search-page__history-window {
  overflow: hidden;
  transition: max-height 220ms ease;
}

.search-page__history-window--collapsed {
  overflow: hidden;
}

.search-page__history-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 16rpx;
}

.search-page__history-tag {
  display: flex;
  align-items: center;
  min-width: 0;
  max-width: 100%;
  height: 62rpx;
  padding: 0 22rpx;
  border: 1rpx solid #f0f1f4;
  border-radius: 12rpx;
  background: #f6f7f9;
  box-sizing: border-box;
}

.search-page__history-tag-text {
  display: block;
  max-width: 100%;
  overflow: hidden;
  color: #5d6576;
  font-size: 26rpx;
  line-height: 1.25;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.search-page__history-toggle {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10rpx;
  width: 100%;
  min-height: 46rpx;
  margin-top: 12rpx;
  margin-bottom: -4rpx;
  color: #858c99;
  font-size: 24rpx;
  line-height: 1.4;
}

.search-page__history-toggle-icon {
  width: 12rpx;
  height: 12rpx;
  margin-top: -6rpx;
  border-right: 3rpx solid #858c99;
  border-bottom: 3rpx solid #858c99;
  transform: rotate(45deg);
}

.search-page__history-toggle-icon--up {
  margin-top: 6rpx;
  transform: rotate(225deg);
}

.search-page__history-empty {
  padding: 16rpx 8rpx 10rpx;
  color: #858c99;
  font-size: 26rpx;
  line-height: 1.65;
  text-align: center;
}

.search-page__history-skel {
  padding-top: 12rpx;
}

.search-page__history-state {
  padding: 8rpx 0 4rpx;
}

.search-page__recommend-card {
  padding-bottom: 10rpx;
}

.search-page__trend-icon {
  position: relative;
  flex-shrink: 0;
  width: 28rpx;
  height: 28rpx;
  border-left: 3rpx solid #c94f00;
  border-bottom: 3rpx solid #c94f00;
  box-sizing: border-box;
}

.search-page__trend-icon::before {
  content: '';
  position: absolute;
  left: 5rpx;
  top: 8rpx;
  width: 19rpx;
  height: 12rpx;
  border-top: 3rpx solid #c94f00;
  border-right: 3rpx solid #c94f00;
  transform: skewY(-34deg) rotate(-2deg);
}

.search-page__trend-icon::after {
  content: '';
  position: absolute;
  right: -2rpx;
  top: 3rpx;
  width: 8rpx;
  height: 8rpx;
  border-top: 3rpx solid #c94f00;
  border-right: 3rpx solid #c94f00;
}

.search-page__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 16rpx;
}

.search-page__hot-chip {
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 0;
  max-width: 100%;
  min-height: 62rpx;
  padding: 0 24rpx;
  border: 1rpx solid #ffead9;
  border-radius: 999rpx;
  background: #fff6ef;
  box-sizing: border-box;
}

.search-page__hot-chip--active {
  border-color: #f6c39d;
  background: #ffead9;
}

.search-page__hot-chip-text {
  max-width: 100%;
  overflow: hidden;
  color: #a85422;
  font-size: 26rpx;
  line-height: 1.25;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.search-page__recommend-divider {
  height: 1rpx;
  margin: 22rpx 0 18rpx;
  background: #f0f2f5;
}

.search-page__recommend-label {
  display: block;
  margin-bottom: 2rpx;
  color: #858c99;
  font-size: 24rpx;
  line-height: 1.5;
  font-weight: 400;
}

.search-page__hot-questions {
  display: flex;
  flex-direction: column;
}

.search-page__hot-question {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 16rpx;
  min-width: 0;
  padding: 20rpx 0;
  border-top: 1rpx solid #f2f3f6;
  box-sizing: border-box;
}

.search-page__hot-question:first-child {
  border-top: 0;
}

.search-page__hot-question-body {
  flex: 1;
  min-width: 0;
}

.search-page__hot-question-title {
  display: -webkit-box;
  overflow: hidden;
  color: #20243a;
  font-size: 28rpx;
  line-height: 1.6;
  font-weight: 500;
  text-overflow: ellipsis;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.search-page__hot-question-meta {
  display: flex;
  align-items: center;
  gap: 8rpx;
  margin-top: 6rpx;
  color: #9298a5;
  font-size: 22rpx;
  line-height: 1.45;
}

.search-page__like-icon {
  position: relative;
  display: inline-block;
  width: 20rpx;
  height: 18rpx;
  border: 2rpx solid #9298a5;
  border-top: 0;
  border-radius: 2rpx 2rpx 4rpx 4rpx;
  box-sizing: border-box;
  transform: translateY(1rpx);
}

.search-page__like-icon::before {
  content: '';
  position: absolute;
  left: 10rpx;
  top: -8rpx;
  width: 7rpx;
  height: 9rpx;
  border-left: 2rpx solid #9298a5;
  border-top: 2rpx solid #9298a5;
  border-radius: 5rpx 0 0 0;
  transform: skewX(-20deg);
}

.search-page__chevron {
  flex-shrink: 0;
  width: 14rpx;
  height: 14rpx;
  border-top: 3rpx solid #b6bdc8;
  border-right: 3rpx solid #b6bdc8;
  transform: rotate(45deg);
}

.search-page__alumni-card {
  padding-bottom: 28rpx;
}

.search-page__alumni-card .search-page__section-head {
  margin-bottom: 18rpx;
}

.search-page__alumni-scroll {
  width: 100%;
  white-space: nowrap;
}

.search-page__alumni-row {
  display: flex;
  align-items: flex-start;
  gap: 16rpx;
  min-width: 100%;
}

.search-page__alumni-item {
  display: flex;
  align-items: center;
  flex: 1 0 126rpx;
  flex-direction: column;
  min-width: 126rpx;
}

.search-page__alumni-avatar {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 88rpx;
  height: 88rpx;
  overflow: hidden;
  border: 2rpx solid rgba(201, 79, 0, 0.12);
  border-radius: 50%;
  background: #f1f2f5;
  box-sizing: border-box;
}

.search-page__alumni-avatar-img {
  width: 100%;
  height: 100%;
}

.search-page__alumni-avatar-fallback {
  color: #747b8a;
  font-size: 30rpx;
  font-weight: 600;
}

.search-page__alumni-name {
  max-width: 100%;
  margin-top: 12rpx;
  overflow: hidden;
  color: #667082;
  font-size: 24rpx;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.search-page__alumni-sub {
  max-width: 100%;
  margin-top: 4rpx;
  overflow: hidden;
  color: #9298a5;
  font-size: 20rpx;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.search-page__safe-bottom {
  height: calc(32rpx + env(safe-area-inset-bottom));
}

@media (prefers-reduced-motion: reduce) {
  .search-page__history-window {
    transition: none;
  }
}
</style>
