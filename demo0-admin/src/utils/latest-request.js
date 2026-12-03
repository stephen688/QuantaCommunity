/** 只有最后一次请求且面板仍打开时，才允许更新界面。 */
export function createLatestRequest(isActive = () => true) {
  let generation = 0
  const current = () => {
    const ticket = generation
    return () => ticket === generation && isActive()
  }
  return {
    begin() { generation += 1; return current() },
    current,
    invalidate() { generation += 1 },
  }
}
