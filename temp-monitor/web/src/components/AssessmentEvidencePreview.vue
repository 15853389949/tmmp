<template>
  <Teleport to="body">
    <div v-if="data" class="evidence-backdrop" @click.self="emit('close')">
      <section
        ref="dialogRef"
        class="evidence-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="evidence-preview-title"
        @keydown="onKeydown"
      >
        <header class="dialog-head no-print">
          <div>
            <p class="eyebrow">考核表预览</p>
            <h2 id="evidence-preview-title">{{ data.month }} 考核表</h2>
          </div>
          <button ref="closeBtn" class="icon-btn" aria-label="关闭考核表预览" @click="emit('close')">×</button>
        </header>

        <div class="dialog-body">
          <article class="print-sheet evidence-print">
            <header class="sheet-head">
              <div>
                <p class="sheet-org">项目名称：{{ data.project_name }}</p>
                <h1>考核表</h1>
                <p class="sheet-sub">服务单位：{{ data.service_unit }}</p>
                <p class="sheet-sub">{{ data.month }} · 关联任务 #{{ data.task_id }} · {{ data.season }}</p>
              </div>
              <p class="sheet-tag">考核依据附件</p>
            </header>

            <section class="sheet-section">
              <h2>一、48 次测温结果</h2>
              <table class="evidence-tbl">
                <thead>
                  <tr>
                    <th>测点</th><th>位置</th>
                    <th v-for="d in data.measure_dates" :key="d">{{ d }}</th>
                    <th>达标</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="cell in data.cells" :key="cell.point_no">
                    <td>{{ cell.point_no }}</td>
                    <td>{{ cell.location }}</td>
                    <td v-for="item in cell.values" :key="item.measure_seq">{{ item.value }}｜{{ item.status }}</td>
                    <td>{{ cell.qualified_in_row }}/3</td>
                  </tr>
                </tbody>
              </table>
            </section>

            <section class="sheet-section">
              <h2>二、考核统计与其他扣减</h2>
              <p class="small">应测 {{ data.expected_count }} 次 · 有效 {{ data.valid_count }} 次 · 达标 {{ data.qualified_count }} 次 · 异常 {{ data.abnormal_count }} 次 · 非营业时段 {{ data.out_of_hours_count }} 次 · 达标率 {{ (Number(data.pass_rate) * 100).toFixed(2) }}%</p>
              <p v-if="!data.deductions.length" class="small">其他扣减：无</p>
              <table v-else class="evidence-tbl">
                <thead><tr><th>序号</th><th>事项</th><th>金额</th><th>说明</th></tr></thead>
                <tbody>
                  <tr v-for="row in data.deductions" :key="row.item_no">
                    <td>{{ row.item_no }}</td><td>{{ row.subject }}</td>
                    <td>{{ money(row.amount) }} 元</td><td>{{ row.note }}</td>
                  </tr>
                </tbody>
              </table>
            </section>
          </article>
        </div>

        <footer class="dialog-actions no-print">
          <p>PDF 为 A4 单页；DOCX 为可编辑 Word 表格；打印仅输出上方考核表。</p>
          <div>
            <button class="btn" @click="emit('close')">关闭</button>
            <button class="btn" @click="print">打印</button>
            <button class="btn" :disabled="exportingPdf" @click="emit('export-pdf')">{{ exportingPdf ? '导出中…' : '导出 PDF' }}</button>
            <button class="btn" :disabled="exportingDocx" @click="emit('export-docx')">{{ exportingDocx ? '导出中…' : '导出 DOCX' }}</button>
            <button class="btn primary" :disabled="exporting" @click="emit('export')">{{ exporting ? '导出中…' : '导出 Excel' }}</button>
          </div>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref } from 'vue'

export interface EvidenceCell {
  point_no: string
  location: string
  qualified_in_row: number
  values: { measure_seq: number; value: string; status: string }[]
}

export interface EvidenceData {
  project_name: string
  service_unit: string
  task_id: number
  month: string
  season: string
  measure_dates: string[]
  cells: EvidenceCell[]
  expected_count: number
  valid_count: number
  qualified_count: number
  abnormal_count: number
  out_of_hours_count?: number
  pass_rate: string
  deductions: { item_no: number; subject: string; amount: string; note: string }[]
}

const props = defineProps<{ data: EvidenceData | null; exporting?: boolean; exportingPdf?: boolean; exportingDocx?: boolean }>()
const emit = defineEmits<{ close: []; export: []; 'export-pdf': []; 'export-docx': [] }>()

const dialogRef = ref<HTMLElement | null>(null)
const closeBtn = ref<HTMLButtonElement | null>(null)
const moneyFormatter = new Intl.NumberFormat('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
let previousTitle = ''
let previousOverflow = ''

function money(value: unknown) {
  const n = Number(value)
  return Number.isFinite(n) ? moneyFormatter.format(n) : '0.00'
}

function print() {
  document.title = `${props.data?.month || ''}_考核表`
  window.print()
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    e.preventDefault()
    emit('close')
    return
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

function restore() {
  document.title = previousTitle || '温度监测管理平台'
  document.body.style.overflow = previousOverflow
  window.removeEventListener('afterprint', restore)
}

onMounted(async () => {
  previousTitle = document.title
  previousOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  window.addEventListener('afterprint', restore)
  await nextTick()
  closeBtn.value?.focus()
})

onUnmounted(restore)
</script>

<style scoped>
.evidence-backdrop { position: fixed; inset: 0; z-index: 200; display: grid; place-items: center; padding: 24px; background: rgba(28,25,23,.5); }
.evidence-dialog { width: min(1020px, 100%); max-height: calc(100vh - 48px); display: flex; flex-direction: column; background: var(--card); border-radius: 12px; box-shadow: var(--shadow-toast); overflow: hidden; }
.dialog-head { display: flex; align-items: center; justify-content: space-between; padding: 16px 22px; border-bottom: 1px solid var(--line); }
.eyebrow { margin: 0 0 4px; color: var(--ink-3); font-size: var(--fs-xs); letter-spacing: .12em; }
.dialog-head h2 { margin: 0; font-size: var(--fs-lg); }
.icon-btn { width: 34px; height: 34px; border: 1px solid var(--line); border-radius: 6px; background: var(--card); color: var(--ink-2); cursor: pointer; font-size: 22px; line-height: 1; }
.dialog-body { overflow: auto; padding: 20px; background: var(--ref-bg); }
.print-sheet { margin: 0 auto; padding: 28px; background: #fff; color: #292524; border: 1px solid #d6d3d1; }
.sheet-head { display: flex; justify-content: space-between; gap: 20px; padding-bottom: 14px; border-bottom: 2px solid #292524; }
.sheet-org, .sheet-sub, .sheet-tag { margin: 0 0 6px; color: #57534e; font-size: 12px; }
.sheet-head h1 { margin: 0 0 6px; font-size: 25px; letter-spacing: .08em; }
.sheet-tag { align-self: flex-start; padding: 4px 8px; border: 1px solid #a8a29e; }
.sheet-section { margin-top: 20px; }
.sheet-section h2 { margin: 0 0 8px; font-size: 14px; font-weight: 700; }
.evidence-tbl { width: 100%; border-collapse: collapse; font-size: 10px; }
.evidence-tbl th, .evidence-tbl td { padding: 4px 6px; border: 1px solid #d6d3d1; text-align: left; vertical-align: top; }
.evidence-tbl th { background: #f7f6f3; font-weight: 600; }
.small { font-size: 12px; }
.dialog-actions { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 14px 22px; border-top: 1px solid var(--line); }
.dialog-actions p { margin: 0; color: var(--ink-3); font-size: var(--fs-xs); }
.dialog-actions > div { display: flex; gap: 8px; flex-wrap: wrap; }
@media (max-width: 680px) {
  .evidence-backdrop { padding: 0; }
  .evidence-dialog { width: 100%; max-height: 100vh; height: 100vh; border-radius: 0; }
  .dialog-body { padding: 12px; }
  .print-sheet { padding: 16px 10px; }
  .dialog-actions { align-items: flex-end; flex-direction: column; }
}
</style>
