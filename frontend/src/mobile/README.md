# 柳荫护家 M4 源码交付

以仓库根目录为基准，按压缩包内的路径放置文件。覆盖成员 C 的 `frontend/src/mobile/MobileApp.tsx` 入口，补入同目录的 `prototype/` 及 `frontend/public/mobile-demo/`。仓库的 `frontend/src/App.tsx` 已注册 `/mobile`。

## 本地运行

先启动小组后端。在仓库 `frontend/` 中安装项目依赖并运行 `npm run dev`，打开 `http://localhost:5173/mobile`。

- `VITE_USE_MOCK=false` 且 `VITE_API_BASE_URL` 留空时，请求通过仓库 Vite 的 `/api` 代理转发至本机 8000 端口。
- `VITE_USE_MOCK=true` 使用 Mock。修改 `.env` 后重启 Vite。
- 部署时可用 `VITE_API_BASE_URL` 指定后端根地址，地址末尾使用域名或端口即可。
- 手动联调可通过地址栏的 `?api=http://127.0.0.1:8000` 显式切换指定后端。

## 文件职责

| 路径 | 内容 |
|---|---|
| `frontend/src/mobile/MobileApp.tsx` | 仓库移动端入口、运行配置和移动端 manifest 接入 |
| `frontend/src/mobile/prototype/app.js` | 渲染页面和处理咨询、档案、评估、历史、名片、预览与导出 |
| `frontend/src/mobile/prototype/api.js` | 请求封装、接口字段映射与 Mock／真实模式切换 |
| `frontend/src/mobile/prototype/mock.js`、`report.js` | 本地 Mock 数据、服务和演示报告 |
| `frontend/src/mobile/prototype/screen.html`、`style.css` | 页面结构和样式 |
| `frontend/src/mobile/prototype/preview.py` | 从同一套源码重新生成独立 HTML |
| `frontend/public/mobile-demo/` | manifest、图标和水岸图片 |

独立 HTML 默认走 Mock，带 `?api=...` 时连接真实后端。放置源码后，在仓库根目录运行 `python -X utf8 frontend/src/mobile/prototype/preview.py` 可生成独立 HTML。

正式 PDF／PNG 由 B 的后端接口返回。两套正式报告模板已在远程 M4 分支的 `backend/app/templates/`，合流后以实际成品核对版式。正式补件提交和复评仍待接口，本机补件只保存在当前浏览器。APK 打包与真机能力另行验收。

## 组长验收清单修订版

本包中的 Android 原生工程已生成，解压后可直接同步。构建需要兼容 Gradle 的 JDK 17 与 Android SDK，先在 Android Studio 配置 SDK 路径和 Gradle JDK。

```powershell
Set-Location frontend
npm install
npm run typecheck
npm run build
npx cap sync android
npx cap open android
```

正式 HTTPS 包使用默认设置。课程临时局域网联调时，在同一个 PowerShell 中先设 `$env:WILLOW_ANDROID_LAN='1'`，然后执行 `npx cap sync android` 和 `android\gradlew.bat` 的构建流程。该开关同时控制 WebView scheme 和 Manifest 的明文流量。请让 A 配置本地后端监听局域网网卡并允许 `http://localhost` 来源。真机在「我的 → 连接设置」输入该电脑的局域网后端根地址。明文模式供测试数据与临时局域网使用。

```powershell
Set-Location android
.\gradlew.bat assembleDebug
```

APK 预期位于 `frontend/android/app/build/outputs/apk/debug/app-debug.apk`。安装后核对照片拍摄、系统选图、PDF/PNG 保存应用或分享目标、取消分享及切换后端。Camera 调用使用系统选择器且 `saveToGallery=false`，按 Capacitor Camera 6 的要求使用系统授权机制。报告写入原生缓存后由系统分享面板提供保存或转发路径。

验证基线为 M4 `33b927e` 与 `origin/main` `1d6f018` 的本地合流。交付包按仓库路径解压，正式报告模板沿用 M4 分支已有两份文件。
