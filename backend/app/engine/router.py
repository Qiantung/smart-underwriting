"""[成员 A 独占模块] 两段式无冲突核保裁决引擎与同病多险种批量对比路由桩（M0 契约冻结）"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter
from app.core.exceptions import raise_m0_stub
from app.schemas.common import MultiProductEvaluateRequest, UnderwritingEvaluateRequest

router = APIRouter(prefix="/api/v1/underwriting", tags=["Underwriting"])


@router.post("/evaluate")
def evaluate_underwriting(payload: UnderwritingEvaluateRequest) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", "两段式确定性预核保裁决 POST /api/v1/underwriting/evaluate")


@router.post("/evaluate-matrix")
def evaluate_multi_product_matrix(payload: MultiProductEvaluateRequest) -> dict[str, Any]:
    raise_m0_stub("成员A (M1-创新①)", "同病多险种批量横向评估 POST /api/v1/underwriting/evaluate-matrix")
