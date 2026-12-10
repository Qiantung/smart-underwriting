"""[成员 A 独占模块] 保险产品管理与单产品规则解绑/增绑 API 实现（M1）"""
from __future__ import annotations

from datetime import datetime
import json
from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.db.session import db_session
from app.engine.evaluator import load_effective_rules_for_product

router = APIRouter(prefix="/api/v1/products", tags=["Products"])


def _format_product_row(conn, r) -> dict[str, Any]:
    eff_rules = load_effective_rules_for_product(
        conn,
        product_code=str(r["product_code"]),
        product_category=str(r["product_category"]),
    )
    return {
        "id": int(r["id"]),
        "product_code": str(r["product_code"]),
        "product_name": str(r["product_name"]),
        "product_category": str(r["product_category"]),
        "coverage_summary": str(r["coverage_summary"]),
        "max_sum_assured_text": str(r["max_sum_assured_text"] or ""),
        "age_range_label": str(r["age_range_label"]),
        "occupation_range_label": str(r["occupation_range_label"]),
        "is_active": bool(r["is_active"]),
        "bound_rules_count": len(eff_rules),
        "updated_at": str(r["updated_at"]),
    }


@router.get("")
def list_products(
    category: str | None = None,
    active_only: bool = False,
    keyword: str | None = None,
) -> dict[str, Any]:
    clauses: list[str] = ["1=1"]
    params: list[Any] = []
    if category:
        clauses.append("product_category = ?")
        params.append(category)
    if active_only:
        clauses.append("is_active = 1")
    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        clauses.append("(product_name LIKE ? OR product_code LIKE ? OR coverage_summary LIKE ?)")
        params.extend([kw, kw, kw])

    sql = f"SELECT * FROM products WHERE {' AND '.join(clauses)} ORDER BY sort_order ASC, id ASC"
    with db_session() as conn:
        rows = conn.execute(sql, params).fetchall()
        items = [_format_product_row(conn, r) for r in rows]
    return {"items": items, "total": len(items)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_product(payload: dict[str, Any]) -> dict[str, Any]:
    code = str(payload.get("product_code") or "").strip()
    name = str(payload.get("product_name") or "").strip()
    cat = str(payload.get("product_category") or "").strip()
    cov = str(payload.get("coverage_summary") or "").strip()
    age_lbl = str(payload.get("age_range_label") or "").strip()
    occ_lbl = str(payload.get("occupation_range_label") or "1-4类").strip()
    max_sa = str(payload.get("max_sum_assured_text") or "").strip()
    is_active = 1 if payload.get("is_active", True) else 0

    if not code or not name or cat not in {"寿险", "健康险", "重疾险", "意外险"} or not cov or not age_lbl:
        raise HTTPException(status_code=400, detail="产品必填字段缺失或险种类型非法")

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_session() as conn:
        exists = conn.execute("SELECT 1 FROM products WHERE product_code = ?", (code,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail=f"产品编码 {code} 已存在")
        conn.execute(
            """
            INSERT INTO products (
                product_code, product_name, product_category, coverage_summary,
                max_sum_assured_text, age_range_label, occupation_range_label,
                is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (code, name, cat, cov, max_sa, age_lbl, occ_lbl, is_active, now_str, now_str),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (entity_type, entity_id, action, actor_name, actor_role, reason, after_snapshot_json, created_at)
            VALUES ('PRODUCT', ?, 'PRODUCT_CREATE', '系统管理员', 'RULE_ADMIN', '新建保险产品', ?, ?)
            """,
            (code, json.dumps(payload, ensure_ascii=False), now_str),
        )
        row = conn.execute("SELECT * FROM products WHERE product_code = ?", (code,)).fetchone()
        return _format_product_row(conn, row)


@router.get("/{product_code}")
def get_product(product_code: str) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM products WHERE product_code = ?", (product_code,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"未找到产品: {product_code}")
        return _format_product_row(conn, row)


@router.put("/{product_code}")
def update_product(product_code: str, payload: dict[str, Any]) -> dict[str, Any]:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_session() as conn:
        row = conn.execute("SELECT * FROM products WHERE product_code = ?", (product_code,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"未找到产品: {product_code}")

        name = str(payload.get("product_name") or row["product_name"]).strip()
        cat = str(payload.get("product_category") or row["product_category"]).strip()
        cov = str(payload.get("coverage_summary") or row["coverage_summary"]).strip()
        max_sa = str(payload.get("max_sum_assured_text", row["max_sum_assured_text"]) or "").strip()
        age_lbl = str(payload.get("age_range_label") or row["age_range_label"]).strip()
        occ_lbl = str(payload.get("occupation_range_label") or row["occupation_range_label"]).strip()
        is_active = 1 if payload.get("is_active", bool(row["is_active"])) else 0

        conn.execute(
            """
            UPDATE products
            SET product_name = ?, product_category = ?, coverage_summary = ?,
                max_sum_assured_text = ?, age_range_label = ?, occupation_range_label = ?,
                is_active = ?, updated_at = ?
            WHERE product_code = ?
            """,
            (name, cat, cov, max_sa, age_lbl, occ_lbl, is_active, now_str, product_code),
        )
        updated = conn.execute("SELECT * FROM products WHERE product_code = ?", (product_code,)).fetchone()
        return _format_product_row(conn, updated)


@router.get("/{product_code}/rules")
def list_product_bound_rules(product_code: str, keyword: str | None = None) -> dict[str, Any]:
    with db_session() as conn:
        p_row = conn.execute("SELECT * FROM products WHERE product_code = ?", (product_code,)).fetchone()
        if not p_row:
            raise HTTPException(status_code=404, detail=f"未找到产品: {product_code}")
        cat = str(p_row["product_category"])

        ov_rows = conn.execute(
            "SELECT rule_code, override_action FROM product_rule_overrides WHERE product_code = ?",
            (product_code,),
        ).fetchall()
        ov_map = {str(r["rule_code"]): str(r["override_action"]) for r in ov_rows}

        # 查询本险种默认规则 + 已跨险种增绑的规则
        extra_codes = [rc for rc, act in ov_map.items() if act == "INCLUDE"]
        if extra_codes:
            ph = ",".join("?" for _ in extra_codes)
            rule_rows = conn.execute(
                f"SELECT * FROM rules WHERE product_category = ? OR rule_code IN ({ph}) ORDER BY priority ASC, id ASC",
                [cat, *extra_codes],
            ).fetchall()
        else:
            rule_rows = conn.execute(
                "SELECT * FROM rules WHERE product_category = ? ORDER BY priority ASC, id ASC",
                (cat,),
            ).fetchall()

        items: list[dict[str, Any]] = []
        active_count = 0
        kw = (keyword or "").strip().lower()
        for r in rule_rows:
            rc = str(r["rule_code"])
            rname = str(r["rule_name"])
            cond_raw = str(r["condition_raw"])
            if kw and kw not in rc.lower() and kw not in rname.lower() and kw not in cond_raw.lower():
                continue

            act = ov_map.get(rc)
            if act == "EXCLUDE":
                binding_source = "OVERRIDE_EXCLUDE"
                eff_enabled = False
            elif act == "INCLUDE":
                binding_source = "OVERRIDE_INCLUDE"
                eff_enabled = bool(r["is_published"])
            else:
                binding_source = "CATEGORY_DEFAULT"
                eff_enabled = bool(r["is_published"])

            if eff_enabled:
                active_count += 1

            items.append(
                {
                    "rule_code": rc,
                    "rule_name": rname,
                    "rule_type": str(r["rule_type"]),
                    "priority": int(r["priority"]),
                    "conclusion": str(r["conclusion"]),
                    "condition_raw": cond_raw,
                    "binding_source": binding_source,
                    "effective_enabled": eff_enabled,
                }
            )

    return {
        "product_code": product_code,
        "default_category": cat,
        "active_count": active_count,
        "items": items,
    }


@router.put("/{product_code}/rule-overrides")
def upsert_product_rule_overrides(product_code: str, payload: dict[str, Any]) -> dict[str, Any]:
    overrides = payload.get("overrides") or []
    operator = str(payload.get("operator_name") or "张规则设置员")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with db_session() as conn:
        p_row = conn.execute("SELECT 1 FROM products WHERE product_code = ?", (product_code,)).fetchone()
        if not p_row:
            raise HTTPException(status_code=404, detail=f"未找到产品: {product_code}")

        updated_count = 0
        for item in overrides:
            rc = str(item.get("rule_code") or "").strip()
            action = str(item.get("action") or "").strip().upper()
            reason = str(item.get("reason") or "")
            if not rc or action not in {"INCLUDE", "EXCLUDE", "DEFAULT"}:
                continue

            if action == "DEFAULT":
                conn.execute(
                    "DELETE FROM product_rule_overrides WHERE product_code = ? AND rule_code = ?",
                    (product_code, rc),
                )
            else:
                r_exists = conn.execute("SELECT 1 FROM rules WHERE rule_code = ?", (rc,)).fetchone()
                if not r_exists:
                    raise HTTPException(status_code=404, detail=f"未找到规则编号: {rc}")
                conn.execute(
                    """
                    INSERT INTO product_rule_overrides (product_code, rule_code, override_action, operator_name, reason, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(product_code, rule_code)
                    DO UPDATE SET override_action = excluded.override_action,
                                  operator_name = excluded.operator_name,
                                  reason = excluded.reason,
                                  created_at = excluded.created_at
                    """,
                    (product_code, rc, action, operator, reason, now_str),
                )
            updated_count += 1

        conn.execute(
            """
            INSERT INTO audit_logs (entity_type, entity_id, action, actor_name, actor_role, reason, after_snapshot_json, created_at)
            VALUES ('PRODUCT', ?, 'PRODUCT_RULE_BINDING_UPDATE', ?, 'RULE_ADMIN', ?, ?, ?)
            """,
            (
                product_code,
                operator,
                f"更新产品 {product_code} 规则绑定覆盖 {updated_count} 项",
                json.dumps(overrides, ensure_ascii=False),
                now_str,
            ),
        )

    return {"updated_count": updated_count}
