"""[成员 A 独占模块] 683条规则管理、递归AST无代码编辑、Excel导入导出、条件自测与What-If回测 API 实现（M1）"""
from __future__ import annotations

import io
import json
from datetime import datetime
from typing import Any

import openpyxl
from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile, status

from app.db.session import db_session
from app.engine.evaluator import LoadedRule, run_rule_self_test, simulate_what_if_on_cases
from app.rules.parser import (
    ast_to_condition_raw,
    check_has_param_warning,
    derive_risk_group,
    ensure_group_root,
    extract_referenced_fields,
)
from app.rules.seeder import export_rules_to_excel_bytes, import_rules_from_workbook, next_rule_code_seq
from app.schemas.common import ConditionAtomNode, ConditionGroupNode, RuleSelfTestRequest, RuleUpsertRequest

router = APIRouter(prefix="/api/v1/rules", tags=["Rules"])


def _row_to_rule_dict(r) -> dict[str, Any]:
    ast_obj_raw = json.loads(r["condition_ast_json"])
    if ast_obj_raw.get("type") == "atom":
        ast_node = ConditionAtomNode.model_validate(ast_obj_raw)
    else:
        ast_node = ConditionGroupNode.model_validate(ast_obj_raw)
    return {
        "rule_code": str(r["rule_code"]),
        "legacy_rule_id": r["legacy_rule_id"],
        "excel_row": r["excel_row"],
        "rule_name": str(r["rule_name"]),
        "product_category": str(r["product_category"]),
        "rule_type": str(r["rule_type"]),
        "priority": int(r["priority"]),
        "risk_group": str(r["risk_group"]),
        "condition_raw": str(r["condition_raw"]),
        "condition_ast": ast_node.model_dump(),
        "conclusion": str(r["conclusion"]),
        "extra_rate": r["extra_rate"],
        "exclusion_part": r["exclusion_part"],
        "defer_months": r["defer_months"],
        "description": str(r["description"] or ""),
        "is_published": bool(r["is_published"]),
        "has_param_warning": bool(r["has_param_warning"]),
        "referenced_fields": extract_referenced_fields(ast_node),
        "updated_at": str(r["updated_at"]),
    }


@router.get("")
def list_rules(
    keyword: str | None = None,
    product_category: str | None = None,
    rule_type: str | None = None,
    conclusion: str | None = None,
    is_published: bool | None = None,
    has_param_warning: bool | None = None,
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    page = max(1, page)
    page_size = max(1, min(200, page_size))

    clauses: list[str] = ["1=1"]
    params: list[Any] = []
    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        clauses.append(
            "(rule_code LIKE ? OR COALESCE(legacy_rule_id, '') LIKE ? OR rule_name LIKE ? OR condition_raw LIKE ? OR description LIKE ?)"
        )
        params.extend([kw, kw, kw, kw, kw])
    if product_category:
        clauses.append("product_category = ?")
        params.append(product_category)
    if rule_type:
        clauses.append("rule_type = ?")
        params.append(rule_type)
    if conclusion:
        clauses.append("conclusion = ?")
        params.append(conclusion)
    if is_published is not None:
        clauses.append("is_published = ?")
        params.append(1 if is_published else 0)
    if has_param_warning is not None:
        clauses.append("has_param_warning = ?")
        params.append(1 if has_param_warning else 0)

    where_sql = " AND ".join(clauses)
    offset = (page - 1) * page_size

    with db_session() as conn:
        total = int(conn.execute(f"SELECT COUNT(*) FROM rules WHERE {where_sql}", params).fetchone()[0])
        rows = conn.execute(
            f"SELECT * FROM rules WHERE {where_sql} ORDER BY id ASC LIMIT ? OFFSET ?",
            [*params, page_size, offset],
        ).fetchall()
        items = [_row_to_rule_dict(r) for r in rows]

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_rule(payload: RuleUpsertRequest) -> dict[str, Any]:
    ast_root = ensure_group_root(payload.condition_ast)
    cond_raw = ast_to_condition_raw(ast_root)
    if not cond_raw:
        raise HTTPException(status_code=400, detail="规则触发条件树不能为空")

    risk_group = (payload.risk_group or "").strip() or derive_risk_group(payload.rule_type, ast_root)
    has_warn = check_has_param_warning(
        payload.conclusion, payload.extra_rate, payload.exclusion_part, payload.defer_months
    )
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with db_session() as conn:
        seq = next_rule_code_seq(conn)
        rule_code = f"UW-CC-{seq:03d}"
        conn.execute(
            """
            INSERT INTO rules (
                rule_code, legacy_rule_id, excel_row, rule_name, product_category,
                rule_type, priority, risk_group, condition_raw, condition_ast_json,
                conclusion, extra_rate, exclusion_part, defer_months, description,
                is_published, has_param_warning, version, created_at, updated_at
            ) VALUES (?, NULL, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                rule_code,
                payload.rule_name.strip(),
                payload.product_category,
                payload.rule_type,
                payload.priority,
                risk_group,
                cond_raw,
                json.dumps(ast_root.model_dump(), ensure_ascii=False),
                payload.conclusion,
                payload.extra_rate,
                payload.exclusion_part,
                payload.defer_months,
                payload.description.strip(),
                1 if payload.is_published else 0,
                1 if has_warn else 0,
                now_str,
                now_str,
            ),
        )
        new_row = conn.execute("SELECT * FROM rules WHERE rule_code = ?", (rule_code,)).fetchone()
        rule_dict = _row_to_rule_dict(new_row)
        conn.execute(
            """
            INSERT INTO audit_logs (entity_type, entity_id, action, actor_name, actor_role, reason, after_snapshot_json, created_at)
            VALUES ('RULE', ?, 'RULE_CREATE', ?, 'RULE_ADMIN', ?, ?, ?)
            """,
            (
                rule_code,
                payload.operator_name,
                payload.change_reason or "新建核保规则",
                json.dumps(rule_dict, ensure_ascii=False),
                now_str,
            ),
        )
        return rule_dict


@router.get("/export")
def export_rules_excel(product_category: str | None = None) -> Response:
    with db_session() as conn:
        content = export_rules_to_excel_bytes(conn, product_category=product_category)
    filename = "rule_export_current.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/import")
async def import_rules_excel(
    file: UploadFile = File(...),
    mode: str = Form("append"),
    operator_name: str = Form("张规则设置员"),
) -> dict[str, Any]:
    if mode not in {"append", "replace_all"}:
        raise HTTPException(status_code=400, detail="导入模式 mode 仅支持 append 或 replace_all")
    raw_bytes = await file.read()
    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)
        with db_session() as conn:
            return import_rules_from_workbook(
                conn,
                wb,
                mode=mode,
                is_initial_seed=False,
                operator_name=operator_name,
            )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/self-test")
def self_test_rule_condition(payload: RuleSelfTestRequest) -> dict[str, Any]:
    return run_rule_self_test(payload.condition_ast, payload.test_profile)


@router.get("/{rule_code}")
def get_rule(rule_code: str) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM rules WHERE rule_code = ? OR legacy_rule_id = ?",
            (rule_code, rule_code),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"未找到规则: {rule_code}")
        return _row_to_rule_dict(row)


@router.put("/{rule_code}")
def update_rule(rule_code: str, payload: RuleUpsertRequest) -> dict[str, Any]:
    ast_root = ensure_group_root(payload.condition_ast)
    cond_raw = ast_to_condition_raw(ast_root)
    if not cond_raw:
        raise HTTPException(status_code=400, detail="规则触发条件树不能为空")

    risk_group = (payload.risk_group or "").strip() or derive_risk_group(payload.rule_type, ast_root)
    has_warn = check_has_param_warning(
        payload.conclusion, payload.extra_rate, payload.exclusion_part, payload.defer_months
    )
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with db_session() as conn:
        old_row = conn.execute(
            "SELECT * FROM rules WHERE rule_code = ? OR legacy_rule_id = ?",
            (rule_code, rule_code),
        ).fetchone()
        if not old_row:
            raise HTTPException(status_code=404, detail=f"未找到规则: {rule_code}")

        actual_code = str(old_row["rule_code"])
        before_dict = _row_to_rule_dict(old_row)

        conn.execute(
            """
            UPDATE rules
            SET rule_name = ?, product_category = ?, rule_type = ?, priority = ?,
                risk_group = ?, condition_raw = ?, condition_ast_json = ?,
                conclusion = ?, extra_rate = ?, exclusion_part = ?, defer_months = ?,
                description = ?, is_published = ?, has_param_warning = ?,
                version = version + 1, updated_at = ?
            WHERE rule_code = ?
            """,
            (
                payload.rule_name.strip(),
                payload.product_category,
                payload.rule_type,
                payload.priority,
                risk_group,
                cond_raw,
                json.dumps(ast_root.model_dump(), ensure_ascii=False),
                payload.conclusion,
                payload.extra_rate,
                payload.exclusion_part,
                payload.defer_months,
                payload.description.strip(),
                1 if payload.is_published else 0,
                1 if has_warn else 0,
                now_str,
                actual_code,
            ),
        )
        new_row = conn.execute("SELECT * FROM rules WHERE rule_code = ?", (actual_code,)).fetchone()
        after_dict = _row_to_rule_dict(new_row)

        conn.execute(
            """
            INSERT INTO audit_logs (
                entity_type, entity_id, action, actor_name, actor_role, reason,
                before_snapshot_json, after_snapshot_json, created_at
            ) VALUES ('RULE', ?, 'RULE_UPDATE', ?, 'RULE_ADMIN', ?, ?, ?, ?)
            """,
            (
                actual_code,
                payload.operator_name,
                payload.change_reason or f"修改规则 {actual_code} 条件或参数",
                json.dumps(before_dict, ensure_ascii=False),
                json.dumps(after_dict, ensure_ascii=False),
                now_str,
            ),
        )
        return after_dict


@router.delete("/{rule_code}")
def delete_rule(rule_code: str, operator_name: str = "张规则设置员") -> dict[str, Any]:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM rules WHERE rule_code = ? OR legacy_rule_id = ?",
            (rule_code, rule_code),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"未找到规则: {rule_code}")
        actual_code = str(row["rule_code"])
        before_dict = _row_to_rule_dict(row)
        conn.execute("DELETE FROM rules WHERE rule_code = ?", (actual_code,))
        conn.execute(
            """
            INSERT INTO audit_logs (
                entity_type, entity_id, action, actor_name, actor_role, reason, before_snapshot_json, created_at
            ) VALUES ('RULE', ?, 'RULE_DELETE', ?, 'RULE_ADMIN', ?, ?, ?)
            """,
            (
                actual_code,
                operator_name,
                f"删除规则 {actual_code}",
                json.dumps(before_dict, ensure_ascii=False),
                now_str,
            ),
        )
    return {"deleted": True, "rule_code": actual_code}


@router.post("/{rule_code}/what-if")
def simulate_rule_what_if(rule_code: str, payload: RuleUpsertRequest) -> dict[str, Any]:
    """[创新③] 规则保存前影响面回测沙箱（不落库，重跑历史全部案件对比结论变化）"""
    ast_root = ensure_group_root(payload.condition_ast)
    cond_raw = ast_to_condition_raw(ast_root)
    risk_group = (payload.risk_group or "").strip() or derive_risk_group(payload.rule_type, ast_root)

    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM rules WHERE rule_code = ? OR legacy_rule_id = ?",
            (rule_code, rule_code),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"未找到待回测规则: {rule_code}")

        draft_rule = LoadedRule(
            id=int(row["id"]),
            rule_code=str(row["rule_code"]),
            legacy_rule_id=row["legacy_rule_id"],
            excel_row=row["excel_row"],
            rule_name=payload.rule_name.strip(),
            product_category=payload.product_category,
            rule_type=payload.rule_type,
            priority=payload.priority,
            risk_group=risk_group,
            condition_raw=cond_raw,
            condition_ast=ast_root,
            conclusion=payload.conclusion,
            extra_rate=payload.extra_rate,
            exclusion_part=payload.exclusion_part,
            defer_months=payload.defer_months,
            description=payload.description.strip(),
            is_published=payload.is_published,
            has_param_warning=check_has_param_warning(
                payload.conclusion, payload.extra_rate, payload.exclusion_part, payload.defer_months
            ),
        )
        return simulate_what_if_on_cases(conn, draft_rule)
