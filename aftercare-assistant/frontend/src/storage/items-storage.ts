// 存储层：唯一访问 localStorage 的层
//
// 职责：序列化 / 反序列化、JSON 解析、运行时结构校验。
// 无 Vue、Pinia、DOM 依赖；不依赖业务层。

import type { Item, IconKind, ArtKind, ItemStatus, ItemSource } from '@/types/item'
import type { ReadResult, StorageError, StorageSchema, WriteResult } from '@/types/storage'
import { STORAGE_KEY } from './storage-keys'
import { STORAGE_VERSION } from '@/types/storage'
import { calendarDateError } from '@/utils/calendar'

// ---------- 校验辅助 ----------

function has<T>(o: unknown): o is T {
  return typeof o === 'object' && o !== null && !Array.isArray(o)
}

function isStrOrNull(v: unknown): v is string | null {
  return v === null || typeof v === 'string'
}

/** 有效 YYYY-MM-DD 日历日期（含闰年），null 也合法 */
function isIsoDateOrNull(v: unknown): v is string | null {
  return calendarDateError(v) === null
}

/** 有效整数分：null 或范围内非负安全整数 */
function isValidPriceInCents(v: unknown): v is number | null {
  if (v === null) return true
  if (typeof v !== 'number') return false
  if (!Number.isInteger(v)) return false
  if (v < 0) return false
  if (v > 99_999_999) return false
  return true
}

const VALID_STATUSES: ItemStatus[] = ['pending', 'confirmed']
const VALID_SOURCES: ItemSource[] = ['sample', 'manual']
const VALID_ICONS: IconKind[] = ['headphones', 'coffee', 'lamp-desk', 'keyboard', 'package']
const VALID_ARTS: ArtKind[] = ['headphones', 'coffee', 'lamp', 'keyboard', 'generic']
const VALID_EVIDENCE_KINDS = ['receipt', 'warranty', 'chat', 'screenshot'] as const

function isValidEvidenceFile(raw: unknown): boolean {
  if (!has<Record<string, unknown>>(raw)) return false
  const r = raw as Record<string, unknown>
  return (
    typeof r.id === 'string' &&
    typeof r.name === 'string' &&
    VALID_EVIDENCE_KINDS.includes(r.kind as (typeof VALID_EVIDENCE_KINDS)[number])
  )
}

function isValidTimelineEvent(raw: unknown): boolean {
  if (!has<Record<string, unknown>>(raw)) return false
  const r = raw as Record<string, unknown>
  return typeof r.date === 'string' && typeof r.title === 'string' && typeof r.note === 'string'
}

// ---------- 单条 Item 结构校验 ----------

/**
 * 单条 Item 结构校验（含嵌套数组）。
 * 必需字段必须存在（不允许缺失）；字符串字段允许空串。
 * 旧样本分类、中文 deadline、时间线占位日期兼容。
 */
function validateItemShape(raw: unknown): raw is Item {
  if (!has<Record<string, unknown>>(raw)) return false

  const r = raw as Record<string, unknown>

  // 必需字段：必须存在且为非空 id / 非空 name
  if (typeof r.id !== 'string' || r.id.trim() === '') return false
  if (typeof r.name !== 'string' || r.name.trim() === '') return false

  // 必需字符串字段：必须存在（允许空串）
  const requiredStrFields: Array<keyof Item> = ['model', 'category', 'merchant', 'quote', 'duration', 'missing']
  for (const f of requiredStrFields) {
    if (typeof r[f] !== 'string') return false
  }

  // 可空字段
  if (!isIsoDateOrNull(r.purchaseDate)) return false
  if (!isStrOrNull(r.deadline)) return false
  if (!isValidPriceInCents(r.priceInCents)) return false

  // 枚举
  if (!VALID_STATUSES.includes(r.status as ItemStatus)) return false
  if (!VALID_SOURCES.includes(r.source as ItemSource)) return false
  if (!VALID_ICONS.includes(r.icon as IconKind)) return false
  if (!VALID_ARTS.includes(r.art as ArtKind)) return false

  // 数组
  if (!Array.isArray(r.files) || !Array.isArray(r.events)) return false
  if (!r.files.every(isValidEvidenceFile)) return false
  if (!r.events.every(isValidTimelineEvent)) return false

  return true
}

// ---------- 序列化 / 反序列化 ----------

function parseSchema(raw: string): { ok: true; schema: StorageSchema } | { ok: false; error: StorageError } {
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch (e) {
    return { ok: false, error: { code: 'PARSE_ERROR', message: '存储数据格式损坏', cause: e } }
  }

  if (!has<Record<string, unknown>>(parsed)) {
    return { ok: false, error: { code: 'INVALID_SCHEMA', message: '存储数据结构无效' } }
  }

  const p = parsed as Record<string, unknown>
  if (p.v !== STORAGE_VERSION) {
    return { ok: false, error: { code: 'INVALID_SCHEMA', message: `未知存储版本：${String(p.v)}` } }
  }

  if (!Array.isArray(p.items)) {
    return { ok: false, error: { code: 'INVALID_SCHEMA', message: '存储数据中缺少 items 数组' } }
  }

  return { ok: true, schema: { v: STORAGE_VERSION, items: p.items as Item[] } }
}

function serializeSchema(items: ReadonlyArray<Item>): string {
  return JSON.stringify({ v: STORAGE_VERSION, items: [...items] })
}

// ---------- 公共 API ----------

/** 从 localStorage 读取并校验 */
export function readStorage(): ReadResult {
  let raw: string | null
  try {
    raw = localStorage.getItem(STORAGE_KEY)
  } catch (e) {
    return { ok: false, error: { code: 'READ_ERROR', message: '无法读取浏览器存储', cause: e } }
  }

  // 首次使用：返回 EMPTY，由调用方决定是否写入样本
  if (raw === null) {
    return { ok: false, error: { code: 'EMPTY', message: '首次使用，无存储数据' } }
  }

  // 空字符串视为损坏
  if (raw.trim() === '') {
    return { ok: false, error: { code: 'PARSE_ERROR', message: '存储数据为空' } }
  }

  const parsed = parseSchema(raw)
  if (!parsed.ok) return parsed

  // 逐条校验
  const seenIds = new Set<string>()
  for (let i = 0; i < parsed.schema.items.length; i++) {
    const item = parsed.schema.items[i]
    if (!validateItemShape(item)) {
      return {
        ok: false,
        error: {
          code: 'INVALID_ITEM',
          message: `第 ${i + 1} 条数据校验失败，已保留原始数据`,
        },
      }
    }
    if (seenIds.has(item.id)) {
      return {
        ok: false,
        error: {
          code: 'DUPLICATE_ID',
          message: `发现重复 ID「${item.id}」，已保留原始数据`,
        },
      }
    }
    seenIds.add(item.id)
  }

  return { ok: true, items: parsed.schema.items }
}

/**
 * 写入 localStorage；失败时不覆盖原数据。
 * 写入前先验证候选集合，避免写出下次无法读取的数据。
 */
export function writeStorage(items: ReadonlyArray<Item>): WriteResult {
  // 写入前验证候选集合
  const seenIds = new Set<string>()
  for (let i = 0; i < items.length; i++) {
    const item = items[i]
    if (!validateItemShape(item)) {
      return {
        ok: false,
        error: { code: 'INVALID_ITEM', message: `第 ${i + 1} 条候选数据校验失败，拒绝写入` },
      }
    }
    if (seenIds.has(item.id)) {
      return {
        ok: false,
        error: { code: 'DUPLICATE_ID', message: `候选集合中存在重复 ID「${item.id}」，拒绝写入` },
      }
    }
    seenIds.add(item.id)
  }

  let serialized: string
  try {
    serialized = serializeSchema(items)
  } catch (e) {
    return { ok: false, error: { code: 'WRITE_ERROR', message: '序列化失败', cause: e } }
  }

  try {
    localStorage.setItem(STORAGE_KEY, serialized)
    return { ok: true }
  } catch (e) {
    return { ok: false, error: { code: 'WRITE_ERROR', message: '写入失败，请检查浏览器存储', cause: e } }
  }
}
