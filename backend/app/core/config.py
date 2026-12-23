"""全局路径与环境变量配置（成员 A 维护，A/B 共享只读）"""
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
ASSIGNMENT_ROOT = REPO_ROOT.parent

load_dotenv(BACKEND_DIR / ".env", override="PYTEST_CURRENT_TEST" not in os.environ)

# 确保阿里云百炼、DeepSeek、火山方舟等国内大模型接口直连，不绕行本机境外代理（如 127.0.0.1:7890）
_DOMESTIC_NO_PROXY = "localhost,127.0.0.1,.aliyuncs.com,aliyuncs.com,.deepseek.com,.volces.com,.myqcloud.com"
_existing_no_proxy = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
if ".aliyuncs.com" not in _existing_no_proxy:
    merged_no_proxy = f"{_existing_no_proxy},{_DOMESTIC_NO_PROXY}".strip(",")
    os.environ["NO_PROXY"] = merged_no_proxy
    os.environ["no_proxy"] = merged_no_proxy

CONTRACTS_DIR = REPO_ROOT / "docs" / "contracts"
SCHEMA_SQL_PATH = CONTRACTS_DIR / "schema.sql"
OPENAPI_YAML_PATH = CONTRACTS_DIR / "openapi.yaml"
SAMPLES_DIR = CONTRACTS_DIR / "samples"

# 课程官方参考材料与成员 E 前置核心交付包默认相对定位（支持环境变量覆盖）
COURSE_REF_DIR = Path(
    os.getenv(
        "COURSE_REF_DIR",
        str(ASSIGNMENT_ROOT / "Vibe Coding智能核保工具课程 -瑞泰人寿" / "作业参考材料"),
    )
)
MEMBER_E_PACK_DIR = Path(
    os.getenv(
        "MEMBER_E_PACK_DIR",
        str(ASSIGNMENT_ROOT / "成员E" / "智能核保前置核心交付包"),
    )
)

DEFAULT_DB_PATH = BACKEND_DIR / "data" / "underwriting.db"
SQLITE_DB_PATH = Path(os.getenv("SQLITE_DB_PATH") or str(DEFAULT_DB_PATH))
UPLOAD_DIR = BACKEND_DIR / "data" / "uploads"

CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,capacitor://localhost,http://localhost,https://localhost",
    ).split(",")
    if origin.strip()
]
