<script setup lang="ts">
export interface RankRowItem {
  id: string | number
  title: string
  sub?: string
  right?: string
  to?: string
}

defineProps<{
  title: string
  moreText?: string
  moreTo?: string
  rightLabel?: string
  items: RankRowItem[]
}>()

const emit = defineEmits<{
  (e: 'more-click'): void
}>()
</script>

<template>
  <div class="card side">
    <div class="side__hd">
      <h4>{{ title }}</h4>
      <RouterLink v-if="moreText && moreTo" :to="moreTo">{{ moreText }}</RouterLink>
      <button v-else-if="moreText" type="button" @click="emit('more-click')">{{ moreText }}</button>
      <span v-else-if="rightLabel">{{ rightLabel }}</span>
    </div>
    <ul class="hot-list">
      <li v-for="(item, idx) in items" :key="item.id">
        <span class="hot-list__num">{{ idx + 1 }}</span>
        <div class="hot-list__body">
          <RouterLink v-if="item.to" class="hot-list__t" :to="item.to">{{ item.title }}</RouterLink>
          <div v-else class="hot-list__t">{{ item.title }}</div>
          <div v-if="item.sub" class="hot-list__s">{{ item.sub }}</div>
        </div>
        <span v-if="item.right" class="hot-list__r">{{ item.right }}</span>
      </li>
    </ul>
  </div>
</template>
