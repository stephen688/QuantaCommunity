interface IAppOption {
  globalData: {
    motionReduced: boolean;
    followFeedStale?: boolean;
    openPublish?: () => Promise<void>;
  };
}
