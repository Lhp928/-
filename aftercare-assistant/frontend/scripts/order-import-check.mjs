// 真实 composable + Pinia + HTTP 封装，仅替换 fetch；不访问后端或模型服务。
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'
import { spawnSync } from 'node:child_process'

const previousMode = globalThis.__FORCE_DATA_MODE
const previousFetch = globalThis.fetch
globalThis.__FORCE_DATA_MODE = 'api'
const jiti = createJiti(import.meta.url, { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } })
const { createPinia, setActivePinia } = await jiti.import('pinia')
const { useItemsStore } = await jiti.import('../src/stores/items.ts')
const { useOrderImport, ORDER_IMPORT_PLACEHOLDER } = await jiti.import('../src/composables/useOrderImport.ts')

let passed = 0
async function check(label, run) { await run(); passed++; console.log(`✓ ${label}`) }
const image = () => new File([new Uint8Array([137, 80, 78, 71, 1, 2, 3])], '中文订单.png', { type: 'image/png' })
const response = (data, status = 200) => new Response(JSON.stringify({ data, requestId: 'request_fixture' }), { status, headers: { 'Content-Type': 'application/json' } })
const failed = (code, status) => new Response(JSON.stringify({ error: { code, message: `fixture ${code}` }, requestId: 'request_fixture' }), { status, headers: { 'Content-Type': 'application/json' } })
function scenario({ createFaults = [], uploadFaults = [], readFaults = [] } = {}) {
  setActivePinia(createPinia())
  const store = useItemsStore()
  store.status = 'ready'
  const calls = []
  const creates = new Map()
  const uploads = new Map()
  let current = null
  let itemCount = 0
  let fileCount = 0
  const createPlan = [...createFaults]
  const uploadPlan = [...uploadFaults]
  const readPlan = [...readFaults]
  globalThis.fetch = async (url, init) => {
    const method = init.method || 'GET'
    const call = { url: String(url), method, key: new Headers(init.headers).get('Idempotency-Key') }
    if (init.body instanceof FormData) {
      call.revision = init.body.get('expectedRevision')
      call.kind = init.body.get('kind')
      call.fileName = init.body.get('file').name
      call.bytes = Array.from(new Uint8Array(await init.body.get('file').arrayBuffer()))
    } else if (init.body) call.body = JSON.parse(init.body)
    calls.push(call)
    if (method === 'POST' && call.url.endsWith('/items')) {
      const fault = createPlan.shift()
      if (fault && typeof fault.then === 'function') await fault
      if (fault === 'server') return failed('INTERNAL_ERROR', 500)
      if (!creates.has(call.key)) {
        itemCount++
        current = {
          ...call.body, id: `import_${itemCount}`, duration: '', deadline: null, status: 'pending', source: 'manual', missing: '', icon: 'package', art: 'generic',
          files: [], events: [], revision: 1, createdAt: '2026-10-01T00:00:00Z', updatedAt: '2026-10-01T00:00:00Z',
        }
        creates.set(call.key, structuredClone(current))
      }
      if (fault === 'network') throw new TypeError('network result unknown')
      return response(structuredClone(creates.get(call.key)), 201)
    }
    if (method === 'POST' && call.url.endsWith('/files')) {
      const fault = uploadPlan.shift()
      if (fault === 'conflict') { current.revision++; current.merchant = '并发修改'; return failed('REVISION_CONFLICT', 409) }
      if (fault === 'server') return failed('INTERNAL_ERROR', 500)
      if (!uploads.has(call.key)) {
        assert.equal(Number(call.revision), current.revision)
        fileCount++
        const file = { id: `receipt_${fileCount}`, name: call.fileName, kind: call.kind, mimeType: 'image/png', sizeBytes: call.bytes.length, sha256: 'a'.repeat(64), uploadedAt: '2026-10-01T00:00:00Z' }
        current.files.push(file)
        current.revision++
        if (fault === 'ambiguous') current.files.push({ ...file, id: 'unrelated_file' })
        uploads.set(call.key, { file, item: structuredClone(current) })
      }
      if (fault === 'network') throw new TypeError('upload result unknown')
      return response(structuredClone(uploads.get(call.key)), 201)
    }
    if (method === 'GET' && /\/items\/import_\d+$/.test(call.url)) {
      if (readPlan.shift() === 'server') return failed('INTERNAL_ERROR', 500)
      return response(structuredClone(current))
    }
    throw new Error(`Unexpected real HTTP request: ${method} ${url}`)
  }
  return {
    store, calls, flow: useOrderImport(),
    creates: () => calls.filter(call => call.method === 'POST' && call.url.endsWith('/items')),
    uploads: () => calls.filter(call => call.method === 'POST' && call.url.endsWith('/files')),
    reads: () => calls.filter(call => call.method === 'GET'),
    itemCount: () => itemCount, fileCount: () => fileCount,
  }
}

try {
  await check('创建 composable 和选择前不创建任何记录', async () => {
    const test = scenario()
    assert.equal(test.calls.length, 0)
    assert.equal(test.flow.item.value, null)
    assert.equal(test.flow.attempted.value, false)
    assert.equal(test.flow.phase.value, 'idle')
  })
  await check('空文件或超大文件在创建物品前拒绝', async () => {
    const test = scenario()
    assert.equal((await test.flow.upload(new File([], '空.png'), 'receipt')).ok, false)
    assert.equal((await test.flow.upload(new File([new Uint8Array(10 * 1024 * 1024 + 1)], '过大.png'), 'receipt')).ok, false)
    assert.equal(test.calls.length, 0)
    assert.equal(test.flow.attempted.value, false)
  })
  await check('本地模式拒绝导入，不建立本地假档案', async () => {
    // dataMode 在模块首次加载时固定，用独立进程验证真正的 local 模式。
    const child = spawnSync(process.execPath, ['--input-type=module', '-e', `
      import assert from 'node:assert/strict';
      import { createJiti } from 'jiti';
      const jiti = createJiti(process.cwd() + '/scripts/order-import-check.mjs', { alias: { '@': process.cwd() + '/src' } });
      const { createPinia, setActivePinia } = await jiti.import('pinia');
      const { useItemsStore } = await jiti.import('../src/stores/items.ts');
      const { useOrderImport } = await jiti.import('../src/composables/useOrderImport.ts');
      const { isLocalMode } = await jiti.import('../src/config/data-mode.ts');
      assert.equal(isLocalMode(), true);
      let calls = 0; globalThis.fetch = () => { calls++; throw Error('Unexpected HTTP'); };
      setActivePinia(createPinia()); const store = useItemsStore(); store.status = 'ready';
      const result = await useOrderImport().upload(new File(['data'], '订单.png'), 'receipt');
      assert.equal(result.ok, false); assert.equal(calls, 0); assert.equal(store.items.length, 0);
    `], { encoding: 'utf8', cwd: fileURLToPath(new URL('..', import.meta.url)), env: { ...process.env, VITE_DATA_MODE: 'local' }, timeout: 15000, windowsHide: true })
    assert.equal(child.status, 0, child.stderr)
  })
  await check('一次显式操作先创建可见 pending 档案再上传，返回新文件和最终版本', async () => {
    const test = scenario()
    const result = await test.flow.upload(image(), 'receipt')
    assert.equal(result.ok, true)
    assert.equal(test.creates().length, 1)
    assert.equal(test.uploads().length, 1)
    assert.deepEqual(test.creates()[0].body, { name: ORDER_IMPORT_PLACEHOLDER, model: '', category: '未分类', merchant: '', priceInCents: null, purchaseDate: null, quote: '' })
    assert.equal(result.item.status, 'pending')
    assert.equal(result.item.revision, 2)
    assert.equal(result.fileId, 'receipt_1')
    assert.equal(test.store.items[0].files.length, 1)
    assert.equal(test.flow.phase.value, 'ready')
  })
  await check('导入 composable 不创建提取任务，不猜测或确认业务字段', async () => {
    const test = scenario()
    const result = await test.flow.upload(image(), 'receipt')
    assert.equal(result.item.name, ORDER_IMPORT_PLACEHOLDER)
    assert.equal(result.item.priceInCents, null)
    assert.equal(test.calls.some(call => /extractions|confirm/.test(call.url)), false)
  })
  await check('成功后再次调用返回相同结果，不重复上传或新增物品', async () => {
    const test = scenario()
    const file = image()
    const first = await test.flow.upload(file, 'receipt')
    const calls = test.calls.length
    const second = await test.flow.upload(file, 'receipt')
    assert.equal(second.fileId, first.fileId)
    assert.equal(second.item.id, first.item.id)
    assert.equal(test.calls.length, calls)
  })
  await check('创建网络未知时原 key 与七字段请求保持一致，重试不产生重复记录', async () => {
    const test = scenario({ createFaults: ['network'] })
    const file = image()
    assert.equal((await test.flow.upload(file, 'receipt')).ok, false)
    assert.equal(test.flow.item.value, null)
    assert.equal(test.flow.busy.value, false)
    assert.equal(test.flow.attempted.value, true)
    assert.equal((await test.flow.upload(file, 'receipt')).ok, true)
    assert.equal(test.creates().length, 2)
    assert.equal(test.creates()[0].key, test.creates()[1].key)
    assert.deepEqual(test.creates()[0].body, test.creates()[1].body)
    assert.equal(test.itemCount(), 1)
  })
  await check('上传网络未知时保留已创建档案、图片和原 key/revision，重试只补上传', async () => {
    const test = scenario({ uploadFaults: ['network'] })
    const file = image()
    assert.equal((await test.flow.upload(file, 'receipt')).ok, false)
    const itemId = test.flow.item.value.id
    assert.equal(test.store.items.length, 1)
    assert.equal(test.flow.item.value.revision, 1)
    const result = await test.flow.upload(file, 'receipt')
    assert.equal(result.item.id, itemId)
    assert.equal(test.creates().length, 1)
    assert.equal(test.uploads().length, 2)
    assert.deepEqual(test.uploads()[0], test.uploads()[1])
    assert.equal(test.fileCount(), 1)
  })
  await check('普通上传错误后保留档案，重试不再次 add', async () => {
    const test = scenario({ uploadFaults: ['server'] })
    const file = image()
    assert.equal((await test.flow.upload(file, 'receipt')).ok, false)
    assert.ok(test.flow.item.value)
    assert.equal(test.flow.error.value.code, 'INTERNAL_ERROR')
    assert.equal((await test.flow.upload(file, 'receipt')).ok, true)
    assert.equal(test.creates().length, 1)
  })
  await check('操作开始后更换 File 对象或凭证类型被拒绝，不发送新写请求', async () => {
    const test = scenario({ uploadFaults: ['network'] })
    const file = image()
    await test.flow.upload(file, 'receipt')
    const calls = test.calls.length
    assert.equal((await test.flow.upload(image(), 'receipt')).ok, false)
    assert.equal((await test.flow.upload(file, 'warranty')).ok, false)
    assert.equal(test.flow.error.value.code, 'OPERATION_INPUT_CHANGED')
    assert.equal(test.calls.length, calls)
    assert.equal((await test.flow.upload(file, 'receipt')).ok, true)
  })
  await check('未发生409时 refresh 不发送任何请求', async () => {
    const test = scenario({ uploadFaults: ['network'] })
    await test.flow.refresh()
    await test.flow.upload(image(), 'receipt')
    const calls = test.calls.length
    await test.flow.refresh()
    assert.equal(test.calls.length, calls)
  })
  await check('409后必须先手动重读，重读不写入；再次上传使用新 key 和新 revision', async () => {
    const test = scenario({ uploadFaults: ['conflict'] })
    const file = image()
    assert.equal((await test.flow.upload(file, 'receipt')).ok, false)
    const original = test.uploads()[0]
    assert.equal(test.flow.error.value.code, 'REVISION_CONFLICT')
    await test.flow.upload(file, 'receipt')
    assert.equal(test.uploads().length, 1)
    await test.flow.refresh()
    assert.equal(test.reads().length, 1)
    assert.equal(test.uploads().length, 1)
    assert.equal(test.flow.item.value.revision, 2)
    assert.equal(test.flow.error.value, null)
    const result = await test.flow.upload(file, 'receipt')
    assert.equal(result.ok, true)
    assert.equal(result.item.revision, 3)
    assert.notEqual(test.uploads()[1].key, original.key)
    assert.equal(test.uploads()[1].revision, '2')
    assert.deepEqual(test.uploads()[1].bytes, original.bytes)
    assert.equal(test.creates().length, 1)
  })
  await check('409重读网络失败仍保留冲突恢复入口与原图，可再次重读', async () => {
    const test = scenario({ uploadFaults: ['conflict'], readFaults: ['server'] })
    const file = image()
    await test.flow.upload(file, 'receipt')
    await test.flow.refresh()
    assert.equal(test.flow.error.value.code, 'REVISION_CONFLICT')
    assert.equal(test.flow.item.value.revision, 1)
    await test.flow.refresh()
    assert.equal(test.flow.item.value.revision, 2)
    assert.equal(test.uploads().length, 1)
    assert.equal((await test.flow.upload(file, 'receipt')).ok, true)
  })
  await check('请求进行中拒绝并发上传和 reset，完成后释放忙状态', async () => {
    let release
    const pending = new Promise(resolve => { release = resolve })
    const test = scenario({ createFaults: [pending] })
    const file = image()
    const first = test.flow.upload(file, 'receipt')
    assert.equal(test.flow.busy.value, true)
    assert.equal(test.flow.phase.value, 'creating')
    assert.equal(test.flow.reset(), false)
    assert.equal((await test.flow.upload(file, 'receipt')).ok, false)
    release()
    assert.equal((await first).ok, true)
    assert.equal(test.creates().length, 1)
    assert.equal(test.flow.busy.value, false)
  })
  await check('无法唯一确定已上传 fileId 时不猜测，下一次调用也不重传', async () => {
    const test = scenario({ uploadFaults: ['ambiguous'] })
    const file = image()
    assert.equal((await test.flow.upload(file, 'receipt')).ok, false)
    assert.equal(test.flow.item.value.files.length, 2)
    const count = test.calls.length
    assert.equal((await test.flow.upload(file, 'receipt')).ok, false)
    assert.equal(test.calls.length, count)
  })
  await check('明确 reset 只清会话，不删除已创建档案；下一次是新操作', async () => {
    const test = scenario()
    await test.flow.upload(image(), 'receipt')
    const oldKey = test.creates()[0].key
    assert.equal(test.flow.reset(), true)
    assert.equal(test.flow.item.value, null)
    assert.equal(test.flow.attempted.value, false)
    assert.equal(test.store.items.length, 1)
    assert.equal((await test.flow.upload(image(), 'receipt')).ok, true)
    assert.notEqual(test.creates()[1].key, oldKey)
    assert.equal(test.store.items.length, 2)
  })
  console.log(`order import: ${passed} passed, 0 failed`)
} finally {
  globalThis.fetch = previousFetch
  if (previousMode === undefined) delete globalThis.__FORCE_DATA_MODE
  else globalThis.__FORCE_DATA_MODE = previousMode
}
