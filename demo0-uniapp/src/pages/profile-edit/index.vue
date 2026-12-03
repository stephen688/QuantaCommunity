<template>
<view class="assets-page pe-page">
  <view class="assets__navbar">
    <QuantaNavbar :title="(navTitle)" @metrics="onNavMetrics" @back="onBack" />
  </view>
  <view :style="'height: ' + (navBarTotal) + 'px;'" />
  <view class="pe assets__body" :style="'padding-bottom: calc(' + (verifyMode ? 48 : 176) + 'rpx + env(safe-area-inset-bottom) + ' + (keyboardInset) + 'px);'">
  <view v-if="pageLoading" class="pe__sk">
    <FeedSkeleton variant="form" :count="(2)" />
  </view>

  <view v-else-if="profileErrorType" class="pe__state">
    <StateBlock :type="(profileErrorType)" :title="(stateTitle)" :description="(profileErrorMessage)" :actionText="(stateActionText)" @action="onProfileRetry" />
  </view>

  <template v-else-if="verifyMode">
    <view class="pe__card">
      <view class="pe__status-title">{{authStatusText}}</view>
      <view v-if="authStatus && authStatus.auditStatus === 2 && authStatus.auditRemark" class="pe__reject">
        驳回原因：{{authStatus.auditRemark}}
      </view>
      <view v-if="authStatus && authStatus.auditStatus === 1 && approvedDetail" class="pe__readonly">
        <view class="pe__row"><text class="pe__k">身份</text><text class="pe__v">{{approvedDetail.identityType === 2 ? '历届校友' : '在校成员'}}</text></view>
        <view class="pe__row"><text class="pe__k">姓名</text><text class="pe__v">{{approvedDetail.realName}}</text></view>
        <view class="pe__row"><text class="pe__k">学号</text><text class="pe__v">{{approvedDetail.schoolId}}</text></view>
        <view v-if="approvedDetail.quantaBatch" class="pe__row"><text class="pe__k">届</text><text class="pe__v">{{approvedDetail.quantaBatch}}</text></view>
        <view v-if="approvedDetail.quantaDepartment" class="pe__row"><text class="pe__k">部门</text><text class="pe__v">{{approvedDetail.quantaDepartment}}</text></view>
      </view>
    </view>

    <view v-if="!authStatus || authStatus.auditStatus === -1 || authStatus.auditStatus === 2" class="pe__card">
      <view class="section-title">身份类型</view>
      <view class="pe__id-row">
        <view :class="'type-chip ' + (identityType===1 ? 'type-chip--active' : '')" hover-class="type-chip--hover" @tap="onIdentityCampus">在校成员</view>
        <view :class="'type-chip ' + (identityType===2 ? 'type-chip--active' : '')" hover-class="type-chip--hover" @tap="onIdentityAlumni">历届校友</view>
      </view>
      <view class="section-title">真实姓名</view>
      <input :class="'pe__input ' + (focusedField === 'realName' ? 'pe__input--focus' : '') + ' ' + (fieldErrors.realName ? 'pe__input--error' : '')" placeholder="与证件一致" :value="(realName)" cursor-spacing="32" @focus="onFieldFocus" @blur="onFieldBlur" data-field="realName" @input="onRealNameInput" />
      <view v-if="fieldErrors.realName" class="pe__field-error">{{fieldErrors.realName}}</view>
      <view class="section-title">学号 / 校友编号</view>
      <input :class="'pe__input ' + (focusedField === 'schoolId' ? 'pe__input--focus' : '') + ' ' + (fieldErrors.schoolId ? 'pe__input--error' : '')" placeholder="必填" :value="(schoolId)" cursor-spacing="32" @focus="onFieldFocus" @blur="onFieldBlur" data-field="schoolId" @input="onSchoolIdInput" />
      <view v-if="fieldErrors.schoolId" class="pe__field-error">{{fieldErrors.schoolId}}</view>
      <view class="section-title">Quanta 届</view>
      <input :class="'pe__input ' + (focusedField === 'quantaBatch' ? 'pe__input--focus' : '') + ' ' + (fieldErrors.quantaBatch ? 'pe__input--error' : '')" placeholder="必填，例如 2024 届" :value="(quantaBatch)" cursor-spacing="32" @focus="onFieldFocus" @blur="onFieldBlur" data-field="quantaBatch" @input="onBatchInput" />
      <view v-if="fieldErrors.quantaBatch" class="pe__field-error">{{fieldErrors.quantaBatch}}</view>
      <view class="section-title">所属部门</view>
      <picker class="pe__picker" mode="selector" :range="(departmentPickerRange)" :value="(departmentPickerIndex)" @change="onDepartmentPickerChange">
        <view class="pe__picker-row">
          <text class="pe__picker-text">{{departmentPickerLabel}}</text>
          <text class="pe__picker-arrow">›</text>
        </view>
      </picker>
      <view v-if="fieldErrors.department" class="pe__field-error">{{fieldErrors.department}}</view>
      <view v-if="departmentLegacyRaw" class="pe__legacy-hint">
        当前登记部门为「{{departmentLegacyRaw}}」，请从上方选择固定部门后再提交。
      </view>
      <button class="pe__btn" size="mini" hover-class="pe__btn--hover" :loading="(authSubmitting)" :disabled="(authSubmitting)" @tap="onSubmitAuth">
        {{authSubmitting ? '提交中…' : '提交认证'}}
      </button>
    </view>

    <view v-if="authStatus && authStatus.auditStatus === 0" class="pe__card pe__hint-only">
      <text class="pe__hint">资料已提交，工作人员审核中。审核完成后会通过通知告知结果。</text>
    </view>
  </template>

  <template v-else>
    <view class="pe__card pe__card--profile">
      <view class="section-title">头像</view>
      <MediaUploader id="profile-avatar" variant="avatar" theme="quanta" :value="(images)" :max-count="(1)" :disabled="(submitting)" @change="onImagesChange" @statechange="onUploadStateChange" />
      <view class="pe__divider" />
      <view class="section-title">昵称</view>
      <input :class="'pe__input ' + (focusedField === 'nickName' ? 'pe__input--focus' : '') + ' ' + (fieldErrors.nickName ? 'pe__input--error' : '')" :maxlength="(20)" placeholder="1–20 个字" :value="(nickName)" cursor-spacing="32" @keyboardheightchange="onEditorKeyboardHeightChange" aria-label="昵称" @focus="onFieldFocus" @blur="onFieldBlur" data-field="nickName" @input="onNickInput" />
      <view v-if="fieldErrors.nickName" class="pe__field-error">{{fieldErrors.nickName}}</view>
      <view :class="'count-text ' + (nickName.length >= 16 ? 'count-text--warning' : '')">{{nickName.length}} / 20</view>
      <text class="pe__hint">昵称将展示在你的主页和发布内容中</text>
    </view>
  </template>

  <view class="pe__safe-bottom" />
  </view>
  <view v-if="!verifyMode && !pageLoading && !profileErrorType" :class="'pe__save-bar ' + (keyboardInset > 0 ? 'pe__save-bar--keyboard' : '')" :style="'bottom: ' + (keyboardInset) + 'px;'">
    <button size="mini" class="pe__btn" hover-class="pe__btn--hover" :loading="(submitting)" :disabled="(submitting || uploading)" @tap="onSubmitProfile">
        {{submitting ? '保存中…' : '保存'}}
    </button>
  </view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import QuantaNavbar from '../../components/quanta-navbar/index.vue';
import StateBlock from '../../components/state-block/index.vue';
import FeedSkeleton from '../../components/feed-skeleton/index.vue';
import MediaUploader from '../../components/media-uploader/index.vue';

const { state, methods } = useMigrationPage(definition);
const { navBarTotal, navTitle, verifyMode, pageLoading, profileErrorType, profileErrorMessage, stateTitle, stateActionText, userInfo, nickName, images, submitting, uploading, uploadError, authStatus, authStatusText, approvedDetail, identityType, realName, schoolId, quantaBatch, departmentPickerRange, departmentPickerIndex, departmentPickerLabel, departmentLegacyRaw, authSubmitting, focusedField, fieldErrors, keyboardInset } = toRefs(state);
const { onNavMetrics, onBack, onProfileRetry, onIdentityCampus, onIdentityAlumni, onFieldFocus, onFieldBlur, onRealNameInput, onSchoolIdInput, onBatchInput, onDepartmentPickerChange, onSubmitAuth, onImagesChange, onUploadStateChange, onEditorKeyboardHeightChange, onNickInput, onSubmitProfile } = methods;
</script>

<style>
@import '../../styles/my-assets-shared.css';

.pe {
  box-sizing: border-box;
  padding: 24rpx 28rpx 48rpx;
  transition: padding-bottom var(--duration-fast, 150ms) var(--ease-standard, ease);
}

.pe__sk {
  padding-top: 8rpx;
}

.pe__state {
  padding: 48rpx 0;
}

.pe__card {
  margin-bottom: 24rpx;
  padding: 32rpx 28rpx;
  border-radius: 30rpx;
  background: #ffffff;
  border: 1rpx solid rgba(32, 36, 58, .04);
}

.section-title {
  font-size: 28rpx;
  font-weight: 600;
  color: var(--color-text-primary, #1a1d21);
  margin-top: 16rpx;
  margin-bottom: 8rpx;
}

.section-title:first-child {
  margin-top: 0;
}

.pe__input {
  width: 100%;
  min-height: 92rpx;
  line-height: 92rpx;
  font-size: 30rpx;
  color: var(--color-text-primary, #1a1d21);
  margin-bottom: 8rpx;
  padding: 0 24rpx;
  box-sizing: border-box;
  border-radius: 20rpx;
  border: 1rpx solid var(--color-border, rgba(26, 29, 33, 0.08));
  background-color: var(--color-bg, #f7f5f0);
}

.pe__input--focus {
  border-color: var(--color-brand, #1e5a4c);
  background-color: var(--color-card-bg, #ffffff);
}

.pe__input--error {
  border-color: var(--color-danger, #c43d3d);
}

.pe__field-error {
  margin: -4rpx 0 12rpx;
  font-size: var(--font-caption, 24rpx);
  line-height: 1.45;
  color: var(--color-danger, #c43d3d);
  animation: pe-shake var(--duration-slow, 300ms) var(--ease-standard, ease);
}

@keyframes pe-shake {
  0%, 100% { transform: translateX(0); }
  20% { transform: translateX(-8rpx); }
  40% { transform: translateX(8rpx); }
  60% { transform: translateX(-6rpx); }
  80% { transform: translateX(4rpx); }
}

.pe__picker {
  width: 100%;
  margin-bottom: 8rpx;
}

.pe__picker-row {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  min-height: 72rpx;
  padding: 0 16rpx;
  box-sizing: border-box;
  border-radius: var(--radius-input, 12rpx);
  background-color: var(--color-bg, #f7f5f0);
  border: 1rpx solid var(--color-border, rgba(26, 29, 33, 0.08));
}

.pe__picker-text {
  font-size: var(--font-body, 28rpx);
  color: var(--color-text-primary, #1a1d21);
}

.pe__picker-arrow {
  font-size: 28rpx;
  color: var(--color-text-tertiary, #8c939e);
  line-height: 1;
}

.pe__legacy-hint {
  font-size: var(--font-caption, 24rpx);
  color: var(--color-text-secondary, #5c6370);
  line-height: 1.5;
  margin-top: 4rpx;
  margin-bottom: 16rpx;
}

.count-text {
  margin-top: 4rpx;
  margin-bottom: 16rpx;
  text-align: right;
  font-size: var(--font-caption, 24rpx);
  color: var(--color-text-tertiary, #8c939e);
}

.count-text--warning {
  color: var(--color-warning, #b45309);
}

.pe__btn {
  width: 100%;
  margin: 24rpx 0 0;
  padding: 0;
  height: 92rpx;
  line-height: 90rpx;
  box-sizing: border-box;
  font-size: 30rpx;
  font-weight: 600;
  color: #c94f00;
  background-color: #fff3eb;
  border: 2rpx solid #ff8a47;
  border-radius: var(--radius-button, 999rpx);
}

.pe__btn::after {
  border: none;
}

.pe__btn--hover {
  opacity: 0.85;
}

.pe__btn[disabled] {
  color: var(--color-text-disabled, #b8bfc8) !important;
  background-color: #e8ebef !important;
  opacity: 1;
}

.pe__status-title {
  font-size: var(--font-title, 34rpx);
  font-weight: 600;
  color: var(--color-text-primary, #1a1d21);
  margin-bottom: 12rpx;
}

.pe__reject {
  font-size: 26rpx;
  line-height: 1.5;
  margin-bottom: 16rpx;
  padding: 16rpx 20rpx;
  border-radius: var(--radius-input, 12rpx);
  color: var(--color-danger, #c43d3d);
  background-color: rgba(196, 61, 61, 0.06);
  border: 1rpx solid rgba(196, 61, 61, 0.18);
}

.pe__readonly {
  display: flex;
  flex-direction: column;
}

.pe__row {
  display: flex;
  flex-direction: row;
  align-items: flex-start;
  justify-content: space-between;
  padding: 12rpx 0;
  border-bottom: 1rpx solid var(--color-divider, rgba(26, 29, 33, 0.06));
  font-size: 26rpx;
}

.pe__row:last-child {
  border-bottom: none;
}

.pe__k {
  color: var(--color-text-tertiary, #8c939e);
  flex-shrink: 0;
  margin-right: 24rpx;
}

.pe__v {
  flex: 1;
  text-align: right;
  color: var(--color-text-primary, #1a1d21);
  word-break: break-all;
}

.pe__id-row {
  display: flex;
  flex-direction: row;
  gap: 12rpx;
  margin-bottom: 8rpx;
}

.type-chip {
  flex: 1;
  text-align: center;
  padding: 14rpx 20rpx;
  border-radius: 999rpx;
  box-sizing: border-box;
  border: 1rpx solid var(--color-border, rgba(26, 29, 33, 0.08));
  background-color: var(--color-chip-neutral-bg, #f0ede7);
  color: var(--color-chip-neutral-text, #5c6370);
  font-size: 26rpx;
}

.type-chip--hover {
  opacity: 0.85;
}

.type-chip--active {
  background-color: var(--color-brand-light, #e8f2ef);
  border-color: #f3d4bd;
  color: var(--color-brand, #1e5a4c);
}

.pe__hint-only {
  padding-top: 28rpx;
  padding-bottom: 28rpx;
  background-color: rgba(42, 107, 71, 0.08);
  border: 1rpx solid rgba(42, 107, 71, 0.16);
}

.pe__hint {
  font-size: 26rpx;
  color: var(--color-text-secondary, #5c6370);
  line-height: 1.55;
}

.pe__safe-bottom {
  height: calc(24rpx + env(safe-area-inset-bottom));
  min-height: 24rpx;
}

.pe-page .pe__btn {
  display: block;
  width: 100%;
  min-width: 0;
  max-width: 100%;
}

.pe__divider { height: 1rpx; background: #edf0f4; margin: 32rpx 0; }
.pe__save-bar {
  position: fixed;
  z-index: 90;
  left: 0;
  right: 0;
  padding: 20rpx 28rpx calc(20rpx + env(safe-area-inset-bottom));
  background: rgba(255, 255, 255, .96);
  border-top: 1rpx solid #edf0f4;
  box-sizing: border-box;
}
.pe__save-bar .pe__btn { margin: 0; }
.pe__save-bar--keyboard { padding-bottom: 20rpx; }
</style>
