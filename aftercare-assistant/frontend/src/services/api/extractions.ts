// API 提取任务服务：创建提取任务 + 查询任务状态
//
// 不 import Pinia 或 Vue。调用方负责传入 Idempotency-Key 和 expectedRevision。
// 运行时校验 ExtractionJob DTO 结构。

import type {
  ExtractionJob,
  ExtractionRequest,
  ExtractionResult,
  ExtractionFields,
  CandidateField,
  EvidenceReference,
  JobError,
  ExtractionStatus,
  CandidateFieldName,
} from '@/types/extraction'
import { CANDIDATE_FIELD_NAMES } from '@/types/extraction'
import { confirmationFieldError, isResourceId, verificationDateError } from '@/utils/verification'
import type { ApiError } from '@/types/api'
import { httpPost, httpGet } from '@/services/http'

// ---------- 运行时校验 ----------

function isStr(v: unknown): v is string {
  return typeof v === 'string'
}

function isObj(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

function isArr(v: unknown): v is unknown[] {
  return Array.isArray(v)
}

function validateEvidenceReference(v: unknown, i: number): EvidenceReference {
  if (!isObj(v)) {
    throw { code: 'BAD_REQUEST', message: `原文引用[${i}] 不是对象`, status: 200 } as ApiError
  }
  if (!isResourceId(v.fileId)) {
    throw { code: 'BAD_REQUEST', message: `原文引用[${i}] 缺少 fileId`, status: 200 } as ApiError
  }
  if (!isStr(v.quote) || v.quote.trim().length === 0 || v.quote.length > 500) {
    throw { code: 'BAD_REQUEST', message: `原文引用[${i}] 缺少 quote`, status: 200 } as ApiError
  }
  return { fileId: v.fileId, quote: v.quote }
}

function validateCandidateField(v: unknown, name: CandidateFieldName): CandidateField {
  if (!isObj(v)) {
    throw { code: 'BAD_REQUEST', message: `候选字段 ${name} 不是对象`, status: 200 } as ApiError
  }
  const value = v.value
  if (value !== null && confirmationFieldError(name, value)) {
    throw { code: 'BAD_REQUEST', message: `候选字段 ${name} value 不合法`, status: 200 } as ApiError
  }
  if (!isArr(v.evidence)) {
    throw { code: 'BAD_REQUEST', message: `候选字段 ${name} evidence 不是数组`, status: 200 } as ApiError
  }
  const evidence = v.evidence.map((e, i) => validateEvidenceReference(e, i))
  if ((value === null && evidence.length !== 0) || (value !== null && evidence.length === 0)) {
    throw { code: 'BAD_REQUEST', message: `候选字段 ${name} 与原文依据不一致`, status: 200 } as ApiError
  }
  return { value: value as string | number | null, evidence }
}

const REQUIRED_FIELDS = CANDIDATE_FIELD_NAMES

function validateExtractionFields(v: unknown): ExtractionFields {
  if (!isObj(v)) {
    throw { code: 'BAD_REQUEST', message: '提取结果 fields 不是对象', status: 200 } as ApiError
  }
  const fields = {} as ExtractionFields
  for (const name of REQUIRED_FIELDS) {
    fields[name] = validateCandidateField(v[name], name)
  }
  return fields
}

function validateExtractionResult(v: unknown): ExtractionResult {
  if (!isObj(v)) {
    throw { code: 'BAD_REQUEST', message: '提取结果不是对象', status: 200 } as ApiError
  }
  const fields = validateExtractionFields(v.fields)
  if (!isArr(v.warnings) || !v.warnings.every(isStr)) {
    throw { code: 'BAD_REQUEST', message: '提取结果 warnings 不是数组', status: 200 } as ApiError
  }
  const warnings = [...v.warnings] as string[]
  return { fields, warnings }
}

function validateJobError(v: unknown): JobError | null {
  if (v === null) return null
  if (!isObj(v)) {
    throw { code: 'BAD_REQUEST', message: '任务 error 不合法', status: 200 } as ApiError
  }
  if (!isStr(v.code) || !v.code.trim()) {
    throw { code: 'BAD_REQUEST', message: '任务 error 缺少 code', status: 200 } as ApiError
  }
  if (!isStr(v.message) || !v.message.trim()) {
    throw { code: 'BAD_REQUEST', message: '任务 error 缺少 message', status: 200 } as ApiError
  }
  return { code: v.code, message: v.message }
}

function isTimestamp(value: unknown): value is string {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value) &&
    verificationDateError(value.slice(0, 10)) === null && Number.isFinite(Date.parse(value))
}

const VALID_STATUSES: ExtractionStatus[] = ['queued', 'processing', 'succeeded', 'failed']

export function validateExtractionJob(v: unknown): ExtractionJob {
  if (!isObj(v)) {
    throw { code: 'BAD_REQUEST', message: '提取任务响应不是对象', status: 200 } as ApiError
  }
  if (!isResourceId(v.id)) {
    throw { code: 'BAD_REQUEST', message: '提取任务缺少 id', status: 200 } as ApiError
  }
  if (!isResourceId(v.itemId)) {
    throw { code: 'BAD_REQUEST', message: '提取任务缺少 itemId', status: 200 } as ApiError
  }
  if (typeof v.itemRevision !== 'number' || !Number.isSafeInteger(v.itemRevision) || v.itemRevision < 1) {
    throw { code: 'BAD_REQUEST', message: '提取任务 itemRevision 不合法', status: 200 } as ApiError
  }
  if (!isStr(v.status) || !VALID_STATUSES.includes(v.status as ExtractionStatus)) {
    throw { code: 'BAD_REQUEST', message: '提取任务 status 不合法', status: 200 } as ApiError
  }
  if (!isTimestamp(v.createdAt)) {
    throw { code: 'BAD_REQUEST', message: '提取任务缺少 createdAt', status: 200 } as ApiError
  }
  if (!isTimestamp(v.updatedAt)) {
    throw { code: 'BAD_REQUEST', message: '提取任务缺少 updatedAt', status: 200 } as ApiError
  }
  const status = v.status as ExtractionStatus
  if ((status === 'succeeded' && (v.result === null || v.error !== null)) ||
      (status === 'failed' && (v.result !== null || v.error === null)) ||
      ((status === 'queued' || status === 'processing') && (v.result !== null || v.error !== null))) {
    throw { code: 'BAD_REQUEST', message: '提取任务状态与 result/error 不一致', status: 200 } as ApiError
  }
  const result = status === 'succeeded' ? validateExtractionResult(v.result) : null
  const error = validateJobError(v.error)
  return {
    id: v.id,
    itemId: v.itemId,
    itemRevision: v.itemRevision,
    status,
    result,
    error,
    createdAt: v.createdAt,
    updatedAt: v.updatedAt,
  }
}

// ---------- API 调用 ----------

export async function createExtraction(
  itemId: string,
  request: ExtractionRequest,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<ExtractionJob> {
  if (!isResourceId(itemId) || !Number.isSafeInteger(request.expectedRevision) || request.expectedRevision < 1 ||
      !Array.isArray(request.fileIds) || request.fileIds.length < 1 || request.fileIds.length > 5 ||
      !request.fileIds.every(isResourceId) || new Set(request.fileIds).size !== request.fileIds.length) {
    throw { code: 'VALIDATION_ERROR', message: '请选择同一物品的 1–5 份不同凭证并获取有效版本', status: 422 } as ApiError
  }
  const payload: ExtractionRequest = { expectedRevision: request.expectedRevision, fileIds: [...request.fileIds] }
  const { data } = await httpPost<ExtractionJob>(
    `/items/${encodeURIComponent(itemId)}/extractions`,
    payload,
    { idempotencyKey, signal },
  )
  const job = validateExtractionJob(data)
  if (job.itemId !== itemId || job.itemRevision !== payload.expectedRevision) {
    throw { code: 'BAD_REQUEST', message: '提取任务不属于本次物品版本', status: 200 } as ApiError
  }
  if (job.result && CANDIDATE_FIELD_NAMES.some((name) => job.result!.fields[name].evidence.some((entry) => !payload.fileIds.includes(entry.fileId)))) {
    throw { code: 'BAD_REQUEST', message: '提取原文引用了未选择的凭证', status: 200 } as ApiError
  }
  return job
}

export async function fetchExtractionJob(
  jobId: string,
  signal?: AbortSignal,
): Promise<ExtractionJob> {
  if (!isResourceId(jobId)) throw { code: 'BAD_REQUEST', message: '提取任务 ID 无效', status: 400 } as ApiError
  const { data } = await httpGet<ExtractionJob>(
    `/extractions/${encodeURIComponent(jobId)}`,
    { signal },
  )
  const job = validateExtractionJob(data)
  if (job.id !== jobId) throw { code: 'BAD_REQUEST', message: '查询返回了其他提取任务', status: 200 } as ApiError
  return job
}
