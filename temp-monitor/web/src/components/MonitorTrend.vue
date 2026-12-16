<template>
  <div class="monitor-trend">
    <svg class="chart" :viewBox="`0 0 ${W} ${H}`" role="img" aria-label="平台监测温度时间曲线">
      <g v-for="v in ticks" :key="'g' + v">
        <line :x1="PAD.l" :y1="yAt(v)" :x2="W - PAD.r" :y2="yAt(v)" class="grid" />
        <text :x="PAD.l - 8" :y="yAt(v) + 4" class="axis" text-anchor="end">{{ v }}℃</text>
      </g>
      <polyline v-if="pts.length" :points="linePoints" class="line" />
      <g v-for="(p, i) in pts" :key="i">
        <circle :cx="p.x" :cy="p.y" r="2.5" class="dot">
          <title>{{ p.time }}：{{ p.temp }}℃（{{ p.room }}）</title>
        </circle>
      </g>
      <text v-if="!pts.length" :x="W / 2" :y="H / 2" class="empty-t" text-anchor="middle">该测点暂无平台监测数据</text>
      <text :x="PAD.l" :y="H - 6" class="axis" text-anchor="start">{{ leftLabel }}</text>
      <text :x="W - PAD.r" :y="H - 6" class="axis" text-anchor="end">{{ rightLabel }}</text>
    </svg>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { formatTime } from '@/utils/format'

interface TrendPoint { collect_time: string; temp_value: string | number | null; room_name: string }
const props = defineProps<{ points: TrendPoint[] }>()

const W = 560
const H = 180
const PAD = { l: 36, r: 12, t: 12, b: 24 }
const plotW = W - PAD.l - PAD.r
const plotH = H - PAD.t - PAD.b

const sorted = computed(() =>
  [...props.points]
    .map((p) => ({ ...p, t: new Date(p.collect_time.replace(' ', 'T')).getTime(), n: Number(p.temp_value) || 0 }))
    .filter((p) => Number.isFinite(p.n))
    .sort((a, b) => a.t - b.t),
)
const minT = computed(() => Math.floor(Math.min(0, ...sorted.value.map((p) => p.n)) / 5) * 5)
const maxT = computed(() => Math.ceil(Math.max(30, ...sorted.value.map((p) => p.n)) / 5) * 5)
const ticks = computed(() => {
  const step = (maxT.value - minT.value) / 4
  return [0, 1, 2, 3, 4].map((i) => Math.round((minT.value + step * i) * 10) / 10)
})
function yAt(v: number) {
  return PAD.t + ((maxT.value - v) / (maxT.value - minT.value || 1)) * plotH
}
function xAt(i: number) {
  return sorted.value.length === 1 ? PAD.l + plotW / 2 : PAD.l + (i * plotW) / (sorted.value.length - 1)
}
const pts = computed(() =>
  sorted.value.map((p, i) => ({
    x: xAt(i), y: yAt(p.n), temp: p.temp_value, room: p.room_name, time: formatTime(p.collect_time),
  })),
)
const linePoints = computed(() => pts.value.map((p) => `${p.x},${p.y}`).join(' '))
const leftLabel = computed(() => (sorted.value.length ? formatTime(sorted.value[0].collect_time).slice(5, 16) : ''))
const rightLabel = computed(() => (sorted.value.length ? formatTime(sorted.value[sorted.value.length - 1].collect_time).slice(5, 16) : ''))
</script>

<style scoped>
.monitor-trend { width: 100%; }
.chart { width: 100%; height: auto; display: block; }
.grid { stroke: var(--line); stroke-width: 0.5; stroke-dasharray: 3 3; }
.axis { fill: var(--ink-3); font-size: 9px; font-family: var(--font-num); }
.line { fill: none; stroke: var(--cool); stroke-width: 1.5; stroke-linejoin: round; stroke-linecap: round; }
.dot { fill: var(--cool); }
.empty-t { fill: var(--ink-3); font-size: 11px; }
</style>
