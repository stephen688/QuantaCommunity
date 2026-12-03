/** 不存在与网络/权限失败分开处理，避免将服务故障误报为内容删除。 */
export function missingReportTarget(label) {
  return { message: `${label}不存在`, canRetry: false }
}

export function reportTargetError(error, label) {
  const status = error?.response?.status ?? error?.status
  if (status === 404) return missingReportTarget(label)
  if (status === 403) return { message: `没有权限查看${label}`, canRetry: false }
  if (status === 401) return { message: '登录已失效，请重新登录', canRetry: false }
  return { message: `${label}加载失败，请重试`, canRetry: true }
}
