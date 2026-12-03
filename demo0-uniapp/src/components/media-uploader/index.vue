<template>
<view :class="'mu ' + (variant === 'avatar' ? 'mu--avatar' : '') + ' ' + (variant === 'publish' ? 'mu--publish' : '') + ' ' + (variant === 'avatar' && theme === 'quanta' ? 'mu--profile-avatar' : '')">
  <view v-for="(item, index) in slots" :key="(item.id ?? index)" class="mu__cell">
    <image :class="'mu__img ' + (variant === 'avatar' ? 'mu__img--avatar' : '') + ' ' + (variant === 'publish' ? 'mu__img--publish' : '')" :src="(item.displaySrc)" mode="aspectFill" @tap="onPreview" :data-index="(index)" />
    <view v-if="item.status === 'uploading'" class="mu__mask">
      <text class="mu__mask-text">上传中</text>
    </view>
    <view v-else-if="item.status === 'error'" class="mu__mask mu__mask--err" @tap.stop="onRetry" :data-id="(item.id)">
      <text class="mu__mask-text mu__mask-text--err">上传失败，点击重试</text>
    </view>
    <view v-if="variant !== 'avatar'" class="mu__del" @tap.stop="onRemove" :data-id="(item.id)">
      <view class="mu__del-bar mu__del-bar--a" />
      <view class="mu__del-bar mu__del-bar--b" />
    </view>
    <view v-else-if="theme !== 'quanta'" class="mu__del mu__del--avatar" @tap.stop="onRemove" :data-id="(item.id)">
      <view class="mu__del-bar mu__del-bar--a" />
      <view class="mu__del-bar mu__del-bar--b" />
    </view>
    <view v-if="variant === 'avatar' && theme === 'quanta' && canReplace" class="mu__replace-badge" @tap.stop="onReplace" role="button" aria-label="更换头像">
      <view class="mu__add-camera" aria-hidden="true" />
    </view>
  </view>
  <view v-if="canAdd" :class="'mu__add ' + (variant === 'avatar' ? 'mu__add--avatar' : (variant === 'publish' ? 'mu__add--publish' : 'card'))" hover-class="mu__add--hover" @tap="onChoose">
    <view class="mu__add-icon" aria-hidden="true">
      <view v-if="variant !== 'avatar'" class="mu__add-camera" />
      <view v-if="variant !== 'publish'" class="mu__add-icon-line mu__add-icon-line--h" />
      <view v-if="variant !== 'publish'" class="mu__add-icon-line mu__add-icon-line--v" />
    </view>
    <text class="mu__add-text">{{variant === 'avatar' ? '上传头像' : (variant === 'publish' ? '添加图片' : '添加')}}</text>
  </view>
  <button v-if="variant === 'avatar' && theme === 'quanta' && slots.length > 0" size="mini" class="mu__replace" :disabled="(!canReplace)" @tap="onReplace" hover-class="mu__add--hover">更换头像</button>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../runtime/migration';
import definition from './index.controller';

const props = defineProps(migrationProps(definition));
const emit = defineEmits(["statechange","change"]);

const { state, methods } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { slots, canAdd, canReplace, theme, variant, maxCount, disabled, value } = toRefs(state);
const { onPreview, onRetry, onRemove, onReplace, onChoose } = methods;
</script>

<style scoped>
.mu {
  display: flex;
  flex-direction: row;
  flex-wrap: wrap;
  gap: 16rpx;
  padding: 0 0 8rpx;
  box-sizing: border-box;
}

.mu--avatar {
  padding: 0;
  gap: 20rpx;
  align-items: center;
}

.mu__cell {
  position: relative;
  width: calc((100% - 32rpx) / 3);
  padding-bottom: calc((100% - 32rpx) / 3);
  height: 0;
  border-radius: var(--radius-card, 16rpx);
  overflow: hidden;
  background-color: #f0ede7;
}

.mu--avatar .mu__cell {
  width: 160rpx;
  height: 160rpx;
  padding-bottom: 0;
  border-radius: 50%;
  border: 4rpx solid rgba(30, 90, 76, 0.14);
  box-sizing: border-box;
}

.mu__img {
  position: absolute;
  left: 0;
  top: 0;
  width: 100%;
  height: 100%;
}

.mu__img--avatar {
  border-radius: 50%;
}

.mu__mask {
  position: absolute;
  left: 0;
  top: 0;
  right: 0;
  bottom: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 12rpx;
  background-color: rgba(0, 0, 0, 0.3);
}

.mu--avatar .mu__mask {
  border-radius: 50%;
}

.mu__mask--err {
  background-color: rgba(31, 35, 41, 0.55);
}

.mu__mask-text {
  font-size: 22rpx;
  color: #ffffff;
  text-align: center;
  line-height: 1.35;
}

.mu__mask-text--err {
  color: #ffffff;
}

.mu__del {
  position: absolute;
  top: 8rpx;
  right: 8rpx;
  width: 44rpx;
  height: 44rpx;
  border-radius: 50%;
  background-color: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
}

.mu__del--avatar {
  top: 0;
  right: 0;
}

.mu__del-bar {
  position: absolute;
  width: 22rpx;
  height: 3rpx;
  background-color: #ffffff;
  border-radius: 2rpx;
}

.mu__del-bar--a {
  transform: rotate(45deg);
}

.mu__del-bar--b {
  transform: rotate(-45deg);
}

.mu__add {
  position: relative;
  width: calc((100% - 32rpx) / 3);
  padding-bottom: calc((100% - 32rpx) / 3);
  height: 0;
  box-sizing: border-box;
  border: 2rpx dashed var(--color-border, rgba(26, 29, 33, 0.08));
  background-color: var(--color-card-bg, #ffffff);
}

.mu__add--avatar {
  width: 160rpx;
  height: 160rpx;
  padding-bottom: 0;
  border-radius: 50%;
  border: 2rpx dashed rgba(30, 90, 76, 0.22);
  background-color: #f0ede7;
}

.mu__add--hover {
  opacity: 0.85;
}

.mu__add-icon {
  position: absolute;
  left: 50%;
  top: 38%;
  width: 40rpx;
  height: 40rpx;
  margin-left: -20rpx;
  margin-top: -20rpx;
}

.mu--avatar .mu__add-icon {
  top: 50%;
  margin-top: -20rpx;
}

.mu__add-icon-line {
  position: absolute;
  left: 50%;
  top: 50%;
  background-color: var(--color-text-tertiary, #8c939e);
  border-radius: 2rpx;
}

.mu__add-icon-line--h {
  width: 28rpx;
  height: 3rpx;
  margin-left: -14rpx;
  margin-top: -1.5rpx;
}

.mu__add-icon-line--v {
  width: 3rpx;
  height: 28rpx;
  margin-left: -1.5rpx;
  margin-top: -14rpx;
}

.mu__add-camera {
  position: absolute;
  left: 50%;
  top: 50%;
  width: 34rpx;
  height: 26rpx;
  margin-left: -17rpx;
  margin-top: -20rpx;
  border: 3rpx solid var(--color-text-tertiary, #8c939e);
  border-radius: 6rpx;
  box-sizing: border-box;
  opacity: 0.55;
}

.mu__add-camera::before {
  content: '';
  position: absolute;
  left: 50%;
  top: -10rpx;
  width: 14rpx;
  height: 8rpx;
  margin-left: -7rpx;
  border: 3rpx solid var(--color-text-tertiary, #8c939e);
  border-radius: 4rpx 4rpx 0 0;
  border-bottom: 0;
  box-sizing: border-box;
  opacity: 1;
}

.mu__add-text {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 16%;
  text-align: center;
  font-size: 22rpx;
  color: var(--color-text-tertiary, #8c939e);
}

.mu--avatar .mu__add-text {
  bottom: 22rpx;
  font-size: 20rpx;
  color: var(--color-link, #5c6b62);
}

.mu.mu--profile-avatar {
  flex-direction: column;
  align-items: center;
  gap: 16rpx;
  padding: 28rpx 0 8rpx;
}
.mu.mu--profile-avatar .mu__cell,
.mu.mu--profile-avatar .mu__add--avatar {
  width: 248rpx;
  height: 248rpx;
  padding-bottom: 0;
  border: 2rpx solid #edf0f4;
  border-radius: 50%;
}
.mu--profile-avatar .mu__cell { overflow: visible; }
.mu--profile-avatar .mu__add--avatar { background: #fff7f1; border: 2rpx dashed #f3d4bd; }
.mu--profile-avatar .mu__add-text { color: #c94f00; }
.mu--profile-avatar .mu__replace-badge {
  position: absolute;
  right: 0;
  bottom: 0;
  width: 64rpx;
  height: 64rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  border: 4rpx solid #ffffff;
  background: #fff3eb;
  color: #c94f00;
  box-sizing: border-box;
}
.mu--profile-avatar .mu__replace {
  width: auto;
  margin: 0;
  padding: 0 24rpx;
  min-height: 64rpx;
  line-height: 64rpx;
  background: transparent;
  color: #c94f00;
  font-size: 28rpx;
  font-weight: 500;
  border: 0;
}
.mu--profile-avatar .mu__replace::after { border: 0; }
.mu--profile-avatar .mu__replace[disabled] { color: #858c99; }
.mu--profile-avatar .mu__replace-badge .mu__add-camera {
  margin-top: -10rpx;
  border-color: #c94f00;
  opacity: 1;
}
.mu--profile-avatar .mu__replace-badge .mu__add-camera::before { border-color: #c94f00; }
.mu--profile-avatar .mu__replace-badge .mu__add-camera::after {
  content: '';
  position: absolute;
  left: 50%;
  top: 50%;
  width: 10rpx;
  height: 10rpx;
  border: 2rpx solid #c94f00;
  border-radius: 50%;
  transform: translate(-50%, -50%);
  box-sizing: border-box;
}

/* `publish` keeps the uploader compact and warm without changing grid/avatar. */
.mu--publish .mu__cell,
.mu--publish .mu__add {
  width: 142rpx;
  height: 142rpx;
  padding-bottom: 0;
  border-radius: 18rpx;
  box-sizing: border-box;
}

.mu--publish .mu__cell {
  background-color: #f0ede7;
}

.mu--publish .mu__add {
  border: 2rpx solid rgba(218, 137, 83, 0.24);
  background-color: #fff3e8;
}

.mu--publish .mu__mask {
  border-radius: 18rpx;
}

.mu--publish .mu__del {
  top: 8rpx;
  right: 8rpx;
  width: 36rpx;
  height: 36rpx;
}

.mu--publish .mu__del-bar {
  width: 18rpx;
}

.mu--publish .mu__add-icon {
  top: 42%;
}

.mu--publish .mu__add-icon-line {
  display: none;
}

.mu--publish .mu__add-camera {
  width: 42rpx;
  height: 30rpx;
  margin-left: -21rpx;
  margin-top: -15rpx;
  border-color: #df7747;
  border-radius: 8rpx;
  opacity: 1;
}

.mu--publish .mu__add-camera::before {
  border-color: #df7747;
}

.mu--publish .mu__add-camera::after {
  content: '';
  position: absolute;
  left: 50%;
  top: 50%;
  width: 10rpx;
  height: 10rpx;
  margin-left: -5rpx;
  margin-top: -5rpx;
  border: 3rpx solid #df7747;
  border-radius: 50%;
  box-sizing: border-box;
}

.mu--publish .mu__add-text {
  bottom: 18rpx;
  font-size: 22rpx;
  color: #c86a3e;
}
</style>
