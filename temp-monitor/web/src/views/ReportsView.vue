<template>
  <div>
    <div class="page-head">
      <div>
        <h1>历史报表</h1>
        <p>考核任务、结算单、测点变更与审计日志本地留存，支持追溯与 CSV 导出。</p>
      </div>
      <button class="btn" @click="exportCsv">导出考核档案 CSV</button>
    </div>

    <div class="card card-pad ledger">
      <h3 class="card-title">历史考核档案</h3>
      <SkeletonTable v-if="loading" :rows="5" :cols="6" label="考核档案加载中" />
      <div v-else class="table-wrap">
        <table class="tbl">
          <thead><tr><th scope="col">月份</th><th scope="col">供能季</th><th scope="col" class="num">达标</th><th scope="col" class="num">达标率</th><th scope="col">状态</th><th scope="col">测温日期</th></tr></thead>
          <tbody>
            <tr v-for="a in assessments" :key="a.month">
              <td><b>{{ a.month }}</b></td>
              <td>{{ a.season === 'heating' ? '供热季' : '供冷季' }}</td>
              <td class="num">{{ a.qualified_count }}/{{ a.total_count }}</td>
              <td class="num"><span class="tag" :class="rateTag(a.pass_rate)">{{ formatPercent(a.pass_rate) }}</span></td>
              <td><span class="tag info">{{ a.status }}</span></td>
              <td class="small">{{ (a.measure_dates || []).join('、') }}</td>
            </tr>
          </tbody>
        </table>
        <div v-if="!assessments.length" class="empty">暂无考核档案</div>
      </div>
    </div>

    <div class="card card-pad ledger">
      <h3 class="card-title">历史结算档案</h3>
      <div class="grid-2">
        <div>
          <h4 class="sub-title">服务费</h4>
          <div class="table-wrap">
            <table class="tbl">
              <thead><tr><th scope="col">月份</th><th scope="col" class="num">达标率</th><th scope="col" class="num">扣费率</th><th scope="col" class="num">应付</th><th scope="col">状态</th></tr></thead>
              <tbody>
                <tr v-for="s in settlements?.service || []" :key="s.month">
                  <td>{{ s.month }}</td><td class="num">{{ formatPercent(s.pass_rate) }}</td>
                  <td class="num">{{ s.deduct_rate }}</td><td class="num money">{{ s.payable_amount }}</td>
                  <td><span class="tag" :class="s.status === '已锁定' ? 'ok' : 'warn'">{{ s.status }}</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <div>
          <h4 class="sub-title">转供电费</h4>
          <div class="table-wrap">
            <table class="tbl">
              <thead><tr><th scope="col">月份</th><th scope="col" class="num">用电量</th><th scope="col" class="num">乙方电价</th><th scope="col" class="num">应付</th><th scope="col">状态</th></tr></thead>
              <tbody>
                <tr v-for="p in settlements?.power || []" :key="p.month">
                  <td>{{ p.month }}</td><td class="num">{{ p.power_usage }}</td>
                  <td class="num">{{ p.party_b_price }}</td><td class="num money">{{ p.payable_amount }}</td>
                  <td><span class="tag" :class="p.status === '已锁定' ? 'ok' : 'warn'">{{ p.status }}</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>

    <div class="card card-pad ledger">
      <h3 class="card-title">测点变更历史</h3>
      <div class="table-wrap">
        <table class="tbl">
          <thead><tr><th scope="col">测点ID</th><th scope="col">版本</th><th scope="col">生效日期</th><th scope="col">变更类型</th><th scope="col">原因</th><th scope="col">复核季度</th></tr></thead>
          <tbody>
            <tr v-for="(v, i) in pointVersions" :key="i">
              <td>{{ v.point_id }}</td><td>v{{ v.version_no }}</td><td>{{ v.effective_date }}</td>
              <td>{{ v.change_type }}</td><td>{{ v.change_reason || '—' }}</td><td>{{ v.review_quarter || '—' }}</td>
            </tr>
          </tbody>
        </table>
        <div v-if="!pointVersions.length" class="empty">暂无测点变更记录</div>
      </div>
    </div>

    <div class="card card-pad ledger" v-if="auth.isAdmin">
      <h3 class="card-title">审计日志（写操作留痕）</h3>
      <div class="inline-form mb-12">
        <div class="form-field"><label>按操作人筛选</label><input v-model="operator" placeholder="如 admin" @keyup.enter="loadAudit" /></div>
        <button class="btn" @click="loadAudit">查询</button>
      </div>
      <div class="table-wrap">
        <table class="tbl">
          <thead><tr><th scope="col">时间</th><th scope="col">操作人</th><th scope="col">动作</th><th scope="col">对象</th><th scope="col">详情</th></tr></thead>
          <tbody>
            <tr v-for="(log, i) in auditLogs" :key="i">
              <td class="small">{{ formatTime(log.operate_time) }}</td>
              <td>{{ log.operator }}</td><td>{{ log.action }}</td>
              <td class="small">{{ log.object_type }} #{{ log.object_id }}</td>
              <td class="small muted">{{ detailText(log.detail) }}</td>
            </tr>
          </tbody>
        </table>
        <div v-if="!auditLogs.length" class="empty">暂无审计日志</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { reportsApi } from '@/api'
import SkeletonTable from '@/components/SkeletonTable.vue'
import { useAuthStore } from '@/stores/auth'
import { rateTag, formatTime, formatPercent } from '@/utils/format'

interface AssessmentRow {
  month: string; season: string; qualified_count: number; total_count: number
  pass_rate: string; status: string; measure_dates: string[]
}
interface ServiceRow { month: string; pass_rate: string; deduct_rate: string; payable_amount: string; status: string }
interface PowerRow { month: string; power_usage: string; party_b_price: string; payable_amount: string; status: string }
interface PointVersion { point_id: number; version_no: number; effective_date: string; change_type: string; change_reason: string | null; review_quarter: string | null }
interface AuditLog { operator: string; operate_time: string; action: string; object_type: string; object_id: number; detail: unknown }

const auth = useAuthStore()
const loading = ref(true)
const assessments = ref<AssessmentRow[]>([])
const settlements = ref<{ service: ServiceRow[]; power: PowerRow[] } | null>(null)
const pointVersions = ref<PointVersion[]>([])
const auditLogs = ref<AuditLog[]>([])
const operator = ref('')

function detailText(d: unknown) { return typeof d === 'string' ? d : JSON.stringify(d) }

async function loadAudit() {
  if (!auth.isAdmin) return
  auditLogs.value = (await reportsApi.auditLogs(operator.value || undefined)).data
}

async function load() {
  loading.value = true
  try {
    const [a, s, v] = await Promise.all([
      reportsApi.assessments(),
      reportsApi.settlements(),
      reportsApi.pointVersions(),
    ])
    assessments.value = a.data
    settlements.value = s.data
    pointVersions.value = v.data
    await loadAudit()
  } finally {
    loading.value = false
  }
}

function exportCsv() { window.location.href = reportsApi.exportUrl() }

onMounted(load)
</script>

<style scoped>
.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
.sub-title { font-size: 14px; color: var(--ink-2); margin: 0 0 10px; }
@media (max-width: 1000px) { .grid-2 { grid-template-columns: 1fr; } }
</style>
