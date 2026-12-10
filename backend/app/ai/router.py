"""[成员 B 独占模块] 多轮对话采集状态机（9项投保要素 + 13种疾病树状追问）路由桩（M0 预留）"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter
from app.core.exceptions import raise_m0_stub

router = APIRouter(prefix="/api/v1/ai", tags=["AIChat"])


@router.post("/sessions", status_code=201)
def create_chat_session(payload: dict[str, Any]) -> dict[str, Any]:
    raise_m0_stub("成员B (M2)", "创建智能预核保对话会话 POST /api/v1/ai/sessions")


@router.get("/sessions/{session_id}")
def get_chat_session(session_id: int) -> dict[str, Any]:
    raise_m0_stub("成员B (M2)", f"查询会话历史与草稿客户档案 GET /api/v1/ai/sessions/{session_id}")


@router.post("/sessions/{session_id}/messages")
def send_chat_message(session_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    raise_m0_stub("成员B (M2)", f"发送用户消息推进要素追问状态机 POST /api/v1/ai/sessions/{session_id}/messages")
