<template>
  <Teleport to="body">
    <div
      v-if="confirmStore.visible"
      class="confirm-backdrop"
      @click.self="confirmStore.cancel()"
    >
      <div
        class="confirm-box"
        :class="{ danger: confirmStore.options.danger }"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        aria-describedby="confirm-message"
      >
        <div class="confirm-mark" aria-hidden="true">!</div>
        <h2 id="confirm-title" class="confirm-title">{{ confirmStore.options.title }}</h2>
        <p id="confirm-message" class="confirm-message">{{ confirmStore.options.message }}</p>
        <div class="confirm-actions">
          <button ref="cancelBtn" class="btn" @click="confirmStore.cancel()">
            {{ confirmStore.options.cancelText || '取消' }}
          </button>
          <button
            class="btn"
            :class="confirmStore.options.danger ? 'danger-solid' : 'primary'"
            @click="confirmStore.confirm()"
          >
            {{ confirmStore.options.confirmText || '确认' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useConfirmStore } from '@/stores/confirm'

const confirmStore = useConfirmStore()
const cancelBtn = ref<HTMLButtonElement | null>(null)
let lastFocused: HTMLElement | null = null

function onKeydown(e: KeyboardEvent) {
  if (!confirmStore.visible) return
  if (e.key === 'Escape') {
    e.preventDefault()
    confirmStore.cancel()
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onUnmounted(() => window.removeEventListener('keydown', onKeydown))

watch(
  () => confirmStore.visible,
  async (visible) => {
    if (visible) {
      lastFocused = document.activeElement as HTMLElement
      await nextTick()
      cancelBtn.value?.focus()
    } else if (lastFocused) {
      lastFocused.focus()
      lastFocused = null
    }
  },
)
</script>

<style scoped>
.confirm-backdrop {
  position: fixed;
  inset: 0;
  z-index: 200;
  display: grid;
  place-items: center;
  padding: 20px;
  background: rgba(28, 25, 23, 0.44);
  animation: fade-in .15s ease-out;
}
.confirm-box {
  width: 100%;
  max-width: 420px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: var(--border-radius-lg, 12px);
  padding: 24px 26px 22px;
  box-shadow: var(--shadow-toast);
  animation: rise-in .18s ease-out;
}
.confirm-mark {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-family: var(--font-num);
  font-weight: var(--fw-bold);
  font-size: var(--fs-lg);
  background: var(--primary-light);
  color: var(--primary-dark);
  margin-bottom: 14px;
}
.confirm-box.danger .confirm-mark { background: var(--danger-light); color: var(--danger); }
.confirm-title { font-size: var(--fs-lg); margin: 0 0 8px; font-weight: var(--fw-semi); color: var(--ink); }
.confirm-message { font-size: var(--fs-sm); line-height: 1.7; color: var(--ink-2); margin: 0 0 22px; }
.confirm-actions { display: flex; justify-content: flex-end; gap: 10px; }
.btn.danger-solid { background: var(--danger); border-color: var(--danger); color: var(--white); }
.btn.danger-solid:hover { filter: brightness(.94); }
@keyframes fade-in { from { opacity: 0; } to { opacity: 1; } }
@keyframes rise-in { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: translateY(0); } }
@media (prefers-reduced-motion: reduce) {
  .confirm-backdrop, .confirm-box { animation: none; }
}
</style>
