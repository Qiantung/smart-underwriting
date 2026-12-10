# 项目任务拆解与交接验收计划（`plan.md` — M0 冻结版）

> 对齐《Vibe Coding智能核保工具课程 -瑞泰人寿.pptx》第 24–25 页工程化实施要求（“任务拆解落到模块与文件、小步切片、含明确验收点”）及全队最新“A/B 纯后端、C/D 纯前端与视觉、E 数据与质检文档”分工表。

---

## 一、模块切片与五人并行排期表

| 阶段 | 时间窗口 | 负责成员 | 模块与核心切片产物 | 可量化验收点（Definition of Done） |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 1：M0 底座与契约冻结** | Day 1–3 | **成员 A** | `AGENTS.md`、`docs/requirement.md`、`docs/architecture.md`、`docs/plan.md`、`docs/contracts/schema.sql`、`docs/contracts/openapi.yaml`、3 份标准 JSON 样例、FastAPI + React/shadcn/Capacitor 前后端脚手架、部署/穿透脚本 | 1) `schema.sql` 可在空 SQLite 零报错建表并写入 5 款官方产品；<br>2) FastAPI 启动后 `/api/v1/health` 与 `/docs` 正常访问，A/B 全部路由桩可查；<br>3) `frontend` 类型定义 `contract.ts` 与 `openapi.yaml` 100% 对齐。 |
| **Phase 2A：M1 规则引擎与核心业务后端** | Day 4–11 | **成员 A** | 1) `rule_export_规则清单.xlsx` 683 条原样解析入库脚本（`UW-CC-001`～`683`）+ Excel 导入导出 API；<br>2) 任意深度递归 AST 求值器 + 两段式无冲突核保引擎；<br>3) 规则 CRUD、条件自测、What-If 影响面回测 API；<br>4) 产品及单产品规则覆盖 API、案件快照保存检索、同病多险种测算、电子名片存取、人工复核改判审计日志、经营驾驶舱统计 API。 | 1) 683 条规则入库数量 = 683（8 条投保 + 675 条核保），`UW-CC-023` 等原始笔误原样保留；<br>2) 成员 E 的 **28 组黄金测试用例（`golden_test_cases.json`）100% 自动断言通过**（含 `UW-CC-023` 修复前后双基线）；<br>3) What-If 回测修改 `UW-CC-023` 时准确统计受影响历史案件。 |
| **Phase 2B：M2 AI 多模态与 M3 PDF 导出后端** | Day 4–11 | **成员 B** | 1) 9 项投保要素 + 13 种疾病树状追问多轮对话状态机（5–10 轮收敛）；<br>2) 《体检报告.pdf》/图片转高清图调用视觉模型抽取管道；<br>3) 接入 E 的 `medical_knowledge_base.json`（35 病种）+ 冷门病 LLM 动态兜底 + 核保术语人话翻译与可逆改善建议；<br>4) 挂载 C 的两套 HTML 模板，基于 Playwright/WeasyPrint 输出标准 PDF 报告与整合咨询 PDF/长图。 | 1) 上传《体检报告.pdf》关键指标（180.5cm/94.5kg/BMI 29.0/133/81/5 项阳性异常）抽取准确率 ≥ 90%；<br>2) 输出的客户档案 JSON 100% 符合 `01_customer_profile_and_field_dict.json` 字段约束；<br>3) 导出的标准 PDF 报告完整包含模板全部 17+4 项字段、中文字体清晰不乱码。 |
| **Phase 2C：M3 视觉模板 + M4 C 端移动端 App** | Day 4–12 | **成员 C** | 1) **[Day 7–8 优先交 B]** `standard_report.html` 与 `integrated_doc.html` 两套高颜值静态 HTML/CSS 模板；<br>2) `src/mobile/` 双入口首页、多轮对话流与相机/文件上传、客户信息确认卡片、单险种结论与多险种红黄绿对比矩阵、科普与资料清单卡片、电子名片设置页、整合文档勾选导出弹窗、历史咨询记录页；<br>3) Capacitor Android `.apk` 封装与 iOS PWA 配置。 | 1) Day 8 前交付两套静态模板给 B，不阻塞后端 PDF 调优；<br>2) 先用本地 Mock 跑通全流程 UI，Day 11 切真实接口；<br>3) Android `.apk` 真机可正常打开、调用相机/相册上传体检报告并下载 PDF。 |
| **Phase 2D：M5 B 端核保师 PC 管理后台** | Day 4–12 | **成员 D** | `src/admin/`（基于 React + `shadcn/ui` + ECharts）：<br>1) 概览经营驾驶舱；<br>2) 683 条规则分页筛选、Excel 导入导出、**递归嵌套 AST 无代码可视化规则编辑器**、条件自测沙箱、保存前 What-If 影响面回测弹窗；<br>3) 产品管理与单产品规则启停绑定页；<br>4) 核保结论检索与详情/PDF 预览下载页；<br>5) 待人工复核工作台与监管审计时间轴。 | 1) 递归规则编辑器可流畅编辑平铺规则及嵌套规则（如现场将 `UW-CC-023` 改为 `年龄 ≥ 66`、将 `UW-CC-002` 改为 `AND + 子 OR 组`）并保存实时生效；<br>2) 人工改判必须填写理由并实时刷新审计日志时间轴。 |
| **Phase 3：全栈合流联调与部署** | Day 13–15 | **A 统筹**<br>B/C/D 协同 | 1) A 合并 B 后端路由与依赖，统一部署公网 HTTPS / 本地 Cloudflare Tunnel；<br>2) C 与 D 前端代码合入主仓部署至 Vercel / Cloudflare Pages；<br>3) C 切换生产 HTTPS 地址打出正式演示版 `.apk`。 | 手机端 App 修改前测算意外险被 `UW-CC-023` 拦截 → 电脑端后台无代码修改保存 → 手机端重测秒变“标准体承保”并下载双端一致的 PDF 报告。 |
| **Phase 4：M6 黑盒验收、8 份报告样本与演示彩排** | Day 16–18 | **成员 E 主导**<br>全员彩排 | 1) 全流程黑盒测试与字段抽取准确率（≥ 90%）统计表；<br>2) 跑出并逐字段核验四大险种（寿险/健康险/重疾险/意外险）标准体 + 非标体共 **≥ 8 份 PDF 核保报告样本**；<br>3) 汇编最终工程文档包、合规留痕说明与 5 分钟实机演示剧本。 | 1) ≥ 8 份 PDF 报告字段零缺失、结论 100% 准确；<br>2) 文档包齐备（PRD、架构设计、`schema.sql`、`openapi.yaml`、测试报告、演示分工说明）。 |

---

## 二、跨成员关键交接物核对表

1. **A → B / C / D（Day 3，即本 M0 交付包）**：脚手架代码、`docs/contracts/schema.sql`、`docs/contracts/openapi.yaml`、`docs/contracts/samples/*.json`、`frontend/src/types/contract.ts`。
2. **C → B（Day 7–8）**：`backend/app/templates/standard_report.html` + `backend/app/templates/integrated_doc.html`（使用 Jinja2 变量占位符绑定 `03_case_report_snapshot.json` 字段）。
3. **A ↔ B（Day 9–11）**：B 的对话/体检解析产出的 `CustomerProfile` 直接传给 A 的规则引擎服务函数/接口；B 渲染 PDF 时直接调用 A 封装好的 `CaseSnapshot` 查询接口。
4. **A / B / C / D → E（Day 14–16）**：公网演示链接、Android `.apk` 安装包、数据库 `schema.sql`、最终 `openapi.yaml`、Prompt 设计说明与系统运行截图。
