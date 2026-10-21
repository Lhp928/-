import type { EvidenceKind } from '@/types/item'
import { generateIdempotencyKey } from '@/services/http'

/** 单次弹层持有；File 不进入 store 或持久化。版本刷新不改变未知结果的请求。 */
export function createUploadOperation() {
  let current: Readonly<{
    key: string; itemId: string; file: File; kind: EvidenceKind; expectedRevision: number
  }> | null = null
  return {
    get(itemId: string, file: File, kind: EvidenceKind, expectedRevision: number) {
      if (!current || current.itemId !== itemId || current.file !== file || current.kind !== kind) {
        current = Object.freeze({ key: generateIdempotencyKey(), itemId, file, kind, expectedRevision })
      }
      return current
    },
    clear() { current = null },
  }
}
