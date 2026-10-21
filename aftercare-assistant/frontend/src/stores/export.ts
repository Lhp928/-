// 导出任务独立状态：轮询、会话序号、幂等 key，不复制物品列表
//
// 复用提取任务的轮询基础：每 2 秒串行查询，仅界面可见时进行，
// 隐藏/离开/卸载/终态后停止。超过 120 秒显示提示，不自行改 failed。

import { ref, shallowRef, computed, onScopeDispose } from 'vue'
import { defineStore } from 'pinia'
import type { ExportJob, ExportStatus } from '@/types/export'
import type { JobError } from '@/types/extraction'
import type { ApiError } from '@/types/api'
import { createExport, fetchExportJob, fetchExportDownload } from '@/services/api/exports'
import { generateIdempotencyKey } from '@/services/http'
import { isApiMode } from '@/config/data-mode'
import { useTaskPolling } from '@/composables/useTaskPolling'

type JobOutcome = { ok: true; job: ExportJob } | { ok: false; error: ApiError }

interface CreateOperation {
  key: string
  itemId: string
  expectedRevision: number
  format: 'zip'
  selection: string
}

interface ReadTarget { id: string; itemId: string; revision: number | null }

const cancelled = (): { ok: false; error: ApiError } => ({
  ok: false, error: { code: 'NETWORK_ERROR', message: '请求已取消', status: 0 },
})
const invalidResponse = (message: string): ApiError => ({ code: 'BAD_REQUEST', message, status: 200 })
const localModeError = (): ApiError => ({
  code: 'BAD_REQUEST', message: '本地模式不支持导出，请切换到服务端模式', status: 0,
})

export const useExportStore = defineStore('export', () => {
  const jobId = ref<string | null>(null)
  const jobStatus = ref<ExportStatus | null>(null)
  const jobError = ref<JobError | null>(null)
  const jobItemRevision = ref<number | null>(null)
  const jobItemId = ref<string | null>(null)
  const jobCreatedAt = ref<string | null>(null)
  const jobExpiresAt = ref<string | null>(null)
  const creating = ref(false)
  const createError = ref<ApiError | null>(null)
  const downloading = ref(false)
  const downloadError = ref<ApiError | null>(null)

  const operation = shallowRef<CreateOperation | null>(null)
  const operationRevision = computed(() => operation.value?.expectedRevision ?? null)
  let knownJob: ExportJob | null = null
  let target: ReadTarget | null = null
  let sessionSeq = 0
  let downloadSeq = 0
  let waitStartedAt: number | null = null
  let createController: AbortController | null = null
  let downloadController: AbortController | null = null

  const isTerminal = () => jobStatus.value === 'succeeded' || jobStatus.value === 'failed'
  const {
    active, polling, pollError, elapsedMs, isLongWait, isVisible,
    updateElapsed, refreshWaitTimer, cancelReads, schedulePoll, readJob, retryPolling,
    setActive: setPollingActive, stopPolling: stopTaskPolling,
  } = useTaskPolling<ExportJob>({
    hasTarget: () => target !== null,
    isTerminal,
    getStartedAt: () => waitStartedAt,
    async read(signal) {
      if (!target) throw invalidResponse('缺少任务目标')
      const expected = { ...target }
      const job = await fetchExportJob(expected.id, signal)
      if (!matchesTarget(job, expected)) {
        throw invalidResponse('返回的任务与当前物品、任务或版本不一致')
      }
      return job
    },
    apply: applyJob,
  })

  function setActive(value: boolean): void {
    if (!value) cancelDownload()
    setPollingActive(value)
  }

  function stopPolling(): void {
    cancelDownload()
    stopTaskPolling()
  }

  function clearJob(): void {
    knownJob = null
    target = null
    jobId.value = null
    jobStatus.value = null
    jobError.value = null
    jobItemRevision.value = null
    jobItemId.value = null
    jobCreatedAt.value = null
    jobExpiresAt.value = null
    pollError.value = null
    waitStartedAt = null
    elapsedMs.value = 0
    isLongWait.value = false
  }

  function applyJob(job: ExportJob): void {
    if (jobId.value !== job.id || waitStartedAt === null) {
      const created = Date.parse(job.createdAt)
      waitStartedAt = Number.isFinite(created) ? Math.min(created, Date.now()) : Date.now()
    }
    knownJob = job
    target = { id: job.id, itemId: job.itemId, revision: job.itemRevision }
    jobId.value = job.id
    jobStatus.value = job.status
    jobError.value = job.error
    jobItemRevision.value = job.itemRevision
    jobItemId.value = job.itemId
    jobCreatedAt.value = job.createdAt
    jobExpiresAt.value = job.expiresAt
    updateElapsed()
    refreshWaitTimer()
  }

  function matchesTarget(job: ExportJob, expected: ReadTarget): boolean {
    return job.id === expected.id && job.itemId === expected.itemId &&
      (expected.revision === null || job.itemRevision === expected.revision)
  }

  async function startExport(
    itemId: string,
    expectedRevision: number,
  ): Promise<JobOutcome> {
    if (!isApiMode()) {
      const error = localModeError()
      createError.value = error
      return { ok: false, error }
    }
    if (creating.value) {
      return { ok: false, error: { code: 'REQUEST_IN_PROGRESS', message: '正在创建导出任务', status: 0 } }
    }
    if (!itemId || !Number.isSafeInteger(expectedRevision) || expectedRevision < 1) {
      const error: ApiError = { code: 'VALIDATION_ERROR', message: '请提供有效的物品版本', status: 422 }
      createError.value = error
      return { ok: false, error }
    }
    const selection = JSON.stringify({ itemId, format: 'zip' })
    if (target?.itemId === itemId && !isTerminal()) {
      if (knownJob) {
        schedulePoll()
        return { ok: true, job: knownJob }
      }
      return retryPolling()
    }
    if (!operation.value || operation.value.selection !== selection || isTerminal()) {
      operation.value = {
        key: generateIdempotencyKey(), itemId, expectedRevision,
        format: 'zip', selection,
      }
    }
    const currentOperation = operation.value
    cancelDownload()
    downloadError.value = null
    cancelReads()
    clearJob()
    const currentSession = ++sessionSeq
    creating.value = true
    createError.value = null
    const controller = new AbortController()
    createController = controller
    const isCurrent = () => currentSession === sessionSeq && createController === controller
    try {
      const job = await createExport(currentOperation.itemId, {
        expectedRevision: currentOperation.expectedRevision, format: 'zip',
      }, currentOperation.key, controller.signal)
      if (!isCurrent()) return cancelled()
      if (job.itemId !== currentOperation.itemId || job.itemRevision !== currentOperation.expectedRevision) {
        throw invalidResponse('返回的导出任务不属于本次物品版本')
      }
      applyJob(job)
      schedulePoll()
      return { ok: true, job }
    } catch (err) {
      if (!isCurrent()) return cancelled()
      const error = err as ApiError
      if (error.code === 'JOB_IN_PROGRESS' && typeof error.details?.jobId === 'string' && error.details.jobId) {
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

  function restartExport(itemId: string, expectedRevision: number): Promise<JobOutcome> {
    if (creating.value) return startExport(itemId, expectedRevision)
    operation.value = null
    return startExport(itemId, expectedRevision)
  }

  async function resumeJob(id: string, expectedItemId: string): Promise<JobOutcome> {
    if (!isApiMode()) return { ok: false, error: localModeError() }
    const sameTarget = target?.id === id && target.itemId === expectedItemId
    cancelDownload()
    downloadError.value = null
    cancelReads()
    sessionSeq++
    createController?.abort()
    createController = null
    creating.value = false
    createError.value = null
    if (!sameTarget) {
      clearJob()
      operation.value = null
    }
    target = { id, itemId: expectedItemId, revision: sameTarget ? jobItemRevision.value : null }
    jobId.value = id
    jobItemId.value = expectedItemId
    pollError.value = null
    return readJob()
  }

  // 下载归属独立于 GET 轮询；abort 之外还需序号，防止忽略取消的旧响应写回。
  async function download(): Promise<{ ok: true; blob: Blob; filename: string } | { ok: false; error: ApiError }> {
    if (!isApiMode()) return { ok: false, error: localModeError() }
    if (!jobId.value || jobStatus.value !== 'succeeded') {
      return { ok: false, error: { code: 'EXPORT_NOT_READY', message: '导出任务尚未完成，暂时无法下载', status: 409 } }
    }
    if (!active.value) return cancelled()
    if (downloading.value) {
      return { ok: false, error: { code: 'REQUEST_IN_PROGRESS', message: '正在下载中', status: 0 } }
    }
    const currentJobId = jobId.value
    const currentItemId = jobItemId.value
    const currentSession = sessionSeq
    const currentDownload = ++downloadSeq
    const controller = new AbortController()
    downloadController = controller
    downloadError.value = null
    downloading.value = true
    const isCurrent = () => currentSession === sessionSeq && currentDownload === downloadSeq &&
      downloadController === controller && active.value && !controller.signal.aborted &&
      jobId.value === currentJobId && jobItemId.value === currentItemId
    try {
      const { blob, filename } = await fetchExportDownload(currentJobId, controller.signal)
      if (!isCurrent()) return cancelled()
      return { ok: true, blob, filename }
    } catch (err) {
      if (!isCurrent()) return cancelled()
      const error = err as ApiError
      downloadError.value = error
      return { ok: false, error }
    } finally {
      if (isCurrent()) {
        downloadController = null
        downloading.value = false
      }
    }
  }

  function cancelDownload(): void {
    downloadSeq++
    downloadController?.abort()
    downloadController = null
    downloading.value = false
  }

  function reset(): void {
    cancelReads()
    cancelDownload()
    sessionSeq++
    createController?.abort()
    createController = null
    creating.value = false
    createError.value = null
    downloadError.value = null
    operation.value = null
    clearJob()
  }

  onScopeDispose(() => {
    active.value = false
    reset()
  })

  return {
    jobId, jobStatus, jobError, jobItemRevision, jobItemId, jobCreatedAt, jobExpiresAt,
    creating, createError, polling, pollError, elapsedMs, isLongWait, active,
    downloading, downloadError, operationRevision,
    startExport, restartExport, resumeJob, retryPolling, reset, stopPolling, setActive,
    download, cancelDownload,
  }
})
