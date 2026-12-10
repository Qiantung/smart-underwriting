-- ============================================================================
-- 智能对话预核保系统 — 数据库表结构契约与初始种子数据 (M0 冻结版)
-- 文件路径: docs/contracts/schema.sql
-- 适用引擎: SQLite 3.35+ (默认开启 WAL 与 FOREIGN KEY；语法兼容 PostgreSQL 迁移)
-- 维护责任人: 成员 A（其他模块严禁私自改表或改字段名）
-- ============================================================================

PRAGMA foreign_keys = ON;

-- ----------------------------------------------------------------------------
-- 1. 保险产品表 (products)
-- 对齐官方课件第 31/35 页原型与《核保结论报告模版.pdf》
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS products (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    product_code            TEXT    NOT NULL UNIQUE,
    product_name            TEXT    NOT NULL,
    product_category        TEXT    NOT NULL CHECK (product_category IN ('寿险', '健康险', '重疾险', '意外险')),
    coverage_summary        TEXT    NOT NULL,
    max_sum_assured_text    TEXT    NOT NULL DEFAULT '',
    age_range_label         TEXT    NOT NULL,
    occupation_range_label  TEXT    NOT NULL DEFAULT '1-4类',
    is_active               INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    sort_order              INTEGER NOT NULL DEFAULT 10,
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')),
    updated_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_products_category ON products(product_category, is_active);

-- ----------------------------------------------------------------------------
-- 2. 核保与投保规则库表 (rules)
-- 承载 rule_export_规则清单.xlsx 全量 683 条规则 (UW-CC-001 ~ UW-CC-683) 及新增规则
-- condition_ast_json 存储任意深度递归嵌套 AST 条件树 JSON
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS rules (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_code               TEXT    NOT NULL UNIQUE,                 -- 官方统一格式: UW-CC-001 ~ UW-CC-683+
    legacy_rule_id          TEXT,                                    -- 内部辅助映射: RULE-001 ~ RULE-683（对接黄金测试集）
    excel_row               INTEGER,                                 -- 原始 Excel 行号 (3..685)，新建规则为 NULL
    rule_name               TEXT    NOT NULL,
    product_category        TEXT    NOT NULL CHECK (product_category IN ('寿险', '健康险', '重疾险', '意外险')),
    rule_type               TEXT    NOT NULL DEFAULT '核保规则' CHECK (rule_type IN ('投保规则', '核保规则')),
    priority                INTEGER NOT NULL DEFAULT 10,             -- 数字越小优先级越高
    risk_group              TEXT    NOT NULL,                        -- 同风险维度分组键，如 disease:甲状腺结节 / metric:bmi
    condition_raw           TEXT    NOT NULL,                        -- 自然语言可读条件串（兼容 Excel 导入导出展示）
    condition_ast_json      TEXT    NOT NULL,                        -- 任意深度递归嵌套 AST JSON (group / atom)
    conclusion              TEXT    NOT NULL CHECK (conclusion IN ('标准体承保', '加费承保', '除外责任', '延期承保', '拒保')),
    extra_rate              REAL,                                    -- 加费比例(%)，如 20 代表 20%
    exclusion_part          TEXT,                                    -- 除外部位，如 "脂肪肝及其并发症"
    defer_months            INTEGER,                                 -- 延期月数，如 6
    description             TEXT    NOT NULL DEFAULT '',             -- 核保描述（展示在报告与页面）
    is_published            INTEGER NOT NULL DEFAULT 1 CHECK (is_published IN (0, 1)),
    has_param_warning       INTEGER NOT NULL DEFAULT 0 CHECK (has_param_warning IN (0, 1)), -- 标记原表缺失月数/比例等告警
    version                 INTEGER NOT NULL DEFAULT 1,
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')),
    updated_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_rules_lookup ON rules(product_category, rule_type, is_published, priority);
CREATE INDEX IF NOT EXISTS idx_rules_risk_group ON rules(product_category, risk_group);
CREATE INDEX IF NOT EXISTS idx_rules_legacy_id ON rules(legacy_rule_id);

-- ----------------------------------------------------------------------------
-- 3. 单产品规则绑定覆盖表 (product_rule_overrides)
-- 产品默认继承同险种全部已发布规则；可通过本表按单产品单独解绑(EXCLUDE)或跨规则增绑(INCLUDE)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS product_rule_overrides (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    product_code            TEXT    NOT NULL REFERENCES products(product_code) ON DELETE CASCADE,
    rule_code               TEXT    NOT NULL REFERENCES rules(rule_code) ON DELETE CASCADE,
    override_action         TEXT    NOT NULL CHECK (override_action IN ('INCLUDE', 'EXCLUDE')),
    operator_name           TEXT    NOT NULL DEFAULT '张规则设置员',
    reason                  TEXT    NOT NULL DEFAULT '',
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')),
    UNIQUE (product_code, rule_code)
);

CREATE INDEX IF NOT EXISTS idx_overrides_product ON product_rule_overrides(product_code);

-- ----------------------------------------------------------------------------
-- 4. C 端咨询对话会话表 (sessions)
-- id 即对应《核保结论报告模版.pdf》中的 "会话ID"
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sessions (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    session_uuid            TEXT    NOT NULL UNIQUE,
    entry_mode              TEXT    NOT NULL DEFAULT 'PRODUCT_FIRST' CHECK (entry_mode IN ('PRODUCT_FIRST', 'CHAT_FIRST')),
    target_product_code     TEXT    REFERENCES products(product_code) ON DELETE SET NULL,
    client_device_id        TEXT    NOT NULL DEFAULT 'anonymous-device',
    customer_name           TEXT    NOT NULL DEFAULT '测试用户A',
    customer_phone          TEXT    NOT NULL DEFAULT '13800000001',
    status                  TEXT    NOT NULL DEFAULT 'COLLECTING' CHECK (status IN ('COLLECTING', 'READY_TO_CONFIRM', 'EVALUATED', 'CLOSED')),
    turn_count              INTEGER NOT NULL DEFAULT 0,
    completeness_score      REAL    NOT NULL DEFAULT 0.0,
    missing_elements_json   TEXT    NOT NULL DEFAULT '[]',
    draft_profile_json      TEXT    NOT NULL DEFAULT '{}',
    dialogue_summary        TEXT    NOT NULL DEFAULT '',
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')),
    updated_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_sessions_device ON sessions(client_device_id, created_at DESC);

-- ----------------------------------------------------------------------------
-- 5. 上传影像与体检报告解析记录表 (uploaded_files)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS uploaded_files (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id              INTEGER REFERENCES sessions(id) ON DELETE SET NULL,
    file_name               TEXT    NOT NULL,
    mime_type               TEXT    NOT NULL,
    file_size_bytes         INTEGER NOT NULL DEFAULT 0,
    storage_path            TEXT    NOT NULL,
    ocr_status              TEXT    NOT NULL DEFAULT 'PENDING' CHECK (ocr_status IN ('PENDING', 'SUCCESS', 'FAILED')),
    extracted_metrics_json  TEXT    NOT NULL DEFAULT '{}',
    raw_model_name          TEXT    NOT NULL DEFAULT '',
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_files_session ON uploaded_files(session_id);

-- ----------------------------------------------------------------------------
-- 6. 会话多轮问答消息明细表 (session_messages)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS session_messages (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id              INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role                    TEXT    NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content_type            TEXT    NOT NULL DEFAULT 'text' CHECK (content_type IN ('text', 'file_upload', 'ocr_card', 'confirm_card', 'conclusion_card')),
    content                 TEXT    NOT NULL,
    structured_payload_json TEXT,
    attachment_id           INTEGER REFERENCES uploaded_files(id) ON DELETE SET NULL,
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_messages_session ON session_messages(session_id, id ASC);

-- ----------------------------------------------------------------------------
-- 7. 核保结论案件主快照表 (underwriting_cases)
-- 100% 覆盖《核保结论报告模版.pdf》全部 17 项主表字段 + 创新对比矩阵/科普快照/人工复核状态
-- id 对应报告模板 "结论编号"，task_id 对应 "任务ID"
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS underwriting_cases (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id                     INTEGER NOT NULL,
    session_id                  INTEGER REFERENCES sessions(id) ON DELETE SET NULL,
    client_device_id            TEXT    NOT NULL DEFAULT 'anonymous-device',
    customer_name_masked        TEXT    NOT NULL DEFAULT '测试用户A',
    customer_phone_masked       TEXT    NOT NULL DEFAULT '138****0001',
    product_code                TEXT    NOT NULL REFERENCES products(product_code),
    product_name                TEXT    NOT NULL,
    product_category            TEXT    NOT NULL CHECK (product_category IN ('寿险', '健康险', '重疾险', '意外险')),
    decision_stage              TEXT    NOT NULL CHECK (decision_stage IN ('STAGE_1_ELIGIBILITY', 'STAGE_2_UNDERWRITING', 'MANUAL_OVERRIDE')),
    initial_conclusion          TEXT    NOT NULL CHECK (initial_conclusion IN ('标准体承保', '加费承保', '除外责任', '加费承保+除外责任', '延期承保', '拒保')),
    final_conclusion            TEXT    NOT NULL CHECK (final_conclusion IN ('标准体承保', '加费承保', '除外责任', '加费承保+除外责任', '延期承保', '拒保')),
    elements_display_text       TEXT    NOT NULL,                        -- 模板 "核保要素" 格式化文本
    customer_profile_json       TEXT    NOT NULL,                        -- 归一化 CustomerProfile JSON（供 What-If 回测重跑）
    exclusion_part              TEXT    NOT NULL DEFAULT '-',            -- 模板 "除外部位"
    extra_rate                  REAL,                                    -- 数值型总加费比例(%)，无则 NULL
    extra_fee_display           TEXT    NOT NULL DEFAULT '-',            -- 模板 "加费信息"，如 "加费比例: 20%" 或 "-"
    defer_months                INTEGER,                                 -- 数值型最长延期月数，无则 NULL
    defer_display               TEXT    NOT NULL DEFAULT '-',            -- 模板 "延期月数"，如 "6个月" 或 "-"
    need_manual_review          INTEGER NOT NULL DEFAULT 0 CHECK (need_manual_review IN (0, 1)), -- 模板 "是否转人工" (1=是, 0=否)
    manual_review_reasons_json  TEXT    NOT NULL DEFAULT '[]',           -- 触发转人工的具体原因列表
    work_order_no               TEXT    NOT NULL DEFAULT '-',            -- 模板 "工单号"，如 "WO-20261210-0001" 或 "-"
    review_status               TEXT    NOT NULL DEFAULT 'AUTO_APPROVED' CHECK (review_status IN ('AUTO_APPROVED', 'PENDING_REVIEW', 'CONFIRMED', 'OVERRIDDEN')),
    hit_rule_codes_str          TEXT    NOT NULL DEFAULT '-',            -- 模板 "核保规则"，如 "UW-CC-007, UW-CC-010" 或 "-"
    uncovered_findings_json     TEXT    NOT NULL DEFAULT '[]',           -- 当前险种规则库未覆盖的阳性异常列表
    risk_highlights_json        TEXT    NOT NULL DEFAULT '[]',           -- 红/黄/绿核心风险点标注数组
    multi_product_matrix_json   TEXT    NOT NULL DEFAULT '[]',           -- 创新①: 同病多险种四险种横向对比结果快照
    knowledge_enrichment_json   TEXT    NOT NULL DEFAULT '{}',           -- 科普卡片 + 五分类补充资料清单 + 人话翻译/改善建议快照
    dialogue_summary            TEXT    NOT NULL DEFAULT '',             -- 对话问答摘要
    disclaimer                  TEXT    NOT NULL DEFAULT '本核保结论由智能核保系统自动生成，仅供参考。最终承保结论以保险公司正式核保意见为准。',
    reviewed_by                 TEXT,
    review_comment              TEXT,
    reviewed_at                 TEXT,
    created_at                  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')),
    updated_at                  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_cases_conclusion ON underwriting_cases(final_conclusion, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cases_product ON underwriting_cases(product_code, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cases_review ON underwriting_cases(review_status, need_manual_review, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cases_session ON underwriting_cases(session_id);

-- ----------------------------------------------------------------------------
-- 8. 案件命中规则证据明细子表 (case_hit_rules)
-- 100% 覆盖《核保结论报告模版.pdf》下方 "核保规则详情" 4 列 + 组内优先级覆盖追溯标志
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS case_hit_rules (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id                 INTEGER NOT NULL REFERENCES underwriting_cases(id) ON DELETE CASCADE,
    rule_code               TEXT    NOT NULL,                        -- 规则ID (UW-CC-xxx)
    rule_name               TEXT    NOT NULL,                        -- 规则名称
    rule_type               TEXT    NOT NULL,                        -- 投保规则 / 核保规则
    risk_group              TEXT    NOT NULL,
    priority                INTEGER NOT NULL,
    conclusion              TEXT    NOT NULL,
    extra_rate              REAL,
    exclusion_part          TEXT,
    defer_months            INTEGER,
    rule_description        TEXT    NOT NULL DEFAULT '',             -- 核保描述
    hit_elements_text       TEXT    NOT NULL DEFAULT '',             -- 命中要素，如 "收缩压=160"
    hit_evidence_json       TEXT    NOT NULL DEFAULT '[]',           -- 结构化原子证据数组
    is_group_winner         INTEGER NOT NULL DEFAULT 1 CHECK (is_group_winner IN (0, 1)), -- 1=生效规则(进报告表); 0=同组被高优规则覆盖的留痕规则
    overridden_by_rule_code TEXT                                     -- 若 is_group_winner=0，记录覆盖它的高优规则编号
);

CREATE INDEX IF NOT EXISTS idx_case_hit_rules_case ON case_hit_rules(case_id, is_group_winner DESC);
CREATE INDEX IF NOT EXISTS idx_case_hit_rules_code ON case_hit_rules(rule_code, is_group_winner);

-- ----------------------------------------------------------------------------
-- 9. 销售人员电子名片表 (agent_cards) — 成员 A 维护 API
-- 供 C 端“我的 -> 销售人员电子名片”存取，及 B 端整合咨询文档渲染附加
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent_cards (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    card_key                TEXT    NOT NULL UNIQUE,                 -- 默认 'default' 或客户端 client_device_id
    agent_name              TEXT    NOT NULL,
    phone                   TEXT    NOT NULL,
    license_no              TEXT    NOT NULL,                        -- 保险销售执业证号
    organization            TEXT    NOT NULL,                        -- 所属公司/分支机构
    title                   TEXT    NOT NULL DEFAULT '资深保险规划顾问',
    wechat_id               TEXT    NOT NULL DEFAULT '',
    wechat_qr_url           TEXT    NOT NULL DEFAULT '',             -- 微信二维码 Base64 DataURL 或静态资源 URL
    slogan                  TEXT    NOT NULL DEFAULT '专业预核保排雷 · 定制家庭保障方案',
    is_default              INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime')),
    updated_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
);

-- ----------------------------------------------------------------------------
-- 10. 监管合规审计日志表 (audit_logs)
-- 对齐金融监管总局 2026 年 6 月 18 日《关于银行业保险业人工智能安全开发应用的指导意见》第 16/17/22 条
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_logs (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type             TEXT    NOT NULL CHECK (entity_type IN ('CASE', 'RULE', 'PRODUCT', 'SYSTEM')),
    entity_id               TEXT    NOT NULL,                        -- 案件ID 或 规则编号 UW-CC-xxx
    action                  TEXT    NOT NULL,                        -- AUTO_EVALUATE / CONFIRM_INITIAL / MANUAL_OVERRIDE / RULE_UPDATE / RULE_CREATE / RULE_DELETE / RULE_IMPORT
    actor_name              TEXT    NOT NULL,
    actor_role              TEXT    NOT NULL,                        -- SYSTEM_ENGINE / UNDERWRITER / RULE_ADMIN
    reason                  TEXT    NOT NULL DEFAULT '',
    before_snapshot_json    TEXT,
    after_snapshot_json     TEXT,
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_logs(entity_type, entity_id, id DESC);

-- ============================================================================
-- 初始种子数据 (Seed Data)
-- 1) 课程官方原型 5 款代表产品（覆盖四大险种）
-- 2) 默认销售人员电子名片（开箱支持整合咨询文档预览导出）
-- ============================================================================

INSERT OR IGNORE INTO products (
    product_code, product_name, product_category, coverage_summary, max_sum_assured_text, age_range_label, occupation_range_label, is_active, sort_order
) VALUES
    ('LIFE-004',   '定期寿险家庭版',       '寿险',   '最高保额100万，覆盖身故与全残责任',                     '最高保额100万',   '0-60岁', '1-4类', 1, 10),
    ('HEALTH-001', '安心健康保2024',       '健康险', '住院医疗+重疾+门急诊，年度限额200万',                   '年度限额200万',   '0-65岁', '1-4类', 1, 20),
    ('CI-001',     '守护重疾保终身版',     '重疾险', '120种重疾+60种轻症，多次赔付，终身保障',                '最高保额80万',    '0-65岁', '1-4类', 1, 30),
    ('ACC-001',    '出行意外保综合计划',   '意外险', '意外身故/伤残+意外医疗+公共交通额外赔付',               '最高保额100万',   '0-65岁', '1-4类', 1, 40),
    ('LIFE-005',   '福满家园定期寿险2026', '寿险',   '定期寿险升级版，支持家庭支柱猝死额外关爱金',            '最高保额150万',   '0-60岁', '1-4类', 1, 50);

INSERT OR IGNORE INTO agent_cards (
    card_key, agent_name, phone, license_no, organization, title, wechat_id, wechat_qr_url, slogan, is_default
) VALUES (
    'default',
    '林瑞泰',
    '139-1088-6688',
    '02002811000080002026',
    '瑞泰人寿保险有限公司 · 北京分公司营业总部',
    '高级核保风险规划师',
    'ruitai_advisor_01',
    '',
    '前置客观预核保 · 不留拒保记录 · 协助定制最优保障组合',
    1
);
