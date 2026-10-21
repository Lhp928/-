<script setup lang="ts">
import type { ItemFilter } from '@/types/item'

defineProps<{
  modelValue: ItemFilter
  counts?: Record<ItemFilter, number> | null
}>()

const emit = defineEmits<{
  'update:modelValue': [value: ItemFilter]
}>()

const options: ReadonlyArray<{ value: ItemFilter; label: string }> = [
  { value: 'all', label: '全部' },
  { value: 'pending', label: '待补充' },
  { value: 'confirmed', label: '已核对' },
]

function select(value: ItemFilter): void {
  emit('update:modelValue', value)
}
</script>

<template>
  <div class="segment" role="group" aria-label="按核对状态筛选">
    <button
      v-for="option in options"
      :key="option.value"
      type="button"
      :aria-pressed="modelValue === option.value"
      :title="counts ? `${option.label}（${counts[option.value] ?? 0}）` : option.label"
      @click="select(option.value)"
    >
      {{ option.label }}
    </button>
  </div>
</template>

<style scoped>
.segment {
  position: relative;
  display: flex;
  gap: 2px;
  padding: 3px;
  background: var(--color-fill);
  border-radius: 8px;
}

.segment button {
  width: 70px;
  min-height: 44px;
  padding: 8px 2px;
  font-size: 11px;
  color: var(--color-secondary);
  white-space: nowrap;
  border-radius: 5px;
}

.segment button[aria-pressed='true'] {
  color: var(--color-label);
  font-weight: 500;
  background: var(--color-bg);
  box-shadow: 0 1px 3px var(--color-shadow);
}
</style>