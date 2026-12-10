"""683 条官方规则无损解析入库、Excel 批量导入与兼容 rule_template_规则模版.xlsx 导出服务（成员 A - M1）"""
from __future__ import annotations

import io
import json
import sqlite3
from pathlib import Path
from typing import Any

import openpyxl

from app.core.config import COURSE_REF_DIR
from app.db.session import db_session
from app.rules.parser import (
    ast_to_condition_raw,
    check_has_param_warning,
    derive_risk_group,
    parse_condition_to_ast,
)

BUNDLED_683_EXCEL = Path(__file__).resolve().parents[1] / "assets" / "rule_export_规则清单.xlsx"

TEMPLATE_HEADERS = [
    "规则名称*",
    "适用产品类型*",
    "规则类型",
    "优先级",
    "命中条件*",
    "核保结论*",
    "加费比例(%)",
    "除外部位",
    "延期月数",
    "核保描述",
]

TEMPLATE_GUIDE_ROW = [
    "必填，规则名称",
    "必填，寿险/健康险/重疾险/意外险",
    "投保规则/核保规则",
    "数字，默认10，越小优先级越高",
    '必填，自然语言描述，多条件用"且"(AND)或"或"(OR)连接，支持括号嵌套。如: 疾病患有高血压 且 (收缩压大于等于160 或 舒张压大于等于100)',
    "必填，标准体承保/加费承保/除外责任/延期承保/拒保",
    "加费承保时填写，如20表示20%",
    "除外责任时填写，逗号分隔，如: 左肾,右肾",
    "延期承保时填写，月数",
    "核保描述，展示给用户的说明文字",
]


def _parse_optional_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip().rstrip("%")
    if not s:
        return None
    return float(s)


def _parse_optional_int(val: Any) -> int | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    return int(float(s))


def next_rule_code_seq(conn: sqlite3.Connection) -> int:
    """计算下一个自增 UW-CC-xxx 序号（>= 684 或当前最大序号 + 1）"""
    rows = conn.execute("SELECT rule_code FROM rules").fetchall()
    max_num = 0
    for r in rows:
        code = str(r[0])
        if code.startswith("UW-CC-"):
            tail = code[len("UW-CC-") :]
            if tail.isdigit():
                max_num = max(max_num, int(tail))
    return max_num + 1


def import_rules_from_workbook(
    conn: sqlite3.Connection,
    wb: openpyxl.Workbook,
    *,
    mode: str = "append",
    is_initial_seed: bool = False,
    operator_name: str = "系统初始化",
) -> dict[str, Any]:
    """解析兼容 rule_export_规则清单.xlsx / rule_template_规则模版.xlsx 的工作簿并落库"""
    ws = wb["规则导入模板"] if "规则导入模板" in wb.sheetnames else wb.active
    all_rows = list(ws.iter_rows(values_only=True))
    if len(all_rows) < 2:
        raise ValueError("Excel 文件内容为空，缺少表头或规则数据行")

    # 判断第 2 行是否为模板填写说明行（以“必填”开头）
    start_row_idx = 2
    if len(all_rows) >= 2 and all_rows[1] and str(all_rows[1][0] or "").strip().startswith("必填"):
        start_row_idx = 2  # 0-based index 2 => Excel 第 3 行
    else:
        start_row_idx = 1  # 无说明行，从第 2 行起算

    if mode == "replace_all":
        conn.execute("DELETE FROM rules")

    seq = 1 if (is_initial_seed or mode == "replace_all") else next_rule_code_seq(conn)
    imported_codes: list[str] = []
    warning_count = 0

    for offset, row in enumerate(all_rows[start_row_idx:]):
        excel_row_num = start_row_idx + offset + 1
        if not row or all(cell is None or str(cell).strip() == "" for cell in row[:6]):
            continue

        padded = list(row[:10]) + [None] * max(0, 10 - len(row))
        name_raw, cat_raw, rtype_raw, prio_raw, cond_raw, conc_raw, rate_raw, excl_raw, defer_raw, desc_raw = padded

        rule_name = str(name_raw or "").strip()
        product_category = str(cat_raw or "").strip()
        rule_type = str(rtype_raw or "核保规则").strip() or "核保规则"
        priority = int(float(str(prio_raw).strip())) if (prio_raw is not None and str(prio_raw).strip() != "") else 10
        condition_raw = str(cond_raw or "").strip()
        conclusion = str(conc_raw or "").strip()

        if product_category not in {"寿险", "健康险", "重疾险", "意外险"}:
            raise ValueError(f"Excel 第 {excel_row_num} 行适用产品类型非法: {product_category!r}")
        if rule_type not in {"投保规则", "核保规则"}:
            raise ValueError(f"Excel 第 {excel_row_num} 行规则类型非法: {rule_type!r}")
        if conclusion not in {"标准体承保", "加费承保", "除外责任", "延期承保", "拒保"}:
            raise ValueError(f"Excel 第 {excel_row_num} 行核保结论非法: {conclusion!r}")

        ast_root = parse_condition_to_ast(condition_raw)
        risk_group = derive_risk_group(rule_type, ast_root)

        extra_rate = _parse_optional_float(rate_raw)
        exclusion_part = str(excl_raw).strip() if (excl_raw is not None and str(excl_raw).strip() != "") else None
        defer_months = _parse_optional_int(defer_raw)
        description = str(desc_raw or "").strip()

        has_warn = check_has_param_warning(conclusion, extra_rate, exclusion_part, defer_months)
        if has_warn:
            warning_count += 1

        rule_code = f"UW-CC-{seq:03d}"
        legacy_id = f"RULE-{seq:03d}" if is_initial_seed else None
        seq += 1

        conn.execute(
            """
            INSERT INTO rules (
                rule_code, legacy_rule_id, excel_row, rule_name, product_category,
                rule_type, priority, risk_group, condition_raw, condition_ast_json,
                conclusion, extra_rate, exclusion_part, defer_months, description,
                is_published, has_param_warning
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                rule_code,
                legacy_id,
                excel_row_num if is_initial_seed else None,
                rule_name,
                product_category,
                rule_type,
                priority,
                risk_group,
                condition_raw,
                json.dumps(ast_root.model_dump(), ensure_ascii=False),
                conclusion,
                extra_rate,
                exclusion_part,
                defer_months,
                description,
                1 if has_warn else 0,
            ),
        )
        imported_codes.append(rule_code)

    conn.execute(
        """
        INSERT INTO audit_logs (entity_type, entity_id, action, actor_name, actor_role, reason, after_snapshot_json)
        VALUES ('SYSTEM', 'RULES_BATCH', ?, ?, 'RULE_ADMIN', ?, ?)
        """,
        (
            "INITIAL_SEED_683" if is_initial_seed else f"EXCEL_IMPORT_{mode.upper()}",
            operator_name,
            f"批量导入 {len(imported_codes)} 条规则（其中参数缺失提示 {warning_count} 条）",
            json.dumps({"imported_count": len(imported_codes), "warning_count": warning_count}, ensure_ascii=False),
        ),
    )

    return {
        "imported_count": len(imported_codes),
        "warning_count": warning_count,
        "rule_codes": imported_codes,
    }


def ensure_683_rules_seeded() -> int:
    """系统启动时若规则表为空，自动全量原样导入官方 683 条规则（UW-CC-001 ~ UW-CC-683）"""
    with db_session() as conn:
        existing = conn.execute("SELECT COUNT(*) FROM rules").fetchone()[0]
        if existing > 0:
            return int(existing)

        course_excel = COURSE_REF_DIR / "rule_export_规则清单.xlsx"
        target_excel = course_excel if course_excel.exists() else BUNDLED_683_EXCEL
        if not target_excel.exists():
            raise FileNotFoundError(f"未找到 683 条官方规则文件: {target_excel}")

        wb = openpyxl.load_workbook(target_excel, data_only=True)
        res = import_rules_from_workbook(
            conn,
            wb,
            mode="replace_all",
            is_initial_seed=True,
            operator_name="系统初始化引擎",
        )
        return int(res["imported_count"])


def export_rules_to_excel_bytes(
    conn: sqlite3.Connection,
    product_category: str | None = None,
) -> bytes:
    """将数据库当前规则导出为 100% 兼容 rule_template_规则模版.xlsx 10列格式的字节流"""
    sql = """
        SELECT rule_name, product_category, rule_type, priority, condition_raw,
               condition_ast_json, conclusion, extra_rate, exclusion_part, defer_months, description
        FROM rules
    """
    params: list[Any] = []
    if product_category:
        sql += " WHERE product_category = ?"
        params.append(product_category)
    sql += " ORDER BY id ASC"

    rows = conn.execute(sql, params).fetchall()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "规则导入模板"
    ws.append(TEMPLATE_HEADERS)
    ws.append(TEMPLATE_GUIDE_ROW)

    for r in rows:
        cond_text = r["condition_raw"] or ""
        if not cond_text and r["condition_ast_json"]:
            from app.schemas.common import ConditionGroupNode

            ast_obj = ConditionGroupNode.model_validate_json(r["condition_ast_json"])
            cond_text = ast_to_condition_raw(ast_obj)

        rate_val: Any = ""
        if r["extra_rate"] is not None:
            fv = float(r["extra_rate"])
            rate_val = int(fv) if fv.is_integer() else fv

        defer_val: Any = int(r["defer_months"]) if r["defer_months"] is not None else ""

        ws.append(
            [
                r["rule_name"],
                r["product_category"],
                r["rule_type"],
                r["priority"],
                cond_text,
                r["conclusion"],
                rate_val,
                r["exclusion_part"] or "",
                defer_val,
                r["description"] or "",
            ]
        )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
