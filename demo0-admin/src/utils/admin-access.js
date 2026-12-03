/**
 * 管理端访问判定工具：把后端安全上下文转换为路由、菜单和操作的统一门槛。
 * 这里只做前端可见性判断；所有真实接口仍由服务端权限强制校验。
 */

export const MANAGEMENT_ROLES = Object.freeze([
  'SUPER_ADMIN',
  'CONTENT_AUDITOR',
  'OPERATIONS_ADMIN',
])

/** 路由、菜单和首页入口共用的页面读取门槛，与后端 Controller 保持一致。 */
export const ADMIN_PAGE_ACCESS = Object.freeze({
  user: { authority: 'USER_READ_ADMIN' },
  content: { authority: 'CONTENT_READ_ADMIN' },
  report: { authority: 'CONTENT_READ_ADMIN' },
  answer: { authority: 'CONTENT_READ_ADMIN' },
  comment: { authority: 'CONTENT_READ_ADMIN' },
  identity: { authority: 'IDENTITY_AUDIT' },
  events: { authority: 'EVENT_READ' },
  'audit-logs': { authority: 'AUDIT_LOG_READ' },
  knowledge: { roles: ['OPERATIONS_ADMIN'] },
})

function asList(value) {
  if (Array.isArray(value)) {
    return value.filter((item) => typeof item === 'string' && item.trim())
  }
  if (typeof value === 'string' && value.trim()) {
    return [value]
  }
  return []
}

/**
 * 判断安全上下文是否包含至少一个受支持的管理角色。
 * @param {{ roles?: string[] }} context
 */
export function hasManagementRole(context = {}) {
  const roles = asList(context?.roles)
  return MANAGEMENT_ROLES.some((role) => roles.includes(role))
}

/**
 * 判断安全上下文是否拥有任一给定权限。
 * @param {{ authorities?: string[] }} context
 * @param {string|string[]} required
 */
export function canUseAdminAuthority(context = {}, required) {
  const authorities = new Set(asList(context?.authorities))
  const requiredAuthorities = asList(required)
  return requiredAuthorities.length > 0
    && requiredAuthorities.some((authority) => authorities.has(authority))
}

/**
 * 判断路由或菜单元数据是否可访问。roles 与 authority 同时提供时两者都必须满足，
 * 同一字段内采用任一匹配，方便一个入口同时支持多个后端角色/权限。
 * @param {{ roles?: string[], authorities?: string[] }} context
 * @param {{ roles?: string|string[], authority?: string|string[], authorities?: string|string[] }} meta
 */
export function canAccessAdminPage(context = {}, meta = {}) {
  const roles = asList(context?.roles)
  const requiredRoles = asList(meta?.roles)
  if (requiredRoles.length > 0 && !requiredRoles.some((role) => roles.includes(role))) {
    return false
  }

  const requiredAuthorities = meta?.authority ?? meta?.authorities
  if (requiredAuthorities !== undefined && !canUseAdminAuthority(context, requiredAuthorities)) {
    return false
  }

  return true
}

/**
 * 已接入的管理接口在发送前检查权限，避免隐藏入口仍触发请求。
 * 登录、安全上下文等身份入口不依赖尚未加载的权限；服务端仍独立执行授权。
 * @param {{ securityLoaded?: boolean, roles?: string[], authorities?: string[] }} context
 * @param {{ url?: string, method?: string, data?: object }} config Axios 请求配置
 */
export function canSendAdminRequest(context = {}, config = {}) {
  const path = (config.url || '').split('?')[0]
  const method = (config.method || 'get').toLowerCase()
  const section = path.split('/')[2]
  if (!path.startsWith('/admin/') || section === 'auth') return true

  let access
  if (['content', 'answer', 'comment'].includes(section)) {
    if (method === 'get') access = ADMIN_PAGE_ACCESS.content
    else if (method === 'delete') access = { authority: 'CONTENT_DELETE' }
    else access = { authority: 'CONTENT_AUDIT' }
    if (path.endsWith('/report/handle') && [1, 3].includes(Number(config.data?.handleResult))
        && !canUseAdminAuthority(context, 'CONTENT_DELETE')) return false
  } else if (section === 'moderation') access = ADMIN_PAGE_ACCESS.content
  else if (section === 'user') access = method === 'get' ? ADMIN_PAGE_ACCESS.user : { authority: 'USER_BAN' }
  else if (section === 'roles') access = method === 'get' ? ADMIN_PAGE_ACCESS.user : { authority: 'ROLE_MANAGE' }
  else if (section === 'identityExam') access = ADMIN_PAGE_ACCESS.identity
  else if (section === 'events') access = method === 'get' ? ADMIN_PAGE_ACCESS.events : { authority: 'EVENT_REPLAY' }
  else if (section === 'audit-logs') access = ADMIN_PAGE_ACCESS['audit-logs']
  else if (section === 'knowledge') access = ADMIN_PAGE_ACCESS.knowledge
  else return true

  return Boolean(context.securityLoaded) && canAccessAdminPage(context, access)
}
