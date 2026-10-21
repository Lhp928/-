// API 确认服务：用户核对字段并明确确认
//
// 不 import Pinia 或 Vue。调用方负责传入 Idempotency-Key。
// 成功返回完整 Item，由 store 更新。

import type { Item } from '@/types/item'
import type { ItemDTO, ApiError } from '@/types/api'
import type { ConfirmRequest } from '@/types/extraction'
import { CANDIDATE_FIELD_NAMES } from '@/types/extraction'
import { httpPost } from '@/services/http'
import { mapItemDTO, validateItemDTO } from './items'
import { confirmationFieldError, isResourceId } from '@/utils/verification'

export function validateConfirmRequest(request: ConfirmRequest): void {
  if (!request || !Number.isSafeInteger(request.expectedRevision) || request.expectedRevision < 1 ||
      !request.fields || typeof request.fields !== 'object' || Array.isArray(request.fields)) {
    throw { code: 'VALIDATION_ERROR', message: '核对请求缺少有效版本或完整字段', status: 422 } as ApiError
  }
  const fieldErrors: Record<string, string> = {}
  for (const name of CANDIDATE_FIELD_NAMES) {
    const error = confirmationFieldError(name, request.fields[name])
    if (error) fieldErrors[name] = error
  }
  if (Object.keys(fieldErrors).length) {
    throw { code: 'VALIDATION_ERROR', message: '请检查核对字段', fieldErrors, status: 422 } as ApiError
  }
  if ((request.extractionJobId !== null && !isResourceId(request.extractionJobId)) ||
      !Array.isArray(request.usedSuggestionFields) ||
      request.usedSuggestionFields.some((name) => !CANDIDATE_FIELD_NAMES.includes(name)) ||
      new Set(request.usedSuggestionFields).size !== request.usedSuggestionFields.length ||
      (request.usedSuggestionFields.length > 0 && request.extractionJobId === null)) {
    throw { code: 'VALIDATION_ERROR', message: '采用的候选字段必须关联有效提取任务', status: 422 } as ApiError
  }
}

export async function confirmItem(
  itemId: string,
  request: ConfirmRequest,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<Item> {
  if (!isResourceId(itemId)) throw { code: 'BAD_REQUEST', message: '物品 ID 无效', status: 400 } as ApiError
  validateConfirmRequest(request)
  // 只发送契约字段，避免展示模型/只读元信息随草稿传入。
  const fields = Object.fromEntries(CANDIDATE_FIELD_NAMES.map((name) => [name, request.fields[name]])) as unknown as ConfirmRequest['fields']
  const payload: ConfirmRequest = {
    expectedRevision: request.expectedRevision,
    fields,
    extractionJobId: request.extractionJobId,
    usedSuggestionFields: [...request.usedSuggestionFields],
  }
  const { data } = await httpPost<ItemDTO>(
    `/items/${encodeURIComponent(itemId)}/confirm`,
    payload,
    { idempotencyKey, signal },
  )
  const item = validateItemDTO(data)
  if (item.id !== itemId || item.status !== 'confirmed' || item.revision !== payload.expectedRevision + 1) {
    throw { code: 'BAD_REQUEST', message: '核对响应与本次操作不一致，请重新获取最新资料', status: 200 } as ApiError
  }
  return mapItemDTO(item)
}
