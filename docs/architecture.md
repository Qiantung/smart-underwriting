# 系统设计说明书（Architecture Design）— 智能对话预核保系统（M0 冻结版）

---

## 一、总体架构与技术选型

本系统采用 **“一套响应式前端工程（双端路由隔离 + Capacitor 原生封装） + 统一模块化 FastAPI 后端 + 零配置 SQLite 持久化 + 确定性 AST 规则引擎与大模型能力严密解耦”** 的分层架构。

### 1.1 系统分层架构图

```mermaid
flowchart TD
    subgraph Client["前端交互层 (React 18 + TS + Vite + Tailwind + shadcn/ui)"]
        M4["C端移动端 App (src/mobile)\n双入口首页 · 多轮对话 · 拍照传体检报告\n信息确认卡 · 多险种对比 · 电子名片与整合导出\n[Capacitor Android APK / iOS PWA]"]
        M5["B端核保师 PC 后台 (src/admin)\n经营驾驶舱(ECharts) · 683条规则管理\n递归AST无代码编辑器 & 条件自测 & What-If回测\n产品与规则绑定 · 核保结论管理 · 人工复核与审计台"]
    end

    subgraph Server["后端服务编排层 (Python FastAPI /api/v1)"]
        subgraph MemberA["成员 A：确定性计算与数据底座 (M0 + M1)"]
            R_Rules["rules / products 路由\n683条Excel解析导入导出 · CRUD · 自测 · What-If"]
            R_Engine["engine 确定性核保引擎\n阶段1:投保前置拦截 → 阶段2:组内优先级+跨组从严叠加\n同病多险种并发测算 · 自动转人工判定"]
            R_Cases["cases / cards / audit / stats 路由\n案件快照 · 电子名片 · 人工改判审计 · 驾驶舱统计"]
        end

        subgraph MemberB["成员 B：AI 多模态中枢与文档渲染引擎 (M2 + M3)"]
            R_AI["ai 对话采集状态机\n9项投保要素完备校验 + 13种疾病树状追问"]
            R_OCR["ocr 多模态体检报告解析\nPDF转高清图 → 视觉大模型抽取指标与阳性异常"]
            R_KB["knowledge 医学知识与解释服务\n35项权威知识库精准检索 + LLM兜底 + 人话翻译/改善建议"]
            R_PDF["reports 统一文档导出引擎\nPlaywright/WeasyPrint 渲染标准PDF报告 & 整合咨询PDF/长图"]
        end
    end

    subgraph Storage["数据与知识资产层"]
        DB[("SQLite 数据库 (underwriting.db)\nproducts / rules / product_rule_overrides\nsessions / messages / cases / case_hit_rules\nmanual_reviews / audit_logs / agent_cards")]
        Assets["静态核心数据资产\nrule_export_规则清单.xlsx (683条)\nmedical_knowledge_base.json (35病种+60权威链接)\n标准字段字典与高频疾病统计.json\nstandard_report.html / integrated_doc.html"]
        LLM["外部商业大模型 API\nLLM JSON Mode (对话抽取/人话解释)\nVision LLM (体检报告多模态识别)"]
    end

    M4 <-->|"REST JSON / Multipart / PDF Stream"| Server
    M5 <-->|"REST JSON / Excel / PDF Stream"| Server
    R_AI -->|"输出标准 CustomerProfile JSON"| R_Engine
    R_OCR -->|"回填身高/体重/BMI/血压/异常项"| R_AI
    R_PDF -->|"读取完整案件快照 CaseSnapshot"| R_Cases
    MemberA <--> DB
    MemberB <--> DB
    Assets --> MemberA
    Assets --> MemberB
    MemberB <--> LLM
```

### 1.2 核心技术栈选型理由（严格遵循“少造轮子、零成本高稳定演示”原则）

| 层级 | 技术选型 | 选型理由与工程优势 |
| :--- | :--- | :--- |
| **前端核心** | React 18 + TypeScript + Vite + TailwindCSS + `shadcn/ui` | 组件代码直接落盘可控、视觉现代干净；通过 `src/mobile` 与 `src/admin` 物理分目录，让 C 与 D 在同一套类型定义（`contract.ts`）下零冲突并行开发。 |
| **数据可视化** | Apache ECharts | 快速实现 B 端经营驾驶舱的环形占比图、Top 10 规则柱状图与转化漏斗图。 |
| **移动端真机** | Capacitor 6 (Android `.apk`) + Web App Manifest (iOS PWA) | 0 元免域名 ICP 备案、免小程序金融/医疗类目限制，支持真机桌面图标启动、原生相机拍体检报告与本地保存 PDF。 |
| **后端框架** | Python 3.11+ & FastAPI + Pydantic v2 | 原生契合 OpenAPI 3.1 规范，既能极速编写确定性 AST 规则计算，又能无缝衔接大模型 SDK 与 PDF 渲染库。 |
| **数据库** | SQLite 3（开启 WAL 模式与外键约束） | 单文件零外部依赖，课堂实机演示彻底杜绝云数据库断连或冷启动超时；SQL 语法同时保持向 PostgreSQL 平滑迁移兼容。 |
| **规则引擎** | 自研纯 Python 递归 AST 树求值器 | **100% 确定性计算、零大模型幻觉、毫秒级并发回测**；既能原样表达全部 683 条 Excel 规则，又支持后台任意层括号嵌套的无代码可视化配置。 |
| **报告渲染** | HTML5/CSS3 模板 + Playwright / WeasyPrint | 像素级还原《核保结论报告模版.pdf》表格排版与中文字体，一套渲染接口同时服务标准核保报告与代理人整合咨询文档/高清长图。 |

---

## 二、核心算法与数据结构设计

### 2.1 任意深度递归嵌套 AST 条件树（`condition_ast`）

为同时满足：① 683 条原始自然语言规则无损入库；② 修正复杂医学条件（如 `UW-CC-002`：`疾病患有高血压 且 (收缩压≥160 或 舒张压≥100)`，甚至三层以上嵌套条件）；③ B 端可视化规则编辑器递归组件渲染，所有规则条件统一采用如下可辨识联合类型（Discriminated Union）：

```json
{
  "type": "group",
  "logic": "AND",
  "children": [
    {
      "type": "atom",
      "field": "diseases",
      "op": "has",
      "value": "高血压"
    },
    {
      "type": "group",
      "logic": "OR",
      "children": [
        { "type": "atom", "field": "systolic_bp", "op": "gte", "value": 160 },
        { "type": "atom", "field": "diastolic_bp", "op": "gte", "value": 100 }
      ]
    }
  ]
}
```

- **支持的原子字段（共 20 个标准字段 + 扩展基础要素）**：严格绑定 `01_customer_profile_and_field_dict.json`，包括 `age`、`gender`、`occupation_class`、`height_cm`、`weight_kg`、`bmi`、`is_smoking`、`is_drinking`、`diseases`、`disease_grade`、`disease_severity`、`systolic_bp`、`diastolic_bp`、`on_medication`、`has_complication`、`tirads_grade`、`nodule_max_diameter_mm`、`fasting_glucose_mmol_l`、`hbv_status`、`liver_function_normal`、`years_since_diagnosis`、`is_pregnant`、`pregnancy_complication`、`hobby`、`disability_grade`。
- **支持的 8 种标准算子**：`has`（患有/包含）、`not_has`（未患有）、`eq`（等于）、`neq`（不等于）、`gte`（大于等于 `≥`）、`lte`（小于等于 `≤`）、`gt`（大于 `>`）、`lt`（小于 `<`）。
- **求值与证据追溯语义**：
  - 当客户未提供某个原子条件所需的细分字段（值为 `null`）时，该原子条件判定为 `false`（不误触发，同时引擎可将该缺失字段记录到 `missing_fields_hint` 提示补充）；
  - 当节点求值为 `true` 时，递归向上汇总实际触发命中的叶节点证据快照（例如 `["疾病=高血压", "收缩压=160"]`），直接填入核保报告子表的 **“命中要素”** 栏。

### 2.2 两段式无冲突核保裁决流水线

```mermaid
flowchart LR
    In["输入: CustomerProfile\n+ 目标产品编码 product_code"] --> Norm["Step 0: 预处理与同义归一\n· 身高体重自动算 BMI\n· 血压自动派生高血压等级\n· 265项疾病别名同义归一"]
    Norm --> Load["加载目标产品生效规则集\n(险种默认规则 ± 单产品覆盖绑定)"]
    Load --> S1{"Step 1: 投保规则前置校验\n(rule_type = 投保规则)"}
    S1 -->|"命中拒保 (如超龄/5-6类职业)"| Stop1["前置拦截终止\n结论 = 拒保\n记录前置命中规则 UW-CC-xxx"]
    S1 -->|"全部通过"| S2A["Step 2A: 核保规则全扫描\n按风险维度 risk_group 分组"]
    S2A --> S2B["Step 2B: 组内优先级覆盖\n每组仅保留 priority 最小者\n(平局按核保从严序决胜)"]
    S2B --> S2C["Step 2C: 跨组从严与叠加合并\n拒保 > 延期(max月数) > 加费(累加%)+除外(合并部位) > 标体"]
    Stop1 --> Review["Step 3: 转人工复核判定\n拒保/延期 | 命中规则缺参数 | 存在未覆盖异常\n→ need_manual_review=true + 生成工单号"]
    S2C --> Review
    Review --> Out["持久化 CaseSnapshot\n输出结论 + 证据追溯 + 科普/资料清单联动"]
```

- **风险维度（`risk_group`）自动归属规则**：
  1. 若规则条件中引用了 `diseases` 原子（如 `疾病患有甲状腺结节`），以归一化后的**标准疾病编码**（如 `disease:甲状腺结节`、`disease:乙肝`）作为 `risk_group`，确保 `UW-CC-003`（甲状腺结节 3 级 ≤10mm → P15 除外）与 `UW-CC-285`（甲状腺结节兜底 → P25 拒保）分在同一风险组内，由精细规则 `P15` 正确覆盖宽泛规则 `P25`；
  2. 若规则未引用 `diseases`（如纯指标规则 `BMI ≥ 27`、`收缩压 ≥ 160 或 舒张压 ≥ 100`、`是否怀孕 = 是`、`爱好 = extreme_sport`），则按主指标归入对应指标风险组（`metric:bmi`、`disease:高血压`、`metric:pregnancy`、`metric:hobby`、`metric:disability`）。

---

## 三、全业务数据流与跨模块接口交互时序

```mermaid
sequenceDiagram
    actor User as 客户 / 代理人 (C端 M4)
    participant AI as AI与报告服务 (成员B: M2/M3)
    participant Eng as 规则引擎与业务服务 (成员A: M1)
    participant DB as SQLite 数据库
    actor UW as 核保师 (B端 M5)

    User->>AI: 1. 发起会话 / 发送对话消息 (POST /sessions/{id}/chat)
    opt 上传《体检报告.pdf》或图片
        User->>AI: POST /ocr/medical-report (multipart/form-data)
        AI-->>User: 返回结构化抽取指标与5项阳性异常并自动合并入会话档案
    end
    AI->>DB: 保存消息记录与当前提取的 draft_profile_json
    AI-->>User: 返回追问话术 + 要素采集进度 + 是否可弹出“客户信息确认卡片”

    User->>Eng: 2. 核对确认卡片后提交预核保 (POST /underwriting/evaluate)
    Eng->>DB: 读取目标产品生效规则集 (683条 AST)
    Eng->>Eng: 执行两段式核保裁决 + 同病多险种对比 + 转人工判定
    Eng->>DB: 写入 cases 快照、case_hit_rules 明细、待复核工单(如需)
    Eng-->>User: 返回完整核保结论、命中规则证据、四险种对比矩阵

    User->>AI: 3. 请求疾病科普、资料清单与人话解释 (POST /knowledge/enrich)
    AI-->>User: 返回权威医学科普(含链接/日期) + 五分类资料清单 + 人话翻译/改善建议

    User->>AI: 4. 下载标准报告或整合咨询文档 (GET /reports/cases/{id}/standard.pdf 或 POST /reports/integrated)
    AI->>DB: 读取完整 CaseSnapshot + 代理人电子名片 (agent_cards)
    AI-->>User: 渲染 standard_report.html / integrated_doc.html 输出 PDF 或长图

    UW->>Eng: 5. B端查看待复核队列 / 人工改判 (POST /audit/cases/{id}/review)
    Eng->>DB: 更新最终核保结论 + 写入不可篡改的 audit_logs 时间戳记录
    Eng-->>UW: 返回最新案件状态与完整监管审计时间轴
```

---

## 四、合规、安全与高可用演示保障设计

1. **监管合规三道防线（落实金融监管总局 2026 指导意见第 16/17/22 条）**：
   - **决策可解释（第 22 条）**：大模型不参与核保结论裁决；每份结论绑定唯一 `case_no`、规则编号 `UW-CC-xxx`、精确条件树版本与原子命中证据（如 `BMI=29.0 ∈ [27, 32]`）。
   - **高风险人工干预（第 16/17 条）**：拒保件、延期件、原始规则参数缺失件及含未覆盖医学异常件 100% 自动拦截进入人工复核工作台，核保师可调阅原始体检报告影像并一键确认或录入理由改判。
   - **全链路审计留痕（第 22 条）**：`audit_logs` 表记录每一次规则修改（修改前后 JSON 快照）、每一次自动核保与每一次人工改判的操作人、动作、前后值对比与精确时间戳。
2. **隐私保护与安全审查**：
   - SQLite 全程采用参数化查询防 SQL 注入；上传文件限制扩展名（`.pdf/.png/.jpg/.jpeg/.webp`）与大小上限（≤ 20MB）防恶意文件上传；前端渲染科普与问答内容全部经 React 转义防 XSS；报告与列表默认对姓名、手机号脱敏显示。
3. **课堂实机演示双通道高可用方案**：
   - **云端免备案通道**：前端托管于 Vercel / Cloudflare Pages（自动 HTTPS），后端支持 Render Docker 一键部署；
   - **零冷启动本地穿透通道（推荐课堂主用）**：提供 `deploy/start_local_dev.ps1` 与 `deploy/start_cloudflare_tunnel.ps1`，演示笔记本本地跑 FastAPI + SQLite（零网络延迟、无免费容器休眠），通过 Cloudflare Quick Tunnel 一秒生成公网 `https://xxx.trycloudflare.com` 供手机真机 `.apk` 拍照直连。
