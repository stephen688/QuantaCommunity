<template>
<view class="mine">
  <view class="mine__navbar">
    <QuantaNavbar variant="brand" title="我的" @metrics="onNavMetrics" />
  </view>
  <view :style="'height: ' + (navBarTotal) + 'px;'" />
  <view class="mine__header">
    <ProfileHeader :loading="(profileLoading)" :user="(userInfo)" :errorType="(profileErrorType)" :errorMessage="(profileErrorMessage)" :authBadgeText="(headerAuthBadgeText)" :authBadgeTone="(headerAuthBadgeTone)" :identityTypeText="(headerIdentityTypeText)" :identityLineText="(headerIdentityLineText)" :statPosts="(headerStatPosts)" :statFollowing="(headerStatFollowing)" :statFollowers="(headerStatFollowers)" @retry="onProfileRetry" @edit="onProfileEdit" />
  </view>

  <view v-if="profileCompletenessVisible" class="mine__completeness" hover-class="hover-opacity" @tap="onCompletenessTap">
    <view class="mine__completeness-head">
      <text class="mine__completeness-title">资料完整度</text>
      <text class="mine__completeness-action">去完善</text>
    </view>
    <view class="mine__completeness-track">
      <view class="mine__completeness-fill" :style="'width: ' + (profileCompletenessPercent) + '%;'" />
    </view>
    <view class="mine__completeness-meta">
      <text class="mine__completeness-hint">{{profileCompletenessHint}}</text>
      <text class="mine__completeness-pct">{{profileCompletenessFilled}}/{{profileCompletenessTotal}}</text>
    </view>
  </view>

  <view class="mine__content-card">
    <view class="mine__section-title">我的内容</view>
    <view class="mine__entry-grid">
      <view v-for="(item, index) in assetEntries" :key="(item.key ?? index)" class="mine__entry" role="button" :aria-label="(item.title)" hover-class="mine__entry--pressed" :data-key="(item.key)" @tap="onAssetTap">
        <view :class="'mine__entry-icon-wrap mine__entry-icon-wrap--' + (item.key)">
          <image v-if="item.icon" class="mine__entry-icon" :src="(item.icon)" mode="aspectFit" />
          <view v-else :class="'mine__entry-icon mine__entry-icon--fallback mine__entry-icon--' + (item.key)" aria-hidden="true" />
        </view>
        <text class="mine__entry-title">{{item.title}}</text>
      </view>
    </view>
  </view>

  <view v-if="functionEntries.length > 0 && functionEntries[0]" class="mine__auth-card" role="button" :aria-label="(functionEntries[0].title)" hover-class="mine__auth-card--pressed" :data-key="(functionEntries[0].key)" @tap="onAuthTap">
    <view class="mine__auth-icon-wrap">
      <image v-if="functionEntries[0].icon" class="mine__auth-icon" :src="(functionEntries[0].icon)" mode="aspectFit" />
      <view v-else class="mine__auth-icon mine__auth-icon--fallback" aria-hidden="true" />
    </view>
    <view class="mine__auth-copy">
      <text class="mine__auth-title">{{functionEntries[0].title}}</text>
    </view>
    <text v-if="functionEntries[0].subtitle && (profileLoading || profileErrorType)" class="mine__auth-status mine__auth-status--neutral">{{functionEntries[0].subtitle}}</text>
    <text v-else-if="functionEntries[0].subtitle" :class="'mine__auth-status mine__auth-status--' + (headerAuthBadgeTone)">{{functionEntries[0].subtitle}}</text>
    <view class="mine__auth-chevron" aria-hidden="true" />
  </view>

  <button v-if="signedIn" class="mine__logout" hover-class="hover-opacity" @tap="onLogoutTap">退出登录</button>
  <view class="mine__safe-bottom" />
  <AuthInterceptModal />
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import QuantaNavbar from '../../components/quanta-navbar/index.vue';
import ProfileHeader from './components/profile-header/index.vue';
import AuthInterceptModal from '../../components/auth-intercept-modal/index.vue';

const { state, methods } = useMigrationPage(definition);
const { navBarTotal, userInfo, profileLoading, profileErrorType, profileErrorMessage, assetEntries, functionEntries, signedIn, headerAuthBadgeText, headerAuthBadgeTone, headerIdentityTypeText, headerIdentityLineText, headerStatPosts, headerStatFollowing, headerStatFollowers, profileCompletenessVisible, profileCompletenessPercent, profileCompletenessFilled, profileCompletenessTotal, profileCompletenessHint, profileAuthVerified } = toRefs(state);
const { onNavMetrics, onProfileRetry, onProfileEdit, onCompletenessTap, onAssetTap, onAuthTap, onLogoutTap } = methods;
</script>

<style>
.mine {
  --mine-accent: #ff6700;
  --mine-accent-deep: #c94f00;
  --mine-ink: #20243a;
  --mine-muted: #747b8a;
  --mine-surface: #ffffff;
  --mine-soft: #fff3eb;
  --mine-background: #f6f7f9;
  min-height: 100vh;
  box-sizing: border-box;
  padding-bottom: env(safe-area-inset-bottom);
  color: var(--mine-ink);
  background: radial-gradient(circle at 100% 0, #fff6f0 0, rgba(255, 246, 240, 0.4) 20%, transparent 42%),
    var(--mine-background);
}

.mine__navbar {
  position: fixed;
  z-index: 100;
  top: 0;
  left: 0;
  right: 0;
}

.mine__header {
  padding: 24rpx 28rpx 0;
}

.mine__completeness {
  margin: 24rpx 28rpx 0;
  padding: 24rpx 28rpx;
  background-color: var(--mine-surface);
  border-radius: 28rpx;
  border: 1rpx solid rgba(32, 36, 58, 0.05);
  box-sizing: border-box;
}


.mine__completeness-head {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16rpx;
  gap: 16rpx;
}

.mine__completeness-title {
  font-size: 28rpx;
  font-weight: 600;
  color: var(--mine-ink);
}

.mine__completeness-action {
  font-size: 26rpx;
  color: var(--mine-accent-deep);
  flex-shrink: 0;
}

.mine__completeness-track {
  height: 14rpx;
  border-radius: 999rpx;
  background-color: #f2e7df;
  overflow: hidden;
}

.mine__completeness-fill {
  height: 100%;
  border-radius: 999rpx;
  background: linear-gradient(90deg, #ffb27d 0%, var(--mine-accent) 100%);
  transition: width 500ms cubic-bezier(0.16, 1, 0.3, 1);
}

.mine__completeness-meta {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  margin-top: 12rpx;
  gap: 12rpx;
}

.mine__completeness-hint {
  flex: 1;
  min-width: 0;
  font-size: 24rpx;
  color: var(--mine-muted);
  line-height: 1.45;
}

.mine__completeness-pct {
  flex-shrink: 0;
  font-size: 24rpx;
  font-weight: 600;
  color: var(--mine-muted);
}

.mine__content-card,
.mine__auth-card {
  margin-left: 28rpx;
  margin-right: 28rpx;
  background: var(--mine-surface);
  border: 1rpx solid rgba(32, 36, 58, 0.04);
  border-radius: 28rpx;
  box-sizing: border-box;
}

.mine__content-card {
  margin-top: 24rpx;
  padding: 30rpx 26rpx 28rpx;
}

.mine__entry-grid {
  display: flex;
  flex-direction: row;
  align-items: flex-start;
  width: 100%;
}

.mine__section-title {
  padding: 0 4rpx 30rpx;
  font-size: 34rpx;
  font-weight: 600;
  line-height: 1.25;
  color: var(--mine-ink);
}

.mine__entry {
  width: 25%;
  min-width: 0;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 18rpx;
  padding: 0 4rpx;
}

.mine__entry--pressed,
.mine__auth-card--pressed {
  opacity: 0.65;
  transition: opacity 150ms ease;
}

.mine__entry-icon-wrap,
.mine__auth-icon-wrap {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  background: var(--mine-soft);
}

.mine__entry-icon-wrap {
  width: 100rpx;
  height: 100rpx;
  border-radius: 26rpx;
}

.mine__entry-icon-wrap--posts {
  background: #fff3e9;
}

.mine__entry-icon-wrap--collect {
  background: #eef4fc;
}

.mine__entry-icon-wrap--likes {
  background: #fdf0f3;
}

.mine__entry-icon-wrap--history {
  background: #ecf7f4;
}

.mine__entry-icon {
  width: 54rpx;
  height: 54rpx;
}

.mine__entry-icon--fallback {
  width: 54rpx;
  height: 54rpx;
  border: 4rpx solid var(--mine-accent);
  border-radius: 12rpx;
  box-sizing: border-box;
}

.mine__entry-icon--likes {
  border-radius: 50%;
}

.mine__entry-title {
  width: 100%;
  min-width: 0;
  font-size: 28rpx;
  line-height: 1.4;
  text-align: center;
  color: var(--mine-ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mine__auth-card {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 22rpx;
  margin-top: 24rpx;
  padding: 24rpx 28rpx;
  min-height: 112rpx;
}

.mine__auth-icon-wrap {
  width: 84rpx;
  height: 84rpx;
  border-radius: 24rpx;
  background: #fcf5e8;
}

.mine__auth-icon {
  width: 52rpx;
  height: 52rpx;
}

.mine__auth-icon--fallback {
  position: relative;
  width: 44rpx;
  height: 52rpx;
  border: 4rpx solid var(--mine-accent);
  border-radius: 12rpx 12rpx 18rpx 18rpx;
  box-sizing: border-box;
}

.mine__auth-icon--fallback::after {
  content: '';
  position: absolute;
  left: 12rpx;
  top: 17rpx;
  width: 13rpx;
  height: 7rpx;
  border-left: 4rpx solid var(--mine-accent);
  border-bottom: 4rpx solid var(--mine-accent);
  transform: rotate(-45deg);
}

.mine__auth-copy {
  flex: 1;
  min-width: 0;
}

.mine__auth-title {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 32rpx;
  font-weight: 600;
  color: var(--mine-ink);
}

.mine__auth-status {
  max-width: 210rpx;
  flex-shrink: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 28rpx;
  color: var(--mine-muted);
}

.mine__auth-status--neutral {
  color: var(--mine-muted);
}

.mine__auth-status--success {
  color: #27865d;
}

.mine__auth-status--warning {
  color: #b45309;
}

.mine__auth-status--danger {
  color: #c43d3d;
}

.mine__auth-chevron {
  width: 16rpx;
  height: 16rpx;
  flex-shrink: 0;
  margin-left: 4rpx;
  border-top: 4rpx solid #8790a0;
  border-right: 4rpx solid #8790a0;
  transform: rotate(45deg);
}

.mine__safe-bottom {
  height: calc(152rpx + env(safe-area-inset-bottom));
}

.mine__logout {
  margin: 22rpx 24rpx 0;
  padding: 12rpx 24rpx;
  border-radius: 20rpx;
  background: var(--mine-surface);
  color: var(--mine-muted);
  font-size: 26rpx;
  line-height: 2.2;
}

.mine__logout::after { border: 0; }

@media (max-width: 350px) {
  .mine__header { padding-left: 20rpx; padding-right: 20rpx; }
  .mine__content-card, .mine__auth-card, .mine__completeness { margin-left: 20rpx; margin-right: 20rpx; }
  .mine__content-card { padding-left: 16rpx; padding-right: 16rpx; }
  .mine__entry-icon-wrap { width: 88rpx; height: 88rpx; border-radius: 22rpx; }
  .mine__entry-icon { width: 54rpx; height: 54rpx; }
  .mine__entry-title { font-size: 26rpx; }
  .mine__auth-card { gap: 16rpx; padding-left: 20rpx; padding-right: 20rpx; }
  .mine__auth-status { max-width: 160rpx; font-size: 26rpx; }
}
</style>
