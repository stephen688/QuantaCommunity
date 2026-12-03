<template>
<view :class="'cc card ' + (readingLayout ? 'cc--reading' : '')">
  <textarea class="cc__input" :value="(draft)" :placeholder="(placeholder)" placeholder-class="cc__placeholder" :maxlength="(maxlength)" :disabled="(disabled || submitting)" :focus="(autoFocus)" auto-height :show-confirm-bar="(false)" :cursor-spacing="(cursorSpacing)" :adjust-position="(true)" :hold-keyboard="(holdKeyboard)" @input="onInput" />
  <view class="cc__footer">
    <view class="cc__tools">
      <button class="cc__mention" size="mini" plain :disabled="(disabled || submitting)" hover-class="cc__mention--hover" @tap="onMentionBotTap">@框框</button>
      <text class="cc__hint">{{hintText}}</text>
    </view>
    <button class="cc__btn" size="mini" :loading="(submitting)" :disabled="(sendDisabled)" hover-class="cc__btn--hover" @tap="onSubmitTap">
      发送
    </button>
  </view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../runtime/migration';
import definition from './index.controller';

const props = defineProps(migrationProps(definition));
const emit = defineEmits(["input","submit"]);

const { state, methods } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { draft, hintText, sendDisabled, readingLayout, value, placeholder, maxlength, submitting, disabled, autoFocus, cursorSpacing, holdKeyboard } = toRefs(state);
const { onInput, onMentionBotTap, onSubmitTap } = methods;
</script>

<style scoped>
.cc {
  padding: 20rpx 24rpx 24rpx;
  box-sizing: border-box;
}

.cc__input {
  width: 100%;
  min-height: 120rpx;
  max-height: 320rpx;
  font-size: 28rpx;
  line-height: 1.55;
  color: var(--color-text-primary, #1f2329);
  box-sizing: border-box;
}

.cc__footer {
  margin-top: 16rpx;
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
}

.cc__tools {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 12rpx;
}

.cc__mention {
  flex-shrink: 0;
  margin: 0;
  padding: 0 16rpx;
  height: 52rpx;
  line-height: 50rpx;
  border: 1rpx solid rgba(30, 90, 76, 0.28);
  border-radius: 26rpx;
  color: var(--color-cta, #1e5a4c);
  background-color: rgba(30, 90, 76, 0.08);
  font-size: 24rpx;
  box-sizing: border-box;
}

.cc__mention::after {
  border: 0;
}

.cc__mention--hover {
  opacity: 0.82;
  background-color: rgba(30, 90, 76, 0.14);
}

.cc__hint {
  flex: 1;
  min-width: 0;
  font-size: 24rpx;
  color: var(--color-text-tertiary, #8f959e);
}

.cc__btn {
  flex-shrink: 0;
  margin: 0;
  padding: 0 28rpx;
  height: 64rpx;
  line-height: 64rpx;
  border-radius: 32rpx;
  font-size: 26rpx;
  font-weight: 500;
  color: #fff;
  background-color: var(--color-cta, #1e5a4c) !important;
}

.cc__btn--hover {
  opacity: 0.9;
}

.cc--reading {
  --color-cta: #ff6700; --color-text-primary: #20243a; --color-text-tertiary: #7b8190;
  padding: 12rpx 28rpx 24rpx; border: 0; border-radius: 0; background: transparent;
}
.cc--reading .cc__input { padding: 24rpx; min-height: 200rpx; max-height: 360rpx; border-radius: 18rpx; background: #f6f7f9; font-size: 30rpx; line-height: 1.8; }
.cc__placeholder { color: var(--color-text-tertiary); }
.cc--reading .cc__footer { margin-top: 24rpx; }
.cc--reading .cc__mention { height: 72rpx; line-height: 70rpx; padding: 0 20rpx; border-radius: 36rpx; color: #b95319; background: #fff0e4; border-color: #f5d8c2; }
.cc--reading .cc__btn { height: 80rpx; line-height: 80rpx; padding: 0 36rpx; font-size: 28rpx; border-radius: 20rpx; border: 1rpx solid #efd0b9; background: #ffeddf !important; color: #9b5426 !important; }
.cc--reading .cc__btn::after { border: 0; }
.cc--reading .cc__btn[disabled] { background: #eef0f4 !important; color: #9098a7 !important; border-color: #e4e7ee; }
</style>
