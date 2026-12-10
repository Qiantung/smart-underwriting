"""[成员 A 独占模块] 核保案件快照检索、C端历史咨询记录、详情查询与体检报告原件只读预览 API 实现（M1）"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.cases.service import get_case_snapshot_by_id, row_to_case_summary
from app.core.config import COURSE_REF_DIR, UPLOAD_DIR
from app.db.session import db_session

router = APIRouter(prefix="/api/v1/cases", tags=["Cases"])
files_router = APIRouter(prefix="/api/v1/files", tags=["Cases"])


@router.get("")
def list_cases(
    keyword: str | None = None,
    conclusion: str | None = None,
    product_code: str | None = None,
    product_category: str | None = None,
    need_manual_review: bool | None = None,
    review_status: str | None = None,
    client_device_id: str | None = None,
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    page = max(1, page)
    page_size = max(1, min(100, page_size))

    clauses: list[str] = ["1=1"]
    params: list[Any] = []

    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        clauses.append(
            "(CAST(id AS TEXT) LIKE ? OR CAST(COALESCE(session_id, '') AS TEXT) LIKE ? "
            "OR product_name LIKE ? OR customer_name_masked LIKE ? OR customer_phone_masked LIKE ? "
            "OR hit_rule_codes_str LIKE ? OR work_order_no LIKE ?)"
        )
        params.extend([kw, kw, kw, kw, kw, kw, kw])

    if conclusion:
        # 兼容复合结论：按“加费承保”或“除外责任”过滤时同时包含“加费承保+除外责任”
        if conclusion == "加费承保":
            clauses.append("final_conclusion IN ('加费承保', '加费承保+除外责任')")
        elif conclusion == "除外责任":
            clauses.append("final_conclusion IN ('除外责任', '加费承保+除外责任')")
        else:
            clauses.append("final_conclusion = ?")
            params.append(conclusion)

    if product_code:
        clauses.append("product_code = ?")
        params.append(product_code)
    if product_category:
        clauses.append("product_category = ?")
        params.append(product_category)
    if need_manual_review is not None:
        clauses.append("need_manual_review = ?")
        params.append(1 if need_manual_review else 0)
    if review_status:
        clauses.append("review_status = ?")
        params.append(review_status)
    if client_device_id:
        clauses.append("client_device_id = ?")
        params.append(client_device_id)

    where_sql = " AND ".join(clauses)
    offset = (page - 1) * page_size

    with db_session() as conn:
        total = int(conn.execute(f"SELECT COUNT(*) FROM underwriting_cases WHERE {where_sql}", params).fetchone()[0])
        rows = conn.execute(
            f"SELECT * FROM underwriting_cases WHERE {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
            [*params, page_size, offset],
        ).fetchall()
        items = [row_to_case_summary(r) for r in rows]

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/{case_id}")
def get_case_detail(case_id: int) -> dict[str, Any]:
    with db_session() as conn:
        snap = get_case_snapshot_by_id(conn, case_id)
        if not snap:
            raise HTTPException(status_code=404, detail=f"未找到核保结论案件: {case_id}")
        return snap


@router.delete("/{case_id}")
def delete_case(case_id: int) -> dict[str, Any]:
    with db_session() as conn:
        exists = conn.execute("SELECT 1 FROM underwriting_cases WHERE id = ?", (case_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail=f"未找到核保结论案件: {case_id}")
        conn.execute("DELETE FROM underwriting_cases WHERE id = ?", (case_id,))
    return {"deleted": True, "case_id": case_id}


@files_router.get("/{file_id}")
def preview_uploaded_file(file_id: int, download: bool = False) -> FileResponse:
    """只读预览或下载客户上传的体检报告 PDF / 病历图片原件（B端人工复核台与C端历史记录共用）"""
    with db_session() as conn:
        f_row = conn.execute(
            "SELECT id, file_name, mime_type, storage_path FROM uploaded_files WHERE id = ?",
            (file_id,),
        ).fetchone()
        if not f_row:
            raise HTTPException(status_code=404, detail=f"未找到上传附件 ID: {file_id}")

    raw_path = Path(str(f_row["storage_path"]))
    resolved = raw_path if raw_path.is_absolute() else (UPLOAD_DIR / raw_path)
    resolved = resolved.resolve()

    allowed_roots = [UPLOAD_DIR.resolve(), COURSE_REF_DIR.resolve()]
    if not any(
        resolved == root or root in resolved.parents
        for root in allowed_roots
        if root.exists()
    ):
        raise HTTPException(status_code=403, detail="禁止访问受控上传目录以外的文件路径")

    if not resolved.exists() or not resolved.is_file():
        raise HTTPException(status_code=404, detail=f"原始影像/PDF 文件在磁盘不存在: {f_row['file_name']}")

    return FileResponse(
        path=str(resolved),
        media_type=str(f_row["mime_type"] or "application/octet-stream"),
        filename=str(f_row["file_name"]),
        content_disposition_type="attachment" if download else "inline",
    )
