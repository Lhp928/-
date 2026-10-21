// 共用日历规则在真实新增/编辑/核对表单和存储边界上的回归。
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'

const jiti = createJiti(import.meta.url, { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } })
const { calendarDateError } = await jiti.import('../src/utils/calendar.ts')
const { validateAndNormalizeDate, validateDraft, validateDraftForEdit } = await jiti.import('../src/utils/validate.ts')
const { verificationDateError } = await jiti.import('../src/utils/verification.ts')
const { useVerifyForm } = await jiti.import('../src/composables/useVerifyForm.ts')
const { readStorage, writeStorage } = await jiti.import('../src/storage/items-storage.ts')
const previousStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
const previousTimezone = process.env.TZ
const memory = new Map()
Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
  getItem: key => memory.get(key) ?? null,
  setItem: (key, value) => memory.set(key, String(value)),
} })
let checks = 0
function check(label, run) { run(); checks++; console.log(`✓ ${label}`) }
const item = { id: 'item_1', name: '早期年份记录', model: '', category: '未分类', merchant: '', priceInCents: null,
  purchaseDate: null, status: 'pending', source: 'manual', missing: '', quote: '', duration: '', deadline: null,
  icon: 'package', art: 'generic', files: [], events: [] }
const draft = { name: item.name, model: '', category: item.category, merchant: '', price: '', date: '', quote: '' }

try {
  for (const date of ['0001-01-01', '0099-12-31', '0100-01-01', '2000-02-29', '2011-12-30']) {
    check(`${date} 在新增、编辑、核对与存储中保持一致`, () => {
      assert.equal(calendarDateError(date), null)
      assert.deepEqual(validateAndNormalizeDate(date), { iso: date, error: null })
      assert.equal(verificationDateError(date, true), null)
      assert.equal(validateDraft({ ...draft, date }).ok, true)
      assert.equal(validateDraftForEdit({ ...draft, date }, item.category).ok, true)
      const form = useVerifyForm()
      form.reset({ ...item, purchaseDate: date })
      assert.equal(form.getConfirmFields()?.purchaseDate, date)
      assert.equal(writeStorage([{ ...item, purchaseDate: date }]).ok, true)
      const stored = readStorage()
      assert.equal(stored.ok, true)
      assert.equal(stored.items[0].purchaseDate, date)
    })
  }
  for (const date of ['0000-01-01', '0001-02-29', '0100-02-29', '1900-02-29', '2026-04-31', '2026-13-01']) {
    check(`${date} 在各入口拒绝且不覆盖已保存记录`, () => {
      const before = JSON.stringify([...memory])
      assert.notEqual(calendarDateError(date), null)
      assert.notEqual(validateAndNormalizeDate(date).error, null)
      assert.notEqual(verificationDateError(date), null)
      assert.equal(validateDraft({ ...draft, date }).ok, false)
      assert.equal(writeStorage([{ ...item, purchaseDate: date }]).ok, false)
      assert.equal(JSON.stringify([...memory]), before)
    })
  }
  check('日历校验不依赖设备时区的跳日或夏令时', () => {
    for (const timezone of ['Asia/Shanghai', 'America/New_York', 'Pacific/Apia']) {
      process.env.TZ = timezone
      assert.deepEqual(validateAndNormalizeDate('2011-12-30'), { iso: '2011-12-30', error: null })
      assert.equal(verificationDateError('0001-01-01'), null)
    }
  })
  check('上海日界线与未来购买日期规则不变', () => {
    assert.notEqual(validateAndNormalizeDate('2026-10-15', new Date('2026-10-14T15:59:59Z')).error, null)
    assert.equal(validateAndNormalizeDate('2026-10-15', new Date('2026-10-14T16:00:00Z')).error, null)
    assert.deepEqual(validateAndNormalizeDate(''), { iso: null, error: null })
    assert.equal(calendarDateError(null), null)
  })
} finally {
  if (previousStorage) Object.defineProperty(globalThis, 'localStorage', previousStorage)
  else delete globalThis.localStorage
  if (previousTimezone === undefined) delete process.env.TZ
  else process.env.TZ = previousTimezone
}
console.log(`calendar: ${checks} passed, 0 failed`)
