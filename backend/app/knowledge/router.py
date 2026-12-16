"""[成员 B 独占模块] 权威医学科普、人话翻译与标体改善建议路由（M2）"""
from __future__ import annotations

from typing import Any

import json
from datetime import datetime
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db.session import db_session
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
    """返回 KnowledgeEnrichmentBundle：疾病科普、补充资料、人话翻译、可逆改善建议。

    传入 case_id 时，若未显式提供 diseases / customer_profile / conclusion 等入参，
    自动从该案件记录补齐；生成结果回写 underwriting_cases.knowledge_enrichment_json。
    """
    diseases = payload.diseases
    customer_profile = payload.customer_profile
    conclusion = payload.conclusion
    exclusion_part = payload.exclusion_part
    extra_rate = payload.extra_rate
    if payload.case_id is not None:
        with db_session() as conn:
            row = conn.execute("SELECT * FROM underwriting_cases WHERE id = ?", (payload.case_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail=f"案件不存在: {payload.case_id}")
            profile_data: dict[str, Any] = {}
            raw_profile = row["customer_profile_json"] or "{}"
            try:
                parsed = json.loads(raw_profile)
                if isinstance(parsed, dict):
                    profile_data = parsed
            except (TypeError, ValueError):
                profile_data = {}
            if customer_profile is None:
                try:
                    customer_profile = CustomerProfile.model_validate(profile_data)
                except Exception:
                    customer_profile = None
            if not diseases:
                # underwriting_cases 没有 diseases_json 列，疾病统一从客户档案快照中读取。
                raw_diseases = profile_data.get("diseases", [])
                diseases = [str(x) for x in raw_diseases] if isinstance(raw_diseases, list) else []
            conclusion = conclusion or row["final_conclusion"]
            exclusion_part = exclusion_part or row["exclusion_part"]
            extra_rate = extra_rate if extra_rate is not None else row["extra_rate"]

    bundle = build_enrichment_bundle(
        diseases=diseases,
        customer_profile=customer_profile,
        conclusion=conclusion,
        exclusion_part=exclusion_part,
        extra_rate=extra_rate,
    )
    if payload.case_id is not None:
        with db_session() as conn:
            conn.execute(
                "UPDATE underwriting_cases SET knowledge_enrichment_json = ?, updated_at = ? WHERE id = ?",
                (
                    json.dumps(bundle, ensure_ascii=False),
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    payload.case_id,
                ),
            )
    return bundle
