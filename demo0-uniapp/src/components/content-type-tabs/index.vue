<template>
<view :class="'tabs tabs--' + (theme)">
  <view v-for="(item, index) in tabs" :key="(item.key ?? index)" :class="'tab ' + (activeFilter === item.key ? 'tab--active' : '')" hover-class="tab--hover" hover-stay-time="100" :data-key="(item.key)" @tap="onTabTap">
    <text class="tab__text">{{item.label}}</text>
    <view v-if="activeFilter === item.key" class="tab__underline" />
  </view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../runtime/migration';
import definition from './index.controller';

const props = defineProps(migrationProps(definition));
const emit = defineEmits(["change"]);

const { state, methods } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { activeFilter, tabs, theme, value } = toRefs(state);
const { onTabTap } = methods;
</script>

<style scoped>
.tabs {
  display: flex;
  flex-direction: row;
  align-items: stretch;
  gap: 32rpx;
  padding: 0 8rpx 16rpx;
  border-bottom: 1rpx solid var(--color-divider, rgba(26, 29, 33, 0.06));
}

.tab {
  position: relative;
  padding: 12rpx 0 20rpx;
}

.tab--hover {
  opacity: 0.85;
}

.tab__text {
  font-size: 30rpx;
  color: var(--color-text-secondary, #5c6370);
  font-weight: 400;
}

.tab--active .tab__text {
  color: var(--color-brand, #1e5a4c);
  font-weight: 600;
}

.tab__underline {
  position: absolute;
  left: 50%;
  bottom: 0;
  width: 48rpx;
  height: 6rpx;
  margin-left: -24rpx;
  border-radius: 3rpx;
  background-color: var(--color-brand, #1e5a4c);
}

.tabs--quanta { min-height: 91rpx; padding: 0; border: 0; gap: 51rpx; }
.tabs--quanta .tab { min-width: 61rpx; display: flex; align-items: center; padding: 0; }
.tabs--quanta .tab__text { font-size: 27rpx; color: #747b8a; }
.tabs--quanta .tab--active .tab__text { color: #c94f00; }
.tabs--quanta .tab__underline { width: 44rpx; margin-left: -22rpx; bottom: 10rpx; background: #ff6700; }
</style>
