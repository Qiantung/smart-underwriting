"""[成员 A 独占模块] 待人工复核工作台、人工改判与监管合规审计时间轴路由桩（M0 契约冻结）"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter
from app.core.exceptions import raise_m0_stub
from app.schemas.common import ManualReviewRequest

router = APIRouter(prefix="/api/v1/audit", tags=["Audit"])


@router.get("/pending-cases")
def list_pending_review_cases(page: int = 1, page_size: int = 20) -> dict[str, Any]:
    raise_m0_stub("成员A (M1-创新④)", "待人工复核高风险/缺参数/未覆盖异常案件队列 GET /api/v1/audit/pending-cases")


@router.post("/cases/{case_id}/review")
def submit_manual_review(case_id: int, payload: ManualReviewRequest) -> dict[str, Any]:
    raise_m0_stub("成员A (M1-创新④)", f"核保师确认初审或人工改判 POST /api/v1/audit/cases/{case_id}/review")


@router.get("/logs")
def list_audit_logs(
    entity_type: str | None = None,
    entity_id: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    raise_m0_stub("成员A (M1-创新④)", "查询监管审计时间轴日志 GET /api/v1/audit/logs")
