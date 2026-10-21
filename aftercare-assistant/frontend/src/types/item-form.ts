// 手动添加物品：表单草稿、字段错误、校验成功后的新增输入
//
// 与 Item 分离：草稿中的金额和日期保留字符串，以表达空值和无效输入；
// 新增输入不含 id、status、source、files、events、deadline、duration 等
// 系统控制字段，这些由服务层在保存时生成。

// 分类合法选项（新增表单限定；旧样本的分类值不受此限制）
export const CATEGORY_OPTIONS = [
  '未分类',
  '数码',
  '家电',
  '家居',
  '其他',
] as const

export type CategoryOption = (typeof CATEGORY_OPTIONS)[number]

// 表单草稿：金额和日期为字符串，空白表示未知
export interface ItemDraft {
  name: string
  model: string
  category: string
  merchant: string
  price: string
  date: string
  quote: string
}

// 可产生错误的字段键
export type FieldKey =
  | 'name'
  | 'model'
  | 'category'
  | 'merchant'
  | 'price'
  | 'date'
  | 'quote'

// 字段错误：仅包含出错的字段，值为错误信息
export type FieldErrors = Partial<Record<FieldKey, string>>

// 校验成功后的新增输入：金额/日期已规范化为 null 或值
export interface NewItemInput {
  name: string
  model: string
  /** 规范化为 CATEGORY_OPTIONS 之一（空值归为「未分类」） */
  category: CategoryOption
  merchant: string
  priceInCents: number | null
  purchaseDate: string | null
  quote: string
}
// 编辑提交的变化字段：仅包含实际发生变化的字段
// 缺省字段保持原值；null 仅用于清空金额/日期；字符串用 "" 清空
// category 仅允许改为 CATEGORY_OPTIONS 之一；不修改则不在 changes 中
export interface ItemChanges {
  name?: string
  model?: string
  category?: string
  merchant?: string
  priceInCents?: number | null
  purchaseDate?: string | null
  quote?: string
}

// 编辑更新输入：目标 id + 变化字段
export interface ItemUpdateInput {
  itemId: string
  changes: ItemChanges
}