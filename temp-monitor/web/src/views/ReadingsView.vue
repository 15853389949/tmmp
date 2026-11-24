<template>
  <div>
    <div class="page-head">
      <div>
        <h1>测温录入</h1>
        <p>数据来自双方现场共同测温。可逐点录入，或下载模板填写后批量导入（Excel / CSV）。</p>
      </div>
      <button class="btn" @click="downloadTemplate">下载导入模板</button>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">选择考核任务</h3>
      <div class="inline-form">
        <div class="form-field" style="min-width:260px">
          <label>月度考核任务</label>
          <select v-model="selectedTaskId" @change="onTaskChange">
            <option :value="undefined">（不关联任务，直接录入）</option>
            <option v-for="t in tasks" :key="t.id" :value="t.id">{{ t.month }} · {{ t.season === 'heating' ? '供热季' : '供冷季' }} · {{ t.status }}</option>
          </select>
        </div>
        <div class="muted small" v-if="currentTask">
          测温日期：{{ (currentTask.measure_dates || []).join('、') }} ｜ 达标 {{ currentTask.qualified_count }}/{{ currentTask.total_count }}
        </div>
      </div>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">单条录入</h3>
      <div v-if="msg" :class="msgOk ? 'hint-box' : 'login-error'">{{ msg }}</div>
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
        <div class="form-field" style="max-width:130px">
          <label>第几次</label>
          <select v-model.number="single.measure_seq"><option :value="1">第1次</option><option :value="2">第2次</option><option :value="3">第3次</option></select>
        </div>
        <div class="form-field" style="max-width:140px">
          <label>温度值（空间）</label>
          <input v-model="single.temp_value" placeholder="如 19.5" />
        </div>
        <div class="form-field" style="max-width:130px">
          <label>符合性（供回水）</label>
          <select v-model="single.compliance"><option value="">—</option><option value="符合">符合</option><option value="异常">异常</option></select>
        </div>
        <button class="btn primary" type="submit" :disabled="submitting">录入</button>
      </form>
      <p class="muted small">提示：空间测点填温度值，供回水测点（T15/T16）填符合性。</p>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">批量导入</h3>
      <div v-if="importResult" class="hint-box">
        导入成功 {{ importResult.imported }} 条，失败 {{ importResult.failed }} 条（{{ importResult.season === 'heating' ? '供热季' : '供冷季' }}）。
        <div v-if="importResult.errors?.length" class="small" style="margin-top:6px">
          前若干错误：{{ importResult.errors.slice(0, 5).join('；') }}
        </div>
      </div>
      <div class="inline-form" style="margin-top:6px">
        <div class="form-field" style="min-width:260px">
          <label>选择文件（.xlsx / .csv）</label>
          <input ref="fileInput" type="file" accept=".xlsx,.csv" @change="onFileChange" />
        </div>
        <button class="btn primary" @click="onImport" :disabled="!importFile || !selectedTaskId || importing">
          {{ importing ? '导入中…' : '导入到所选任务' }}
        </button>
        <span class="muted small">需先选择上方考核任务</span>
      </div>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">测温记录（{{ filteredReadings.length }}）</h3>
      <div v-if="loading" class="loading">加载中…</div>
      <div v-else class="table-wrap">
        <table class="tbl">
          <thead>
            <tr><th>测点</th><th>测温时间</th><th>次序</th><th class="num">温度</th><th>符合性</th><th>达标</th><th>营业时段</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in filteredReadings.slice(0, 200)" :key="r.id">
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
            </tr>
          </tbody>
        </table>
        <div v-if="!filteredReadings.length" class="empty">暂无测温记录</div>
        <p v-if="filteredReadings.length > 200" class="muted small">仅显示前 200 条，共 {{ filteredReadings.length }} 条。</p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { pointsApi, readingsApi, assessmentsApi } from '@/api'

interface Point { id: number; point_no: string; floor: string }
interface Task { id: number; month: string; season: string; status: string; measure_dates: string[]; qualified_count: number; total_count: number }
interface Reading { id: number; point_no: string; measure_time: string; measure_seq: number; temp_value: string | null; compliance: string | null; is_qualified: boolean | null; in_business_hour: boolean }

const points = ref<Point[]>([])
const tasks = ref<Task[]>([])
const readings = ref<Reading[]>([])
const selectedTaskId = ref<number | undefined>(undefined)
const loading = ref(true)
const submitting = ref(false)
const importing = ref(false)
const msg = ref('')
const msgOk = ref(false)
const importResult = ref<{ imported: number; failed: number; errors: string[]; season: string } | null>(null)
const importFile = ref<File | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)

const single = reactive({ point_no: '', measure_time: '', measure_seq: 1, temp_value: '', compliance: '' })
const currentTask = computed(() => tasks.value.find((t) => t.id === selectedTaskId.value))
const filteredReadings = computed(() =>
  selectedTaskId.value ? readings.value : readings.value,
)

function formatTime(t: string) {
  return t ? t.replace('T', ' ').slice(0, 19) : ''
}

async function loadAll() {
  const [p, t] = await Promise.all([pointsApi.list(), assessmentsApi.listTasks()])
  points.value = p.data
  tasks.value = t.data
  if (points.value.length && !single.point_no) single.point_no = points.value[0].point_no
  await loadReadings()
}

async function loadReadings() {
  loading.value = true
  try {
    readings.value = (await readingsApi.list(selectedTaskId.value)).data
  } finally {
    loading.value = false
  }
}

async function onTaskChange() {
  importResult.value = null
  await loadReadings()
}

async function onSingle() {
  msg.value = ''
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
    await readingsApi.create(payload)
    msgOk.value = true
    msg.value = '录入成功'
    await loadReadings()
  } catch (e) {
    msgOk.value = false
    msg.value = e instanceof Error ? e.message : '录入失败'
  } finally {
    submitting.value = false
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
    msgOk.value = data.failed === 0
    msg.value = data.failed === 0 ? '导入完成' : '导入存在部分失败，请查看明细'
    await loadReadings()
  } catch (e) {
    msgOk.value = false
    msg.value = e instanceof Error ? e.message : '导入失败'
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
