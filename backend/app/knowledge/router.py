"""[成员 B 独占模块] 权威医学科普、五分类补充资料清单、核保术语人话翻译与改善建议路由桩（M0 预留）"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter
from app.core.exceptions import raise_m0_stub

router = APIRouter(prefix="/api/v1/knowledge", tags=["Knowledge"])


@router.post("/enrich")
def enrich_medical_knowledge(payload: dict[str, Any]) -> dict[str, Any]:
    raise_m0_stub("成员B (M2-创新②)", "检索医学科普、补充资料清单与人话解释 POST /api/v1/knowledge/enrich")
