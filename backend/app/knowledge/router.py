"""[成员 B 独占模块] 权威医学科普、人话翻译与标体改善建议路由（M2）"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.knowledge.service import build_enrichment_bundle
from app.schemas.common import CustomerProfile

router = APIRouter(prefix="/api/v1/knowledge", tags=["Knowledge"])


class KnowledgeEnrichRequest(BaseModel):
    case_id: int | None = None
    diseases: list[str] = Field(default_factory=list)
    customer_profile: CustomerProfile | None = None
    conclusion: str | None = None
    exclusion_part: str | None = None
    extra_rate: float | None = None


@router.post("/enrich")
def enrich_medical_knowledge(payload: KnowledgeEnrichRequest) -> dict[str, Any]:
    """返回 KnowledgeEnrichmentBundle：疾病科普、补充资料、人话翻译、可逆改善建议。"""
    return build_enrichment_bundle(
        diseases=payload.diseases,
        customer_profile=payload.customer_profile,
        conclusion=payload.conclusion,
        exclusion_part=payload.exclusion_part,
        extra_rate=payload.extra_rate,
    )
