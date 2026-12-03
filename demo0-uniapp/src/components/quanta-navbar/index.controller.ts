import { defineComponentController } from '../../runtime/migration';
type NavigationApi = {
  getWindowInfo?: () => {
    statusBarHeight?: number;
    windowWidth?: number;
    windowHeight?: number;
  };
  getSystemInfoSync?: () => {
    statusBarHeight?: number;
    windowWidth?: number;
    windowHeight?: number;
  };
  getMenuButtonBoundingClientRect?: () => {
    top?: number;
    height?: number;
    left?: number;
  };
};

type NavigationMetrics = {
  statusBarHeight: number;
  navBarHeight: number;
  totalHeight: number;
  windowWidth: number;
  windowHeight: number;
  capsuleLeft: number;
};

const DEFAULT_STATUS_BAR_HEIGHT = 24;
const DEFAULT_NAV_BAR_HEIGHT = 44;
const DEFAULT_WINDOW_WIDTH = 375;
const DEFAULT_WINDOW_HEIGHT = 667;

function finitePositive(value: unknown, fallback: number): number {
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? n : fallback;
}

function measureNavigation(): NavigationMetrics {
  const api = wx as unknown as NavigationApi;
  let windowInfo: ReturnType<NonNullable<NavigationApi['getWindowInfo']>> = {};
  try {
    windowInfo = api.getWindowInfo?.() || api.getSystemInfoSync?.() || {};
  } catch {
    windowInfo = {};
  }

  const statusBarHeight = finitePositive(
    windowInfo.statusBarHeight,
    DEFAULT_STATUS_BAR_HEIGHT,
  );
  const windowWidth = finitePositive(windowInfo.windowWidth, DEFAULT_WINDOW_WIDTH);
  const windowHeight = finitePositive(windowInfo.windowHeight, DEFAULT_WINDOW_HEIGHT);

  let capsule: ReturnType<NonNullable<NavigationApi['getMenuButtonBoundingClientRect']>> = {};
  try {
    capsule = api.getMenuButtonBoundingClientRect?.() || {};
  } catch {
    capsule = {};
  }

  const capsuleHeight = finitePositive(capsule.height, 0);
  const capsuleTop = finitePositive(capsule.top, statusBarHeight);
  const navBarHeight = capsuleHeight > 0
    ? Math.max(
      DEFAULT_NAV_BAR_HEIGHT,
      capsuleHeight + Math.max(0, capsuleTop - statusBarHeight) * 2,
    )
    : DEFAULT_NAV_BAR_HEIGHT;

  return {
    statusBarHeight,
    navBarHeight,
    totalHeight: statusBarHeight + navBarHeight,
    windowWidth,
    windowHeight,
    capsuleLeft: finitePositive(capsule.left, windowWidth - 96),
  };
}

export default defineComponentController({
  properties: {
    variant: {
      type: String,
      value: 'detail',
    },
    title: {
      type: String,
      value: '',
    },
  },
  data: {
    statusBarHeight: DEFAULT_STATUS_BAR_HEIGHT,
    navBarHeight: DEFAULT_NAV_BAR_HEIGHT,
    totalHeight: DEFAULT_STATUS_BAR_HEIGHT + DEFAULT_NAV_BAR_HEIGHT,
    navContentWidth: DEFAULT_WINDOW_WIDTH - 128,
  },
  lifetimes: {
    attached() {
      this.applyMetrics();
    },
    ready() {
      this.emitMetrics();
    },
  },
  methods: {
    applyMetrics() {
      const metrics = measureNavigation();
      this.setData({
        statusBarHeight: metrics.statusBarHeight,
        navBarHeight: metrics.navBarHeight,
        totalHeight: metrics.totalHeight,
        navContentWidth: Math.max(0, metrics.capsuleLeft - 32),
      });
      this.triggerEvent('metrics', metrics);
    },
    emitMetrics() {
      const metrics = measureNavigation();
      this.triggerEvent('metrics', metrics);
    },
    onBack() {
      this.triggerEvent('back');
    },
  },
});
