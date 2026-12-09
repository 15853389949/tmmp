<template>
  <div class="skeleton" role="status" :aria-label="label" :style="{ '--cols': cols }">
    <div class="sk-row sk-head">
      <span v-for="i in cols" :key="'h' + i" class="sk-cell sk-bar"></span>
    </div>
    <div v-for="r in rows" :key="'r' + r" class="sk-row">
      <span v-for="i in cols" :key="'c' + i" class="sk-cell sk-bar"></span>
    </div>
  </div>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ rows?: number; cols?: number; label?: string }>(), {
  rows: 5,
  cols: 5,
  label: '数据加载中',
})
</script>

<style scoped>
.skeleton { display: grid; gap: 10px; padding: 8px 0; }
.sk-row { display: grid; grid-template-columns: repeat(var(--cols, 5), 1fr); gap: 14px; }
.sk-head { opacity: .7; }
.sk-cell { height: 1em; }
.sk-bar {
  display: block;
  height: 14px;
  border-radius: var(--radius-sm);
  background: var(--hover-bg);
  background-image: linear-gradient(90deg, transparent, var(--line), transparent);
  background-size: 200% 100%;
  animation: shimmer 1.4s ease-in-out infinite;
}
@keyframes shimmer { from { background-position: 200% 0; } to { background-position: -200% 0; } }
@media (prefers-reduced-motion: reduce) {
  .sk-bar { animation: none; background-image: none; }
}
</style>
