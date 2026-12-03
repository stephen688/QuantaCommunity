/**
 * 按 key 串行化 Set 语义写操作（点赞 / 收藏 / 关注），
 * 同一 key 连续快速点击时合并为最新目标值，避免并发乱序导致后端或 UI 状态错乱。
 */
interface Slot<T> {
  running: boolean
  hasPending: boolean
  pendingValue?: T
  pendingTask?: (val: T) => Promise<void>
}

const slots = new Map<string, Slot<unknown>>()

export function enqueueLatest<T>(key: string, value: T, task: (val: T) => Promise<void>): Promise<void> {
  let slot = slots.get(key) as Slot<T> | undefined
  if (!slot) {
    slot = { running: false, hasPending: false }
    slots.set(key, slot as Slot<unknown>)
  }

  slot.pendingValue = value
  slot.pendingTask = task
  slot.hasPending = true

  if (slot.running) {
    return Promise.resolve()
  }

  return (async () => {
    slot.running = true
    try {
      while (slot.hasPending) {
        const nextVal = slot.pendingValue as T
        const nextTask = slot.pendingTask!
        slot.hasPending = false
        await nextTask(nextVal)
      }
    } finally {
      slot.running = false
      if (!slot.hasPending) {
        slots.delete(key)
      }
    }
  })()
}
