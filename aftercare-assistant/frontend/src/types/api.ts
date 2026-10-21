// API 请求/响应类型（对应 docs/api-contract-v1.md）
//
// 与展示模型 Item 分离：API DTO 包含 revision、时间戳和文件元信息。
// 映射在 services/api/ 中完成。

import type {
  ItemStatus,
  ItemSource,
  IconKind,
  ArtKind,
  EvidenceKind,
} from './item'

// ---------- 通用响应包装 ----------

export interface ApiSuccess<T> {
  data: T
  requestId: string
}

export interface ApiErrorBody {
  code: string
  message: string
  fieldErrors?: Record<string, string>
  details?: Record<string, unknown>
}

export interface ApiErrorResponse {
  error: ApiErrorBody
  requestId: string
}

// ---------- DTO ----------

export interface EvidenceFileDTO {
  id: string
  name: string
  kind: EvidenceKind
  mimeType: string
  sizeBytes: number
  sha256: string
  uploadedAt: string
}

export interface TimelineEventDTO {
  id: string
  date: string
  title: string
  note: string
}

export interface ItemDTO {
  id: string
  name: string
  model: string
  category: string
  merchant: string
  priceInCents: number | null
  purchaseDate: string | null
  status: ItemStatus
  source: ItemSource
  missing: string
  quote: string
  duration: string
  deadline: string | null
  icon: IconKind
  art: ArtKind
  files: EvidenceFileDTO[]
  events: TimelineEventDTO[]
  revision: number
  createdAt: string
  updatedAt: string
}

// ---------- 请求体 ----------

export interface CreateItemRequest {
  name: string
  model?: string
  category?: string
  merchant?: string
  priceInCents?: number | null
  purchaseDate?: string | null
  quote?: string
}

export interface PatchItemRequest {
  expectedRevision: number
  changes: Record<string, string | number | null>
}

// ---------- 上传响应 ----------

export interface UploadFileResponse {
  file: EvidenceFileDTO
  item: ItemDTO
}

// ---------- 列表响应 ----------

export interface ListItemsResponse {
  items: ItemDTO[]
  counts: { all: number; pending: number; confirmed: number }
}

// ---------- 健康检查 ----------

export interface HealthResponse {
  status: string
  database: string
}

// ---------- 前端错误 ----------

export type ApiErrorCode =
  | 'NETWORK_ERROR'
  | 'UNAUTHENTICATED'
  | 'FORBIDDEN'
  | 'NOT_FOUND'
  | 'REVISION_CONFLICT'
  | 'KEY_MANAGED_EXTERNALLY'
  | 'KEY_STORAGE_UNAVAILABLE'
  | 'VALIDATION_ERROR'
  | 'FILE_TOO_LARGE'
  | 'UNSUPPORTED_FILE_TYPE'
  | 'RATE_LIMITED'
  | 'IDEMPOTENCY_CONFLICT'
  | 'REQUEST_IN_PROGRESS'
  | 'JOB_IN_PROGRESS'
  | 'RESOURCE_REMOVED'
  | 'ITEM_LIMIT_REACHED'
  | 'AI_UNAVAILABLE'
  | 'EXPORT_NOT_READY'
  | 'EXPORT_EXPIRED'
  | 'INTERNAL_ERROR'
  | 'BAD_REQUEST'
  | 'UNKNOWN_ERROR'

export interface ApiError {
  code: ApiErrorCode
  message: string
  status: number
  fieldErrors?: Record<string, string>
  details?: Record<string, unknown>
  requestId?: string
  retryAfter?: number
}
