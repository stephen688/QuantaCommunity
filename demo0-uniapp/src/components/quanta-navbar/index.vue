<template>
<view :class="'qnb ' + (variant === 'brand' ? 'qnb--brand' : '')" :style="'height: ' + (totalHeight) + 'px; padding-top: ' + (statusBarHeight) + 'px;'">
  <view class="qnb__content" :style="'height: ' + (navBarHeight) + 'px;'">
    <view v-if="variant === 'brand'" class="qnb__brand" :style="'max-width: ' + (navContentWidth) + 'px;'">
      <image class="qnb__logo" src="/static/images/quanta-mark-ref.png" mode="aspectFill" aria-hidden="true" />
      <text class="qnb__brand-name">{{title}}</text>
    </view>
    <template v-else>
    <view class="qnb__back" hover-class="qnb__back--hover" @tap="onBack" role="button" aria-label="返回">
      <view class="qnb__back-icon" aria-hidden="true" />
    </view>
    <text class="qnb__title">{{title}}</text>
    </template>
  </view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../runtime/migration';
import definition from './index.controller';

const props = defineProps(migrationProps(definition));
const emit = defineEmits(["metrics","back"]);

const { state, methods } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { statusBarHeight, navBarHeight, totalHeight, navContentWidth, variant, title } = toRefs(state);
const { onBack } = methods;
</script>

<style scoped>
.qnb {
  position: relative;
  z-index: 20;
  width: 100%;
  box-sizing: border-box;
  background: rgba(255, 248, 243, 0.56);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
}

.qnb__content {
  position: relative;
  display: flex;
  flex-direction: row;
  align-items: center;
  padding: 0 24rpx;
  box-sizing: border-box;
}

.qnb__back {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  width: 72rpx;
  height: 100%;
}

.qnb--brand .qnb__content {
  padding: 0 32rpx;
}

.qnb__brand {
  display: flex;
  align-items: center;
  gap: 14rpx;
  min-width: 0;
}

.qnb__logo {
  width: 58rpx;
  height: 58rpx;
  border-radius: 16rpx;
  flex-shrink: 0;
  background: #171717;
}

.qnb__brand-name {
  overflow: hidden;
  color: #20243a;
  font-size: 36rpx;
  line-height: 1.2;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.qnb__back--hover {
  opacity: 0.72;
}

.qnb__back-icon {
  width: 20rpx;
  height: 20rpx;
  border-left: 4rpx solid #20243a;
  border-bottom: 4rpx solid #20243a;
  box-sizing: border-box;
  transform: rotate(45deg);
}

.qnb__title {
  position: absolute;
  left: 50%;
  top: 50%;
  max-width: 60%;
  overflow: hidden;
  color: #20243a;
  font-size: 34rpx;
  line-height: 1.3;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
  transform: translate(-50%, -50%);
}
</style>
