declare const __QUANTA_API_BASE_URL__: string | undefined;
declare const __QUANTA_SIMULATOR_LOGIN__: boolean | undefined;

export const API_CONFIG_MESSAGE = '请为新版配置测试接口 VITE_QUANTA_API_BASE_URL';

export function resolveApiBaseUrl(value: unknown): string | undefined {
  if (typeof value !== 'string') return undefined;
  const base = value.trim().replace(/\/+$/, '');
  const accepted = /^(?:https:\/\/[a-z0-9.-]+(?::\d+)?|http:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?)(?:\/[^\s?#]*)?$/i;
  return accepted.test(base) ? base : undefined;
}

export const apiBaseUrl = resolveApiBaseUrl(
  typeof __QUANTA_API_BASE_URL__ === 'undefined' ? undefined : __QUANTA_API_BASE_URL__,
);

export const simulatorLoginEnabled =
  typeof __QUANTA_SIMULATOR_LOGIN__ !== 'undefined' && __QUANTA_SIMULATOR_LOGIN__;

export function scopedStorageKey(key: string): string {
  return `quanta-uniapp:${key}`;
}
