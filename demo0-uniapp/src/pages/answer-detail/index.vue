<template>
<view class="answer-page qa-page">
  <view class="qa-navbar">
    <QuantaNavbar title="回答详情" @metrics="onNavMetrics" @back="onBack" />
  </view>
  <view :style="'height: ' + (navBarTotal) + 'px;'" />
  <view v-if="invalidParams" class="answer-page__pad">
    <StateBlock type="invalidData" title="参数无效" description="缺少回答或问题编号" actionText="返回" @action="onInvalidAction" />
  </view>

  <view v-else-if="loading && !questionDetail" class="answer-page__pad">
    <FeedSkeleton variant="detail" :count="(1)" />
  </view>

  <view v-else-if="errorType" class="answer-page__pad">
    <StateBlock :type="(errorType)" :title="(stateTitle)" :description="(errorMessage)" :actionText="(stateActionText)" @action="onRetryLoad" />
  </view>

  <view v-else-if="questionDetail" class="answer-page__body">
    <view class="answer-page__question card">
      <AuthorRow compact :nickname="(questionDetail.authorName)" :avatarUrl="(questionDetail.authorAvatar)" :time="(questionDetail.createTime)" :quantaBatch="(questionDetail.quantaBatch || '')" :quantaDepartment="(questionDetail.quantaDepartment || '')" :userId="(questionDetail.authorId)" :clickable="(true)" @tapauthor="onQuestionAuthorTap" />
      <text v-if="questionDetail.title" class="answer-page__q-title">{{questionDetail.title}}</text>
      <text v-if="questionDetail.content" class="answer-page__q-content" user-select>{{questionDetail.content}}</text>
    </view>

    <view v-if="pinnedAnswer" class="answer-page__answers">
      <view class="answer-page__answer card">
        <view class="answer-page__badge">当前回答</view>
        <view class="answer-page__answer-head">
          <AuthorRow :nickname="(pinnedAnswer.authorName)" :avatarUrl="(pinnedAnswer.authorAvatar)" :time="(pinnedAnswer.createTime)" :quantaBatch="(pinnedAnswer.quantaBatch || '')" :userId="(pinnedAnswer.authorId)" :clickable="(true)" @tapauthor="onAnswerAuthorTap" />
          <text v-if="pinnedAnswer.isAccepted" class="answer-page__accepted">最佳回答</text>
        </view>
        <text class="answer-page__answer-content" user-select>{{pinnedAnswer.content}}</text>
        <button v-if="isQuestionAuthor && !pinnedAnswer.isAccepted" size="mini" :class="'detail-page__accept-btn ' + (acceptingAnswerId === pinnedAnswer.answerId ? 'detail-page__accept-btn--busy' : '')" hover-class="detail-page__accept-btn--hover" :disabled="(acceptingAnswerId !== null)" :data-answer-id="(pinnedAnswer.answerId)" @tap.stop="onAcceptAnswerTap">
          {{acceptingAnswerId === pinnedAnswer.answerId ? '处理中…' : '采纳'}}
        </button>
      </view>
    </view>

    <view class="answer-page__discuss card">
      <view class="answer-page__section answer-page__section--in-card">评论 · {{answerCommentCount}} 条</view>
      <CommentList id="answer-comments" reading-layout :focus-top-offset="(navBarTotal + 12)" :focus-comment-id="(focusedCommentId)" :items="(comments)" :loading="(commentLoading)" :initial-load-error="(commentInitialError)" :loading-more="(commentLoadingMore)" :load-more-error="(commentLoadMoreError)" :finished="(commentFinished)" empty-title="暂无评论" empty-desc="在回答下参与讨论" :default-reply-limit="(2)" @retry="onCommentRetry" @like="onCommentLike" @commentmore="onCommentMore" @reply="onCommentReply" @loadreplies="onCommentLoadReplies" @tapauthor="onAnswerAuthorTap" />

    </view>

    <view class="answer-page__fab-spacer" />

    <view class="qa-write-answer" hover-class="qa-write-answer--hover" @tap.stop="onPublishAnswerFabTap" aria-role="button" aria-label="发布回答">
      <text class="qa-write-answer__plus">＋</text>
      <text class="qa-write-answer__text">写回答</text>
    </view>

    <DetailActionBar v-if="pinnedAnswer" id="qa-actions" fixed reading-layout composer-placeholder="写评论…" :show-collect="(false)" :liked="(pinnedAnswer.liked)" :like-count="(pinnedAnswer.likeCount)" :comment-count="(answerCommentCount)" :loading="(answerLikeLoading)" @like="onAnswerDetailLike" @composeropen="openComposer" />

    <view v-if="composerVisible" class="comment-sheet">
      <view class="comment-sheet__mask" @tap="closeComposer" />
      <view class="comment-sheet__panel" @tap.stop="onComposerSheetPanelTap">
        <view class="comment-sheet__header">
          <text class="comment-sheet__title">{{replyTargetNick ? '回复评论' : '写评论'}}</text>
          <view class="comment-sheet__close" @tap="closeComposer" aria-role="button" aria-label="关闭评论输入">×</view>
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
  </view>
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
import QuantaNavbar from '../../components/quanta-navbar/index.vue';

const { state, methods } = useMigrationPage(definition);
const { navBarTotal, answerIdNum, questionIdNum, invalidParams, loading, errorType, stateTitle, errorMessage, stateActionText, refreshing, questionDetail, pinnedAnswer, otherAnswers, comments, commentLoading, commentInitialError, commentLoadingMore, commentLoadMoreError, commentFinished, commentPageNum, focusedCommentId, composerValue, composerSubmitting, replyPlaceholder, composerVisible, composerAutoFocus, replyTargetNick, answerCommentCount, answerLikeLoading, currentUserId, isQuestionAuthor, acceptingAnswerId, pendingSubmissionMessage } = toRefs(state);
const { onNavMetrics, onBack, onInvalidAction, onRetryLoad, onQuestionAuthorTap, onAnswerAuthorTap, onAcceptAnswerTap, onCommentRetry, onCommentLike, onCommentMore, onCommentReply, onCommentLoadReplies, onPublishAnswerFabTap, onAnswerDetailLike, openComposer, closeComposer, onComposerSheetPanelTap, onCancelReply, onComposerInput, onComposerSubmit } = methods;
</script>

<style>
@import '../../styles/detail-page-shared.css';
@import '../../styles/professional-qa-shared.css';

page { background: #f6f7f9; }
.answer-page__pad { padding: 28rpx; box-sizing: border-box; }
.answer-page__body { display: flex; flex-direction: column; gap: 24rpx; padding: 28rpx 28rpx 0; box-sizing: border-box; }
.answer-page__question { display: flex; flex-direction: column; gap: 16rpx; }
.answer-page__q-title { margin: 0; font-size: 34rpx; line-height: 1.5; word-break: break-word; }
.answer-page__q-content { margin: 0; color: #747b8a; font-size: 26rpx; line-height: 1.75; }
.answer-page__answers { display: flex; flex-direction: column; }
.answer-page__answer { display: flex; flex-direction: column; gap: 24rpx; }
.answer-page__badge { align-self: flex-start; padding: 0; border-radius: 0; background: transparent; color: #747b8a; font-size: 25rpx; }
.answer-page__answer-head { display: flex; align-items: center; justify-content: space-between; gap: 12rpx; }
.answer-page__answer-head author-row { flex: 1; min-width: 0; }
.answer-page__answer-content { font-size: 32rpx; line-height: 1.85; white-space: pre-wrap; word-break: break-word; }
.answer-page__discuss.card { padding: 0; overflow: hidden; }
.answer-page__section--in-card { margin: 0; padding: 28rpx 28rpx 0; color: #747b8a; font-size: 28rpx; line-height: 1.5; }
</style>
