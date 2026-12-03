<template>
<view v-if="show" :class="'auth-modal ' + (panelIn ? 'auth-modal--in' : '')" @touchmove.stop="noop" aria-modal="true" role="dialog" :aria-label="(title)">
  <view class="auth-modal__mask" hover-class="auth-modal__mask--hover" hover-stay-time="100" @tap="onMaskTap" aria-hidden="true" />
  <view class="auth-modal__panel">
    <view class="auth-modal__icon" aria-hidden="true">
      <view class="auth-modal__shield" />
    </view>
    <text class="auth-modal__title">{{title}}</text>
    <text class="auth-modal__desc">{{description}}</text>
    <text v-if="reason" class="auth-modal__reason">{{reason}}</text>

    <button class="auth-modal__btn auth-modal__btn--primary" hover-class="auth-modal__btn--hover" @tap="onConfirmTap">
      去实名认证
    </button>
    <view class="auth-modal__btn auth-modal__btn--ghost" hover-class="auth-modal__btn--hover" hover-stay-time="100" @tap="onCancelTap">
      <text>稍后再说</text>
    </view>
  </view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../runtime/migration';
import definition from './index.controller';

const props = defineProps(migrationProps(definition));
const emit = defineEmits(["cancel","confirm"]);

const { state, methods } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { show, panelIn, title, description, reason } = toRefs(state);
const { noop, onMaskTap, onConfirmTap, onCancelTap } = methods;
</script>

<style scoped>
.auth-modal {
  position: fixed;
  inset: 0;
  z-index: 10060;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 48rpx;
  box-sizing: border-box;
  pointer-events: none;
}

.auth-modal--in {
  pointer-events: auto;
}

.auth-modal__mask {
  position: absolute;
  inset: 0;
  background: rgba(26, 29, 33, 0.46);
  opacity: 0;
  transition: opacity var(--duration-normal, 220ms) var(--ease-standard, ease);
}

.auth-modal--in .auth-modal__mask {
  opacity: 1;
}

.auth-modal__mask--hover {
  opacity: 0.92;
}

.auth-modal__panel {
  position: relative;
  z-index: 1;
  width: 100%;
  max-width: 600rpx;
  padding: 48rpx 40rpx 36rpx;
  border-radius: 28rpx;
  background: var(--color-card-bg, #ffffff);
  box-shadow: 0 16rpx 48rpx rgba(26, 29, 33, 0.14);
  display: flex;
  flex-direction: column;
  align-items: center;
  box-sizing: border-box;
  transform: scale(0.94);
  opacity: 0;
  transition:
    transform var(--duration-normal, 220ms) var(--ease-standard, cubic-bezier(0.4, 0, 0.2, 1)),
    opacity var(--duration-normal, 220ms) var(--ease-standard, ease);
}

.auth-modal--in .auth-modal__panel {
  transform: scale(1);
  opacity: 1;
}

.auth-modal__icon {
  width: 96rpx;
  height: 96rpx;
  border-radius: 24rpx;
  background: var(--color-brand-light, #e8f2ef);
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 24rpx;
}

.auth-modal__shield {
  width: 40rpx;
  height: 48rpx;
  border: 3rpx solid var(--color-brand, #1e5a4c);
  border-radius: 8rpx 8rpx 12rpx 12rpx;
  position: relative;
  box-sizing: border-box;
}

.auth-modal__shield::before {
  content: '';
  position: absolute;
  left: 50%;
  top: 14rpx;
  width: 10rpx;
  height: 16rpx;
  margin-left: -5rpx;
  border-right: 3rpx solid var(--color-brand, #1e5a4c);
  border-bottom: 3rpx solid var(--color-brand, #1e5a4c);
  transform: rotate(45deg);
}

.auth-modal__title {
  font-size: var(--font-title, 34rpx);
  font-weight: 600;
  color: var(--color-text-primary, #1a1d21);
  text-align: center;
  margin-bottom: 12rpx;
}

.auth-modal__desc {
  font-size: var(--font-caption, 24rpx);
  color: var(--color-text-secondary, #5c6370);
  line-height: 1.6;
  text-align: center;
}

.auth-modal__reason {
  margin-top: 12rpx;
  font-size: 22rpx;
  color: var(--color-text-tertiary, #8c939e);
  text-align: center;
}

.auth-modal__btn {
  width: 100%;
  margin-top: 32rpx;
  transition: opacity var(--duration-fast, 150ms) var(--ease-standard, ease);
}

.auth-modal__btn--primary {
  height: 88rpx;
  margin-left: 0;
  margin-right: 0;
  padding: 0;
  border: none;
  border-radius: var(--radius-button, 999rpx);
  background: var(--color-brand, #1e5a4c);
  color: #ffffff;
  font-size: 30rpx;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
}

.auth-modal__btn--primary::after {
  border: none;
}

.auth-modal__btn--ghost {
  height: 72rpx;
  display: flex;
  align-items: center;
  justify-content: center;
}

.auth-modal__btn--ghost text {
  font-size: var(--font-caption, 24rpx);
  color: var(--color-text-tertiary, #8c939e);
}

.auth-modal__btn--hover {
  opacity: 0.86;
}

@media (prefers-reduced-motion: reduce) {
  .auth-modal__mask,
  .auth-modal__panel {
    transition-duration: 0.01ms !important;
  }
}

.motion-reduced .auth-modal__mask,
.motion-reduced .auth-modal__panel {
  transition-duration: 0.01ms !important;
}
</style>
