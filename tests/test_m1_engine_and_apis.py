"""M1 核心规则引擎、28 组黄金测试集双基线验证与全套后端 API 端到端实跑测试套件（成员 A）"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

CATEGORY_TO_PRODUCT_CODE = {
    "寿险": "LIFE-004",
    "健康险": "HEALTH-001",
    "重疾险": "CI-001",
    "意外险": "ACC-001",
}


def rule_id_to_uw_code(rid: str) -> str:
    if rid.startswith("RULE-"):
        return "UW-CC-" + rid[len("RULE-") :]
    return rid


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "m1_test.db"
    import app.core.config as cfg
    import app.db.session as sess

    os.environ["SQLITE_DB_PATH"] = str(db_path)
    cfg.SQLITE_DB_PATH = db_path
    sess.SQLITE_DB_PATH = db_path

    from app.main import app

    with TestClient(app) as tc:
        yield tc


def test_683_rules_seeded_and_meta_fields_unified(client: TestClient) -> None:
    # 1. 健康检查与 683 条全量原样入库核验
    h = client.get("/api/v1/health")
    assert h.status_code == 200
    h_data = h.json()
    assert h_data["status"] == "ok"
    assert h_data["rules_count"] == 683
    assert h_data["products_count"] == 5

    # 验证原始笔误规则 UW-CC-023 原样保留
    r23 = client.get("/api/v1/rules/UW-CC-023")
    assert r23.status_code == 200
    r23_data = r23.json()
    assert r23_data["rule_code"] == "UW-CC-023"
    assert r23_data["legacy_rule_id"] == "RULE-023"
    assert r23_data["condition_raw"] == "年龄大于等于0 且 年龄小于等于65"
    assert r23_data["conclusion"] == "拒保"

    # 2. /api/v1/meta/fields 中英文枚举属性对齐核验
    meta = client.get("/api/v1/meta/fields")
    assert meta.status_code == 200
    m_data = meta.json()
    assert len(m_data["fields"]) == 25
    assert len(m_data["operators"]) == 8
    assert len(m_data["common_diseases"]) >= 250

    fields_by_key = {f["field_key"]: f for f in m_data["fields"]}
    hbv_meta = fields_by_key["hbv_status"]
    assert hbv_meta["enum_values"] == ["small_three_positive", "big_three_positive"]
    assert hbv_meta["enum_options"] == [
        {"label": "乙肝小三阳", "value": "small_three_positive"},
        {"label": "乙肝大三阳", "value": "big_three_positive"},
    ]
    hobby_meta = fields_by_key["hobby"]
    assert hobby_meta["enum_options"][0] == {"label": "极限运动", "value": "extreme_sport"}


def test_all_28_golden_test_cases_and_what_if_workflow(client: TestClient) -> None:
    from app.core.config import MEMBER_E_PACK_DIR

    golden_path = MEMBER_E_PACK_DIR / "golden_test_cases.json"
    if not golden_path.exists():
        pytest.skip(f"未找到成员E黄金测试集文件: {golden_path}")

    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    cases = golden["test_cases"]
    assert len(cases) == 28

    # =========================================================================
    # Phase A: 在未修改的原样 683 条规则库下验证全部 28 个用例的原样预期
    # =========================================================================
    for tc in cases:
        cid = tc["case_id"]
        prod_code = CATEGORY_TO_PRODUCT_CODE[tc["product"]]

        if tc["rule_baseline"] == "original":
            exp_stage = "STAGE_1_ELIGIBILITY" if tc["expected_stage"] == "前置拦截" else "STAGE_2_UNDERWRITING"
            exp_conc = tc["expected_conclusion"]
            exp_rules = (
                []
                if tc["expected_hit_rules"] == ["NONE"]
                else [rule_id_to_uw_code(x) for x in tc["expected_hit_rules"]]
            )
        else:
            # TC-009, TC-017, TC-018 在原样规则库下均带有 original_rule_expected (被 UW-CC-023 前置拦截)
            orig = tc["original_rule_expected"]
            exp_stage = "STAGE_1_ELIGIBILITY" if orig["expected_stage"] == "前置拦截" else "STAGE_2_UNDERWRITING"
            exp_conc = orig["expected_conclusion"]
            exp_rules = [rule_id_to_uw_code(x) for x in orig["expected_hit_rules"]]

        resp = client.post(
            "/api/v1/underwriting/evaluate",
            json={
                "product_code": prod_code,
                "customer_profile": tc["customer_input"],
                "dialogue_summary": tc["dialogue_or_report"],
                "persist_case": True,
                "include_multi_product_matrix": (tc["category"] == "真实体检报告同病多险种对比"),
            },
        )
        assert resp.status_code == 200, f"{cid} 请求失败: {resp.text}"
        snap = resp.json()

        assert snap["decision_stage"] == exp_stage, f"{cid} 阶段不符: {snap['decision_stage']} != {exp_stage}"
        assert snap["conclusion"] == exp_conc, f"{cid} 结论不符: {snap['conclusion']} != {exp_conc}"

        actual_hit_codes = [h["rule_code"] for h in snap["hit_rules"]]
        assert set(actual_hit_codes) == set(exp_rules), f"{cid} 命中规则集合不符: {actual_hit_codes} != {exp_rules}"

        # 核验组内优先级覆盖被遮蔽/覆盖的候选规则留痕（TC-019, TC-020, TC-021）
        if "intra_group_meta" in tc and tc["rule_baseline"] == "original":
            exp_overridden = {rule_id_to_uw_code(x) for x in tc["intra_group_meta"]["overridden_rules"]}
            actual_overridden = {h["rule_code"] for h in snap["overridden_rules"]}
            assert actual_overridden == exp_overridden, f"{cid} 组内被覆盖规则留痕不符: {actual_overridden} != {exp_overridden}"

    # =========================================================================
    # Phase B: 创新③ 规则修改前 What-If 影响面回测沙箱（评估修正 UW-CC-023 为 年龄>=66）
    # =========================================================================
    fix_payload = {
        "rule_name": "意外险年龄超限拒保规则",
        "product_category": "意外险",
        "rule_type": "投保规则",
        "priority": 1,
        "condition_ast": {
            "type": "group",
            "logic": "AND",
            "children": [{"type": "atom", "field": "age", "op": "gte", "value": 66, "unit": "周岁"}],
        },
        "conclusion": "拒保",
        "description": "投保年龄大于65周岁，不符合投保要求",
        "is_published": True,
        "operator_name": "张规则设置员",
        "change_reason": "修正意外险0-65岁年龄区间写反的原始笔误",
    }

    what_if_resp = client.post("/api/v1/rules/UW-CC-023/what-if", json=fix_payload)
    assert what_if_resp.status_code == 200
    wi = what_if_resp.json()
    assert wi["total_scanned_cases"] == 28
    # TC-005, TC-009, TC-017, TC-018, TC-028 共 5 笔意外险历史案件均受影响！
    assert wi["affected_cases_count"] == 5

    # 确认沙箱未污染数据库原规则
    still_orig = client.get("/api/v1/rules/UW-CC-023").json()
    assert still_orig["condition_raw"] == "年龄大于等于0 且 年龄小于等于65"

    # =========================================================================
    # Phase C: 正式无代码修改 UW-CC-023 并验证修正后基线（TC-005, TC-009, TC-017, TC-018, TC-028）
    # =========================================================================
    upd_resp = client.put("/api/v1/rules/UW-CC-023", json=fix_payload)
    assert upd_resp.status_code == 200
    assert upd_resp.json()["condition_raw"] == "年龄大于等于66"

    for tc in cases:
        if tc["rule_baseline"] == "rule023_fixed":
            exp_conc = tc["expected_conclusion"]
            exp_rules = (
                []
                if tc["expected_hit_rules"] == ["NONE"]
                else [rule_id_to_uw_code(x) for x in tc["expected_hit_rules"]]
            )
        elif "post_fix_expected" in tc:
            pf = tc["post_fix_expected"]
            exp_conc = pf["expected_conclusion"]
            exp_rules = [rule_id_to_uw_code(x) for x in pf["expected_hit_rules"]]
        else:
            continue

        resp = client.post(
            "/api/v1/underwriting/evaluate",
            json={
                "product_code": "ACC-001",
                "customer_profile": tc["customer_input"],
                "persist_case": False,
                "include_multi_product_matrix": False,
            },
        )
        assert resp.status_code == 200
        snap = resp.json()
        assert snap["decision_stage"] == "STAGE_2_UNDERWRITING"
        assert snap["conclusion"] == exp_conc
        assert [h["rule_code"] for h in snap["hit_rules"]] == exp_rules


def test_nested_ast_crud_excel_roundtrip_preview_review_and_dashboard(client: TestClient) -> None:
    # 1. 新建 3 层嵌套 AST 规则 (UW-CC-684) + 条件自测沙箱
    nested_ast = {
        "type": "group",
        "logic": "AND",
        "children": [
            {"type": "atom", "field": "diseases", "op": "has", "value": "高血压"},
            {"type": "atom", "field": "on_medication", "op": "eq", "value": False},
            {
                "type": "group",
                "logic": "OR",
                "children": [
                    {
                        "type": "group",
                        "logic": "AND",
                        "children": [
                            {"type": "atom", "field": "systolic_bp", "op": "gte", "value": 140},
                            {"type": "atom", "field": "systolic_bp", "op": "lte", "value": 159},
                        ],
                    },
                    {
                        "type": "group",
                        "logic": "AND",
                        "children": [
                            {"type": "atom", "field": "diastolic_bp", "op": "gte", "value": 90},
                            {"type": "atom", "field": "diastolic_bp", "op": "lte", "value": 99},
                        ],
                    },
                ],
            },
        ],
    }

    st = client.post(
        "/api/v1/rules/self-test",
        json={
            "condition_ast": nested_ast,
            "test_profile": {
                "age": 36,
                "diseases": ["高血压"],
                "systolic_bp": 152,
                "diastolic_bp": 82,
                "on_medication": False,
            },
        },
    )
    assert st.status_code == 200
    assert st.json()["matched"] is True
    assert "收缩压=152" in st.json()["hit_elements_text"]

    cr = client.post(
        "/api/v1/rules",
        json={
            "rule_name": "单纯收缩或舒张1级高血压除外规则",
            "product_category": "健康险",
            "rule_type": "核保规则",
            "priority": 9,
            "condition_ast": nested_ast,
            "conclusion": "除外责任",
            "exclusion_part": "高血压及其并发症",
            "description": "三层嵌套AST规则测试",
        },
    )
    assert cr.status_code == 201
    created_rule = cr.json()
    assert created_rule["rule_code"] == "UW-CC-684"
    assert "(" in created_rule["condition_raw"]

    # 2. Excel 导出 -> 再导入往返测试（验证带括号嵌套条件可无损导出与解析）
    exp_xlsx = client.get("/api/v1/rules/export?product_category=意外险")
    assert exp_xlsx.status_code == 200
    imp_resp = client.post(
        "/api/v1/rules/import",
        files={
            "file": (
                "acc_rules.xlsx",
                exp_xlsx.content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"mode": "append", "operator_name": "测试核保员"},
    )
    assert imp_resp.status_code == 200
    assert imp_resp.json()["imported_count"] == 9

    # 3. 单产品规则解绑覆盖测试（解绑 HEALTH-001 的 UW-CC-007 BMI加费规则）
    ov_resp = client.put(
        "/api/v1/products/HEALTH-001/rule-overrides",
        json={"overrides": [{"rule_code": "UW-CC-007", "action": "EXCLUDE", "reason": "专项大体重宽松健康险实验"}]},
    )
    assert ov_resp.status_code == 200
    ev_after_exclude = client.post(
        "/api/v1/underwriting/evaluate",
        json={
            "product_code": "HEALTH-001",
            "customer_profile": {"age": 35, "occupation_class": 1, "height_cm": 180.5, "weight_kg": 94.5, "diseases": []},
            "persist_case": True,
        },
    )
    assert ev_after_exclude.status_code == 200
    # 身高180.5、体重94.5 自动派生 BMI=29.0，因 UW-CC-007 被单产品解绑，故变为标准体承保！
    assert ev_after_exclude.json()["conclusion"] == "标准体承保"

    # 恢复默认绑定
    client.put(
        "/api/v1/products/HEALTH-001/rule-overrides",
        json={"overrides": [{"rule_code": "UW-CC-007", "action": "DEFAULT"}]},
    )

    # 4. 电子名片存取测试
    card_put = client.put(
        "/api/v1/agent-cards/agent-demo-01",
        json={
            "agent_name": "王金牌顾问",
            "phone": "136-8888-9999",
            "license_no": "02002811000099992026",
            "organization": "瑞泰人寿·上海分公司",
            "title": "MDRT 资深规划师",
            "wechat_id": "wang_mdrt",
            "wechat_qr_url": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
        },
    )
    assert card_put.status_code == 200
    card_get = client.get("/api/v1/agent-cards/agent-demo-01")
    assert card_get.status_code == 200
    assert card_get.json()["agent_name"] == "王金牌顾问"

    # 5. 上传影像/《体检报告.pdf》原件只读预览接口 + 人工复核改判与审计时间轴
    from app.core.config import COURSE_REF_DIR
    from app.db.session import db_session

    pdf_path = COURSE_REF_DIR / "体检报告.pdf"
    with db_session() as conn:
        conn.execute(
            "INSERT INTO sessions (id, session_uuid, target_product_code) VALUES (901, 'uuid-901', 'HEALTH-001')"
        )
        if pdf_path.exists():
            conn.execute(
                """
                INSERT INTO uploaded_files (id, session_id, file_name, mime_type, file_size_bytes, storage_path, ocr_status)
                VALUES (501, 901, '体检报告.pdf', 'application/pdf', ?, ?, 'SUCCESS')
                """,
                (pdf_path.stat().st_size, str(pdf_path)),
            )

    if pdf_path.exists():
        f_resp = client.get("/api/v1/files/501")
        assert f_resp.status_code == 200
        assert f_resp.headers["content-type"].startswith("application/pdf")
        assert f_resp.content[:4] == b"%PDF"

    # 创建一笔关联会话 901 的真实体检报告案件并执行核保师人工改判
    case_resp = client.post(
        "/api/v1/underwriting/evaluate",
        json={
            "product_code": "HEALTH-001",
            "session_id": 901,
            "customer_profile": {
                "customer_name": "李某某",
                "customer_phone": "13810240001",
                "age": 35,
                "gender": "男性",
                "occupation_class": 1,
                "height_cm": 180.5,
                "weight_kg": 94.5,
                "systolic_bp": 133,
                "diastolic_bp": 81,
                "diseases": ["轻至中度脂肪肝", "胰腺回声增强", "QRS时限增宽", "屈光不正"],
            },
            "persist_case": True,
        },
    )
    assert case_resp.status_code == 200
    c_snap = case_resp.json()
    cid = c_snap["case_id"]
    assert c_snap["conclusion"] == "加费承保+除外责任"
    assert c_snap["need_manual_review"] is True
    assert c_snap["work_order_no"].startswith("WO-")
    if pdf_path.exists():
        assert c_snap["uploaded_files"][0]["preview_url"] == "/api/v1/files/501"

    # 待人工复核队列可见该笔案件
    pending = client.get("/api/v1/audit/pending-cases").json()
    assert any(item["case_id"] == cid for item in pending["items"])

    # 核保师审阅体检报告原件后执行人工改判
    rev_resp = client.post(
        f"/api/v1/audit/cases/{cid}/review",
        json={
            "action": "OVERRIDE",
            "reviewer_name": "陈首席核保师",
            "reason": "客户已补充腹部增强CT与心脏彩超排除胰腺及心肌器质性病变，且复查减重后BMI降至26.5，同意取消加费、仅保留脂肪肝除外责任。",
            "override_conclusion": "除外责任",
            "override_exclusion_part": "脂肪肝及其并发症",
        },
    )
    assert rev_resp.status_code == 200
    after_rev = rev_resp.json()
    assert after_rev["conclusion"] == "除外责任"
    assert after_rev["review_status"] == "OVERRIDDEN"
    assert len(after_rev["audit_timeline"]) == 2
    assert after_rev["audit_timeline"][1]["action"] == "MANUAL_OVERRIDE"

    # 6. 经营驾驶舱统计接口测试
    dash = client.get("/api/v1/stats/dashboard")
    assert dash.status_code == 200
    d_json = dash.json()
    assert d_json["kpis"]["total_cases"] >= 2
    assert len(d_json["category_funnel"]) == 4
