<template>
<view :class="'dab ' + (fixed ? 'dab--fixed' : '') + ' ' + (navigateComments ? 'dab--reading' : '') + ' ' + (readingLayout ? 'dab--qa' : '')">
  <view class="dab__inner card">
    <view v-if="showComposerTrigger" class="dab__composer-trigger" hover-class="dab__composer-trigger--hover" @tap="onComposerTriggerTap">
      <text class="dab__composer-placeholder">{{composerPlaceholder}}</text>
    </view>
    <view class="dab__actions">
      <view :class="'dab__action ' + (liked ? 'dab__action--liked' : '')" hover-class="dab__action--hover" @tap="onLikeTap">
        <image class="dab__icon dab__icon-img" :src="(liked ? '/static/images/detail-action-bar/like-active.svg' : '/static/images/detail-action-bar/like.svg')" mode="aspectFit" aria-hidden="true" />
        <text class="dab__count">{{likeCountText}}</text>
      </view>
      <view v-if="showCollect" :class="'dab__action ' + (collected ? 'dab__action--collected' : '')" hover-class="dab__action--hover" @tap="onCollectTap">
        <image class="dab__icon dab__icon-img" :src="(collected ? '/static/images/detail-action-bar/collect-active.svg' : '/static/images/detail-action-bar/collect.svg')" mode="aspectFit" aria-hidden="true" />
        <text class="dab__count">{{collectCountText}}</text>
      </view>
      <view class="dab__action" hover-class="dab__action--hover" @tap="onCommentTap">
        <image class="dab__icon dab__icon-img" src="/static/images/detail-action-bar/comment.svg" mode="aspectFit" aria-hidden="true" />
        <text class="dab__count dab__count--comment">{{commentCountText}}</text>
      </view>
    </view>
  </view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../runtime/migration';
import definition from './index.controller';

const props = defineProps(migrationProps(definition));
const emit = defineEmits(["composeropen","like","collect","commenttap"]);

const { state, methods } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { likeCountText, collectCountText, commentCountText, liked, collected, likeCount, collectCount, commentCount, loading, fixed, composerPlaceholder, showComposerTrigger, showCollect, navigateComments, readingLayout } = toRefs(state);
const { onComposerTriggerTap, onLikeTap, onCollectTap, onCommentTap } = methods;
</script>

<style scoped>
.dab {
  padding: 0;
  box-sizing: border-box;
}

.dab--fixed {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 50;
  padding: 0 24rpx calc(12rpx + env(safe-area-inset-bottom));
  background: var(--color-surface-elevated, #fff);
  border-top: 1rpx solid var(--color-border);
  box-sizing: border-box;
}

.dab__inner {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 20rpx;
  padding: 16rpx 12rpx;
  box-sizing: border-box;
}

.dab__composer-trigger {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  padding: 16rpx 24rpx;
  border-radius: var(--radius-chip, 999rpx);
  background-color: var(--color-chip-neutral-bg, #f0ede7);
  box-sizing: border-box;
}

.dab__composer-trigger--hover,
.dab__action--hover {
  opacity: 0.75;
  transform: scale(0.96);
  transition: all var(--duration-fast, 150ms) var(--ease-standard, ease);
}

.dab__composer-placeholder {
  font-size: 28rpx;
  font-weight: 400;
  color: var(--color-text-tertiary, #8c939e);
  line-height: 1.35;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dab__actions {
  flex-shrink: 0;
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 12rpx;
}

.dab__action {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4rpx;
  min-width: 88rpx;
  padding: 8rpx 0;
  box-sizing: border-box;
}

.dab__icon {
  width: 48rpx;
  height: 48rpx;
  flex-shrink: 0;
  box-sizing: border-box;
}

.dab__icon-img {
  display: block;
  transition: opacity 0.2s ease;
}

.dab__count {
  font-size: 22rpx;
  font-weight: 600;
  color: var(--color-stat, #646a73);
  line-height: 1.2;
}

.dab__count--comment {
  color: var(--color-stat, #646a73);
}

.dab__action--liked .dab__icon {
  animation: icon-pulse var(--duration-slow, 300ms) cubic-bezier(0.16, 1, 0.3, 1);
}

.dab__action--liked .dab__count {
  color: var(--color-like-active, #ef4444);
}

.dab__action--collected .dab__icon {
  animation: icon-pulse var(--duration-slow, 300ms) cubic-bezier(0.16, 1, 0.3, 1);
}

.dab__action--collected .dab__count {
  color: var(--color-favorite-active, #f59e0b);
}

.dab--reading { --color-border: #e9edf2; --color-text-tertiary: #7b8190; --color-stat: #777e8d; }
.dab--reading .dab__inner { border: 0; border-radius: 0; background: transparent; padding: 16rpx 0; }
.dab--reading .dab__composer-trigger { background: #f1f2f5; min-height: 80rpx; }
.dab--reading .dab__action { min-width: 80rpx; }
.dab--reading .dab__actions { gap: 8rpx; }
.dab--reading .dab__composer-trigger--hover,
.dab--reading .dab__action--hover { transform: none; }

/* 专业问答显式启用：并排图标和计数，为评论入口保留宽度。 */
.dab--qa { --color-border: #edf0f5; --color-stat: #747b8a; --color-text-tertiary: #9097a5; }
.dab--qa.dab--fixed { padding: 0 28rpx calc(16rpx + env(safe-area-inset-bottom)); background: #fff; }
.dab--qa .dab__inner { padding: 16rpx 0; gap: 16rpx; border: 0; border-radius: 0; background: transparent; box-shadow: none; }
.dab--qa .dab__composer-trigger { min-height: 80rpx; padding: 16rpx 20rpx; background: #f1f2f5; }
.dab--qa .dab__composer-placeholder { font-size: 25rpx; }
.dab--qa .dab__actions { gap: 10rpx; }
.dab--qa .dab__action { flex-direction: row; gap: 6rpx; min-width: 76rpx; min-height: 80rpx; }
.dab--qa .dab__icon { width: 38rpx; height: 38rpx; }
.dab--qa .dab__count { font-size: 23rpx; font-weight: 400; }
.dab--qa .dab__composer-trigger--hover,
.dab--qa .dab__action--hover { transform: none; }
</style>
