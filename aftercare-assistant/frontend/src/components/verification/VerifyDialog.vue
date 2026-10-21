<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { X, ArrowLeft, Check, Loader2, AlertCircle, FileText, RefreshCw, WandSparkles, ClipboardCheck } from '@lucide/vue'
import type { Item } from '@/types/item'
import type { EvidenceFile } from '@/types/item'
import type { CandidateFieldName, ExtractionFields, VerifyFieldErrors } from '@/types/extraction'
import { CANDIDATE_FIELD_NAMES } from '@/types/extraction'
import { CATEGORY_OPTIONS } from '@/types/item-form'
import { isApiMode } from '@/config/data-mode'
import { useVerifyForm } from '@/composables/useVerifyForm'
import { useExtractionStore } from '@/stores/extraction'
import { useItemsStore } from '@/stores/items'
import { createConfirmationOperation } from '@/services/confirmation-operation'
import { createCandidateAutofill, initialVerificationMode } from '@/services/candidate-autofill'
import { centsToPriceLabel } from '@/utils/format'
import { formatUserMessage, formatExtractionWarnings, isSpecificationConflict, SPECIFICATION_MISSING_MESSAGE } from '@/utils/user-messages'

const props = defineProps<{
  open: boolean
  item: Item | null
  previewOpen?: boolean
  resumeError?: string | null
  autoFillCandidates?: boolean
  autoFillJobId?: string | null
  clearInitialName?: boolean
  startInManual?: boolean
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  confirmed: [item: Item]
  'preview-file': [file: EvidenceFile]
  'clear-job': []
}>()

const verifyForm = useVerifyForm()
const extractionStore = useExtractionStore()
const itemsStore = useItemsStore()

const dialogRef = ref<HTMLElement | null>(null)
const showConfirm = ref(false)
const confirmRef = ref<HTMLElement | null>(null)
const mode = ref<'ai' | 'manual'>('ai')
const selectedFileIds = ref<string[]>([])
const submitError = ref<string | null>(null)
const revisionConflict = ref(false)
const jobRevisionMismatch = ref(false)
const refreshing = ref(false)
const autoFillSourceJobId = ref<string | null>(null)
const candidateAutofill = createCandidateAutofill()
let session = 0
let targetItemId: string | null = null
let baseRevision: number | null = null

const fieldLabels: Record<CandidateFieldName, string> = {
  name: '物品名称',
  model: '型号/规格',
  category: '分类',
  merchant: '商家',
  priceInCents: '实付金额',
  purchaseDate: '购买日期',
  quote: '商家承诺',
  duration: '保修时长',
  deadline: '截止日期',
}


function formatCandidateValue(fieldName: CandidateFieldName, value: string | number | null): string {
  if (value === null) {
    return fieldName === 'model' && !hasModelConflict.value
      ? SPECIFICATION_MISSING_MESSAGE
      : fieldName === 'model' ? '存在冲突，请核对规格' : '未提取到'
  }
  if (fieldName === 'priceInCents') return centsToPriceLabel(value as number) ?? '未提取到'
  return String(value)
}

const isApi = computed(() => isApiMode())
const canUseExtraction = computed(() => isApi.value && props.item?.source !== 'sample' && (props.item?.files.length ?? 0) > 0)
const canConfirm = computed(() => isApi.value && !!props.item?.revision && !isSubmitting.value && !revisionConflict.value &&
  (mode.value === 'manual' || (!!hasExtractionResult.value && jobRevisionMatches.value)))
const isSubmitting = computed(() => itemsStore.confirming || extractionStore.creating || refreshing.value)
const canClose = computed(() => !isSubmitting.value)

const hasExtractionResult = computed(() => extractionStore.jobItemId === props.item?.id && extractionStore.jobStatus === 'succeeded' && extractionStore.jobResult)
const extractionFields = computed<ExtractionFields | null>(() => hasExtractionResult.value ? extractionStore.jobResult?.fields ?? null : null)
const hasModelConflict = computed(() => extractionStore.jobResult?.warnings.some(isSpecificationConflict) ?? false)
const displayWarnings = computed(() => formatExtractionWarnings(extractionStore.jobResult?.warnings ?? [], extractionFields.value))
const isJobTerminal = computed(() => extractionStore.jobStatus === 'succeeded' || extractionStore.jobStatus === 'failed')

const canStartExtraction = computed(() => {
  if (!canUseExtraction.value) return false
  if (isSubmitting.value || extractionStore.jobId) return false
  if (isJobTerminal.value && extractionStore.jobStatus === 'succeeded') return false
  return selectedFileIds.value.length >= 1 && selectedFileIds.value.length <= 5
})

const jobRevisionMatches = computed(() => {
  if (!extractionStore.jobId || !props.item?.revision) return true
  return extractionStore.jobItemRevision === props.item.revision
})

// 确认请求只在用户改变内容或明确结束旧操作时创建新快照。
const confirmation = createConfirmationOperation()
function clearConfirmKey(): void { confirmation.clear() }

// ---------- 弹层管理 ----------
let previouslyFocused: HTMLElement | null = null
let confirmOrigin: HTMLElement | null = null
let restoreBackground: (() => void) | null = null
let exitPromise: Promise<boolean> | null = null
let resolveExit: ((allowed: boolean) => void) | null = null

function finishExit(allowed: boolean): void {
  showConfirm.value = false
  const resolve = resolveExit
  resolveExit = null
  exitPromise = null
  if (allowed) emit('update:open', false)
  resolve?.(allowed)
}

function requestClose(): Promise<boolean> {
  if (!props.open) return Promise.resolve(true)
  if (isSubmitting.value) return Promise.resolve(false)
  if (!verifyForm.isDirty()) {
    emit('update:open', false)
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
defineExpose({ requestClose, isDirty: verifyForm.isDirty })

function tryClose(): void { void requestClose() }
function handleDiscard(): void { finishExit(true) }
function handleContinue(): void {
  finishExit(false)
  void nextTick(() => {
    if (confirmOrigin?.isConnected && !confirmOrigin.closest('[inert]')) confirmOrigin.focus()
    else document.getElementById('verify-field-name')?.focus()
  })
}

function onKeydown(event: KeyboardEvent): void {
  if (!props.open || props.previewOpen) return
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

// ---------- 打开/关闭 ----------
watch(() => [props.open, props.item?.id] as const, ([open, id], previous) => {
  if (open && previous?.[0]) {
    if (id && id !== targetItemId) {
      session++
      extractionStore.setActive(false)
      emit('update:open', false)
    }
    return
  }
  session++
  if (open) {
    candidateAutofill.reset()
    autoFillSourceJobId.value = props.autoFillJobId ?? null
    targetItemId = props.item?.id ?? null
    baseRevision = props.item?.revision ?? null
    if (props.item) {
      verifyForm.reset(props.item, { clearName: props.clearInitialName })
    }
    mode.value = initialVerificationMode(canUseExtraction.value, props.startInManual)
    selectedFileIds.value = []
    refreshing.value = false
    submitError.value = null
    revisionConflict.value = false
    jobRevisionMismatch.value = false
    clearConfirmKey()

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
      if (props.open && !showConfirm.value) document.getElementById('verify-field-name')?.focus()
    })
  } else {
    extractionStore.setActive(false)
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

watch(() => props.autoFillJobId, (jobId) => {
  if (props.open && props.autoFillCandidates) autoFillSourceJobId.value = jobId ?? null
})

watch(() => ({
  enabled: !!props.autoFillCandidates,
  open: props.open,
  mode: mode.value,
  itemId: props.item?.id ?? null,
  itemRevision: props.item?.revision ?? null,
  expectedJobId: autoFillSourceJobId.value,
  jobId: extractionStore.jobId,
  jobItemId: extractionStore.jobItemId,
  jobRevision: extractionStore.jobItemRevision,
  jobStatus: extractionStore.jobStatus,
  fields: extractionStore.jobResult?.fields ?? null,
}), (context) => {
  candidateAutofill.apply(context, verifyForm.adoptUntouched)
}, { immediate: true, flush: 'post' })

watch(() => [props.open, props.previewOpen, mode.value] as const, () => {
  extractionStore.setActive(props.open && !props.previewOpen && mode.value === 'ai')
}, { immediate: true })
watch(() => props.previewOpen, (open) => {
  if (!open && props.open) void nextTick(() => document.getElementById('verify-field-name')?.focus())
})

onUnmounted(() => {
  session++
  finishExit(false)
  restoreBackground?.()
  document.removeEventListener('keydown', onKeydown)
  extractionStore.setActive(false)
})

// ---------- 提取操作 ----------
async function handleStartExtraction(): Promise<void> {
  if (!props.item?.id || !props.item.revision) return
  if (!canStartExtraction.value) return

  submitError.value = null
  revisionConflict.value = false
  jobRevisionMismatch.value = false

  const seq = session
  const result = await extractionStore.startExtraction(
    props.item.id,
    props.item.revision,
    [...selectedFileIds.value],
  )

  if (seq !== session || !props.open) return
  if (result.ok) {
    if (props.autoFillCandidates) autoFillSourceJobId.value = result.job.id
  } else {
    revisionConflict.value = result.error.code === 'REVISION_CONFLICT'
    submitError.value = result.error.message
  }
}

function handleRetryExtraction(): void {
  if (isSubmitting.value) return
  extractionStore.reset()
  autoFillSourceJobId.value = null
  emit('clear-job')
  extractionStore.setActive(props.open && mode.value === 'ai')
  verifyForm.resetToManual()
  clearConfirmKey()
  selectedFileIds.value = []
  submitError.value = '请选择凭证，再发起新的提取任务。'
}

function handleRetryPolling(): void {
  extractionStore.retryPolling()
}

// ---------- 采用候选 ----------
function handleAdoptField(fieldName: CandidateFieldName): void {
  if (isSubmitting.value || !jobRevisionMatches.value || !extractionFields.value) return
  const candidate = extractionFields.value[fieldName]
  if (candidate.value === null) return
  verifyForm.adoptField(fieldName, candidate.value)
}

function handleAdoptAll(): void {
  if (isSubmitting.value || !jobRevisionMatches.value || !extractionFields.value) return
  verifyForm.adoptAll(extractionFields.value)
}

function handlePreviewEvidence(fileId: string): void {
  if (isSubmitting.value) return
  const file = props.item?.files.find(f => f.id === fileId)
  if (file) emit('preview-file', file)
}

// ---------- 转手动 ----------
function handleSwitchToManual(): void {
  if (isSubmitting.value || mode.value === 'manual') return
  mode.value = 'manual'
  clearConfirmKey()
  verifyForm.resetToManual()
  extractionStore.reset()
  autoFillSourceJobId.value = null
  emit('clear-job')
  jobRevisionMismatch.value = false
  revisionConflict.value = false
  submitError.value = null
}

// ---------- 确认提交 ----------
async function handleConfirm(): Promise<void> {
  if (!props.item?.id || !props.item.revision) return
  if (!canConfirm.value) return

  submitError.value = null
  revisionConflict.value = false

  if (!verifyForm.validate()) {
    await nextTick(() => {
      const firstError = document.querySelector('.verify-error:not([hidden])') as HTMLElement | null
      if (firstError) {
        const input = firstError.closest('.verify-field')?.querySelector('input, textarea, select') as HTMLElement | null
        if (input) input.focus()
      }
    })
    return
  }

  const confirmFields = verifyForm.getConfirmFields()
  if (!confirmFields) return

  const usedSuggestionFields = mode.value === 'ai' ? verifyForm.getUsedSuggestionFields(extractionFields.value) : []
  const extractionJobId = (mode.value === 'ai' && extractionStore.jobId && extractionStore.jobStatus === 'succeeded' && jobRevisionMatches.value)
    ? extractionStore.jobId
    : null

  if (mode.value === 'ai' && extractionStore.jobId && extractionStore.jobStatus === 'succeeded' && !jobRevisionMatches.value) {
    jobRevisionMismatch.value = true
    submitError.value = '提取任务版本与当前物品不一致，请重新识别或转为手动核对'
    return
  }

  const request = {
    expectedRevision: baseRevision ?? props.item.revision,
    fields: confirmFields,
    extractionJobId,
    usedSuggestionFields: usedSuggestionFields as CandidateFieldName[],
  }

  const operation = confirmation.get(props.item.id, request)
  const seq = session

  try {
    const result = await itemsStore.confirmItem(operation.itemId, operation.request, operation.key)
    if (seq !== session || !props.open) return
    if (result.ok) {
      clearConfirmKey()
      emit('confirmed', result.item)
    } else {
      const err = result.error

      if (err.code === 'VALIDATION_ERROR' && 'errors' in err && err.errors) {
        const mapped: VerifyFieldErrors = {}
        const unmatched: string[] = []
        for (const [key, value] of Object.entries(err.errors)) {
          if (Object.hasOwn(verifyForm.draft, key)) mapped[key as keyof VerifyFieldErrors] = value
          else unmatched.push(value)
        }
        verifyForm.setFieldErrors(mapped)
        // expectedRevision/extractionJobId 等请求级错误没有对应输入框，仍需可见。
        if (unmatched.length > 0 || Object.keys(mapped).length === 0) {
          submitError.value = [...new Set([err.message, ...unmatched])].filter(Boolean).join('；')
        }
        void nextTick(() => dialogRef.value?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus())
      } else if (err.code === 'REVISION_CONFLICT') {
        revisionConflict.value = true
        submitError.value = '物品已被修改，请重新获取最新资料后再试'
      } else {
        submitError.value = err.message
      }
    }
  } catch {
    if (seq !== session || !props.open) return
    submitError.value = '确认失败，请重试'
  }
}

async function handleReloadLatest(): Promise<void> {
  if (!targetItemId || isSubmitting.value) return
  const seq = session
  const rejectedCreation = extractionStore.createError?.code === 'REVISION_CONFLICT'
  refreshing.value = true
  const result = await itemsStore.reloadItem(targetItemId)
  if (seq !== session || !props.open) return
  refreshing.value = false
  if (result.ok) {
    // 明确的版本冲突已拒绝写入，此处允许用户发起新操作，保留全部草稿。
    baseRevision = result.item.revision ?? null
    if (rejectedCreation) {
      // 服务端明确拒绝的旧创建操作可以结束；未知网络结果仍须保留原快照。
      extractionStore.reset()
      extractionStore.setActive(props.open && mode.value === 'ai')
    }
    clearConfirmKey()
    revisionConflict.value = false
    jobRevisionMismatch.value = !jobRevisionMatches.value
    submitError.value = '已获取最新资料，草稿已保留。请检查后再确认；旧提取结果需要重新识别或明确转为手动核对。'
  } else {
    submitError.value = `获取最新资料失败：${result.error.message}`
  }
}

// ---------- 文件选择 ----------
function toggleFileId(fileId: string): void {
  if (isSubmitting.value) return
  const index = selectedFileIds.value.indexOf(fileId)
  if (index === -1) {
    if (selectedFileIds.value.length < 5) {
      selectedFileIds.value = [...selectedFileIds.value, fileId]
    }
  } else {
    selectedFileIds.value = selectedFileIds.value.filter(id => id !== fileId)
  }
}

const kindLabel: Record<string, string> = {
  receipt: '小票',
  warranty: '保修卡',
  chat: '聊天',
  screenshot: '截图',
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="scrim"
      role="dialog"
      :aria-modal="!previewOpen && !showConfirm"
      :inert="previewOpen"
      :aria-hidden="previewOpen || undefined"
      aria-labelledby="verify-title"
      @click.self="tryClose"
    >
      <div class="dialog" ref="dialogRef" tabindex="-1" :inert="showConfirm">
        <!-- 桌面端头部 -->
        <div class="dialog-header">
          <span class="dialog-title" id="verify-title">核对信息</span>
          <button
            type="button"
            class="dialog-close"
            :disabled="!canClose"
            :aria-label="canClose ? '关闭' : '处理中，请稍候'"
            @click="tryClose"
          >
            <X aria-hidden="true" />
          </button>
        </div>

        <!-- 手机端顶部工具栏 -->
        <div class="mobile-header">
          <button type="button" class="mobile-back" :disabled="!canClose" @click="tryClose">
            <ArrowLeft aria-hidden="true" />
            <span>返回</span>
          </button>
          <span class="mobile-title">核对信息</span>
          <button
            type="button"
            class="mobile-save"
            :disabled="!canConfirm"
            @click="handleConfirm"
          >
            <span v-if="itemsStore.confirming">确认中</span>
            <span v-else>确认</span>
          </button>
        </div>

        <div class="dialog-body">
          <div v-if="resumeError" class="notice notice-error" role="alert">{{ formatUserMessage(resumeError) }}</div>
          <!-- 错误提示 -->
          <div v-if="submitError" class="notice notice-error" role="alert">
            <p>{{ formatUserMessage(submitError) }}</p>
            <button v-if="revisionConflict" :disabled="refreshing" type="button" class="btn btn-secondary btn-reload" @click="handleReloadLatest">
              <RefreshCw aria-hidden="true" />
              重新获取最新资料
            </button>
          </div>

          <!-- 模式选择 -->
          <div class="mode-tabs">
            <button
              type="button"
              :class="['mode-tab', { active: mode === 'ai' }]"
              :disabled="!canUseExtraction || isSubmitting"
              @click="mode = 'ai'"
            >
              <WandSparkles aria-hidden="true" />
              AI 提取
            </button>
            <button
              type="button"
              :class="['mode-tab', { active: mode === 'manual' }]"
              :disabled="isSubmitting"
              @click="handleSwitchToManual"
            >
              <ClipboardCheck aria-hidden="true" />
              直接核对
            </button>
          </div>
          <p v-if="!isApi" class="mode-hint">本地模式不支持 AI 提取和确认核对，请切换到服务端模式。</p>
          <p v-else-if="item?.source === 'sample'" class="mode-hint">合成样本不支持 AI 提取，可直接核对。</p>

          <!-- AI 提取区域 -->
          <div v-if="mode === 'ai'" class="extraction-section">
            <!-- 文件选择 -->
            <div v-if="!extractionStore.jobId && !extractionStore.creating" class="file-selection">
              <p class="section-label">选择已上传凭证（1–5 张）</p>
              <p class="mode-hint">使用云端识别时，所选图片会发送到配置的 OCR 服务。请对照原图核对识别结果。</p>
              <div v-if="item && item.files.length > 0" class="file-list">
                <label
                  v-for="file in item.files"
                  :key="file.id"
                  class="file-option"
                  :class="{ checked: selectedFileIds.includes(file.id) }"
                >
                  <input
                    type="checkbox"
                    :checked="selectedFileIds.includes(file.id)"
                    :disabled="isSubmitting || (!selectedFileIds.includes(file.id) && selectedFileIds.length >= 5)"
                    @change="toggleFileId(file.id)"
                  />
                  <FileText aria-hidden="true" />
                  <span class="file-name">{{ file.name }}</span>
                  <span class="file-kind">{{ kindLabel[file.kind] ?? file.kind }}</span>
                </label>
              </div>
              <p v-else class="empty-hint">暂无已上传凭证，请先上传图片。</p>
              <button
                v-if="item && item.files.length > 0"
                type="button"
                class="btn btn-primary btn-extract"
                :disabled="!canStartExtraction"
                @click="handleStartExtraction"
              >
                <WandSparkles aria-hidden="true" />
                开始提取
              </button>
            </div>

            <!-- 创建中 -->
            <div v-if="extractionStore.creating" class="task-status" role="status">
              <Loader2 aria-hidden="true" class="spin" />
              <p>正在创建提取任务…</p>
            </div>

            <!-- 任务状态 -->
            <div v-if="extractionStore.jobId && !extractionStore.creating" class="task-status-area">
              <!-- queued / processing -->
              <div v-if="extractionStore.jobStatus === 'processing' || extractionStore.jobStatus === 'queued'" class="task-status" role="status">
                <Loader2 aria-hidden="true" class="spin" />
                <p v-if="extractionStore.jobStatus === 'queued'">排队中…</p>
                <p v-else>正在识别…</p>
                <p v-if="extractionStore.isLongWait" class="long-wait">仍在处理，可稍后查看</p>
              </div>

              <!-- 轮询失败 -->
              <div v-if="extractionStore.pollError" class="notice notice-error" role="alert">
                <p>读取任务状态失败：{{ formatUserMessage(extractionStore.pollError.message) }}</p>
                <button type="button" class="btn btn-secondary btn-retry" @click="handleRetryPolling">重试</button>
              </div>

              <!-- 提取失败 -->
              <div v-if="extractionStore.jobStatus === 'failed'" class="notice notice-error" role="alert">
                <AlertCircle aria-hidden="true" />
                <p>提取失败：{{ formatUserMessage(extractionStore.jobError?.message) }}</p>
                <button type="button" class="btn btn-secondary btn-retry" @click="handleRetryExtraction">重新提取</button>
                <button type="button" class="btn btn-secondary btn-retry" :disabled="isSubmitting" @click="handleSwitchToManual">改为手动填写</button>
              </div>

              <!-- 提取成功：候选字段 -->
              <div v-if="hasExtractionResult && extractionFields" class="candidate-section">
                <div class="candidate-header">
                  <p class="section-label">AI 候选字段</p>
                  <button type="button" class="btn btn-secondary btn-adopt-all" :disabled="isSubmitting || !jobRevisionMatches" @click="handleAdoptAll">
                    <Check aria-hidden="true" />
                    采用全部
                  </button>
                </div>

                <!-- warnings -->
                <div v-if="displayWarnings.length" class="warnings" role="alert">
                  <p v-for="warning in displayWarnings" :key="warning">{{ warning }}</p>
                </div>

                <!-- 版本不匹配警告 -->
                <div v-if="!jobRevisionMatches" class="notice notice-warning">
                  <p>提取任务版本与当前物品不一致，请重新识别或明确转为手动核对。</p>
                  <button type="button" class="btn btn-secondary btn-retry" :disabled="isSubmitting" @click="handleRetryExtraction">重新识别</button>
                  <button type="button" class="btn btn-secondary btn-retry" :disabled="isSubmitting" @click="handleSwitchToManual">转为手动核对</button>
                </div>

                <!-- 候选字段列表 -->
                <div class="candidate-list">
                  <div
                    v-for="fieldName in CANDIDATE_FIELD_NAMES"
                    :key="fieldName"
                    class="candidate-field"
                    :class="{ adopted: verifyForm.adopted[fieldName] }"
                  >
                    <div class="candidate-label">{{ fieldLabels[fieldName] }}</div>
                    <div class="candidate-value">
                      <span class="value-text">{{ formatCandidateValue(fieldName, extractionFields[fieldName].value) }}</span>
                      <button
                        v-if="extractionFields[fieldName].value !== null && !verifyForm.adopted[fieldName]"
                        type="button"
                        class="btn-adopt"
                        :disabled="isSubmitting || !jobRevisionMatches" @click="handleAdoptField(fieldName)"
                      >
                        采用
                      </button>
                      <Check v-if="verifyForm.adopted[fieldName]" aria-hidden="true" class="adopted-icon" />
                    </div>
                    <!-- 原文引用 -->
                    <div
                      v-if="extractionFields[fieldName].evidence.length > 0"
                      class="evidence-list"
                    >
                      <div
                        v-for="(ev, i) in extractionFields[fieldName].evidence"
                        :key="i"
                        class="evidence-item"
                      >
                        <blockquote class="evidence-quote">{{ ev.quote }}</blockquote>
                        <button
                          type="button"
                          class="evidence-link"
                          @click="handlePreviewEvidence(ev.fileId)"
                        >
                          查看原图
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- 核对表单 -->
          <div class="verify-form">
            <p class="section-label">确认信息</p>
            <p v-if="autoFillCandidates && mode === 'ai'" class="form-disclaimer">识别结果会填入尚未编辑的字段，空白处可手动补充。请核对后再确认。</p>
            <p class="form-disclaimer">已核对表示用户已核对当前信息，不代表商家确认、凭证鉴真或法律结论。允许部分字段未知。</p>

            <!-- 物品名称 -->
            <div class="verify-field">
              <label class="field-label" for="verify-field-name">
                物品名称 <span class="required">必填</span>
              </label>
              <textarea
                id="verify-field-name" :aria-describedby="verifyForm.errors.name ? 'verify-error-name' : undefined"
                class="field-input field-input--name"
                :class="{ 'field-input--error': verifyForm.errors.name }"
                :value="verifyForm.draft.name"
                :disabled="isSubmitting"
                maxlength="60"
                rows="3"
                :aria-invalid="verifyForm.errors.name ? 'true' : 'false'"
                @input="verifyForm.updateField('name', ($event.target as HTMLTextAreaElement).value)"
              />
              <div id="verify-error-name" v-if="verifyForm.errors.name" class="verify-error" role="alert">{{ formatUserMessage(verifyForm.errors.name) }}</div>
            </div>

            <!-- 型号 -->
            <div class="verify-field">
              <label class="field-label" for="verify-field-model">型号/规格</label>
              <input
                id="verify-field-model" :aria-describedby="verifyForm.errors.model ? 'verify-error-model' : undefined" :aria-invalid="!!verifyForm.errors.model"
                class="field-input"
                :class="{ 'field-input--error': verifyForm.errors.model }"
                type="text"
                :value="verifyForm.draft.model"
                :disabled="isSubmitting"
                maxlength="60"
                @input="verifyForm.updateField('model', ($event.target as HTMLInputElement).value)"
              />
              <div id="verify-error-model" v-if="verifyForm.errors.model" class="verify-error" role="alert">{{ formatUserMessage(verifyForm.errors.model) }}</div>
            </div>

            <!-- 分类 -->
            <div class="verify-field">
              <label class="field-label" for="verify-field-category">分类</label>
              <select
                id="verify-field-category" :aria-describedby="verifyForm.errors.category ? 'verify-error-category' : undefined" :aria-invalid="!!verifyForm.errors.category"
                class="field-input"
                :class="{ 'field-input--error': verifyForm.errors.category }"
                :value="verifyForm.draft.category"
                :disabled="isSubmitting"
                @change="verifyForm.updateField('category', ($event.target as HTMLSelectElement).value)"
              >
                <option v-for="cat in CATEGORY_OPTIONS" :key="cat" :value="cat">{{ cat }}</option>
              </select>
              <div id="verify-error-category" v-if="verifyForm.errors.category" class="verify-error" role="alert">{{ formatUserMessage(verifyForm.errors.category) }}</div>
            </div>

            <!-- 商家 -->
            <div class="verify-field">
              <label class="field-label" for="verify-field-merchant">商家</label>
              <input
                id="verify-field-merchant" :aria-describedby="verifyForm.errors.merchant ? 'verify-error-merchant' : undefined" :aria-invalid="!!verifyForm.errors.merchant"
                class="field-input"
                :class="{ 'field-input--error': verifyForm.errors.merchant }"
                type="text"
                :value="verifyForm.draft.merchant"
                :disabled="isSubmitting"
                maxlength="60"
                @input="verifyForm.updateField('merchant', ($event.target as HTMLInputElement).value)"
              />
              <div id="verify-error-merchant" v-if="verifyForm.errors.merchant" class="verify-error" role="alert">{{ formatUserMessage(verifyForm.errors.merchant) }}</div>
            </div>

            <!-- 金额 -->
            <div class="verify-field">
              <label class="field-label" for="verify-field-price">实付金额</label>
              <input
                id="verify-field-price" :aria-describedby="verifyForm.errors.price ? 'verify-error-price' : undefined" :aria-invalid="!!verifyForm.errors.price"
                class="field-input"
                :class="{ 'field-input--error': verifyForm.errors.price }"
                type="text"
                inputmode="decimal"
                :value="verifyForm.draft.price"
                :disabled="isSubmitting"
                placeholder="未知"
                @input="verifyForm.updateField('price', ($event.target as HTMLInputElement).value)"
              />
              <div id="verify-error-price" v-if="verifyForm.errors.price" class="verify-error" role="alert">{{ formatUserMessage(verifyForm.errors.price) }}</div>
            </div>

            <!-- 购买日期 -->
            <div class="verify-field">
              <label class="field-label" for="verify-field-date">购买日期</label>
              <input
                id="verify-field-date" :aria-describedby="verifyForm.errors.date ? 'verify-error-date' : undefined" :aria-invalid="!!verifyForm.errors.date"
                class="field-input"
                :class="{ 'field-input--error': verifyForm.errors.date }"
                type="date"
                :value="verifyForm.draft.date"
                :disabled="isSubmitting"
                @input="verifyForm.updateField('date', ($event.target as HTMLInputElement).value)"
              />
              <div id="verify-error-date" v-if="verifyForm.errors.date" class="verify-error" role="alert">{{ formatUserMessage(verifyForm.errors.date) }}</div>
            </div>

            <!-- 商家承诺 -->
            <div class="verify-field">
              <label class="field-label" for="verify-field-quote">商家承诺</label>
              <textarea
                id="verify-field-quote" :aria-describedby="verifyForm.errors.quote ? 'verify-error-quote' : undefined" :aria-invalid="!!verifyForm.errors.quote"
                class="field-input"
                :class="{ 'field-input--error': verifyForm.errors.quote }"
                :value="verifyForm.draft.quote"
                :disabled="isSubmitting"
                maxlength="500"
                rows="2"
                style="resize:vertical;min-height:60px;"
                @input="verifyForm.updateField('quote', ($event.target as HTMLTextAreaElement).value)"
              />
              <div id="verify-error-quote" v-if="verifyForm.errors.quote" class="verify-error" role="alert">{{ formatUserMessage(verifyForm.errors.quote) }}</div>
            </div>

            <!-- 保修时长 -->
            <div class="verify-field">
              <label class="field-label" for="verify-field-duration">保修时长</label>
              <input
                id="verify-field-duration" :aria-describedby="verifyForm.errors.duration ? 'verify-error-duration' : undefined" :aria-invalid="!!verifyForm.errors.duration"
                class="field-input"
                :class="{ 'field-input--error': verifyForm.errors.duration }"
                type="text"
                :value="verifyForm.draft.duration"
                :disabled="isSubmitting"
                maxlength="120"
                placeholder="如：12 个月"
                @input="verifyForm.updateField('duration', ($event.target as HTMLInputElement).value)"
              />
              <div id="verify-error-duration" v-if="verifyForm.errors.duration" class="verify-error" role="alert">{{ formatUserMessage(verifyForm.errors.duration) }}</div>
            </div>

            <!-- 截止日期 -->
            <div class="verify-field">
              <label class="field-label" for="verify-field-deadline">截止日期</label>
              <input
                id="verify-field-deadline" :aria-describedby="verifyForm.errors.deadline ? 'verify-error-deadline' : undefined" :aria-invalid="!!verifyForm.errors.deadline"
                class="field-input"
                :class="{ 'field-input--error': verifyForm.errors.deadline }"
                type="date"
                :value="verifyForm.draft.deadline"
                :disabled="isSubmitting"
                @input="verifyForm.updateField('deadline', ($event.target as HTMLInputElement).value)"
              />
              <div id="verify-error-deadline" v-if="verifyForm.errors.deadline" class="verify-error" role="alert">{{ formatUserMessage(verifyForm.errors.deadline) }}</div>
              <div class="field-hint">仅填写凭证明确写出的截止日期，不根据保修时长推算。</div>
            </div>
          </div>
        </div>

        <!-- 桌面端底部按钮 -->
        <div class="dialog-footer">
          <button type="button" class="btn btn-secondary" :disabled="!canClose" @click="tryClose">取消</button>
          <button
            type="button"
            class="btn btn-primary"
            :disabled="!canConfirm"
            :aria-busy="itemsStore.confirming"
            @click="handleConfirm"
          >
            <Check v-if="!itemsStore.confirming" aria-hidden="true" />
            <span v-if="itemsStore.confirming">确认中…</span>
            <span v-else>确认信息</span>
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
  max-width: 520px;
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
.dialog-close:disabled { opacity: 0.4; cursor: default; }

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

.btn-secondary { border: 1px solid var(--color-line); background: var(--color-bg); }
.btn-primary { background: var(--color-blue-button); border-color: var(--color-blue-button); color: var(--color-white); }
.btn-primary:disabled { opacity: 0.4; cursor: default; }
.btn-orange { background: var(--color-orange); color: var(--color-white); }
.btn-reload, .btn-retry { margin-top: 8px; font-size: 11px; min-height: 36px; }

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

/* 模式选择 */
.mode-tabs {
  display: flex;
  gap: 8px;
}

.mode-tab {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 10px;
  border: 1px solid var(--color-line);
  border-radius: 8px;
  font-size: 12px;
  color: var(--color-secondary);
  min-height: 44px;
}

.mode-tab.active {
  border-color: var(--color-blue-button);
  color: var(--color-blue-button);
  background: var(--color-blue-fill, var(--color-fill));
}

.mode-tab:disabled { opacity: 0.4; cursor: default; }
.mode-tab :deep(svg) { width: 15px; height: 15px; }

.mode-hint {
  font-size: 10px;
  color: var(--color-secondary);
  margin: 0;
}

/* 提取区域 */
.extraction-section {
  display: grid;
  gap: 12px;
}

.section-label {
  font-size: 11px;
  font-weight: 550;
  color: var(--color-label);
  margin: 0;
}

.file-selection {
  display: grid;
  gap: 8px;
}

.file-list {
  display: grid;
  gap: 4px;
}

.file-option {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--color-line);
  border-radius: 8px;
  cursor: pointer;
  min-height: 44px;
}

.file-option:hover { background: var(--color-fill); }
.file-option.checked { border-color: var(--color-blue-button); }

.file-option input { width: 18px; height: 18px; }
.file-option :deep(svg) { width: 16px; height: 16px; color: var(--color-secondary); }

.file-name { font-size: 12px; flex: 1; min-width: 0; overflow-wrap: anywhere; }
.file-kind { font-size: 10px; color: var(--color-secondary); }

.empty-hint { font-size: 11px; color: var(--color-secondary); margin: 0; }

.btn-extract { width: 100%; }

/* 任务状态 */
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
.task-status .long-wait { font-size: 10px; margin-top: 4px; }

.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }

.task-status-area { display: grid; gap: 12px; }

/* 候选字段 */
.candidate-section { display: grid; gap: 10px; }

.candidate-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.btn-adopt-all { font-size: 11px; min-height: 36px; }

.warnings {
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--color-orange-fill);
  font-size: 10px;
  color: var(--color-orange);
  line-height: 1.6;
}

.warnings p { margin: 0; }

.candidate-list { display: grid; gap: 8px; }

.candidate-field {
  padding: 10px 12px;
  border: 1px solid var(--color-line);
  border-radius: 8px;
  display: grid;
  gap: 4px;
}

.candidate-field.adopted { border-color: var(--color-green, var(--color-blue-button)); }

.candidate-label { font-size: 10px; color: var(--color-secondary); }

.candidate-value {
  display: flex;
  align-items: center;
  gap: 8px;
}

.value-text { font-size: 12px; flex: 1; min-width: 0; overflow-wrap: anywhere; }

.btn-adopt {
  font-size: 10px;
  padding: 4px 10px;
  border: 1px solid var(--color-line);
  border-radius: 5px;
  min-height: 28px;
  color: var(--color-blue-button);
}

.adopted-icon { width: 14px; height: 14px; color: var(--color-green, var(--color-blue-button)); }

.evidence-list { display: grid; gap: 4px; margin-top: 4px; }

.evidence-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  flex-wrap: wrap;
}

.evidence-quote {
  font-size: 10px;
  color: var(--color-secondary);
  margin: 0;
  padding: 4px 8px;
  background: var(--color-fill);
  border-radius: 4px;
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}

.evidence-link {
  font-size: 10px;
  color: var(--color-blue-button);
  padding: 4px 8px;
  min-height: 28px;
}

/* 核对表单 */
.verify-form { display: grid; gap: 10px; }

.form-disclaimer {
  font-size: 10px;
  color: var(--color-secondary);
  margin: 0;
  line-height: 1.5;
}

.verify-field { display: grid; gap: 5px; }

.field-label {
  font-size: 11px;
  font-weight: 550;
  color: var(--color-label);
  display: flex;
  align-items: center;
  gap: 4px;
}

.field-label .required { color: var(--color-orange); font-size: 10px; }

.field-input {
  width: 100%;
  padding: 9px 10px;
  border: 1px solid var(--color-line);
  border-radius: 7px;
  background: var(--color-bg);
  font-size: 13px;
  color: var(--color-label);
  box-shadow: 0 1px 2px var(--color-shadow) inset;
  transition: border-color 0.15s;
}

.field-input:focus {
  border-color: var(--color-blue);
  outline: none;
  box-shadow: 0 0 0 1px var(--color-blue);
}

.field-input--name {
  field-sizing: content;
  min-height: 60px;
  line-height: 1.5;
  overflow-wrap: anywhere;
  resize: vertical;
}

.field-input--error { border-color: var(--color-orange); }
.field-input:disabled { opacity: 0.6; }

.verify-error {
  font-size: 10px;
  color: var(--color-orange);
  margin-top: 2px;
  line-height: 1.5;
}

.field-hint {
  font-size: 10px;
  color: var(--color-secondary);
  margin-top: 2px;
  line-height: 1.4;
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

.confirm-title { font-size: 16px; font-weight: 600; }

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

  .mobile-save {
    font-size: 13px;
    color: var(--color-blue-button);
    min-height: 44px;
    padding: 0 8px;
    font-weight: 500;
  }

  .mobile-save:disabled { opacity: 0.4; }

  .dialog-body { padding: 16px 18px; flex: 1; overflow-y: auto; }
  .dialog-footer { padding: 12px 18px 22px; }
  .field-input { font-size: 16px; }
  .btn-adopt, .btn-adopt-all, .evidence-link, .btn-reload, .btn-retry { min-height: 44px; }
  .btn-adopt, .evidence-link { min-width: 44px; }
}

@media (max-width: 390px) {
  .dialog-body { padding: 14px 16px 12px; }
  .dialog-footer { padding: 10px 16px 18px; }
  .mode-tabs { gap: 4px; }
}
</style>
