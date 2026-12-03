<template>
<view class="detail-page qa-page">
  <view class="qa-navbar">
    <QuantaNavbar title="专业详情" @metrics="onNavMetrics" @back="onBack" />
  </view>
  <view :style="'height: ' + (navBarTotal) + 'px;'" />
  <view v-if="invalidId" class="detail-page__pad">
    <StateBlock type="invalidData" title="内容参数无效" description="缺少或无效的内容编号" actionText="返回" @action="onDetailStateAction" />
  </view>

  <template v-else-if="typeMismatch && detail">
    <view class="detail-page__pad">
      <StateBlock type="invalidData" title="内容类型异常" description="该内容不是专业类，请从对应入口打开" actionText="返回" @action="onTypeMismatchAction" />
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
          <image v-for="(item, index) in detail.images" :key="(item ?? index)" class="detail-page__img" :src="(item)" mode="aspectFill" :data-url="(item)" lazy-load @tap="onPreviewImage" />
        </view>
      </view>

      <view class="detail-page__section">回答 · {{answers.length}} 条</view>

      <view v-if="answerLoading && answers.length === 0" class="detail-page__hint">加载回答中…</view>

      <view v-else-if="answerError" class="detail-page__pad-inner">
        <StateBlock type="network" title="回答加载失败" description="请稍后重试" actionText="重试" @action="onAnswerRetry" />
      </view>

      <view v-else-if="answers.length === 0" class="detail-page__pad-inner">
        <StateBlock type="empty" title="还没有回答" description="来写第一个回答" actionText="" />
      </view>

      <view v-else class="detail-page__answers">
        <view v-for="(item, index) in answers" :key="(item.answerId ?? index)" :class="'detail-page__ans card ' + (item.isAccepted ? 'detail-page__ans--accepted' : '')">
          <view v-if="item.authorId" class="detail-page__ans-head detail-page__ans-head--row">
            <view class="detail-page__ans-author">
              <AuthorRow :nickname="(item.authorName)" :avatarUrl="(item.authorAvatar)" time="" :userId="(item.authorId)" :clickable="(true)" @tapauthor="onAnswerAuthorTap" />
            </view>
            <text v-if="item.isAccepted" class="detail-page__badge--accepted">最佳回答</text>
            <view class="detail-page__ans-more" :data-answer-id="(item.answerId)" @tap.stop="onAnswerMore" aria-role="button" aria-label="回答更多操作">···</view>
          </view>
          <view v-else class="detail-page__ans-head">
            <text class="detail-page__ans-name">{{item.authorName}}</text>
            <text v-if="item.isAccepted" class="detail-page__badge--accepted">最佳回答</text>
            <view class="detail-page__ans-more" :data-answer-id="(item.answerId)" @tap.stop="onAnswerMore" aria-role="button" aria-label="回答更多操作">···</view>
          </view>
          <text v-if="item.quantaBatch" class="detail-page__ans-batch">{{item.quantaBatch}}</text>
          <view class="detail-page__ans-body-wrap" :data-answer-id="(item.answerId)" @tap.stop="onAnswerCardTap">
            <view class="detail-page__ans-body">{{item.content}}</view>
          </view>
          <button v-if="isQuestionAuthor && !item.isAccepted" size="mini" :class="'detail-page__accept-btn ' + (acceptingAnswerId === item.answerId ? 'detail-page__accept-btn--busy' : '')" hover-class="detail-page__accept-btn--hover" :disabled="(acceptingAnswerId !== null)" :data-answer-id="(item.answerId)" @tap.stop="onAcceptAnswerTap">
            {{acceptingAnswerId === item.answerId ? '处理中…' : '采纳'}}
          </button>
          <view class="detail-page__ans-foot">
            <text class="detail-page__ans-time">{{item.createTime}}</text>
            <view class="detail-page__ans-foot-right">
              <view class="detail-page__ans-stat detail-page__ans-stat--tap" hover-class="detail-page__ans-stat--hover" :data-answer-id="(item.answerId)" @tap.stop="onAnswerCommentTap" aria-role="button" aria-label="查看回答评论"><image class="detail-page__stat-icon" src="/static/images/detail-action-bar/comment.svg" mode="aspectFit" /><text>{{item.commentCount}}</text></view>
              <view :class="'detail-page__ans-like ' + (item.liked ? 'detail-page__ans-like--on' : '')" hover-class="detail-page__ans-like--hover" :data-answer-id="(item.answerId)" @tap.stop="onAnswerLike">
                <image class="detail-page__stat-icon" :src="(item.liked ? '/static/images/detail-action-bar/like-active.svg' : '/static/images/detail-action-bar/like.svg')" mode="aspectFit" />
                <text>{{item.likeCount}}</text>
              </view>
            </view>
          </view>
          <view class="detail-page__ans-entry" :data-answer-id="(item.answerId)" @tap.stop="onAnswerCardTap">
            <text class="detail-page__ans-entry-text">查看回答详情</text>
            <view class="detail-page__ans-chevron" />
          </view>
        </view>
      </view>

      <view class="detail-page__foot-spacer" />
    </view>

      <view v-if="detail && !typeMismatch" class="qa-write-answer" hover-class="qa-write-answer--hover" @tap.stop="onPublishAnswerFabTap" aria-role="button" aria-label="发布回答">
        <text class="qa-write-answer__plus">＋</text>
        <text class="qa-write-answer__text">写回答</text>
      </view>

    <DetailActionBar id="qa-actions" fixed reading-layout :liked="(detail.liked)" :collected="(detail.collected)" :like-count="(detail.likeCount)" :collect-count="(detail.collectCount)" :comment-count="(detail.commentCount)" composer-placeholder="在回答下评论…" :loading="(likeLoading || collectLoading)" @like="onDetailLike" @collect="onDetailCollect" @composeropen="onCommentEntryTap" />
  </template>
  <AuthInterceptModal />
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import DetailActionBar from '../../components/detail-action-bar/index.vue';
import StateBlock from '../../components/state-block/index.vue';
import AuthorRow from '../../components/author-row/index.vue';
import FeedSkeleton from '../../components/feed-skeleton/index.vue';
import AuthInterceptModal from '../../components/auth-intercept-modal/index.vue';
import QuantaNavbar from '../../components/quanta-navbar/index.vue';

const { state, methods } = useMigrationPage(definition);
const { navBarTotal, contentIdNum, detail, typeMismatch, loading, refreshing, errorType, errorMessage, stateTitle, stateActionText, invalidId, likeLoading, collectLoading, answers, answerLoading, answerError, contentDeleted, currentUserId, isQuestionAuthor, acceptingAnswerId } = toRefs(state);
const { onNavMetrics, onBack, onDetailStateAction, onTypeMismatchAction, onContentDeletedBack, onAuthorTap, onContentMore, onPreviewImage, onAnswerRetry, onAnswerAuthorTap, onAnswerMore, onAnswerCardTap, onAcceptAnswerTap, onAnswerCommentTap, onAnswerLike, onPublishAnswerFabTap, onDetailLike, onDetailCollect, onCommentEntryTap } = methods;
</script>

<style>
@import '../../styles/detail-page-shared.css';
@import '../../styles/professional-qa-shared.css';

page { background: #f6f7f9; }
.detail-page__pad, .detail-page__state, .detail-page__skel { padding: 28rpx; box-sizing: border-box; }
.detail-page__pad-inner { padding: 0; }
.detail-page__body { display: flex; flex-direction: column; gap: 24rpx; padding: 28rpx 28rpx 0; box-sizing: border-box; }
.detail-page__card { display: flex; flex-direction: column; gap: 20rpx; }
.detail-page__author-line { display: flex; align-items: flex-start; gap: 12rpx; }
.detail-page__author-line author-row { flex: 1; min-width: 0; }
.detail-page__more, .detail-page__ans-more { flex-shrink: 0; display: flex; align-items: center; justify-content: center; width: 64rpx; height: 64rpx; margin-right: -12rpx; color: #747b8a; font-size: 36rpx; letter-spacing: 2rpx; }
.detail-page__title { margin: 8rpx 0 0; font-size: 40rpx; line-height: 1.45; word-break: break-word; }
.detail-page__content { margin: 0; font-size: 30rpx; line-height: 1.85; }
.detail-page__imgs { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10rpx; }
.detail-page__imgs--two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.detail-page__imgs--single { grid-template-columns: minmax(0, 1fr); }
.detail-page__img { width: 100%; height: 206rpx; border-radius: 16rpx; background: #f1f2f5; }
.detail-page__imgs--two .detail-page__img { height: 286rpx; }
.detail-page__imgs--single .detail-page__img { height: 380rpx; }
.detail-page__section { margin: 12rpx 0 0; font-size: 34rpx; line-height: 1.45; }
.detail-page__hint { padding: 16rpx 0; color: #747b8a; font-size: 26rpx; }
.detail-page__answers { display: flex; flex-direction: column; gap: 24rpx; }
.detail-page__ans { display: flex; flex-direction: column; gap: 20rpx; }
.detail-page__ans-head { display: flex; align-items: center; gap: 12rpx; min-width: 0; }
.detail-page__ans-author { flex: 1; min-width: 0; }
.detail-page__ans-name { flex: 1; min-width: 0; font-size: 30rpx; font-weight: 600; word-break: break-word; }
.detail-page__ans-batch { margin-top: -12rpx; color: #9097a5; font-size: 24rpx; }
.detail-page__ans-body-wrap { display: block; overflow: hidden; }
.detail-page__ans-body { font-size: 30rpx; line-height: 1.85; max-height: calc(30rpx * 1.85 * 5); white-space: pre-wrap; }
.detail-page__ans-foot { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12rpx; }
.detail-page__ans-time { color: #9097a5; font-size: 23rpx; line-height: 1.5; }
.detail-page__ans-foot-right { display: flex; align-items: center; gap: 24rpx; }
.detail-page__ans-stat, .detail-page__ans-like { display: flex; align-items: center; gap: 8rpx; min-height: 72rpx; color: #747b8a; font-size: 24rpx; }
.detail-page__stat-icon { width: 34rpx; height: 34rpx; }
.detail-page__ans-like--on { color: #c94f00; }
.detail-page__ans-entry { display: flex; align-items: center; justify-content: center; gap: 16rpx; min-height: 80rpx; padding-top: 12rpx; border-top: 1rpx solid #edf0f5; }
.detail-page__ans-entry-text { color: #c94f00; font-size: 26rpx; font-weight: 500; }
.detail-page__ans-chevron { width: 12rpx; height: 12rpx; border-top: 2rpx solid #c94f00; border-right: 2rpx solid #c94f00; transform: rotate(45deg); }
.detail-page__ans-stat--hover, .detail-page__ans-like--hover { opacity: .72; }
</style>
