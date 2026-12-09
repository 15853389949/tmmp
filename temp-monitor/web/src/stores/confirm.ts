import { ref } from 'vue'
import { defineStore } from 'pinia'

export interface ConfirmOptions {
  title: string
  message: string
  confirmText?: string
  cancelText?: string
  danger?: boolean
}

/** 统一确认弹窗：Promise 式调用，替代浏览器原生 window.confirm。 */
export const useConfirmStore = defineStore('confirm', () => {
  const visible = ref(false)
  const options = ref<ConfirmOptions>({ title: '', message: '' })
  let resolver: ((value: boolean) => void) | null = null

  function ask(opts: ConfirmOptions): Promise<boolean> {
    // 前一个弹窗未关闭时，先以"取消"结算，避免 Promise 悬挂
    if (resolver) resolver(false)
    options.value = opts
    visible.value = true
    return new Promise((resolve) => {
      resolver = resolve
    })
  }

  function settle(result: boolean) {
    visible.value = false
    const r = resolver
    resolver = null
    if (r) r(result)
  }

  function confirm() {
    settle(true)
  }

  function cancel() {
    settle(false)
  }

  return { visible, options, ask, confirm, cancel }
})
