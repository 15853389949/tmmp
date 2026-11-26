<template>
  <div class="action-toolbar">
    <button
      v-for="action in actions"
      :key="action.key"
      class="btn"
      :class="action.variant"
      :disabled="action.disabled"
      @click="emit('action', action.key)"
    >
      {{ action.label }}
    </button>
    <span class="toolbar-hint">{{ hint }}</span>
  </div>
</template>

<script setup lang="ts">
import type { ToolbarAction } from './action-toolbar'

withDefaults(
  defineProps<{
    actions: ToolbarAction[]
    hint?: string
  }>(),
  { hint: '点击表格行选中后再操作' },
)

const emit = defineEmits<{ action: [key: string] }>()
</script>

<style scoped>
.action-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 10px 0 14px;
}
.toolbar-hint {
  margin-left: auto;
  font-size: 12px;
  color: var(--ink-3);
}
</style>
