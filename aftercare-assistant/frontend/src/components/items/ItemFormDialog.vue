<script setup lang="ts">
import { formatUserMessage } from '@/utils/user-messages'
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { X, Save, ArrowLeft, RefreshCw, ScanLine } from '@lucide/vue'
import ItemForm from './ItemForm.vue'
import type { ItemFormApi, FormMode } from '@/composables/useItemForm'
import type { InitStatus } from '@/stores/items'
import { isApiMode } from '@/config/data-mode'

const props = defineProps<{
  open: boolean
  mode: FormMode
  form: ItemFormApi
  storeStatus: InitStatus
  storeSaving: boolean
  storeError?: string | null
  revisionConflict?: boolean
}>()
const emit = defineEmits<{
  'update:open': [value: boolean]
  submit: []
  discard: []
  reloadLatest: []
  importOrder: []
}>()
const showConfirm = ref(false)
const dialogRef = ref<HTMLElement | null>(null)
const confirmRef = ref<HTMLElement | null>(null)
const isSubmitting = computed(() => props.storeSaving || props.form.submitStatus() === 'submitting')
const canSave = computed(() => !isSubmitting.value && props.storeStatus === 'ready')
const canClose = computed(() => !isSubmitting.value)
const dialogTitle = computed(() => props.mode === 'edit' ? '编辑物品' : '添加物品')
const submitLabel = computed(() => props.mode === 'edit' ? '保存修改' : '保存')
let previouslyFocused: HTMLElement | null = null
let confirmOrigin: HTMLElement | null = null
let exitPromise: Promise<boolean> | null = null
let resolveExit: ((allowed: boolean) => void) | null = null
let restoreBackground: (() => void) | null = null

function finishExit(allowed: boolean): void {
  showConfirm.value = false
  const resolve = resolveExit
  resolveExit = null
  exitPromise = null
  if (allowed) emit('discard')
  resolve?.(allowed)
}

// 路由守卫和弹窗关闭入口共用同一个确认流程。
function requestClose(): Promise<boolean> {
  if (!props.open) return Promise.resolve(true)
  if (isSubmitting.value) return Promise.resolve(false)
  if (!props.form.isDirty()) {
    emit('discard')
    return Promise.resolve(true)
  }
  if (exitPromise) return exitPromise
  confirmOrigin = document.activeElement instanceof HTMLElement ? document.activeElement : null
  exitPromise = new Promise((resolve) => { resolveExit = resolve })
  showConfirm.value = true
  void nextTick(() => {
    if (props.open && showConfirm.value) confirmRef.value?.querySelector<HTMLElement>('button')?.focus()
  })
  return exitPromise
}
defineExpose({ requestClose })

function tryClose(): void { void requestClose() }
function handleDiscard(): void { finishExit(true) }
function handleContinue(): void {
  finishExit(false)
  void nextTick(() => {
    if (props.open && !showConfirm.value) {
      if (confirmOrigin?.isConnected && !confirmOrigin.closest('[inert]')) confirmOrigin.focus()
      else document.getElementById('field-name')?.focus()
    }
  })
}
function handleSubmit(): void {
  if (canSave.value && !showConfirm.value) emit('submit')
}

async function switchToOrderImport(): Promise<void> {
  if (props.mode !== 'create' || !canSave.value || !isApiMode()) return
  if (await requestClose()) emit('importOrder')
}

function onKeydown(event: KeyboardEvent): void {
  if (!props.open) return
  if (event.key === 'Escape') {
    event.preventDefault()
    if (!isSubmitting.value) {
      if (showConfirm.value) handleContinue()
      else tryClose()
    }
    return
  }
  if (event.key !== 'Tab') return
  const container = showConfirm.value ? confirmRef.value : dialogRef.value
  if (!container) return
  const nodes = Array.from(container.querySelectorAll<HTMLElement>(
    'a[href],button,input,select,textarea,[tabindex]',
  )).filter(el => el.tabIndex >= 0 && !el.matches(':disabled') && !el.closest('[inert]') &&
    el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
  const first = nodes[0]
  const last = nodes[nodes.length - 1]
  if (!first || !last) {
    event.preventDefault()
    container.focus()
  } else if (!container.contains(document.activeElement) ||
    (event.shiftKey && document.activeElement === first) ||
    (!event.shiftKey && document.activeElement === last)) {
    event.preventDefault()
    if (event.shiftKey) last.focus()
    else first.focus()
  }
}

watch(() => props.open, (open) => {
  if (open) {
    previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const root = document.getElementById('app')
    const wasInert = root?.inert ?? false
    const overflow = document.body.style.overflow
    if (root) root.inert = true
    document.body.style.overflow = 'hidden'
    restoreBackground = () => {
      if (root) root.inert = wasInert
      document.body.style.overflow = overflow
    }
    document.addEventListener('keydown', onKeydown)
    void nextTick(() => {
      if (props.open && !showConfirm.value) document.getElementById('field-name')?.focus()
    })
  } else {
    finishExit(false)
    restoreBackground?.()
    restoreBackground = null
    document.removeEventListener('keydown', onKeydown)
    const target = previouslyFocused
    previouslyFocused = null
    void nextTick(() => {
      if (!props.open && target?.isConnected && !target.closest('[inert]')) target.focus()
    })
  }
}, { immediate: true })
onUnmounted(() => {
  finishExit(false)
  restoreBackground?.()
  document.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="scrim"
      role="dialog"
      aria-modal="true"
      aria-labelledby="dialog-title"
      @click.self="tryClose"
    >
      <div class="dialog" ref="dialogRef" tabindex="-1" :inert="showConfirm">
        <!-- 桌面端头部 -->
        <div class="dialog-header">
          <span class="dialog-title" id="dialog-title">{{ dialogTitle }}</span>
          <button
            type="button"
            class="dialog-close"
            :disabled="!canClose"
            :aria-label="canClose ? '关闭' : '保存中，请稍候'"
            @click="tryClose"
          >
            <X aria-hidden="true" />
          </button>
        </div>

        <!-- 手机端顶部工具栏 -->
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
          <span class="mobile-title">{{ dialogTitle }}</span>
          <button
            type="button"
            class="mobile-save"
            :disabled="!canSave"
            @click="handleSubmit"
          >
            <span v-if="isSubmitting">保存中</span>
            <span v-else>{{ submitLabel }}</span>
          </button>
        </div>

        <div class="dialog-body">
          <template v-if="mode === 'create' && isApiMode()">
            <button class="order-import-entry" type="button" :disabled="!canSave" @click="switchToOrderImport">
              <ScanLine aria-hidden="true" />
              <span><strong>上传订单识别</strong><small>自动读取名称、金额等，缺失信息可手动补全</small></span>
            </button>
            <p class="manual-heading">或手动填写</p>
          </template>
          <div v-if="storeStatus !== 'ready'" class="notice notice-warning">
            <p>
              <span v-if="storeStatus === 'loading'">{{ isApiMode() ? '正在连接服务端…' : '正在读取本地档案…' }}</span>
              <span v-else-if="storeStatus === 'idle'">正在初始化…</span>
              <span v-else-if="storeStatus === 'error'">档案未就绪，无法添加物品</span>
            </p>
          </div>

          <div v-if="form.submitError() || storeError" class="notice notice-error" role="alert">
            <p>{{ formatUserMessage(form.submitError() || storeError) }}</p>
            <button
              v-if="revisionConflict"
              type="button"
              class="btn btn-secondary btn-reload"
              @click="emit('reloadLatest')"
            >
              <RefreshCw aria-hidden="true" />
              重新获取最新资料
            </button>
          </div>

          <ItemForm
            :form="form"
            :submitting="isSubmitting"
            @submit="handleSubmit"
            @cancel="tryClose"
          />
        </div>

        <!-- 桌面端底部按钮 -->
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
            :disabled="!canSave"
            :aria-busy="isSubmitting"
            @click="handleSubmit"
          >
            <Save v-if="!isSubmitting" aria-hidden="true" />
            <span v-if="isSubmitting">保存中…</span>
            <span v-else>{{ submitLabel }}</span>
          </button>
        </div>
      </div>

      <!-- 退出确认弹窗 -->
      <div v-if="showConfirm" class="confirm-overlay" role="dialog" aria-modal="true" aria-labelledby="confirm-title">
        <div class="confirm-dialog" ref="confirmRef" tabindex="-1">
          <div class="confirm-header">
            <span class="confirm-title" id="confirm-title">放弃已填写的内容？</span>
          </div>
          <p class="confirm-text">离开后将丢失当前输入，无法恢复。</p>
          <div class="confirm-actions">
            <button type="button" class="btn btn-secondary" @click="handleContinue">继续填写</button>
            <button type="button" class="btn btn-orange" @click="handleDiscard">放弃修改</button>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.order-import-entry { display: flex; align-items: center; gap: 12px; width: 100%; min-height: 72px; padding: 13px; text-align: left; border: 1px solid var(--color-line); border-radius: 10px; background: var(--color-fill); }
.order-import-entry svg { width: 25px; height: 25px; color: var(--color-blue-button); flex-shrink: 0; }
.order-import-entry span { display: grid; gap: 5px; }
.order-import-entry strong { font-size: 14px; font-weight: 600; }
.order-import-entry small { font-size: 11px; line-height: 1.5; color: var(--color-secondary); }
.manual-heading { margin: 2px 0 0; color: var(--color-secondary); font-size: 12px; }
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
  gap: 12px;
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

.btn-orange {
  background: var(--color-orange);
  color: var(--color-white);
}

.btn-reload {
  margin-top: 8px;
  font-size: 11px;
  min-height: 36px;
}

.notice {
  padding: 9px 12px;
  border-radius: 8px;
  font-size: 11px;
  line-height: 1.5;
}

.notice-warning {
  background: var(--color-fill);
  color: var(--color-secondary);
}

.notice-error {
  background: var(--color-orange-fill);
  color: var(--color-orange);
}

.notice p {
  margin: 0;
}

/* 退出确认弹窗 */
.confirm-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.32);
  display: grid;
  place-items: center;
  padding: 24px;
  z-index: 110;
}

.confirm-dialog {
  width: 100%;
  max-width: 360px;
  background: var(--color-bg);
  border-radius: 16px;
  box-shadow: 0 24px 80px rgba(0, 0, 0, 0.25);
  padding: 22px;
}

.confirm-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.confirm-title {
  font-size: 16px;
  font-weight: 600;
}

.confirm-text {
  font-size: 12px;
  color: var(--color-secondary);
  margin: 0 0 16px;
  line-height: 1.5;
}

.confirm-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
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
