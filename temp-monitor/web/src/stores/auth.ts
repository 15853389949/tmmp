import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { authApi } from '@/api'
import { tokenStore } from '@/api/http'

export interface CurrentUser {
  username: string
  role: string
  real_name: string
}

export const useAuthStore = defineStore('auth', () => {
  const user = ref<CurrentUser | null>(tokenStore.user() as CurrentUser | null)
  const token = ref<string>(tokenStore.get())
  const isLoggedIn = computed(() => !!token.value && !!user.value)
  const role = computed(() => user.value?.role || '')
  const displayName = computed(() => user.value?.real_name || user.value?.username || '')

  async function login(username: string, password: string) {
    const { data } = await authApi.login(username, password)
    token.value = data.access_token
    user.value = {
      username: data.username,
      role: data.role,
      real_name: data.real_name,
    }
    tokenStore.set(data.access_token, user.value)
  }

  function logout() {
    token.value = ''
    user.value = null
    tokenStore.clear()
  }

  const can = (...roles: string[]) => roles.includes(role.value)
  const isAdmin = computed(() => role.value === 'admin')
  const isPartyA = computed(() => role.value === 'party_a')
  const isPartyB = computed(() => role.value === 'party_b')

  return { user, token, isLoggedIn, role, displayName, login, logout, can, isAdmin, isPartyA, isPartyB }
})
