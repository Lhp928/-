// 物品服务层：初始化数据 + 新增保存的业务入口
//
// 不 import Pinia、Vue 或页面。
// 依赖 storage 层做持久化，依赖 validate 做输入校验。

import type { Item } from '@/types/item'
import type { NewItemInput, ItemChanges } from '@/types/item-form'
import type { StorageError } from '@/types/storage'
import type { CategoryOption } from '@/types/item-form'
import { CATEGORY_OPTIONS } from '@/types/item-form'
import { validateName, validateModel, validateMerchant, validateQuote, validateAndNormalizeDate } from '@/utils/validate'
import { todayInShanghai } from '@/utils/format'
import { generateId } from '@/utils/id'
import { readStorage, writeStorage } from '@/storage/items-storage'
import { SAMPLE_ITEMS } from './sample-items'

// ---------- 结果类型 ----------

export type InitResult =
  | { ok: true; items: Item[] }
  | { ok: false; error: StorageError }

export type SaveResult =
  | { ok: true; item: Item; items: Item[] }
  | { ok: false; error: StorageError | ValidationError }

export interface ValidationError {
  code: 'VALIDATION_ERROR'
  message: string
  errors: Record<string, string>
}

// ---------- 初始化 ----------

/**
 * 初始化：仅当 storage 为空（首次使用）时写入样本。
 * 已存在数据时原样返回；空数组保持为空。
 * 写入失败时返回错误，下次重试会重新执行初始化流程。
 */
export async function initializeItems(): Promise<InitResult> {
  const result = readStorage()

  if (result.ok) {
    return { ok: true, items: result.items }
  }

  // 首次使用：写入样本
  if (result.error.code === 'EMPTY') {
    const writeResult = writeStorage(SAMPLE_ITEMS)
    if (!writeResult.ok) {
      return { ok: false, error: writeResult.error }
    }
    // 返回独立副本（含 files/events 内部对象），避免 store 修改污染样本常量
    return {
      ok: true,
      items: SAMPLE_ITEMS.map((item) => ({
        ...item,
        files: item.files.map((f) => ({ ...f })),
        events: item.events.map((e) => ({ ...e })),
      })),
    }
  }

  // 其他错误（损坏 / 版本不匹配 / 校验失败）：保留原数据，返回错误
  return { ok: false, error: result.error }
}

/** 重新读取（刷新/重试）：复用初始化逻辑，EMPTY 时重新写入样本 */
export async function reloadItems(): Promise<InitResult> {
  return initializeItems()
}

// ---------- 新增 ----------

/**
 * 新增物品：运行时校验输入 → 构造 → 写入 → 返回新列表。
 * 写入失败时原列表保持不变；非法输入不发生写入。
 * 输入规范化不修改调用方对象。
 */
export async function saveNewItem(
  currentItems: ReadonlyArray<Item>,
  input: NewItemInput,
): Promise<SaveResult> {
  // 运行时校验（复用 B1 规则）
  const errors: Record<string, string> = {}

  const nameErr = validateName(input.name)
  if (nameErr) errors.name = nameErr

  const modelErr = validateModel(input.model)
  if (modelErr) errors.model = modelErr

  // 分类：必须为 CATEGORY_OPTIONS 之一（NewItemInput 已归一，但防御性校验）
  if (!CATEGORY_OPTIONS.includes(input.category as CategoryOption)) {
    errors.category = '请从预设选项中选择分类'
  }

  const merchantErr = validateMerchant(input.merchant)
  if (merchantErr) errors.merchant = merchantErr

  // 金额：必须为 null 或范围内非负安全整数（不再次换算，不接受 NaN/Infinity/小数分）
  if (input.priceInCents !== null) {
    if (typeof input.priceInCents !== 'number') {
      errors.price = '金额格式不正确'
    } else if (!Number.isInteger(input.priceInCents)) {
      errors.price = '金额必须为整数分'
    } else if (input.priceInCents < 0) {
      errors.price = '金额不能为负数'
    } else if (input.priceInCents > 99_999_999) {
      errors.price = '金额超出上限（999,999.99 元）'
    } else if (!Number.isFinite(input.priceInCents)) {
      errors.price = '金额格式不正确'
    }
  }

  // 日期：null 或有效 YYYY-MM-DD 日历日期
  if (input.purchaseDate !== null) {
    const dateResult = validateAndNormalizeDate(input.purchaseDate)
    if (dateResult.error) {
      errors.date = dateResult.error
    }
  }

  const quoteErr = validateQuote(input.quote)
  if (quoteErr) errors.quote = quoteErr

  if (Object.keys(errors).length > 0) {
    return { ok: false, error: { code: 'VALIDATION_ERROR', message: '请修正表单错误', errors } }
  }

  const newId = generateId()

  const newItem: Item = {
    id: newId,
    name: input.name,
    model: input.model,
    category: input.category,
    merchant: input.merchant,
    priceInCents: input.priceInCents,
    purchaseDate: input.purchaseDate,
    status: 'pending',
    source: 'manual',
    missing: '',
    quote: input.quote,
    duration: '',
    deadline: null,
    icon: 'package',
    art: 'generic',
    files: [],
    events: [],
  }

  const nextItems = [...currentItems, newItem]
  const writeResult = writeStorage(nextItems)

  if (!writeResult.ok) {
    return { ok: false, error: writeResult.error }
  }

  return { ok: true, item: newItem, items: nextItems }
}
// ---------- 编辑 ----------

export interface NotFoundError {
  code: 'NOT_FOUND'
  message: string
}

export type UpdateResult =
  | { ok: true; item: Item; items: Item[]; changed: boolean }
  | { ok: false; error: StorageError | ValidationError | NotFoundError }

/**
 * 编辑物品：运行时校验 changes → 构造候选 → 写入 → 返回新列表。
 *
 * - id 不存在返回 NOT_FOUND，不变成新增
 * - changes 为空返回原物品，不写入、不增加事件
 * - 实际有变化时：status 设 pending，保留既有 events 并增加"修改档案"事件
 * - 只读字段（id/source/files/icon/art/duration/deadline/missing）保持原值
 * - 写入失败时原物品、列表、事件不变
 */
export async function updateItem(
  currentItems: ReadonlyArray<Item>,
  itemId: string,
  changes: ItemChanges,
): Promise<UpdateResult> {
  const index = currentItems.findIndex((i) => i.id === itemId)
  if (index === -1) {
    return { ok: false, error: { code: 'NOT_FOUND', message: '物品不存在或已被删除' } }
  }

  const original = currentItems[index]
  if (!original) {
    return { ok: false, error: { code: 'NOT_FOUND', message: '物品不存在或已被删除' } }
  }

  // TypeScript 类型不能代替运行时边界：先拒绝未知字段和错误值类型。
  const shapeError = (message: string): UpdateResult => ({
    ok: false,
    error: { code: 'VALIDATION_ERROR', message, errors: { changes: message } },
  })
  if (changes === null || typeof changes !== 'object' || Array.isArray(changes)) {
    return shapeError('修改内容必须为字段对象')
  }
  const allowedKeys = ['name', 'model', 'category', 'merchant', 'priceInCents', 'purchaseDate', 'quote']
  for (const [key, value] of Object.entries(changes)) {
    if (!allowedKeys.includes(key)) return shapeError(`不允许修改字段：${key}`)
    if (key === 'priceInCents') {
      if (value !== null && (typeof value !== 'number' || !Number.isSafeInteger(value))) {
        return shapeError('金额必须为整数分或空值')
      }
    } else if (key === 'purchaseDate') {
      if (value !== null && (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value))) {
        return shapeError('日期必须为 YYYY-MM-DD 或空值')
      }
    } else if (typeof value !== 'string') {
      return shapeError(`字段 ${key} 必须为字符串`)
    }
  }
  // 在副本中规范化，避免修改调用方传入的 changes。
  changes = Object.fromEntries(Object.entries(changes).map(([key, value]) =>
    [key, typeof value === 'string' ? value.trim() : value],
  )) as ItemChanges

  // 无变化：直接返回原物品，不写入
  if (Object.keys(changes).length === 0) {
    return { ok: true, item: original, items: [...currentItems], changed: false }
  }

  // 运行时校验 changes
  const errors: Record<string, string> = {}

  if (changes.name !== undefined) {
    const nameErr = validateName(changes.name)
    if (nameErr) errors.name = nameErr
  }

  if (changes.model !== undefined) {
    const modelErr = validateModel(changes.model)
    if (modelErr) errors.model = modelErr
  }

  if (changes.category !== undefined) {
    if (changes.category !== original.category && !CATEGORY_OPTIONS.includes(changes.category as CategoryOption)) {
      errors.category = '请从预设选项中选择分类'
    }
  }

  if (changes.merchant !== undefined) {
    const merchantErr = validateMerchant(changes.merchant)
    if (merchantErr) errors.merchant = merchantErr
  }

  if (changes.priceInCents !== undefined) {
    if (changes.priceInCents !== null) {
      if (typeof changes.priceInCents !== 'number') {
        errors.price = '金额格式不正确'
      } else if (!Number.isInteger(changes.priceInCents)) {
        errors.price = '金额必须为整数分'
      } else if (changes.priceInCents < 0) {
        errors.price = '金额不能为负数'
      } else if (changes.priceInCents > 99_999_999) {
        errors.price = '金额超出上限（999,999.99 元）'
      }
    }
  }

  if (changes.purchaseDate !== undefined) {
    if (changes.purchaseDate !== null) {
      const dateResult = validateAndNormalizeDate(changes.purchaseDate)
      if (dateResult.error) errors.date = dateResult.error
    }
  }

  if (changes.quote !== undefined) {
    const quoteErr = validateQuote(changes.quote)
    if (quoteErr) errors.quote = quoteErr
  }

  if (Object.keys(errors).length > 0) {
    return { ok: false, error: { code: 'VALIDATION_ERROR', message: '请修正表单错误', errors } }
  }

  const hasChanges = (Object.keys(changes) as (keyof ItemChanges)[])
    .some(key => changes[key] !== original[key])
  if (!hasChanges) {
    return { ok: true, item: original, items: [...currentItems], changed: false }
  }

  // 构造更新后的物品：显式赋值每个字段，避免条件展开的类型问题
  const updated: Item = {
    id: original.id,
    name: changes.name !== undefined ? changes.name : original.name,
    model: changes.model !== undefined ? changes.model : original.model,
    category: changes.category !== undefined ? changes.category : original.category,
    merchant: changes.merchant !== undefined ? changes.merchant : original.merchant,
    priceInCents: changes.priceInCents !== undefined ? changes.priceInCents : original.priceInCents,
    purchaseDate: changes.purchaseDate !== undefined ? changes.purchaseDate : original.purchaseDate,
    quote: changes.quote !== undefined ? changes.quote : original.quote,
    status: 'pending',
    source: original.source,
    missing: original.missing,
    duration: original.duration,
    deadline: original.deadline,
    icon: original.icon,
    art: original.art,
    files: original.files,
    events: [
      ...original.events,
      { date: todayInShanghai(), title: '修改档案', note: '编辑了物品基础信息。' },
    ],
  }

  const nextItems = [...currentItems]
  nextItems[index] = updated

  const writeResult = writeStorage(nextItems)
  if (!writeResult.ok) {
    return { ok: false, error: writeResult.error }
  }

  return { ok: true, item: updated, items: nextItems, changed: true }
}