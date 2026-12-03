import { getAiSummaryPreview } from '../../utils/ai-summary-text';

Component({
  properties: {
    keyword: {
      type: String,
      value: '',
    },
    summary: {
      type: String,
      value: '',
    },
    sourceCount: {
      type: Number,
      value: 0,
    },
    loading: {
      type: Boolean,
      value: false,
    },
    errorType: {
      type: String,
      value: '',
    },
    errorMessage: {
      type: String,
      value: '',
    },
    theme: {
      type: String,
      value: 'default',
    },
  },
  data: {
    showFooterHint: false,
    previewText: '',
  },
  observers: {
    summary(s: string) {
      const t = typeof s === 'string' ? s.trim() : '';
      this.setData({ showFooterHint: Boolean(t), previewText: getAiSummaryPreview(t) });
    },
  },
  lifetimes: {
    attached() {
      const t = typeof this.data.summary === 'string' ? this.data.summary.trim() : '';
      this.setData({ showFooterHint: Boolean(t), previewText: getAiSummaryPreview(t) });
    },
  },
  methods: {
    onTapCard() {
      if (this.data.loading) {
        return;
      }
      const t = typeof this.data.summary === 'string' ? this.data.summary.trim() : '';
      if (!t) {
        return;
      }
      this.triggerEvent('tap');
    },
  },
});
