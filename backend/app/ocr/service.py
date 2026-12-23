"""体检报告 PDF/图片多模态解析管道（成员B / M2）。
流程：
1. 校验扩展名/MIME，保存到 M0 冻结的 backend/data/uploads 目录；
2. PDF 用 pypdfium2 逐页渲染为高清 PNG（默认 2.5x，约 180~200 DPI）；
3. 图片/PDF渲染图base64后调用 OpenAI 兼容视觉模型做结构化抽取；
4. 模型不可用时返回离线结构化兜底结果，保证接口可测；
5. 抽取结果归一化进 CustomerProfile（与对话采集共用同一档案结构），
   若带 session_id 则回填 sessions.draft_profile_json。
本模块不做任何核保判定。
"""
from __future__ import annotations

import base64
import io
import json
import logging
import mimetypes
import os
import re
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError

from app.core.config import BACKEND_DIR, UPLOAD_DIR
from app.db.session import db_session
from app.ocr.prompt import VISION_EXTRACTION_PROMPT, VISION_USER_HINT
from app.schemas.common import CustomerProfile

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".pdf", ".tif", ".tiff"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
PDF_EXTENSIONS = {".pdf"}

MODEL_NAME = "gpt-4o"
BASE_URL = "https://api.openai.com/v1"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _safe_name(name: str) -> str:
    base = Path(name or "upload").name
    return re.sub(r"[^\w.\-]", "_", base)[:120] or "upload"


def save_upload(file_bytes: bytes, filename: str, mime_type: str | None) -> tuple[int, Path, str]:
    """保存上传原件到 uploads 目录并写 uploaded_files 记录。"""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: {ext or 'unknown'}")

    safe = _safe_name(filename)
    stored_name = f"{uuid.uuid4().hex}_{safe}"
    path = UPLOAD_DIR / stored_name
    path.write_bytes(file_bytes)
    resolved_mime = mime_type or mimetypes.guess_type(safe)[0] or "application/octet-stream"
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO uploaded_files (
                session_id, file_name, mime_type, file_size_bytes, storage_path,
                ocr_status, extracted_metrics_json, raw_model_name, created_at
            ) VALUES (NULL, ?, ?, ?, ?, 'PENDING', '{}', '', ?)
            """,
            (safe, resolved_mime, len(file_bytes), stored_name, _now()),
        )
        file_id = int(cur.lastrowid)
    return file_id, path, ext


def render_pdf_to_images(pdf_path: Path, scale: float = 1.6, max_pages: int = 12) -> list[bytes]:
    """PDF 逐页渲染为清晰 JPEG 字节（默认 1.6x 兼顾字迹清晰度与上传速度）；最多 max_pages 页。"""
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:  # pragma: no cover - 环境依赖提示
        raise HTTPException(status_code=500, detail="缺少 pypdfium2，无法将 PDF 转为高清图片") from exc

    try:
        pdf = pdfium.PdfDocument(str(pdf_path))
        images: list[bytes] = []
        for idx in range(min(len(pdf), max_pages)):
            page = pdf[idx]
            bitmap = page.render(scale=scale)
            pil_image = bitmap.to_pil()
            buffer = io.BytesIO()
            pil_image.save(buffer, format="JPEG", quality=82)
            images.append(buffer.getvalue())
        pdf.close()
        return images
    except Exception as exc:
        logger.exception("PDF 渲染失败: %s", exc)
        raise HTTPException(status_code=422, detail=f"PDF 解析失败，请确认文件未损坏: {exc}") from exc


def extract_pdf_text_and_images(
    pdf_path: Path, scale: float = 1.6, max_pages: int = 12
) -> tuple[str, list[bytes]]:
    """智能双通道 PDF 解析：
    - 含内嵌文字层的电子版体检 PDF（单页可读字符 >= 60）：直接毫秒级提取 NFKC 标准文本，免去数兆图片编码与上传；
    - 扫描件或纯图片页（单页文字 < 60）：仅将该页渲染为 1.6x JPEG 走视觉识别。
    """
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail="缺少 pypdfium2，无法解析 PDF") from exc

    try:
        pdf = pdfium.PdfDocument(str(pdf_path))
        text_blocks: list[str] = []
        scanned_images: list[bytes] = []
        for idx in range(min(len(pdf), max_pages)):
            page = pdf[idx]
            raw_txt = page.get_textpage().get_text_bounded() or ""
            norm_txt = unicodedata.normalize("NFKC", raw_txt).strip()
            if len(norm_txt) >= 60:
                text_blocks.append(f"【第 {idx + 1} 页】\n{norm_txt}")
            else:
                bitmap = page.render(scale=scale)
                pil_image = bitmap.to_pil()
                buf = io.BytesIO()
                pil_image.save(buf, format="JPEG", quality=82)
                scanned_images.append(buf.getvalue())
        pdf.close()
        return "\n\n".join(text_blocks), scanned_images
    except Exception as exc:
        logger.exception("PDF 解析失败: %s", exc)
        raise HTTPException(status_code=422, detail=f"PDF 解析失败，请确认文件未损坏: {exc}") from exc


def _compress_image_bytes(
    image_bytes: bytes, ext: str, max_edge: int = 1600, quality: int = 82
) -> tuple[bytes, str]:
    """对手机直拍大图自动修正 EXIF 旋转方向并限制最长边 <= 1600px，大幅降低上传体积与视觉 Token 耗时。"""
    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(image_bytes)) as im:
            im = ImageOps.exif_transpose(im)
            w, h = im.size
            if max(w, h) > max_edge or len(image_bytes) > 600_000:
                if max(w, h) > max_edge:
                    ratio = max_edge / float(max(w, h))
                    im = im.resize((max(1, int(w * ratio)), max(1, int(h * ratio))), Image.Resampling.LANCZOS)
                if im.mode not in ("RGB", "L"):
                    im = im.convert("RGB")
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=quality, optimize=True)
                return buf.getvalue(), ".jpg"
    except Exception:
        pass
    return image_bytes, ext


def _image_to_data_url(image_bytes: bytes, ext: str = ".jpg") -> str:
    mime = "image/jpeg" if ext.lower() in {".jpg", ".jpeg"} else f"image/{ext.lstrip('.').lower()}"
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _is_domestic_endpoint(base_url: str) -> bool:
    low = base_url.lower()
    return any(d in low for d in (".aliyuncs.com", ".cn/", ".cn:", ".deepseek.com", ".volces.com", ".myqcloud.com"))


def call_vision_model(
    images: list[bytes], exts: list[str], extracted_text: str = ""
) -> tuple[dict[str, Any], str, str | None]:
    """调用 OpenAI 兼容多模态模型（支持电子版 PDF 原生文本极速抽取 + 扫描图视觉抽取，自动关闭 Qwen3 慢思考并直连国内节点）。"""
    if "PYTEST_CURRENT_TEST" not in os.environ:
        try:
            from dotenv import load_dotenv
            load_dotenv(BACKEND_DIR / ".env", override=True)
        except ImportError:
            pass

    model_name = os.getenv("LLM_VISION_MODEL", MODEL_NAME)
    base_url = os.getenv("LLM_BASE_URL", BASE_URL).rstrip("/")
    api_key = os.environ.get("LLM_API_KEY")
    if not api_key or api_key.lower().startswith("your_api_key"):
        logger.warning("LLM_API_KEY 未配置，使用离线兜底抽取")
        return {}, "OFFLINE_FALLBACK_NO_API_KEY", None

    try:
        import openai
        from openai import OpenAI
    except ImportError as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail="缺少 openai 依赖，无法调用视觉模型") from exc

    hint = VISION_USER_HINT
    if extracted_text:
        hint = (
            f"{VISION_USER_HINT}\n\n"
            "以下是从该电子版体检报告 PDF 中直接提取的逐页完整文本，请直接依据文本（及附带的扫描页图片，如有）"
            f"快速提取结构化指标：\n{extracted_text[:18000]}"
        )
    content: list[dict[str, Any]] = [{"type": "text", "text": hint}]
    for image_bytes, ext in zip(images, exts):
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": _image_to_data_url(image_bytes, ext)},
            }
        )

    client_kwargs: dict[str, Any] = {
        "api_key": api_key,
        "base_url": base_url,
        "timeout": 30.0,
        "max_retries": 0,
    }
    if _is_domestic_endpoint(base_url) and hasattr(openai, "DefaultHttpxClient"):
        client_kwargs["http_client"] = openai.DefaultHttpxClient(trust_env=False, timeout=30.0)

    create_kwargs: dict[str, Any] = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": VISION_EXTRACTION_PROMPT},
            {"role": "user", "content": content},
        ],
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "max_tokens": 1024,
    }
    is_qwen3 = "qwen3" in model_name.lower()

    try:
        client = OpenAI(**client_kwargs)
        try:
            response = client.chat.completions.create(
                **create_kwargs,
                **({"extra_body": {"enable_thinking": False}} if is_qwen3 else {}),
            )
        except openai.BadRequestError as bad_req:
            if is_qwen3 and "enable_thinking" in str(bad_req):
                response = client.chat.completions.create(**create_kwargs)
            else:
                raise
        raw = response.choices[0].message.content or "{}"
        data = json.loads(raw)
        return (data if isinstance(data, dict) else {}), f"{model_name}:SUCCESS", None
    except Exception as exc:
        logger.exception("视觉模型调用失败: %s", exc)
        err_text = str(exc)
        if "overdue-payment" in err_text or "in good standing" in err_text:
            reason = (
                f"已读取视觉模型密钥（{model_name}），但阿里云百炼接口返回账户欠费停用（overdue-payment），"
                "请在阿里云控制台充值恢复账户状态或更换有效 API Key 后重试。"
            )
        elif type(exc).__name__ == "AuthenticationError" or "401" in err_text:
            reason = (
                f"已读取视觉模型密钥（{model_name}），但接口鉴权失败（API Key 无效或与 LLM_BASE_URL 不匹配），"
                "请核对 backend/.env 配置。"
            )
        else:
            reason = f"已读取视觉模型密钥（{model_name}），但视觉接口调用异常（{type(exc).__name__}），原件已保存，可手动填写指标。"
        return {}, f"{model_name}:FAILED:{type(exc).__name__}", reason


def offline_extract_from_filename(filename: str, summary: str | None = None) -> dict[str, Any]:
    """无 API Key 或在线接口异常时的显式占位抽取：不编造体检指标，返回真实原因说明。"""
    return {
        "customer_name": None,
        "customer_phone": None,
        "gender": None,
        "age": None,
        "height_cm": None,
        "weight_kg": None,
        "bmi": None,
        "systolic_bp": None,
        "diastolic_bp": None,
        "disease_severity": None,
        "liver_function_normal": None,
        "diseases": [],
        "extra_lab_metrics": {"offline_parse_source": _safe_name(filename)},
        "raw_summary": summary or "未配置视觉模型密钥，未进行真实识别；请配置 LLM_API_KEY 后重试。",
    }


def _to_float(value: Any) -> float | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    f = _to_float(value)
    return int(f) if f is not None and float(f).is_integer() else None


def _normalize_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        if value.strip() in {"正常", "是", "true", "True", "1"}:
            return True
        if value.strip() in {"异常", "否", "false", "False", "0"}:
            return False
    return None


def normalize_model_output(data: dict[str, Any], filename: str) -> dict[str, Any]:
    """模型输出 -> 仅含 CustomerProfile 冻结字段的结构化 patch。"""
    patch: dict[str, Any] = {}
    for key in (
        "customer_name",
        "customer_phone",
        "age",
        "height_cm",
        "weight_kg",
        "bmi",
        "systolic_bp",
        "diastolic_bp",
        "disease_severity",
    ):
        if key in data and data[key] is not None:
            patch[key] = data[key]
    gender = data.get("gender")
    if gender in ("男性", "女性"):
        patch["gender"] = gender
    patch["liver_function_normal"] = _normalize_bool(data.get("liver_function_normal"))
    diseases = data.get("diseases")
    if isinstance(diseases, list):
        patch["diseases"] = [str(x).strip() for x in diseases if str(x).strip()]
    else:
        patch["diseases"] = []
    extra = data.get("extra_lab_metrics")
    if isinstance(extra, dict):
        patch["extra_lab_metrics"] = {
            str(k): v for k, v in extra.items() if v is not None and not isinstance(v, (dict, list))
        }
    patch["age"] = _to_int(patch.get("age"))
    patch["systolic_bp"] = _to_int(patch.get("systolic_bp"))
    patch["diastolic_bp"] = _to_int(patch.get("diastolic_bp"))
    patch["height_cm"] = _to_float(patch.get("height_cm"))
    patch["weight_kg"] = _to_float(patch.get("weight_kg"))
    patch["bmi"] = _to_float(patch.get("bmi"))
    return patch


def build_profile_patch(model_patch: dict[str, Any]) -> CustomerProfile:
    """把归一化 patch 转成冻结 CustomerProfile，BMI 缺失时自动计算。"""
    base_data = {k: None for k in CustomerProfile.model_fields}
    base_data["diseases"] = []
    base_data["extra_lab_metrics"] = {}
    base_data.update(model_patch)
    try:
        profile = CustomerProfile.model_validate(base_data)
    except ValidationError:
        profile = CustomerProfile()
    if profile.height_cm and profile.weight_kg and profile.bmi is None:
        meters = profile.height_cm / 100.0
        profile.bmi = round(profile.weight_kg / (meters * meters), 1)
    return profile


def merge_into_session(session_id: int, patch_profile: CustomerProfile) -> CustomerProfile:
    """把 OCR 抽取结果合并进会话草稿档案；无 session_id 时调用方直接返回 patch。"""
    with db_session() as conn:
        row = conn.execute("SELECT draft_profile_json FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"未找到会话: {session_id}")
        try:
            base_data = json.loads(row["draft_profile_json"] or "{}")
        except (TypeError, ValueError):
            base_data = {}
        if not isinstance(base_data, dict):
            base_data = {}
        base = CustomerProfile.model_validate(base_data) if base_data else CustomerProfile()
        merged_data = base.model_dump()
        patch_data = patch_profile.model_dump()
        for key, value in patch_data.items():
            if value is None or value == [] or value == {}:
                continue
            if key == "diseases":
                merged_data[key] = list(dict.fromkeys([*(base.diseases or []), *value]))
            elif key == "extra_lab_metrics":
                metrics = dict(base.extra_lab_metrics or {})
                metrics.update(value)
                merged_data[key] = metrics
            else:
                merged_data[key] = value
        merged = CustomerProfile.model_validate(merged_data)
        conn.execute(
            "UPDATE sessions SET draft_profile_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(merged.model_dump(mode="json"), ensure_ascii=False), _now(), session_id),
        )
    return merged


def run_pipeline(
    file_bytes: bytes,
    filename: str,
    mime_type: str | None,
    session_id: int | None,
) -> dict[str, Any]:
    """完整解析管道入口。"""
    file_id, path, ext = save_upload(file_bytes, filename, mime_type)

    extracted_text = ""
    if ext in PDF_EXTENSIONS:
        extracted_text, images = extract_pdf_text_and_images(path)
        exts = [".jpg"] * len(images)
    else:
        comp_bytes, comp_ext = _compress_image_bytes(file_bytes, ext)
        images = [comp_bytes]
        exts = [comp_ext]

    raw_model, model_status, failure_reason = call_vision_model(images, exts, extracted_text=extracted_text)
    if not raw_model:
        raw_model = offline_extract_from_filename(filename, summary=failure_reason)

    model_patch = normalize_model_output(raw_model, filename)
    patch_profile = build_profile_patch(model_patch)
    merged_profile = merge_into_session(session_id, patch_profile) if session_id else patch_profile

    positive_findings = list(patch_profile.diseases or [])
    for metric_key in ("pancreas_echo", "qrs_widening"):
        if patch_profile.extra_lab_metrics.get(metric_key):
            positive_findings.append(str(metric_key))

    raw_summary = str(raw_model.get("raw_summary") or model_status)
    with db_session() as conn:
        conn.execute(
            """
            UPDATE uploaded_files
            SET session_id = ?, ocr_status = ?, extracted_metrics_json = ?, raw_model_name = ?
            WHERE id = ?
            """,
            (
                session_id,
                "SUCCESS" if model_status.endswith("SUCCESS") else "FAILED",
                json.dumps(patch_profile.model_dump(mode="json"), ensure_ascii=False),
                model_status,
                file_id,
            ),
        )

    return {
        "file_id": file_id,
        "file_name": _safe_name(filename),
        "preview_url": f"/api/v1/files/{file_id}",
        "extracted_profile_patch": patch_profile.model_dump(mode="json"),
        "positive_findings": positive_findings,
        "raw_summary": raw_summary,
        "merged_session_profile": merged_profile.model_dump(mode="json"),
    }

