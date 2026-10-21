// 金额 / 日期格式化工具（与展示层共用）

/** 整数分 → 带小数点的金额字符串，如 69900 → "699.00" */
export function centsToDecimal(cents: number | null): string | null {
  if (cents === null) return null
  const yuan = cents / 100
  return yuan.toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
}

/** 整数分 → 带 ¥ 前缀的金额，如 69900 → "¥699.00"；null 返回 null */
export function centsToPriceLabel(cents: number | null): string | null {
  const dec = centsToDecimal(cents)
  return dec === null ? null : `¥${dec}`
}

/** YYYY-MM-DD → "YYYY 年 M 月 D 日"；null/无效返回 null */
export function isoDateToChinese(iso: string | null): string | null {
  if (!iso) return null
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso)
  if (!match) return null
  const [, year, month, day] = match
  if (!year || !month || !day) return null
  return `${year} 年 ${Number(month)} 月 ${Number(day)} 日`
}
/** 整数分 → 可编辑的十进制字符串（不含 ¥ 或千位逗号）
 * null → ""，0 → "0"，1234 → "12.34"，69900 → "699" */
export function centsToDraftPrice(cents: number | null): string {
  if (cents === null) return ''
  if (cents === 0) return '0'
  const yuan = Math.floor(cents / 100)
  const frac = cents % 100
  if (frac === 0) return `${yuan}`
  if (frac % 10 === 0) return `${yuan}.${frac / 10}`
  return `${yuan}.${frac.toString().padStart(2, '0')}`
}

/** 参考时刻在 Asia/Shanghai 的日期（YYYY-MM-DD），默认当前时刻。 */
export function todayInShanghai(reference: Date = new Date()): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(reference)
  const year = parts.find((p) => p.type === 'year')?.value ?? ''
  const month = parts.find((p) => p.type === 'month')?.value ?? ''
  const day = parts.find((p) => p.type === 'day')?.value ?? ''
  return `${year}-${month}-${day}`
}
