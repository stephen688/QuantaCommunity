# 我的页 Quanta 改版 Implementation Plan

> 用户已授权按确认效果图实施并合理派发子 agent；本任务直接执行并独立复核。

**Goal:** 将“我的”页还原为橙白个人资料卡、横向四入口与单行认证信息，移除重复通知入口。

**Architecture:** 使用我的页私有资料组件保留共享 profile-header 的逻辑与兜底；只重写 mine 页面视觉。保留现有服务、路由、认证校验、资料刷新与真实微信导航；已有橙色 tabbar 支持 selected=3，保留其他分支及用户已有更改。

**Tech Stack:** 原生 WXML/WXSS/TypeScript、本地 SVG、node:test、微信开发者工具。

**Spec:** 本会话最终确认图 `C:/Users/dwc12/.codex/generated_images/01a11902-303e-7733-a95b-36e239ca8a6a/exec-825e8092-f50c-4bbb-b55a-a83112ae9cf1.png` 及用户“按这个来，合理派发子agent”。

## Global Constraints

- 页面数据继续来自现有真实接口；不硬编码示例昵称、头像、统计或已认证状态。
- 不添加草稿、自动保存、发布状态筛选、收藏分类、分享主页、内容偏好或设置。
- 移除我的页通知中心，底部消息仍保留未读红点与原有行为。
- 我的发布、我的收藏、我的点赞、浏览历史按此顺序横向排列，继续进入现有页面。
- 已完成 5/5 时隐藏资料进度，未完成时保留资料完善引导。
- 认证信息根据真实审核状态展示；已认证时不显示未认证引导文案。
- 使用系统导航和真实微信胶囊，不在 WXML 内绘制状态栏或胶囊。
- 页面色彩 #FF6700/#C94F00、#20243A、#F6F7F9、白色卡片。用户追加反馈要求图标减轻视觉重量、不同颜色，随后允许实心：采用小尺寸实心主体和透明镂空细节，发布暖橙/收藏雾蓝/点赞柔粉/历史青绿/认证暖金，配对应浅底；底部导航品牌橙保留。
- 保留共享组件、全局样式、首页/关注/消息及其他用户改动；不提交或推送。
- 验证限于行为定向测试、类型检查、官方编译和可用的开发者工具交互；不全量测试或压测。

## Task 1: 页面布局与私有资料组件（布局 agent）

Files: `miniprogram/pages/mine/index.{wxml,wxss,json}`，`miniprogram/pages/mine/components/profile-header/index.{ts,json,wxml,wxss}`。

Consumes: 现有 header 字段、userInfo、profileCompleteness*、assetEntries、functionEntries。Produces: 原有 retry/edit/select/tap 事件保持接口兼容；直接页面入口采用 data-key，由根 agent 提供 onAssetTap/onAuthTap。

- [x] 复制现有资料组件的数据与错误/骨架/头像为空占位逻辑至私有组件；仅私有模板与样式还原效果图。
- [x] 昵称/头像/认证/身份/编辑资料及三列统计保持真实数据；长昵称截断、身份允许换行。
- [x] 四个内容入口置于同一白卡横排，认证信息为独立单行卡；资料进度仅用已有 visible 控制。
- [x] 检查入口事件和失败重试渲染，静态复核320px适配；完成文件复核。320px实际手机验证未进行。

## Task 2: 图标资源（图标 agent）

Create: `miniprogram/pages/mine/assets/{posts,collect,likes,history,auth}.svg`，`miniprogram/custom-tab-bar/assets/mine-orange.svg`。

Produces: 24x24 viewBox、18-20单位光学尺寸、圆角实心主体和透明镂空细节、按入口区分的低饱和颜色，无字体/外链/脚本；内容图标54rpx、认证52rpx，底部我的选中导航为品牌橙。

- [x] 发布为折角文档加笔、收藏为书签、点赞为爱心、历史为回溯时钟、认证为盾牌勾、我的选中态为圆角人物。
- [x] 将六枚 SVG 放入实际页面可用路径；检查 XML 可解析、路径边界和28px光学预览。

## Task 3: 行为与导航衔接（根 agent）

Modify: `miniprogram/pages/mine/index.ts`，`miniprogram/custom-tab-bar/index.wxml`。Test: `tests/mine-page.test.cjs`。

- [x] 先写并运行最少行为测试，证实完整资料仍显示提示、认证入口固定错误文案等目标行为尚未满足。
- [x] 删除 mine 页通知入口及冗余 unread 请求；认证行随真实 header 状态生成；四入口顺序/路由保持对应。
- [x] 完整度可见性使用 `completeness.filled < PROFILE_COMPLETENESS_TOTAL`，继续保留未完善跳转与资料加载失败兜底。
- [x] 既有橙色 tabbar 将我的 selected=3 纳入，接入 mine-orange 图标与选中语义，保持消息未读/发布认证校验。
- [x] 审核接口明确状态优先于旧展示态，认证徽章/认证行/完整度/引导同源；追加冲突用例RED/GREEN。
- [x] 定向测试11项 GREEN，`npm run typecheck`通过。

## Task 4: 真实渲染与独立复核（根 agent + 复核 agent）

- [x] 复核 agent 独立检查任务文件、真实状态/路由/样式隔离、图标及修改范围，不编辑文件。
- [x] 连接现有开发者工具 ws://127.0.0.1:9420，以微信CLI指定本checkout打开并启用自动化，加载 mine 的私有组件与新模板。
- [x] 最终实心四色版本实际数据/图标28px尺寸/背景色核对通过；失败和未完善仅临时运行时 fixture 验证后恢复，不修改数据库。
- [x] 我的发布/收藏/编辑/认证原生前向点击已执行成功；自动化返回不稳定，其他原生往返不标为通过。底部未读和全部入口路由由定向行为测试覆盖。
- [ ] 最终整页模拟器截图与手机真机验收：截图接口多次12秒超时；只保留标明版本的第一轮实际截图和最终SVG光学预览。不作为本轮实现完成的阻塞项，限制见验收README。
- [x] 最终官方wcc/wcsc、范围diff-check通过；完成实现、行为结果与未验证限制记录。
