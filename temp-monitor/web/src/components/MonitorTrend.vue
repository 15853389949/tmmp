<template>
  <div ref="shell" class="monitor-trend">
    <svg class="chart" :viewBox="`0 0 ${W} ${H}`" role="img" aria-label="平台监测温度趋势">
      <g v-for="v in ticks" :key="'g' + v">
        <line :x1="PAD.l" :x2="W - PAD.r" :y1="yAt(v)" :y2="yAt(v)" class="grid" />
        <text :x="PAD.l - 4" :y="yAt(v) + 2.5" class="axis" text-anchor="end">{{ v }}℃</text>
      </g>
      <polyline v-if="pts.length > 1" :points="linePoints" class="line" />
      <g v-for="(p, i) in pts" :key="i">
        <circle :cx="p.x" :cy="p.y" r="2" class="dot">
          <title>{{ p.label }}：{{ p.temp }}℃（{{ p.min }}–{{ p.max }}℃，{{ p.count }} 条）</title>
        </circle>
      </g>
      <g v-for="tick in xTicks" :key="tick.key">
        <text :x="tick.x" :y="H - 7" class="axis x-axis" :text-anchor="tick.anchor">{{ tick.label }}</text>
      </g>
      <text v-if="!pts.length" :x="W / 2" :y="H / 2" class="empty-t" text-anchor="middle">选择测点后显示趋势曲线</text>
    </svg>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { formatTime } from '@/utils/format'

interface TrendPoint {
  bucket_time: string
  bucket_end: string
  avg_temp: string | number
  min_temp: string | number
  max_temp: string | number
  sample_count: number
}
const props = defineProps<{
  points: TrendPoint[]
  rangeStart?: string | null
  rangeEnd?: string | null
}>()

const W = 560
const H = 180
const PAD = { l: 30, r: 8, t: 8, b: 18 }
const plotW = W - PAD.l - PAD.r
const plotH = H - PAD.t - PAD.b
const shell = ref<HTMLElement | null>(null)

function parseTime(value?: string | null): number | null {
  if (!value) return null
  const stamp = new Date(value.replace(' ', 'T')).getTime()
  return Number.isFinite(stamp) ? stamp : null
}

const sorted = computed(() =>
  [...props.points]
    .map((p) => ({ ...p, t: parseTime(p.bucket_time), n: Number(p.avg_temp) }))
    .filter((p): p is TrendPoint & { t: number; n: number } =>
      Number.isFinite(p.n) && p.t !== null,
    )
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

const bounds = computed(() => {
  const times = sorted.value.map((p) => p.t)
  let start = parseTime(props.rangeStart)
  let end = parseTime(props.rangeEnd)
  if (start === null || end === null || end <= start) {
    if (!times.length) return null
    start = Math.min(...times)
    end = Math.max(...times)
  }
  if (end === start) return { start: start - 43200000, end: end + 43200000 }
  return { start, end }
})

function xAtTime(t: number) {
  const range = bounds.value
  if (!range) return W / 2
  const ratio = (t - range.start) / (range.end - range.start)
  return PAD.l + Math.max(0, Math.min(1, ratio)) * plotW
}

const pts = computed(() =>
  sorted.value.map((p) => ({
    x: xAtTime(p.t),
    y: yAt(p.n),
    label: formatTime(p.bucket_time).slice(5, 16),
    temp: p.avg_temp,
    min: p.min_temp,
    max: p.max_temp,
    count: p.sample_count,
  })),
)
const linePoints = computed(() => pts.value.map((p) => `${p.x},${p.y}`).join(' '))
const xTicks = computed(() => {
  const range = bounds.value
  if (!range || !pts.value.length) return []
  const count = 7
  const span = range.end - range.start
  const spanDays = span / 86400000
  const label = (stamp: number) => {
    const d = new Date(stamp)
    const mm = String(d.getMonth() + 1).padStart(2, '0')
    const dd = String(d.getDate()).padStart(2, '0')
    if (spanDays <= 2) {
      const hh = String(d.getHours()).padStart(2, '0')
      const mi = String(d.getMinutes()).padStart(2, '0')
      return `${mm}-${dd} ${hh}:${mi}`
    }
    if (spanDays <= 60) return `${mm}-${dd}`
    return `${d.getFullYear()}-${mm}`
  }
  return Array.from({ length: count }, (_, i) => {
    const stamp = range.start + (span * i) / (count - 1)
    return {
      key: `x-${i}`,
      x: xAtTime(stamp),
      label: label(stamp),
      anchor: i === 0 ? 'start' : i === count - 1 ? 'end' : 'middle',
    }
  })
})
</script>

<style scoped>
.monitor-trend { width: 100%; }
.chart { width: 100%; height: auto; display: block; overflow: visible; }
.grid { stroke: var(--line); stroke-width: 0.4; stroke-dasharray: 2 3; }
.axis { fill: var(--ink-3); font-size: 7px; font-family: var(--font-num); }
.x-axis { font-size: 6.5px; }
.line { fill: none; stroke: var(--cool); stroke-width: 1.2; stroke-linejoin: round; stroke-linecap: round; }
.dot { fill: var(--cool); }
.empty-t { fill: var(--ink-3); font-size: 10px; }
</style>
