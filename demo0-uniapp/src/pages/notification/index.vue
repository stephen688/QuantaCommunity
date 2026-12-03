<template>
<view class="nt-page">
  <view class="nt__ambient" aria-hidden="true"><view class="nt__orbit" /></view>
  <view class="nt__navbar" :style="'padding-top: ' + (statusBarHeight) + 'px; height: ' + (navBarTotal) + 'px;'">
    <view class="nt__brand" :style="'height: ' + (navBarHeight) + 'px; max-width: ' + (navContentWidth) + 'px;'">
      <image class="nt__logo" src="/static/images/quanta-mark-ref.png" mode="aspectFill" aria-hidden="true" />
      <text class="nt__brand-name">消息中心</text>
    </view>
  </view>
  <view class="nt" :style="'padding-top: ' + (navBarTotal) + 'px;'">
    <view class="nt__categories" aria-label="互动消息分类">
      <view v-for="(item, index) in categories" :key="(item.key ?? index)" class="nt__category" :data-category="(item.key)" @tap="onCategoryTap" hover-class="nt__pressed" role="button" :aria-label="(item.label + (item.badge ? '，' + item.badge + '条未读' : ''))">
        <view :class="'nt__category-icon nt__category-icon--' + (item.key)">
          <image class="nt__category-glyph" :src="'/static/pages/notification/assets/' + (item.key) + '.svg'" mode="aspectFit" aria-hidden="true" />
          <text v-if="item.badge" class="nt__badge">{{item.badge}}</text>
        </view>
        <text class="nt__category-label">{{item.label}}</text>
      </view>
    </view>
    <view class="nt__section"><text class="nt__section-title">审核通知</text><text class="nt__section-hint">浏览后自动已读</text></view>
    <view v-if="loading && !refreshing && list.length === 0" class="nt__list" aria-label="审核通知加载中">
      <view v-for="(item, index) in [1,2,3]" :key="(item ?? index)" class="nt__placeholder"><view class="nt__placeholder-icon" /><view class="nt__placeholder-lines"><view /><view /></view></view>
    </view>
    <view v-else-if="errorType && list.length === 0" class="nt__state">
      <StateBlock :type="(errorType)" variant="network" :title="(stateTitle)" :description="(errorMessage)" :actionText="(stateActionText)" @action="onStateAction" />
    </view>
    <view v-else-if="!loading && !errorType && list.length === 0" class="nt__empty">
      <image class="nt__empty-art" src="/static/pages/notification/assets/envelope.svg" mode="aspectFit" aria-hidden="true" />
      <text class="nt__empty-title">暂无审核通知</text>
      <view class="nt__empty-desc"><view>内容审核、身份认证与举报处理结果</view><view>会在这里提醒你</view></view>
    </view>
    <view v-else class="nt__list">
      <view v-for="(item, index) in list" :key="(item.id ?? index)" class="nt__observed" :data-id="(item.id)">
        <view class="nt__item" hover-class="nt__pressed" :data-id="(item.id)" :data-payload="(item.payload)" @tap="onItemTap" role="button" :aria-label="(item.typeDesc + '，' + item.content)">
          <view :class="'nt__audit-icon nt__audit-icon--' + (item.auditIcon)"><image :src="'/static/pages/notification/assets/' + (item.auditIcon) + '.svg'" mode="aspectFit" aria-hidden="true" /></view>
          <view class="nt__body">
            <view class="nt__head"><text class="nt__type">{{item.typeDesc || '审核结果'}}</text><text class="nt__time">{{item.timeText}}</text></view>
            <text class="nt__content">{{item.content}}</text>
            <text v-if="!item.read" class="nt__unread"><text class="nt__unread-dot" />未读</text>
          </view>
        </view>
      </view>
      <PageListFooter :visible="(list.length > 0)" :loading-more="(loadingMore)" :load-error="(loadMoreError)" :finished="(finished)" @retry="onFooterRetry" />
    </view>
    <view class="nt__safe-bottom" />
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
const { list, statusBarHeight, navBarHeight, navBarTotal, navContentWidth, safeBottom, tabBarHeight, categories, loading, refreshing, loadingMore, finished, errorType, errorMessage, stateTitle, stateActionText, page, pageSize, loadMoreError } = toRefs(state);
const { onCategoryTap, onStateAction, onItemTap, onFooterRetry } = methods;
</script>

<style>
/* 消息页局部主题，与首页一致。 */
page { background: #f6f7f9; }
.nt-page {
  --color-brand: #c94f00; --color-brand-light: #fff1e6; --color-brand-muted: rgba(255,103,0,.08);
  --color-cta: #ff6700; --color-bg: #f6f7f9; --color-link: #c94f00;
  --color-text-primary: #20243a; --color-text-secondary: #747b8a;
  position: relative; min-height: 100vh; background: #f6f7f9; color: #20243a;
}
.nt__ambient { position: absolute; top: 0; left: 0; right: 0; height: 420rpx; overflow: hidden; pointer-events: none; background: radial-gradient(ellipse at 70% 0%, rgba(255,216,181,.45), transparent 64%), linear-gradient(180deg, #fffaf7, #f6f7f9); }
.nt__orbit { position: absolute; right: -84rpx; top: -140rpx; width: 440rpx; height: 390rpx; border: 2rpx solid rgba(255,255,255,.7); border-radius: 50%; transform: rotate(-20deg); }
.nt__navbar { position: fixed; z-index: 100; top: 0; left: 0; right: 0; box-sizing: border-box; padding-left: 32rpx; background: rgba(255,248,243,.75); backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px); }
.nt__brand { display: flex; align-items: center; gap: 14rpx; }
.nt__logo { width: 58rpx; height: 58rpx; border-radius: 16rpx; flex-shrink: 0; background: #171717; }
.nt__brand-name { font-size: 36rpx; line-height: 1.2; font-weight: 600; white-space: nowrap; }
.nt { position: relative; z-index: 1; min-height: 100vh; box-sizing: border-box; }
.nt__categories { display: flex; padding: 28rpx 30rpx 24rpx; }
.nt__category { display: flex; flex: 1; min-width: 0; flex-direction: column; align-items: center; padding: 4rpx 0; }
.nt__category-icon { position: relative; display: flex; align-items: center; justify-content: center; width: 84rpx; height: 84rpx; border-radius: 25rpx; }
.nt__category-icon--like { background: #ffeded; }
.nt__category-icon--follow { background: #eaf1ff; }
.nt__category-icon--comment { background: #e9f6ef; }
.nt__category-glyph { width: 44rpx; height: 44rpx; }
.nt__category-label { margin-top: 14rpx; font-size: 26rpx; line-height: 1.35; font-weight: 500; color: #444b5d; }
.nt__badge { position: absolute; top: -7rpx; right: -10rpx; min-width: 28rpx; height: 28rpx; padding: 0 7rpx; box-sizing: border-box; border: 3rpx solid #fffaf7; border-radius: 18rpx; background: #f06c62; color: #fff; font-size: 18rpx; line-height: 22rpx; text-align: center; }
.nt__section { display: flex; justify-content: space-between; align-items: center; padding: 18rpx 32rpx; }
.nt__section-title { font-size: 28rpx; font-weight: 600; }
.nt__section-hint { font-size: 22rpx; color: #9298a5; }
.nt__list { padding: 0 20rpx; }
.nt__observed { margin-bottom: 16rpx; }
.nt__item { display: flex; align-items: flex-start; padding: 24rpx 22rpx; gap: 18rpx; border-radius: 22rpx; background: #fff; }
.nt__audit-icon { display: flex; align-items: center; justify-content: center; flex-shrink: 0; width: 64rpx; height: 64rpx; border-radius: 18rpx; background: #fff1e5; }
.nt__audit-icon image { width: 34rpx; height: 34rpx; }
.nt__audit-icon--shield { background: #edf6f1; }
.nt__audit-icon--report { background: #edf2fb; }
.nt__body { flex: 1; min-width: 0; }
.nt__head { display: flex; align-items: baseline; justify-content: space-between; gap: 12rpx; }
.nt__type { flex: 1; min-width: 0; font-size: 27rpx; line-height: 1.4; font-weight: 600; }
.nt__time { flex-shrink: 0; font-size: 21rpx; line-height: 1.5; color: #9ba1ad; }
.nt__content { display: -webkit-box; margin-top: 10rpx; color: #7b8190; font-size: 25rpx; line-height: 1.65; overflow: hidden; -webkit-line-clamp: 2; -webkit-box-orient: vertical; word-break: break-all; }
.nt__unread { display: inline-flex; align-items: center; gap: 5rpx; margin-top: 10rpx; padding: 1rpx 9rpx; border-radius: 9rpx; color: #d17742; background: #fff2e8; font-size: 19rpx; line-height: 1.5; }
.nt__unread-dot { width: 6rpx; height: 6rpx; border-radius: 50%; background: #e3935f; }
.nt__state { padding: 36rpx 28rpx 0; }
.nt__empty { display: flex; align-items: center; flex-direction: column; padding: 112rpx 32rpx 60rpx; text-align: center; }
.nt__empty-art { width: 180rpx; height: 160rpx; margin-bottom: 34rpx; }
.nt__empty-title { font-size: 30rpx; line-height: 1.5; font-weight: 600; color: #33394b; }
.nt__empty-desc { margin-top: 18rpx; font-size: 25rpx; line-height: 1.85; color: #8a909d; white-space: pre-line; }
.nt__safe-bottom { height: calc(132rpx + env(safe-area-inset-bottom)); }
.nt__pressed { opacity: .65; }
.nt__placeholder { display: flex; gap: 18rpx; padding: 24rpx 22rpx; margin-bottom: 16rpx; background: #fff; border-radius: 22rpx; }
.nt__placeholder-icon { width: 64rpx; height: 64rpx; flex-shrink: 0; border-radius: 18rpx; background: #f0f2f5; }
.nt__placeholder-lines { flex: 1; }
.nt__placeholder-lines view { height: 24rpx; margin: 4rpx 0 18rpx; border-radius: 8rpx; background: #f0f2f5; }
.nt__placeholder-lines view:first-child { width: 45%; }
</style>
