# 发布页 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将已确认的紧凑发布编辑器落地，生活浅杏、专业浅蓝，进一步简化发布按钮。

**Architecture:** 只修改发布页四个源文件；上传组件增加 opt-in 的 publish 视觉模式，默认 grid/avatar 保持。保留现有提交凭证、实名认证、审核结果、上传失败重试和字数/图片限制。

**Tech Stack:** 微信原生小程序 TypeScript、WXML、WXSS；node:test、官方 wcc/wcsc、现有开发者工具自动化。

**Spec:** 下方设计约束及本会话用户确认的发布页效果图。

## Global Constraints

- 标题最多50字，正文最多500字，图片最多5张。
- 自定义导航保留返回、居中“发布内容”，按真实状态栏/胶囊留空间。
- 合并标题、正文、图片到一个白色编辑区；移除伪复选框图标。
- 生活选中浅杏，专业选中浅蓝，未选中专业更淡；图片添加格浅杏色。
- 正文初始约140px，随内容增高；图片格约74px，发布按钮约112×44px，实际设备尺寸优先。
- 用户仍不满意按钮，本轮选择浅杏纯色底、深橙文字、细边框，去除拟物渐变和强阴影，保留按下/上传中/发布中反馈。
- 底栏文案“审核通过后展示”。键盘出现时操作区可见。
- 仅必要定向验证，不全量测试、不发送真实帖子、不提交或发布、不修改后端与全局样式。

## Task 1：发布页（主 agent）

Files: `miniprogram/pages/publish/index.ts/index.wxml/index.wxss/index.json`；测试 `tests/publish-layout.test.cjs`。

- [x] RED：导航避让、类型切换保留输入且冻结上传中切换、恢复专业提交后提示正确、键盘高度事件和返回行为。
- [x] 实现自定义导航、正文提示、紧凑编辑器及浅杏按钮；提交业务保持。
- [x] GREEN：定向测试、类型检查、wcc/wcsc。

## Task 2：图片区域（publish_uploader agent）

Files: `miniprogram/components/media-uploader/index.wxml/index.wxss`，必要时仅更新 TS 属性注释。

- [x] 新增 `variant=publish` 视觉分支：固定小尺寸、相机标、浅杏底；现有事件保持。
- [x] 编译模板和样式，不为 CSS 写源码镜像测试。

## Task 3：复审与实际尺寸

- [x] 独立只读复审本轮范围，修复实质问题。
- [x] 开发者工具检查类型切换、编辑区/按钮/图片尺寸、空表单验证与返回；不实际发布帖子。
- [x] 保存真实证据与未验证限制；若截图超时如实记录。

完成收尾：2026-10-08。真实390px模拟器按钮112×43px，图片格73×73px。已为固定底栏的多行错误提示增加等高留白。真机键盘路径仍待设备验收。
