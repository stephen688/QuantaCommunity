<script setup lang="ts">
import BotAvatar from '@/components/common/BotAvatar.vue'
import type { ContentQuote } from '@/types/models'

defineProps<{
  quote: ContentQuote
}>()
</script>

<template>
  <div v-if="quote.isBot" class="ai-quote">
    <div class="ai-quote__txt">
      <span class="ai-quote__head">
        <BotAvatar size="xs" />
        <b>{{ quote.authorName || 'QuantaBot' }}</b>
        <span class="ai-badge">AI</span>
      </span>
      ：{{ quote.text }}
      <span class="ai-quote__note">AI 补充，仅供参考</span>
    </div>
  </div>
  <div v-else class="best-quote">
    <div class="best-quote__txt">
      <b>{{ quote.authorName }}<template v-if="quote.authorMeta">（{{ quote.authorMeta }}）</template>：</b>
      {{ quote.text }}
    </div>
  </div>
</template>
