<template>
  <div>
    <div class="page-head">
      <div>
        <h1>平台监测</h1>
        <p>网上测温平台导出数据的导入与佐证。平台数据仅供参考，不参与达标率、考核与结算。</p>
      </div>
    </div>

    <div class="notice-warn">
      <b>数据边界说明：</b>本页面所有温度均来自平台导出文件，仅作人工测温的参考与佐证；达标率与结算仍以「测温录入」的人工记录为唯一依据。
    </div>

    <!-- 导入区 -->
    <div class="card card-pad">
      <h3 class="card-title">导入平台导出文件</h3>
      <form class="inline-form" @submit.prevent="onImport">
        <div class="form-field">
          <label>导出文件（.xls/.xlsx/.csv）</label>
          <input type="file" accept=".xls,.xlsx,.csv" @change="onFileChange" required />
        </div>
        <div class="form-field">
          <label>重复数据处理</label>
          <select v-model="importMode">
            <option value="skip">跳过已有</option>
            <option value="overwrite">覆盖已有</option>
          </select>
        </div>
        <label class="check-line"><input type="checkbox" v-model="forceImport" /> 同一文件允许重复导入</label>
        <button class="btn primary" type="submit" :disabled="importing || !selectedFile">
          {{ importing ? '导入中…' : '导入' }}
        </button>
        <a class="btn" :href="monitoringApi.templateUrl()" target="_blank">导入说明</a>
      </form>
      <div v-if="importResult" class="import-result">
        导入完成：共 {{ importResult.total_rows }} 行，已映射 {{ importResult.mapped_rows }}，待映射 {{ importResult.unmapped_rows }}，错误 {{ importResult.error_rows }}。
      </div>
    </div>

    <!-- 批次概览 -->
    <div class="card card-pad ledger">
      <h3 class="card-title">导入批次（{{ batches.length }}）</h3>
      <div v-if="!batches.length" class="empty">暂无导入记录</div>
      <div v-else class="table-wrap">
        <table class="tbl">
          <thead><tr><th scope="col">文件</th><th scope="col">导入时间</th><th scope="col" class="num">总行</th><th scope="col" class="num">映射</th><th scope="col" class="num">待映射</th><th scope="col" class="num">错误</th><th scope="col">模式</th><th scope="col">操作人</th></tr></thead>
          <tbody>
            <tr v-for="b in batches" :key="b.id">
              <td>{{ b.file_name }}</td>
              <td>{{ formatTime(b.created_at) }}</td>
              <td class="num">{{ b.total_rows }}</td>
              <td class="num">{{ b.mapped_rows }}</td>
              <td class="num">{{ b.unmapped_rows }}</td>
              <td class="num">{{ b.error_rows }}</td>
              <td><span class="tag" :class="b.mode === 'overwrite' ? 'info' : 'gray'">{{ b.mode === 'overwrite' ? '覆盖' : '跳过' }}</span></td>
              <td>{{ b.created_by }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 待映射区 -->
    <div class="card card-pad ledger" v-if="unmapped.length">
      <h3 class="card-title">待映射房间（{{ unmapped.length }}）</h3>
      <p class="muted small">以下房间无法自动识别测点，请人工指定。指定后会自动建立"房间名称 → 测点"映射。</p>
      <div class="table-wrap">
        <table class="tbl">
          <thead><tr><th scope="col">房间名称</th><th scope="col" class="num">温度</th><th scope="col">采集时间</th><th scope="col">指定测点</th><th scope="col">操作</th></tr></thead>
          <tbody>
            <tr v-for="r in unmapped" :key="r.id">
              <td>{{ r.room_name }}</td>
              <td class="num">{{ r.temp_value }}</td>
              <td>{{ formatTime(r.collect_time) }}</td>
              <td>
                <select v-model="mapTargets[r.id]">
                  <option value="">请选择测点</option>
                  <option v-for="p in points" :key="p.id" :value="p.point_no">{{ p.point_no }} · {{ p.location }}</option>
                </select>
              </td>
              <td><button class="btn sm primary" :disabled="!mapTargets[r.id]" @click="onMap(r)">保存映射</button></td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 映射维护区 -->
    <div class="card card-pad ledger">
      <h3 class="card-title">测点映射（{{ mappings.length }}）</h3>
      <p class="muted small">房间名称或定位键（如 B1-W）→ 测点。人工映射（manual）优先于自动映射（auto）。</p>
      <ActionToolbar :actions="mapToolbar" @action="onMapToolbar" hint="选中映射行后可编辑或删除" />
      <form v-if="showMapForm" class="inline-form map-form" @submit.prevent="onSaveMapping">
        <div class="form-field">
          <label>房间名称或定位键</label>
          <input v-model="mapForm.match_key" placeholder="如 1-1-6层东餐厅 或 B1-W" required :readonly="!!editingMapId" />
        </div>
        <div class="form-field">
          <label>目标测点</label>
          <select v-model="mapForm.point_no" required>
            <option value="">请选择</option>
            <option v-for="p in points" :key="p.id" :value="p.point_no">{{ p.point_no }} · {{ p.location }}</option>
          </select>
        </div>
        <label class="check-line"><input type="checkbox" v-model="mapForm.enabled" /> 启用</label>
        <button class="btn primary" type="submit" :disabled="savingMap">{{ savingMap ? '保存中…' : '保存' }}</button>
        <button class="btn" type="button" @click="closeMapForm">取消</button>
      </form>
      <div class="table-wrap">
        <table class="tbl">
          <thead><tr><th scope="col">匹配键</th><th scope="col">目标测点</th><th scope="col">来源</th><th scope="col">状态</th></tr></thead>
          <tbody>
            <tr
              v-for="m in mappings"
              :key="m.id"
              class="cursor-pointer"
              :class="{ 'row-active': selectedMapId === m.id }"
              tabindex="0"
              role="button"
              :aria-pressed="selectedMapId === m.id"
              @click="selectedMapId = m.id"
              @keydown.enter="selectedMapId = m.id"
              @keydown.space.prevent="selectedMapId = m.id"
            >
              <td><b>{{ m.match_key }}</b></td>
              <td>{{ m.point_no }}</td>
              <td><span class="tag" :class="m.source === 'manual' ? 'info' : 'gray'">{{ m.source === 'manual' ? '人工' : '自动' }}</span></td>
              <td><span class="tag" :class="m.enabled ? 'ok' : 'gray'">{{ m.enabled ? '启用' : '停用' }}</span></td>
            </tr>
          </tbody>
        </table>
        <div v-if="!mappings.length" class="empty">暂无映射</div>
      </div>
    </div>

    <!-- 监测明细 + 趋势图 -->
    <div class="card card-pad ledger">
      <h3 class="card-title">监测明细（{{ filteredReadings.length }}）</h3>
      <div class="inline-form filter-row">
        <div class="form-field">
          <label>按测点筛选</label>
          <select v-model="filterPoint">
            <option value="">全部测点</option>
            <option v-for="p in points" :key="p.id" :value="p.point_no">{{ p.point_no }} · {{ p.location }}</option>
          </select>
        </div>
        <div class="form-field">
          <label>趋势图测点</label>
          <select v-model="chartPoint">
            <option value="">选择测点查看曲线</option>
            <option v-for="p in points" :key="p.id" :value="p.point_no">{{ p.point_no }}</option>
          </select>
        </div>
      </div>
      <MonitorTrend :points="chartData" />
      <div class="table-wrap mt-14">
        <table class="tbl">
          <thead><tr><th scope="col">测点</th><th scope="col">房间名称</th><th scope="col" class="num">温度</th><th scope="col">供暖状态</th><th scope="col">采集时间</th><th scope="col">来源文件</th></tr></thead>
          <tbody>
            <tr v-for="r in filteredReadings.slice(0, 300)" :key="r.id">
              <td><b>{{ r.point_no || '未映射' }}</b></td>
              <td>{{ r.room_name }}</td>
              <td class="num">{{ r.temp_value }}</td>
              <td>{{ r.heat_status || '—' }}</td>
              <td>{{ formatTime(r.collect_time) }}</td>
              <td class="small muted">{{ r.source_file }}</td>
            </tr>
          </tbody>
        </table>
        <div v-if="!filteredReadings.length" class="empty">暂无监测数据，请先导入平台导出文件</div>
        <p v-if="filteredReadings.length > 300" class="muted small">
          仅显示前 300 条，共 {{ filteredReadings.length }} 条；可用上方「按测点筛选」查看指定测点。
        </p>
      </div>
    </div>

    <!-- 平台检查：导入全量检查 -->
    <div class="card card-pad ledger">
      <h3 class="card-title">平台检查 · 导入全量检查</h3>
      <div class="inline-form filter-row">
        <div class="form-field">
          <label>导入批次</label>
          <select v-model="checkBatchId">
            <option value="">请选择批次</option>
            <option v-for="b in batches" :key="b.id" :value="b.id">{{ b.file_name }} · #{{ b.id }}</option>
          </select>
        </div>
        <div class="form-field">
          <label>供能季</label>
          <select v-model="checkSeason">
            <option value="">按考核任务自动判断</option>
            <option value="heating">冬季/供热</option>
            <option value="cooling">夏季/供冷</option>
          </select>
        </div>
        <button class="btn primary" :disabled="!checkBatchId || checking" @click="runImportCheck">
          {{ checking ? '检查中…' : '执行全量检查' }}
        </button>
      </div>
      <div v-if="importCheckReport" class="check-report">
        共 {{ importCheckReport.total_slots }} 个时间截面；完整 <b>{{ importCheckReport.complete_slots }}</b> 个，不完整
        <b>{{ importCheckReport.incomplete_slots }}</b> 个；达标行 {{ importCheckReport.qualified_rows }}，不达标行
        <b>{{ importCheckReport.unqualified_rows }}</b>。天数不完整不影响导入结果。
      </div>
    </div>

    <!-- 平台检查：导入时点抽查 -->
    <div class="card card-pad ledger" v-if="checkSlots.length">
      <h3 class="card-title">导入时点抽查（选择 3 个完整时间截面）</h3>
      <div class="slot-grid">
        <label v-for="s in checkSlots" :key="s.slot_time" class="slot-item">
          <input type="checkbox" :value="s.slot_time" v-model="selectedSlots" />
          <span>{{ formatTime(s.slot_time) }} · {{ s.point_count }} 点</span>
        </label>
      </div>
      <div class="form-actions">
        <button class="btn primary" :disabled="selectedSlots.length !== 3 || creatingSheet" @click="createImportSheet">
          {{ creatingSheet ? '生成中…' : '生成平台检查单' }}
        </button>
        <span class="muted small">仅真实存在且 14 点齐全的截面可选择；检查单不进入考核结算。</span>
      </div>
    </div>

    <!-- 平台检查：账号与在线读取 -->
    <div class="card card-pad ledger" v-if="auth.isAdmin">
      <h3 class="card-title">平台账号配置</h3>
      <div class="inline-form filter-row">
        <div class="form-field">
          <label>平台账号</label>
          <input v-model="credentialForm.username" placeholder="平台登录账号" />
        </div>
        <div class="form-field">
          <label>平台密码</label>
          <input v-model="credentialForm.password" type="password" placeholder="本地加密保存" />
        </div>
        <button class="btn" :disabled="savingCredential" @click="saveCredential">
          {{ savingCredential ? '保存中…' : '保存凭据' }}
        </button>
        <span v-if="credential" class="muted small">当前账号：{{ credential.username }}</span>
      </div>
    </div>

    <div class="card card-pad ledger" v-if="auth.isAdmin">
      <h3 class="card-title">在线时点读取</h3>
      <div class="inline-form filter-row">
        <div class="form-field">
          <label>日期+时间</label>
          <input v-model="captureForm.requested_time" type="datetime-local" />
        </div>
        <div class="form-field">
          <label>供能季</label>
          <select v-model="captureForm.season">
            <option value="">自动判断</option>
            <option value="heating">冬季/供热</option>
            <option value="cooling">夏季/供冷</option>
          </select>
        </div>
        <div class="form-field">
          <label>验证码（可选）</label>
          <input v-model="captureForm.captcha" placeholder="自动识别失败时填写" />
        </div>
        <button class="btn primary" :disabled="!captureForm.requested_time || capturing" @click="runOnlineCapture">
          {{ capturing ? '读取中…' : '读取并保存' }}
        </button>
      </div>
      <div class="table-wrap mt-14" v-if="captures.length">
        <table class="tbl">
          <thead><tr><th scope="col">选择</th><th scope="col">请求时点</th><th scope="col">状态</th><th scope="col">说明</th><th scope="col">验证码</th></tr></thead>
          <tbody>
            <tr v-for="c in captures" :key="c.id">
              <td><input type="checkbox" :value="c.id" v-model="selectedCaptureIds" :disabled="!!c.sheet_id" /></td>
              <td>{{ formatTime(c.requested_time) }}</td>
              <td>{{ c.status }}</td>
              <td>{{ c.message || '—' }}</td>
              <td>{{ c.captcha_mode }}</td>
            </tr>
          </tbody>
        </table>
        <div class="form-actions">
          <button class="btn primary" :disabled="selectedCaptureIds.length !== 3 || creatingOnlineSheet" @click="createOnlineSheet">
            {{ creatingOnlineSheet ? '生成中…' : '按3次读取生成检查单' }}
          </button>
        </div>
      </div>
    </div>

    <!-- 平台检查单 -->
    <div class="card card-pad ledger">
      <h3 class="card-title">平台检查单（{{ checkSheets.length }}）</h3>
      <div v-if="!checkSheets.length" class="empty">暂无平台检查单</div>
      <div v-else class="table-wrap">
        <table class="tbl">
          <thead><tr><th scope="col">编号</th><th scope="col">来源</th><th scope="col">供能季</th><th scope="col">达标</th><th scope="col">达标率</th><th scope="col">扣费率</th><th scope="col">状态</th><th scope="col">操作</th></tr></thead>
          <tbody>
            <tr v-for="s in checkSheets" :key="s.id">
              <td>#{{ s.id }}</td>
              <td>{{ s.source === 'online' ? '在线读取' : '导入文件' }}</td>
              <td>{{ s.season === 'heating' ? '冬季/供热' : '夏季/供冷' }}</td>
              <td>{{ s.qualified_count }} / {{ s.total_count }}</td>
              <td>{{ formatPercent(s.pass_rate) }}</td>
              <td>{{ formatPercent(s.deduct_rate) }}</td>
              <td>{{ s.is_formal ? '正式' : '参考' }}</td>
              <td><button class="btn sm" @click="openSheet(s.id)">查看</button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="sheetDetail" class="sheet-detail">
        <h4>检查单 #{{ sheetDetail.id }} · {{ sheetDetail.business_start }}–{{ sheetDetail.business_end }}</h4>
        <p class="muted small">{{ sheetDetail.note || '平台数据检查单，仅作辅助参考资料，不进入考核结算。' }}</p>
        <div v-for="slot in sheetDetail.slots" :key="slot.id" class="sheet-slot">
          <b>{{ formatTime(slot.slot_time) }}</b>
          <table class="tbl compact-tbl">
            <thead><tr><th>测点</th><th>房间</th><th>温度</th><th>判定</th><th>证据来源</th></tr></thead>
            <tbody>
              <tr v-for="p in slot.points" :key="p.id">
                <td>{{ p.point_no }}</td><td>{{ p.room_name || '—' }}</td><td>{{ p.temp_value || '—' }}</td>
                <td>{{ p.is_qualified ? '达标' : '不达标' }}</td>
                <td>{{ p.evidence_source === 'default_qualified' ? '默认合格／平台无数据' : '平台数据' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  monitoringApi,
  platformCheckApi,
  pointsApi,
  type PlatformCapture,
  type PlatformCheckSheet,
  type PlatformCheckSheetDetail,
  type PlatformCredential,
  type PlatformSlot,
} from '@/api'
import { useAuthStore } from '@/stores/auth'
import { useToastStore } from '@/stores/toast'
import { useConfirmStore } from '@/stores/confirm'
import { formatPercent, formatTime } from '@/utils/format'
import ActionToolbar from '@/components/ActionToolbar.vue'
import type { ToolbarAction } from '@/components/action-toolbar'
import MonitorTrend from '@/components/MonitorTrend.vue'

interface Point { id: number; point_no: string; location: string }
interface Batch { id: number; file_name: string; total_rows: number; mapped_rows: number; unmapped_rows: number; error_rows: number; mode: string; created_by: string; created_at: string }
interface MonitorRow { id: number; batch_id: number; point_id: number | null; point_no: string; room_name: string; temp_value: string | null; heat_status: string | null; collect_time: string; source_file: string; is_mapped: boolean }
interface Mapping { id: number; match_key: string; point_no: string; source: string; enabled: boolean }

const points = ref<Point[]>([])
const batches = ref<Batch[]>([])
const readings = ref<MonitorRow[]>([])
const unmapped = ref<MonitorRow[]>([])
const mappings = ref<Mapping[]>([])
const mapTargets = reactive<Record<number, string>>({})
const auth = useAuthStore()
const toast = useToastStore()
const confirm = useConfirmStore()

const selectedFile = ref<File | null>(null)
const importMode = ref<'skip' | 'overwrite'>('skip')
const forceImport = ref(false)
const importing = ref(false)
const importResult = ref<Batch | null>(null)

const filterPoint = ref('')
const chartPoint = ref('')
const selectedMapId = ref<number | null>(null)
const showMapForm = ref(false)
const editingMapId = ref<number | null>(null)
const savingMap = ref(false)
const mapForm = reactive({ match_key: '', point_no: '', enabled: true })

interface ImportCheckReport {
  total_slots: number
  complete_slots: number
  incomplete_slots: number
  qualified_rows: number
  unqualified_rows: number
}

const checkBatchId = ref<number | ''>('')
const checkSeason = ref('')
const checking = ref(false)
const creatingSheet = ref(false)
const importCheckReport = ref<ImportCheckReport | null>(null)
const checkSlots = ref<PlatformSlot[]>([])
const selectedSlots = ref<string[]>([])

const credential = ref<PlatformCredential | null>(null)
const credentialForm = reactive({ username: '', password: '' })
const savingCredential = ref(false)
const captureForm = reactive({ requested_time: '', season: '', captcha: '' })
const capturing = ref(false)
const captures = ref<PlatformCapture[]>([])
const selectedCaptureIds = ref<number[]>([])
const creatingOnlineSheet = ref(false)

const checkSheets = ref<PlatformCheckSheet[]>([])
const sheetDetail = ref<PlatformCheckSheetDetail | null>(null)

const filteredReadings = computed(() =>
  filterPoint.value ? readings.value.filter((r) => r.point_no === filterPoint.value) : readings.value,
)
const chartData = computed(() => {
  const src = chartPoint.value ? readings.value.filter((r) => r.point_no === chartPoint.value) : []
  return src.map((r) => ({ collect_time: r.collect_time, temp_value: r.temp_value, room_name: r.room_name }))
})
const selectedMap = computed(() => mappings.value.find((m) => m.id === selectedMapId.value) ?? null)

const mapToolbar = computed<ToolbarAction[]>(() => {
  const actions: ToolbarAction[] = [
    { key: 'create', label: showMapForm.value ? '收起表单' : '新增映射', variant: 'primary', disabled: !auth.isAdmin },
    { key: 'edit', label: '编辑', disabled: !auth.isAdmin || !selectedMap.value },
    { key: 'delete', label: '删除', variant: 'danger', disabled: !auth.isAdmin || !selectedMap.value },
  ]
  return actions
})

async function loadAll() {
  const [pt, bt, rd, um, mp] = await Promise.all([
    pointsApi.list(), monitoringApi.batches(), monitoringApi.readings(),
    monitoringApi.unmapped(), monitoringApi.mappings(),
  ])
  points.value = pt.data
  batches.value = bt.data
  readings.value = rd.data
  unmapped.value = um.data
  mappings.value = mp.data
}

function onFileChange(e: Event) {
  const input = e.target as HTMLInputElement
  selectedFile.value = input.files?.[0] ?? null
}

async function onImport() {
  if (!selectedFile.value) return
  importing.value = true
  try {
    const res = await monitoringApi.import(selectedFile.value, importMode.value, forceImport.value)
    importResult.value = res.data
    toast.success('平台数据导入完成')
    await loadAll()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '导入失败')
  } finally {
    importing.value = false
  }
}

async function onMap(r: MonitorRow) {
  const pointNo = mapTargets[r.id]
  if (!pointNo) return
  try {
    await monitoringApi.mapReading(r.id, pointNo)
    toast.success('已指定测点并建立映射')
    await loadAll()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '映射失败')
  }
}

function onMapToolbar(key: string) {
  if (key === 'create') showMapForm.value ? closeMapForm() : openMapForm()
  else if (key === 'edit' && selectedMap.value) openMapForm(selectedMap.value)
  else if (key === 'delete' && selectedMap.value) onDeleteMap(selectedMap.value)
}

function openMapForm(m?: Mapping) {
  mapForm.match_key = m?.match_key ?? ''
  mapForm.point_no = m?.point_no ?? ''
  mapForm.enabled = m?.enabled ?? true
  editingMapId.value = m?.id ?? null
  showMapForm.value = true
}
function closeMapForm() {
  showMapForm.value = false
  editingMapId.value = null
}

async function onSaveMapping() {
  savingMap.value = true
  try {
    await monitoringApi.upsertMapping({ ...mapForm })
    toast.success('映射已保存')
    closeMapForm()
    await loadAll()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '保存失败')
  } finally {
    savingMap.value = false
  }
}

async function onDeleteMap(m: Mapping) {
  const ok = await confirm.ask({
    title: '删除测点映射',
    message: `确定删除映射「${m.match_key} → ${m.point_no}」吗？`,
    confirmText: '删除',
    danger: true,
  })
  if (!ok) return
  try {
    await monitoringApi.removeMapping(m.id)
    selectedMapId.value = null
    toast.success('映射已删除')
    await loadAll()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '删除失败')
  }
}

async function loadPlatformChecks() {
  const [cs, cp] = await Promise.all([
    platformCheckApi.checkSheets(),
    auth.isAdmin ? platformCheckApi.credentials() : Promise.resolve({ data: null }),
  ])
  checkSheets.value = cs.data
  credential.value = cp.data
  credentialForm.username = cp.data?.username || ''
  if (auth.isAdmin) {
    captures.value = (await platformCheckApi.onlineCaptures()).data
  }
}

async function runImportCheck() {
  if (!checkBatchId.value) return
  checking.value = true
  try {
    const res = await platformCheckApi.importCheck(Number(checkBatchId.value), checkSeason.value || undefined)
    importCheckReport.value = res.data
    checkSlots.value = (await platformCheckApi.slots(Number(checkBatchId.value))).data
    selectedSlots.value = []
    toast.success('全量检查完成')
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '全量检查失败')
  } finally {
    checking.value = false
  }
}

async function createImportSheet() {
  if (!checkBatchId.value || selectedSlots.value.length !== 3) return
  creatingSheet.value = true
  try {
    await platformCheckApi.createFromImport({
      source_batch_id: Number(checkBatchId.value),
      slot_times: selectedSlots.value,
      season: checkSeason.value || undefined,
    })
    toast.success('平台检查单已生成')
    await loadPlatformChecks()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '检查单生成失败')
  } finally {
    creatingSheet.value = false
  }
}

async function saveCredential() {
  savingCredential.value = true
  try {
    const res = await platformCheckApi.saveCredentials({ ...credentialForm })
    credential.value = res.data
    credentialForm.password = ''
    toast.success('平台凭据已加密保存')
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '保存失败')
  } finally {
    savingCredential.value = false
  }
}

async function runOnlineCapture() {
  capturing.value = true
  try {
    const res = await platformCheckApi.onlineCapture({
      requested_time: captureForm.requested_time,
      season: captureForm.season || undefined,
      captcha: captureForm.captcha || undefined,
    })
    toast.success(res.data.message || '在线读取成功')
    captureForm.captcha = ''
    captures.value = (await platformCheckApi.onlineCaptures()).data
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '在线读取失败')
  } finally {
    capturing.value = false
  }
}

async function createOnlineSheet() {
  if (selectedCaptureIds.value.length !== 3) return
  creatingOnlineSheet.value = true
  try {
    await platformCheckApi.createFromOnline({
      capture_ids: selectedCaptureIds.value,
      season: captureForm.season || undefined,
    })
    toast.success('在线检查单已生成')
    selectedCaptureIds.value = []
    await loadPlatformChecks()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '检查单生成失败')
  } finally {
    creatingOnlineSheet.value = false
  }
}

async function openSheet(id: number) {
  try {
    sheetDetail.value = (await platformCheckApi.checkSheet(id)).data
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '检查单加载失败')
  }
}

onMounted(() => {
  loadAll()
  loadPlatformChecks()
})
</script>

<style scoped>
.import-result { margin-top: 10px; padding: 8px 12px; background: var(--cool-light); border-radius: var(--radius-md); font-size: var(--fs-sm); color: var(--cool-dark); }
.check-line { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--ink-2); }
.filter-row { align-items: flex-end; }
.map-form { margin-bottom: 12px; }
.check-report { margin-top: 12px; padding: 10px 12px; border: 1px solid var(--line, #c9e3e1); border-radius: 6px; background: var(--cool-light, #f3fbfa); font-size: 13px; }
.slot-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 8px; margin: 10px 0 14px; }
.slot-item { display: flex; align-items: center; gap: 6px; padding: 7px 9px; border: 1px solid var(--line, #c9e3e1); border-radius: 5px; font-size: 13px; }
.form-actions { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.sheet-detail { margin-top: 16px; border-top: 1px solid var(--line, #c9e3e1); padding-top: 12px; }
.sheet-slot { margin-top: 12px; }
.compact-tbl { margin-top: 6px; font-size: 12px; }
</style>
