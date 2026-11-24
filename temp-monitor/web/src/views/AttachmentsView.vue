<template>
  <div>
    <div class="page-head">
      <div>
        <h1>附件管理</h1>
        <p>签字件、发票、账单等以扫描件形式归档于本地，上传时自动计算 SHA256 防替换。</p>
      </div>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">上传附件</h3>
      <div v-if="msg" :class="msgOk ? 'hint-box' : 'login-error'">{{ msg }}</div>
      <form class="inline-form" @submit.prevent="onUpload" style="margin-top:8px">
        <div class="form-field">
          <label>业务类型</label>
          <select v-model="form.biz_type">
            <option value="service_settlement">服务费结算签字件</option>
            <option value="power_settlement">电费结算签字件/账单</option>
            <option value="assessment">考核测温记录</option>
            <option value="other">其他</option>
          </select>
        </div>
        <div class="form-field" style="max-width:140px">
          <label>业务ID</label>
          <input v-model.number="form.biz_id" type="number" min="1" required />
        </div>
        <div class="form-field" style="flex:1;min-width:220px">
          <label>选择文件</label>
          <input type="file" @change="onFileChange" required />
        </div>
        <button class="btn primary" type="submit" :disabled="uploading || !file">
          {{ uploading ? '上传中…' : '上传' }}
        </button>
      </form>

      <div v-if="lastUpload" class="hint-box" style="margin-top:14px">
        已归档：{{ lastUpload.file_name }}（#{{ lastUpload.id }}）<br />
        SHA256：<code class="small">{{ lastUpload.file_hash }}</code>
      </div>
    </div>

    <div class="card card-pad">
      <h3 class="card-title">按编号查询附件</h3>
      <div class="inline-form">
        <div class="form-field" style="max-width:180px"><label>附件 ID</label><input v-model.number="queryId" type="number" min="1" /></div>
        <button class="btn" @click="onVerify" :disabled="!queryId">校验哈希</button>
        <a v-if="queryId" class="btn" :href="downloadUrl">下载附件</a>
      </div>
      <div v-if="verifyResult" :class="verifyResult.hash_matched ? 'hint-box' : 'login-error'" style="margin-top:12px">
        {{ verifyResult.hash_matched ? '校验通过：文件未被替换' : '校验失败：文件哈希不匹配，可能被替换' }}
      </div>
    </div>

    <div class="hint-box">
      说明：结算单锁定前，可在「结算管理」中将签字件归档到结算单（对应业务ID即结算单ID）。此处上传后记下附件 ID，即可在结算单锁定操作中关联。
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { attachmentsApi } from '@/api'

const form = reactive({ biz_type: 'service_settlement', biz_id: 1 as number })
const file = ref<File | null>(null)
const uploading = ref(false)
const msg = ref('')
const msgOk = ref(true)
const lastUpload = ref<{ id: number; file_name: string; file_hash: string } | null>(null)
const queryId = ref<number | undefined>(undefined)
const verifyResult = ref<{ hash_matched: boolean } | null>(null)
const downloadUrl = computed(() => queryId.value ? attachmentsApi.downloadUrl(queryId.value) : '#')

function onFileChange(e: Event) {
  file.value = (e.target as HTMLInputElement).files?.[0] ?? null
}

async function onUpload() {
  if (!file.value) return
  uploading.value = true
  msg.value = ''
  try {
    const { data } = await attachmentsApi.upload(form.biz_type, form.biz_id, file.value)
    lastUpload.value = data
    msgOk.value = true
    msg.value = '上传成功'
    queryId.value = data.id
  } catch (e) {
    msgOk.value = false
    msg.value = e instanceof Error ? e.message : '上传失败'
  } finally {
    uploading.value = false
  }
}

async function onVerify() {
  if (!queryId.value) return
  verifyResult.value = null
  try {
    verifyResult.value = (await attachmentsApi.verify(queryId.value)).data
  } catch (e) {
    verifyResult.value = { hash_matched: false }
    msgOk.value = false
    msg.value = e instanceof Error ? e.message : '校验失败'
  }
}
</script>
