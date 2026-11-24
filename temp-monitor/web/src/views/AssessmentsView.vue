<template>
  <div>
    <div class="page-head">
      <div>
        <h1>月度考核</h1>
        <p>每月固定 3 次现场测温、共 48 条明细；达标率与扣费依据开发文档规则自动核算。</p>
      </div>
      <button v-if="auth.isAdmin" class="btn primary" @click="showCreate = !showCreate">
        {{ showCreate ? '收起' : '+ 生成月度任务' }}
      </button>
    </div>

    <div class="card card-pad" v-if="showCreate">
      <h3 class="card-title">生成月度考核任务</h3>
      <div v-if="createError" class="login-error">{{ createError }}</div>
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

    <div class="card card-pad">
      <h3 class="card-title">考核任务列表</h3>
      <div v-if="loading" class="loading">加载中…</div>
      <div v-else class="table-wrap">
        <table class="tbl">
          <thead>
            <tr><th>月份</th><th>供能季</th><th class="num">达标/总数</th><th class="num">达标率</th><th>状态</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="t in tasks" :key="t.id">
              <td><b>{{ t.month }}</b></td>
              <td>{{ t.season === 'heating' ? '供热季' : '供冷季' }}</td>
              <td class="num">{{ t.qualified_count }} / {{ t.total_count }}</td>
              <td class="num"><span class="tag" :class="rateTag(t.pass_rate)">{{ t.pass_rate }}%</span></td>
              <td><span class="tag" :class="statusTag(t.status)">{{ t.status }}</span></td>
              <td>
                <div class="btn-row">
                  <button class="btn sm" @click="viewDetail(t)">明细</button>
                  <button class="btn sm primary" @click="onSummarize(t)" :disabled="summarizingId === t.id">
                    {{ summarizingId === t.id ? '核算中…' : '汇总核算' }}
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-if="!tasks.length" class="empty">暂无考核任务，点击右上角生成月度任务</div>
      </div>
    </div>

    <div class="card card-pad" v-if="detailTask">
      <h3 class="card-title">{{ detailTask.month }} 考核明细（{{ items.length }} 条）</h3>
      <p v-if="msg" :class="msgOk ? 'hint-box' : 'login-error'">{{ msg }}</p>
      <div class="table-wrap">
        <table class="tbl">
          <thead>
            <tr><th>测点</th><th>位置</th><th>次序</th><th>达标判定</th><th>判定依据</th></tr>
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
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { assessmentsApi } from '@/api'
import { useAuthStore } from '@/stores/auth'

interface Task { id: number; month: string; season: string; qualified_count: number; total_count: number; pass_rate: string; status: string; measure_dates: string[] }
interface Item { point_no: string; floor: string; location: string; measure_seq: number; is_qualified: boolean | null; judge_basis: string | null }

const auth = useAuthStore()
const tasks = ref<Task[]>([])
const items = ref<Item[]>([])
const detailTask = ref<Task | null>(null)
const loading = ref(true)
const creating = ref(false)
const showCreate = ref(false)
const createError = ref('')
const summarizingId = ref<number | null>(null)
const msg = ref('')
const msgOk = ref(true)

const now = new Date()
const createForm = reactive({
  month: `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`,
  dates: ['', '', ''] as string[],
})

function rateTag(rate: string) {
  const n = Number(rate)
  return n >= 95 ? 'ok' : n >= 85 ? 'warn' : 'bad'
}
function statusTag(s: string) {
  return s === '已汇总' || s === '已锁定' ? 'ok' : 'info'
}

async function load() {
  loading.value = true
  try {
    tasks.value = (await assessmentsApi.listTasks()).data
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
    await load()
  } catch (e) {
    createError.value = e instanceof Error ? e.message : '生成失败'
  } finally {
    creating.value = false
  }
}

async function viewDetail(t: Task) {
  detailTask.value = t
  msg.value = ''
  items.value = (await assessmentsApi.items(t.id)).data
}

async function onSummarize(t: Task) {
  summarizingId.value = t.id
  msg.value = ''
  try {
    const { data } = await assessmentsApi.summarize(t.id)
    Object.assign(t, data)
    detailTask.value = t
    items.value = (await assessmentsApi.items(t.id)).data
    msgOk.value = true
    msg.value = `汇总完成：达标 ${data.qualified_count}/${data.total_count}，达标率 ${data.pass_rate}%`
  } catch (e) {
    msgOk.value = false
    msg.value = e instanceof Error ? e.message : '汇总失败'
  } finally {
    summarizingId.value = null
  }
}

onMounted(load)
</script>
