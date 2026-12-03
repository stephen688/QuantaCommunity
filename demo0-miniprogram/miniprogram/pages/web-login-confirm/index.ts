import { isLoggedIn, loginWithWeChat } from '../../services/auth.service';
import { request } from '../../utils/request';

Page({
  data: {
    challengeId: '',
    pending: false,
    finished: false,
    message: '',
  },

  onLoad(options: Record<string, string | undefined>) {
    const challengeId = options.scene ?? '';
    if (!/^[A-Za-z0-9_-]{22}$/.test(challengeId)) {
      this.setData({ message: '登录码无效，请在网页刷新后重扫。' });
      return;
    }
    this.setData({ challengeId });
  },

  async confirmWebLogin() {
    const { challengeId, pending, finished } = this.data;
    if (!challengeId || pending || finished) return;
    this.setData({ pending: true, message: '' });
    try {
      if (!isLoggedIn() && !await loginWithWeChat()) {
        this.setData({ message: '请先完成微信登录。' });
        return;
      }
      const result = await request<string>({
        method: 'POST',
        url: '/user/web-login/challenges/' + encodeURIComponent(challengeId) + '/confirm',
        data: {},
        redirectOnUnauthorized: false,
      });
      if (result.ok && result.data === 'CONFIRMED') {
        this.setData({ finished: true, message: '已确认，请回到网页。' });
      } else if (!result.ok && result.errorType === 'unauthorized') {
        this.setData({ message: '手机登录已失效，请再点一次确认。' });
      } else {
        this.setData({ message: '确认未完成。请检查登录状态，或在网页刷新后重扫。' });
      }
    } catch {
      this.setData({ message: '无法连接服务，请重试。' });
    } finally {
      this.setData({ pending: false });
    }
  },
});
