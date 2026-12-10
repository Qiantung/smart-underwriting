/**
 * 瑞泰人寿·智能对话预核保系统 — 前端全局冻结类型契约 (M0 冻结版)
 * 严格镜像 docs/contracts/openapi.yaml
 * 成员 C (src/mobile/) 与 成员 D (src/admin/) 直接从此文件按需 import，严禁私自篡改字段名！
 */

export type ProductCategory = "寿险" | "健康险" | "重疾险" | "意外险";
export type RuleType = "投保规则" | "核保规则";
export type RuleBaseConclusion =
  | "标准体承保"
  | "加费承保"
  | "除外责任"
  | "延期承保"
  | "拒保";

export type CaseFinalConclusion =
  | RuleBaseConclusion
  | "加费承保+除外责任";

export type ReviewStatus =
  | "AUTO_APPROVED"
  | "PENDING_REVIEW"
  | "CONFIRMED"
  | "OVERRIDDEN";

export type RiskTrafficLight = "GREEN" | "YELLOW" | "RED";

export type ConditionOperator =
  | "has"
  | "not_has"
  | "eq"
  | "neq"
  | "gte"
  | "lte"
  | "gt"
  | "lt";

// ============================================================================
// 1. 任意深度递归嵌套 AST 规则条件树
// ============================================================================
export interface ConditionAtomNode {
  type: "atom";
  field: string;
  op: ConditionOperator;
  value: string | number | boolean;
  unit?: string | null;
}

export interface ConditionGroupNode {
  type: "group";
  logic: "AND" | "OR";
  children: ConditionNode[];
}

export type ConditionNode = ConditionGroupNode | ConditionAtomNode;

// ============================================================================
// 2. 标准客户结构化档案 (CustomerProfile)
// ============================================================================
export interface CustomerProfile {
  customer_name?: string | null;
  customer_phone?: string | null;
  age?: number | null;
  gender?: "男性" | "女性" | null;
  occupation_name?: string | null;
  occupation_class?: number | null;
  height_cm?: number | null;
  weight_kg?: number | null;
  bmi?: number | null;
  is_smoking?: boolean | null;
  is_drinking?: boolean | null;
  diseases?: string[];
  disease_grade?: number | null;
  disease_severity?: string | null;
  systolic_bp?: number | null;
  diastolic_bp?: number | null;
  on_medication?: boolean | null;
  has_complication?: boolean | null;
  tirads_grade?: number | null;
  nodule_max_diameter_mm?: number | null;
  fasting_glucose_mmol_l?: number | null;
  hbv_status?: "small_three_positive" | "big_three_positive" | null;
  liver_function_normal?: boolean | null;
  years_since_diagnosis?: number | null;
  is_pregnant?: boolean | null;
  pregnancy_complication?: boolean | null;
  hobby?: string | null;
  disability_grade?: number | null;
  extra_lab_metrics?: Record<string, unknown>;
}

// ============================================================================
// 3. 产品与规则库模型 (B端 M5 & C端 M4)
// ============================================================================
export interface Product {
  id?: number;
  product_code: string;
  product_name: string;
  product_category: ProductCategory;
  coverage_summary: string;
  max_sum_assured_text?: string;
  age_range_label: string;
  occupation_range_label: string;
  is_active: boolean;
  bound_rules_count?: number;
  updated_at?: string;
}

export interface ProductRuleBindingItem {
  rule_code: string;
  rule_name: string;
  rule_type: RuleType;
  priority: number;
  conclusion: RuleBaseConclusion;
  condition_raw?: string;
  binding_source: "CATEGORY_DEFAULT" | "OVERRIDE_INCLUDE" | "OVERRIDE_EXCLUDE";
  effective_enabled: boolean;
}

export interface RuleItem {
  rule_code: string; // UW-CC-001 ~ UW-CC-683+
  legacy_rule_id?: string | null;
  excel_row?: number | null;
  rule_name: string;
  product_category: ProductCategory;
  rule_type: RuleType;
  priority: number;
  risk_group: string;
  condition_raw: string;
  condition_ast: ConditionNode;
  conclusion: RuleBaseConclusion;
  extra_rate?: number | null;
  exclusion_part?: string | null;
  defer_months?: number | null;
  description: string;
  is_published: boolean;
  has_param_warning?: boolean;
  referenced_fields?: string[];
  updated_at?: string;
}

export interface RuleUpsertRequest {
  rule_name: string;
  product_category: ProductCategory;
  rule_type: RuleType;
  priority: number;
  risk_group?: string | null;
  condition_ast: ConditionNode;
  conclusion: RuleBaseConclusion;
  extra_rate?: number | null;
  exclusion_part?: string | null;
  defer_months?: number | null;
  description?: string;
  is_published?: boolean;
  operator_name?: string;
  change_reason?: string;
}

export interface RuleFieldEnumOption {
  label: string;
  value: string | boolean | number;
}

export interface RuleFieldMetaItem {
  field_key: string;
  field_cn: string;
  value_type: "int" | "float" | "bool" | "enum" | "disease_list";
  unit?: string;
  toubao_element_no?: number | null;
  note?: string;
  allowed_ops: ConditionOperator[];
  enum_values?: Array<string | boolean | number>;
  enum_options?: RuleFieldEnumOption[];
}

export interface RuleFieldDictionaryResponse {
  fields: RuleFieldMetaItem[];
  operators: Array<{ op: ConditionOperator; label_cn: string; symbol: string }>;
  common_diseases: string[];
}

// ============================================================================
// 4. 核保裁决、案件快照、多险种对比、科普与资料清单
// ============================================================================
export interface AtomHitEvidence {
  field: string;
  field_cn: string;
  op: ConditionOperator;
  threshold: string | number | boolean;
  actual_value: string | number | boolean | string[];
  display_text: string;
}

export interface HitRuleDetail {
  rule_code: string;
  legacy_rule_id?: string | null;
  rule_name: string;
  rule_type: RuleType;
  risk_group: string;
  priority: number;
  conclusion: RuleBaseConclusion;
  extra_rate?: number | null;
  exclusion_part?: string | null;
  defer_months?: number | null;
  rule_description: string;
  hit_elements_text: string;
  hit_evidences?: AtomHitEvidence[];
  is_group_winner: boolean;
  overridden_by_rule_code?: string | null;
}

export interface MultiProductMatrixItem {
  product_code: string;
  product_name: string;
  product_category: ProductCategory;
  decision_stage?: "STAGE_1_ELIGIBILITY" | "STAGE_2_UNDERWRITING";
  conclusion: CaseFinalConclusion;
  traffic_light: RiskTrafficLight;
  extra_rate?: number | null;
  exclusion_part?: string;
  defer_months?: number | null;
  hit_rule_codes: string[];
  need_manual_review?: boolean;
  summary_tip: string;
}

export interface RiskHighlightItem {
  label: string;
  level: RiskTrafficLight;
  detail: string;
}

export interface RequiredMaterialsByCategory {
  outpatient_records: string[];
  inpatient_records: string[];
  blood_and_lab: string[];
  imaging: string[];
  pathology: string[];
}

export interface DiseaseKnowledgeCard {
  disease_id?: string | null;
  disease_name: string;
  plain_explanation: string;
  underwriting_focus?: string;
  jargon_translation: string;
  reversible_advice?: string | null;
  required_materials: RequiredMaterialsByCategory;
  missing_material_impact: string;
  authoritative_sources: Array<{
    source_name: string;
    article_title: string;
    url: string;
    last_updated: string;
  }>;
}

export interface KnowledgeEnrichmentBundle {
  overall_jargon_translation: string;
  reversible_actions: string[];
  disease_cards: DiseaseKnowledgeCard[];
}

export interface AuditLogItem {
  id: number;
  entity_type: "CASE" | "RULE" | "PRODUCT" | "SYSTEM";
  entity_id: string;
  action: string;
  actor_name: string;
  actor_role: string;
  reason: string;
  before_snapshot?: Record<string, unknown> | null;
  after_snapshot?: Record<string, unknown> | null;
  created_at: string;
}

export interface CaseSummaryItem {
  case_id: number;
  task_id: number;
  session_id?: number | null;
  customer_name_masked: string;
  customer_phone_masked: string;
  product_code: string;
  product_name: string;
  product_category?: ProductCategory;
  conclusion: CaseFinalConclusion;
  elements_display_text: string;
  exclusion_part: string;
  extra_fee_display: string;
  defer_display?: string;
  need_manual_review: boolean;
  work_order_no?: string;
  review_status: ReviewStatus;
  hit_rule_codes_str?: string;
  created_at: string;
}

export interface CaseSnapshot extends CaseSummaryItem {
  decision_stage: "STAGE_1_ELIGIBILITY" | "STAGE_2_UNDERWRITING" | "MANUAL_OVERRIDE";
  initial_conclusion: CaseFinalConclusion;
  extra_rate?: number | null;
  defer_months?: number | null;
  manual_review_reasons?: string[];
  uncovered_findings?: string[];
  customer_profile: CustomerProfile;
  hit_rules: HitRuleDetail[];
  overridden_rules?: HitRuleDetail[];
  risk_highlights?: RiskHighlightItem[];
  multi_product_matrix?: MultiProductMatrixItem[];
  knowledge_enrichment?: KnowledgeEnrichmentBundle;
  dialogue_summary?: string;
  disclaimer: string;
  reviewed_by?: string | null;
  review_comment?: string | null;
  reviewed_at?: string | null;
  uploaded_files?: Array<{
    file_id: number;
    file_name: string;
    mime_type: string;
    preview_url: string;
  }>;
  audit_timeline?: AuditLogItem[];
}

// ============================================================================
// 5. What-If 影响面回测、经营驾驶舱、电子名片与对话/导出
// ============================================================================
export interface WhatIfSimulationResponse {
  rule_code: string;
  total_scanned_cases: number;
  affected_cases_count: number;
  summary_text: string;
  transition_counts: Array<{
    from_conclusion: string;
    to_conclusion: string;
    count: number;
  }>;
  affected_cases: Array<{
    case_id: number;
    customer_name_masked: string;
    product_name: string;
    elements_display_text?: string;
    before_conclusion: CaseFinalConclusion;
    after_conclusion: CaseFinalConclusion;
    before_hit_rules: string;
    after_hit_rules: string;
  }>;
}

export interface DashboardStatsResponse {
  kpis: {
    total_cases: number;
    total_rules: number;
    auto_pass_rate: number;
    pending_review_count: number;
  };
  conclusion_distribution: Array<{
    conclusion: string;
    count: number;
    percentage: number;
  }>;
  top_hit_rules: Array<{
    rule_code: string;
    rule_name: string;
    product_category: string;
    hit_count: number;
  }>;
  category_funnel: Array<{
    product_category: string;
    sessions_count: number;
    evaluated_count: number;
    insurable_count: number;
  }>;
}

export interface AgentCard {
  card_key: string;
  agent_name: string;
  phone: string;
  license_no: string;
  organization: string;
  title?: string;
  wechat_id?: string;
  wechat_qr_url?: string;
  slogan?: string;
  updated_at?: string;
}

export interface ChatMessageItem {
  id: number;
  role: "user" | "assistant" | "system";
  content_type: "text" | "file_upload" | "ocr_card" | "confirm_card" | "conclusion_card";
  content: string;
  structured_payload?: Record<string, unknown> | null;
  created_at: string;
}

export interface ChatSessionDetail {
  session_id: number;
  entry_mode: "PRODUCT_FIRST" | "CHAT_FIRST";
  target_product_code?: string | null;
  status: "COLLECTING" | "READY_TO_CONFIRM" | "EVALUATED" | "CLOSED";
  turn_count: number;
  completeness_score: number;
  missing_elements: string[];
  draft_profile: CustomerProfile;
  messages: ChatMessageItem[];
}

export interface IntegratedDocExportRequest {
  format: "pdf" | "png";
  include_conclusion: boolean;
  include_medical_science: boolean;
  include_material_checklist: boolean;
  attach_agent_card: boolean;
  agent_card_key?: string;
}
