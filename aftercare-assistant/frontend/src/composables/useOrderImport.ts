import { shallowRef } from 'vue'
import { isApiMode } from '@/config/data-mode'
import { generateIdempotencyKey } from '@/services/http'
import { createUploadOperation } from '@/services/upload-operation'
import { useItemsStore } from '@/stores/items'
import type { EvidenceKind, Item } from '@/types/item'
import type { NewItemInput } from '@/types/item-form'

export const ORDER_IMPORT_PLACEHOLDER = '待核对订单'

type ImportPhase = 'idle' | 'creating' | 'uploading' | 'ready'
type ImportError = { code: string; message: string }
type UploadOutcome = { ok: true; item: Item; fileId: string } | { ok: false }

/** 一次显式导入会话。关闭界面不会销毁请求快照；调用方明确结束后再 reset。 */
export function useOrderImport() {
  const store = useItemsStore()
  const busy = shallowRef(false)
  const phase = shallowRef<ImportPhase>('idle')
  const item = shallowRef<Item | null>(null)
  const error = shallowRef<ImportError | null>(null)
  const attempted = shallowRef(false)
  const uploadOperation = createUploadOperation()
  let selection: { file: File; kind: EvidenceKind } | null = null
  let createKey: string | null = null
  let beforeFileIds: Set<string> | null = null
  let refreshAllowed = false
  let acceptedUpload: { item: Item; fileId: string | null } | null = null

  function reject(code: string, message: string): UploadOutcome {
    error.value = { code, message }
    return { ok: false }
  }

  async function upload(file: File, kind: EvidenceKind): Promise<UploadOutcome> {
    if (busy.value) return { ok: false }
    if (!isApiMode()) return reject('BAD_REQUEST', '本地模式不支持订单识别，请切换到服务端模式。')
    if (!file || typeof file.arrayBuffer !== 'function' || file.size <= 0 || file.size > 10 * 1024 * 1024 ||
      !(['receipt', 'warranty', 'chat', 'screenshot'] as EvidenceKind[]).includes(kind)) {
      return reject('VALIDATION_ERROR', '请选择有效的凭证图片，文件大小不能超过 10 MB。')
    }
    if (selection && (selection.file !== file || selection.kind !== kind)) {
      return reject('OPERATION_INPUT_CHANGED', '本次操作已开始，请使用原图片和凭证类型重试；如需更换，请明确结束本次导入。')
    }
    if (acceptedUpload) {
      if (acceptedUpload.fileId) {
        error.value = null
        return { ok: true, item: acceptedUpload.item, fileId: acceptedUpload.fileId }
      }
      return reject('BAD_REQUEST', '凭证已上传，但无法确定对应文件。请到该物品详情选择凭证继续识别。')
    }
    if (refreshAllowed) return reject('REVISION_CONFLICT', '物品版本已更新，请先获取最新资料，再点击上传继续。')
    if (!selection) selection = { file, kind }
    if (!createKey) createKey = generateIdempotencyKey()
    attempted.value = true
    busy.value = true
    error.value = null
    try {
      if (!item.value) {
        phase.value = 'creating'
        const input: NewItemInput = {
          name: ORDER_IMPORT_PLACEHOLDER, model: '', category: '未分类', merchant: '',
          priceInCents: null, purchaseDate: null, quote: '',
        }
        const created = await store.add(input, createKey)
        if (!created.ok) return reject(created.error.code, created.error.message)
        item.value = created.item
      }
      if (!item.value.revision) return reject('BAD_REQUEST', '已创建待核对档案，但版本信息缺失。请到详情获取最新资料。')
      const operation = uploadOperation.get(item.value.id, selection.file, selection.kind, item.value.revision)
      if (!beforeFileIds) beforeFileIds = new Set(item.value.files.map(file => file.id))
      phase.value = 'uploading'
      const uploaded = await store.uploadEvidence(operation.itemId, operation.file, operation.kind, operation.expectedRevision, operation.key)
      if (!uploaded.ok) {
        refreshAllowed = uploaded.error.code === 'REVISION_CONFLICT'
        return reject(uploaded.error.code, uploaded.error.message)
      }
      item.value = uploaded.item
      const newFiles = uploaded.item.files.filter(file => !beforeFileIds!.has(file.id))
      const fileId = uploaded.item.id === operation.itemId && uploaded.item.revision! > operation.expectedRevision && newFiles.length === 1
        ? newFiles[0]!.id
        : null
      // 已收到成功响应后不再次上传，异常响应也不能猜测其他凭证的归属。
      acceptedUpload = { item: uploaded.item, fileId }
      if (!fileId) return reject('BAD_REQUEST', '凭证已上传，但无法确定对应文件。请到该物品详情选择凭证继续识别。')
      phase.value = 'ready'
      return { ok: true, item: uploaded.item, fileId }
    } catch {
      return reject('UNKNOWN_ERROR', '导入结果暂时无法确认，请保留当前图片并重试原操作。')
    } finally {
      busy.value = false
      if (phase.value !== 'ready') phase.value = 'idle'
    }
  }

  async function refresh(): Promise<void> {
    if (busy.value || !refreshAllowed || !item.value) return
    busy.value = true
    try {
      const latest = await store.reloadItem(item.value.id)
      if (!latest.ok) {
        error.value = { code: 'REVISION_CONFLICT', message: `获取最新资料失败：${latest.error.message}；原图片已保留。` }
        return
      }
      item.value = latest.item
      // 409 已明确拒绝旧上传，用户再次提交时才以新版本建立新操作。
      uploadOperation.clear()
      beforeFileIds = null
      refreshAllowed = false
      error.value = null
    } catch {
      error.value = { code: 'REVISION_CONFLICT', message: '获取最新资料失败；原图片已保留，请重试获取资料。' }
    } finally { busy.value = false }
  }

  function reset(): boolean {
    if (busy.value) return false
    phase.value = 'idle'
    item.value = null
    error.value = null
    attempted.value = false
    selection = null
    createKey = null
    beforeFileIds = null
    refreshAllowed = false
    acceptedUpload = null
    uploadOperation.clear()
    return true
  }

  return { busy, phase, item, error, attempted, upload, refresh, reset }
}
