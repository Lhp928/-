<script setup lang="ts">
import { formatUserMessage } from '@/utils/user-messages'
import { computed, onUnmounted, ref, shallowRef, watch } from 'vue'
import { X, ArrowLeft, Download, Loader2, AlertCircle, FileArchive, RefreshCw } from '@lucide/vue'
import type { Item } from '@/types/item'
import { isApiMode } from '@/config/data-mode'
import { useExportStore } from '@/stores/export'
import { useItemsStore } from '@/stores/items'
import { useDialogLayer } from '@/composables/useDialogLayer'
import { createBrowserDownload } from '@/utils/browser-download'

const props = defineProps<{ open: boolean; item: Item | null }>()
const emit = defineEmits<{ 'update:open': [value: boolean] }>()
const exportStore = useExportStore()
const itemsStore = useItemsStore()
const dialogRef = ref<HTMLElement | null>(null)
const submitError = shallowRef<string | null>(null)
const revisionConflict = shallowRef(false)
const refreshing = shallowRef(false)
const downloadStarted = shallowRef(false)
const now = shallowRef(Date.now())
// 只是当前操作的展示快照，不保存第二套物品列表。
const snapshot = shallowRef<{ id: string; name: string; revision: number | null; fileCount: number } | null>(null)
let session = 0
let targetItemId: string | null = null
let expiryTimer: ReturnType<typeof setTimeout> | null = null
const browserDownload = createBrowserDownload()
const isApi = computed(() => isApiMode())
const ownsJob = computed(() => !!exportStore.jobId && exportStore.jobItemId === targetItemId)
const isBusy = computed(() => exportStore.creating || exportStore.downloading || refreshing.value)
const taskRevision = computed(() => ownsJob.value ? exportStore.jobItemRevision : exportStore.operationRevision ?? props.item?.revision ?? null)
const snapshotMatches = computed(() => snapshot.value?.id === targetItemId && snapshot.value?.revision === taskRevision.value)
const fileCount = computed(() => snapshotMatches.value ? snapshot.value?.fileCount ?? null : null)
const isExpired = computed(() => ownsJob.value && (exportStore.downloadError?.code === 'EXPORT_EXPIRED' ||
  (!!exportStore.jobExpiresAt && Date.parse(exportStore.jobExpiresAt) <= now.value)))
const canCreate = computed(() => isApi.value && props.item?.source !== 'sample' && !!props.item?.revision &&
  !isBusy.value && !ownsJob.value && !revisionConflict.value)
const canDownload = computed(() => isApi.value && !isBusy.value && ownsJob.value &&
  exportStore.jobStatus === 'succeeded' && !isExpired.value)

function captureSnapshot(item = props.item): void {
  if (!item) return
  snapshot.value = { id: item.id, name: item.name,
    revision: item.revision ?? null, fileCount: item.files.length }
}
function formatExpiresAt(iso: string | null): string {
  if (!iso) return ''
  return new Date(iso).toLocaleString('zh-CN', { hour12: false })
}
function tryClose(): void {
  if (!isBusy.value) emit('update:open', false)
}
const { activate, deactivate } = useDialogLayer({
  open: computed(() => props.open), containerRef: dialogRef, onEscape: tryClose,
  initialFocus: () => dialogRef.value,
})

watch(() => [props.open, props.item?.id] as const, ([open, id], previous) => {
  if (open && previous?.[0]) {
    if (id && id !== targetItemId) emit('update:open', false)
    return
  }
  session++
  if (open) {
    targetItemId = id ?? null
    // 同物品重开保留未知网络结果的旧操作和对应展示快照。
    if (snapshot.value?.id !== id || (!exportStore.jobId && !exportStore.operationRevision)) captureSnapshot()
    submitError.value = exportStore.createError?.message ?? null
    revisionConflict.value = exportStore.createError?.code === 'REVISION_CONFLICT'
    refreshing.value = false
    downloadStarted.value = false
    exportStore.setActive(isApi.value)
    activate()
  } else {
    exportStore.setActive(false)
    exportStore.cancelDownload()
    deactivate()
  }
}, { immediate: true })

function updateExpiry(): void {
  if (expiryTimer !== null) clearTimeout(expiryTimer)
  expiryTimer = null
  now.value = Date.now()
  if (!props.open || !exportStore.jobExpiresAt) return
  const remaining = Date.parse(exportStore.jobExpiresAt) - now.value
  if (remaining > 0) expiryTimer = setTimeout(updateExpiry, Math.min(remaining, 2_147_483_647))
}
watch(() => [props.open, exportStore.jobExpiresAt], updateExpiry, { immediate: true })
onUnmounted(() => {
  session++
  exportStore.setActive(false)
  exportStore.cancelDownload()
  if (expiryTimer !== null) clearTimeout(expiryTimer)
  browserDownload.dispose()
})

async function handleCreate(): Promise<void> {
  if (!props.item?.revision || !canCreate.value) return
  if (!exportStore.operationRevision) captureSnapshot()
  const seq = session
  submitError.value = null
  downloadStarted.value = false
  const result = await exportStore.startExport(props.item.id, props.item.revision)
  if (seq !== session || !props.open) return
  if (!result.ok) {
    submitError.value = result.error.message
    revisionConflict.value = result.error.code === 'REVISION_CONFLICT'
  }
}

// 明确的失败/过期后，先取最新版本；不会沿用不确定网络结果重建 key。
async function handleRetryCreate(): Promise<void> {
  if (!targetItemId || isBusy.value || !isApi.value) return
  if (exportStore.jobStatus !== 'failed' && !isExpired.value) return
  const seq = session
  refreshing.value = true
  submitError.value = null
  const latest = await itemsStore.reloadItem(targetItemId)
  if (seq !== session || !props.open) return
  refreshing.value = false
  if (!latest.ok) { submitError.value = latest.error.message; return }
  captureSnapshot(latest.item)
  downloadStarted.value = false
  const result = await exportStore.restartExport(latest.item.id, latest.item.revision!)
  if (seq !== session || !props.open) return
  if (!result.ok) {
    submitError.value = result.error.message
    revisionConflict.value = result.error.code === 'REVISION_CONFLICT'
  }
}
async function handleReloadLatest(): Promise<void> {
  if (!targetItemId || isBusy.value || !revisionConflict.value) return
  const seq = session
  refreshing.value = true
  const latest = await itemsStore.reloadItem(targetItemId)
  if (seq !== session || !props.open) return
  refreshing.value = false
  if (!latest.ok) { submitError.value = `获取最新资料失败：${latest.error.message}`; return }
  // 服务端明确拒绝的创建已结束，后续由用户再次点击创建。
  exportStore.reset()
  exportStore.setActive(true)
  captureSnapshot(latest.item)
  revisionConflict.value = false
  submitError.value = '已获取最新资料，请检查导出范围后重新创建任务。'
}
function handleRetryPolling(): void {
  if (isBusy.value) return
  submitError.value = null
  void exportStore.retryPolling()
}
async function handleDownload(): Promise<void> {
  if (!canDownload.value) return
  const seq = session
  const jobId = exportStore.jobId
  submitError.value = null
  downloadStarted.value = false
  const result = await exportStore.download()
  if (seq !== session || !props.open || exportStore.jobId !== jobId) return
  if (!result.ok) { submitError.value = result.error.message; return }
  try {
    browserDownload.start(result.blob, result.filename)
    downloadStarted.value = true
  } catch {
    submitError.value = '无法发起浏览器下载，请重试。'
  }
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="scrim"
      role="dialog"
      aria-modal="true"
      aria-labelledby="export-title"
      @click.self="tryClose"
    >
      <div class="dialog" ref="dialogRef" tabindex="-1">
        <div class="dialog-header">
          <span class="dialog-title" id="export-title">导出材料</span>
          <button
            type="button"
            class="dialog-close"
            :disabled="isBusy"
            aria-label="关闭"
            @click="tryClose"
          >
            <X aria-hidden="true" />
          </button>
        </div>

        <div class="mobile-header">
          <button type="button" class="mobile-back" :disabled="isBusy" @click="tryClose">
            <ArrowLeft aria-hidden="true" />
            <span>返回</span>
          </button>
          <span class="mobile-title">导出材料</span>
        </div>

        <div class="dialog-body">
          <div v-if="snapshot || item" class="item-info">
            <p class="item-name">{{ snapshotMatches ? snapshot?.name : item?.name ?? snapshot?.name }}</p>
            <p class="item-meta">
              <span v-if="!isApi || item?.source === 'sample'">本地记录 · 仅供查看</span>
              <span v-else-if="fileCount !== null">凭证 {{ fileCount }} 张</span>
              <span v-else>凭证数量以该版本快照为准</span>
              · 本次导出版本 {{ taskRevision ?? '—' }}
            </p>
          </div>

          <div class="export-info">
            <p class="info-label">导出内容</p>
            <ul class="info-list">
              <li>档案说明（report.html）</li>
              <li>事件时间线</li>
              <li>文件清单（manifest.json）</li>
              <li v-if="!isApi || item?.source === 'sample'">本地条目不提供真实凭证导出</li>
              <li v-else-if="fileCount === 0" class="no-evidence">未附原始凭证</li>
              <li v-else>该版本的原始凭证图片</li>
            </ul>
            <p class="disclaimer">证据包以创建任务时的版本为准，后续编辑不会改变此包。材料仅供整理记录，不代表凭证鉴真或法律认证。</p>
          </div>

          <div v-if="!isApi" class="notice notice-warning">
            <p>本地模式不支持导出，请切换到服务端模式。</p>
          </div>

          <div v-if="isApi && item?.source === 'sample'" class="notice notice-warning">合成样本不能作为真实证据导出。</div>

          <div v-if="submitError" class="notice notice-error" role="alert">
            <p>{{ formatUserMessage(submitError) }}</p>
            <button v-if="revisionConflict" type="button" class="btn btn-secondary btn-retry" :disabled="isBusy" @click="handleReloadLatest">
              <RefreshCw aria-hidden="true" />重新获取最新资料
            </button>
          </div>

          <div v-if="!ownsJob && !exportStore.creating" class="export-actions">
            <button
              type="button"
              class="btn btn-primary"
              :disabled="!canCreate"
              @click="handleCreate"
            >
              <FileArchive aria-hidden="true" />
              创建导出任务
            </button>
          </div>

          <div v-if="exportStore.creating" class="task-status" role="status">
            <Loader2 aria-hidden="true" class="spin" />
            <p>正在创建导出任务…</p>
          </div>

          <div v-if="ownsJob && !exportStore.creating" class="task-area">
            <div v-if="exportStore.jobStatus === 'processing' || exportStore.jobStatus === 'queued'" class="task-status" role="status">
              <Loader2 aria-hidden="true" class="spin" />
              <p v-if="exportStore.jobStatus === 'queued'">排队中…</p>
              <p v-else>正在生成 ZIP…</p>
              <p v-if="exportStore.isLongWait" class="long-wait">仍在处理，可稍后查看</p>
            </div>

            <div v-if="exportStore.pollError" class="notice notice-error" role="alert">
              <p>读取任务状态失败：{{ formatUserMessage(exportStore.pollError.message) }}</p>
              <button type="button" class="btn btn-secondary btn-retry" :disabled="isBusy" @click="handleRetryPolling">重试</button>
            </div>

            <div v-if="exportStore.jobStatus === 'failed'" class="notice notice-error" role="alert">
              <AlertCircle aria-hidden="true" />
              <p>导出失败：{{ formatUserMessage(exportStore.jobError?.message) }}</p>
              <button type="button" class="btn btn-secondary btn-retry" :disabled="isBusy" @click="handleRetryCreate">重新导出</button>
            </div>

            <div v-if="isExpired" class="notice notice-warning" role="status">
              <p>下载链接已过期，请重新生成导出材料。</p>
              <button type="button" class="btn btn-secondary btn-retry" :disabled="isBusy" @click="handleRetryCreate">重新导出</button>
            </div>
            <div v-if="exportStore.downloadError?.code === 'EXPORT_NOT_READY'" class="notice notice-warning">
              <p>文件尚未就绪，请重新查询任务状态后再下载。</p>
              <button type="button" class="btn btn-secondary btn-retry" :disabled="isBusy" @click="handleRetryPolling">查询任务状态</button>
            </div>
            <div v-if="exportStore.jobStatus === 'succeeded'" class="download-section">
              <p v-if="exportStore.jobExpiresAt" class="expires-at">
                下载有效期至 {{ formatExpiresAt(exportStore.jobExpiresAt) }}
              </p>
              <button
                type="button"
                class="btn btn-primary btn-download"
                :disabled="!canDownload"
                @click="handleDownload"
              >
                <Download v-if="!exportStore.downloading" aria-hidden="true" />
                <Loader2 v-else aria-hidden="true" class="spin" />
                <span v-if="exportStore.downloading">下载中…</span>
                <span v-else>下载 ZIP</span>
              </button>
              <p class="download-hint" role="status">{{ downloadStarted ? '已发起下载，请在浏览器下载列表中查看。' : '点击后将发起下载。' }}</p>
            </div>
          </div>
        </div>

        <div class="dialog-footer">
          <button type="button" class="btn btn-secondary" :disabled="isBusy" @click="tryClose">关闭</button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.scrim {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.32);
  display: grid;
  place-items: center;
  padding: 24px;
  z-index: 100;
}

.dialog {
  width: 100%;
  max-width: 440px;
  max-height: 90vh;
  background: var(--color-bg);
  border-radius: 16px;
  box-shadow: 0 24px 80px rgba(0, 0, 0, 0.25);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.dialog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 22px 14px;
  border-bottom: 1px solid var(--color-line);
  flex-shrink: 0;
}

.mobile-header { display: none; }

.dialog-title {
  font-size: 17px;
  font-weight: 600;
  letter-spacing: -0.3px;
}

.dialog-close {
  width: 44px;
  height: 44px;
  border-radius: 7px;
  display: grid;
  place-items: center;
  color: var(--color-secondary);
}

.dialog-close:hover:not(:disabled) { background: var(--color-fill); }
.dialog-close:disabled { opacity: 0.4; }

.dialog-body {
  min-width: 0;
  overflow-wrap: anywhere;
  padding: 18px 22px 16px;
  overflow-y: auto;
  display: grid;
  gap: 14px;
}

.dialog-footer {
  display: flex;
  justify-content: flex-end;
  padding: 12px 22px 18px;
  border-top: 1px solid var(--color-line);
  flex-shrink: 0;
}

.btn {
  padding: 9px 16px;
  border-radius: 7px;
  font-size: 12px;
  min-height: 44px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  white-space: nowrap;
}

.btn-secondary { border: 1px solid var(--color-line); background: var(--color-bg); }
.btn-primary { background: var(--color-blue-button); border-color: var(--color-blue-button); color: var(--color-white); }
.btn-primary:disabled { opacity: 0.4; cursor: default; }
.btn-retry { margin-top: 8px; font-size: 11px; min-height: 44px; }

.item-info { display: grid; gap: 4px; }
.item-name { overflow-wrap: anywhere; font-size: 14px; font-weight: 550; margin: 0; }
.item-meta { font-size: 11px; color: var(--color-secondary); margin: 0; }

.export-info {
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--color-fill);
  display: grid;
  gap: 6px;
}

.info-label { font-size: 11px; font-weight: 550; color: var(--color-label); margin: 0; }
.info-list { margin: 0; padding-left: 16px; font-size: 11px; color: var(--color-secondary); line-height: 1.8; }
.no-evidence { color: var(--color-orange); }
.disclaimer { font-size: 10px; color: var(--color-secondary); margin: 4px 0 0; line-height: 1.5; }

.notice {
  padding: 9px 12px;
  border-radius: 8px;
  font-size: 11px;
  line-height: 1.5;
  display: flex;
  align-items: flex-start;
  gap: 6px;
  flex-wrap: wrap;
}

.notice p { margin: 0; flex: 1; min-width: 0; }
.notice-warning { background: var(--color-fill); color: var(--color-secondary); }
.notice-error { background: var(--color-orange-fill); color: var(--color-orange); }

.export-actions { display: flex; }

.task-status {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 14px;
  border-radius: 8px;
  background: var(--color-fill);
  font-size: 12px;
  color: var(--color-secondary);
}

.task-status p { margin: 0; }
.task-status { flex-wrap: wrap; }
.btn :deep(svg), .task-status :deep(svg), .notice :deep(svg) { width: 16px; height: 16px; flex-shrink: 0; }
.task-status .long-wait { font-size: 10px; margin-top: 4px; }

.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }

.task-area { display: grid; gap: 12px; }

.download-section { display: grid; gap: 8px; }
.expires-at { font-size: 11px; color: var(--color-secondary); margin: 0; }
.btn-download { width: 100%; }
.download-hint { font-size: 10px; color: var(--color-secondary); margin: 0; text-align: center; }

@media (max-width: 690px) {
  .scrim { padding: 0; background: var(--color-bg); display: flex; flex-direction: column; }
  .dialog { max-width: 100%; max-height: 100dvh; min-height: 0; border-radius: 0; box-shadow: none; flex: 1; }
  .dialog-header { display: none; }
  .mobile-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 12px 16px;
    border-bottom: 1px solid var(--color-line);
    flex-shrink: 0;
    gap: 8px;
  }
  .mobile-back {
    display: flex;
    align-items: center;
    gap: 4px;
    font-size: 13px;
    color: var(--color-blue-button);
    min-height: 44px;
    padding: 0 8px;
  }
  .mobile-back:disabled { opacity: 0.4; }
  .mobile-back :deep(svg) { width: 18px; height: 18px; }
  .mobile-title { font-size: 15px; font-weight: 600; }
  .dialog-body { padding: 16px 18px; flex: 1; overflow-y: auto; }
  .dialog-footer { padding: 12px 18px 22px; }
}

@media (max-width: 390px) {
  .dialog-body { padding: 14px 16px 12px; }
  .dialog-footer { padding: 10px 16px 18px; }
}
@media (prefers-reduced-motion: reduce) { .spin { animation: none; } }
</style>
