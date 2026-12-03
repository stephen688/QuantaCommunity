<template>
<view class="assets-page up-page">
  <view class="assets__navbar">
    <QuantaNavbar title="用户主页" @metrics="onNavMetrics" @back="onBack" />
  </view>
  <view :style="'height: ' + (navBarTotal) + 'px;'" />
  <view class="up assets__body">
  <view v-if="invalidQuery" class="up__state">
    <StateBlock type="invalidData" title="参数无效" description="请从有效入口进入用户主页" actionText="" />
  </view>

  <template v-else-if="errorType && !profile">
    <FeedSkeleton v-if="loading && !refreshing" variant="assets" :count="(3)" />
    <view v-else class="up__state">
      <StateBlock :type="(errorType)" :title="(stateTitle)" :description="(errorMessage)" :actionText="(stateActionText)" @action="onStateAction" />
    </view>
  </template>

  <template v-else>
    <FeedSkeleton v-if="loading && !refreshing && !profile" variant="detail" :count="(1)" />

    <template v-else-if="profile">
      <view class="up__hero">
        <view class="up__hero-top">
          <image v-if="profile.avatarUrl" class="up__avatar" :src="(profile.avatarUrl)" mode="aspectFill" />
          <view v-else class="up__avatar" />
          <view class="up__hero-main">
            <view class="up__name-row">
              <text class="up__nickname">{{profile.nickname}}</text>
              <text :class="'up__auth ' + (profile.authStatus === 2 ? '' : 'up__auth--muted')">{{profile.authStatusText}}</text>
            </view>
            <view v-if="profile.quantaDepartment || profile.quantaBatch" class="up__sub">
              <text v-if="profile.quantaDepartment">{{profile.quantaDepartment}}</text>
              <text v-if="profile.quantaDepartment && profile.quantaBatch"> · </text>
              <text v-if="profile.quantaBatch">{{profile.quantaBatch}}</text>
            </view>
          </view>
        </view>

        <view class="up__stats">
          <view class="up__stat">
            <text class="up__stat-num">{{profile.followingCount}}</text>
            <text class="up__stat-label">关注</text>
          </view>
          <view class="up__stat">
            <text class="up__stat-num">{{profile.followerCount}}</text>
            <text class="up__stat-label">粉丝</text>
          </view>
          <view class="up__stat">
            <text class="up__stat-num">{{profile.contentCount}}</text>
            <text class="up__stat-label">发布</text>
          </view>
        </view>

        <view class="up__actions">
          <button v-if="profile.isSelf" size="mini" class="up__btn up__btn--ghost" hover-class="up__btn--hover" @tap="onEditProfile">编辑资料</button>
          <button v-else size="mini" :class="'up__btn ' + (profile.isFollowed ? 'up__btn--secondary' : 'up__btn--primary') + ' ' + (followLoading ? 'up__btn--busy' : '')" hover-class="up__btn--hover" :disabled="(followLoading)" @tap="onFollowTap">{{profile.isFollowed ? '已关注' : '＋ 关注'}}</button>
        </view>
      </view>

      <view class="up__list-block">
        <view class="up__section-title">{{profile.isSelf ? '我的发布' : 'TA 的发布'}}</view>

        <view v-if="listLoadError" class="up__list-state">
          <StateBlock type="server" :title="(listNeedAuthVerify ? '需完成实名认证' : '内容加载失败')" :description="(listErrorMessage)" :actionText="(listNeedAuthVerify ? '去认证' : '重试')" @action="onListStateAction" />
        </view>

        <view v-else-if="!listLoadError && !loading && list.length === 0" class="up__list-state">
          <StateBlock type="empty" title="暂无发布" description="TA 暂时还没有发布内容" actionText="" />
        </view>

        <view v-else class="up__cards">
          <ContentCard v-for="(item, index) in list" :key="(item.contentId ?? index)" class="up__content-card" :item="(item)" :data-content-id="(item.contentId)" :data-content-type="(item.contentType)" :showAuthor="(true)" theme="quanta" layout="assets" @cardtap="onCardTap" @interactionchange="onCardInteractionChange" />
          <PageListFooter :visible="(list.length > 0)" :loading-more="(loadingMore)" :load-error="(loadMoreError)" :finished="(finished)" @retry="onFooterRetry" />
        </view>
      </view>

      <view class="up__safe-bottom" />
    </template>
  </template>
  </view>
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
import PageListFooter from '../../components/page-list-footer/index.vue';

const { state, methods } = useMigrationPage(definition);
const { navBarTotal, invalidQuery, userIdNum, profile, list, loading, refreshing, loadingMore, finished, errorType, errorMessage, stateTitle, stateActionText, needAuthVerify, listLoadError, listErrorMessage, listNeedAuthVerify, current, pageSize, loadMoreError, followLoading } = toRefs(state);
const { onNavMetrics, onBack, onStateAction, onEditProfile, onFollowTap, onListStateAction, onCardTap, onCardInteractionChange, onFooterRetry } = methods;
</script>

<style>
@import '../../styles/my-assets-shared.css';

.up {
  box-sizing: border-box;
  padding: 16rpx 28rpx 0;
}

.up__state {
  padding: 48rpx 0;
}

.up__hero {
  padding: 36rpx 28rpx 28rpx;
  margin-bottom: 32rpx;
  background: #ffffff;
  border-radius: 30rpx;
  border: 1rpx solid rgba(32, 36, 58, .04);
}

.up__hero-top {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 24rpx;
}

.up__avatar {
  width: 136rpx;
  height: 136rpx;
  border-radius: 50%;
  flex-shrink: 0;
  background-color: #f0ede7;
  border: 2rpx solid #f0f2f5;
  box-sizing: border-box;
}

.up__hero-main {
  flex: 1;
  min-width: 0;
}

.up__name-row {
  display: flex;
  flex-direction: row;
  align-items: center;
  flex-wrap: wrap;
  gap: 12rpx;
  margin-bottom: 8rpx;
}

.up__nickname {
  font-size: 36rpx;
  font-weight: 600;
  color: var(--color-text-primary, #1a1d21);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

.up__auth {
  font-size: 22rpx;
  padding: 4rpx 12rpx;
  border-radius: 999rpx;
  color: var(--color-success, #2a6b47);
  background-color: rgba(42, 107, 71, 0.12);
  border: 1rpx solid rgba(42, 107, 71, 0.2);
  flex-shrink: 0;
}

.up__auth--muted {
  color: var(--color-text-secondary, #5c6370);
  background-color: var(--color-bg, #f7f5f0);
  border: 1rpx solid var(--color-border, rgba(26, 29, 33, 0.08));
}

.up__sub {
  font-size: var(--font-caption, 24rpx);
  color: var(--color-text-secondary, #5c6370);
  line-height: 1.5;
}

.up__stats {
  display: flex;
  flex-direction: row;
  margin-top: 32rpx;
}

.up__stat {
  flex: 1;
  min-width: 0;
  align-items: center;
  display: flex;
  flex-direction: column;
  gap: 8rpx;
}

.up__stat + .up__stat { border-left: 1rpx solid #edf0f4; }

.up__stat-num {
  font-size: 36rpx;
  font-weight: 600;
  color: var(--color-text-primary, #1a1d21);
}

.up__stat-label {
  font-size: 26rpx;
  color: var(--color-text-tertiary, #8c939e);
}

.up__actions {
  margin-top: 24rpx;
}

.up__btn {
  width: 100%;
  height: 80rpx;
  line-height: 78rpx;
  box-sizing: border-box;
  border-radius: var(--radius-button, 999rpx);
  font-size: var(--font-body, 28rpx);
  font-weight: 500;
  padding: 0;
  margin: 0;
  border: none;
  transition: transform var(--duration-fast, 150ms) var(--ease-standard, ease),
    opacity var(--duration-fast, 150ms) var(--ease-standard, ease);
}

.up__btn::after {
  border: none;
}

.up__actions .up__btn {
  display: block;
  width: 100%;
  min-width: 0;
  max-width: 100%;
}

.up__btn--hover {
  opacity: 0.85;
  transform: scale(0.97);
}

.up__btn--primary {
  color: #c94f00;
  background-color: #fff3eb;
  border: 2rpx solid #ff8a47;
}

.up__btn--secondary {
  color: var(--color-text-secondary, #5c6370);
  background-color: var(--color-chip-neutral-bg, #f0ede7);
  border: 1rpx solid var(--color-border, rgba(26, 29, 33, 0.08));
}

.up__btn--ghost {
  color: #c94f00;
  background-color: #fff3eb;
  border: 1rpx solid #f3d4bd;
}

.up__btn--busy {
  opacity: 0.72;
}

.up__section-title {
  font-size: 32rpx;
  font-weight: 600;
  color: var(--color-text-primary, #1a1d21);
  margin-bottom: 24rpx;
  padding-left: 4rpx;
}

.up__list-block {
  margin-top: 8rpx;
}

.up__cards {
  display: flex;
  flex-direction: column;
  gap: 24rpx;
}

.up__list-state {
  padding: 32rpx 0 16rpx;
}

.up__safe-bottom {
  height: calc(24rpx + env(safe-area-inset-bottom));
  min-height: 24rpx;
}
</style>
