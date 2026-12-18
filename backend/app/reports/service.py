"""统一 PDF 报告渲染引擎（成员B / M3 后端）。

- 输入：报告 JSON（客户档案 + 成员A核保结论 + 风险标注 + 知识解释等）
- 输出：HTML（预览）、PDF、PNG 高清长图
- 模板：本目录 templates/standard_report.html、integrated_doc.html、report.css
- 渲染：优先 Playwright + 本机 Chrome；未安装时回退 WeasyPrint（需 GTK 运行库）
"""
from __future__ import annotations

import io
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.cases.service import get_case_snapshot_by_id
from app.db.session import db_session

_TEMPLATE_DIR = Path(__file__).with_name("templates")
_OFFICIAL_TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "templates"
_TEMPLATE_DIRS = [
    str(path) for path in (_OFFICIAL_TEMPLATE_DIR, _TEMPLATE_DIR) if path.is_dir()
]
_ENV = Environment(
    loader=FileSystemLoader(_TEMPLATE_DIRS or [str(_TEMPLATE_DIR)]),
    autoescape=select_autoescape(["html", "xml"]),
)
DISCLAIMER = "本核保结论由智能核保系统自动生成，仅供参考。最终承保结论以保险公司正式核保意见为准。"


def _load_css_text() -> str:
    """回退模板（reports/templates）需内联 report.css；官方模板自带样式无需注入。"""
    css_path = _TEMPLATE_DIR / "report.css"
    try:
        return css_path.read_text(encoding="utf-8")
    except OSError:
        return ""

_ALIASES = {
    "final_conclusion": "conclusion",
    "risk_highlights_json": "risk_highlights",
    "multi_product_matrix_json": "multi_product_matrix",
    "knowledge_enrichment_json": "knowledge_enrichment",
    "manual_review_reasons_json": "manual_review_reasons",
    "uncovered_findings_json": "uncovered_findings",
}


def normalize_report(data: dict[str, Any]) -> dict[str, Any]:
    """把样例快照/扁平报告统一为模板上下文；不修改原对象。"""
    if not isinstance(data, dict):
        data = {}
    src = data.get("case_snapshot", data)
    out: dict[str, Any] = dict(src) if isinstance(src, dict) else {}
    for alias, target in _ALIASES.items():
        if alias in out and target not in out:
            out[target] = out[alias]
    for key in (
        "risk_highlights", "multi_product_matrix", "knowledge_enrichment",
        "manual_review_reasons", "uncovered_findings", "hit_rules", "disease_cards",
    ):
        value = out.get(key)
        if isinstance(value, str):
            try:
                out[key] = json.loads(value)
            except Exception:
                out[key] = [] if key != "knowledge_enrichment" else {}
    out.setdefault("disclaimer", DISCLAIMER)
    out["need_manual_review"] = bool(out.get("need_manual_review"))
    return out


def _risk_traffic(report: dict[str, Any]) -> str:
    for key in ("traffic_light", "risk_level"):
        if report.get(key) in ("RED", "YELLOW", "GREEN"):
            return report[key]
    for item in report.get("risk_highlights") or []:
        if isinstance(item, dict) and item.get("level") == "RED":
            return "RED"
    conclusion = str(report.get("conclusion") or "")
    if "拒保" in conclusion or "延期" in conclusion:
        return "RED"
    if "加费" in conclusion or "除外" in conclusion:
        return "YELLOW"
    return "GREEN" if conclusion else "GREEN"


def render_html(report: dict[str, Any], *, kind: str = "standard",
                options: dict[str, Any] | None = None,
                agent_card: dict[str, Any] | None = None) -> str:
    data = normalize_report(report)
    raw_opts = options if isinstance(options, dict) else (
        report.get("options") if isinstance(report, dict) and isinstance(report.get("options"), dict) else {}
    )
    effective_card = (
        agent_card
        or data.get("agent_card")
        or (report.get("agent_card_for_integrated_doc") if isinstance(report, dict) else None)
    )
    template_name = "integrated_doc.html" if kind == "integrated" else "standard_report.html"
    template = _ENV.get_template(template_name)
    template_path = Path(template.filename).resolve()
    uses_fallback_template = template_path.parent == _TEMPLATE_DIR.resolve()
    html = template.render(
        case=data,
        data=data,
        traffic=_risk_traffic(data),
        options={
            "include_conclusion": raw_opts.get("include_conclusion", True),
            "include_medical_science": raw_opts.get("include_medical_science", True),
            "include_material_checklist": raw_opts.get("include_material_checklist", True),
            "attach_agent_card": raw_opts.get("attach_agent_card", True),
        },
        agent_card=effective_card,
    )
    if uses_fallback_template:
        css_text = _load_css_text()
        if css_text:
            return html.replace("</head>", f"<style>{css_text}</style></head>")
    return html


def _chrome_path() -> str | None:
    configured = os.environ.get("CHROME_EXECUTABLE")
    if configured and Path(configured).exists():
        return configured
    for candidate in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "/usr/bin/chromium", "/usr/bin/google-chrome",
    ):
        if Path(candidate).exists():
            return candidate
    return None


def _playwright_pdf(html: str) -> bytes:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        executable = _chrome_path()
        launch_kwargs = {"headless": True}
        if executable:
            launch_kwargs["executable_path"] = executable
        browser = p.chromium.launch(**launch_kwargs)
        try:
            page = browser.new_page()
            page.set_content(html, wait_until="load")
            return page.pdf(format="A4", print_background=True, margin={
                "top": "14mm", "bottom": "16mm", "left": "12mm", "right": "12mm",
            })
        finally:
            browser.close()


def _playwright_png(html: str, scale: float) -> bytes:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        executable = _chrome_path()
        launch_kwargs = {"headless": True}
        if executable:
            launch_kwargs["executable_path"] = executable
        browser = p.chromium.launch(**launch_kwargs)
        try:
            page = browser.new_page(device_scale_factor=scale, viewport={"width": 1120, "height": 1600})
            page.set_content(html, wait_until="load")
            return page.screenshot(full_page=True, type="png")
        finally:
            browser.close()


def _weasy_pdf(html: str) -> bytes:
    from weasyprint import HTML

    return HTML(string=html, base_url=str(_TEMPLATE_DIR)).write_pdf()


def _weasy_png(pdf_bytes: bytes, scale: float) -> bytes:
    from PIL import Image
    from pypdfium2 import PdfDocument

    doc = PdfDocument(io.BytesIO(pdf_bytes))
    try:
        images = [page.render(scale=scale).to_pil().convert("RGB") for page in doc]
        if not images:
            raise RuntimeError("PDF 渲染无页面")
        width = max(img.width for img in images)
        canvas = Image.new("RGB", (width, sum(img.height for img in images)), "white")
        y = 0
        for img in images:
            canvas.paste(img, (0, y))
            y += img.height
        buffer = io.BytesIO()
        canvas.save(buffer, format="PNG", optimize=True)
        return buffer.getvalue()
    finally:
        doc.close()


def render_pdf(report: dict[str, Any], **kwargs: Any) -> bytes:
    html = render_html(report, **kwargs)
    try:
        return _playwright_pdf(html)
    except Exception:
        return _weasy_pdf(html)


def render_png(report: dict[str, Any], *, scale: float = 2.0, **kwargs: Any) -> bytes:
    """高清长图：Playwright full_page 截图；回退 WeasyPrint→pdfium 拼图。"""
    html = render_html(report, **kwargs)
    try:
        return _playwright_png(html, scale)
    except Exception:
        return _weasy_png(_weasy_pdf(html), scale)


def load_case_report(case_id: int) -> dict[str, Any]:
    """读取标准契约案件快照，供报告路由使用。"""
    with db_session() as conn:
        conn.row_factory = sqlite3.Row
        case = get_case_snapshot_by_id(conn, case_id)
        if case is None:
            raise LookupError(f"案件不存在: {case_id}")
        card_row = conn.execute("SELECT * FROM agent_cards WHERE is_default = 1 LIMIT 1").fetchone()
        case["agent_card"] = dict(card_row) if card_row else None
    return normalize_report(case)


def load_agent_card(card_key: str = "default") -> dict[str, Any] | None:
    with db_session() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM agent_cards WHERE card_key = ? LIMIT 1", (card_key,)).fetchone()
        if row is None and card_key != "default":
            row = conn.execute("SELECT * FROM agent_cards WHERE card_key = 'default' LIMIT 1").fetchone()
    return dict(row) if row else None
