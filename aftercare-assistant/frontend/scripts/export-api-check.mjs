// 导入真实模块，只替换 fetch；检查任务归属、下载内容、文件名与取消边界。
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'
const jiti = createJiti(import.meta.url, { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } })
const api = await jiti.import('../src/services/api/exports.ts')
const http = await jiti.import('../src/services/http.ts')
const originalFetch = globalThis.fetch
let response, lastRequest
let calls = 0, passed = 0
const check = async (name, run) => { await run(); passed++; console.log(`✓ ${name}`) }
const rejects = (run, code = 'BAD_REQUEST') => assert.rejects(run, error => error.code === code)
const job = {
  id: 'export-1', itemId: 'item-1', itemRevision: 2, status: 'queued', error: null,
  createdAt: '2026-10-13T01:00:00Z', updatedAt: '2026-10-13T01:00:00Z', expiresAt: null,
}
const json = data => new Response(JSON.stringify({ data, requestId: 'check-1' }), { headers: { 'Content-Type': 'application/json' } })
const zipBytes = new Uint8Array([0x50, 0x4b, 0x05, 0x06, ...Array.from({ length: 18 }, () => 0)])
const zip = (disposition, contentType = 'application/zip', bytes = zipBytes) => new Response(bytes, {
  headers: { 'Content-Type': contentType, ...(disposition ? { 'Content-Disposition': disposition } : {}) },
})
globalThis.fetch = async (url, init) => {
  calls++; lastRequest = { url, ...init }
  return typeof response === 'function' ? response(url, init) : response
}
try {
  await check('正确的四种任务状态', () => {
    for (const status of ['queued', 'processing', 'succeeded', 'failed']) {
      assert.equal(api.validateExportJob({ ...job, status,
        error: status === 'failed' ? { code: 'EXPORT_ERROR', message: '生成失败' } : null,
        expiresAt: status === 'succeeded' ? '2026-10-14T01:00:00.000Z' : null }).status, status)
    }
  })
  for (const [name, patch] of [
    ['空 id', { id: ' ' }], ['超长 id', { id: 'x'.repeat(129) }], ['空 itemId', { itemId: '' }],
    ['不安全版本', { itemRevision: Number.MAX_SAFE_INTEGER + 1 }], ['无 error 字段', { error: undefined }],
    ['非失败任务带错误', { error: { code: 'X', message: 'err' } }], ['失败任务无错误', { status: 'failed' }],
    ['失败任务空错误', { status: 'failed', error: { code: '', message: ' ' } }],
    ['成功任务无到期时间', { status: 'succeeded' }], ['待处理任务带到期时间', { expiresAt: '2026-10-14T01:00:00Z' }],
    ['失败任务带到期时间', { status: 'failed', error: { code: 'X', message: 'err' }, expiresAt: '2026-10-14T01:00:00Z' }],
    ['非法创建时间', { createdAt: 'not-a-date' }], ['无效日历日期', { createdAt: '2026-02-30T01:00:00Z' }],
    ['缺少 UTC 时区', { updatedAt: '2026-10-13T01:00:00' }], ['非法到期时间', { status: 'succeeded', expiresAt: 'invalid' }],
  ]) await check(`拒绝${name}`, () => assert.throws(() => api.validateExportJob({ ...job, ...patch }), error => error.code === 'BAD_REQUEST'))
  await check('过期任务仍保留 succeeded，下载有效期单独判断', () => {
    assert.equal(api.validateExportJob({ ...job, status: 'succeeded', expiresAt: '2026-10-12T01:00:00Z' }).status, 'succeeded')
  })
  await check('创建请求白名单、凭证、幂等键和信号', async () => {
    response = json(job)
    const controller = new AbortController()
    await api.createExport('item-1', { expectedRevision: 2, format: 'zip', readonlyField: 'ignored' }, 'key-one', controller.signal)
    assert.equal(lastRequest.url, '/api/v1/items/item-1/exports')
    assert.deepEqual(JSON.parse(lastRequest.body), { expectedRevision: 2, format: 'zip' })
    assert.equal(lastRequest.headers['Idempotency-Key'], 'key-one')
    assert.equal(lastRequest.credentials, 'include')
    assert.ok(lastRequest.signal instanceof AbortSignal)
    assert.equal(lastRequest.signal.aborted, false)
  })
  for (const [name, itemId, request, key] of [
    ['空物品', '', { expectedRevision: 2, format: 'zip' }, 'k'],
    ['无效版本', 'item-1', { expectedRevision: 0, format: 'zip' }, 'k'],
    ['非 ZIP', 'item-1', { expectedRevision: 2, format: 'pdf' }, 'k'],
    ['无幂等键', 'item-1', { expectedRevision: 2, format: 'zip' }, ''],
  ]) await check(`无效创建不请求：${name}`, async () => {
    const before = calls
    await rejects(() => api.createExport(itemId, request, key), 'VALIDATION_ERROR')
    assert.equal(calls, before)
  })
  for (const patch of [{ itemId: 'other-item' }, { itemRevision: 3 }]) await check(`拒绝错误创建归属 ${JSON.stringify(patch)}`, async () => {
    response = json({ ...job, ...patch })
    await rejects(() => api.createExport('item-1', { expectedRevision: 2, format: 'zip' }, 'k'))
  })
  await check('查询返回其他任务被拒绝', async () => {
    response = json({ ...job, id: 'other-export' })
    await rejects(() => api.fetchExportJob('export-1'))
  })
  await check('空查询和下载 ID 不请求', async () => {
    const before = calls
    await rejects(() => api.fetchExportJob(''))
    await rejects(() => api.fetchExportDownload(''))
    assert.equal(calls, before)
  })
  await check('ZIP 成功、UTF-8 文件名优先、凭证/信号完整', async () => {
    response = zip(`attachment; filename="fallback.zip"; filename*=UTF-8''${encodeURIComponent('耳机资料.zip')}`, 'Application/Zip; charset=binary')
    const controller = new AbortController()
    const result = await api.fetchExportDownload('export-1', controller.signal)
    assert.equal(result.filename, '耳机资料.zip')
    assert.equal(result.blob.size, 22)
    assert.equal(lastRequest.credentials, 'include')
    assert.ok(lastRequest.signal instanceof AbortSignal)
    assert.equal(lastRequest.signal.aborted, false)
  })
  for (const [header, expected] of [
    ['attachment; filename="../report.zip"', 'report.zip'], ['attachment; filename="report.exe"', '售后有据-证据包.zip'],
    ['attachment; filename="CON.zip"', '售后有据-证据包.zip'], ['attachment; filename=".zip"', '售后有据-证据包.zip'],
    ['attachment; filename="ordinary.zip"; filename*=UTF-8\'\'%broken', 'ordinary.zip'],
    [`attachment; filename*=UTF-8''${encodeURIComponent('evil\u202e\u0000资料.zip')}`, 'evil资料.zip'], [null, '售后有据-证据包.zip'],
  ]) await check(`文件名净化 ${header ?? '(缺失)'}`, async () => {
    response = zip(header)
    assert.equal((await api.fetchExportDownload('export-1')).filename, expected)
  })
  for (const [contentType, body] of [
    ['application/json', '{"error":{"message":"oops"}}'], ['text/html', '<html>Login</html>'],
    ['application/octet-stream', zipBytes], ['application/zip', '<html>Login</html>'],
    ['application/zip', '{"error":{"message":"oops"}}'], ['application/zip', new Uint8Array()],
    ['application/zip', new Uint8Array([0x50, 0x4b])],
  ]) await check(`非 ZIP 不下载：${contentType} / ${String(body).slice(0, 25)}`, async () => {
    response = zip('attachment; filename="bad.zip"', contentType, body)
    await rejects(() => api.fetchExportContent('export-1'))
  })
  for (const [status, code] of [[401, 'UNAUTHENTICATED'], [404, 'NOT_FOUND'], [409, 'EXPORT_NOT_READY'], [410, 'EXPORT_EXPIRED'], [429, 'RATE_LIMITED']]) {
    await check(`保留 ${status} 下载错误`, async () => {
      response = new Response(JSON.stringify({ error: { code, message: '下载失败' }, requestId: 'bad' }), {
        status, headers: { 'content-type': 'application/json' },
      })
      await rejects(() => api.fetchExportContent('export-1'), code)
    })
  }
  await check('非 JSON 410 仍识别为过期', async () => {
    response = new Response('Gone', { status: 410, headers: { 'content-type': 'text/plain' } })
    await rejects(() => api.fetchExportContent('export-1'), 'EXPORT_EXPIRED')
  })
  await check('已取消不发网络', async () => {
    const controller = new AbortController()
    controller.abort()
    const before = calls
    await rejects(() => api.fetchExportContent('export-1', controller.signal), 'NETWORK_ERROR')
    assert.equal(calls, before)
  })
  await check('忽略取消的传输不返回过期 Blob', async () => {
    const controller = new AbortController()
    response = async () => { controller.abort(); return zip('attachment; filename="cancelled.zip"') }
    await rejects(() => api.fetchExportContent('export-1', controller.signal), 'NETWORK_ERROR')
  })
  await check('原图 httpDownload 保持兼容', async () => {
    response = new Response(new Uint8Array([1, 2, 3]), { headers: { 'content-type': 'image/png' } })
    const blob = await http.httpDownload('/items/item-1/files/f1/content')
    assert.equal(blob.type, 'image/png'); assert.equal(blob.size, 3)
  })
} finally { globalThis.fetch = originalFetch }
console.log(`\n导出 API 边界检查：${passed} passed, 0 failed`)
