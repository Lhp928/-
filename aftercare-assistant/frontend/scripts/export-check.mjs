// 证据 ZIP 导出检查：导入真实 HTTP/service/store 模块，仅替换 fetch 与模式配置
// 在 frontend 目录运行：npm run check:export

import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'

globalThis.__FORCE_DATA_MODE = 'api'

const jiti = createJiti(import.meta.url, {
  alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) },
})

const { createPinia, setActivePinia } = await jiti.import('pinia')

const apiExports = await jiti.import('../src/services/api/exports.ts')
const { useExportStore } = await jiti.import('../src/stores/export.ts')

let passCount = 0
let failCount = 0

function assert(cond, label) {
  if (cond) { passCount++ } else { failCount++; console.error(`  ✗ FAIL: ${label}`) }
}
function assertEq(actual, expected, label) {
  if (actual === expected) { passCount++ }
  else { failCount++; console.error(`  ✗ FAIL: ${label} — expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`) }
}

// ---------- fetch 替身 ----------
let lastRequest = null
let responseFn = null

function setResponse(fn) { responseFn = fn }

globalThis.fetch = async function(url, init) {
  lastRequest = { url: String(url), method: init?.method ?? 'GET', headers: init?.headers ?? {}, body: init?.body, credentials: init?.credentials, signal: init?.signal }
  if (responseFn) return responseFn(lastRequest)
  return new Response(JSON.stringify({ data: {}, requestId: 'req_test' }), {
    status: 200, headers: { 'content-type': 'application/json' },
  })
}

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify({ data, requestId: 'req_test' }), {
    status, headers: { 'content-type': 'application/json' },
  })
}

function errorResponse(code, message, status, details) {
  return new Response(JSON.stringify({
    error: { code, message, details: details ?? {} },
    requestId: 'req_test',
  }), { status, headers: { 'content-type': 'application/json' } })
}

function blobResponse(data, status = 200) {
  return new Response(data, {
    status, headers: { 'content-type': 'application/zip' },
  })
}

// ---------- 测试数据 ----------
const mockExportJob = {
  id: 'export_1', itemId: 'item_1', itemRevision: 2, status: 'queued',
  error: null,
  createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z',
  expiresAt: null,
}

const mockSucceededJob = {
  ...mockExportJob, status: 'succeeded',
  expiresAt: '2026-10-02T00:00:00Z',
}

const mockFailedJob = {
  ...mockExportJob, status: 'failed',
  error: { code: 'EXPORT_ERROR', message: '打包失败' },
}

const mockProcessingJob = {
  ...mockExportJob, status: 'processing',
}

// ---------- 初始化 ----------
function setup() {
  const pinia = createPinia()
  setActivePinia(pinia)
}

// ========== 导出 API ==========
console.log('\n=== 导出 API ===')

// 1. 创建导出任务路径与幂等键
setup()
{
  setResponse(() => jsonResponse(mockExportJob))
  await apiExports.createExport('item_1', { expectedRevision: 2, format: 'zip' }, 'key_123')
  assertEq(lastRequest.url, '/api/v1/items/item_1/exports', '1. 导出请求路径')
  assertEq(lastRequest.method, 'POST', '1. 导出请求方法')
  assertEq(lastRequest.headers['Idempotency-Key'], 'key_123', '1. 导出幂等键')
  const body = JSON.parse(lastRequest.body)
  assertEq(body.expectedRevision, 2, '1. expectedRevision')
  assertEq(body.format, 'zip', '1. format')
}

// 2. 查询导出任务路径
setup()
{
  setResponse(() => jsonResponse(mockSucceededJob))
  await apiExports.fetchExportJob('export_1')
  assertEq(lastRequest.url, '/api/v1/exports/export_1', '2. 查询请求路径')
  assertEq(lastRequest.method, 'GET', '2. 查询请求方法')
}

// 3. credentials
setup()
{
  setResponse(() => jsonResponse(mockExportJob))
  await apiExports.createExport('item_1', { expectedRevision: 2, format: 'zip' }, 'key_123')
  assertEq(lastRequest.credentials, 'include', '3. credentials include')
}

// 4. succeeded 结果映射
setup()
{
  setResponse(() => jsonResponse(mockSucceededJob))
  const job = await apiExports.fetchExportJob('export_1')
  assertEq(job.status, 'succeeded', '4. 状态 succeeded')
  assertEq(job.expiresAt, '2026-10-02T00:00:00Z', '4. expiresAt')
  assertEq(job.itemId, 'item_1', '4. itemId')
  assertEq(job.itemRevision, 2, '4. itemRevision')
}

// 5. failed 结果映射
setup()
{
  setResponse(() => jsonResponse(mockFailedJob))
  const job = await apiExports.fetchExportJob('export_1')
  assertEq(job.status, 'failed', '5. 状态 failed')
  assertEq(job.error.code, 'EXPORT_ERROR', '5. 错误 code')
  assertEq(job.error.message, '打包失败', '5. 错误 message')
}

// 6. queued 时 expiresAt 为 null
setup()
{
  setResponse(() => jsonResponse(mockExportJob))
  const job = await apiExports.fetchExportJob('export_1')
  assertEq(job.status, 'queued', '6. 状态 queued')
  assertEq(job.expiresAt, null, '6. queued expiresAt=null')
}

// 7. 下载路径与方法
setup()
{
  const zipData = new Uint8Array([0x50, 0x4b, 0x03, 0x04])
  setResponse(() => blobResponse(zipData))
  const blob = await apiExports.fetchExportContent('export_1')
  assertEq(lastRequest.url, '/api/v1/exports/export_1/content', '7. 下载请求路径')
  assertEq(lastRequest.method, 'GET', '7. 下载请求方法')
  assertEq(lastRequest.credentials, 'include', '7. 下载 credentials')
  assert(blob instanceof Blob, '7. 返回 Blob')
  assertEq(blob.size, 4, '7. Blob 大小')
}

// 8. DTO 校验：缺少 id
setup()
{
  setResponse(() => jsonResponse({ itemId: 'item_1', itemRevision: 2, status: 'queued', error: null, createdAt: 'x', updatedAt: 'x', expiresAt: null }))
  try {
    await apiExports.fetchExportJob('export_1')
    assert(false, '8. 缺少 id 应抛错')
  } catch (e) {
    assertEq(e.code, 'BAD_REQUEST', '8. 缺少 id → BAD_REQUEST')
  }
}

// 9. DTO 校验：非法 status
setup()
{
  setResponse(() => jsonResponse({ ...mockExportJob, status: 'unknown' }))
  try {
    await apiExports.fetchExportJob('export_1')
    assert(false, '9. 非法 status 应抛错')
  } catch (e) {
    assertEq(e.code, 'BAD_REQUEST', '9. 非法 status → BAD_REQUEST')
  }
}

// 10. DTO 校验：itemRevision 非正整数
setup()
{
  setResponse(() => jsonResponse({ ...mockExportJob, itemRevision: 0 }))
  try {
    await apiExports.fetchExportJob('export_1')
    assert(false, '10. itemRevision=0 应抛错')
  } catch (e) {
    assertEq(e.code, 'BAD_REQUEST', '10. itemRevision=0 → BAD_REQUEST')
  }
}

// 11. DTO 校验：error 结构不合法
setup()
{
  setResponse(() => jsonResponse({ ...mockExportJob, error: 'oops' }))
  try {
    await apiExports.fetchExportJob('export_1')
    assert(false, '11. error 为字符串应抛错')
  } catch (e) {
    assertEq(e.code, 'BAD_REQUEST', '11. error 字符串 → BAD_REQUEST')
  }
}

// 12. 下载 409 EXPORT_NOT_READY
setup()
{
  setResponse(() => errorResponse('EXPORT_NOT_READY', '导出尚未完成', 409))
  try {
    await apiExports.fetchExportContent('export_1')
    assert(false, '12. 409 应抛错')
  } catch (e) {
    assertEq(e.code, 'EXPORT_NOT_READY', '12. 409 → EXPORT_NOT_READY')
  }
}

// 13. 下载 410 EXPORT_EXPIRED
setup()
{
  setResponse(() => errorResponse('EXPORT_EXPIRED', '导出已过期', 410))
  try {
    await apiExports.fetchExportContent('export_1')
    assert(false, '13. 410 应抛错')
  } catch (e) {
    assertEq(e.code, 'EXPORT_EXPIRED', '13. 410 → EXPORT_EXPIRED')
  }
}

// 14. 下载 JSON 错误不当作 Blob
setup()
{
  setResponse(() => errorResponse('INTERNAL_ERROR', '服务器错误', 500))
  try {
    await apiExports.fetchExportContent('export_1')
    assert(false, '14. 500 应抛错')
  } catch (e) {
    assertEq(e.code, 'INTERNAL_ERROR', '14. 500 → INTERNAL_ERROR')
  }
}

// ========== 导出 Store ==========
console.log('\n=== 导出 Store ===')

// 15. startExport 创建任务并设置 jobId
setup()
{
  setResponse(() => jsonResponse(mockExportJob))
  const store = useExportStore()
  store.setActive(true)
  const result = await store.startExport('item_1', 2)
  assert(result.ok, '15. startExport 成功')
  assertEq(store.jobId, 'export_1', '15. jobId 设置')
  assertEq(store.jobStatus, 'queued', '15. jobStatus 设置')
  assertEq(store.jobItemId, 'item_1', '15. jobItemId 设置')
  assertEq(store.jobItemRevision, 2, '15. jobItemRevision 设置')
  store.reset()
}

// 16. startExport 幂等：相同操作不重复创建
setup()
{
  let createCount = 0
  setResponse((req) => {
    if (req.method === 'POST') { createCount++; return jsonResponse(mockExportJob) }
    return jsonResponse(mockSucceededJob)
  })
  const store = useExportStore()
  store.setActive(true)
  await store.startExport('item_1', 2)
  const key1 = store.jobId
  // 再次调用相同操作——不应发起新的 POST
  const result = await store.startExport('item_1', 2)
  assert(result.ok, '16. 重复 startExport 成功')
  assertEq(createCount, 1, '16. 只创建一次')
  assertEq(store.jobId, key1, '16. jobId 不变')
  store.reset()
}

// 17. JOB_IN_PROGRESS 恢复已有任务
setup()
{
  let createCount = 0
  setResponse((req) => {
    if (req.method === 'POST') {
      createCount++
      return errorResponse('JOB_IN_PROGRESS', '已有任务进行中', 409, { jobId: 'existing_job' })
    }
    return jsonResponse({ ...mockExportJob, id: 'existing_job' })
  })
  const store = useExportStore()
  store.setActive(true)
  const result = await store.startExport('item_1', 2)
  assert(result.ok, '17. JOB_IN_PROGRESS 恢复成功')
  assertEq(store.jobId, 'existing_job', '17. 恢复到 existing_job')
  assertEq(createCount, 1, '17. 只 POST 一次')
  store.reset()
}

// 18. 终态停止轮询
setup()
{
  setResponse((req) => {
    if (req.method === 'POST') return jsonResponse(mockSucceededJob)
    return jsonResponse(mockSucceededJob)
  })
  const store = useExportStore()
  store.setActive(true)
  await store.startExport('item_1', 2)
  assertEq(store.jobStatus, 'succeeded', '18. 达到 succeeded')
  store.setActive(false)
  store.reset()
}

// 19. REVISION_CONFLICT 错误
setup()
{
  setResponse(() => errorResponse('REVISION_CONFLICT', '版本冲突', 409))
  const store = useExportStore()
  store.setActive(true)
  const result = await store.startExport('item_1', 2)
  assert(!result.ok, '19. REVISION_CONFLICT 失败')
  assertEq(result.error.code, 'REVISION_CONFLICT', '19. 错误码')
  store.reset()
}

// 20. 下载返回 Blob
setup()
{
  const zipData = new Uint8Array([0x50, 0x4b, 0x03, 0x04, 0x00, 0x00])
  setResponse((req) => {
    if (req.url.includes('/content')) return blobResponse(zipData)
    return jsonResponse(mockSucceededJob)
  })
  const store = useExportStore()
  store.setActive(true)
  await store.startExport('item_1', 2)
  const result = await store.download()
  assert(result.ok, '20. 下载成功')
  assert(result.blob instanceof Blob, '20. 返回 Blob')
  assertEq(result.blob.size, 6, '20. Blob 大小')
  store.reset()
}

// 21. 下载时 jobId 为空
setup()
{
  const store = useExportStore()
  store.setActive(true)
  const result = await store.download()
  assert(!result.ok, '21. 无 jobId 下载失败')
  assertEq(result.error.code, 'EXPORT_NOT_READY', '21. 尚无完成任务 → EXPORT_NOT_READY')
  store.reset()
}

// 22. 下载重复请求被拒绝
setup()
{
  const zipData = new Uint8Array([0x50, 0x4b, 0x03, 0x04])
  let resolveDownload
  setResponse((req) => {
    if (req.url.includes('/content')) {
      return new Promise(resolve => {
        resolveDownload = () => resolve(blobResponse(zipData))
      })
    }
    return jsonResponse(mockSucceededJob)
  })
  const store = useExportStore()
  store.setActive(true)
  await store.startExport('item_1', 2)
  const p1 = store.download()
  const r2 = await store.download()
  assert(!r2.ok, '22. 重复下载被拒绝')
  assertEq(r2.error.code, 'REQUEST_IN_PROGRESS', '22. REQUEST_IN_PROGRESS')
  resolveDownload()
  await p1
  store.reset()
}

// 23. 活动任务不能重复创建；终态后明确重试建立新操作
setup()
{
  let createCount = 0
  let queriedJob = mockExportJob
  const keys = []
  setResponse((req) => {
    if (req.method === 'POST') {
      createCount++
      keys.push(req.headers['Idempotency-Key'])
      return jsonResponse({ ...mockExportJob, id: `export_${createCount}` })
    }
    return jsonResponse({ ...queriedJob, id: `export_${createCount}` })
  })
  const store = useExportStore()
  store.setActive(true)
  await store.startExport('item_1', 2)
  assertEq(store.jobId, 'export_1', '23. 第一次创建')
  const activeResult = await store.restartExport('item_1', 2)
  assert(activeResult.ok, '23. 活动任务返回已有状态')
  assertEq(createCount, 1, '23. 活动任务不重复 POST')
  assertEq(store.jobId, 'export_1', '23. 活动任务 ID 不变')
  queriedJob = mockFailedJob
  await store.retryPolling()
  assertEq(store.jobStatus, 'failed', '23. 查询到真实失败终态')
  const result = await store.restartExport('item_1', 2)
  assert(result.ok, '23. 终态后 restartExport 成功')
  assertEq(createCount, 2, '23. 终态后重新创建一次')
  assertEq(store.jobId, 'export_2', '23. 新任务 ID')
  assert(keys[0] !== keys[1], '23. 新任务使用新幂等 key')
  store.reset()
}

// 24. 无效 itemId 拒绝
setup()
{
  const store = useExportStore()
  store.setActive(true)
  const result = await store.startExport('', 2)
  assert(!result.ok, '24. 空 itemId 失败')
  assertEq(result.error.code, 'VALIDATION_ERROR', '24. VALIDATION_ERROR')
  store.reset()
}

// 25. 无效 revision 拒绝
setup()
{
  const store = useExportStore()
  store.setActive(true)
  const result = await store.startExport('item_1', 0)
  assert(!result.ok, '25. revision=0 失败')
  assertEq(result.error.code, 'VALIDATION_ERROR', '25. VALIDATION_ERROR')
  store.reset()
}

// 26. resumeJob 恢复指定任务
setup()
{
  setResponse(() => jsonResponse({ ...mockExportJob, id: 'resume_job' }))
  const store = useExportStore()
  store.setActive(true)
  const result = await store.resumeJob('resume_job', 'item_1')
  assert(result.ok, '26. resumeJob 成功')
  assertEq(store.jobId, 'resume_job', '26. jobId 恢复')
  store.reset()
}

// 27. reset 清除所有状态
setup()
{
  setResponse(() => jsonResponse(mockExportJob))
  const store = useExportStore()
  store.setActive(true)
  await store.startExport('item_1', 2)
  assert(store.jobId !== null, '27. 有 jobId')
  store.reset()
  assertEq(store.jobId, null, '27. reset 后 jobId=null')
  assertEq(store.jobStatus, null, '27. reset 后 jobStatus=null')
  assertEq(store.creating, false, '27. reset 后 creating=false')
  assertEq(store.downloading, false, '27. reset 后 downloading=false')
}

// 28. setActive(false) 停止轮询
setup()
{
  setResponse((req) => {
    if (req.method === 'POST') return jsonResponse(mockExportJob)
    return jsonResponse(mockProcessingJob)
  })
  const store = useExportStore()
  store.setActive(true)
  await store.startExport('item_1', 2)
  store.setActive(false)
  assertEq(store.active, false, '28. active=false')
  // 不应继续轮询
  await new Promise(r => setTimeout(r, 100))
  store.reset()
}

// ---------- 结果 ----------
console.log(`\n导出检查：${passCount} passed, ${failCount} failed`)
if (failCount > 0) {
  console.error('✗ 导出检查失败')
  process.exit(1)
} else {
  console.log('✓ 导出检查通过')
}
