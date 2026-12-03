<template>
<view class="ni-page">
  <view class="ni__navbar" :style="'padding-top: ' + (statusBarHeight) + 'px; height: ' + (navBarTotal) + 'px;'">
    <view class="ni__nav-inner" :style="'height: ' + (navBarHeight) + 'px;'">
      <view class="ni__back" @tap="onBack" hover-class="ni__pressed" role="button" aria-label="返回消息中心"><view class="ni__back-chevron" /></view>
      <text class="ni__title" :style="'max-width: ' + (navTitleWidth) + 'px; font-size: ' + (titleFontSize) + 'px;'">{{title}}</text>
    </view>
  </view>
  <view class="ni" :style="'padding-top: ' + (navBarTotal) + 'px;'">
    <view :class="'ni__toolbar ' + (category === 'comment' ? 'ni__toolbar--tabs' : '')">
      <view v-if="filters.length" class="ni__tabs" aria-label="评论通知筛选">
        <view v-for="(item, index) in filters" :key="(item.key ?? index)" :class="'ni__tab ' + (filter === item.key ? 'ni__tab--active' : '')" :data-filter="(item.key)" @tap="onFilterTap" role="button" :aria-label="(item.label)">{{item.label}}</view>
      </view>
      <view :class="'ni__read-all ' + (!hasUnread || loading || readingAll ? 'ni__read-all--disabled' : '')" @tap="onReadAll" role="button" aria-label="将当前分类全部标记已读" :aria-disabled="(!hasUnread || loading || readingAll)">{{readingAll ? '处理中…' : '全部已读'}}</view>
    </view>
    <view v-if="loading && !list.length" class="ni__skeleton">
      <view v-for="(item, index) in [1,2,3,4]" :key="(item ?? index)" class="ni__skeleton-row"><view class="ni__skeleton-avatar" /><view class="ni__skeleton-copy"><view /><view /></view><view class="ni__skeleton-cover" /></view>
    </view>
    <view v-else-if="errorType && !list.length" class="ni__state"><StateBlock :type="(errorType)" variant="network" :title="(stateTitle)" :description="(errorMessage)" :actionText="(stateActionText)" @action="onStateAction" /></view>
    <view v-else-if="!visibleList.length" class="ni__empty">
      <image class="ni__empty-icon" src="/static/pages/notification/assets/envelope.svg" mode="aspectFit" aria-hidden="true" />
      <text class="ni__empty-title">{{filter === 'mention' ? '暂无@你的消息' : category === 'like' ? '暂无点赞通知' : category === 'follow' ? '暂无新增关注' : '暂无评论通知'}}</text>
      <text class="ni__empty-desc">{{filter === 'mention' ? '有人提到你时，会在这里提醒' : '新的互动消息会出现在这里'}}</text>
      <view v-if="list.length && !finished" class="ni__older" @tap="onFooterRetry" role="button">{{loadingMore ? '加载中…' : '查看更早通知'}}</view>
    </view>
    <view v-else class="ni__list">
      <view v-for="(item, index) in visibleList" :key="(item.id ?? index)" :class="'ni__row ' + (category === 'comment' ? 'ni__row--comment' : '')" :data-id="(item.id)" @tap="onItemTap" hover-class="ni__pressed" role="button" :aria-label="(item.actorName + '，' + item.eventText + '，' + item.timeText + (item.read ? '' : '，未读'))">
        <view class="ni__avatar-hit" @tap.stop="onActorTap" :data-id="(item.id)" role="button" :aria-label="('查看' + item.actorName + '的主页')">
          <image v-if="item.actorAvatar" class="ni__avatar" :src="(item.actorAvatar)" mode="aspectFill" />
          <view v-else class="ni__avatar ni__avatar--fallback"><text>{{item.actorLetter}}</text></view>
        </view>
        <view class="ni__body">
          <view :class="'ni__head ' + (category !== 'follow' ? 'ni__head--cover' : 'ni__head--follow')">
            <view class="ni__name-line"><text class="ni__name" @tap.stop="onActorTap" :data-id="(item.id)">{{item.actorName}}</text><view v-if="!item.read" class="ni__unread-dot" aria-label="未读" /><text v-if="category === 'comment' && item.actorIsAuthor" class="ni__author-tag">作者</text></view>
            <view class="ni__meta"><text>{{item.eventText}}</text><text class="ni__meta-time"> · {{item.timeText}}</text></view>
          </view>
          <view v-if="category === 'comment'" class="ni__comment-copy">
            <text v-if="item.commentText" class="ni__comment-text">{{item.commentText}}</text>
            <text v-else-if="item.targetError" class="ni__unavailable">{{item.targetError}}</text>
            <view v-else class="ni__comment-placeholder" />
          </view>
          <view v-if="item.quote && (category === 'comment' || item.type === 'LIKE_COMMENT')" class="ni__quote"><text>{{item.quote}}</text></view>
          <view v-if="category === 'comment' && item.target?.commentId" class="ni__actions">
            <view class="ni__action" @tap.stop="onReplyTap" :data-id="(item.id)" role="button" aria-label="回复这条评论"><image src="/static/pages/notification-interaction/assets/reply.svg" mode="aspectFit" /><text>回复</text></view>
            <view :class="'ni__action ' + (item.liked ? 'ni__action--liked' : '')" @tap.stop="onLikeTap" :data-id="(item.id)" role="button" :aria-label="(item.liked ? '取消点赞' : '点赞这条评论')"><image :src="'/static/pages/notification-interaction/assets/' + (item.liked ? 'heart-active' : 'heart') + '.svg'" mode="aspectFit" /><text>{{item.liked ? '已赞' : '赞'}}</text></view>
          </view>
        </view>
        <view v-if="category === 'follow'" :class="'ni__follow ' + (item.isFollowed || item.isSelf ? 'ni__follow--done' : '')" @tap.stop="onFollowTap" :data-id="(item.id)" role="button" :aria-disabled="(item.isFollowed || item.isSelf)" :aria-label="(item.isFollowed ? '已互关' : '回关' + item.actorName)">{{item.isSelf ? '本人' : item.isFollowed ? '已互关' : '回关'}}</view>
        <view v-else class="ni__cover" @tap.stop="onItemTap" :data-id="(item.id)" role="button" aria-label="查看对应帖子或评论">
          <image v-if="item.cover" :src="(item.cover)" mode="aspectFill" /><view v-else class="ni__cover-placeholder"><view /><view /><view /></view>
        </view>
      </view>
    </view>
    <PageListFooter v-if="!finished || loadingMore || loadMoreError" :visible="(list.length > 0)" :loading-more="(loadingMore)" :load-error="(loadMoreError)" :finished="(finished)" @retry="onFooterRetry" />
    <view v-else-if="visibleList.length" class="ni__end"><view /><text>没有更多通知了</text><view /></view>
    <view class="ni__safe-bottom" />
  </view>
  <AuthInterceptModal />
</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { useMigrationPage } from '../../runtime/migration';
import definition from './index.controller';
import StateBlock from '../../components/state-block/index.vue';
import PageListFooter from '../../components/page-list-footer/index.vue';
import AuthInterceptModal from '../../components/auth-intercept-modal/index.vue';

const { state, methods } = useMigrationPage(definition);
const { category, title, list, visibleList, filter, filters, statusBarHeight, navBarHeight, navBarTotal, navTitleWidth, titleFontSize, loading, refreshing, loadingMore, finished, loadMoreError, errorType, stateTitle, errorMessage, stateActionText, page, pageSize, hasUnread, readingAll, openingId, busyUserIds, busyCommentIds } = toRefs(state);
const { onBack, onFilterTap, onReadAll, onStateAction, onFooterRetry, onItemTap, onActorTap, onReplyTap, onLikeTap, onFollowTap } = methods;
</script>

<style>
page { background: #fff; color: #24242b; }
.ni-page { min-height: 100vh; background: #fff; }
.ni__navbar { position: fixed; left: 0; right: 0; top: 0; z-index: 30; box-sizing: border-box; background: linear-gradient(180deg, #fff3e9 0%, #fffaf6 76%, #fff 100%); }
.ni__nav-inner { position: relative; display: flex; justify-content: center; align-items: center; }
.ni__title { overflow: hidden; white-space: nowrap; font-weight: 600; line-height: 1.4; }
.ni__back { position: absolute; left: 8px; top: 0; width: 44px; height: 100%; display: flex; align-items: center; justify-content: center; }
.ni__back-chevron { width: 14px; height: 14px; border-left: 2px solid #24242b; border-bottom: 2px solid #24242b; transform: rotate(45deg); }
.ni { padding: 0 32rpx; box-sizing: border-box; }
.ni__toolbar { min-height: 76rpx; display: flex; align-items: center; justify-content: flex-end; gap: 12rpx; border-bottom: 1rpx solid #eeeef0; }
.ni__toolbar--tabs { justify-content: space-between; min-height: 94rpx; }
.ni__tabs { display: flex; gap: 42rpx; align-self: stretch; }
.ni__tab { position: relative; display: flex; align-items: center; font-size: 30rpx; color: #707078; white-space: nowrap; }
.ni__tab--active { font-weight: 600; color: #202026; }
.ni__tab--active::after { content: ''; position: absolute; bottom: 14rpx; height: 6rpx; border-radius: 6rpx; background: #ef792b; left: 0; right: 0; }
.ni__read-all { padding: 18rpx 0 18rpx 10rpx; font-size: 24rpx; line-height: 1.4; color: #787881; white-space: nowrap; }
.ni__read-all--disabled { color: #a1a1aa; }
.ni__row { position: relative; display: flex; align-items: flex-start; gap: 24rpx; padding: 28rpx 0; min-height: 176rpx; box-sizing: border-box; border-bottom: 1rpx solid #eeeef0; }
.ni__row--comment { min-height: 0; padding-top: 32rpx; padding-bottom: 36rpx; }
.ni__avatar-hit { flex: 0 0 84rpx; padding-top: 2rpx; }
.ni__avatar { display: block; width: 84rpx; height: 84rpx; border-radius: 50%; background: #f3f3f5; }
.ni__avatar--fallback { display: flex; justify-content: center; align-items: center; background: #f8eee4; color: #9d7152; font-size: 30rpx; font-weight: 500; }
.ni__body { flex: 1; min-width: 0; padding-top: 5rpx; }
.ni__head--cover { min-height: 84rpx; padding-right: 108rpx; }
.ni__head--follow { padding-right: 182rpx; }
.ni__name-line { display: flex; align-items: center; gap: 10rpx; min-width: 0; }
.ni__name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 30rpx; line-height: 1.4; font-weight: 600; }
.ni__unread-dot { flex-shrink: 0; width: 12rpx; height: 12rpx; background: #ee792d; border-radius: 50%; }
.ni__author-tag { flex-shrink: 0; font-size: 20rpx; line-height: 1.4; color: #aa7449; background: #fff1e5; padding: 3rpx 12rpx; border-radius: 22rpx; }
.ni__meta { margin-top: 9rpx; color: #8b8b93; font-size: 24rpx; line-height: 1.5; }
.ni__meta-time { white-space: nowrap; }
.ni__cover { position: absolute; right: 0; top: 30rpx; width: 84rpx; height: 84rpx; overflow: hidden; border-radius: 12rpx; background: #f4f4f6; }
.ni__cover image { width: 100%; height: 100%; display: block; }
.ni__cover-placeholder { padding: 20rpx 14rpx; }
.ni__cover-placeholder view { height: 5rpx; margin-bottom: 8rpx; background: #dedee3; border-radius: 4rpx; }
.ni__cover-placeholder view:last-child { width: 65%; }
.ni__follow { position: absolute; right: 0; top: 48rpx; min-width: 156rpx; height: 72rpx; box-sizing: border-box; border: 1rpx solid #ef792b; border-radius: 999rpx; display: flex; justify-content: center; align-items: center; padding: 0 18rpx; font-size: 28rpx; color: #d9661d; background: #fffaf6; }
.ni__follow--done { color: #8c8c94; border-color: #f4f4f6; background: #f4f4f6; }
.ni__comment-copy { margin-top: 16rpx; }
.ni__comment-text { display: block; font-size: 28rpx; line-height: 1.65; color: #303037; word-break: break-all; white-space: pre-wrap; }
.ni__quote { position: relative; margin-top: 16rpx; padding-left: 16rpx; font-size: 26rpx; line-height: 1.5; color: #909098; }
.ni__quote::before { position: absolute; content: ''; left: 0; top: 4rpx; bottom: 4rpx; width: 5rpx; border-radius: 4rpx; background: #dedee3; }
.ni__quote text { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ni__actions { display: flex; align-items: center; gap: 24rpx; margin-top: 24rpx; }
.ni__action { display: flex; justify-content: center; align-items: center; gap: 10rpx; min-width: 132rpx; min-height: 64rpx; padding: 0 20rpx; box-sizing: border-box; border-radius: 999rpx; font-size: 26rpx; color: #51515a; background: #f5f5f7; }
.ni__action image { width: 30rpx; height: 30rpx; }
.ni__action--liked { color: #cd6427; background: #fff2e8; }
.ni__unavailable { display: block; font-size: 26rpx; color: #9a9aa2; line-height: 1.6; }
.ni__pressed { opacity: .72; }
.ni__end { display: flex; align-items: center; justify-content: center; gap: 20rpx; padding: 32rpx 0 22rpx; color: #a1a1aa; font-size: 24rpx; }
.ni__end view { width: 60rpx; height: 1rpx; background: #eaeaf0; }
.ni__safe-bottom { height: calc(24rpx + env(safe-area-inset-bottom)); }
.ni__empty { min-height: 580rpx; display: flex; justify-content: center; align-items: center; flex-direction: column; padding: 32rpx; box-sizing: border-box; }
.ni__empty-icon { width: 156rpx; height: 156rpx; }
.ni__empty-title { margin-top: 24rpx; font-size: 30rpx; font-weight: 500; }
.ni__empty-desc { margin-top: 16rpx; font-size: 25rpx; color: #91919a; text-align: center; line-height: 1.6; }
.ni__older { margin-top: 30rpx; padding: 18rpx; color: #c76a2a; font-size: 26rpx; }
.ni__state { padding-top: 80rpx; }
.ni__skeleton-row { display: flex; align-items: center; gap: 24rpx; min-height: 176rpx; border-bottom: 1rpx solid #eeeef0; }
.ni__skeleton-avatar { width: 84rpx; height: 84rpx; border-radius: 50%; background: #f2f2f5; }
.ni__skeleton-copy { flex: 1; }
.ni__skeleton-copy view, .ni__comment-placeholder { height: 24rpx; background: #f2f2f5; border-radius: 8rpx; }
.ni__skeleton-copy view:first-child { width: 45%; margin-bottom: 16rpx; }
.ni__skeleton-copy view:last-child { width: 78%; }
.ni__skeleton-cover { width: 84rpx; height: 84rpx; border-radius: 12rpx; background: #f2f2f5; }
@media (max-width: 360px) { .ni { padding-left: 28rpx; padding-right: 28rpx; } .ni__tabs { gap: 32rpx; } .ni__toolbar--tabs .ni__read-all { font-size: 22rpx; } .ni__meta { font-size: 23rpx; } }
</style>
