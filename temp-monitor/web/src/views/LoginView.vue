<template>
  <div class="login-page">
    <section class="login-hero">
      <h1>温度监测管理平台</h1>
      <div class="sub">淄博商厦总店冷热联供项目 · 供热供冷服务考核与结算</div>
      <div class="features">
        <div class="feature"><span class="dot"></span><span>16 处测点档案全程留痕，供回水测点统一纳入考核</span></div>
        <div class="feature"><span class="dot"></span><span>每月三次现场共同测温，Excel / CSV 一键导入</span></div>
        <div class="feature"><span class="dot"></span><span>达标率自动核算，服务费与转供电费结算闭环</span></div>
        <div class="feature"><span class="dot"></span><span>历史档案、审计日志本地留存，随时追溯</span></div>
      </div>
      <div class="footer-note">本平台仅在本机运行，所有数据保存在本地。</div>
    </section>

    <section class="login-panel">
      <div class="login-box">
        <h2>账号登录</h2>
        <p class="hint">请使用分配的本地账号登录以办理业务。本系统由甲方使用：管理员偏系统配置，甲方账号偏业务办理。</p>

        <div v-if="error" class="msg-error">{{ error }}</div>

        <form @submit.prevent="onSubmit">
          <div class="field">
            <label for="username">用户名</label>
            <input id="username" v-model="username" autocomplete="username" placeholder="请输入用户名" autofocus />
          </div>
          <div class="field">
            <label for="password">密码</label>
            <input id="password" v-model="password" type="password" autocomplete="current-password" placeholder="请输入密码" />
          </div>
          <button class="btn-login" type="submit" :disabled="loading">
            {{ loading ? '登录中…' : '登 录' }}
          </button>
        </form>

        <div class="demo-accounts" v-if="showDemo">
          <b>本地默认账号（均属甲方，同一主体，按职责分工使用）：</b><br />
          <code>admin</code> / <code>admin123</code> — 偏系统配置：测点档案、系统配置、审计日志<br />
          <code>party_a</code> / <code>partyA123</code> — 偏业务办理：考核汇总、结算确认与锁定
        </div>
        <p class="demo-hint" v-else>初始账号由管理员在服务端配置；忘记密码请联系系统管理员。</p>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()
const username = ref('')
const password = ref('')
const error = ref('')
const loading = ref(false)
const showDemo = import.meta.env.VITE_SHOW_DEMO_ACCOUNTS === 'true'

async function onSubmit() {
  if (!username.value || !password.value) {
    error.value = '请输入用户名和密码'
    return
  }
  error.value = ''
  loading.value = true
  try {
    await auth.login(username.value, password.value)
    router.push({ name: 'dashboard' })
  } catch (e) {
    error.value = e instanceof Error ? e.message : '登录失败，请重试'
  } finally {
    loading.value = false
  }
}
</script>
