# 第三轮 · 真机验收与迁移交付

**目标**：在第三轮内完成原有 20 页及对应功能的对照验收，交付独立、可重复构建、可用原 AppID 真机预览的 Vue 3 小程序。

**架构**：在第二轮候选版上做验证和最小修复。沿用现有 Java 后端和独立测试环境，以旧版当前代码和 UI 为对照。

**技术栈**：uni-app、Vue 3、TypeScript、Vite、微信开发者工具和微信真机。沿用已锁定的依赖及前两轮检查。

**入口条件**：[第一轮计划](2026-11-15-uniapp-round-1-mvp.md)的 MVP 和[第二轮计划](2026-11-15-uniapp-round-2-parity.md)的功能补齐已完成。继续执行第一轮的三轮共同约定。真实服务或设备待验证的项目在本轮落实，功能缺口在本轮内修完。

## 任务 1 · 干净构建和页面覆盖检查

**检查对象**：`demo0-uniapp/package.json`、`package-lock.json`、`src/pages.json`、`src/manifest.json`、`dist/build/mp-weixin/`。**新增交付**：`demo0-uniapp/README.md`、`demo0-uniapp/docs/migration-acceptance.md`。后续任务仅修改能复现的问题所对应的新版文件。

- [x] 在干净的新版工作目录执行以下命令，确认可独立安装和构建。用户已在开发者工具导入新版并确认编译成功。

  ```powershell
  Set-Location demo0-uniapp
  npm ci
  npm run typecheck
  npm run build:mp-weixin
  ```

- [ ] 在微信开发者工具确认预览包体积、分包和最低基础库支持。体积或运行条件不符时定位大资源或具体 API，调整后复走原检查。
- [x] 从仓库根目录运行页面注册检查。对照新版源码和构建产物，核验全部页面、四个 Tab 顺序与默认首页。

  ```powershell
  $quantaLegacy = Get-Content -Raw -Encoding utf8 demo0-miniprogram/miniprogram/app.json | ConvertFrom-Json
  foreach ($quantaConfig in @('src/pages.json', 'dist/build/mp-weixin/app.json')) {
    $quantaNew = Get-Content -Raw -Encoding utf8 "demo0-uniapp/$quantaConfig" | ConvertFrom-Json
    $quantaMain = @($quantaNew.pages | ForEach-Object { if ($_ -is [string]) { $_ } else { $_.path } })
    $quantaSubPages = foreach ($quantaSub in $quantaNew.subPackages) {
      foreach ($quantaPage in $quantaSub.pages) {
        $quantaPagePath = if ($quantaPage -is [string]) { $quantaPage } else { $quantaPage.path }
        "$($quantaSub.root.TrimEnd('/'))/$quantaPagePath"
      }
    }
    $quantaAllPages = $quantaMain + @($quantaSubPages | Where-Object { $_ })
    $quantaDiff = Compare-Object $quantaLegacy.pages $quantaAllPages
    if ($quantaDiff) { $quantaDiff; throw "$quantaConfig 页面注册与旧版不一致" }
    if (($quantaLegacy.tabBar.list.pagePath -join ',') -ne ($quantaNew.tabBar.list.pagePath -join ',')) {
      throw "$quantaConfig Tab 路径或顺序与旧版不一致"
    }
    if ($quantaLegacy.pages[0] -ne $quantaMain[0]) { throw "$quantaConfig 默认首页与旧版不一致" }
  }
  ```

- [ ] 检查新版源码和构建引用均指向自身文件；检查无误后用原 AppID 生成预览。核对目标是测试接口，确认线上发布入口继续指向旧版。

## 任务 2 · 20 页 UI 与路由对照

**产出**：在 `demo0-uniapp/docs/migration-acceptance.md` 为每个页面写一行 `页面 | 旧版对照 | 关键状态 | 实测设备 | 通过/待验 | 证据`，引用两版截图或已有的旧版验证截图。截图使用测试数据，避免包含身份凭据。

| 一起验证的页面 | 关键路径和状态 |
| --- | --- |
| `home`、`follow`、`user-profile` | 推荐与热点、分类、无关注、加载失败、翻页、个人页互跳，返回保留列表 |
| `search`、`search-result`、`search-ai-detail` | 热词、历史、无结果、普通与 AI 搜索、来源跳原帖、慢请求和重试 |
| `publish`、`detail-life`、`detail-pro`、`publish-answer`、`answer-detail` | 两类内容、图片、键盘、互动、回答与回复、审核提示、权限及失败反馈 |
| `notification`、`notification-interaction` | 分类、未读、已读、不同通知目标、旧通知及已删除目标 |
| `mine`、`profile-edit`、`my-content`、`my-liked`、`my-collect`、`browse-history`、`login` | 游客与已登录、认证、简介及头像、审核状态、四类列表、退出、空态与失败重试 |

- [ ] 对照每个页面首屏和有关状态，重点看导航、底部栏、点击目标、长文、多图、图片加载、文字换行、键盘顶起、安全区和深层返回。用开发者工具补充窄屏与常见屏宽，计划在可用的 iOS 和 Android 各验一台；按实际机型记录，缺任一端单独列明。
- [ ] 校对 Vue 3 的 `onLoad`、`onShow`、`onUnload`、下拉刷新和列表触底。点入下级页返回，确认监听未重复、延迟回包不会覆盖当前状态。若页面使用 `scroll-view`，触底用组件的 `scrolltolower` 复核。[uni-app 页面生命周期](https://uniapp.dcloud.net.cn/tutorial/page.html)

## 任务 3 · 真机双账号验收和针对性回归

**产出**：同一份验收记录保存环境、设备、微信版本、测试账号代号、构建版本、可复查的内容 ID、实际命令与结果。

- [ ] 用两个真实测试微信账号确认访客浏览、登录恢复、退出和权限提示。A 发带图生活帖，B 搜到或在关注流找到后点赞、收藏和评论，A 从消息回到相应评论。A 提专业问题，B 回答并参与回复，B 从审核通知打开该回答，A 从问题详情打开并采纳该回答。随后验取消收藏、历史清空和账号切换的视图变化。
- [ ] 用真实测试服务验证搜索索引、AI 引用、图片上传和预览、实名认证状态、消息未读同步。需要审核的操作使用测试环境现有审核流程，让待审、通过和失败各有证据。
- [x] 在本机隔离服务中复跑推荐游标与会话隔离、重复曝光、权限或登录失效、429、发布结果未知后的原凭证恢复。由真实 Java 完成写入，在客户端模拟丢失成功响应，恢复时查到原帖。设备回归仍按本轮真机流程执行。

## 第三轮交付条件

- [ ] 20 个页面及对应功能均有验收记录。独立构建、UI 对照和双账号真机核心流程通过。把现有旧版问题、无法验证的外部条件与新版迁移回归分别记载，迁移回归修复后复测。必要真机或真实服务验收缺证据时，标明交付仍待该验收。
- [x] `demo0-uniapp/README.md` 写清支持的 Node/npm、安装和类型检查命令、测试接口变量、微信工具导入及预览路径。`docs/migration-acceptance.md` 记录通过项、测试设备、保留的已知问题和必要验收未完成项。
- [x] 核对开工前的目录基线。`demo0-miniprogram` 的 671 个文件与基线一致。`demo0-admin` 有同一工作区内的独立改动，迁移未写入这些文件。
- [ ] 交付新版源码与面向预览的构建产物，使用微信开发者工具复现扫码预览。

本机构建、逐页对照及隔离接口证据已汇入[迁移验收记录](../../../demo0-uniapp/docs/migration-acceptance.md)。模拟器逐页渲染、双账号真机与需用外部测试服务的项目尚待验证。
