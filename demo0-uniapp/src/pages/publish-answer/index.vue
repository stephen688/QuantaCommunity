<template>
<view class="pa qa-page" :style="'--qa-nav-total: ' + (navBarTotal) + 'px;'">
  <view class="qa-navbar">
    <QuantaNavbar title="发布回答" @metrics="onNavMetrics" @back="onBack" />
  </view>
  <view :style="'height: ' + (navBarTotal) + 'px;'" />
  <view class="pa__body">
  <view v-if="invalid" class="pa__pad">
    <StateBlock type="invalidData" title="参数无效" description="缺少问题编号" actionText="返回" @action="onInvalidBack" />
  </view>

  <template v-else>
    <view v-if="loadingSummary" class="pa__hint">加载问题信息…</view>

    <template v-if="!loadingSummary">
      <view class="pa__summary card">
        <view class="pa__question-icon" aria-hidden="true">?</view>
        <view class="pa__summary-main">
        <text class="pa__summary-label">正在回答</text>
        <text v-if="questionTitle" class="pa__summary-title" user-select>{{questionTitle}}</text>
        <text v-else class="pa__summary-title pa__summary-title--muted">问题 #{{questionId}}</text>
        <text v-if="questionMeta" class="pa__summary-meta">{{questionMeta}}</text>
        <view v-if="summaryError" class="pa__err-row" @tap.stop="onRetrySummary">
          <text class="pa__err-text">{{summaryError}}</text>
          <text class="pa__err-link"> · 点击重试</text>
        </view>
        <view v-if="pendingSubmissionMessage" class="pa__err-row">
          <text class="pa__err-text">{{pendingSubmissionMessage}}</text>
        </view>
        </view>
      </view>

      <view class="pa__editor card">
        <text class="pa__editor-label">你的回答</text>
        <textarea class="pa__input" :value="(body)" placeholder="写下你的回答…" placeholder-class="pa__placeholder" :maxlength="(maxLen)" :disabled="(submitting)" :show-confirm-bar="(false)" :adjust-position="(true)" :cursor-spacing="(120)" @input="onBodyInput" @keyboardheightchange="onKeyboardHeightChange" @blur="onInputBlur" />
        <view class="pa__editor-foot">
          <text :class="'pa__count ' + (countWarning ? 'pa__count--warning' : '')">{{body.length}} / {{maxLen}}</text>
        </view>
      </view>
      <view :class="'pa__submit-bar ' + (keyboardInset > 0 ? 'pa__submit-bar--keyboard' : '')" :style="'bottom: ' + (keyboardInset) + 'px;'">
          <button size="mini" :class="'pa__submit ' + (submitDisabled && !submitting ? 'pa__submit--disabled' : '') + ' ' + (submitting ? 'pa__submit--busy' : '')" hover-class="pa__submit--hover" :loading="(submitting)" :disabled="(submitDisabled)" @tap="onSubmit">
            {{submitting ? '提交中…' : '发布'}}
          </button>
      </view>
    </template>
  </template>
  </view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import StateBlock from '../../components/state-block/index.vue';
import QuantaNavbar from '../../components/quanta-navbar/index.vue';

const { state, methods } = useMigrationPage(definition);
const { navBarTotal, keyboardInset, invalid, questionId, questionTitle, questionMeta, body, submitting, loadingSummary, summaryError, maxLen, submitDisabled, countWarning, pendingSubmissionMessage } = toRefs(state);
const { onNavMetrics, onBack, onInvalidBack, onRetrySummary, onBodyInput, onKeyboardHeightChange, onInputBlur, onSubmit } = methods;
</script>

<style>
@import '../../styles/professional-qa-shared.css';

page { background: #f6f7f9; }
.pa__body { padding: 28rpx 28rpx calc(180rpx + env(safe-area-inset-bottom)); box-sizing: border-box; }
.pa__pad { padding: 48rpx 0; }
.pa__hint { padding: 48rpx 0; text-align: center; font-size: 28rpx; color: #9097a5; }
.pa__summary { display: flex; align-items: flex-start; gap: 24rpx; margin-bottom: 24rpx; }
.pa__question-icon { flex-shrink: 0; display: flex; align-items: center; justify-content: center; width: 76rpx; height: 76rpx; border-radius: 50%; background: #fff3eb; color: #c94f00; font-size: 42rpx; font-weight: 500; }
.pa__summary-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 12rpx; }
.pa__summary-label { color: #c94f00; font-size: 25rpx; line-height: 1.4; }
.pa__summary-title { font-size: 34rpx; line-height: 1.5; font-weight: 600; word-break: break-word; }
.pa__summary-title--muted { font-weight: 500; color: #9097a5; }
.pa__summary-meta { color: #9097a5; font-size: 24rpx; line-height: 1.5; }
.pa__err-row { font-size: 24rpx; line-height: 1.6; word-break: break-word; }
.pa__err-text { color: #bd554e; }
.pa__err-link { color: #c94f00; }
.pa__editor { display: flex; flex-direction: column; gap: 24rpx; }
.pa__editor-label { color: #20243a; font-size: 32rpx; font-weight: 600; line-height: 1.5; }
.pa__input { display: block; width: 100%; height: calc(100vh - var(--qa-nav-total, 91px) - 670rpx); min-height: 360rpx; font-size: 32rpx; line-height: 1.85; color: #20243a; box-sizing: border-box; }
.pa__placeholder { color: #9097a5; }
.pa__editor-foot { display: flex; justify-content: flex-end; padding-top: 8rpx; }
.pa__count { color: #9097a5; font-size: 24rpx; line-height: 1.5; }
.pa__count--warning { color: #b97238; }
.pa__submit-bar { position: fixed; left: 0; right: 0; bottom: 0; z-index: 100; padding: 18rpx 28rpx calc(18rpx + env(safe-area-inset-bottom)); border-top: 1rpx solid #edf0f5; box-sizing: border-box; background: #f6f7f9; }
.pa__submit-bar--keyboard { padding-bottom: 18rpx; }
/* 微信原生按钮会有默认宽度；局部高优先级尺寸保证按钮铺满底栏。 */
.pa__submit-bar .pa__submit { display: flex; align-items: center; justify-content: center; width: 100%; min-width: 0; max-width: 100%; height: 92rpx; margin: 0; padding: 0; border: 1rpx solid #f2ba95; border-radius: 22rpx; background: #fff3eb; color: #c94f00; font-size: 32rpx; line-height: 1.5; font-weight: 600; box-sizing: border-box; }
.pa__submit::after { border: 0; }
.pa__submit--hover { opacity: .72; }
.pa__submit-bar .pa__submit[disabled].pa__submit--disabled { background: #eceef2; border-color: #e2e6ec; color: #9aa1af; }
.pa__submit-bar .pa__submit[disabled].pa__submit--busy { background: #ffecdf; border-color: #efc5a9; color: #b87042; }
</style>
