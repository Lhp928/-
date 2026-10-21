// AI 提取与用户核对检查：导入真实 HTTP/service/store 模块，仅替换 fetch 与模式配置
// 在 frontend 目录运行：npm run check:extraction

import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'

globalThis.__FORCE_DATA_MODE = 'api'

const jiti = createJiti(import.meta.url, {
  alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) },
})

const { createPinia, setActivePinia } = await jiti.import('pinia')

const apiExtractions = await jiti.import('../src/services/api/extractions.ts')
const apiConfirm = await jiti.import('../src/services/api/confirm.ts')
const { useItemsStore } = await jiti.import('../src/stores/items.ts')
const { useExtractionStore } = await jiti.import('../src/stores/extraction.ts')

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
  lastRequest = { url: String(url), method: init?.method ?? 'GET', headers: init?.headers ?? {}, body: init?.body, credentials: init?.credentials }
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

function errorResponse(code, message, status, fieldErrors, details) {
  return new Response(JSON.stringify({
    error: { code, message, fieldErrors: fieldErrors ?? {}, details: details ?? {} },
    requestId: 'req_test',
  }), { status, headers: { 'content-type': 'application/json' } })
}

// ---------- 测试数据 ----------
const mockItem = {
  id: 'item_1', name: '台灯', model: 'M1', category: '家居', merchant: '木白',
  priceInCents: 32900, purchaseDate: '2026-10-01', status: 'pending', source: 'manual',
  missing: '', quote: '', duration: '', deadline: null,
  icon: 'package', art: 'generic', files: [
    { id: 'file_1', name: 'receipt.jpg', kind: 'receipt', mimeType: 'image/jpeg', sizeBytes: 1000, sha256: 'abc', uploadedAt: '2026-10-01T00:00:00Z' },
  ], events: [], revision: 2, createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z',
}

const mockExtractionJob = {
  id: 'job_1', itemId: 'item_1', itemRevision: 2, status: 'queued',
  result: null, error: null,
  createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z',
}

const mockSucceededJob = {
  ...mockExtractionJob, status: 'succeeded',
  result: {
    fields: {
      name: { value: '台灯', evidence: [{ fileId: 'file_1', quote: '商品名称：台灯' }] },
      model: { value: 'M1', evidence: [{ fileId: 'file_1', quote: '型号：M1' }] },
      category: { value: '家居', evidence: [{ fileId: 'file_1', quote: '分类：家居' }] },
      merchant: { value: '木白', evidence: [{ fileId: 'file_1', quote: '商家：木白' }] },
      priceInCents: { value: 32900, evidence: [{ fileId: 'file_1', quote: '实付款 ¥329.00' }] },
      purchaseDate: { value: '2026-10-01', evidence: [{ fileId: 'file_1', quote: '购买日期 2026-10-01' }] },
      quote: { value: null, evidence: [] },
      duration: { value: '12 个月', evidence: [{ fileId: 'file_1', quote: '保修 12 个月' }] },
      deadline: { value: null, evidence: [] },
    },
    warnings: [],
  },
  error: null,
}

const mockFailedJob = {
  ...mockExtractionJob, status: 'failed',
  result: null, error: { code: 'OCR_ERROR', message: '图片无法识别' },
}

// ---------- 初始化 ----------
function setup() {
  const pinia = createPinia()
  setActivePinia(pinia)
}

function mockInit() {
  setResponse((req) => {
    if (req.url.includes('/health')) return jsonResponse({ status: 'ok', database: 'ok' })
    if (req.url.includes('/items') && !req.url.includes('/extractions') && !req.url.includes('/confirm') && !req.url.includes('/files')) {
      return jsonResponse({ items: [mockItem], counts: { all: 1, pending: 1, confirmed: 0 } })
    }
    return jsonResponse({})
  })
}

// ========== 提取 API ==========
console.log('\n=== 提取 API ===')

// 1. 创建提取任务路径与幂等键
setup()
{
  setResponse(() => jsonResponse(mockExtractionJob))
  await apiExtractions.createExtraction('item_1', { expectedRevision: 2, fileIds: ['file_1'] }, 'key_123')
  assertEq(lastRequest.url, '/api/v1/items/item_1/extractions', '1. 提取请求路径')
  assertEq(lastRequest.method, 'POST', '1. 提取请求方法')
  assertEq(lastRequest.headers['Idempotency-Key'], 'key_123', '1. 提取幂等键')
  assert(lastRequest.headers['Content-Type'] === 'application/json', '1. JSON Content-Type')
  const body = JSON.parse(lastRequest.body)
  assertEq(body.expectedRevision, 2, '1. expectedRevision')
  assertEq(body.fileIds[0], 'file_1', '1. fileIds')
}

// 2. 查询提取任务路径
setup()
{
  setResponse(() => jsonResponse(mockSucceededJob))
  await apiExtractions.fetchExtractionJob('job_1')
  assertEq(lastRequest.url, '/api/v1/extractions/job_1', '2. 查询请求路径')
  assertEq(lastRequest.method, 'GET', '2. 查询请求方法')
}

// 3. credentials
setup()
{
  setResponse(() => jsonResponse(mockExtractionJob))
  await apiExtractions.createExtraction('item_1', { expectedRevision: 2, fileIds: ['file_1'] }, 'key_123')
  assertEq(lastRequest.credentials, 'include', '3. credentials include')
}

// 4. succeeded 结果映射
setup()
{
  setResponse(() => jsonResponse(mockSucceededJob))
  const job = await apiExtractions.fetchExtractionJob('job_1')
  assertEq(job.status, 'succeeded', '4. 状态 succeeded')
  assertEq(job.result.fields.name.value, '台灯', '4. 候选 name')
  assertEq(job.result.fields.priceInCents.value, 32900, '4. 候选 priceInCents')
  assertEq(job.result.fields.quote.value, null, '4. 候选 quote=null')
  assertEq(job.result.fields.deadline.value, null, '4. 候选 deadline=null')
  assertEq(job.result.fields.duration.value, '12 个月', '4. 候选 duration')
  assertEq(job.result.fields.name.evidence[0].quote, '商品名称：台灯', '4. 原文引用')
  assertEq(job.result.fields.name.evidence[0].fileId, 'file_1', '4. 原文 fileId')
}

// 5. failed 结果映射
setup()
{
  setResponse(() => jsonResponse(mockFailedJob))
  const job = await apiExtractions.fetchExtractionJob('job_1')
  assertEq(job.status, 'failed', '5. 状态 failed')
  assertEq(job.error.code, 'OCR_ERROR', '5. 错误 code')
  assertEq(job.result, null, '5. failed result=null')
}

// 6. 0 元合法
setup()
{
  const job0 = { ...mockSucceededJob, result: { ...mockSucceededJob.result, fields: { ...mockSucceededJob.result.fields, priceInCents: { value: 0, evidence: [{ fileId: 'file_1', quote: '¥0.00' }] } } } }
  setResponse(() => jsonResponse(job0))
  const job = await apiExtractions.fetchExtractionJob('job_1')
  assertEq(job.result.fields.priceInCents.value, 0, '6. 0 元合法')
}

// 7. 坏 envelope
setup()
{
  setResponse(() => jsonResponse({}))
  try {
    await apiExtractions.fetchExtractionJob('job_1')
    assert(false, '7. 坏 envelope 应抛错')
  } catch {
    assert(true, '7. 坏 envelope 抛错')
  }
}

// 8. AI_UNAVAILABLE
setup()
{
  setResponse(() => errorResponse('AI_UNAVAILABLE', 'AI 服务不可用', 503))
  try {
    await apiExtractions.createExtraction('item_1', { expectedRevision: 2, fileIds: ['file_1'] }, 'key_123')
    assert(false, '8. AI_UNAVAILABLE 应抛错')
  } catch (e) {
    assertEq(e.code, 'AI_UNAVAILABLE', '8. AI_UNAVAILABLE code')
  }
}

// 9. JOB_IN_PROGRESS
setup()
{
  setResponse(() => errorResponse('JOB_IN_PROGRESS', '已有任务进行中', 409, {}, { jobId: 'existing_job' }))
  try {
    await apiExtractions.createExtraction('item_1', { expectedRevision: 2, fileIds: ['file_1'] }, 'key_123')
    assert(false, '9. JOB_IN_PROGRESS 应抛错')
  } catch (e) {
    assertEq(e.code, 'JOB_IN_PROGRESS', '9. JOB_IN_PROGRESS code')
    assertEq(e.details.jobId, 'existing_job', '9. details.jobId')
  }
}

// ========== 确认 API ==========
console.log('\n=== 确认 API ===')

// 10. 确认请求路径与幂等键
setup()
{
  setResponse(() => jsonResponse({ ...mockItem, status: 'confirmed', revision: 3 }))
  await apiConfirm.confirmItem('item_1', {
    expectedRevision: 2,
    fields: { name: '台灯', model: '', category: '家居', merchant: '', priceInCents: null, purchaseDate: null, quote: '', duration: '', deadline: null },
    extractionJobId: null,
    usedSuggestionFields: [],
  }, 'key_456')
  assertEq(lastRequest.url, '/api/v1/items/item_1/confirm', '10. 确认请求路径')
  assertEq(lastRequest.method, 'POST', '10. 确认请求方法')
  assertEq(lastRequest.headers['Idempotency-Key'], 'key_456', '10. 确认幂等键')
  const body = JSON.parse(lastRequest.body)
  assertEq(body.expectedRevision, 2, '10. expectedRevision')
  assertEq(body.fields.name, '台灯', '10. fields.name')
  assertEq(body.extractionJobId, null, '10. extractionJobId=null')
  assertEq(body.usedSuggestionFields.length, 0, '10. usedSuggestionFields=[]')
}

// 11. 确认带 AI 采用字段
setup()
{
  setResponse(() => jsonResponse({ ...mockItem, status: 'confirmed', revision: 3 }))
  await apiConfirm.confirmItem('item_1', {
    expectedRevision: 2,
    fields: { name: '台灯', model: 'M1', category: '家居', merchant: '木白', priceInCents: 32900, purchaseDate: '2026-10-01', quote: '', duration: '12 个月', deadline: null },
    extractionJobId: 'job_1',
    usedSuggestionFields: ['name', 'priceInCents', 'duration'],
  }, 'key_789')
  const body = JSON.parse(lastRequest.body)
  assertEq(body.extractionJobId, 'job_1', '11. extractionJobId')
  assertEq(body.usedSuggestionFields[0], 'name', '11. usedSuggestionFields[0]')
  assertEq(body.usedSuggestionFields[1], 'priceInCents', '11. usedSuggestionFields[1]')
}

// 12. 确认 422 字段错误
setup()
{
  setResponse(() => errorResponse('VALIDATION_ERROR', '校验失败', 422, { name: '名称不能为空' }))
  try {
    await apiConfirm.confirmItem('item_1', {
      expectedRevision: 2,
      fields: { name: '台灯', model: '', category: '家居', merchant: '', priceInCents: null, purchaseDate: null, quote: '', duration: '', deadline: null },
      extractionJobId: null,
      usedSuggestionFields: [],
    }, 'key_456')
    assert(false, '12. 422 应抛错')
  } catch (e) {
    assertEq(e.code, 'VALIDATION_ERROR', '12. 422 code')
    assertEq(e.fieldErrors.name, '名称不能为空', '12. fieldErrors.name')
  }
}

// 13. 确认 409 版本冲突
setup()
{
  setResponse(() => errorResponse('REVISION_CONFLICT', '版本冲突', 409))
  try {
    await apiConfirm.confirmItem('item_1', {
      expectedRevision: 1,
      fields: { name: '台灯', model: '', category: '家居', merchant: '', priceInCents: null, purchaseDate: null, quote: '', duration: '', deadline: null },
      extractionJobId: null,
      usedSuggestionFields: [],
    }, 'key_456')
    assert(false, '13. 409 应抛错')
  } catch (e) {
    assertEq(e.code, 'REVISION_CONFLICT', '13. 409 code')
  }
}

// ========== Store 提取任务 ==========
console.log('\n=== Store 提取任务 ===')

// 14. startExtraction 成功
setup()
{
  const extractionStore = useExtractionStore()
  setResponse(() => jsonResponse(mockExtractionJob))
  const result = await extractionStore.startExtraction('item_1', 2, ['file_1'])
  assert(result.ok, '14. startExtraction 成功')
  assertEq(extractionStore.jobId, 'job_1', '14. jobId')
  assertEq(extractionStore.jobStatus, 'queued', '14. jobStatus')
  assertEq(extractionStore.jobItemRevision, 2, '14. itemRevision')
}

// 15. 提取不修改 Item
setup()
{
  mockInit()
  const itemsStore = useItemsStore()
  const extractionStore = useExtractionStore()
  await itemsStore.initialize()
  const itemsBefore = itemsStore.items.length

  setResponse(() => jsonResponse(mockSucceededJob))
  await extractionStore.startExtraction('item_1', 2, ['file_1'])
  assertEq(itemsStore.items.length, itemsBefore, '15. 提取不修改 Item 列表')
}

// 16. 幂等 key 复用
setup()
{
  const extractionStore = useExtractionStore()
  let usedKeys = new Set()
  setResponse((req) => {
    if (req.headers['Idempotency-Key']) usedKeys.add(req.headers['Idempotency-Key'])
    return jsonResponse(mockExtractionJob)
  })
  await extractionStore.startExtraction('item_1', 2, ['file_1'])
  extractionStore.stopPolling()
  await extractionStore.startExtraction('item_1', 2, ['file_1'])
  extractionStore.stopPolling()
  assertEq(usedKeys.size, 1, '16. 同操作复用 key')
}

// 17. 不同内容换 key
setup()
{
  const extractionStore = useExtractionStore()
  let usedKeys = new Set()
  setResponse((req) => {
    if (req.headers['Idempotency-Key']) usedKeys.add(req.headers['Idempotency-Key'])
    return jsonResponse(mockExtractionJob)
  })
  await extractionStore.startExtraction('item_1', 2, ['file_1'])
  extractionStore.stopPolling()
  await extractionStore.startExtraction('item_1', 2, ['file_2'])
  extractionStore.stopPolling()
  assertEq(usedKeys.size, 2, '17. 不同内容换 key')
}

// ========== Store 确认 ==========
console.log('\n=== Store 确认 ===')

// 18. confirmItem 成功更新 store
setup()
{
  mockInit()
  const itemsStore = useItemsStore()
  await itemsStore.initialize()
  const confirmedItem = { ...mockItem, status: 'confirmed', revision: 3 }
  setResponse(() => jsonResponse(confirmedItem))
  const result = await itemsStore.confirmItem('item_1', {
    expectedRevision: 2,
    fields: { name: '台灯', model: '', category: '家居', merchant: '', priceInCents: null, purchaseDate: null, quote: '', duration: '', deadline: null },
    extractionJobId: null,
    usedSuggestionFields: [],
  }, 'key_confirm')
  assert(result.ok, '18. confirmItem 成功')
  assertEq(result.item.status, 'confirmed', '18. 返回 confirmed')
  assertEq(itemsStore.getItemById('item_1').status, 'confirmed', '18. store 更新')
}

// 19. confirmItem 失败不更新 store
setup()
{
  mockInit()
  const itemsStore = useItemsStore()
  await itemsStore.initialize()
  const statusBefore = itemsStore.getItemById('item_1').status
  setResponse(() => errorResponse('REVISION_CONFLICT', '版本冲突', 409))
  const result = await itemsStore.confirmItem('item_1', {
    expectedRevision: 1,
    fields: { name: '台灯', model: '', category: '家居', merchant: '', priceInCents: null, purchaseDate: null, quote: '', duration: '', deadline: null },
    extractionJobId: null,
    usedSuggestionFields: [],
  }, 'key_confirm')
  assert(!result.ok, '19. confirmItem 失败')
  assertEq(itemsStore.getItemById('item_1').status, statusBefore, '19. store 未更新')
}

// 20. confirmItem 幂等 key
setup()
{
  mockInit()
  const itemsStore = useItemsStore()
  await itemsStore.initialize()
  let usedKeys = new Set()
  setResponse((req) => {
    usedKeys.add(req.headers['Idempotency-Key'])
    return jsonResponse({ ...mockItem, status: 'confirmed', revision: 3 })
  })
  await itemsStore.confirmItem('item_1', {
    expectedRevision: 2,
    fields: { name: '台灯', model: '', category: '家居', merchant: '', priceInCents: null, purchaseDate: null, quote: '', duration: '', deadline: null },
    extractionJobId: null,
    usedSuggestionFields: [],
  }, 'same_key')
  await itemsStore.confirmItem('item_1', {
    expectedRevision: 2,
    fields: { name: '台灯', model: '', category: '家居', merchant: '', priceInCents: null, purchaseDate: null, quote: '', duration: '', deadline: null },
    extractionJobId: null,
    usedSuggestionFields: [],
  }, 'same_key')
  assertEq(usedKeys.size, 1, '20. 同 key 复用')
}

// 21. 本地模式禁用确认
setup()
{
  globalThis.__FORCE_DATA_MODE = 'local'
  const itemsStore = useItemsStore()
  const result = await itemsStore.confirmItem('item_1', {
    expectedRevision: 2,
    fields: { name: '台灯', model: '', category: '家居', merchant: '', priceInCents: null, purchaseDate: null, quote: '', duration: '', deadline: null },
    extractionJobId: null,
    usedSuggestionFields: [],
  }, 'key')
  assert(!result.ok, '21. 本地模式禁用确认')
  globalThis.__FORCE_DATA_MODE = 'api'
}

// ========== 候选字段处理 ==========
console.log('\n=== 候选字段处理 ===')

// 22. value=null 不清空
setup()
{
  const { useVerifyForm } = await jiti.import('../src/composables/useVerifyForm.ts')
  const form = useVerifyForm()
  form.reset(mockItem)
  assertEq(form.draft.name, '台灯', '22. 草稿从 Item 初始化')
  // null 候选不清空
  form.adoptField('quote', null)
  assertEq(form.draft.quote, '', '22. null 候选不清空')
}

// 23. 采用后修改取消标记
setup()
{
  const { useVerifyForm } = await jiti.import('../src/composables/useVerifyForm.ts')
  const form = useVerifyForm()
  form.reset(mockItem)
  form.adoptField('name', '新台灯')
  assertEq(form.adopted.name, true, '23. 采用后标记')
  assertEq(form.draft.name, '新台灯', '23. 采用后值')
  form.updateField('name', '手动修改')
  assert(!form.adopted.name, '23. 修改后取消标记')
}

// 24. usedSuggestionFields 只含采用且一致
setup()
{
  const { useVerifyForm } = await jiti.import('../src/composables/useVerifyForm.ts')
  const form = useVerifyForm()
  form.reset(mockItem)
  const candidateFields = mockSucceededJob.result.fields
  form.adoptField('name', '台灯')
  form.adoptField('priceInCents', 32900)
  // name 保持一致，price 修改后不一致
  form.updateField('price', '999.00')
  const used = form.getUsedSuggestionFields(candidateFields)
  assert(used.includes('name'), '24. name 在 usedSuggestionFields')
  assert(!used.includes('priceInCents'), '24. priceInCents 不在 usedSuggestionFields')
}

// 25. 转手动清除采用标记
setup()
{
  const { useVerifyForm } = await jiti.import('../src/composables/useVerifyForm.ts')
  const form = useVerifyForm()
  form.reset(mockItem)
  form.adoptField('name', '台灯')
  form.resetToManual()
  assert(!form.adopted.name, '25. 转手动清除采用标记')
}

// 26. 金额 0 不当空值
setup()
{
  const { useVerifyForm } = await jiti.import('../src/composables/useVerifyForm.ts')
  const form = useVerifyForm()
  form.reset(mockItem)
  form.adoptField('priceInCents', 0)
  assertEq(form.draft.price, '0', '26. 0 元采用')
  const used = form.getUsedSuggestionFields({ ...mockSucceededJob.result.fields, priceInCents: { value: 0, evidence: [{ fileId: 'file_1', quote: '¥0.00' }] } })
  assert(used.includes('priceInCents'), '26. 0 元在 usedSuggestionFields')
}

// 27. deadline 可为未来日期
setup()
{
  const { useVerifyForm } = await jiti.import('../src/composables/useVerifyForm.ts')
  const form = useVerifyForm()
  form.reset(mockItem)
  form.updateField('deadline', '2099-12-31')
  assert(form.validate(), '27. deadline 未来日期合法')
}

// 28. deadline 空值合法
setup()
{
  const { useVerifyForm } = await jiti.import('../src/composables/useVerifyForm.ts')
  const form = useVerifyForm()
  form.reset(mockItem)
  form.updateField('deadline', '')
  assert(form.validate(), '28. deadline 空值合法')
}

// ========== 结果 ==========
console.log(`\n${passCount} passed, ${failCount} failed`)
if (failCount > 0) process.exit(1)