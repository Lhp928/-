// 运行真实模型/service/composable，仅用 fetch 替身；不包含后端联调。
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'
const jiti = createJiti(import.meta.url, { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } })
const { validateExtractionJob, createExtraction, fetchExtractionJob } = await jiti.import('../src/services/api/extractions.ts')
const { confirmItem, validateConfirmRequest } = await jiti.import('../src/services/api/confirm.ts')
const { useVerifyForm } = await jiti.import('../src/composables/useVerifyForm.ts')
const { verificationDateError } = await jiti.import('../src/utils/verification.ts')
const fields = { name: '台灯', model: '', category: '家居', merchant: '', priceInCents: 0, purchaseDate: null, quote: '', duration: '一年', deadline: '2099-01-01' }
const item = { ...fields, id: 'item_1', status: 'confirmed', source: 'manual', missing: '', icon: 'package', art: 'generic', files: [], events: [], revision: 3, createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z' }
const candidate = (value) => ({ value, evidence: value === null ? [] : [{ fileId: 'file_1', quote: '原文依据' }] })
const job = { id: 'job_1', itemId: 'item_1', itemRevision: 2, status: 'succeeded', error: null, createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z', result: { fields: Object.fromEntries(Object.entries(fields).map(([name, value]) => [name, candidate(value)])), warnings: [] } }
const request = { expectedRevision: 2, fields, extractionJobId: null, usedSuggestionFields: [] }
let passed = 0
function check(label, fn) { fn(); passed++; console.log(`✓ ${label}`) }
async function checkAsync(label, fn) { await fn(); passed++; console.log(`✓ ${label}`) }
function invalidField(name, value) { const copy = structuredClone(job); copy.result.fields[name] = candidate(value); return copy }
check('合法九字段候选、0 元和未来截止日', () => assert.equal(validateExtractionJob(job).result.fields.priceInCents.value, 0))
for (const [name, value] of [['name', 5], ['name', ' '], ['model', 1], ['model', 'x'.repeat(61)], ['merchant', true], ['quote', 'x'.repeat(501)], ['duration', 'x'.repeat(121)], ['category', '数码 / 耳机'], ['priceInCents', '0'], ['priceInCents', -1], ['priceInCents', 1.5], ['priceInCents', 100000000], ['purchaseDate', '2099-01-01'], ['purchaseDate', '2025-02-29'], ['deadline', '2026-02-30']]) {
  check(`拒绝候选 ${name}: ${String(value).slice(0, 18)}`, () => assert.throws(() => validateExtractionJob(invalidField(name, value))))
}
for (const [label, mutate] of [
  ['无依据非空候选', (copy) => { copy.result.fields.name.evidence = [] }],
  ['null 候选仍有依据', (copy) => { copy.result.fields.name.value = null }],
  ['空引用', (copy) => { copy.result.fields.name.evidence[0].quote = ' ' }],
  ['超长引用', (copy) => { copy.result.fields.name.evidence[0].quote = 'x'.repeat(501) }],
  ['空 fileId', (copy) => { copy.result.fields.name.evidence[0].fileId = '' }],
  ['错误 warnings 类型', (copy) => { copy.result.warnings = [2] }],
  ['非法 revision', (copy) => { copy.itemRevision = Number.MAX_SAFE_INTEGER + 1 }],
  ['空任务 ID', (copy) => { copy.id = '' }],
  ['非法时间', (copy) => { copy.createdAt = 'yesterday' }],
  ['processing 带结果', (copy) => { copy.status = 'processing' }],
  ['succeeded 带错误', (copy) => { copy.error = { code: 'ERR', message: '错误' } }],
  ['failed 缺少错误', (copy) => { copy.status = 'failed'; copy.result = null }],
]) {
  check(`拒绝 ${label}`, () => { const copy = structuredClone(job); mutate(copy); assert.throws(() => validateExtractionJob(copy)) })
}
check('UTC 日历支持早于 0100 的日期', () => assert.equal(verificationDateError('0001-01-01'), null))
check('公元 0000 不合法', () => assert.notEqual(verificationDateError('0000-01-01'), null))
check('闰日与普通截止日不受今天限制', () => assert.equal(verificationDateError('2400-02-29'), null))
check('确认缺少字段失败', () => { const copy = structuredClone(request); delete copy.fields.duration; assert.throws(() => validateConfirmRequest(copy)) })
check('无任务不能归因 AI', () => assert.throws(() => validateConfirmRequest({ ...request, usedSuggestionFields: ['name'] })))
check('采用字段不能重复', () => assert.throws(() => validateConfirmRequest({ ...request, extractionJobId: 'job_1', usedSuggestionFields: ['name', 'name'] })))

const form = useVerifyForm()
form.reset(item)
check('未变草稿不脏', () => assert.equal(form.isDirty(), false))
check('getConfirmFields 内部验证空名称', () => { form.updateField('name', ''); assert.equal(form.getConfirmFields(), null); assert.ok(form.errors.name) })
form.reset(item)
check('金额 0 /未知日期/未来截止日正常提交', () => assert.deepEqual(form.getConfirmFields(), fields))
check('相同值未明确采用不能归因', () => assert.deepEqual(form.getUsedSuggestionFields(job.result.fields), []))
check('明确采用相同值是待确认变更', () => { form.adoptField('name', '台灯'); assert.equal(form.isDirty(), true); assert.deepEqual(form.getUsedSuggestionFields(job.result.fields), ['name']) })
check('编辑后改回不恢复 AI 归因', () => { form.updateField('name', '新名'); form.updateField('name', '台灯'); assert.deepEqual(form.getUsedSuggestionFields(job.result.fields), []) })
check('候选 0 元可采用', () => { form.adoptField('priceInCents', 0); assert.equal(form.draft.price, '0'); assert.deepEqual(form.getUsedSuggestionFields(job.result.fields), ['priceInCents']) })
check('非法金额候选不能进入草稿', () => { form.adoptField('priceInCents', '1e2'); assert.equal(form.draft.price, '0') })
check('null 不清空已有字段', () => { form.adoptField('name', null); assert.equal(form.draft.name, '台灯') })
check('候选值更换后不继承旧采用记录', () => { const copy = structuredClone(job.result.fields); copy.priceInCents = candidate(1); assert.deepEqual(form.getUsedSuggestionFields(copy), []) })
check('转手动保留草稿并清除归因', () => { form.resetToManual(); assert.equal(form.draft.price, '0'); assert.deepEqual(form.getUsedSuggestionFields(job.result.fields), []) })
check('不调用 validate 也不能提交超长保修时长', () => { form.updateField('duration', 'x'.repeat(121)); assert.equal(form.getConfirmFields(), null); assert.ok(form.errors.duration) })

const previousFetch = globalThis.fetch
let result = job
let lastRequest
let calls = 0
globalThis.fetch = async (url, init) => { calls++; lastRequest = { url, ...init }; return new Response(JSON.stringify({ data: result, requestId: 'req_1' }), { status: 200, headers: { 'Content-Type': 'application/json' } }) }
try {
  await checkAsync('创建任务归属不一致被拒绝', async () => { result = { ...job, itemId: 'other' }; await assert.rejects(createExtraction('item_1', { expectedRevision: 2, fileIds: ['file_1'] }, 'key_1')) })
  await checkAsync('创建任务引用其他文件被拒绝', async () => { result = job; await assert.rejects(createExtraction('item_1', { expectedRevision: 2, fileIds: ['file_2'] }, 'key_1')) })
  await checkAsync('重复凭证在请求前被拒绝', async () => { const before = calls; await assert.rejects(createExtraction('item_1', { expectedRevision: 2, fileIds: ['file_1', 'file_1'] }, 'key_1')); assert.equal(calls, before) })
  await checkAsync('查询不能接受其他任务', async () => { result = job; await assert.rejects(fetchExtractionJob('job_2')) })
  await checkAsync('确认提交仅九字段白名单', async () => { result = item; await confirmItem('item_1', { ...request, fields: { ...fields, revision: 10, status: 'confirmed' }, extra: 'unsafe' }, 'key_2'); const body = JSON.parse(lastRequest.body); assert.deepEqual(body, request); assert.equal(lastRequest.credentials, 'include') })
  await checkAsync('确认返回其他物品被拒绝', async () => { result = { ...item, id: 'other' }; await assert.rejects(confirmItem('item_1', request, 'key_2')) })
  await checkAsync('确认返回 pending 被拒绝', async () => { result = { ...item, status: 'pending' }; await assert.rejects(confirmItem('item_1', request, 'key_2')) })
  await checkAsync('确认版本未增加被拒绝', async () => { result = { ...item, revision: 2 }; await assert.rejects(confirmItem('item_1', request, 'key_2')) })
} finally { globalThis.fetch = previousFetch }
console.log(`verify model: ${passed} passed, 0 failed`)
