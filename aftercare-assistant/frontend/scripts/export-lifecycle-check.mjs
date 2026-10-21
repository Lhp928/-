// 真实 store/service/http；仅替换网络、文档可见性和时钟。
import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'
import { setImmediate as immediate } from 'node:timers/promises'
const previousMode = globalThis.__FORCE_DATA_MODE
globalThis.__FORCE_DATA_MODE = 'api'
const jiti = createJiti(import.meta.url, { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } })
const { createPinia, setActivePinia, disposePinia } = await jiti.import('pinia')
const { useExportStore } = await jiti.import('../src/stores/export.ts')
const { isApiMode } = await jiti.import('../src/config/data-mode.ts')
const saved = { fetch: globalThis.fetch, document: globalThis.document, setTimeout: globalThis.setTimeout, clearTimeout: globalThis.clearTimeout, now: Date.now }
const visibility = new EventTarget()
globalThis.document = { hidden: false, addEventListener: visibility.addEventListener.bind(visibility), removeEventListener: visibility.removeEventListener.bind(visibility) }
let now = saved.now()
let timerId = 0
const timers = new Map()
Date.now = () => now
globalThis.setTimeout = (fn, delay) => { const id = ++timerId; timers.set(id, { fn, at: now + delay }); return id }
globalThis.clearTimeout = id => { timers.delete(id) }
let passes = 0
const check = (condition, name) => { if (!condition) throw new Error(name); passes++ }
const equal = (a, b, name) => check(JSON.stringify(a) === JSON.stringify(b), name)
const flush = () => immediate()
async function advance(ms) {
  now += ms
  for (const [id, value] of [...timers.entries()].filter(([, value]) => value.at <= now)) { if (timers.delete(id)) value.fn() }
  await flush()
}
function visible(value) { document.hidden = !value; visibility.dispatchEvent(new Event('visibilitychange')) }
let calls = []
let response = () => json(job())
let pinia
function setup() {
  if (pinia) disposePinia(pinia)
  timers.clear(); document.hidden = false; calls = []
  pinia = createPinia(); setActivePinia(pinia)
  globalThis.fetch = (url, init) => {
    const call = { url, method: init?.method, key: init?.headers?.['Idempotency-Key'], body: init?.body, signal: init?.signal }
    calls.push(call)
    return response(call)
  }
  return useExportStore()
}
function job(overrides = {}) {
  return { id: 'job_1', itemId: 'item_1', itemRevision: 2, status: 'queued', expiresAt: null, error: null,
    createdAt: new Date(now).toISOString(), updatedAt: new Date(now).toISOString(), ...overrides }
}
function json(data) { return new Response(JSON.stringify({ data, requestId: 'test_lifecycle' }), { headers: { 'content-type': 'application/json' } }) }
function failure(code, status = 409, details = {}) { return new Response(JSON.stringify({ error: { code, message: code, details, fieldErrors: {} }, requestId: 'test_lifecycle' }), { status, headers: { 'content-type': 'application/json' } }) }
function successJob(overrides = {}) {
  return job({ status: 'succeeded', expiresAt: new Date(now + 86400000).toISOString(), ...overrides })
}
function zip(filename) {
  const bytes = new Uint8Array(22)
  bytes.set([0x50, 0x4b, 0x05, 0x06])
  return new Response(bytes, { headers: { 'content-type': 'application/zip', 'content-disposition': `attachment; filename="${filename}"` } })
}
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve } }
try {
  check(isApiMode(), '独立 lifecycle 脚本实际处于 API 模式')
  let store = setup()
  response = () => json(job())
  await store.startExport('item_1', 2)
  equal(calls.length, 1, '不活动界面不轮询')
  store.setActive(true); await flush()
  equal(calls.length, 2, '打开后立即恢复查询')
  await advance(1999)
  equal(calls.length, 2, '2 秒前不查询')
  const held = deferred()
  response = () => held.promise
  await advance(1)
  equal(calls.length, 3, '2 秒后查询')
  await advance(10000)
  equal(calls.length, 3, '上一请求未完成不叠加轮询')
  visible(false)
  check(calls.at(-1).signal.aborted, '隐藏取消在途 GET')
  held.resolve(json(job({ status: 'failed', error: { code: 'EXPORT_ERROR', message: '生成失败' } }))); await flush()
  equal(store.jobStatus, 'queued', '隐藏后旧响应失效')
  response = () => json(job({ status: 'processing' }))
  visible(true); await flush()
  equal(calls.length, 4, '恢复可见读取已有任务')
  store.setActive(false); visible(false); visible(true); await advance(10000)
  equal(calls.length, 4, '关闭后 visibility 不重启')

  store = setup(); store.setActive(true)
  const oldJob = job({ createdAt: new Date(now - 119000).toISOString() })
  response = () => json(oldJob)
  await store.startExport('item_1', 2)
  equal(calls.length, 1, '创建后不立即重复 GET')
  await advance(1000)
  check(store.isLongWait, '120 秒独立提示')
  response = () => { throw new TypeError('offline') }
  await advance(1000)
  check(store.pollError?.code === 'NETWORK_ERROR', '读取错误保留')
  const errorCalls = calls.length
  visible(false); visible(true); await advance(10000)
  equal(calls.length, errorCalls, '错误后可见性不自动重试')
  response = () => json(oldJob)
  await store.retryPolling()
  check(store.isLongWait, '重试不重置等待阈值')
  equal(store.jobStatus, 'queued', '等待没有伪造 failed')

  store = setup()
  response = () => { throw new TypeError('connection lost') }
  await store.startExport('item_1', 2)
  const first = calls.at(-1)
  equal(store.operationRevision, 2, '创建快照版本可读')
  await store.startExport('item_1', 9)
  equal(calls.at(-1).key, first.key, '网络重试 key 不变')
  equal(calls.at(-1).body, first.body, '网络重试版本快照不变')
  equal(store.operationRevision, 2, '网络重试仍显示冻结版本')
  await store.startExport('item_2', 9)
  check(calls.at(-1).key !== first.key, '更换物品为新操作')
  equal(JSON.parse(calls.at(-1).body).expectedRevision, 9, '新操作使用新版本')
  const beforeRestart = calls.at(-1).key
  await store.restartExport('item_2', 10)
  check(calls.at(-1).key !== beforeRestart, '明确重新发起使用新 key')
  equal(store.operationRevision, 10, '重新发起使用明确选择的版本')
  store.reset()
  equal(store.operationRevision, null, 'reset 清空快照版本')

  store = setup()
  response = () => json(job({ status: 'failed', error: { code: 'EXPORT_ERROR', message: '生成失败' } }))
  await store.startExport('item_1', 2)
  const failedKey = calls.at(-1).key
  await store.startExport('item_1', 2)
  check(calls.at(-1).key !== failedKey, '失败任务重新提交换 key')

  store = setup(); store.setActive(true)
  response = () => json(job({ id: 'another_job' }))
  check(!(await store.resumeJob('job_1', 'item_1')).ok, '拒绝错误 job ID')
  check(store.jobStatus === null && store.pollError, '坏响应不进入任务状态')
  response = () => json(job({ itemId: 'another_item' }))
  check(!(await store.retryPolling()).ok, '拒绝错误 item ID')
  const oldRead = deferred()
  response = call => call.url.endsWith('/job_old') ? oldRead.promise : json(job({ id: 'job_new', itemId: 'item_new' }))
  const oldPromise = store.resumeJob('job_old', 'item_1')
  await store.resumeJob('job_new', 'item_new')
  oldRead.resolve(failure('NOT_FOUND', 404)); await oldPromise
  equal(store.jobId, 'job_new', '旧 resume 不覆盖新目标')
  equal(store.pollError, null, '旧读取错误不影响当前')

  store = setup()
  const oldCreate = deferred()
  response = () => oldCreate.promise
  const oldCreatePromise = store.startExport('item_1', 2)
  store.reset()
  const newCreate = deferred()
  response = () => newCreate.promise
  const newCreatePromise = store.startExport('item_2', 3)
  oldCreate.resolve(json(job())); await oldCreatePromise
  check(store.creating, '旧 finally 不清除新创建锁')
  equal(store.jobId, null, 'reset 后旧创建不写回')
  newCreate.resolve(json(job({ id: 'job_2', itemId: 'item_2', itemRevision: 3 }))); await newCreatePromise
  equal(store.jobId, 'job_2', '新创建独立完成')

  store = setup(); store.setActive(true)
  response = call => call.method === 'POST' ? failure('JOB_IN_PROGRESS', 409, { jobId: 'job_existing' }) : failure('NOT_FOUND', 404)
  await store.startExport('item_1', 2)
  equal(store.jobId, 'job_existing', '已有任务留作读取重试')
  equal(calls.filter(c => c.method === 'POST').length, 1, '已有任务只 POST 一次')
  response = () => json(job({ id: 'job_existing' }))
  await store.startExport('item_1', 3)
  equal(calls.filter(c => c.method === 'POST').length, 1, '已有任务失败后仍只 GET')
  equal(store.jobId, 'job_existing', '已有任务恢复成功')
  response = () => json(job({ id: 'job_existing', status: 'failed', error: { code: 'EXPORT_ERROR', message: 'failed' } }))
  await advance(2000)
  const terminalCalls = calls.length
  await advance(10000)
  equal(calls.length, terminalCalls, '终态不再查询')
  store = setup(); store.setActive(true)
  response = () => json(job())
  await store.resumeJob('job_1', 'item_1')
  const resumePostCount = calls.filter(c => c.method === 'POST').length
  await store.startExport('item_1', 5)
  equal(calls.filter(c => c.method === 'POST').length, resumePostCount, '恢复中的已有任务不会重复 POST')
  const downloadingBeforeReady = await store.download()
  check(!downloadingBeforeReady.ok && downloadingBeforeReady.error.code === 'EXPORT_NOT_READY', '未完成任务不能开始下载')

  store = setup(); store.setActive(true)
  response = () => json(successJob())
  await store.startExport('item_1', 2)
  response = () => zip('aftercare.zip')
  const downloaded = await store.download()
  check(downloaded.ok && downloaded.blob instanceof Blob, '成功任务读取真实 Blob')
  equal(downloaded.filename, 'aftercare.zip', '服务端下载文件名传回组件')
  equal(store.downloading, false, '下载成功释放锁')
  response = () => failure('EXPORT_EXPIRED', 410)
  const expired = await store.download()
  check(!expired.ok && expired.error.code === 'EXPORT_EXPIRED', '过期错误保留服务端状态')
  equal(store.downloadError?.code, 'EXPORT_EXPIRED', '过期可显示并重新申请')

  const staleDownload = deferred()
  response = () => staleDownload.promise
  const stalePromise = store.download()
  const staleSignal = calls.at(-1).signal
  store.cancelDownload()
  check(staleSignal.aborted, '取消下载发送 abort')
  const freshDownload = deferred()
  response = () => freshDownload.promise
  const freshPromise = store.download()
  staleDownload.resolve(zip('stale.zip'))
  const staleResult = await stalePromise
  check(!staleResult.ok, '忽略 abort 的旧下载不会返回成功')
  check(store.downloading, '旧 finally 不释放新下载锁')
  equal(store.downloadError, null, '旧下载不污染新错误状态')
  freshDownload.resolve(zip('current.zip'))
  const freshResult = await freshPromise
  check(freshResult.ok && freshResult.filename === 'current.zip', '新下载独立成功')

  const closedDownload = deferred()
  response = () => closedDownload.promise
  const closedPromise = store.download()
  store.setActive(false)
  check(calls.at(-1).signal.aborted, '关闭界面取消下载')
  closedDownload.resolve(zip('closed.zip'))
  check(!(await closedPromise).ok, '关闭后旧下载不触发保存')
  equal(store.downloadError, null, '关闭取消不显示失败')
  const callsWhileClosed = calls.length
  check(!(await store.download()).ok, '关闭界面不能新建下载')
  equal(calls.length, callsWhileClosed, '关闭下载不发送请求')

  store.setActive(true)
  const previousItemDownload = deferred()
  response = () => previousItemDownload.promise
  const previousPromise = store.download()
  response = () => json(successJob({ id: 'job_2', itemId: 'item_2', itemRevision: 3 }))
  await store.resumeJob('job_2', 'item_2')
  previousItemDownload.resolve(failure('NOT_FOUND', 404))
  check(!(await previousPromise).ok, '更换任务使旧下载失效')
  equal(store.jobId, 'job_2', '新任务归属保留')
  equal(store.downloadError, null, '旧任务下载错误不污染新任务')
  console.log(`export lifecycle: ${passes} passed, 0 failed`)
} finally {
  if (pinia) disposePinia(pinia)
  Object.assign(globalThis, { fetch: saved.fetch, setTimeout: saved.setTimeout, clearTimeout: saved.clearTimeout })
  if (saved.document === undefined) delete globalThis.document
  else globalThis.document = saved.document
  Date.now = saved.now
  if (previousMode === undefined) delete globalThis.__FORCE_DATA_MODE
  else globalThis.__FORCE_DATA_MODE = previousMode
}
