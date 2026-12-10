<template>
  <div>
    <div class="page-head">
      <div>
        <h1>测温录入</h1>
        <p>数据来自双方现场共同测温。可逐点录入，或下载模板填写后批量导入（Excel / CSV）。平台数据仅供参考，不参与达标率与结算。</p>
      </div>
      <button class="btn" @click="downloadTemplate">下载导入模板</button>
    </div>

    <ConditionBar :season="activeSeason" :note="currentTask ? `当前任务 ${currentTask.month}` : '未选任务，按当前月份推断'" />

    <div v-if="isFrozen" class="notice-warn">
      当前任务处于「{{ currentTask?.status }}」，测温记录已冻结，不可新增或修改。如需更正，请到「月度考核」页解封任务。
    </div>

    <div class="card card-pad">
      <h3 class="card-title">选择考核任务</h3>
      <p class="muted small">选中任务后，录入/导入的测温数据才归集到该月并参与 48 条明细核算；同时决定按供热季还是供冷季判定达标。批量导入必须先选任务。</p>
      <div class="inline-form mt-6">
        <div class="form-field mnw-260">
          <label>月度考核任务</label>
          <select v-model="selectedTaskId" @change="onTaskChange">
            <option :value="undefined">仅记录，不参与考核汇总</option>
            <option v-for="t in tasks" :key="t.id" :value="t.id">{{ t.month }} · {{ t.season === 'heating' ? '供热季' : '供冷季' }} · {{ t.status }}</option>
          </select>
        </div>
        <div class="muted small" v-if="currentTask">
          测温日期：{{ (currentTask.measure_dates || []).join('、') }}
          <template v-if="currentTask.service_start"> ｜ 服务期：{{ currentTask.service_start }} 至 {{ currentTask.service_end }}</template>
          ｜ 达标 {{ currentTask.qualified_count }}/{{ currentTask.total_count }}
        </div>
      </div>
      <div v-if="progress && selectedTaskId" class="hint-box mt-6">
        <div class="small">
          录入进度：{{ progress.total_valid }}/{{ progress.total_expected }} 条有效记录
          <span v-for="r in progress.rounds" :key="r.measure_seq" class="ml-6">
            第{{ r.measure_seq }}次 {{ r.valid_count }}/16{{ r.completed ? ' ✓' : '' }}
          </span>
        </div>
        <div v-if="progress.all_completed" class="small mt-6">
          本次任务 3 次测温已全部录入完成，请到「月度考核」页执行汇总核算。
        </div>
      </div>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">
        {{ editingId ? '修改测温记录' : '单条录入' }}
        <span v-if="editingReading" class="muted small"> · {{ editingReading.point_no }} {{ formatTime(editingReading.measure_time) }}</span>
      </h3>
      <form class="inline-form" @submit.prevent="onSingle">
        <div class="form-field">
          <label>测点编号</label>
          <select v-model="single.point_no">
            <option v-for="p in points" :key="p.id" :value="p.point_no">{{ p.point_no }} · {{ p.floor }}</option>
          </select>
        </div>
        <div class="form-field">
          <label>测温时间</label>
          <input v-model="single.measure_time" type="datetime-local" required />
        </div>
        <div class="form-field mw-130">
          <label>第几次</label>
          <select v-model.number="single.measure_seq"><option :value="1">第1次</option><option :value="2">第2次</option><option :value="3">第3次</option></select>
        </div>
        <div class="form-field mw-140">
          <label>温度值（空间）</label>
          <input v-model="single.temp_value" placeholder="如 19.5" />
        </div>
        <div class="form-field mw-130">
          <label>符合性（供回水）</label>
          <select v-model="single.compliance"><option value="">—</option><option value="符合">符合</option><option value="异常">异常</option></select>
        </div>
        <button class="btn primary" type="submit" :disabled="submitting || isFrozen">
          {{ isFrozen ? '任务已冻结' : (submitting ? (editingId ? '保存中…' : '录入中…') : (editingId ? '保存修改' : '录入')) }}
        </button>
        <button v-if="editingId" class="btn" type="button" @click="cancelEdit">取消修改</button>
      </form>
      <p class="muted small">提示：空间测点填温度值，供回水测点（G01/G02）填符合性。修改记录会重新判定达标。</p>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">批量导入</h3>
      <div v-if="importResult" class="hint-box">
        导入成功 {{ importResult.imported }} 条，失败 {{ importResult.failed }} 条（{{ importResult.season === 'heating' ? '供热季' : '供冷季' }}）。
        <div v-if="importResult.errors?.length" class="small mt-6">
          前若干错误：{{ importResult.errors.slice(0, 5).join('；') }}
        </div>
      </div>
      <div class="inline-form mt-6">
        <div class="form-field mnw-260">
          <label>选择文件（.xlsx / .csv）</label>
          <input ref="fileInput" type="file" accept=".xlsx,.csv" @change="onFileChange" />
        </div>
        <button class="btn primary" @click="onImport" :disabled="!importFile || !selectedTaskId || importing || isFrozen">
          {{ importing ? '导入中…' : '导入到所选任务' }}
        </button>
        <span class="muted small">需先选择上方考核任务</span>
      </div>
    </div>

    <div class="card card-pad ledger">
      <h3 class="card-title">测温记录（{{ filteredReadings.length }}）</h3>
      <ActionToolbar :actions="toolbarActions" @action="onToolbarAction" />
      <SkeletonTable v-if="loading" :rows="5" :cols="8" label="测温记录加载中" />
      <div v-else class="table-wrap">
        <table class="tbl">
          <thead>
            <tr><th scope="col">测点</th><th scope="col">测温时间</th><th scope="col">次序</th><th scope="col" class="num">温度</th><th scope="col">符合性</th><th scope="col">达标</th><th scope="col">营业时段</th><th scope="col" class="num ref-col">平台参考温度</th></tr>
          </thead>
          <tbody>
            <tr
              v-for="r in filteredReadings.slice(0, 200)"
              :key="r.id"
              class="cursor-pointer"
              :class="{ 'row-active': selectedId === r.id }"
              tabindex="0"
              role="button"
              :aria-pressed="selectedId === r.id"
              @click="selectedId = r.id"
              @keydown.enter="selectedId = r.id"
              @keydown.space.prevent="selectedId = r.id"
            >
              <td><b>{{ r.point_no }}</b></td>
              <td>{{ formatTime(r.measure_time) }}</td>
              <td>第{{ r.measure_seq }}次</td>
              <td class="num">{{ r.temp_value ?? '—' }}</td>
              <td>{{ r.compliance ?? '—' }}</td>
              <td>
                <span v-if="r.is_qualified === true" class="tag ok">达标</span>
                <span v-else-if="r.is_qualified === false" class="tag bad">不达标</span>
                <span v-else class="tag gray">—</span>
              </td>
              <td><span class="tag" :class="r.in_business_hour ? 'info' : 'gray'">{{ r.in_business_hour ? '是' : '否' }}</span></td>
              <td class="num ref-col">{{ referenceTemp(r) }}</td>
            </tr>
          </tbody>
        </table>
        <div v-if="!filteredReadings.length" class="empty">
          暂无测温记录<br />
          <span class="muted small">在上方选择考核任务后逐条录入，或用「批量导入」一次性导入 Excel / CSV</span>
        </div>
        <p v-if="filteredReadings.length > 200" class="muted small">
          仅显示前 200 条，共 {{ filteredReadings.length }} 条；可在上方切换考核任务查看对应记录。
        </p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { pointsApi, readingsApi, assessmentsApi, monitoringApi } from '@/api'
import { useToastStore } from '@/stores/toast'
import { useConfirmStore } from '@/stores/confirm'
import ActionToolbar from '@/components/ActionToolbar.vue'
import ConditionBar from '@/components/ConditionBar.vue'
import SkeletonTable from '@/components/SkeletonTable.vue'
import type { ToolbarAction } from '@/components/action-toolbar'
import { formatTime } from '@/utils/format'

interface Point { id: number; point_no: string; floor: string }
interface Task { id: number; month: string; season: string; status: string; measure_dates: string[]; service_start?: string | null; service_end?: string | null; qualified_count: number; total_count: number }
interface Reading { id: number; point_no: string; measure_time: string; measure_seq: number; temp_value: string | null; compliance: string | null; is_qualified: boolean | null; in_business_hour: boolean }

const points = ref<Point[]>([])
const tasks = ref<Task[]>([])
const readings = ref<Reading[]>([])
const monitorReadings = ref<{ point_no: string; collect_time: string; temp_value: string | null }[]>([])
const selectedTaskId = ref<number | undefined>(undefined)
const loading = ref(true)
const submitting = ref(false)
const importing = ref(false)
const editingId = ref<number | null>(null)
const selectedId = ref<number | null>(null)
const deletingId = ref<number | null>(null)
const toast = useToastStore()
const confirm = useConfirmStore()
const importResult = ref<{ imported: number; failed: number; errors: string[]; season: string } | null>(null)
const importFile = ref<File | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
interface Progress {
  task_id: number
  month: string
  total_valid: number
  total_expected: number
  all_completed: boolean
  can_summarize: boolean
  rounds: { measure_seq: number; valid_count: number; completed: boolean; missing_points: string[] }[]
}
const progress = ref<Progress | null>(null)
const prevCompleted = ref<boolean[]>([false, false, false])
const prevAll = ref(false)

const single = reactive({ point_no: '', measure_time: '', measure_seq: 1, temp_value: '', compliance: '' })
const currentTask = computed(() => tasks.value.find((t) => t.id === selectedTaskId.value))
// 任务非进行中（待签字/已锁定）时测温冻结，不可增删改
const isFrozen = computed(() => !!currentTask.value && currentTask.value.status !== '进行中')
// 供冷季 4–10 月，其余供热季；选中任务时以任务为准
const activeSeason = computed<'heating' | 'cooling'>(() => {
  if (currentTask.value) return currentTask.value.season === 'cooling' ? 'cooling' : 'heating'
  const month = new Date().getMonth() + 1
  return month >= 4 && month <= 10 ? 'cooling' : 'heating'
})
// 列表已由后端按 assess_id 过滤（见 loadReadings），此处直接使用
const filteredReadings = computed(() => readings.value)
const selectedReading = computed(() => readings.value.find((r) => r.id === selectedId.value) ?? null)
const editingReading = computed(() => readings.value.find((r) => r.id === editingId.value) ?? null)

const toolbarActions = computed<ToolbarAction[]>(() => [
  { key: 'add', label: '新增', variant: 'primary', disabled: isFrozen.value },
  { key: 'edit', label: '编辑', disabled: !selectedReading.value || isFrozen.value },
  {
    key: 'delete',
    label: deletingId.value !== null ? '删除中…' : '删除',
    variant: 'danger',
    disabled: !selectedReading.value || deletingId.value !== null || isFrozen.value,
  },
])

function onToolbarAction(key: string) {
  if (isFrozen.value) {
    toast.error('任务已冻结，请先到「月度考核」页解封')
    return
  }
  if (key === 'add') onAddReading()
  else if (key === 'edit') onEditSelected()
  else if (key === 'delete') onDeleteSelected()
}

async function loadAll() {
  const [p, t, m] = await Promise.all([
    pointsApi.list(), assessmentsApi.listTasks(), monitoringApi.readings({ limit: 2000 }),
  ])
  points.value = p.data
  tasks.value = t.data
  monitorReadings.value = m.data
  if (points.value.length && !single.point_no) single.point_no = points.value[0].point_no
  await loadReadings()
}

/** 平台参考温度：同测点、采集时间与测温时间最接近的一条（仅展示，不参与判定）。 */
function referenceTemp(r: Reading): string {
  if (!monitorReadings.value.length) return '—'
  const t = new Date(r.measure_time.replace(' ', 'T')).getTime()
  let best: { temp_value: string | null; diff: number } | null = null
  for (const m of monitorReadings.value) {
    if (m.point_no !== r.point_no || !m.temp_value) continue
    const diff = Math.abs(new Date(m.collect_time.replace(' ', 'T')).getTime() - t)
    if (!best || diff < best.diff) best = { temp_value: m.temp_value, diff }
  }
  // 只展示 12 小时内的参考值，避免跨期误配
  return best && best.diff <= 12 * 3600 * 1000 ? (best.temp_value ?? '—') : '—'
}

async function loadReadings() {
  loading.value = true
  try {
    readings.value = (await readingsApi.list(selectedTaskId.value)).data
    await refreshProgress()
  } finally {
    loading.value = false
  }
}

/** 刷新进度；仅在“从未完成→完成”的跃迁时提示，避免重复弹窗。 */
async function refreshProgress(notify = false) {
  if (!selectedTaskId.value) {
    progress.value = null
    prevCompleted.value = [false, false, false]
    prevAll.value = false
    return
  }
  try {
    const { data } = await assessmentsApi.progress(selectedTaskId.value)
    if (notify) {
      data.rounds.forEach((r: Progress['rounds'][number], i: number) => {
        if (r.completed && !prevCompleted.value[i]) {
          toast.success(`第 ${r.measure_seq} 次测温录入结束（${r.valid_count}/16）`)
        }
      })
      if (data.all_completed && !prevAll.value) {
        toast.success('本次任务 3 次测温录入全部结束，请到「月度考核」执行汇总核算')
      }
    }
    progress.value = data
    prevCompleted.value = data.rounds.map((r: Progress['rounds'][number]) => r.completed)
    prevAll.value = data.all_completed
  } catch {
    progress.value = null
  }
}

async function onTaskChange() {
  importResult.value = null
  if (editingId.value) cancelEdit()
  selectedId.value = null
  await loadReadings()
}

async function onSingle() {
  submitting.value = true
  try {
    let time = single.measure_time
    if (time && time.length === 16) time += ':00'
    const payload: Record<string, unknown> = {
      point_no: single.point_no,
      measure_time: time,
      measure_seq: single.measure_seq,
      temp_value: single.temp_value || null,
      compliance: single.compliance || null,
      assess_id: selectedTaskId.value ?? null,
    }
    if (editingId.value) {
      await readingsApi.update(editingId.value, payload)
      toast.success('修改已保存')
      editingId.value = null
    } else {
      await readingsApi.create(payload)
      toast.success('录入成功')
    }
    await loadReadings()
    await refreshProgress(true)
  } catch (e) {
    toast.error(e instanceof Error ? e.message : (editingId.value ? '保存失败' : '录入失败'))
  } finally {
    submitting.value = false
  }
}

function onAddReading() {
  cancelEdit()
  selectedId.value = null
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function onEditSelected() {
  if (selectedReading.value) onEditReading(selectedReading.value)
}

function onDeleteSelected() {
  if (selectedReading.value) onDeleteReading(selectedReading.value)
}

function onEditReading(r: Reading) {
  selectedId.value = r.id
  editingId.value = r.id
  single.point_no = r.point_no
  single.measure_time = formatTime(r.measure_time)
  single.measure_seq = r.measure_seq || 1
  single.temp_value = r.temp_value ?? ''
  single.compliance = r.compliance ?? ''
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function cancelEdit() {
  editingId.value = null
  single.point_no = points.value[0]?.point_no ?? ''
  single.measure_time = ''
  single.measure_seq = 1
  single.temp_value = ''
  single.compliance = ''
}

async function onDeleteReading(r: Reading) {
  const ok = await confirm.ask({
    title: '删除测温记录',
    message: `确定删除 ${r.point_no} 在 ${formatTime(r.measure_time)} 的测温记录吗？删除后不可恢复。`,
    confirmText: '删除',
    danger: true,
  })
  if (!ok) return
  deletingId.value = r.id
  try {
    await readingsApi.remove(r.id)
    if (selectedId.value === r.id) selectedId.value = null
    if (editingId.value === r.id) cancelEdit()
    toast.success('测温记录已删除')
    await loadReadings()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '删除失败')
  } finally {
    deletingId.value = null
  }
}

function onFileChange(e: Event) {
  const target = e.target as HTMLInputElement
  importFile.value = target.files?.[0] ?? null
}

async function onImport() {
  if (!importFile.value || !selectedTaskId.value) return
  importing.value = true
  importResult.value = null
  try {
    const { data } = await readingsApi.import(selectedTaskId.value, importFile.value)
    importResult.value = data
    if (data.failed === 0) toast.success(`导入完成，共 ${data.imported} 条`)
    else toast.error(`导入整单拒绝：${data.failed} 条失败，请查看明细`)
    await loadReadings()
    await refreshProgress(true)
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '导入失败')
  } finally {
    importing.value = false
    if (fileInput.value) fileInput.value.value = ''
    importFile.value = null
  }
}

function downloadTemplate() {
  window.location.href = readingsApi.templateUrl()
}

onMounted(loadAll)
</script>
