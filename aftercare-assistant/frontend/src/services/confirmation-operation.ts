import type { ConfirmRequest } from '@/types/extraction'
import { generateIdempotencyKey } from './http'

/** 网络结果不确定时保留整个确认请求；版本刷新不会改写原操作。 */
export function createConfirmationOperation() {
  let current: { identity: string; itemId: string; key: string; request: ConfirmRequest } | null = null
  return {
    get(itemId: string, request: ConfirmRequest) {
      const identity = JSON.stringify({ itemId, fields: request.fields,
        extractionJobId: request.extractionJobId, usedSuggestionFields: request.usedSuggestionFields })
      if (!current || identity !== current.identity) {
        current = {
          identity, itemId, key: generateIdempotencyKey(),
          request: { ...request, fields: { ...request.fields }, usedSuggestionFields: [...request.usedSuggestionFields] },
        }
      }
      // 不向调用方暴露可变的内部快照。
      return { itemId: current.itemId, key: current.key, request: {
        ...current.request, fields: { ...current.request.fields }, usedSuggestionFields: [...current.request.usedSuggestionFields],
      } }
    },
    clear() { current = null },
  }
}
