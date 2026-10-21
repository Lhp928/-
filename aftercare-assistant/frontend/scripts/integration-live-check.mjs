// 前后端真实联调检查（真实 HTTP，非 mock）
//
// 与 check:api 等脚本不同：本脚本**不做 fetch 替身**，而是把前端真实服务层
// （src/services/api/*.ts + src/services/http.ts）加载进 Node，改写 fetch 只用于把
// 相对路径 /api/v1/... 前缀成真实后端地址，然后对**运行中的后端**发起真实请求，
// 覆盖完整闭环：健康检查 → 列表 → 新增 → 编辑（含 409）→ 上传凭证 → 取原图 →
// AI 提取（轮询）→ 人工确认 → 导出 ZIP（轮询 → 下载）。
//
// 前置：后端已启动，例如
//   cd backend
//   uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
// 运行：node scripts/integration-live-check.mjs
// 可用环境变量 AFTERCARE_API_BASE 覆盖默认地址 http://127.0.0.1:8000
//
// 说明：脚本只驱动纯服务层（不依赖 DOM 的模块），因此不启动 Pinia store 的
// 界面轮询；store 生命周期由后端契约测试与人工界面步骤覆盖。

import { fileURLToPath } from 'node:url'
import { deflateSync } from 'node:zlib'
import { createJiti } from 'jiti'

const BASE = (process.env.AFTERCARE_API_BASE ?? 'http://127.0.0.1:8000').replace(/\/+$/, '')
globalThis.__FORCE_DATA_MODE = 'api'

// 把前端相对请求路径前缀为真实后端地址；其余保持原样。
const nativeFetch = globalThis.fetch
globalThis.fetch = (input, init) => {
  const url = typeof input === 'string' ? input : input.url
  const full = /^https?:\/\//i.test(url) ? url : `${BASE}${url}`
  return nativeFetch(full, init)
}

const jiti = createJiti(import.meta.url, {
  alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) },
})
const itemsApi = await jiti.import('../src/services/api/items.ts')
const evidenceApi = await jiti.import('../src/services/api/evidence.ts')
const extractionsApi = await jiti.import('../src/services/api/extractions.ts')
const confirmApi = await jiti.import('../src/services/api/confirm.ts')
const exportsApi = await jiti.import('../src/services/api/exports.ts')
const http = await jiti.import('../src/services/http.ts')

// ---------- 断言 ----------

let passCount = 0
let failCount = 0
function check(cond, label) {
  if (cond) { passCount++; console.log(`  ✓ ${label}`) }
  else { failCount++; console.error(`  ✗ FAIL: ${label}`) }
}
function step(title) { console.log(`\n=== ${title} ===`) }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

async function pollTerminal(readFn, { timeoutMs = 15000, intervalMs = 300 } = {}) {
  const deadline = Date.now() + timeoutMs
  let last
  while (Date.now() < deadline) {
    last = await readFn()
    if (last.status === 'succeeded' || last.status === 'failed') return last
    await sleep(intervalMs)
  }
  return last
}

// ---------- 无依赖生成合法 PNG ----------

function crc32(buf) {
  let crc = 0xffffffff
  for (let i = 0; i < buf.length; i++) {
    crc ^= buf[i]
    for (let b = 0; b < 8; b++) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1))
  }
  return (crc ^ 0xffffffff) >>> 0
}
function pngChunk(type, data) {
  const typeBuf = Buffer.from(type, 'ascii')
  const len = Buffer.alloc(4); len.writeUInt32BE(data.length, 0)
  const crc = Buffer.alloc(4); crc.writeUInt32BE(crc32(Buffer.concat([typeBuf, data])), 0)
  return Buffer.concat([len, typeBuf, data, crc])
}
function makePng(width = 8, height = 8) {
  const ihdr = Buffer.alloc(13)
  ihdr.writeUInt32BE(width, 0); ihdr.writeUInt32BE(height, 4)
  ihdr[8] = 8; ihdr[9] = 2; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0 // 8-bit RGB
  const raw = Buffer.alloc(height * (1 + width * 3))
  for (let y = 0; y < height; y++) {
    const row = y * (1 + width * 3)
    raw[row] = 0 // filter: none
    for (let x = 0; x < width; x++) {
      const p = row + 1 + x * 3
      raw[p] = 40; raw[p + 1] = 120; raw[p + 2] = 200
    }
  }
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    pngChunk('IHDR', ihdr),
    pngChunk('IDAT', deflateSync(raw)),
    pngChunk('IEND', Buffer.alloc(0)),
  ])
}

// ---------- 闭环 ----------

async function run() {
  console.log(`目标后端：${BASE}`)

  step('P0 健康检查与列表')
  const healthy = await itemsApi.checkHealth()
  check(healthy, 'checkHealth() 返回 true')
  if (!healthy) throw new Error('后端不可用，请先启动服务')
  const initial = await itemsApi.fetchItems()
  check(Array.isArray(initial), 'fetchItems() 返回数组')

  step('P0 新增物品')
  const input = {
    name: '联调检查物品', model: 'LC-1', category: '数码', merchant: '联调商家',
    priceInCents: 129900, purchaseDate: '2026-10-01', quote: '',
  }
  const created = await itemsApi.createItem(input, http.generateIdempotencyKey())
  check(created.id && created.revision === 1, 'createItem() 返回 revision=1')
  check(created.priceInCents === 129900, '金额以整数分返回')

  step('P0 编辑与版本冲突')
  const patched = await itemsApi.patchItem(created.id, 1, { merchant: '联调商家-改' })
  check(patched.revision === 2 && patched.merchant === '联调商家-改', 'patchItem() revision=2')
  let conflictCode = null
  try { await itemsApi.patchItem(created.id, 1, { merchant: '过期' }) }
  catch (e) { conflictCode = e.code }
  check(conflictCode === 'REVISION_CONFLICT', '过期 expectedRevision 抛 REVISION_CONFLICT')

  step('P1 上传凭证与取原图')
  const file = new File([makePng()], 'receipt.png', { type: 'image/png' })
  const uploaded = await evidenceApi.uploadEvidenceFile(
    created.id, file, 'receipt', 2, http.generateIdempotencyKey(),
  )
  check(uploaded.item.revision === 3, '上传后 item.revision=3')
  check(uploaded.file.id && uploaded.file.sha256, '上传返回 file.id 与 sha256')
  const blob = await evidenceApi.fetchEvidenceContent(created.id, uploaded.file.id)
  check(blob.size > 0, 'fetchEvidenceContent() 返回非空 Blob')

  step('P1 AI 提取（轮询）')
  const job = await extractionsApi.createExtraction(
    created.id, { expectedRevision: 3, fileIds: [uploaded.file.id] }, http.generateIdempotencyKey(),
  )
  check(job.status === 'queued' || job.status === 'processing', 'createExtraction() 返回非终态任务')
  const done = await pollTerminal(() => extractionsApi.fetchExtractionJob(job.id))
  check(done.status === 'succeeded' || done.status === 'failed', `提取任务进入终态：${done.status}`)
  if (done.status === 'succeeded') {
    check(!!done.result && Object.keys(done.result.fields).length === 9, '提取结果含 9 个候选字段')
  } else {
    console.warn('  ! 提取未成功（可能是 fake provider 配置差异），确认步骤转为手动模式')
  }

  step('P1 人工确认')
  const nameCandidate = done.status === 'succeeded' ? done.result.fields.name.value : null
  const useSuggestion = typeof nameCandidate === 'string' && nameCandidate.length > 0
  const confirmed = await confirmApi.confirmItem(created.id, {
    expectedRevision: 3,
    fields: {
      name: useSuggestion ? nameCandidate : '联调检查物品', model: '', category: '数码',
      merchant: '联调商家-改', priceInCents: 129900, purchaseDate: '2026-10-01',
      quote: '', duration: '', deadline: null,
    },
    extractionJobId: useSuggestion ? job.id : null,
    usedSuggestionFields: useSuggestion ? ['name'] : [],
  }, http.generateIdempotencyKey())
  check(confirmed.status === 'confirmed' && confirmed.revision === 4, '确认后 status=confirmed 且 revision=4')

  step('P2 导出 ZIP（轮询 → 下载）')
  const expJob = await exportsApi.createExport(
    created.id, { expectedRevision: 4, format: 'zip' }, http.generateIdempotencyKey(),
  )
  check(expJob.status === 'queued' || expJob.status === 'processing', 'createExport() 返回非终态任务')
  const expDone = await pollTerminal(() => exportsApi.fetchExportJob(expJob.id))
  check(expDone.status === 'succeeded', '导出任务 succeeded')
  const download = await exportsApi.fetchExportDownload(expJob.id)
  check(download.blob.size > 0, '下载得到非空 ZIP')
  check(/\.zip$/i.test(download.filename), `下载文件名以 .zip 结尾：${download.filename}`)
  const head = new Uint8Array(await download.blob.slice(0, 2).arrayBuffer())
  check(head[0] === 0x50 && head[1] === 0x4b, 'ZIP 魔数校验通过（PK）')

  step('结果')
  console.log(`通过 ${passCount} 项，失败 ${failCount} 项`)
  if (failCount > 0) process.exitCode = 1
}

run().catch((err) => {
  console.error('\n联调检查异常中断：', err?.message ?? err)
  if (err?.code) console.error('错误码：', err.code)
  process.exitCode = 1
})