const tabPaths = [
  '/pages/home/index', '/pages/follow/index', '/pages/notification/index', '/pages/mine/index',
];

Component({
  data: { selected: 0, safeBottom: 0, badgeText: '' },
  lifetimes: {
    attached() {
      const { screenHeight, safeArea } = wx.getWindowInfo();
      if (safeArea) this.setData({ safeBottom: Math.max(0, screenHeight - safeArea.bottom) });
    },
  },
  methods: {
    onTabTap(event) {
      const index = Number(event.currentTarget.dataset.index);
      if (tabPaths[index]) wx.switchTab({ url: tabPaths[index] });
    },
    onPublishTap() {
      getApp().globalData?.openPublish?.();
    },
    setSelected(index) {
      if (tabPaths[index]) this.setData({ selected: index });
    },
    setUnread(count) {
      const value = Math.floor(Number(count));
      this.setData({ badgeText: value > 99 ? '99+' : value > 0 ? String(value) : '' });
    },
  },
});
