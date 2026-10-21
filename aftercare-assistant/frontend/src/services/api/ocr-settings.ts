// Only return configuration state. The key is sent to the backend without local persistence.
import type { ApiError } from '@/types/api'
import { httpDelete, httpGet, httpPut } from '@/services/http'

export interface OcrKeyStatus {
  configured: boolean
}

const PATH = '/settings/ocr-key'

function validateStatus(value: unknown, expected?: boolean): OcrKeyStatus {
  if (
    typeof value !== 'object' || value === null || Array.isArray(value) ||
    !('configured' in value) || typeof value.configured !== 'boolean' ||
    (expected !== undefined && value.configured !== expected)
  ) {
    throw { code: 'BAD_REQUEST', message: 'OCR 配置状态响应无效，请重新查询状态', status: 200 } as ApiError
  }
  return { configured: value.configured }
}

export async function fetchOcrKeyStatus(): Promise<OcrKeyStatus> {
  const { data } = await httpGet<unknown>(PATH)
  return validateStatus(data)
}

export async function saveOcrKey(apiKey: string): Promise<OcrKeyStatus> {
  const key = typeof apiKey === 'string' ? apiKey.trim() : ''
  if (!/^[\x21-\x7e]{8,512}$/.test(key)) {
    throw {
      code: 'VALIDATION_ERROR', message: 'API Key 必须为 8–512 位可见 ASCII 字符', status: 422,
      fieldErrors: { apiKey: '请输入 8–512 位可见 ASCII 字符' },
    } as ApiError
  }
  const { data } = await httpPut<unknown>(PATH, { apiKey: key })
  return validateStatus(data, true)
}

export async function deleteOcrKey(): Promise<OcrKeyStatus> {
  const { data } = await httpDelete<unknown>(PATH)
  return validateStatus(data, false)
}
