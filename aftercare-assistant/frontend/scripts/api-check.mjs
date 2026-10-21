// API 适配检查：导入真实 HTTP/service/store 模块，仅替换 fetch 与模式配置
// 在 frontend 目录运行：npm run check:api

import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'

globalThis.__FORCE_DATA_MODE = 'api'

const jiti = createJiti(import.meta.url, {
  alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) },
})

const { createPinia, setActivePinia } = await jiti.import('pinia')
const http = await jiti.import('../src/services/http.ts')
const apiItems = await jiti.import('../src/services/api/items.ts')

const { useItemsStore, mapFieldErrors } = await jiti.import('../src/stores/items.ts')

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
let nextResponse = null

function mockFetch(url, init) {
  lastRequest = { url, method: init?.method ?? 'GET', headers: init?.headers ?? {}, body: init?.body, credentials: init?.credentials }
  if (typeof nextResponse === 'function') return nextResponse(url, init)
  return Promise.resolve(nextResponse)
}
function setResponse(status, body, contentType = 'application/json') {
  nextResponse = {
    status, ok: status >= 200 && status < 300,
    headers: { get: (name) => name === 'content-type' ? contentType : null },
    json: () => Promise.resolve(body),
    blob: () => Promise.resolve(new Blob([JSON.stringify(body)], { type: contentType })),
    text: () => Promise.resolve(typeof body === 'string' ? body : JSON.stringify(body)),
  }
}
function setResponseFn(fn) { nextResponse = fn }
globalThis.fetch = mockFetch

// ---------- 辅助 ----------

function makeItemDTO(o = {}) {
  return { id: 'item-1', name: '测试物品', model: '', category: '数码', merchant: '', priceInCents: 9900, purchaseDate: '2026-10-01', status: 'pending', source: 'manual', missing: '', quote: '', duration: '', deadline: null, icon: 'package', art: 'generic', files: [], events: [], revision: 1, createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z', ...o }
}

function mockInit(items = [makeItemDTO()]) {
  let step = 0
  setResponseFn(() => {
    step++
    if (step === 1) return Promise.resolve({ status: 200, ok: true, headers: { get: () => 'application/json' }, json: () => Promise.resolve({ data: { status: 'ok', database: 'ok' }, requestId: 'h' }) })
    return Promise.resolve({ status: 200, ok: true, headers: { get: () => 'application/json' }, json: () => Promise.resolve({ data: { items, counts: { all: items.length, pending: items.filter(i => i.status === 'pending').length, confirmed: items.filter(i => i.status === 'confirmed').length } }, requestId: 'l' }) })
  })
}

function freshStore() {
  setActivePinia(createPinia())
  return useItemsStore()
}

// ========== HTTP 层 ==========

console.log('\n=== HTTP 层 ===')

console.log('1. 请求路径与 credentials')
setResponse(200, { data: { items: [], counts: { all: 0, pending: 0, confirmed: 0 } }, requestId: 'r1' })
await http.httpGet('/items')
assert(lastRequest.url === '/api/v1/items', 'GET /items 路径正确')
assertEq(lastRequest.credentials, 'include', 'credentials: include')

console.log('2. POST Idempotency-Key')
setResponse(201, { data: makeItemDTO(), requestId: 'r2' })
await http.httpPost('/items', { name: 'x' }, { idempotencyKey: 'key-1' })
assertEq(lastRequest.headers['Idempotency-Key'], 'key-1', 'Idempotency-Key 头正确')
assertEq(lastRequest.headers['Content-Type'], 'application/json', 'JSON Content-Type 正确')

console.log('3. PATCH 请求')
setResponse(200, { data: makeItemDTO(), requestId: 'r3' })
await http.httpPatch('/items/item-1', { expectedRevision: 1, changes: { name: 'y' } })
assertEq(lastRequest.method, 'PATCH', 'PATCH 方法正确')
assert(lastRequest.body.includes('expectedRevision'), 'PATCH body 含 expectedRevision')

console.log('4. 上传 multipart Content-Type')
setResponse(201, { data: { file: { id: 'f1', name: 'a.jpg', kind: 'receipt', mimeType: 'image/jpeg', sizeBytes: 100, sha256: 'abc', uploadedAt: '2026-10-01T00:00:00Z' }, item: makeItemDTO() }, requestId: 'r4' })
const formData = new FormData()
formData.append('file', new Blob(['x'], { type: 'image/jpeg' }), 'a.jpg')
formData.append('kind', 'receipt')
formData.append('expectedRevision', '1')
await http.httpUpload('/items/item-1/files', formData, { idempotencyKey: 'key-2' })
assert(!('Content-Type' in lastRequest.headers) || !lastRequest.headers['Content-Type'], '上传不手动设置 Content-Type')
assertEq(lastRequest.headers['Idempotency-Key'], 'key-2', '上传 Idempotency-Key 正确')
assert(lastRequest.body instanceof FormData, '上传 body 是 FormData')

console.log('5. 坏 envelope：缺少 data')
setResponse(200, { requestId: 'r5' })
try { await http.httpGet('/items'); assert(false, '缺少 data 应抛错') }
catch (e) { assert(e.code === 'BAD_REQUEST', '缺少 data 抛 BAD_REQUEST') }

console.log('6. 坏 envelope：缺少 requestId')
setResponse(200, { data: [] })
try { await http.httpGet('/items'); assert(false, '缺少 requestId 应抛错') }
catch (e) { assert(e.code === 'BAD_REQUEST', '缺少 requestId 抛 BAD_REQUEST') }

console.log('7. 非 JSON 响应')
setResponse(200, '<html>not json</html>', 'text/html')
try { await http.httpGet('/items'); assert(false, '非 JSON 应抛错') }
catch (e) { assert(e.code !== undefined, '非 JSON 抛错有 code') }

console.log('8. 422 错误 fieldErrors')
setResponse(422, { error: { code: 'VALIDATION_ERROR', message: '请修正', fieldErrors: { priceInCents: '金额不合法' } }, requestId: 'r8' })
try { await http.httpPost('/items', { name: 'x' }); assert(false, '422 应抛错') }
catch (e) {
  assertEq(e.code, 'VALIDATION_ERROR', '422 code 保留')
  assertEq(e.status, 422, '422 status 保留')
  assertEq(e.fieldErrors.priceInCents, '金额不合法', 'fieldErrors 保留')
  assertEq(e.requestId, 'r8', 'requestId 保留')
}

console.log('9. 409 REVISION_CONFLICT')
setResponse(409, { error: { code: 'REVISION_CONFLICT', message: '版本冲突', details: { serverRevision: 3 } }, requestId: 'r9' })
try { await http.httpPatch('/items/item-1', { expectedRevision: 1, changes: { name: 'y' } }); assert(false, '409 应抛错') }
catch (e) {
  assertEq(e.code, 'REVISION_CONFLICT', '409 code 保留')
  assertEq(e.details.serverRevision, 3, 'details 保留')
}

console.log('10. 各 HTTP 错误码')
for (const [status, expectedCode] of [[401, 'UNAUTHENTICATED'], [404, 'NOT_FOUND'], [413, 'FILE_TOO_LARGE'], [415, 'UNSUPPORTED_FILE_TYPE'], [429, 'RATE_LIMITED']]) {
  setResponse(status, { error: { code: expectedCode, message: `err ${status}` }, requestId: `r${status}` })
  try { await http.httpGet('/items'); assert(false, `${status} 应抛错`) }
  catch (e) { assertEq(e.code, expectedCode, `${status} code = ${expectedCode}`); assertEq(e.status, status, `${status} status 保留`) }
}

console.log('11. 网络失败')
setResponseFn(() => Promise.reject(new TypeError('fetch failed')))
try { await http.httpGet('/items'); assert(false, '网络失败应抛错') }
catch (e) { assertEq(e.code, 'NETWORK_ERROR', '网络失败 code = NETWORK_ERROR') }

// ========== API 服务层 ==========

console.log('\n=== API 服务层 ===')

console.log('12. DTO 校验：缺少 revision')
setResponse(200, { data: { ...makeItemDTO(), revision: undefined }, requestId: 'r12' })
try { await apiItems.fetchItem('item-1'); assert(false, '缺少 revision 应抛错') }
catch (e) { assert(e.code === 'BAD_REQUEST', '缺少 revision 抛 BAD_REQUEST') }

console.log('13. DTO 校验：revision 非正整数')
setResponse(200, { data: { ...makeItemDTO(), revision: 0 }, requestId: 'r13' })
try { await apiItems.fetchItem('item-1'); assert(false, 'revision=0 应抛错') }
catch (e) { assert(e.code === 'BAD_REQUEST', 'revision=0 抛 BAD_REQUEST') }

console.log('14. DTO 校验：files 不是数组')
setResponse(200, { data: { ...makeItemDTO(), files: 'not-array' }, requestId: 'r14' })
try { await apiItems.fetchItem('item-1'); assert(false, 'files 非数组应抛错') }
catch (e) { assert(e.code === 'BAD_REQUEST', 'files 非数组抛 BAD_REQUEST') }

console.log('15. 正常 DTO 映射')
setResponse(200, { data: makeItemDTO({ revision: 5, name: '耳机' }), requestId: 'r15' })
const item = await apiItems.fetchItem('item-1')
assertEq(item.name, '耳机', 'DTO name 映射正确')
assertEq(item.revision, 5, 'DTO revision 映射正确')

console.log('16. createItem 请求字段白名单')
setResponse(201, { data: makeItemDTO(), requestId: 'r16' })
await apiItems.createItem({ name: 'x', model: '', category: '数码', merchant: '', priceInCents: null, purchaseDate: null, quote: '' }, 'key-16')
const reqBody = JSON.parse(lastRequest.body)
assert('name' in reqBody, 'createItem 含 name')
assert(!('id' in reqBody), 'createItem 不含 id')
assert(!('revision' in reqBody), 'createItem 不含 revision')
assert(!('status' in reqBody), 'createItem 不含 status')
assert(!('source' in reqBody), 'createItem 不含 source')

// ========== Store API 模式 ==========

console.log('\n=== Store API 模式 ===')

console.log('17. initialize 成功')
{
  const store = freshStore()
  mockInit()
  await store.initialize()
  assertEq(store.status, 'ready', 'initialize 后 status = ready')
  assertEq(store.items.length, 1, 'initialize 后 items 长度 = 1')
}

console.log('18. initialize health 失败')
{
  const store = freshStore()
  setResponse(503, { error: { code: 'AI_UNAVAILABLE', message: 'unhealthy' }, requestId: 'h2' })
  await store.initialize()
  assertEq(store.status, 'error', 'health 失败后 status = error')
}

console.log('19. add 幂等重放 upsert')
{
  const store = freshStore()
  mockInit()
  await store.initialize()
  setResponse(201, { data: makeItemDTO({ id: 'item-new', name: '新物品' }), requestId: 'c1' })
  const r1 = await store.add({ name: '新物品', model: '', category: '数码', merchant: '', priceInCents: null, purchaseDate: null, quote: '' }, 'key-add-1')
  assert(r1.ok, 'add 第一次成功')
  assertEq(store.items.length, 2, 'add 后 items 长度 = 2')
  setResponse(201, { data: makeItemDTO({ id: 'item-new', name: '新物品' }), requestId: 'c1-replay' })
  const r2 = await store.add({ name: '新物品', model: '', category: '数码', merchant: '', priceInCents: null, purchaseDate: null, quote: '' }, 'key-add-1')
  assert(r2.ok, 'add 幂等重放成功')
  assertEq(store.items.length, 2, '幂等重放不重复追加')
}

console.log('20. add 失败不更新 store')
{
  const store = freshStore()
  mockInit()
  await store.initialize()
  const beforeLen = store.items.length
  setResponse(422, { error: { code: 'VALIDATION_ERROR', message: '名称太短', fieldErrors: { name: '名称不能为空' } }, requestId: 'e1' })
  const r = await store.add({ name: '', model: '', category: '数码', merchant: '', priceInCents: null, purchaseDate: null, quote: '' }, 'key-add-2')
  assert(!r.ok, 'add 失败返回 ok=false')
  assertEq(store.items.length, beforeLen, 'add 失败后 items 不变')
  assert(r.error.code === 'VALIDATION_ERROR', 'add 422 保留 VALIDATION_ERROR')
  assert('errors' in r.error && r.error.errors.name === '名称不能为空', '422 errors.name 映射正确')
}

console.log('21. add 422 priceInCents → price')
{
  const store = freshStore()
  mockInit()
  await store.initialize()
  setResponse(422, { error: { code: 'VALIDATION_ERROR', message: '金额错误', fieldErrors: { priceInCents: '金额超出上限' } }, requestId: 'e2' })
  const r = await store.add({ name: 'x', model: '', category: '数码', merchant: '', priceInCents: 99999999, purchaseDate: null, quote: '' }, 'key-add-3')
  assert(!r.ok, 'add 422 返回失败')
  assert('errors' in r.error && r.error.errors.price === '金额超出上限', 'priceInCents 映射为 price')
}

console.log('22. uploadEvidence 成功')
{
  const store = freshStore()
  mockInit()
  await store.initialize()
  const file = new Blob(['img'], { type: 'image/jpeg' })
  Object.defineProperty(file, 'name', { value: 'test.jpg' })
  const uploadedItem = makeItemDTO({ files: [{ id: 'f1', name: 'test.jpg', kind: 'receipt', mimeType: 'image/jpeg', sizeBytes: 3, sha256: 'abc', uploadedAt: '2026-10-01T00:00:00Z' }] })
  setResponse(201, { data: { file: { id: 'f1', name: 'test.jpg', kind: 'receipt', mimeType: 'image/jpeg', sizeBytes: 3, sha256: 'abc', uploadedAt: '2026-10-01T00:00:00Z' }, item: uploadedItem }, requestId: 'u1' })
  const r = await store.uploadEvidence('item-1', file, 'receipt', 1, 'key-upload-1')
  assert(r.ok, 'uploadEvidence 成功')
  assertEq(store.items[0].files.length, 1, '上传后文件数 = 1')
}

console.log('23. uploadEvidence 409 REVISION_CONFLICT')
{
  const store = freshStore()
  mockInit()
  await store.initialize()
  const file = new Blob(['img'], { type: 'image/jpeg' })
  Object.defineProperty(file, 'name', { value: 'test.jpg' })
  setResponse(409, { error: { code: 'REVISION_CONFLICT', message: '版本冲突', details: { serverRevision: 5 } }, requestId: 'u-409' })
  const r = await store.uploadEvidence('item-1', file, 'receipt', 1, 'key-upload-2')
  assert(!r.ok, 'uploadEvidence 409 返回失败')
  assertEq(r.error.code, 'REVISION_CONFLICT', '409 保留 REVISION_CONFLICT')
  assertEq(r.error.status, 409, '409 保留 status')
}

console.log('24. uploadEvidence 失败不更新 store')
{
  const store = freshStore()
  mockInit()
  await store.initialize()
  const beforeFiles = store.items[0].files.length
  const file = new Blob(['img'], { type: 'image/jpeg' })
  Object.defineProperty(file, 'name', { value: 'test.jpg' })
  setResponse(413, { error: { code: 'FILE_TOO_LARGE', message: '文件过大' }, requestId: 'u-413' })
  const r = await store.uploadEvidence('item-1', file, 'receipt', 1, 'key-upload-3')
  assert(!r.ok, 'uploadEvidence 413 返回失败')
  assertEq(store.items[0].files.length, beforeFiles, '上传失败后文件数不变')
}

console.log('25. reloadItem 成功')
{
  const store = freshStore()
  mockInit()
  await store.initialize()
  setResponse(200, { data: makeItemDTO({ name: '更新后', revision: 2 }), requestId: 'r25' })
  const r = await store.reloadItem('item-1')
  assert(r.ok, 'reloadItem 成功')
  assertEq(store.items[0].name, '更新后', 'reloadItem 更新 name')
  assertEq(store.items[0].revision, 2, 'reloadItem 更新 revision')
}

console.log('26. reloadItem 404')
{
  const store = freshStore()
  mockInit()
  await store.initialize()
  setResponse(404, { error: { code: 'NOT_FOUND', message: '物品不存在' }, requestId: 'r404' })
  const r = await store.reloadItem('item-missing')
  assert(!r.ok, 'reloadItem 404 返回失败')
  assertEq(r.error.code, 'NOT_FOUND', '404 保留 NOT_FOUND')
}

// ========== 幂等 key 管理 ==========

console.log('\n=== 幂等 key 管理 ===')

console.log('27. 同操作重试复用 key')
{
  const store = freshStore()
  mockInit()
  await store.initialize()
  setResponseFn(() => Promise.reject(new TypeError('network')))
  const r1 = await store.add({ name: 'x', model: '', category: '数码', merchant: '', priceInCents: null, purchaseDate: null, quote: '' }, 'same-key')
  assert(!r1.ok, '第一次 add 失败')
  setResponse(201, { data: makeItemDTO({ id: 'item-retry', name: 'x' }), requestId: 'c-retry' })
  const r2 = await store.add({ name: 'x', model: '', category: '数码', merchant: '', priceInCents: null, purchaseDate: null, quote: '' }, 'same-key')
  assert(r2.ok, '同 key 重试成功')
  assertEq(lastRequest.headers['Idempotency-Key'], 'same-key', '重试使用同一 key')
}

console.log('28. 不同 key 不同操作')
{
  const store = freshStore()
  mockInit()
  await store.initialize()
  setResponse(201, { data: makeItemDTO({ id: 'item-a', name: 'a' }), requestId: 'ca' })
  await store.add({ name: 'a', model: '', category: '数码', merchant: '', priceInCents: null, purchaseDate: null, quote: '' }, 'key-a')
  assertEq(lastRequest.headers['Idempotency-Key'], 'key-a', '第一次 key-a')
  setResponse(201, { data: makeItemDTO({ id: 'item-b', name: 'b' }), requestId: 'cb' })
  await store.add({ name: 'b', model: '', category: '数码', merchant: '', priceInCents: null, purchaseDate: null, quote: '' }, 'key-b')
  assertEq(lastRequest.headers['Idempotency-Key'], 'key-b', '第二次 key-b')
  assertEq(store.items.length, 3, '两次不同 key 追加两条')
}

// ========== 负责人回归：调用实际操作管理器与乱序响应 ==========
console.log('29. 上传操作冻结真实 File/key/revision')
{
  const { createUploadOperation } = await jiti.import('../src/services/upload-operation.ts')
  const operation = createUploadOperation()
  const file = new File(['first'], 'same.png', { type: 'image/png' })
  const first = operation.get('item-1', file, 'receipt', 1)
  const retry = operation.get('item-1', file, 'receipt', 9)
  assert(first === retry, '重试复用同一操作对象')
  assertEq(retry.expectedRevision, 1, '刷新版本不修改原 revision')
  assertEq(retry.key, first.key, '刷新版本不修改原 key')
  assert(retry.file === file, '重试持有原 File')
  const changedKind = operation.get('item-1', file, 'chat', 9)
  assert(changedKind.key !== first.key, '修改类型产生新 key')
  const other = new File(['other'], 'same.png', { type: 'image/png' })
  const changedFile = operation.get('item-1', other, 'chat', 9)
  assert(changedFile.key !== changedKind.key, '同名同大小的新 File 也属于新操作')
  operation.clear()
  assert(operation.get('item-1', other, 'chat', 9).key !== changedFile.key, '成功/明确结束后新操作换 key')
}
function deferredResponses() {
  const calls = []
  setResponseFn((url, init) => new Promise(resolve => calls.push({ url, init, resolve })))
  return calls
}
function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
}
function resolveItem(call, revision, id = 'item-1') {
  call.resolve(jsonResponse({ data: makeItemDTO({ revision, id }), requestId: 'regression' }))
}
console.log('30. 详情乱序返回不降低 revision')
{
  const store = freshStore(); mockInit(); await store.initialize()
  const calls = deferredResponses()
  const old = store.reloadItem('item-1')
  const latest = store.reloadItem('item-1')
  assert(calls[0].init.signal.aborted, '新详情请求取消旧请求')
  resolveItem(calls[1], 3); await latest
  resolveItem(calls[0], 2); await old
  assertEq(store.items[0].revision, 3, '旧响应不能覆盖新详情')
  assertEq(store.detailLoading, false, '当前详情读取完成')
}
console.log('31. 切换物品后旧错误不污染新目标')
{
  const store = freshStore(); mockInit(); await store.initialize()
  const calls = deferredResponses()
  const old = store.reloadItem('item-1')
  const latest = store.reloadItem('item-2')
  calls[0].resolve(jsonResponse({ error: { code: 'NOT_FOUND', message: '旧请求错误' }, requestId: 'old' }, 404))
  await old
  assertEq(store.detailItemId, 'item-2', '状态属于新目标')
  assertEq(store.detailError, null, '旧错误不写入当前状态')
  assertEq(store.detailLoading, true, '旧请求不能清掉新 loading')
  resolveItem(calls[1], 2, 'item-2'); await latest
}
console.log('32. 缓存物品 404 后移除过期记录')
{
  const store = freshStore(); mockInit(); await store.initialize()
  setResponse(404, { error: { code: 'NOT_FOUND', message: '已删除' }, requestId: 'gone' })
  await store.reloadItem('item-1')
  assertEq(store.getItemById('item-1'), undefined, '404 不保留可操作的缓存物品')
  assertEq(store.detailError.code, 'NOT_FOUND', '当前目标保留 404 状态')
}
console.log('33. 详情晚于编辑返回，不覆盖写入结果')
{
  const store = freshStore(); mockInit(); await store.initialize()
  const calls = deferredResponses()
  const detail = store.reloadItem('item-1')
  const update = store.update('item-1', { name: '修改' })
  resolveItem(calls[1], 4); await update
  resolveItem(calls[0], 2); await detail
  assertEq(store.getItemById('item-1').revision, 4, '旧详情不覆盖编辑结果')
}
console.log('34. 初始化列表晚返回不覆盖期间获取的详情')
{
  const store = freshStore()
  let resolveList
  setResponseFn((url) => {
    if (url.endsWith('/health')) return Promise.resolve(jsonResponse({ data: { status: 'ok', database: 'ok' }, requestId: 'health' }))
    return new Promise(resolve => { resolveList = resolve })
  })
  const init = store.initialize()
  while (!resolveList) await new Promise(resolve => setTimeout(resolve, 0))
  setResponse(200, { data: makeItemDTO({ revision: 5 }), requestId: 'new-detail' })
  await store.reloadItem('item-1')
  resolveList(jsonResponse({ data: { items: [makeItemDTO({ revision: 1 })] }, requestId: 'old-list' }))
  await init
  assertEq(store.getItemById('item-1').revision, 5, '初始化结果保留更新的详情')
}

console.log('35. 上传网络重试的实际 multipart 保留原快照')
{
  const { createUploadOperation } = await jiti.import('../src/services/upload-operation.ts')
  const operation = createUploadOperation()
  const store = freshStore(); mockInit(); await store.initialize()
  const file = new File(['fixture'], 'fixture.png', { type: 'image/png' })
  const first = operation.get('item-1', file, 'receipt', 1)
  const send = op => store.uploadEvidence(op.itemId, op.file, op.kind, op.expectedRevision, op.key)
  setResponseFn(() => Promise.reject(new TypeError('network')))
  await send(first)
  const firstKey = lastRequest.headers['Idempotency-Key']
  store.items[0].revision = 9
  const retry = operation.get('item-1', file, 'receipt', store.items[0].revision)
  await send(retry)
  assertEq(lastRequest.headers['Idempotency-Key'], firstKey, '实际上传重试请求头 key 不变')
  assertEq(lastRequest.body.get('expectedRevision'), '1', '实际 multipart 保留原 revision')
  assertEq(lastRequest.body.get('kind'), 'receipt', '实际 multipart 保留类型')
  assertEq(lastRequest.body.get('file').name, 'fixture.png', '实际 multipart 保留文件')
  assertEq(lastRequest.headers['Content-Type'], undefined, '实际上传由浏览器生成 boundary')
  assertEq(store.items[0].files.length, 0, '网络失败不产生凭证')
}

console.log('36. 核对 422 嵌套字段映射与草稿保留')
{
  const store = freshStore(); mockInit(); await store.initialize()
  const { useVerifyForm } = await jiti.import('../src/composables/useVerifyForm.ts')
  const form = useVerifyForm()
  form.reset(store.items[0])
  const originalDraftPrice = form.draft.price
  const request = { expectedRevision: 1, fields: form.getConfirmFields(), extractionJobId: null, usedSuggestionFields: [] }
  setResponse(422, { error: { code: 'VALIDATION_ERROR', message: '请检查核对字段', fieldErrors: {
    'fields.priceInCents': '金额超出允许范围',
    'fields.purchaseDate': '购买日期不能是未来日期',
    'fields.name': '名称需要补充',
    extractionJobId: '关联的提取任务不可用',
  } }, requestId: 'confirm-fields' })
  const result = await store.confirmItem('item-1', request, 'key-confirm-fields')
  assert(!result.ok, '核对 422 返回失败')
  assertEq(result.error.errors.price, '金额超出允许范围', 'fields.priceInCents 映射到 price')
  assertEq(result.error.errors.date, '购买日期不能是未来日期', 'fields.purchaseDate 映射到 date')
  assertEq(result.error.errors.name, '名称需要补充', 'fields.name 映射到 name')
  assertEq(result.error.errors.extractionJobId, '关联的提取任务不可用', '非表单字段错误保留给通用提示')
  form.setFieldErrors(result.error.errors)
  assertEq(form.errors.price, '金额超出允许范围', '真实核对表单读取到金额错误')
  assertEq(form.errors.date, '购买日期不能是未来日期', '真实核对表单读取到日期错误')
  assertEq(form.draft.price, originalDraftPrice, '服务端校验失败保留金额草稿')
  assertEq(store.items[0].revision, 1, '服务端校验失败不更新物品版本')
  assertEq(mapFieldErrors({ 'changes.purchaseDate': '日期错误' }).date, '日期错误', '编辑嵌套日期字段兼容')
}

// ========== 结果 ==========

console.log(`\n${passCount} passed, ${failCount} failed`)
if (failCount > 0) process.exit(1)
