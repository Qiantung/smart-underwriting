# AGENTS.md — 智能预核保系统 AI 编程协作与防越界规范（M0 冻结版）

> 本文档为全队 5 人使用 Cursor / Claude Code / Gemini / Antigravity / Windsurf 等 AI 编程工具协作开发时的**最高工程铁律**。任何成员启动 AI 会话前，必须让 AI 先读取本文件以及 `docs/contracts/openapi.yaml`、`docs/contracts/schema.sql`。

---

## 一、核心原则：契约驱动、物理隔离、严禁越界

1. **契约唯一真源（Single Source of Truth）**
   - 数据库表结构唯一真源：`docs/contracts/schema.sql`
   - 前后端 REST 接口唯一真源：`docs/contracts/openapi.yaml`
   - 跨模块标准数据结构唯一真源：`docs/contracts/samples/*.json` 与 `frontend/src/types/contract.ts`、`backend/app/schemas/common.py`
   - **禁止**任何业务模块私自修改表名、字段名、枚举值或路由路径。确需变更契约时，必须提交给**成员 A** 统一修订契约文档并同步全员。

2. **五人职责与代码目录独占边界（严禁修改他人目录）**

| 成员 | 角色定位 | **允许新建/修改的独占目录** | **只读引用目录（严禁擅自改动）** |
| :--- | :--- | :--- | :--- |
| **成员 A** | 工程底座（M0）+ 规则引擎与业务后端（M1）+ 统一部署 | `docs/contracts/`、`backend/app/core/`、`backend/app/db/`、`backend/app/schemas/`、`backend/app/engine/`、`backend/app/rules/`、`backend/app/products/`、`backend/app/cases/`、`backend/app/cards/`、`backend/app/audit/`、`backend/app/stats/`、`backend/app/main.py`、`deploy/` | `backend/app/ai\|ocr\|knowledge\|reports/`、`frontend/src/mobile/`、`frontend/src/admin/` |
| **成员 B** | AI 对话采集、多模态体检解析、知识解释（M2）+ PDF/长图渲染导出后端（M3 后端） | `backend/app/ai/`、`backend/app/ocr/`、`backend/app/knowledge/`、`backend/app/reports/`、`backend/scripts/`（B 自用调优脚本） | `backend/app/engine\|rules\|products\|cases\|cards\|audit\|stats/`、`frontend/` |
| **成员 C** | C 端移动端 App & Capacitor APK（M4）+ 两套报告静态 HTML/CSS 视觉模板（M3 视觉） | `frontend/src/mobile/`、`frontend/public/`、`frontend/capacitor.config.ts`、`frontend/android/`、`backend/app/templates/standard_report.html`、`backend/app/templates/integrated_doc.html` | `frontend/src/admin/`、`backend/`（除 `templates/` 外全部后端代码） |
| **成员 D** | B 端核保师 PC 管理后台（M5 纯前端） | `frontend/src/admin/` | `frontend/src/mobile/`、`backend/` |
| **成员 E** | 前置知识库与黄金测试集 + 黑盒质检验收 + 8 份报告样本 + 全案文档汇编（M6） | `tests/`、`docs/`（除 `docs/contracts/` 冻结区外） | `backend/app/`、`frontend/src/`（只提 Bug 单，不直接改业务代码） |

> **共享前端组件约定**：`frontend/src/components/ui/` 为 `shadcn/ui` 原子组件库，C 与 D 可按需通过 `npx shadcn@latest add <component>` 新增官方基础组件，但**禁止**在 `components/ui/` 中混入仅属于移动端或仅属于 PC 后台的业务耦合逻辑（业务组件须分别放入 `src/mobile/components/` 和 `src/admin/components/`）。

---

## 二、全局冻结业务口径（AI 写代码时严禁偏离）

1. **规则编号体系**
   - 全系统（数据库 `rule_code`、API 入参出参、B 端规则库页面、PDF 核保结论报告）统一使用课程官方格式：**`UW-CC-001` ～ `UW-CC-683`**（对应 `rule_export_规则清单.xlsx` 第 3～685 行）；新增规则自增为 `UW-CC-684`、`UW-CC-685`……
   - 数据库保留只读辅助映射字段 `legacy_rule_id`（`RULE-001` ～ `RULE-683`），仅用于自动对接成员 E 已交付的 `golden_test_cases.json` 与 `medical_knowledge_base.json`。

2. **规则条件树结构：任意深度递归嵌套 AST**
   - 严禁拼接 SQL 字符串或使用 `eval()` 执行自然语言条件！
   - 所有规则的触发条件统一序列化为递归 AST JSON：
     - 逻辑组节点：`{"type": "group", "logic": "AND" | "OR", "children": [ ... ]}`（支持无限层嵌套，满足复杂医学条件与括号优先级，亦向下兼容单层平铺条件）
     - 原子叶节点：`{"type": "atom", "field": "<标准英文key>", "op": "has" | "not_has" | "eq" | "neq" | "gte" | "lte" | "gt" | "lt", "value": <值>}`

3. **两段式无冲突核保裁决铁律**
   - **第一阶段（投保规则前置拦截）**：先筛选 `rule_type == "投保规则"` 的生效规则（年龄、5–6 类高危职业等）。一旦命中拒保，**立即短路终止**，输出前置拦截原因，不进入第二阶段核保规则匹配。
   - **第二阶段（核保规则两层裁决）**：
     - **组内优先级覆盖**：同一风险维度（`risk_group`，如高血压、甲状腺结节、乙肝、BMI、脂肪肝等）同时命中多条规则时，取 `priority` **数字最小**（优先级最高、最精细）的规则生效；若同组内最小 `priority` 存在平局，按核保从严序（`拒保 > 延期承保 > 加费承保+除外责任 > 加费承保 > 除外责任 > 标准体承保`）决胜。
     - **跨组从严与叠加合并**：汇总各风险维度胜出规则——任一维度为 `拒保` 则终判 `拒保`；无拒保但含 `延期承保` 则终判 `延期承保`（延期月数取已知最大值 `max`）；无拒保/延期且同时存在 `加费承保` 与 `除外责任` 时，终判 **`加费承保+除外责任`**（跨维度多条加费比例**累加**，除外部位去重合并）；前置通过且未命中任何非标规则则终判 `标准体承保`。

4. **自动转人工复核与工单生成规则**
   - 满足以下任一情形时，系统自动设 `need_manual_review = true`（报告显示 `是否转人工：是`）、生成工单号 `WO-YYYYMMDD-XXXX`，并推入 B 端人工复核队列（`review_status = "PENDING_REVIEW"`）：
     1. 最终核保结论为 `拒保` 或 `延期承保`；
     2. 命中的生效规则缺失关键结论参数（如延期缺月数、加费缺比例、除外缺具体部位）；
     3. 客户输入或体检报告识别出的疾病/阳性异常项在当前产品规则集中无对应覆盖规则（如《体检报告.pdf》中的 `胰腺回声增强`、`QRS时限增宽` 在部分险种无规则条目）。
   - 其余常规清晰案件：`need_manual_review = false`（报告显示 `是否转人工：否`、`工单号：-`、`review_status = "AUTO_APPROVED"`）。

5. **683 条原始规则“零删减原样入库”红线**
   - 导入脚本必须将 `rule_export_规则清单.xlsx` 全部 683 条规则（8 条投保规则 + 675 条核保规则）原样入库，**严禁在导入脚本中偷偷篡改原始笔误**（如 `UW-CC-023` 意外险 0–65 岁拒保、`UW-CC-002` 且/或误用与名称结论矛盾），必须保留原貌供课堂演示“核保师在 B 端无代码编辑器现场修正规则并实时生效”。

---

## 三、金融保险安全与监管合规红线（对齐金融监管总局 2026 指导意见）

1. **严禁大模型直接拍板核保结论**：核保结论的**唯一计算来源**是 M1 确定性规则引擎；大模型（M2）仅负责对话引导、非结构化数据抽取、医学科普与通俗解释。
2. **敏感隐私脱敏与密钥安全**：
   - API Key（DeepSeek / OpenAI / Gemini / Qwen 等）严禁硬编码进任何代码或提交 Git，仅允许从环境变量 `.env` 读取。
   - 报告输出与列表展示时，客户姓名与手机号必须支持合规脱敏（如 `测试用户A` / `李*某`、`138****0001`）。
3. **可解释性与人工复核留痕**（呼应指导意见第 16、17、22 条）：
   - 每笔案件必须完整持久化：原始输入/体检影像路径、问答记录、结构化要素快照、命中规则列表与命中要素、是否转人工及人工改判前后对比与改判理由时间戳审计日志。
   - 所有界面结论页、PDF 核保报告、代理人整合咨询文档必须醒目展示免责声明：`“本核保结论由智能核保系统自动生成，仅供参考。最终承保结论以保险公司正式核保意见为准。”`

---

## 四、Git 分支与联调约定

- `main`：稳定可演示主分支（仅通过 PR 合并，禁止强推）。
- 模块开发分支命名：`feat/m0-foundation`（A）、`feat/m1-engine`（A）、`feat/m2-ai-reports`（B）、`feat/m4-mobile-app`（C）、`feat/m5-admin-web`（D）、`test/m6-qa-docs`（E）。
- 每次会话采用“小步切片 + 边做边验”，单次提交必须保证 `backend` 启动不报错、`frontend` `tsc --noEmit` 类型检查通过。
