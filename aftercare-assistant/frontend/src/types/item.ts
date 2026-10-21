// 核对状态：pending（待补充）/ confirmed（已核对）
// 注意：confirmed 仅表示用户已核对当前信息，不保证所有字段齐全。
export type ItemStatus = 'pending' | 'confirmed'

// 数据来源：合成样本 / 手动录入
export type ItemSource = 'sample' | 'manual'

// 列表缩略图图标标识（映射 @lucide/vue 图标组件）
export type IconKind = 'headphones' | 'coffee' | 'lamp-desk' | 'keyboard' | 'package'

// 产品示意图类型标识（映射本地 CSS 绘图形，不承载 HTML）
export type ArtKind = 'headphones' | 'coffee' | 'lamp' | 'keyboard' | 'generic'

// 凭证类别
export type EvidenceKind = 'receipt' | 'warranty' | 'chat' | 'screenshot'

// 凭证（只读合成样本）
export interface EvidenceFile {
  /** 稳定唯一标识 */
  id: string
  /** 展示文件名，如「订单截图.jpg」 */
  name: string
  /** 凭证类别 */
  kind: EvidenceKind
  /** MIME 类型（API 模式有值，本地样本可选） */
  mimeType?: string
  /** 文件字节数（API 模式有值） */
  sizeBytes?: number
  /** SHA-256 指纹（API 模式有值） */
  sha256?: string
  /** 上传时间 UTC 时间戳（API 模式有值） */
  uploadedAt?: string
}

// 时间线事件（只读合成样本）
export interface TimelineEvent {
  /** 服务端事件 ID（API 模式有值，本地样本可选） */
  id?: string
  /** 发生日期（YYYY-MM-DD 或合成占位文案） */
  date: string
  title: string
  note: string
}

// 物品领域模型
export interface Item {
  /** 唯一标识 */
  id: string
  /** 物品名称（≤ 60 字符） */
  name: string
  /** 型号 / 规格描述 */
  model: string
  /** 分类面包屑文本 */
  category: string
  /** 商家（参与搜索匹配） */
  merchant: string
  /** 实付金额，整数分；未知为 null */
  priceInCents: number | null
  /** 购买日期 YYYY-MM-DD，未知为 null */
  purchaseDate: string | null
  /** 核对状态 */
  status: ItemStatus
  /** 数据来源 */
  source: ItemSource
  /** 缺失 / 待补充说明；confirmed 不保证为空字符串 */
  missing: string
  /** 商家承诺原文 */
  quote: string
  /** 承诺时长描述，仅表达样本，不据此推算期限 */
  duration: string
  /** 保修到期 / 截止说明，未知为 null（显示「待补充」） */
  deadline: string | null
  /** 列表缩略图图标标识 */
  icon: IconKind
  /** 产品示意图类型标识 */
  art: ArtKind
  /** 凭证数组（只读） */
  files: EvidenceFile[]
  /** 时间线事件数组（只读） */
  events: TimelineEvent[]
  /** 服务端版本号（API 模式有值，从 1 递增） */
  revision?: number
  /** 创建时间 UTC 时间戳（API 模式有值） */
  createdAt?: string
  /** 更新时间 UTC 时间戳（API 模式有值） */
  updatedAt?: string
}

// 筛选值（route query.filter 合法域）
export type ItemFilter = 'all' | ItemStatus