<template>
  <div>
    <div class="page-head">
      <div>
        <h1>系统参数</h1>
        <p>维护结算单与考核依据附件共用的项目名称和服务单位；每次保存生成新版本，历史单据保持原快照。</p>
      </div>
    </div>
    <div class="card card-pad ledger">
      <h3 class="card-title">结算单据参数</h3>
      <div v-if="error" class="msg-error">{{ error }}</div>
      <div v-for="item in items" :key="item.config_key" class="config-row">
        <div class="form-field grow">
          <label>{{ label(item.config_key) }}</label>
          <input v-model="item.value" maxlength="256" />
        </div>
        <span class="muted small">版本 v{{ item.version_no }} · {{ item.effective_date }}</span>
        <button class="btn primary" :disabled="saving === item.config_key" @click="save(item)">
          {{ saving === item.config_key ? '保存中…' : '保存新版本' }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { configApi } from '@/api'
import { useToastStore } from '@/stores/toast'

interface ConfigItem {
  config_key: string
  config_value: string
  value: string
  version_no: number
  effective_date: string
}

const items = ref<ConfigItem[]>([])
const saving = ref('')
const error = ref('')
const toast = useToastStore()

function label(key: string) {
  return key === 'project_name' ? '项目名称' : '服务单位'
}

async function load() {
  try {
    const { data } = await configApi.document()
    items.value = data.map((row: Omit<ConfigItem, 'value'>) => ({ ...row, value: row.config_value }))
  } catch (e) {
    error.value = e instanceof Error ? e.message : '参数加载失败'
  }
}

async function save(item: ConfigItem) {
  saving.value = item.config_key
  error.value = ''
  try {
    await configApi.update(item.config_key, item.value, '管理员在系统参数页修改')
    toast.success(`${label(item.config_key)}已更新`)
    await load()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '保存失败'
  } finally {
    saving.value = ''
  }
}

onMounted(load)
</script>

<style scoped>
.config-row { display: flex; align-items: flex-end; gap: 16px; padding: 14px 0; border-bottom: 1px solid var(--line); }
.config-row:last-child { border-bottom: 0; }
</style>
