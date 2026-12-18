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


def test_knowledge_anti_404_verified_kb_and_msd_search_fallback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.knowledge.service as ks

    # 1. 模拟仅克隆 Git 仓库（无外部成员E目录），验证仓库内置 medical_knowledge.json 完整包含 35 病种与 60 条权威 URL
    monkeypatch.setattr(ks, "_CANDIDATE_KB_PATHS", (ks._LOCAL_KB,))
    kb = ks.load_knowledge_base()
    assert isinstance(kb["diseases"], list)
    assert len(kb["diseases"]) == 35
    verified_urls = {
        s["url"]
        for item in kb["diseases"]
        for s in item.get("authoritative_sources", [])
    }
    assert len(verified_urls) == 60

    # 2. 验证体检报告 5 项异常及高频临床别名均 100% 命中知识库已校验 URL（0 编造）
    alias_queries = [
        "轻至中度脂肪肝",
        "胰腺回声增强",
        "窦性心律伴QRS时限增宽",
        "屈光不正",
        "体重指数增高",
        "TI-RADS 3类甲状腺结节",
        "支扩",
        "小三阳",
        "高血脂",
        "脑中风",
    ]
    res = client.post("/api/v1/knowledge/enrich", json={"diseases": alias_queries})
    assert res.status_code == 200
    cards = res.json()["disease_cards"]
    assert len(cards) == len(alias_queries)
    for card in cards:
        assert card["disease_id"] is not None
        assert len(card["authoritative_sources"]) >= 1
        for src in card["authoritative_sources"]:
            assert src["url"] in verified_urls

    # 3. 模拟大模型在冷门病兜底时“编造”了不存在的 404 文章路径，验证后端强制覆写为默沙东官方 SearchResults 直达链接
    def fake_hallucinating_llm(system_prompt: str, user_prompt: str):
        if "知识库未命中" in user_prompt:
            return {
                "overall_jargon_translation": "冷门病通俗解释",
                "reversible_actions": ["定期专科随访复查"],
                "disease_cards": [
                    {
                        "disease_id": None,
                        "disease_name": "肝囊肿",
                        "plain_explanation": "肝脏良性囊性病变。",
                        "underwriting_focus": "囊肿大小与数量。",
                        "jargon_translation": "多数单纯性小囊肿风险可控。",
                        "reversible_advice": None,
                        "required_materials": {
                            "outpatient_records": [],
                            "inpatient_records": [],
                            "blood_and_lab": ["肝功能"],
                            "imaging": ["肝脏彩超"],
                            "pathology": [],
                        },
                        "missing_material_impact": "缺彩超无法确认大小。",
                        "authoritative_sources": [
                            {
                                "source_name": "默沙东诊疗手册大众版",
                                "article_title": "编造的不存在路径",
                                "url": "https://www.msdmanuals.cn/home/fake-404-hallucinated-path/liver-cyst",
                                "last_updated": "2026-01-01",
                            }
                        ],
                    }
                ],
            }
        return None

    monkeypatch.setattr(ks, "_call_llm_json", fake_hallucinating_llm)
    cold_res = client.post(
        "/api/v1/knowledge/enrich",
        json={"diseases": ["肝囊肿", "特发性肺间质纤维化"]},
    )
    assert cold_res.status_code == 200
    cold_cards = cold_res.json()["disease_cards"]
    assert len(cold_cards) == 2
    # “肝囊肿”绝不能误命中“肾囊肿”，且编造的 404 URL 必须被强制替换为 SearchResults?query=
    assert cold_cards[0]["disease_id"] is None
    assert cold_cards[0]["disease_name"] == "肝囊肿"
    assert (
        cold_cards[0]["authoritative_sources"][0]["url"]
        == "https://www.msdmanuals.cn/home/SearchResults?query=%E8%82%9D%E5%9B%8A%E8%82%BF"
    )
    assert (
        cold_cards[1]["authoritative_sources"][0]["url"]
        == "https://www.msdmanuals.cn/home/SearchResults?query=%E7%89%B9%E5%8F%91%E6%80%A7%E8%82%BA%E9%97%B4%E8%B4%A8%E7%BA%A4%E7%BB%B4%E5%8C%96"
    )

