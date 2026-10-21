// Real HTTP and settings modules; synthetic fetch only, with storage forbidden.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'

const jiti = createJiti(import.meta.url, { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } })
const saved = {
  fetch: globalThis.fetch,
  localStorage: Object.getOwnPropertyDescriptor(globalThis, 'localStorage'),
  sessionStorage: Object.getOwnPropertyDescriptor(globalThis, 'sessionStorage'),
  log: console.log, info: console.info, warn: console.warn, error: console.error, debug: console.debug,
}
const key = 'synthetic-ocr-settings-key-not-a-real-secret'
const calls = []
const logs = []
let storageAccesses = 0
let checks = 0
let respond = () => success({ configured: false })

function success(data) {
  return new Response(JSON.stringify({ data, requestId: 'synthetic-ocr-settings-request' }), {
    headers: { 'content-type': 'application/json' },
  })
}

function failure(status, code) {
  return new Response(JSON.stringify({ error: { code, message: '合成设置错误' }, requestId: 'synthetic-settings-error' }), {
    status, headers: { 'content-type': 'application/json' },
  })
}

async function check(label, run) {
  await run()
  checks++
  saved.log(`✓ ${label}`)
}

function restoreProperty(name, descriptor) {
  if (descriptor) Object.defineProperty(globalThis, name, descriptor)
  else delete globalThis[name]
}

try {
  for (const name of ['localStorage', 'sessionStorage']) {
    Object.defineProperty(globalThis, name, { configurable: true, get() {
      storageAccesses++
      throw new Error('settings services must not access browser storage')
    } })
  }
  for (const name of ['log', 'info', 'warn', 'error', 'debug']) {
    console[name] = (...values) => { logs.push(values.map(String).join(' ')) }
  }
  globalThis.fetch = async (url, init) => {
    const call = { url: String(url), ...init }
    calls.push(call)
    return respond(call)
  }
  const settings = await jiti.import('../src/services/api/ocr-settings.ts')
  const http = await jiti.import('../src/services/http.ts')
  const actions = [
    ['GET', () => settings.fetchOcrKeyStatus()],
    ['PUT', () => settings.saveOcrKey(key)],
    ['DELETE', () => settings.deleteOcrKey()],
  ]

  for (const configured of [false, true]) {
    await check(`GET 返回布尔状态 ${configured}`, async () => {
      respond = () => success({ configured })
      assert.deepEqual(await settings.fetchOcrKeyStatus(), { configured })
      const call = calls.at(-1)
      assert.equal(call.url, '/api/v1/settings/ocr-key')
      assert.equal(call.method, 'GET')
      assert.equal(call.credentials, 'include')
      assert.equal(call.body, undefined)
    })
  }

  await check('PUT 发送修剪后的 Key、JSON 与会话凭据，仅返回状态', async () => {
    respond = () => success({ configured: true, ignoredRemoteValue: key })
    assert.deepEqual(await settings.saveOcrKey(` \ufeff${key}\ufeff\t`), { configured: true })
    const call = calls.at(-1)
    assert.equal(call.url, '/api/v1/settings/ocr-key')
    assert.equal(call.method, 'PUT')
    assert.equal(call.credentials, 'include')
    assert.equal(call.headers['Content-Type'], 'application/json')
    assert.deepEqual(JSON.parse(call.body), { apiKey: key })
    assert.equal(call.headers.Authorization, undefined)
    assert.ok(call.signal instanceof AbortSignal)
  })

  await check('DELETE 使用同一请求封装且没有 Key 或 body', async () => {
    respond = () => success({ configured: false })
    assert.deepEqual(await settings.deleteOcrKey(), { configured: false })
    const call = calls.at(-1)
    assert.equal(call.url, '/api/v1/settings/ocr-key')
    assert.equal(call.method, 'DELETE')
    assert.equal(call.credentials, 'include')
    assert.equal(call.body, undefined)
    assert.equal(call.headers['Content-Type'], undefined)
  })

  for (const value of ['12345678', 'a'.repeat(512)]) {
    await check(`Key 长度边界 ${value.length} 可提交`, async () => {
      respond = () => success({ configured: true })
      assert.deepEqual(await settings.saveOcrKey(value), { configured: true })
      assert.equal(JSON.parse(calls.at(-1).body).apiKey, value)
      assert.ok(new TextEncoder().encode(calls.at(-1).body).length <= 2048)
    })
  }
  const invalidKeys = ['', '1234567', 'a'.repeat(513), 'only space in key', '中文密钥足够长',
    'valid\r\nheader', 'valid\u007fkey', 'valid\u0000key', null]
  for (const [index, value] of invalidKeys.entries()) {
    await check(`非法 Key ${index + 1} 在发请求前拒绝且不回显`, async () => {
      const before = calls.length
      await assert.rejects(settings.saveOcrKey(value), error => {
        assert.equal(error.code, 'VALIDATION_ERROR')
        assert.equal(error.status, 422)
        assert.ok(!JSON.stringify(error).includes(key))
        return true
      })
      assert.equal(calls.length, before)
    })
  }

  for (const [method, run] of actions) {
    for (const [index, data] of [null, [], {}, { configured: 'false' }, { configured: 0 }, true].entries()) {
      await check(`${method} 非法状态结构 ${index + 1} 不能伪成功`, async () => {
        respond = () => success(data)
        await assert.rejects(run(), error => error.code === 'BAD_REQUEST' && error.status === 200)
      })
    }
  }
  await check('保存响应 configured=false 明确失败', async () => {
    respond = () => success({ configured: false })
    await assert.rejects(settings.saveOcrKey(key), error => error.code === 'BAD_REQUEST')
  })
  await check('删除响应 configured=true 明确失败', async () => {
    respond = () => success({ configured: true })
    await assert.rejects(settings.deleteOcrKey(), error => error.code === 'BAD_REQUEST')
  })

  for (const [method, run] of actions) {
    for (const [status, code] of [[403, 'FORBIDDEN'], [409, 'KEY_MANAGED_EXTERNALLY'],
      [409, 'KEY_STORAGE_UNAVAILABLE'], [500, 'INTERNAL_ERROR']]) {
      await check(`${method} ${status}/${code} 保留错误而不伪成功`, async () => {
        respond = () => failure(status, code)
        await assert.rejects(run(), error => {
          assert.equal(error.code, code)
          assert.equal(error.status, status)
          assert.equal(error.requestId, 'synthetic-settings-error')
          return true
        })
      })
    }
    await check(`${method} 网络失败只发一次请求、不回退`, async () => {
      respond = () => { throw new TypeError('synthetic network failure') }
      const before = calls.length
      await assert.rejects(run(), error => {
        assert.equal(error.code, 'NETWORK_ERROR')
        assert.equal(error.status, 0)
        if (method !== 'GET') assert.match(error.message, /服务端处理结果尚未确认/)
        return true
      })
      assert.equal(calls.length, before + 1)
    })
  }

  await check('403 缺少结构化 code 仍识别为 FORBIDDEN', async () => {
    respond = () => new Response('{}', { status: 403, headers: { 'content-type': 'application/json' } })
    await assert.rejects(settings.fetchOcrKeyStatus(), error => error.code === 'FORBIDDEN' && error.status === 403)
  })
  await check('旧的 409 版本冲突仍保留原 code', async () => {
    respond = () => failure(409, 'REVISION_CONFLICT')
    await assert.rejects(http.httpPut('/existing-item', {}), error => error.code === 'REVISION_CONFLICT')
  })
  for (const method of ['PUT', 'DELETE']) {
    await check(`${method} 复用 timeout、abort、未知写入提示且不重试`, async () => {
      respond = () => new Promise(() => {})
      const before = calls.length
      const opts = { timeoutMs: 5, headers: { 'X-Synthetic': 'settings' } }
      const pending = method === 'PUT' ? http.httpPut('/settings-timeout', { apiKey: key }, opts)
        : http.httpDelete('/settings-timeout', opts)
      await assert.rejects(pending, error => error.code === 'NETWORK_ERROR' && /等待超时/.test(error.message) &&
        /服务端处理结果尚未确认/.test(error.message))
      assert.equal(calls.length, before + 1)
      assert.equal(calls.at(-1).signal.aborted, true)
      assert.equal(calls.at(-1).headers['X-Synthetic'], 'settings')
      assert.equal(calls.at(-1).credentials, 'include')
    })
  }
  await check('全程不读写浏览器存储、不记录 Key', () => {
    assert.equal(storageAccesses, 0)
    assert.ok(!logs.join('\n').includes(key))
    assert.equal(logs.length, 0)
  })
  saved.log(`OCR settings checks: ${checks} passed, 0 failed`)
} finally {
  globalThis.fetch = saved.fetch
  restoreProperty('localStorage', saved.localStorage)
  restoreProperty('sessionStorage', saved.sessionStorage)
  for (const name of ['log', 'info', 'warn', 'error', 'debug']) console[name] = saved[name]
}
