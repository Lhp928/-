// 核对表单 composable：9 字段草稿、候选采用、校验、确认请求构造
//
// 草稿从当前 Item 初始化，不因轮询返回而覆盖用户输入。
// 默认由用户点击采用；新导入可自动填入未被用户修改的字段。
// value=null 表示未提取到，不默认清空已有资料。
// 金额 0 合法，不能当作空值。
// deadline 可以是过去或未来的有效日期，不套用购买日期禁止未来的规则。
// usedSuggestionFields 仅包含已采用且最终值仍与有据候选一致的字段。

import { reactive, readonly } from 'vue'
import type {
  VerifyDraft,
  VerifyFieldKey,
  VerifyFieldErrors,
  CandidateFieldName,
  AdoptedFields,
  ExtractionFields,
  ConfirmFields,
} from '@/types/extraction'
import type { Item } from '@/types/item'
import type { CategoryOption } from '@/types/item-form'

import {
  validateName,
  validateModel,
  validateCategory,
  validateMerchant,
  validateQuote,
  validateAndNormalizePrice,
} from '@/utils/validate'
import { confirmationFieldError, verificationDateError } from '@/utils/verification'
import { centsToDraftPrice } from '@/utils/format'

const MAX_DURATION = 120
const CANDIDATE_DRAFT_KEYS: Record<CandidateFieldName, VerifyFieldKey> = {
  name: 'name', model: 'model', category: 'category', merchant: 'merchant',
  priceInCents: 'price', purchaseDate: 'date', quote: 'quote', duration: 'duration', deadline: 'deadline',
}

function emptyVerifyDraft(): VerifyDraft {
  return {
    name: '',
    model: '',
    category: '',
    merchant: '',
    price: '',
    date: '',
    quote: '',
    duration: '',
    deadline: '',
  }
}

function itemToVerifyDraft(item: Item): VerifyDraft {
  return {
    name: item.name,
    model: item.model,
    category: item.category,
    merchant: item.merchant,
    price: centsToDraftPrice(item.priceInCents),
    date: item.purchaseDate ?? '',
    quote: item.quote,
    duration: item.duration,
    deadline: item.deadline ?? '',
  }
}

function validateDeadline(raw: string): string | null {
  return verificationDateError(raw.trim() || null)
}

function purchaseDateResult(raw: string): { iso: string | null; error: string | null } {
  const iso = raw.trim() || null
  return { iso, error: verificationDateError(iso, true) }
}

function validateDuration(raw: string): string | null {
  if (raw.trim().length > MAX_DURATION) return `保修时长不超过 ${MAX_DURATION} 个字符`
  return null
}

function candidateValueToDraftValue(
  fieldName: CandidateFieldName,
  candidateValue: string | number | null,
): string {
  if (candidateValue === null) return ''
  if (fieldName === 'priceInCents') {
    return centsToDraftPrice(candidateValue as number)
  }
  return String(candidateValue)
}

function draftValueToFieldName(key: VerifyFieldKey): CandidateFieldName | null {
  const map: Partial<Record<VerifyFieldKey, CandidateFieldName>> = {
    name: 'name',
    model: 'model',
    category: 'category',
    merchant: 'merchant',
    price: 'priceInCents',
    date: 'purchaseDate',
    quote: 'quote',
    duration: 'duration',
    deadline: 'deadline',
  }
  return map[key] ?? null
}

function draftValueMatchesCandidate(
  key: VerifyFieldKey,
  draft: VerifyDraft,
  candidateValue: string | number | null,
): boolean {
  if (candidateValue === null) return false
  switch (key) {
    case 'name':
    case 'model':
    case 'category':
    case 'merchant':
    case 'quote':
    case 'duration':
      return draft[key].trim() === String(candidateValue)
    case 'price': {
      const result = validateAndNormalizePrice(draft.price)
      return result.cents === candidateValue
    }
    case 'date': {
      const result = purchaseDateResult(draft.date)
      return result.iso === candidateValue
    }
    case 'deadline':
      return (draft.deadline.trim() || null) === candidateValue
    default:
      return false
  }
}

export type VerifyFormApi = {
  draft: Readonly<VerifyDraft>
  errors: Readonly<VerifyFieldErrors>
  adopted: Readonly<AdoptedFields>
  isDirty: () => boolean
  updateField: (key: VerifyFieldKey, value: string) => void
  adoptField: (fieldName: CandidateFieldName, candidateValue: string | number | null) => void
  adoptAll: (fields: ExtractionFields) => void
  adoptUntouched: (fields: ExtractionFields) => void
  clearAdoption: (fieldName: CandidateFieldName) => void
  reset: (item: Item, options?: { clearName?: boolean }) => void
  resetToManual: () => void
  validate: () => boolean
  setFieldErrors: (errors: VerifyFieldErrors) => void
  clearErrors: () => void
  getConfirmFields: () => ConfirmFields | null
  getUsedSuggestionFields: (candidateFields: ExtractionFields | null) => CandidateFieldName[]
}

export function useVerifyForm(): VerifyFormApi {
  const _draft = reactive<VerifyDraft>(emptyVerifyDraft())
  const _errors = reactive<VerifyFieldErrors>({})
  const _initial = reactive<VerifyDraft>(emptyVerifyDraft())
  const _adopted = reactive<AdoptedFields>({})
  const _adoptedValues: Partial<Record<CandidateFieldName, string | number>> = {}
  // 保留“用户曾经改过”，即使又改回空白或初始值，也不能被晚到的识别结果覆盖。
  const _touched = new Set<VerifyFieldKey>()

  const allKeys: VerifyFieldKey[] = [
    'name', 'model', 'category', 'merchant', 'price', 'date', 'quote', 'duration', 'deadline',
  ]

  function isDirtyFn(): boolean {
    return allKeys.some((key) => _draft[key].trim() !== _initial[key].trim()) || Object.keys(_adopted).length > 0
  }

  function updateField(key: VerifyFieldKey, value: string): void {
    _touched.add(key)
    _draft[key] = value
    if (_errors[key]) delete _errors[key]
    const candidateName = draftValueToFieldName(key)
    if (candidateName && _adopted[candidateName]) {
      clearAdoption(candidateName)
    }
  }

  function applyCandidate(fieldName: CandidateFieldName, candidateValue: string | number | null, userAction: boolean): void {
    if (candidateValue === null || confirmationFieldError(fieldName, candidateValue)) return
    const key = CANDIDATE_DRAFT_KEYS[fieldName]
    if (userAction) _touched.add(key)
    _draft[key] = candidateValueToDraftValue(fieldName, candidateValue)
    _adopted[fieldName] = true
    _adoptedValues[fieldName] = candidateValue
    if (_errors[key]) delete _errors[key]
  }

  function adoptField(fieldName: CandidateFieldName, candidateValue: string | number | null): void {
    applyCandidate(fieldName, candidateValue, true)
  }

  function adoptAll(fields: ExtractionFields): void {
    for (const fieldName of Object.keys(fields) as CandidateFieldName[]) {
      const candidate = fields[fieldName]
      if (candidate.value !== null) {
        adoptField(fieldName, candidate.value)
      }
    }
  }

  function adoptUntouched(fields: ExtractionFields): void {
    for (const fieldName of Object.keys(fields) as CandidateFieldName[]) {
      const candidate = fields[fieldName]
      if (!_touched.has(CANDIDATE_DRAFT_KEYS[fieldName]) && candidate.evidence.length > 0) {
        applyCandidate(fieldName, candidate.value, false)
      }
    }
  }

  function clearAdoption(fieldName: CandidateFieldName): void {
    delete _adopted[fieldName]
    delete _adoptedValues[fieldName]
  }

  function reset(item: Item, options: { clearName?: boolean } = {}): void {
    const draft = itemToVerifyDraft(item)
    if (options.clearName) draft.name = ''
    _touched.clear()
    for (const key of allKeys) {
      _draft[key] = draft[key]
      _initial[key] = draft[key]
    }
    for (const k of Object.keys(_errors) as VerifyFieldKey[]) delete _errors[k]
    for (const k of Object.keys(_adopted) as CandidateFieldName[]) clearAdoption(k)
  }

  function resetToManual(): void {
    for (const k of Object.keys(_adopted) as CandidateFieldName[]) clearAdoption(k)
  }

  function clearErrors(): void {
    for (const k of Object.keys(_errors) as VerifyFieldKey[]) delete _errors[k]
  }

  function setFieldErrors(errors: VerifyFieldErrors): void {
    clearErrors()
    Object.assign(_errors, errors)
  }

  function validate(): boolean {
    clearErrors()

    const nameErr = validateName(_draft.name)
    if (nameErr) _errors.name = nameErr

    const modelErr = validateModel(_draft.model)
    if (modelErr) _errors.model = modelErr

    const catErr = validateCategory(_draft.category)
    if (catErr) _errors.category = catErr

    const merchantErr = validateMerchant(_draft.merchant)
    if (merchantErr) _errors.merchant = merchantErr

    const priceResult = validateAndNormalizePrice(_draft.price)
    if (priceResult.error) _errors.price = priceResult.error

    const dateResult = purchaseDateResult(_draft.date)
    if (dateResult.error) _errors.date = dateResult.error

    const quoteErr = validateQuote(_draft.quote)
    if (quoteErr) _errors.quote = quoteErr

    const durationErr = validateDuration(_draft.duration)
    if (durationErr) _errors.duration = durationErr

    const deadlineErr = validateDeadline(_draft.deadline)
    if (deadlineErr) _errors.deadline = deadlineErr

    return Object.keys(_errors).length === 0
  }

  function getConfirmFields(): ConfirmFields | null {
    if (!validate()) return null

    const priceResult = validateAndNormalizePrice(_draft.price)
    const dateResult = purchaseDateResult(_draft.date)
    const deadlineTrimmed = _draft.deadline.trim()

    return {
      name: _draft.name.trim(),
      model: _draft.model.trim(),
      category: (_draft.category.trim() || '未分类') as CategoryOption,
      merchant: _draft.merchant.trim(),
      priceInCents: priceResult.cents,
      purchaseDate: dateResult.iso,
      quote: _draft.quote.trim(),
      duration: _draft.duration.trim(),
      deadline: deadlineTrimmed || null,
    }
  }

  function getUsedSuggestionFields(candidateFields: ExtractionFields | null): CandidateFieldName[] {
    if (!candidateFields) return []
    const result: CandidateFieldName[] = []
    for (const fieldName of Object.keys(candidateFields) as CandidateFieldName[]) {
      if (!_adopted[fieldName]) continue
      const candidate = candidateFields[fieldName]
      if (candidate.value === null || candidate.evidence.length === 0 || _adoptedValues[fieldName] !== candidate.value) continue
      const keyMap: Record<CandidateFieldName, VerifyFieldKey> = {
        name: 'name',
        model: 'model',
        category: 'category',
        merchant: 'merchant',
        priceInCents: 'price',
        purchaseDate: 'date',
        quote: 'quote',
        duration: 'duration',
        deadline: 'deadline',
      }
      const key = keyMap[fieldName]
      if (draftValueMatchesCandidate(key, _draft, candidate.value)) {
        result.push(fieldName)
      }
    }
    return result
  }

  return {
    draft: readonly(_draft),
    errors: readonly(_errors),
    adopted: readonly(_adopted),
    isDirty: isDirtyFn,
    updateField,
    adoptField,
    adoptAll,
    adoptUntouched,
    clearAdoption,
    reset,
    resetToManual,
    validate,
    setFieldErrors,
    clearErrors,
    getConfirmFields,
    getUsedSuggestionFields,
  }
}
