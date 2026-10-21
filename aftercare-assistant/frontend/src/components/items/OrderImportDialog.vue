<script setup lang="ts">
import { computed, onUnmounted, shallowRef, useTemplateRef, watch } from 'vue'
import { FileImage, Loader2, ScanLine, X } from '@lucide/vue'
import type { EvidenceKind, Item } from '@/types/item'
import { useOrderImport } from '@/composables/useOrderImport'
import { useDialogLayer } from '@/composables/useDialogLayer'
import { useExtractionStore } from '@/stores/extraction'
import { decodeImage } from '@/utils/decode-image'
import { isApiMode } from '@/config/data-mode'
import { formatUserMessage } from '@/utils/user-messages'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{
  'update:open': [value: boolean]
  review: [item: Item, jobId: string | null]
}>()
const flow = useOrderImport()
const { busy: uploading, phase, item, error, attempted } = flow
const extraction = useExtractionStore()
const selectedFile = shallowRef<File | null>(null)
const kind = shallowRef<EvidenceKind>('screenshot')
const preview = shallowRef('')
const fileError = shallowRef('')
const extractionError = shallowRef('')
const decoding = shallowRef(false)
const starting = shallowRef(false)
const dialogRef = useTemplateRef<HTMLElement>('dialog')
const fileInput = useTemplateRef<HTMLInputElement>('order-file')
let decodeController: AbortController | null = null
let fileSequence = 0
const complete = shallowRef(false)
let ownsExtractionActivity = false
const busy = computed(() => uploading.value || starting.value || decoding.value)
const progress = computed(() => phase.value === 'creating' ? '正在创建待核对档案…' : phase.value === 'uploading' ? '正在上传订单原图…' : starting.value ? '正在开始识别…' : '')
const canStart = computed(() => isApiMode() && !!selectedFile.value && !fileError.value && !busy.value && !complete.value && error.value?.code !== 'REVISION_CONFLICT')
const { activate, deactivate } = useDialogLayer({
  open: computed(() => props.open), containerRef: dialogRef,
  onEscape: () => { void requestClose() },
  initialFocus: () => fileInput.value && !fileInput.value.disabled ? fileInput.value : dialogRef.value,
})

function clearFile(): void {
  fileSequence++
  decodeController?.abort()
  if (preview.value) URL.revokeObjectURL(preview.value)
  preview.value = ''
  selectedFile.value = null
  fileError.value = ''
  extractionError.value = ''
}

async function chooseFile(event: Event): Promise<void> {
  if (attempted.value || busy.value) return
  clearFile()
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  const mime = file.type.toLowerCase() || (/\.jpe?g$/i.test(file.name) ? 'image/jpeg' : /\.png$/i.test(file.name) ? 'image/png' : /\.webp$/i.test(file.name) ? 'image/webp' : '')
  if (!file.size || file.size > 10 * 1024 * 1024 || !['image/jpeg', 'image/png', 'image/webp'].includes(mime)) {
    fileError.value = '请选择 10 MB 以内、非空的 JPEG、PNG 或 WebP 图片。'
    input.value = ''
    return
  }
  decoding.value = true
  const sequence = fileSequence
  const controller = new AbortController()
  decodeController = controller
  const url = URL.createObjectURL(file)
  try {
    const valid = await decodeImage(url, controller.signal)
    if (sequence !== fileSequence) return
    if (!valid) { fileError.value = '图片无法读取，请更换未损坏的图片。'; return }
    selectedFile.value = file
    preview.value = URL.createObjectURL(file)
  } finally {
    URL.revokeObjectURL(url)
    if (sequence === fileSequence) decoding.value = false
  }
}

async function start(): Promise<void> {
  if (!canStart.value || !selectedFile.value) return
  extractionError.value = ''
  if (!attempted.value) extraction.reset()
  const uploaded = await flow.upload(selectedFile.value, kind.value)
  if (!uploaded.ok) return
  starting.value = true
  let acceptedJobId: string | null = null
  try {
    ownsExtractionActivity = true
    extraction.setActive(true)
    const result = await extraction.startExtraction(uploaded.item.id, uploaded.item.revision!, [uploaded.fileId])
    if (result.ok) {
      acceptedJobId = result.job.id
    } else {
      extractionError.value = `${formatUserMessage(result.error.message)} 原图和待核对档案已保存，可稍后重试或直接手动补全。`
    }
  } finally { starting.value = false }
  if (acceptedJobId) {
    complete.value = true
    emit('review', uploaded.item, acceptedJobId)
  }
}

function reviewManually(): void {
  if (busy.value || complete.value || !item.value) return
  complete.value = true
  emit('review', item.value, null)
}

function requestClose(): Promise<boolean> {
  if (busy.value) return Promise.resolve(false)
  emit('update:open', false)
  return Promise.resolve(true)
}
defineExpose({ requestClose, isBusy: () => busy.value, hasAttempt: () => attempted.value })

watch(() => props.open, open => {
  if (open) {
    if (complete.value) { flow.reset(); clearFile(); complete.value = false }
    activate()
  } else {
    if (ownsExtractionActivity) { extraction.setActive(false); ownsExtractionActivity = false }
    deactivate()
    // Retain the File and operation keys after an uncertain response so reopening
    // retries the same write, rather than silently creating a duplicate Item.
    if (!attempted.value || complete.value) clearFile()
  }
}, { immediate: true })
onUnmounted(() => {
  if (ownsExtractionActivity) extraction.setActive(false)
  clearFile()
})
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="import-scrim" role="dialog" aria-modal="true" aria-labelledby="order-import-title" @click.self="requestClose">
      <section ref="dialog" class="import-dialog" tabindex="-1">
        <header class="import-header">
          <h2 id="order-import-title"><ScanLine aria-hidden="true" />上传订单识别</h2>
          <button type="button" class="icon-button" :disabled="busy" aria-label="关闭上传识别" @click="requestClose"><X aria-hidden="true" /></button>
        </header>
        <div class="import-body">
          <p class="hint">上传订单截图、小票或保修卡，自动读取物品名称、金额等信息。识别结果可编辑，未识别的内容可手动补全。</p>
          <p class="hint">上传后会保留一条待核对档案和原图；识别失败也可继续补录。使用云端识别时，图片会发送到配置的 OCR 服务。</p>
          <label class="field-label" for="order-image">订单图片</label>
          <input id="order-image" ref="order-file" type="file" accept=".jpg,.jpeg,.png,.webp" :disabled="busy || attempted" @change="chooseFile" />
          <p class="hint">JPEG、PNG、WebP，单张不超过 10 MB。更多图片可在档案凭证页补充。</p>
          <template v-if="preview">
            <img class="order-preview" :src="preview" alt="本次订单图片预览" />
            <p class="filename"><FileImage aria-hidden="true" />{{ selectedFile?.name }}</p>
          </template>
          <label class="field-label" for="order-kind">凭证类型</label>
          <select id="order-kind" v-model="kind" :disabled="busy || attempted">
            <option value="screenshot">订单截图</option><option value="receipt">购买小票</option>
            <option value="warranty">保修卡</option><option value="chat">聊天记录</option>
          </select>
          <p v-if="decoding || progress" class="message" role="status"><Loader2 class="spinning" aria-hidden="true" />{{ decoding ? '正在检查图片…' : progress }}</p>
          <p v-if="fileError || error || extractionError" class="message error" role="alert">{{ formatUserMessage(fileError || error?.message || extractionError) }}</p>
          <p v-if="attempted && !complete" class="hint">本次图片已固定。请求失败时重试会继续同一操作，不会重新创建档案。</p>
          <button v-if="error?.code === 'REVISION_CONFLICT'" type="button" class="action secondary" :disabled="busy" @click="flow.refresh">重新获取最新资料</button>
          <button v-if="item && (error || extractionError)" type="button" class="action secondary" :disabled="busy || complete" @click="reviewManually">进入档案，手动补全</button>
        </div>
        <footer class="import-footer">
          <button type="button" class="action secondary" :disabled="busy" @click="requestClose">{{ item ? '稍后继续' : '取消' }}</button>
          <button type="button" class="action primary" :disabled="!canStart" :aria-busy="busy" @click="start">
            <ScanLine v-if="!busy" aria-hidden="true" />{{ busy ? '正在处理…' : attempted ? '继续上传并识别' : '上传并识别' }}
          </button>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.import-scrim { position: fixed; inset: 0; z-index: 100; background: rgb(0 0 0 / 32%); display: grid; place-items: center; padding: 20px; }
.import-dialog { width: 100%; max-width: 500px; max-height: 92dvh; display: flex; flex-direction: column; overflow: hidden; border-radius: 16px; background: var(--color-bg); box-shadow: 0 24px 80px rgb(0 0 0 / 25%); }
.import-header { display: flex; align-items: center; justify-content: space-between; padding: 12px 18px; border-bottom: 1px solid var(--color-line); }
.import-header h2 { display: flex; align-items: center; gap: 8px; margin: 0; font-size: 17px; font-weight: 600; }
.import-header svg, .action svg, .message svg, .filename svg { width: 17px; height: 17px; flex-shrink: 0; }
.icon-button { display: grid; place-items: center; width: 44px; height: 44px; }
.import-body { display: grid; gap: 10px; padding: 18px 22px; overflow-y: auto; }
.hint { margin: 0; font-size: 12px; color: var(--color-secondary); line-height: 1.6; }
.field-label { font-size: 13px; font-weight: 500; margin-top: 4px; }
input, select { width: 100%; min-height: 44px; font-size: 13px; color: var(--color-label); }
select { padding: 9px; border: 1px solid var(--color-line); border-radius: 8px; background: var(--color-bg); }
.order-preview { width: 100%; max-height: 240px; object-fit: contain; border-radius: 8px; background: var(--color-fill); }
.filename { display: flex; gap: 6px; align-items: center; margin: 0; font-size: 12px; overflow-wrap: anywhere; }
.message { display: flex; align-items: center; gap: 7px; margin: 0; padding: 10px; border-radius: 8px; font-size: 12px; line-height: 1.6; background: var(--color-fill); }
.error { color: var(--color-orange); }
.import-footer { display: flex; gap: 8px; justify-content: space-between; border-top: 1px solid var(--color-line); padding: 14px 22px; }
.action { min-height: 44px; padding: 9px 14px; border-radius: 8px; display: inline-flex; gap: 7px; align-items: center; justify-content: center; font-size: 13px; }
.primary { color: var(--color-white); background: var(--color-blue-button); }
.secondary { border: 1px solid var(--color-line); }
button:disabled, input:disabled, select:disabled { opacity: .45; cursor: default; }
.spinning { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .spinning { animation: none; } }
@media (max-width: 690px) { .import-scrim { padding: 12px; } .import-body { padding: 16px; } }
</style>
