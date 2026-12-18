"""全栈总装联调测试套件（M1 + M2 + M3 官方模板二进制 PDF/PNG + M4 移动端链路 + M5 管理后台闭环）"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# 1x1 合法透明 PNG Base64 DataURL（模拟移动端 Canvas 导出的代理人微信二维码）
SAMPLE_QR_DATA_URL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_path = tmp_path / "fullstack_e2e.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    import app.cases.router as cases_router
    import app.core.config as cfg
    import app.db.session as sess
    import app.ocr.service as ocr_srv

    monkeypatch.setenv("SQLITE_DB_PATH", str(db_path))
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setattr(cfg, "SQLITE_DB_PATH", db_path)
    monkeypatch.setattr(sess, "SQLITE_DB_PATH", db_path)
    monkeypatch.setattr(cfg, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(ocr_srv, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(cases_router, "UPLOAD_DIR", upload_dir)

    from app.main import app

    with TestClient(app) as tc:
        yield tc


def test_capacitor_and_web_cors_preflight(client: TestClient) -> None:
    """验证 Web 开发端口与 Capacitor Android (http/https/capacitor://localhost) 跨域白名单全部放行"""
    for origin in (
        "http://localhost:5173",
        "capacitor://localhost",
        "http://localhost",
        "https://localhost",
    ):
        res = client.options(
            "/api/v1/products?active_only=true",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
            },
        )
        assert res.status_code == 200
        assert res.headers.get("access-control-allow-origin") == origin


def test_m4_mobile_to_m3_binary_pdf_png_and_m5_admin_closed_loop(client: TestClient) -> None:
    """模拟 C 端移动端完整交互 -> 知识增强 -> M3 官方模板 PDF/长图二进制渲染 -> B 端人工复核与审计闭环"""
    device_id = "m4-e2e-device-001"

    # 1. C 端首页拉取上架产品列表
    prods_res = client.get("/api/v1/products?active_only=true")
    assert prods_res.status_code == 200
    prods = prods_res.json()["items"]
    assert len(prods) >= 5
    assert any(p["product_code"] == "CI-001" for p in prods)

    # 2. C 端创建多轮对话会话并采集复杂病情（含未收录冷门检查异常以触发转人工复核 + 权威检索链接兜底）
    s_res = client.post(
        "/api/v1/ai/sessions",
        json={
            "entry_mode": "PRODUCT_FIRST",
            "target_product_code": "CI-001",
            "client_device_id": device_id,
            "customer_name": "王芳",
            "customer_phone": "13987654321",
        },
    )
    assert s_res.status_code == 201
    sid = s_res.json()["session_id"]

    msg_res = client.post(
        f"/api/v1/ai/sessions/{sid}/messages",
        json={
            "content": "36岁女性，中学教师，身高163cm，体重56kg，不吸烟不饮酒，未服药，体检有TI-RADS 3类甲状腺结节（最大径6mm，无并发症）及轻度脂肪肝"
        },
    )
    assert msg_res.status_code == 200
    draft_profile = msg_res.json()["draft_profile"]
    draft_profile["diseases"] = ["甲状腺结节", "轻度脂肪肝", "肝囊肿"]

    # 3. C 端客户核对档案后提交确定性核保评估（附带多产品横向矩阵）
    eval_res = client.post(
        "/api/v1/underwriting/evaluate",
        json={
            "product_code": "CI-001",
            "session_id": sid,
            "client_device_id": device_id,
            "customer_profile": draft_profile,
            "dialogue_summary": "客户确认档案时更正：补充体检发现肝囊肿。",
            "persist_case": True,
            "include_multi_product_matrix": True,
        },
    )
    assert eval_res.status_code == 200
    case_data = eval_res.json()
    case_id = case_data["case_id"]
    assert case_data["conclusion"] == "除外责任"
    assert case_data["need_manual_review"] is True  # 肝囊肿未命中重疾险规则 -> 自动触发转人工复核工单
    assert case_data["work_order_no"].startswith("WO-")
    assert len(case_data["multi_product_matrix"]) == 4

    # 4. C 端联动调用医学知识增强回写案件快照
    enrich_res = client.post("/api/v1/knowledge/enrich", json={"case_id": case_id})
    assert enrich_res.status_code == 200
    enrich_json = enrich_res.json()
    cards_by_name = {c["disease_name"]: c for c in enrich_json["disease_cards"]}
    assert "甲状腺结节" in cards_by_name
    assert cards_by_name["甲状腺结节"]["authoritative_sources"][0]["url"].startswith(
        "https://www.msdmanuals.cn/"
    )
    assert "肝囊肿" in cards_by_name
    assert (
        cards_by_name["肝囊肿"]["authoritative_sources"][0]["url"]
        == "https://www.msdmanuals.cn/home/SearchResults?query=%E8%82%9D%E5%9B%8A%E8%82%BF"
    )

    # 5. C 端「我的 -> 历史记录」按设备 ID 查询案件列表
    hist_res = client.get(f"/api/v1/cases?client_device_id={device_id}")
    assert hist_res.status_code == 200
    assert hist_res.json()["total"] == 1
    assert hist_res.json()["items"][0]["case_id"] == case_id

    # 6. 验证未自定义名片时整合文档自动回退默认名片，随后保存代理人专属电子名片（含二维码 DataURL）
    unsaved_card_res = client.get(f"/api/v1/agent-cards/{device_id}")
    assert unsaved_card_res.status_code == 200
    assert unsaved_card_res.json()["agent_name"]  # 回退默认种子名片

    put_card_res = client.put(
        f"/api/v1/agent-cards/{device_id}",
        json={
            "agent_name": "陈瑞泰",
            "phone": "13800138888",
            "license_no": "0200311100008888",
            "organization": "瑞泰人寿北京分公司营业本部",
            "title": "高级健康险顾问",
            "wechat_id": "ruitai_chen88",
            "wechat_qr_url": SAMPLE_QR_DATA_URL,
            "slogan": "科学预核保 · 安心选保障",
        },
    )
    assert put_card_res.status_code == 200
    assert put_card_res.json()["agent_name"] == "陈瑞泰"

    # 7. 验证成员 C 官方模板 standard_report.html 与 integrated_doc.html 已被优先选用
    std_html_res = client.get(f"/api/v1/reports/cases/{case_id}/standard.pdf?format=html")
    assert std_html_res.status_code == 200
    assert "<h1>核保结论报告</h1>" in std_html_res.text
    assert '<h2 id="details">核保详情</h2>' in std_html_res.text
    assert '<h2 id="rules">核保规则详情</h2>' in std_html_res.text
    assert "王*" in std_html_res.text

    # 8. 真实二进制标准 PDF 渲染核验（Playwright + 本机 Chrome/Edge）
    std_pdf_res = client.get(f"/api/v1/reports/cases/{case_id}/standard.pdf")
    assert std_pdf_res.status_code == 200
    assert std_pdf_res.headers["content-type"].startswith("application/pdf")
    assert std_pdf_res.content[:4] == b"%PDF"
    assert len(std_pdf_res.content) > 8000
    pdf_doc = pdfium.PdfDocument(std_pdf_res.content)
    assert len(pdf_doc) >= 2  # 官方标准模板含 .supplement 分页，至少 2 页 A4
    pdf_doc.close()

    # 9. 真实二进制代理人整合咨询文档 PDF + PNG 高清长图导出核验
    int_pdf_res = client.post(
        f"/api/v1/reports/cases/{case_id}/integrated",
        json={
            "format": "pdf",
            "include_conclusion": True,
            "include_medical_science": True,
            "include_material_checklist": True,
            "attach_agent_card": True,
            "agent_card_key": device_id,
        },
    )
    assert int_pdf_res.status_code == 200
    assert int_pdf_res.content[:4] == b"%PDF"

    int_png_res = client.post(
        f"/api/v1/reports/cases/{case_id}/integrated",
        json={
            "format": "png",
            "include_conclusion": True,
            "include_medical_science": True,
            "include_material_checklist": True,
            "attach_agent_card": True,
            "agent_card_key": device_id,
        },
    )
    assert int_png_res.status_code == 200
    assert int_png_res.headers["content-type"].startswith("image/png")
    assert int_png_res.content[:8] == b"\x89PNG\r\n\x1a\n"
    img = Image.open(io.BytesIO(int_png_res.content))
    assert img.width >= 1000
    assert img.height >= 1200

    # 10. 契约样例 03_case_report_snapshot.json 直传渲染官方整合模板验证
    sample_03 = json.loads(
        (REPO_ROOT / "docs" / "contracts" / "samples" / "03_case_report_snapshot.json").read_text(
            encoding="utf-8"
        )
    )
    sample_html_res = client.post(
        "/api/v1/reports/render/integrated",
        json={"report": sample_03, "format": "html"},
    )
    assert sample_html_res.status_code == 200
    assert "预核保咨询摘要" in sample_html_res.text
    assert "销售人员电子名片" in sample_html_res.text

    # 11. B 端管理后台核保师人工复核确认 & 监管审计日志闭环验证
    rev_res = client.post(
        f"/api/v1/audit/cases/{case_id}/review",
        json={
            "action": "CONFIRM",
            "reason": "肝囊肿体积微小无临床风险，维持甲状腺责任除外初审结论。",
            "reviewer_name": "资深核保师·周审",
        },
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["review_status"] == "CONFIRMED"

    audit_res = client.get(f"/api/v1/audit/logs?entity_type=CASE&entity_id={case_id}")
    assert audit_res.status_code == 200
    actions = [item["action"] for item in audit_res.json()["items"]]
    assert "AUTO_EVALUATE" in actions
    assert "CONFIRM_INITIAL" in actions
