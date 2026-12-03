<template>
<view class="detail-page">
  <view v-if="invalidId" class="detail-page__pad">
    <StateBlock type="invalidData" title="内容参数无效" description="缺少或无效的内容编号" actionText="返回" @action="onDetailStateAction" />
  </view>

  <template v-else-if="typeMismatch && detail">
    <view class="detail-page__pad">
      <StateBlock type="invalidData" title="内容类型异常" description="该内容不是生活类，请从对应入口打开" actionText="返回" @action="onTypeMismatchAction" />
    </view>
  </template>

  <view v-else-if="contentDeleted" class="detail-page__pad">
    <StateBlock type="empty" title="内容已删除" description="该内容已不存在或已被删除" actionText="回首页" @action="onContentDeletedBack" />
  </view>

  <view v-else-if="loading && !detail" class="detail-page__skel">
    <FeedSkeleton variant="detail" :count="(1)" />
  </view>

  <view v-else-if="errorType && !detail" class="detail-page__state">
    <StateBlock :type="(errorType)" :title="(stateTitle)" :description="(errorMessage)" :actionText="(stateActionText)" @action="onDetailStateAction" />
  </view>

  <template v-else-if="detail">
    <view class="detail-page__body content-reveal">
      <view class="detail-page__card card">
        <view class="detail-page__author-line">
        <AuthorRow :nickname="(detail.authorName)" :avatarUrl="(detail.authorAvatar)" :time="(detail.createTime)" :quantaBatch="(detail.quantaBatch || '')" :quantaDepartment="(detail.quantaDepartment || '')" :userId="(detail.authorId)" :clickable="(true)" @tapauthor="onAuthorTap" />
          <view class="detail-page__more hover-opacity" @tap.stop="onContentMore" aria-role="button" aria-label="更多操作">···</view>
        </view>
        <text v-if="detail.title" class="detail-page__title">{{detail.title}}</text>
        <text v-if="detail.content" class="detail-page__content" user-select>{{detail.content}}</text>
        <view v-if="detail.images && detail.images.length" :class="'detail-page__imgs ' + (detail.images.length === 1 ? 'detail-page__imgs--single' : detail.images.length === 2 || detail.images.length === 4 ? 'detail-page__imgs--two' : '')">
          <image v-for="(item, index) in detail.images" :key="(item ?? index)" class="detail-page__img" :src="(item)" mode="aspectFill" :data-url="(item)" @tap="onPreviewImage" />
        </view>
      </view>

      <view id="life-comments" class="detail-page__comments">
        <view class="detail-page__section">
          <view class="detail-page__section-label"><text>评论</text><text class="detail-page__comment-count">{{detail.commentCount || 0}}</text></view>
          <view class="detail-page__write-comment" @tap="openComposer" aria-role="button">写评论</view>
        </view>
      <CommentList reading-layout :focus-comment-id="(focusedCommentId)" :items="(comments)" :loading="(commentLoading)" :initial-load-error="(commentInitialError)" :loading-more="(commentLoadingMore)" :load-more-error="(commentLoadMoreError)" :finished="(commentFinished)" :default-reply-limit="(2)" empty-title="还没有评论" empty-desc="分享你的想法，聊聊这次生活分享" empty-action-text="写第一条评论" @emptyaction="openComposer" @retry="onCommentRetry" @like="onCommentLike" @commentmore="onCommentMore" @reply="onCommentReply" @loadreplies="onCommentLoadReplies" @tapauthor="onAuthorTap" />
      </view>

      <view class="detail-page__foot-spacer" />
    </view>

    <DetailActionBar fixed navigate-comments composer-placeholder="写评论…" :liked="(detail.liked)" :collected="(detail.collected)" :like-count="(detail.likeCount)" :collect-count="(detail.collectCount)" :comment-count="(detail.commentCount)" :loading="(likeLoading || collectLoading)" @like="onDetailLike" @collect="onDetailCollect" @composeropen="openComposer" @commenttap="onScrollToComments" />

    <view v-if="composerVisible" class="comment-sheet comment-sheet--reading">
      <view class="comment-sheet__mask" @tap="closeComposer" />
      <view class="comment-sheet__panel" @tap.stop="onComposerSheetPanelTap">
        <view class="comment-sheet__header">
          <text class="comment-sheet__title">{{replyTargetNick ? '回复评论' : '写评论'}}</text>
          <view class="comment-sheet__close" @tap="closeComposer" aria-role="button" aria-label="关闭评论输入"><view class="comment-sheet__close-icon" /></view>
        </view>
        <view v-if="replyTargetNick" class="comment-sheet__reply-bar">
          <text class="comment-sheet__reply-text">
            回复 <text class="comment-sheet__reply-nick">@{{replyTargetNick}}</text>
          </text>
          <text class="comment-sheet__reply-cancel" @tap="onCancelReply">取消</text>
        </view>
        <view v-if="pendingSubmissionMessage" class="comment-sheet__reply-bar">
          <text class="comment-sheet__reply-text">{{pendingSubmissionMessage}}</text>
        </view>
        <CommentComposer reading-layout :value="(composerValue)" :submitting="(composerSubmitting)" :placeholder="(replyPlaceholder)" :auto-focus="(composerAutoFocus)" :cursor-spacing="(48)" @input="onComposerInput" @submit="onComposerSubmit" />
      </view>
    </view>
  </template>
  <AuthInterceptModal />
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import DetailActionBar from '../../components/detail-action-bar/index.vue';
import CommentComposer from '../../components/comment-composer/index.vue';
import CommentList from '../../components/comment-list/index.vue';
import StateBlock from '../../components/state-block/index.vue';
import AuthorRow from '../../components/author-row/index.vue';
import FeedSkeleton from '../../components/feed-skeleton/index.vue';
import AuthInterceptModal from '../../components/auth-intercept-modal/index.vue';

const { state, methods } = useMigrationPage(definition);
const { contentIdNum, detail, typeMismatch, loading, refreshing, errorType, errorMessage, stateTitle, stateActionText, invalidId, likeLoading, collectLoading, comments, commentLoading, commentLoadingMore, commentLoadMoreError, commentInitialError, commentFinished, commentPageNum, focusedCommentId, composerValue, composerSubmitting, replyPlaceholder, composerVisible, composerAutoFocus, replyTargetNick, contentDeleted, currentUserId, pendingSubmissionMessage } = toRefs(state);
const { onDetailStateAction, onTypeMismatchAction, onContentDeletedBack, onAuthorTap, onContentMore, onPreviewImage, openComposer, onCommentRetry, onCommentLike, onCommentMore, onCommentReply, onCommentLoadReplies, onDetailLike, onDetailCollect, onScrollToComments, closeComposer, onComposerSheetPanelTap, onCancelReply, onComposerInput, onComposerSubmit } = methods;
</script>

<style>
@import '../../styles/detail-page-shared.css';

/* 与已调整的首页、关注、消息、发布页使用相同的局部 Quanta 主题。 */
page { background: #f6f7f9; }
.detail-page {
  --color-brand: #c94f00;
  --color-brand-light: #fff1e6;
  --color-cta: #ff6700;
  --color-bg: #f6f7f9;
  --color-link: #c94f00;
  --color-text-primary: #20243a;
  --color-text-secondary: #747b8a;
  --color-border: rgba(91, 103, 124, .045);
  --color-divider: #edf0f5;
  min-height: 100vh;
  box-sizing: border-box;
  background: linear-gradient(180deg, #fffaf7 0, #f6f7f9 440rpx);
  color: #20243a;
}
.detail-page__pad,
.detail-page__state,
.detail-page__skel { padding: 24rpx; box-sizing: border-box; }
.detail-page__body {
  padding: 16rpx 20rpx 0;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 20rpx;
}
.detail-page__card {
  display: flex;
  flex-direction: column;
  gap: 28rpx;
  padding: 32rpx 28rpx;
  border-radius: 24rpx;
  box-shadow: 0 6rpx 28rpx rgba(44, 53, 72, .025);
}
.detail-page__author-line { display: flex; align-items: flex-start; gap: 12rpx; }
.detail-page__author-line author-row { flex: 1; min-width: 0; }
.detail-page__more {
  flex-shrink: 0;
  width: 64rpx;
  min-height: 72rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 36rpx;
  font-weight: 600;
  color: var(--color-text-secondary);
  margin-right: -12rpx;
}
.detail-page__title {
  display: block;
  font-size: 38rpx;
  line-height: 1.5;
  font-weight: 600;
  margin: 4rpx 0 0;
  word-break: break-word;
}
.detail-page__content { display: block; font-size: 32rpx; line-height: 1.85; margin: 0; }
.detail-page__imgs { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10rpx; }
.detail-page__imgs--two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.detail-page__imgs--single { grid-template-columns: minmax(0, 1fr); }
.detail-page__img { display: block; width: 100%; height: 208rpx; border-radius: 14rpx; }
.detail-page__imgs--two .detail-page__img { height: 292rpx; }
.detail-page__imgs--single .detail-page__img { height: 420rpx; }
.detail-page__comments {
  background: var(--color-card-bg);
  border: 1rpx solid var(--color-border);
  border-radius: 24rpx;
  overflow: hidden;
}
.detail-page__section {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  margin: 0;
  padding: 20rpx 28rpx 8rpx;
  font-size: 32rpx;
}
.detail-page__section-label { display: flex; align-items: baseline; gap: 12rpx; }
.detail-page__comment-count { font-size: 26rpx; font-weight: 400; color: var(--color-text-secondary); }
.detail-page__write-comment {
  min-height: 80rpx;
  display: flex;
  align-items: center;
  font-size: 26rpx;
  font-weight: 500;
  color: var(--color-brand);
}
.comment-sheet--reading .comment-sheet__panel { max-height: 80vh; border-radius: 32rpx 32rpx 0 0; }
.comment-sheet__header { display: flex; align-items: center; justify-content: space-between; gap: 20rpx; padding: 20rpx 28rpx 0; }
.comment-sheet__title { font-size: 32rpx; font-weight: 600; color: var(--color-text-primary); }
.comment-sheet__close {
  width: 88rpx;
  height: 88rpx;
  margin-right: -16rpx;
  display: flex;
  align-items: center;
  justify-content: center;
}
.comment-sheet__close-icon { position: relative; width: 28rpx; height: 28rpx; }
.comment-sheet__close-icon::before,
.comment-sheet__close-icon::after {
  content: '';
  position: absolute;
  top: 13rpx;
  left: 0;
  width: 28rpx;
  height: 3rpx;
  border-radius: 2rpx;
  background: var(--color-text-secondary);
  transform: rotate(45deg);
}
.comment-sheet__close-icon::after { transform: rotate(-45deg); }
.comment-sheet--reading .comment-sheet__reply-bar { padding: 0 28rpx 8rpx; }
.comment-sheet--reading .comment-sheet__reply-cancel { padding: 16rpx 0 16rpx 16rpx; }
@media (prefers-reduced-motion: reduce) {
  .comment-sheet--reading .comment-sheet__mask,
  .comment-sheet--reading .comment-sheet__panel { animation: none; }
}
</style>
