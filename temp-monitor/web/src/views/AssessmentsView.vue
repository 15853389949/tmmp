<template>
  <div>
    <div class="page-head">
      <div>
        <h1>月度考核</h1>
        <p>每月固定 3 次现场测温、共 48 条明细；达标率与扣费依据开发文档规则自动核算。平台数据仅供参考，不参与达标率与结算。</p>
      </div>
    </div>

    <ConditionBar :season="activeSeason" :note="selectedTask ? `当前任务 ${selectedTask.month}` : '选中任务可查看对应工况'" />

    <div class="card card-pad" v-if="showCreate">
      <h3 class="card-title">生成月度考核任务</h3>
      <div v-if="createError" class="msg-error">{{ createError }}</div>
      <form class="inline-form" @submit.prevent="onCreate">
        <div class="form-field">
          <label>考核月份</label>
          <input v-model="createForm.month" type="month" required />
        </div>
        <div class="form-field">
          <label>第 1 次测温日期</label>
          <input v-model="createForm.dates[0]" type="date" required />
        </div>
        <div class="form-field">
          <label>第 2 次测温日期</label>
          <input v-model="createForm.dates[1]" type="date" required />
        </div>
        <div class="form-field">
          <label>第 3 次测温日期</label>
          <input v-model="createForm.dates[2]" type="date" required />
        </div>
        <button class="btn primary" type="submit" :disabled="creating">生成</button>
      </form>
      <p class="muted small">固定生成 16 测点 × 3 次 = 48 条明细；供冷季 4–10 月，供热季其余月份。</p>
    </div>

    <div class="card card-pad" v-if="editingTask">
      <h3 class="card-title">编辑考核任务 · {{ editingTask.month }}</h3>
      <div v-if="editError" class="msg-error">{{ editError }}</div>
      <form class="inline-form" @submit.prevent="onSave">
        <div class="form-field">
          <label>考核月份</label>
          <input v-model="editForm.month" type="month" required />
        </div>
        <div class="form-field">
          <label>第 1 次测温日期</label>
          <input v-model="editForm.dates[0]" type="date" required />
        </div>
        <div class="form-field">
          <label>第 2 次测温日期</label>
          <input v-model="editForm.dates[1]" type="date" required />
        </div>
        <div class="form-field">
          <label>第 3 次测温日期</label>
          <input v-model="editForm.dates[2]" type="date" required />
        </div>
        <button class="btn primary" type="submit" :disabled="saving">{{ saving ? '保存中…' : '保存' }}</button>
        <button class="btn" type="button" @click="editingTask = null">取消</button>
      </form>
      <p class="muted small edit-season-hint" :class="{ 'is-changed': editSeasonChanged }">
        {{ editSeasonHint }}
      </p>
    </div>

    <div class="card card-pad ledger">
      <h3 class="card-title">考核任务列表</h3>
      <ActionToolbar :actions="toolbarActions" @action="onToolbarAction" />
      <div v-if="loading" class="loading">加载中…</div>
      <div v-else class="table-wrap">
        <table class="tbl">
          <thead>
            <tr><th>月份</th><th>供能季</th><th class="num">达标/总数</th><th class="num">达标率</th><th>状态</th></tr>
          </thead>
          <tbody>
            <tr
              v-for="t in tasks"
              :key="t.id"
              class="cursor-pointer"
              :class="{ 'row-active': selectedId === t.id }"
              @click="selectedId = t.id"
            >
              <td><b>{{ t.month }}</b></td>
              <td>{{ t.season === 'heating' ? '供热季' : '供冷季' }}</td>
              <td class="num">{{ t.qualified_count }} / {{ t.total_count }}</td>
              <td class="num"><span class="tag" :class="rateTag(t.pass_rate)">{{ t.pass_rate }}%</span></td>
              <td><span class="tag" :class="statusTag(t.status)">{{ t.status }}</span></td>
            </tr>
          </tbody>
        </table>
        <div v-if="!tasks.length" class="empty">暂无考核任务，点击工具栏「新增」生成月度任务</div>
      </div>
    </div>

    <div class="card card-pad ledger" v-if="detailTask">
      <h3 class="card-title">{{ detailTask.month }} 考核明细（{{ items.length }} 条）</h3>
      <div class="table-wrap">
        <table class="tbl">
          <thead>
            <tr><th>测点</th><th>位置</th><th>次序</th><th>达标判定</th><th>判定依据</th><th class="num ref-col">平台参考温度</th></tr>
          </thead>
          <tbody>
            <tr v-for="(it, i) in items" :key="i">
              <td><b>{{ it.point_no }}</b></td>
              <td>{{ it.floor }} {{ it.location }}</td>
              <td>第{{ it.measure_seq }}次</td>
              <td>
                <span v-if="it.is_qualified === true" class="tag ok">达标</span>
                <span v-else-if="it.is_qualified === false" class="tag bad">不达标</span>
                <span v-else class="tag gray">未测温</span>
              </td>
              <td class="small muted">{{ it.judge_basis || '—' }}</td>
              <td class="num ref-col">{{ itemRefTemp(it) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { assessmentsApi, monitoringApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { useToastStore } from '@/stores/toast'
import ActionToolbar from '@/components/ActionToolbar.vue'
import ConditionBar from '@/components/ConditionBar.vue'
import type { ToolbarAction } from '@/components/action-toolbar'
import { rateTag, statusTag, currentMonth } from '@/utils/format'

interface Task { id: number; month: string; season: string; qualified_count: number; total_count: number; pass_rate: string; status: string; measure_dates: string[] }
interface Item { point_no: string; floor: string; location: string; measure_seq: number; is_qualified: boolean | null; judge_basis: string | null }

const auth = useAuthStore()
const tasks = ref<Task[]>([])
const items = ref<Item[]>([])
const monitorReadings = ref<{ point_no: string; collect_time: string; temp_value: string | null }[]>([])
const detailTask = ref<Task | null>(null)
const loading = ref(true)
const creating = ref(false)
const showCreate = ref(false)
const createError = ref('')
const summarizingId = ref<number | null>(null)
const deletingId = ref<number | null>(null)
const editingTask = ref<Task | null>(null)
const selectedId = ref<number | null>(null)
const saving = ref(false)
const editError = ref('')
const editForm = reactive({ month: '', dates: ['', '', ''] as string[] })
const toast = useToastStore()
const selectedTask = computed(() => tasks.value.find((t) => t.id === selectedId.value) ?? null)
const activeSeason = computed<'heating' | 'cooling'>(() => {
  if (selectedTask.value) return selectedTask.value.season === 'cooling' ? 'cooling' : 'heating'
  const month = new Date().getMonth() + 1
  return month >= 4 && month <= 10 ? 'cooling' : 'heating'
})

/** 编辑表单里按输入月份推算目标供能季，让用户保存前就知道判定是否会重置。 */
const editSeason = computed<'heating' | 'cooling'>(() => {
  const month = Number(editForm.month.split('-')[1])
  return month >= 4 && month <= 10 ? 'cooling' : 'heating'
})
const editSeasonChanged = computed(
  () => !!editingTask.value && editSeason.value !== editingTask.value.season
)
const editSeasonHint = computed(() => {
  if (!editSeasonChanged.value) {
    return `保持${editSeason.value === 'heating' ? '供热季' : '供冷季'}标准，已录入的达标判定不受影响。`
  }
  const from = editingTask.value?.season === 'heating' ? '供热季' : '供冷季'
  const to = editSeason.value === 'heating' ? '供热季' : '供冷季'
  return `将由${from}切换为${to}，原判定标准失效；保存后请重新执行「汇总核算」。`
})

const toolbarActions = computed<ToolbarAction[]>(() => {
  const actions: ToolbarAction[] = [
    { key: 'detail', label: '明细', disabled: !selectedTask.value },
    {
      key: 'summarize',
      label: summarizingId.value !== null ? '核算中…' : '汇总核算',
      disabled: !selectedTask.value || summarizingId.value !== null,
    },
  ]
  if (auth.isAdmin) {
    actions.unshift({
      key: 'create',
      label: showCreate.value ? '收起' : '新增',
      variant: 'primary',
    })
    actions.push(
      { key: 'edit', label: '编辑', disabled: !selectedTask.value || !!editingTask.value },
      {
        key: 'delete',
        label: deletingId.value !== null ? '删除中…' : '删除',
        variant: 'danger',
        disabled: !selectedTask.value || deletingId.value !== null,
      },
    )
  }
  return actions
})

function onToolbarAction(key: string) {
  if (key === 'create') showCreate.value = !showCreate.value
  else if (key === 'detail') viewSelected()
  else if (key === 'summarize') onSummarizeSelected()
  else if (key === 'edit') onEditSelected()
  else if (key === 'delete') onDeleteSelected()
}

const createForm = reactive({
  month: currentMonth(),
  dates: ['', '', ''] as string[],
})

/** 考核明细的平台参考温度：按测点 + 该次序测温日期匹配（仅展示，不参与判定）。 */
function itemRefTemp(it: Item): string {
  const day = detailTask.value?.measure_dates?.[it.measure_seq - 1]
  if (!day || !monitorReadings.value.length) return '—'
  const target = new Date(`${day}T10:00:00`).getTime()
  let best: { temp: string | null; diff: number } | null = null
  for (const m of monitorReadings.value) {
    if (m.point_no !== it.point_no || !m.temp_value) continue
    if (!m.collect_time.startsWith(day)) continue
    const diff = Math.abs(new Date(m.collect_time.replace(' ', 'T')).getTime() - target)
    if (!best || diff < best.diff) best = { temp: m.temp_value, diff }
  }
  return best ? (best.temp ?? '—') : '—'
}

async function load() {
  loading.value = true
  try {
    const [t, m] = await Promise.all([
      assessmentsApi.listTasks(), monitoringApi.readings({ limit: 2000 }),
    ])
    tasks.value = t.data
    monitorReadings.value = m.data
    if (selectedId.value && !tasks.value.some((t) => t.id === selectedId.value)) {
      selectedId.value = null
      detailTask.value = null
      items.value = []
      editingTask.value = null
    }
  } finally {
    loading.value = false
  }
}

async function onCreate() {
  createError.value = ''
  creating.value = true
  try {
    await assessmentsApi.createTask({ month: createForm.month, measure_dates: createForm.dates })
    showCreate.value = false
    selectedId.value = null
    await load()
  } catch (e) {
    createError.value = e instanceof Error ? e.message : '生成失败'
  } finally {
    creating.value = false
  }
}

function onEditSelected() {
  if (selectedTask.value) onEdit(selectedTask.value)
}

function onDeleteSelected() {
  if (selectedTask.value) onDelete(selectedTask.value)
}

function viewSelected() {
  if (selectedTask.value) viewDetail(selectedTask.value)
}

function onSummarizeSelected() {
  if (selectedTask.value) onSummarize(selectedTask.value)
}

function onEdit(t: Task) {
  selectedId.value = t.id
  showCreate.value = false
  editError.value = ''
  editingTask.value = t
  editForm.month = t.month
  editForm.dates = Array.isArray(t.measure_dates) ? [...t.measure_dates] : ['', '', '']
}

async function onSave() {
  if (!editingTask.value) return
  saving.value = true
  editError.value = ''
  try {
    const { data } = await assessmentsApi.updateTask(editingTask.value.id, {
      month: editForm.month,
      measure_dates: editForm.dates,
    })
    if (detailTask.value?.id === editingTask.value.id) detailTask.value = data
    editingTask.value = null
    toast.success('任务已保存')
    await load()
  } catch (e) {
    editError.value = e instanceof Error ? e.message : '保存失败'
  } finally {
    saving.value = false
  }
}

async function onDelete(t: Task) {
  if (!window.confirm(`确定删除 ${t.month} 考核任务吗？关联测温记录会保留但解除任务绑定。`)) return
  deletingId.value = t.id
  try {
    await assessmentsApi.removeTask(t.id)
    if (selectedId.value === t.id) selectedId.value = null
    if (detailTask.value?.id === t.id) {
      detailTask.value = null
      items.value = []
    }
    if (editingTask.value?.id === t.id) editingTask.value = null
    toast.success('任务已删除')
    await load()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '删除失败')
  } finally {
    deletingId.value = null
  }
}

async function viewDetail(t: Task) {
  detailTask.value = t
  items.value = (await assessmentsApi.items(t.id)).data
}

async function onSummarize(t: Task) {
  summarizingId.value = t.id
  try {
    const { data } = await assessmentsApi.summarize(t.id)
    Object.assign(t, data)
    detailTask.value = t
    items.value = (await assessmentsApi.items(t.id)).data
    toast.success(`汇总完成：达标 ${data.qualified_count}/${data.total_count}，达标率 ${data.pass_rate}%`)
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '汇总失败')
  } finally {
    summarizingId.value = null
  }
}

onMounted(load)
</script>
