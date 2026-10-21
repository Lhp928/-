// 真实详情/确认 SFC → Pinia → HTTP decoder；仅 DOM 宿主和服务端响应使用合成替身。
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { setImmediate as immediate } from 'node:timers/promises'
import ts from 'typescript'
import { parse, compileScript } from '@vue/compiler-sfc'
import { createJiti } from 'jiti'

const src = fileURLToPath(new URL('../src', import.meta.url))
const jiti = createJiti(import.meta.url, { alias: { '@': src } })
const previous = Object.fromEntries(['fetch', 'document', 'HTMLElement', '__FORCE_DATA_MODE'].map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)]))
globalThis.__FORCE_DATA_MODE = 'api'
const vue = await jiti.import('vue')
const { createRenderer, computed, h, nextTick } = vue
const { createPinia, setActivePinia, disposePinia } = await jiti.import('pinia')
const { useItemsStore } = await jiti.import('../src/stores/items.ts')
const { useExtractionStore } = await jiti.import('../src/stores/extraction.ts')
const { useExportStore } = await jiti.import('../src/stores/export.ts')
const { deleteEvidenceFile } = await jiti.import('../src/services/api/evidence.ts')

class HostNode {
  constructor(type, text = '') { this.type = type; this.text = text; this.children = []; this.parent = null; this.props = {}; this.inert = false }
  focus() { document.activeElement = this }
  closest() { for (let node = this; node; node = node.parent) if (node.inert) return node; return null }
  get isConnected() { return this.parent !== null }
  getClientRects() { return [{}] }
  querySelector(selector) { return descendants(this).find(node => selector === 'button' ? node.type === 'button' : node.props.id === selector.slice(1)) }
}
const body = new HostNode('body')
body.style = { overflow: '' }
const root = new HostNode('root'); root.props.id = 'app'; body.children.push(root); root.parent = body
globalThis.document = {
  hidden: false, activeElement: null, body,
  addEventListener() {}, removeEventListener() {},
  getElementById: id => descendants(body).find(node => node.props.id === id) ?? null,
  querySelectorAll: () => descendants(root).filter(node => node.type === 'button' && !node.props.disabled),
}
globalThis.HTMLElement = HostNode
const insert = (node, parent, anchor = null) => {
  if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1)
  node.parent = parent
  const index = anchor ? parent.children.indexOf(anchor) : -1
  if (index < 0) parent.children.push(node)
  else parent.children.splice(index, 0, node)
}
const renderer = createRenderer({
  createElement: type => new HostNode(type), createText: text => new HostNode('#text', text),
  createComment: text => new HostNode('#comment', text), insert,
  remove(node) { if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1); node.parent = null },
  setText(node, text) { node.text = text }, setElementText(node, text) { node.text = text; node.children = [] },
  parentNode: node => node.parent,
  nextSibling: node => node.parent?.children[node.parent.children.indexOf(node) + 1] ?? null,
  patchProp(node, key, _old, value) { node.props[key] = value },
  querySelector: () => body,
  insertStaticContent(content, parent, anchor) { const node = new HostNode('#static', content); insert(node, parent, anchor); return [node, node] },
})
function descendants(node) { return [node, ...node.children.flatMap(descendants)] }
const text = node => (node.type === '#comment' ? '' : node.text) + node.children.map(text).join('')
const find = predicate => { const node = descendants(body).find(predicate); assert.ok(node, '真实组件应渲染目标节点'); return node }
const button = label => find(node => node.type === 'button' && text(node) === label)
const danger = () => find(node => node.type === 'button' && node.props.class === 'danger')
const flush = async () => { await nextTick(); await immediate(); await nextTick() }
const components = new Map()
async function loadSfc(filename) {
  if (components.has(filename)) return components.get(filename)
  const { descriptor } = parse(fs.readFileSync(filename, 'utf8'), { filename })
  const script = compileScript(descriptor, { id: path.basename(filename), inlineTemplate: true })
  const ast = ts.createSourceFile(filename + '.ts', script.content, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS)
  const imports = new Map()
  for (const statement of ast.statements) {
    if (!ts.isImportDeclaration(statement) || statement.importClause?.isTypeOnly) continue
    const source = statement.moduleSpecifier.text
    const target = source.startsWith('@/') ? path.join(src, source.slice(2)) : source.startsWith('.') ? path.resolve(path.dirname(filename), source) : source
    imports.set(source, source.endsWith('.vue') ? { default: await loadSfc(target), __esModule: true } : source === 'vue' ? vue : await jiti.import(target))
  }
  const output = ts.transpileModule(script.content, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText
  const module = { exports: {} }
  new Function('require', 'module', 'exports', output)(source => { assert.ok(imports.has(source), `未解析模块 ${source}`); return imports.get(source) }, module, module.exports)
  components.set(filename, module.exports.default)
  return module.exports.default
}

const initial = () => ({ id: 'delete_item', name: '合成耳机', model: 'X1 / 黑色', category: '数码', merchant: '合成商家', priceInCents: 2901,
  purchaseDate: '2026-10-01', quote: '七天无理由退货', duration: '', deadline: null, status: 'confirmed', source: 'manual', revision: 2,
  missing: '', icon: 'package', art: 'generic', createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z',
  files: ['file_1', 'file_2'].map((id, i) => ({ id, name: `合成凭证${i + 1}.png`, kind: 'screenshot', mimeType: 'image/png', sizeBytes: 100, sha256: 'a'.repeat(64), uploadedAt: '2026-10-01T00:00:00Z' })), events: [] })
const json = data => new Response(JSON.stringify({ data, requestId: 'delete_fixture' }), { headers: { 'Content-Type': 'application/json' } })
const failure = (status, code) => new Response(JSON.stringify({ error: { code, message: `合成错误 ${code}` }, requestId: 'delete_fixture' }), { status, headers: { 'Content-Type': 'application/json' } })
const key = '12345678-1234-4234-8234-123456789abc'
let passed = 0
const check = (label, run) => { run(); passed++; console.log(`✓ ${label}`) }
const fixtures = new Set()
const piniaInstances = new Set()
async function fixture(ItemDetail) {
  let saved = initial()
  let onDelete = () => commit()
  const requests = []
  function commit() {
    saved = { ...saved, files: saved.files.filter(file => file.id !== 'file_1'), revision: saved.revision + 1,
      events: [...saved.events, { id: 'deleted_event', date: '2026-10-20', title: '删除凭证', note: '移除合成凭证' }] }
    return json({ deletedFileId: 'file_1', item: structuredClone(saved) })
  }
  globalThis.fetch = async (url, init) => {
    const request = { path: String(url), method: init.method, body: init.body ? JSON.parse(init.body) : null, headers: init.headers }
    requests.push(request)
    if (request.method === 'DELETE') return onDelete(request)
    if (request.path.endsWith('/health')) return json({ status: 'ok', database: 'ok' })
    if (request.path.endsWith('/items/delete_item')) return json(structuredClone(saved))
    if (request.path.endsWith('/items')) return json({ items: [structuredClone(saved)], counts: { all: 1, pending: 0, confirmed: 1 } })
    throw new Error(`测试不允许额外 HTTP: ${request.method} ${request.path}`)
  }
  const pinia = createPinia(); setActivePinia(pinia); piniaInstances.add(pinia)
  const store = useItemsStore(pinia); await store.initialize()
  const extraction = useExtractionStore(pinia); const exports = useExportStore(pinia)
  const app = renderer.createApp({ setup() {
    const current = computed(() => store.getItemById('delete_item'))
    return () => h(ItemDetail, { item: current.value, showBack: false, notFound: false })
  } })
  app.use(pinia); app.mount(root); await flush()
  await find(node => node.props.id === 'tab-evidence').props.onClick(); await flush()
  const result = { store, extraction, exports, requests, pinia, commit,
    get saved() { return saved }, set saved(value) { saved = value },
    set onDelete(value) { onDelete = value },
    get deletes() { return requests.filter(request => request.method === 'DELETE') },
    async open() { await find(node => node.props['aria-label'] === '删除凭证 合成凭证1.png').props.onClick(); await flush() },
    async remove() { assert.equal(danger().props.disabled, false); await danger().props.onClick(); await flush() },
    dispose() { app.unmount(); disposePinia(pinia); piniaInstances.delete(pinia); fixtures.delete(result) },
  }
  fixtures.add(result)
  return result
}

try {
  const ItemDetail = await loadSfc(path.join(src, 'components/items/ItemDetail.vue'))
  {
    const f = await fixture(ItemDetail); await f.open()
    check('点击详情凭证删除入口只打开二次确认，默认聚焦取消且不发 DELETE', () => {
      assert.match(text(body), /删除这张凭证？/); assert.equal(f.deletes.length, 0)
      assert.equal(text(document.activeElement), '取消'); assert.equal(root.inert, true)
    })
    await button('取消').props.onClick(); await flush()
    check('取消不改变凭证或人工字段，并恢复背景交互', () => {
      assert.equal(f.store.items[0].files.length, 2); assert.equal(f.deletes.length, 0); assert.equal(root.inert, false)
    })
    await f.open()
    let release
    f.onDelete = () => new Promise(resolve => { release = resolve })
    const saving = danger().props.onClick(); await flush()
    const blocked = await f.store.update('delete_item', { model: '不能并行写入' })
    check('删除等待期间按钮禁用，busy 防止双击及并行编辑写入', () => {
      assert.equal(f.store.deleting, true); assert.equal(danger().props.disabled, true); assert.equal(button('取消').props.disabled, true)
      assert.equal(blocked.ok, false); assert.equal(f.deletes.length, 1); assert.equal(f.requests.some(r => r.method === 'PATCH'), false)
    })
    f.extraction.jobItemId = 'delete_item'; f.extraction.jobId = 'old_extraction'; f.extraction.jobStatus = 'succeeded'
    f.exports.jobItemId = 'delete_item'; f.exports.jobId = 'old_export'; f.exports.jobStatus = 'succeeded'
    release(f.commit()); await saving; await flush()
    check('DELETE 使用约定 JSON 版本与 UUID 幂等键，成功后只移除目标凭证', () => {
      const request = f.deletes[0]
      assert.equal(request.path, '/api/v1/items/delete_item/files/file_1'); assert.deepEqual(request.body, { expectedRevision: 2 })
      assert.match(request.headers['Idempotency-Key'], /^[0-9a-f-]{36}$/i)
      assert.equal(request.headers['Content-Type'], 'application/json'); assert.deepEqual(f.store.items[0].files.map(file => file.id), ['file_2'])
    })
    check('成功保留整物品、已核对状态和全部人工字段，追加时间线并清理旧任务', () => {
      const item = f.store.items[0]
      for (const field of ['name', 'model', 'category', 'merchant', 'priceInCents', 'purchaseDate', 'quote', 'duration', 'deadline', 'status']) assert.equal(item[field], initial()[field])
      assert.equal(f.store.items.length, 1); assert.equal(item.revision, 3); assert.equal(item.events[0].title, '删除凭证')
      assert.equal(f.extraction.jobId, null); assert.equal(f.exports.jobId, null); assert.equal(f.store.deleting, false); assert.equal(root.inert, false)
    })
    const freshPinia = createPinia(); piniaInstances.add(freshPinia); setActivePinia(freshPinia)
    const fresh = useItemsStore(freshPinia); await fresh.initialize(); await fresh.reloadItem('delete_item')
    check('新 Pinia 会话重新 GET 后仍只剩另一张凭证，人工规格和状态保留', () => {
      assert.deepEqual(fresh.items[0].files.map(file => file.id), ['file_2']); assert.equal(fresh.items[0].model, 'X1 / 黑色'); assert.equal(fresh.items[0].status, 'confirmed')
    })
    disposePinia(freshPinia); piniaInstances.delete(freshPinia); f.dispose()
  }
  for (const [status, code] of [[401, 'UNAUTHENTICATED'], [404, 'NOT_FOUND'], [422, 'VALIDATION_ERROR'], [500, 'INTERNAL_ERROR'], [503, 'AI_UNAVAILABLE'], [409, 'JOB_IN_PROGRESS']]) {
    const f = await fixture(ItemDetail); await f.open(); const before = JSON.stringify(f.store.items)
    f.onDelete = () => failure(status, code); await f.remove()
    check(`${status} ${code} 显示错误并保留原凭证、字段和弹窗，不自动重试`, () => {
      assert.equal(JSON.stringify(f.store.items), before); assert.equal(f.deletes.length, 1); assert.equal(f.store.deleting, false)
      assert.ok(descendants(body).some(node => node.props.role === 'alert'))
      if (code === 'JOB_IN_PROGRESS') assert.match(text(body), /识别或导出任务正在处理/)
    })
    f.dispose()
  }
  {
    const f = await fixture(ItemDetail); await f.open(); f.onDelete = () => failure(409, 'REVISION_CONFLICT'); await f.remove()
    check('版本冲突禁用直接删除，要求显式获取最新资料', () => {
      assert.equal(danger().props.disabled, true); assert.ok(button('重新获取最新资料'))
    })
    f.saved = { ...f.saved, revision: 3, model: '他处已修改规格' }
    await button('重新获取最新资料').props.onClick(); await flush()
    check('409 重读只 GET 不自动删除，并展示最新资料供再次确认', () => {
      assert.equal(f.deletes.length, 1); assert.equal(f.store.items[0].model, '他处已修改规格'); assert.equal(danger().props.disabled, false)
    })
    f.onDelete = () => f.commit(); await f.remove()
    check('409 后再次点击使用新版本和新幂等键，保留并发修改字段', () => {
      assert.deepEqual(f.deletes[1].body, { expectedRevision: 3 }); assert.notEqual(f.deletes[0].headers['Idempotency-Key'], f.deletes[1].headers['Idempotency-Key'])
      assert.equal(f.store.items[0].model, '他处已修改规格'); assert.equal(f.store.items[0].revision, 4)
    })
    f.dispose()
  }
  {
    const f = await fixture(ItemDetail); await f.open(); const before = JSON.stringify(f.store.items)
    let replay
    f.onDelete = () => { replay = f.commit(); throw new TypeError('模拟服务端已提交后响应丢失') }
    await f.remove()
    check('响应丢失只提示结果未知，不乐观删除或伪造失败回滚', () => {
      assert.equal(JSON.stringify(f.store.items), before); assert.match(text(body), /服务端处理结果尚未确认/); assert.equal(f.deletes.length, 1)
    })
    await button('取消').props.onClick(); await flush(); await f.open(); f.onDelete = () => replay
    await f.remove()
    check('未知结果关闭重开后重试完全复用幂等键与版本，重放只产生一次删除事件', () => {
      assert.equal(f.deletes[0].headers['Idempotency-Key'], f.deletes[1].headers['Idempotency-Key']); assert.deepEqual(f.deletes[0].body, f.deletes[1].body)
      assert.equal(f.store.items[0].events.length, 1); assert.equal(f.store.items[0].files.length, 1); assert.equal(f.store.items[0].revision, 3)
    })
    f.dispose()
  }
  for (const mutate of [data => { data.deletedFileId = 'other_file' }, data => { data.item.id = 'other_item' }, data => { data.item.revision = 8 }, data => { data.item.files = initial().files }]) {
    const f = await fixture(ItemDetail); const before = JSON.stringify(f.store.items)
    f.onDelete = () => { const data = { deletedFileId: 'file_1', item: { ...initial(), files: [initial().files[1]], revision: 3 } }; mutate(data); return json(data) }
    const result = await f.store.deleteEvidence('delete_item', 'file_1', 2, key)
    check('不匹配的删除成功响应被运行时校验拒绝，不污染 store', () => {
      assert.equal(result.ok, false); assert.equal(result.error.code, 'BAD_REQUEST'); assert.equal(JSON.stringify(f.store.items), before)
    })
    f.dispose()
  }
  {
    const f = await fixture(ItemDetail); const count = f.requests.length
    for (const args of [['', 'file_1', 2], ['delete_item', 'f'.repeat(129), 2], ['delete_item', 'file_1', 0]]) {
      await assert.rejects(deleteEvidenceFile(...args, key), error => error.code === 'VALIDATION_ERROR')
    }
    check('空或超长资源标识及非法版本在 HTTP 前拒绝', () => assert.equal(f.requests.length, count))
    f.dispose()
  }
} finally {
  for (const fixture of fixtures) fixture.dispose()
  for (const pinia of piniaInstances) disposePinia(pinia)
  for (const [key, descriptor] of Object.entries(previous)) {
    if (descriptor) Object.defineProperty(globalThis, key, descriptor)
    else delete globalThis[key]
  }
}
console.log(`evidence delete: ${passed} passed, 0 failed`)
