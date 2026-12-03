<template>
<view class="publish-page">
  <view class="publish-ambient" aria-hidden="true" />
  <view class="publish-navbar" :style="'padding-top: ' + (statusBarHeight) + 'px; height: ' + (navBarTotal) + 'px;'">
    <view class="publish-navbar__row" :style="'height: ' + (navBarHeight) + 'px;'">
      <view class="publish-back" @tap="onBackTap" hover-class="publish-pressed" role="button" aria-label="返回"><view class="publish-back__chevron" /></view>
      <text class="publish-navbar__title" :style="'max-width: ' + (navTitleWidth) + 'px;'">发布内容</text>
    </view>
  </view>
  <view class="publish-body" :style="'padding-top: calc(' + (navBarTotal) + 'px + 24rpx); padding-bottom: calc(176rpx + env(safe-area-inset-bottom) + ' + (keyboardInset) + 'px);'">
    <view class="type-switch" role="tablist" aria-label="发布内容类型">
      <view :class="'type-chip type-chip--life ' + (contentType===1 ? 'type-chip--life-active' : '') + ' ' + (submitting || uploading ? 'type-chip--frozen' : '')" data-type="1" @tap="onTypeTap" hover-class="publish-pressed" role="tab" :aria-selected="(contentType===1)" :aria-disabled="(submitting || uploading)">生活</view>
      <view :class="'type-chip type-chip--pro ' + (contentType===2 ? 'type-chip--pro-active' : '') + ' ' + (submitting || uploading ? 'type-chip--frozen' : '')" data-type="2" @tap="onTypeTap" hover-class="publish-pressed" role="tab" :aria-selected="(contentType===2)" :aria-disabled="(submitting || uploading)">专业</view>
    </view>
    <view class="publish-editor">
      <view class="publish-title-row">
        <input class="input-title" :maxlength="(50)" :placeholder="(titlePlaceholder)" :value="(title)" placeholder-class="input-placeholder" :adjust-position="(true)" :cursor-spacing="(80)" @input="onTitleInput" @keyboardheightchange="onEditorKeyboardHeightChange" aria-label="标题" />
        <text :class="'count-text ' + (titleCount >= 45 ? 'count-text--warning' : '')">{{titleCount}}/50</text>
      </view>
      <view class="publish-content-area">
        <textarea class="input-content" :maxlength="(500)" :placeholder="(contentPlaceholder)" placeholder-class="input-placeholder" :value="(content)" :adjust-position="(true)" :cursor-spacing="(100)" :show-confirm-bar="(false)" @input="onContentInput" @keyboardheightchange="onEditorKeyboardHeightChange" :auto-height="(true)" aria-label="正文" />
        <view class="publish-body-count"><text :class="'count-text ' + (contentCount >= 460 ? 'count-text--warning' : '')">{{contentCount}}/500</text></view>
      </view>
      <view class="publish-images">
        <view class="publish-images__heading"><text>添加图片</text><text class="publish-images__limit">最多5张</text></view>
        <MediaUploader variant="publish" :value="(images)" :max-count="(5)" :disabled="(submitting)" @change="onImagesChange" @statechange="onUploadStateChange" />
      </view>
    </view>
    <view v-if="errorMessage || pendingSubmissionMessage" class="publish-error-reserve" aria-hidden="true">{{errorMessage || pendingSubmissionMessage}}</view>
  </view>
  <view :class="'publish-submit-bar ' + (keyboardInset > 0 ? 'publish-submit-bar--keyboard' : '')" :style="'bottom: ' + (keyboardInset) + 'px;'">
    <view v-if="errorMessage" class="error-text">{{errorMessage}}</view>
    <view v-else-if="pendingSubmissionMessage" class="error-text">{{pendingSubmissionMessage}}</view>
    <view class="publish-submit-row">
      <text class="publish-bar-hint">{{uploading ? '图片上传中，请稍候' : '审核通过后展示'}}</text>
      <button size="mini" :class="'submit-btn ' + (submitting ? 'submit-btn--busy' : '') + ' ' + (uploading && !submitting ? 'submit-btn--upload-blocked' : '')" hover-class="submit-btn--hover" :hover-stay-time="(100)" :loading="(submitting)" :disabled="(submitting || uploading)" @tap="onSubmit">{{submitting ? '发布中' : '发布'}}</button>
    </view>
  </view>
  <AuthInterceptModal />
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import MediaUploader from '../../components/media-uploader/index.vue';
import AuthInterceptModal from '../../components/auth-intercept-modal/index.vue';

const { state, methods } = useMigrationPage(definition);
const { contentType, title, content, images, submitting, uploading, hasUploadError, errorMessage, titleCount, contentCount, titlePlaceholder, contentPlaceholder, keyboardInset, statusBarHeight, navBarHeight, navBarTotal, navTitleWidth, pendingSubmissionMessage } = toRefs(state);
const { onBackTap, onTypeTap, onTitleInput, onEditorKeyboardHeightChange, onContentInput, onImagesChange, onUploadStateChange, onSubmit } = methods;
</script>

<style>
/* 发布编辑器的局部主题，不覆盖其他页面。 */
page { background: #f6f7f9; }
.publish-page {
  --color-brand: #ae5f2d; --color-brand-light: #fff0e4; --color-cta: #ae5f2d;
  --color-bg: #f6f7f9; --color-link: #ae5f2d; --color-text-primary: #20243a;
  --color-text-secondary: #7b8190;
  position: relative; min-height: 100vh; box-sizing: border-box; background: #f6f7f9; color: #20243a;
}
.publish-ambient { position: absolute; top: 0; left: 0; right: 0; height: 440rpx; pointer-events: none; background: radial-gradient(ellipse at 74% 0%, rgba(255,229,208,.35), transparent 65%), linear-gradient(180deg, #fffaf7, #f6f7f9); }
.publish-navbar { position: fixed; z-index: 100; top: 0; left: 0; right: 0; box-sizing: border-box; background: rgba(255,249,245,.9); backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px); }
.publish-navbar__row { position: relative; display: flex; align-items: center; }
.publish-navbar__title { position: absolute; left: 50%; transform: translateX(-50%); text-align: center; overflow: hidden; white-space: nowrap; font-size: 32rpx; line-height: 1.4; font-weight: 600; }
.publish-back { display: flex; align-items: center; justify-content: center; width: 88rpx; height: 100%; margin-left: 8rpx; }
.publish-back__chevron { width: 17rpx; height: 17rpx; border-left: 3rpx solid #33394b; border-bottom: 3rpx solid #33394b; transform: rotate(45deg); }
.publish-body { position: relative; padding-left: 28rpx; padding-right: 28rpx; box-sizing: border-box; }
.type-switch { display: flex; margin: 0 8rpx 24rpx; padding: 3rpx; border: 1rpx solid #e8e4e2; border-radius: 24rpx; background: rgba(255,255,255,.7); }
.type-chip { flex: 1; display: flex; justify-content: center; align-items: center; min-height: 72rpx; border: 1rpx solid transparent; box-sizing: border-box; border-radius: 21rpx; font-size: 28rpx; line-height: 1.4; font-weight: 500; color: #8a909e; }
.type-chip--pro { background: #f2f6fd; color: #8b9bb4; }
.type-chip--life-active { background: #ffecdd; color: #b35e2f; border-color: #f6dfcf; }
.type-chip--pro-active { background: #e6effc; color: #557bac; border-color: #cddff5; }
.type-chip--frozen { opacity: .6; }
.publish-editor { background: #fff; border-radius: 24rpx; padding: 8rpx 28rpx 28rpx; box-sizing: border-box; }
.publish-title-row { display: flex; align-items: center; gap: 14rpx; min-height: 100rpx; border-bottom: 1rpx solid #edf0f5; }
.input-title { flex: 1; min-width: 0; height: 76rpx; font-size: 32rpx; line-height: 1.4; font-weight: 500; color: #20243a; }
.input-placeholder { color: #9299a8; font-weight: 400; }
.count-text { flex-shrink: 0; font-size: 21rpx; line-height: 1.5; color: #959eaf; }
.count-text--warning { color: #b97238; }
.publish-content-area { padding-top: 26rpx; }
.input-content { width: 100%; min-height: 268rpx; font-size: 27rpx; line-height: 1.75; color: #30384c; box-sizing: border-box; }
.publish-body-count { text-align: right; padding: 8rpx 0 20rpx; }
.publish-images { border-top: 1rpx solid #edf0f5; padding-top: 22rpx; }
.publish-images__heading { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20rpx; font-size: 25rpx; line-height: 1.5; color: #434b5e; }
.publish-images__limit { font-size: 22rpx; color: #959eaf; }
.publish-submit-bar { position: fixed; left: 0; right: 0; bottom: 0; z-index: 200; box-sizing: border-box; padding: 18rpx 32rpx calc(18rpx + env(safe-area-inset-bottom)); border-top: 1rpx solid #e9edf2; background: rgba(255,255,255,.97); }
.publish-submit-bar--keyboard { padding-bottom: 18rpx; }
.publish-submit-row { display: flex; align-items: center; justify-content: space-between; gap: 20rpx; }
.publish-bar-hint { flex: 1; min-width: 0; font-size: 23rpx; line-height: 1.55; color: #939ba9; }
.error-text { margin-bottom: 14rpx; color: #bd554e; font-size: 24rpx; line-height: 1.5; word-break: break-all; }
/* 与底栏提示使用相同宽度/行高，长错误文案也不会遮住最后一张图片。 */
.publish-error-reserve { visibility: hidden; margin: 0 4rpx; padding-top: 14rpx; font-size: 24rpx; line-height: 1.5; word-break: break-all; }
.submit-btn { display: flex; align-items: center; justify-content: center; flex-shrink: 0; width: 216rpx; min-width: 0; max-width: 216rpx; height: 84rpx; margin: 0; padding: 0; box-sizing: border-box; border: 1rpx solid #efd0b9; border-radius: 20rpx; background: #ffeddf; color: #9b5426; font-size: 29rpx; font-weight: 600; line-height: 1.2; box-shadow: 0 2rpx 5rpx rgba(145,88,52,.035); }
.submit-btn::after { border: 0; }
/* 微信原生 size 规则优先级更高，用局部选择器固定紧凑宽度。 */
.publish-submit-row .submit-btn { width: 216rpx; min-width: 0; max-width: 216rpx; }
.submit-btn--hover { background: #f8dfcc; border-color: #e8ba99; transform: scale(.99); }
.submit-btn[disabled].submit-btn--upload-blocked { background: #eef0f4; border-color: #e4e7ee; color: #9098a7; box-shadow: none; }
.submit-btn[disabled].submit-btn--busy { background: #f7dfca; border-color: #ebc4a7; color: #945026; }
.publish-pressed { opacity: .65; }
</style>
