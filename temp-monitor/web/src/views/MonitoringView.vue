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

    <nav class="module-nav" aria-label="平台监测功能模块">
      <button v-for="m in modules" :key="m.key" type="button" :class="{ active: activeModule === m.key }" @click="activeModule = m.key">
        {{ m.label }}
        <span v-if="m.key === 'mapping' && unmapped.length" class="nav-badge">{{ unmapped.length }}</span>
        <span v-else-if="m.key === 'online' && captures.length" class="nav-badge">{{ captures.length }}</span>
        <span v-else-if="m.key === 'checkSheets' && checkSheets.length" class="nav-badge">{{ checkSheets.length }}</span>
      </button>
    </nav>

    <template v-if="activeModule === 'import'">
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
      <h3 class="card-title">导入批次（{{ fileBatches.length }}）</h3>
      <p class="muted small">此处仅显示 Excel/CSV 文件导入批次；在线读取记录请在“在线时点读取”相关区域查看。</p>
      <div v-if="!fileBatches.length" class="empty">暂无文件导入记录</div>
      <div v-else class="table-wrap">
        <table class="tbl">
          <thead><tr><th scope="col">文件</th><th scope="col">导入时间</th><th scope="col" class="num">总行</th><th scope="col" class="num">映射</th><th scope="col" class="num">待映射</th><th scope="col" class="num">错误</th><th scope="col">模式</th><th scope="col">操作人</th><th scope="col">操作</th></tr></thead>
          <tbody>
            <tr
              v-for="b in fileBatches"
              :key="b.id"
              class="cursor-pointer"
              :class="{ 'row-active': selectedBatchId === b.id }"
              tabindex="0"
              role="button"
              :aria-pressed="selectedBatchId === b.id"
              @click="onSelectBatch(b.id)"
              @keydown.enter="onSelectBatch(b.id)"
              @keydown.space.prevent="onSelectBatch(b.id)"
            >
              <td>{{ b.file_name }}</td>
              <td>{{ formatTime(b.created_at) }}</td>
              <td class="num">{{ b.total_rows }}</td>
              <td class="num">{{ b.mapped_rows }}</td>
              <td class="num">{{ b.unmapped_rows }}</td>
              <td class="num">{{ b.error_rows }}</td>
              <td><span class="tag" :class="b.mode === 'overwrite' ? 'info' : 'gray'">{{ b.mode === 'overwrite' ? '覆盖' : '跳过' }}</span></td>
              <td>{{ b.created_by }}</td>
              <td>
                <button v-if="auth.isAdmin" class="btn sm danger" @click.stop="onDeleteBatch(b)">删除</button>
                <span v-else class="muted small">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="card card-pad compact-card">
      <div class="card-title-row">
        <span class="muted small">待映射房间：{{ unmapped.length }} 个</span>
        <button class="btn sm" @click="activeModule = 'mapping'">前往测点映射</button>
      </div>
    </div>
    </template>

    <template v-if="activeModule === 'mapping'">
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
      <div class="card-title-row">
        <h3 class="card-title">测点映射（{{ mappings.length }}）</h3>
        <button class="btn sm" @click="mappingsExpanded = !mappingsExpanded">
          {{ mappingsExpanded ? '收起' : '展开' }}
        </button>
      </div>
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
      <div v-if="mappingsExpanded" class="table-wrap">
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

    </template>

    <template v-if="activeModule === 'dataView'">
    <!-- 监测明细 + 趋势图 -->
    <div class="card card-pad ledger">
      <div class="card-title-row">
        <h3 class="card-title">监测明细（{{ selectedBatchId ? readingTotal : 0 }}）</h3>
        <button v-if="selectedBatchId" class="btn sm" @click="detailsExpanded = !detailsExpanded">
          {{ detailsExpanded ? '收起明细' : '展开明细' }}
        </button>
      </div>
      <div class="inline-form filter-row batch-row">
        <div class="form-field">
          <label>历史数据文件</label>
          <select :value="selectedBatchId" @change="onBatchSelect(Number(($event.target as HTMLSelectElement).value) || null)">
            <option :value="null">请选择批次</option>
            <option v-for="b in batches" :key="b.id" :value="b.id">
              {{ b.file_name }} · #{{ b.id }} · {{ originLabel(b.origin) }}
            </option>
          </select>
        </div>
        <span class="muted small">明细与趋势图仅展示所选批次的数据，包含文件导入与在线读取。</span>
      </div>

      <div v-if="!selectedBatchId" class="empty batch-gate">请先选择导入批次，再查看该文件的监测明细与趋势图。</div>

      <template v-if="selectedBatchId">
        <form class="inline-form filter-row" @submit.prevent="runReadingQuery">
          <div class="form-field">
            <label>开始日期</label>
            <input v-model="readingQuery.start_date" type="date" />
          </div>
          <div class="form-field">
            <label>结束日期</label>
            <input v-model="readingQuery.end_date" type="date" />
          </div>
          <div class="form-field">
            <label>按测点筛选</label>
            <select v-model="readingQuery.point_no" @change="loadTrend">
              <option value="">全部测点（趋势需选择测点）</option>
              <option v-for="p in points" :key="p.id" :value="p.point_no">{{ p.point_no }} · {{ p.location }}</option>
            </select>
          </div>
          <div class="form-field">
            <label>关键字（房间/来源文件）</label>
            <input v-model="readingQuery.keyword" placeholder="输入房间名称或文件名" />
          </div>
          <button class="btn primary" type="submit" :disabled="loadingReadings">
            {{ loadingReadings ? '查询中…' : '查询' }}
          </button>
          <button class="btn" type="button" @click="resetReadingQuery">重置</button>
        </form>
        <div class="chart-meta muted small">
          趋势基于所选批次的完整查询范围 · {{ bucketLabel }}
        </div>
        <div ref="chartShell" class="chart-shell">
          <MonitorTrend
            :points="chartData"
            :range-start="trendRangeStart"
            :range-end="trendRangeEnd"
          />
        </div>
        <div v-if="detailsExpanded" class="table-wrap mt-14">
          <table class="tbl">
            <thead><tr><th scope="col">测点</th><th scope="col">房间名称</th><th scope="col" class="num">温度</th><th scope="col">供暖状态</th><th scope="col">采集时间</th><th scope="col">来源文件</th></tr></thead>
            <tbody>
              <tr v-for="r in readings" :key="r.id">
                <td><b>{{ r.point_no || '未映射' }}</b></td>
                <td>{{ r.room_name }}</td>
                <td class="num">{{ r.temp_value }}</td>
                <td>{{ r.heat_status || '—' }}</td>
                <td>{{ formatTime(r.collect_time) }}</td>
                <td class="small muted">{{ r.source_file }}</td>
              </tr>
            </tbody>
          </table>
          <div v-if="!readings.length" class="empty">当前条件下暂无监测数据</div>
        </div>
        <div v-if="detailsExpanded" class="pager">
          <span class="muted small">第 {{ readingPage }} / {{ readingPageCount }} 页，共 {{ readingTotal }} 条</span>
          <button class="btn sm" :disabled="readingPage <= 1 || loadingReadings" @click="loadReadings(readingPage - 1)">上一页</button>
          <button class="btn sm" :disabled="readingPage >= readingPageCount || loadingReadings" @click="loadReadings(readingPage + 1)">下一页</button>
        </div>
      </template>
    </div>

    </template>

    <template v-if="activeModule === 'import'">
    <div class="card card-pad ledger">
      <div class="card-title-row">
        <h3 class="card-title">平台导入数据检查</h3>
        <span class="tag info">导入文件</span>
      </div>
      <div class="inline-form filter-row">
        <div class="form-field">
          <label>导入批次</label>
          <select v-model="checkBatchId">
            <option value="">请选择文件批次</option>
            <option v-for="b in fileBatches" :key="b.id" :value="b.id">{{ b.file_name }} · #{{ b.id }}</option>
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
        <b>{{ importCheckReport.unqualified_rows }}</b>。天数不完整不影响导入结果；达标统计仅含营业时段数据。
      </div>
      <template v-if="checkBatchId && checkSlots.length">
        <h4 class="section-subtitle">选择 3 个完整时点生成检查单</h4>
        <div class="slot-grid">
          <div v-for="(sel, index) in slotSelections" :key="index" class="slot-picker">
            <label class="form-field">
              <span>日期 {{ index + 1 }}</span>
              <input v-model="sel.date" type="date" @change="onSlotSelectionChange(index)" />
            </label>
            <label class="form-field">
              <span>营业时点</span>
              <select v-model="sel.time" @change="onSlotSelectionChange(index)">
                <option v-for="t in presetTimes" :key="t" :value="t">{{ t }}</option>
              </select>
            </label>
            <span class="muted small">{{ matchedSlotLabel(index) }}</span>
          </div>
        </div>
        <div class="form-actions">
          <button class="btn primary" :disabled="!auth.isAdmin || !canCreateImportSheet || creatingSheet" @click="createImportSheet()">
            {{ creatingSheet ? '生成中…' : '按导入文件生成检查单' }}
          </button>
          <span class="muted small">系统按日期+时点匹配该批次最接近的真实完整截面。</span>
        </div>
      </template>
      <div v-else class="empty">请选择文件批次并执行全量检查，然后选择 3 个完整时点。</div>
    </div>
    </template>

    <template v-if="activeModule === 'online'">
      <div class="card card-pad compact-card" v-if="auth.isAdmin">
        <div class="card-title-row">
          <span class="muted small">平台账号：{{ credential?.username || '未配置' }}</span>
          <button class="btn sm" @click="credentialExpanded = !credentialExpanded">
            {{ credentialExpanded ? '收起配置' : '配置账号' }}
          </button>
        </div>
        <div v-if="credentialExpanded" class="inline-form filter-row mt-14">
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
      </div>

      <div class="card card-pad ledger">
        <div class="card-title-row">
          <h3 class="card-title">平台在线数据检查</h3>
          <span class="tag info">在线读取</span>
        </div>
        <p class="muted small">从 3 次成功在线读取记录中生成检查单；系统会跨来源检查同一供能季与同一组时点是否已有检查单。</p>
        <div v-if="!auth.isAdmin" class="empty">仅管理员可进行在线读取并生成检查单。</div>
        <template v-else-if="!captures.length">
          <div class="empty">暂无在线读取记录，请先在上方执行读取。</div>
        </template>
        <template v-else>
          <div class="table-wrap">
            <table class="tbl">
              <thead><tr><th>选择</th><th>请求时点</th><th>状态</th><th>说明</th><th>验证码</th><th>检查单</th><th>操作</th></tr></thead>
              <tbody>
                <tr v-for="c in captures" :key="c.id">
                  <td><input type="checkbox" :value="c.id" v-model="selectedCaptureIds" :disabled="!!c.sheet_id" /></td>
                  <td>{{ formatTime(c.requested_time) }}</td>
                  <td>{{ c.status }}</td>
                  <td>{{ c.message || '—' }}</td>
                  <td>{{ c.captcha_mode }}</td>
                  <td>{{ c.sheet_id ? `#${c.sheet_id}` : '未生成' }}</td>
                  <td><button class="btn sm danger" @click="onDeleteCapture(c)">删除</button></td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="form-actions">
            <button class="btn primary" :disabled="selectedCaptureIds.length !== 3 || creatingOnlineSheet" @click="createOnlineSheet()">
              {{ creatingOnlineSheet ? '生成中…' : '按3次在线读取生成检查单' }}
            </button>
            <span class="muted small">已选择 {{ selectedCaptureIds.length }} / 3；同一组时点已有不同证据时将提示冲突。</span>
          </div>
        </template>
      </div>
    </template>

    <template v-if="activeModule === 'checkSheets'">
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
              <td>
                <button class="btn sm" @click="openSheet(s.id)">查看</button>
                <button v-if="auth.isAdmin" class="btn sm danger" @click="onDeleteSheet(s)">删除</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="sheetDetail" ref="sheetDetailRef" class="sheet-detail">
        <div class="card-title-row">
          <h4>检查单 #{{ sheetDetail.id }} · {{ sheetDetail.business_start }}–{{ sheetDetail.business_end }}</h4>
          <button class="btn sm" @click="sheetDetailExpanded = !sheetDetailExpanded">
            {{ sheetDetailExpanded ? '收起' : '展开' }}
          </button>
        </div>
        <p class="muted small">{{ sheetDetail.note || '平台数据检查单，仅作辅助参考资料，不进入考核结算。' }}</p>
        <div v-if="sheetDetailExpanded" class="table-wrap">
          <table class="tbl compact-tbl">
            <thead><tr><th>时点</th><th>测点</th><th>房间</th><th>温度</th><th>判定</th><th>证据来源</th></tr></thead>
            <tbody>
              <tr v-for="row in sheetDetailRows" :key="row.key">
                <td>{{ row.slot_time }}</td>
                <td>{{ row.point_no }}</td>
                <td>{{ row.room_name || '—' }}</td>
                <td>{{ row.temp_value || '—' }}</td>
                <td>{{ row.is_qualified ? '达标' : '不达标' }}</td>
                <td>{{ row.evidence_source === 'default_qualified' ? '默认合格／平台无数据' : '平台数据' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import {
  monitoringApi,
  platformCheckApi,
  pointsApi,
  type MonitorTrendPoint,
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
interface Batch { id: number; file_name: string; total_rows: number; mapped_rows: number; unmapped_rows: number; error_rows: number; mode: string; origin: 'file' | 'online'; created_by: string; created_at: string }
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

const selectedBatchId = ref<number | null>(null)
const readingQuery = reactive({ start_date: '', end_date: '', point_no: '', keyword: '' })
const readingPage = ref(1)
const readingPageSize = 50
const readingTotal = ref(0)
const loadingReadings = ref(false)
const detailsExpanded = ref(false)
const trendData = ref<MonitorTrendPoint[]>([])
const trendBucketMinutes = ref(60)
const trendRangeStart = ref<string | null>(null)
const trendRangeEnd = ref<string | null>(null)
const trendTotal = ref(0)
const chartShell = ref<HTMLElement | null>(null)
const chartWidth = ref(560)
let chartObserver: ResizeObserver | null = null
const mappingsExpanded = ref(false)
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
  season?: string
}

interface SlotSelection { date: string; time: string }

const checkBatchId = ref<number | ''>('')
const checkSeason = ref('')
const checking = ref(false)
const creatingSheet = ref(false)
const importCheckReport = ref<ImportCheckReport | null>(null)
const checkSlots = ref<PlatformSlot[]>([])
const slotSelections = ref<SlotSelection[]>([
  { date: '', time: '' },
  { date: '', time: '' },
  { date: '', time: '' },
])

const effectiveCheckSeason = computed(() => checkSeason.value || importCheckReport.value?.season || 'heating')
const presetTimes = computed(() => {
  const end = effectiveCheckSeason.value === 'cooling' ? 22 : 21
  const times: string[] = []
  for (let minutes = 9 * 60; minutes <= end * 60; minutes += 30) {
    times.push(`${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`)
  }
  return times
})

const credential = ref<PlatformCredential | null>(null)
const credentialExpanded = ref(false)
const credentialForm = reactive({ username: '', password: '' })
const savingCredential = ref(false)
const captureForm = reactive({ requested_time: '', season: '', captcha: '' })
const capturing = ref(false)
const captures = ref<PlatformCapture[]>([])
const selectedCaptureIds = ref<number[]>([])
const creatingOnlineSheet = ref(false)

const checkSheets = ref<PlatformCheckSheet[]>([])
const sheetDetail = ref<PlatformCheckSheetDetail | null>(null)
const sheetDetailExpanded = ref(true)
const sheetDetailRef = ref<HTMLElement | null>(null)
type ModuleKey = 'import' | 'mapping' | 'dataView' | 'online' | 'checkSheets'
const modules: { key: ModuleKey; label: string }[] = [
  { key: 'import', label: '数据导入' },
  { key: 'mapping', label: '测点映射' },
  { key: 'dataView', label: '数据查看' },
  { key: 'online', label: '在线检查' },
  { key: 'checkSheets', label: '检查单' },
]
const activeModule = ref<ModuleKey>('import')

const fileBatches = computed(() => batches.value.filter((b) => b.origin === 'file'))
const readingPageCount = computed(() => Math.max(1, Math.ceil(readingTotal.value / readingPageSize)))
const selectedSlots = computed(() =>
  slotSelections.value.map((sel) => matchedSlot(sel)).filter((v): v is string => !!v),
)
const canCreateImportSheet = computed(
  () => selectedSlots.value.length === 3 && new Set(selectedSlots.value).size === 3,
)
const chartData = computed(() => trendData.value)
const bucketLabel = computed(() => {
  const minutes = trendBucketMinutes.value
  if (minutes < 60) return `${minutes} 分钟聚合`
  if (minutes < 1440) return `${minutes / 60} 小时聚合`
  if (minutes < 10080) return `${minutes / 1440} 天聚合`
  return `${minutes / 10080} 周聚合`
})
const sheetDetailRows = computed(() =>
  (sheetDetail.value?.slots ?? []).flatMap((slot) =>
    slot.points.map((point) => ({
      key: `${slot.id}-${point.id}`,
      slot_time: formatTime(slot.slot_time),
      ...point,
    })),
  ),
)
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
  const [pt, bt, um, mp] = await Promise.all([
    pointsApi.list(), monitoringApi.batches(), monitoringApi.unmapped(), monitoringApi.mappings(),
  ])
  points.value = pt.data
  batches.value = bt.data
  unmapped.value = um.data
  mappings.value = mp.data
}

async function loadReadings(page = readingPage.value) {
  if (!selectedBatchId.value) {
    readings.value = []
    readingTotal.value = 0
    return
  }
  loadingReadings.value = true
  try {
    const params = {
      start_date: readingQuery.start_date || undefined,
      end_date: readingQuery.end_date || undefined,
      point_no: readingQuery.point_no || undefined,
      keyword: readingQuery.keyword || undefined,
      batch_id: selectedBatchId.value,
      page,
      page_size: readingPageSize,
    }
    const res = await monitoringApi.readings(params)
    readings.value = res.data
    const totalHeader = res.headers['x-total-count'] ?? res.headers['X-Total-Count']
    readingTotal.value = Number(totalHeader ?? res.data.length)
    readingPage.value = page
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '监测明细加载失败')
  } finally {
    loadingReadings.value = false
  }
}

function chooseBucketMinutes(): number {
  const buckets = [30, 60, 180, 360, 720, 1440, 10080, 43200]
  const targetLabels = Math.max(6, Math.min(14, Math.floor(chartWidth.value / 72)))
  const start = readingQuery.start_date ? new Date(`${readingQuery.start_date}T00:00:00`).getTime() : null
  const end = readingQuery.end_date ? new Date(`${readingQuery.end_date}T00:00:00`).getTime() : null
  const days = start !== null && end !== null && end >= start ? Math.round((end - start) / 86400000) + 1 : 2
  const roughMinutes = (days * 1440) / targetLabels
  const maxBucket = days <= 31 ? 1440 : 43200
  return buckets.find((value) => value >= roughMinutes && value <= maxBucket) ?? maxBucket
}

async function loadTrend() {
  if (!selectedBatchId.value || !readingQuery.point_no) {
    trendData.value = []
    trendRangeStart.value = null
    trendRangeEnd.value = null
    trendTotal.value = 0
    return
  }
  trendBucketMinutes.value = chooseBucketMinutes()
  try {
    const res = await monitoringApi.trend({
      point_no: readingQuery.point_no,
      batch_id: selectedBatchId.value,
      bucket_minutes: trendBucketMinutes.value,
      start_date: readingQuery.start_date || undefined,
      end_date: readingQuery.end_date || undefined,
      keyword: readingQuery.keyword || undefined,
    })
    trendData.value = res.data.points
    trendRangeStart.value = res.data.range_start ?? null
    trendRangeEnd.value = res.data.range_end ?? null
    trendTotal.value = res.data.total_rows
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '趋势数据加载失败')
  }
}

function clearMonitoringData() {
  readings.value = []
  trendData.value = []
  trendRangeStart.value = null
  trendRangeEnd.value = null
  readingTotal.value = 0
  trendTotal.value = 0
  readingPage.value = 1
}

async function activateBatch(batchId: number | null) {
  selectedBatchId.value = batchId
  clearMonitoringData()
  if (!batchId) return
  if (!readingQuery.point_no && points.value.length) {
    readingQuery.point_no = points.value[0].point_no
  }
  await runReadingQuery()
}

function onBatchSelect(batchId: number | null) {
  activateBatch(batchId)
}

function onSelectBatch(batchId: number) {
  activateBatch(batchId)
}

async function runReadingQuery() {
  await Promise.all([loadReadings(1), loadTrend()])
}

function resetReadingQuery() {
  readingQuery.start_date = ''
  readingQuery.end_date = ''
  readingQuery.keyword = ''
  runReadingQuery()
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
    await activateBatch(res.data.id)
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
    await loadReadings(1)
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
    await loadReadings(1)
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
    await loadReadings(1)
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '删除失败')
  }
}

function originLabel(origin: Batch['origin']): string {
  return origin === 'online' ? '在线读取' : '文件导入'
}

function slotDate(value: string): string {
  return value.replace('T', ' ').slice(0, 10)
}

function slotClock(value: string): string {
  return value.replace('T', ' ').slice(11, 16)
}

function matchedSlot(sel: SlotSelection): string | null {
  if (!sel.date || !sel.time) return null
  const target = new Date(`${sel.date}T${sel.time}:00`).getTime()
  let best: string | null = null
  let bestGap = Number.POSITIVE_INFINITY
  for (const slot of checkSlots.value) {
    if (slotDate(slot.slot_time) !== sel.date) continue
    const gap = Math.abs(new Date(slot.slot_time.replace(' ', 'T')).getTime() - target)
    if (gap < bestGap) {
      bestGap = gap
      best = slot.slot_time
    }
  }
  return best
}

function matchedSlotLabel(index: number): string {
  const matched = matchedSlot(slotSelections.value[index])
  return matched ? `匹配：${formatTime(matched)}` : '未找到完整截面'
}

function onSlotSelectionChange(_index: number) {
  // selectedSlots 为计算属性，选择器变化后自动重新匹配。
}

function resetSlotSelections() {
  slotSelections.value = checkSlots.value.slice(0, 3).map((slot) => ({
    date: slotDate(slot.slot_time),
    time: slotClock(slot.slot_time),
  }))
  while (slotSelections.value.length < 3) {
    slotSelections.value.push({ date: '', time: '' })
  }
}

async function onDeleteBatch(batch: Batch) {
  const ok = await confirm.ask({
    title: '删除导入批次',
    message: `确定删除批次「${batch.file_name}」吗？其明细与检查问题将一并逻辑删除，已生成检查单快照保留。`,
    confirmText: '删除',
    danger: true,
  })
  if (!ok) return
  try {
    await monitoringApi.removeBatch(batch.id)
    if (checkBatchId.value === batch.id) {
      checkBatchId.value = ''
      importCheckReport.value = null
      checkSlots.value = []
      resetSlotSelections()
    }
    if (selectedBatchId.value === batch.id) {
      selectedBatchId.value = null
      clearMonitoringData()
    }
    toast.success('导入批次已删除')
    await loadAll()
    await loadPlatformChecks()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '删除失败')
  }
}

async function onDeleteSheet(sheet: PlatformCheckSheet) {
  const ok = await confirm.ask({
    title: '删除平台检查单',
    message: `确定删除检查单 #${sheet.id} 吗？其时点与测点明细将一并逻辑删除；在线读取记录保留。`,
    confirmText: '删除',
    danger: true,
  })
  if (!ok) return
  try {
    await platformCheckApi.removeCheckSheet(sheet.id)
    if (sheetDetail.value?.id === sheet.id) sheetDetail.value = null
    toast.success('平台检查单已删除')
    await loadPlatformChecks()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '删除失败')
  }
}

async function onDeleteCapture(capture: PlatformCapture) {
  const ok = await confirm.ask({
    title: '删除在线读取记录',
    message: `确定删除 ${formatTime(capture.requested_time)} 的在线读取记录吗？已有关联检查单保留。`,
    confirmText: '删除',
    danger: true,
  })
  if (!ok) return
  try {
    await platformCheckApi.removeCapture(capture.id)
    selectedCaptureIds.value = selectedCaptureIds.value.filter((id) => id !== capture.id)
    toast.success('在线读取记录已删除')
    await loadPlatformChecks()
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
    resetSlotSelections()
    toast.success('全量检查完成')
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '全量检查失败')
  } finally {
    checking.value = false
  }
}

async function handleCheckSheetError(error: unknown, retry: () => Promise<void>) {
  const message = error instanceof Error ? error.message : '检查单生成失败'
  if (!message.startsWith('证据冲突')) {
    toast.error(message)
    return
  }
  const ok = await confirm.ask({
    title: '证据冲突',
    message: `${message}\n是否仍按当前证据生成一份新版本检查单？`,
    confirmText: '生成新版本',
    danger: true,
  })
  if (ok) {
    await retry()
    return
  }
  toast.success('已取消生成新版本')
}

async function focusGeneratedSheet(sheetId: number) {
  activeModule.value = 'checkSheets'
  await loadPlatformChecks()
  await openSheet(sheetId)
  await nextTick()
  sheetDetailRef.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

async function createImportSheet(allowConflict = false) {
  if (!checkBatchId.value || !canCreateImportSheet.value) return
  creatingSheet.value = true
  try {
    const res = await platformCheckApi.createFromImport({
      source_batch_id: Number(checkBatchId.value),
      slot_times: selectedSlots.value,
      season: checkSeason.value || undefined,
      allow_conflict: allowConflict,
    })
    toast.success(res.data.reused ? '已存在相同检查单，直接复用' : '平台检查单已生成')
    await focusGeneratedSheet(res.data.id)
  } catch (e) {
    await handleCheckSheetError(e, () => createImportSheet(true))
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

async function createOnlineSheet(allowConflict = false) {
  if (selectedCaptureIds.value.length !== 3) return
  creatingOnlineSheet.value = true
  try {
    const res = await platformCheckApi.createFromOnline({
      capture_ids: selectedCaptureIds.value,
      season: captureForm.season || undefined,
      allow_conflict: allowConflict,
    })
    toast.success(res.data.reused ? '已存在相同检查单，直接复用' : '在线检查单已生成')
    selectedCaptureIds.value = []
    await focusGeneratedSheet(res.data.id)
  } catch (e) {
    await handleCheckSheetError(e, () => createOnlineSheet(true))
  } finally {
    creatingOnlineSheet.value = false
  }
}

async function openSheet(id: number) {
  try {
    sheetDetail.value = (await platformCheckApi.checkSheet(id)).data
    sheetDetailExpanded.value = true
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '检查单加载失败')
  }
}

async function setupChartObserver() {
  chartObserver?.disconnect()
  chartObserver = null
  await nextTick()
  const shell = chartShell.value
  if (!shell) return
  const width = shell.clientWidth || 560
  if (Math.abs(width - chartWidth.value) > 4) {
    chartWidth.value = width
    if (selectedBatchId.value && readingQuery.point_no) loadTrend()
  }
  chartObserver = new ResizeObserver((entries) => {
    const nextWidth = entries[0]?.contentRect.width
    if (nextWidth && Math.abs(nextWidth - chartWidth.value) > 8) {
      chartWidth.value = nextWidth
      if (selectedBatchId.value && readingQuery.point_no) loadTrend()
    }
  })
  chartObserver.observe(shell)
}

watch([selectedBatchId, activeModule], ([batchId, module]) => {
  if (batchId && module === 'dataView') {
    void setupChartObserver()
  } else {
    chartObserver?.disconnect()
    chartObserver = null
  }
})

onMounted(async () => {
  await loadAll()
  loadPlatformChecks()
})

onBeforeUnmount(() => {
  chartObserver?.disconnect()
  chartObserver = null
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
.slot-picker { display: flex; flex-direction: column; gap: 6px; padding: 10px; border: 1px solid var(--line, #c9e3e1); border-radius: 5px; }
.slot-picker .form-field { width: 100%; }
.card-title-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.chart-row { margin-top: 10px; }
.batch-row { margin-bottom: 12px; }
.batch-gate { padding: 24px 12px; }
.chart-meta { margin: 10px 0 2px; }
.chart-shell { width: 100%; max-width: 900px; }
.pager { display: flex; align-items: center; justify-content: flex-end; gap: 10px; margin-top: 12px; }
.form-actions { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.sheet-detail { margin-top: 16px; border-top: 1px solid var(--line, #c9e3e1); padding-top: 12px; }
.compact-tbl { margin-top: 6px; font-size: 12px; }
.module-nav { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 18px; padding: 6px; border: 1px solid var(--line, #c9e3e1); border-radius: 8px; background: var(--cool-light, #f3fbfa); position: sticky; top: 0; z-index: 5; }
.module-nav button { border: 0; border-radius: 5px; padding: 8px 14px; background: transparent; color: var(--ink-2); cursor: pointer; font-size: 13px; }
.module-nav button.active { background: var(--cool, #16857b); color: #fff; }
.nav-badge { display: inline-block; margin-left: 6px; padding: 0 6px; border-radius: 10px; background: rgba(255,255,255,0.28); font-size: 11px; }
.compact-card { padding-top: 12px; padding-bottom: 12px; }
.section-subtitle { margin: 16px 0 8px; font-size: 14px; }
</style>
