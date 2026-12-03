<script setup lang="ts">
defineProps<{ count?: number }>()
</script>

<template>
  <div>
    <div v-for="n in count || 3" :key="n" class="sk-row">
      <div class="sk-hd">
        <div class="sk-av"></div>
        <div class="sk-lines">
          <div class="sk-bar" style="width: 110px"></div>
          <div class="sk-bar" style="width: 170px; height: 10px"></div>
        </div>
      </div>
      <div class="sk-bar" style="width: 72%; height: 16px; margin-top: 14px"></div>
      <div class="sk-bar" style="width: 92%; margin-top: 10px"></div>
      <div class="sk-bar" style="width: 66%; margin-top: 6px"></div>
    </div>
  </div>
</template>

<style scoped>
.sk-row {
  padding: 20px 24px 18px;
  border-bottom: 1px solid var(--line);
}
.sk-row:last-child { border-bottom: 0; }
.sk-hd { display: flex; align-items: center; gap: 10px; }
.sk-av {
  width: 36px; height: 36px; border-radius: 50%;
  background: var(--surface-soft);
}
.sk-lines { display: flex; flex-direction: column; gap: 6px; }
.sk-bar {
  height: 12px; border-radius: 4px;
  background: var(--surface-soft);
  animation: skPulse 1.4s ease-in-out infinite;
}
@keyframes skPulse {
  0%, 100% { opacity: 0.65; }
  50% { opacity: 1; }
}
</style>
