# 瑞泰人寿 · 智能对话预核保系统（`smart-underwriting`）

> 《保险运营程序设计与实践》作业四 — 基于 Vibe Coding 的智能对话预核保工具系统（C 端移动端 App + B 端核保师 PC 管理后台）。
> **当前里程碑状态**：
> - **`v1.0.0-m0`**：M0 工程底座与全量契约冻结存档；
> - **`v1.1.0-m1`**：M1 683 条确定性规则引擎与 28 组黄金测试集（双基线）100% 通过；
> - **`v1.2.0-fullstack`（当前主干）**：M0～M6 五人模块全量合流联调通过（含 35 病种零 404 权威知识库、两套官方报告 PDF/高清长图导出、Android 原生 `瑞泰智核保` APK 安装指南与四大险种 8 份规范 PDF 核保报告样本）。

---

## 一、五人分工与代码独占目录（开工必读 [`AGENTS.md`](./AGENTS.md)）

| 成员 | 模块职责 | 代码独占目录 | 核心交付物 |
| :--- | :--- | :--- | :--- |
| **成员 A** | **M0** 工程底座与契约 + **M1** 683条确定性规则引擎与核心业务后端 + 统一部署 | `docs/contracts/`、`backend/app/{core,db,schemas,products,rules,engine,cases,cards,audit,stats}/`、`deploy/` | `schema.sql`、`openapi.yaml`、683条规则引擎、What-If回测、多险种测算、电子名片与合规审计 API |
| **成员 B** | **M2** AI多轮对话状态机 & 体检报告多模态解析 & 医学知识解释 + **M3** PDF/长图渲染后端 | `backend/app/{ai,ocr,knowledge,reports}/` | 9要素+13病种追问 API、《体检报告.pdf》识别 API、科普/资料/人话翻译 API、标准报告与整合文档导出 API |
| **成员 C** | **M4** C端移动端 App & Capacitor Android `.apk` + **M3** 两套报告静态 HTML/CSS 视觉模板 | `frontend/src/mobile/`、`frontend/public/`、`backend/app/templates/*.html` | 移动端全流程界面、Android `.apk` 安装包、`standard_report.html` + `integrated_doc.html`（Day 7–8 交 B） |
| **成员 D** | **M5** B端核保师 PC 管理后台（React + `shadcn/ui` + ECharts） | `frontend/src/admin/` | 经营驾驶舱、683条规则库、**递归嵌套 AST 无代码编辑器** & 条件自测 & What-If弹窗、产品绑定、人工复核审计台 |
| **成员 E** | **M6** 前置知识库/黄金测试集 + 全流程黑盒质检 + ≥8份规范 PDF 报告样本 + 全案工程文档 | `tests/`、`docs/`（除 `contracts/` 外） | 35病种知识库、28组黄金测试集、字段准确率（≥90%）验收单、四大险种标体+非标体 PDF 报告样本集、终版文档包 |

---

## 二、M0 冻结核心契约清单（全员开发唯一真源）

1. **AI 防越界铁律**：[`AGENTS.md`](./AGENTS.md)
2. **需求说明书（PRD）**：[`docs/requirement.md`](./docs/requirement.md)
3. **系统架构设计说明书**：[`docs/architecture.md`](./docs/architecture.md)
4. **排期与验收切片计划**：[`docs/plan.md`](./docs/plan.md)
5. **数据库表结构与 5 款官方种子产品**：[`docs/contracts/schema.sql`](./docs/contracts/schema.sql)
6. **前后端全量 REST 接口契约（OpenAPI 3.1）**：[`docs/contracts/openapi.yaml`](./docs/contracts/openapi.yaml)
7. **跨模块 3 份标准 JSON 样例**：
   - [`01_customer_profile_and_field_dict.json`](./docs/contracts/samples/01_customer_profile_and_field_dict.json)（M2→M1 标准客户档案 & 25 项规则原子字段字典）
   - [`02_rule_ast_tree_samples.json`](./docs/contracts/samples/02_rule_ast_tree_samples.json)（`UW-CC-xxx` 任意深度递归嵌套 AST 条件树样例）
   - [`03_case_report_snapshot.json`](./docs/contracts/samples/03_case_report_snapshot.json)（标准核保报告 + 代理人整合咨询文档完整渲染快照样例）
8. **前端 TypeScript 全局契约类型**：[`frontend/src/types/contract.ts`](./frontend/src/types/contract.ts)

### M2～M6 全案交付、安装包与使用文档索引
- 📦 **Android 真机安装包（`瑞泰智核保` v1.0）**：[`releases/柳荫护家-main-34ebd5e-debug.apk`](./releases/柳荫护家-main-34ebd5e-debug.apk)（`6.36 MB`，开箱内置离线演示模式，亦支持连接真实后端）
- 📱 **Android 安装包使用与排障手册**：[`docs/移动端APK安装与使用指南.md`](./docs/移动端APK安装与使用指南.md)（含微信 `.apk.1` 改名安装、各品牌手机放行、离线/联机双模式与 10 大常见问题 Q&A）
- 🌟 **全系统已实现功能详单与答辩展示指南（大白话版）**：[`docs/系统功能全清单与汇报展示指南.md`](./docs/系统功能全清单与汇报展示指南.md)
- 🤖 **AI 多模态与防 404 科普 Prompt 设计说明**：[`docs/m2-prompt-design.md`](./docs/m2-prompt-design.md)
- 🛡️ **金融监管合规与安全留痕说明**：[`docs/合规与安全留痕说明.md`](./docs/合规与安全留痕说明.md)
- ✅ **全流程测试与准确率验收报告**：[`docs/测试与准确率验收报告.md`](./docs/测试与准确率验收报告.md)（配套 [`docs/report_samples/`](./docs/report_samples/) 四大险种 8 份规范 PDF 样本 & [`docs/M6黑盒验收与8份样本核验表.xlsx`](./docs/M6黑盒验收与8份样本核验表.xlsx)）
- 🎤 **课堂“黄金 5 分钟”实机演示剧本与 PPT 初稿**：[`docs/课堂演示与汇报.md`](./docs/课堂演示与汇报.md)

---

## 三、本地快速启动指南

### 1. 启动后端（成员 A / B）
> **注意**：后端依赖安装在 `backend/.venv` 虚拟环境中，请使用 `.venv` 下的 Python 启动（勿直接用未激活虚拟环境的系统全局 `python`）：
```powershell
cd backend
# 首次运行若未建虚拟环境：python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
（或直接在仓库根目录运行一键脚本：`.\deploy\start_backend.ps1`）
- 健康检查：`http://127.0.0.1:8000/api/v1/health`
- 在线接口文档：`http://127.0.0.1:8000/docs`

### 2. 启动前端（成员 C / D）
```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```
- 双端导航页：`http://localhost:5173/`
- C 端移动端入口：`http://localhost:5173/mobile`
- B 端核保师管理后台入口：`http://localhost:5173/admin`

### 3. 运行契约与测试校验（成员 A / E）
```powershell
pytest tests/
```
