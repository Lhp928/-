// 提取候选与最终确认共用的纯字段规则；不依赖 Vue、网络或存储。
import type { CandidateFieldName } from '@/types/extraction'
import { CATEGORY_OPTIONS } from '@/types/item-form'
import { todayInShanghai } from './format'
import { calendarDateError } from './calendar'

export function isResourceId(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0 && value.length <= 128
}

export function verificationDateError(value: unknown, purchaseDate = false): string | null {
  const error = calendarDateError(value)
  if (error) return error
  if (purchaseDate && typeof value === 'string' && value > todayInShanghai()) return '购买日期不能是未来日期'
  return null
}

/** 对最终 API 字段进行类型与语义校验；候选的全字段 null 由调用方单独处理。 */
export function confirmationFieldError(name: CandidateFieldName, value: unknown): string | null {
  if (name === 'priceInCents') {
    return value === null || (typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 && value <= 99999999)
      ? null : '金额必须为 0–99999999 的整数分或 null'
  }
  if (name === 'purchaseDate' || name === 'deadline') return verificationDateError(value, name === 'purchaseDate')
  if (typeof value !== 'string') return '字段必须为字符串'
  if (name === 'name' && value.trim().length === 0) return '请输入物品名称'
  if (name === 'category') return CATEGORY_OPTIONS.some((option) => option === value) ? null : '请从预设选项中选择分类'
  const limit = name === 'quote' ? 500 : name === 'duration' ? 120 : 60
  return value.trim().length <= limit ? null : `内容不超过 ${limit} 个字符`
}
