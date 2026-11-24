import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios'

const http = axios.create({
  baseURL: '/api/v1',
  timeout: 30000,
})

const TOKEN_KEY = 'tm_token'
const USER_KEY = 'tm_user'

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY) || '',
  set: (token: string, user: unknown) => {
    localStorage.setItem(TOKEN_KEY, token)
    localStorage.setItem(USER_KEY, JSON.stringify(user))
  },
  clear: () => {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USER_KEY)
  },
  user: () => {
    try {
      return JSON.parse(localStorage.getItem(USER_KEY) || 'null')
    } catch {
      return null
    }
  },
}

http.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = tokenStore.get()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

http.interceptors.response.use(
  (response) => response,
  (error: AxiosError<{ detail?: string }>) => {
    if (error.response?.status === 401) {
      tokenStore.clear()
      if (location.hash !== '#/login') location.hash = '#/login'
    }
    const detail = error.response?.data?.detail
    const message = typeof detail === 'string' ? detail : error.message
    return Promise.reject(new Error(message || '请求失败'))
  },
)

export default http
