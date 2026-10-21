// 导出 API：校验任务响应、请求归属及下载文件；不依赖 Pinia 或 Vue。
import type { ExportDownload, ExportJob, ExportRequest, ExportStatus } from '@/types/export'
import type { JobError } from '@/types/extraction'
import type { ApiError } from '@/types/api'
import { isResourceId, verificationDateError } from '@/utils/verification'
import { httpPost, httpGet, httpDownloadWithMetadata } from '@/services/http'

const badResponse = (message: string): ApiError => ({ code: 'BAD_REQUEST', message, status: 200 })

function isObj(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

function validateJobError(v: unknown): JobError | null {
  if (v === null) return null
  if (!isObj(v) || typeof v.code !== 'string' || !v.code.trim() ||
      typeof v.message !== 'string' || !v.message.trim()) {
    throw badResponse('导出任务 error 缺少有效的 code/message')
  }
  return { code: v.code, message: v.message }
}

function isUtcTimestamp(value: unknown): value is string {
  return typeof value === 'string' &&
    /^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?Z$/.test(value) &&
    verificationDateError(value.slice(0, 10)) === null && Number.isFinite(Date.parse(value))
}

const VALID_STATUSES: ExportStatus[] = ['queued', 'processing', 'succeeded', 'failed']

export function validateExportJob(v: unknown): ExportJob {
  if (!isObj(v)) throw badResponse('导出任务响应不是对象')
  if (!isResourceId(v.id)) throw badResponse('导出任务缺少有效 id')
  if (!isResourceId(v.itemId)) throw badResponse('导出任务缺少有效 itemId')
  if (typeof v.itemRevision !== 'number' || !Number.isSafeInteger(v.itemRevision) || v.itemRevision < 1) {
    throw badResponse('导出任务 itemRevision 不合法')
  }
  if (typeof v.status !== 'string' || !VALID_STATUSES.includes(v.status as ExportStatus)) {
    throw badResponse('导出任务 status 不合法')
  }
  if (!isUtcTimestamp(v.createdAt) || !isUtcTimestamp(v.updatedAt)) {
    throw badResponse('导出任务创建或更新时间不是有效 UTC 时间戳')
  }
  const status = v.status as ExportStatus
  const error = validateJobError(v.error)
  if ((status === 'failed') !== (error !== null)) {
    throw badResponse('导出任务状态与 error 不一致')
  }
  if (status === 'succeeded' ? !isUtcTimestamp(v.expiresAt) : v.expiresAt !== null) {
    throw badResponse('导出任务状态与 expiresAt 不一致')
  }
  return {
    id: v.id, itemId: v.itemId, itemRevision: v.itemRevision, status, error,
    createdAt: v.createdAt, updatedAt: v.updatedAt, expiresAt: v.expiresAt as string | null,
  }
}

export async function createExport(
  itemId: string,
  request: ExportRequest,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<ExportJob> {
  if (!isResourceId(itemId) || !isObj(request) || !Number.isSafeInteger(request.expectedRevision) ||
      request.expectedRevision < 1 || request.format !== 'zip' || !idempotencyKey?.trim()) {
    throw { code: 'VALIDATION_ERROR', message: '请提供有效的物品版本与 ZIP 导出参数', status: 422 } as ApiError
  }
  const payload: ExportRequest = { expectedRevision: request.expectedRevision, format: 'zip' }
  const { data } = await httpPost<ExportJob>(
    `/items/${encodeURIComponent(itemId)}/exports`, payload, { idempotencyKey, signal },
  )
  const job = validateExportJob(data)
  if (job.itemId !== itemId || job.itemRevision !== payload.expectedRevision) {
    throw badResponse('返回的导出任务不属于本次物品版本')
  }
  return job
}

export async function fetchExportJob(jobId: string, signal?: AbortSignal): Promise<ExportJob> {
  if (!isResourceId(jobId)) throw { code: 'BAD_REQUEST', message: '导出任务 ID 无效', status: 400 } as ApiError
  const { data } = await httpGet<ExportJob>(`/exports/${encodeURIComponent(jobId)}`, { signal })
  const job = validateExportJob(data)
  if (job.id !== jobId) throw badResponse('查询返回了其他导出任务')
  return job
}

const FALLBACK_FILENAME = '售后有据-证据包.zip'

function zipFilename(disposition: string | null): string {
  if (!disposition) return FALLBACK_FILENAME
  let filename = ''
  const encoded = /(?:^|;)\s*filename\*\s*=\s*(?:"([^"]*)"|([^;]*))/i.exec(disposition)
  const encodedValue = (encoded?.[1] ?? encoded?.[2] ?? '').trim()
  const utf8 = /^UTF-8'[^']*'(.*)$/i.exec(encodedValue)
  if (utf8?.[1]) {
    try { filename = decodeURIComponent(utf8[1]) } catch { /* 尝试普通 filename，或使用固定名称。 */ }
  }
  if (!filename) {
    const plain = /(?:^|;)\s*filename\s*=\s*(?:"((?:\\.|[^"\\])*)"|([^;]*))/i.exec(disposition)
    filename = (plain?.[1] ?? plain?.[2] ?? '').replace(/\\(["\\])/g, '$1').trim()
  }
  // 下载建议名只保留最后一个路径片段，移除控制字符及双向文字控制符。
  filename = filename.split(/[/\\]/).at(-1) ?? ''
  filename = Array.from(filename).filter((character) => {
    const code = character.codePointAt(0) ?? 0
    return code > 31 && !(code >= 127 && code <= 159) && code !== 0x061c &&
      code !== 0x200e && code !== 0x200f && !(code >= 0x202a && code <= 0x202e) &&
      !(code >= 0x2066 && code <= 0x2069) && code !== 0xfeff
  }).join('').replace(/[<>:"|?*]/g, '_').trim().replace(/^\.+/, '')
  if (!/\.zip$/i.test(filename)) return FALLBACK_FILENAME
  const stem = filename.slice(0, -4).trim().replace(/[. ]+$/, '')
  if (!stem || /^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])$/i.test(stem)) return FALLBACK_FILENAME
  return `${Array.from(stem).slice(0, 100).join('')}.zip`
}

export async function fetchExportDownload(jobId: string, signal?: AbortSignal): Promise<ExportDownload> {
  if (!isResourceId(jobId)) throw { code: 'BAD_REQUEST', message: '导出任务 ID 无效', status: 400 } as ApiError
  const { blob, contentType, contentDisposition } = await httpDownloadWithMetadata(
    `/exports/${encodeURIComponent(jobId)}/content`, { signal },
  )
  if (contentType.split(';')[0]?.trim().toLowerCase() !== 'application/zip') {
    throw badResponse('服务端未返回 ZIP 文件，请重试；错误页面未下载')
  }
  let header: Uint8Array
  try {
    header = new Uint8Array(await blob.slice(0, 4).arrayBuffer())
  } catch {
    throw { code: 'NETWORK_ERROR', message: '下载内容读取失败，请重试', status: 0 } as ApiError
  }
  if (signal?.aborted) throw { code: 'NETWORK_ERROR', message: '请求已取消', status: 0 } as ApiError
  // 只检查 ZIP 标识，不在前端解压或声称已经验证归档内容。
  const zipHeader = header.length === 4 && header[0] === 0x50 && header[1] === 0x4b &&
    ((header[2] === 3 && header[3] === 4) || (header[2] === 5 && header[3] === 6) ||
      (header[2] === 7 && header[3] === 8))
  if (!zipHeader) throw badResponse('下载内容不是有效的 ZIP 数据，请重试')
  return { blob, filename: zipFilename(contentDisposition) }
}

/** 兼容只需要 Blob 的调用；所有导出下载都经过同一组校验。 */
export async function fetchExportContent(jobId: string, signal?: AbortSignal): Promise<Blob> {
  return (await fetchExportDownload(jobId, signal)).blob
}
