<script setup lang="ts">
import { formatUserMessage } from '@/utils/user-messages'
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { X, ArrowLeft, ZoomIn, ZoomOut, RefreshCw } from '@lucide/vue'
import { useItemsStore } from '@/stores/items'
import { decodeImage } from '@/utils/decode-image'
import { useDialogLayer } from '@/composables/useDialogLayer'

const props = defineProps<{
  open: boolean
  itemId: string
  fileId: string
  fileName: string
}>()
const emit = defineEmits<{
  'update:open': [value: boolean]
}>()

const store = useItemsStore()

const loading = ref<boolean>(false)
const error = ref<string>('')
const blobUrl = ref<string>('')
const fitWindow = ref<boolean>(true)

const dialogRef = ref<HTMLElement | null>(null)

// 会话序号：关闭、换文件、卸载后递增，旧回调失效
let sessionSeq = 0
let abortController: AbortController | null = null

function releaseBlobUrl(): void {
  if (blobUrl.value) {
    const old = blobUrl.value
    blobUrl.value = ''
    void nextTick(() => URL.revokeObjectURL(old))
  }
}

function cancelRequest(): void {
  if (abortController) {
    abortController.abort()
    abortController = null
  }
}

async function loadImage(): Promise<void> {
  const seq = ++sessionSeq
  cancelRequest()
  releaseBlobUrl()
  error.value = ''
  loading.value = true

  const controller = new AbortController()
  abortController = controller

  const result = await store.getEvidenceBlob(props.itemId, props.fileId, controller.signal)

  if (seq !== sessionSeq) return

  if (!result.ok) {
    loading.value = false
    if (controller === abortController) abortController = null
    if (result.error.message !== '请求已取消') {
      error.value = result.error.message
    }
    return
  }

  const url = URL.createObjectURL(result.blob)

  const decodeOk = await decodeImage(url, controller.signal)
  if (seq !== sessionSeq) {
    URL.revokeObjectURL(url)
    return
  }

  loading.value = false
  if (controller === abortController) abortController = null
  if (!decodeOk) {
    URL.revokeObjectURL(url)
    error.value = '图片无法解码，可能已损坏'
    return
  }

  blobUrl.value = url
}

function handleRetry(): void {
  void loadImage()
}

function toggleFit(): void {
  fitWindow.value = !fitWindow.value
}

function tryClose(): void {
  sessionSeq++
  cancelRequest()
  releaseBlobUrl()
  loading.value = false
  error.value = ''
  emit('update:open', false)
}

const openRef = computed(() => props.open)
const { activate, deactivate } = useDialogLayer({
  open: openRef,
  containerRef: dialogRef,
  onEscape: tryClose,
  initialFocus: () => dialogRef.value,
})

watch(() => [props.open, props.itemId, props.fileId] as const, ([open], previous) => {
  if (open) {
    fitWindow.value = true
    if (!previous?.[0]) activate()
    void loadImage()
  } else {
    sessionSeq++
    cancelRequest()
    releaseBlobUrl()
    loading.value = false
    error.value = ''
    deactivate()
  }
}, { immediate: true })

onUnmounted(() => {
  sessionSeq++
  cancelRequest()
  releaseBlobUrl()
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="scrim"
      role="dialog"
      aria-modal="true"
      aria-labelledby="preview-dialog-title"
      @click.self="tryClose"
    >
      <div class="dialog" ref="dialogRef" tabindex="-1">
        <div class="dialog-header">
          <span class="dialog-title" id="preview-dialog-title">{{ fileName }}</span>
          <div class="header-actions">
            <button
              v-if="blobUrl"
              type="button"
              class="icon-action"
              :title="fitWindow ? '查看原尺寸' : '适应窗口'"
              :aria-label="fitWindow ? '查看原尺寸' : '适应窗口'"
              @click="toggleFit"
            >
              <ZoomIn v-if="fitWindow" aria-hidden="true" />
              <ZoomOut v-else aria-hidden="true" />
            </button>
            <button
              type="button"
              class="dialog-close"
              aria-label="关闭"
              @click="tryClose"
            >
              <X aria-hidden="true" />
            </button>
          </div>
        </div>

        <div class="mobile-header">
          <button type="button" class="mobile-back" @click="tryClose">
            <ArrowLeft aria-hidden="true" />
            <span>返回</span>
          </button>
          <span class="mobile-title">{{ fileName }}</span>
          <button
            v-if="blobUrl"
            type="button"
            class="mobile-action"
            :title="fitWindow ? '原尺寸' : '适应'"
            @click="toggleFit"
          >
            <ZoomIn v-if="fitWindow" aria-hidden="true" />
            <ZoomOut v-else aria-hidden="true" />
          </button>
        </div>

        <div class="dialog-body">
          <div v-if="loading" class="state-area">
            <p class="state-text">正在加载图片…</p>
          </div>

          <div v-else-if="error" class="state-area">
            <p class="state-text state-error">{{ formatUserMessage(error) }}</p>
            <button type="button" class="btn btn-secondary" @click="handleRetry">
              <RefreshCw aria-hidden="true" />
              重试
            </button>
          </div>

          <div v-else-if="blobUrl" class="image-area">
            <img
              :src="blobUrl"
              :alt="fileName"
              class="preview-img"
              :class="{ 'fit-window': fitWindow, 'original': !fitWindow }"
            />
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.scrim {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.85);
  display: grid;
  place-items: center;
  padding: 24px;
  z-index: 100;
}

.dialog {
  width: 100%;
  max-width: 720px;
  max-height: 90vh;
  background: var(--color-bg);
  border-radius: 16px;
  box-shadow: 0 24px 80px rgba(0, 0, 0, 0.4);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.dialog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 20px;
  border-bottom: 1px solid var(--color-line);
  flex-shrink: 0;
  gap: 8px;
}

.mobile-header {
  display: none;
}

.dialog-title {
  font-size: 13px;
  font-weight: 500;
  overflow-wrap: anywhere;
  min-width: 0;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.icon-action,
.dialog-close {
  width: 36px;
  height: 36px;
  border-radius: 7px;
  display: grid;
  place-items: center;
  color: var(--color-secondary);
}

.icon-action:hover,
.dialog-close:hover {
  background: var(--color-fill);
}

.dialog-body {
  flex: 1;
  overflow: auto;
  display: grid;
  place-items: center;
  min-height: 200px;
}

.state-area {
  display: grid;
  place-items: center;
  gap: 12px;
  padding: 40px 20px;
}

.state-text {
  font-size: 12px;
  color: var(--color-secondary);
  margin: 0;
}

.state-error {
  color: var(--color-orange);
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
}

.btn-secondary {
  border: 1px solid var(--color-line);
  background: var(--color-bg);
}

.image-area {
  width: 100%;
  height: 100%;
  display: grid;
  place-items: center;
  padding: 16px;
}

.preview-img.fit-window {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  border-radius: 8px;
}

.preview-img.original {
  object-fit: none;
  border-radius: 8px;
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

  .mobile-back :deep(svg) {
    width: 18px;
    height: 18px;
  }

  .mobile-title {
    font-size: 14px;
    font-weight: 600;
    overflow-wrap: anywhere;
    min-width: 0;
    flex: 1;
    text-align: center;
  }

  .mobile-action {
    width: 44px;
    height: 44px;
    border-radius: 7px;
    display: grid;
    place-items: center;
    color: var(--color-secondary);
    flex-shrink: 0;
  }

  .dialog-body {
    padding: 0;
  }
}
</style>
