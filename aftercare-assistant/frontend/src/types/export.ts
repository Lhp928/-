// 证据 ZIP 导出任务类型（对应 docs/api-contract-v1.md 4.5）

import type { JobError } from './extraction'

export type ExportStatus = 'queued' | 'processing' | 'succeeded' | 'failed'

export interface ExportRequest {
  expectedRevision: number
  format: 'zip'
}

export interface ExportJob {
  id: string
  itemId: string
  itemRevision: number
  status: ExportStatus
  error: JobError | null
  createdAt: string
  updatedAt: string
  expiresAt: string | null
}

export interface ExportDownload {
  blob: Blob
  filename: string
}
