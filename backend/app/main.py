"""瑞泰人寿·智能对话预核保系统 — FastAPI 统一后端入口（M0 工程底座冻结版）"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import CORS_ORIGINS, SAMPLES_DIR
from app.db.session import db_session, init_database

# 成员 A 负责的业务模块路由 (M1)
from app.products.router import router as products_router
from app.rules.router import router as rules_router
from app.engine.router import router as engine_router
from app.cases.router import router as cases_router
from app.audit.router import router as audit_router
from app.stats.router import router as stats_router
from app.cards.router import router as cards_router

# 成员 B 负责的 AI 与报告渲染模块路由桩 (M2 + M3)
from app.ai.router import router as ai_router
from app.ocr.router import router as ocr_router
from app.knowledge.router import router as knowledge_router
from app.reports.router import router as reports_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_database()
    yield


app = FastAPI(
    title="瑞泰人寿·智能对话预核保系统 API",
    version="1.0.0-m0",
    description="M0 契约底座：统一挂载成员 A（M1 规则引擎与业务服务）与成员 B（M2 AI多模态与M3报告渲染）全模块路由。",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS if CORS_ORIGINS != ["*"] else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/health", tags=["System"], summary="服务健康检查与数据库状态探测")
def get_health() -> dict[str, Any]:
    with db_session() as conn:
        rules_count = conn.execute("SELECT COUNT(*) FROM rules").fetchone()[0]
        products_count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    return {
        "status": "ok",
        "version": "1.0.0-m0",
        "rules_count": rules_count,
        "products_count": products_count,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


@app.get(
    "/api/v1/meta/fields",
    tags=["System"],
    summary="获取无代码规则编辑器标准字段字典与算子清单（M0 冻结元数据）",
)
def get_rule_field_dictionary() -> dict[str, Any]:
    sample_file = SAMPLES_DIR / "01_customer_profile_and_field_dict.json"
    raw = json.loads(sample_file.read_text(encoding="utf-8"))
    return {
        "fields": raw["standard_rule_fields_dictionary"],
        "operators": [
            {"op": "has", "label_cn": "患有", "symbol": "∈"},
            {"op": "not_has", "label_cn": "未患有", "symbol": "∉"},
            {"op": "eq", "label_cn": "等于", "symbol": "="},
            {"op": "neq", "label_cn": "不等于", "symbol": "≠"},
            {"op": "gte", "label_cn": "大于等于", "symbol": "≥"},
            {"op": "lte", "label_cn": "小于等于", "symbol": "≤"},
            {"op": "gt", "label_cn": "大于", "symbol": ">"},
            {"op": "lt", "label_cn": "小于", "symbol": "<"},
        ],
        "common_diseases": [
            "高血压",
            "甲状腺结节",
            "糖尿病",
            "高血脂",
            "脂肪肝",
            "乙肝",
            "哮喘",
            "支气管扩张",
            "肠息肉",
            "肾囊肿",
            "肾积水",
            "窦性心动过速",
            "不完全左束支传导阻滞",
            "过敏性紫癜",
            "白血病",
        ],
    }


# 统一注册 A / B 物理隔离路由
app.include_router(products_router)
app.include_router(rules_router)
app.include_router(engine_router)
app.include_router(cases_router)
app.include_router(audit_router)
app.include_router(stats_router)
app.include_router(cards_router)

app.include_router(ai_router)
app.include_router(ocr_router)
app.include_router(knowledge_router)
app.include_router(reports_router)
