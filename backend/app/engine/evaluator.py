"""两段式无冲突确定性核保裁决引擎、单条规则条件自测、同病多险种对比与 What-If 影响面回测核心（成员 A - M1）"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from app.engine.normalizer import (
    BENIGN_NON_ESCALATION_FINDINGS,
    HBV_STATUS_ALIAS_MAP,
    HOBBY_ALIAS_MAP,
    SEVERITY_ALIAS_MAP,
    canonicalize_disease,
    coerce_bool,
    format_elements_display_text,
    normalize_customer_profile,
)
from app.rules.parser import (
    FIELD_KEY_TO_META,
    check_has_param_warning,
    extract_referenced_diseases,
    extract_referenced_fields,
)
from app.schemas.common import (
    ConditionAtomNode,
    ConditionGroupNode,
    ConditionNode,
    CustomerProfile,
    ProductCategory,
)

CONCLUSION_STRICTNESS_RANK: dict[str, int] = {
    "拒保": 5,
    "延期承保": 4,
    "加费承保+除外责任": 3,
    "加费承保": 3,
    "除外责任": 2,
    "标准体承保": 1,
}

FOUR_REPRESENTATIVE_PRODUCTS: list[str] = [
    "LIFE-004",
    "HEALTH-001",
    "CI-001",
    "ACC-001",
]


@dataclass
class LoadedRule:
    id: int
    rule_code: str
    legacy_rule_id: str | None
    excel_row: int | None
    rule_name: str
    product_category: str
    rule_type: str
    priority: int
    risk_group: str
    condition_raw: str
    condition_ast: ConditionNode
    conclusion: str
    extra_rate: float | None
    exclusion_part: str | None
    defer_months: int | None
    description: str
    is_published: bool
    has_param_warning: bool


def row_to_loaded_rule(row: sqlite3.Row | dict[str, Any]) -> LoadedRule:
    ast_dict = (
        json.loads(row["condition_ast_json"])
        if isinstance(row["condition_ast_json"], str)
        else row["condition_ast_json"]
    )
    ast_node: ConditionNode
    if ast_dict.get("type") == "atom":
        ast_node = ConditionAtomNode.model_validate(ast_dict)
    else:
        ast_node = ConditionGroupNode.model_validate(ast_dict)

    return LoadedRule(
        id=int(row["id"]),
        rule_code=str(row["rule_code"]),
        legacy_rule_id=row["legacy_rule_id"],
        excel_row=row["excel_row"],
        rule_name=str(row["rule_name"]),
        product_category=str(row["product_category"]),
        rule_type=str(row["rule_type"]),
        priority=int(row["priority"]),
        risk_group=str(row["risk_group"]),
        condition_raw=str(row["condition_raw"]),
        condition_ast=ast_node,
        conclusion=str(row["conclusion"]),
        extra_rate=float(row["extra_rate"]) if row["extra_rate"] is not None else None,
        exclusion_part=row["exclusion_part"],
        defer_months=int(row["defer_months"]) if row["defer_months"] is not None else None,
        description=str(row["description"] or ""),
        is_published=bool(row["is_published"]),
        has_param_warning=bool(row["has_param_warning"]),
    )


def load_effective_rules_for_product(
    conn: sqlite3.Connection,
    *,
    product_code: str | None = None,
    product_category: str | None = None,
    rule_override_draft: LoadedRule | None = None,
) -> list[LoadedRule]:
    """加载目标产品的生效规则集（险种默认已发布规则 ± 单产品 INCLUDE/EXCLUDE 覆盖 ± What-If 拟修改规则替换）"""
    cat = product_category
    if product_code and not cat:
        p_row = conn.execute(
            "SELECT product_category FROM products WHERE product_code = ?",
            (product_code,),
        ).fetchone()
        if not p_row:
            raise ValueError(f"未找到产品编码: {product_code}")
        cat = str(p_row["product_category"])

    if not cat:
        raise ValueError("必须指定 product_code 或 product_category")

    overrides_map: dict[str, str] = {}
    if product_code:
        ov_rows = conn.execute(
            "SELECT rule_code, override_action FROM product_rule_overrides WHERE product_code = ?",
            (product_code,),
        ).fetchall()
        overrides_map = {str(r["rule_code"]): str(r["override_action"]) for r in ov_rows}

    base_rows = conn.execute(
        "SELECT * FROM rules WHERE product_category = ? AND is_published = 1 ORDER BY id ASC",
        (cat,),
    ).fetchall()

    rules_by_code: dict[str, LoadedRule] = {}
    for r in base_rows:
        lr = row_to_loaded_rule(r)
        if overrides_map.get(lr.rule_code) == "EXCLUDE":
            continue
        rules_by_code[lr.rule_code] = lr

    # 处理跨险种/单产品额外 INCLUDE 的规则
    include_codes = [rc for rc, act in overrides_map.items() if act == "INCLUDE" and rc not in rules_by_code]
    if include_codes:
        placeholders = ",".join("?" for _ in include_codes)
        inc_rows = conn.execute(
            f"SELECT * FROM rules WHERE rule_code IN ({placeholders}) AND is_published = 1",
            include_codes,
        ).fetchall()
        for r in inc_rows:
            lr = row_to_loaded_rule(r)
            rules_by_code[lr.rule_code] = lr

    # What-If 沙箱支持：在不改数据库的前提下将某条拟修改规则注入内存规则集
    if rule_override_draft is not None:
        draft_code = rule_override_draft.rule_code
        if not rule_override_draft.is_published or (
            rule_override_draft.product_category != cat and overrides_map.get(draft_code) != "INCLUDE"
        ):
            rules_by_code.pop(draft_code, None)
        elif overrides_map.get(draft_code) != "EXCLUDE":
            rules_by_code[draft_code] = rule_override_draft

    return list(rules_by_code.values())


def _format_scalar_for_evidence(val: Any) -> str:
    if isinstance(val, bool):
        return "是" if val else "否"
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    if val == "small_three_positive":
        return "乙肝小三阳"
    if val == "big_three_positive":
        return "乙肝大三阳"
    if val == "extreme_sport":
        return "极限运动"
    return str(val)


def evaluate_condition_node(
    node: ConditionNode,
    norm_profile: CustomerProfile,
) -> tuple[bool, list[dict[str, Any]]]:
    """对任意深度递归嵌套 AST 节点求值，并返回实际触发命中的叶节点证据明细"""
    if isinstance(node, ConditionAtomNode):
        field = node.field
        op = node.op
        threshold = node.value
        field_cn = FIELD_KEY_TO_META.get(field, (field, "str", ""))[0]

        if field == "diseases":
            target_canon = canonicalize_disease(str(threshold))
            cust_diseases = norm_profile.diseases or []
            cust_canon_map = {canonicalize_disease(d): d for d in cust_diseases}
            has_disease = target_canon in cust_canon_map
            if op == "has":
                if not has_disease:
                    return False, []
                actual_label = cust_canon_map[target_canon]
                return True, [
                    {
                        "field": "diseases",
                        "field_cn": field_cn,
                        "op": op,
                        "threshold": threshold,
                        "actual_value": actual_label,
                        "display_text": f"疾病={actual_label}",
                    }
                ]
            if op == "not_has":
                if has_disease:
                    return False, []
                return True, [
                    {
                        "field": "diseases",
                        "field_cn": field_cn,
                        "op": op,
                        "threshold": threshold,
                        "actual_value": cust_diseases,
                        "display_text": f"未患有{target_canon}",
                    }
                ]
            return False, []

        actual = getattr(norm_profile, field, None)
        if actual is None:
            return False, []

        matched = False
        if isinstance(actual, bool) or field in {
            "is_smoking",
            "is_drinking",
            "on_medication",
            "has_complication",
            "liver_function_normal",
            "is_pregnant",
            "pregnancy_complication",
        }:
            b_actual = coerce_bool(actual)
            b_thresh = coerce_bool(threshold)
            if b_actual is None or b_thresh is None:
                return False, []
            if op == "eq":
                matched = b_actual == b_thresh
            elif op == "neq":
                matched = b_actual != b_thresh
        elif isinstance(actual, (int, float)) and not isinstance(threshold, bool):
            try:
                f_actual = float(actual)
                f_thresh = float(threshold)
            except (TypeError, ValueError):
                return False, []
            if op == "eq":
                matched = abs(f_actual - f_thresh) < 1e-9
            elif op == "neq":
                matched = abs(f_actual - f_thresh) >= 1e-9
            elif op == "gte":
                matched = f_actual >= f_thresh - 1e-9
            elif op == "lte":
                matched = f_actual <= f_thresh + 1e-9
            elif op == "gt":
                matched = f_actual > f_thresh + 1e-9
            elif op == "lt":
                matched = f_actual < f_thresh - 1e-9
        else:
            s_actual = str(actual).strip()
            s_thresh = str(threshold).strip()
            if field == "disease_severity":
                s_actual = SEVERITY_ALIAS_MAP.get(s_actual.lower(), SEVERITY_ALIAS_MAP.get(s_actual, s_actual))
                s_thresh = SEVERITY_ALIAS_MAP.get(s_thresh.lower(), SEVERITY_ALIAS_MAP.get(s_thresh, s_thresh))
            elif field == "hbv_status":
                s_actual = HBV_STATUS_ALIAS_MAP.get(s_actual, s_actual)
                s_thresh = HBV_STATUS_ALIAS_MAP.get(s_thresh, s_thresh)
            elif field == "hobby":
                s_actual = HOBBY_ALIAS_MAP.get(s_actual, s_actual)
                s_thresh = HOBBY_ALIAS_MAP.get(s_thresh, s_thresh)

            if op == "eq":
                matched = s_actual == s_thresh
            elif op == "neq":
                matched = s_actual != s_thresh

        if not matched:
            return False, []

        return True, [
            {
                "field": field,
                "field_cn": field_cn,
                "op": op,
                "threshold": threshold,
                "actual_value": actual,
                "display_text": f"{field_cn}={_format_scalar_for_evidence(actual)}",
            }
        ]

    # ConditionGroupNode
    if not node.children:
        return False, []

    collected_evidences: list[dict[str, Any]] = []
    seen_disp: set[str] = set()

    if node.logic == "AND":
        for child in node.children:
            ok, evs = evaluate_condition_node(child, norm_profile)
            if not ok:
                return False, []
            for ev in evs:
                if ev["display_text"] not in seen_disp:
                    seen_disp.add(ev["display_text"])
                    collected_evidences.append(ev)
        return True, collected_evidences

    # OR logic: 需要遍历所有成立分支以完整保留命中要素（如收缩压与舒张压均超标时全部展示）
    any_true = False
    for child in node.children:
        ok, evs = evaluate_condition_node(child, norm_profile)
        if ok:
            any_true = True
            for ev in evs:
                if ev["display_text"] not in seen_disp:
                    seen_disp.add(ev["display_text"])
                    collected_evidences.append(ev)
    return (True, collected_evidences) if any_true else (False, [])


def run_rule_self_test(
    condition_ast: ConditionNode,
    test_profile: CustomerProfile | dict[str, Any],
) -> dict[str, Any]:
    """B端规则编辑器“条件自测”沙箱求值接口底层方法"""
    norm_p = normalize_customer_profile(test_profile)
    matched, evidences = evaluate_condition_node(condition_ast, norm_p)
    return {
        "matched": matched,
        "hit_elements_text": "，".join(ev["display_text"] for ev in evidences) if evidences else "-",
        "hit_evidences": evidences,
        "referenced_fields": extract_referenced_fields(condition_ast),
        "normalized_profile": norm_p.model_dump(),
    }


def _to_hit_detail(
    rule: LoadedRule,
    evidences: list[dict[str, Any]],
    *,
    is_group_winner: bool,
    overridden_by: str | None = None,
) -> dict[str, Any]:
    return {
        "rule_code": rule.rule_code,
        "legacy_rule_id": rule.legacy_rule_id,
        "excel_row": rule.excel_row,
        "rule_name": rule.rule_name,
        "rule_type": rule.rule_type,
        "risk_group": rule.risk_group,
        "priority": rule.priority,
        "conclusion": rule.conclusion,
        "extra_rate": rule.extra_rate,
        "exclusion_part": rule.exclusion_part,
        "defer_months": rule.defer_months,
        "rule_description": rule.description or rule.rule_name,
        "hit_elements_text": "，".join(ev["display_text"] for ev in evidences) if evidences else "-",
        "hit_evidences": evidences,
        "is_group_winner": is_group_winner,
        "overridden_by_rule_code": overridden_by,
        "has_param_warning": check_has_param_warning(
            rule.conclusion, rule.extra_rate, rule.exclusion_part, rule.defer_months
        ),
    }


def conclusion_to_traffic_light(conclusion: str) -> str:
    if conclusion == "标准体承保":
        return "GREEN"
    if conclusion in {"加费承保", "除外责任", "加费承保+除外责任"}:
        return "YELLOW"
    return "RED"


def evaluate_product_rules(
    rules: list[LoadedRule],
    profile: CustomerProfile | dict[str, Any],
) -> dict[str, Any]:
    """执行两段式无冲突核保裁决：
    Stage 1: 投保规则前置拦截（年龄/高危职业等，一旦命中拒保立即短路终止）
    Stage 2: 核保规则组内优先级覆盖（数字越小优先级越高）+ 跨风险维度从严与加费/除外叠加合并
    Step 3 : 未覆盖阳性异常识别 + 自动转人工复核判定
    """
    norm_p = normalize_customer_profile(profile)

    eligibility_rules = [r for r in rules if r.rule_type == "投保规则"]
    underwriting_rules = [r for r in rules if r.rule_type == "核保规则"]

    # 当前险种核保规则库已覆盖的标准疾病集合
    covered_diseases: set[str] = set()
    for r in underwriting_rules:
        for d in extract_referenced_diseases(r.condition_ast):
            covered_diseases.add(d)

    uncovered_findings = [
        d for d in (norm_p.diseases or []) if canonicalize_disease(d) not in covered_diseases
    ]
    escalating_uncovered = [
        d for d in uncovered_findings if canonicalize_disease(d) not in BENIGN_NON_ESCALATION_FINDINGS
    ]

    # ------------------------------------------------------------------
    # 第一阶段：投保规则前置校验
    # ------------------------------------------------------------------
    matched_stage1: list[tuple[LoadedRule, list[dict[str, Any]]]] = []
    for r in eligibility_rules:
        ok, evs = evaluate_condition_node(r.condition_ast, norm_p)
        if ok and r.conclusion != "标准体承保":
            matched_stage1.append((r, evs))

    if matched_stage1:
        matched_stage1.sort(key=lambda pair: (pair[0].priority, pair[0].id))
        hit_details = [
            _to_hit_detail(r, evs, is_group_winner=True) for r, evs in matched_stage1
        ]
        hit_codes = [d["rule_code"] for d in hit_details]
        reasons = [
            f"第一阶段投保规则前置拦截：命中 {hit_details[0]['rule_code']}（{hit_details[0]['rule_name']}），直接拒保。"
        ]
        return {
            "normalized_profile": norm_p,
            "elements_display_text": format_elements_display_text(norm_p),
            "decision_stage": "STAGE_1_ELIGIBILITY",
            "conclusion": "拒保",
            "extra_rate": None,
            "extra_fee_display": "-",
            "exclusion_part": "-",
            "defer_months": None,
            "defer_display": "-",
            "hit_rules": hit_details,
            "overridden_rules": [],
            "hit_rule_codes_str": ", ".join(hit_codes),
            "uncovered_findings": uncovered_findings,
            "need_manual_review": True,
            "manual_review_reasons": reasons,
            "risk_highlights": _build_risk_highlights(norm_p, "拒保", hit_details, escalating_uncovered),
        }

    # ------------------------------------------------------------------
    # 第二阶段：核保规则两层无冲突裁决
    # ------------------------------------------------------------------
    grouped_matches: dict[str, list[tuple[LoadedRule, list[dict[str, Any]]]]] = {}
    for r in underwriting_rules:
        ok, evs = evaluate_condition_node(r.condition_ast, norm_p)
        if ok:
            grouped_matches.setdefault(r.risk_group, []).append((r, evs))

    winners: list[tuple[LoadedRule, list[dict[str, Any]]]] = []
    overridden_details: list[dict[str, Any]] = []

    # 第一层：同风险维度内按 priority 数字最小优胜（平局按结论从严序 -> id 升序）
    for _, candidates in grouped_matches.items():
        candidates.sort(
            key=lambda pair: (
                pair[0].priority,
                -CONCLUSION_STRICTNESS_RANK.get(pair[0].conclusion, 0),
                pair[0].id,
            )
        )
        win_rule, win_evs = candidates[0]
        winners.append((win_rule, win_evs))
        for ov_rule, ov_evs in candidates[1:]:
            overridden_details.append(
                _to_hit_detail(
                    ov_rule,
                    ov_evs,
                    is_group_winner=False,
                    overridden_by=win_rule.rule_code,
                )
            )

    # 第二层：跨风险维度从严与叠加合并
    winners.sort(
        key=lambda pair: (
            -CONCLUSION_STRICTNESS_RANK.get(pair[0].conclusion, 0),
            pair[0].priority,
            pair[0].id,
        )
    )
    hit_details = [_to_hit_detail(r, evs, is_group_winner=True) for r, evs in winners]
    hit_codes = [d["rule_code"] for d in hit_details]

    extra_rate: float | None = None
    exclusion_part = "-"
    defer_months: int | None = None

    if not hit_details:
        final_conclusion = "标准体承保"
    elif any(d["conclusion"] == "拒保" for d in hit_details):
        final_conclusion = "拒保"
    elif any(d["conclusion"] == "延期承保" for d in hit_details):
        final_conclusion = "延期承保"
        known_defers = [
            int(d["defer_months"])
            for d in hit_details
            if d["conclusion"] == "延期承保" and d["defer_months"] is not None
        ]
        defer_months = max(known_defers) if known_defers else None
    else:
        rate_rules = [d for d in hit_details if d["conclusion"] == "加费承保"]
        excl_rules = [d for d in hit_details if d["conclusion"] == "除外责任"]
        if rate_rules and excl_rules:
            final_conclusion = "加费承保+除外责任"
        elif rate_rules:
            final_conclusion = "加费承保"
        elif excl_rules:
            final_conclusion = "除外责任"
        else:
            final_conclusion = "标准体承保"

        known_rates = [float(d["extra_rate"]) for d in rate_rules if d["extra_rate"] is not None]
        if known_rates:
            extra_rate = round(sum(known_rates), 2)

        excl_parts: list[str] = []
        for d in excl_rules:
            ep = (d["exclusion_part"] or "").strip()
            if ep and ep not in excl_parts:
                excl_parts.append(ep)
        exclusion_part = "；".join(excl_parts) if excl_parts else "-"

    # 格式化报告展示字段
    if extra_rate is not None:
        rate_str = f"{int(extra_rate)}" if float(extra_rate).is_integer() else f"{extra_rate}"
        extra_fee_display = f"加费比例: {rate_str}%"
    else:
        extra_fee_display = "-"

    defer_display = f"{defer_months}个月" if defer_months is not None else "-"

    # ------------------------------------------------------------------
    # 第三步：自动转人工复核判定（高风险拒保延期 / 命中规则缺参数 / 存在未覆盖非良性异常）
    # ------------------------------------------------------------------
    manual_reasons: list[str] = []
    if final_conclusion in {"拒保", "延期承保"}:
        manual_reasons.append(f"核保结论属于高风险审慎决策（{final_conclusion}），需人工核保师复核确认。")

    param_warn_rules = [d["rule_code"] for d in hit_details if d.get("has_param_warning")]
    if param_warn_rules:
        manual_reasons.append(
            f"命中规则 {', '.join(param_warn_rules)} 在原始规则库中缺失具体比例/延期月数或除外明细，需人工核保师补录定夺。"
        )

    if escalating_uncovered:
        manual_reasons.append(
            f"客户存在当前险种规则库未直接覆盖的疾病/体检阳性异常：{'、'.join(escalating_uncovered)}，需人工核保师结合专科资料综合评估。"
        )

    return {
        "normalized_profile": norm_p,
        "elements_display_text": format_elements_display_text(norm_p),
        "decision_stage": "STAGE_2_UNDERWRITING",
        "conclusion": final_conclusion,
        "extra_rate": extra_rate,
        "extra_fee_display": extra_fee_display,
        "exclusion_part": exclusion_part,
        "defer_months": defer_months,
        "defer_display": defer_display,
        "hit_rules": hit_details,
        "overridden_rules": overridden_details,
        "hit_rule_codes_str": ", ".join(hit_codes) if hit_codes else "-",
        "uncovered_findings": uncovered_findings,
        "need_manual_review": len(manual_reasons) > 0,
        "manual_review_reasons": manual_reasons,
        "risk_highlights": _build_risk_highlights(norm_p, final_conclusion, hit_details, escalating_uncovered),
    }


def _build_risk_highlights(
    norm_p: CustomerProfile,
    final_conclusion: str,
    hit_details: list[dict[str, Any]],
    escalating_uncovered: list[str],
) -> list[dict[str, str]]:
    highlights: list[dict[str, str]] = []
    for d in hit_details:
        lvl = "RED" if d["conclusion"] in {"拒保", "延期承保"} else "YELLOW"
        highlights.append(
            {
                "label": f"{d['rule_code']} · {d['rule_name']}",
                "level": lvl,
                "detail": f"命中要素 [{d['hit_elements_text']}] → {d['conclusion']}（{d['rule_description']}）",
            }
        )
    if escalating_uncovered:
        highlights.append(
            {
                "label": f"未覆盖异常项：{'、'.join(escalating_uncovered)}",
                "level": "YELLOW" if final_conclusion == "标准体承保" else "RED",
                "detail": "当前产品规则库无直接自动化条目，已标记建议人工核保师结合复查资料审核。",
            }
        )
    if not highlights:
        highlights.append(
            {
                "label": "各项投保与健康指标均在承保标准内",
                "level": "GREEN",
                "detail": "未触发任何拒保、延期、加费或除外规则，符合标准体承保条件。",
            }
        )
    return highlights


def evaluate_four_category_matrix(
    conn: sqlite3.Connection,
    profile: CustomerProfile | dict[str, Any],
    product_codes: list[str] | None = None,
) -> tuple[CustomerProfile, list[dict[str, Any]]]:
    """[创新①] 同病多险种批量横向评估：一次输入客户档案，并发跑完四大险种代表产品"""
    norm_p = normalize_customer_profile(profile)
    codes = product_codes or FOUR_REPRESENTATIVE_PRODUCTS
    matrix: list[dict[str, Any]] = []

    for code in codes:
        p_row = conn.execute(
            "SELECT product_code, product_name, product_category FROM products WHERE product_code = ?",
            (code,),
        ).fetchone()
        if not p_row:
            continue
        rules = load_effective_rules_for_product(conn, product_code=code)
        res = evaluate_product_rules(rules, norm_p)
        conc = res["conclusion"]

        tip_parts: list[str] = []
        if res["decision_stage"] == "STAGE_1_ELIGIBILITY":
            tip_parts.append(f"投保前置拦截（{res['hit_rules'][0]['rule_name']}）")
        else:
            if res["extra_rate"] is not None:
                r_txt = int(res["extra_rate"]) if float(res["extra_rate"]).is_integer() else res["extra_rate"]
                tip_parts.append(f"加费{r_txt}%")
            if res["exclusion_part"] != "-":
                tip_parts.append(f"除外: {res['exclusion_part']}")
            if res["defer_months"] is not None:
                tip_parts.append(f"延期{res['defer_months']}个月")
            if not tip_parts:
                tip_parts.append(conc)
            if res["need_manual_review"] and conc == "标准体承保":
                tip_parts.append("建议人工复核未覆盖异常")

        matrix.append(
            {
                "product_code": str(p_row["product_code"]),
                "product_name": str(p_row["product_name"]),
                "product_category": str(p_row["product_category"]),
                "decision_stage": res["decision_stage"],
                "conclusion": conc,
                "traffic_light": conclusion_to_traffic_light(conc),
                "extra_rate": res["extra_rate"],
                "exclusion_part": res["exclusion_part"],
                "defer_months": res["defer_months"],
                "hit_rule_codes": [h["rule_code"] for h in res["hit_rules"]],
                "need_manual_review": res["need_manual_review"],
                "summary_tip": " + ".join(tip_parts),
            }
        )

    return norm_p, matrix


def simulate_what_if_on_cases(
    conn: sqlite3.Connection,
    draft_rule: LoadedRule,
) -> dict[str, Any]:
    """[创新③] 规则变更“影响面回测沙箱（What-If）”：保存修改前重跑全部历史案件快照"""
    case_rows = conn.execute(
        """
        SELECT id, customer_name_masked, product_code, product_name, product_category,
               elements_display_text, customer_profile_json, initial_conclusion, final_conclusion, hit_rule_codes_str
        FROM underwriting_cases
        ORDER BY id DESC
        """
    ).fetchall()

    # 按 product_code 缓存注入了 draft_rule 的新规则集，保证百/千笔历史案件毫秒级回测
    rules_cache: dict[str, list[LoadedRule]] = {}
    affected_cases: list[dict[str, Any]] = []
    transitions: dict[tuple[str, str], int] = {}

    for c in case_rows:
        p_code = str(c["product_code"])
        if p_code not in rules_cache:
            rules_cache[p_code] = load_effective_rules_for_product(
                conn,
                product_code=p_code,
                product_category=str(c["product_category"]),
                rule_override_draft=draft_rule,
            )

        prof_dict = json.loads(c["customer_profile_json"])
        sim_res = evaluate_product_rules(rules_cache[p_code], prof_dict)

        before_conc = str(c["initial_conclusion"])
        after_conc = str(sim_res["conclusion"])
        before_hits = str(c["hit_rule_codes_str"])
        after_hits = str(sim_res["hit_rule_codes_str"])

        if before_conc != after_conc or before_hits != after_hits:
            transitions[(before_conc, after_conc)] = transitions.get((before_conc, after_conc), 0) + 1
            affected_cases.append(
                {
                    "case_id": int(c["id"]),
                    "customer_name_masked": str(c["customer_name_masked"]),
                    "product_name": str(c["product_name"]),
                    "elements_display_text": str(c["elements_display_text"]),
                    "before_conclusion": before_conc,
                    "after_conclusion": after_conc,
                    "before_hit_rules": before_hits,
                    "after_hit_rules": after_hits,
                }
            )

    transition_list = [
        {"from_conclusion": k[0], "to_conclusion": k[1], "count": cnt}
        for k, cnt in sorted(transitions.items(), key=lambda x: -x[1])
    ]

    if not affected_cases:
        summary_text = f"已扫描全部 {len(case_rows)} 笔历史核保案件，本次规则修改未改变任何历史案件结论。"
    else:
        trans_desc = "；".join(
            f"{t['count']} 笔由「{t['from_conclusion']}」变为「{t['to_conclusion']}」"
            for t in transition_list
        )
        summary_text = f"本次修改共影响 {len(affected_cases)} / {len(case_rows)} 笔历史案件：{trans_desc}。"

    return {
        "rule_code": draft_rule.rule_code,
        "total_scanned_cases": len(case_rows),
        "affected_cases_count": len(affected_cases),
        "summary_text": summary_text,
        "transition_counts": transition_list,
        "affected_cases": affected_cases,
    }
