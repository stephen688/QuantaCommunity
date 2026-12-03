# 量子社区 · 微信小程序新版

独立的 uni-app / Vue 3 / TypeScript 微信小程序。20 个页面沿用旧版路由、布局、样式和后端接口，包括 AI 搜索、我的点赞和浏览历史。

## 在微信开发者工具预览

当前验证环境为 Node.js v24.15.0、npm 11.15.0 和微信开发者工具 Stable 2.01.2510280。首次安装项目依赖、构建预览包：

```powershell
Set-Location D:/QuantaCommunity/demo0-uniapp
npm ci
npm run build:mp-weixin
```

在微信开发者工具选择「小程序 → 导入」，目录选 `D:/QuantaCommunity/demo0-uniapp/dist/build/mp-weixin`，使用原小程序 AppID 和有预览权限的微信账号。此目录仅用于开发者工具和扫码预览。改动源码后重新构建；需要自动重编译时运行 `npm run dev:mp-weixin`，导入 `D:/QuantaCommunity/demo0-uniapp/dist/dev/mp-weixin`。

## 接入隔离测试后端

从 `.env.example` 复制一份 `.env.local` 放在项目根目录，设置 `VITE_QUANTA_API_BASE_URL` 为隔离测试接口地址，然后重新构建。真机需使用已在微信小程序配置为合法请求、上传域名的 HTTPS 地址；本地 HTTP 地址只用于开发者工具。没有配置测试地址时，可以构建并打开界面，请求会提示缺少配置。

`VITE_QUANTA_SIMULATOR_LOGIN` 默认关闭。只有测试后端支持测试登录、且确实要在开发者工具模拟时才设为 `1`；真机仍使用微信登录。测试用 AppSecret 和服务凭据只在后端配置。新版的本地会话和提交记录使用独立的键名。

本机首轮联调地址为 `http://127.0.0.1:19191`。已导入的预览包通过 `.env.local` 使用此地址和模拟登录。

真机联调用两名有预览权限的测试微信用户。A 发带图生活帖，B 搜索、点赞、收藏和评论，A 从消息打开原帖。A 提问、B 回答，A 从问题详情找到新回答，B 收到回答审核结果。测试数据与线上分开。

## 本地检查

```powershell
npm run typecheck
npm test
npm run build:mp-weixin
npm run verify:mp-weixin
```

页面和组件由 Vue 渲染，公共适配层承接迁来的状态更新、生命周期和组件事件。微信自定义 Tab Bar 使用微信原生目录约定，图标、页面和依赖都在本项目内。

逐页对照、本地接口实测和设备验收状态见[迁移验收记录](docs/migration-acceptance.md)。
