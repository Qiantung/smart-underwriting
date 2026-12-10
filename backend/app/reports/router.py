"""[成员 B 独占模块] 标准 PDF 核保报告 & 代理人整合咨询文档/长图渲染导出路由桩（M0 预留）"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter
from app.core.exceptions import raise_m0_stub
from app.schemas.common import IntegratedDocExportRequest

router = APIRouter(prefix="/api/v1/reports", tags=["Reports"])


@router.get("/cases/{case_id}/standard.pdf")
def download_standard_report_pdf(case_id: int, format: str = "pdf", download: bool = True) -> Any:
    raise_m0_stub("成员B (M3)", f"渲染导出标准核保结论报告 GET /api/v1/reports/cases/{case_id}/standard.pdf")


@router.post("/cases/{case_id}/integrated")
def export_integrated_consultation_doc(case_id: int, payload: IntegratedDocExportRequest) -> Any:
    raise_m0_stub("成员B (M3)", f"拼装导出代理人整合咨询文档/长图 POST /api/v1/reports/cases/{case_id}/integrated")
