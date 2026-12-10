"""案件快照持久化、完整查询封装（同时供成员 B 渲染 PDF 调用）与审计时间轴组装服务（成员 A - M1）"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from app.engine.normalizer import mask_customer_name, mask_customer_phone
from app.schemas.common import UnderwritingEvaluateRequest

DEFAULT_DISCLAIMER = "本核保结论由智能核保系统自动生成，仅供参考。最终承保结论以保险公司正式核保意见为准。"


def save_evaluated_case(
    conn: sqlite3.Connection,
    *,
    payload: UnderwritingEvaluateRequest,
    product_row: sqlite3.Row,
    eval_res: dict[str, Any],
    multi_matrix: list[dict[str, Any]],
) -> int:
    """将一次确定性核保裁决完整落库（案件主表 + 命中/被覆盖规则证据表 + 监管审计日志），返回 case_id"""
    norm_p = eval_res["normalized_profile"]
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    date_compact = datetime.now().strftime("%Y%m%d")

    next_seq_row = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM underwriting_cases").fetchone()
    predicted_id = int(next_seq_row[0])
    task_id = predicted_id + 100

    need_manual = bool(eval_res["need_manual_review"])
    work_order_no = f"WO-{date_compact}-{predicted_id:04d}" if need_manual else "-"
    review_status = "PENDING_REVIEW" if need_manual else "AUTO_APPROVED"

    name_masked = mask_customer_name(norm_p.customer_name)
    phone_masked = mask_customer_phone(norm_p.customer_phone)

    dialogue_summary = payload.dialogue_summary or ""
    if not dialogue_summary and payload.session_id:
        s_row = conn.execute(
            "SELECT dialogue_summary FROM sessions WHERE id = ?",
            (payload.session_id,),
        ).fetchone()
        if s_row and s_row["dialogue_summary"]:
            dialogue_summary = str(s_row["dialogue_summary"])

    cur = conn.execute(
        """
        INSERT INTO underwriting_cases (
            task_id, session_id, client_device_id, customer_name_masked, customer_phone_masked,
            product_code, product_name, product_category, decision_stage,
            initial_conclusion, final_conclusion, elements_display_text, customer_profile_json,
            exclusion_part, extra_rate, extra_fee_display, defer_months, defer_display,
            need_manual_review, manual_review_reasons_json, work_order_no, review_status,
            hit_rule_codes_str, uncovered_findings_json, risk_highlights_json,
            multi_product_matrix_json, dialogue_summary, disclaimer, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            task_id,
            payload.session_id,
            payload.client_device_id or "anonymous-device",
            name_masked,
            phone_masked,
            str(product_row["product_code"]),
            str(product_row["product_name"]),
            str(product_row["product_category"]),
            eval_res["decision_stage"],
            eval_res["conclusion"],
            eval_res["conclusion"],
            eval_res["elements_display_text"],
            json.dumps(norm_p.model_dump(), ensure_ascii=False),
            eval_res["exclusion_part"],
            eval_res["extra_rate"],
            eval_res["extra_fee_display"],
            eval_res["defer_months"],
            eval_res["defer_display"],
            1 if need_manual else 0,
            json.dumps(eval_res["manual_review_reasons"], ensure_ascii=False),
            work_order_no,
            review_status,
            eval_res["hit_rule_codes_str"],
            json.dumps(eval_res["uncovered_findings"], ensure_ascii=False),
            json.dumps(eval_res["risk_highlights"], ensure_ascii=False),
            json.dumps(multi_matrix, ensure_ascii=False),
            dialogue_summary,
            DEFAULT_DISCLAIMER,
            now_str,
            now_str,
        ),
    )
    case_id = int(cur.lastrowid)

    # 修正 work_order_no 使用真实自增 case_id
    if need_manual and case_id != predicted_id:
        work_order_no = f"WO-{date_compact}-{case_id:04d}"
        conn.execute(
            "UPDATE underwriting_cases SET work_order_no = ?, task_id = ? WHERE id = ?",
            (work_order_no, case_id + 100, case_id),
        )

    # 写入生效规则与同维度被高优规则覆盖的留痕规则
    all_hit_rows = list(eval_res["hit_rules"]) + list(eval_res["overridden_rules"])
    for hr in all_hit_rows:
        conn.execute(
            """
            INSERT INTO case_hit_rules (
                case_id, rule_code, rule_name, rule_type, risk_group, priority,
                conclusion, extra_rate, exclusion_part, defer_months,
                rule_description, hit_elements_text, hit_evidence_json,
                is_group_winner, overridden_by_rule_code
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                case_id,
                hr["rule_code"],
                hr["rule_name"],
                hr["rule_type"],
                hr["risk_group"],
                hr["priority"],
                hr["conclusion"],
                hr["extra_rate"],
                hr["exclusion_part"],
                hr["defer_months"],
                hr["rule_description"],
                hr["hit_elements_text"],
                json.dumps(hr.get("hit_evidences", []), ensure_ascii=False),
                1 if hr["is_group_winner"] else 0,
                hr.get("overridden_by_rule_code"),
            ),
        )

    # 联动更新会话状态
    if payload.session_id:
        conn.execute(
            "UPDATE sessions SET status = 'EVALUATED', updated_at = ? WHERE id = ?",
            (now_str, payload.session_id),
        )

    # 写入监管审计日志（呼应金融监管总局 2026 指导意见第 22 条：完整保留原始数据、推理路径及阈值触发记录）
    audit_reason = (
        f"自动核保完成：阶段={eval_res['decision_stage']}，结论={eval_res['conclusion']}，"
        f"命中规则={eval_res['hit_rule_codes_str']}，是否转人工={'是' if need_manual else '否'}"
    )
    conn.execute(
        """
        INSERT INTO audit_logs (
            entity_type, entity_id, action, actor_name, actor_role, reason, after_snapshot_json, created_at
        ) VALUES ('CASE', ?, 'AUTO_EVALUATE', '确定性核保引擎 v1.0', 'SYSTEM_ENGINE', ?, ?, ?)
        """,
        (
            str(case_id),
            audit_reason,
            json.dumps(
                {
                    "conclusion": eval_res["conclusion"],
                    "hit_rules": eval_res["hit_rule_codes_str"],
                    "need_manual_review": need_manual,
                    "work_order_no": work_order_no,
                },
                ensure_ascii=False,
            ),
            now_str,
        ),
    )

    return case_id


def row_to_case_summary(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "case_id": int(row["id"]),
        "task_id": int(row["task_id"]),
        "session_id": row["session_id"],
        "customer_name_masked": str(row["customer_name_masked"]),
        "customer_phone_masked": str(row["customer_phone_masked"]),
        "product_code": str(row["product_code"]),
        "product_name": str(row["product_name"]),
        "product_category": str(row["product_category"]),
        "conclusion": str(row["final_conclusion"]),
        "elements_display_text": str(row["elements_display_text"]),
        "exclusion_part": str(row["exclusion_part"]),
        "extra_fee_display": str(row["extra_fee_display"]),
        "defer_display": str(row["defer_display"]),
        "need_manual_review": bool(row["need_manual_review"]),
        "work_order_no": str(row["work_order_no"]),
        "review_status": str(row["review_status"]),
        "hit_rule_codes_str": str(row["hit_rule_codes_str"]),
        "created_at": str(row["created_at"]),
    }


def get_case_snapshot_by_id(conn: sqlite3.Connection, case_id: int) -> dict[str, Any] | None:
    """读取单笔案件完整快照（供 C 端结论页、B 端详情/复核台以及成员 B 的 PDF/整合文档渲染引擎直接调用）"""
    c_row = conn.execute(
        "SELECT * FROM underwriting_cases WHERE id = ?",
        (case_id,),
    ).fetchone()
    if not c_row:
        return None

    hr_rows = conn.execute(
        "SELECT * FROM case_hit_rules WHERE case_id = ? ORDER BY id ASC",
        (case_id,),
    ).fetchall()

    hit_rules: list[dict[str, Any]] = []
    overridden_rules: list[dict[str, Any]] = []
    for hr in hr_rows:
        item = {
            "rule_code": str(hr["rule_code"]),
            "rule_name": str(hr["rule_name"]),
            "rule_type": str(hr["rule_type"]),
            "risk_group": str(hr["risk_group"]),
            "priority": int(hr["priority"]),
            "conclusion": str(hr["conclusion"]),
            "extra_rate": hr["extra_rate"],
            "exclusion_part": hr["exclusion_part"],
            "defer_months": hr["defer_months"],
            "rule_description": str(hr["rule_description"] or ""),
            "hit_elements_text": str(hr["hit_elements_text"] or "-"),
            "hit_evidences": json.loads(hr["hit_evidence_json"] or "[]"),
            "is_group_winner": bool(hr["is_group_winner"]),
            "overridden_by_rule_code": hr["overridden_by_rule_code"],
        }
        if item["is_group_winner"]:
            hit_rules.append(item)
        else:
            overridden_rules.append(item)

    uploaded_files: list[dict[str, Any]] = []
    if c_row["session_id"] is not None:
        f_rows = conn.execute(
            "SELECT id, file_name, mime_type FROM uploaded_files WHERE session_id = ? ORDER BY id ASC",
            (c_row["session_id"],),
        ).fetchall()
        for f in f_rows:
            fid = int(f["id"])
            uploaded_files.append(
                {
                    "file_id": fid,
                    "file_name": str(f["file_name"]),
                    "mime_type": str(f["mime_type"]),
                    "preview_url": f"/api/v1/files/{fid}",
                }
            )

    audit_rows = conn.execute(
        """
        SELECT id, entity_type, entity_id, action, actor_name, actor_role, reason,
               before_snapshot_json, after_snapshot_json, created_at
        FROM audit_logs
        WHERE entity_type = 'CASE' AND entity_id = ?
        ORDER BY id ASC
        """,
        (str(case_id),),
    ).fetchall()
    audit_timeline = [
        {
            "id": int(a["id"]),
            "entity_type": str(a["entity_type"]),
            "entity_id": str(a["entity_id"]),
            "action": str(a["action"]),
            "actor_name": str(a["actor_name"]),
            "actor_role": str(a["actor_role"]),
            "reason": str(a["reason"]),
            "before_snapshot": json.loads(a["before_snapshot_json"]) if a["before_snapshot_json"] else None,
            "after_snapshot": json.loads(a["after_snapshot_json"]) if a["after_snapshot_json"] else None,
            "created_at": str(a["created_at"]),
        }
        for a in audit_rows
    ]

    ke_raw = json.loads(c_row["knowledge_enrichment_json"] or "{}")
    knowledge_enrichment = ke_raw if ke_raw else None

    base = row_to_case_summary(c_row)
    base.update(
        {
            "decision_stage": str(c_row["decision_stage"]),
            "initial_conclusion": str(c_row["initial_conclusion"]),
            "extra_rate": c_row["extra_rate"],
            "defer_months": c_row["defer_months"],
            "manual_review_reasons": json.loads(c_row["manual_review_reasons_json"] or "[]"),
            "uncovered_findings": json.loads(c_row["uncovered_findings_json"] or "[]"),
            "customer_profile": json.loads(c_row["customer_profile_json"] or "{}"),
            "hit_rules": hit_rules,
            "overridden_rules": overridden_rules,
            "risk_highlights": json.loads(c_row["risk_highlights_json"] or "[]"),
            "multi_product_matrix": json.loads(c_row["multi_product_matrix_json"] or "[]"),
            "knowledge_enrichment": knowledge_enrichment,
            "dialogue_summary": str(c_row["dialogue_summary"] or ""),
            "disclaimer": str(c_row["disclaimer"] or DEFAULT_DISCLAIMER),
            "reviewed_by": c_row["reviewed_by"],
            "review_comment": c_row["review_comment"],
            "reviewed_at": c_row["reviewed_at"],
            "uploaded_files": uploaded_files,
            "audit_timeline": audit_timeline,
        }
    )
    return base
