"""成员B M2 · 投保要素多轮对话状态机 HTTP 接口。

契约来源：docs/contracts/openapi.yaml 中 tags=AIChat 的三个路由：
- POST   /api/v1/ai/sessions
- GET    /api/v1/ai/sessions/{session_id}
- POST   /api/v1/ai/sessions/{session_id}/messages

本模块实现“投保要素多轮采集 + 13 种重点疾病树状追问 + 结构化客户档案输出”，
不实现 OCR、知识库与报告渲染，也不做核保结论判定。
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.ai.collector import (
    ELEMENTS,
    apply_disease_tree_answers,
    build_dialogue_summary,
    calculate_bmi,
    compute_completeness,
    disease_branch_questions,
    extract_profile_patch,
    make_turn_reply,
    map_occupation,
    next_questions,
    validate_patch,
)
from app.db.session import db_session
from app.schemas.common import CustomerProfile

router = APIRouter(prefix="/api/v1/ai", tags=["AIChat"])

MAX_TURNS = 10
MIN_TURNS = 5


# ---------------------------------------------------------------------------
# 请求模型（与 openapi.yaml requestBody 严格对齐）
# ---------------------------------------------------------------------------

class CreateSessionRequest(BaseModel):
    entry_mode: str = Field(default="PRODUCT_FIRST", pattern="^(PRODUCT_FIRST|CHAT_FIRST)$")
    target_product_code: str | None = None
    client_device_id: str = "anonymous-device"
    customer_name: str = "测试用户A"
    customer_phone: str = "13800000001"


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1)
    target_product_code: str | None = None


# ---------------------------------------------------------------------------
# 数据库读写辅助：复用 M0 冻结表 sessions / session_messages，不修改表结构
# ---------------------------------------------------------------------------

def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _profile_from_row(row: Any) -> CustomerProfile:
    raw = row["draft_profile_json"] or "{}"
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("customer_name", row["customer_name"])
    data.setdefault("customer_phone", row["customer_phone"])
    return CustomerProfile.model_validate(data)


def _row_to_session_detail(conn: Any, row: Any) -> dict[str, Any]:
    profile = _profile_from_row(row)
    missing = json.loads(row["missing_elements_json"] or "[]")
    messages = conn.execute(
        "SELECT id, role, content_type, content, structured_payload_json, created_at "
        "FROM session_messages WHERE session_id = ? ORDER BY id ASC",
        (row["id"],),
    ).fetchall()
    return {
        "session_id": int(row["id"]),
        "entry_mode": str(row["entry_mode"]),
        "target_product_code": row["target_product_code"],
        "status": str(row["status"]),
        "turn_count": int(row["turn_count"]),
        "completeness_score": float(row["completeness_score"]),
        "missing_elements": missing if isinstance(missing, list) else [],
        "draft_profile": profile.model_dump(mode="json"),
        "messages": [
            {
                "id": int(msg["id"]),
                "role": str(msg["role"]),
                "content_type": str(msg["content_type"]),
                "content": str(msg["content"]),
                "structured_payload": (
                    json.loads(msg["structured_payload_json"])
                    if msg["structured_payload_json"]
                    else None
                ),
                "created_at": str(msg["created_at"]),
            }
            for msg in messages
        ],
    }


def _insert_message(conn: Any, session_id: int, role: str, content: str, payload: dict[str, Any] | None = None) -> int:
    cur = conn.execute(
        """
        INSERT INTO session_messages (session_id, role, content_type, content, structured_payload_json, created_at)
        VALUES (?, ?, 'text', ?, ?, ?)
        """,
        (
            session_id,
            role,
            content,
            json.dumps(payload, ensure_ascii=False) if payload is not None else None,
            _now(),
        ),
    )
    return int(cur.lastrowid)


def _resolve_product_code(conn: Any, supplied: str | None, current: str | None) -> str | None:
    code = (supplied or "").strip() or current
    if not code:
        return None
    row = conn.execute(
        "SELECT product_code FROM products WHERE product_code = ? AND is_active = 1",
        (code,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"未找到有效产品编码: {code}")
    return str(row["product_code"])


def _recent_user_answers(conn: Any, session_id: int, limit: int = 6) -> list[str]:
    rows = conn.execute(
        "SELECT role, content FROM session_messages WHERE session_id = ? ORDER BY id DESC LIMIT 12",
        (session_id,),
    ).fetchall()
    answers = [str(row["content"]).strip() for row in reversed(rows) if str(row["role"]) == "user"]
    return answers[-limit:]


def _build_dialogue_summary(
    conn: Any,
    session_id: int,
    profile: CustomerProfile,
    missing_elements: list[str] | None = None,
) -> str:
    """每轮问答后生成 100~300 字可读摘要，写入 sessions.dialogue_summary。"""
    return build_dialogue_summary(
        profile,
        recent_replies=_recent_user_answers(conn, session_id),
        missing_elements=missing_elements,
    )


def _apply_product_hint(content: str, product_code: str | None) -> str | None:
    """纯对话入口：从用户描述中识别险种关键词，返回产品编码。"""
    mapping = (
        ("意外险", "ACC-001"),
        ("重疾险", "CI-001"),
        ("健康险", "HEALTH-001"),
        ("医疗险", "HEALTH-001"),
        ("寿险", "LIFE-004"),
    )
    for keyword, code in mapping:
        if keyword in content:
            return code
    return product_code


# ---------------------------------------------------------------------------
# 接口实现
# ---------------------------------------------------------------------------

@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def create_chat_session(payload: CreateSessionRequest) -> dict[str, Any]:
    entry_mode = payload.entry_mode
    with db_session() as conn:
        product_code = _resolve_product_code(conn, payload.target_product_code, None)

    profile = CustomerProfile(
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
    )
    score, missing = compute_completeness(profile, product_code, entry_mode)
    welcome = (
        f"您好{profile.customer_name}，我是智能预核保助理。接下来我会用 5-10 轮简短提问采集 9 项投保要素，"
        "仅生成结构化客户档案，不做核保结论判定。请问您的年龄是多少周岁？"
    )

    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO sessions (
                session_uuid, entry_mode, target_product_code, client_device_id,
                customer_name, customer_phone, status, turn_count, completeness_score,
                missing_elements_json, draft_profile_json, dialogue_summary, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'COLLECTING', 0, ?, ?, ?, '', ?, ?)
            """,
            (
                uuid.uuid4().hex,
                entry_mode,
                product_code,
                payload.client_device_id,
                payload.customer_name,
                payload.customer_phone,
                score,
                json.dumps(missing, ensure_ascii=False),
                json.dumps(profile.model_dump(mode="json"), ensure_ascii=False),
                _now(),
                _now(),
            ),
        )
        session_id = int(cur.lastrowid)
        _insert_message(conn, session_id, "assistant", welcome, {"type": "welcome"})
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return _row_to_session_detail(conn, row)


@router.get("/sessions/{session_id}")
def get_chat_session(session_id: int) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"未找到会话: {session_id}")
        return _row_to_session_detail(conn, row)


@router.post("/sessions/{session_id}/messages")
def send_chat_message(session_id: int, payload: SendMessageRequest) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"未找到会话: {session_id}")
        if str(row["status"]) in ("EVALUATED", "CLOSED"):
            raise HTTPException(status_code=400, detail="会话已结束或已提交评估，无法继续采集")

        entry_mode = str(row["entry_mode"])
        product_code = _resolve_product_code(conn, payload.target_product_code, row["target_product_code"])
        profile = _profile_from_row(row)

        turn_count = int(row["turn_count"]) + 1
        _insert_message(conn, session_id, "user", payload.content)

        # 1) 纯对话入口：识别产品意图（仅采集，不选产品则等待下一轮）
        if entry_mode == "CHAT_FIRST" and not product_code:
            product_code = _apply_product_hint(payload.content, None)

        # 2) 结构化抽取并合并到档案草稿（含职业映射与 BMI 派生）
        pending_for_extraction = json.loads(row["missing_elements_json"] or "[]")
        patch = extract_profile_patch(payload.content, profile, pending_for_extraction)
        if "occupation_class" not in patch and profile.occupation_name and "职业" not in payload.content:
            mapped = map_occupation(profile.occupation_name)
            if mapped["occupation_class"] is not None:
                patch["occupation_class"] = mapped["occupation_class"]
        profile = validate_patch(patch, profile)

        # 3) 尝试把本轮回答写入对应疾病的树状分支节点（结果与投保要素共用同一档案）
        apply_disease_tree_answers(payload.content, profile)

        height, weight = profile.height_cm, profile.weight_kg
        if height and weight:
            profile.bmi = calculate_bmi(height, weight)

        # 4) 计算完备度、缺项与下一轮追问（疾病树问题优先，每轮 1~2 题，总轮次 5~10）
        active_disease_questions = disease_branch_questions(profile, max_questions=2)
        score, missing = compute_completeness(profile, product_code, entry_mode, active_disease_questions)
        ready = score >= 100.0 or turn_count >= MAX_TURNS
        questions = active_disease_questions[:2] if active_disease_questions else (
            [] if ready else next_questions(profile, missing, turn_count, MAX_TURNS)
        )
        reply_text = make_turn_reply(questions, ready, profile)
        reply_id = _insert_message(
            conn,
            session_id,
            "assistant",
            reply_text,
            {"type": "question_card", "questions": questions, "missing_elements": missing},
        )
        status_value = "READY_TO_CONFIRM" if ready else "COLLECTING"
        dialogue_summary = _build_dialogue_summary(conn, session_id, profile, missing)
        conn.execute(
            """
            UPDATE sessions
            SET target_product_code = ?, status = ?, turn_count = ?, completeness_score = ?,
                missing_elements_json = ?, draft_profile_json = ?, dialogue_summary = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                product_code,
                status_value,
                turn_count,
                score,
                json.dumps(missing, ensure_ascii=False),
                json.dumps(profile.model_dump(mode="json"), ensure_ascii=False),
                dialogue_summary,
                _now(),
                session_id,
            ),
        )
        return {
            "session_id": session_id,
            "reply_message": {
                "id": reply_id,
                "role": "assistant",
                "content_type": "text",
                "content": reply_text,
                "structured_payload": {
                    "questions": questions,
                    "missing_elements": missing,
                    "disease_tree": profile.extra_lab_metrics.get("_disease_tree", {}),
                },
                "created_at": _now(),
            },
            "turn_count": turn_count,
            "completeness_score": score,
            "missing_elements": missing,
            "ready_to_confirm": ready,
            "recommended_product_code": product_code,
            "draft_profile": profile.model_dump(mode="json"),
        }
