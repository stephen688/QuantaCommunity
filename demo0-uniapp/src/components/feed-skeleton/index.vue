<template>
<view :class="'skel skel--' + (variant)">

  <template v-for="(item, index) in rows" :key="(item ?? index)">

    <view class="skel__card card">

      <!-- 搜索页：历史 chip + 推荐块 -->

      <template v-if="variant === 'search'">

        <view class="skel__search-head">

          <view class="skel__line skel__line--short skel--shine" />

          <view class="skel__line skel__line--pill skel--shine" />

        </view>

        <view class="skel__chips">

          <view class="skel__chip skel--shine" />

          <view class="skel__chip skel--shine" />

          <view class="skel__chip skel--shine" />

        </view>

        <view class="skel__line skel__line--short skel--shine skel__mt" />

        <view class="skel__line skel--shine" />

        <view class="skel__line skel__line--narrow skel--shine" />

      </template>



      <!-- 详情页：作者 + 标题 + 正文 -->

      <template v-else-if="variant === 'detail'">

        <view class="skel__author">

          <view class="skel__circle skel__circle--lg skel--shine" />

          <view class="skel__author-text">

            <view class="skel__line skel__line--short skel--shine" />

            <view class="skel__line skel__line--tiny skel--shine" />

          </view>

        </view>

        <view class="skel__line skel__line--title skel--shine" />

        <view class="skel__line skel--shine" />

        <view class="skel__line skel--shine" />

        <view class="skel__line skel__line--narrow skel--shine" />

        <view class="skel__detail-tags">

          <view class="skel__tag skel--shine" />

          <view class="skel__tag skel--shine" />

        </view>

      </template>



      <!-- 表单页：分段标题 + 输入行 -->

      <template v-else-if="variant === 'form'">

        <view class="skel__line skel__line--short skel--shine" />

        <view class="skel__field skel--shine" />

        <view class="skel__line skel__line--short skel--shine skel__mt" />

        <view class="skel__field skel__field--tall skel--shine" />

        <view class="skel__line skel__line--short skel--shine skel__mt" />

        <view class="skel__field skel--shine" />

      </template>



      <!-- 资产列表：无图卡片 -->

      <template v-else-if="variant === 'assets'">

        <view class="skel__line skel__line--title skel--shine" />

        <view class="skel__line skel--shine" />

        <view class="skel__line skel__line--narrow skel--shine" />

        <view class="skel__footer">

          <view class="skel__line skel__line--tiny skel--shine" />

          <view class="skel__line skel__line--tiny skel--shine" />

        </view>

      </template>



      <!-- 消息 -->

      <template v-else-if="variant === 'notification'">

        <view class="skel__nt-head">

          <view class="skel__line skel__line--short skel--shine" />

          <view class="skel__line skel__line--pill skel--shine" />

        </view>

        <view class="skel__line skel--shine" />

        <view class="skel__line skel--shine" />

        <view class="skel__line skel__line--tiny skel--shine" />

      </template>



      <!-- 关注 / 首页 -->

      <template v-else>

        <view v-if="variant === 'follow'" class="skel__author">

          <view class="skel__circle skel__circle--lg skel--shine" />

          <view class="skel__author-text">

            <view class="skel__line skel__line--short skel--shine" />

            <view class="skel__line skel__line--tiny skel--shine" />

          </view>

        </view>

        <template v-if="variant === 'home' || variant === 'follow'">

          <view v-if="variant === 'home'" class="skel__media skel--shine" />

          <view class="skel__line skel__line--title skel--shine" />

          <view class="skel__line skel--shine" />

          <view v-if="variant === 'home'" class="skel__line skel__line--narrow skel--shine" />

          <view class="skel__footer">

            <view class="skel__line skel__line--tiny skel--shine" />

            <view class="skel__line skel__line--tiny skel--shine" />

          </view>

        </template>

      </template>

    </view>

  </template>

</view>
</template>

<script setup lang="ts">
import { toRefs } from 'vue';
import { migrationProps, useMigrationComponent } from '../../runtime/migration';
import definition from './index.controller';

const props = defineProps(migrationProps(definition));
const emit = defineEmits([]);

const { state } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
const { rows, variant, count } = toRefs(state);
</script>

<style scoped>
.skel {
  display: flex;
  flex-direction: column;
  gap: 20rpx;
  padding: 0 24rpx 24rpx;
}

.skel__card {
  overflow: hidden;
  border: 1rpx solid var(--color-border, rgba(26, 29, 33, 0.08));
  box-sizing: border-box;
}

.skel__author {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 16rpx;
  margin-bottom: 20rpx;
}

.skel__author-text {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 12rpx;
}

.skel__nt-head {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  margin-bottom: 20rpx;
}

.skel__circle {
  border-radius: 50%;
  background-color: #f0ece6;
}

.skel__circle--lg {
  width: 64rpx;
  height: 64rpx;
  flex-shrink: 0;
}

.skel__media {
  width: 100%;
  height: 280rpx;
  border-radius: 12rpx;
  background-color: #f0ece6;
  margin-bottom: 20rpx;
}

.skel__line {
  height: 28rpx;
  border-radius: 8rpx;
  background-color: #f0ece6;
  margin-bottom: 16rpx;
}

.skel__line--title {
  width: 70%;
  height: 32rpx;
}

.skel__line--short {
  width: 40%;
}

.skel__line--narrow {
  width: 55%;
}

.skel__line--pill {
  width: 72rpx;
  height: 32rpx;
  margin-bottom: 0;
  border-radius: 999rpx;
}

.skel__line--tiny {
  width: 120rpx;
  height: 24rpx;
  margin-bottom: 0;
}

.skel__footer {
  display: flex;
  flex-direction: row;
  justify-content: space-between;
  margin-top: 8rpx;
}

.skel__mt {
  margin-top: 24rpx;
}

.skel__search-head {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  margin-bottom: 20rpx;
}

.skel__chips {
  display: flex;
  flex-direction: row;
  flex-wrap: wrap;
  gap: 12rpx;
  margin-bottom: 8rpx;
}

.skel__chip {
  width: 120rpx;
  height: 52rpx;
  border-radius: 999rpx;
  background-color: #f0ece6;
}

.skel__field {
  width: 100%;
  height: 72rpx;
  border-radius: 12rpx;
  background-color: #f0ece6;
  margin-bottom: 8rpx;
}

.skel__field--tall {
  height: 200rpx;
}

.skel__detail-tags {
  display: flex;
  flex-direction: row;
  gap: 12rpx;
  margin-top: 8rpx;
}

.skel__tag {
  width: 88rpx;
  height: 40rpx;
  border-radius: 999rpx;
  background-color: #f0ece6;
}

.skel--shine {
  position: relative;
  overflow: hidden;
}

.skel--shine::after {
  content: '';
  position: absolute;
  top: 0;
  left: -40%;
  width: 40%;
  height: 100%;
  background: linear-gradient(
    90deg,
    rgba(247, 245, 240, 0) 0%,
    rgba(242, 239, 233, 0.6) 50%,
    rgba(247, 245, 240, 0) 100%
  );
  animation: skel-shine 1.8s cubic-bezier(0.4, 0, 0.2, 1) infinite;
}

@keyframes skel-shine {
  0% {
    transform: translateX(0);
  }
  100% {
    transform: translateX(320%);
  }
}
</style>
