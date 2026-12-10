"""[成员 A 独占模块] 两段式无冲突核保裁决引擎与同病多险种批量横向评估 API 实现（M1）"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException

from app.cases.service import DEFAULT_DISCLAIMER, get_case_snapshot_by_id, save_evaluated_case
from app.db.session import db_session
from app.engine.evaluator import (
    evaluate_four_category_matrix,
    evaluate_product_rules,
    load_effective_rules_for_product,
)
from app.engine.normalizer import mask_customer_name, mask_customer_phone
from app.schemas.common import MultiProductEvaluateRequest, UnderwritingEvaluateRequest

router = APIRouter(prefix="/api/v1/underwriting", tags=["Underwriting"])


@router.post("/evaluate")
def evaluate_underwriting(payload: UnderwritingEvaluateRequest) -> dict[str, Any]:
    with db_session() as conn:
        p_row = conn.execute(
            "SELECT * FROM products WHERE product_code = ?",
            (payload.product_code,),
        ).fetchone()
        if not p_row:
            raise HTTPException(status_code=404, detail=f"未找到保险产品: {payload.product_code}")

        eff_rules = load_effective_rules_for_product(
            conn,
            product_code=str(p_row["product_code"]),
            product_category=str(p_row["product_category"]),
        )
        eval_res = evaluate_product_rules(eff_rules, payload.customer_profile)

        multi_matrix: list[dict[str, Any]] = []
        if payload.include_multi_product_matrix:
            _, multi_matrix = evaluate_four_category_matrix(conn, eval_res["normalized_profile"])

        if payload.persist_case:
            case_id = save_evaluated_case(
                conn,
                payload=payload,
                product_row=p_row,
                eval_res=eval_res,
                multi_matrix=multi_matrix,
            )
            snap = get_case_snapshot_by_id(conn, case_id)
            assert snap is not None
            return snap

        # persist_case=False 时返回不落库的纯内存测算快照
        norm_p = eval_res["normalized_profile"]
        return {
            "case_id": 0,
            "task_id": 0,
            "session_id": payload.session_id,
            "customer_name_masked": mask_customer_name(norm_p.customer_name),
            "customer_phone_masked": mask_customer_phone(norm_p.customer_phone),
            "product_code": str(p_row["product_code"]),
            "product_name": str(p_row["product_name"]),
            "product_category": str(p_row["product_category"]),
            "decision_stage": eval_res["decision_stage"],
            "initial_conclusion": eval_res["conclusion"],
            "conclusion": eval_res["conclusion"],
            "elements_display_text": eval_res["elements_display_text"],
            "exclusion_part": eval_res["exclusion_part"],
            "extra_rate": eval_res["extra_rate"],
            "extra_fee_display": eval_res["extra_fee_display"],
            "defer_months": eval_res["defer_months"],
            "defer_display": eval_res["defer_display"],
            "need_manual_review": eval_res["need_manual_review"],
            "manual_review_reasons": eval_res["manual_review_reasons"],
            "work_order_no": "-",
            "review_status": "PENDING_REVIEW" if eval_res["need_manual_review"] else "AUTO_APPROVED",
            "hit_rule_codes_str": eval_res["hit_rule_codes_str"],
            "uncovered_findings": eval_res["uncovered_findings"],
            "customer_profile": norm_p.model_dump(),
            "hit_rules": eval_res["hit_rules"],
            "overridden_rules": eval_res["overridden_rules"],
            "risk_highlights": eval_res["risk_highlights"],
            "multi_product_matrix": multi_matrix,
            "knowledge_enrichment": None,
            "dialogue_summary": payload.dialogue_summary or "",
            "disclaimer": DEFAULT_DISCLAIMER,
            "reviewed_by": None,
            "review_comment": None,
            "reviewed_at": None,
            "uploaded_files": [],
            "audit_timeline": [],
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }


@router.post("/evaluate-matrix")
def evaluate_multi_product_matrix(payload: MultiProductEvaluateRequest) -> dict[str, Any]:
    with db_session() as conn:
        norm_p, matrix = evaluate_four_category_matrix(
            conn,
            payload.customer_profile,
            product_codes=payload.product_codes,
        )
    return {
        "normalized_profile": norm_p.model_dump(),
        "matrix": matrix,
    }
