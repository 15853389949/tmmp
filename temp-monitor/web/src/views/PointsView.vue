<template>
  <div>
    <div class="page-head">
      <div>
        <h1>测点档案</h1>
        <p>16 处测点：空间 T01–T14，机房供回水 G01/G02。档案变更需留痕追溯。</p>
      </div>
    </div>

    <div class="card card-pad" v-if="showForm">
      <h3 class="card-title">{{ editingId ? '编辑测点' : '新增测点' }}</h3>
      <div v-if="formError" class="msg-error">{{ formError }}</div>
      <form class="inline-form" @submit.prevent="onSubmit">
        <div class="form-field">
          <label>测点编号</label>
          <input v-model="form.point_no" placeholder="如 T05 / G01" :readonly="!!editingId" required />
          <span v-if="editingId" class="muted small">编号为业务主键，不可修改；如需移位请走专项变更流程</span>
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
        <button class="btn" type="button" @click="closeForm" v-if="editingId">取消编辑</button>
      </form>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">测点列表（{{ points.length }}）</h3>
      <ActionToolbar :actions="toolbarActions" @action="onToolbarAction" />
      <SkeletonTable v-if="loading" :rows="6" :cols="5" label="测点档案加载中" />
      <div v-else class="table-wrap">
        <table class="tbl">
          <thead>
            <tr><th scope="col">测点编号</th><th scope="col">楼层/区域</th><th scope="col">具体位置</th><th scope="col">类型</th><th scope="col">状态</th></tr>
          </thead>
          <tbody>
            <tr
              v-for="p in points"
              :key="p.id"
              class="cursor-pointer"
              :class="{ 'row-active': selectedId === p.id }"
              tabindex="0"
              role="button"
              :aria-pressed="selectedId === p.id"
              @click="selectedId = p.id"
              @keydown.enter="selectedId = p.id"
              @keydown.space.prevent="selectedId = p.id"
            >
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
        <div v-if="!points.length" class="empty">
          暂无测点数据<br />
          <span class="muted small">点击工具栏「新增」建立测点档案，空间测点填温度、供回水测点填符合性</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { pointsApi } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { useToastStore } from '@/stores/toast'
import { useConfirmStore } from '@/stores/confirm'
import ActionToolbar from '@/components/ActionToolbar.vue'
import SkeletonTable from '@/components/SkeletonTable.vue'
import type { ToolbarAction } from '@/components/action-toolbar'

interface Point { id: number; point_no: string; floor: string; location: string; point_type: string; status: number }
const points = ref<Point[]>([])
const loading = ref(true)
const showForm = ref(false)
const editingId = ref<number | null>(null)
const submitting = ref(false)
const formError = ref('')
const auth = useAuthStore()
const toast = useToastStore()
const confirm = useConfirmStore()
const form = reactive({ point_no: '', floor: '', location: '', point_type: 'spatial' })
const selectedId = ref<number | null>(null)
const deletingId = ref<number | null>(null)
const selectedPoint = computed(() => points.value.find((p) => p.id === selectedId.value) ?? null)

const toolbarActions = computed<ToolbarAction[]>(() => {
  const actions: ToolbarAction[] = [
    { key: 'create', label: showForm.value ? '收起表单' : '新增', variant: 'primary' },
    { key: 'edit', label: '编辑', disabled: !selectedPoint.value },
  ]
  if (auth.isAdmin) {
    actions.push({
      key: 'delete',
      label: deletingId.value !== null ? '删除中…' : '删除',
      variant: 'danger',
      disabled: !selectedPoint.value || deletingId.value !== null,
    })
  }
  return actions
})

function onToolbarAction(key: string) {
  if (key === 'create') openCreate()
  else if (key === 'edit' && selectedPoint.value) openEdit(selectedPoint.value)
  else if (key === 'delete' && selectedPoint.value) onDelete(selectedPoint.value)
}

async function load() {
  loading.value = true
  try {
    points.value = (await pointsApi.list()).data
    if (selectedId.value && !points.value.some((p) => p.id === selectedId.value)) selectedId.value = null
  } finally {
    loading.value = false
  }
}

async function onDelete(p: Point) {
  const ok = await confirm.ask({
    title: '删除测点',
    message: `确定删除测点 ${p.point_no}（${p.floor} ${p.location}）吗？历史测温与考核记录仍可按原编号追溯。`,
    confirmText: '删除',
    danger: true,
  })
  if (!ok) return
  deletingId.value = p.id
  try {
    await pointsApi.remove(p.id)
    if (selectedId.value === p.id) selectedId.value = null
    if (editingId.value === p.id) closeForm()
    toast.success('测点已删除')
    await load()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : '删除失败')
  } finally {
    deletingId.value = null
  }
}

function resetForm() {
  form.point_no = ''
  form.floor = ''
  form.location = ''
  form.point_type = 'spatial'
  formError.value = ''
  editingId.value = null
}

function openCreate() {
  if (showForm.value) { closeForm(); return }
  resetForm()
  showForm.value = true
}

function openEdit(p: Point) {
  resetForm()
  editingId.value = p.id
  form.point_no = p.point_no
  form.floor = p.floor
  form.location = p.location
  form.point_type = p.point_type
  showForm.value = true
}

function closeForm() {
  resetForm()
  showForm.value = false
}

async function onSubmit() {
  formError.value = ''
  submitting.value = true
  try {
    if (editingId.value) {
      await pointsApi.update(editingId.value, { ...form })
      toast.success('测点档案已保存')
    } else {
      await pointsApi.create({ ...form })
      toast.success('测点已新增')
    }
    closeForm()
    await load()
  } catch (e) {
    formError.value = e instanceof Error ? e.message : '保存失败'
  } finally {
    submitting.value = false
  }
}

onMounted(load)
</script>
