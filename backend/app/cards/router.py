"""[成员 A 独占模块] 销售代理人电子名片存取路由桩（M0 契约冻结）"""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter
from app.core.exceptions import raise_m0_stub
from app.schemas.common import AgentCardUpsertRequest

router = APIRouter(prefix="/api/v1/agent-cards", tags=["AgentCards"])


@router.get("/{card_key}")
def get_agent_card(card_key: str) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", f"读取销售人员电子名片 GET /api/v1/agent-cards/{card_key}")


@router.put("/{card_key}")
def upsert_agent_card(card_key: str, payload: AgentCardUpsertRequest) -> dict[str, Any]:
    raise_m0_stub("成员A (M1)", f"保存或更新销售人员电子名片 PUT /api/v1/agent-cards/{card_key}")
