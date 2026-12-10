<template>
  <div class="charts">
    <section class="chart-card card">
      <h3 class="card-title">达标率趋势</h3>
      <svg class="chart" :viewBox="`0 0 ${W} ${H}`" role="img" aria-label="各月达标率趋势折线图">
        <g v-for="v in rateTicks" :key="'g' + v">
          <line :x1="PAD.l" :y1="rateY(v)" :x2="W - PAD.r" :y2="rateY(v)" class="grid" />
          <text :x="PAD.l - 8" :y="rateY(v) + 4" class="axis" text-anchor="end">{{ v }}</text>
        </g>
        <line :x1="PAD.l" :y1="rateY(95)" :x2="W - PAD.r" :y2="rateY(95)" class="thr thr-ok" />
        <line :x1="PAD.l" :y1="rateY(85)" :x2="W - PAD.r" :y2="rateY(85)" class="thr thr-warn" />
        <polygon v-if="points.length" :points="areaPoints" class="area" />
        <polyline v-if="points.length" :points="linePoints" class="line" />
        <g v-for="(p, i) in points" :key="i">
          <circle :cx="p.x" :cy="p.y" r="4.5" class="dot" :class="p.cls">
            <title>{{ p.month }}：达标率 {{ p.rate.toFixed(2) }}%</title>
          </circle>
          <text :x="p.x" :y="H - 8" class="axis" text-anchor="middle">{{ p.label }}</text>
        </g>
        <text v-if="!points.length" :x="W / 2" :y="H / 2" class="empty-t" text-anchor="middle">暂无考核数据</text>
      </svg>
      <div class="legend">
        <span><i class="lg lg-ok"></i>95% 不扣费线</span>
        <span><i class="lg lg-warn"></i>85% 分档线</span>
      </div>
    </section>

    <section class="chart-card card">
      <h3 class="card-title">月度扣费金额（元）</h3>
      <svg class="chart" :viewBox="`0 0 ${W} ${H}`" role="img" aria-label="各月扣费金额柱状图">
        <g v-for="t in amountTicks" :key="'a' + t">
          <line :x1="PAD.l" :y1="amountY(t)" :x2="W - PAD.r" :y2="amountY(t)" class="grid" />
          <text :x="PAD.l - 8" :y="amountY(t) + 4" class="axis" text-anchor="end">{{ t }}</text>
        </g>
        <g v-for="(b, i) in bars" :key="i">
          <rect :x="b.x" :y="b.y" :width="b.w" :height="b.h" rx="3" class="bar">
            <title>{{ b.month }}：扣费 {{ b.amount }} 元</title>
          </rect>
          <text :x="b.x + b.w / 2" :y="H - 8" class="axis" text-anchor="middle">{{ b.label }}</text>
        </g>
        <text v-if="!bars.length" :x="W / 2" :y="H / 2" class="empty-t" text-anchor="middle">暂无考核数据</text>
      </svg>
      <div class="legend"><span>柱高对应该月达标率扣减金额，无扣减显示为 0</span></div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { percentNumber } from '@/utils/format'

interface MonthItem {
  month: string
  pass_rate: string
  deduct_amount: string | null
}

const props = defineProps<{ months: MonthItem[] }>()

const W = 420
const H = 190
const PAD = { l: 40, r: 14, t: 16, b: 30 }
const plotW = W - PAD.l - PAD.r
const plotH = H - PAD.t - PAD.b
const rateTicks = [60, 70, 80, 90, 100]
const rateMin = 60
const rateMax = 100

function rateY(v: number) {
  return PAD.t + ((rateMax - v) / (rateMax - rateMin)) * plotH
}
function xAt(i: number) {
  return props.months.length === 1
    ? PAD.l + plotW / 2
    : PAD.l + (i * plotW) / (props.months.length - 1)
}

const points = computed(() =>
  props.months.map((m, i) => {
    const rate = percentNumber(m.pass_rate)
    return {
      x: xAt(i),
      y: rateY(Math.max(rateMin, Math.min(rateMax, rate))),
      rate,
      month: m.month,
      label: m.month.slice(2),
      cls: rate >= 95 ? 'ok' : rate >= 85 ? 'warn' : 'bad',
    }
  }),
)
const linePoints = computed(() => points.value.map((p) => `${p.x},${p.y}`).join(' '))
const areaPoints = computed(() => {
  if (!points.value.length) return ''
  const last = points.value[points.value.length - 1]
  return `${PAD.l},${H - PAD.b} ${linePoints.value} ${last.x},${H - PAD.b}`
})

const maxAmount = computed(() =>
  Math.max(1, ...props.months.map((m) => Number(m.deduct_amount) || 0)),
)
const amountTicks = computed(() => [0, 0.5, 1].map((r) => Math.round(maxAmount.value * r)))
function amountY(v: number) {
  return PAD.t + plotH - (v / maxAmount.value) * plotH
}
const bars = computed(() =>
  props.months.map((m, i) => {
    const amount = Number(m.deduct_amount) || 0
    const h = (amount / maxAmount.value) * plotH
    const bw = Math.min(30, (plotW / Math.max(props.months.length, 1)) * 0.55)
    return {
      x: xAt(i) - bw / 2,
      y: PAD.t + plotH - h,
      w: bw,
      h,
      amount,
      month: m.month,
      label: m.month.slice(2),
    }
  }),
)
</script>

<style scoped>
.charts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }
.chart-card { padding: 18px 20px; }
.chart { width: 100%; height: auto; display: block; }
.grid { stroke: var(--line); stroke-width: 0.5; stroke-dasharray: 3 3; }
.axis { fill: var(--ink-3); font-size: 11px; font-family: var(--font-num); }
.line { fill: none; stroke: var(--primary); stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
.area { fill: var(--heat); fill-opacity: 0.12; }
.dot.ok { fill: var(--success); }
.dot.warn { fill: var(--warning); }
.dot.bad { fill: var(--danger); }
.thr { stroke-width: 1; stroke-dasharray: 4 4; }
.thr-ok { stroke: var(--success); }
.thr-warn { stroke: var(--warning); }
.bar { fill: var(--warning); opacity: 0.85; }
.empty-t { fill: var(--ink-3); font-size: 13px; }
.legend { display: flex; gap: 16px; flex-wrap: wrap; font-size: 12px; color: var(--ink-3); margin-top: 8px; }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.lg { display: inline-block; width: 14px; height: 0; border-top: 2px dashed; }
.lg-ok { border-color: var(--success); }
.lg-warn { border-color: var(--warning); }
@media (max-width: 1100px) { .charts { grid-template-columns: 1fr; } }
</style>
