<script setup lang="ts">
import { formatUserMessage } from '@/utils/user-messages'
import { computed } from 'vue'
import type { FieldKey } from '@/types/item-form'

const props = defineProps<{
  label: string
  /** 字段键，用于生成 id 和 error 关联 */
  fieldKey: FieldKey
  modelValue: string
  error?: string | null
  required?: boolean
  placeholder?: string
  /** 输入框类型 */
  inputType?: 'text' | 'search' | 'number' | 'date'
  /** 辅助说明 */
  hint?: string
  /** 是否多行 */
  multiline?: boolean
  /** 多行输入的初始行数 */
  rows?: number
  /** 最大长度 */
  maxlength?: number
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string]
  submit: []
}>()

const inputId = computed(() => `field-${props.fieldKey}`)
const errorId = computed(() => `error-${props.fieldKey}`)

function onInput(event: Event): void {
  const target = event.target as HTMLInputElement | HTMLTextAreaElement
  emit('update:modelValue', target.value)
}

function onKeydown(event: KeyboardEvent): void {
  if (!event.isComposing && (event.ctrlKey || event.metaKey) && event.key === 'Enter') {
    emit('submit')
  }
}
</script>

<template>
  <div class="field">
    <label class="field-label" :for="inputId">
      {{ label }}
      <span v-if="required" class="required">必填</span>
    </label>
    <component
      :is="multiline ? 'textarea' : 'input'"
      :id="inputId"
      class="field-input"
      :class="{ 'field-input--error': error, 'field-input--name': multiline && fieldKey === 'name' }"
      :type="props.multiline ? undefined : props.inputType || 'text'"
      :inputmode="props.fieldKey === 'price' ? 'decimal' : undefined"
      :value="modelValue"
      :placeholder="placeholder"
      :maxlength="maxlength"
      :aria-invalid="error ? 'true' : 'false'"
      :aria-describedby="error ? errorId : undefined"
      :aria-required="required ? 'true' : undefined"
      @input="onInput"
      @keydown="onKeydown"
      :style="multiline ? 'resize:vertical;min-height:60px;' : ''"
      :rows="multiline ? rows ?? 2 : undefined"
    />
    <div v-if="error" :id="errorId" class="field-error" role="alert" aria-live="polite">
      {{ formatUserMessage(error) }}
    </div>
    <div v-else-if="hint" class="field-hint">{{ hint }}</div>
  </div>
</template>

<style scoped>
.field {
  display: grid;
  gap: 5px;
}

.field-label {
  font-size: 11px;
  font-weight: 550;
  color: var(--color-label);
  display: flex;
  align-items: center;
  gap: 4px;
}

.field-label .required {
  color: var(--color-orange);
  font-size: 10px;
}

.field-input {
  width: 100%;
  padding: 9px 10px;
  border: 1px solid var(--color-line);
  border-radius: 7px;
  background: var(--color-bg);
  font-size: 13px;
  color: var(--color-label);
  box-shadow: 0 1px 2px var(--color-shadow) inset;
  transition: border-color 0.15s;
}

.field-input:focus {
  border-color: var(--color-blue);
  outline: none;
  box-shadow: 0 0 0 1px var(--color-blue);
}

.field-input--name {
  field-sizing: content;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.field-input--error {
  border-color: var(--color-orange);
}

.field-error {
  font-size: 10px;
  color: var(--color-orange);
  margin-top: 2px;
  line-height: 1.5;
}

.field-hint {
  font-size: 10px;
  color: var(--color-secondary);
  margin-top: 2px;
  line-height: 1.4;
}

/* 手机输入字号 ≥16px */
@media (max-width: 690px) {
  .field-input {
    font-size: 16px;
  }
}
</style>
