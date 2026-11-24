<template>
  <div>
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

      <div v-if="calcTab === 'service'" class="inline-form" style="margin-top:14px">
        <div class="form-field"><label>达标次数（0–48）</label><input v-model.number="svcCalc.qualified_count" type="number" min="0" max="48" /></div>
        <div class="form-field"><label>其他扣减（元）</label><input v-model="svcCalc.other_deduct_amount" placeholder="0" /></div>
        <button class="btn primary" @click="onCalcService">试算</button>
      </div>
      <div v-else class="inline-form" style="margin-top:14px">
        <div class="form-field"><label>甲方电价（元/kWh）</label><input v-model="powCalc.party_a_price" placeholder="如 0.8" /></div>
        <div class="form-field"><label>起码</label><input v-model="powCalc.start_reading" placeholder="如 1000" /></div>
        <div class="form-field"><label>止码</label><input v-model="powCalc.end_reading" placeholder="如 1500" /></div>
        <div class="form-field"><label>倍率</label><input v-model="powCalc.multiplier" placeholder="1" /></div>
        <button class="btn primary" @click="onCalcPower">试算</button>
      </div>
      <div v-if="calcError" class="login-error">{{ calcError }}</div>
      <div v-if="calcResult" class="hint-box" style="margin-top:14px">
        <div v-for="(v, k) in calcResult" :key="k"><b>{{ calcLabels[k] || k }}：</b>{{ v }}</div>
      </div>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">服务费结算单</h3>
      <div v-if="auth.isPartyB">
        <div class="inline-form">
          <div class="form-field"><label>结算月份</label><input v-model="serviceForm.month" type="month" /></div>
          <div class="form-field"><label>其他扣减（元）</label><input v-model="serviceForm.other_deduct_amount" placeholder="0" /></div>
          <div class="form-field" style="flex:1"><label>扣减说明</label><input v-model="serviceForm.other_deduct_note" placeholder="如：合同其他违约扣减" /></div>
          <button class="btn primary" @click="onGenService" :disabled="generating">生成结算单</button>
        </div>
      </div>
      <div v-if="opMsg" :class="opOk ? 'hint-box' : 'login-error'" style="margin-top:12px">{{ opMsg }}</div>
      <div class="table-wrap" style="margin-top:14px">
        <table class="tbl">
          <thead><tr><th>月份</th><th class="num">达标率</th><th class="num">扣费率</th><th class="num">应付金额</th><th>状态</th><th>签字件</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="s in serviceList" :key="s.id">
              <td><b>{{ s.month }}</b></td>
              <td class="num">{{ s.pass_rate }}%</td>
              <td class="num">{{ s.deduct_rate }}</td>
              <td class="num money">{{ s.payable_amount }}</td>
              <td><span class="tag" :class="statusTag(s.status)">{{ s.status }}</span></td>
              <td class="small">{{ s.sign_file_id ? '已归档 #' + s.sign_file_id : '未归档' }}</td>
              <td>
                <div class="btn-row">
                  <button v-if="s.status === '待确认'" class="btn sm" @click="onTransition('service', s, 'submit')">提交</button>
                  <button v-if="s.status === '待确认' && auth.isPartyA" class="btn sm primary" @click="onTransition('service', s, 'confirm')">甲方确认</button>
                  <button v-if="s.status === '已确认' && (auth.isPartyA || auth.isAdmin)" class="btn sm primary" @click="onTransition('service', s, 'lock')">锁定</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-if="!serviceList.length" class="empty">暂无服务费结算单</div>
      </div>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">转供电费结算单</h3>
      <div v-if="auth.isPartyB">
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
      <div class="table-wrap" style="margin-top:14px">
        <table class="tbl">
          <thead><tr><th>月份</th><th class="num">用电量</th><th class="num">乙方电价</th><th class="num">应付金额</th><th>账单号</th><th>状态</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="p in powerList" :key="p.id">
              <td><b>{{ p.month }}</b></td>
              <td class="num">{{ p.power_usage }}</td>
              <td class="num">{{ p.party_b_price }}</td>
              <td class="num money">{{ p.payable_amount }}</td>
              <td>{{ p.bill_no }}</td>
              <td><span class="tag" :class="statusTag(p.status)">{{ p.status }}</span></td>
              <td>
                <div class="btn-row">
                  <button v-if="p.status === '待确认'" class="btn sm" @click="onTransition('power', p, 'submit')">提交</button>
                  <button v-if="p.status === '待确认' && auth.isPartyA" class="btn sm primary" @click="onTransition('power', p, 'confirm')">甲方确认</button>
                  <button v-if="p.status === '已确认' && (auth.isPartyA || auth.isAdmin)" class="btn sm primary" @click="onTransition('power', p, 'lock')">锁定</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-if="!powerList.length" class="empty">暂无电费结算单</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { calculationApi, settlementsApi } from '@/api'
import { useAuthStore } from '@/stores/auth'

interface Settle { id: number; month: string; status: string; payable_amount: string; sign_file_id: number | null; [k: string]: unknown }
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
const opMsg = ref('')
const opOk = ref(true)
const now = new Date()
const defaultMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
const serviceForm = reactive({ month: defaultMonth, other_deduct_amount: '0', other_deduct_note: '' })
const powerForm = reactive({ month: defaultMonth, party_a_price: '', bill_no: '', start_reading: '', end_reading: '', multiplier: '1' })

function statusTag(s: string) {
  return s === '已锁定' ? 'ok' : s === '已确认' ? 'info' : 'warn'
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
}

async function onGenService() {
  generating.value = true
  opMsg.value = ''
  try {
    await settlementsApi.genService({ ...serviceForm })
    opOk.value = true
    opMsg.value = '服务费结算单已生成'
    await load()
  } catch (e) {
    opOk.value = false
    opMsg.value = e instanceof Error ? e.message : '生成失败'
  } finally {
    generating.value = false
  }
}

async function onGenPower() {
  generating.value = true
  opMsg.value = ''
  try {
    await settlementsApi.genPower({ ...powerForm })
    opOk.value = true
    opMsg.value = '电费结算单已生成'
    await load()
  } catch (e) {
    opOk.value = false
    opMsg.value = e instanceof Error ? e.message : '生成失败'
  } finally {
    generating.value = false
  }
}

async function onTransition(kind: 'service' | 'power', s: Settle, action: string) {
  opMsg.value = ''
  try {
    const api = kind === 'service' ? settlementsApi.transitionService : settlementsApi.transitionPower
    const { data } = await api(s.id, { action })
    Object.assign(s, data)
    opOk.value = true
    opMsg.value = `操作成功，当前状态：${data.status}`
    await load()
  } catch (e) {
    opOk.value = false
    opMsg.value = e instanceof Error ? e.message : '操作失败'
  }
}

onMounted(load)
</script>

<style scoped>
.tabs { display: flex; gap: 6px; border-bottom: 1px solid var(--line); }
.tab { padding: 8px 16px; border: 0; background: none; cursor: pointer; color: var(--ink-2); font-weight: 600; border-bottom: 2px solid transparent; }
.tab.active { color: var(--primary); border-bottom-color: var(--primary); }
</style>
