export function parseOptionalPositiveId(input) {
  const text = String(input ?? '').trim()
  if (!text) return undefined
  const value = Number(text)
  if (!/^\d+$/.test(text) || !Number.isSafeInteger(value) || value <= 0) {
    throw new Error('帖子 ID 请输入有效的正整数')
  }
  return value
}
