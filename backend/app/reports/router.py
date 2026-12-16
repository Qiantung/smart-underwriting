"""[成员 B 独占模块] 标准 PDF 核保报告 & 代理人整合咨询文档/长图渲染导出路由（M3）"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from app.reports.service import (
    load_agent_card,
    load_case_report,
    render_html,
    render_pdf,
    render_png,
)
from app.schemas.common import IntegratedDocExportRequest

router = APIRouter(prefix="/api/v1/reports", tags=["Reports"])


class ReportRenderRequest(BaseModel):
    """直接传入报告 JSON（客户档案 + 成员A核保结论）渲染。"""
    report: dict[str, Any] = Field(default_factory=dict)
    format: str = Field(default="pdf", pattern="^(pdf|png|html)$")


@router.get("/cases/{case_id}/standard.pdf")
def download_standard_report_pdf(case_id: int, format: str = "pdf", download: bool = True) -> Any:
    """契约接口：从案件快照渲染标准核保报告 PDF / HTML。"""
    try:
        report = load_case_report(case_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    if format == "html":
        return HTMLResponse(render_html(report, kind="standard"))
    pdf = render_pdf(report, kind="standard")
    headers = {"Content-Disposition": f'attachment; filename="underwriting_report_{case_id}.pdf"'} if download else {}
    return Response(content=pdf, media_type="application/pdf", headers=headers)


@router.post("/cases/{case_id}/integrated")
def export_integrated_consultation_doc(case_id: int, payload: IntegratedDocExportRequest) -> Any:
    """契约接口：从案件快照拼装整合咨询文档 PDF / PNG 高清长图。"""
    try:
        report = load_case_report(case_id)
        card = load_agent_card(payload.agent_card_key) if payload.attach_agent_card else None
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    options = payload.model_dump()
    kwargs = {"kind": "integrated", "options": options, "agent_card": card}
    if payload.format == "png":
        content, media = render_png(report, **kwargs), "image/png"
    else:
        content, media = render_pdf(report, **kwargs), "application/pdf"
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="integrated_doc_{case_id}.{payload.format}"'},
    )


@router.post("/render/standard")
def render_standard_from_json(payload: ReportRenderRequest) -> Any:
    """输入报告 JSON 直接渲染标准报告：format=pdf|png|html。"""
    if payload.format == "html":
        return HTMLResponse(render_html(payload.report, kind="standard"))
    if payload.format == "png":
        return Response(content=render_png(payload.report, kind="standard"), media_type="image/png")
    return Response(
        content=render_pdf(payload.report, kind="standard"),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="standard_report.pdf"'},
    )


@router.post("/render/integrated")
def render_integrated_from_json(payload: ReportRenderRequest) -> Any:
    """输入报告 JSON 直接渲染整合咨询文档：format=pdf|png|html。"""
    if payload.format == "html":
        return HTMLResponse(render_html(payload.report, kind="integrated"))
    if payload.format == "png":
        return Response(content=render_png(payload.report, kind="integrated"), media_type="image/png")
    return Response(
        content=render_pdf(payload.report, kind="integrated"),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="integrated_doc.pdf"'},
    )
