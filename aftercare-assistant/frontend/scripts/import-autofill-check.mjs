// 新导入的自动填入使用真实表单与任务门控；无 HTTP、图片或模型调用。
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'

const jiti = createJiti(import.meta.url, { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } })
const { useVerifyForm } = await jiti.import('../src/composables/useVerifyForm.ts')
const { createCandidateAutofill, initialVerificationMode } = await jiti.import('../src/services/candidate-autofill.ts')
const { validateConfirmRequest } = await jiti.import('../src/services/api/confirm.ts')
const { CATEGORY_OPTIONS } = await jiti.import('../src/types/item-form.ts')
const { confirmationFieldError } = await jiti.import('../src/utils/verification.ts')
const { reactive, watch, nextTick } = await jiti.import('vue')

let passed = 0
function check(label, run) { run(); passed++; console.log(`✓ ${label}`) }
async function checkAsync(label, run) { await run(); passed++; console.log(`✓ ${label}`) }
const item = {
  id: 'import_item', name: '待核对的订单', model: '', category: '未分类', merchant: '',
  priceInCents: null, purchaseDate: null, quote: '', duration: '', deadline: null,
  status: 'pending', source: 'manual', missing: '', icon: 'package', art: 'generic',
  files: [{ id: 'receipt_1', name: '订单.png', kind: 'receipt' }], events: [], revision: 2,
}
const candidate = value => ({ value, evidence: value === null ? [] : [{ fileId: 'receipt_1', quote: '订单原文' }] })
const fields = Object.fromEntries(Object.entries({
  name: '阅读台灯', model: null, category: '家居', merchant: null,
  priceInCents: 32901, purchaseDate: '2026-10-01', quote: null, duration: null, deadline: null,
}).map(([key, value]) => [key, candidate(value)]))
const eligible = {
  enabled: true, open: true, mode: 'ai', itemId: item.id, itemRevision: item.revision,
  expectedJobId: 'import_job', jobId: 'import_job', jobItemId: item.id,
  jobRevision: item.revision, jobStatus: 'succeeded', fields,
}

const form = useVerifyForm()
check('原详情核对 reset 不清空已有名称', () => { form.reset(item); assert.equal(form.draft.name, item.name) })
check('原模式默认保持不变，显式手动入口可无任务提交人工确认', () => {
  assert.equal(initialVerificationMode(true), 'ai')
  assert.equal(initialVerificationMode(false), 'manual')
  assert.equal(initialVerificationMode(true, true), 'manual')
  form.reset(item, { clearName: true })
  form.updateField('name', '人工补全台灯')
  validateConfirmRequest({ expectedRevision: item.revision, fields: form.getConfirmFields(), extractionJobId: null, usedSuggestionFields: [] })
})
check('本次新导入仅清空本地核对名称，不修改已保存物品', () => {
  form.reset(item, { clearName: true })
  assert.equal(form.draft.name, '')
  assert.equal(item.name, '待核对的订单')
  assert.equal(form.isDirty(), false)
})
check('没有识别到名称时不能用临时档案名称直接确认', () => {
  assert.equal(form.getConfirmFields(), null)
  assert.ok(form.errors.name)
})
const auto = createCandidateAutofill()
check('指定成功任务自动填入名称、精确整数分金额和日期', () => {
  assert.equal(auto.apply(eligible, form.adoptUntouched), true)
  assert.equal(form.draft.name, '阅读台灯')
  assert.equal(form.draft.price, '329.01')
  assert.equal(form.draft.date, '2026-10-01')
})
check('未识别字段保留空白与未分类，不猜测数据', () => {
  assert.equal(form.draft.model, '')
  assert.equal(form.draft.merchant, '')
  assert.equal(form.draft.quote, '')
  assert.equal(form.draft.deadline, '')
})
check('自动填入仍记录合法候选来源，确认提交保持九字段协议', () => {
  const usedSuggestionFields = form.getUsedSuggestionFields(fields)
  assert.deepEqual(usedSuggestionFields, ['name', 'category', 'priceInCents', 'purchaseDate'])
  const request = { expectedRevision: item.revision, fields: form.getConfirmFields(), extractionJobId: 'import_job', usedSuggestionFields }
  validateConfirmRequest(request)
  assert.equal(request.fields.priceInCents, 32901)
  assert.equal(Object.keys(request.fields).length, 9)
})
check('同一任务重复结果不再次写入草稿', () => {
  assert.equal(auto.apply({ ...eligible, fields: { ...fields, name: candidate('晚到的新名称') } }, form.adoptUntouched), false)
  assert.equal(form.draft.name, '阅读台灯')
})
check('自动填入后人工修改金额清除该字段 AI 归因', () => {
  form.updateField('price', '99.99')
  assert.equal(form.getConfirmFields().priceInCents, 9999)
  assert.equal(form.getUsedSuggestionFields(fields).includes('priceInCents'), false)
})

for (const [label, changes] of [
  ['旧详情默认模式', { enabled: false }],
  ['关闭的弹窗', { open: false }],
  ['明确手动填写模式', { mode: 'manual' }],
  ['缺少本次任务标识', { expectedJobId: null }],
  ['其他任务', { jobId: 'other_job' }],
  ['其他物品', { jobItemId: 'other_item' }],
  ['旧物品版本', { jobRevision: 1 }],
  ['排队任务', { jobStatus: 'queued', fields: null }],
  ['识别失败', { jobStatus: 'failed', fields: null }],
]) {
  check(`${label}不自动填入`, () => {
    const gate = createCandidateAutofill()
    let calls = 0
    assert.equal(gate.apply({ ...eligible, ...changes }, () => calls++), false)
    assert.equal(calls, 0)
  })
}

check('识别完成前用户修改的名称和金额保持原输入', () => {
  form.reset(item, { clearName: true })
  form.updateField('name', '我的台灯')
  form.updateField('price', '12.30')
  form.adoptUntouched(fields)
  assert.equal(form.draft.name, '我的台灯')
  assert.equal(form.draft.price, '12.30')
  assert.deepEqual(form.getUsedSuggestionFields(fields), ['category', 'purchaseDate'])
})
check('人工改回空白仍受保护，不被晚到的候选覆盖', () => {
  form.reset(item, { clearName: true })
  form.updateField('name', '先输入')
  form.updateField('name', '')
  form.adoptUntouched(fields)
  assert.equal(form.draft.name, '')
  assert.equal(form.getConfirmFields(), null)
})
check('用户明确点击采用的字段也不被之后自动填入覆盖', () => {
  form.reset(item, { clearName: true })
  form.adoptField('name', '用户选择的名称')
  form.adoptUntouched(fields)
  assert.equal(form.draft.name, '用户选择的名称')
})
check('无原文依据和非法金额候选不能自动进入草稿', () => {
  form.reset(item, { clearName: true })
  form.adoptUntouched({ ...fields, name: { value: '没有依据', evidence: [] }, priceInCents: candidate(1.5) })
  assert.equal(form.draft.name, '')
  assert.equal(form.draft.price, '')
})
check('0 元和分位边界金额保持准确', () => {
  form.reset(item, { clearName: true })
  form.adoptUntouched({ ...fields, priceInCents: candidate(0) })
  assert.equal(form.getConfirmFields().priceInCents, 0)
  form.reset(item, { clearName: true })
  form.adoptUntouched({ ...fields, priceInCents: candidate(99999999) })
  assert.equal(form.draft.price, '999999.99')
  assert.equal(form.getConfirmFields().priceInCents, 99999999)
})
check('转为手动保留填写内容并清除 AI 来源', () => {
  form.resetToManual()
  assert.equal(form.draft.name, '阅读台灯')
  assert.equal(form.draft.price, '999999.99')
  assert.deepEqual(form.getUsedSuggestionFields(fields), [])
})
check('新的核对会话重置用户修改记录，显式新任务可重新自动填入', () => {
  form.updateField('name', '上次输入')
  form.reset(item, { clearName: true })
  auto.reset()
  assert.equal(auto.apply(eligible, form.adoptUntouched), true)
  assert.equal(form.draft.name, '阅读台灯')
})

await checkAsync('真实 Vue watch 的晚到结果只填未修改字段，重复通知保持人工输入', async () => {
  const state = reactive({ ...eligible, jobStatus: 'processing', fields: null })
  const gate = createCandidateAutofill()
  const local = useVerifyForm()
  local.reset(item, { clearName: true })
  const stop = watch(() => ({ ...state }), context => gate.apply(context, local.adoptUntouched), { immediate: true, flush: 'post' })
  try {
    local.updateField('merchant', '手填店铺')
    state.jobStatus = 'succeeded'
    state.fields = { ...fields, merchant: candidate('OCR 店铺') }
    await nextTick()
    assert.equal(local.draft.name, '阅读台灯')
    assert.equal(local.draft.merchant, '手填店铺')
    local.updateField('name', '完成后修改')
    state.fields = structuredClone(fields)
    await nextTick()
    assert.equal(local.draft.name, '完成后修改')
  } finally { stop() }
})

for (const category of CATEGORY_OPTIONS) {
  check(`预设分类「${category}」可自动填入并通过真实确认校验`, () => {
    const local = useVerifyForm()
    local.reset(item, { clearName: true })
    const categoryFields = { ...fields, category: candidate(category) }
    assert.equal(confirmationFieldError('category', category), null)
    assert.equal(createCandidateAutofill().apply({ ...eligible, fields: categoryFields }, local.adoptUntouched), true)
    assert.equal(local.draft.category, category)
    const confirmedFields = local.getConfirmFields()
    assert.ok(confirmedFields)
    assert.equal(confirmedFields.category, category)
    const usedSuggestionFields = local.getUsedSuggestionFields(categoryFields)
    assert.ok(usedSuggestionFields.includes('category'))
    assert.doesNotThrow(() => validateConfirmRequest({
      expectedRevision: item.revision, fields: confirmedFields, extractionJobId: eligible.jobId, usedSuggestionFields,
    }))
  })
}

check('白名单以外的类别不能自动进入草稿或确认内容', () => {
  for (const category of ['食品', '数码/耳机', 'digital', ' 家电 ', 42]) {
    const local = useVerifyForm()
    local.reset(item, { clearName: true })
    const categoryFields = { ...fields, category: candidate(category) }
    assert.ok(confirmationFieldError('category', category))
    assert.equal(createCandidateAutofill().apply({ ...eligible, fields: categoryFields }, local.adoptUntouched), true)
    assert.equal(local.draft.category, item.category)
    assert.equal(local.getConfirmFields().category, item.category)
    assert.equal(local.getUsedSuggestionFields(categoryFields).includes('category'), false)
  }
})

for (const [label, selectedCategories] of [
  ['用户选择分类后', ['家电']],
  ['用户选回初始未分类后', ['数码', '未分类']],
]) {
  await checkAsync(`${label}，真实 Vue watch 的晚到分类不能覆盖人工选择`, async () => {
    const state = reactive({ ...eligible, jobStatus: 'processing', fields: null })
    const local = useVerifyForm()
    local.reset(item, { clearName: true })
    const gate = createCandidateAutofill()
    const stop = watch(() => ({ ...state }), context => gate.apply(context, local.adoptUntouched), { immediate: true, flush: 'post' })
    try {
      for (const category of selectedCategories) local.updateField('category', category)
      state.jobStatus = 'succeeded'
      state.fields = fields
      await nextTick()
      assert.equal(local.draft.name, fields.name.value)
      assert.equal(local.draft.category, selectedCategories.at(-1))
      assert.equal(local.getConfirmFields().category, selectedCategories.at(-1))
      assert.equal(local.getUsedSuggestionFields(fields).includes('category'), false)
    } finally { stop() }
  })
}

check('用户修改已识别分类后清除 AI 归因，改回候选也不恢复归因', () => {
  const local = useVerifyForm()
  local.reset(item, { clearName: true })
  createCandidateAutofill().apply(eligible, local.adoptUntouched)
  assert.ok(local.getUsedSuggestionFields(fields).includes('category'))
  local.updateField('category', '其他')
  assert.equal(local.getConfirmFields().category, '其他')
  assert.equal(local.adopted.category, undefined)
  assert.equal(local.getUsedSuggestionFields(fields).includes('category'), false)
  local.updateField('category', fields.category.value)
  assert.equal(local.getUsedSuggestionFields(fields).includes('category'), false)
})

check('未识别分类时保留未分类，不记录 AI 分类归因', () => {
  const local = useVerifyForm()
  local.reset(item, { clearName: true })
  const categoryFields = { ...fields, category: candidate(null) }
  createCandidateAutofill().apply({ ...eligible, fields: categoryFields }, local.adoptUntouched)
  assert.equal(local.draft.category, item.category)
  assert.equal(local.getConfirmFields().category, item.category)
  assert.equal(local.getUsedSuggestionFields(categoryFields).includes('category'), false)
})

check('分类没有原文依据时保留未分类', () => {
  const local = useVerifyForm()
  local.reset(item, { clearName: true })
  const categoryFields = { ...fields, category: { value: '数码', evidence: [] } }
  createCandidateAutofill().apply({ ...eligible, fields: categoryFields }, local.adoptUntouched)
  assert.equal(local.draft.category, item.category)
  assert.equal(local.getUsedSuggestionFields(categoryFields).includes('category'), false)
})
console.log(`import autofill: ${passed} passed, 0 failed`)
