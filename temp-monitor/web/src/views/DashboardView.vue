<template>
  <div>
    <div class="page-head">
      <div>
        <h1>工作台</h1>
        <p>欢迎回来，{{ auth.displayName }}。以下是平台概览与业务办理入口。</p>
      </div>
    </div>

    <div class="stat-grid" v-if="stats">
      <div class="stat-card blue">
        <div class="label">累计考核月份</div>
        <div class="value">{{ stats.total_months }}</div>
        <div class="foot">本地留存的考核档案</div>
      </div>
      <div class="stat-card green">
        <div class="label">测点总数</div>
        <div class="value">{{ pointCount }}</div>
        <div class="foot">空间 T01–T14 · 机房 G01/G02</div>
      </div>
      <div class="stat-card amber">
        <div class="label">服务费结算单</div>
        <div class="value">{{ serviceCount }}</div>
        <div class="foot">含已确认与已锁定</div>
      </div>
      <div class="stat-card">
        <div class="label">转供电费结算单</div>
        <div class="value">{{ powerCount }}</div>
        <div class="foot">按 6% 损耗率核算</div>
      </div>
    </div>

    <ConditionBar :season="currentSeason" note="达标判定依据" class="mt-18" />

    <div class="card card-pad">
      <h3 class="card-title">业务办理入口</h3>
      <div class="stat-grid">
        <RouterLink to="/readings" class="stat-card cursor-pointer">
          <div class="label">测温录入</div>
          <div class="value fs-16">导入本月测温数据 →</div>
          <div class="foot">单条录入 / Excel / CSV 批量导入</div>
        </RouterLink>
        <RouterLink to="/assessments" class="stat-card cursor-pointer">
          <div class="label">月度考核</div>
          <div class="value fs-16">生成任务并汇总核算 →</div>
          <div class="foot">固定每月 3 次共 48 条明细</div>
        </RouterLink>
        <RouterLink to="/settlements" class="stat-card cursor-pointer">
          <div class="label">结算管理</div>
          <div class="value fs-16">生成结算单并流转 →</div>
          <div class="foot">服务费 / 电费结算与锁定</div>
        </RouterLink>
        <RouterLink to="/reports" class="stat-card cursor-pointer">
          <div class="label">历史报表</div>
          <div class="value fs-16">查询档案与导出 →</div>
          <div class="foot">考核 / 结算 / 审计日志</div>
        </RouterLink>
      </div>
    </div>

    <div class="mt-18" v-if="stats && stats.months.length">
      <TrendCharts :months="stats.months" />
    </div>

    <div class="card card-pad ledger" v-if="stats && stats.months.length">
      <h3 class="card-title">达标率与扣费明细</h3>
      <div class="table-wrap">
        <table class="tbl">
          <thead><tr><th scope="col">月份</th><th scope="col">达标率</th><th scope="col" class="num">达标次数</th><th scope="col" class="num">扣费金额</th><th scope="col" class="num">应付金额</th></tr></thead>
          <tbody>
            <tr v-for="m in stats.months" :key="m.month">
              <td>{{ m.month }}</td>
              <td><span class="tag" :class="rateTag(m.pass_rate)">{{ formatPercent(m.pass_rate) }}</span></td>
              <td class="num">{{ m.qualified }}</td>
              <td class="num">{{ m.deduct_amount ?? '—' }}</td>
              <td class="num money">{{ m.payable_amount ?? '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import TrendCharts from '@/components/TrendCharts.vue'
import ConditionBar from '@/components/ConditionBar.vue'
import { reportsApi, pointsApi, settlementsApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { rateTag, formatPercent } from '@/utils/format'

const auth = useAuthStore()
// 供冷季 4–10 月，其余供热季
const currentSeason = computed<'heating' | 'cooling'>(() => {
  const month = new Date().getMonth() + 1
  return month >= 4 && month <= 10 ? 'cooling' : 'heating'
})
const stats = ref<{ total_months: number; months: { month: string; pass_rate: string; qualified: number; deduct_amount: string | null; payable_amount: string | null }[] } | null>(null)
const pointCount = ref(0)
const serviceCount = ref(0)
const powerCount = ref(0)

onMounted(async () => {
  try {
    const [s, p, sv, pw] = await Promise.all([
      reportsApi.summary(),
      pointsApi.list(),
      settlementsApi.listService(),
      settlementsApi.listPower(),
    ])
    stats.value = s.data
    pointCount.value = p.data.length
    serviceCount.value = sv.data.length
    powerCount.value = pw.data.length
  } catch {
    /* 工作台概览失败不影响页面使用 */
  }
})
</script>
