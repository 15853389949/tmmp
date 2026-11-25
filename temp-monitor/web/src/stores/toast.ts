import { ref } from 'vue'
import { defineStore } from 'pinia'

export interface ToastItem {
  id: number
  type: 'ok' | 'err'
  text: string
}

export const useToastStore = defineStore('toast', () => {
  const items = ref<ToastItem[]>([])
  let seq = 0

  function push(text: string, type: 'ok' | 'err' = 'ok', duration = 3200) {
    const id = ++seq
    items.value.push({ id, type, text })
    window.setTimeout(() => dismiss(id), duration)
  }

  function success(text: string) {
    push(text, 'ok')
  }

  function error(text: string) {
    push(text, 'err')
  }

  function dismiss(id: number) {
    items.value = items.value.filter((t) => t.id !== id)
  }

  return { items, push, success, error, dismiss }
})
