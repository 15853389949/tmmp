<template>
  <div class="layout" :class="{ 'sidebar-collapsed': collapsed }">
    <aside class="sidebar">
      <div class="brand">
        <span class="logo">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M14 14.76V3.5a2.5 2.5 0 0 0-5 0v11.26a4.5 4.5 0 1 0 5 0z" />
          </svg>
        </span>
        <span>温度监测管理平台</span>
      </div>
      <nav>
        <div class="nav-group">业务办理</div>
        <RouterLink to="/dashboard" class="nav-item" active-class="active" :title="collapsed ? '工作台' : ''">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/></svg>
          <span>工作台</span>
        </RouterLink>
        <RouterLink to="/points" class="nav-item" active-class="active" :title="collapsed ? '测点档案' : ''">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 21s-7-6.3-7-11a7 7 0 0 1 14 0c0 4.7-7 11-7 11z"/><circle cx="12" cy="10" r="2.5"/></svg>
          <span>测点档案</span>
        </RouterLink>
        <RouterLink to="/readings" class="nav-item" active-class="active" :title="collapsed ? '测温录入' : ''">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 14.76V3.5a2.5 2.5 0 0 0-5 0v11.26a4.5 4.5 0 1 0 5 0z"/></svg>
          <span>测温录入</span>
        </RouterLink>
        <RouterLink to="/assessments" class="nav-item" active-class="active" :title="collapsed ? '月度考核' : ''">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>
          <span>月度考核</span>
        </RouterLink>
        <RouterLink to="/settlements" class="nav-item" active-class="active" :title="collapsed ? '结算管理' : ''">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20"/></svg>
          <span>结算管理</span>
        </RouterLink>
        <RouterLink to="/monitoring" class="nav-item" active-class="active" :title="collapsed ? '平台监测' : ''">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 17l6-6 4 4 8-8"/><path d="M21 7v6h-6"/></svg>
          <span>平台监测</span>
        </RouterLink>
        <div class="nav-group">档案与留痕</div>
        <RouterLink to="/reports" class="nav-item" active-class="active" :title="collapsed ? '历史报表' : ''">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 3v18h18"/><path d="M7 16l4-4 3 3 5-6"/></svg>
          <span>历史报表</span>
        </RouterLink>
        <RouterLink to="/attachments" class="nav-item" active-class="active" :title="collapsed ? '附件管理' : ''">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15.5V5a2 2 0 0 0-2-2h-9l-2 3H5a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2z"/></svg>
          <span>附件管理</span>
        </RouterLink>
        <RouterLink v-if="auth.isAdmin" to="/system-config" class="nav-item" active-class="active" :title="collapsed ? '系统参数' : ''">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.88l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.88-.34 1.7 1.7 0 0 0-1.03 1.56V21a2 2 0 0 1-4 0v-.07A2 2 0 0 0 8.97 19a1.7 1.7 0 0 0-1.88.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.7 1.7 0 0 0 4.6 15a1.7 1.7 0 0 0-1.56-1H3a2 2 0 0 1 0-4h.07A1.7 1.7 0 0 0 4.8 8.94a1.7 1.7 0 0 0-.34-1.88l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.7 1.7 0 0 0 9.17 4.6h.06A1.7 1.7 0 0 0 10.8 3.04V3a2 2 0 0 1 4 0v.07a1.7 1.7 0 0 0 1.03 1.56 1.7 1.7 0 0 0 1.88-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.7 1.7 0 0 0 20.7 9.1v.06A1.7 1.7 0 0 0 22.26 10.8H23a2 2 0 0 1 0 4h-.07a1.7 1.7 0 0 0-1.53 1.2z"/></svg>
          <span>系统参数</span>
        </RouterLink>
      </nav>
      <div class="side-foot">
        <span>本地运行 · 数据留存于本机</span>
        <button class="side-toggle" type="button" :aria-expanded="!collapsed" :title="collapsed ? '展开左侧栏' : '收起左侧栏'" @click="toggleSidebar">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
            <rect x="3" y="4" width="18" height="16" rx="2" />
            <path :d="collapsed ? 'M9 4v16' : 'M10 4v16'" />
          </svg>
          <span>{{ collapsed ? '展开' : '收起侧栏' }}</span>
        </button>
      </div>
    </aside>

    <div class="main">
      <header class="topbar">
        <div class="topbar-left">
          <button
            class="sidebar-toggle"
            type="button"
            :aria-expanded="!collapsed"
            :title="collapsed ? '展开左侧栏' : '收起左侧栏'"
            @click="toggleSidebar"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
              <rect x="3" y="4" width="18" height="16" rx="2" />
              <path :d="collapsed ? 'M9 4v16' : 'M10 4v16'" />
            </svg>
          </button>
          <div class="crumb">{{ currentTitle }}</div>
        </div>
        <div class="right">
          <span class="role-tag">{{ roleLabel }}</span>
          <span class="user">您好，<b>{{ auth.displayName }}</b></span>
          <button class="logout" @click="onLogout">退出登录</button>
        </div>
      </header>
      <main class="content"><RouterView /></main>
    </div>
    <ToastHost />
    <ConfirmDialog />
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter, RouterLink, RouterView } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import ToastHost from '@/components/ToastHost.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const STORAGE_KEY = 'tm_sidebar_collapsed'
const savedState = localStorage.getItem(STORAGE_KEY)
const collapsed = ref(savedState === null ? window.innerWidth <= 900 : savedState === '1')

watch(collapsed, (value) => localStorage.setItem(STORAGE_KEY, value ? '1' : '0'))

function toggleSidebar() {
  collapsed.value = !collapsed.value
}

const currentTitle = computed(() => (route.meta.title as string) || '温度监测管理平台')
const roleLabel = computed(() => {
  const map: Record<string, string> = { admin: '管理员（系统配置）', party_a: '甲方（业务办理）' }
  return map[auth.role] || auth.role || '用户'
})

function onLogout() {
  auth.logout()
  router.push({ name: 'login' })
}
</script>
