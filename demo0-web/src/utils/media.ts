import { reactive } from 'vue'

export const IMAGE_UPLOAD_ACCEPT = '.jpg,.jpeg,.png,.gif,.webp,.bmp'

const brokenMap = reactive<Record<string, boolean>>({})

export function markBrokenMedia(url?: string | null) {
  if (!url) return
  brokenMap[url] = true
}

export function isBrokenMedia(url?: string | null): boolean {
  return Boolean(url && brokenMap[url])
}

export function resolveAvatarUrl(url?: string | null, fallback = '/assets/v4/avatar-1.jpg'): string {
  if (!url || brokenMap[url]) return fallback
  return url
}
