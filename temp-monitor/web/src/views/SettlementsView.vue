<template>
  <div class="settlement-page">
    <div class="page-head">
      <div>
        <h1>结算管理</h1>
        <p>服务费基准 205,000 元/月，按达标率分档扣减；电费按 6% 损耗率核算。结算单经确认、锁定后不可变更。</p>
      </div>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">费用试算（不入库）</h3>
      <div class="tabs">
        <button class="tab" :class="{ active: calcTab === 'service' }" @click="calcTab = 'service'">服务费试算</button>
        <button class="tab" :class="{ active: calcTab === 'power' }" @click="calcTab = 'power'">电费试算</button>
      </div>

      <div v-if="calcTab === 'service'" class="inline-form mt-14">
        <div class="form-field"><label>达标次数（0–48）</label><input v-model.number="svcCalc.qualified_count" type="number" min="0" max="48" /></div>
        <div class="form-field"><label>其他扣减（元）</label><input v-model="svcCalc.other_deduct_amount" placeholder="0" /></div>
        <button class="btn primary" @click="onCalcService">试算</button>
      </div>
      <div v-else class="inline-form mt-14">
        <div class="form-field"><label>甲方电价（元/kWh）</label><input v-model="powCalc.party_a_price" placeholder="如 0.8" /></div>
        <div class="form-field"><label>起码</label><input v-model="powCalc.start_reading" placeholder="如 1000" /></div>
        <div class="form-field"><label>止码</label><input v-model="powCalc.end_reading" placeholder="如 1500" /></div>
        <div class="form-field"><label>倍率</label><input v-model="powCalc.multiplier" placeholder="1" /></div>
        <button class="btn primary" @click="onCalcPower">试算</button>
      </div>
      <div v-if="calcError" class="msg-error">{{ calcError }}</div>
      <div v-if="calcResult" class="hint-box mt-14">
        <div v-for="(v, k) in calcResult" :key="k"><b>{{ calcLabels[k] || k }}：</b>{{ k === 'pass_rate' ? formatPercent(String(v)) : v }}</div>
      </div>
    </div>

    <div class="card card-pad ledger">
      <h3 class="card-title">服务费结算单</h3>
      <div v-if="auth.isAdmin || auth.isPartyA">
        <div class="inline-form">
          <div class="form-field"><label>结算月份</label><input v-model="serviceForm.month" type="month" /></div>
          <div class="form-field"><label>其他扣减（元）</label><input v-model="serviceForm.other_deduct_amount" placeholder="0" /></div>
          <div class="form-field flex-1"><label>扣减说明</label><input v-model="serviceForm.other_deduct_note" placeholder="如：合同其他违约扣减" /></div>
          <button class="btn primary" @click="onGenService" :disabled="generating">生成结算单</button>
        </div>
      </div>
      <ActionToolbar class="mt-14" :actions="serviceToolbarActions" @action="onServiceAction" />
      <div v-if="selectedService && selectedService.status !== '已锁定'" class="inline-form mt-14 sign-row">
        <div class="form-field mw-180">
          <label>签字件附件ID</label>
          <input v-model.number="serviceSignFileId" type="number" min="1" placeholder="上传后自动填，或手动输入" />
        </div>
        <div class="form-field flex-1">
          <label>上传签字件（需先选中结算单）</label>
          <input type="file" accept="image/*,.pdf" @change="onServiceSignFile" />
        </div>
        <span class="muted small">锁定时自动归档到该结算单</span>
      </div>
      <div class="table-wrap">
        <table class="tbl">
          <thead><tr><th scope="col">月份</th><th scope="col" class="num">达标率</th><th scope="col" class="num">扣费率</th><th scope="col" class="num">应付金额</th><th scope="col">状态</th><th scope="col">签字件</th><th scope="col">操作</th></tr></thead>
          <tbody>
            <tr
              v-for="s in serviceList"
              :key="s.id"
              class="cursor-pointer"
              :class="{ 'row-active': selectedServiceId === s.id }"
              tabindex="0"
              role="button"
              :aria-pressed="selectedServiceId === s.id"
              @click="selectedServiceId = s.id"
              @keydown.enter="selectedServiceId = s.id"
              @keydown.space.prevent="selectedServiceId = s.id"
            >
              <td><b>{{ s.month }}</b></td>
              <td class="num">{{ formatPercent(String(s.pass_rate)) }}</td>
              <td class="num">{{ s.deduct_rate }}</td>
              <td class="num money">{{ s.payable_amount }}</td>
              <td><span class="tag" :class="statusTag(s.status)">{{ s.status }}</span></td>
              <td class="small">{{ s.sign_file_id ? '已归档 #' + s.sign_file_id : '未归档' }}</td>
              <td><button class="btn small-btn" @click.stop="openDetail('service', s)">查看</button></td>
            </tr>
          </tbody>
        </table>
        <div v-if="!serviceList.length" class="empty">
          暂无服务费结算单<br />
          <span v-if="auth.isAdmin || auth.isPartyA" class="muted small">在上方选择结算月份后点击「生成结算单」</span>
          <span v-else class="muted small">当前账号无生成权限，请联系管理员</span>
        </div>
      </div>
    </div>

    <div class="card card-pad ledger">
      <h3 class="card-title">转供电费结算单</h3>
      <div v-if="auth.isAdmin || auth.isPartyA">
        <div class="inline-form">
          <div class="form-field"><label>结算月份</label><input v-model="powerForm.month" type="month" /></div>
          <div class="form-field"><label>甲方电价</label><input v-model="powerForm.party_a_price" placeholder="0.8" /></div>
          <div class="form-field"><label>账单号</label><input v-model="powerForm.bill_no" placeholder="如 SD-202611" /></div>
          <div class="form-field"><label>起码</label><input v-model="powerForm.start_reading" placeholder="1000" /></div>
          <div class="form-field"><label>止码</label><input v-model="powerForm.end_reading" placeholder="1500" /></div>
          <div class="form-field"><label>倍率</label><input v-model="powerForm.multiplier" placeholder="1" /></div>
          <button class="btn primary" @click="onGenPower" :disabled="generating">生成结算单</button>
        </div>
      </div>
      <ActionToolbar class="mt-14" :actions="powerToolbarActions" @action="onPowerAction" />
      <div v-if="selectedPower && selectedPower.status !== '已锁定'" class="inline-form mt-14 sign-row">
        <div class="form-field mw-180">
          <label>签字件附件ID</label>
          <input v-model.number="powerSignFileId" type="number" min="1" placeholder="上传后自动填，或手动输入" />
        </div>
        <div class="form-field flex-1">
          <label>上传签字件（需先选中结算单）</label>
          <input type="file" accept="image/*,.pdf" @change="onPowerSignFile" />
        </div>
        <span class="muted small">锁定时自动归档到该结算单</span>
      </div>
      <div class="table-wrap">
        <table class="tbl">
          <thead><tr><th scope="col">月份</th><th scope="col" class="num">用电量</th><th scope="col" class="num">乙方电价</th><th scope="col" class="num">应付金额</th><th scope="col">账单号</th><th scope="col">状态</th><th scope="col">操作</th></tr></thead>
          <tbody>
            <tr
              v-for="p in powerList"
              :key="p.id"
              class="cursor-pointer"
              :class="{ 'row-active': selectedPowerId === p.id }"
              tabindex="0"
              role="button"
              :aria-pressed="selectedPowerId === p.id"
              @click="selectedPowerId = p.id"
              @keydown.enter="selectedPowerId = p.id"
              @keydown.space.prevent="selectedPowerId = p.id"
            >
              <td><b>{{ p.month }}</b></td>
              <td class="num">{{ p.power_usage }}</td>
              <td class="num">{{ p.party_b_price }}</td>
              <td class="num money">{{ p.payable_amount }}</td>
              <td>{{ p.bill_no }}</td>
              <td><span class="tag" :class="statusTag(p.status)">{{ p.status }}</span></td>
              <td><button class="btn small-btn" @click.stop="openDetail('power', p)">查看</button></td>
            </tr>
          </tbody>
        </table>
        <div v-if="!powerList.length" class="empty">暂无电费结算单</div>
      </div>
    </div>
    <Teleport to="body">
      <div v-if="changeTarget" class="change-backdrop" @click.self="cancelChange">
        <section ref="changeDialogRef" class="change-dialog" role="dialog" aria-modal="true" aria-labelledby="change-title" @keydown="onChangeKeydown">
          <header class="change-head">
            <h3 id="change-title">申请受控变更 · {{ changeTarget.settlement.month }}</h3>
            <button class="icon-btn" aria-label="关闭变更申请" @click="cancelChange">×</button>
          </header>
          <div class="change-body">
            <p class="muted small">变更会将结算单退回待确认；服务费结算单关联的考核任务会退回进行中。原金额、变更原因和前后数据将留痕。</p>
            <form id="change-form" @submit.prevent="submitChange">
              <label for="change-reason">变更原因（必填，写入审计）</label>
              <input id="change-reason" ref="changeReasonField" v-model="changeReason" required maxlength="500" autocomplete="off" />
            </form>
          </div>
          <footer class="change-actions">
            <button class="btn" type="button" @click="cancelChange">取消</button>
            <button class="btn danger" type="submit" form="change-form" :disabled="changing">{{ changing ? '提交中…' : '确认申请变更' }}</button>
          </footer>
        </section>
      </div>
    </Teleport>
    <SettlementDetailDialog :kind="detailKind" :data="detailData" @close="closeDetail" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { calculationApi, settlementsApi } from '@/api'
import { attachmentsApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { useToastStore } from '@/stores/toast'
import ActionToolbar from '@/components/ActionToolbar.vue'
import SettlementDetailDialog from '@/components/SettlementDetailDialog.vue'
import type { SettlementDetailData } from '@/components/SettlementDetailDialog.vue'
import type { ToolbarAction } from '@/components/action-toolbar'
import { statusTag, currentMonth, formatPercent } from '@/utils/format'

interface Settle extends SettlementDetailData { payable_amount: string; sign_file_id: number | null; [k: string]: unknown }
const auth = useAuthStore()

const calcTab = ref<'service' | 'power'>('service')
const calcResult = ref<Record<string, string | boolean> | null>(null)
const calcError = ref('')
const svcCalc = reactive({ qualified_count: 45, other_deduct_amount: '0' })
const powCalc = reactive({ party_a_price: '', start_reading: '', end_reading: '', multiplier: '1' })
const calcLabels: Record<string, string> = {
  qualified_count: '达标次数', total_count: '总次数', pass_rate: '达标率', deduct_rate: '扣费比例',
  deduct_amount: '扣减金额', payable_amount: '应付金额', payable_chinese: '大写金额',
  needs_rectification: '是否需整改', power_usage: '用电量', party_b_price: '乙方电价',
}

const serviceList = ref<Settle[]>([])
const powerList = ref<Settle[]>([])
const generating = ref(false)
const toast = useToastStore()
const defaultMonth = currentMonth()
const serviceForm = reactive({ month: defaultMonth, other_deduct_amount: '0', other_deduct_note: '' })
const powerForm = reactive({ month: defaultMonth, party_a_price: '', bill_no: '', start_reading: '', end_reading: '', multiplier: '1' })

const selectedServiceId = ref<number | null>(null)
const selectedPowerId = ref<number | null>(null)
const selectedService = computed(() => serviceList.value.find((s) => s.id === selectedServiceId.value) ?? null)
const selectedPower = computed(() => powerList.value.find((p) => p.id === selectedPowerId.value) ?? null)
const serviceSignFileId = ref<number | null>(null)
const powerSignFileId = ref<number | null>(null)
const detailKind = ref<'service' | 'power'>('service')
const detailData = ref<SettlementDetailData | null>(null)
const changeTarget = ref<{ kind: 'service' | 'power'; settlement: Settle } | null>(null)
const changeReason = ref('')
const changing = ref(false)
const changeDialogRef = ref<HTMLElement | null>(null)
const changeReasonField = ref<HTMLInputElement | null>(null)
let changePreviousOverflow = ''

function openDetail(kind: 'service' | 'power', data: Settle) {
  detailKind.value = kind
  detailData.value = data
}
function closeDetail() {
  detailData.value = null
}

async function uploadSignFile(e: Event, bizType: string, bizId: number | null, target: { value: number | null }) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file || bizId === null) return
  try {
    const { data } = await attachmentsApi.upload(bizType, bizId, file)
    target.value = data.id
    toast.success(`签字件已上传（附件 #${data.id}），锁定时将自动归档`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '签字件上传失败')
  } finally {
    input.value = ''
  }
}
function onServiceSignFile(e: Event) {
  return uploadSignFile(e, 'service_settlement', selectedServiceId.value, serviceSignFileId)
}
function onPowerSignFile(e: Event) {
  return uploadSignFile(e, 'power_settlement', selectedPowerId.value, powerSignFileId)
}

function transitionActions(selected: Settle | null): ToolbarAction[] {
  const actions: ToolbarAction[] = []
  if (!selected) return actions
  if (selected.status === '待确认' && (auth.isPartyA || auth.isAdmin)) {
    actions.push({ key: 'confirm', label: '确认', variant: 'primary' })
  }
  if (selected.status === '已确认' && (auth.isPartyA || auth.isAdmin)) {
    actions.push({ key: 'lock', label: '锁定', variant: 'primary' })
  }
  if (selected.status === '已锁定' && auth.isAdmin) {
    actions.push({ key: 'change', label: '申请变更', variant: 'danger' })
  }
  return actions
}

const serviceToolbarActions = computed(() => transitionActions(selectedService.value))
const powerToolbarActions = computed(() => transitionActions(selectedPower.value))

function onServiceAction(key: string) {
  if (selectedService.value) onTransition('service', selectedService.value, key, serviceSignFileId.value)
}
function onPowerAction(key: string) {
  if (selectedPower.value) onTransition('power', selectedPower.value, key, powerSignFileId.value)
}

async function onCalcService() {
  calcError.value = ''
  calcResult.value = null
  try {
    calcResult.value = (await calculationApi.assessment(svcCalc.qualified_count, svcCalc.other_deduct_amount)).data
  } catch (e) {
    calcError.value = e instanceof Error ? e.message : '试算失败'
  }
}

async function onCalcPower() {
  calcError.value = ''
  calcResult.value = null
  try {
    calcResult.value = (await calculationApi.powerFee(powCalc)).data
  } catch (e) {
    calcError.value = e instanceof Error ? e.message : '试算失败'
  }
}

async function load() {
  const [s, p] = await Promise.all([settlementsApi.listService(), settlementsApi.listPower()])
  serviceList.value = s.data
  powerList.value = p.data
  if (selectedServiceId.value && !serviceList.value.some((x) => x.id === selectedServiceId.value)) selectedServiceId.value = null
  if (selectedPowerId.value && !powerList.value.some((x) => x.id === selectedPowerId.value)) selectedPowerId.value = null
}

async function onGenService() {
  generating.value = true
  try {
    await settlementsApi.genService({ ...serviceForm })
    toast.success('服务费结算单已生成')
    await load()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '生成失败')
  } finally {
    generating.value = false
  }
}

async function onGenPower() {
  generating.value = true
  try {
    await settlementsApi.genPower({ ...powerForm })
    toast.success('电费结算单已生成')
    await load()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '生成失败')
  } finally {
    generating.value = false
  }
}

async function onTransition(kind: 'service' | 'power', s: Settle, action: string, signFileId: number | null) {
  if (action === 'change') {
    changeTarget.value = { kind, settlement: s }
    changeReason.value = ''
    return
  }
  try {
    const api = kind === 'service' ? settlementsApi.transitionService : settlementsApi.transitionPower
    const { data } = await api(s.id, { action, sign_file_id: action === 'lock' ? (signFileId ?? s.sign_file_id ?? undefined) : undefined })
    Object.assign(s, data)
    if (action === 'lock') {
      if (kind === 'service') serviceSignFileId.value = null
      else powerSignFileId.value = null
    }
    toast.success(`操作成功，当前状态：${data.status}`)
    await load()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '操作失败')
  }
}

function cancelChange() {
  changeTarget.value = null
}

function onChangeKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    e.preventDefault()
    cancelChange()
    return
  }
  if (e.key !== 'Tab') return
  const nodes = changeDialogRef.value?.querySelectorAll<HTMLElement>('button, input, [tabindex="0"]')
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

watch(changeTarget, async (target) => {
  if (target) {
    changePreviousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    await nextTick()
    changeReasonField.value?.focus()
  } else {
    document.body.style.overflow = changePreviousOverflow
  }
})

onUnmounted(() => {
  document.body.style.overflow = changePreviousOverflow
})

async function submitChange() {
  if (!changeTarget.value || changing.value) return
  changing.value = true
  try {
    const { kind, settlement } = changeTarget.value
    const api = kind === 'service' ? settlementsApi.changeUnlockService : settlementsApi.changeUnlockPower
    await api(settlement.id, changeReason.value.trim())
    toast.success('已申请变更，结算单退回待确认')
    changeTarget.value = null
    await load()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '申请变更失败')
  } finally {
    changing.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.tabs { display: flex; gap: 6px; border-bottom: 1px solid var(--line); }
.tab { padding: 8px 16px; border: 0; background: none; cursor: pointer; color: var(--ink-2); font-weight: 600; border-bottom: 2px solid transparent; }
.tab.active { color: var(--primary); border-bottom-color: var(--primary); }
.small-btn { padding: 4px 10px; min-height: 28px; font-size: var(--fs-xs); }
.btn.danger { color: #b91c1c; border-color: #fecaca; }
.change-backdrop { position: fixed; inset: 0; z-index: 160; display: grid; place-items: center; padding: 24px; background: rgba(28,25,23,.5); }
.change-dialog { width: min(520px, 100%); background: var(--card); border-radius: 12px; box-shadow: var(--shadow-toast); overflow: hidden; }
.change-head { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 18px 24px; border-bottom: 1px solid var(--line); }
.change-head h3 { margin: 0; font-size: var(--fs-lg); }
.icon-btn { width: 32px; height: 32px; border: 1px solid var(--line); border-radius: 6px; background: var(--card); color: var(--ink-2); cursor: pointer; font-size: 20px; line-height: 1; }
.change-body { padding: 20px 24px; }
.change-body p { margin: 0 0 16px; line-height: 1.6; }
.change-body label { display: block; margin-bottom: 6px; font-size: var(--fs-sm); font-weight: 600; }
.change-body input { width: 100%; }
.change-actions { display: flex; justify-content: flex-end; gap: 8px; padding: 14px 24px; border-top: 1px solid var(--line); }
.settlement-page { min-width: 0; overflow: visible; }
.settlement-page .page-head { flex-wrap: wrap; gap: 10px; }
.settlement-page .table-wrap { overflow-x: auto; }
.settlement-page table.tbl { min-width: 760px; }
@media (max-width: 680px) {
  .change-backdrop { padding: 0; }
  .change-dialog { width: 100%; max-height: 100vh; border-radius: 0; }
  .settlement-page table.tbl { min-width: 680px; }
}
</style>
