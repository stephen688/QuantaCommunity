# 管理端举报目标原文读取修复计划

**目标：**有 CONTENT_READ_ADMIN 的账号能读取被举报帖子/评论的当前原文（含待审、驳回、软删除）；读取不产生浏览行为，评论不受帖子上下文失败影响。

**方案：**沿用 Controller → 本域 AdminService → Mapper，新增两个按 ID 查询的管理端接口与最小 VO。前端替换 C 端详情及评论分页扫描，保留上一轮请求顺序保护。

**边界：**不调整用户端可见性、不恢复举报接口缺失字段、不改处置权限/审核/删除语义、不新增快照历史、保留工作区其他改动。用户授权合理分派后端与独立审查，禁止过度测试；不执行全量 Maven、负载或完整业务回归。

- [x] 后端子 agent 按既有风格先做少量关键 RED 测试，再新增 `/admin/content/detail/{contentId}`、`/admin/comment/detail/{commentId}`。权限 CONTENT_READ_ADMIN，Result 成功 data=null 表示真正不存在，其他失败保留错误语义。Mapper 新增按 ID 含软删除读取，不改变既有 selectById。VO 返回 ID/原文/审核与删除状态/所属关系/必要时间图片字段。
- [x] 前端先补实际 API 路径、原文错误分支及评论不被上下文失败挡住的 RED 测试。修改 `src/api/publicRead.js` 为管理端只读 ID 查询，删除列表遍历与公开详情调用。
- [x] 帖子/评论举报抽屉和处理弹窗显示原文状态；不存在显示明确提示，网络失败重试；评论先显示正文，后加载帖子，保留请求序号保护。
- [x] 只跑相关前端定向测试、Vite 构建及后端新增定向测试/编译。独立子 agent 审查授权、软删除查询、无副作用、错误与乱序边界；新增安全断言在临时副本变异确认能失败后清理。
- [x] 重启本地后端以加载新接口，真实登录执行正常/待审或驳回/软删除/不存在/无权限少量 HTTP 与浏览器读取验证，不对现有内容执行处置。记录浏览历史等未因管理查询变化的证据。
- [x] 在本计划记录变更文件；HTTP 验收结果追加至 `docs/api-test/RESULTS.md`，分别标明真实环境与模拟故障证据；不提交/推送。

## 完成记录

后端新增 content/comment 域 `AdminContentDetailVO`、`AdminCommentDetailVO`；修改两个管理 Controller、AdminService 接口/实现、Mapper 接口及 `mapper/comment/CommentMapper.xml`（仅新增管理图片排序语句），既有用户端查询不变。前端修改 `src/api/publicRead.js`、两个举报 Section，新增 `src/utils/report-target.js`；保留文件名以减少调用方变化，原评论列表扫描已删除。

测试文件：新增 `AdminReportTargetDetailServiceTest.java`、`tests/report-target.test.mjs`，扩展既有 `AdminMethodSecurityTests.java`。前端 17 项定向测试及构建通过；后端 9 项定向测试通过，图片收尾后只重跑 2 项服务测试并编译成功。权限关键断言变异能变红，已恢复。

真实 9191 HTTP 验证 15 个案例通过；对照实际数据库核验原文、待审/驳回/软删状态，验证缺失/null、403/401及公开详情仍隐藏。收尾后对同一评论做图片详情 HTTP 复查 核验实际 3 张图片与数据库 sort 顺序一致。5175 隔离测试账号浏览器核验帖子/评论详情和处理弹窗（取消处置），软删原文及所属帖子上下文正常；浏览记录条数/更新时间保持不变。网络错误重试及上下文延迟/失败由 3 项前端定向测试模拟覆盖，未进行浏览器故障注入。

独立审查初轮发现旧机审原因含义不清和评论图片顺序问题，已修正：只有驳回且有原因时显示“最近机审驳回原因”；评论采用专用排序读取。未改 pom/CI/.gitignore，未提交或推送。验收细节与复审结论见 `docs/api-test/RESULTS.md`。
