import { defineComponentController } from '../../runtime/migration';
export default defineComponentController({
  properties: {
    value: {
      type: String,
      value: '',
    },
    placeholder: {
      type: String,
      value: '搜索生活求助、专业问答',
    },
    focus: {
      type: Boolean,
      value: false,
    },
    disabled: {
      type: Boolean,
      value: false,
    },
    showCancel: {
      type: Boolean,
      value: true,
    },
    theme: {
      type: String,
      value: 'default',
    },
    submitOnAction: {
      type: Boolean,
      value: false,
    },
    readonly: {
      type: Boolean,
      value: false,
    },
    actionLabel: {
      type: String,
      value: '',
    },
  },
  data: {
    innerValue: '',
    focused: false,
    actionText: '取消',
  },
  observers: {
    value(v: string) {
      const next = typeof v === 'string' ? v : '';
      if (next !== this.data.innerValue) {
        this.setData({ innerValue: next, actionText: this.resolveActionText(next) });
      }
    },
    'readonly, actionLabel, submitOnAction'() {
      this.setData({ actionText: this.resolveActionText(this.data.innerValue) });
    },
  },
  lifetimes: {
    attached() {
      const v = typeof this.data.value === 'string' ? this.data.value : '';
      this.setData({ innerValue: v, actionText: this.resolveActionText(v) });
    },
  },
  methods: {
    resolveActionText(value: string): string {
      const actionLabel = typeof this.data.actionLabel === 'string' ? this.data.actionLabel.trim() : '';
      if (actionLabel) {
        return actionLabel;
      }
      if (this.data.readonly) {
        return '修改';
      }
      return this.data.submitOnAction && value.trim() ? '搜索' : '取消';
    },
    onSearchTap() {
      if (this.data.readonly && !this.data.disabled) {
        this.triggerEvent('edit');
      }
    },
    onInput(e: { detail?: { value?: string } }) {
      if (this.data.disabled || this.data.readonly) {
        return;
      }
      const v = e.detail?.value ?? '';
      this.setData({ innerValue: v, actionText: this.resolveActionText(v) });
      this.triggerEvent('input', { value: v });
    },
    onConfirm(e: { detail?: { value?: string } }) {
      if (this.data.disabled || this.data.readonly) {
        return;
      }
      const v = (e.detail?.value ?? this.data.innerValue).trim();
      this.triggerEvent('confirm', { value: v });
    },
    onFocus() {
      this.setData({ focused: true });
    },
    onBlur() {
      this.setData({ focused: false });
    },
    onClear() {
      if (this.data.disabled || this.data.readonly) {
        return;
      }
      this.setData({ innerValue: '', actionText: this.resolveActionText('') });
      this.triggerEvent('input', { value: '' });
      this.triggerEvent('clear');
    },
    onCancel() {
      if (this.data.disabled) {
        return;
      }
      if (this.data.readonly) {
        this.triggerEvent('edit');
        return;
      }
      this.triggerEvent('cancel');
    },
    onAction() {
      if (this.data.disabled) {
        return;
      }
      if (this.data.readonly) {
        this.triggerEvent('edit');
        return;
      }
      const value = this.data.innerValue.trim();
      if (this.data.submitOnAction && value) {
        this.triggerEvent('confirm', { value });
        return;
      }
      this.triggerEvent('cancel');
    },
  },
});
