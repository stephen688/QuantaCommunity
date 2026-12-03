import { hasManagementRole } from './admin-access.js'

/** 只让当前会话的请求触发过期处理，避免旧请求的 401 清除新登录。 */
export function isCurrentSessionRequest(requestToken, currentToken) {
  return Boolean(currentToken) && requestToken === currentToken
}

/** 登录目标必须是站内业务页面，不能再次跳转登录页。 */
export function resolveAdminRedirect(raw) {
  if (typeof raw !== 'string' || !raw.startsWith('/') || raw.startsWith('//') || /[\\\s]/.test(raw)) {
    return '/dashboard'
  }
  const path = raw.split(/[?#]/)[0].replace(/\/+$/, '')
  return ['/login', '/403', '/session-unavailable'].includes(path) ? '/dashboard' : raw
}

/** 权限读取失败时保持未授权状态；只有 401 才撤销本地登录。 */
export async function loadAdminSecurityContext({ api, store }) {
  if (store.securityLoaded) return
  const token = store.token
  try {
    const context = await api.getSecurityContext()
    if (store.token === token) store.setSecurityContext(context || {})
  } catch (error) {
    if (store.token !== token) return
    if (error?.response?.status === 401) {
      store.clearSession()
      return
    }
    throw error
  }
}

/** 登录成功但权限服务暂不可用时，保留 token 等待重试。 */
export async function loginAdminSession({ api, store, username, password, code, useDevCode = false, isDevelopment = false }) {
  const initialToken = store.token
  let sessionToken
  let contextLoaded = false
  try {
    if (useDevCode && !isDevelopment) throw new Error('开发登录仅在开发环境可用')
    const login = useDevCode
      ? await api.login(code)
      : await api.loginWithPassword({ username: username.trim(), password })
    if (!login?.token) throw new Error('登录响应缺少 token')
    sessionToken = login.token
    if (store.token !== undefined && store.token !== initialToken) throw new Error('登录会话已变更，请重试')
    store.setSession({ token: login.token, userId: login.id, nickName: login.nickName, avatarUrl: login.avatarUrl, isAdmin: false })
    const context = await api.getSecurityContext()
    if (store.token !== undefined && store.token !== login.token) throw new Error('登录会话已变更，请重试')
    store.setSecurityContext(context || {})
    contextLoaded = true
    if (!hasManagementRole(context)) throw new Error('当前账号无管理权限')
    // 登录响应已包含展示资料，不再依赖额外的用户资料请求。
    store.setSession({ isAdmin: true })
    return login
  } catch (error) {
    const mustClear = !sessionToken || contextLoaded || error?.response?.status === 401
    if (mustClear && (store.token === undefined || store.token === (sessionToken ?? initialToken))) store.clearSession()
    throw error
  }
}

/** 服务端撤销成功或会话已经失效才自动清本地；网络失败交给页面明确处理。 */
export async function logoutAdminSession({ api, store }) {
  try {
    await api.logout()
  } catch (error) {
    if (error?.response?.status !== 401) throw error
  }
  store.clearSession()
}
