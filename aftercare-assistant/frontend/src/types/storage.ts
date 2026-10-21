// 存储层类型：序列化结构与读写结果类型

import type { Item } from '@/types/item'


/** 存储 schema 版本号 */
export const STORAGE_VERSION = 1 as const

/** 序列化后的存储结构 */
export interface StorageSchema {
  v: typeof STORAGE_VERSION
  items: Item[]
}

/** 读取结果：成功时返回 items，失败时返回错误 */
export type ReadResult =
  | { ok: true; items: Item[] }
  | { ok: false; error: StorageError }

/** 写入结果 */
export type WriteResult =
  | { ok: true }
  | { ok: false; error: StorageError }

/** 存储错误类型 */
export type StorageErrorCode =
  | 'EMPTY'          // 首次使用（无存储数据）
  | 'PARSE_ERROR'    // JSON 解析失败
  | 'INVALID_SCHEMA' // 结构/版本不匹配
  | 'INVALID_ITEM'   // 单条数据校验失败
  | 'DUPLICATE_ID'   // 重复 ID
  | 'WRITE_ERROR'    // 写入异常
  | 'READ_ERROR'     // 读取异常

export interface StorageError {
  code: StorageErrorCode
  message: string
  /** 原始异常（可选） */
  cause?: unknown
}