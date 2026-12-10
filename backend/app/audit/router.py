"""[成员 A 独占模块] 待人工复核工作台、核保师确认/改判与监管合规审计时间轴 API 实现（M1 - 创新④）"""
from __future__ import annotations

from datetime import datetime
import json
from typing import Any

from fastapi import APIRouter, HTTPException

from app.cases.service import get_case_snapshot_by_id, row_to_case_summary
from app.db.session import db_session
from app.schemas.common import ManualReviewRequest

router = APIRouter(prefix="/api/v1/audit", tags=["Audit"])


@router.get("/pending-cases")
def list_pending_review_cases(page: int = 1, page_size: int = 20) -> dict[str, Any]:
    page = max(1, page)
    page_size = max(1, min(100, page_size))
    offset = (page - 1) * page_size

    with db_session() as conn:
        total = int(
            conn.execute(
                "SELECT COUNT(*) FROM underwriting_cases WHERE review_status = 'PENDING_REVIEW'"
            ).fetchone()[0]
        )
        rows = conn.execute(
            """
            SELECT * FROM underwriting_cases
            WHERE review_status = 'PENDING_REVIEW'
            ORDER BY id DESC LIMIT ? OFFSET ?
            """,
            (page_size, offset),
        ).fetchall()
        items = [row_to_case_summary(r) for r in rows]

    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/cases/{case_id}/review")
def submit_manual_review(case_id: int, payload: ManualReviewRequest) -> dict[str, Any]:
    reason = payload.reason.strip()
    reviewer = payload.reviewer_name.strip()
    if not reason or not reviewer:
        raise HTTPException(status_code=400, detail="人工复核或改判必须填写核保师姓名与专业复核理由（满足监管留痕要求）")

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with db_session() as conn:
        c_row = conn.execute("SELECT * FROM underwriting_cases WHERE id = ?", (case_id,)).fetchone()
        if not c_row:
            raise HTTPException(status_code=404, detail=f"未找到案件 ID: {case_id}")

        before_snap = {
            "final_conclusion": c_row["final_conclusion"],
            "extra_rate": c_row["extra_rate"],
            "exclusion_part": c_row["exclusion_part"],
            "defer_months": c_row["defer_months"],
            "review_status": c_row["review_status"],
        }

        if payload.action == "CONFIRM":
            new_status = "CONFIRMED"
            new_conc = str(c_row["final_conclusion"])
            new_rate = c_row["extra_rate"]
            new_rate_disp = str(c_row["extra_fee_display"])
            new_excl = str(c_row["exclusion_part"])
            new_defer = c_row["defer_months"]
            new_defer_disp = str(c_row["defer_display"])
            new_stage = str(c_row["decision_stage"])
            audit_action = "CONFIRM_INITIAL"
        else:
            if not payload.override_conclusion:
                raise HTTPException(status_code=400, detail="人工改判 (OVERRIDE) 必须指定改判后的核保结论 override_conclusion")
            new_status = "OVERRIDDEN"
            new_conc = payload.override_conclusion
            new_stage = "MANUAL_OVERRIDE"
            audit_action = "MANUAL_OVERRIDE"

            new_rate = payload.override_extra_rate if new_conc in {"加费承保", "加费承保+除外责任"} else None
            if new_rate is not None:
                r_txt = int(new_rate) if float(new_rate).is_integer() else new_rate
                new_rate_disp = f"加费比例: {r_txt}%"
            else:
                new_rate_disp = "-"

            if new_conc in {"除外责任", "加费承保+除外责任"} and payload.override_exclusion_part:
                new_excl = payload.override_exclusion_part.strip()
            else:
                new_excl = "-"

            new_defer = payload.override_defer_months if new_conc == "延期承保" else None
            new_defer_disp = f"{new_defer}个月" if new_defer is not None else "-"

        conn.execute(
            """
            UPDATE underwriting_cases
            SET decision_stage = ?, final_conclusion = ?, extra_rate = ?, extra_fee_display = ?,
                exclusion_part = ?, defer_months = ?, defer_display = ?,
                review_status = ?, reviewed_by = ?, review_comment = ?, reviewed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                new_stage,
                new_conc,
                new_rate,
                new_rate_disp,
                new_excl,
                new_defer,
                new_defer_disp,
                new_status,
                reviewer,
                reason,
                now_str,
                now_str,
                case_id,
            ),
        )

        after_snap = {
            "final_conclusion": new_conc,
            "extra_rate": new_rate,
            "exclusion_part": new_excl,
            "defer_months": new_defer,
            "review_status": new_status,
        }

        conn.execute(
            """
            INSERT INTO audit_logs (
                entity_type, entity_id, action, actor_name, actor_role, reason,
                before_snapshot_json, after_snapshot_json, created_at
            ) VALUES ('CASE', ?, ?, ?, 'UNDERWRITER', ?, ?, ?, ?)
            """,
            (
                str(case_id),
                audit_action,
                reviewer,
                reason,
                json.dumps(before_snap, ensure_ascii=False),
                json.dumps(after_snap, ensure_ascii=False),
                now_str,
            ),
        )

        snap = get_case_snapshot_by_id(conn, case_id)
        assert snap is not None
        return snap


@router.get("/logs")
def list_audit_logs(
    entity_type: str | None = None,
    entity_id: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    limit = max(1, min(200, limit))
    clauses: list[str] = ["1=1"]
    params: list[Any] = []
    if entity_type:
        clauses.append("entity_type = ?")
        params.append(entity_type)
    if entity_id:
        clauses.append("entity_id = ?")
        params.append(entity_id)

    sql = f"SELECT * FROM audit_logs WHERE {' AND '.join(clauses)} ORDER BY id DESC LIMIT ?"
    params.append(limit)

    with db_session() as conn:
        rows = conn.execute(sql, params).fetchall()

    items = [
        {
            "id": int(r["id"]),
            "entity_type": str(r["entity_type"]),
            "entity_id": str(r["entity_id"]),
            "action": str(r["action"]),
            "actor_name": str(r["actor_name"]),
            "actor_role": str(r["actor_role"]),
            "reason": str(r["reason"]),
            "before_snapshot": json.loads(r["before_snapshot_json"]) if r["before_snapshot_json"] else None,
            "after_snapshot": json.loads(r["after_snapshot_json"]) if r["after_snapshot_json"] else None,
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]
    return {"items": items}
