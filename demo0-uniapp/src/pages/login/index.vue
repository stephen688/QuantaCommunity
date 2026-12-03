<template>
<view :class="'login-page ' + (motionReduced ? 'motion-reduced' : '')">
<view class="page-container">
  <!-- z0–z4 动态背景层 -->
  <view class="bg-layer" aria-hidden="true">
    <view class="bg-base-gradient"></view>
    <view class="bg-bottom-glow"></view>
    <view class="bg-blob bg-blob-1"></view>
    <view class="bg-blob bg-blob-2"></view>
    <view class="bg-blob bg-blob-3"></view>
    <view class="deco-layer">
      <view class="deco-star deco-star-1"></view>
      <view class="deco-star deco-star-2"></view>
      <view class="deco-star deco-star-3"></view>
      <view class="deco-hex deco-hex-1"></view>
      <view class="deco-hex deco-hex-2"></view>
      <view class="deco-paw deco-paw-1">
        <view class="deco-paw__toe"></view>
        <view class="deco-paw__toe"></view>
        <view class="deco-paw__toe"></view>
        <view class="deco-paw__pad"></view>
      </view>
      <view class="deco-paw deco-paw-2">
        <view class="deco-paw__toe"></view>
        <view class="deco-paw__toe"></view>
        <view class="deco-paw__toe"></view>
        <view class="deco-paw__pad"></view>
      </view>
    </view>
  </view>

  <!-- z5 顶部导航 -->
  <view class="nav-bar" :style="'padding-top: ' + (statusBarHeight) + 'px; height: ' + (navBarHeight) + 'px;'">
    <view v-if="canBack" class="nav-back" @tap="onBack">
      <view class="back-icon"></view>
    </view>
  </view>

  <!-- z5 主体内容 -->
  <view class="content-wrapper">
    <view :class="'logo-section ' + (animateIn ? 'animate-in-1' : '')">
      <QuantaMark />
      <view class="brand-title">Quanta</view>
      <view class="brand-subtitle">连接你我 · 探索无限</view>
    </view>

    <view :class="'action-section ' + (animateIn ? 'animate-in-2' : '')">
      <view class="welcome-text">欢迎回到 Quanta 社区</view>

      <view class="login-cta">
        <button class="btn-primary" hover-class="btn-primary-hover" @tap="onLoginTap">
          <view class="btn-content">
            <view class="wx-icon-wrap" aria-hidden="true">
              <view class="wx-bubble wx-bubble-lg"></view>
              <view class="wx-bubble wx-bubble-sm"></view>
            </view>
            <text class="btn-primary__label">微信登录</text>
          </view>
        </button>
      </view>

      <view class="skip-link" hover-class="skip-link--hover" @tap="onSkipTap">
        暂不登录，先逛逛
      </view>
    </view>

    <view :class="'footer-section ' + (animateIn ? 'animate-in-3' : '')">
      <view class="legal-text">
        登录即代表同意
        <text class="legal-link" @tap="onAgreement">《用户协议》</text>
        和
        <text class="legal-link" @tap="onPrivacy">《隐私政策》</text>
      </view>
    </view>
  </view>
</view>

<LoginSheet id="loginSheet" :autoShow="(false)" @success="onLoginSuccess" />
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import LoginSheet from '../../components/login-sheet/index.vue';
import QuantaMark from '../../components/quanta-mark/index.vue';

const { state, methods } = useMigrationPage(definition);
const { statusBarHeight, navBarHeight, canBack, animateIn, motionReduced } = toRefs(state);
const { onBack, onLoginTap, onSkipTap, onAgreement, onPrivacy, onLoginSuccess } = methods;
</script>

<style>
page {
  background-color: #fff8ed;
  height: 100vh;
  overflow: hidden;
}

.login-page {
  position: relative;
  width: 100%;
  height: 100vh;
  overflow: hidden;
}

.page-container {
  position: relative;
  width: 100%;
  height: 100vh;
  display: flex;
  flex-direction: column;
}

/* ---------- 背景层 z0–z3 ---------- */
.bg-layer {
  position: absolute;
  inset: 0;
  z-index: 0;
  overflow: hidden;
  pointer-events: none;
}

.bg-base-gradient {
  position: absolute;
  inset: 0;
  z-index: 0;
  background: linear-gradient(180deg, #fff8ed 0%, #ffe8cc 100%);
}

.bg-bottom-glow {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 1;
  height: 18%;
  background: linear-gradient(
    180deg,
    rgba(254, 102, 3, 0) 0%,
    rgba(254, 102, 3, 0.22) 55%,
    rgba(254, 102, 3, 0.38) 100%
  );
}

.bg-blob {
  position: absolute;
  border-radius: 50%;
  filter: blur(80rpx);
  z-index: 2;
  animation: blobDrift 18s ease-in-out infinite alternate;
}

.bg-blob-1 {
  top: -8%;
  left: -18%;
  width: 68vw;
  height: 68vw;
  background: radial-gradient(circle, rgba(255, 217, 61, 0.45) 0%, rgba(255, 140, 66, 0.25) 70%);
  animation-delay: 0s;
}

.bg-blob-2 {
  bottom: 12%;
  right: -14%;
  width: 72vw;
  height: 72vw;
  background: radial-gradient(circle, rgba(254, 102, 3, 0.28) 0%, rgba(255, 180, 100, 0.12) 65%);
  animation-delay: -6s;
  animation-duration: 20s;
}

.bg-blob-3 {
  top: 38%;
  left: 22%;
  width: 46vw;
  height: 46vw;
  opacity: 0.55;
  background: radial-gradient(circle, rgba(255, 232, 204, 0.9) 0%, rgba(255, 217, 61, 0.2) 60%);
  animation-delay: -12s;
  animation-duration: 16s;
}

@keyframes blobDrift {
  0% {
    transform: translate(0, 0) scale(1);
  }
  33% {
    transform: translate(24rpx, -36rpx) scale(1.06);
  }
  66% {
    transform: translate(-18rpx, 20rpx) scale(0.94);
  }
  100% {
    transform: translate(8rpx, -8rpx) scale(1.02);
  }
}

/* 装饰层：星星 / 六角形 / 爪印 */
.deco-layer {
  position: absolute;
  inset: 0;
  z-index: 3;
}

.deco-star {
  position: absolute;
  width: 16rpx;
  height: 16rpx;
  background: #ffd93d;
  opacity: 0.35;
  clip-path: polygon(
    50% 0%,
    61% 35%,
    98% 35%,
    68% 57%,
    79% 91%,
    50% 70%,
    21% 91%,
    32% 57%,
    2% 35%,
    39% 35%
  );
  animation: starTwinkle 4s ease-in-out infinite alternate;
}

.deco-star-1 {
  top: 14%;
  left: 12%;
  animation-delay: 0s;
}

.deco-star-2 {
  top: 22%;
  right: 18%;
  width: 12rpx;
  height: 12rpx;
  animation-delay: -1.2s;
}

.deco-star-3 {
  top: 52%;
  left: 8%;
  width: 10rpx;
  height: 10rpx;
  opacity: 0.25;
  animation-delay: -2.4s;
}

.deco-hex {
  position: absolute;
  width: 28rpx;
  height: 32rpx;
  background: rgba(254, 102, 3, 0.08);
  clip-path: polygon(50% 0%, 100% 25%, 100% 75%, 50% 100%, 0% 75%, 0% 25%);
}

.deco-hex-1 {
  top: 18%;
  right: 10%;
  transform: rotate(12deg);
}

.deco-hex-2 {
  bottom: 28%;
  left: 16%;
  width: 22rpx;
  height: 26rpx;
  transform: rotate(-18deg);
  opacity: 0.7;
}

.deco-paw {
  position: absolute;
  width: 36rpx;
  height: 40rpx;
  opacity: 0.12;
}

.deco-paw-1 {
  top: 32%;
  right: 14%;
  transform: rotate(18deg);
}

.deco-paw-2 {
  bottom: 34%;
  left: 10%;
  transform: rotate(-24deg) scale(0.85);
}

.deco-paw__toe {
  position: absolute;
  top: 0;
  width: 10rpx;
  height: 12rpx;
  border-radius: 50%;
  background: #fe6603;
}

.deco-paw__toe:nth-child(1) {
  left: 0;
}

.deco-paw__toe:nth-child(2) {
  left: 13rpx;
}

.deco-paw__toe:nth-child(3) {
  left: 26rpx;
}

.deco-paw__pad {
  position: absolute;
  bottom: 0;
  left: 4rpx;
  width: 28rpx;
  height: 22rpx;
  border-radius: 50% 50% 45% 45%;
  background: #fe6603;
}

/* ---------- 登录页团宠层（高于内容区，pointer-events 穿透） ---------- */
.mascots-layer {
  position: absolute;
  inset: 0;
  z-index: 9;
  pointer-events: none;
  overflow: visible;
}

.mascot-slot {
  position: absolute;
  filter: drop-shadow(0 10rpx 24rpx rgba(61, 42, 31, 0.12));
  animation: mascotSlotFloat 4.2s ease-in-out infinite alternate;
}

.mascot-slot--white {
  z-index: 2;
  animation: mascotSlotFloatCenter 4.2s ease-in-out infinite alternate;
}

@keyframes mascotSlotFloatCenter {
  0% {
    transform: translateX(-50%) translateY(0);
  }
  100% {
    transform: translateX(-50%) translateY(-16rpx);
  }
}

.mascot-slot--orange {
  z-index: 1;
}

.mascot-slot--book {
  z-index: 3;
}

@keyframes mascotSlotFloat {
  0% {
    transform: translateY(0);
  }
  100% {
    transform: translateY(-16rpx);
  }
}

@keyframes starTwinkle {
  0% {
    opacity: 0.2;
    transform: scale(0.9);
  }
  100% {
    opacity: 0.45;
    transform: scale(1.1);
  }
}

/* ---------- 导航 ---------- */
.nav-bar {
  position: relative;
  z-index: 10;
  display: flex;
  align-items: center;
  padding: 0 32rpx;
}

.nav-back {
  padding: 16rpx;
  margin-left: -16rpx;
}

.back-icon {
  width: 20rpx;
  height: 20rpx;
  border-left: 4rpx solid #3d2a1f;
  border-bottom: 4rpx solid #3d2a1f;
  transform: rotate(45deg);
  opacity: 0.75;
}

/* ---------- 主体内容（低于团宠装饰层） ---------- */
.content-wrapper {
  position: relative;
  z-index: 5;
  flex: 1;
  display: flex;
  flex-direction: column;
  padding: 0 64rpx;
}

.animate-in-1,
.animate-in-2,
.animate-in-3 {
  opacity: 0;
  transform: translateY(40rpx);
  animation: slideUpFade 0.4s cubic-bezier(0.16, 1, 0.3, 1) forwards;
}

.animate-in-1 {
  animation-delay: 0.08s;
}

.animate-in-2 {
  animation-delay: 0.2s;
}

.animate-in-3 {
  animation-delay: 0.32s;
}

@keyframes slideUpFade {
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.logo-section {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  margin-top: -8vh;
}

.logo-section quanta-mark {
  margin-bottom: 56rpx;
}

.brand-title {
  font-size: 72rpx;
  font-weight: 700;
  color: #3d2a1f;
  letter-spacing: 2rpx;
  margin-bottom: 16rpx;
}

.brand-subtitle {
  font-size: 28rpx;
  color: #8a6b55;
  letter-spacing: 4rpx;
}

.action-section {
  padding-bottom: 48rpx;
}

.welcome-text {
  font-size: 28rpx;
  color: #8a6b55;
  text-align: center;
  margin-bottom: 36rpx;
}

.login-cta {
  display: flex;
  flex-direction: column;
  align-items: center;
  margin-bottom: 20rpx;
}

.btn-primary {
  width: 100%;
  background: linear-gradient(135deg, #fe6603 0%, #ff8c42 100%);
  border-radius: 999rpx;
  height: 96rpx;
  display: flex;
  justify-content: center;
  align-items: center;
  box-shadow:
    0 20rpx 40rpx rgba(254, 102, 3, 0.26),
    inset 0 2rpx 2rpx rgba(255, 255, 255, 0.25);
  border: none;
  margin-bottom: 0;
  transition: transform 0.25s cubic-bezier(0.16, 1, 0.3, 1),
    box-shadow 0.25s cubic-bezier(0.16, 1, 0.3, 1);
}

.btn-primary-hover {
  transform: scale(0.98);
  box-shadow: 0 12rpx 24rpx rgba(254, 102, 3, 0.2);
}

.btn-content {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: center;
  gap: 20rpx;
  color: #ffffff;
}

.btn-primary__label {
  font-size: 32rpx;
  font-weight: 600;
  letter-spacing: 1rpx;
  line-height: 1.2;
}

.wx-icon-wrap {
  width: 44rpx;
  height: 40rpx;
  flex-shrink: 0;
  position: relative;
  display: flex;
  justify-content: center;
  align-items: center;
}

.wx-bubble {
  position: absolute;
  border-radius: 50%;
  border: 4rpx solid #ffffff;
}

.wx-bubble-lg {
  width: 24rpx;
  height: 18rpx;
  top: 6rpx;
  left: 6rpx;
}

.wx-bubble-sm {
  width: 16rpx;
  height: 12rpx;
  bottom: 6rpx;
  right: 6rpx;
}

.skip-link {
  display: block;
  text-align: center;
  font-size: 26rpx;
  color: #8a6b55;
  padding: 12rpx 0;
  line-height: 1.4;
  transition: opacity 0.2s ease;
}

.skip-link--hover {
  opacity: 0.65;
}

.footer-section {
  padding-bottom: env(safe-area-inset-bottom);
  margin-bottom: 48rpx;
}

.legal-text {
  font-size: 24rpx;
  color: #8a6b55;
  text-align: center;
  line-height: 1.6;
}

.legal-link {
  color: #fe6603;
  display: inline-block;
  padding: 0 4rpx;
}

/* ---------- 低动效 ---------- */
@media (prefers-reduced-motion: reduce) {
  .bg-blob,
  .deco-star {
    animation: none;
  }

  .animate-in-1,
  .animate-in-2,
  .animate-in-3 {
    animation-duration: 0.01ms;
    animation-delay: 0s;
    opacity: 1;
    transform: none;
  }
}

.motion-reduced .bg-blob,
.motion-reduced .deco-star,
.motion-reduced .mascot-slot {
  animation: none;
}

.motion-reduced .mascot-slot--white {
  transform: translateX(-50%);
}

.motion-reduced .animate-in-1,
.motion-reduced .animate-in-2,
.motion-reduced .animate-in-3 {
  animation-duration: 0.01ms;
  animation-delay: 0s;
  opacity: 1;
  transform: none;
}
</style>
