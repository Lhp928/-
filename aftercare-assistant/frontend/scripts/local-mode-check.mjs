// R01 回归：真实 Pinia/store 拒绝本地模式下的服务端任务，且不发送 HTTP。
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'

const previousMode = globalThis.__FORCE_DATA_MODE
const previousEnvironmentMode = process.env.VITE_DATA_MODE
const previousFetch = globalThis.fetch
// jiti 将 import.meta.env 映射到 process.env；隔离 API 构建继承的模式。
delete globalThis.__FORCE_DATA_MODE
process.env.VITE_DATA_MODE = 'local'
const jiti = createJiti(import.meta.url, {
  alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) },
})
let pinia
let disposePinia
let checks = 0
let requests = 0

function check(label, run) {
  run()
  checks++
  console.log(`✓ ${label}`)
}

function extractionState(store) {
  return JSON.stringify({
    jobId: store.jobId, jobStatus: store.jobStatus, jobResult: store.jobResult,
    jobError: store.jobError, jobItemRevision: store.jobItemRevision,
    jobItemId: store.jobItemId, jobCreatedAt: store.jobCreatedAt,
    creating: store.creating, polling: store.polling, pollError: store.pollError,
    elapsedMs: store.elapsedMs, isLongWait: store.isLongWait, active: store.active,
  })
}

function exportState(store) {
  return JSON.stringify({
    jobId: store.jobId, jobStatus: store.jobStatus, jobError: store.jobError,
    jobItemRevision: store.jobItemRevision, jobItemId: store.jobItemId,
    jobCreatedAt: store.jobCreatedAt, jobExpiresAt: store.jobExpiresAt,
    creating: store.creating, polling: store.polling, pollError: store.pollError,
    downloading: store.downloading, downloadError: store.downloadError,
    operationRevision: store.operationRevision, elapsedMs: store.elapsedMs,
    isLongWait: store.isLongWait, active: store.active,
  })
}

async function rejectsLocally(label, store, state, operation) {
  const before = state(store)
  const result = await operation()
  check(label, () => {
    assert.equal(result.ok, false)
    assert.equal(result.error.code, 'BAD_REQUEST')
    assert.equal(result.error.status, 0)
    assert.match(result.error.message, /本地模式不支持/)
    assert.equal(state(store), before)
    assert.equal(requests, 0)
  })
}

try {
  const { isLocalMode, isApiMode } = await jiti.import('../src/config/data-mode.ts')
  check('独立脚本实际处于 local 模式', () => {
    assert.equal(isLocalMode(), true)
    assert.equal(isApiMode(), false)
  })
  const piniaModule = await jiti.import('pinia')
  disposePinia = piniaModule.disposePinia
  pinia = piniaModule.createPinia()
  piniaModule.setActivePinia(pinia)
  globalThis.fetch = async () => {
    requests++
    throw new Error('本地模式不能调用 HTTP')
  }
  const { useExtractionStore } = await jiti.import('../src/stores/extraction.ts')
  const { useExportStore } = await jiti.import('../src/stores/export.ts')
  const { useItemsStore } = await jiti.import('../src/stores/items.ts')
  const extraction = useExtractionStore()
  const exportStore = useExportStore()
  const itemsStore = useItemsStore()
  const beforeItems = JSON.stringify(itemsStore.items)
  const deleted = await itemsStore.deleteEvidence('item_1', 'file_1', 1, '12345678-1234-4234-8234-123456789abc')
  check('本地删除凭证明确拒绝，不请求 HTTP 或改变凭证/物品状态', () => {
    assert.equal(deleted.ok, false)
    assert.match(deleted.error.message, /本地模式不支持删除凭证/)
    assert.equal(JSON.stringify(itemsStore.items), beforeItems)
    assert.equal(itemsStore.deleting, false)
    assert.equal(requests, 0)
  })
  const deletedItem = await itemsStore.deleteItem('item_1', 1, '12345678-1234-4234-8234-123456789abc')
  check('本地删除整物品明确拒绝，不请求 HTTP 或改变列表', () => {
    assert.equal(deletedItem.ok, false)
    assert.match(deletedItem.error.message, /本地模式不支持删除物品/)
    assert.equal(JSON.stringify(itemsStore.items), beforeItems)
    assert.equal(itemsStore.deleting, false)
    assert.equal(requests, 0)
  })

  await rejectsLocally('本地提取创建拒绝且保留任务状态', extraction, extractionState,
    () => extraction.startExtraction('item_1', 1, ['file_1']))
  await rejectsLocally('本地重新提取拒绝且保留任务状态', extraction, extractionState,
    () => extraction.restartExtraction('item_1', 1, ['file_1']))
  await rejectsLocally('本地提取恢复拒绝且保留任务状态', extraction, extractionState,
    () => extraction.resumeJob('job_1', 'item_1'))
  await rejectsLocally('本地导出创建拒绝且保留任务状态', exportStore, exportState,
    () => exportStore.startExport('item_1', 1))
  await rejectsLocally('本地重新导出拒绝且保留任务状态', exportStore, exportState,
    () => exportStore.restartExport('item_1', 1))
  await rejectsLocally('本地导出恢复拒绝且保留任务状态', exportStore, exportState,
    () => exportStore.resumeJob('job_1', 'item_1'))
  await rejectsLocally('本地导出下载拒绝且保留任务状态', exportStore, exportState,
    () => exportStore.download())
  check('创建拒绝保留可见错误反馈', () => {
    assert.equal(extraction.createError?.code, 'BAD_REQUEST')
    assert.match(extraction.createError.message, /不支持提取识别/)
    assert.equal(exportStore.createError?.code, 'BAD_REQUEST')
    assert.match(exportStore.createError.message, /不支持导出/)
  })
} finally {
  if (pinia) disposePinia(pinia)
  globalThis.fetch = previousFetch
  if (previousMode === undefined) delete globalThis.__FORCE_DATA_MODE
  else globalThis.__FORCE_DATA_MODE = previousMode
  if (previousEnvironmentMode === undefined) delete process.env.VITE_DATA_MODE
  else process.env.VITE_DATA_MODE = previousEnvironmentMode
}

console.log(`local mode: ${checks} passed, 0 failed`)
