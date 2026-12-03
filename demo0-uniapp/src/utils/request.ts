import { REQUEST_TIMEOUT, TOKEN_KEY } from '../constants/request';
import { API_CONFIG_MESSAGE, apiBaseUrl } from '../config/api';
import type { ApiErrorType, ApiResult, RequestOptions } from '../types/api';
import { navigateToLoginPage } from './auth-nav';
import { bumpAppRefresh, setCachedUserInfo } from './app-refresh-bus';
import { clearLoginUserId, clearToken, getToken } from './storage';

export interface RequestSuccess<T> {
  ok: true;
  data: T;
}

export interface RequestFailure {
  ok: false;
  errorType: ApiErrorType;
  message: string;
  statusCode?: number;
  businessCode?: number;
  retryAfter?: number;
}

export type RequestResult<T> = RequestSuccess<T> | RequestFailure;

export function resolveBaseUrl(): string | undefined {
  if (apiBaseUrl?.startsWith('http://') && wx.getSystemInfoSync().platform !== 'devtools') {
    return undefined;
  }
  return apiBaseUrl;
}

export function handleUnauthorized(requestToken: string | undefined): void {
  if (getToken() !== requestToken) return;
  clearToken();
  clearLoginUserId();
  setCachedUserInfo(null);
  bumpAppRefresh('userProfile', 'userAuth', 'myContent');
  navigateToLoginPage();
}

function showToastIfNeeded(showErrorToast: boolean | undefined, message: string): void {
  if (showErrorToast) {
    wx.showToast({ title: message.slice(0, 14) || '请求失败', icon: 'none' });
  }
}

function readApiMessage(res: WechatMiniprogram.RequestSuccessCallbackResult): string {
  const body = res.data as unknown as ApiResult<unknown> | null | undefined;
  if (body && typeof body === 'object' && typeof body.msg === 'string') {
    return body.msg || '';
  }
  return '';
}

function readApiCode(res: WechatMiniprogram.RequestSuccessCallbackResult): number | undefined {
  const body = res.data as unknown as ApiResult<unknown> | null | undefined;
  const code = body && typeof body === 'object' ? Number(body.code) : NaN;
  return Number.isFinite(code) ? code : undefined;
}

function isSubmissionRoute(method: string, url: string): boolean {
  const path = url.replace(/^https?:\/\/[^/]+/i, '').split('?')[0];
  if (method.toUpperCase() === 'GET' && path === '/submission/status') {
    return true;
  }
  return method.toUpperCase() === 'POST' &&
    (path === '/content/publish' || path === '/answer/publish' || path === '/comment/send');
}

function submissionErrorType(
  message: string,
  statusCode?: number,
  businessCode?: number,
  submissionRoute = false,
): ApiErrorType | undefined {
  if (!submissionRoute || (statusCode !== 409 && businessCode !== 409)) {
    return undefined;
  }
  if (message === '提交凭证与内容不一致') {
    return 'submissionConflict';
  }
  if (message === '提交结果尚未确认，请稍后查询') {
    return 'submissionPending';
  }
  if (message === '提交凭证已过期，请先核对发布记录') {
    return 'submissionExpired';
  }
  return 'server';
}

function readRetryAfterSeconds(res: WechatMiniprogram.RequestSuccessCallbackResult): number | undefined {
  const header = (res.header || {}) as Record<string, string | number | undefined>;
  const raw = header['retry-after'] ?? header['Retry-After'];
  const parsed = Number(raw);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : undefined;
}

export function request<T>(options: RequestOptions): Promise<RequestResult<T>> {
  const { method = 'GET', url, data, header = {}, showErrorToast = false } = options;
  const baseUrl = resolveBaseUrl();
  if (!baseUrl) {
    showToastIfNeeded(showErrorToast, API_CONFIG_MESSAGE);
    return Promise.resolve({ ok: false, errorType: 'server', message: API_CONFIG_MESSAGE });
  }
  if (!url.startsWith('/') || url.startsWith('//')) {
    return Promise.resolve({ ok: false, errorType: 'invalidData', message: '请求路径无效' });
  }
  const submissionRoute = isSubmissionRoute(method, url);
  const token = getToken();
  const mergedHeader: Record<string, string> = {
    'ngrok-skip-browser-warning': '1',
    ...header,
  };
  if (token) {
    mergedHeader[TOKEN_KEY] = token;
  }

  return new Promise((resolve) => {
    wx.request({
      url: `${baseUrl}${url}`,
      method,
      data,
      header: mergedHeader,
      timeout: REQUEST_TIMEOUT,
      success(res) {
        const status = res.statusCode;
        if (status === 401) {
          handleUnauthorized(token);
          const msg = '登录已失效，请重新登录';
          showToastIfNeeded(showErrorToast, msg);
          resolve({ ok: false, errorType: 'unauthorized', message: msg, statusCode: status });
          return;
        }
        if (status === 403) {
          const msg = readApiMessage(res) || '无权限执行该操作';
          showToastIfNeeded(showErrorToast, msg);
          resolve({ ok: false, errorType: 'forbidden', message: msg, statusCode: status });
          return;
        }
        if (status === 429) {
          const retryAfter = readRetryAfterSeconds(res);
          const suffix = retryAfter ? `，请 ${retryAfter} 秒后重试` : '，请稍后再试';
          const msg = (readApiMessage(res) || '操作过于频繁') + suffix;
          showToastIfNeeded(showErrorToast, msg);
          resolve({ ok: false, errorType: 'rateLimited', message: msg, statusCode: status, retryAfter });
          return;
        }
        if (submissionRoute && (status === 400 || status === 409)) {
          const message = readApiMessage(res) || `请求失败(${status})`;
          const businessCode = readApiCode(res) ?? status;
          const errorType = submissionErrorType(message, status, businessCode, submissionRoute) || 'server';
          const retryAfter = readRetryAfterSeconds(res);
          showToastIfNeeded(showErrorToast, message);
          resolve({
            ok: false,
            errorType,
            message,
            statusCode: status,
            businessCode,
            retryAfter,
          });
          return;
        }
        if (status < 200 || status >= 300) {
          const msg = `网络异常(${status})`;
          showToastIfNeeded(showErrorToast, msg);
          resolve({ ok: false, errorType: 'network', message: msg, statusCode: status });
          return;
        }

        const body = res.data as unknown;
        if (body === null || body === undefined || typeof body !== 'object') {
          const msg = '数据格式异常';
          showToastIfNeeded(showErrorToast, msg);
          resolve({ ok: false, errorType: 'invalidData', message: msg, statusCode: status });
          return;
        }

        const result = body as ApiResult<T>;
        const code = result.code;
        if (code === 401) {
          handleUnauthorized(token);
          const msg = result.msg || '登录已失效';
          showToastIfNeeded(showErrorToast, msg);
          resolve({ ok: false, errorType: 'unauthorized', message: msg, statusCode: status });
          return;
        }
        if (code === 403) {
          const msg = result.msg || '无权限执行该操作';
          showToastIfNeeded(showErrorToast, msg);
          resolve({ ok: false, errorType: 'forbidden', message: msg, statusCode: status });
          return;
        }
        if (code === 429) {
          const retryAfter = readRetryAfterSeconds(res);
          const suffix = retryAfter ? `，请 ${retryAfter} 秒后重试` : '，请稍后再试';
          const msg = (result.msg || '操作过于频繁') + suffix;
          showToastIfNeeded(showErrorToast, msg);
          resolve({ ok: false, errorType: 'rateLimited', message: msg, statusCode: status, retryAfter });
          return;
        }
        if (code !== 200) {
          const msg = result.msg || '服务异常';
          showToastIfNeeded(showErrorToast, msg);
          const errorType = submissionErrorType(msg, status, code, submissionRoute) || 'server';
          const businessCode = submissionRoute ? code : undefined;
          const retryAfter = submissionRoute ? readRetryAfterSeconds(res) : undefined;
          resolve({
            ok: false,
            errorType,
            message: msg,
            statusCode: status,
            ...(businessCode === undefined ? {} : { businessCode }),
            ...(retryAfter === undefined ? {} : { retryAfter }),
          });
          return;
        }

        resolve({ ok: true, data: result.data as T });
      },
      fail(err) {
        const msg = err.errMsg?.includes('timeout') ? '请求超时' : '网络不可用';
        showToastIfNeeded(showErrorToast, msg);
        resolve({ ok: false, errorType: 'network', message: msg });
      },
    });
  });
}
