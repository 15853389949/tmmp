<template>
  <Teleport to="body">
    <div v-if="data" class="settlement-backdrop" @click.self="emit('close')">
      <section
        ref="dialogRef"
        class="settlement-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settlement-detail-title"
        @keydown="onKeydown"
      >
        <header class="dialog-head no-print">
          <div>
            <p class="eyebrow">结算单据</p>
            <h2 id="settlement-detail-title">{{ title }}</h2>
          </div>
          <button ref="closeBtn" class="icon-btn" aria-label="关闭结算单详情" @click="emit('close')">×</button>
        </header>

        <div class="dialog-body">
          <AssessmentEvidencePreview
            v-if="evidence"
            :data="evidence"
            :exporting="exportingEvidence"
            :exporting-pdf="exportingEvidencePdf"
            :exporting-docx="exportingEvidenceDocx"
            @close="evidence = null"
            @export="exportEvidence"
            @export-pdf="exportEvidenceFormat('pdf')"
            @export-docx="exportEvidenceFormat('docx')"
          />

          <article v-if="!evidence" class="print-sheet">
            <header class="sheet-head">
              <div>
                <p class="sheet-org">{{ data.project_name || '淄博商厦总店冷热联供能源托管技术服务项目' }}</p>
                <h1>{{ title }}</h1>
                <p class="sheet-sub">服务单位：{{ data.service_unit || '山东泰和热力股份有限公司' }}</p>
                <p class="sheet-sub">{{ data.month }} · 单据编号 {{ data.id }}</p>
              </div>
            </header>

            <section class="sheet-section">
              <h2>一、单据信息</h2>
              <dl class="detail-grid">
                <div><dt>结算月份</dt><dd>{{ data.month }}</dd></div>
                <div><dt>单据编号</dt><dd>{{ data.id }}</dd></div>
                <div v-if="task?.service_start"><dt>服务期间</dt><dd>{{ task.service_start }} 至 {{ task.service_end }}</dd></div>
                <div v-if="task"><dt>供能季</dt><dd>{{ task.season }}</dd></div>
              </dl>
            </section>

            <section v-if="kind === 'service'" class="sheet-section">
              <h2>二、考核依据</h2>
              <dl class="detail-grid">
                <div><dt>关联考核任务</dt><dd>{{ task ? `#${task.id} · ${task.month}` : '—' }}</dd></div>
                <div><dt>达标次数</dt><dd>{{ task ? `${task.qualified_count} / ${task.total_count}` : '—' }}</dd></div>
                <div><dt>达标率</dt><dd class="emphasis">{{ percent(data.pass_rate) }}</dd></div>
              </dl>
            </section>

            <section class="sheet-section">
              <h2>{{ kind === 'service' ? '三、服务费明细' : '二、转供电费明细' }}</h2>
              <dl v-if="kind === 'service'" class="detail-grid">
                <div><dt>服务费基准</dt><dd>{{ money(data.base_amount) }}</dd></div>
                <div><dt>扣费率</dt><dd>{{ percent(data.deduct_rate) }}</dd></div>
                <div><dt>考核扣减金额</dt><dd>{{ money(data.deduct_amount) }}</dd></div>
                <div><dt>其他扣减金额</dt><dd>{{ money(data.other_deduct_amount) }}</dd></div>
                <div class="span-2"><dt>其他扣减说明</dt><dd>{{ data.other_deduct_note || '无' }}</dd></div>
              </dl>
              <dl v-else class="detail-grid">
                <div><dt>甲方电价</dt><dd>{{ number(data.party_a_price) }} 元/kWh</dd></div>
                <div><dt>乙方电价（含损耗）</dt><dd>{{ number(data.party_b_price) }} 元/kWh</dd></div>
                <div><dt>损耗率</dt><dd>{{ percent(data.loss_rate) }}</dd></div>
                <div><dt>起码</dt><dd>{{ number(data.start_reading) }}</dd></div>
                <div><dt>止码</dt><dd>{{ number(data.end_reading) }}</dd></div>
                <div><dt>倍率</dt><dd>{{ number(data.multiplier) }}</dd></div>
                <div><dt>用电量</dt><dd>{{ number(data.power_usage) }} kWh</dd></div>
                <div><dt>账单号</dt><dd>{{ data.bill_no || '—' }}</dd></div>
              </dl>
              <div class="amount-box">
                <span>应付金额（人民币）</span>
                <strong>{{ money(data.payable_amount) }}</strong>
                <p>大写：人民币{{ data.payable_chinese }}</p>
              </div>
            </section>

            <footer class="sheet-foot">
              <p>本单据由系统根据考核与结算数据生成。</p>
              <div class="signature-line"><span>甲方经办人：</span><span>乙方确认人：</span><span>日期：</span></div>
            </footer>
          </article>
        </div>

        <footer class="dialog-actions no-print">
          <p>PDF 为 A4 单页；DOCX 为可编辑 Word 表格。</p>
          <div>
            <button class="btn" @click="emit('close')">关闭</button>
            <button class="btn" @click="print">打印</button>
            <button class="btn" :disabled="exportingPdf" @click="exportPdf">{{ exportingPdf ? '导出中…' : '导出 PDF' }}</button>
            <button class="btn" :disabled="exportingDocx" @click="exportDocx">{{ exportingDocx ? '导出中…' : '导出 DOCX' }}</button>
            <button class="btn" v-if="kind === 'service'" :disabled="loadingEvidence" @click="openEvidence">{{ loadingEvidence ? '加载中…' : '查看考核依据' }}</button>
            <button class="btn primary" :disabled="exporting" @click="exportExcel">{{ exporting ? '导出中…' : '导出 Excel' }}</button>
          </div>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { settlementsApi } from '@/api'
import AssessmentEvidencePreview from '@/components/AssessmentEvidencePreview.vue'
import type { EvidenceData } from '@/components/AssessmentEvidencePreview.vue'
import { useToastStore } from '@/stores/toast'

export interface SettlementTask {
  id: number
  month: string
  season: string
  service_start: string | null
  service_end: string | null
  measure_dates: string[]
  qualified_count: number
  total_count: number
  status: string
}

export interface SettlementDetailData {
  id: number
  month: string
  status: string
  payable_amount: string
  payable_chinese: string
  sign_file_id: number | null
  created_by: string | null
  created_at: string | null
  updated_by: string | null
  updated_at: string | null
  task?: SettlementTask | null
  [key: string]: unknown
}

const props = defineProps<{ kind: 'service' | 'power'; data: SettlementDetailData | null }>()
const emit = defineEmits<{ close: [] }>()
const dialogRef = ref<HTMLElement | null>(null)
const closeBtn = ref<HTMLButtonElement | null>(null)
const exporting = ref(false)
const exportingPdf = ref(false)
const exportingDocx = ref(false)
const loadingEvidence = ref(false)
const exportingEvidence = ref(false)
const exportingEvidencePdf = ref(false)
const exportingEvidenceDocx = ref(false)
const evidence = ref<EvidenceData | null>(null)
const toast = useToastStore()
const task = computed(() => props.data?.task)
watch(() => props.data, () => { evidence.value = null })
const title = computed(() => props.kind === 'service' ? '服务费结算单' : '转供电费结算单')
const numberFormatter = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 4 })
const moneyFormatter = new Intl.NumberFormat('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

function number(value: unknown) {
  const n = Number(value)
  return Number.isFinite(n) ? numberFormatter.format(n) : '—'
}
function money(value: unknown) {
  const n = Number(value)
  return Number.isFinite(n) ? `¥ ${moneyFormatter.format(n)} 元` : '—'
}
function percent(value: unknown) {
  const n = Number(value)
  return Number.isFinite(n) ? `${(n * 100).toFixed(2)}%` : '—'
}
function print() {
  document.title = `${props.data?.month || ''}${title.value}`
  window.print()
}
async function exportPdf() {
  if (!props.data || exportingPdf.value) return
  exportingPdf.value = true
  try {
    const request = props.kind === 'service'
      ? settlementsApi.exportServicePdf(props.data.id)
      : settlementsApi.exportPowerPdf(props.data.id)
    const { data } = await request
    download(data, `${props.data.month}_${title.value}_${props.data.id}.pdf`)
    toast.success(`${title.value} PDF 已导出`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'PDF 导出失败')
  } finally {
    exportingPdf.value = false
  }
}
async function exportDocx() {
  if (!props.data || exportingDocx.value) return
  exportingDocx.value = true
  try {
    const request = props.kind === 'service'
      ? settlementsApi.exportServiceDocx(props.data.id)
      : settlementsApi.exportPowerDocx(props.data.id)
    const { data } = await request
    download(data, `${props.data.month}_${title.value}_${props.data.id}.docx`)
    toast.success(`${title.value} DOCX 已导出`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'DOCX 导出失败')
  } finally {
    exportingDocx.value = false
  }
}
async function exportExcel() {
  if (!props.data || exporting.value) return
  exporting.value = true
  try {
    const request = props.kind === 'service'
      ? settlementsApi.exportServiceExcel(props.data.id)
      : settlementsApi.exportPowerExcel(props.data.id)
    const { data } = await request
    const url = URL.createObjectURL(data)
    const link = document.createElement('a')
    link.href = url
    link.download = `${props.data.month}_${title.value}_${props.data.id}.xlsx`
    document.body.appendChild(link)
    link.click()
    link.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    toast.success('Excel 结算单已导出')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'Excel 导出失败')
  } finally {
    exporting.value = false
  }
}
function download(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

async function openEvidence() {
  if (!props.data || loadingEvidence.value) return
  loadingEvidence.value = true
  try {
    const { data } = await settlementsApi.serviceEvidence(props.data.id)
    evidence.value = data
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '考核依据加载失败')
  } finally {
    loadingEvidence.value = false
  }
}

async function exportEvidence() {
  if (!props.data || exportingEvidence.value) return
  exportingEvidence.value = true
  try {
    const { data } = await settlementsApi.exportServiceEvidence(props.data.id)
    download(data, `${props.data.month}_考核表.xlsx`)
    toast.success('考核表 Excel 已导出')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '考核表导出失败')
  } finally {
    exportingEvidence.value = false
  }
}

async function exportEvidenceFormat(fmt: 'pdf' | 'docx') {
  if (!props.data || exportingEvidence.value) return
  const busy = fmt === 'pdf' ? exportingEvidencePdf : exportingEvidenceDocx
  if (busy.value) return
  busy.value = true
  try {
    const request = fmt === 'pdf'
      ? settlementsApi.exportServiceEvidencePdf(props.data.id)
      : settlementsApi.exportServiceEvidenceDocx(props.data.id)
    const { data } = await request
    download(data, `${props.data.month}_考核表_结算单${props.data.id}.${fmt}`)
    toast.success(`考核表 ${fmt.toUpperCase()} 已导出`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '考核表导出失败')
  } finally {
    busy.value = false
  }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    e.preventDefault()
    emit('close')
  }
  if (e.key !== 'Tab') return
  const nodes = dialogRef.value?.querySelectorAll<HTMLElement>('button, a[href], input, [tabindex="0"]')
  if (!nodes?.length) return
  const first = nodes[0]
  const last = nodes[nodes.length - 1]
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault()
    last.focus()
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault()
    first.focus()
  }
}

let previousOverflow = ''
let previousTitle = ''
onMounted(async () => {
  previousOverflow = document.body.style.overflow
  previousTitle = document.title
  document.body.style.overflow = 'hidden'
  window.addEventListener('afterprint', restoreTitle)
  await nextTick()
  closeBtn.value?.focus()
})
onUnmounted(() => {
  document.body.style.overflow = previousOverflow
  window.removeEventListener('afterprint', restoreTitle)
  restoreTitle()
})
function restoreTitle() {
  document.title = previousTitle || '温度监测管理平台'
}
</script>

<style scoped>
.settlement-backdrop { position: fixed; inset: 0; z-index: 150; display: grid; place-items: center; padding: 24px; background: rgba(28,25,23,.5); }
.settlement-dialog { width: min(920px, 100%); max-height: calc(100vh - 48px); display: flex; flex-direction: column; background: var(--card); border-radius: 12px; box-shadow: var(--shadow-toast); overflow: hidden; }
.dialog-head { display: flex; align-items: center; justify-content: space-between; padding: 18px 24px; border-bottom: 1px solid var(--line); }
.eyebrow { margin: 0 0 4px; color: var(--ink-3); font-size: var(--fs-xs); letter-spacing: .12em; }
.dialog-head h2 { margin: 0; font-size: var(--fs-lg); }
.icon-btn { width: 34px; height: 34px; border: 1px solid var(--line); border-radius: 6px; background: var(--card); color: var(--ink-2); cursor: pointer; font-size: 22px; line-height: 1; }
.dialog-body { overflow: auto; padding: 24px; background: var(--ref-bg); }
.print-sheet { max-width: 760px; margin: 0 auto; padding: 36px; background: #fff; color: #292524; border: 1px solid var(--line); }
.sheet-head { display: flex; justify-content: space-between; gap: 20px; padding-bottom: 20px; border-bottom: 2px solid #292524; }
.sheet-org { margin: 0 0 8px; color: #57534e; font-size: 12px; letter-spacing: .16em; }
.sheet-head h1 { margin: 0; font-size: 26px; letter-spacing: .08em; }
.sheet-sub { margin: 8px 0 0; color: #57534e; font-size: 13px; }
.sheet-section { margin-top: 24px; }
.sheet-section h2 { margin: 0 0 12px; font-size: 15px; font-weight: 600; }
.detail-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0; margin: 0; border-top: 1px solid #d6d3d1; border-left: 1px solid #d6d3d1; }
.detail-grid > div { display: grid; grid-template-columns: 120px minmax(0, 1fr); min-height: 40px; border-right: 1px solid #d6d3d1; border-bottom: 1px solid #d6d3d1; font-size: 13px; }
.detail-grid .span-2 { grid-column: 1 / -1; }
.detail-grid dt, .detail-grid dd { margin: 0; padding: 10px 12px; word-break: break-word; }
.detail-grid dt { color: #57534e; background: #f7f6f3; }
.detail-grid dd { font-family: var(--font-num); }
.detail-grid .emphasis { font-weight: 700; }
.amount-box { margin-top: 16px; padding: 16px 20px; border: 1px solid #d6d3d1; background: #faf9f7; }
.amount-box span { font-size: 13px; }
.amount-box strong { float: right; font-family: var(--font-num); font-size: 22px; }
.amount-box p { clear: both; margin: 12px 0 0; padding-top: 10px; border-top: 1px dashed #d6d3d1; font-size: 13px; }
.evidence-tbl { width: 100%; border-collapse: collapse; font-size: 10px; }
.evidence-tbl th, .evidence-tbl td { padding: 4px 6px; border: 1px solid #d6d3d1; text-align: left; vertical-align: top; }
.evidence-tbl th { background: #f7f6f3; font-weight: 600; }
.sheet-foot { margin-top: 32px; color: #57534e; font-size: 12px; }
.signature-line { display: flex; justify-content: space-between; gap: 24px; margin-top: 36px; }
.signature-line span { flex: 1; padding-top: 8px; border-top: 1px solid #a8a29e; }
.dialog-actions { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 14px 24px; border-top: 1px solid var(--line); }
.dialog-actions p { margin: 0; color: var(--ink-3); font-size: var(--fs-xs); }
.dialog-actions > div { display: flex; gap: 8px; }
@media (max-width: 680px) {
  .settlement-backdrop { padding: 0; }
  .settlement-dialog { max-height: 100vh; height: 100vh; border-radius: 0; }
  .dialog-body { padding: 12px; }
  .print-sheet { padding: 20px 14px; }
  .detail-grid { grid-template-columns: 1fr; }
  .detail-grid .span-2 { grid-column: auto; }
  .dialog-actions { align-items: flex-end; flex-direction: column; }
}
@media (prefers-reduced-motion: reduce) { .settlement-backdrop, .settlement-dialog { animation: none; } }
</style>
