<template>
<view :class="'state state--' + (type) + ' ' + (type !== 'empty' && type !== 'finished' ? 'state--error' : '')">
  <view class="state__icon-wrap" aria-hidden="true">
    <image v-if="type !== 'empty' && type !== 'finished'" class="state__error-art" src="/static/components/state-block/assets/network-quanta.svg" mode="aspectFit" />
    <view v-else :class="'state__gfx state__gfx--' + (graphic)">
      <view v-if="graphic === 'follow'" class="state__gfx-plus" />
    </view>
  </view>
  <text class="state__title">{{title}}</text>
  <text v-if="description" class="state__desc">{{description}}</text>
  <button v-if="showAction" class="state__btn" size="mini" hover-class="state__btn-hover" @tap="onActionTap">
    {{actionText}}
  </button>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../runtime/migration';
import definition from './index.controller';

const props = defineProps(migrationProps(definition));
const emit = defineEmits(["action"]);

const { state, methods } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { showAction, graphic, type, variant, title, description, actionText } = toRefs(state);
const { onActionTap } = methods;
</script>

<style scoped>
.state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 48rpx 32rpx 56rpx;
  text-align: center;
}

.state__icon-wrap {
  width: 120rpx;
  height: 96rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 28rpx;
}

.state__gfx {
  position: relative;
  box-sizing: border-box;
}

.state__gfx--default {
  width: 96rpx;
  height: 96rpx;
  border-radius: 50%;
  background: linear-gradient(
    135deg,
    var(--color-chip-neutral-bg, #f0ede7) 0%,
    var(--color-brand-light, #e8f2ef) 100%
  );
  box-shadow: inset 0 4rpx 12rpx rgba(255, 255, 255, 0.6), 0 8rpx 24rpx rgba(30, 90, 76, 0.06);
}

.state__gfx--bulletin {
  width: 72rpx;
  height: 56rpx;
  border: 3rpx solid rgba(30, 90, 76, 0.25);
  border-radius: 12rpx;
  background: var(--color-card-bg, #ffffff);
  box-shadow: 0 8rpx 20rpx rgba(30, 90, 76, 0.06);
}

.state__gfx--bulletin::before,
.state__gfx--bulletin::after {
  content: '';
  position: absolute;
  left: 12rpx;
  right: 12rpx;
  height: 3rpx;
  border-radius: 2rpx;
  background: rgba(30, 90, 76, 0.22);
}

.state__gfx--bulletin::before {
  top: 14rpx;
}

.state__gfx--bulletin::after {
  top: 26rpx;
  right: 24rpx;
}

.state__gfx--envelope {
  width: 80rpx;
  height: 52rpx;
  margin-top: 12rpx;
  border: 3rpx solid rgba(30, 90, 76, 0.25);
  border-radius: 8rpx;
  background: var(--color-chip-neutral-bg, #f0ede7);
  box-shadow: 0 6rpx 16rpx rgba(30, 90, 76, 0.05);
}

.state__gfx--envelope::before {
  content: '';
  position: absolute;
  left: -3rpx;
  right: -3rpx;
  top: -22rpx;
  height: 22rpx;
  background: rgba(30, 90, 76, 0.28);
  clip-path: polygon(0% 100%, 50% 0%, 100% 100%);
  border-radius: 0;
}

.state__gfx--envelope::after {
  content: '';
  position: absolute;
  left: 8rpx;
  right: 8rpx;
  top: 10rpx;
  height: 3rpx;
  background: rgba(30, 90, 76, 0.18);
  transform: rotate(-8deg);
  border-radius: 2rpx;
}

.state__gfx--list {
  width: 72rpx;
  height: 64rpx;
  border: 3rpx solid rgba(30, 90, 76, 0.28);
  border-radius: 10rpx;
  background: var(--color-card-bg, #ffffff);
}

.state__gfx--list::before,
.state__gfx--list::after {
  content: '';
  position: absolute;
  left: 14rpx;
  right: 14rpx;
  height: 3rpx;
  border-radius: 2rpx;
  background: rgba(30, 90, 76, 0.2);
}

.state__gfx--list::before {
  top: 16rpx;
  box-shadow: 0 14rpx 0 rgba(30, 90, 76, 0.14);
}

.state__gfx--list::after {
  top: 44rpx;
  right: 22rpx;
}

.state__gfx--network {
  width: 72rpx;
  height: 72rpx;
  border-radius: 50%;
  border: 3rpx solid rgba(196, 61, 61, 0.35);
  background: linear-gradient(145deg, rgba(196, 61, 61, 0.12) 0%, rgba(196, 61, 61, 0.05) 100%);
}

.state__gfx--network::before {
  content: '';
  position: absolute;
  left: 50%;
  top: 16rpx;
  width: 28rpx;
  height: 14rpx;
  margin-left: -14rpx;
  border: 3rpx solid rgba(196, 61, 61, 0.55);
  border-radius: 50% 50% 0 0;
  border-bottom: 0;
  box-sizing: border-box;
}

.state__gfx--network::after {
  content: '';
  position: absolute;
  left: 50%;
  top: 50%;
  width: 36rpx;
  height: 3rpx;
  margin-left: -18rpx;
  margin-top: 4rpx;
  background: rgba(196, 61, 61, 0.55);
  transform: rotate(-42deg);
  border-radius: 2rpx;
}

.state__gfx--follow {
  width: 96rpx;
  height: 56rpx;
}

.state__gfx--follow::before,
.state__gfx--follow::after {
  content: '';
  position: absolute;
  top: 8rpx;
  width: 40rpx;
  height: 40rpx;
  border-radius: 50%;
  border: 3rpx solid rgba(30, 90, 76, 0.32);
  background: var(--color-chip-neutral-bg, #f0ede7);
  box-sizing: border-box;
}

.state__gfx--follow::before {
  left: 4rpx;
}

.state__gfx--follow::after {
  right: 4rpx;
  background: var(--color-accent-warm-light, #fdf6ec);
}

.state__gfx-plus {
  position: absolute;
  left: 50%;
  bottom: -4rpx;
  width: 22rpx;
  height: 22rpx;
  margin-left: -11rpx;
  border-radius: 50%;
  background: var(--color-brand, #1e5a4c);
  z-index: 1;
}

.state__gfx-plus::before,
.state__gfx-plus::after {
  content: '';
  position: absolute;
  left: 50%;
  top: 50%;
  background: #ffffff;
  border-radius: 1rpx;
  transform: translate(-50%, -50%);
}

.state__gfx-plus::before {
  width: 10rpx;
  height: 2rpx;
}

.state__gfx-plus::after {
  width: 2rpx;
  height: 10rpx;
}

/* 搜索无结果：放大镜 */
.state__gfx--search {
  width: 72rpx;
  height: 72rpx;
  border: 3rpx solid rgba(30, 90, 76, 0.3);
  border-radius: 50%;
  box-sizing: border-box;
}

.state__gfx--search::after {
  content: '';
  position: absolute;
  right: -6rpx;
  bottom: 4rpx;
  width: 22rpx;
  height: 3rpx;
  background: rgba(30, 90, 76, 0.38);
  transform: rotate(45deg);
  border-radius: 2rpx;
}

/* 空收藏：书签 */
.state__gfx--collect {
  width: 56rpx;
  height: 72rpx;
  border: 3rpx solid rgba(30, 90, 76, 0.32);
  border-radius: 6rpx 6rpx 4rpx 4rpx;
  background: var(--color-chip-neutral-bg, #f0ede7);
  box-sizing: border-box;
}

.state__gfx--collect::before {
  content: '';
  position: absolute;
  left: 50%;
  bottom: 10rpx;
  width: 28rpx;
  height: 18rpx;
  margin-left: -14rpx;
  background: rgba(30, 90, 76, 0.22);
  clip-path: polygon(0% 0%, 100% 0%, 50% 100%);
}

/* 空消息：对话气泡 */
.state__gfx--message {
  width: 76rpx;
  height: 52rpx;
  border: 3rpx solid rgba(30, 90, 76, 0.32);
  border-radius: 12rpx;
  background: var(--color-card-bg, #ffffff);
  box-sizing: border-box;
}

.state__gfx--message::before {
  content: '';
  position: absolute;
  left: 14rpx;
  top: 16rpx;
  width: 28rpx;
  height: 3rpx;
  border-radius: 2rpx;
  background: rgba(30, 90, 76, 0.2);
  box-shadow: 0 12rpx 0 rgba(30, 90, 76, 0.14);
}

.state__gfx--message::after {
  content: '';
  position: absolute;
  left: 18rpx;
  bottom: -10rpx;
  width: 0;
  height: 0;
  border-left: 10rpx solid transparent;
  border-right: 6rpx solid transparent;
  border-top: 12rpx solid rgba(30, 90, 76, 0.32);
}

.state__title {
  font-size: 30rpx;
  font-weight: 500;
  color: var(--color-text-primary, #1a1d21);
  margin-bottom: 12rpx;
}

.state__desc {
  font-size: 26rpx;
  color: var(--color-text-secondary, #5c6370);
  line-height: 1.5;
  max-width: 560rpx;
  margin-top: 8rpx;
}

.state__btn {
  margin-top: 28rpx;
  padding: 0 40rpx;
  height: 64rpx;
  line-height: 64rpx;
  border-radius: 999rpx;
  font-size: 26rpx;
  color: var(--color-brand, #1e5a4c);
  border: 2rpx dashed var(--color-text-tertiary, #6b7280);
  background-color: var(--color-card-bg, #ffffff);
}

.state__btn-hover {
  opacity: 0.85;
}

/* 错误态统一使用 Quanta 暖色插图和恢复操作，空态/完成态保留上面的原有图形。 */
.state--error .state__icon-wrap {
  width: 168rpx;
  height: 140rpx;
  margin-bottom: 20rpx;
}

.state__error-art {
  display: block;
  width: 168rpx;
  height: 140rpx;
}

.state--error .state__title {
  color: #20243a;
  font-weight: 600;
}

.state--error .state__desc {
  color: #747b8a;
}

.state--error .state__btn {
  min-width: 188rpx;
  height: 76rpx;
  margin-top: 28rpx;
  padding: 0 36rpx;
  border: 1rpx solid #f5d8c2;
  border-radius: 40rpx;
  background: #fff0e4;
  color: #b95319;
  font-size: 27rpx;
  font-weight: 500;
  line-height: 76rpx;
  box-sizing: border-box;
}

.state--error .state__btn::after {
  border: 0;
}
</style>
