<script setup lang="ts">
import { formatUserMessage } from '@/utils/user-messages'
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { X, Upload, ArrowLeft } from '@lucide/vue'
import type { EvidenceKind } from '@/types/item'
import type { Item } from '@/types/item'
import { isApiMode } from '@/config/data-mode'
import { useItemsStore } from '@/stores/items'
import { createUploadOperation } from '@/services/upload-operation'
import { decodeImage } from '@/utils/decode-image'
import { useDialogLayer } from '@/composables/useDialogLayer'

const props = defineProps<{
  open: boolean
  item: Item | null
}>()
const emit = defineEmits<{
  'update:open': [value: boolean]
  uploaded: [item: Item]
}>()

const store = useItemsStore()

const MAX_FILE_SIZE = 10 * 1024 * 1024
const ACCEPTED_MIME = ['image/jpeg', 'image/png', 'image/webp']
const ACCEPTED_EXT = '.jpg,.jpeg,.png,.webp'

const kindOptions: { value: EvidenceKind; label: string }[] = [
  { value: 'receipt', label: '购买小票' },
  { value: 'warranty', label: '保修卡' },
  { value: 'chat', label: '聊天记录' },
  { value: 'screenshot', label: '订单截图' },
]

const selectedFile = ref<File | null>(null)
const selectedKind = ref<EvidenceKind>('receipt')
const attemptedFile = ref<{ name: string; size: number } | null>(null)
const fileError = ref<string>('')
const uploadError = ref<string>('')
const previewUrl = ref<string>('')
const decoding = ref<boolean>(false)
const dialogRef = ref<HTMLElement | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)

// 会话序号：关闭、换图、换物品、卸载后递增，旧回调失效
let sessionSeq = 0
let decodeController: AbortController | null = null
// 目标物品 ID 快照：防止前进/后退切换物品后提交到错误目标
let targetItemId: string | null = null

// 幂等操作：key 和请求快照
const operation = createUploadOperation()
const revisionConflict = ref(false)
const refreshing = ref(false)

const openRef = computed(() => props.open)
const isUploading = computed(() => store.uploading)
const apiMode = computed(() => isApiMode())
const canUpload = computed(() =>
  apiMode.value &&
  !!props.item?.revision &&
  !!selectedFile.value &&
  !fileError.value &&
  !decoding.value &&
  !isUploading.value && !refreshing.value && !revisionConflict.value,
)
const canClose = computed(() => !isUploading.value && !refreshing.value)

function resetState(): void {
  sessionSeq++
  decodeController?.abort()
  releasePreviewUrl()
  selectedFile.value = null
  attemptedFile.value = null
  selectedKind.value = 'receipt'
  fileError.value = ''
  uploadError.value = ''
  decoding.value = false
  refreshing.value = false
  operation.clear()
  revisionConflict.value = false
}

function releasePreviewUrl(): void {
  if (previewUrl.value) {
    const old = previewUrl.value
    previewUrl.value = ''
    void nextTick(() => URL.revokeObjectURL(old))
  }
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function guessMimeFromName(name: string): string {
  const lower = name.toLowerCase()
  if (lower.endsWith('.jpg') || lower.endsWith('.jpeg')) return 'image/jpeg'
  if (lower.endsWith('.png')) return 'image/png'
  if (lower.endsWith('.webp')) return 'image/webp'
  return ''
}

async function validateFile(file: File): Promise<string> {
  if (file.size === 0) return '文件为空，请重新选择'
  if (file.size > MAX_FILE_SIZE) return `文件过大（${formatFileSize(file.size)}），上限 10 MB`
  const mimeType = file.type || guessMimeFromName(file.name)
  if (!ACCEPTED_MIME.includes(mimeType)) return '仅支持 JPEG、PNG、WebP 格式'
  return ''
}

async function checkDecodable(file: File, seq: number): Promise<string> {
  decodeController?.abort()
  const controller = new AbortController()
  decodeController = controller
  const url = URL.createObjectURL(file)
  try {
    const valid = await decodeImage(url, controller.signal)
    if (seq !== sessionSeq) return '__stale__'
    return valid ? '' : '图片无法解码，可能已损坏'
  } finally {
    URL.revokeObjectURL(url)
    if (decodeController === controller) decodeController = null
  }
}

async function onFileChange(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  const seq = ++sessionSeq
  decodeController?.abort()

  releasePreviewUrl()
  selectedFile.value = null
  fileError.value = ''
  uploadError.value = ''
  operation.clear()
  revisionConflict.value = false

  attemptedFile.value = file ? { name: file.name, size: file.size } : null
  if (!file) return

  const sizeError = await validateFile(file)
  if (seq !== sessionSeq) return
  if (sizeError) {
    fileError.value = sizeError
    input.value = ''
    return
  }

  decoding.value = true
  const decodeError = await checkDecodable(file, seq)
  if (seq !== sessionSeq) return
  decoding.value = false
  if (decodeError === '__stale__') return
  if (decodeError) {
    fileError.value = decodeError
    input.value = ''
    return
  }

  selectedFile.value = file
  previewUrl.value = URL.createObjectURL(file)
}

// 明确返回版本冲突时，由用户获取最新资料后再开始新操作。
async function reloadForUpload(): Promise<void> {
  if (!targetItemId || refreshing.value) return
  const seq = sessionSeq
  const id = targetItemId
  refreshing.value = true
  const result = await store.reloadItem(id)
  if (seq !== sessionSeq) return
  refreshing.value = false
  if (result.ok) {
    operation.clear()
    revisionConflict.value = false
    uploadError.value = '已获取最新资料；文件已保留，请点击上传发起新操作。'
  } else {
    uploadError.value = `获取最新资料失败：${result.error.message}`
  }
}

async function handleUpload(): Promise<void> {
  if (!canUpload.value || !props.item) return
  uploadError.value = ''

  const itemId = props.item.id
  const file = selectedFile.value!
  const kind = selectedKind.value
  const expectedRevision = props.item.revision!
  const seq = sessionSeq

  targetItemId = itemId
  const request = operation.get(itemId, file, kind, expectedRevision)

  const result = await store.uploadEvidence(request.itemId, request.file, request.kind, request.expectedRevision, request.key)

  if (seq !== sessionSeq || targetItemId !== itemId) return

  if (result.ok) {
    emit('uploaded', result.item)
    resetState()
    emit('update:open', false)
  } else {
    revisionConflict.value = result.error.code === 'REVISION_CONFLICT'
    uploadError.value = revisionConflict.value
      ? '物品版本已更新。请先获取最新资料，再决定是否上传。'
      : result.error.message
  }
}

function tryClose(): void {
  if (!canClose.value) return
  resetState()
  emit('update:open', false)
}

const { activate, deactivate } = useDialogLayer({
  open: openRef,
  containerRef: dialogRef,
  onEscape: tryClose,
  initialFocus: () => fileInputRef.value,
})

watch(() => props.open, (open) => {
  if (open) {
    targetItemId = props.item?.id ?? null
    activate()
  } else {
    resetState()
    deactivate()
  }
}, { immediate: true })

watch(() => props.item?.id, (id) => {
  if (props.open && id !== targetItemId) {
    resetState()
    targetItemId = id ?? null
  }
})

onUnmounted(() => {
  sessionSeq++
  decodeController?.abort()
  releasePreviewUrl()
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="scrim"
      role="dialog"
      aria-modal="true"
      aria-labelledby="upload-dialog-title"
      @click.self="tryClose"
    >
      <div class="dialog" ref="dialogRef" tabindex="-1">
        <div class="dialog-header">
          <span class="dialog-title" id="upload-dialog-title">添加凭证</span>
          <button
            type="button"
            class="dialog-close"
            :disabled="!canClose"
            :aria-label="canClose ? '关闭' : '上传中，请稍候'"
            @click="tryClose"
          >
            <X aria-hidden="true" />
          </button>
        </div>

        <div class="mobile-header">
          <button
            type="button"
            class="mobile-back"
            :disabled="!canClose"
            @click="tryClose"
          >
            <ArrowLeft aria-hidden="true" />
            <span>返回</span>
          </button>
          <span class="mobile-title">添加凭证</span>
          <button
            type="button"
            class="mobile-save"
            :disabled="!canUpload"
            @click="handleUpload"
          >
            <span v-if="isUploading">上传中</span>
            <span v-else>上传</span>
          </button>
        </div>

        <div class="dialog-body">
          <div v-if="!apiMode" class="notice notice-warning">
            <p>当前为本地存储模式，无法上传凭证。切换到服务端模式后可上传图片。</p>
          </div>

          <div v-if="uploadError" class="notice notice-error" role="alert">
            <p>{{ formatUserMessage(uploadError) }}</p>
            <button v-if="revisionConflict" type="button" class="btn btn-secondary"
              :disabled="refreshing" @click="reloadForUpload">
              {{ refreshing ? '正在获取…' : '重新获取最新资料' }}
            </button>
          </div>

          <div class="field-group">
            <label class="field-label" for="evidence-file">选择图片</label>
            <input
              id="evidence-file"
              ref="fileInputRef"
              type="file"
              :accept="ACCEPTED_EXT"
              class="file-input"
              :disabled="isUploading || decoding || refreshing"
              @change="onFileChange"
            />
            <p class="field-hint">支持 JPEG、PNG、WebP，最大 10 MB</p>
          </div>

          <div v-if="decoding" class="notice notice-info">
            <p>正在检查图片…</p>
          </div>

          <div v-if="fileError" class="notice notice-error" role="alert">
            <p v-if="attemptedFile" class="preview-meta">{{ attemptedFile.name }} · {{ formatFileSize(attemptedFile.size) }}</p>
            <p>{{ formatUserMessage(fileError) }}</p>
            <p v-if="selectedFile || fileInputRef?.files?.length" class="file-error-meta">
              请重新选择符合条件的图片文件。
            </p>
          </div>

          <div v-if="previewUrl" class="preview-area">
            <img :src="previewUrl" alt="凭证预览" class="preview-img" />
            <p v-if="selectedFile" class="preview-meta">
              {{ selectedFile.name }} · {{ formatFileSize(selectedFile.size) }}
              <span v-if="!apiMode" class="not-uploaded-tag">· 尚未上传</span>
            </p>
          </div>

          <div v-if="selectedFile && !fileError" class="field-group">
            <label class="field-label" for="evidence-kind">凭证类型</label>
            <select
              id="evidence-kind"
              v-model="selectedKind"
              class="kind-select"
              :disabled="isUploading || refreshing"
            >
              <option v-for="opt in kindOptions" :key="opt.value" :value="opt.value">
                {{ opt.label }}
              </option>
            </select>
          </div>
        </div>

        <div class="dialog-footer">
          <button
            type="button"
            class="btn btn-secondary"
            :disabled="!canClose"
            @click="tryClose"
          >
            取消
          </button>
          <button
            type="button"
            class="btn btn-primary"
            :disabled="!canUpload"
            :aria-busy="isUploading"
            @click="handleUpload"
          >
            <Upload v-if="!isUploading" aria-hidden="true" />
            <span v-if="isUploading">上传中…</span>
            <span v-else-if="!apiMode">需连接后端</span>
            <span v-else>上传凭证</span>
          </button>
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
  max-width: 480px;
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

.mobile-header {
  display: none;
}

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

.dialog-close:hover:not(:disabled) {
  background: var(--color-fill);
}

.dialog-close:disabled {
  opacity: 0.4;
  cursor: default;
}

.dialog-body {
  padding: 18px 22px 16px;
  overflow-y: auto;
  display: grid;
  gap: 14px;
}

.dialog-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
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

.btn-secondary {
  border: 1px solid var(--color-line);
  background: var(--color-bg);
}

.btn-primary {
  background: var(--color-blue-button);
  border-color: var(--color-blue-button);
  color: var(--color-white);
}

.btn-primary:disabled {
  opacity: 0.4;
  cursor: default;
}

.notice {
  padding: 9px 12px;
  border-radius: 8px;
  font-size: 11px;
  line-height: 1.5;
}

.notice p {
  margin: 0;
}

.notice-warning {
  background: var(--color-fill);
  color: var(--color-secondary);
}

.notice-error {
  background: var(--color-orange-fill);
  color: var(--color-orange);
}

.notice-info {
  background: var(--color-fill);
  color: var(--color-secondary);
}

.file-error-meta {
  margin-top: 4px;
  font-size: 10px;
  opacity: 0.8;
}

.field-group {
  display: grid;
  gap: 5px;
}

.field-label {
  font-size: 11px;
  font-weight: 500;
  color: var(--color-label);
}

.field-hint {
  font-size: 10px;
  color: var(--color-secondary);
  margin: 0;
}

.file-input {
  font-size: 12px;
  padding: 8px 10px;
  border: 1px solid var(--color-line);
  border-radius: 7px;
  background: var(--color-bg);
  min-height: 44px;
}

.file-input:disabled {
  opacity: 0.5;
}

.kind-select {
  font-size: 12px;
  padding: 9px 10px;
  border: 1px solid var(--color-line);
  border-radius: 7px;
  background: var(--color-bg);
  min-height: 44px;
  appearance: none;
}

.preview-area {
  border: 1px solid var(--color-line);
  border-radius: 10px;
  padding: 10px;
  display: grid;
  gap: 6px;
  place-items: center;
  background: var(--color-fill);
}

.preview-img {
  max-width: 100%;
  max-height: 240px;
  border-radius: 6px;
  object-fit: contain;
}

.preview-meta {
  overflow-wrap: anywhere;
  font-size: 10px;
  color: var(--color-secondary);
  margin: 0;
  text-align: center;
  overflow-wrap: anywhere;
}

.not-uploaded-tag {
  color: var(--color-orange);
  font-weight: 500;
}

/* 手机全屏 */
@media (max-width: 690px) {
  .scrim {
    padding: 0;
    background: var(--color-bg);
    display: flex;
    flex-direction: column;
  }

  .dialog {
    max-width: 100%;
    max-height: 100dvh;
    min-height: 0;
    border-radius: 0;
    box-shadow: none;
    flex: 1;
  }

  .dialog-header {
    display: none;
  }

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

  .mobile-back:disabled {
    opacity: 0.4;
  }

  .mobile-back :deep(svg) {
    width: 18px;
    height: 18px;
  }

  .mobile-title {
    font-size: 15px;
    font-weight: 600;
  }

  .mobile-save {
    font-size: 13px;
    color: var(--color-blue-button);
    min-height: 44px;
    padding: 0 8px;
    font-weight: 500;
  }

  .mobile-save:disabled {
    opacity: 0.4;
  }

  .dialog-body {
    padding: 16px 18px;
    flex: 1;
    overflow-y: auto;
  }

  .dialog-footer {
    padding: 12px 18px 22px;
  }

  .file-input {
    font-size: 16px;
  }

  .kind-select {
    font-size: 16px;
  }
}

@media (max-width: 390px) {
  .dialog-body {
    padding: 14px 16px 12px;
  }

  .dialog-footer {
    padding: 10px 16px 18px;
  }
}
</style>
