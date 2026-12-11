import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'
import { tokenStore } from '@/api/http'
import AppLayout from '@/components/AppLayout.vue'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { title: '登录', public: true },
  },
  {
    path: '/',
    component: AppLayout,
    redirect: '/dashboard',
    children: [
      { path: 'dashboard', name: 'dashboard', component: () => import('@/views/DashboardView.vue'), meta: { title: '工作台' } },
      { path: 'points', name: 'points', component: () => import('@/views/PointsView.vue'), meta: { title: '测点档案' } },
      { path: 'readings', name: 'readings', component: () => import('@/views/ReadingsView.vue'), meta: { title: '测温录入' } },
      { path: 'assessments', name: 'assessments', component: () => import('@/views/AssessmentsView.vue'), meta: { title: '月度考核' } },
      { path: 'settlements', name: 'settlements', component: () => import('@/views/SettlementsView.vue'), meta: { title: '结算管理' } },
      { path: 'monitoring', name: 'monitoring', component: () => import('@/views/MonitoringView.vue'), meta: { title: '平台监测' } },
      { path: 'reports', name: 'reports', component: () => import('@/views/ReportsView.vue'), meta: { title: '历史报表' } },
      { path: 'attachments', name: 'attachments', component: () => import('@/views/AttachmentsView.vue'), meta: { title: '附件管理' } },
      { path: 'system-config', name: 'system-config', component: () => import('@/views/SystemConfigView.vue'), meta: { title: '系统参数' } },
    ],
  },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

router.beforeEach((to, _from, next) => {
  document.title = `${(to.meta.title as string) || ''} - 温度监测管理平台`
  if (!to.meta.public && !tokenStore.get()) {
    next({ name: 'login' })
    return
  }
  if (to.name === 'login' && tokenStore.get()) {
    next({ name: 'dashboard' })
    return
  }
  next()
})

export default router
