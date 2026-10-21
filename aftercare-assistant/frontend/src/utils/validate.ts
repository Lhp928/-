// 手动添加物品：纯校验与规范化函数
//
// 无 Vue、Pinia、DOM、存储依赖。
// 所有函数：纯函数、不修改入参、返回明确字段错误。

import type { ItemDraft, FieldErrors, NewItemInput, CategoryOption } from '../types/item-form'
import { CATEGORY_OPTIONS } from '../types/item-form'
import type { Item } from '../types/item'
import type { ItemChanges } from '../types/item-form'
import { centsToDraftPrice, todayInShanghai } from './format'
import { calendarDateError } from './calendar'

const MAX_NAME = 60
const MAX_OPTIONAL_TEXT = 60
const MAX_QUOTE = 500
const MAX_YUAN = 999999.99
const MAX_CENTS = Math.round(MAX_YUAN * 100)

// ---------- 基础字符串 ----------

/** trim 后长度，空串返回 0 */
function trimmedLen(s: string): number {
  return s.trim().length
}

// ---------- 各字段校验（规范化） ----------

export function validateName(name: string): string | null {
  const t = name.trim()
  if (t.length === 0) return '请输入物品名称'
  if (t.length > MAX_NAME) return `名称不超过 ${MAX_NAME} 个字符`
  return null
}

export function validateModel(model: string): string | null {
  if (trimmedLen(model) > MAX_OPTIONAL_TEXT) return `型号不超过 ${MAX_OPTIONAL_TEXT} 个字符`
  return null
}

export function validateCategory(category: string): string | null {
  if (category === '') return null // 未分类，由规范化层归一
  if (!CATEGORY_OPTIONS.includes(category as CategoryOption)) {
    return '请从预设选项中选择分类'
  }
  return null
}

export function validateMerchant(merchant: string): string | null {
  if (trimmedLen(merchant) > MAX_OPTIONAL_TEXT) return `商家不超过 ${MAX_OPTIONAL_TEXT} 个字符`
  return null
}

export function validateQuote(quote: string): string | null {
  if (quote.trim().length > MAX_QUOTE) return `承诺不超过 ${MAX_QUOTE} 个字符`
  return null
}

/**
 * 校验金额字符串，返回 null（未知）或整数分。
 * 规则：空白→null；0 合法；非负；最多两位小数；
 * 拒绝负数、指数写法、尾随字符、超过两位小数。
 * 使用十进制字符串拆分避免浮点换算误差。
 */
export function validateAndNormalizePrice(raw: string): { cents: number | null; error: string | null } {
  const trimmed = raw.trim()
  if (trimmed === '') return { cents: null, error: null }

  // 拒绝指数写法、前后空格已 trim，拒绝含逗号/空格/货币符号
  if (/e/i.test(trimmed) || /[,\s$¥]/.test(trimmed)) {
    return { cents: null, error: '金额格式不正确' }
  }

  // 必须为非负十进制数字，可选小数点
  if (!/^\d+(\.\d+)?$/.test(trimmed)) {
    return { cents: null, error: '金额格式不正确' }
  }

  const parts = trimmed.split('.')
  const integerPart = parts[0]
  const fractionPart = parts[1] ?? ''

  // 两位小数限制
  if (fractionPart.length > 2) {
    return { cents: null, error: '最多两位小数' }
  }

  // 整数分计算：避免 parseFloat 浮点误差
  const centsFromInt = BigInt(integerPart || '0') * 100n
  const centsFromFrac =
    fractionPart.length === 2
      ? BigInt(fractionPart)
      : fractionPart.length === 1
        ? BigInt(fractionPart) * 10n
        : 0n
  const totalCents = centsFromInt + centsFromFrac

  // 上限校验
  if (totalCents > BigInt(MAX_CENTS)) {
    return { cents: null, error: `金额超出上限（${MAX_YUAN.toFixed(2)} 元）` }
  }

  return { cents: Number(totalCents), error: null }
}

/**
 * 校验日期字符串，返回 null（未知）或 YYYY-MM-DD。
 * 校验真实日历日期、闰年、不能晚于参考时刻在 Asia/Shanghai 的当天。
 * 不设置人为下限（如 2020 年）。
 */
export function validateAndNormalizeDate(
  raw: string,
  today: Date = new Date(),
): { iso: string | null; error: string | null } {
  const trimmed = raw.trim()
  if (trimmed === '') return { iso: null, error: null }

  const calendarError = calendarDateError(trimmed)
  if (calendarError) return { iso: null, error: calendarError }

  // 契约以 Asia/Shanghai 为准；ISO 日期可直接比较，不使用设备所在时区。
  if (trimmed > todayInShanghai(today)) {
    return { iso: null, error: '购买日期不能是未来日期' }
  }

  return { iso: trimmed, error: null }
}

// ---------- 全量校验 ----------

/**
 * 全量校验草稿。
 * - 返回 { ok, errors, normalized }。
 * - 不修改入参 draft。
 * - errors 仅包含出错字段。
 */
export function validateDraft(
  draft: ItemDraft,
  today: Date = new Date(),
):
  | { ok: true; errors: Record<string, never>; normalized: NewItemInput }
  | { ok: false; errors: FieldErrors; normalized: null } {
  const errors: FieldErrors = {}

  const nameErr = validateName(draft.name)
  if (nameErr) errors.name = nameErr

  const modelErr = validateModel(draft.model)
  if (modelErr) errors.model = modelErr

  const catErr = validateCategory(draft.category)
  if (catErr) errors.category = catErr

  const merchantErr = validateMerchant(draft.merchant)
  if (merchantErr) errors.merchant = merchantErr

  const priceResult = validateAndNormalizePrice(draft.price)
  if (priceResult.error) errors.price = priceResult.error

  const dateResult = validateAndNormalizeDate(draft.date, today)
  if (dateResult.error) errors.date = dateResult.error

  const quoteErr = validateQuote(draft.quote)
  if (quoteErr) errors.quote = quoteErr

  if (Object.keys(errors).length > 0) {
    return { ok: false, errors, normalized: null }
  }

  return {
    ok: true,
    errors: {},
    normalized: {
      name: draft.name.trim(),
      model: draft.model.trim(),
      category: (draft.category.trim() || '未分类') as CategoryOption,
      merchant: draft.merchant.trim(),
      priceInCents: priceResult.cents,
      purchaseDate: dateResult.iso,
      quote: draft.quote.trim(),
    },
  }
}

// ---------- 便捷：空草稿 / 默认值 ----------

export function emptyDraft(): ItemDraft {
  return { name: '', model: '', category: '', merchant: '', price: '', date: '', quote: '' }
}

export function hasDraftContent(draft: ItemDraft): boolean {
  return Object.values(draft).some((v) => v.trim().length > 0)
}
// ---------- 编辑：Item → 草稿 ----------

/** 将 Item 转为可编辑草稿：金额转十进制字符串，日期保留 ISO 或空 */
export function itemToDraft(item: Item): ItemDraft {
  return {
    name: item.name,
    model: item.model,
    category: item.category,
    merchant: item.merchant,
    price: centsToDraftPrice(item.priceInCents),
    date: item.purchaseDate ?? '',
    quote: item.quote,
  }
}

// ---------- 编辑：带编辑上下文的校验 ----------

/**
 * 编辑模式校验草稿。
 * 与 validateDraft 的区别：分类未修改时允许保留旧样本层级文案。
 * - category 未变（trim 后等于 originalCategory）：跳过分类校验
 * - category 已变：必须为 CATEGORY_OPTIONS 之一（复用 validateCategory）
 */
export function validateDraftForEdit(
  draft: ItemDraft,
  originalCategory: string,
  today: Date = new Date(),
):
  | { ok: true; errors: Record<string, never> }
  | { ok: false; errors: FieldErrors } {
  const errors: FieldErrors = {}

  const nameErr = validateName(draft.name)
  if (nameErr) errors.name = nameErr

  const modelErr = validateModel(draft.model)
  if (modelErr) errors.model = modelErr

  // 分类：未修改时跳过；已修改时必须为 CATEGORY_OPTIONS
  if (draft.category.trim() !== originalCategory.trim()) {
    const catErr = validateCategory(draft.category)
    if (catErr) errors.category = catErr
  }

  const merchantErr = validateMerchant(draft.merchant)
  if (merchantErr) errors.merchant = merchantErr

  const priceResult = validateAndNormalizePrice(draft.price)
  if (priceResult.error) errors.price = priceResult.error

  const dateResult = validateAndNormalizeDate(draft.date, today)
  if (dateResult.error) errors.date = dateResult.error

  const quoteErr = validateQuote(draft.quote)
  if (quoteErr) errors.quote = quoteErr

  if (Object.keys(errors).length > 0) {
    return { ok: false, errors }
  }

  return { ok: true, errors: {} }
}

// ---------- 编辑：草稿 → 变化字段 ----------

/**
 * 比较草稿与原始 Item，构造变化字段。
 * 仅包含实际发生变化的字段；无变化返回 null。
 * 草稿值先 trim / 规范化再比较。
 */
export function diffDraftToChanges(
  draft: ItemDraft,
  original: Item,
): ItemChanges | null {
  const changes: ItemChanges = {}

  const newName = draft.name.trim()
  if (newName !== original.name) changes.name = newName

  const newModel = draft.model.trim()
  if (newModel !== original.model) changes.model = newModel

  const newCategory = draft.category.trim()
  if (newCategory !== original.category) changes.category = newCategory

  const newMerchant = draft.merchant.trim()
  if (newMerchant !== original.merchant) changes.merchant = newMerchant

  const priceResult = validateAndNormalizePrice(draft.price)
  if (priceResult.cents !== original.priceInCents) changes.priceInCents = priceResult.cents

  const dateResult = validateAndNormalizeDate(draft.date)
  if (dateResult.iso !== original.purchaseDate) changes.purchaseDate = dateResult.iso

  const newQuote = draft.quote.trim()
  if (newQuote !== original.quote) changes.quote = newQuote

  return Object.keys(changes).length > 0 ? changes : null
}
