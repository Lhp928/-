// 生成唯一 ID（原型/本地使用）

const ALPHABET = '0123456789abcdefghijklmnopqrstuvwxyz'

/** 生成短唯一 ID（时间戳 + 随机串） */
export function generateId(): string {
  const tsPart = Date.now().toString(36)
  let random = ''
  for (let i = 0; i < 4; i++) {
    random += ALPHABET[Math.floor(Math.random() * ALPHABET.length)]
  }
  return `item-${tsPart}-${random}`
}