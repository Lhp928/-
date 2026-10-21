// 真实 Workspace/详情/二次确认 SFC、Vue Router、Pinia 与 HTTP decoder；仅 DOM 和服务端响应使用合成替身。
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
const previous = Object.fromEntries(['fetch', 'document', 'window', 'HTMLElement', '__FORCE_DATA_MODE'].map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)]))
globalThis.__FORCE_DATA_MODE = 'api'
const vue = await jiti.import('vue')
const { createRenderer, h, nextTick, provide } = vue
const { createRouter, createMemoryHistory, RouterView } = await jiti.import('vue-router')
const { useItemsWorkspace } = await jiti.import('../src/composables/useItemsWorkspace.ts')
const workspaceContext = await jiti.import('../src/composables/itemsWorkspaceContext.ts')
const { ItemsWorkspaceKey } = workspaceContext
const { createPinia, setActivePinia, disposePinia } = await jiti.import('pinia')
const { useItemsStore } = await jiti.import('../src/stores/items.ts')
const { useExtractionStore } = await jiti.import('../src/stores/extraction.ts')
const { useExportStore } = await jiti.import('../src/stores/export.ts')
const { deleteItem: deleteItemApi } = await jiti.import('../src/services/api/items.ts')

class HostNode {
  constructor(type, text = '') { this.type = type; this.text = text; this.children = []; this.parent = null; this.props = {}; this.inert = false; this.style = {}; this.tagName = type.toUpperCase() }
  addEventListener() {}
  removeEventListener() {}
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
    imports.set(source, source.endsWith('.vue') ? { default: await loadSfc(target), __esModule: true } : source === 'vue' ? vue : source.endsWith('itemsWorkspaceContext') ? workspaceContext : await jiti.import(target))
  }
  const output = ts.transpileModule(script.content, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText
  const module = { exports: {} }
  new Function('require', 'module', 'exports', output)(source => { assert.ok(imports.has(source), `未解析模块 ${source}`); return imports.get(source) }, module, module.exports)
  components.set(filename, module.exports.default)
  return module.exports.default
}

const initial = (id = 'delete_item') => ({ id, name: id === 'delete_item' ? '合成耳机' : '合成音箱', model: 'X1 / 黑色', category: '数码', merchant: '合成商家', priceInCents: 2901,
  purchaseDate: '2026-10-01', quote: '七天无理由退货', duration: '', deadline: null, status: 'confirmed', source: 'manual', revision: 2,
  missing: '', icon: 'package', art: 'generic', createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z',
  files: [{ id: 'file_1', name: '合成凭证.png', kind: 'screenshot', mimeType: 'image/png', sizeBytes: 100, sha256: 'a'.repeat(64), uploadedAt: '2026-10-01T00:00:00Z' }], events: [] })
const json = data => new Response(JSON.stringify({ data, requestId: 'item_delete_fixture' }), { headers: { 'Content-Type': 'application/json' } })
const failure = (status, code) => new Response(JSON.stringify({ error: { code, message: `合成错误 ${code}` }, requestId: 'item_delete_fixture' }), { status, headers: { 'Content-Type': 'application/json' } })
const key = '12345678-1234-4234-8234-123456789abc'
let passed = 0
const check = (label, run) => { run(); passed++; console.log(`✓ ${label}`) }
const fixtures = new Set()
const piniaInstances = new Set()

async function fixture(Workspace, { mobile = false } = {}) {
  globalThis.window = { matchMedia: () => ({ matches: mobile, addEventListener() {}, removeEventListener() {} }), addEventListener() {}, removeEventListener() {} }
  let saved = [initial(), initial('keep_item')]
  let onDelete = () => commit()
  let onList = () => json({ items: structuredClone(saved), counts: { all: saved.length, pending: 0, confirmed: saved.length } })
  let onRead = id => { const item = saved.find(item => item.id === id); return item ? json(structuredClone(item)) : failure(404, 'NOT_FOUND') }
  const requests = []
  function commit() { saved = saved.filter(item => item.id !== 'delete_item'); return json({ deletedItemId: 'delete_item' }) }
  globalThis.fetch = async (url, init) => {
    const request = { path: String(url), method: init.method, body: init.body ? JSON.parse(init.body) : null, headers: init.headers }
    requests.push(request)
    if (request.method === 'DELETE') return onDelete(request)
    if (request.method === 'POST') return failure(410, 'RESOURCE_REMOVED')
    if (request.path.endsWith('/health')) return json({ status: 'ok', database: 'ok' })
    if (request.path.endsWith('/items')) return onList()
    const match = request.path.match(/\/items\/([^/]+)$/)
    if (match) return onRead(match[1])
    throw new Error(`测试不允许额外 HTTP: ${request.method} ${request.path}`)
  }
  const pinia = createPinia(); setActivePinia(pinia); piniaInstances.add(pinia)
  const store = useItemsStore(pinia); await store.initialize()
  const extraction = useExtractionStore(pinia); const exports = useExportStore(pinia)
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/items', name: 'items', component: Workspace }, { path: '/items/:id', name: 'item', component: Workspace },
  ] })
  const app = renderer.createApp({ setup() { provide(ItemsWorkspaceKey, useItemsWorkspace()); return () => h(RouterView) } })
  app.use(pinia); app.use(router)
  await router.push('/items/delete_item?q=合成&filter=confirmed'); await router.isReady()
  app.mount(root); await flush()
  const result = { store, extraction, exports, router, requests, pinia, commit,
    get saved() { return saved }, set saved(value) { saved = value },
    set onDelete(value) { onDelete = value }, set onList(value) { onList = value }, set onRead(value) { onRead = value },
    get deletes() { return requests.filter(request => request.method === 'DELETE') },
    async open() { await find(node => node.props['aria-label'] === '删除整个物品').props.onClick(); await flush() },
    async remove() { assert.equal(danger().props.disabled, false); await danger().props.onClick(); await flush(); await flush() },
    dispose() { app.unmount(); disposePinia(pinia); piniaInstances.delete(pinia); fixtures.delete(result) },
  }
  fixtures.add(result)
  return result
}

try {
  const Workspace = await loadSfc(path.join(src, 'views/ItemsWorkspace.vue'))
  for (const mobile of [false, true]) {
    const f = await fixture(Workspace, { mobile }); await f.open()
    check(`${mobile ? '移动端' : '桌面'}详情入口先二次确认，说明整物品及全部关联材料，默认取消且不发 DELETE`, () => {
      assert.match(text(body), /删除整个物品？/); assert.match(text(body), /关联的票据、识别结果和导出材料/)
      assert.equal(f.deletes.length, 0); assert.equal(text(document.activeElement), '取消'); assert.equal(root.inert, true)
    })
    await button('取消').props.onClick(); await flush()
    check('取消保留列表、详情和全部关联凭证，并恢复背景交互', () => {
      assert.equal(f.store.items.length, 2); assert.equal(f.store.getItemById('delete_item').files.length, 1)
      assert.equal(f.router.currentRoute.value.params.id, 'delete_item'); assert.equal(root.inert, false); assert.equal(f.deletes.length, 0)
    })
    await f.open(); f.extraction.jobItemId = 'delete_item'; f.extraction.jobId = 'old_extraction'; f.extraction.jobStatus = 'succeeded'
    f.exports.jobItemId = 'delete_item'; f.exports.jobId = 'old_export'; f.exports.jobStatus = 'succeeded'
    await f.remove()
    check('成功按 JSON 版本/UUID 契约删除整物品，仅移除目标并更新计数', () => {
      const request = f.deletes[0]
      assert.equal(request.path, '/api/v1/items/delete_item'); assert.deepEqual(request.body, { expectedRevision: 2 })
      assert.match(request.headers['Idempotency-Key'], /^[0-9a-f-]{36}$/i); assert.equal(request.headers['Content-Type'], 'application/json')
      assert.deepEqual(f.store.items.map(item => item.id), ['keep_item']); assert.deepEqual(f.store.counts, { all: 1, pending: 0, confirmed: 1 })
    })
    check('真实 Workspace 删除后退出原详情、关闭弹窗/相关任务并回列表，保留搜索和筛选', () => {
      assert.equal(f.router.currentRoute.value.path, '/items'); assert.equal(f.router.currentRoute.value.query.q, '合成')
      assert.equal(f.router.currentRoute.value.query.filter, 'confirmed'); assert.equal(f.router.currentRoute.value.query.jobId, undefined)
      assert.equal(f.router.currentRoute.value.query.importOrder, undefined); assert.equal(f.extraction.jobId, null); assert.equal(f.exports.jobId, null)
      assert.equal(descendants(body).some(node => node.props.id === 'item-delete-title'), false); assert.equal(root.inert, false)
    })
    const freshPinia = createPinia(); piniaInstances.add(freshPinia); setActivePinia(freshPinia)
    const fresh = useItemsStore(freshPinia); await fresh.initialize()
    check('新 Pinia 重新 GET 只有其余物品，没有 localStorage 回退或重建删除条目', () => assert.deepEqual(fresh.items.map(item => item.id), ['keep_item']))
    disposePinia(freshPinia); piniaInstances.delete(freshPinia); f.dispose()
  }
  for (const [status, code] of [[401, 'UNAUTHENTICATED'], [404, 'NOT_FOUND'], [422, 'VALIDATION_ERROR'], [500, 'INTERNAL_ERROR'], [503, 'AI_UNAVAILABLE'], [409, 'JOB_IN_PROGRESS']]) {
    const f = await fixture(Workspace); await f.open(); const before = JSON.stringify(f.store.items)
    f.onDelete = () => failure(status, code); await f.remove()
    check(`${status} ${code} 不移除物品、凭证或旧状态，显示错误且不自动重试`, () => {
      assert.equal(JSON.stringify(f.store.items), before); assert.equal(f.deletes.length, 1); assert.equal(f.store.deleting, false)
      assert.equal(f.router.currentRoute.value.params.id, 'delete_item'); assert.ok(descendants(body).some(node => node.props.role === 'alert'))
      if (code === 'JOB_IN_PROGRESS') assert.match(text(body), /识别或导出任务正在处理/)
    })
    f.dispose()
  }
  {
    const f = await fixture(Workspace); f.saved = [initial()]; await f.store.initialize(); await flush()
    await f.open(); await f.remove()
    check('删除最后一个物品返回空列表而非失效详情，计数归零', () => {
      assert.equal(f.router.currentRoute.value.path, '/items'); assert.deepEqual(f.store.items, [])
      assert.deepEqual(f.store.counts, { all: 0, pending: 0, confirmed: 0 }); assert.match(text(body), /没有匹配的物品/)
      assert.equal(descendants(body).some(node => node.props.id === 'item-delete-title'), false)
    })
    f.dispose()
  }
  {
    const f = await fixture(Workspace); await f.open()
    f.extraction.jobItemId = 'keep_item'; f.extraction.jobId = 'keep_extraction'; f.extraction.jobStatus = 'succeeded'
    f.exports.jobItemId = 'keep_item'; f.exports.jobId = 'keep_export'; f.exports.jobStatus = 'succeeded'
    await f.remove()
    check('删除目标物品不清理其他物品的识别或导出缓存', () => {
      assert.equal(f.extraction.jobId, 'keep_extraction'); assert.equal(f.exports.jobId, 'keep_export')
      assert.equal(f.store.items[0].id, 'keep_item')
    })
    f.dispose()
  }
  {
    const f = await fixture(Workspace); await f.open(); f.onDelete = () => failure(409, 'REVISION_CONFLICT'); await f.remove()
    check('409 冲突要求显式重读，直接重删禁用', () => { assert.equal(danger().props.disabled, true); assert.ok(button('重新获取最新资料')) })
    f.saved = f.saved.map(item => item.id === 'delete_item' ? { ...item, revision: 3, name: '合成新名称' } : item)
    await button('重新获取最新资料').props.onClick(); await flush()
    check('冲突重读只发 GET，确认弹窗展示最新名称供用户决定', () => {
      assert.equal(f.deletes.length, 1); assert.match(text(body), /合成新名称/); assert.equal(danger().props.disabled, false)
    })
    f.onDelete = () => f.commit(); await f.remove()
    check('409 后用户再次确认使用新版本/新 key 删除，其他物品仍保留', () => {
      assert.deepEqual(f.deletes[1].body, { expectedRevision: 3 }); assert.notEqual(f.deletes[0].headers['Idempotency-Key'], f.deletes[1].headers['Idempotency-Key'])
      assert.deepEqual(f.store.items.map(item => item.id), ['keep_item'])
    })
    f.dispose()
  }
  {
    const f = await fixture(Workspace); await f.open(); const before = JSON.stringify(f.store.items)
    let replay
    f.onDelete = () => { replay = f.commit(); throw new TypeError('模拟服务端删除已完成但响应丢失') }
    await f.remove()
    check('删除响应丢失保留旧列表/详情，明确提示服务端结果未知', () => {
      assert.equal(JSON.stringify(f.store.items), before); assert.match(text(body), /服务端处理结果尚未确认/); assert.equal(f.deletes.length, 1)
    })
    await button('取消').props.onClick(); await flush(); await f.open(); f.onDelete = () => replay
    await f.remove()
    check('未知结果关闭重开后仍复用同 key 和原 revision，重放200后才移除物品', () => {
      assert.equal(f.deletes[0].headers['Idempotency-Key'], f.deletes[1].headers['Idempotency-Key']); assert.deepEqual(f.deletes[0].body, f.deletes[1].body)
      assert.deepEqual(f.store.items.map(item => item.id), ['keep_item']); assert.equal(f.router.currentRoute.value.path, '/items')
    })
    f.dispose()
  }
  {
    const f = await fixture(Workspace); await f.open(); let release
    f.onDelete = () => new Promise(resolve => { release = resolve })
    const pending = danger().props.onClick(); await flush()
    const blocked = await f.store.update('delete_item', { model: '不可并行写入' })
    const doubled = await f.store.deleteItem('delete_item', 2, key)
    await f.router.push('/items/keep_item')
    check('进行中禁用确认/取消，拒绝双删和并行写入，并由真实路由守卫阻止切换', () => {
      assert.equal(danger().props.disabled, true); assert.equal(button('取消').props.disabled, true)
      assert.equal(blocked.ok, false); assert.equal(doubled.ok, false); assert.equal(f.deletes.length, 1); assert.equal(f.router.currentRoute.value.params.id, 'delete_item')
    })
    release(f.commit()); await pending; await flush(); await flush(); f.dispose()
  }
  {
    const f = await fixture(Workspace); await f.open(); const before = JSON.stringify(f.store.items)
    f.onDelete = () => json({ deletedItemId: 'other_item' }); await f.remove()
    check('成功响应目标不匹配时不删除任何物品', () => { assert.equal(JSON.stringify(f.store.items), before); assert.match(text(body), /删除响应与本次物品不一致/) })
    f.dispose()
  }
  {
    const f = await fixture(Workspace); let releaseDelete, releaseList
    f.onDelete = () => new Promise(resolve => { releaseDelete = resolve })
    const deletion = f.store.deleteItem('delete_item', 2, key)
    f.onList = () => new Promise(resolve => { releaseList = resolve })
    const oldList = f.store.initialize(); await flush()
    releaseDelete(f.commit()); await deletion
    releaseList(json({ items: [initial(), initial('keep_item')] })); await oldList; await flush()
    check('删除期间发出的旧列表晚到时不能复活物品或使计数回升', () => {
      assert.deepEqual(f.store.items.map(item => item.id), ['keep_item']); assert.equal(f.store.counts.all, 1)
    })
    f.onRead = () => json(initial())
    const late = await f.store.reloadItem('delete_item')
    check('已删除 ID 的旧详情即使返回200也不能恢复条目', () => { assert.equal(late.ok, false); assert.equal(f.store.getItemById('delete_item'), undefined) })
    f.dispose()
  }
  {
    const f = await fixture(Workspace); await f.store.deleteItem('delete_item', 2, key)
    const before = JSON.stringify(f.store.items)
    const result = await f.store.add({ name: '旧新增请求', model: '', category: '未分类', merchant: '', priceInCents: null, purchaseDate: null, quote: '' }, key)
    check('410 RESOURCE_REMOVED 保留明确错误码和安全消息，旧新增请求不会重建物品', () => {
      assert.equal(result.ok, false); assert.equal(result.error.code, 'RESOURCE_REMOVED'); assert.equal(result.error.status, 410)
      assert.equal(JSON.stringify(f.store.items), before)
    })
    f.dispose()
  }
  {
    const f = await fixture(Workspace); const before = f.requests.length
    await assert.rejects(deleteItemApi('', 2, key), error => error.code === 'VALIDATION_ERROR')
    await assert.rejects(deleteItemApi('delete_item', 0, key), error => error.code === 'VALIDATION_ERROR')
    check('空标识和无效版本在发 HTTP 前拒绝', () => assert.equal(f.requests.length, before))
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
console.log(`item delete: ${passed} passed, 0 failed`)
