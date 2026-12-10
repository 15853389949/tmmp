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
      <form @submit.prevent="onCreate">
        <div class="inline-form">
          <div class="form-field">
            <label>考核月份（服务期结束月）</label>
            <input v-model="createForm.month" type="month" required @change="onMonthChange" />
          </div>
          <div class="form-field">
            <label>服务期开始</label>
            <input v-model="createForm.service_start" type="date" required />
          </div>
          <div class="form-field">
            <label>服务期结束</label>
            <input v-model="createForm.service_end" type="date" required />
          </div>
          <div class="form-field">
            <label>供能季（人工指定）</label>
            <select v-model="createForm.season" required>
              <option value="heating">供热季</option>
              <option value="cooling">供冷季</option>
            </select>
          </div>
        </div>
        <div class="inline-form mt-6">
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
        </div>
      </form>
      <p class="muted small">服务期默认上月 15 日至本月 14 日，可人工调整；三次测温日期必须落在服务期内。任务月份随服务期结束月自动确定，固定 16 测点 × 3 次 = 48 条明细。</p>
    </div>

    <div class="card card-pad" v-if="unsealingTask">
      <h3 class="card-title">解封考核任务 · {{ unsealingTask.month }}</h3>
      <p class="muted small">解封后任务退回「进行中」，可重新修改测温；修改完成请再次执行「汇总核算」。</p>
      <div v-if="unsealError" class="msg-error">{{ unsealError }}</div>
      <form class="inline-form" @submit.prevent="onUnseal">
        <div class="form-field grow">
          <label>解封原因（必填，写入审计日志）</label>
          <input v-model="unsealReason" type="text" required maxlength="500" placeholder="例如：T01 温度录入错误需更正" />
        </div>
        <button class="btn primary" type="submit" :disabled="unsealing">{{ unsealing ? '解封中…' : '确认解封' }}</button>
        <button class="btn" type="button" @click="unsealingTask = null">取消</button>
      </form>
    </div>

    <div class="card card-pad ledger">
      <h3 class="card-title">考核任务列表</h3>
      <ActionToolbar :actions="toolbarActions" @action="onToolbarAction" />
      <SkeletonTable v-if="loading" :rows="4" :cols="5" label="考核任务加载中" />
      <div v-else class="table-wrap">
        <table class="tbl">
          <thead>
            <tr><th scope="col">月份</th><th scope="col">供能季</th><th scope="col" class="num">达标/总数</th><th scope="col" class="num">达标率</th><th scope="col">状态</th></tr>
          </thead>
          <tbody>
            <tr
              v-for="t in tasks"
              :key="t.id"
              class="cursor-pointer"
              :class="{ 'row-active': selectedId === t.id }"
              tabindex="0"
              role="button"
              :aria-pressed="selectedId === t.id"
              @click="selectedId = t.id"
              @keydown.enter="selectedId = t.id"
              @keydown.space.prevent="selectedId = t.id"
            >
              <td><b>{{ t.month }}</b></td>
              <td>{{ t.season === 'heating' ? '供热季' : '供冷季' }}</td>
              <td class="num">{{ t.qualified_count }} / {{ t.total_count }}</td>
              <td class="num"><span class="tag" :class="rateTag(t.pass_rate)">{{ formatPercent(t.pass_rate) }}</span></td>
              <td>
                <span class="tag" :class="statusTag(t.status)">{{ t.status }}</span>
                <span v-if="isUnsealed(t)" class="tag warn ml-6">已解封</span>
              </td>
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
            <tr><th scope="col">测点</th><th scope="col">位置</th><th scope="col">次序</th><th scope="col">达标判定</th><th scope="col">判定依据</th><th scope="col" class="num ref-col">平台参考温度</th></tr>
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
import { useConfirmStore } from '@/stores/confirm'
import ActionToolbar from '@/components/ActionToolbar.vue'
import ConditionBar from '@/components/ConditionBar.vue'
import SkeletonTable from '@/components/SkeletonTable.vue'
import type { ToolbarAction } from '@/components/action-toolbar'
import { rateTag, statusTag, currentMonth, formatPercent } from '@/utils/format'

interface Task { id: number; month: string; season: string; qualified_count: number; total_count: number; pass_rate: string; status: string; measure_dates: string[] }
interface Item { point_no: string; floor: string; location: string; measure_seq: number; is_qualified: boolean | null; judge_basis: string | null }

const auth = useAuthStore()
const tasks = ref<Task[]>([])
const items = ref<Item[]>([])
const monitorReadings = ref<{ point_no: string; collect_time: string; temp_value: string | null }[]>([])
const detailTask = ref<Task | null>(null)
const progressByTask = ref<Record<number, boolean>>({})
const loading = ref(true)
const creating = ref(false)
const showCreate = ref(false)
const createError = ref('')
const summarizingId = ref<number | null>(null)
const lockingId = ref<number | null>(null)
const deletingId = ref<number | null>(null)
const selectedId = ref<number | null>(null)
const unsealingTask = ref<Task | null>(null)
const unsealReason = ref('')
const unsealing = ref(false)
const unsealError = ref('')
const toast = useToastStore()
const confirm = useConfirmStore()
const selectedTask = computed(() => tasks.value.find((t) => t.id === selectedId.value) ?? null)
const canConfirm = computed(() => auth.isAdmin || auth.isPartyA)
const activeSeason = computed<'heating' | 'cooling'>(() => {
  if (selectedTask.value) return selectedTask.value.season === 'cooling' ? 'cooling' : 'heating'
  const month = new Date().getMonth() + 1
  return month >= 4 && month <= 10 ? 'cooling' : 'heating'
})

/** 汇总过又退回进行中 = 已解封，用于给任务打临时标记。 */
function isUnsealed(t: Task): boolean {
  return t.status === '进行中' && t.qualified_count > 0
}

const toolbarActions = computed<ToolbarAction[]>(() => {
  const t = selectedTask.value
  const actions: ToolbarAction[] = [{ key: 'detail', label: '明细', disabled: !t }]
  const inProgress = t?.status === '进行中'
  const pendingSign = t?.status === '待签字'

  if (canConfirm.value && inProgress) {
    const ready = t ? progressByTask.value[t.id] === true : false
    actions.push({
      key: 'summarize',
      label: summarizingId.value !== null ? '核算中…' : (ready ? '汇总核算' : '汇总核算（未录全）'),
      disabled: summarizingId.value !== null || !ready,
    })
  }
  if (canConfirm.value && pendingSign) {
    actions.push(
      {
        key: 'lock',
        label: lockingId.value !== null ? '锁定中…' : '签字锁定',
        variant: 'primary',
        disabled: lockingId.value !== null,
      },
      { key: 'unseal', label: '解封', disabled: !!unsealingTask.value },
    )
  }
  if (auth.isAdmin) {
    actions.unshift({
      key: 'create',
      label: showCreate.value ? '收起' : '新增',
      variant: 'primary',
    })
    actions.push({
      key: 'delete',
      label: deletingId.value !== null ? '删除中…' : '撤销',
      variant: 'danger',
      disabled: !t || !inProgress || deletingId.value !== null,
    })
  }
  return actions
})

function onToolbarAction(key: string) {
  if (key === 'create') showCreate.value = !showCreate.value
  else if (key === 'detail') viewSelected()
  else if (key === 'summarize') onSummarizeSelected()
  else if (key === 'lock') onLockSelected()
  else if (key === 'unseal') onUnsealSelected()
  else if (key === 'delete') onDeleteSelected()
}

const createForm = reactive({
  month: currentMonth(),
  season: 'heating' as 'heating' | 'cooling',
  service_start: '',
  service_end: '',
  dates: ['', '', ''] as string[],
})

/** 按考核月份派生默认服务期：上月 15 日至本月 14 日；改动月份时自动回填。 */
function onMonthChange() {
  const [y, m] = createForm.month.split('-').map(Number)
  if (!y || !m) return
  const sy = m === 1 ? y - 1 : y
  const sm = m === 1 ? 12 : m - 1
  const pad = (n: number) => String(n).padStart(2, '0')
  createForm.service_start = `${sy}-${pad(sm)}-15`
  createForm.service_end = `${y}-${pad(m)}-14`
  createForm.dates = createForm.dates.map((d) =>
    d >= createForm.service_start && d <= createForm.service_end ? d : ''
  )
}
onMonthChange()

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
    await loadProgress()
    if (selectedId.value && !tasks.value.some((t) => t.id === selectedId.value)) {
      selectedId.value = null
      detailTask.value = null
      items.value = []
      unsealingTask.value = null
    }
  } finally {
    loading.value = false
  }
}

async function loadProgress() {
  const result: Record<number, boolean> = {}
  await Promise.all(tasks.value.filter((t) => t.status === '进行中').map(async (t) => {
    try {
      result[t.id] = (await assessmentsApi.progress(t.id)).data.all_completed
    } catch {
      result[t.id] = false
    }
  }))
  progressByTask.value = result
}

async function onCreate() {
  createError.value = ''
  creating.value = true
  try {
    await assessmentsApi.createTask({
      month: createForm.month,
      measure_dates: createForm.dates,
      season: createForm.season,
      service_start: createForm.service_start,
      service_end: createForm.service_end,
    })
    showCreate.value = false
    selectedId.value = null
    await load()
  } catch (e) {
    createError.value = e instanceof Error ? e.message : '生成失败'
  } finally {
    creating.value = false
  }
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

function onLockSelected() {
  if (selectedTask.value) onLock(selectedTask.value)
}

function onUnsealSelected() {
  if (!selectedTask.value) return
  unsealError.value = ''
  unsealReason.value = ''
  unsealingTask.value = selectedTask.value
}

async function onLock(t: Task) {
  const ok = await confirm.ask({
    title: '签字锁定任务',
    message: `锁定 ${t.month} 考核任务？锁定后达标率与测温记录将冻结，不可再修改。`,
    confirmText: '确认锁定',
  })
  if (!ok) return
  lockingId.value = t.id
  try {
    const { data } = await assessmentsApi.lock(t.id)
    Object.assign(t, data)
    if (detailTask.value?.id === t.id) detailTask.value = data
    toast.success('任务已锁定')
    await load()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '锁定失败')
  } finally {
    lockingId.value = null
  }
}

async function onUnseal() {
  if (!unsealingTask.value) return
  unsealing.value = true
  unsealError.value = ''
  try {
    const { data } = await assessmentsApi.unseal(unsealingTask.value.id, unsealReason.value.trim())
    Object.assign(unsealingTask.value, data)
    if (detailTask.value?.id === unsealingTask.value.id) detailTask.value = data
    unsealingTask.value = null
    toast.success('已解封，请修改测温后重新汇总')
    await load()
  } catch (e) {
    unsealError.value = e instanceof Error ? e.message : '解封失败'
  } finally {
    unsealing.value = false
  }
}

async function onDelete(t: Task) {
  const ok = await confirm.ask({
    title: '撤销考核任务',
    message: `确定撤销 ${t.month} 考核任务吗？仅空任务可撤销。`,
    confirmText: '撤销',
    danger: true,
  })
  if (!ok) return
  deletingId.value = t.id
  try {
    await assessmentsApi.removeTask(t.id)
    if (selectedId.value === t.id) selectedId.value = null
    if (detailTask.value?.id === t.id) {
      detailTask.value = null
      items.value = []
    }
    if (unsealingTask.value?.id === t.id) unsealingTask.value = null
    toast.success('任务已撤销')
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
    toast.success(`汇总完成：达标 ${data.qualified_count}/${data.total_count}，达标率 ${formatPercent(data.pass_rate)}`)
    await loadProgress()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '汇总失败')
  } finally {
    summarizingId.value = null
  }
}

onMounted(load)
</script>
