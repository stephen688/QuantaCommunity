const labels = {
  SYNCING: '同步中',
  APPLIED: '已生效',
  FAILED: '同步失败',
  UNAVAILABLE: '暂无法查询',
}

export function accessSyncLabel(status) {
  return labels[status] ?? ''
}

export function createUserAccessSyncMonitor({
  read, publish, schedule = (poll) => setTimeout(poll, 1000), cancel = clearTimeout,
}) {
  const watches = new Map()
  const latest = new Map()
  let disposed = false

  function stop(id) {
    const key = String(id)
    const watch = watches.get(key)
    if (watch?.timer != null) cancel(watch.timer)
    watches.delete(key)
  }

  function accept(key, state) {
    if (!state) return
    const before = latest.get(key)?.sequence
    // 后端使用十进制字符串传输 Outbox BIGINT。
    if (before && (!state.sequence || BigInt(state.sequence) < BigInt(before))) return
    latest.set(key, state)
    publish(key, state)
  }

  async function watch(id, initial) {
    if (disposed) return
    const key = String(id)
    stop(key)
    const active = { timer: null }
    watches.set(key, active)
    const current = () => watches.get(key) === active

    function scheduleOrStop() {
      if (!current()) return
      if (latest.get(key)?.status === 'SYNCING') active.timer = schedule(poll)
      else stop(key)
    }

    async function poll() {
      if (!current()) return
      active.timer = null
      try {
        const state = await read(key)
        if (!current()) return
        accept(key, state)
      } catch (error) {
        if (!current()) return
        const status = error?.response?.status ?? error?.status
        if ([401, 403, 404].includes(status)) {
          publish(key, { status: 'UNAVAILABLE' })
          stop(key)
          return
        }
        if (!latest.has(key)) publish(key, { status: 'UNAVAILABLE' })
      }
      scheduleOrStop()
    }

    if (initial) {
      accept(key, initial)
      scheduleOrStop()
    } else {
      await poll()
    }
  }

  function dispose() {
    disposed = true
    for (const id of watches.keys()) stop(id)
    latest.clear()
  }

  return { watch, stop, dispose }
}
