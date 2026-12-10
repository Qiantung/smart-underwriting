"""M0 冻结核心 Pydantic 契约模型（严格镜像 docs/contracts/openapi.yaml）

供成员 A（M1 规则引擎与业务服务）与成员 B（M2 AI对话/体检识别 + M3 报告导出）共同引用。
"""
from __future__ import annotations

from typing import Annotated, Any, Literal, Union
from pydantic import BaseModel, Field

ProductCategory = Literal["寿险", "健康险", "重疾险", "意外险"]
RuleType = Literal["投保规则", "核保规则"]
RuleBaseConclusion = Literal["标准体承保", "加费承保", "除外责任", "延期承保", "拒保"]
CaseFinalConclusion = Literal[
    "标准体承保",
    "加费承保",
    "除外责任",
    "加费承保+除外责任",
    "延期承保",
    "拒保",
]
ReviewStatus = Literal["AUTO_APPROVED", "PENDING_REVIEW", "CONFIRMED", "OVERRIDDEN"]
RiskTrafficLight = Literal["GREEN", "YELLOW", "RED"]
ConditionOperator = Literal["has", "not_has", "eq", "neq", "gte", "lte", "gt", "lt"]


# ============================================================================
# 1. 任意深度递归嵌套 AST 条件树模型
# ============================================================================
class ConditionAtomNode(BaseModel):
    type: Literal["atom"] = "atom"
    field: str = Field(..., description="标准原子字段英文 key，如 diseases / systolic_bp / bmi")
    op: ConditionOperator
    value: Union[str, int, float, bool]
    unit: str | None = None


class ConditionGroupNode(BaseModel):
    type: Literal["group"] = "group"
    logic: Literal["AND", "OR"] = "AND"
    children: list["ConditionNode"] = Field(default_factory=list)


ConditionNode = Annotated[
    Union[ConditionGroupNode, ConditionAtomNode],
    Field(discriminator="type"),
]
ConditionGroupNode.model_rebuild()


# ============================================================================
# 2. M2 -> M1 标准客户档案结构 (CustomerProfile)
# ============================================================================
class CustomerProfile(BaseModel):
    customer_name: str | None = "测试用户A"
    customer_phone: str | None = "13800000001"
    age: int | None = None
    gender: Literal["男性", "女性"] | None = None
    occupation_name: str | None = None
    occupation_class: int | None = Field(default=None, ge=1, le=6)
    height_cm: float | None = None
    weight_kg: float | None = None
    bmi: float | None = None
    is_smoking: bool | None = None
    is_drinking: bool | None = None
    diseases: list[str] = Field(default_factory=list)
    disease_grade: int | None = None
    disease_severity: str | None = None
    systolic_bp: int | None = None
    diastolic_bp: int | None = None
    on_medication: bool | None = None
    has_complication: bool | None = None
    tirads_grade: int | None = None
    nodule_max_diameter_mm: float | None = None
    fasting_glucose_mmol_l: float | None = None
    hbv_status: Literal["small_three_positive", "big_three_positive"] | None = None
    liver_function_normal: bool | None = None
    years_since_diagnosis: float | None = None
    is_pregnant: bool | None = None
    pregnancy_complication: bool | None = None
    hobby: str | None = None
    disability_grade: int | None = None
    extra_lab_metrics: dict[str, Any] = Field(default_factory=dict)


# ============================================================================
# 3. 规则、产品、电子名片与核保请求通用模型
# ============================================================================
class RuleUpsertRequest(BaseModel):
    rule_name: str
    product_category: ProductCategory
    rule_type: RuleType = "核保规则"
    priority: int = 10
    risk_group: str | None = None
    condition_ast: ConditionNode
    conclusion: RuleBaseConclusion
    extra_rate: float | None = None
    exclusion_part: str | None = None
    defer_months: int | None = None
    description: str = ""
    is_published: bool = True
    operator_name: str = "张规则设置员"
    change_reason: str = "后台无代码规则调整"


class RuleSelfTestRequest(BaseModel):
    rule_code: str | None = None
    condition_ast: ConditionNode
    test_profile: CustomerProfile


class UnderwritingEvaluateRequest(BaseModel):
    product_code: str
    session_id: int | None = None
    client_device_id: str = "anonymous-device"
    customer_profile: CustomerProfile
    dialogue_summary: str = ""
    persist_case: bool = True
    include_multi_product_matrix: bool = True


class MultiProductEvaluateRequest(BaseModel):
    customer_profile: CustomerProfile
    product_codes: list[str] | None = None


class ManualReviewRequest(BaseModel):
    action: Literal["CONFIRM", "OVERRIDE"]
    reviewer_name: str
    reason: str
    override_conclusion: CaseFinalConclusion | None = None
    override_extra_rate: float | None = None
    override_exclusion_part: str | None = None
    override_defer_months: int | None = None


class AgentCardUpsertRequest(BaseModel):
    agent_name: str
    phone: str
    license_no: str
    organization: str
    title: str = "资深保险规划顾问"
    wechat_id: str = ""
    wechat_qr_url: str = ""
    slogan: str = ""


class IntegratedDocExportRequest(BaseModel):
    format: Literal["pdf", "png"] = "pdf"
    include_conclusion: bool = True
    include_medical_science: bool = True
    include_material_checklist: bool = True
    attach_agent_card: bool = True
    agent_card_key: str = "default"
