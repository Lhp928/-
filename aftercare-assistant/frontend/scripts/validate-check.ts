// FE-002-B1 校验函数针对性检查
// 在 frontend 目录运行：npm run check:validate
// 或：node_modules/.bin/jiti scripts/validate-check.ts
// 退出码 0 表示全部通过，非 0 表示失败。

import { validateAndNormalizePrice, validateAndNormalizeDate, validateDraft, emptyDraft, hasDraftContent, validateName, validateModel, validateCategory, validateMerchant, validateQuote } from '../src/utils/validate'
import { todayInShanghai } from '../src/utils/format'

let passCount = 0
let failCount = 0

function assert(condition: boolean, label: string): void {
  if (condition) {
    passCount++
  } else {
    failCount++
    console.error(`  ✗ FAIL: ${label}`)
  }
}

function eq(a: unknown, b: unknown): boolean {
  if (a === b) return true
  if (typeof a === 'number' && typeof b === 'number' && Number.isNaN(a) && Number.isNaN(b)) return true
  return false
}

// ---------- validateName ----------
console.group('validateName')
{
  const r = validateName('降噪耳机')
  assert(r === null, '正常名称')
}
{
  const r = validateName('  降噪耳机  ')
  assert(r === null, '名称 trim 后有效')
}
{
  const r = validateName('')
  assert(r !== null, '空串必填')
}
{
  const r = validateName('   ')
  assert(r !== null, '纯空格必填')
}
{
  const r = validateName('a'.repeat(61))
  assert(r !== null, '超长报错')
}
{
  const r = validateName('a'.repeat(60))
  assert(r === null, '60 字边界通过')
}
console.groupEnd()

// ---------- validateAndNormalizePrice ----------
console.group('validateAndNormalizePrice')
{
  const r = validateAndNormalizePrice('')
  assert(eq(r.cents, null), '空白→null')
}
{
  const r = validateAndNormalizePrice('   ')
  assert(eq(r.cents, null), '纯空格空白→null')
}
{
  const r = validateAndNormalizePrice('0')
  assert(eq(r.cents, 0), '0 合法')
}
{
  const r = validateAndNormalizePrice('0')
  assert(r.error === null, '0 无错误')
}
{
  const r = validateAndNormalizePrice('0.01')
  assert(eq(r.cents, 1), '0.01→1分')
}
{
  const r = validateAndNormalizePrice('699')
  assert(eq(r.cents, 69900), '整数')
}
{
  const r = validateAndNormalizePrice('699.00')
  assert(eq(r.cents, 69900), '两位小数')
}
{
  const r = validateAndNormalizePrice('999999.99')
  assert(eq(r.cents, 99999999), '上限通过')
}
{
  const r = validateAndNormalizePrice('1000000.00')
  assert(typeof r.error === 'string' && r.error.length > 0, '超上限报错')
}
{
  const r = validateAndNormalizePrice('-1')
  assert(typeof r.error === 'string' && r.error.length > 0, '负数报错')
}
{
  const r = validateAndNormalizePrice('-0.01')
  assert(typeof r.error === 'string' && r.error.length > 0, '负小数报错')
}
{
  const r = validateAndNormalizePrice('1.234')
  assert(typeof r.error === 'string' && r.error.length > 0, '三位小数报错')
}
{
  const r = validateAndNormalizePrice('1.2')
  assert(eq(r.cents, 120), '一位小数')
}
{
  const r = validateAndNormalizePrice('1e2')
  assert(typeof r.error === 'string' && r.error.length > 0, '指数写法报错')
}
{
  const r = validateAndNormalizePrice('1.2a')
  assert(typeof r.error === 'string' && r.error.length > 0, '夹杂字母报错')
}
{
  const r = validateAndNormalizePrice('1,234')
  assert(typeof r.error === 'string' && r.error.length > 0, '逗号报错')
}
{
  const r = validateAndNormalizePrice('¥100')
  assert(typeof r.error === 'string' && r.error.length > 0, '货币符号报错')
}
console.groupEnd()

// ---------- validateAndNormalizeDate ----------
console.group('validateAndNormalizeDate')
const today = new Date('2026-10-08T00:00:00+08:00')
{
  const r = validateAndNormalizeDate('', today)
  assert(eq(r.iso, null), '空白→null')
}
{
  const r = validateAndNormalizeDate('2026-09-26', today)
  assert(eq(r.iso, '2026-09-26'), '合法日期')
}
{
  const r = validateAndNormalizeDate('2026-09-26', today)
  assert(r.error === null, '合法日期无错误')
}
{
  const r = validateAndNormalizeDate('2026-02-29', today)
  assert(typeof r.error === 'string' && r.error.length > 0, '非闰年 2-29 报错')
}
{
  const r = validateAndNormalizeDate('2024-02-29', today)
  assert(eq(r.iso, '2024-02-29'), '闰年 2-29 通过')
}
{
  const r = validateAndNormalizeDate('2026-13-01', today)
  assert(typeof r.error === 'string' && r.error.length > 0, '月份越界报错')
}
{
  const r = validateAndNormalizeDate('2026-00-01', today)
  assert(typeof r.error === 'string' && r.error.length > 0, '月份 0 报错')
}
{
  const r = validateAndNormalizeDate('2026-10-09', today)
  assert(typeof r.error === 'string' && r.error.length > 0, '未来日期报错')
}
{
  const r = validateAndNormalizeDate('2026-10-08', today)
  assert(eq(r.iso, '2026-10-08'), '今天通过')
}
{
  const r = validateAndNormalizeDate('2020-01-01', today)
  assert(eq(r.iso, '2020-01-01'), '无 2020 下限')
}
{
  const r = validateAndNormalizeDate('2026-10-8', today)
  assert(typeof r.error === 'string' && r.error.length > 0, '单数字日格式报错')
}
{
  const r = validateAndNormalizeDate('20261008', today)
  assert(typeof r.error === 'string' && r.error.length > 0, '无分隔符报错')
}
{
  const reference = new Date('2026-10-13T16:30:00Z')
  assert(todayInShanghai(reference) === '2026-10-14', 'UTC 晚间换算为上海次日')
  const r = validateAndNormalizeDate('2026-10-14', reference)
  assert(r.iso === '2026-10-14' && r.error === null, '上海已到当天，设备时区不得误拒')
}
{
  const reference = new Date('2026-10-13T15:59:59Z')
  const r = validateAndNormalizeDate('2026-10-14', reference)
  assert(r.error === '购买日期不能是未来日期', '上海尚未跨日，次日仍拒绝')
}
{
  const reference = new Date('2026-12-31T16:00:00Z')
  const r = validateAndNormalizeDate('2027-01-01', reference)
  assert(r.iso === '2027-01-01' && r.error === null, '上海跨年当天通过')
}
console.groupEnd()

// ---------- validateCategory ----------
console.group('validateCategory')
{
  const r = validateCategory('')
  assert(r === null, '空串→未分类')
}
{
  const r = validateCategory('数码')
  assert(r === null, '合法分类')
}
{
  const r = validateCategory('家电')
  assert(r === null, '家电')
}
{
  const r = validateCategory('家居')
  assert(r === null, '家居')
}
{
  const r = validateCategory('其他')
  assert(r === null, '其他')
}
{
  const r = validateCategory('未分类')
  assert(r === null, '未分类')
}
{
  const r = validateCategory('不存在')
  assert(typeof r === 'string' && r.length > 0, '非法分类报错')
}
console.groupEnd()

// ---------- validateModel / validateMerchant / validateQuote ----------
console.group('validateModel / validateMerchant / validateQuote')
{
  const r = validateModel('')
  assert(r === null, '型号空通过')
}
{
  const r = validateModel('a'.repeat(60))
  assert(r === null, '型号 60 通过')
}
{
  const r = validateModel('a'.repeat(61))
  assert(typeof r === 'string' && r.length > 0, '型号超长')
}
{
  const r = validateMerchant('')
  assert(r === null, '商家空通过')
}
{
  const r = validateQuote('')
  assert(r === null, '承诺空通过')
}
{
  const r = validateQuote('a'.repeat(501))
  assert(typeof r === 'string' && r.length > 0, '承诺超长')
}
{
  const r = validateQuote('a'.repeat(500))
  assert(r === null, '承诺 500 通过')
}
console.groupEnd()

// ---------- validateDraft 全量校验 ----------
console.group('validateDraft')
const validDraft = {
  name: ' 降噪耳机 ',
  model: '无线头戴式',
  category: '数码',
  merchant: '青禾数码店',
  price: '699.00',
  date: '2026-09-26',
  quote: '本店提供 12 个月保修。',
}
const validResult = validateDraft(validDraft, today)
assert(validResult.ok === true, '全合法草稿 ok=true')
assert(Object.keys(validResult.errors).length === 0, '全合法无错误')
{
  const n = validResult.normalized
  assert(n !== null && n.name === '降噪耳机', 'name 已 trim')
}
{
  const n = validResult.normalized
  assert(n !== null && n.priceInCents === 69900, 'price 已转分')
}
{
  const n = validResult.normalized
  assert(n !== null && n.purchaseDate === '2026-09-26', 'date 已规范化')
}

const badDraft = {
  name: '',
  model: 'a'.repeat(61),
  category: '不存在',
  merchant: 'a'.repeat(61),
  price: '-1',
  date: '2026-13-01',
  quote: 'a'.repeat(501),
}
const badResult = validateDraft(badDraft, today)
assert(badResult.ok === false, '全非法草稿 ok=false')
assert(badResult.normalized === null, '全非法 normalized=null')
{
  const e = badResult.errors
  assert(typeof e.name === 'string' && e.name.length > 0, 'name 错误')
}
{
  const e = badResult.errors
  assert(typeof e.model === 'string' && e.model.length > 0, 'model 错误')
}
{
  const e = badResult.errors
  assert(typeof e.category === 'string' && e.category.length > 0, 'category 错误')
}
{
  const e = badResult.errors
  assert(typeof e.merchant === 'string' && e.merchant.length > 0, 'merchant 错误')
}
{
  const e = badResult.errors
  assert(typeof e.price === 'string' && e.price.length > 0, 'price 错误')
}
{
  const e = badResult.errors
  assert(typeof e.date === 'string' && e.date.length > 0, 'date 错误')
}
{
  const e = badResult.errors
  assert(typeof e.quote === 'string' && e.quote.length > 0, 'quote 错误')
}

// 校验不修改入参
const pristine = { ...emptyDraft(), name: '原始' }
validateDraft(pristine, today)
assert(pristine.name === '原始', '校验不修改入参')

// 空分类归一为未分类
const noCatDraft = { ...validDraft, category: '' }
const noCatResult = validateDraft(noCatDraft, today)
{
  const n = noCatResult.normalized
  assert(n !== null && n.category === '未分类', '空分类→未分类')
}
console.groupEnd()

// ---------- emptyDraft / hasDraftContent ----------
console.group('emptyDraft / hasDraftContent')
assert(hasDraftContent(emptyDraft()) === false, '空草稿无内容')
assert(hasDraftContent({ ...emptyDraft(), name: 'x' }) === true, '有内容')
console.groupEnd()

// ---------- 汇总 ----------
console.log(`\n${passCount} passed, ${failCount} failed`)
process.exit(failCount > 0 ? 1 : 0)
