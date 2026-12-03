# 管理端请求与错误恢复计划

**范围：**修复请求乱序、事件页错误状态、网络异常误清登录、非法帖子 ID 筛选；举报原文接口与评论扫描问题暂缓，不改后端或业务数据。

- [x] 为真实 Vue 页面函数补充定向回归：后发查询优先、关闭重开详情、过期失败不能清空新结果。
- [x] `src/utils/latest-request.js` 提供页面内请求序号；列表、审核建议与详情只接受当前请求。
- [x] `EventCenter.vue` 区分未加载、加载中、成功、失败；失败清理旧列表，概览不冒充正常，提供重试。
- [x] `admin-session.js`、`router/index.js` 保留网络失败时的有效 token，不放行未知权限；`SessionUnavailable.vue` 提供权限加载重试，401 保持清会话。
- [x] 回答/评论帖子 ID 只接受正整数，非法输入提示且不发查询。
- [x] 定向测试及构建通过后，统一浏览器端到端验证正常查询、详情切换、非法 ID；通过独立测试代理制造响应乱序、502 和权限加载失败，不中断现有后端。
- [x] 独立审查本轮增量与安全错误分支，记录真实证据。

**边界：**保留已有工作区差异与 API 契约，不修改 SQL、角色或审核/删除/重放数据。

## 本轮修改文件

- `src/utils/latest-request.js`：页面内最后请求优先，详情还检查面板打开状态。
- `src/utils/admin-query.js`：可选帖子 ID 的正整数与安全整数校验。
- `src/views/content/ContentList.vue`、`answer/AnswerList.vue`、`comment/CommentList.vue`：列表和审核建议绑定同一次请求；内容/回答详情防止旧审核建议覆盖新详情；回答/评论非法 ID 不发查询。
- `src/views/identity/IdentityList.vue`、`audit/AuditLogList.vue`、`user/UserList.vue`、`knowledge/PolicyDocList.vue`、`report/PostReportSection.vue`、`report/CommentReportSection.vue`：列表请求顺序保护，身份/审计/知识库/举报异步详情保护；用户详情沿用既有保护。
- `src/views/event/EventCenter.vue`：概览状态、失败提示和重试，失败清空 Outbox/Inbox 列表，列表/详情请求顺序保护。
- `src/utils/admin-session.js`、`src/router/index.js`、`src/views/login/Login.vue`、`src/views/error/SessionUnavailable.vue`：临时权限加载故障保留 token 并停留恢复页，成功重试再进入管理端；401 继续清理会话。
- `tests/admin-recovery.test.mjs`、`tests/helpers/admin-view.mjs`：执行实际 Vue setup 的列表/详情乱序及失败、非法输入和实际路由权限加载函数定向回归。
- `tests/admin-session.test.mjs`：契约调整为仅 401/已确认非管理身份清理新登录，增加 502 保留新 token 且不授予权限的回归。
- `tests/user-list-detail-race.test.mjs`：新工具导入路径适配，保留原有断言。

## 验证证据

- 本轮按行为变更执行 TDD：六组定向回归先复现失败，再实现后通过。前端全部 35 个测试通过，Vite 生产构建通过。
- 新安全错误分支在临时测试副本中把预期保留的 token 改为错误值，测试如期失败；副本已清理。
- Chrome localhost:5175 的真实超级管理员账号：回答页输入 abc 显示正整数提示并保留原列表；输入 99 后正常返回 5 条。
- 独立 localhost:5176 Vite + 127.0.0.1:9192 测试代理，仍转发到真实 localhost:9191 后端，用既有独立测试账号登录。没有中断正常 5173/5175 或后端，也没有操作审核、删除、封禁、角色变更或重放。
- 首次密码登录成功后，将权限 GET 临时置为 HTTP 502：仅显示恢复页，不显示管理菜单；恢复真实响应后点重试，直接进入管理端，无需再次输入密码。
- 事件页已有真实记录后，将概览、Outbox 与 Inbox GET 置为 502：概览显示加载失败，旧列表清空且 Total 0，出现重试入口；恢复代理后刷新 Outbox 正常。
- 回答先查询 contentId=99，把其真实响应延迟 12 秒，再查询 139：139 先返回，99 后到；最终输入仍为 139，表格仅回答 107 / 帖子 139，共 1 条。
- 身份详情 authId=9 真实响应延迟 20 秒，关闭后打开 authId=8：8 先返回，9 后到；最终仍显示认证 8、用户 25、帅帅帅。
- 权限 GET 置为 HTTP 401 后刷新：跳转 /login?redirect=/identity，符合会话失效语义。
- 故障与延迟是测试代理注入的传输条件，不是生产后端真实故障；列表/详情内容及登录、权限成功响应均来自真实后端。
- 代理日志：系统临时目录 `quanta-admin-recovery-proxy-log.jsonl`，只记录请求路径/状态/延迟，不记录 token 或密码。
- 截图：系统临时目录 `quanta-permission-verification-20261007/recovery-events-failed.jpg` 与 `recovery-latest-detail.jpg`。

## 暂缓项

第 4 项举报原文查询继续暂缓：本轮未修改 `api/publicRead.js` 的查询策略或任何后端接口；现有文件差异来自上一轮。后续单独讨论管理详情读取与评论目标定位。

## 独立审查与收尾

- 独立审查本轮请求保护、会话恢复、输入校验及后端权限一致性，未发现 P1/P2 问题。
- 已关闭故障验证标签页并停止本轮 9192 代理、5176 临时 Vite；正常 9191 后端与 5173/5175 前端保持运行。Chrome 5175 已重新登录并保留身份认证页供查看，原 5173 用户会话未操作。
- 未提交、合并或推送；保留原有工作区差异。
