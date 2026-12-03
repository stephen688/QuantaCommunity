import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { authApi, notificationApi } from '@/api'
import { TOKEN_KEY, bindTokenProvider, getStoredToken, request, setStoredToken } from '@/api/http'
import type { SecurityContextVO, UserInfoVO } from '@/types/models'

export interface CurrentUser {
  userId: number
  nickName: string
  avatarUrl: string
  verified: boolean
  quantaDepartment: string
  quantaBatch: string
  contentCount: number
  likedCount: number
  followingCount: number
  isDemoSession?: boolean
}

const USER_CACHE_KEY = 'quanta_web_user'

const GUEST_USER: CurrentUser = {
  userId: 0,
  nickName: '游客',
  avatarUrl: '',
  verified: false,
  quantaDepartment: '',
  quantaBatch: '',
  contentCount: 0,
  likedCount: 0,
  followingCount: 0,
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string>(getStoredToken())
  const unreadCount = ref<number>(0)
  let sessionVersion = 0

  bindTokenProvider(() => token.value)

  function loadCachedUser(): CurrentUser | null {
    try {
      const raw = localStorage.getItem(USER_CACHE_KEY)
      return raw ? (JSON.parse(raw) as CurrentUser) : null
    } catch {
      return null
    }
  }

  const user = ref<CurrentUser | null>(token.value && !token.value.startsWith('demo_') ? loadCachedUser() : null)
  const isLoggedIn = computed(() => Boolean(token.value && user.value))
  const displayUser = computed(() => user.value || GUEST_USER)
  const storageScope = computed(() => (user.value ? `u_${user.value.userId}` : 'guest'))

  function persistUser(next: CurrentUser | null) {
    user.value = next
    if (next) {
      localStorage.setItem(USER_CACHE_KEY, JSON.stringify(next))
    } else {
      localStorage.removeItem(USER_CACHE_KEY)
    }
  }

  // 跨标签页会话同步：避免旧标签页用新标签页登录账号的 JWT 覆盖资料
  if (typeof window !== 'undefined') {
    window.addEventListener('storage', (e) => {
      if (e.key === TOKEN_KEY || e.key === USER_CACHE_KEY) {
        sessionVersion += 1
        const nextToken = getStoredToken()
        token.value = nextToken
        user.value = nextToken ? loadCachedUser() : null
        if (!nextToken) {
          unreadCount.value = 0
        } else {
          hydrateFromServer()
        }
      }
    })
  }

  async function hydrateFromServer(): Promise<boolean> {
    if (!token.value || token.value.startsWith('demo_')) return false
    const capturedVersion = sessionVersion
    const capturedToken = token.value
    try {
      const [info, sec] = await Promise.all([authApi.getUserInfo(), authApi.getSecurityContext()])
      if (capturedVersion !== sessionVersion || token.value !== capturedToken) return false
      let dept = ''
      let batch = ''
      let contentCount = 0
      let followingCount = 0
      try {
        const prof = await authApi.getProfile(sec.userId)
        dept = prof.quantaDepartment || ''
        batch = prof.quantaBatch || ''
        contentCount = prof.contentCount || 0
        followingCount = prof.followingCount || 0
      } catch {
        /* 保持基础信息 */
      }
      if (capturedVersion !== sessionVersion || token.value !== capturedToken) return false
      persistUser({
        userId: sec.userId,
        nickName: info.nickName || 'Quanta 成员',
        avatarUrl: info.avatarUrl || '/assets/v4/avatar-1.jpg',
        verified: Boolean(sec.verified),
        quantaDepartment: dept,
        quantaBatch: batch,
        contentCount,
        likedCount: 0,
        followingCount,
        isDemoSession: false,
      })
      try {
        const cnt = await notificationApi.unreadCount()
        if (capturedVersion === sessionVersion && token.value === capturedToken) {
          unreadCount.value = cnt
        }
      } catch {
        /* ignore */
      }
      return true
    } catch {
      return false
    }
  }

  async function loginWithDevCode(code: 'test' | 'test2') {
    if (!import.meta.env.DEV) throw new Error('开发登录已关闭')
    const res = await authApi.devLogin(code)
    await loginWithManualToken(res.token)
  }

  async function loginWithManualToken(rawToken: string, stillRequested = () => true) {
    const cleaned = rawToken.trim().replace(/^Bearer\s+/i, '')
    if (!cleaned) throw new Error('Token 不能为空')
    const version = sessionVersion
    const authHeader = { authorization: `Bearer ${cleaned}` }
    // 先用候选 Token 校验，不污染当前登录态；确认有效后再切换会话
    const [info, sec] = await Promise.all([
      request<UserInfoVO>({ url: '/user/info', method: 'GET', headers: authHeader }),
      request<SecurityContextVO>({ url: '/user/security-context', method: 'GET', headers: authHeader }),
    ])
    if (version !== sessionVersion || !stillRequested()) return
    sessionVersion += 1
    token.value = cleaned
    setStoredToken(cleaned)
    persistUser({
      userId: sec.userId,
      nickName: info.nickName || 'Quanta 成员',
      avatarUrl: info.avatarUrl || '/assets/v4/avatar-1.jpg',
      verified: Boolean(sec.verified),
      quantaDepartment: '',
      quantaBatch: '',
      contentCount: 0,
      likedCount: 0,
      followingCount: 0,
      isDemoSession: false,
    })
    await hydrateFromServer()
  }

  async function logout() {
    const oldToken = token.value
    sessionVersion += 1
    if (oldToken && !oldToken.startsWith('demo_')) {
      try {
        await authApi.logout()
      } catch {
        /* ignore */
      }
    }
    token.value = ''
    unreadCount.value = 0
    setStoredToken('')
    persistUser(null)
  }

  return {
    token,
    user,
    displayUser,
    isLoggedIn,
    storageScope,
    unreadCount,
    hydrateFromServer,
    loginWithDevCode,
    loginWithManualToken,
    logout,
  }
})
