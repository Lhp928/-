// 数据模式：local 使用浏览器 localStorage，api 使用后端服务
//
// 通过 VITE_DATA_MODE 环境变量切换，默认 local。
// storage-check.mjs 通过 jiti 加载本模块时 import.meta.env 为 undefined，
// 因此做安全回退。

export type DataMode = 'local' | 'api'

function readDataMode(): DataMode {
  if (typeof globalThis !== 'undefined' && (globalThis as { __FORCE_DATA_MODE?: string }).__FORCE_DATA_MODE === 'api') {
    return 'api'
  }
  const raw = (import.meta as { env?: Record<string, string | undefined> }).env?.VITE_DATA_MODE
  if (raw === 'api') return 'api'
  return 'local'
}

export const dataMode: DataMode = readDataMode()

export function isApiMode(): boolean {
  return dataMode === 'api'
}

export function isLocalMode(): boolean {
  return dataMode === 'local'
}