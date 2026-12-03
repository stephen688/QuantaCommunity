import type { ContentVO } from '@/types/models'

/** 严格按 Quanta 组织口径格式化作者身份：部门 · 第 N 届（未认证统一展示「未认证成员」） */
export function formatAuthorIdentity(item: Pick<ContentVO, 'quantaDepartment' | 'quantaBatch' | 'verified'>): string {
  const dept = item.quantaDepartment?.trim()
  const batch = item.quantaBatch?.trim()
  if (dept && batch) return `${dept} · ${batch}`
  if (dept) return dept
  if (batch) return batch
  return item.verified === false ? '未认证成员' : 'Quanta 成员'
}

export function isAuthorVerified(item: Pick<ContentVO, 'quantaDepartment' | 'quantaBatch' | 'verified'>): boolean {
  if (typeof item.verified === 'boolean') return item.verified
  return Boolean(item.quantaDepartment?.trim() || item.quantaBatch?.trim())
}

export function formatRelativeTime(raw?: string): string {
  if (!raw) return '刚刚'
  if (/今天|昨天|前|分钟|小时/.test(raw)) return raw
  const d = new Date(raw.replace(/-/g, '/'))
  if (Number.isNaN(d.getTime())) return raw
  const diffSec = Math.floor((Date.now() - d.getTime()) / 1000)
  if (diffSec < 60) return '刚刚'
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)} 分钟前`
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)} 小时前`
  if (diffSec < 86400 * 7) return `${Math.floor(diffSec / 86400)} 天前`
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  return `${mm}-${dd}`
}

export function formatCount(n?: number): string {
  if (!n || n <= 0) return '0'
  if (n >= 10000) return `${(n / 10000).toFixed(1)}w`
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`
  return String(n)
}
