"""[成员 A 独占模块] 智能核保经营驾驶舱 ECharts 聚合统计 API 实现（M1 - 创新⑤）"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.db.session import db_session

router = APIRouter(prefix="/api/v1/stats", tags=["Stats"])


@router.get("/dashboard")
def get_dashboard_stats() -> dict[str, Any]:
    with db_session() as conn:
        total_rules = int(conn.execute("SELECT COUNT(*) FROM rules").fetchone()[0])
        total_cases = int(conn.execute("SELECT COUNT(*) FROM underwriting_cases").fetchone()[0])
        pending_review = int(
            conn.execute(
                "SELECT COUNT(*) FROM underwriting_cases WHERE review_status = 'PENDING_REVIEW'"
            ).fetchone()[0]
        )
        auto_approved = int(
            conn.execute(
                "SELECT COUNT(*) FROM underwriting_cases WHERE need_manual_review = 0"
            ).fetchone()[0]
        )

        auto_pass_rate = round((auto_approved / total_cases) * 100.0, 1) if total_cases > 0 else 100.0

        # 1. 各核保结论占比环形图数据
        conc_rows = conn.execute(
            """
            SELECT final_conclusion, COUNT(*) AS cnt
            FROM underwriting_cases
            GROUP BY final_conclusion
            ORDER BY cnt DESC
            """
        ).fetchall()
        conclusion_distribution = [
            {
                "conclusion": str(r["final_conclusion"]),
                "count": int(r["cnt"]),
                "percentage": round((int(r["cnt"]) / total_cases) * 100.0, 1) if total_cases > 0 else 0.0,
            }
            for r in conc_rows
        ]

        # 2. 高频命中生效规则 Top 10
        top_rows = conn.execute(
            """
            SELECT hr.rule_code, hr.rule_name, COALESCE(r.product_category, '') AS product_category,
                   COUNT(*) AS hit_count
            FROM case_hit_rules hr
            LEFT JOIN rules r ON r.rule_code = hr.rule_code
            WHERE hr.is_group_winner = 1
            GROUP BY hr.rule_code, hr.rule_name
            ORDER BY hit_count DESC, hr.rule_code ASC
            LIMIT 10
            """
        ).fetchall()
        top_hit_rules = [
            {
                "rule_code": str(r["rule_code"]),
                "rule_name": str(r["rule_name"]),
                "product_category": str(r["product_category"]),
                "hit_count": int(r["hit_count"]),
            }
            for r in top_rows
        ]

        # 3. 四大险种咨询与可承保转化漏斗
        category_funnel: list[dict[str, Any]] = []
        for cat in ("寿险", "健康险", "重疾险", "意外险"):
            sess_cnt = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM sessions s
                    JOIN products p ON p.product_code = s.target_product_code
                    WHERE p.product_category = ?
                    """,
                    (cat,),
                ).fetchone()[0]
            )
            eval_cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM underwriting_cases WHERE product_category = ?",
                    (cat,),
                ).fetchone()[0]
            )
            insurable_cnt = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM underwriting_cases
                    WHERE product_category = ?
                      AND final_conclusion NOT IN ('拒保', '延期承保')
                    """,
                    (cat,),
                ).fetchone()[0]
            )
            category_funnel.append(
                {
                    "product_category": cat,
                    "sessions_count": max(sess_cnt, eval_cnt),
                    "evaluated_count": eval_cnt,
                    "insurable_count": insurable_cnt,
                }
            )

    return {
        "kpis": {
            "total_cases": total_cases,
            "total_rules": total_rules,
            "auto_pass_rate": auto_pass_rate,
            "pending_review_count": pending_review,
        },
        "conclusion_distribution": conclusion_distribution,
        "top_hit_rules": top_hit_rules,
        "category_funnel": category_funnel,
    }
