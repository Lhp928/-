// 真实 HTTP/service/Pinia 回归；仅替换网络和时钟，不复制超时/限流规则。
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { setImmediate as immediate } from 'node:timers/promises'
import { createJiti } from 'jiti'

const previousMode = globalThis.__FORCE_DATA_MODE
globalThis.__FORCE_DATA_MODE = 'api'
const jiti = createJiti(import.meta.url, { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } })
const http = await jiti.import('../src/services/http.ts')
const { isApiMode } = await jiti.import('../src/config/data-mode.ts')
const { createPinia, setActivePinia, disposePinia } = await jiti.import('pinia')
const { useItemsStore } = await jiti.import('../src/stores/items.ts')
const { useExtractionStore } = await jiti.import('../src/stores/extraction.ts')
const { useExportStore } = await jiti.import('../src/stores/export.ts')
const { createUploadOperation } = await jiti.import('../src/services/upload-operation.ts')
const { createConfirmationOperation } = await jiti.import('../src/services/confirmation-operation.ts')
const saved = { fetch: globalThis.fetch, setTimeout: globalThis.setTimeout, clearTimeout: globalThis.clearTimeout, now: Date.now }
let now = Date.parse('2026-10-14T00:00:00Z')
let timerId = 0
const timers = new Map()
Date.now = () => now
globalThis.setTimeout = (run, delay) => { const id = ++timerId; timers.set(id, { run, at: now + delay }); return id }
globalThis.clearTimeout = id => timers.delete(id)
let calls = []
let respond = () => json({})
globalThis.fetch = (url, init) => {
  const call = { url: String(url), method: init?.method, headers: init?.headers, body: init?.body, signal: init?.signal }
  calls.push(call)
  return respond(call)
}
let checks = 0
let pinia
function check(label, run) { run(); checks++; console.log(`✓ ${label}`) }
const flush = () => immediate()
async function advance(ms) {
  now += ms
  for (const [id, timer] of timers) {
    if (timer.at <= now && timers.delete(id)) timer.run()
  }
  await flush()
}
function json(data) { return new Response(JSON.stringify({ data, requestId: 'req_resilience' }), { headers: { 'content-type': 'application/json' } }) }
function rateLimited(header) { return new Response(JSON.stringify({ error: { code: 'RATE_LIMITED', message: '请求过于频繁', fieldErrors: {}, details: {} }, requestId: 'req_rate' }), { status: 429, headers: { 'content-type': 'application/json', 'retry-after': header } }) }
function deferred() { let resolve; const promise = new Promise(value => { resolve = value }); return { promise, resolve } }
const outcome = promise => promise.then(value => ({ value }), error => ({ error }))
function unknownWrite(error) {
  assert.equal(error.code, 'NETWORK_ERROR')
  assert.equal(error.status, 0)
  assert.match(error.message, /服务端处理结果尚未确认/)
}
const item = { id: 'item_1', name: '台灯', model: '', category: '家居', merchant: '', priceInCents: 0,
  purchaseDate: null, status: 'pending', source: 'manual', missing: '', quote: '', duration: '', deadline: null,
  icon: 'package', art: 'generic', files: [], events: [], revision: 1,
  createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z' }
const input = { name: '新物品', model: '', category: '家居', merchant: '', priceInCents: 0, purchaseDate: null, quote: '' }
const fields = { name: item.name, model: '', category: item.category, merchant: '', priceInCents: 0,
  purchaseDate: null, quote: '', duration: '', deadline: null }
function freshPinia() {
  if (pinia) disposePinia(pinia)
  pinia = createPinia(); setActivePinia(pinia)
  calls = []
}
async function readyItems() {
  freshPinia()
  respond = call => json(call.url.endsWith('/health') ? { status: 'ok', database: 'ok' } : { items: [item], counts: { all: 1, pending: 1, confirmed: 0 } })
  const store = useItemsStore()
  await store.initialize()
  assert.equal(store.status, 'ready')
  calls = []
  return store
}

try {
  check('独立恢复检查实际处于 API 模式', () => assert.equal(isApiMode(), true))
  const stalled = deferred()
  respond = () => stalled.promise
  const pending = outcome(http.httpPost('/review-timeout', { name: '保留输入' }, { idempotencyKey: 'timeout_key', timeoutMs: 10 }))
  await advance(10)
  const timedOut = await pending
  check('悬挂 POST 有界结束、abort 且没有自动重试', () => {
    unknownWrite(timedOut.error)
    assert.match(timedOut.error.message, /等待超时/)
    assert.equal(calls.length, 1)
    assert.equal(calls[0].signal.aborted, true)
    assert.equal(calls[0].headers['Idempotency-Key'], 'timeout_key')
  })
  stalled.resolve(json({ name: '迟到结果' })); await flush()

  const body = deferred()
  respond = () => ({ status: 200, ok: true, headers: new Headers({ 'content-type': 'application/json' }), json: () => body.promise })
  const reading = outcome(http.httpPost('/review-body-timeout', {}, { timeoutMs: 10 }))
  await flush(); await advance(10)
  const bodyResult = await reading
  check('JSON 响应体悬挂也计入同一等待上限', () => unknownWrite(bodyResult.error))
  body.resolve({ data: {}, requestId: 'late_body' }); await flush()

  respond = () => new Promise(() => {})
  const controller = new AbortController()
  const cancelling = outcome(http.httpPost('/review-cancel', {}, { signal: controller.signal }))
  controller.abort()
  const cancelled = await cancelling
  check('主动取消等待不假定服务端回滚', () => {
    unknownWrite(cancelled.error)
    assert.match(cancelled.error.message, /请求已取消/)
    assert.equal(calls.at(-1).signal.aborted, true)
  })
  const beforePreAbort = calls.length
  const preAborted = await outcome(http.httpPost('/review-pre-abort', {}, { signal: controller.signal }))
  check('已取消信号不再发送 POST', () => { unknownWrite(preAborted.error); assert.equal(calls.length, beforePreAbort) })

  respond = () => ({ status: 200, ok: true, headers: new Headers({ 'content-type': 'application/zip' }), blob: () => new Promise(() => {}) })
  const download = outcome(http.httpDownload('/review-stalled-download', { timeoutMs: 10 }))
  await flush(); await advance(10)
  const downloadResult = await download
  check('二进制响应体也能有界退出', () => {
    assert.equal(downloadResult.error.code, 'NETWORK_ERROR')
    assert.match(downloadResult.error.message, /等待超时/)
    assert.equal(calls.at(-1).signal.aborted, true)
  })

  let store = await readyItems()
  const oldAdd = deferred()
  respond = () => oldAdd.promise
  const beforeAdd = JSON.stringify(store.items)
  const adding = store.add(input, 'add_original_key')
  const firstAdd = calls.at(-1)
  check('新增在等待期间仍拒绝并发写入', () => assert.equal(store.saving, true))
  await advance(30_000)
  const addTimeout = await adding
  check('新增超时释放保存锁、保留旧状态和未知结果提示', () => {
    assert.equal(addTimeout.ok, false); unknownWrite(addTimeout.error)
    assert.equal(store.saving, false); assert.equal(JSON.stringify(store.items), beforeAdd)
    assert.equal(calls.length, 1)
  })
  respond = () => json({ ...item, ...input, id: 'item_2' })
  const retriedAdd = await store.add(input, 'add_original_key')
  check('新增手动重试发送相同 key 和 payload', () => {
    assert.equal(retriedAdd.ok, true)
    assert.equal(calls.at(-1).headers['Idempotency-Key'], firstAdd.headers['Idempotency-Key'])
    assert.equal(calls.at(-1).body, firstAdd.body)
    assert.equal(store.items.length, 2)
  })
  const afterAdd = JSON.stringify(store.items)
  oldAdd.resolve(json({ ...item, id: 'unexpected_late_item' })); await flush()
  check('超时后的旧新增响应不污染已成功状态', () => assert.equal(JSON.stringify(store.items), afterAdd))

  store = await readyItems()
  respond = () => new Promise(() => {})
  const beforePatch = JSON.stringify(store.items)
  const patching = store.update(item.id, { name: '改名' })
  await advance(30_000)
  const patchTimeout = await patching
  check('PATCH 超时保持 revision，要求重新核对而非宣称失败', () => {
    assert.equal(patchTimeout.ok, false); unknownWrite(patchTimeout.error)
    assert.match(patchTimeout.error.message, /重新获取最新资料/)
    assert.equal(store.saving, false); assert.equal(JSON.stringify(store.items), beforePatch)
  })

  store = await readyItems()
  const file = new File(['合成凭证'], '中文凭证.png', { type: 'image/png' })
  const uploadOperation = createUploadOperation()
  const firstUpload = uploadOperation.get(item.id, file, 'receipt', 1)
  respond = () => new Promise(() => {})
  const uploading = store.uploadEvidence(firstUpload.itemId, firstUpload.file, firstUpload.kind, firstUpload.expectedRevision, firstUpload.key)
  await advance(90_000)
  const uploadTimeout = await uploading
  check('上传超时释放锁且不添加文件或修改版本', () => {
    assert.equal(uploadTimeout.ok, false); unknownWrite(uploadTimeout.error)
    assert.equal(store.uploading, false); assert.equal(store.items[0].revision, 1); assert.equal(store.items[0].files.length, 0)
  })
  const retryUpload = uploadOperation.get(item.id, file, 'receipt', 9)
  const evidence = { id: 'file_1', name: file.name, kind: 'receipt', mimeType: 'image/png', sizeBytes: file.size, sha256: 'a'.repeat(64), uploadedAt: item.createdAt }
  respond = () => json({ file: evidence, item: { ...item, files: [evidence], revision: 2 } })
  const uploadRetry = await store.uploadEvidence(retryUpload.itemId, retryUpload.file, retryUpload.kind, retryUpload.expectedRevision, retryUpload.key)
  check('上传未知结果重试保留真实 File、key 和原 revision', () => {
    assert.equal(uploadRetry.ok, true)
    assert.equal(retryUpload.key, firstUpload.key); assert.equal(retryUpload.file, firstUpload.file)
    assert.equal(calls.at(-1).body.get('expectedRevision'), '1')
    assert.equal(calls.at(-1).headers['Idempotency-Key'], firstUpload.key)
    assert.equal(store.items[0].files.length, 1)
  })

  store = await readyItems()
  const confirmation = createConfirmationOperation()
  const request = { expectedRevision: 1, fields, extractionJobId: null, usedSuggestionFields: [] }
  const firstConfirm = confirmation.get(item.id, request)
  respond = () => new Promise(() => {})
  const confirming = store.confirmItem(item.id, firstConfirm.request, firstConfirm.key)
  await advance(30_000)
  const confirmTimeout = await confirming
  check('确认超时不把 pending 改成 confirmed', () => {
    assert.equal(confirmTimeout.ok, false); unknownWrite(confirmTimeout.error)
    assert.equal(store.confirming, false); assert.equal(store.items[0].status, 'pending'); assert.equal(store.items[0].revision, 1)
  })
  const retryConfirm = confirmation.get(item.id, { ...request, expectedRevision: 9 })
  respond = () => json({ ...item, status: 'confirmed', revision: 2 })
  const confirmRetry = await store.confirmItem(item.id, retryConfirm.request, retryConfirm.key)
  check('确认手动重试保持原 key 和完整九字段请求', () => {
    assert.equal(confirmRetry.ok, true)
    assert.equal(retryConfirm.key, firstConfirm.key); assert.deepEqual(retryConfirm.request, firstConfirm.request)
    assert.equal(store.items[0].revision, 2)
  })

  freshPinia()
  const extraction = useExtractionStore()
  respond = () => new Promise(() => {})
  const extracting = extraction.startExtraction(item.id, 1, ['file_1'])
  const firstExtract = calls.at(-1)
  await advance(30_000)
  const extractTimeout = await extracting
  check('提取创建超时释放锁且不伪造任务', () => {
    assert.equal(extractTimeout.ok, false); unknownWrite(extractTimeout.error)
    assert.equal(extraction.creating, false); assert.equal(extraction.jobId, null)
  })
  respond = () => json({ id: 'job_1', itemId: item.id, itemRevision: 1, status: 'queued', result: null, error: null, createdAt: item.createdAt, updatedAt: item.updatedAt })
  await extraction.startExtraction(item.id, 9, ['file_1'])
  check('提取未知结果重试不创建新的 key 或 revision', () => {
    assert.equal(calls.at(-1).headers['Idempotency-Key'], firstExtract.headers['Idempotency-Key'])
    assert.equal(calls.at(-1).body, firstExtract.body)
    assert.equal(extraction.jobId, 'job_1')
  })

  freshPinia()
  const exportStore = useExportStore()
  respond = () => new Promise(() => {})
  const exporting = exportStore.startExport(item.id, 1)
  const firstExport = calls.at(-1)
  await advance(30_000)
  const exportTimeout = await exporting
  check('导出创建超时保留操作版本且不伪造成功', () => {
    assert.equal(exportTimeout.ok, false); unknownWrite(exportTimeout.error)
    assert.equal(exportStore.creating, false); assert.equal(exportStore.jobId, null); assert.equal(exportStore.operationRevision, 1)
  })
  respond = () => json({ id: 'export_1', itemId: item.id, itemRevision: 1, status: 'queued', error: null, expiresAt: null, createdAt: item.createdAt, updatedAt: item.updatedAt })
  await exportStore.startExport(item.id, 9)
  check('导出未知结果手动重试保留原 key 与冻结版本', () => {
    assert.equal(calls.at(-1).headers['Idempotency-Key'], firstExport.headers['Idempotency-Key'])
    assert.equal(calls.at(-1).body, firstExport.body)
    assert.equal(exportStore.jobId, 'export_1')
  })

  respond = () => rateLimited('60')
  const rate = await outcome(http.httpPost('/review-rate-seconds', {}))
  const rateCalls = calls.length
  const tooSoon = await outcome(http.httpPost('/review-rate-seconds', {}))
  check('标准 Retry-After 秒数保留并阻止过早 POST 重试', () => {
    assert.equal(rate.error.retryAfter, 60); assert.equal(rate.error.requestId, 'req_rate')
    assert.equal(tooSoon.error.code, 'RATE_LIMITED'); assert.equal(tooSoon.error.retryAfter, 60)
    assert.equal(calls.length, rateCalls)
  })
  await advance(60_000)
  respond = () => json({ ready: true })
  const afterCooldown = await http.httpPost('/review-rate-seconds', {})
  check('等待结束后只由用户重新发起请求', () => {
    assert.equal(afterCooldown.data.ready, true); assert.equal(calls.length, rateCalls + 1)
  })
  respond = () => rateLimited(new Date(now + 120_000).toUTCString())
  const dateRate = await outcome(http.httpGet('/review-rate-date'))
  check('Retry-After HTTP 日期转换为剩余秒数', () => assert.equal(dateRate.error.retryAfter, 120))
  respond = () => rateLimited('30')
  const uploadRate = await outcome(http.httpUpload('/review-rate-upload', new FormData()))
  const downloadRate = await outcome(http.httpDownload('/review-rate-download'))
  check('上传与下载共享标准限流错误处理', () => {
    assert.equal(uploadRate.error.retryAfter, 30); assert.equal(downloadRate.error.retryAfter, 30)
  })
  respond = () => rateLimited('not-a-date')
  const invalidRate = await outcome(http.httpGet('/review-rate-invalid'))
  check('非法 Retry-After 不制造无限等待', () => assert.equal(invalidRate.error.retryAfter, undefined))
  check('请求完成或取消后清理所有等待计时器', () => assert.equal(timers.size, 0))
} finally {
  if (pinia) disposePinia(pinia)
  Object.assign(globalThis, { fetch: saved.fetch, setTimeout: saved.setTimeout, clearTimeout: saved.clearTimeout })
  Date.now = saved.now
  if (previousMode === undefined) delete globalThis.__FORCE_DATA_MODE
  else globalThis.__FORCE_DATA_MODE = previousMode
}
console.log(`HTTP resilience: ${checks} passed, 0 failed`)
