// 提取任务独立状态：只保存服务端任务，不复制已保存物品或核对草稿。
import { ref, onScopeDispose } from 'vue'
import { defineStore } from 'pinia'
import type { ExtractionJob, ExtractionStatus, ExtractionResult, JobError } from '@/types/extraction'
import type { ApiError } from '@/types/api'
import { createExtraction, fetchExtractionJob } from '@/services/api/extractions'
import { generateIdempotencyKey } from '@/services/http'
import { isApiMode } from '@/config/data-mode'
import { useTaskPolling } from '@/composables/useTaskPolling'

type JobOutcome = { ok: true; job: ExtractionJob } | { ok: false; error: ApiError }
interface CreateOperation {
  key: string
  itemId: string
  expectedRevision: number
  fileIds: string[]
  selection: string
}
interface ReadTarget { id: string; itemId: string; revision: number | null }

const cancelled = (): JobOutcome => ({
  ok: false, error: { code: 'NETWORK_ERROR', message: '请求已取消', status: 0 },
})
const invalidResponse = (message: string): ApiError => ({ code: 'BAD_REQUEST', message, status: 200 })
const localModeError = (): ApiError => ({
  code: 'BAD_REQUEST', message: '本地模式不支持提取识别，请切换到服务端模式', status: 0,
})

export const useExtractionStore = defineStore('extraction', () => {
  const jobId = ref<string | null>(null)
  const jobStatus = ref<ExtractionStatus | null>(null)
  const jobResult = ref<ExtractionResult | null>(null)
  const jobError = ref<JobError | null>(null)
  const jobItemRevision = ref<number | null>(null)
  const jobItemId = ref<string | null>(null)
  const jobCreatedAt = ref<string | null>(null)
  const creating = ref(false)
  const createError = ref<ApiError | null>(null)

  let operation: CreateOperation | null = null
  let knownJob: ExtractionJob | null = null
  let target: ReadTarget | null = null
  let sessionSeq = 0
  let waitStartedAt: number | null = null
  let createController: AbortController | null = null

  const isTerminal = () => jobStatus.value === 'succeeded' || jobStatus.value === 'failed'
  const {
    active, polling, pollError, elapsedMs, isLongWait, isVisible,
    updateElapsed, refreshWaitTimer, cancelReads, schedulePoll, readJob, retryPolling,
    setActive: setPollingActive, stopPolling,
  } = useTaskPolling<ExtractionJob>({
    hasTarget: () => target !== null,
    isTerminal,
    getStartedAt: () => waitStartedAt,
    async read(signal) {
      if (!target) throw invalidResponse('缺少任务目标')
      const expected = { ...target }
      const job = await fetchExtractionJob(expected.id, signal)
      if (!matchesTarget(job, expected)) {
        throw invalidResponse('返回的任务与当前物品、任务或版本不一致')
      }
      return job
    },
    apply: applyJob,
  })

  const setActive = setPollingActive

  function clearJob(): void {
    knownJob = null
    target = null
    jobId.value = null
    jobStatus.value = null
    jobResult.value = null
    jobError.value = null
    jobItemRevision.value = null
    jobItemId.value = null
    jobCreatedAt.value = null
    pollError.value = null
    waitStartedAt = null
    elapsedMs.value = 0
    isLongWait.value = false
  }

  function applyJob(job: ExtractionJob): void {
    if (jobId.value !== job.id || waitStartedAt === null) {
      const created = Date.parse(job.createdAt)
      waitStartedAt = Number.isFinite(created) ? Math.min(created, Date.now()) : Date.now()
    }
    knownJob = job
    target = { id: job.id, itemId: job.itemId, revision: job.itemRevision }
    jobId.value = job.id
    jobStatus.value = job.status
    jobResult.value = job.result
    jobError.value = job.error
    jobItemRevision.value = job.itemRevision
    jobItemId.value = job.itemId
    jobCreatedAt.value = job.createdAt
    updateElapsed()
    refreshWaitTimer()
  }

  function matchesTarget(job: ExtractionJob, expected: ReadTarget): boolean {
    return job.id === expected.id && job.itemId === expected.itemId &&
      (expected.revision === null || job.itemRevision === expected.revision)
  }

  async function startExtraction(
    itemId: string,
    expectedRevision: number,
    fileIds: string[],
  ): Promise<JobOutcome> {
    if (!isApiMode()) {
      const error = localModeError()
      createError.value = error
      return { ok: false, error }
    }
    if (creating.value) {
      return { ok: false, error: { code: 'REQUEST_IN_PROGRESS', message: '正在创建提取任务', status: 0 } }
    }
    if (!itemId || !Number.isSafeInteger(expectedRevision) || expectedRevision < 1 ||
      fileIds.length < 1 || fileIds.length > 5 || fileIds.some(id => !id) || new Set(fileIds).size !== fileIds.length) {
      const error: ApiError = { code: 'VALIDATION_ERROR', message: '请选择同一物品的 1–5 张不同凭证，并获取有效版本', status: 422 }
      createError.value = error
      return { ok: false, error }
    }
    const selection = JSON.stringify({ itemId, fileIds: [...fileIds].sort() })
    // 已接受的非终态任务只恢复查询，不重复创建。失败/已完成后再次点击是新操作。
    if (operation?.selection === selection && target && !isTerminal()) {
      if (knownJob) {
        schedulePoll()
        return { ok: true, job: knownJob }
      }
      return retryPolling()
    }
    if (!operation || operation.selection !== selection || isTerminal()) {
      operation = {
        key: generateIdempotencyKey(), itemId, expectedRevision,
        fileIds: [...fileIds], selection,
      }
    }
    const currentOperation = operation
    cancelReads()
    clearJob()
    const currentSession = ++sessionSeq
    creating.value = true
    createError.value = null
    const controller = new AbortController()
    createController = controller
    const isCurrent = () => currentSession === sessionSeq && createController === controller
    try {
      const job = await createExtraction(currentOperation.itemId, {
        expectedRevision: currentOperation.expectedRevision, fileIds: [...currentOperation.fileIds],
      }, currentOperation.key, controller.signal)
      if (!isCurrent()) return cancelled()
      if (job.itemId !== currentOperation.itemId || job.itemRevision !== currentOperation.expectedRevision) {
        throw invalidResponse('返回的提取任务不属于本次物品版本')
      }
      applyJob(job)
      schedulePoll()
      return { ok: true, job }
    } catch (err) {
      if (!isCurrent()) return cancelled()
      const error = err as ApiError
      if (error.code === 'JOB_IN_PROGRESS' && typeof error.details?.jobId === 'string' && error.details.jobId) {
        // 保留恢复目标；查询失败后只重试 GET，绝不再次 POST。
        target = { id: error.details.jobId, itemId: currentOperation.itemId, revision: null }
        jobId.value = target.id
        jobItemId.value = target.itemId
        if (!isVisible()) return cancelled()
        const result = await readJob()
        if (!isCurrent()) return cancelled()
        return result
      }
      createError.value = error
      return { ok: false, error }
    } finally {
      if (isCurrent()) {
        createController = null
        creating.value = false
      }
    }
  }

  // 明确的“重新识别”：与网络未知结果的原操作重试分开。
  function restartExtraction(itemId: string, expectedRevision: number, fileIds: string[]): Promise<JobOutcome> {
    if (creating.value) return startExtraction(itemId, expectedRevision, fileIds)
    operation = null
    return startExtraction(itemId, expectedRevision, fileIds)
  }

  async function resumeJob(id: string, expectedItemId: string): Promise<JobOutcome> {
    if (!isApiMode()) return { ok: false, error: localModeError() }
    const sameTarget = target?.id === id && target.itemId === expectedItemId
    cancelReads()
    sessionSeq++
    createController?.abort()
    createController = null
    creating.value = false
    createError.value = null
    if (!sameTarget) {
      clearJob()
      operation = null
    }
    target = { id, itemId: expectedItemId, revision: sameTarget ? jobItemRevision.value : null }
    jobId.value = id
    jobItemId.value = expectedItemId
    pollError.value = null
    return readJob()
  }

  function reset(): void {
    cancelReads()
    sessionSeq++
    createController?.abort()
    createController = null
    creating.value = false
    createError.value = null
    operation = null
    clearJob()
  }

  onScopeDispose(() => {
    active.value = false
    reset()
  })

  return {
    jobId, jobStatus, jobResult, jobError, jobItemRevision, jobItemId, jobCreatedAt,
    creating, createError, polling, pollError, elapsedMs, isLongWait, active,
    startExtraction, restartExtraction, resumeJob, retryPolling, reset, stopPolling, setActive,
  }
})
