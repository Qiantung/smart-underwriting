"""[成员 B 独占模块] 体检报告 PDF/图片多模态视觉解析路由桩（M0 预留）"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter, File, Form, UploadFile
from app.core.exceptions import raise_m0_stub

router = APIRouter(prefix="/api/v1/ocr", tags=["OCR"])


@router.post("/medical-report")
def parse_medical_report(
    file: UploadFile = File(...),
    session_id: int | None = Form(None),
) -> dict[str, Any]:
    raise_m0_stub("成员B (M2)", "多模态识别体检报告 PDF/图片 POST /api/v1/ocr/medical-report")
