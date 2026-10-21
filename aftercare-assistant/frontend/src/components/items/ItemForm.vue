<script setup lang="ts">
import { formatUserMessage } from '@/utils/user-messages'
import { computed } from 'vue'
import ItemFormField from './ItemFormField.vue'
import type { ItemFormApi } from '@/composables/useItemForm'
import { CATEGORY_OPTIONS } from '@/types/item-form'
import type { CategoryOption } from '@/types/item-form'

const props = defineProps<{
  form: ItemFormApi
  submitting: boolean
}>()

const emit = defineEmits<{
  submit: []
  cancel: []
}>()

const categoryOptions = CATEGORY_OPTIONS

const legacyCategory = computed<string | null>(() => {
  const orig = props.form.originalCategory()
  if (!orig) return null
  if (CATEGORY_OPTIONS.includes(orig as CategoryOption)) return null
  return orig
})

function onSubmit(): void {
  if (props.submitting) return
  emit('submit')
}

function onFieldKeydown(event: KeyboardEvent): void {
  if (!event.isComposing && event.key === 'Enter' && !event.shiftKey && event.target instanceof HTMLInputElement) {
    event.preventDefault()
    onSubmit()
  }
}

function onCategoryChange(event: Event): void {
  const target = event.target as HTMLSelectElement
  props.form.updateField('category', target.value)
}
</script>

<template>
  <form class="item-form" @submit.prevent="onSubmit" novalidate>
    <fieldset :disabled="submitting" class="fieldset">
      <ItemFormField
        label="物品名称"
        fieldKey="name"
        :model-value="form.draft.name"
        :error="form.errors.name"
        required
        placeholder="如：降噪耳机、半自动咖啡机"
        multiline
        :rows="3"
        :maxlength="60"
        @update:model-value="form.updateField('name', $event)"
        @submit="onSubmit"
        @keydown="onFieldKeydown"
      />

      <div class="field-row">
        <ItemFormField
          label="型号"
          fieldKey="model"
          :model-value="form.draft.model"
          :error="form.errors.model"
          placeholder="如：无线头戴式 · 深空灰"
          :maxlength="60"
          @update:model-value="form.updateField('model', $event)"
          @keydown="onFieldKeydown"
        />
        <div class="field">
          <label class="field-label" for="select-category">分类</label>
          <select
            id="select-category"
            class="field-select"
            :value="form.draft.category"
            :aria-invalid="!!form.errors.category"
            :aria-describedby="form.errors.category ? 'error-category' : undefined"
            @change="onCategoryChange"
          >
            <option value="" disabled>选择分类</option>
            <option v-if="legacyCategory" :value="legacyCategory">{{ legacyCategory }}</option>
            <option v-for="opt in categoryOptions" :key="opt" :value="opt">
              {{ opt }}
            </option>
          </select>
          <div v-if="form.errors.category" id="error-category" class="field-error" role="alert" aria-live="polite">
            {{ formatUserMessage(form.errors.category) }}
          </div>
        </div>
      </div>

      <div class="field-row">
        <ItemFormField
          label="商家"
          fieldKey="merchant"
          :model-value="form.draft.merchant"
          :error="form.errors.merchant"
          placeholder="如：青禾数码店"
          :maxlength="60"
          @update:model-value="form.updateField('merchant', $event)"
          @keydown="onFieldKeydown"
        />
        <ItemFormField
          label="实付金额（元）"
          fieldKey="price"
          :model-value="form.draft.price"
          :error="form.errors.price"
          inputType="text"
          placeholder="空白表示未知"
          hint="允许 0，最多两位小数"
          :maxlength="12"
          @update:model-value="form.updateField('price', $event)"
          @keydown="onFieldKeydown"
        />
      </div>

      <ItemFormField
        label="购买日期"
        fieldKey="date"
        :model-value="form.draft.date"
        :error="form.errors.date"
        inputType="date"
        placeholder="空白表示未知"
        hint="空白表示未知；禁止未来日期"
        @update:model-value="form.updateField('date', $event)"
        @keydown="onFieldKeydown"
      />

      <ItemFormField
        label="商家承诺"
        fieldKey="quote"
        :model-value="form.draft.quote"
        :error="form.errors.quote"
        placeholder="如：本店提供 12 个月保修，请保留购买凭证。"
        :multiline="true"
        :maxlength="500"
        @update:model-value="form.updateField('quote', $event)"
        @submit="onSubmit"
        @keydown="onFieldKeydown"
      />
    </fieldset>
  </form>
</template>

<style scoped>
.item-form {
  display: grid;
  gap: 14px;
}

.fieldset {
  min-width: 0;
  border: 0;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 14px;
}

.field-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}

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

.field-select {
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

.field-select:focus {
  border-color: var(--color-blue);
  outline: none;
  box-shadow: 0 0 0 1px var(--color-blue);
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
}

@media (max-width: 690px) {
  .field-select {
    font-size: 16px;
  }
}

@media (max-width: 390px) {
  .field-row {
    grid-template-columns: 1fr;
  }
}
</style>
