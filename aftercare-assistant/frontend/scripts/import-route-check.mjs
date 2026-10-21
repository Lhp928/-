// 在真实 Vue Router memory history 中运行 Workspace 源码的实际守卫、handoff 和恢复回调。
// 仅宿主渲染器、弹窗退出确认与 HTTP 边界使用替身；不复制路由业务规则。
import assert from 'node:assert/strict'
import fs from 'node:fs'
import { fileURLToPath } from 'node:url'
import { setImmediate as immediate } from 'node:timers/promises'
import ts from 'typescript'
import { parse } from '@vue/compiler-sfc'
import { createRenderer, computed, defineComponent, h, nextTick, ref, watch } from 'vue'
import { createRouter, createMemoryHistory, RouterView, useRouter, useRoute, onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { createJiti } from 'jiti'

const previousMode = globalThis.__FORCE_DATA_MODE
const previousFetch = globalThis.fetch
globalThis.__FORCE_DATA_MODE = 'api'
const jiti = createJiti(import.meta.url, { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } })
const { createPinia, setActivePinia, disposePinia } = await jiti.import('pinia')
const { useItemsStore } = await jiti.import('../src/stores/items.ts')
const { useExtractionStore } = await jiti.import('../src/stores/extraction.ts')
const { ORDER_IMPORT_PLACEHOLDER } = await jiti.import('../src/composables/useOrderImport.ts')
const source = fs.readFileSync(new URL('../src/views/ItemsWorkspace.vue', import.meta.url), 'utf8')
const setup = parse(source).descriptor.scriptSetup.content
const ast = ts.createSourceFile('ItemsWorkspace.ts', setup, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS)
const selectedFunctions = new Set(['guardNavigation', 'handleOrderReview', 'handleVerifyConfirmed', 'writeVerifyLocation', 'clearVerifyJob', 'openVerify'])
const statements = ast.statements.filter(statement => {
  if (ts.isFunctionDeclaration(statement)) return selectedFunctions.has(statement.name?.text)
  if (ts.isVariableStatement(statement)) return statement.declarationList.declarations.some(declaration => declaration.name.getText(ast) === 'isOrderImportReview')
  if (!ts.isExpressionStatement(statement) || !ts.isCallExpression(statement.expression)) return false
  const callee = statement.expression.expression.getText(ast)
  return callee === 'onBeforeRouteLeave' || callee === 'onBeforeRouteUpdate' ||
    (callee === 'watch' && statement.getText(ast).includes('() => route.query.jobId'))
})
assert.equal(statements.filter(ts.isFunctionDeclaration).length, selectedFunctions.size, 'Workspace 函数重命名后应同步更新测试定位')
const callbackCode = ts.transpileModule(statements.map(statement => statement.getText(ast)).join('\n'), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext },
}).outputText
const renderer = createRenderer({
  createElement: type => ({ type, children: [], parent: null }),
  createText: text => ({ text, children: [], parent: null }),
  createComment: text => ({ text, children: [], parent: null }),
  insert(node, parent, anchor = null) {
    if (node.parent) { const index = node.parent.children.indexOf(node); if (index >= 0) node.parent.children.splice(index, 1) }
    node.parent = parent
    const anchorIndex = anchor ? parent.children.indexOf(anchor) : -1
    if (anchorIndex < 0) parent.children.push(node)
    else parent.children.splice(anchorIndex, 0, node)
  },
  remove(node) { if (node.parent) { const index = node.parent.children.indexOf(node); if (index >= 0) node.parent.children.splice(index, 1) } },
  setText(node, text) { node.text = text },
  setElementText(node, text) { node.text = text; node.children = [] },
  parentNode: node => node.parent,
  nextSibling: node => node.parent?.children[node.parent.children.indexOf(node) + 1] || null,
  patchProp(node, key, _old, value) { node[key] = value },
})
const flush = async () => { await nextTick(); await immediate(); await nextTick() }
const item = (id = 'import_1') => ({
  id, name: ORDER_IMPORT_PLACEHOLDER, model: '', category: '未分类', merchant: '',
  priceInCents: null, purchaseDate: null, quote: '', duration: '', deadline: null,
  source: 'manual', status: 'pending', icon: 'package', art: 'generic', missing: '',
  files: [{ id: 'file_1', name: '订单.png', kind: 'screenshot' }], events: [], revision: 2,
})
const job = overrides => ({ id: 'job_1', itemId: 'import_1', itemRevision: 2, status: 'failed', result: null,
  error: { code: 'OCR_ERROR', message: 'fixture OCR failure' }, createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z', ...overrides })
const json = data => new Response(JSON.stringify({ data, requestId: 'route_fixture' }), { headers: { 'Content-Type': 'application/json' } })

async function mountWorkspace(start, { dirty = false, returnedJob = job() } = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const itemsStore = useItemsStore()
  itemsStore.status = 'ready'
  itemsStore.items = [item()]
  const extractionStore = useExtractionStore()
  const reads = []
  globalThis.fetch = async (url, init) => {
    reads.push({ url: String(url), method: init.method })
    assert.match(String(url), /\/extractions\/job_1$/)
    return json(returnedJob)
  }
  let context
  let closeCalls = 0
  const RoutedWorkspace = defineComponent({
    setup() {
      const route = useRoute()
      const router = useRouter()
      const bindings = {
        route, router, nextTick, watch, computed, onBeforeRouteLeave, onBeforeRouteUpdate, ORDER_IMPORT_PLACEHOLDER,
        itemsStore, extractionStore, exportStore: { creating: false, downloading: false },
        storeStatus: computed(() => itemsStore.status), isSubmitting: ref(false),
        isApiMode: () => true, detailBusy: ref(false), detailFailure: ref(null),
        orderImportOpen: ref(false), verifyOpen: ref(false), verifyItemId: ref(null), importReviewItemId: ref(null),
        verifyStartInManual: ref(false), verifyResumeError: ref(null), verifyPreviewOpen: ref(false),
        exportOpen: ref(false), formOpen: ref(false), query: computed(() => route.query.q || ''), filter: computed(() => route.query.filter || 'all'),
        currentItem: computed(() => itemsStore.getItemById(route.params.id) || itemsStore.items[0]),
        orderImportDialog: ref({ isBusy: () => false, requestClose: async () => true }),
        formDialog: ref({ requestClose: async () => true }), handleExportOpenChange: () => {},
      }
      bindings.verifyItem = computed(() => itemsStore.getItemById(bindings.verifyItemId.value) || null)
      bindings.verifyDialog = ref({ requestClose: async () => { closeCalls++; if (dirty) return false; bindings.verifyOpen.value = false; return true } })
      const createCallbacks = new Function('bindings', `
        const { ${Object.keys(bindings).join(', ')} } = bindings;
        let internalVerifyLocation = null; let closingForNavigation = false; let resumeSequence = 0;
        ${callbackCode}
        return { handleOrderReview, handleVerifyConfirmed, clearVerifyJob, openVerify, isOrderImportReview };
      `)
      context = { ...bindings, ...createCallbacks(bindings) }
      return () => h('workspace-fixture')
    },
  })
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/items', name: 'items', component: RoutedWorkspace },
    { path: '/items/:id', name: 'item', component: RoutedWorkspace },
  ] })
  const app = renderer.createApp({ render: () => h(RouterView) })
  app.use(pinia)
  app.use(router)
  await router.push(start)
  await router.isReady()
  app.mount({ children: [], parent: null })
  await flush()
  return { router, get context() { return context }, reads, closeCalls: () => closeCalls,
    dispose() { app.unmount(); disposePinia(pinia) } }
}

let passed = 0
async function check(label, start, options, run) {
  const test = await mountWorkspace(start, options)
  try { await run(test); passed++; console.log(`✓ ${label}`) }
  finally { test.dispose() }
}
try {
  await check('列表跨 route record 导入移交不会触发核对退出守卫', '/items?q=old&filter=pending', {}, async test => {
    await test.context.handleOrderReview(item(), null)
    await flush()
    assert.equal(test.router.currentRoute.value.params.id, 'import_1')
    assert.equal(test.context.verifyOpen.value, true)
    assert.equal(test.context.verifyStartInManual.value, true)
    assert.equal(test.closeCalls(), 0)
    assert.equal(test.router.currentRoute.value.query.importOrder, '1')
    assert.equal(test.router.currentRoute.value.query.q, undefined)
    assert.equal(test.router.currentRoute.value.query.filter, undefined)
  })
  await check('候选或人工输入已脏时跨 record 移交仍保持核对窗打开', '/items', { dirty: true }, async test => {
    await test.context.handleOrderReview(item(), null)
    assert.equal(test.router.currentRoute.value.params.id, 'import_1')
    assert.equal(test.context.verifyOpen.value, true)
    assert.equal(test.closeCalls(), 0)
  })
  await check('同 record 另一详情页移交也不触发退出确认', '/items/old_item', { dirty: true }, async test => {
    await test.context.handleOrderReview(item(), null)
    assert.equal(test.router.currentRoute.value.params.id, 'import_1')
    assert.equal(test.context.verifyOpen.value, true)
    assert.equal(test.closeCalls(), 0)
  })
  await check('importOrder 与 jobId 刷新恢复只查询对应物品的任务', '/items/import_1?importOrder=1&jobId=job_1', {}, async test => {
    assert.equal(test.context.verifyOpen.value, true)
    assert.equal(test.context.isOrderImportReview.value, true)
    assert.equal(test.context.verifyStartInManual.value, false)
    assert.equal(test.context.extractionStore.jobItemId, 'import_1')
    assert.equal(test.context.extractionStore.jobId, 'job_1')
    assert.equal(test.reads.length, 1)
  })
  await check('路由任务归属错误时显示恢复错误且不采用其他物品候选', '/items/import_1?importOrder=1&jobId=job_1', { returnedJob: job({ itemId: 'other_item' }) }, async test => {
    assert.match(test.context.verifyResumeError.value, /恢复提取任务失败/)
    assert.equal(test.context.extractionStore.jobResult, null)
    assert.equal(test.context.itemsStore.items[0].name, ORDER_IMPORT_PLACEHOLDER)
  })
  await check('转手动清 jobId 仍保留本次导入上下文和清临时名称条件', '/items/import_1?importOrder=1&jobId=job_1', {}, async test => {
    test.context.clearVerifyJob()
    await flush()
    assert.equal(test.router.currentRoute.value.query.jobId, undefined)
    assert.equal(test.router.currentRoute.value.query.importOrder, '1')
    assert.equal(test.context.isOrderImportReview.value, true)
  })
  await check('确认后清除导入和任务标记，不污染后续详情核对', '/items/import_1?importOrder=1&jobId=job_1', {}, async test => {
    test.context.handleVerifyConfirmed({ ...item(), name: '已确认台灯', status: 'confirmed', revision: 3 })
    await flush()
    assert.equal(test.context.verifyOpen.value, false)
    assert.equal(test.router.currentRoute.value.query.jobId, undefined)
    assert.equal(test.router.currentRoute.value.query.importOrder, undefined)
    assert.equal(test.context.importReviewItemId.value, null)
  })
  await check('普通手动物品即使 URL 含导入标记也不清空其名称', '/items/import_1?importOrder=1', {}, async test => {
    test.context.itemsStore.items[0].name = '手动名称'
    test.context.openVerify()
    assert.equal(test.context.isOrderImportReview.value, false)
  })
  await check('离开本次导入物品时不把 importOrder 标记带到其他档案', '/items/import_1?importOrder=1', {}, async test => {
    test.context.itemsStore.items.push(item('manual_2'))
    await test.router.push({ name: 'item', params: { id: 'manual_2' }, query: { ...test.router.currentRoute.value.query } })
    test.context.openVerify()
    assert.equal(test.router.currentRoute.value.query.importOrder, undefined)
    assert.equal(test.context.isOrderImportReview.value, false)
  })
  console.log(`import route: ${passed} passed, 0 failed`)
} finally {
  globalThis.fetch = previousFetch
  if (previousMode === undefined) delete globalThis.__FORCE_DATA_MODE
  else globalThis.__FORCE_DATA_MODE = previousMode
}
