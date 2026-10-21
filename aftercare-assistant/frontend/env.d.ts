/// <reference types="vite/client" />
interface ImportMetaEnv {
  /** 数据模式：local 使用浏览器 localStorage，api 使用后端服务 */
  readonly VITE_DATA_MODE?: 'local' | 'api'
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
