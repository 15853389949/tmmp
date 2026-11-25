<template>
  <div class="toast-host" aria-live="polite">
    <div
      v-for="t in toast.items"
      :key="t.id"
      class="toast-item"
      :class="t.type"
      @click="toast.dismiss(t.id)"
    >
      <span class="toast-dot"></span>
      <span>{{ t.text }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useToastStore } from '@/stores/toast'

const toast = useToastStore()
</script>

<style scoped>
.toast-host {
  position: fixed;
  top: 78px;
  right: 24px;
  z-index: 100;
  display: flex;
  flex-direction: column;
  gap: 8px;
  pointer-events: none;
}
.toast-item {
  min-width: 220px;
  max-width: 420px;
  padding: 12px 16px;
  background: var(--card);
  border-radius: 9px;
  border-left: 4px solid var(--success);
  box-shadow: 0 10px 30px rgba(15, 23, 42, 0.18);
  font-size: 13px;
  font-weight: 500;
  display: flex;
  gap: 10px;
  align-items: flex-start;
  cursor: pointer;
  pointer-events: auto;
  animation: toast-in 0.18s ease-out;
}
.toast-item.err { border-left-color: var(--danger); }
.toast-dot {
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--success);
  margin-top: 5px;
}
.toast-item.err .toast-dot { background: var(--danger); }
@keyframes toast-in {
  from { opacity: 0; transform: translateX(12px); }
  to { opacity: 1; transform: translateX(0); }
}
@media (prefers-reduced-motion: reduce) {
  .toast-item { animation: none; }
}
</style>
