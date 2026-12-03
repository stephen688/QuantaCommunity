import { defineComponentController } from '../../../../runtime/migration';
import type { UserInfoVO } from '../../../../types/user';

type AuthBadgeTone = 'success' | 'warning' | 'danger' | 'neutral';

/** 我的页私有资料头：保持共享资料组件的加载、失败、编辑和重试契约，只承载页面专属视觉。 */
export default defineComponentController({
  properties: {
    loading: { type: Boolean, value: false },
    user: { type: Object, value: undefined as unknown as UserInfoVO | undefined },
    errorType: { type: String, value: '' },
    errorMessage: { type: String, value: '' },
    authBadgeText: { type: String, value: '' },
    authBadgeTone: { type: String, value: 'neutral' as AuthBadgeTone },
    identityTypeText: { type: String, value: '' },
    identityLineText: { type: String, value: '' },
    statPosts: { type: Number, value: -1 },
    statFollowing: { type: Number, value: -1 },
    statFollowers: { type: Number, value: -1 },
  },
  data: {
    displayName: '未登录用户',
    avatarLetter: '未',
    showAvatar: false,
    avatarUrl: '',
    bioText: '',
    hasError: false,
    showStats: false,
  },
  observers: {
    user() {
      this.applyUser();
    },
    errorType(type: string) {
      this.setData({ hasError: Boolean(type) });
    },
    statPosts() {
      this.applyStatsVisibility();
    },
    statFollowing() {
      this.applyStatsVisibility();
    },
    statFollowers() {
      this.applyStatsVisibility();
    },
  },
  lifetimes: {
    attached() {
      this.applyUser();
      this.applyStatsVisibility();
      this.setData({ hasError: Boolean(this.data.errorType) });
    },
  },
  methods: {
    applyUser() {
      const user = this.data.user as UserInfoVO | undefined;
      const name =
        (user?.nickName && user.nickName.trim()) ||
        (user?.nickname && user.nickname.trim()) ||
        '未登录用户';
      const url =
        typeof user?.avatarUrl === 'string' && user.avatarUrl.trim() ? user.avatarUrl.trim() : '';
      const bio = (user?.bio && user.bio.trim()) || '';
      this.setData({
        displayName: name,
        avatarLetter: name.slice(0, 1),
        avatarUrl: url,
        showAvatar: Boolean(url),
        bioText: bio,
      });
    },
    applyStatsVisibility() {
      const posts = Number(this.data.statPosts);
      const following = Number(this.data.statFollowing);
      const followers = Number(this.data.statFollowers);
      const show =
        Number.isFinite(posts) &&
        posts >= 0 &&
        Number.isFinite(following) &&
        following >= 0 &&
        Number.isFinite(followers) &&
        followers >= 0;
      this.setData({ showStats: show });
    },
    onEditTap() {
      this.triggerEvent('edit');
    },
    onRetryTap() {
      this.triggerEvent('retry');
    },
  },
});
