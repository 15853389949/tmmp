<template>
  <div class="condition-bar" :class="season">
    <span class="cond-mark"></span>
    <span class="cond-season">{{ label }}</span>
    <span class="cond-rule">达标 {{ rule }}</span>
    <span class="cond-hours">营业时段 {{ hours }}</span>
    <span v-if="note" class="cond-note">{{ note }}</span>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  season: 'heating' | 'cooling'
  note?: string
}>()

const isHeating = computed(() => props.season === 'heating')
const label = computed(() => (isHeating.value ? '供热季' : '供冷季'))
// BR-03 / BR-04：供热 18℃及以上、供冷 28℃及以下，单边界判定
const rule = computed(() => (isHeating.value ? '≥ 18℃' : '≤ 28℃'))
const hours = computed(() => (isHeating.value ? '08:00–21:30' : '08:00–22:00'))
</script>

<style scoped>
.condition-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 14px;
  padding: 10px 14px;
  border-radius: 8px;
  margin-bottom: 18px;
  font-size: 13px;
}
.condition-bar.heating {
  background: var(--heat-light);
  border: 1px solid var(--heat-line);
  color: var(--heat-dark);
}
.condition-bar.cooling {
  background: var(--cool-light);
  border: 1px solid var(--cool-line);
  color: var(--cool-dark);
}
.cond-mark {
  width: 3px;
  height: 16px;
  border-radius: 2px;
  flex: none;
}
.heating .cond-mark { background: var(--heat); }
.cooling .cond-mark { background: var(--cool); }
.cond-season {
  font-weight: 700;
  font-size: 14px;
}
.cond-rule {
  font-family: var(--font-num);
  font-variant-numeric: tabular-nums;
  font-weight: 600;
}
.cond-hours {
  font-family: var(--font-num);
  font-variant-numeric: tabular-nums;
  opacity: .85;
}
.cond-note {
  margin-left: auto;
  opacity: .8;
}
@media (max-width: 700px) {
  .cond-note { margin-left: 0; width: 100%; }
}
</style>
