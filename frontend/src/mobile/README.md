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
