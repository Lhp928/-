// 物品表单：草稿、校验、提交状态
//
// 支持 create / edit 两种模式：
// - create：空草稿，校验使用 validateDraft，提交返回 NewItemInput
// - edit：从 Item 回填草稿，校验使用 validateDraftForEdit（允许旧分类），
//   提交返回 ItemChanges（仅包含实际变化的字段）
//
// 草稿不进入 Pinia；字段错误仅保留在表单层。
// 与初始快照比较判断 dirty；保存后标记已保存，防止重复提交。

import { reactive, readonly, ref } from 'vue'
import type { ItemDraft, FieldErrors, NewItemInput, ItemChanges } from '@/types/item-form'
import type { Item } from '@/types/item'
import { emptyDraft, validateDraft, validateDraftForEdit, itemToDraft, diffDraftToChanges } from '@/utils/validate'

export type SubmitStatus = 'idle' | 'validating' | 'submitting' | 'error' | 'saved'
export type FormMode = 'create' | 'edit'

export type ItemFormApi = {
  draft: Readonly<ItemDraft>
  errors: Readonly<FieldErrors>
  isDirty: () => boolean
  submitStatus: () => SubmitStatus
  submitError: () => string | null
  updateField: (key: keyof ItemDraft, value: string) => void
  reset: (initial?: ItemDraft) => void
  resetForEdit: (item: Item) => void
  validate: () => { ok: boolean; normalized: NewItemInput | null }
  setSubmitting: () => void
  setSaved: () => void
  setSubmitError: (msg: string) => void
  setFieldErrors: (errors: FieldErrors) => void
  resetSubmit: () => void
  mode: () => FormMode
  editItemId: () => string | null
  originalCategory: () => string
  getEditChanges: () => ItemChanges | null
}

export function useItemForm(): ItemFormApi {
  const _draft = reactive<ItemDraft>(emptyDraft())
  const _errors = reactive<FieldErrors>({})
  const _initial = reactive<ItemDraft>(emptyDraft())
  const _submitStatus = ref<SubmitStatus>('idle')
  const _submitError = ref<string | null>(null)
  const _mode = ref<FormMode>('create')
  const _editItemId = ref<string | null>(null)
  const _originalCategory = ref<string>('')
  const _originalItem = ref<Item | null>(null)

  function isDirtyFn(): boolean {
    const keys: (keyof ItemDraft)[] = ['name', 'model', 'category', 'merchant', 'price', 'date', 'quote']
    return keys.some((key) => _draft[key].trim() !== _initial[key].trim())
  }

  function updateField(key: keyof ItemDraft, value: string): void {
    _draft[key] = value
    const errKey = key as keyof FieldErrors
    if (_errors[errKey]) {
      delete _errors[errKey]
    }
  }

  function clearErrors(): void {
    const keys = Object.keys(_errors) as (keyof FieldErrors)[]
    for (const k of keys) delete _errors[k]
  }

  function clearEditState(): void {
    _mode.value = 'create'
    _editItemId.value = null
    _originalCategory.value = ''
    _originalItem.value = null
  }

  function reset(initial?: ItemDraft): void {
    clearEditState()
    const source = initial ?? emptyDraft()
    const allKeys: Array<keyof ItemDraft> = ['name', 'model', 'category', 'merchant', 'price', 'date', 'quote']
    for (const key of allKeys) {
      _draft[key] = source[key]
      _initial[key] = source[key]
    }
    clearErrors()
    _submitStatus.value = 'idle'
    _submitError.value = null
  }

  function resetForEdit(item: Item): void {
    _mode.value = 'edit'
    _editItemId.value = item.id
    _originalCategory.value = item.category
    _originalItem.value = item
    const draft = itemToDraft(item)
    const allKeys: Array<keyof ItemDraft> = ['name', 'model', 'category', 'merchant', 'price', 'date', 'quote']
    for (const key of allKeys) {
      _draft[key] = draft[key]
      _initial[key] = draft[key]
    }
    clearErrors()
    _submitStatus.value = 'idle'
    _submitError.value = null
  }

  function validate(): { ok: boolean; normalized: NewItemInput | null } {
    clearErrors()
    if (_mode.value === 'edit') {
      const result = validateDraftForEdit(_draft, _originalCategory.value)
      if (!result.ok) {
        Object.assign(_errors, result.errors)
        return { ok: false, normalized: null }
      }
      return { ok: true, normalized: null }
    }
    const result = validateDraft(_draft)
    if (!result.ok) {
      Object.assign(_errors, result.errors)
      return { ok: false, normalized: null }
    }
    return { ok: true, normalized: result.normalized }
  }

  function setSubmitting(): void {
    _submitStatus.value = 'submitting'
    _submitError.value = null
  }

  function setSaved(): void {
    _submitStatus.value = 'saved'
    _submitError.value = null
  }

  function setSubmitError(msg: string): void {
    _submitStatus.value = 'error'
    _submitError.value = msg
  }

  function setFieldErrors(errors: FieldErrors): void {
    clearErrors()
    Object.assign(_errors, errors)
    _submitStatus.value = 'error'
  }

  function resetSubmit(): void {
    _submitStatus.value = 'idle'
    _submitError.value = null
  }

  function getEditChanges(): ItemChanges | null {
    if (_mode.value !== 'edit' || !_originalItem.value) return null
    return diffDraftToChanges(_draft, _originalItem.value)
  }

  return {
    draft: readonly(_draft),
    errors: readonly(_errors),
    isDirty: isDirtyFn,
    submitStatus: () => _submitStatus.value,
    submitError: () => _submitError.value,
    updateField,
    reset,
    resetForEdit,
    validate,
    setSubmitting,
    setSaved,
    setSubmitError,
    setFieldErrors,
    resetSubmit,
    mode: () => _mode.value,
    editItemId: () => _editItemId.value,
    originalCategory: () => _originalCategory.value,
    getEditChanges,
  }
}