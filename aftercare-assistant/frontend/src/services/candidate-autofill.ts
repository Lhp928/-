import type { ExtractionFields, ExtractionStatus } from '@/types/extraction'

export function initialVerificationMode(canUseExtraction: boolean, startInManual = false): 'ai' | 'manual' {
  return canUseExtraction && !startInManual ? 'ai' : 'manual'
}

interface CandidateAutofillContext {
  enabled: boolean
  open: boolean
  mode: 'ai' | 'manual'
  itemId: string | null
  itemRevision: number | null
  expectedJobId: string | null
  jobId: string | null
  jobItemId: string | null
  jobRevision: number | null
  jobStatus: ExtractionStatus | null
  fields: ExtractionFields | null
}

/** 每次弹窗会话只接受一次同物品、同版本的指定成功任务。 */
export function createCandidateAutofill() {
  const appliedJobs = new Set<string>()
  return {
    reset() { appliedJobs.clear() },
    apply(context: CandidateAutofillContext, adopt: (fields: ExtractionFields) => void): boolean {
      if (!context.enabled || !context.open || context.mode !== 'ai' || !context.itemId || !context.itemRevision ||
        !context.expectedJobId || context.expectedJobId !== context.jobId || context.itemId !== context.jobItemId ||
        context.itemRevision !== context.jobRevision || context.jobStatus !== 'succeeded' || !context.fields ||
        appliedJobs.has(context.expectedJobId)) return false
      appliedJobs.add(context.expectedJobId)
      adopt(context.fields)
      return true
    },
  }
}
