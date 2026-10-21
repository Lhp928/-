// 物品 Pinia store：已保存物品的唯一响应式数据源
//
// 初始化：启动时调用 initialize，读取 storage 或写入样本（local）/ 请求后端（api）。
// 新增：调用 add，先校验 → 写 storage / 请求 API 成功 → 更新状态。
// 不依赖 $subscribe / watch / debounce 自动持久化。
//
// local 模式：localStorage 持久化，首次写入样本。
// api 模式：后端为准，不读写 localStorage，不自动初始化样本，失败不回退本地。
//
// 幂等：调用方管理 Idempotency-Key 和请求快照（含 expectedRevision）。
// store 不自行生成 key，确保重试复用同一 key 和 payload。

import { computed, onScopeDispose, ref } from 'vue'
import { defineStore } from 'pinia'
import type { Item } from '@/types/item'
import type { EvidenceKind } from '@/types/item'
import type { NewItemInput, ItemChanges } from '@/types/item-form'
import type { StorageError } from '@/types/storage'
import type { ApiError } from '@/types/api'
import type { ValidationError, NotFoundError } from '@/services/items'
import { initializeItems, saveNewItem, updateItem } from '@/services/items'
import { isApiMode } from '@/config/data-mode'
import type { ConfirmRequest } from '@/types/extraction'
import { checkHealth, fetchItems, createItem, patchItem, fetchItem, deleteItem as deleteItemApi } from '@/services/api/items'
import { uploadEvidenceFile, fetchEvidenceContent, deleteEvidenceFile } from '@/services/api/evidence'
import { confirmItem as confirmItemApi } from '@/services/api/confirm'

export type InitStatus = 'idle' | 'loading' | 'ready' | 'error'

export type StoreError = StorageError | ValidationError | NotFoundError | ApiError

/** 422 字段映射：API 字段名 → 表单字段名 */
export function mapFieldErrors(fieldErrors?: Record<string, string>): Record<string, string> {
  if (!fieldErrors) return {}
  const errors: Record<string, string> = {}
  for (const [key, value] of Object.entries(fieldErrors)) {
    // 核对请求嵌套在 fields 中，编辑请求嵌套在 changes 中。
    // 同时兼容后端已去掉前缀的字段名。
    const field = key.replace(/^(?:fields|changes)\./, '')
    if (field === 'priceInCents') errors.price = value
    else if (field === 'purchaseDate') errors.date = value
    else errors[field] = value
  }
  return errors
}

/** 保留原始 ApiError 的 code/status/requestId/details/retryAfter */
function apiErrorToStoreError(apiError: ApiError): StoreError {
  if (apiError.code === 'VALIDATION_ERROR') {
    return { ...apiError, errors: mapFieldErrors(apiError.fieldErrors) }
  }
  return apiError
}

export const useItemsStore = defineStore('items', () => {
  const items = ref<Item[]>([])
  const status = ref<InitStatus>('idle')
  const error = ref<StorageError | ApiError | null>(null)
  const saving = ref<boolean>(false)
  const uploading = ref<boolean>(false)
  const confirming = ref<boolean>(false)
  const deleting = ref<boolean>(false)

  const detailItemId = ref<string | null>(null)
  let detailSequence = 0
  let detailController: AbortController | null = null
  let listSequence = 0
  let changeClock = 0
  const changedAt = new Map<string, number>()
  const deletedItemIds = new Set<string>()
  const detailLoading = ref<boolean>(false)
  const detailError = ref<StoreError | null>(null)

  /** 全部物品（购买日期降序，null 置底，相同日期稳定） */
  const sortedItems = computed<Item[]>(() => {
    const sorted = [...items.value].sort((a, b) => {
      if (a.purchaseDate === null && b.purchaseDate === null) return 0
      if (a.purchaseDate === null) return 1
      if (b.purchaseDate === null) return -1
      return b.purchaseDate.localeCompare(a.purchaseDate)
    })
    return sorted
  })

  const counts = computed(() => ({
    all: items.value.length,
    pending: items.value.filter((i) => i.status === 'pending').length,
    confirmed: items.value.filter((i) => i.status === 'confirmed').length,
  }))

  /** 按 id 查询 */
  function getItemById(id: string): Item | undefined {
    return items.value.find((item) => item.id === id)
  }

  /** 按 ID 更新或追加：幂等重放返回已有物品时不重复追加 */
  function upsertItem(item: Item): void {
    // 已明确删除的 ID 不由晚到读取或旧写入重放恢复。
    if (deletedItemIds.has(item.id)) return
    const index = items.value.findIndex((i) => i.id === item.id)
    const existing = items.value[index]
    if (existing?.revision && item.revision && existing.revision > item.revision) return
    changedAt.set(item.id, ++changeClock)
    if (index !== -1) {
      const nextItems = [...items.value]
      nextItems[index] = item
      items.value = nextItems
    } else {
      items.value = [...items.value, item]
    }
  }

  /** 初始化：local 首次写入样本 / 读取已有数据；api 先 health 再请求列表 */
  async function initialize(): Promise<void> {
    const sequence = ++listSequence
    const startedAt = changeClock
    status.value = 'loading'
    error.value = null

    if (isApiMode()) {
      const healthy = await checkHealth()
      if (sequence !== listSequence) return
      if (!healthy) {
        error.value = { code: 'NETWORK_ERROR', message: '无法连接服务端，请确认后端已启动', status: 0 }
        status.value = 'error'
        return
      }
      try {
        const apiItems = await fetchItems()
        if (sequence !== listSequence) return
        // 列表发出以后完成的详情/写入/删除结果优先。
        const merged = new Map(apiItems.filter(item => !deletedItemIds.has(item.id)).map(item => [item.id, item]))
        for (const [id, clock] of changedAt) {
          if (clock <= startedAt) continue
          const current = getItemById(id)
          if (current) merged.set(id, current)
          else merged.delete(id)
        }
        for (const current of items.value) {
          const incoming = merged.get(current.id)
          if (incoming && (current.revision ?? 0) > (incoming.revision ?? 0)) merged.set(current.id, current)
        }
        items.value = [...merged.values()]
        status.value = 'ready'
      } catch (err) {
        if (sequence !== listSequence) return
        error.value = err as ApiError
        status.value = 'error'
      }
      return
    }

    const result = await initializeItems()
    if (result.ok) {
      items.value = result.items
      status.value = 'ready'
    } else {
      error.value = result.error
      status.value = 'error'
    }
  }

  /** 重试读取（刷新/修复后） */
  async function reload(): Promise<void> {
    await initialize()
  }

  /** 新增物品：调用方传入 idempotencyKey，重试复用同一 key */
  async function add(
    input: NewItemInput,
    idempotencyKey: string,
  ): Promise<{ ok: true; item: Item } | { ok: false; error: StoreError }> {
    if (saving.value || uploading.value || confirming.value || deleting.value) {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '正在保存中，请稍后再试' } }
    }
    if (status.value !== 'ready') {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '数据未就绪，无法保存' } }
    }

    saving.value = true
    try {
      if (isApiMode()) {
        const newItem = await createItem(input, idempotencyKey)
        upsertItem(newItem)
        return { ok: true, item: newItem }
      }

      const result = await saveNewItem(items.value, input)
      if (result.ok) {
        items.value = result.items
        return { ok: true, item: result.item }
      }
      return { ok: false, error: result.error }
    } catch (err) {
      return { ok: false, error: apiErrorToStoreError(err as ApiError) }
    } finally {
      saving.value = false
    }
  }

  /** 编辑物品：local 写 storage / api 请求后端。与 add 共用 saving 防并发 */
  async function update(
    itemId: string,
    changes: ItemChanges,
  ): Promise<{ ok: true; item: Item; changed: boolean } | { ok: false; error: StoreError }> {
    if (saving.value || uploading.value || confirming.value || deleting.value) {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '正在保存中，请稍后再试' } }
    }
    if (status.value !== 'ready') {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '数据未就绪，无法保存' } }
    }

    saving.value = true
    try {
      if (isApiMode()) {
        const current = items.value.find((i) => i.id === itemId)
        if (!current) {
          return { ok: false, error: { code: 'NOT_FOUND', message: '物品不存在或已被删除' } }
        }
        if (!current.revision) {
          return { ok: false, error: { code: 'WRITE_ERROR', message: '物品版本信息缺失，请刷新后重试' } }
        }
        const updated = await patchItem(itemId, current.revision, changes)
        upsertItem(updated)
        return { ok: true, item: updated, changed: true }
      }

      const result = await updateItem(items.value, itemId, changes)
      if (result.ok) {
        if (result.changed) {
          items.value = result.items
        }
        return { ok: true, item: result.item, changed: result.changed }
      }
      return { ok: false, error: result.error }
    } catch (err) {
      return { ok: false, error: apiErrorToStoreError(err as ApiError) }
    } finally {
      saving.value = false
    }
  }

  function cancelDetail(): void {
    detailSequence++
    detailController?.abort()
    detailController = null
    detailItemId.value = null
    detailLoading.value = false
    detailError.value = null
  }
  onScopeDispose(() => { cancelDetail(); listSequence++ })

  /** 只允许当前请求写入详情状态；旧版本不能覆盖已完成的编辑/上传。 */
  async function reloadItem(itemId: string): Promise<{ ok: true; item: Item } | { ok: false; error: StoreError }> {
    cancelDetail()
    const sequence = detailSequence
    const controller = new AbortController()
    detailController = controller
    detailItemId.value = itemId
    detailLoading.value = true
    const startedAt = changeClock
    const stale = (): { ok: false; error: StoreError } => ({
      ok: false, error: { code: 'NETWORK_ERROR', message: '请求已取消', status: 0 },
    })
    try {
      const item = isApiMode() ? await fetchItem(itemId, controller.signal) : getItemById(itemId)
      if (sequence !== detailSequence) return stale()
      if (!item) throw { code: 'NOT_FOUND', message: '物品不存在' }
      if (item.id !== itemId) throw { code: 'BAD_REQUEST', message: '详情响应与请求物品不一致', status: 200 }
      if (deletedItemIds.has(itemId)) throw { code: 'NOT_FOUND', message: '物品已删除', status: 404 }
      upsertItem(item)
      return { ok: true, item: getItemById(itemId)! }
    } catch (err) {
      if (sequence !== detailSequence) return stale()
      const storeErr = apiErrorToStoreError(err as ApiError)
      if (storeErr.code === 'NOT_FOUND') {
        // 请求之后已经成功写入的资料，不由更早的 404 删除。
        if ((changedAt.get(itemId) ?? 0) > startedAt && getItemById(itemId)) {
          return { ok: true, item: getItemById(itemId)! }
        }
        items.value = items.value.filter(item => item.id !== itemId)
        changedAt.set(itemId, ++changeClock)
      }
      detailError.value = storeErr
      return { ok: false, error: storeErr }
    } finally {
      if (sequence === detailSequence) {
        detailLoading.value = false
        detailController = null
      }
    }
  }

  /** 上传凭证（仅 api 模式）：调用方传入 expectedRevision 和 idempotencyKey */
  async function uploadEvidence(
    itemId: string,
    file: File,
    kind: EvidenceKind,
    expectedRevision: number,
    idempotencyKey: string,
  ): Promise<{ ok: true; item: Item } | { ok: false; error: StoreError }> {
    if (!isApiMode()) {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '本地模式不支持上传，请切换到服务端模式' } }
    }
    if (saving.value || uploading.value || confirming.value || deleting.value) {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '正在上传中，请稍后再试' } }
    }
    if (status.value !== 'ready') {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '数据未就绪，无法上传' } }
    }

    uploading.value = true
    try {
      const result = await uploadEvidenceFile(itemId, file, kind, expectedRevision, idempotencyKey)
      upsertItem(result.item)
      return { ok: true, item: result.item }
    } catch (err) {
      return { ok: false, error: apiErrorToStoreError(err as ApiError) }
    } finally {
      uploading.value = false
    }
  }

  /** 获取凭证原图 Blob（仅 api 模式） */
  async function getEvidenceBlob(
    itemId: string,
    fileId: string,
    signal?: AbortSignal,
  ): Promise<{ ok: true; blob: Blob } | { ok: false; error: StoreError }> {
    if (!isApiMode()) {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '本地模式无法获取原始文件' } }
    }

    try {
      const blob = await fetchEvidenceContent(itemId, fileId, signal)
      return { ok: true, blob }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return { ok: false, error: { code: 'WRITE_ERROR', message: '请求已取消' } }
      }
      return { ok: false, error: apiErrorToStoreError(err as ApiError) }
    }
  }

  async function deleteEvidence(
    itemId: string, fileId: string, expectedRevision: number, idempotencyKey: string,
  ): Promise<{ ok: true; item: Item } | { ok: false; error: StoreError }> {
    if (!isApiMode()) {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '本地模式不支持删除凭证，请切换到服务端模式' } }
    }
    if (saving.value || uploading.value || confirming.value || deleting.value) {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '正在处理资料，请稍后再试' } }
    }
    if (status.value !== 'ready') {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '数据未就绪，无法删除凭证' } }
    }
    deleting.value = true
    try {
      const item = await deleteEvidenceFile(itemId, fileId, expectedRevision, idempotencyKey)
      upsertItem(item)
      return { ok: true, item }
    } catch (err) {
      return { ok: false, error: apiErrorToStoreError(err as ApiError) }
    } finally {
      deleting.value = false
    }
  }

  /** 整物品删除只在服务端明确确认后移除；未知结果由调用方保留原操作重试。 */
  async function deleteItem(
    itemId: string, expectedRevision: number, idempotencyKey: string,
  ): Promise<{ ok: true; deletedItemId: string } | { ok: false; error: StoreError }> {
    if (!isApiMode()) {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '本地模式不支持删除物品，请切换到服务端模式' } }
    }
    if (saving.value || uploading.value || confirming.value || deleting.value) {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '正在处理资料，请稍后再试' } }
    }
    if (status.value !== 'ready') {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '数据未就绪，无法删除物品' } }
    }
    deleting.value = true
    try {
      const deletedItemId = await deleteItemApi(itemId, expectedRevision, idempotencyKey)
      deletedItemIds.add(deletedItemId)
      changedAt.set(deletedItemId, ++changeClock)
      if (detailItemId.value === deletedItemId) cancelDetail()
      items.value = items.value.filter(item => item.id !== deletedItemId)
      return { ok: true, deletedItemId }
    } catch (err) {
      return { ok: false, error: apiErrorToStoreError(err as ApiError) }
    } finally {
      deleting.value = false
    }
  }

  /** 确认核对字段（仅 api 模式）：调用方传入 idempotencyKey，重试复用同一 key */
  async function confirmItem(
    itemId: string,
    request: ConfirmRequest,
    idempotencyKey: string,
  ): Promise<{ ok: true; item: Item } | { ok: false; error: StoreError }> {
    if (!isApiMode()) {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '本地模式不支持确认核对，请切换到服务端模式' } }
    }
    if (saving.value || uploading.value || confirming.value || deleting.value) {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '正在确认中，请稍后再试' } }
    }
    if (status.value !== 'ready') {
      return { ok: false, error: { code: 'WRITE_ERROR', message: '数据未就绪，无法确认' } }
    }

    confirming.value = true
    try {
      const updated = await confirmItemApi(itemId, request, idempotencyKey)
      upsertItem(updated)
      return { ok: true, item: updated }
    } catch (err) {
      return { ok: false, error: apiErrorToStoreError(err as ApiError) }
    } finally {
      confirming.value = false
    }
  }

  return {
    items,
    status,
    error,
    saving,
    uploading,
    confirming,
    deleting,
    detailLoading,
    detailError,
    detailItemId,
    cancelDetail,
    sortedItems,
    counts,
    getItemById,
    initialize,
    reload,
    add,
    update,
    reloadItem,
    uploadEvidence,
    deleteEvidence,
    deleteItem,
    getEvidenceBlob,
    confirmItem,
  }
})
