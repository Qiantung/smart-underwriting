"""[成员 A 独占模块] 销售代理人电子名片存取 API 实现（M1）"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException

from app.db.session import db_session
from app.schemas.common import AgentCardUpsertRequest

router = APIRouter(prefix="/api/v1/agent-cards", tags=["AgentCards"])


def _row_to_card(r, requested_key: str) -> dict[str, Any]:
    return {
        "card_key": requested_key,
        "agent_name": str(r["agent_name"]),
        "phone": str(r["phone"]),
        "license_no": str(r["license_no"]),
        "organization": str(r["organization"]),
        "title": str(r["title"] or ""),
        "wechat_id": str(r["wechat_id"] or ""),
        "wechat_qr_url": str(r["wechat_qr_url"] or ""),
        "slogan": str(r["slogan"] or ""),
        "updated_at": str(r["updated_at"]),
    }


@router.get("/{card_key}")
def get_agent_card(card_key: str) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM agent_cards WHERE card_key = ?", (card_key,)).fetchone()
        if not row and card_key != "default":
            # 若设备尚未自定义名片，自动回退展示默认种子名片，确保 C 端开箱即可预览整合文档
            row = conn.execute("SELECT * FROM agent_cards WHERE card_key = 'default'").fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"未找到电子名片: {card_key}")
        return _row_to_card(row, card_key)


@router.put("/{card_key}")
def upsert_agent_card(card_key: str, payload: AgentCardUpsertRequest) -> dict[str, Any]:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO agent_cards (
                card_key, agent_name, phone, license_no, organization,
                title, wechat_id, wechat_qr_url, slogan, is_default, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(card_key) DO UPDATE SET
                agent_name = excluded.agent_name,
                phone = excluded.phone,
                license_no = excluded.license_no,
                organization = excluded.organization,
                title = excluded.title,
                wechat_id = excluded.wechat_id,
                wechat_qr_url = excluded.wechat_qr_url,
                slogan = excluded.slogan,
                updated_at = excluded.updated_at
            """,
            (
                card_key,
                payload.agent_name.strip(),
                payload.phone.strip(),
                payload.license_no.strip(),
                payload.organization.strip(),
                payload.title.strip(),
                payload.wechat_id.strip(),
                payload.wechat_qr_url.strip(),
                payload.slogan.strip(),
                1 if card_key == "default" else 0,
                now_str,
                now_str,
            ),
        )
        row = conn.execute("SELECT * FROM agent_cards WHERE card_key = ?", (card_key,)).fetchone()
        return _row_to_card(row, card_key)
