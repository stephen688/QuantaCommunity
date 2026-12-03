<template>
<view class="mine-profile">
  <template v-if="loading">
    <view class="mine-profile__skeleton">
      <view class="mine-profile__skeleton-avatar mine-profile__skeleton-shimmer" />
      <view class="mine-profile__skeleton-main">
        <view class="mine-profile__skeleton-line mine-profile__skeleton-shimmer" />
        <view class="mine-profile__skeleton-line mine-profile__skeleton-line--short mine-profile__skeleton-shimmer" />
      </view>
    </view>
  </template>

  <template v-else-if="hasError">
    <view class="mine-profile__error">
      <text class="mine-profile__error-title">资料加载失败</text>
      <text class="mine-profile__error-desc">{{errorMessage || '请检查网络后重试'}}</text>
      <button class="mine-profile__error-button" size="mini" @tap="onRetryTap">重试</button>
    </view>
  </template>

  <template v-else>
    <view class="mine-profile__top">
      <view class="mine-profile__row">
        <image v-if="showAvatar" class="mine-profile__avatar" :src="(avatarUrl)" mode="aspectFill" />
        <view v-else class="mine-profile__avatar mine-profile__avatar--placeholder">
          <text class="mine-profile__avatar-letter">{{avatarLetter}}</text>
        </view>
        <view class="mine-profile__main">
          <view class="mine-profile__name-row">
            <text class="mine-profile__name">{{displayName}}</text>
            <view class="mine-profile__edit" role="button" aria-label="编辑资料" hover-class="mine-profile__edit--pressed" @tap="onEditTap">
              <text class="mine-profile__edit-text">编辑资料</text>
            </view>
          </view>
          <view v-if="authBadgeText || identityTypeText" class="mine-profile__badge-row">
            <text v-if="authBadgeText" :class="'mine-profile__badge mine-profile__badge--' + (authBadgeTone)">{{authBadgeText}}</text>
            <text v-if="identityTypeText" class="mine-profile__identity-type">{{identityTypeText}}</text>
          </view>
          <view v-if="identityLineText" class="mine-profile__identity">
            <text class="mine-profile__identity-text">{{identityLineText}}</text>
          </view>
        </view>
      </view>
    </view>

    <view v-if="showStats" class="mine-profile__stats">
      <view class="mine-profile__stat">
        <text class="mine-profile__stat-number">{{statPosts}}</text>
        <text class="mine-profile__stat-label">发布</text>
      </view>
      <view class="mine-profile__stat-divider" />
      <view class="mine-profile__stat">
        <text class="mine-profile__stat-number">{{statFollowing}}</text>
        <text class="mine-profile__stat-label">关注</text>
      </view>
      <view class="mine-profile__stat-divider" />
      <view class="mine-profile__stat">
        <text class="mine-profile__stat-number">{{statFollowers}}</text>
        <text class="mine-profile__stat-label">粉丝</text>
      </view>
    </view>
  </template>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../../../runtime/migration';
import definition from './index.controller';

const props = defineProps(migrationProps(definition));
const emit = defineEmits(["edit","retry"]);

const { state, methods } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { displayName, avatarLetter, showAvatar, avatarUrl, bioText, hasError, showStats, loading, user, errorType, errorMessage, authBadgeText, authBadgeTone, identityTypeText, identityLineText, statPosts, statFollowing, statFollowers } = toRefs(state);
const { onRetryTap, onEditTap } = methods;
</script>

<style scoped>
.mine-profile {
  padding: 40rpx 34rpx 28rpx;
  background: #ffffff;
  border: 1rpx solid rgba(32, 36, 58, 0.04);
  border-radius: 28rpx;
  box-sizing: border-box;
}

.mine-profile__skeleton {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 24rpx;
  min-height: 136rpx;
}

.mine-profile__skeleton-avatar {
  width: 136rpx;
  height: 136rpx;
  flex-shrink: 0;
  border-radius: 50%;
}

.mine-profile__skeleton-main {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 20rpx;
}

.mine-profile__skeleton-line {
  width: 58%;
  height: 36rpx;
  border-radius: 12rpx;
}

.mine-profile__skeleton-line--short {
  width: 42%;
  height: 26rpx;
}

.mine-profile__skeleton-shimmer {
  background: linear-gradient(90deg, #f1f3f6 0%, #fbfbfc 50%, #f1f3f6 100%);
  background-size: 200% 100%;
  animation: mine-profile-shimmer 1.1s ease-in-out infinite;
}

@keyframes mine-profile-shimmer {
  0% { background-position: 0 0; }
  100% { background-position: -200% 0; }
}

.mine-profile__error {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 14rpx;
  min-height: 136rpx;
}

.mine-profile__error-title {
  font-size: 30rpx;
  font-weight: 600;
  color: #20243a;
}

.mine-profile__error-desc {
  font-size: 26rpx;
  line-height: 1.5;
  color: #747b8a;
}

.mine-profile__error-button {
  margin: 6rpx 0 0;
  padding: 0 22rpx;
  border: 1rpx solid rgba(255, 103, 0, 0.28);
  border-radius: 999rpx;
  color: #c94f00;
  background: #fff7f1;
  font-size: 24rpx;
}

.mine-profile__error-button::after {
  border: 0;
}

.mine-profile__row {
  display: flex;
  flex-direction: row;
  align-items: flex-start;
  gap: 24rpx;
}

.mine-profile__avatar {
  width: 136rpx;
  height: 136rpx;
  flex-shrink: 0;
  border-radius: 50%;
  background: #f3f5f7;
  border: 2rpx solid rgba(32, 36, 58, 0.06);
  box-sizing: border-box;
}

.mine-profile__avatar--placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(145deg, #fff1e6, #f4f5f7);
}

.mine-profile__avatar-letter {
  font-size: 46rpx;
  font-weight: 600;
  color: #747b8a;
}

.mine-profile__main {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 12rpx;
  padding-top: 4rpx;
}

.mine-profile__name-row {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 14rpx;
  min-width: 0;
}

.mine-profile__name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: #20243a;
  font-size: 42rpx;
  font-weight: 700;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mine-profile__edit {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  min-height: 56rpx;
  padding: 0 22rpx;
  border: 2rpx solid #ff6700;
  border-radius: 999rpx;
  box-sizing: border-box;
}

.mine-profile__edit--pressed {
  opacity: 0.68;
}

.mine-profile__edit-text {
  color: #c94f00;
  font-size: 24rpx;
  font-weight: 600;
  white-space: nowrap;
}

.mine-profile__badge-row {
  display: flex;
  flex-direction: row;
  flex-wrap: wrap;
  align-items: center;
  gap: 12rpx;
  min-width: 0;
}

.mine-profile__badge {
  padding: 6rpx 14rpx;
  border-radius: 10rpx;
  font-size: 23rpx;
  font-weight: 600;
  line-height: 1.25;
}

.mine-profile__badge--success {
  color: #188253;
  background: #e5f6ed;
}

.mine-profile__badge--warning {
  color: #b45309;
  background: #fff1d9;
}

.mine-profile__badge--danger {
  color: #c43d3d;
  background: #fde9e9;
}

.mine-profile__badge--neutral {
  color: #747b8a;
  background: #f0f2f5;
}

.mine-profile__identity-type {
  max-width: 100%;
  overflow: hidden;
  color: #747b8a;
  font-size: 24rpx;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mine-profile__identity {
  min-width: 0;
}

.mine-profile__identity-text {
  display: block;
  color: #747b8a;
  font-size: 26rpx;
  line-height: 1.45;
  overflow-wrap: anywhere;
  word-break: break-all;
  white-space: normal;
}

.mine-profile__stats {
  display: flex;
  flex-direction: row;
  align-items: stretch;
  justify-content: space-around;
  margin-top: 36rpx;
  padding: 0 4rpx;
}

.mine-profile__stat {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6rpx;
}

.mine-profile__stat-number {
  color: #20243a;
  font-size: 34rpx;
  font-weight: 700;
  line-height: 1.2;
  font-feature-settings: 'tnum';
}

.mine-profile__stat-label {
  color: #747b8a;
  font-size: 25rpx;
  line-height: 1.35;
}

.mine-profile__stat-divider {
  align-self: stretch;
  width: 2rpx;
  margin: 6rpx 0;
  background: #e6e9ee;
}

@media (max-width: 350px) {
  .mine-profile { padding: 30rpx 24rpx 24rpx; }
  .mine-profile__row { gap: 18rpx; }
  .mine-profile__avatar,
  .mine-profile__skeleton-avatar { width: 112rpx; height: 112rpx; }
  .mine-profile__name { font-size: 36rpx; }
  .mine-profile__edit { min-height: 50rpx; padding: 0 16rpx; }
  .mine-profile__edit-text { font-size: 22rpx; }
  .mine-profile__identity-text { font-size: 24rpx; }
  .mine-profile__stats { margin-top: 28rpx; }
}

@media (prefers-reduced-motion: reduce) {
  .mine-profile__skeleton-shimmer { animation: none; }
}
</style>
