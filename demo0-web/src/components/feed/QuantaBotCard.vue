<script setup lang="ts">
import BotAvatar from '@/components/common/BotAvatar.vue'

defineProps<{
  variant: 'full' | 'strip'
}>()
</script>

<template>
  <div v-if="variant === 'full'" class="card bot-clean">
    <div class="bot-clean__hd">
      <BotAvatar />
      <div>
        <div class="bot-clean__name">QuantaBot <span class="ai-badge">AI</span></div>
        <div class="bot-clean__sub">问答辅助小猫</div>
      </div>
    </div>
    <p class="bot-clean__desc">
      问题暂无校友回复时，可在评论区 @QuantaBot 获取初步思路。AI 回复仅作补充，不参与最佳回答采纳。
    </p>
    <div class="bot-clean__foot">
      <span>专业答疑模式</span>
      <RouterLink to="/search?ai=1">体验 AI 检索 ›</RouterLink>
    </div>
  </div>

  <RouterLink v-else class="card bot-strip" to="/qa">
    <BotAvatar />
    <div class="bot-strip__txt">
      <div class="bot-strip__t">QuantaBot <span class="ai-badge">AI</span></div>
      <div class="bot-strip__s">@QuantaBot 获取答疑补充</div>
    </div>
    <span class="bot-strip__go">了解 ›</span>
  </RouterLink>
</template>
