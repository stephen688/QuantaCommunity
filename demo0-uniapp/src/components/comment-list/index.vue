<template>
<view :class="'cl ' + (readingLayout ? 'cl--reading' : '')">
  <view v-if="initialLoading" class="cl__loading">加载评论中…</view>

  <view v-else-if="showInitialError" class="cl__state">
    <StateBlock type="network" title="评论加载失败" description="点一下重新加载评论" actionText="重新加载" @action="onFooterRetry" />
  </view>

  <view v-else-if="showEmpty" class="cl__state">
    <StateBlock type="empty" :title="(emptyTitle)" :description="(emptyDesc)" :actionText="(emptyActionText)" @action="onEmptyAction" />
  </view>

  <template v-else>
    <view class="cl__list">
      <view v-for="(item, index) in rows" :key="(item._rowKey ?? index)" :id="'cl-comment-' + (item.commentId)" :class="'cl__item card ' + (focusCommentId === item.commentId ? 'cl__item--focused' : '')" @longpress="onLongPressMore" :data-id="(item.commentId)" :data-user-id="(item.userId)" data-depth="0">
        <view class="cl__avatar-btn" hover-class="cl__avatar-btn--hover" @tap.stop="onAuthorTap" @longpress.stop="onStopLongPress" :data-user-id="(item.userId)">
          <image v-if="item.avatarUrl" class="cl__avatar" :src="(item.avatarUrl)" mode="aspectFill" />
          <view v-else class="cl__avatar cl__avatar--ph" aria-hidden="true">
            <text class="cl__avatar-letter">{{item._letter}}</text>
          </view>
        </view>
        <view class="cl__body">
          <view class="cl__head">
            <text class="cl__name cl__name--link" hover-class="cl__name--hover" @tap.stop="onAuthorTap" @longpress.stop="onStopLongPress" :data-user-id="(item.userId)">{{item._displayName}}</text>
            <text v-if="item.isBot" class="cl__ai-badge">AI</text>
            <text class="cl__time">{{item._timeText}}</text>
          </view>
          <text class="cl__content" user-select>{{item.content}}</text>
          <view class="cl__foot">
            <text class="cl__reply" hover-class="cl__reply--hover" @tap.stop="onReplyTap" @longpress.stop="onStopLongPress" :data-comment-id="(item.commentId)" :data-user-id="(item.userId)" :data-nick-name="(item._displayName)">回复</text>
            <view :class="'cl__like ' + (item.liked ? 'cl__like--on' : '')" hover-class="cl__like--hover" @tap.stop="onLikeTap" @longpress.stop="onStopLongPress" :data-id="(item.commentId)">
              <image v-if="readingLayout" class="cl__like-img" :src="(item.liked ? '/static/pages/home/components/feed-card/assets/like-active.svg' : '/static/pages/home/components/feed-card/assets/like.svg')" mode="aspectFit" aria-hidden="true" />
              <view v-else class="cl__like-icon" aria-hidden="true" />
              <text class="cl__like-num">{{item._likeText}}</text>
            </view>
            <text v-if="showMore" class="cl__more" @tap.stop="onMoreTap" @longpress.stop="onStopLongPress" :data-id="(item.commentId)" :data-user-id="(item.userId)">更多</text>
          </view>
          <view v-if="item._collapsedReplies && item._collapsedReplies.length" class="cl__replies">
            <view v-for="(reply, replyIndex) in item._showExpanded ? item._expandedReplies : item._collapsedReplies" :key="(reply._rowKey ?? replyIndex)" :id="'cl-comment-' + (reply.commentId)" :class="'cl__reply-row ' + (focusCommentId === reply.commentId ? 'cl__reply-row--focused' : '')" @longpress.stop="onLongPressMore" :data-id="(reply.commentId)" :data-user-id="(reply.userId)" data-depth="1">
              <view class="cl__avatar-btn cl__avatar-btn--reply" hover-class="cl__avatar-btn--hover" @tap.stop="onAuthorTap" @longpress.stop="onStopLongPress" :data-user-id="(reply.userId)">
                <image v-if="reply.avatarUrl" class="cl__reply-avatar" :src="(reply.avatarUrl)" mode="aspectFill" />
                <view v-else class="cl__reply-avatar cl__reply-avatar--ph" aria-hidden="true">
                  <text class="cl__reply-avatar-letter">{{reply._letter}}</text>
                </view>
              </view>
              <view class="cl__reply-main">
                <view class="cl__reply-meta">
                  <text class="cl__reply-author cl__name--link" hover-class="cl__name--hover" @tap.stop="onAuthorTap" @longpress.stop="onStopLongPress" :data-user-id="(reply.userId)">{{reply._displayName}}</text>
                  <text v-if="reply.isBot" class="cl__ai-badge">AI</text>
                  <template v-if="reply.replyNickName">
                    <text class="cl__reply-to"> 回复 </text>
                    <text class="cl__reply-to-name">{{reply.replyNickName}}</text>
                  </template>
                  <text class="cl__reply-time">{{reply._timeText}}</text>
                </view>
                <text class="cl__reply-body" user-select>{{reply.content}}</text>
                <view class="cl__reply-foot">
                  <text class="cl__reply-foot-link" hover-class="cl__reply-foot-link--hover" @tap.stop="onReplyTap" @longpress.stop="onStopLongPress" :data-comment-id="(reply.commentId)" :data-user-id="(reply.userId)" :data-nick-name="(reply._displayName)">回复</text>
                  <view :class="'cl__like cl__like--sm ' + (reply.liked ? 'cl__like--on' : '')" hover-class="cl__like--hover" @tap.stop="onLikeTap" @longpress.stop="onStopLongPress" :data-id="(reply.commentId)">
                    <image v-if="readingLayout" class="cl__like-img" :src="(reply.liked ? '/static/pages/home/components/feed-card/assets/like-active.svg' : '/static/pages/home/components/feed-card/assets/like.svg')" mode="aspectFit" aria-hidden="true" />
                    <view v-else class="cl__like-icon" aria-hidden="true" />
                    <text class="cl__like-num">{{reply._likeText}}</text>
                  </view>
                </view>
              </view>
            </view>
          </view>
          <view v-if="item._replyLoadError" class="cl__reply-err" hover-class="cl__reply-err--hover" :data-comment-id="(item.commentId)" @tap.stop="onRetryReplies" @longpress.stop="onStopLongPress">
            <text class="cl__reply-err-text">回复加载失败，点此重试</text>
          </view>
          <view v-else-if="item._hasMoreReplies || item._replyLoading" :class="'cl__toggle ' + (item._replyLoading ? 'cl__toggle--loading' : '')" hover-class="cl__toggle--hover" :data-key="(item._rowKey)" :data-comment-id="(item.commentId)" :data-expanded="(item._showExpanded)" @tap.stop="onToggleReplies" @longpress.stop="onStopLongPress">
            <text class="cl__toggle-text">{{item._expandText}}</text>
            <view v-if="readingLayout && !item._replyLoading" :class="'cl__toggle-chevron ' + (item._showExpanded ? 'cl__toggle-chevron--up' : '')" aria-hidden="true" />
          </view>
        </view>
      </view>
    </view>
    <PageListFooter :visible="(showFooter)" :loading-more="(loadingMore)" :load-error="(loadMoreError)" :finished="(finished)" @retry="onFooterRetry" />
  </template>
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../runtime/migration';
import definition from './index.controller';
import StateBlock from '../state-block/index.vue';
import PageListFooter from '../page-list-footer/index.vue';

const props = defineProps(migrationProps(definition));
const emit = defineEmits(["like","retry","emptyaction","commentmore","tapauthor","reply","loadreplies","togglereplies"]);

const { state, methods } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { rows, expandedMap, initialLoading, showEmpty, showInitialError, showFooter, lastFocusedComment, items, loading, loadingMore, initialLoadError, loadMoreError, finished, emptyTitle, emptyDesc, emptyActionText, footerVisible, showMore, enableLongPressMore, defaultReplyLimit, readingLayout, focusCommentId, focusTopOffset } = toRefs(state);
const { onFooterRetry, onEmptyAction, onLongPressMore, onAuthorTap, onStopLongPress, onReplyTap, onLikeTap, onMoreTap, onRetryReplies, onToggleReplies } = methods;
</script>

<style scoped>
.cl {
  display: flex;
  flex-direction: column;
  gap: 20rpx;
  padding: 0 0 24rpx;
  box-sizing: border-box;
}

.cl__loading {
  text-align: center;
  font-size: 26rpx;
  color: var(--color-text-tertiary, #8f959e);
  padding: 32rpx 0 48rpx;
}

.cl__state {
  padding: 8rpx 0 32rpx;
}

.cl__list {
  display: flex;
  flex-direction: column;
  gap: 20rpx;
}

.cl__item {
  display: flex;
  flex-direction: row;
  align-items: flex-start;
  gap: 16rpx;
  padding: 20rpx 24rpx;
}

.cl__avatar-btn {
  flex-shrink: 0;
  border-radius: 50%;
}

.cl__avatar-btn--hover {
  opacity: 0.82;
}

.cl__avatar-btn--reply {
  align-self: flex-start;
}

.cl__avatar {
  width: 72rpx;
  height: 72rpx;
  border-radius: 50%;
  flex-shrink: 0;
  background-color: #f0ede7;
}

.cl__avatar--ph {
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(145deg, #f0ede7 0%, #e5dfd4 100%);
}

.cl__avatar-letter {
  font-size: 28rpx;
  font-weight: 600;
  color: var(--color-text-secondary, #646a73);
}

.cl__body {
  flex: 1;
  min-width: 0;
}

.cl__head {
  display: flex;
  flex-direction: row;
  align-items: baseline;
  justify-content: space-between;
  gap: 12rpx;
  margin-bottom: 8rpx;
}

.cl__name {
  font-size: 28rpx;
  font-weight: 600;
  color: var(--color-text-primary, #1f2329);
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cl__name--link {
  color: var(--color-brand, #1e5a4c);
}

.cl__name--hover {
  opacity: 0.72;
}

.cl__ai-badge {
  flex-shrink: 0;
  padding: 2rpx 8rpx;
  border-radius: 999rpx;
  color: #ffffff;
  background-color: var(--color-cta, #1e5a4c);
  font-size: 18rpx;
  line-height: 24rpx;
  font-weight: 600;
}

.cl__time {
  flex-shrink: 0;
  font-size: 22rpx;
  color: var(--color-text-tertiary, #8f959e);
}

.cl__content {
  display: block;
  font-size: 28rpx;
  line-height: 1.55;
  color: var(--color-text-primary, #1f2329);
  word-break: break-word;
}

.cl__foot {
  margin-top: 12rpx;
  display: flex;
  flex-direction: row;
  align-items: center;
  flex-wrap: wrap;
  gap: 8rpx 20rpx;
}

.cl__reply {
  font-size: 24rpx;
  color: var(--color-link, #5c6b62);
  padding: 6rpx 0;
}

.cl__reply--hover {
  opacity: 0.85;
}

.cl__like {
  display: inline-flex;
  flex-direction: row;
  align-items: center;
  gap: 8rpx;
  padding: 6rpx 12rpx 6rpx 0;
}

.cl__like--hover {
  opacity: 0.85;
}

.cl__like-icon {
  width: 12rpx;
  height: 18rpx;
  border-radius: 3rpx 3rpx 5rpx 5rpx;
  background: var(--color-stat, #5c6370);
  position: relative;
  margin-right: 8rpx;
  transform: rotate(4deg);
  box-sizing: border-box;
  border: none;
}

.cl__like-icon::before {
  content: '';
  position: absolute;
  bottom: 5rpx;
  left: -10rpx;
  width: 12rpx;
  height: 16rpx;
  background: var(--color-stat, #5c6370);
  border-radius: 6rpx 2rpx 2rpx 6rpx;
  transform: rotate(-22deg);
}

.cl__like--on .cl__like-icon,
.cl__like--on .cl__like-icon::before {
  background: var(--color-stat-active, #1e5a4c);
}

.cl__like-num {
  font-size: 24rpx;
  color: var(--color-stat, #5c6370);
}

.cl__like--on .cl__like-num {
  color: var(--color-stat-active, #1e5a4c);
}

.cl__more {
  font-size: 24rpx;
  color: var(--color-text-tertiary, #8f959e);
  padding: 6rpx 4rpx;
}

.cl__replies {
  margin-top: 12rpx;
  margin-left: 48rpx;
  padding: 14rpx 16rpx;
  border-radius: 14rpx;
  background: rgba(30, 90, 76, 0.06);
  border: 1rpx solid var(--color-divider);
  border-left: 3rpx solid var(--color-divider, rgba(26, 29, 33, 0.06));
  display: flex;
  flex-direction: column;
  gap: 16rpx;
  box-sizing: border-box;
}

.cl__reply-row {
  display: flex;
  flex-direction: row;
  align-items: flex-start;
  gap: 12rpx;
  min-height: 88rpx;
  box-sizing: border-box;
}

.cl__reply-avatar {
  width: 56rpx;
  height: 56rpx;
  border-radius: 50%;
  flex-shrink: 0;
  background-color: #f0ede7;
}

.cl__reply-avatar--ph {
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(145deg, #f0ede7 0%, #e5dfd4 100%);
}

.cl__reply-avatar-letter {
  font-size: 22rpx;
  font-weight: 600;
  color: var(--color-text-secondary, #646a73);
}

.cl__reply-main {
  flex: 1;
  min-width: 0;
}

.cl__reply-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4rpx 8rpx;
  margin-bottom: 6rpx;
}

.cl__reply-author {
  font-size: 24rpx;
  font-weight: 600;
  color: var(--color-text-primary, #1f2329);
}

.cl__reply-to {
  font-size: 22rpx;
  color: var(--color-text-tertiary, #8f959e);
}

.cl__reply-to-name {
  font-size: 24rpx;
  font-weight: 500;
  color: var(--color-text-secondary, #646a73);
}

.cl__reply-time {
  margin-left: auto;
  font-size: 20rpx;
  color: var(--color-text-tertiary, #8f959e);
  flex-shrink: 0;
}

.cl__reply-body {
  display: block;
  font-size: 26rpx;
  line-height: 1.5;
  color: var(--color-text-primary, #1f2329);
  word-break: break-word;
}

.cl__reply-foot {
  margin-top: 8rpx;
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 16rpx 24rpx;
}

.cl__reply-foot-link {
  font-size: 22rpx;
  color: var(--color-link, #5c6b62);
}

.cl__reply-foot-link--hover {
  opacity: 0.85;
}

.cl__reply-err--hover {
  opacity: 0.85;
}

.cl__like--sm {
  padding: 4rpx 0;
}

.cl__like--sm .cl__like-icon {
  width: 10rpx;
  height: 16rpx;
  margin-right: 6rpx;
}

.cl__like--sm .cl__like-icon::before {
  width: 10rpx;
  height: 14rpx;
  left: -8rpx;
  bottom: 4rpx;
}

.cl__like--sm .cl__like-num {
  font-size: 22rpx;
}

.cl__toggle {
  margin-top: 10rpx;
  min-height: 64rpx;
  display: flex;
  align-items: center;
}

.cl__toggle--hover {
  opacity: 0.85;
}

.cl__toggle-text {
  font-size: 24rpx;
  color: var(--color-link, #5c6b62);
}

.cl__toggle--loading {
  opacity: 0.72;
}

.cl__reply-err {
  margin-top: 10rpx;
  padding: 8rpx 0;
  min-height: 64rpx;
  display: flex;
  align-items: center;
}

.cl__reply-err-text {
  font-size: 24rpx;
  color: var(--color-danger, #c43d3d);
}

/* 生活详情阅读布局：以轻分隔组织讨论，保留回复正文的宽度。 */
.cl--reading {
  --color-brand: #c94f00; --color-cta: #ff6700; --color-link: #c94f00;
  --color-text-primary: #20243a; --color-text-secondary: #747b8a; --color-divider: #edf0f5;
  gap: 0; padding-bottom: 12rpx;
}
.cl--reading .cl__list { gap: 0; padding: 0 28rpx; }
.cl--reading .cl__item { padding: 28rpx 0; gap: 16rpx; border: 0; border-radius: 0; background: transparent; }
.cl--reading .cl__item + .cl__item { border-top: 1rpx solid var(--color-divider); }
.cl--reading .cl__avatar { display: block; width: 64rpx; height: 64rpx; }
.cl--reading .cl__avatar--ph { display: flex; }
.cl--reading .cl__head { margin-bottom: 12rpx; }
.cl--reading .cl__name--link { color: #575f70; }
.cl--reading .cl__like-img { display: block; width: 30rpx; height: 30rpx; }
.cl--reading .cl__content { font-size: 30rpx; line-height: 1.8; white-space: pre-wrap; }
.cl--reading .cl__foot { margin-top: 4rpx; gap: 16rpx; }
.cl--reading .cl__reply,
.cl--reading .cl__reply-foot-link { min-height: 72rpx; display: flex; align-items: center; padding: 0 20rpx 0 0; font-size: 24rpx; }
.cl--reading .cl__like { min-height: 72rpx; padding: 0 12rpx; }
.cl--reading .cl__replies { margin: 8rpx 0 0; padding: 20rpx 16rpx; gap: 0; background: #f6f7f9; border: 0; border-radius: 16rpx; }
.cl--reading .cl__reply-row + .cl__reply-row { padding-top: 20rpx; margin-top: 12rpx; border-top: 1rpx solid var(--color-divider); }
.cl--reading .cl__reply-avatar { display: block; width: 44rpx; height: 44rpx; }
.cl--reading .cl__reply-avatar--ph { display: flex; }
.cl--reading .cl__reply-meta { gap: 6rpx 8rpx; margin-bottom: 10rpx; }
.cl--reading .cl__reply-author,
.cl--reading .cl__reply-to-name { max-width: 100%; word-break: break-word; }
.cl--reading .cl__reply-time { margin-left: 0; }
.cl--reading .cl__reply-body { font-size: 28rpx; line-height: 1.8; white-space: pre-wrap; }
.cl--reading .cl__reply-foot { margin-top: 0; }
.cl--reading .cl__toggle { gap: 16rpx; min-height: 88rpx; margin-top: 0; }
.cl--reading .cl__toggle-text { color: var(--color-brand); font-weight: 500; }
.cl__toggle-chevron { width: 12rpx; height: 12rpx; margin-top: -6rpx; border-right: 2rpx solid var(--color-brand); border-bottom: 2rpx solid var(--color-brand); transform: rotate(45deg); }
.cl__toggle-chevron--up { margin-top: 6rpx; transform: rotate(225deg); }
.cl--reading .cl__reply-err { min-height: 88rpx; }
.cl__item--focused, .cl--reading .cl__item--focused { background: #fff4e9; border-radius: 12rpx; }
.cl__reply-row--focused { background: #fff0e0; border-radius: 10rpx; }
</style>
