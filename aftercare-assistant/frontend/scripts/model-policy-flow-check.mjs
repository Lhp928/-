// 编译并挂载真实核对/详情 SFC，运行真实 Pinia、API decoder 和确认提交。
// 仅 DOM 宿主与 fetch 使用替身；GET 从确认请求形成的服务端 fixture 读取，不复用旧 store。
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
const { createRenderer, computed, h, nextTick, reactive } = vue
const { createPinia, setActivePinia, disposePinia } = await jiti.import('pinia')
const { useItemsStore } = await jiti.import('../src/stores/items.ts')
const { useExtractionStore } = await jiti.import('../src/stores/extraction.ts')
const { CANDIDATE_FIELD_NAMES } = await jiti.import('../src/types/extraction.ts')
const { formatUserMessage, formatExtractionWarnings, SPECIFICATION_MISSING_MESSAGE } = await jiti.import('../src/utils/user-messages.ts')

class HostNode {
  constructor(type, text = '') { this.type = type; this.text = text; this.children = []; this.parent = null; this.props = {} }
  focus() { document.activeElement = this }
  closest() { return null }
  querySelector(selector) { return descendants(this).find(node => selector === 'button' ? node.type === 'button' : node.props.id === selector.slice(1)) }
}
const body = new HostNode('body')
globalThis.document = {
  hidden: false, activeElement: null, body: { style: { overflow: '' } },
  addEventListener() {}, removeEventListener() {},
  getElementById: id => descendants(body).find(node => node.props.id === id) ?? null,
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
  querySelector: selector => { assert.equal(selector, 'body'); return body },
  insertStaticContent(content, parent, anchor) { const node = new HostNode('#static', content); insert(node, parent, anchor); return [node, node] },
})
function descendants(node) { return [node, ...node.children.flatMap(descendants)] }
const text = node => (node.type === '#comment' ? '' : node.text) + node.children.map(text).join('')
const hasClass = (node, name) => String(node.props.class ?? '').split(/\s+/).includes(name)
const find = (root, predicate) => { const node = descendants(root).find(predicate); assert.ok(node, '真实组件应渲染目标节点'); return node }
const field = id => find(body, node => node.props.id === `verify-field-${id}`)
const candidateRow = label => find(body, node => hasClass(node, 'candidate-field') && node.children.some(child => hasClass(child, 'candidate-label') && text(child) === label))
const flush = async () => { await nextTick(); await immediate(); await nextTick() }

// 使用项目已有编译器执行完整 SFC，不抽取/重写组件里的业务函数。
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

const model = 'XH-200 / 256GB / 星光色'
const policy = '七天无理由退货；30天价保，降价可申请差价；整机保修一年。'
const values = { name: '无线耳机', model, category: '数码', merchant: '示例商家', priceInCents: 32901, purchaseDate: '2026-10-01', quote: policy, duration: '一年', deadline: null }
const candidate = value => ({ value, evidence: value === null ? [] : [{ fileId: 'file_1', quote: String(value) }] })
const fields = overrides => Object.fromEntries(Object.entries({ ...values, ...overrides }).map(([name, value]) => [name, candidate(value)]))
const item = () => ({ ...values, id: 'policy_item', name: '待核对订单', model: '', quote: '', source: 'manual', status: 'pending', revision: 2,
  missing: '', icon: 'package', art: 'generic', createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z',
  files: [{ id: 'file_1', name: '规格与售后政策.png', kind: 'screenshot', mimeType: 'image/png', sizeBytes: 100, sha256: 'a'.repeat(64), uploadedAt: '2026-10-01T00:00:00Z' }], events: [] })
const job = (resultFields, status = 'succeeded') => ({ id: 'policy_job', itemId: 'policy_item', itemRevision: 2, status, error: null,
  result: status === 'succeeded' ? { fields: resultFields, warnings: [] } : null,
  createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z' })
const json = data => new Response(JSON.stringify({ data, requestId: 'model_policy_fixture' }), { headers: { 'Content-Type': 'application/json' } })
let passed = 0
const check = (label, run) => { run(); passed++; console.log(`✓ ${label}`) }
const apps = new Set()
const piniaInstances = new Set()

async function fixture(VerifyDialog, { auto = true, pending = false, initial = item(), resultFields = fields(), warnings = [] } = {}) {
  let saved = structuredClone(initial)
  let responseJob = job(resultFields, pending ? 'processing' : 'succeeded')
  if (responseJob.result) responseJob.result.warnings = warnings
  const requests = []
  globalThis.fetch = async (url, init) => {
    const pathname = String(url)
    const request = { method: init.method, path: pathname, body: init.body ? JSON.parse(init.body) : null, headers: init.headers }
    requests.push(request)
    if (pathname.endsWith('/health')) return json({ status: 'ok', database: 'ok' })
    if (request.method === 'POST' && pathname.endsWith('/confirm')) {
      saved = { ...saved, ...request.body.fields, status: 'confirmed', revision: request.body.expectedRevision + 1 }
      return json(structuredClone(saved))
    }
    if (pathname.endsWith('/extractions') || pathname.endsWith('/extractions/policy_job')) return json(structuredClone(responseJob))
    if (pathname.endsWith('/items/policy_item')) return json(structuredClone(saved))
    if (pathname.endsWith('/items')) return json({ items: [structuredClone(saved)], counts: { all: 1, pending: saved.status === 'pending' ? 1 : 0, confirmed: saved.status === 'confirmed' ? 1 : 0 } })
    throw new Error(`测试不允许额外 HTTP: ${request.method} ${pathname}`)
  }
  const pinia = createPinia(); piniaInstances.add(pinia); setActivePinia(pinia)
  const store = useItemsStore(pinia)
  await store.initialize()
  const extraction = useExtractionStore(pinia)
  const state = reactive({ open: true, resumeError: null })
  let emitted = null
  const app = renderer.createApp({ setup() {
    const current = computed(() => store.getItemById('policy_item'))
    return () => h(VerifyDialog, { open: state.open, item: current.value, autoFillCandidates: auto, resumeError: state.resumeError,
      autoFillJobId: 'policy_job', clearInitialName: auto,
      onConfirmed(value) { emitted = value; state.open = false }, 'onUpdate:open': value => { state.open = value } })
  } })
  app.use(pinia); apps.add(app)
  app.mount(new HostNode('root'))
  const result = await extraction.startExtraction(initial.id, initial.revision, ['file_1'])
  assert.equal(result.ok, true, JSON.stringify(result))
  await flush()
  return { store, extraction, requests, state, get emitted() { return emitted },
    finishJob(nextFields) { responseJob = job(nextFields) },
    async confirm() {
      const button = find(body, node => node.type === 'button' && hasClass(node, 'btn-primary') && text(node).includes('确认信息'))
      assert.equal(button.props.disabled, false)
      await button.props.onClick(); await flush()
      return requests.find(request => request.path.endsWith('/confirm'))
    },
    dispose() { app.unmount(); apps.delete(app); disposePinia(pinia); piniaInstances.delete(pinia) },
  }
}

async function assertFreshDetails(ItemDetail, expectedModel, expectedPolicy,
  label = '新 Pinia 会话重新 GET 后，真实详情完整展示规格与退货/价保/保修政策') {
  const pinia = createPinia(); piniaInstances.add(pinia); setActivePinia(pinia)
  const store = useItemsStore(pinia)
  assert.equal(store.items.length, 0)
  await store.initialize()
  const result = await store.reloadItem('policy_item')
  assert.equal(result.ok, true)
  const root = new HostNode('detail-root')
  const app = renderer.createApp({ render: () => h(ItemDetail, { item: store.getItemById('policy_item'), showBack: false, notFound: false }) })
  app.use(pinia); apps.add(app); app.mount(root); await flush()
  check(label, () => {
    assert.equal(store.getItemById('policy_item').model, expectedModel)
    assert.equal(store.getItemById('policy_item').quote, expectedPolicy)
    assert.ok(text(root).includes(expectedModel))
    const quote = find(root, node => hasClass(node, 'quote'))
    assert.ok(text(quote).includes(expectedPolicy))
  })
  app.unmount(); apps.delete(app); disposePinia(pinia); piniaInstances.delete(pinia)
}

try {
  const VerifyDialog = await loadSfc(path.join(src, 'components/verification/VerifyDialog.vue'))
  const ItemDetail = await loadSfc(path.join(src, 'components/items/ItemDetail.vue'))
  let test = await fixture(VerifyDialog)
  check('真实候选行显示非空型号规格和完整退货、价保、保修承诺及原文依据', () => {
    assert.ok(text(candidateRow('型号/规格')).includes(model))
    assert.ok(text(candidateRow('商家承诺')).includes(policy))
    assert.equal(field('model').props.value, model)
    assert.equal(field('quote').props.value, policy)
    assert.equal(text(body).includes('未提取到规格，请手动填写'), false)
  })
  check('自动填入只更新核对草稿，确认前不改档案或发确认请求', () => {
    assert.equal(test.store.getItemById('policy_item').model, '')
    assert.equal(test.store.getItemById('policy_item').quote, '')
    assert.equal(test.requests.filter(request => request.path.endsWith('/confirm')).length, 0)
  })
  let request = await test.confirm()
  check('真实确认按钮发送原九字段，model/quote 保持原文并记录 AI 归因', () => {
    assert.deepEqual(Object.keys(request.body.fields).sort(), [...CANDIDATE_FIELD_NAMES].sort())
    assert.equal(request.body.fields.model, model)
    assert.equal(request.body.fields.quote, policy)
    assert.ok(request.body.usedSuggestionFields.includes('model'))
    assert.ok(request.body.usedSuggestionFields.includes('quote'))
    assert.ok(test.emitted)
    assert.equal(test.emitted.model, model)
    assert.equal(test.emitted.quote, policy)
  })
  test.dispose()
  await assertFreshDetails(ItemDetail, model, policy)

  test = await fixture(VerifyDialog)
  const editedModel = 'XH-200 / 512GB / 人工核对规格'
  const editedPolicy = `${policy} 人工备注：退货运费由商家承担。`
  await field('model').props.onInput({ target: { value: editedModel } })
  await field('quote').props.onInput({ target: { value: editedPolicy } })
  await flush()
  test.finishJob(fields({ model: '稍后返回的另一规格', quote: '稍后返回的另一承诺' }))
  assert.equal((await test.extraction.retryPolling()).ok, true)
  await flush()
  check('人工编辑真实输入后，重复任务 GET 不能覆盖规格和政策草稿', () => {
    assert.equal(field('model').props.value, editedModel)
    assert.equal(field('quote').props.value, editedPolicy)
  })
  request = await test.confirm()
  check('人工编辑的规格和政策进入实际确认 payload，并移除两字段 AI 归因', () => {
    assert.equal(request.body.fields.model, editedModel)
    assert.equal(request.body.fields.quote, editedPolicy)
    assert.equal(request.body.usedSuggestionFields.includes('model'), false)
    assert.equal(request.body.usedSuggestionFields.includes('quote'), false)
  })
  test.dispose()
  await assertFreshDetails(ItemDetail, editedModel, editedPolicy)

  test = await fixture(VerifyDialog, { pending: true })
  await field('model').props.onInput({ target: { value: editedModel } })
  await field('quote').props.onInput({ target: { value: editedPolicy } })
  test.finishJob(fields())
  assert.equal((await test.extraction.retryPolling()).ok, true)
  await flush()
  check('识别完成前手填的规格和政策不会被晚到候选覆盖，候选仍正常展示', () => {
    assert.equal(field('model').props.value, editedModel)
    assert.equal(field('quote').props.value, editedPolicy)
    assert.ok(text(candidateRow('型号/规格')).includes(model))
    assert.ok(text(candidateRow('商家承诺')).includes(policy))
  })
  test.dispose()

  const existing = { ...item(), name: '已有档案', model: '旧规格', quote: '已有承诺' }
  test = await fixture(VerifyDialog, { auto: false, initial: existing })
  check('原详情核对保持手动采用，候选不直接覆盖已有规格和承诺', () => {
    assert.equal(field('model').props.value, existing.model)
    assert.equal(field('quote').props.value, existing.quote)
  })
  find(candidateRow('型号/规格'), node => node.type === 'button' && text(node).trim() === '采用').props.onClick()
  find(candidateRow('商家承诺'), node => node.type === 'button' && text(node).trim() === '采用').props.onClick()
  await flush()
  check('原详情实际采用按钮能将两类候选填入可编辑字段', () => {
    assert.equal(field('model').props.value, model)
    assert.equal(field('quote').props.value, policy)
  })
  test.dispose()

  test = await fixture(VerifyDialog, { initial: existing, resultFields: fields({ model: null, quote: null }) })
  check('未识别规格统一提示手动填入，其他字段保持原提示且不改已有内容', () => {
    assert.ok(text(candidateRow('型号/规格')).includes('未提取到规格，请手动填写'))
    assert.ok(text(candidateRow('商家承诺')).includes('未提取到'))
    assert.equal(field('model').props.value, existing.model)
    assert.equal(field('quote').props.value, existing.quote)
  })
  test.dispose()

  test = await fixture(VerifyDialog, { auto: false, resultFields: fields({ model: null }) })
  check('详情手动采用入口同样显示规格缺失提示，仍可正常手填', () => {
    assert.ok(text(candidateRow('型号/规格')).includes('未提取到规格，请手动填写'))
    field('model').props.onInput({ target: { value: '用户补充的规格' } })
  })
  request = await test.confirm()
  check('缺失规格的提示不会作为字段保存，人工输入正常提交', () => {
    assert.equal(request.body.fields.model, '用户补充的规格')
    assert.equal(request.body.usedSuggestionFields.includes('model'), false)
  })
  test.dispose()

  const conflictWarning = '型号/规格存在冲突，已置为未知，请人工核对'
  test = await fixture(VerifyDialog, { resultFields: fields({ model: null }), warnings: [conflictWarning] })
  check('规格冲突保留服务端冲突提示，不误显示普通缺失提示', () => {
    assert.ok(text(body).includes('规格信息存在冲突，请对照原图核对后手动填写。'))
    assert.equal(text(body).includes('未提取到规格，请手动填写'), false)
    assert.ok(text(candidateRow('型号/规格')).includes('存在冲突，请核对规格'))
  })
  test.dispose()

  test = await fixture(VerifyDialog, { pending: true })
  check('识别仍在进行时不提前显示规格提取失败提示', () => {
    assert.equal(text(body).includes('未提取到规格，请手动填写'), false)
  })
  test.dispose()

  const legacyModelWarning = '字段 product_model 未通过核验：型号/规格缺少明确原文依据'
  test = await fixture(VerifyDialog, { resultFields: fields({ model: null }), warnings: [legacyModelWarning, '字段 model 缺少原文依据，已置为未知'] })
  check('历史任务核验警告转换为精确规格提示且合并重复，原始缓存和空草稿保持不变', () => {
    const notice = find(body, node => hasClass(node, 'warnings'))
    assert.equal(text(notice), '未提取到规格，请手动填写')
    assert.equal(text(body).includes('product_model'), false)
    assert.equal(text(body).includes('未通过核验'), false)
    assert.deepEqual(test.extraction.jobResult.warnings, [legacyModelWarning, '字段 model 缺少原文依据，已置为未知'])
    assert.equal(field('model').props.value, '')
  })
  request = await test.confirm()
  check('友好警告不成为规格值或 AI 归因，确认 payload 仍保存真正空规格', () => {
    assert.equal(request.body.fields.model, '')
    assert.equal(request.body.usedSuggestionFields.includes('model'), false)
    assert.equal(JSON.stringify(request.body).includes(SPECIFICATION_MISSING_MESSAGE), false)
  })
  test.dispose()

  test = await fixture(VerifyDialog, { warnings: [legacyModelWarning] })
  check('存在有效规格时，旧缺失警告只提示核对，不错误宣称规格为空或修改候选', () => {
    assert.equal(text(body).includes(SPECIFICATION_MISSING_MESSAGE), false)
    assert.ok(text(body).includes('请对照原图核对已识别的规格。'))
    assert.equal(field('model').props.value, model)
    assert.equal(test.extraction.jobResult.fields.model.value, model)
  })
  test.dispose()

  test = await fixture(VerifyDialog, { resultFields: fields({ model: null }), warnings: [legacyModelWarning, '字段 product_model 存在 CONFLICT，请人工核对'] })
  check('历史英文冲突仍明确告知规格冲突和核对操作，不被普通缺失提示覆盖', () => {
    const notice = find(body, node => hasClass(node, 'warnings'))
    assert.equal(text(notice), '规格信息存在冲突，请对照原图核对后手动填写。')
    assert.equal(text(body).includes(SPECIFICATION_MISSING_MESSAGE), false)
    assert.equal(text(body).includes('product_model'), false)
    assert.equal(text(body).includes('CONFLICT'), false)
  })
  test.dispose()

  test = await fixture(VerifyDialog, { pending: true })
  const beforeMalformed = JSON.stringify(test.store.items)
  test.finishJob(fields({ model: 123 }))
  const malformed = await test.extraction.retryPolling()
  await flush()
  check('真实提取 API 校验失败只显示可操作提示，不暴露 value/evidence 或污染已存字段', () => {
    assert.equal(malformed.ok, false)
    assert.equal(malformed.error.code, 'BAD_REQUEST')
    assert.match(text(body), /识别结果暂时无法读取，请重新识别或改为手动填写/)
    assert.equal(text(body).includes('候选字段 model'), false)
    assert.equal(text(body).includes('value 不合法'), false)
    assert.equal(JSON.stringify(test.store.items), beforeMalformed)
    assert.ok(find(body, node => node.type === 'button' && text(node).trim() === '重试'))
  })
  test.extraction.jobStatus = 'failed'
  test.extraction.jobResult = null
  test.extraction.pollError = null
  test.extraction.jobError = { code: 'LLM_ERROR', message: 'DeepSeek 返回结构非法：缺少 fields 列表，JSON 无效' }
  await flush()
  check('历史失败任务的提供方/结构错误转为识别恢复建议，保留手动填写入口', () => {
    assert.match(text(body), /识别结果暂时无法读取，请重新识别或改为手动填写/)
    assert.equal(text(body).includes('DeepSeek'), false)
    assert.equal(text(body).includes('JSON'), false)
    assert.ok(find(body, node => node.type === 'button' && text(node).includes('手动')))
  })
  test.state.resumeError = '恢复提取任务失败：提取任务 itemRevision 不合法'
  await flush()
  check('恢复旧任务的技术字段错误同样只显示中文恢复建议', () => {
    assert.equal(text(body).includes('itemRevision'), false)
    assert.match(text(body), /重新识别或改为手动填写/)
  })
  test.dispose()

  const warningAliases = [
    ['product_name', '物品名称'], ['merchant', '商家'], ['amount', '实付金额'], ['order_date', '购买日期'],
    ['payment_date', '付款日期'], ['delivery_date', '收货日期'], ['stated_expiry_date', '截止日期'],
    ['warranty_duration_value', '保修时长'], ['warranty_duration_unit', '保修时长'],
    ['warranty_start_date', '保修起始日期'], ['warranty_start_basis', '保修起算说明'],
    ['merchant_commitment', '售后承诺'], ['commitment_conditions', '适用条件'],
  ]
  const legacyWarnings = warningAliases.map(([name]) => `字段 ${name} 未通过核验：缺少原文依据`)
  test = await fixture(VerifyDialog, { warnings: legacyWarnings })
  check('名称金额日期保修和承诺等所有历史内部字段均以中文标签展示，核验实现文案不外露', () => {
    const notice = text(find(body, node => hasClass(node, 'warnings')))
    for (const [name, label] of warningAliases) { assert.equal(notice.includes(name), false); assert.ok(notice.includes(label)) }
    assert.equal(notice.includes('未通过核验'), false)
    assert.equal(field('model').props.value, model)
    assert.deepEqual(test.extraction.jobResult.warnings, legacyWarnings)
  })
  test.dispose()

  check('友好展示保留网络未知、限流和版本恢复建议，普通业务文案不被改写', () => {
    for (const message of ['网络连接失败，服务端处理结果尚未确认；请保留当前输入并重试原操作以核实结果', '请求频率过高，请在 3 秒后重试', '物品已被修改，请重新获取最新资料后再试', '相关物品已删除，原请求不能重放']) assert.equal(formatUserMessage(message), message)
    assert.equal(formatUserMessage('expectedRevision 无效，请重新获取资料'), '资料版本 无效，请重新获取资料')
    assert.equal(formatExtractionWarnings([legacyModelWarning], fields({ model: null }))[0], SPECIFICATION_MISSING_MESSAGE)
  })
  check('导入错误仍保留原图/档案已保存的恢复建议，类型诊断不外露也不捏造冲突', () => {
    for (const message of ['字段 product_model 的 status 类型非法', '字段 product_name 的 alternatives 类型非法', 'DeepSeek 返回结构非法：非法字段名 unknown_field']) {
      const value = formatUserMessage(`${message} 原图和待核对档案已保存，可稍后重试或直接手动补全。`)
      assert.ok(value.includes('识别结果暂时无法读取'))
      assert.ok(value.includes('原图和待核对档案已保存，可稍后重试或直接手动补全。'))
      assert.equal(/product_model|product_name|alternatives|status|unknown_field|DeepSeek/.test(value), false)
    }
    assert.equal(formatUserMessage('规格不存在冲突，请对照原图核对'), '规格不存在冲突，请对照原图核对')
    assert.equal(formatUserMessage('承诺或适用条件缺失、无效或存在冲突，已置为未知，请核对完整原文'), '售后承诺或适用条件不完整，或存在冲突，请对照原图完整核对后填写。')
  })

  const truncatedName = '布迪思...'
  const matSku = '繁星【升级防水】, 140*200CM【适合小客厅】'
  const editedMatSku = '繁星【升级防水】, 160*230CM【适合小客厅】'
  test = await fixture(VerifyDialog, { resultFields: fields({ name: truncatedName, model: matSku, category: '家居' }) })
  assert.ok(text(candidateRow('物品名称')).includes(truncatedName), '标题按原截图保留截断，不阻断其他字段')
  assert.ok(text(candidateRow('型号/规格')).includes(matSku), '独立型号候选展示完整花色、尺寸及括号说明')
  assert.equal(field('name').props.value, truncatedName)
  assert.equal(field('model').props.value, matSku, '真实核对字段自动填入 SKU，不要求“型号”标签')
  await field('model').props.onInput({ target: { value: editedMatSku } })
  await flush()
  assert.equal(field('model').props.value, editedMatSku)
  request = await test.confirm()
  assert.equal(request.body.fields.name, truncatedName)
  assert.equal(request.body.fields.model, editedMatSku)
  assert.equal(request.body.usedSuggestionFields.includes('model'), false)
  assert.equal(test.emitted.model, editedMatSku)
  test.dispose()
  await assertFreshDetails(ItemDetail, editedMatSku, policy,
    '截断地垫标题不阻断 SKU 独立显示、自动填入、手改确认及新 Pinia GET 重读')
  console.log(`model/policy flow: ${passed} passed, 0 failed`)
} finally {
  for (const app of apps) app.unmount()
  for (const pinia of piniaInstances) disposePinia(pinia)
  for (const [key, descriptor] of Object.entries(previous)) {
    if (descriptor) Object.defineProperty(globalThis, key, descriptor)
    else delete globalThis[key]
  }
}
