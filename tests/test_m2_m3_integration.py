"""M2 & M3 服务集成测试套件：多轮对话采集、疾病树追问、体检 PDF 转图解析、医学知识库回写与报告渲染（成员 A & B 联调）"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_path = tmp_path / "m2_m3_test.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    import app.cases.router as cases_router
    import app.core.config as cfg
    import app.db.session as sess
    import app.ocr.service as ocr_srv

    monkeypatch.setenv("SQLITE_DB_PATH", str(db_path))
    # 确保单元测试在离线确定性双轨兜底模式下稳定可复现
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setattr(cfg, "SQLITE_DB_PATH", db_path)
    monkeypatch.setattr(sess, "SQLITE_DB_PATH", db_path)
    monkeypatch.setattr(cfg, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(ocr_srv, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(cases_router, "UPLOAD_DIR", upload_dir)

    from app.main import app

    with TestClient(app) as tc:
        yield tc


def test_healthy_customer_multiturn_and_single_word_habit_isolation(client: TestClient) -> None:
    s_res = client.post(
        "/api/v1/ai/sessions",
        json={
            "entry_mode": "PRODUCT_FIRST",
            "target_product_code": "CI-001",
            "customer_name": "张三",
            "customer_phone": "13812345678",
        },
    )
    assert s_res.status_code == 201
    session = s_res.json()
    sid = session["session_id"]
    assert "diseases" in session["missing_elements"]

    # 依次简短作答；第 5 轮答“是”（仅吸烟为 True，饮酒保持 None 待下一轮回答“否”）
    turns = ["30", "男", "会计", "175cm 68kg", "是", "否", "无"]
    last_resp = {}
    for idx, content in enumerate(turns, start=1):
        r = client.post(f"/api/v1/ai/sessions/{sid}/messages", json={"content": content})
        assert r.status_code == 200
        last_resp = r.json()
        if idx == 5:
            assert last_resp["draft_profile"]["is_smoking"] is True
            assert last_resp["draft_profile"]["is_drinking"] is None

    assert last_resp["ready_to_confirm"] is True
    assert last_resp["completeness_score"] == 100.0
    assert last_resp["missing_elements"] == []
    p = last_resp["draft_profile"]
    assert p["age"] == 30
    assert p["gender"] == "男性"
    assert p["occupation_class"] == 1
    assert p["bmi"] == 22.2
    assert p["is_smoking"] is True
    assert p["is_drinking"] is False
    assert p["diseases"] == []


def test_disease_tree_knowledge_writeback_and_reports_closed_loop(client: TestClient) -> None:
    # 1. CHAT_FIRST 多轮对话 + 甲状腺结节分支追问
    s_res = client.post(
        "/api/v1/ai/sessions",
        json={
            "entry_mode": "CHAT_FIRST",
            "customer_name": "李四",
            "customer_phone": "13987654321",
        },
    )
    assert s_res.status_code == 201
    sid = s_res.json()["session_id"]

    script = [
        "我想咨询重疾险，35岁，女性，软件工程师，身高162cm体重55kg",
        "不吸烟，不饮酒，体检发现有甲状腺结节",
        "TI-RADS 3类，最大径8毫米",
        "无并发症，未服药",
    ]
    last = {}
    for msg in script:
        r = client.post(f"/api/v1/ai/sessions/{sid}/messages", json={"content": msg})
        assert r.status_code == 200
        last = r.json()

    assert last["recommended_product_code"] == "CI-001"
    p = last["draft_profile"]
    assert p["tirads_grade"] == 3
    assert p["nodule_max_diameter_mm"] == 8.0
    assert p["has_complication"] is False
    assert p["on_medication"] is False

    # 2. M1 确定性核保评估落库，验证 dialogue_summary 自动联动带入
    ev = client.post(
        "/api/v1/underwriting/evaluate",
        json={
            "session_id": sid,
            "product_code": "CI-001",
            "customer_profile": p,
        },
    )
    assert ev.status_code == 200
    ev_data = ev.json()
    case_id = ev_data["case_id"]
    assert ev_data["conclusion"] == "除外责任"
    assert "UW-CC-015" in ev_data["hit_rule_codes_str"]
    assert len(ev_data["dialogue_summary"]) >= 100

    # 3. M2 医学知识增强与案件快照持久化回写
    kr = client.post(
        "/api/v1/knowledge/enrich",
        json={
            "case_id": case_id,
            "diseases": ["甲状腺结节", "支气管扩张", "未收录冷门疾病测试"],
        },
    )
    assert kr.status_code == 200
    kb = kr.json()
    assert len(kb["disease_cards"]) == 3
    assert kb["disease_cards"][0]["disease_name"] == "甲状腺结节"
    assert kb["overall_jargon_translation"]
    assert len(kb["reversible_actions"]) >= 1

    case_snap = client.get(f"/api/v1/cases/{case_id}").json()
    assert case_snap["knowledge_enrichment"] is not None
    assert len(case_snap["knowledge_enrichment"]["disease_cards"]) == 3

    # 4. M3 标准报告与整合咨询文档 HTML 渲染核验
    std_html = client.get(f"/api/v1/reports/cases/{case_id}/standard.pdf?format=html")
    assert std_html.status_code == 200
    assert str(case_id) in std_html.text
    assert "李*" in std_html.text
    assert "甲状腺结节" in std_html.text

    int_html = client.post(
        "/api/v1/reports/render/integrated",
        json={"report": case_snap, "format": "html"},
    )
    assert int_html.status_code == 200
    assert "甲状腺结节" in int_html.text
    assert "本核保结论由智能核保系统自动生成" in int_html.text


def test_accident_elements_and_real_pdf_ocr_pipeline(client: TestClient) -> None:
    # 1. 意外险专属字段 + 同句职业与高危运动爱好并存不互相吞噬
    s_acc = client.post(
        "/api/v1/ai/sessions",
        json={"entry_mode": "PRODUCT_FIRST", "target_product_code": "ACC-001"},
    ).json()
    r_acc = client.post(
        f"/api/v1/ai/sessions/{s_acc['session_id']}/messages",
        json={
            "content": "28岁女性，文员，165cm 58kg，不吸烟不饮酒，怀孕20周，无妊娠并发症，平时喜欢潜水，既往伤残9级"
        },
    )
    assert r_acc.status_code == 200
    pa = r_acc.json()["draft_profile"]
    assert pa["occupation_class"] == 1
    assert pa["hobby"] == "extreme_sport"
    assert pa["is_pregnant"] is True
    assert pa["pregnancy_complication"] is False
    assert pa["disability_grade"] == 9

    # 2. 真实 PDF（优先使用课程《体检报告.pdf》）经 pypdfium2 + Pillow 逐页转图与原件流预览
    from app.core.config import COURSE_REF_DIR
    import pypdfium2 as pdfium

    real_pdf = COURSE_REF_DIR / "体检报告.pdf"
    if real_pdf.exists():
        pdf_bytes = real_pdf.read_bytes()
    else:
        doc = pdfium.PdfDocument.new()
        doc.new_page(595, 842)
        import io
        buf = io.BytesIO()
        doc.save(buf)
        pdf_bytes = buf.getvalue()

    ocr_res = client.post(
        "/api/v1/ocr/medical-report",
        files={"file": ("体检报告.pdf", pdf_bytes, "application/pdf")},
        data={"session_id": str(s_acc["session_id"])},
    )
    assert ocr_res.status_code == 200
    ocr_json = ocr_res.json()
    assert ocr_json["file_id"] >= 1
    assert ocr_json["preview_url"] == f"/api/v1/files/{ocr_json['file_id']}"

    preview_res = client.get(ocr_json["preview_url"])
    assert preview_res.status_code == 200
    assert preview_res.content[:4] == b"%PDF"
