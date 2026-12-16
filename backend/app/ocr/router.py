"""[成员 B 独占模块] 体检报告 PDF/图片多模态视觉解析路由（M2）"""
from __future__ import annotations

from fastapi import APIRouter, File, Form, UploadFile

from app.ocr.service import run_pipeline

router = APIRouter(prefix="/api/v1/ocr", tags=["OCR"])


@router.post("/medical-report")
async def parse_medical_report(
    file: UploadFile = File(...),
    session_id: int | None = Form(None),
) -> dict:
    """上传体检报告 PDF/图片，返回 OcrExtractResponse 契约结构。"""
    file_bytes = await file.read()
    return run_pipeline(
        file_bytes=file_bytes,
        filename=file.filename or "medical_report.pdf",
        mime_type=file.content_type,
        session_id=session_id,
    )
