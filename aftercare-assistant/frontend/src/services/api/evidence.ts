// API 凭证服务：上传图片和获取原文件
//
// 不 import Pinia 或 Vue。调用方负责传入 Idempotency-Key 和 expectedRevision。

import type { Item } from '@/types/item'
import type { EvidenceKind } from '@/types/item'
import type { UploadFileResponse } from '@/types/api'
import type { ApiError } from '@/types/api'
import { httpUpload, httpDownload, httpDelete } from '@/services/http'
import { isResourceId } from '@/utils/verification'
import { mapItemDTO, validateItemDTO } from './items'

export interface UploadEvidenceResult {
  file: Item['files'][number]
  item: Item
}

function validateUploadResponse(v: unknown): UploadFileResponse {
  if (typeof v !== 'object' || v === null) {
    throw { code: 'BAD_REQUEST', message: '上传响应不是对象', status: 200 } as ApiError
  }
  const o = v as Record<string, unknown>
  if (typeof o.file !== 'object' || o.file === null) {
    throw { code: 'BAD_REQUEST', message: '上传响应缺少 file', status: 200 } as ApiError
  }
  if (!o.item) {
    throw { code: 'BAD_REQUEST', message: '上传响应缺少 item', status: 200 } as ApiError
  }
  return {
    file: o.file as UploadFileResponse['file'],
    item: validateItemDTO(o.item),
  }
}

export async function uploadEvidenceFile(
  itemId: string,
  file: File,
  kind: EvidenceKind,
  expectedRevision: number,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<UploadEvidenceResult> {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('kind', kind)
  formData.append('expectedRevision', String(expectedRevision))

  const { data } = await httpUpload<UploadFileResponse>(
    `/items/${encodeURIComponent(itemId)}/files`,
    formData,
    { idempotencyKey, signal },
  )

  const validated = validateUploadResponse(data)

  return {
    file: {
      id: validated.file.id,
      name: validated.file.name,
      kind: validated.file.kind,
      mimeType: validated.file.mimeType,
      sizeBytes: validated.file.sizeBytes,
      sha256: validated.file.sha256,
      uploadedAt: validated.file.uploadedAt,
    },
    item: mapItemDTO(validated.item),
  }
}

export async function fetchEvidenceContent(
  itemId: string,
  fileId: string,
  signal?: AbortSignal,
): Promise<Blob> {
  return httpDownload(
    `/items/${encodeURIComponent(itemId)}/files/${encodeURIComponent(fileId)}/content`,
    { signal },
  )
}

export async function deleteEvidenceFile(
  itemId: string, fileId: string, expectedRevision: number, idempotencyKey: string,
): Promise<Item> {
  if (!isResourceId(itemId) || !isResourceId(fileId) || !Number.isSafeInteger(expectedRevision) || expectedRevision < 1) {
    throw { code: 'VALIDATION_ERROR', message: '凭证或物品版本无效，请重新获取资料', status: 422 } as ApiError
  }
  const { data } = await httpDelete<{ deletedFileId: string; item: unknown }>(
    `/items/${encodeURIComponent(itemId)}/files/${encodeURIComponent(fileId)}`,
    { idempotencyKey }, { expectedRevision },
  )
  if (!data || data.deletedFileId !== fileId) {
    throw { code: 'BAD_REQUEST', message: '删除响应与本次凭证不一致，请重新获取资料', status: 200 } as ApiError
  }
  const item = validateItemDTO(data.item)
  if (item.id !== itemId || item.revision !== expectedRevision + 1 || item.files.some(file => file.id === fileId)) {
    throw { code: 'BAD_REQUEST', message: '删除响应与本次物品版本不一致，请重新获取资料', status: 200 } as ApiError
  }
  return mapItemDTO(item)
}
