# Interaction notifications implementation plan

> Execute inline in this session; the user has approved implementation of the generated preview.

**Goal:** 实现点赞、关注、评论三个通知界面；去掉收藏；头像进入用户主页，互动进入对应帖子、回答或具体评论。
**Architecture:** 新增一个按 category 渲染的二级通知页，复用现有分类查询、公开资料、内容、评论和关注接口。通知目标解析集中在前端服务；生活详情与回答详情接入可选评论定位，默认调用不变。
**Tech Stack:** 原生小程序 TypeScript/WXML/WXSS、Node test、微信开发者工具。
**Spec:** 本次用户批准的三屏效果图及“没有收藏”“完全对照效果图”“点击头像/通知跳转”要求。

## Global constraints

- 不修改后端、全局主题、审核通知逻辑或其他任务的已有改动。
- 视觉遵循效果图：白色分隔列表、暖杏导航、44px 头像/缩略图、橙色回关、灰色回复/点赞胶囊；尺寸按屏宽适配。
- 使用真实查询数据；没有图片显示弱占位，没有用户 @ 通知显示空状态，不编造记录。
- 全部已读仅作用于当前分类；失败不提前清除未读。

### Task 1: 通知数据与跳转

Files: `services/notification-interaction.service.ts`, `tests/notification-interaction.test.cjs`.

- [ ] 编写并运行 RED：LIKE_CONTENT → 生活/专业帖子；LIKE_ANSWER → 回答；LIKE_COMMENT/COMMENT_REPLY → 具体评论；payload 无 answerId 时从已有回答与分页评论恢复归属。
- [ ] 实现共享请求缓存、分页定位、真实用户/内容展示补齐；无效目标或查询失败保留明确错误。
- [ ] 验证例：`notificationTargetUrl({ contentId: 7, contentType: 1, commentId: 19 })` 返回 `/pages/detail-life/index?contentId=7&commentId=19`。

### Task 2: 三个界面及详情定位

Files: `pages/notification-interaction/index.*`, `app.json`, `constants/route.ts`, `pages/notification/index.ts`, `pages/detail-life/index.ts/.wxml`, `pages/answer-detail/index.ts/.wxml`, `components/comment-list/index.ts/.wxml/.wxss`, `utils/notification-comment-focus.ts`.

- [ ] 测试分类入口、头像跳转、当前分类已读、防重复回关、刷新过期响应。
- [ ] 实现布局和分页/刷新/错误状态；回复、点赞仅操作通知对应的真实评论。
- [ ] 评论定位合并分页结果、展开所属楼层并滚动/高亮目标，回复按钮进入对应回复输入。
- [ ] `node --test tests/notification-interaction.test.cjs tests/notification-page.test.cjs tests/detail-reading.test.cjs`、`npm run typecheck`。

### Task 3: 验证与审查

Files: `docs/verification/2026-10-08-interaction-notifications/*`, `design-system/校友社区/pages/notification.md`.

- [ ] 官方 WXML/WXSS 编译与开发者工具三屏尺寸/截图。
- [ ] 验证头像及帖子/回答/评论点击链路；如数据需 fixture，单独标注。
- [ ] 独立审查本次差异并修正实质问题；不提交、不推送。
