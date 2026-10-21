// 存储与 store 业务检查：通过 jiti 加载项目真实模块
// 在 frontend 目录运行：npm run check:storage

import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'

const jiti = createJiti(import.meta.url, {
  alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) },
})

// 加载真实模块
const { createPinia, setActivePinia } = await jiti.import('pinia')
const storage = await jiti.import('../src/storage/items-storage.ts')
const { STORAGE_KEY } = await jiti.import('../src/storage/storage-keys.ts')
const { useItemsStore } = await jiti.import('../src/stores/items.ts')

let passCount = 0
let failCount = 0

function assert(condition, label) {
  if (condition) {
    passCount++
  } else {
    failCount++
    console.error(`  ✗ FAIL: ${label}`)
  }
}

// ---------- 内存 localStorage 替身 ----------

function createMemoryStorage() {
  const store = new Map()
  let throwOnSet = false
  return {
    getItem: (key) => store.get(key) ?? null,
    setItem: (key, value) => {
      if (throwOnSet) throw new Error('模拟写入异常')
      store.set(key, value)
    },
    removeItem: (key) => store.delete(key),
    clear: () => store.clear(),
    raw: () => new Map(store),
    failWritesOn: () => { throwOnSet = true },
    failWritesOff: () => { throwOnSet = false },
  }
}

function installStorage(mem) {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: mem })
  return () => {
    if (original) Object.defineProperty(globalThis, 'localStorage', original)
    else delete globalThis.localStorage
  }
}

function freshStore() {
  setActivePinia(createPinia())
  return useItemsStore()
}

async function main() {
  console.log('=== 存储与 store 业务检查（真实模块） ===\n')

  // ---------- 1. 首次写入失败 → 恢复 → 重试成功 ----------
  console.group('1. 首次写入失败后重试成功')
  {
    const mem = createMemoryStorage()
    const restore = installStorage(mem)

    const store = freshStore()
    mem.failWritesOn()
    await store.initialize()
    assert(store.status === 'error', '首次写入失败进入 error')

    mem.failWritesOff()
    await store.reload()
    assert(store.status === 'ready', '重试后进入 ready')
    assert(store.items.length === 4, '重试后样本数量为 4')
    assert(mem.raw().has(STORAGE_KEY), '样本已写入存储')
    restore()
  }
  console.groupEnd()

  // ---------- 2. 损坏数据读取失败，原始内容不变 ----------
  console.group('2. 损坏数据读取失败')
  {
    const mem = createMemoryStorage()
    const restore = installStorage(mem)
    const badRaw = 'not valid json'
    mem.setItem(STORAGE_KEY, badRaw)

    const result = storage.readStorage()
    assert(result.ok === false, '读取失败')
    assert(result.error.code === 'PARSE_ERROR', '错误码 PARSE_ERROR')
    assert(mem.raw().get(STORAGE_KEY) === badRaw, '原始内容未改变')
    restore()
  }
  console.groupEnd()

  // ---------- 3. 新增写入失败，Pinia 列表和计数不变 ----------
  console.group('3. 新增写入失败列表计数不变')
  {
    const mem = createMemoryStorage()
    const restore = installStorage(mem)

    const store = freshStore()
    await store.initialize()
    const beforeCount = store.counts.all

    mem.failWritesOn()
    const result = await store.add({
      name: '测试物品',
      model: '',
      category: '数码',
      merchant: '',
      priceInCents: 10000,
      purchaseDate: '2026-10-01',
      quote: '',
    })
    assert(result.ok === false, '新增返回失败')
    assert(store.counts.all === beforeCount, '计数不变')
    assert(store.items.length === beforeCount, '列表长度不变')
    restore()
  }
  console.groupEnd()

  // ---------- 4. 并发新增第二次被拒绝，之后重试成功 ----------
  console.group('4. 并发新增第二次拒绝，重试成功')
  {
    const mem = createMemoryStorage()
    const restore = installStorage(mem)

    const store = freshStore()
    await store.initialize()
    const beforeCount = store.counts.all

    const input1 = {
      name: '第一条',
      model: '',
      category: '数码',
      merchant: '',
      priceInCents: 10000,
      purchaseDate: '2026-10-01',
      quote: '',
    }
    const input2 = {
      name: '第二条',
      model: '',
      category: '数码',
      merchant: '',
      priceInCents: 20000,
      purchaseDate: '2026-10-02',
      quote: '',
    }

    // 不 await 第一个，使 saving 保持 true，立即发起第二个
    const firstPromise = store.add(input1)
    const secondResult = await store.add(input2)
    assert(secondResult.ok === false, '第二次被拒绝')
    assert(secondResult.error.code === 'WRITE_ERROR', '返回忙碌错误')

    const firstResult = await firstPromise
    assert(firstResult.ok === true, '第一次成功保存')

    // 稍后重试第二次
    const retryResult = await store.add(input2)
    assert(retryResult.ok === true, '重试第二次成功')
    assert(store.counts.all === beforeCount + 2, '最终两条都保留')
    restore()
  }
  console.groupEnd()

  // ---------- 5. 更新成功且记录总数不变 ----------
  console.group('5. 更新成功且记录总数不变')
  {
    const mem = createMemoryStorage()
    const restore = installStorage(mem)

    const store = freshStore()
    await store.initialize()
    const beforeCount = store.counts.all
    const targetId = store.items[0].id

    const result = await store.update(targetId, { merchant: '新商家名称' })
    assert(result.ok === true, '更新返回成功')
    assert(result.changed === true, '标记为有变化')
    assert(store.counts.all === beforeCount, '记录总数不变')
    const updated = store.getItemById(targetId)
    assert(updated.merchant === '新商家名称', '商家已更新')
    assert(updated.status === 'pending', '状态设为 pending')
    restore()
  }
  console.groupEnd()

  // ---------- 6. 写入失败时原物品和事件不变 ----------
  console.group('6. 写入失败时原物品和事件不变')
  {
    const mem = createMemoryStorage()
    const restore = installStorage(mem)

    const store = freshStore()
    await store.initialize()
    const targetId = store.items[0].id
    const original = store.getItemById(targetId)
    const originalMerchant = original.merchant
    const originalEvents = original.events.length

    mem.failWritesOn()
    const result = await store.update(targetId, { merchant: '失败更新' })
    assert(result.ok === false, '更新返回失败')
    const after = store.getItemById(targetId)
    assert(after.merchant === originalMerchant, '商家未改变')
    assert(after.events.length === originalEvents, '事件未增加')
    restore()
  }
  console.groupEnd()

  // ---------- 7. 无变化时不写入、不增加事件 ----------
  console.group('7. 无变化时不写入不增加事件')
  {
    const mem = createMemoryStorage()
    const restore = installStorage(mem)

    const store = freshStore()
    await store.initialize()
    const targetId = store.items[0].id
    const originalEvents = store.getItemById(targetId).events.length

    const result = await store.update(targetId, {})
    assert(result.ok === true, '返回成功')
    assert(result.changed === false, '标记为无变化')
    assert(store.getItemById(targetId).events.length === originalEvents, '事件未增加')
    restore()
  }
  console.groupEnd()

  // ---------- 8. 不存在的 id / 非法 changes 被拒绝 ----------
  console.group('8. 不存在的 id / 非法 changes 被拒绝')
  {
    const mem = createMemoryStorage()
    const restore = installStorage(mem)

    const store = freshStore()
    await store.initialize()

    const notFoundResult = await store.update('nonexistent-id', { merchant: 'test' })
    assert(notFoundResult.ok === false, '不存在的 id 被拒绝')
    assert(notFoundResult.error.code === 'NOT_FOUND', '错误码 NOT_FOUND')

    const badCategoryResult = await store.update(store.items[0].id, { category: '非法分类' })
    assert(badCategoryResult.ok === false, '非法分类被拒绝')
    assert(badCategoryResult.error.code === 'VALIDATION_ERROR', '错误码 VALIDATION_ERROR')
    restore()
  }
  console.groupEnd()

  // ---------- 9. 编辑保留凭证、来源及既有事件 ----------
  console.group('9. 编辑保留凭证来源及既有事件')
  {
    const mem = createMemoryStorage()
    const restore = installStorage(mem)

    const store = freshStore()
    await store.initialize()
    const target = store.items.find((i) => i.files.length > 0)
    const targetId = target.id
    const originalFiles = target.files.length
    const originalSource = target.source
    const originalEvents = target.events.length

    const result = await store.update(targetId, { name: '更新后的名称' })
    assert(result.ok === true, '更新成功')
    const updated = store.getItemById(targetId)
    assert(updated.files.length === originalFiles, '凭证数量不变')
    assert(updated.source === originalSource, '来源不变')
    assert(updated.events.length === originalEvents + 1, '事件增加一条')
    assert(updated.events[updated.events.length - 1].title === '修改档案', '新事件为修改档案')
    restore()
  }
  console.groupEnd()

  // ---------- 10. 旧分类保持不变，金额 null/0 正确 ----------
  console.group('10. 旧分类保持不变，金额 null/0 正确')
  {
    const mem = createMemoryStorage()
    const restore = installStorage(mem)

    const store = freshStore()
    await store.initialize()
    const target = store.items[0]
    const targetId = target.id
    const originalCategory = target.category

    const result = await store.update(targetId, { merchant: '只改商家' })
    assert(result.ok === true, '更新成功')
    assert(store.getItemById(targetId).category === originalCategory, '旧分类保持不变')

    const nullPriceResult = await store.update(targetId, { priceInCents: null })
    assert(nullPriceResult.ok === true, '金额 null 更新成功')
    assert(store.getItemById(targetId).priceInCents === null, '金额为 null')

    const zeroPriceResult = await store.update(targetId, { priceInCents: 0 })
    assert(zeroPriceResult.ok === true, '金额 0 更新成功')
    assert(store.getItemById(targetId).priceInCents === 0, '金额为 0')
    restore()
  }
  console.groupEnd()

  // ---------- 11. 新增与编辑共用并发保护 ----------
  console.group('11. 新增与编辑共用并发保护')
  {
    const mem = createMemoryStorage()
    const restore = installStorage(mem)

    const store = freshStore()
    await store.initialize()
    const targetId = store.items[0].id

    const addPromise = store.add({
      name: '并发测试',
      model: '',
      category: '数码',
      merchant: '',
      priceInCents: 10000,
      purchaseDate: '2026-10-01',
      quote: '',
    })
    const updateResult = await store.update(targetId, { merchant: '并发编辑' })
    assert(updateResult.ok === false, '编辑被拒绝')
    assert(updateResult.error.code === 'WRITE_ERROR', '返回忙碌错误')

    await addPromise
    const retryResult = await store.update(targetId, { merchant: '重试编辑' })
    assert(retryResult.ok === true, '重试编辑成功')
    restore()
  }
  console.groupEnd()

  console.group('12. 相同值不写入，非法更新不产生事件')
  {
    const mem = createMemoryStorage()
    const restore = installStorage(mem)
    try {
      const store = freshStore()
      await store.initialize()
      const target = store.items.find(i => i.status === 'confirmed')
      const before = JSON.stringify(store.items)
      const raw = mem.getItem(STORAGE_KEY)
      mem.failWritesOn()
      const unchanged = await store.update(target.id, { name: target.name })
      assert(unchanged.ok && !unchanged.changed, '相同字段值不尝试写入')
      const legacy = await store.update(target.id, { category: target.category })
      assert(legacy.ok && !legacy.changed, '显式保留旧分类不写入')
      mem.failWritesOff()
      for (const changes of [{ status: 'confirmed' }, { id: 'other' }, { name: null }, { purchaseDate: 123 }, { priceInCents: undefined }, null, []]) {
        let result
        try { result = await store.update(target.id, changes) } catch { result = null }
        assert(result?.ok === false && result.error.code === 'VALIDATION_ERROR', '非法结构/字段返回校验错误而不抛异常')
        assert(JSON.stringify(store.items) === before && mem.getItem(STORAGE_KEY) === raw, '拒绝后状态、事件和持久化不变')
      }
      assert(store.saving === false, '非法请求后释放保存锁')
    } finally { restore() }
  }
  console.groupEnd()

  console.log(`\n${passCount} passed, ${failCount} failed`)
  process.exit(failCount > 0 ? 1 : 0)
}

main().catch((e) => {
  console.error('测试运行异常:', e)
  process.exit(1)
})
