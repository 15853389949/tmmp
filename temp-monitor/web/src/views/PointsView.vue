<template>
  <div>
    <div class="page-head">
      <div>
        <h1>测点档案</h1>
        <p>16 处测点统一编号 T01–T16；T15/T16 为供回水测点。档案变更需留痕追溯。</p>
      </div>
      <button class="btn primary" @click="showForm = !showForm">{{ showForm ? '收起表单' : '+ 新增测点' }}</button>
    </div>

    <div class="card card-pad" v-if="showForm">
      <h3 class="card-title">新增测点</h3>
      <div v-if="formError" class="login-error">{{ formError }}</div>
      <form class="inline-form" @submit.prevent="onCreate">
        <div class="form-field">
          <label>测点编号</label>
          <input v-model="form.point_no" placeholder="如 T05（T01–T16）" required />
        </div>
        <div class="form-field">
          <label>楼层/区域</label>
          <input v-model="form.floor" placeholder="如 3F 或 机房" required />
        </div>
        <div class="form-field">
          <label>具体位置</label>
          <input v-model="form.location" placeholder="如 三层东侧" required />
        </div>
        <div class="form-field">
          <label>测点类型</label>
          <select v-model="form.point_type">
            <option value="spatial">空间测点（填温度）</option>
            <option value="water">供回水测点（填符合性）</option>
          </select>
        </div>
        <button class="btn primary" type="submit" :disabled="submitting">保存</button>
      </form>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">测点列表（{{ points.length }}）</h3>
      <div v-if="loading" class="loading">加载中…</div>
      <div v-else class="table-wrap">
        <table class="tbl">
          <thead>
            <tr><th>测点编号</th><th>楼层/区域</th><th>具体位置</th><th>类型</th><th>状态</th></tr>
          </thead>
          <tbody>
            <tr v-for="p in points" :key="p.id">
              <td><b>{{ p.point_no }}</b></td>
              <td>{{ p.floor }}</td>
              <td>{{ p.location }}</td>
              <td>
                <span class="tag" :class="p.point_type === 'water' ? 'info' : 'gray'">
                  {{ p.point_type === 'water' ? '供回水' : '空间' }}
                </span>
              </td>
              <td><span class="tag ok">启用</span></td>
            </tr>
          </tbody>
        </table>
        <div v-if="!points.length" class="empty">暂无测点数据</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { pointsApi } from '@/api'

interface Point { id: number; point_no: string; floor: string; location: string; point_type: string; status: number }
const points = ref<Point[]>([])
const loading = ref(true)
const showForm = ref(false)
const submitting = ref(false)
const formError = ref('')
const form = reactive({ point_no: '', floor: '', location: '', point_type: 'spatial' })

async function load() {
  loading.value = true
  try {
    points.value = (await pointsApi.list()).data
  } finally {
    loading.value = false
  }
}

async function onCreate() {
  formError.value = ''
  submitting.value = true
  try {
    await pointsApi.create({ ...form })
    form.point_no = ''
    form.floor = ''
    form.location = ''
    showForm.value = false
    await load()
  } catch (e) {
    formError.value = e instanceof Error ? e.message : '新增失败'
  } finally {
    submitting.value = false
  }
}

onMounted(load)
</script>
