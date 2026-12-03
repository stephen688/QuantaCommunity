<template>
<view :class="'sib sib--' + (theme) + ' ' + (readonly ? 'sib--readonly' : '')">
  <view :class="'sib__search card ' + (focused ? 'sib__search--focus' : '') + ' ' + (readonly ? 'sib__search--readonly' : '')" hover-class="sib__search--hover" @tap="onSearchTap">
    <view class="sib__icon" aria-hidden="true" />
    <template v-if="readonly">
      <text v-if="innerValue" class="sib__readonly-value">{{innerValue}}</text>
      <text v-else class="sib__readonly-value sib__readonly-value--placeholder">{{placeholder}}</text>
    </template>
    <input v-else class="sib__input" type="text" :value="(innerValue)" :placeholder="(placeholder)" placeholder-class="sib__ph" confirm-type="search" :focus="(focus)" :disabled="(disabled)" @input="onInput" @confirm="onConfirm" @focus="onFocus" @blur="onBlur" />
    <view v-if="!readonly && innerValue" class="sib__clear" hover-class="sib__clear--hover" @tap="onClear">
      <text class="sib__clear-x">×</text>
    </view>
  </view>
  <view v-if="showCancel" class="sib__cancel" hover-class="sib__cancel--hover" @tap="onAction">
    <text class="sib__cancel-text">{{actionText}}</text>
  </view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../runtime/migration';
import definition from './index.controller';

const props = defineProps(migrationProps(definition));
const emit = defineEmits(["edit","input","confirm","clear","cancel"]);

const { state, methods } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { innerValue, focused, actionText, value, placeholder, focus, disabled, showCancel, theme, submitOnAction, readonly, actionLabel } = toRefs(state);
const { onSearchTap, onInput, onConfirm, onFocus, onBlur, onClear, onAction } = methods;
</script>

<style scoped>
.sib {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 12rpx;
  padding: 12rpx 24rpx 10rpx;
  box-sizing: border-box;
}

.sib__search {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 14rpx;
  padding: 12rpx 22rpx;
  border-radius: 999rpx;
  border: 2rpx solid transparent;
  box-shadow: 0 2rpx 12rpx rgba(31, 35, 41, 0.06);
  transition: border-color var(--duration-fast, 150ms) var(--ease-standard, ease),
    box-shadow var(--duration-fast, 150ms) var(--ease-standard, ease);
}

.sib__search--focus {
  border-color: rgba(30, 90, 76, 0.45);
  box-shadow: 0 4rpx 20rpx rgba(30, 90, 76, 0.12);
}

.sib--readonly .sib__search--hover {
  opacity: 0.88;
}

.sib__icon {
  width: 30rpx;
  height: 30rpx;
  flex-shrink: 0;
  border-radius: 50%;
  border: 3rpx solid var(--color-text-tertiary, #8f959e);
  box-sizing: border-box;
  position: relative;
  opacity: 0.75;
}

.sib__icon::after {
  content: '';
  position: absolute;
  right: -8rpx;
  bottom: -8rpx;
  width: 12rpx;
  height: 3rpx;
  background-color: var(--color-text-tertiary, #8f959e);
  border-radius: 2rpx;
  transform: rotate(45deg);
  transform-origin: right bottom;
}

.sib__input {
  flex: 1;
  min-width: 0;
  height: 48rpx;
  line-height: 48rpx;
  font-size: 28rpx;
  color: var(--color-text-primary, #1f2329);
}

.sib__readonly-value {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--color-text-primary, #1f2329);
  font-size: 28rpx;
  line-height: 48rpx;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sib__readonly-value--placeholder {
  color: var(--color-text-tertiary, #8f959e);
  font-size: 26rpx;
}

.sib__ph {
  color: var(--color-text-tertiary, #8f959e);
  font-size: 26rpx;
}

.sib__clear {
  flex-shrink: 0;
  width: 44rpx;
  height: 44rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background-color: rgba(31, 35, 41, 0.06);
}

.sib__clear--hover {
  opacity: 0.88;
}

.sib__clear-x {
  font-size: 34rpx;
  line-height: 1;
  color: var(--color-text-secondary, #646a73);
  font-weight: 500;
  margin-top: -4rpx;
}

.sib__cancel {
  flex-shrink: 0;
  padding: 12rpx 4rpx 12rpx 10rpx;
}

.sib__cancel--hover {
  opacity: 0.88;
}

.sib__cancel-text {
  font-size: 28rpx;
  color: var(--color-link, #5c6b62);
  font-weight: 500;
}

/* The search page opts in to the apricot Quanta treatment; default callers keep the rules above. */
.sib--quanta .sib__search {
  background-color: #fffaf4;
  border-color: rgba(180, 83, 9, 0.08);
  box-shadow: 0 4rpx 18rpx rgba(180, 83, 9, 0.06);
}

.sib--quanta .sib__search--focus {
  border-color: rgba(180, 83, 9, 0.34);
  box-shadow: 0 4rpx 20rpx rgba(180, 83, 9, 0.12);
}

.sib--quanta .sib__search--readonly {
  background-color: #fffaf4;
  border-color: #ffffff;
  box-shadow: 0 3rpx 14rpx rgba(44, 53, 72, 0.04);
}

.sib--quanta .sib__cancel-text {
  color: #b45309;
}

.sib--quanta.sib--readonly .sib__cancel-text {
  color: #c94f00;
  font-size: 27rpx;
  font-weight: 400;
}

.sib--quanta.sib--readonly { padding: 23rpx 30rpx 15rpx; gap: 23rpx; }
.sib--quanta.sib--readonly .sib__search { height: 84rpx; padding: 0 28rpx; gap: 21rpx; box-shadow: none; }
.sib--quanta.sib--readonly .sib__readonly-value { font-size: 27rpx; line-height: 1.5; }
.sib--quanta.sib--readonly .sib__cancel { padding: 0; min-width: 76rpx; height: 84rpx; display: flex; align-items: center; justify-content: center; }
</style>
