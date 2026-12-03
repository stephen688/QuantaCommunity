<template>
<view :class="'cc card ' + (isQuantaTheme ? 'cc--quanta' : '') + ' ' + (isSearchLayout ? 'cc--search' : '') + ' ' + (isSourceLayout ? 'cc--source' : '') + ' ' + (isAssetsLayout ? 'cc--assets' : '')" :hover-class="(showQuantaPresentation ? 'hover-opacity' : 'hover-scale')" @tap="onTap">
  <view v-if="auditLabel && !isAssetsLayout" :class="'cc__audit cc__audit--' + (auditTone)">{{auditLabel}}</view>
  <view v-if="showSearchAuthor" class="cc__search-head" @tap.stop="onSearchAuthorTap">
    <view class="cc__search-author">
      <image v-if="searchAuthorAvatar" class="cc__search-avatar" :src="(searchAuthorAvatar)" mode="aspectFill" />
      <view v-else class="cc__search-avatar cc__search-avatar--placeholder">
        <text>{{searchAuthorLetter}}</text>
      </view>
      <view class="cc__search-identity">
        <text class="cc__search-name">{{searchAuthorName}}</text>
        <text v-if="searchAuthorSubtitle" class="cc__search-subtitle">{{searchAuthorSubtitle}}</text>
      </view>
    </view>
    <view v-if="isAssetsLayout" class="cc__assets-meta">
      <text v-if="showSearchAuthorTime && searchAuthorTime" class="cc__search-time">{{searchAuthorTime}}</text>
      <text v-if="auditLabel" :class="'cc__audit cc__audit--' + (auditTone)">{{auditLabel}}</text>
    </view>
    <text v-else-if="showSearchAuthorTime && searchAuthorTime" class="cc__search-time">{{searchAuthorTime}}</text>
  </view>
  <AuthorRow v-else-if="showAuthor" :nickname="(item.authorName)" :avatarUrl="(item.authorAvatar || '')" :time="(item.createTime)" :quantaBatch="(item.quantaBatch || '')" :quantaDepartment="(item.quantaDepartment || '')" :userId="(item.authorId)" :clickable="(true)" @tapauthor="onAuthorRowTap" />

  <template v-if="isLife && isCompactLayout">
    <view class="cc__pro-main cc__compact-main">
      <view class="cc__pro-text">
        <view v-if="showSearchTitle" class="cc__title cc__title--search">
          <text v-for="(fragment, index) in titleFragments" :key="index" :class="(fragment.highlighted ? 'cc__highlight' : '')">{{fragment.text}}</text>
        </view>
        <view v-else-if="item.title" class="cc__title">{{item.title}}</view>
        <view v-if="authorUnderTitle && !showAuthor" class="cc__author-below">
          <AuthorRow :nickname="(item.authorName)" :avatarUrl="(item.authorAvatar || '')" :time="(item.createTime)" :quantaBatch="(item.quantaBatch || '')" :quantaDepartment="(item.quantaDepartment || '')" :userId="(item.authorId)" :clickable="(true)" :compact="(true)" @tapauthor="onAuthorRowTap" />
        </view>
        <view v-if="showSearchSummary" class="cc__summary cc__summary--search">
          <text v-for="(fragment, index) in summaryFragments" :key="index" :class="(fragment.highlighted ? 'cc__highlight' : '')">{{fragment.text}}</text>
        </view>
        <view v-else-if="showSummary && summary" class="cc__summary">{{summary}}</view>
      </view>
      <image v-if="imageList.length" class="cc__pro-thumb" :src="(imageList[0])" mode="aspectFill" lazy-load />
    </view>
    <view v-if="!showAuthor && !authorUnderTitle" class="cc__meta">
      <text class="cc__meta-name">{{item.authorName}}</text>
      <text v-if="metaTimeText" class="cc__meta-dot">·</text>
      <text v-if="metaTimeText" class="cc__meta-time">{{metaTimeText}}</text>
    </view>
  </template>

  <template v-else-if="isLife">
    <view v-if="showSearchTitle" class="cc__title cc__title--search">
      <text v-for="(fragment, index) in titleFragments" :key="index" :class="(fragment.highlighted ? 'cc__highlight' : '')">{{fragment.text}}</text>
    </view>
    <view v-else-if="item.title" class="cc__title">{{item.title}}</view>
    <view v-if="authorUnderTitle && !showAuthor" class="cc__author-below">
      <AuthorRow :nickname="(item.authorName)" :avatarUrl="(item.authorAvatar || '')" :time="(item.createTime)" :quantaBatch="(item.quantaBatch || '')" :quantaDepartment="(item.quantaDepartment || '')" :userId="(item.authorId)" :clickable="(true)" :compact="(true)" @tapauthor="onAuthorRowTap" />
    </view>
    <view v-if="showSearchSummary" class="cc__summary cc__summary--search">
      <text v-for="(fragment, index) in summaryFragments" :key="index" :class="(fragment.highlighted ? 'cc__highlight' : '')">{{fragment.text}}</text>
    </view>
    <view v-else-if="showSummary && summary" class="cc__summary">{{summary}}</view>
    <view v-if="isAssetsLayout && imageList.length" :class="'cc__assets-photos ' + (hasSingleImage ? 'cc__assets-photos--single' : '')">
      <view v-for="(photo, photoIndex) in assetImageList" :key="(photo ?? photoIndex)" class="cc__assets-photo-wrap">
        <image class="cc__assets-photo" :src="(photo)" mode="aspectFill" lazy-load />
        <text v-if="extraImageCount && photoIndex === 1" class="cc__assets-photo-count">+{{extraImageCount}}</text>
      </view>
    </view>
    <view v-else-if="hasSingleImage" class="cc__single">
      <image class="cc__single-img" :src="(imageList[0])" mode="aspectFill" lazy-load />
    </view>
    <scroll-view v-if="hasMultiImages && !isAssetsLayout" class="cc__gallery" scroll-x enhanced :show-scrollbar="(false)">
      <view class="cc__gallery-track">
        <image v-for="(item, index) in imageList" :key="(item ?? index)" class="cc__gallery-img" :src="(item)" mode="aspectFill" lazy-load />
      </view>
    </scroll-view>
    <view v-if="!showAuthor && !authorUnderTitle" class="cc__meta">
      <text class="cc__meta-name">{{item.authorName}}</text>
      <text v-if="metaTimeText" class="cc__meta-dot">·</text>
      <text v-if="metaTimeText" class="cc__meta-time">{{metaTimeText}}</text>
    </view>
  </template>

  <template v-else-if="isPro">
    <view class="cc__pro-main">
      <view class="cc__pro-text">
        <view v-if="showSearchTitle" class="cc__title cc__title--search">
          <text v-for="(fragment, index) in titleFragments" :key="index" :class="(fragment.highlighted ? 'cc__highlight' : '')">{{fragment.text}}</text>
        </view>
        <view v-else-if="item.title" class="cc__title">{{item.title}}</view>
        <view v-if="authorUnderTitle && !showAuthor" class="cc__author-below">
          <AuthorRow :nickname="(item.authorName)" :avatarUrl="(item.authorAvatar || '')" :time="(item.createTime)" :quantaBatch="(item.quantaBatch || '')" :quantaDepartment="(item.quantaDepartment || '')" :userId="(item.authorId)" :clickable="(true)" :compact="(true)" @tapauthor="onAuthorRowTap" />
        </view>
        <view v-if="showSearchSummary" class="cc__summary cc__summary--search">
          <text v-for="(fragment, index) in summaryFragments" :key="index" :class="(fragment.highlighted ? 'cc__highlight' : '')">{{fragment.text}}</text>
        </view>
        <view v-else-if="showSummary && summary" class="cc__summary">{{summary}}</view>
      </view>
      <image v-if="imageList.length" class="cc__pro-thumb" :src="(imageList[0])" mode="aspectFill" lazy-load />
    </view>
    <view v-if="showAnswer && !isSourceLayout" class="cc__answer">
      <text v-if="showQuantaPresentation">{{answerActionText}}</text>
      <text v-else>{{answerText}}</text>
      <text v-if="showQuantaPresentation" class="cc__answer-chevron" aria-hidden="true">›</text>
    </view>
    <view v-if="!showAuthor && !authorUnderTitle" class="cc__meta">
      <text class="cc__meta-name">{{item.authorName}}</text>
      <text v-if="metaTimeText" class="cc__meta-dot">·</text>
      <text v-if="metaTimeText" class="cc__meta-time">{{metaTimeText}}</text>
    </view>
  </template>

  <template v-else>
    <view class="cc__title">内容类型异常</view>
    <view class="cc__summary">无法展示该卡片</view>
  </template>

  <view v-if="isSourceLayout" class="cc__answer cc__source-action">
    <text>{{sourceActionText}}</text>
    <text class="cc__answer-chevron" aria-hidden="true">›</text>
  </view>

  <view v-if="showStats" class="cc__stats">
    <view class="cc__stats-left">
      <view :class="'cc__stat ' + (liked ? 'cc__stat--active' : '')" hover-class="hover-opacity" @tap.stop="onLikeTap">
        <image class="cc__stat-img" :src="(showQuantaPresentation ? (liked ? '/static/images/quanta-search/like-active.svg' : '/static/images/quanta-search/like.svg') : (liked ? '/static/images/detail-action-bar/like-active.svg' : '/static/images/detail-action-bar/like.svg'))" mode="aspectFit" aria-hidden="true" />
        <text class="cc__stat-num">{{likeText}}</text>
      </view>
      <view class="cc__stat cc__stat--comment" hover-class="hover-opacity" @tap.stop="onCommentTap">
        <image class="cc__stat-img" :src="(showQuantaPresentation ? '/static/images/quanta-search/comment.svg' : '/static/images/detail-action-bar/comment.svg')" mode="aspectFit" aria-hidden="true" />
        <text class="cc__stat-num">{{commentText}}</text>
      </view>
    </view>
    <view :class="'cc__stat cc__stat--collect ' + (collected ? 'cc__stat--collected' : '')" hover-class="hover-opacity" @tap.stop="onCollectTap">
      <image class="cc__stat-img" :src="(showQuantaPresentation ? (collected ? '/static/images/quanta-search/bookmark-active.svg' : '/static/images/quanta-search/bookmark.svg') : (collected ? '/static/images/detail-action-bar/collect-active.svg' : '/static/images/detail-action-bar/collect.svg'))" mode="aspectFit" aria-hidden="true" />
      <text v-if="!isSearchLayout && !isAssetsLayout" class="cc__stat-num">{{collectText}}</text>
    </view>
  </view>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../runtime/migration';
import definition from './index.controller';
import AuthorRow from '../author-row/index.vue';

const props = defineProps(migrationProps(definition));
const emit = defineEmits(["cardtap","tapauthor","interactionchange"]);

const { state, methods } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { isLife, isPro, imageList, hasSingleImage, hasMultiImages, summary, likeText, collectText, commentText, answerText, answerActionText, sourceActionText, showAnswer, metaTimeText, auditLabel, auditTone, liked, collected, likeLoading, collectLoading, isQuantaTheme, isSearchLayout, isSourceLayout, isAssetsLayout, showQuantaPresentation, assetImageList, extraImageCount, isCompactLayout, showSearchPresentation, showSearchAuthor, showSearchAuthorTime, searchAuthorName, searchAuthorLetter, searchAuthorAvatar, searchAuthorSubtitle, searchAuthorTime, showSearchTitle, showSearchSummary, showSummary, showStats, titleFragments, summaryFragments, item, showAuthor, authorUnderTitle, showAuditBadge, interactiveStats, theme, layout, highlightKeyword } = toRefs(state);
const { onTap, onSearchAuthorTap, onAuthorRowTap, onLikeTap, onCommentTap, onCollectTap } = methods;
</script>

<style scoped>
.cc {
  display: flex;
  flex-direction: column;
  gap: 18rpx;
  border: 1rpx solid var(--color-border, rgba(26, 29, 33, 0.08));
  box-sizing: border-box;
  padding: 28rpx;
  border-radius: 20rpx;
  background-color: var(--color-card-bg, #ffffff);
  box-shadow:
    0 2rpx 6rpx rgba(26, 29, 33, 0.03),
    0 8rpx 22rpx rgba(26, 29, 33, 0.06);
}


.cc__audit {
  align-self: flex-start;
  font-size: 22rpx;
  line-height: 1.3;
  padding: 4rpx 14rpx;
  border-radius: var(--radius-chip, 999rpx);
}

.cc__audit--pending {
  color: #c2410c;
  background-color: #fff7ed;
}

.cc__audit--approved {
  color: #166534;
  background-color: #f0fdf4;
}

.cc__audit--rejected {
  color: #dc2626;
  background-color: #fef2f2;
}

.cc__single {
  margin-top: 4rpx;
}

.cc__single-img {
  width: 100%;
  aspect-ratio: 16 / 10;
  border-radius: 12rpx;
  background-color: #f0ede7;
  object-fit: cover;
}

.cc__gallery {
  width: 100%;
  margin-top: 4rpx;
}

.cc__gallery-track {
  display: inline-flex;
  gap: 10rpx;
  white-space: nowrap;
}

.cc__gallery-img {
  width: 190rpx;
  height: 150rpx;
  border-radius: 10rpx;
  background-color: #f0ede7;
  flex-shrink: 0;
}

.cc__author-below {
  margin-top: 4rpx;
  align-self: stretch;
}

.cc__title {
  font-size: 32rpx;
  font-weight: 600;
  color: var(--color-text-primary, #1a1d21);
  line-height: 1.45;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
}

.cc__summary {
  font-size: 28rpx;
  color: var(--color-text-secondary, #5c6370);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
  overflow: hidden;
}

.cc__pro-main {
  display: flex;
  gap: 14rpx;
  align-items: flex-start;
}

.cc__pro-text {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 10rpx;
}

.cc__pro-thumb {
  width: 176rpx;
  height: 132rpx;
  border-radius: 10rpx;
  background-color: #f0ede7;
  flex-shrink: 0;
}

.cc__answer {
  font-size: 26rpx;
  color: var(--color-link, #5c6b62);
  font-weight: 500;
}

.cc__meta {
  display: flex;
  flex-direction: row;
  align-items: center;
  flex-wrap: wrap;
  gap: 8rpx;
  font-size: 24rpx;
  color: var(--color-text-tertiary, #8c939e);
}

.cc__meta-name {
  max-width: 280rpx;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--color-text-secondary, #5c6370);
}

.cc__meta-dot {
  color: var(--color-text-tertiary, #8c939e);
}

.cc__meta-time {
  color: var(--color-text-tertiary, #8c939e);
}

.cc__stats {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  margin-top: 14rpx;
  padding-top: 18rpx;
  border-top: 1rpx solid var(--color-divider, rgba(26, 29, 33, 0.06));
}

.cc__stats-left {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 28rpx;
}

.cc__stat {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 10rpx;
  padding: 10rpx 14rpx;
  margin-left: -14rpx;
  border-radius: 12rpx;
}

.cc__stat--collect {
  margin-left: 0;
  margin-right: -14rpx;
}


.cc__stat-img {
  width: 36rpx;
  height: 36rpx;
  flex-shrink: 0;
  display: block;
}

.cc__stat-num {
  font-size: 26rpx;
  color: var(--color-stat, #5c6370);
  line-height: 1;
}

.cc__stat--active .cc__stat-num {
  color: var(--color-like-active, #ef4444);
}

.cc__stat--collected .cc__stat-num {
  color: var(--color-favorite-active, #f59e0b);
}

/* Quanta search cards: compact reading surfaces used by search and sources. */
.cc--quanta {
  border-color: rgba(91, 103, 124, 0.045);
  border-radius: 24rpx;
  background: #fff;
  color: #20243a;
  box-shadow: 0 6rpx 28rpx rgba(44, 53, 72, 0.025);
}

.cc--quanta.cc--search {
  padding: 29rpx 29rpx 10rpx;
  gap: 0;
}

.cc--quanta.cc--source {
  padding: 30rpx 30rpx 14rpx;
  gap: 0;
}

.cc--quanta .cc__search-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16rpx;
  min-width: 0;
}

.cc--quanta .cc__search-author {
  display: flex;
  align-items: center;
  gap: 18rpx;
  min-width: 0;
  flex: 1;
}

.cc--quanta .cc__search-avatar {
  width: 67rpx;
  height: 67rpx;
  border-radius: 50%;
  flex-shrink: 0;
  background: #f1f2f5;
  display: block;
}

.cc--quanta .cc__search-avatar--placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #747b8a;
  font-size: 24rpx;
}

.cc--quanta .cc__search-identity {
  display: flex;
  flex-direction: column;
  gap: 6rpx;
  min-width: 0;
}

.cc--quanta .cc__search-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #20243a;
  font-size: 23rpx;
  line-height: 1.35;
  font-weight: 600;
}

.cc--quanta .cc__search-subtitle,
.cc--quanta .cc__search-time {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #858c99;
  font-size: 17rpx;
  line-height: 1.4;
}

.cc--quanta .cc__search-subtitle {
  max-width: 380rpx;
}

.cc--quanta .cc__search-time {
  flex-shrink: 0;
  padding-top: 4rpx;
}

.cc--quanta .cc__compact-main,
.cc--quanta .cc__pro-main {
  gap: 24rpx;
  margin-top: 27rpx;
}

.cc--quanta .cc__compact-main .cc__pro-text,
.cc--quanta .cc__pro-main .cc__pro-text {
  gap: 0;
}

.cc--quanta.cc--search .cc__title {
  font-size: 27rpx;
  line-height: 1.65;
}

.cc--quanta.cc--source .cc__title {
  font-size: 25rpx;
  line-height: 1.6;
}

.cc--quanta.cc--search .cc__summary,
.cc--quanta.cc--source .cc__summary {
  margin-top: 12rpx;
  font-size: 23rpx;
  line-height: 1.75;
}

.cc--quanta.cc--search .cc__pro-thumb {
  width: 150rpx;
  height: 150rpx;
  margin-top: 6rpx;
  border-radius: 16rpx;
}

.cc--quanta.cc--source .cc__pro-thumb {
  width: 120rpx;
  height: 120rpx;
  margin-top: 6rpx;
  border-radius: 16rpx;
}

.cc--quanta .cc__answer {
  display: inline-flex;
  align-items: center;
  gap: 8rpx;
  min-height: 61rpx;
  margin-top: 8rpx;
  font-size: 21rpx;
}

.cc--quanta .cc__answer-chevron {
  font-size: 30rpx;
  line-height: 1;
}

.cc--quanta .cc__title {
  color: #20243a;
  word-break: break-word;
}

.cc--quanta .cc__summary {
  color: #747b8a;
  line-height: 1.6;
  word-break: break-word;
}

.cc--quanta.cc--search .cc__summary {
  -webkit-line-clamp: 2;
}

.cc__title--search,
.cc__summary--search {
  word-break: break-word;
}

.cc__highlight {
  color: #c94f00;
  font-weight: 600;
}

.cc--quanta .cc__answer {
  color: #c94f00;
}

.cc--quanta.cc--source .cc__stats {
  display: none;
}

.cc--quanta.cc--source .cc__pro-main { margin-top: 21rpx; align-items: flex-start; }
.cc--quanta.cc--source .cc__pro-thumb { width: 115rpx; height: 115rpx; margin-top: 0; }
.cc--quanta.cc--source .cc__answer { margin-top: 0; }
.cc--quanta .cc__stats { margin-top: 10rpx; padding-top: 0; border-color: #f0f2f5; }
.cc--quanta .cc__stats-left { gap: 46rpx; }
.cc--quanta .cc__stat { min-width: 61rpx; min-height: 80rpx; padding: 0; margin: 0; gap: 13rpx; }
.cc--quanta .cc__stat--collect { justify-content: flex-end; }
.cc--quanta .cc__stat-img { width: 35rpx; height: 35rpx; }
.cc--quanta .cc__stat-num { font-size: 21rpx; color: #89909f; }

/* 个人内容列表复用 Quanta 作者行与操作栏，生活帖保留大图。 */
.cc--quanta.cc--assets { padding: 28rpx 28rpx 6rpx; gap: 0; border-radius: 30rpx; }
.cc--assets .cc__search-name { font-size: 25rpx; }
.cc--assets .cc__search-subtitle,
.cc--assets .cc__search-time { font-size: 20rpx; }
.cc--assets .cc__search-subtitle { max-width: 330rpx; }
.cc--assets .cc__assets-meta { display: flex; flex-direction: column; align-items: flex-end; gap: 10rpx; flex-shrink: 0; }
.cc--assets .cc__audit { align-self: flex-end; font-size: 20rpx; padding: 5rpx 16rpx; }
.cc--assets .cc__title { margin-top: 24rpx; font-size: 30rpx; line-height: 1.5; }
.cc--assets .cc__summary { margin-top: 12rpx; font-size: 25rpx; line-height: 1.65; -webkit-line-clamp: 2; }
.cc--assets .cc__pro-main { margin-top: 24rpx; gap: 20rpx; }
.cc--assets .cc__pro-main .cc__title { margin-top: 0; }
.cc--assets .cc__pro-thumb { width: 150rpx; height: 150rpx; border-radius: 16rpx; margin-top: 6rpx; }
.cc--assets .cc__answer { font-size: 24rpx; min-height: 64rpx; }
.cc--assets .cc__stats { margin-top: 18rpx; }
.cc--assets .cc__stat-num { font-size: 24rpx; }
.cc--assets .cc__stat--active .cc__stat-num { color: #ff6700; }
.cc--assets .cc__assets-photos { display: flex; gap: 12rpx; margin-top: 20rpx; }
.cc--assets .cc__assets-photo-wrap { position: relative; flex: 1; min-width: 0; height: 260rpx; overflow: hidden; border-radius: 14rpx; background: #f1f2f5; }
.cc--assets .cc__assets-photos--single .cc__assets-photo-wrap { height: 340rpx; }
.cc--assets .cc__assets-photo { display: block; width: 100%; height: 100%; }
.cc--assets .cc__assets-photo-count { position: absolute; right: 12rpx; bottom: 12rpx; padding: 3rpx 12rpx; border-radius: 12rpx; background: rgba(32, 36, 58, .55); color: #fff; font-size: 24rpx; }
</style>
