import { ROUTES } from '../constants/route';
import { getAuthStatus } from './user-auth.service';
import { getCachedUserInfo } from '../utils/app-refresh-bus';
import { showAuthInterceptModal } from '../utils/auth-intercept-bus';
import { getToken } from '../utils/storage';
import { ensureLoggedIn } from './auth.service';

export type RealNameCheckOptions = {
  silent?: boolean;
  title?: string;
  description?: string;
  reason?: string;
};

/**
 * 是否已通过实名认证。
 * - GET /user/auth/status：tb_user_auth.audit_status，1=已通过
 * - 未取得审核状态时回退到主页缓存：tb_user.auth_status，2=已认证
 */
export async function isRealNameVerified(): Promise<boolean> {
  const token = getToken();
  const res = await getAuthStatus();
  if (getToken() !== token) return false;
  if (res.ok && typeof res.data.auditStatus === 'number') {
    return res.data.auditStatus === 1;
  }
  const cached = getCachedUserInfo();
  if (cached?.authStatus === 2) {
    return true;
  }
  return false;
}

/**
 * 确保已完成实名认证。
 * 未登录时先唤起登录层；未认证时弹出引导弹窗。
 */
export async function ensureRealNameVerified(options?: RealNameCheckOptions): Promise<boolean> {
  const token = getToken();
  if (!token) {
    if (!options?.silent) {
      await ensureLoggedIn();
    }
    return false;
  }
  const verified = await isRealNameVerified();
  if (getToken() !== token) return false;
  if (verified || options?.silent) {
    return verified;
  }
  showAuthInterceptModal({
    title: options?.title,
    description: options?.description,
    reason: options?.reason,
  });
  return false;
}

export function navigateToRealNameVerify(): void {
  wx.navigateTo({ url: `${ROUTES.PROFILE_EDIT}?intent=verify` });
}
