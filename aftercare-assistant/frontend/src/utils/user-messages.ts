// 只转换展示提示，不修改原始任务、候选、原文依据或确认请求。
import type { ExtractionFields } from '@/types/extraction'

export const SPECIFICATION_MISSING_MESSAGE = '未提取到规格，请手动填写'

const fieldLabels: Record<string, string> = {
  product_name: '物品名称', name: '物品名称', product_model: '规格', model: '规格',
  category: '分类', merchant: '商家', amount: '实付金额', priceInCents: '实付金额',
  order_date: '购买日期', payment_date: '付款日期', delivery_date: '收货日期', purchaseDate: '购买日期',
  stated_expiry_date: '截止日期', deadline: '截止日期', warranty_duration_value: '保修时长',
  warranty_duration_unit: '保修时长', duration: '保修时长', warranty_start_date: '保修起始日期',
  warranty_start_basis: '保修起算说明', merchant_commitment: '售后承诺', commitment_conditions: '适用条件', quote: '售后承诺',
  expectedRevision: '资料版本', itemRevision: '资料版本', extractionJobId: '识别任务',
  usedSuggestionFields: '采用的识别结果', fileIds: '所选凭证', fileId: '凭证', itemId: '物品',
}
const fieldPattern = new RegExp(`\\b(?:${Object.keys(fieldLabels).sort((a, b) => b.length - a.length).join('|')})\\b`, 'g')
const failedRecognition = /未通过核验|缺少.*(?:依据|原文)|(?:规格|型号).*(?:未提取|无法提取|未识别)|(?:未提取|无法提取|未识别).*(?:规格|型号)|已置为未知|\bMISSING\b/

function messageLabel(message: string): string | null {
  const field = message.match(fieldPattern)?.[0]
  if (field) return fieldLabels[field] ?? null
  if (/型号|规格/.test(message)) return '规格'
  if (/金额|实付款/.test(message)) return '实付金额'
  if (/承诺|政策/.test(message)) return '售后承诺'
  if (/保修时长|时长候选/.test(message)) return '保修时长'
  if (/分类/.test(message)) return '分类'
  if (/购买日期/.test(message)) return '购买日期'
  if (/到期日期|截止日期/.test(message)) return '截止日期'
  return null
}

export function isSpecificationConflict(message: string): boolean {
  return messageLabel(message) === '规格' && hasConflict(message)
}

function hasConflict(message: string): boolean {
  return /冲突|\bCONFLICT\b/i.test(message) && !/无冲突|不存在冲突|没有冲突|未发现冲突|\bno conflict\b/i.test(message)
}

/** 服务端/历史缓存提示均在渲染时转换；保留网络未知结果及恢复操作等已有说明。 */
export function formatUserMessage(message: string | null | undefined): string {
  if (!message) return '操作未完成，请稍后重试。'
  const recoveryAt = message.search(/原图和待核对档案已保存|原图片已保留/)
  if (recoveryAt > 0) {
    const detail = message.slice(0, recoveryAt).replace(/[；。\s]+$/, '')
    return `${formatUserMessage(detail)} ${message.slice(recoveryAt)}`
  }
  const label = messageLabel(message)
  if (message === '字段必须为字符串') return '请填写文字内容。'
  if (/金额必须.*整数分或 null/.test(message)) return '请输入 0–999999.99 元以内的金额，未知时留空。'
  if (/承诺或适用条件缺失、无效或存在冲突/.test(message)) return '售后承诺或适用条件不完整，或存在冲突，请对照原图完整核对后填写。'
  if (hasConflict(message) && label && !/版本|资料版本|expectedRevision|itemRevision/.test(message)) {
    return `${label}信息存在冲突，请对照原图核对后${label === '分类' ? '手动选择' : '手动填写'}。`
  }
  if (failedRecognition.test(message)) {
    if (label === '规格') return SPECIFICATION_MISSING_MESSAGE
    if (label === '分类') return '未能确定分类，请手动选择。'
    if (/实付款原文缺失、遮挡/.test(message)) return '实付金额缺失、被遮挡或无法确认，请对照原图手动填写；不会用单价或到手价代替。'
    if (/超过500字|过长/.test(message) && label === '售后承诺') return '售后承诺和适用条件较长，请对照原图手动整理后填写，并保留完整适用条件。'
    if (label) return `未能可靠识别${label}，请对照原图手动填写。`
    return '部分内容未能可靠识别，请对照原图手动填写。'
  }
  if (/承诺条件无法完整核验/.test(message)) return '售后承诺的适用条件尚未确认，请对照原图完整填写。'
  if (/未返回完整政策分组/.test(message)) return '未识别完整的售后政策，请对照原图补充退货、价保及适用条件。'
  if (/提取任务不属于本次物品版本|查询返回了其他提取任务/.test(message)) return '识别结果与当前物品资料不一致，请重新识别或改为手动填写。'
  if (/提取原文引用了未选择的凭证/.test(message)) return '识别结果包含未选择的凭证，请重新选择图片并识别，或改为手动填写。'
  // 响应结构错误无法通过修改业务字段解决，不把 JSON/DTO 错误交给用户。
  if (/候选字段|原文引用\[|(?:提取|识别|导出)(?:任务|结果).*(?:不是|缺少|不合法|fields|warnings|result|error|status|createdAt|updatedAt)|(?:DeepSeek|LLM).*(?:结构|非法字段|fields|alternatives|status)|\b(?:JSON|DTO|schema|evidence|source_block_id|source_evidence_id|block_id)\b|字段.*(?:类型|结构|不是对象|不是数组|\b(?:value|quote|status|alternatives|reason)\b)|响应.*(?:requestId|data|对象)|\b(?:fields|result|error|fieldErrors)\.[A-Za-z]/i.test(message)) {
    if (/导出/.test(message)) return '导出结果暂时无法读取，请重新导出。'
    if (/提取|识别|候选|原文引用|字段|DeepSeek|LLM|OCR/i.test(message)) return '识别结果暂时无法读取，请重新识别或改为手动填写。'
    return '返回的数据暂时无法读取，请重新获取资料后重试。'
  }
  return message.replace(fieldPattern, field => fieldLabels[field] ?? field)
    .replace(/\bCONFLICT\b/g, '冲突').replace(/\bMISSING\b/g, '未识别').replace(/\bPENDING\b/g, '待核对')
}

export function formatExtractionWarnings(warnings: readonly string[], fields: ExtractionFields | null): string[] {
  const hasSpecificationConflict = warnings.some(isSpecificationConflict)
  const messages = warnings.filter(message => message.trim()).flatMap(message => {
    if (messageLabel(message) === '规格' && failedRecognition.test(message) && !isSpecificationConflict(message)) {
      if (hasSpecificationConflict) return []
      // 有效规格存在时，历史的一条缺失警告不能反过来声称本次规格为空。
      if (fields?.model.value !== null && fields?.model.value !== undefined) return ['请对照原图核对已识别的规格。']
    }
    return [formatUserMessage(message)]
  })
  return [...new Set(messages)]
}
