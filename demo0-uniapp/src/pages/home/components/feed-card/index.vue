<template>
<view class="post" @tap="onCardTap">
  <view class="post__header">
    <view class="post__author" @tap.stop="onAuthorTap" hover-class="post__pressed" role="button" :aria-label="'查看' + (item.authorName || '校友') + '的主页'">
      <image v-if="item.authorAvatar && !avatarFailed" class="post__avatar" :src="(item.authorAvatar)" mode="aspectFill" @error="onAvatarError" lazy-load />
      <view v-else class="post__avatar post__avatar--fallback">{{avatarText}}</view>
      <view class="post__identity">
        <text class="post__name">{{item.authorName || '校友'}}</text>
        <view class="post__meta">
          <text v-if="timeText" class="post__time">{{timeText}}</text>
          <text :class="'post__type ' + (isLife ? 'post__type--life' : '')">{{typeLabel}}</text>
        </view>
      </view>
    </view>
    <view class="post__more" @tap.stop="onMoreTap" hover-class="post__pressed" role="button" aria-label="帖子操作">
      <view /><view /><view />
    </view>
  </view>
  <text v-if="item.title" class="post__title">{{item.title}}</text>
  <text v-if="summary && (isPro || !item.title || !imageList.length)" class="post__summary">{{summary}}</text>
  <view v-if="imageList.length" :class="'post__photos ' + (imageList.length === 1 ? 'post__photos--single' : '')">
    <view v-for="(photo, photoIndex) in imageList" :key="(photo ?? photoIndex)" class="post__photo-wrap">
      <image class="post__photo" :src="(photo)" mode="aspectFill" lazy-load />
      <text v-if="extraImageCount && photoIndex === 1" class="post__photo-count">+{{extraImageCount}}</text>
    </view>
  </view>
  <view v-if="answerText" class="post__answer" @tap.stop="onCardTap" hover-class="post__pressed" role="button">
    <text>{{answerText}}</text><view class="post__chevron" />
  </view>
  <view class="post__footer">
    <view class="post__actions">
      <view :class="'post__action ' + (item.liked ? 'post__action--liked' : '')" @tap.stop="onLikeTap" hover-class="post__pressed" role="button" :aria-label="(item.liked ? '取消点赞' : '点赞') + '，' + (likeText) + '个赞'">
        <image :src="(item.liked ? '/static/pages/home/components/feed-card/assets/like-active.svg' : '/static/pages/home/components/feed-card/assets/like.svg')" mode="aspectFit" />
        <text>{{likeText}}</text>
      </view>
      <view class="post__action" @tap.stop="onCardTap" hover-class="post__pressed" role="button" :aria-label="'查看' + (commentText) + '条评论'">
        <image src="/static/pages/home/components/feed-card/assets/comment.svg" mode="aspectFit" /><text>{{commentText}}</text>
      </view>
    </view>
    <view class="post__action post__bookmark" @tap.stop="onCollectTap" hover-class="post__pressed" role="button" :aria-label="(item.collected ? '取消收藏' : '收藏') + '，' + (item.collectCount || 0) + '人收藏'">
      <image :src="(item.collected ? '/static/pages/home/components/feed-card/assets/bookmark-active.svg' : '/static/pages/home/components/feed-card/assets/bookmark.svg')" mode="aspectFit" />
    </view>
  </view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../../../runtime/migration';
import definition from './index.controller';

const props = defineProps(migrationProps(definition));
const emit = defineEmits(["cardtap","tapauthor","contentdeleted","interactionchange"]);

const { state, methods } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { isLife, isPro, typeLabel, summary, timeText, avatarText, avatarFailed, imageList, extraImageCount, answerText, likeText, commentText, actionLoading, item } = toRefs(state);
const { onCardTap, onAuthorTap, onAvatarError, onMoreTap, onLikeTap, onCollectTap } = methods;
</script>

<style scoped>
/* 首页独立视觉：白色阅读表面，无彩色描边或卡片渐变。 */
.post {
  box-sizing: border-box;
  padding: 26rpx 28rpx 12rpx;
  border: 1rpx solid rgba(91, 103, 124, .045);
  border-radius: 24rpx;
  background: #fff;
  box-shadow: 0 6rpx 28rpx rgba(44, 53, 72, .025);
  color: #20243a;
}
.post__header { display: flex; align-items: flex-start; justify-content: space-between; gap: 12rpx; }
.post__author { display: flex; align-items: center; gap: 18rpx; min-width: 0; flex: 1; }
.post__avatar { width: 88rpx; height: 88rpx; border-radius: 50%; flex-shrink: 0; background: #f1f2f5; }
.post__avatar--fallback { display: flex; align-items: center; justify-content: center; font-size: 32rpx; color: #697184; }
.post__identity { flex: 1; min-width: 0; }
.post__name { display: block; font-size: 28rpx; line-height: 1.4; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.post__meta { display: flex; align-items: center; flex-wrap: wrap; gap: 12rpx; margin-top: 7rpx; }
.post__time { font-size: 24rpx; line-height: 1.4; color: #7b8190; }
.post__type { padding: 4rpx 12rpx; border-radius: 12rpx; font-size: 22rpx; line-height: 1.4; color: #b95319; background: #fff0e4; white-space: nowrap; }
.post__type--life { background: #fff0ef; color: #b75c50; }
.post__more { min-width: 64rpx; height: 64rpx; display: flex; align-items: center; justify-content: flex-end; gap: 7rpx; margin: -4rpx -6rpx 0 0; }
.post__more view { width: 6rpx; height: 6rpx; border-radius: 50%; background: #747a88; }
.post__title { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; margin-top: 28rpx; font-size: 32rpx; line-height: 1.45; font-weight: 600; word-break: break-word; }
.post__summary { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; margin-top: 16rpx; font-size: 28rpx; line-height: 1.65; color: #747b8a; word-break: break-word; }
.post__photos { display: flex; gap: 8rpx; margin-top: 20rpx; }
.post__photo-wrap { position: relative; flex: 1; min-width: 0; height: 288rpx; overflow: hidden; border-radius: 14rpx; background: #f2f3f5; }
.post__photo { display: block; width: 100%; height: 100%; }
.post__photos--single .post__photo-wrap { height: 340rpx; }
.post__photo-count { position: absolute; bottom: 12rpx; right: 12rpx; border-radius: 12rpx; padding: 6rpx 12rpx; color: #fff; background: rgba(32,36,58,.55); font-size: 24rpx; }
.post__answer { display: inline-flex; align-items: center; gap: 14rpx; min-height: 72rpx; margin: 12rpx 0 4rpx; font-size: 26rpx; font-weight: 500; color: #c94f00; }
.post__chevron { width: 11rpx; height: 11rpx; border-top: 3rpx solid currentColor; border-right: 3rpx solid currentColor; transform: rotate(45deg); }
.post__footer { margin-top: 20rpx; padding-top: 8rpx; border-top: 1rpx solid #f0f2f5; display: flex; align-items: center; justify-content: space-between; }
.post__actions { display: flex; gap: 30rpx; }
.post__action { display: flex; align-items: center; gap: 12rpx; min-height: 76rpx; min-width: 72rpx; font-size: 25rpx; color: #777e8d; }
.post__action image { display: block; width: 38rpx; height: 38rpx; }
.post__action--liked { color: #d86152; }
.post__bookmark { justify-content: flex-end; }
.post__pressed { opacity: .65; }
</style>
