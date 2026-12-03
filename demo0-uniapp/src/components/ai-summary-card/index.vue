<template>
  <view :class="'asc asc--' + theme + ' card'" @tap="openDetail">
    <view class="asc__head">
      <view class="asc__badge-wrap">
        <image v-if="theme === 'quanta'" class="asc__icon" src="/static/images/quanta-search/ai-spark.svg" mode="aspectFit" aria-hidden="true" />
        <text class="asc__badge">AI 总结</text>
      </view>
      <text v-if="!loading && sourceCount > 0" class="asc__meta">参考 {{sourceCount}} 条内容</text>
    </view>
    <view v-if="loading" class="asc__skel">
      <view class="asc__skel-line asc__skel-line--long" />
      <view class="asc__skel-line asc__skel-line--mid" />
      <view class="asc__skel-line asc__skel-line--short" />
    </view>
    <template v-else-if="summary">
      <text v-if="theme === 'quanta'" class="asc__summary asc__summary--quanta" user-select>{{previewText}}</text>
      <text v-else class="asc__summary">{{summary}}</text>
      <view class="asc__foot">
        <text class="asc__link">查看完整总结</text>
        <view v-if="theme === 'quanta'" class="asc__chevron" aria-hidden="true" />
      </view>
    </template>
    <view v-else-if="errorMessage || errorType" class="asc__hint">
      <text class="asc__hint-text">{{errorMessage || 'AI 总结暂不可用'}}</text>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { getAiSummaryPreview } from '../../utils/ai-summary-text';

const props = withDefaults(defineProps<{
  summary?: string;
  sourceCount?: number;
  loading?: boolean;
  errorType?: string;
  errorMessage?: string;
  theme?: string;
}>(), { summary: '', sourceCount: 0, loading: false, errorType: '', errorMessage: '', theme: 'default' });

const emit = defineEmits<{ (event: 'opendetail'): void }>();
const previewText = computed(() => getAiSummaryPreview(props.summary.trim()));

function openDetail() {
  if (!props.loading && props.summary.trim()) emit('opendetail');
}
</script>

<style>
.asc.card {
  background-color: var(--color-card-bg, #ffffff);
  border-color: var(--color-border, rgba(26, 29, 33, 0.08));
  border-left: 4rpx solid var(--color-accent-warm, #b45309);
  box-shadow: none;
}

.asc {
  padding: 24rpx;
  box-sizing: border-box;
}

.asc__head {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  margin-bottom: 16rpx;
}

.asc__badge-wrap {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 12rpx;
  min-width: 0;
}

.asc__icon {
  width: 46rpx;
  height: 46rpx;
  flex-shrink: 0;
  padding: 8rpx;
  border-radius: 14rpx;
  background-color: #fff0e2;
  box-sizing: border-box;
}

.asc__badge {
  font-size: 28rpx;
  font-weight: 600;
  color: var(--color-text-secondary, #5c6370);
}

.asc__meta {
  font-size: 24rpx;
  color: var(--color-text-tertiary, #8c939e);
  flex-shrink: 0;
}

.asc__skel {
  display: flex;
  flex-direction: column;
  gap: 16rpx;
  padding: 8rpx 0 4rpx;
}

.asc__skel-line {
  height: 28rpx;
  border-radius: 8rpx;
  background: linear-gradient(
    90deg,
    #ebe6de 0%,
    #f0ede7 45%,
    #ebe6de 100%
  );
}

.asc__skel-line--long {
  width: 100%;
}

.asc__skel-line--mid {
  width: 86%;
}

.asc__skel-line--short {
  width: 62%;
}

.asc__summary {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 5;
  overflow: hidden;
  font-size: 28rpx;
  line-height: 1.55;
  color: var(--color-text-primary, #1a1d21);
  word-break: break-word;
}

.asc--quanta.card {
  padding: 30rpx 30rpx 19rpx;
  border: 1rpx solid #ffead9;
  border-radius: 25rpx;
  background: linear-gradient(130deg, #fff8f2, #ffffff 82%);
  box-shadow: 0 3rpx 14rpx rgba(44, 53, 72, 0.04);
}

.asc--quanta .asc__head {
  margin-bottom: 19rpx;
  gap: 23rpx;
}

.asc--quanta .asc__badge {
  color: #20243a;
  font-size: 27rpx;
}

.asc--quanta .asc__meta {
  color: #858c99;
  font-size: 19rpx;
}

.asc--quanta .asc__summary--quanta {
  -webkit-line-clamp: 3;
  color: #636b7c;
  font-size: 25rpx;
  line-height: 1.8;
  white-space: pre-line;
}

.asc--quanta .asc__link {
  color: #c94f00;
  font-size: 23rpx;
}

.asc--quanta .asc__foot {
  display: flex;
  align-items: center;
  min-height: 68rpx;
  margin-top: 6rpx;
  gap: 10rpx;
}

.asc--quanta .asc__chevron {
  width: 12rpx;
  height: 12rpx;
  border-top: 3rpx solid #c94f00;
  border-right: 3rpx solid #c94f00;
  transform: rotate(45deg);
}

.asc__foot {
  margin-top: 16rpx;
}

.asc__link {
  font-size: 26rpx;
  color: var(--color-link, #5c6b62);
}

.asc__hint {
  padding: 8rpx 0 4rpx;
}

.asc__hint-text {
  font-size: 26rpx;
  line-height: 1.5;
  color: var(--color-text-secondary, #5c6370);
}
</style>
