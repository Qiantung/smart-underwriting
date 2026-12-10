"""[成员 A 独占模块] 核保案件快照检索、C端历史咨询记录与详情查询路由桩（M0 契约冻结）"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter
from app.core.exceptions import raise_m0_stub

router = APIRouter(prefix="/api/v1/cases", tags=["Cases"])


@router.get("")
def list_cases(
    keyword: str | None = None,
    conclusion: str | None = None,
    product_code: str | None = None,
    product_category: str | None = None,
    need_manual_review: bool | None = None,
    review_status: str | None = None,
    client_device_id: str | None = None,
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", "核保结论分页查询 GET /api/v1/cases")


@router.get("/{case_id}")
def get_case_detail(case_id: int) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", f"查询完整案件快照 GET /api/v1/cases/{case_id}")


@router.delete("/{case_id}")
def delete_case(case_id: int) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", f"删除案件记录 DELETE /api/v1/cases/{case_id}")
