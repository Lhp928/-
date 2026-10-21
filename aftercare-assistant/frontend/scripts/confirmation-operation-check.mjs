// 确认操作快照与真实 items store 的针对性回归；仅替换 fetch。
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'
const previousMode = globalThis.__FORCE_DATA_MODE
const previousFetch = globalThis.fetch
globalThis.__FORCE_DATA_MODE = 'api'
const jiti = createJiti(import.meta.url, { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } })
const { createConfirmationOperation } = await jiti.import('../src/services/confirmation-operation.ts')
const { createPinia, setActivePinia } = await jiti.import('pinia')
const { useItemsStore } = await jiti.import('../src/stores/items.ts')
const { isApiMode } = await jiti.import('../src/config/data-mode.ts')
let count = 0
function check(label, run) { run(); count++; console.log(`✓ ${label}`) }
const fields = { name: '台灯', model: '', category: '家居', merchant: '', priceInCents: 0, purchaseDate: null, quote: '', duration: '', deadline: null }
const request = { expectedRevision: 2, fields, extractionJobId: null, usedSuggestionFields: [] }
const operation = createConfirmationOperation()
const first = operation.get('item_1', request)
check('首个操作具有真实幂等 key', () => assert.match(first.key, /^[0-9a-f-]{36}$/i))
check('刷新 revision 后重试仍保留原 key 和完整请求', () => { const retry = operation.get('item_1', { ...request, expectedRevision: 99 }); assert.equal(retry.key, first.key); assert.deepEqual(retry.request, request) })
check('返回副本不能污染内部快照', () => { first.request.fields.name = '外部污染'; first.request.usedSuggestionFields.push('name'); first.request.expectedRevision = 99; const retry = operation.get('item_1', request); assert.deepEqual(retry.request, request); assert.equal(retry.key, first.key) })
let previous = first
check('修改字段建立新操作', () => { const changed = operation.get('item_1', { ...request, fields: { ...fields, name: '新名称' } }); assert.notEqual(changed.key, previous.key); previous = changed })
check('转为关联提取任务建立新操作', () => { const changed = operation.get('item_1', { ...previous.request, extractionJobId: 'job_1' }); assert.notEqual(changed.key, previous.key); previous = changed })
check('采用来源变化建立新操作', () => { const changed = operation.get('item_1', { ...previous.request, usedSuggestionFields: ['name'] }); assert.notEqual(changed.key, previous.key); previous = changed })
check('切换物品建立新操作', () => { const changed = operation.get('item_2', previous.request); assert.notEqual(changed.key, previous.key); assert.equal(changed.itemId, 'item_2'); previous = changed })
check('clear 后相同输入也是下一次新操作', () => { operation.clear(); assert.notEqual(operation.get('item_2', previous.request).key, previous.key) })

const item = { ...fields, id: 'item_1', status: 'pending', source: 'manual', missing: '', icon: 'package', art: 'generic', files: [], events: [], revision: 2, createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z' }
const confirmed = { ...item, status: 'confirmed', revision: 3, duration: '一年', deadline: '2099-01-01', events: [{ id: 'event_1', date: '2026-10-13T00:00:00Z', title: '用户核对信息', note: '服务端事件' }], files: [{ id: 'file_1', name: '原始凭证.png', kind: 'receipt', mimeType: 'image/png', sizeBytes: 100, sha256: 'a'.repeat(64), uploadedAt: '2026-10-01T00:00:00Z' }] }
const json = (data) => new Response(JSON.stringify({ data, requestId: 'req_confirm_check' }), { status: 200, headers: { 'Content-Type': 'application/json' } })
let respond = (url) => json(url.endsWith('/health') ? { status: 'ok', database: 'ok' } : { items: [item], counts: { all: 1, pending: 1, confirmed: 0 } })
let calls = 0
globalThis.fetch = async (url, init) => { calls++; return respond(String(url), init) }
try {
  setActivePinia(createPinia())
  const store = useItemsStore()
  await store.initialize()
  check('真实 store 实际运行 API 模式', () => { assert.equal(isApiMode(), true); assert.equal(store.status, 'ready'); assert.equal(calls, 2) })
  respond = () => json(confirmed)
  const saved = await store.confirmItem('item_1', request, 'confirmation_success')
  check('确认成功采用完整服务端 Item', () => { assert.equal(saved.ok, true); assert.deepEqual(JSON.parse(JSON.stringify(store.getItemById('item_1'))), confirmed); assert.equal(store.items.length, 1); assert.equal(store.confirming, false) })
  const before = JSON.stringify(store.items)
  respond = () => new Response(JSON.stringify({ error: { code: 'REVISION_CONFLICT', message: '版本变化', fieldErrors: {}, details: {} }, requestId: 'req_conflict' }), { status: 409, headers: { 'Content-Type': 'application/json' } })
  const rejected = await store.confirmItem('item_1', { ...request, expectedRevision: 3 }, 'confirmation_conflict')
  check('确认失败保留 store 与错误 code', () => { assert.equal(rejected.ok, false); assert.equal(rejected.error.code, 'REVISION_CONFLICT'); assert.equal(JSON.stringify(store.items), before); assert.equal(store.confirming, false) })
  let release
  respond = () => new Promise((resolve) => { release = resolve })
  const pending = store.confirmItem('item_1', { ...request, expectedRevision: 3 }, 'confirmation_pending')
  const sent = calls
  const concurrent = await store.confirmItem('item_1', { ...request, expectedRevision: 3 }, 'confirmation_duplicate')
  check('并发确认被拒绝且不发第二次请求', () => { assert.equal(concurrent.ok, false); assert.equal(calls, sent); assert.equal(store.confirming, true) })
  release(json({ ...confirmed, revision: 4 }))
  await pending
  check('首个确认结束释放锁并更新版本', () => { assert.equal(store.confirming, false); assert.equal(store.getItemById('item_1').revision, 4) })
} finally {
  globalThis.fetch = previousFetch
  if (previousMode === undefined) delete globalThis.__FORCE_DATA_MODE
  else globalThis.__FORCE_DATA_MODE = previousMode
}
console.log(`confirmation operation: ${count} passed, 0 failed`)
