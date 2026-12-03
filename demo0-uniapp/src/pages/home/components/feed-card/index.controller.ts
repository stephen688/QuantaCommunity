import { defineComponentController } from '../../../../runtime/migration';
import { CONTENT_TYPE_LIFE, CONTENT_TYPE_PROFESSIONAL } from '../../../../constants/content';
import { ensureLoggedIn } from '../../../../services/auth.service';
import { setContentCollect, setContentLike } from '../../../../services/interaction.service';
import { deleteContent, reportContent } from '../../../../services/content.service';
import type { ContentCardModel } from '../../../../types/content';
import { buildContentActionSheetItems, canDeleteContent } from '../../../../utils/content-actions';
import { formatCompactNumber, formatRelativeTime, formatSummary } from '../../../../utils/format';
import { normalizeImages } from '../../../../utils/image';
import { pickReportType } from '../../../../utils/report-flow';

/** 首页私有卡片：新的视觉层，沿用真实互动服务与父页的数据回写契约。 */
export default defineComponentController({
  properties: { item: { type: Object, value: {} as ContentCardModel } },
  data: {
    isLife: false, isPro: false, typeLabel: '', summary: '', timeText: '',
    avatarText: '', avatarFailed: false, imageList: [] as string[], extraImageCount: 0,
    answerText: '', likeText: '0', commentText: '0', actionLoading: false,
  },
  observers: { item() { this.applyItem(); } },
  lifetimes: { attached() { this.applyItem(); } },
  methods: {
    applyItem() {
      const item = this.data.item;
      const images = normalizeImages(item?.images);
      const isLife = item?.contentType === CONTENT_TYPE_LIFE;
      const isPro = item?.contentType === CONTENT_TYPE_PROFESSIONAL;
      const count = item?.answerCount;
      this.setData({
        isLife, isPro, typeLabel: isLife ? '生活分享' : isPro ? '专业问答' : '内容',
        summary: formatSummary(item?.content, 100),
        timeText: relativeTime(item?.createTime),
        avatarText: (item?.authorName || '校友').slice(0, 1),
        avatarFailed: false,
        imageList: images.slice(0, 2), extraImageCount: Math.max(0, images.length - 2),
        answerText: isPro ? (typeof count === 'number' && Number.isFinite(count)
          ? `查看 ${formatCompactNumber(Math.max(0, count))} 个回答` : '查看回答') : '',
        likeText: formatCompactNumber(item?.likeCount),
        commentText: formatCompactNumber(item?.commentCount),
      });
    },
    onAvatarError() { this.setData({ avatarFailed: true }); },
    onCardTap() { this.triggerEvent('cardtap', { item: this.data.item }); },
    onAuthorTap() { this.triggerEvent('tapauthor', { userId: this.data.item?.authorId }); },
    onMoreTap() {
      const item = this.data.item;
      if (!item?.contentId || this.data.actionLoading) return;
      const itemList = buildContentActionSheetItems(item.authorId);
      wx.showActionSheet({
        itemList,
        success: result => {
          if (itemList[result.tapIndex] === '举报帖子') void this.runContentReport(item.contentId);
          else if (itemList[result.tapIndex] === '删除帖子') this.confirmDeleteContent(item.contentId);
        },
      });
    },
    async runContentReport(contentId: number) {
      if (!await ensureLoggedIn()) return;
      const reportType = await pickReportType();
      if (reportType === null || this.data.actionLoading) return;
      this.setData({ actionLoading: true });
      try {
        const result = await reportContent({ contentId, reportType });
        wx.showToast({ title: result.ok ? '已提交' : result.message.slice(0, 18) || '提交失败',
          icon: result.ok ? 'success' : 'none' });
      } catch {
        wx.showToast({ title: '提交失败，请重试', icon: 'none' });
      } finally {
        this.setData({ actionLoading: false });
      }
    },
    confirmDeleteContent(contentId: number) {
      if (this.data.actionLoading || this.data.item?.contentId !== contentId ||
        !canDeleteContent(this.data.item?.authorId)) return;
      wx.showModal({
        title: '删除帖子', content: '删除后不可恢复，确定删除该帖子吗？',
        confirmText: '删除', confirmColor: '#c43d3d',
        success: modal => {
          // 确认期间可能退出、切换账号或卡片被刷新，提交前再次检查。
          if (!modal.confirm || this.data.actionLoading || this.data.item?.contentId !== contentId ||
            !canDeleteContent(this.data.item?.authorId)) return;
          this.setData({ actionLoading: true });
          void (async () => {
            try {
              const result = await deleteContent(contentId);
              if (!result.ok) {
                wx.showToast({ title: result.message.slice(0, 18) || '删除失败', icon: 'none' });
                return;
              }
              wx.showToast({ title: '已删除', icon: 'success' });
              this.triggerEvent('contentdeleted', { contentId });
            } catch {
              wx.showToast({ title: '删除失败，请重试', icon: 'none' });
            } finally {
              this.setData({ actionLoading: false });
            }
          })();
        },
      });
    },
    async onLikeTap() { await this.changeInteraction('like'); },
    async onCollectTap() { await this.changeInteraction('collect'); },
    async changeInteraction(kind: 'like' | 'collect') {
      const original = this.data.item;
      if (!original?.contentId || this.data.actionLoading) return;
      // 锁在登录检查之前设置，连续点击不能发出重复请求。
      this.setData({ actionLoading: true });
      try {
        if (!await ensureLoggedIn()) return;
        let patch: Partial<ContentCardModel>;
        if (kind === 'like') {
          const result = await setContentLike(original.contentId, original.liked !== true);
          if (!result.ok) { wx.showToast({ title: result.message.slice(0, 14), icon: 'none' }); return; }
          patch = { liked: result.data.isLiked === true,
            likeCount: confirmedCount(result.data.likedCount, original.likeCount) };
        } else {
          const result = await setContentCollect(original.contentId, original.collected !== true);
          if (!result.ok) { wx.showToast({ title: result.message.slice(0, 14), icon: 'none' }); return; }
          patch = { collected: result.data.isCollect === true,
            collectCount: confirmedCount(result.data.collectCount, original.collectCount) };
        }
        if (this.data.item?.contentId !== original.contentId) return;
        const next = { ...this.data.item, ...patch };
        this.setData({ item: next, likeText: formatCompactNumber(next.likeCount) });
        this.triggerEvent('interactionchange', { item: next });
      } catch {
        wx.showToast({ title: '操作失败，请重试', icon: 'none' });
      } finally {
        this.setData({ actionLoading: false });
      }
    },
  },
});

function confirmedCount(value: unknown, fallback: number): number {
  return value !== undefined && value !== null && Number.isFinite(Number(value))
    ? Math.max(0, Math.floor(Number(value))) : fallback;
}

function relativeTime(value?: string): string {
  if (!value) return '';
  const elapsed = Date.now() - new Date(value.includes('T') ? value : value.replace(' ', 'T')).getTime();
  if (Number.isFinite(elapsed) && elapsed >= 0 && elapsed < 86400000) {
    if (elapsed < 60000) return '刚刚';
    if (elapsed < 3600000) return `${Math.floor(elapsed / 60000)} 分钟前`;
    return `${Math.floor(elapsed / 3600000)} 小时前`;
  }
  return formatRelativeTime(value);
}
