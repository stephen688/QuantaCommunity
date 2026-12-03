<script lang="ts">
import { API_CONFIG_MESSAGE, apiBaseUrl } from './config/api';
import { isLoggedIn } from './services/auth.service';
import { ensureRealNameVerified } from './services/real-name.service';
import { hideLoginSheet } from './utils/login-sheet-bus';
import { syncMotionReducedPreference } from './utils/motion-preference';

export default {
  globalData: {
    motionReduced: false,
    followFeedStale: false,
    async openPublish() {
      const verified = await ensureRealNameVerified({
        reason: '发布内容',
        description: '发布帖子需先完成校友实名认证，审核通过后即可发布。',
      });
      if (verified) uni.navigateTo({ url: '/pages/publish/index' });
    },
  },
  onLaunch(this: { $scope: IAppOption }) {
    this.$scope.globalData.motionReduced = syncMotionReducedPreference();
    if (!apiBaseUrl) uni.showToast({ title: API_CONFIG_MESSAGE, icon: 'none', duration: 3500 });
    setTimeout(() => {
      if (!isLoggedIn()) {
        hideLoginSheet();
        uni.reLaunch({ url: '/pages/login/index' });
      }
    }, 120);
  },
};
</script>
<style>
@import './styles/theme.css';
</style>
