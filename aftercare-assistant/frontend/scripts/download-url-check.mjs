// 使用真实下载工具，只替换 DOM/URL/时钟边界，不启动浏览器。
import assert from 'node:assert/strict'
import { createJiti } from 'jiti'
const jiti = createJiti(import.meta.url)
const { createBrowserDownload } = await jiti.import('../src/utils/browser-download.ts')
const saved = {
  document: globalThis.document, setTimeout: globalThis.setTimeout, clearTimeout: globalThis.clearTimeout,
  create: URL.createObjectURL, revoke: URL.revokeObjectURL,
}
const timers = new Map()
const revoked = []
const anchors = []
let index = 0
let timerId = 0
let throwOnClick = false
let checks = 0
const check = (fn) => { fn(); checks++ }
try {
  globalThis.setTimeout = callback => { const id = ++timerId; timers.set(id, callback); return id }
  globalThis.clearTimeout = id => timers.delete(id)
  URL.createObjectURL = () => `blob:check-${++index}`
  URL.revokeObjectURL = url => revoked.push(url)
  globalThis.document = {
    createElement: () => {
      const anchor = { href: '', download: '', removed: false, clicked: false,
        click() { if (throwOnClick) throw new Error('blocked'); this.clicked = true },
        remove() { this.removed = true },
      }
      anchors.push(anchor)
      return anchor
    },
    body: { appendChild() {} },
  }
  const download = createBrowserDownload()
  const blob = new Blob(['synthetic fixture'])
  download.start(blob, '合成材料.zip')
  check(() => assert.equal(anchors[0].download, '合成材料.zip'))
  check(() => assert(anchors[0].clicked && anchors[0].removed))
  check(() => assert.equal(revoked.length, 0))
  const firstTimer = timers.get(1)
  download.start(blob, '第二份.zip')
  firstTimer()
  check(() => assert.deepEqual(revoked, ['blob:check-1']))
  check(() => assert.equal(timers.size, 1))
  download.dispose()
  check(() => assert.deepEqual(revoked, ['blob:check-1', 'blob:check-2']))
  check(() => assert.equal(timers.size, 0))
  firstTimer()
  check(() => assert.equal(revoked.length, 2))
  throwOnClick = true
  check(() => assert.throws(() => download.start(blob, '失败.zip'), /blocked/))
  check(() => assert(anchors[2].removed && revoked.includes('blob:check-3') && timers.size === 0))
  console.log(`download URL: ${checks} passed, 0 failed`)
} finally {
  Object.assign(globalThis, { document: saved.document, setTimeout: saved.setTimeout, clearTimeout: saved.clearTimeout })
  URL.createObjectURL = saved.create
  URL.revokeObjectURL = saved.revoke
}
