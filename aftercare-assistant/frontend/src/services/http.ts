// HTTP 请求封装：原生 fetch + 响应解包 + 错误转换
//
// 不 import Pinia 或 Vue。不安装额外依赖。
// 所有请求使用 credentials: 'include'（会话 cookie）。
// 基础路径 /api/v1，开发时由 Vite 代理到 http://127.0.0.1:8000。

import type { ApiError, ApiErrorCode } from '@/types/api'

const BASE_URL = '/api/v1'
const JSON_TIMEOUT_MS = 30_000
const FILE_TIMEOUT_MS = 90_000

/** 生成 UUID v4 格式的幂等键 */
export function generateIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) {
    return crypto.randomUUID()
  }
  const hex = '0123456789abcdef'
  let s = ''
  for (let i = 0; i < 36; i++) {
    if (i === 8 || i === 13 || i === 18 || i === 23) {
      s += '-'
    } else if (i === 14) {
      s += '4'
    } else {
      s += hex[Math.floor(Math.random() * 16)]
    }
  }
  return s
}

// ---------- 错误转换 ----------

const CODE_MAP: Record<number, ApiErrorCode> = {
  400: 'BAD_REQUEST',
  401: 'UNAUTHENTICATED',
  403: 'FORBIDDEN',
  404: 'NOT_FOUND',
  409: 'REVISION_CONFLICT',
  410: 'EXPORT_EXPIRED',
  413: 'FILE_TOO_LARGE',
  415: 'UNSUPPORTED_FILE_TYPE',
  422: 'VALIDATION_ERROR',
  429: 'RATE_LIMITED',
  500: 'INTERNAL_ERROR',
  503: 'AI_UNAVAILABLE',
}

function mapErrorCode(status: number, bodyCode: string | undefined): ApiErrorCode {
  if (bodyCode) {
    const known: ApiErrorCode[] = [
      'REVISION_CONFLICT', 'VALIDATION_ERROR', 'FILE_TOO_LARGE',
      'UNSUPPORTED_FILE_TYPE', 'RATE_LIMITED', 'IDEMPOTENCY_CONFLICT',
      'REQUEST_IN_PROGRESS', 'JOB_IN_PROGRESS', 'RESOURCE_REMOVED', 'ITEM_LIMIT_REACHED',
      'AI_UNAVAILABLE', 'EXPORT_NOT_READY', 'EXPORT_EXPIRED',
      'UNAUTHENTICATED', 'NOT_FOUND', 'BAD_REQUEST',
      'INTERNAL_ERROR', 'FORBIDDEN', 'KEY_MANAGED_EXTERNALLY', 'KEY_STORAGE_UNAVAILABLE',
    ]
    if (known.includes(bodyCode as ApiErrorCode)) {
      return bodyCode as ApiErrorCode
    }
  }
  return CODE_MAP[status] ?? 'UNKNOWN_ERROR'
}

function makeNetworkError(message: string): ApiError {
  return { code: 'NETWORK_ERROR', message, status: 0 }
}

// ---------- envelope 校验 ----------

function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

function validateSuccessEnvelope(json: unknown): { data: unknown; requestId: string } {
  if (!isObject(json)) {
    throw { code: 'BAD_REQUEST', message: '响应不是合法 JSON 对象', status: 200 } as ApiError
  }
  if (!('data' in json)) {
    throw { code: 'BAD_REQUEST', message: '响应缺少 data 字段', status: 200 } as ApiError
  }
  if (!('requestId' in json) || typeof json.requestId !== 'string') {
    throw { code: 'BAD_REQUEST', message: '响应缺少 requestId 字段', status: 200 } as ApiError
  }
  return { data: json.data, requestId: json.requestId as string }
}

function validateErrorEnvelope(json: unknown, status: number, headers?: Pick<Headers, 'get'>): ApiError {
  if (!isObject(json)) {
    return { code: mapErrorCode(status, undefined), message: `请求失败（${status}），且错误响应格式不合法`, status }
  }
  const err = (json as { error?: unknown }).error
  if (!isObject(err)) {
    return { code: mapErrorCode(status, undefined), message: `请求失败（${status}），且缺少 error 结构`, status }
  }
  const code = typeof err.code === 'string' ? err.code : undefined
  const message = typeof err.message === 'string' ? err.message : `请求失败（${status}）`
  const fieldErrors = isObject(err.fieldErrors)
    ? Object.fromEntries(Object.entries(err.fieldErrors).filter(([, v]) => typeof v === 'string')) as Record<string, string>
    : undefined
  const details = isObject(err.details) ? err.details as Record<string, unknown> : undefined
  const requestId = typeof json.requestId === 'string' ? json.requestId : undefined
  const apiError: ApiError = {
    code: mapErrorCode(status, code),
    message,
    status,
    fieldErrors,
    details,
    requestId,
  }
  if (status === 429) {
    const retryAfter = readRetryAfter(headers?.get('retry-after') ?? null)
    if (retryAfter !== undefined) apiError.retryAfter = retryAfter
  }
  return apiError
}

// ---------- 请求选项 ----------

export interface RequestOptions {
  signal?: AbortSignal
  idempotencyKey?: string
  headers?: Record<string, string>
  /** 完整请求（含响应体）的等待上限；不启用自动重试。 */
  timeoutMs?: number
}

function readRetryAfter(value: string | null): number | undefined {
  if (!value?.trim()) return undefined
  const raw = value.trim()
  if (!/^\d+$/.test(raw) && !/GMT$/i.test(raw)) return undefined
  const seconds = /^\d+$/.test(raw) ? Number(raw) : Math.max(0, (Date.parse(raw) - Date.now()) / 1000)
  if (!Number.isFinite(seconds) || seconds < 0 || seconds > Number.MAX_SAFE_INTEGER / 1000) return undefined
  return Math.ceil(seconds)
}

const retryLimits = new Map<string, { until: number; error: ApiError }>()

function checkRetryLimit(path: string, method: string): void {
  const key = `${method} ${path}`
  const limit = retryLimits.get(key)
  if (!limit) return
  const remaining = Math.ceil((limit.until - Date.now()) / 1000)
  if (remaining <= 0) { retryLimits.delete(key); return }
  throw { ...limit.error, retryAfter: remaining, message: `请求频率过高，请在 ${remaining} 秒后重试` } as ApiError
}

function responseError(json: unknown, resp: Response, path: string, method: string): ApiError {
  const error = validateErrorEnvelope(json, resp.status, resp.headers)
  if (error.status === 429 && error.retryAfter !== undefined) {
    for (const [key, limit] of retryLimits) {
      if (limit.until <= Date.now()) retryLimits.delete(key)
    }
    if (error.retryAfter > 0) {
      retryLimits.set(`${method} ${path}`, { until: Date.now() + error.retryAfter * 1000, error })
      error.message = `${error.message}；请在 ${error.retryAfter} 秒后重试`
    }
  }
  return error
}

function interruptedRequest(method: string, reason: 'timeout' | 'cancel' | 'network'): ApiError {
  const message = reason === 'timeout' ? '请求等待超时' : reason === 'cancel' ? '请求已取消' : '网络连接失败'
  if (method === 'GET') return makeNetworkError(reason === 'network' ? '网络连接失败，请检查网络后重试' : message)
  const recovery = method === 'PATCH' ? '请重新获取最新资料后核对' : '请保留当前输入并重试原操作以核实结果'
  return makeNetworkError(`${message}，服务端处理结果尚未确认；${recovery}`)
}

/** 取消及超时都只结束客户端等待，不推定服务器已经回滚。 */
async function withDeadline<T>(
  path: string,
  method: string,
  opts: RequestOptions | undefined,
  defaultTimeout: number,
  run: (signal: AbortSignal, ensureActive: () => void) => Promise<T>,
): Promise<T> {
  if (opts?.signal?.aborted) throw interruptedRequest(method, 'cancel')
  checkRetryLimit(path, method)
  const controller = new AbortController()
  const timeoutMs = opts?.timeoutMs !== undefined && Number.isFinite(opts.timeoutMs) && opts.timeoutMs > 0
    ? Math.min(opts.timeoutMs, 2_147_483_647) : defaultTimeout
  let stoppedError: ApiError | null = null
  let rejectStopped: (error: ApiError) => void = () => {}
  const stopped = new Promise<never>((_resolve, reject) => { rejectStopped = reject })
  const stop = (reason: 'timeout' | 'cancel') => {
    if (stoppedError) return
    stoppedError = interruptedRequest(method, reason)
    rejectStopped(stoppedError)
    controller.abort()
  }
  const onAbort = () => stop('cancel')
  opts?.signal?.addEventListener('abort', onAbort, { once: true })
  const timer = setTimeout(() => stop('timeout'), timeoutMs)
  const ensureActive = () => { if (stoppedError) throw stoppedError }
  try {
    // race 也能释放忽略 AbortSignal 的测试替身/传输适配器；旧结果不返回调用方。
    return await Promise.race([run(controller.signal, ensureActive), stopped])
  } finally {
    clearTimeout(timer)
    opts?.signal?.removeEventListener('abort', onAbort)
  }
}

async function fetchResponse(url: string, init: RequestInit, method: string, ensureActive: () => void): Promise<Response> {
  try {
    const response = await fetch(url, init)
    ensureActive()
    return response
  } catch {
    ensureActive()
    throw interruptedRequest(method, 'network')
  }
}

async function readJsonResponse<T>(resp: Response, path: string, method: string, ensureActive: () => void): Promise<{ data: T; requestId: string }> {
  if (resp.status === 204) {
    return { data: undefined as T, requestId: resp.headers.get('x-request-id') ?? '' }
  }
  const contentType = resp.headers.get('content-type') ?? ''
  if (!contentType.toLowerCase().includes('application/json')) {
    throw { code: mapErrorCode(resp.status, undefined), message: `服务返回了非 JSON 响应（${resp.status}）`, status: resp.status } as ApiError
  }
  let json: unknown
  try { json = await resp.json() }
  catch {
    ensureActive()
    throw { code: mapErrorCode(resp.status, undefined), message: '响应体读取失败', status: resp.status } as ApiError
  }
  ensureActive()
  if (!resp.ok) throw responseError(json, resp, path, method)
  const envelope = validateSuccessEnvelope(json)
  return { data: envelope.data as T, requestId: envelope.requestId }
}

// ---------- JSON 请求 ----------

export async function httpGet<T>(path: string, opts?: RequestOptions): Promise<{ data: T; requestId: string }> {
  return request<T>(path, 'GET', undefined, opts)
}

export async function httpPost<T>(
  path: string,
  body: unknown,
  opts?: RequestOptions,
): Promise<{ data: T; requestId: string }> {
  return request<T>(path, 'POST', body, opts)
}

export async function httpPatch<T>(
  path: string,
  body: unknown,
  opts?: RequestOptions,
): Promise<{ data: T; requestId: string }> {
  return request<T>(path, 'PATCH', body, opts)
}

export async function httpPut<T>(
  path: string,
  body: unknown,
  opts?: RequestOptions,
): Promise<{ data: T; requestId: string }> {
  return request<T>(path, 'PUT', body, opts)
}

export async function httpDelete<T>(
  path: string,
  opts?: RequestOptions,
  body?: unknown,
): Promise<{ data: T; requestId: string }> {
  return request<T>(path, 'DELETE', body, opts)
}

async function request<T>(
  path: string,
  method: string,
  body: unknown,
  opts?: RequestOptions,
): Promise<{ data: T; requestId: string }> {
  const url = `${BASE_URL}${path}`
  const headers: Record<string, string> = {
    ...opts?.headers,
  }
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }
  if (opts?.idempotencyKey) {
    headers['Idempotency-Key'] = opts.idempotencyKey
  }

  return withDeadline(path, method, opts, JSON_TIMEOUT_MS, async (signal, ensureActive) => {
    const resp = await fetchResponse(url, {
      method,
      headers,
      credentials: 'include',
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    }, method, ensureActive)
    return readJsonResponse<T>(resp, path, method, ensureActive)
  })
}

// ---------- 文件上传（multipart/form-data） ----------

export async function httpUpload<T>(
  path: string,
  formData: FormData,
  opts?: RequestOptions,
): Promise<{ data: T; requestId: string }> {
  const url = `${BASE_URL}${path}`
  const headers: Record<string, string> = { ...opts?.headers }
  if (opts?.idempotencyKey) {
    headers['Idempotency-Key'] = opts.idempotencyKey
  }

  return withDeadline(path, 'POST', opts, FILE_TIMEOUT_MS, async (signal, ensureActive) => {
    const resp = await fetchResponse(url, {
      method: 'POST',
      headers,
      credentials: 'include',
      body: formData,
      signal,
    }, 'POST', ensureActive)
    return readJsonResponse<T>(resp, path, 'POST', ensureActive)
  })
}

// ---------- 文件下载（二进制 Blob） ----------

export async function httpDownload(
  path: string,
  opts?: RequestOptions,
): Promise<Blob> {
  const result = await httpDownloadWithMetadata(path, opts)
  return result.blob
}

export interface DownloadResponse {
  blob: Blob
  contentType: string
  contentDisposition: string | null
}

export async function httpDownloadWithMetadata(
  path: string,
  opts?: RequestOptions,
): Promise<DownloadResponse> {
  const url = `${BASE_URL}${path}`
  const headers: Record<string, string> = { ...opts?.headers }
  if (opts?.idempotencyKey) {
    headers['Idempotency-Key'] = opts.idempotencyKey
  }
  return withDeadline(path, 'GET', opts, FILE_TIMEOUT_MS, async (signal, ensureActive) => {
    const resp = await fetchResponse(url, {
      method: 'GET',
      headers,
      credentials: 'include',
      signal,
    }, 'GET', ensureActive)
    const contentType = resp.headers.get('content-type') ?? ''
    if (!resp.ok) {
      if (contentType.toLowerCase().includes('application/json')) {
        let json: unknown
        try {
          json = await resp.json()
        } catch {
          ensureActive()
          throw { code: mapErrorCode(resp.status, undefined), message: '响应体读取失败', status: resp.status } as ApiError
        }
        ensureActive()
        throw responseError(json, resp, path, 'GET')
      }
      throw {
        code: mapErrorCode(resp.status, undefined),
        message: `下载失败（${resp.status}）`,
        status: resp.status,
      } as ApiError
    }

    let blob: Blob
    try {
      blob = await resp.blob()
    } catch {
      ensureActive()
      throw makeNetworkError('响应体读取失败')
    }
    ensureActive()
    return { blob, contentType, contentDisposition: resp.headers.get('content-disposition') }
  })
}
