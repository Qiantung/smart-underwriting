"""[成员 A 独占模块] 保险产品管理与单产品规则覆盖绑定路由桩（M0 契约冻结）"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter
from app.core.exceptions import raise_m0_stub

router = APIRouter(prefix="/api/v1/products", tags=["Products"])


@router.get("")
def list_products(category: str | None = None, active_only: bool = False, keyword: str | None = None) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", "产品列表查询 GET /api/v1/products")


@router.post("", status_code=201)
def create_product(payload: dict[str, Any]) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", "新建产品 POST /api/v1/products")


@router.get("/{product_code}")
def get_product(product_code: str) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", f"查询单个产品详情 GET /api/v1/products/{product_code}")


@router.put("/{product_code}")
def update_product(product_code: str, payload: dict[str, Any]) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", f"更新产品 PUT /api/v1/products/{product_code}")


@router.get("/{product_code}/rules")
def list_product_bound_rules(product_code: str, keyword: str | None = None) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", f"查询产品绑定规则 GET /api/v1/products/{product_code}/rules")


@router.put("/{product_code}/rule-overrides")
def upsert_product_rule_overrides(product_code: str, payload: dict[str, Any]) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", f"单产品规则解绑/增绑覆盖 PUT /api/v1/products/{product_code}/rule-overrides")
