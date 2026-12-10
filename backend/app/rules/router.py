"""[成员 A 独占模块] 683条规则管理、递归AST编辑、Excel导入导出、条件自测与What-If回测路由桩（M0 契约冻结）"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter, File, Form, UploadFile
from app.core.exceptions import raise_m0_stub
from app.schemas.common import RuleSelfTestRequest, RuleUpsertRequest

router = APIRouter(prefix="/api/v1/rules", tags=["Rules"])


@router.get("")
def list_rules(
    keyword: str | None = None,
    product_category: str | None = None,
    rule_type: str | None = None,
    conclusion: str | None = None,
    is_published: bool | None = None,
    has_param_warning: bool | None = None,
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", "683条规则分页筛选 GET /api/v1/rules")


@router.post("", status_code=201)
def create_rule(payload: RuleUpsertRequest) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", "新建递归AST规则 POST /api/v1/rules")


@router.get("/export")
def export_rules_excel(product_category: str | None = None) -> Any:
    raise_m0_stub("成员A (M1)", "导出兼容 rule_template_规则模版.xlsx 的规则 Excel")


@router.post("/import")
def import_rules_excel(
    file: UploadFile = File(...),
    mode: str = Form("append"),
    operator_name: str = Form("张规则设置员"),
) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", "批量导入规则 Excel POST /api/v1/rules/import")


@router.post("/self-test")
def self_test_rule_condition(payload: RuleSelfTestRequest) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", "单条规则递归AST条件自测沙箱 POST /api/v1/rules/self-test")


@router.get("/{rule_code}")
def get_rule(rule_code: str) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", f"查询单条规则详情 GET /api/v1/rules/{rule_code}")


@router.put("/{rule_code}")
def update_rule(rule_code: str, payload: RuleUpsertRequest) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", f"无代码更新单条规则 PUT /api/v1/rules/{rule_code}")


@router.delete("/{rule_code}")
def delete_rule(rule_code: str) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", f"删除单条规则 DELETE /api/v1/rules/{rule_code}")


@router.post("/{rule_code}/what-if")
def simulate_rule_what_if(rule_code: str, payload: RuleUpsertRequest) -> dict[str, Any]:
    raise_m0_stub("成员A (M1-创新③)", f"规则修改影响面回测沙箱 POST /api/v1/rules/{rule_code}/what-if")
