// AI 提取任务与用户核对类型（对应 docs/api-contract-v1.md 4.3、4.4）
//
// 与展示模型 Item 分离：候选字段包含 value + evidence + warnings。
// 确认请求包含完整九个字段、extractionJobId 和 usedSuggestionFields。

// ---------- 提取任务 ----------

export type ExtractionStatus = 'queued' | 'processing' | 'succeeded' | 'failed'

export interface EvidenceReference {
  fileId: string
  quote: string
}

export interface CandidateField {
  value: string | number | null
  evidence: EvidenceReference[]
}

export type CandidateFieldName =
  | 'name'
  | 'model'
  | 'category'
  | 'merchant'
  | 'priceInCents'
  | 'purchaseDate'
  | 'quote'
  | 'duration'
  | 'deadline'

export const CANDIDATE_FIELD_NAMES: CandidateFieldName[] = [
  'name',
  'model',
  'category',
  'merchant',
  'priceInCents',
  'purchaseDate',
  'quote',
  'duration',
  'deadline',
]

export interface ExtractionFields {
  name: CandidateField
  model: CandidateField
  category: CandidateField
  merchant: CandidateField
  priceInCents: CandidateField
  purchaseDate: CandidateField
  quote: CandidateField
  duration: CandidateField
  deadline: CandidateField
}

export interface ExtractionResult {
  fields: ExtractionFields
  warnings: string[]
}

export interface JobError {
  code: string
  message: string
}

export interface ExtractionJob {
  id: string
  itemId: string
  itemRevision: number
  status: ExtractionStatus
  result: ExtractionResult | null
  error: JobError | null
  createdAt: string
  updatedAt: string
}

// ---------- 提取请求 ----------

export interface ExtractionRequest {
  expectedRevision: number
  fileIds: string[]
}

// ---------- 确认请求 ----------

export interface ConfirmFields {
  name: string
  model: string
  category: string
  merchant: string
  priceInCents: number | null
  purchaseDate: string | null
  quote: string
  duration: string
  deadline: string | null
}

export interface ConfirmRequest {
  expectedRevision: number
  fields: ConfirmFields
  extractionJobId: string | null
  usedSuggestionFields: CandidateFieldName[]
}

// ---------- 核对表单草稿 ----------
// 与 ItemDraft 不同：包含 duration 和 deadline，金额/日期用字符串表达空值

export interface VerifyDraft {
  name: string
  model: string
  category: string
  merchant: string
  price: string
  date: string
  quote: string
  duration: string
  deadline: string
}

export type VerifyFieldKey = keyof VerifyDraft

export type VerifyFieldErrors = Partial<Record<VerifyFieldKey, string>>

// ---------- 候选采用标记 ----------
// 展示哪些字段被用户明确采用；采用值快照由 useVerifyForm 私有保存。
// usedSuggestionFields 只包含：用户明确采用、且最终值仍与候选一致的字段

export type AdoptedFields = Partial<Record<CandidateFieldName, boolean>>
