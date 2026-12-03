<script setup lang="ts">
defineProps<{
  size?: 'md' | 'xs'
}>()
</script>

<template>
  <span class="bot-av" :class="{ 'bot-av--xs': size === 'xs' }">
    <img src="/assets/v4/quantabot-cat.svg" alt="QuantaBot" />
  </span>
</template>
