// 提取与导出共用的 GET 生命周期；POST、任务归属校验与业务状态由各自 store 管理。
import { onScopeDispose, ref } from 'vue'
import type { ApiError } from '@/types/api'

const POLL_INTERVAL_MS = 2000
const LONG_WAIT_MS = 120000

type TaskOutcome<T> = { ok: true; job: T } | { ok: false; error: ApiError }
interface TaskPollingOptions<T> {
  hasTarget: () => boolean
  isTerminal: () => boolean
  getStartedAt: () => number | null
  read: (signal: AbortSignal) => Promise<T>
  apply: (job: T) => void
}

export function useTaskPolling<T>(options: TaskPollingOptions<T>) {
  const active = ref(false)
  const polling = ref(false)
  const pollError = ref<ApiError | null>(null)
  const elapsedMs = ref(0)
  const isLongWait = ref(false)
  let readSequence = 0
  let pollTimer: ReturnType<typeof setTimeout> | null = null
  let waitTimer: ReturnType<typeof setTimeout> | null = null
  let controller: AbortController | null = null

  const isVisible = () => active.value && (typeof document === 'undefined' || !document.hidden)
  const cancelled = (): TaskOutcome<T> => ({
    ok: false, error: { code: 'NETWORK_ERROR', message: '请求已取消', status: 0 },
  })

  function updateElapsed(): void {
    const startedAt = options.getStartedAt()
    elapsedMs.value = startedAt === null ? 0 : Math.max(0, Date.now() - startedAt)
    isLongWait.value = elapsedMs.value >= LONG_WAIT_MS
  }

  function refreshWaitTimer(): void {
    if (waitTimer !== null) clearTimeout(waitTimer)
    waitTimer = null
    updateElapsed()
    if (!isVisible() || options.isTerminal() || options.getStartedAt() === null || isLongWait.value) return
    waitTimer = setTimeout(() => {
      waitTimer = null
      updateElapsed()
    }, LONG_WAIT_MS - elapsedMs.value)
  }

  function cancelReads(): void {
    readSequence++
    if (pollTimer !== null) clearTimeout(pollTimer)
    if (waitTimer !== null) clearTimeout(waitTimer)
    pollTimer = null
    waitTimer = null
    controller?.abort()
    controller = null
    polling.value = false
  }

  function schedulePoll(): void {
    if (!isVisible() || options.isTerminal() || !options.hasTarget() || pollError.value) return
    if (pollTimer !== null || controller) return
    refreshWaitTimer()
    pollTimer = setTimeout(() => {
      pollTimer = null
      void readJob()
    }, POLL_INTERVAL_MS)
  }

  async function readJob(): Promise<TaskOutcome<T>> {
    if (!options.hasTarget() || !isVisible()) return cancelled()
    cancelReads()
    const currentRead = readSequence
    const currentController = new AbortController()
    controller = currentController
    polling.value = true
    refreshWaitTimer()
    const isCurrent = () => currentRead === readSequence && isVisible() &&
      !currentController.signal.aborted
    try {
      const job = await options.read(currentController.signal)
      if (!isCurrent()) return cancelled()
      options.apply(job)
      pollError.value = null
      return { ok: true, job }
    } catch (err) {
      if (!isCurrent()) return cancelled()
      const error = err as ApiError
      pollError.value = error
      return { ok: false, error }
    } finally {
      if (isCurrent()) {
        controller = null
        polling.value = false
        schedulePoll()
      }
    }
  }

  function setActive(value: boolean): void {
    if (active.value === value) return
    active.value = value
    if (!value) {
      cancelReads()
      return
    }
    refreshWaitTimer()
    if (isVisible() && options.hasTarget() && !options.isTerminal() && !pollError.value) void readJob()
  }

  function stopPolling(): void {
    setActive(false)
    cancelReads()
  }

  function retryPolling(): Promise<TaskOutcome<T>> {
    pollError.value = null
    return readJob()
  }

  function onVisibilityChange(): void {
    if (!isVisible()) cancelReads()
    else {
      refreshWaitTimer()
      if (options.hasTarget() && !options.isTerminal() && !pollError.value) void readJob()
    }
  }
  if (typeof document !== 'undefined') document.addEventListener('visibilitychange', onVisibilityChange)
  onScopeDispose(() => {
    active.value = false
    cancelReads()
    if (typeof document !== 'undefined') document.removeEventListener('visibilitychange', onVisibilityChange)
  })

  return {
    active, polling, pollError, elapsedMs, isLongWait, isVisible,
    updateElapsed, refreshWaitTimer, cancelReads, schedulePoll, readJob,
    setActive, stopPolling, retryPolling,
  }
}
