import axios, { type AxiosRequestConfig } from 'axios'
import type { ApiResult } from '@/types/models'

export const TOKEN_KEY = 'quanta_web_token'
const GUEST_KEY = 'quanta_web_guest_id'

let activeTokenProvider: (() => string) | null = null

export function bindTokenProvider(provider: () => string) {
  activeTokenProvider = provider
}

export function getStoredToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setStoredToken(token: string) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token)
  } else {
    localStorage.removeItem(TOKEN_KEY)
  }
}

export function getOrCreateGuestId(): string {
  let id = localStorage.getItem(GUEST_KEY)
  if (!id || !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(id)) {
    id = crypto.randomUUID()
    localStorage.setItem(GUEST_KEY, id)
  }
  return id
}

export function createIdempotencyKey(): string {
  return crypto.randomUUID()
}

export class ApiError extends Error {
  code: number
  isBackendResponse: boolean
  constructor(code: number, message: string, isBackendResponse = true) {
    super(message)
    this.code = code
    this.isBackendResponse = isBackendResponse
  }
}

export function isBackendError(err: unknown): err is ApiError {
  return err instanceof ApiError && err.isBackendResponse
}

export const http = axios.create({
  baseURL: '/api',
  timeout: 15000,
})

http.interceptors.request.use((config) => {
  const hasExplicitAuth = Boolean(config.headers && ('authorization' in config.headers || 'Authorization' in config.headers))
  if (!hasExplicitAuth) {
    const token = activeTokenProvider ? activeTokenProvider() : getStoredToken()
    if (token) {
      config.headers.authorization = token.startsWith('Bearer ') ? token : `Bearer ${token}`
    }
  }
  config.headers['X-Guest-Id'] = getOrCreateGuestId()
  return config
})

export async function request<T>(config: AxiosRequestConfig): Promise<T> {
  try {
    const res = await http.request<ApiResult<T>>(config)
    const payload = res.data
    if (!payload || typeof payload.code !== 'number') {
      throw new ApiError(res.status || 500, '服务端返回格式异常', false)
    }
    if (payload.code !== 200) {
      throw new ApiError(payload.code, payload.msg || '请求失败', true)
    }
    return payload.data
  } catch (err) {
    if (err instanceof ApiError) throw err
    if (axios.isAxiosError(err) && err.response) {
      const data = err.response.data as Partial<ApiResult<unknown>> | undefined
      const hasBackendPayload = Boolean(data && typeof data.code === 'number')
      const status = err.response.status
      const isProxyOffline =
        status === 502 || status === 503 || status === 504 || (status === 500 && !hasBackendPayload)
      const code = hasBackendPayload ? (data!.code as number) : status
      const msg =
        (data?.msg && String(data.msg)) ||
        (status === 401 ? '未登录或登录状态已失效' : '请求失败')
      throw new ApiError(code, msg, !isProxyOffline)
    }
    throw err
  }
}
