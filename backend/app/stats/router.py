"""[成员 A 独占模块] 智能核保经营驾驶舱聚合统计路由桩（M0 契约冻结）"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter
from app.core.exceptions import raise_m0_stub

router = APIRouter(prefix="/api/v1/stats", tags=["Stats"])


@router.get("/dashboard")
def get_dashboard_stats() -> dict[str, Any]:
    raise_m0_stub("成员A (M1-创新⑤)", "经营驾驶舱 ECharts 聚合统计 GET /api/v1/stats/dashboard")
