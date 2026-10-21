// API 物品服务：与后端 /api/v1/items 交互
//
// 不 import Pinia 或 Vue。映射 API DTO ↔ 展示模型 Item。
// 调用方负责传入 Idempotency-Key 和 expectedRevision。

import type { Item } from '@/types/item'
import type {
  ItemDTO,
  EvidenceFileDTO,
  TimelineEventDTO,
  CreateItemRequest,
  PatchItemRequest,
  ListItemsResponse,
  HealthResponse,
} from '@/types/api'
import type { ApiError } from '@/types/api'
import type { NewItemInput, ItemChanges } from '@/types/item-form'
import { httpGet, httpPost, httpPatch, httpDelete } from '@/services/http'
import { isResourceId } from '@/utils/verification'

// ---------- 运行时 DTO 校验 ----------

function isStr(v: unknown): v is string {
  return typeof v === 'string'
}

function isNumOrNull(v: unknown): v is number | null {
  return v === null || (typeof v === 'number' && Number.isFinite(v))
}

function isStrOrNull(v: unknown): v is string | null {
  return v === null || typeof v === 'string'
}

function isArr(v: unknown): v is unknown[] {
  return Array.isArray(v)
}

function validateEvidenceFileDTO(v: unknown, i: number): EvidenceFileDTO {
  if (typeof v !== 'object' || v === null) {
    throw { code: 'BAD_REQUEST', message: `凭证文件[${i}] 不是对象`, status: 200 } as ApiError
  }
  const o = v as Record<string, unknown>
  if (!isStr(o.id)) throw { code: 'BAD_REQUEST', message: `凭证文件[${i}] 缺少 id`, status: 200 } as ApiError
  if (!isStr(o.name)) throw { code: 'BAD_REQUEST', message: `凭证文件[${i}] 缺少 name`, status: 200 } as ApiError
  if (!isStr(o.kind)) throw { code: 'BAD_REQUEST', message: `凭证文件[${i}] 缺少 kind`, status: 200 } as ApiError
  if (!isStr(o.mimeType)) throw { code: 'BAD_REQUEST', message: `凭证文件[${i}] 缺少 mimeType`, status: 200 } as ApiError
  if (typeof o.sizeBytes !== 'number') throw { code: 'BAD_REQUEST', message: `凭证文件[${i}] 缺少 sizeBytes`, status: 200 } as ApiError
  if (!isStr(o.sha256)) throw { code: 'BAD_REQUEST', message: `凭证文件[${i}] 缺少 sha256`, status: 200 } as ApiError
  if (!isStr(o.uploadedAt)) throw { code: 'BAD_REQUEST', message: `凭证文件[${i}] 缺少 uploadedAt`, status: 200 } as ApiError
  return o as unknown as EvidenceFileDTO
}

function validateTimelineEventDTO(v: unknown, i: number): TimelineEventDTO {
  if (typeof v !== 'object' || v === null) {
    throw { code: 'BAD_REQUEST', message: `时间线事件[${i}] 不是对象`, status: 200 } as ApiError
  }
  const o = v as Record<string, unknown>
  if (!isStr(o.id)) throw { code: 'BAD_REQUEST', message: `时间线事件[${i}] 缺少 id`, status: 200 } as ApiError
  if (!isStr(o.date)) throw { code: 'BAD_REQUEST', message: `时间线事件[${i}] 缺少 date`, status: 200 } as ApiError
  if (!isStr(o.title)) throw { code: 'BAD_REQUEST', message: `时间线事件[${i}] 缺少 title`, status: 200 } as ApiError
  if (!isStr(o.note)) throw { code: 'BAD_REQUEST', message: `时间线事件[${i}] 缺少 note`, status: 200 } as ApiError
  return o as unknown as TimelineEventDTO
}

export function validateItemDTO(v: unknown): ItemDTO {
  if (typeof v !== 'object' || v === null) {
    throw { code: 'BAD_REQUEST', message: '物品响应不是对象', status: 200 } as ApiError
  }
  const o = v as Record<string, unknown>
  const required: (keyof ItemDTO)[] = [
    'id', 'name', 'model', 'category', 'merchant', 'status', 'source',
    'missing', 'quote', 'duration', 'icon', 'art',
  ]
  for (const key of required) {
    if (!isStr(o[key])) {
      throw { code: 'BAD_REQUEST', message: `物品缺少字段 ${String(key)}`, status: 200 } as ApiError
    }
  }
  if (!isNumOrNull(o.priceInCents)) {
    throw { code: 'BAD_REQUEST', message: '物品 priceInCents 不合法', status: 200 } as ApiError
  }
  if (!isStrOrNull(o.purchaseDate)) {
    throw { code: 'BAD_REQUEST', message: '物品 purchaseDate 不合法', status: 200 } as ApiError
  }
  if (!isStrOrNull(o.deadline)) {
    throw { code: 'BAD_REQUEST', message: '物品 deadline 不合法', status: 200 } as ApiError
  }
  if (typeof o.revision !== 'number' || !Number.isInteger(o.revision) || o.revision < 1) {
    throw { code: 'BAD_REQUEST', message: '物品 revision 不合法', status: 200 } as ApiError
  }
  if (!isStr(o.createdAt)) {
    throw { code: 'BAD_REQUEST', message: '物品缺少 createdAt', status: 200 } as ApiError
  }
  if (!isStr(o.updatedAt)) {
    throw { code: 'BAD_REQUEST', message: '物品缺少 updatedAt', status: 200 } as ApiError
  }
  if (!isArr(o.files)) {
    throw { code: 'BAD_REQUEST', message: '物品 files 不是数组', status: 200 } as ApiError
  }
  if (!isArr(o.events)) {
    throw { code: 'BAD_REQUEST', message: '物品 events 不是数组', status: 200 } as ApiError
  }
  o.files.forEach((f, i) => validateEvidenceFileDTO(f, i))
  o.events.forEach((e, i) => validateTimelineEventDTO(e, i))
  return o as unknown as ItemDTO
}

// ---------- DTO → 展示模型 ----------

function mapEvidenceFile(dto: EvidenceFileDTO): Item['files'][number] {
  return {
    id: dto.id,
    name: dto.name,
    kind: dto.kind,
    mimeType: dto.mimeType,
    sizeBytes: dto.sizeBytes,
    sha256: dto.sha256,
    uploadedAt: dto.uploadedAt,
  }
}

function mapTimelineEvent(dto: TimelineEventDTO): Item['events'][number] {
  return {
    id: dto.id,
    date: dto.date,
    title: dto.title,
    note: dto.note,
  }
}

export function mapItemDTO(dto: ItemDTO): Item {
  return {
    id: dto.id,
    name: dto.name,
    model: dto.model,
    category: dto.category,
    merchant: dto.merchant,
    priceInCents: dto.priceInCents,
    purchaseDate: dto.purchaseDate,
    status: dto.status,
    source: dto.source,
    missing: dto.missing,
    quote: dto.quote,
    duration: dto.duration,
    deadline: dto.deadline,
    icon: dto.icon,
    art: dto.art,
    files: dto.files.map(mapEvidenceFile),
    events: dto.events.map(mapTimelineEvent),
    revision: dto.revision,
    createdAt: dto.createdAt,
    updatedAt: dto.updatedAt,
  }
}

// ---------- 展示模型 → 请求体 ----------

export function toCreateRequest(input: NewItemInput): CreateItemRequest {
  return {
    name: input.name,
    model: input.model,
    category: input.category,
    merchant: input.merchant,
    priceInCents: input.priceInCents,
    purchaseDate: input.purchaseDate,
    quote: input.quote,
  }
}

export function toPatchRequest(expectedRevision: number, changes: ItemChanges): PatchItemRequest {
  return {
    expectedRevision,
    changes: { ...changes },
  }
}

// ---------- API 调用 ----------

export async function checkHealth(signal?: AbortSignal): Promise<boolean> {
  try {
    const { data } = await httpGet<HealthResponse>('/health', { signal })
    return data.status === 'ok' && data.database === 'ok'
  } catch {
    return false
  }
}

export async function fetchItems(signal?: AbortSignal): Promise<Item[]> {
  const { data } = await httpGet<ListItemsResponse>('/items', { signal })
  if (!Array.isArray(data.items)) {
    throw { code: 'BAD_REQUEST', message: '物品列表响应缺少 items 数组', status: 200 } as ApiError
  }
  return data.items.map((raw) => mapItemDTO(validateItemDTO(raw)))
}

export async function createItem(
  input: NewItemInput,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<Item> {
  const { data } = await httpPost<ItemDTO>('/items', toCreateRequest(input), {
    idempotencyKey,
    signal,
  })
  return mapItemDTO(validateItemDTO(data))
}

export async function fetchItem(itemId: string, signal?: AbortSignal): Promise<Item> {
  const { data } = await httpGet<ItemDTO>(`/items/${encodeURIComponent(itemId)}`, { signal })
  return mapItemDTO(validateItemDTO(data))
}

export async function patchItem(
  itemId: string,
  expectedRevision: number,
  changes: ItemChanges,
  signal?: AbortSignal,
): Promise<Item> {
  const { data } = await httpPatch<ItemDTO>(
    `/items/${encodeURIComponent(itemId)}`,
    toPatchRequest(expectedRevision, changes),
    { signal },
  )
  return mapItemDTO(validateItemDTO(data))
}

export async function deleteItem(
  itemId: string, expectedRevision: number, idempotencyKey: string,
): Promise<string> {
  if (!isResourceId(itemId) || !Number.isSafeInteger(expectedRevision) || expectedRevision < 1) {
    throw { code: 'VALIDATION_ERROR', message: '物品或版本无效，请重新获取资料', status: 422 } as ApiError
  }
  const { data } = await httpDelete<{ deletedItemId: string }>(
    `/items/${encodeURIComponent(itemId)}`, { idempotencyKey }, { expectedRevision },
  )
  if (!data || data.deletedItemId !== itemId) {
    throw { code: 'BAD_REQUEST', message: '删除响应与本次物品不一致，请重新获取资料', status: 200 } as ApiError
  }
  return data.deletedItemId
}
